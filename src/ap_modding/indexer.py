"""Index the game's bundles (every UnityFS bundle inside every .r pack: offset, size, CAB
names, asset paths) and build the asset catalog from it. Incremental: packs already in the
index are skipped, so after a game update only the new packs are read.

The first run reads the whole client (about 10 minutes with several processes).
"""

from __future__ import annotations

import collections
import json
import multiprocessing
import os
import re
import struct
import sys
import time
import warnings
from multiprocessing import Pool
from pathlib import Path

from ap_modding.installation import GameInstall

PATH_RE = re.compile(rb"Assets/")
_unitypy = None


def bundle_spans(raw: bytes):
    """(offset, size, is_unityfs) of each bundle stored back to back in a pack."""
    pos = 0
    while pos < len(raw):
        if not raw.startswith(b"UnityFS\0", pos):
            yield pos, len(raw) - pos, False
            return
        p = pos + 8 + 4
        for _ in range(2):
            p = raw.index(b"\0", p) + 1
        size = struct.unpack_from(">q", raw, p)[0]
        yield pos, size, True
        pos += size


def paths_in(buf: bytes) -> list[str]:
    """Asset paths (length-prefixed "Assets/..." strings) in a serialized file."""
    found = set()
    for m in PATH_RE.finditer(buf):
        s = m.start()
        if s < 4:
            continue
        n = struct.unpack_from("<I", buf, s - 4)[0]
        if 7 < n < 512 and s + n <= len(buf):
            cand = buf[s : s + n]
            if all(32 <= c < 127 for c in cand):
                found.add(cand.decode())
    return sorted(found)


def _init(metadata: str) -> None:
    global _unitypy
    warnings.filterwarnings("ignore")
    from ap_modding.unity_access import configure_unitypy

    _unitypy, _ = configure_unitypy(Path(metadata))


def _scan(job: tuple[str, str, str, int, int]) -> list[dict]:
    # read_from: the original file (backup while patched); size/CRC come from the
    # current manifest and identify a replaced pack even when its filename stays the same.
    src, path, read_from, pack_size, pack_crc = job
    out = []
    try:
        raw = Path(read_from).read_bytes()
    except OSError as exc:
        return [
            {
                "src": src,
                "pack": Path(path).name,
                "pack_size": pack_size,
                "pack_crc": pack_crc,
                "error": str(exc),
            }
        ]
    for off, size, ok in bundle_spans(raw):
        rec = {
            "src": src,
            "pack": Path(path).name,
            "pack_size": pack_size,
            "pack_crc": pack_crc,
            "file_size": len(raw),  # the file as read: an update can replace it later
            "offset": off,
            "size": size,
        }
        if not ok:
            rec["error"] = "trailing non-UnityFS data"
            out.append(rec)
            continue
        try:
            env = _unitypy.load(raw[off : off + size])
            cabs, externals, paths = [], set(), set()
            for bf in env.files.values():
                for name, sf in getattr(bf, "files", {}).items():
                    cabs.append(name)
                    for ex in getattr(sf, "externals", []):
                        externals.add(ex.path.split("/")[-1].lower())
                    reader = getattr(sf, "reader", None)
                    if reader is not None and not name.endswith((".resS", ".resource")):
                        paths.update(paths_in(reader.bytes))
            types = collections.Counter(o.type.name for o in env.objects)
            rec.update(
                cabs=cabs, externals=sorted(externals), types=dict(types), container=sorted(paths)
            )
        except Exception as exc:  # an unreadable bundle is recorded, not fatal
            rec["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        out.append(rec)
    return out


def _manifest_pack_state(install: GameInstall) -> dict[str, tuple[tuple[int, int], frozenset]]:
    """Pack stem -> ((size, CRC), bundle layout), always from the original manifest."""
    from ap_modding.catalog import current_manifest
    from ap_modding.installer import original_path
    from ap_modding.yoo_manifest import Manifest

    path = current_manifest(install)
    manifest = Manifest.load(original_path(install, path))
    fingerprints = manifest.pack_fingerprints()
    layouts = manifest.pack_layouts()
    return {name: (fingerprints[name], layouts[name]) for name in fingerprints}


def pack_jobs(
    install: GameInstall,
    state: dict[str, tuple[tuple[int, int], frozenset]] | None = None,
) -> list[tuple[str, str, str, int, int]]:
    """(src, pack path, original path, manifest size, manifest CRC)."""
    from ap_modding.installer import original_path

    state = state or _manifest_pack_state(install)
    jobs = []
    for src, folder in (
        ("buildin", install.data_dir / "StreamingAssets/.res/default_package"),
        ("cache", install.data_dir / ".res/default_package/BundleFiles"),
    ):
        for path in sorted(folder.glob("*.r")):
            signature = state.get(path.stem)
            if signature is not None:  # old packs can remain on disk after an update
                (size, crc), _ = signature
                jobs.append((src, str(path), str(original_path(install, path)), size, crc))
    return jobs


def pack_file_sizes(install: GameInstall) -> dict[str, int]:
    """Pack stem -> the size of its original file (the backup copy while a mod is installed),
    from the folder listings (no file is opened, so this is quick enough for every check)."""
    from ap_modding.installer import BACKUP_DIR, original_path

    patched = (install.root / BACKUP_DIR / "index.json").exists()  # else: all are originals
    sizes = {}
    for folder in (
        install.data_dir / "StreamingAssets/.res/default_package",
        install.bundle_dir("default"),
    ):
        if not folder.is_dir():
            continue
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.endswith(".r") and entry.is_file():
                    path = Path(entry.path)
                    original = original_path(install, path) if patched else path
                    size = entry.stat().st_size if original == path else original.stat().st_size
                    sizes[path.stem] = size
    return sizes


def indexed_packs(index: Path) -> dict[str, dict]:
    """The signatures, bundle layouts and file sizes represented by each pack in an index."""
    found = {}
    if index.exists():
        with index.open(encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                name = Path(rec["pack"]).stem
                state = found.setdefault(
                    name,
                    {"signatures": set(), "legacy": False, "layout": set(), "file_sizes": set()},
                )
                if "file_size" in rec:
                    state["file_sizes"].add(rec["file_size"])
                if "pack_size" in rec and "pack_crc" in rec:
                    state["signatures"].add((rec["pack_size"], rec["pack_crc"]))
                else:
                    state["legacy"] = True
                if "offset" in rec and "size" in rec:
                    state["layout"].add((rec["offset"], rec["size"]))
    return found


def reconcile_index(
    index: Path,
    current: dict[str, tuple[tuple[int, int], frozenset]],
    sizes: dict[str, int] | None = None,
) -> set[str]:
    """Keep current packs, migrate legacy records, and remove changed/retired packs.

    Returns pack stems that need no scan. A legacy index can be migrated without reading
    game payloads when its complete bundle layout still matches the current manifest.
    `sizes` (pack_file_sizes): a pack is kept only while its file is the one that was read.
    An update can replace a pack under the same name, and right after one the file can still
    be the old one while the manifest is new: the game downloads it on its next start, and
    then it is read again. Records from before file sizes were kept count when the file has
    the size the manifest lists, and get it added.
    """
    indexed = indexed_packs(index)
    keep = set()
    migrate = set()
    add_size = set()
    for name, (signature, layout) in current.items():
        old = indexed.get(name)
        if old is None:
            continue
        if sizes is not None:
            if old["file_sizes"]:
                if old["file_sizes"] != {sizes.get(name)}:
                    continue
            elif sizes.get(name) != signature[0]:
                continue
            else:
                add_size.add(name)
        signatures = old["signatures"]
        if not old["legacy"] and signatures == {signature}:
            keep.add(name)
        elif old["legacy"] and not signatures and frozenset(old["layout"]) == layout:
            keep.add(name)
            migrate.add(name)
    if not index.exists():
        return keep
    add_size &= keep
    unchanged = set(indexed) == keep and not migrate and not add_size
    if unchanged:
        return keep
    temporary = index.with_suffix(index.suffix + ".tmp")
    with index.open(encoding="utf-8") as source, temporary.open("w", encoding="utf-8") as out:
        for line in source:
            rec = json.loads(line)
            name = Path(rec["pack"]).stem
            if name not in keep:
                continue
            if name in migrate:
                signature, _ = current[name]
                rec["pack_size"], rec["pack_crc"] = signature
            if name in add_size:
                rec["file_size"] = sizes[name]
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    temporary.replace(index)
    return keep


def index_game(install: GameInstall, index: Path, log=print, workers: int = 0) -> int:
    """Add every pack not yet in the index; returns the number of packs read. Uses all but
    two of the processor's threads unless `workers` says otherwise."""
    import os

    workers = workers or max(4, (os.cpu_count() or 8) - 2)
    current = _manifest_pack_state(install)
    done = reconcile_index(index, current, pack_file_sizes(install))
    jobs = [j for j in pack_jobs(install, current) if Path(j[1]).stem not in done]
    if not jobs:
        return 0
    index.parent.mkdir(parents=True, exist_ok=True)
    windowless = Path(sys.executable).with_name("pythonw.exe")
    # workers without console windows; not inside a venv (its pythonw is only a launcher)
    if windowless.exists() and sys.prefix == sys.base_prefix:
        multiprocessing.set_executable(str(windowless))
    metadata = str(install.data_dir / "il2cpp_data" / "Metadata" / "global-metadata.dat")
    start, last = time.time(), 0.0
    with (
        index.open("a", encoding="utf-8") as fh,
        Pool(workers, initializer=_init, initargs=(metadata,)) as pool,
    ):
        for n, recs in enumerate(pool.imap_unordered(_scan, jobs, chunksize=2), 1):
            for rec in recs:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if time.time() - last > 2 or n == len(jobs):
                last = time.time()
                percent = n * 100 // len(jobs)
                if n < max(20, len(jobs) // 50):  # too early for a time estimate
                    log(f"Step 1 of 2: reading the game files: {percent}%")
                else:
                    eta = (time.time() - start) / n * (len(jobs) - n)
                    minutes = max(1, round(eta / 60))
                    left = f"about {minutes} min left"
                    log(f"Step 1 of 2: reading the game files: {percent}% ({left})")
    return len(jobs)


def catalog_current(install: GameInstall, catalog_path: Path) -> bool:
    """True when the catalog describes exactly the packs the game has today: none missing
    (new in an update), none left over (removed or replaced by an update) and each one read
    from the file that is there now (an update can replace a pack under the same name, and
    the game can download it after the catalog was made)."""
    import sqlite3

    from ap_modding.catalog import current_manifest
    from ap_modding.yoo_manifest import Manifest

    if not catalog_path.exists():
        return False
    from ap_modding.installer import original_path

    manifest = Manifest.load(original_path(install, current_manifest(install)))
    live = manifest.pack_fingerprints()
    try:
        db = sqlite3.connect(f"file:{catalog_path}?mode=ro", uri=True)
        try:
            known = {name: (size, crc) for name, size, crc in db.execute("SELECT * FROM pack")}
            files = dict(db.execute("SELECT name, size FROM packfile"))
        finally:
            db.close()
    except sqlite3.DatabaseError:  # empty, damaged, or made before file sizes were kept
        return False
    sizes = pack_file_sizes(install)  # also: which packs are on disk
    expected = {name: signature for name, signature in live.items() if name in sizes}
    return known == expected and files == {name: sizes[name] for name in expected}
