"""Install a staged mod into the game folder with a full backup, and restore it.

Rules: the game must be closed; every target file must still be exactly the file the
mod was built from (otherwise the game changed, e.g. an update, and the mod must be
rebuilt); originals are backed up before anything is replaced; each file is swapped in
atomically; any failure rolls back what was already replaced. Restore only puts back
files that are still the patched version, so it never undoes a game update.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from ap_modding.installation import GameInstall

BACKUP_DIR = ".ap-modding-backup"
GAME_EXE = "AzurPromiliaJP.exe"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def game_running() -> bool:
    """Is the game running? tasklist answers in the system language and code page, so the
    answer is searched as bytes for the (ASCII) program name instead of decoded."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/NH"],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except OSError:
        return False
    return GAME_EXE.lower().encode() in (out or b"").lower()


_copies: dict[Path, tuple[int, dict[str, Path]]] = {}


def original_path(install: GameInstall, path: Path) -> Path:
    """Where the unmodified game file is: its backup copy while a mod is installed,
    otherwise the file itself. Everything that reads the game's own data (export, build,
    staging checks) goes through this, so it works with or without a mod installed."""
    root = install.root
    index = root / BACKUP_DIR / "index.json"
    try:
        stamp = index.stat().st_mtime_ns
    except FileNotFoundError:
        return path
    cached = _copies.get(root)
    if cached is None or cached[0] != stamp:
        data = json.loads(index.read_text(encoding="utf-8"))
        copies = {
            os.path.normcase(str(root / f["path"])): root / BACKUP_DIR / "files" / str(i)
            for i, f in enumerate(data["files"])
        }
        _copies[root] = cached = (stamp, copies)
    return cached[1].get(os.path.normcase(str(path)), path)


def _swap_in(source: Path, target: Path, expected_sha: str) -> None:
    tmp = target.with_name(target.name + ".apmod-tmp")
    shutil.copyfile(source, tmp)
    if sha256_file(tmp) != expected_sha:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"copy of {target.name} is corrupt")
    os.replace(tmp, target)


def status(install: GameInstall) -> dict | None:
    index = install.root / BACKUP_DIR / "index.json"
    if not index.exists():
        return None
    data = json.loads(index.read_text(encoding="utf-8"))
    data["state"] = []
    for f in data["files"]:
        target = install.root / f["path"]
        current = sha256_file(target) if target.exists() else None
        state = {f["sha256_new"]: "patched", f["sha256_original"]: "original"}.get(
            current, "changed"
        )
        data["state"].append((f["path"], state))
    return data


def install_mod(install: GameInstall, stage_dir: Path, replace: bool = False) -> dict:
    """Install a staged set. With replace=True an installed mod is restored first (staged
    sets are always built from the original files, so they fit after the restore)."""
    root = install.root
    backup = root / BACKUP_DIR
    plan = json.loads((stage_dir / "plan.json").read_text(encoding="utf-8"))
    if game_running():
        raise RuntimeError("Close the game before installing a mod.")
    if backup.exists():
        if not replace:
            raise RuntimeError("A mod is already installed. Run `apmod mod restore` first.")
        restore_mod(install)
    for f in plan["files"]:
        target = root / f["path"]
        if not target.exists() or sha256_file(target) != f["sha256_original"]:
            raise RuntimeError(
                f"{f['path']} is not the file this mod was built from (game update or "
                "another mod?). Rebuild the mod."
            )
    tmp_backup = root / (BACKUP_DIR + ".tmp")
    if tmp_backup.exists():
        shutil.rmtree(tmp_backup)
    (tmp_backup / "files").mkdir(parents=True)
    for i, f in enumerate(plan["files"]):
        shutil.copyfile(root / f["path"], tmp_backup / "files" / str(i))
    index = {
        "mod": plan["mod"],
        "selection": plan.get("selection", {"mods": [plan["mod"]], "english": False}),
        "installed": datetime.datetime.now().isoformat(timespec="seconds"),
        "files": plan["files"],
    }
    (tmp_backup / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    os.replace(tmp_backup, backup)
    done = []
    try:
        for f in plan["files"]:
            _swap_in(stage_dir / f["path"], root / f["path"], f["sha256_new"])
            done.append(f)
    except Exception:
        for i, f in enumerate(plan["files"]):
            if f in done:
                _swap_in(backup / "files" / str(i), root / f["path"], f["sha256_original"])
        shutil.rmtree(backup)
        raise
    return plan


def restore_mod(install: GameInstall) -> tuple[list[str], list[str]]:
    root = install.root
    backup = root / BACKUP_DIR
    index_path = backup / "index.json"
    if not index_path.exists():
        raise RuntimeError("No installed mod to restore.")
    if game_running():
        raise RuntimeError("Close the game before restoring.")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    restored, skipped = [], []
    for i, f in enumerate(index["files"]):
        target = root / f["path"]
        current = sha256_file(target) if target.exists() else None
        if current == f["sha256_original"]:
            restored.append(f"{f['path']} (already original)")
        elif current == f["sha256_new"]:
            _swap_in(backup / "files" / str(i), target, f["sha256_original"])
            restored.append(f["path"])
        else:
            skipped.append(f["path"])  # replaced by an update or repair: leave it alone
    shutil.rmtree(backup)
    return restored, skipped


def launch(install: GameInstall) -> None:
    """Start the game with the arguments from the official launcher's own config.

    ShellExecute (os.startfile) detaches the game from this process and shows the
    Windows elevation prompt if the game asks for one."""
    config = install.root / "game-launcher-config.json"
    params = []
    if config.exists():
        params = json.loads(config.read_text(encoding="utf-8")).get("params", [])
    os.startfile(
        str(install.root / GAME_EXE), "open", subprocess.list2cmdline(params), str(install.root)
    )
