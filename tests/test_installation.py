from __future__ import annotations

from pathlib import Path

import pytest

from ap_modding.installation import GameInstall


def make_install(root: Path) -> None:
    for filename in ("AzurPromiliaJP.exe", "GameAssembly.dll", "UnityPlayer.dll"):
        (root / filename).touch()
    metadata = root / "AzurPromiliaJP_Data" / "il2cpp_data" / "Metadata"
    metadata.mkdir(parents=True)
    (metadata / "global-metadata.dat").touch()
    resources = root / "AzurPromiliaJP_Data" / ".res"
    for package in (
        "default_package",
        "static_package",
        "raw_base_package",
        "raw_streaming_package",
        "raw_nostreaming_package",
    ):
        package_root = resources / package
        (package_root / "BundleFiles").mkdir(parents=True)
        (package_root / "ManifestFiles").mkdir()


def test_discovers_valid_install(tmp_path: Path) -> None:
    make_install(tmp_path)
    install = GameInstall.discover(tmp_path)
    assert install.root == tmp_path.resolve()
    assert install.metadata_path.name == "global-metadata.dat"
    assert install.bundles("default") == []


def test_rejects_incomplete_install(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="installation is incomplete"):
        GameInstall.discover(tmp_path)


def test_rejects_unknown_package(tmp_path: Path) -> None:
    make_install(tmp_path)
    install = GameInstall.discover(tmp_path)
    with pytest.raises(ValueError, match="unsupported package"):
        install.bundle_dir("optional")

