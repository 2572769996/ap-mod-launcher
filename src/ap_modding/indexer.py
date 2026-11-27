"""Index the game's bundles (every UnityFS bundle inside every .r pack: offset, size, CAB
names, asset paths) and build the asset catalog from it. Incremental: packs already in the
index are skipped, so after a game update only the new packs are read.

The first run reads the whole client (about 10 minutes with several processes).
"""

from __future__ import annotations

import collections
import json
import multiprocessing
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


def _scan(job: tuple[str, str, str]) -> list[dict]:
    src, path, read_from = job  # read_from: the original file (backup while patched)
    out = []
    try:
        raw = Path(read_from).read_bytes()
    except OSError as exc:
        return [{"src": src, "pack": Path(path).name, "error": str(exc)}]
    for off, size, ok in bundle_spans(raw):
        rec = {"src": src, "pack": Path(path).name, "offset": off, "size": size}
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


def pack_jobs(install: GameInstall) -> list[tuple[str, str, str]]:
    """(src, pack path, path to read). Packs are read from their original copy while a
    patch is installed, so the catalog always describes the original files."""
    from ap_modding.installer import original_path

    jobs = []
    for src, folder in (
        ("buildin", install.data_dir / "StreamingAssets/.res/default_package"),
        ("cache", install.data_dir / ".res/default_package/BundleFiles"),
    ):
        jobs += [(src, str(p), str(original_path(install, p))) for p in sorted(folder.glob("*.r"))]
    return jobs


def indexed_packs(index: Path) -> set[str]:
    done = set()
    if index.exists():
        with index.open(encoding="utf-8") as fh:
            for line in fh:
                done.add(json.loads(line)["pack"])
    return done


def index_game(install: GameInstall, index: Path, log=print, workers: int = 0) -> int:
    """Add every pack not yet in the index; returns the number of packs read. Uses all but
    two of the processor's threads unless `workers` says otherwise."""
    import os

    workers = workers or max(4, (os.cpu_count() or 8) - 2)
    done = indexed_packs(index)
    jobs = [j for j in pack_jobs(install) if Path(j[1]).name not in done]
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
    (new in an update) and none left over (removed or replaced by an update)."""
    import sqlite3

    from ap_modding.catalog import current_manifest
    from ap_modding.yoo_manifest import Manifest

    if not catalog_path.exists():
        return False
    live = set(Manifest.load(current_manifest(install)).pack_names())
    try:
        db = sqlite3.connect(f"file:{catalog_path}?mode=ro", uri=True)
        try:
            known = {Path(p).stem for (p,) in db.execute("SELECT DISTINCT pack FROM bundle")}
        finally:
            db.close()
    except sqlite3.DatabaseError:  # empty or damaged (e.g. an interrupted first start)
        return False
    on_disk = {Path(p).stem for _, p, _ in pack_jobs(install)}
    return known == (live & on_disk)
