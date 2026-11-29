from pathlib import Path
from types import SimpleNamespace

from ap_modding.catalog import BundleRef
from ap_modding.installation import GameInstall
from ap_modding.selection import (
    _load_model_cache,
    _model_source_key,
    _save_model_cache,
)


def test_model_cache_is_per_edit_and_invalidated_by_its_own_file(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "mesh.npz").write_bytes(b"first-v1")
    (second / "mesh.npz").write_bytes(b"second-v1")
    mod = {"parts": [], "edits": [{"file": "mesh.npz"}]}
    a = SimpleNamespace(dir=first, mod=mod)
    b = SimpleNamespace(dir=second, mod=mod)
    a_before, b_before = _model_source_key(a), _model_source_key(b)

    (first / "mesh.npz").write_bytes(b"first-v2")

    assert _model_source_key(a) != a_before
    assert _model_source_key(b) == b_before


def test_model_cache_checks_the_original_game_bundle(tmp_path: Path):
    install = GameInstall(tmp_path)
    pack = install.data_dir / "StreamingAssets" / ".res" / "default_package" / "pack.r"
    pack.parent.mkdir(parents=True)
    pack.write_bytes(b"xORIGINALy")
    ref = BundleRef("buildin", "pack.r", 1, 8)
    slot = tmp_path / "cache"

    _save_model_cache(install, slot, "source-key", {ref: b"rebuilt"})
    assert _load_model_cache(install, slot, "source-key") == {ref: b"rebuilt"}
    assert _load_model_cache(install, slot, "different-source") is None

    pack.write_bytes(b"xUPDATED!y")
    assert _load_model_cache(install, slot, "source-key") is None

