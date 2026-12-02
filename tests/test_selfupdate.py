import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from ap_modding import selfupdate
from ap_modding.selfupdate import UpdateError


def _entry(path: str, data: bytes) -> dict:
    return {"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def test_versions_compare_as_numbers():
    assert selfupdate.version_key("v0.9.10") > selfupdate.version_key("0.9.9")
    assert selfupdate.version_key("0.9.21") == (0, 9, 21)
    assert selfupdate.version_key("1.2") is None


def test_plan_lists_changed_and_retired_files_and_when_the_runtimes_changed():
    old = {
        "a.txt": _entry("a.txt", b"a"),
        "b.txt": _entry("b.txt", b"b"),
        "python/x.dll": _entry("python/x.dll", b"x"),
    }
    new = {
        "schema": 1,
        "version": "0.9.30",
        "files": [_entry("a.txt", b"a"), _entry("c.txt", b"c"), _entry("python/x.dll", b"x")],
    }
    plan = selfupdate.plan_update(old, new)
    assert [e["path"] for e in plan["files"]] == ["c.txt"]
    assert plan["obsolete"] == ["b.txt"] and not plan["full"]
    new["files"][2] = _entry("python/x.dll", b"y")  # Python changed: the full zip
    assert selfupdate.plan_update(old, new)["full"]


@pytest.mark.parametrize(
    "path", ["../x", "/abs", "C:/x", "workspace/mods/a", ".ap-update/x", "a//b", "x/./y"]
)
def test_unsafe_paths_are_refused(path):
    with pytest.raises(UpdateError, match="unsafe"):
        selfupdate.plan_update({}, {"schema": 1, "files": [_entry(path, b"x")]})


def test_a_file_renamed_only_in_case_is_not_retired():
    old = {"Readme.txt": _entry("Readme.txt", b"a")}
    plan = selfupdate.plan_update(old, {"schema": 1, "files": [_entry("README.txt", b"a")]})
    assert [e["path"] for e in plan["files"]] == ["README.txt"] and plan["obsolete"] == []


def test_a_path_listed_twice_is_refused():
    files = [_entry("a.txt", b"1"), _entry("A.txt", b"2")]
    with pytest.raises(UpdateError, match="twice"):
        selfupdate.plan_update({}, {"schema": 1, "files": files})


def _asset(name: str, url: str, size: int) -> dict:
    return {"name": name, "browser_download_url": url, "size": size}


class Published:
    """A fake GitHub: the latest release, its file list and its two packages."""

    def __init__(self, tmp_path: Path, version: str, files: dict[str, bytes], corrupt=None):
        self.version, self.name = version, f"AP-Mod-Launcher-{version}"
        listing = {
            "schema": 1,
            "version": version,
            "files": [_entry(p, d) for p, d in files.items()],
        }
        self.listing = json.dumps(listing).encode()
        self.assets = {}
        for package, keep in (
            (f"{self.name}.zip", lambda p: True),
            (f"{self.name}-update.zip", lambda p: not p.startswith(selfupdate.RUNTIMES)),
        ):
            path = tmp_path / package
            with zipfile.ZipFile(path, "w") as zf:
                for p, data in files.items():
                    if keep(p):
                        zf.writestr(f"{self.name}/{p}", data if p != corrupt else b"broken")
            self.assets[package] = path
        self.downloaded = []

    def get(self, url: str, limit: int) -> bytes:
        if url == selfupdate.LATEST:
            assets = [
                _asset(n, f"https://example/{n}", p.stat().st_size) for n, p in self.assets.items()
            ]
            assets.append(_asset(f"{self.name}-release.json", "https://example/list", 1))
            release = {"tag_name": f"v{self.version}", "assets": assets, "html_url": "page"}
            return json.dumps(release).encode()
        assert url == "https://example/list"
        return self.listing

    def download(self, url: str, target: Path, size: int, log=print) -> None:
        name = url.rsplit("/", 1)[1]
        self.downloaded.append(name)
        shutil.copyfile(self.assets[name], target)


def _installed(root: Path, files: dict[str, bytes]) -> Path:
    """An installed release: the files and their list."""
    listing = {"schema": 1, "version": "0.9.21", "files": [_entry(p, d) for p, d in files.items()]}
    root.mkdir(parents=True)
    for path, data in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    (root / "release.json").write_text(json.dumps(listing), encoding="utf-8")
    return root


def _prepare(root: Path, published: Published) -> dict:
    return selfupdate.prepare(
        root, "0.9.21", log=lambda _: None, get=published.get, download=published.download
    )


def test_prepare_stages_only_the_changed_files_from_the_update_zip(tmp_path: Path):
    root = _installed(tmp_path / "app", {"a.txt": b"old", "b.txt": b"b", "python/x": b"x"})
    published = Published(tmp_path, "0.9.99", {"a.txt": b"new", "c.txt": b"c", "python/x": b"x"})
    assert _prepare(root, published) == {"ready": True, "version": "0.9.99", "files": 2}
    assert published.downloaded == ["AP-Mod-Launcher-0.9.99-update.zip"]
    stage = root / selfupdate.STAGE
    assert (stage / "files" / "a.txt").read_bytes() == b"new"
    assert (stage / "files" / "c.txt").read_bytes() == b"c"
    plan = json.loads((stage / "plan.json").read_text(encoding="utf-8"))
    assert [e["path"] for e in plan["files"]] == ["a.txt", "c.txt"]
    assert plan["obsolete"] == ["b.txt"] and plan["version"] == "0.9.99"
    assert json.loads((stage / "release.json").read_text(encoding="utf-8"))["version"] == "0.9.99"
    assert not (stage / "download.zip").exists()
    assert (root / "a.txt").read_bytes() == b"old"  # the program itself is not touched here


def test_prepare_takes_the_full_zip_when_python_changed(tmp_path: Path):
    root = _installed(tmp_path / "app", {"a.txt": b"a", "python/x": b"x"})
    published = Published(tmp_path, "0.9.99", {"a.txt": b"a", "python/x": b"y"})
    _prepare(root, published)
    assert published.downloaded == ["AP-Mod-Launcher-0.9.99.zip"]


def test_a_file_missing_from_the_install_comes_again(tmp_path: Path):
    root = _installed(tmp_path / "app", {"a.txt": b"a", "b.txt": b"b", "python/x": b"x"})
    (root / "b.txt").unlink()
    (root / "python/x").unlink()
    published = Published(tmp_path, "0.9.99", {"a.txt": b"a", "b.txt": b"b", "python/x": b"x"})
    assert _prepare(root, published)["files"] == 2
    assert published.downloaded == ["AP-Mod-Launcher-0.9.99.zip"]  # python/ is only in there


def test_a_package_that_fails_its_checksum_leaves_nothing_to_apply(tmp_path: Path):
    root = _installed(tmp_path / "app", {"a.txt": b"old"})
    published = Published(tmp_path, "0.9.99", {"a.txt": b"new"}, corrupt="a.txt")
    with pytest.raises(UpdateError, match="checksum"):
        _prepare(root, published)
    assert not (root / selfupdate.STAGE).exists()
    assert (root / "a.txt").read_bytes() == b"old"


def test_prepare_needs_a_newer_release_and_an_installed_one(tmp_path: Path):
    root = _installed(tmp_path / "app", {"a.txt": b"a"})
    (tmp_path / "older").mkdir()
    older = Published(tmp_path / "older", "0.9.20", {"a.txt": b"x"})
    assert _prepare(root, older) == {"ready": False, "version": "0.9.21"}
    assert older.downloaded == []
    with pytest.raises(UpdateError, match="not an installed release"):
        _prepare(tmp_path / "older", older)


def test_check_reports_a_newer_release_and_whether_this_copy_can_take_it(tmp_path: Path):
    published = Published(tmp_path, "0.9.99", {"a.txt": b"a"})
    root = _installed(tmp_path / "app", {"a.txt": b"a"})
    assert (tmp_path / "release.json").exists() is False
    assert selfupdate.check(root, "0.9.21", get=published.get)["installable"] is True
    assert selfupdate.check(tmp_path, "0.9.21", get=published.get)["installable"] is False
    assert selfupdate.check(root, "0.9.99", get=published.get)["available"] is False
