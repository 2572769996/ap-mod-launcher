from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from ap_modding.installer import BACKUP_DIR, original_path


def test_original_path_reads_the_backup_while_a_mod_is_installed(tmp_path: Path) -> None:
    install = SimpleNamespace(root=tmp_path)
    pack = tmp_path / "Data" / "pack.r"
    other = tmp_path / "Data" / "other.r"
    pack.parent.mkdir()
    pack.write_bytes(b"patched")
    other.write_bytes(b"untouched")
    assert original_path(install, pack) == pack  # nothing installed

    backup = tmp_path / BACKUP_DIR
    (backup / "files").mkdir(parents=True)
    (backup / "files" / "0").write_bytes(b"original")
    index = {"files": [{"path": "Data/pack.r"}]}
    (backup / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert original_path(install, pack).read_bytes() == b"original"
    assert original_path(install, other) == other

    (backup / "index.json").unlink()  # restored: the live file is the original again
    assert original_path(install, pack) == pack
