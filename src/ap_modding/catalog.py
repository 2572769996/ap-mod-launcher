"""Asset catalog: maps asset paths and CAB names to bundles inside pack files.

Built from a bundle index (JSONL, one record per bundle) and filtered to the
packs listed in the client's current manifest, so stale base-install copies
are never used.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ap_modding.installation import GameInstall
from ap_modding.installer import original_path
from ap_modding.yoo_manifest import Manifest

SCHEMA = """
CREATE TABLE bundle (id INTEGER PRIMARY KEY, src TEXT, pack TEXT, offset INTEGER, size INTEGER);
CREATE TABLE path (path TEXT, bundle INTEGER);
CREATE TABLE cab (cab TEXT PRIMARY KEY, bundle INTEGER);
CREATE TABLE pack (name TEXT PRIMARY KEY, size INTEGER, crc INTEGER);
CREATE TABLE packfile (name TEXT PRIMARY KEY, size INTEGER);
CREATE INDEX path_path ON path(path);
"""


@dataclass(frozen=True)
class BundleRef:
    src: str
    pack: str
    offset: int
    size: int

    def file(self, install: GameInstall) -> Path:
        if self.src == "cache":
            return install.bundle_dir("default") / self.pack
        return install.data_dir / "StreamingAssets" / ".res" / "default_package" / self.pack

    def read(self, install: GameInstall) -> bytes:
        """The original bundle bytes (from the backup if a mod replaced this pack)."""
        with original_path(install, self.file(install)).open("rb") as handle:
            handle.seek(self.offset)
            return handle.read(self.size)


def current_manifest(install: GameInstall) -> Path:
    manifests = install.manifests("default")
    if not manifests:
        raise FileNotFoundError("no default_package manifest in the client cache")
    return manifests[-1]


def build(index_jsonl: Path, install: GameInstall, out: Path) -> dict[str, int]:
    manifest_path = original_path(install, current_manifest(install))
    live = Manifest.load(manifest_path).pack_fingerprints()
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    kept = skipped = 0
    with index_jsonl.open(encoding="utf-8") as handle:
        for line in handle:
            rec = json.loads(line)
            name = Path(rec["pack"]).stem
            if name not in live:
                skipped += 1
                continue
            signature = (rec.get("pack_size"), rec.get("pack_crc"))
            if None not in signature and signature != live[name]:
                skipped += 1
                continue
            db.execute("INSERT OR IGNORE INTO pack VALUES (?, ?, ?)", (name, *live[name]))
            if "file_size" in rec:  # the file as read (indexer.catalog_current compares it)
                db.execute("INSERT OR IGNORE INTO packfile VALUES (?, ?)", (name, rec["file_size"]))
            if "error" in rec:
                skipped += 1
                continue
            cur = db.execute(
                "INSERT INTO bundle (src, pack, offset, size) VALUES (?, ?, ?, ?)",
                (rec["src"], rec["pack"], rec["offset"], rec["size"]),
            )
            bid = cur.lastrowid
            db.executemany("INSERT INTO path VALUES (?, ?)", [(p, bid) for p in rec["container"]])
            db.executemany(
                "INSERT OR REPLACE INTO cab VALUES (?, ?)", [(c.lower(), bid) for c in rec["cabs"]]
            )
            kept += 1
    db.commit()
    db.close()
    tmp.replace(out)
    return {"bundles": kept, "skipped": skipped}


class Catalog:
    def __init__(self, db_path: Path):
        # sqlite would create an empty file for a missing catalog, which then looks built
        db_path = Path(db_path)
        if not db_path.is_file() or db_path.stat().st_size == 0:
            raise FileNotFoundError(
                "The game files have not been read yet: let the launcher's first start finish."
            )
        self.db = sqlite3.connect(db_path)

    def _ref(self, bundle_id: int) -> BundleRef:
        row = self.db.execute(
            "SELECT src, pack, offset, size FROM bundle WHERE id = ?", (bundle_id,)
        ).fetchone()
        return BundleRef(*row)

    def by_path(self, asset_path: str) -> BundleRef:
        row = self.db.execute("SELECT bundle FROM path WHERE path = ?", (asset_path,)).fetchone()
        if row is None:
            raise KeyError(asset_path)
        return self._ref(row[0])

    def all_by_path(self, asset_path: str) -> list[BundleRef]:
        """Every bundle whose serialized data mentions the path (owner and referrers)."""
        rows = self.db.execute("SELECT bundle FROM path WHERE path = ?", (asset_path,)).fetchall()
        return [self._ref(r[0]) for r in rows]

    def by_cab(self, cab: str) -> BundleRef:
        row = self.db.execute("SELECT bundle FROM cab WHERE cab = ?", (cab.lower(),)).fetchone()
        if row is None:
            raise KeyError(cab)
        return self._ref(row[0])

    def search(self, pattern: str, limit: int = 200) -> list[str]:
        rows = self.db.execute(
            "SELECT path FROM path WHERE path LIKE ? ORDER BY path LIMIT ?", (pattern, limit)
        )
        return [r[0] for r in rows]
