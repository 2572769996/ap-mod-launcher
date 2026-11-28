"""Rebuild the English data (english/) from its sources.

    python tools/update_english.py PATCHER --game GAME_FOLDER
        [--phist-project project.sqlite] [--phist-startup prelaunch_unofficial_en.json]

PATCHER is the curated English patcher (ap-english-patcher, folder or zip):
- translation/strings.translatable.jsonl -> strings.translatable.jsonl (the curated patch:
  acedus's and phist_'s translations; applied first)
- payload/client-*.json -> the game version the patch was made for
- static/*.r, the prebuilt UI pack -> ui_text.json: acedus's menu and button labels by key
  (GAME_FOLDER is only needed to read that pack)
--phist-project: phist_'s translation project (its translations table) -> strings.extra.jsonl:
  his lines the curated patch does not have (the curated patch only kept lines that were
  in acedus's file)
--phist-startup: phist_'s English for the start-up messages -> startup_text.json (the game
  has its own English for some of them; the launcher uses that first)
README.md (credits) is kept as it is.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import struct
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

KANA = re.compile(r"[ぁ-ゖァ-ヺー]")
# Terms the extra lines take from the curated patch, so one word reads the same everywhere
TERMS = {"雷": "Thunder"}  # the element (雷属性 is "Thunder" in the curated patch)


class Source:
    """The patcher, unpacked or as its zip."""

    def __init__(self, path: Path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if path.suffix == ".zip" else None

    def names(self) -> list[str]:
        if self.zip:
            return [n.split("/", 1)[1] for n in self.zip.namelist() if "/" in n.rstrip("/")]
        return [p.relative_to(self.path).as_posix() for p in self.path.rglob("*") if p.is_file()]

    def read(self, name: str) -> bytes:
        if self.zip:
            top = self.zip.namelist()[0].split("/", 1)[0]
            return self.zip.read(f"{top}/{name}")
        return (self.path / name).read_bytes()


def bundles(pack: bytes):
    """The UnityFS bundles a pack is made of."""
    at = 0
    while at < len(pack):
        if not pack.startswith(b"UnityFS\0", at):
            raise ValueError(f"no bundle at {at}")
        p = pack.index(b"\0", pack.index(b"\0", at + 12) + 1) + 1  # version, revision
        size = struct.unpack_from(">q", pack, p)[0]
        yield pack[at : at + size]
        at += size


def ui_text(pack: bytes, game: Path) -> dict[str, str]:
    from ap_modding.english import UI_TEXT
    from ap_modding.installation import GameInstall
    from ap_modding.unity_access import configure_unitypy

    unitypy, _ = configure_unitypy(GameInstall.discover(game).metadata_path)
    for data in bundles(pack):
        env = unitypy.load(data)
        for obj in env.objects:
            if obj.type.name == "MonoBehaviour":
                tree = obj.read_typetree()
                if tree.get("m_Name") == Path(UI_TEXT).stem:
                    return {
                        e["key"]: e["value"]
                        for e in tree["list"]
                        if e["value"] and not KANA.search(e["value"])
                    }
    raise SystemExit("the UI pack has no menu text table")


def extra_lines(project: Path, curated: set[str]) -> list[dict]:
    db = sqlite3.connect(f"file:{project}?mode=ro", uri=True)
    rows = db.execute("SELECT src, text FROM translations WHERE target = 'en'").fetchall()
    trimmed = {jp.strip() for jp in curated}
    out = []
    for jp, en in rows:
        en = en.replace("\r", "")
        if "\\n" not in jp:  # a written-out \n in the English is a line break in the game
            en = en.replace("\\n", "\n")
        en = TERMS.get(jp, en)
        if jp in curated or jp.strip() in trimmed or not en or en == jp:
            continue
        out.append({"jp": jp, "en": en, "src": "phist"})
    return sorted(out, key=lambda r: r["jp"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("patcher", type=Path)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--phist-project", type=Path)
    parser.add_argument("--phist-startup", type=Path)
    parser.add_argument("--out", type=Path, default=REPO / "english")
    args = parser.parse_args()
    src, out = Source(args.patcher), args.out
    out.mkdir(parents=True, exist_ok=True)
    names = src.names()
    curated = src.read("translation/strings.translatable.jsonl")
    (out / "strings.translatable.jsonl").write_bytes(curated)
    for name in names:
        if name.startswith("payload/client-") and name.endswith(".json"):
            (out / Path(name).name).write_bytes(src.read(name))
    curated_jp = {json.loads(line)["jp"] for line in curated.decode("utf-8").splitlines() if line}
    print(f"curated patch: {len(curated_jp)} lines")
    pack = next(n for n in names if n.startswith("static/") and n.endswith(".r"))
    menus = ui_text(src.read(pack), args.game)
    (out / "ui_text.json").write_text(
        json.dumps(dict(sorted(menus.items())), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"menu and button texts: {len(menus)}")
    if args.phist_project:
        lines = extra_lines(args.phist_project, curated_jp)
        with (out / "strings.extra.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for row in lines:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"phist_'s lines the curated patch does not have: {len(lines)}")
    if args.phist_startup:
        startup = json.loads(args.phist_startup.read_text(encoding="utf-8"))
        (out / "startup_text.json").write_text(
            json.dumps(dict(sorted(startup.items())), ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"start-up messages: {len(startup)}")
    for old in ("files.txt",):  # the old whole-pack swap (does not survive game updates)
        (out / old).unlink(missing_ok=True)
    for stale in out.glob("*.r"):
        stale.unlink()
    if not (out / "README.md").exists() and "README.md" in names:
        (out / "README.md").write_bytes(src.read("README.md"))


if __name__ == "__main__":
    main()
