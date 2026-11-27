"""Optional English layer: the community English patch (translations by acedus and phist_,
asset-replacer approach by acedus), ported from its Rust patcher (repack.rs) so it can be
toggled together with model mods.

- The game's text lives in one VStringPool file in raw_base_package (an MMap container:
  AES-wrapped key block, then a per-4 KB XOR stream). The pool is decrypted, every string
  that has a translation is replaced (strings may change length: the offset table and
  records are rebuilt), re-encrypted with the file's own key block, and the raw_base
  catalog entry is updated.
- A few UI texts live in one prebuilt Unity pack (static/files.txt), swapped whole. The
  default catalog's checksums for it are updated when its bundle layout is unchanged.
Data files are read from the extracted patch folder (workspace/english by default).
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import numpy as np

from ap_modding.catalog import current_manifest
from ap_modding.installation import GameInstall
from ap_modding.installer import original_path
from ap_modding.mmap_container import decode_mmap_bytes, xor_mmap_in_place
from ap_modding.yoo_manifest import Manifest

NULL_LEN = 0xFFFFFFFF
OWNER = "English"


class StringPool:
    """VStringHashWR pool over a decrypted payload (offsets are file offsets, base = DATA)."""

    def __init__(self, data: bytes, base: int):
        self.data, self.base = data, base
        a_total, a_start, bucket_start, node_start, n_buckets, n = struct.unpack_from(
            "<6i", data, 0
        )
        if (
            a_start != base
            or bucket_start != base + 24
            or node_start != bucket_start + 4 * n_buckets
        ):
            raise ValueError("string pool: section A header mismatch")
        self.b_bin = a_total
        b_total, b_start, off_start, data_start, count = struct.unpack_from("<5i", data, a_total)
        if (
            b_start != a_total + base
            or off_start != b_start + 20
            or data_start != off_start + 4 * count
            or count != n
            or a_total + b_total != len(data)
        ):
            raise ValueError("string pool: section B header mismatch")
        self.b_start, self.off_start, self.data_start, self.n = b_start, off_start, data_start, n
        offs = np.frombuffer(data, "<i4", n, off_start - base).astype(np.int64) - base
        u8 = np.frombuffer(data, np.uint8)
        self.pos = offs
        self.lens = (
            u8[offs].astype(np.uint32)
            | u8[offs + 1].astype(np.uint32) << 8
            | u8[offs + 2].astype(np.uint32) << 16
            | u8[offs + 3].astype(np.uint32) << 24
        )

    def raw(self, i: int) -> bytes:
        n = int(self.lens[i])
        if n == NULL_LEN:
            return b""
        p = int(self.pos[i]) + 4
        return self.data[p : p + n]

    def rebuild(self, edits: dict[int, bytes]) -> bytes:
        """Pool with strings replaced by index; section A (hash table) is kept verbatim."""
        records = []
        for i in range(self.n):
            p, n = int(self.pos[i]), int(self.lens[i])
            if n == NULL_LEN:
                records.append(self.data[p : p + 4])
            elif i in edits and edits[i] != self.data[p + 4 : p + 4 + n]:
                records.append(struct.pack("<I", len(edits[i])) + edits[i])
            else:
                records.append(self.data[p : p + 4 + n])
        sizes = np.array([len(r) for r in records], dtype=np.int64)
        total = int(sizes.sum())
        b_total = (self.data_start - self.b_start) + total
        if self.b_start + b_total > 0x7FFFFFFF:
            raise ValueError("rebuilt pool exceeds the int32 offset range")
        offsets = self.data_start + np.concatenate([[0], np.cumsum(sizes)[:-1]])
        header = struct.pack("<5i", b_total, self.b_start, self.off_start, self.data_start, self.n)
        return b"".join(
            [self.data[: self.b_bin], header, offsets.astype("<i4").tobytes(), *records]
        )


def load_translation(path: Path) -> dict[bytes, bytes]:
    table = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            jp, en = entry.get("jp", ""), entry.get("en", "")
            if en and en != jp:
                table[jp.encode()] = en.encode()
    return table


def apply_english(install: GameInstall, english_dir: Path, patch, log=print) -> dict:
    english_dir = Path(english_dir)
    pool_path = find_pool(install, english_dir)
    if pool_path is None:
        raise RuntimeError("The game's text file was not found (unknown game version).")
    pool_bytes = original_path(install, pool_path).read_bytes()
    decoded = decode_mmap_bytes(pool_bytes)
    base = decoded.content_start
    plain = bytes(decoded.content)
    pool = StringPool(plain, base)
    table = load_translation(english_dir / "strings.translatable.jsonl")
    edits = {}
    for i in range(pool.n):
        raw = pool.raw(i)
        if raw and raw in table:
            edits[i] = table[raw]
    new_plain = pool.rebuild(edits)
    StringPool(new_plain, base)  # must parse again
    buf = bytearray(pool_bytes[:base]) + bytearray(new_plain)
    xor_mmap_in_place(buf, base, decoded_key(pool_bytes))
    raw_manifest = current_manifest_for(install, "raw-base")
    patch.splice(raw_manifest, pool_path, {0: bytes(buf)}, owner=OWNER)
    log(f"English: {len(edits)} of {pool.n} game strings translated")
    # prebuilt UI pack(s)
    swapped = 0
    files_txt = english_dir / "files.txt"
    for line in files_txt.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        under, name = line.strip().split("\t")
        target = install.data_dir / under
        if not target.exists():
            log(f"English: skipped {name} (not in this client)")
            continue
        if not (english_dir / name).exists():
            log(f"English: skipped {name} (not included)")
            continue
        new = (english_dir / name).read_bytes()
        if not _swap_with_catalog(install, patch, target, new):
            patch.replace(target, new, owner=OWNER)
        swapped += 1
    log(f"English: {swapped} UI file(s) replaced")
    return {"strings": len(edits), "ui_files": swapped}


def decoded_key(container: bytes) -> bytes:
    """The 4 KB XOR key of an MMap container (re-derived from its header)."""
    from ap_modding.mmap_container import _read_key_blob

    return _read_key_blob(container)[1]


def current_manifest_for(install: GameInstall, package: str) -> Path:
    manifests = install.manifests(package)
    if not manifests:
        raise FileNotFoundError(f"no {package} catalog in the client cache")
    return manifests[-1]


def _swap_with_catalog(install: GameInstall, patch, target: Path, new: bytes) -> bool:
    """Swap a whole pack and keep its catalog checksums true when the layout matches."""
    if "default_package" not in target.as_posix():
        return False
    manifest_path = current_manifest(install)
    parsed = Manifest.parse(patch.manifest(manifest_path))
    try:
        rows = parsed.bundles_in_pack(parsed.pack_index(target.stem))
    except KeyError:
        return False
    if sum(size for _, size, _ in rows) != len(new):
        return False
    if any(not new.startswith(b"UnityFS\0", off) for off, _, _ in rows):
        return False
    replacements = {off: new[off : off + size] for off, size, _ in rows}
    patch.splice(manifest_path, target, replacements, owner=OWNER)
    return True


def find_pool(install: GameInstall, english_dir: Path) -> Path | None:
    """The pack that holds the game's text today. Game updates move the text into a new
    pack (the old one can stay on disk), so the current raw_base catalog decides: the pack
    the translation was made for if it is still listed, else the listed pack that reads as
    the text pool. The translation matches lines by their Japanese text, so it fits a new
    game version too; lines new in an update stay Japanese. Cached until the catalog
    changes (decoding 130 MB is slow)."""
    english_dir = Path(english_dir)
    manifest = current_manifest_for(install, "raw-base")
    folder = install.bundle_dir("raw-base")
    live = set(Manifest.load(manifest).pack_names())
    stamp = [manifest.name, manifest.stat().st_size, manifest.stat().st_mtime_ns]
    cache = english_dir / ".text-pack.json"
    try:
        known = json.loads(cache.read_text(encoding="utf-8"))
        if known["stamp"] == stamp:
            return folder / known["pack"] if known["pack"] else None
    except (OSError, ValueError, KeyError):
        pass
    preferred = []
    payload = next(english_dir.glob("client-*.json"), None)
    if payload is not None:
        files = json.loads(payload.read_text(encoding="utf-8"))["files"]
        preferred = [Path(f).stem for f in files if f.endswith(".r") and "raw_base" in f]
    candidates = [folder / f"{s}.r" for s in preferred if s in live]
    others = [folder / f"{s}.r" for s in live if s not in preferred]
    others = sorted((f for f in others if f.exists()), key=lambda f: -f.stat().st_size)
    found = None
    for path in candidates + others:
        if not path.exists() or path.stat().st_size < 10_000_000:
            continue
        try:
            data = original_path(install, path).read_bytes()
            decoded = decode_mmap_bytes(data)
            StringPool(bytes(decoded.content), decoded.content_start)
        except Exception:  # not the text pool
            continue
        found = path
        break
    try:
        cache.write_text(
            json.dumps({"stamp": stamp, "pack": found.name if found else ""}), encoding="utf-8"
        )
    except OSError:
        pass
    return found


def matches(install: GameInstall, english_dir: Path) -> bool:
    """Can the translation be applied to this game version (its text pack is found)?"""
    try:
        return find_pool(install, english_dir) is not None
    except (OSError, ValueError, KeyError):
        return False


def available(english_dir: Path) -> bool:
    english_dir = Path(english_dir)
    return (english_dir / "strings.translatable.jsonl").exists() and any(
        english_dir.glob("client-*.json")
    )


def credits(english_dir: Path) -> str:
    readme = Path(english_dir) / "README.md"
    if not readme.exists():
        return ""
    text = readme.read_text(encoding="utf-8")
    match = re.search(r"## Credits\s+(.*?)\n## ", text, re.S)
    return match.group(1).strip() if match else ""
