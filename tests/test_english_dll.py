import base64
import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from ap_modding import english_dll
from ap_modding.english_dll import Release, ReleaseError

DATA = Path(__file__).parent / "data"
SIGNED = (DATA / "english_dll_release_23.json").read_text(encoding="utf-8")
PAYLOAD = json.loads(base64.b64decode(json.loads(SIGNED)["payload"]))
CACHE = Path(__file__).resolve().parents[1] / "dist" / "cache" / "english-dll"
CACHED_PACKAGE = CACHE / f"{PAYLOAD['sha256']}.zip"  # build_release.py keeps it there


def _now() -> int:  # while release 23 was current
    return PAYLOAD["published_utc"] + 3600


def test_release_23_verifies_with_the_pinned_key():
    info = english_dll.read_release(SIGNED, allow_expired=False, now=_now())
    assert info == PAYLOAD
    assert info["release_version"] == 23
    assert info["dll_sha256"].startswith("a9738cc10aee")


def test_an_expired_release_is_refused_as_update_but_kept_on_this_pc():
    later = PAYLOAD["expires_utc"] + 1
    with pytest.raises(ReleaseError, match="expired"):
        english_dll.read_release(SIGNED, allow_expired=False, now=later)
    assert english_dll.read_release(SIGNED, allow_expired=True, now=later)["release_version"] == 23


def test_changed_releases_and_other_keys_are_refused():
    envelope = json.loads(SIGNED)
    changed = {**PAYLOAD, "release_version": 99}
    forged = {**envelope, "payload": base64.b64encode(json.dumps(changed).encode()).decode()}
    with pytest.raises(ReleaseError, match="changed"):
        english_dll.read_release(json.dumps(forged), allow_expired=True, now=_now())
    other_key = {**envelope, "key_id": "0" * 64}
    with pytest.raises(ReleaseError, match="untrusted"):
        english_dll.read_release(json.dumps(other_key), allow_expired=True, now=_now())
    short = {**envelope, "signature": base64.b64encode(b"x" * 256).decode()}
    with pytest.raises(ReleaseError, match="signature is invalid"):
        english_dll.read_release(json.dumps(short), allow_expired=True, now=_now())
    trust = {**english_dll.load_trust(), "modulus": base64.b64encode(b"\x01" * 512).decode()}
    with pytest.raises(ReleaseError, match="key is invalid"):
        english_dll.read_release(SIGNED, trust, allow_expired=True, now=_now())
    for broken in ("", "[]", "{", json.dumps({**envelope, "payload": "not base64!"})):
        with pytest.raises(ReleaseError):
            english_dll.read_release(broken, allow_expired=True, now=_now())


@pytest.mark.parametrize(
    "change",
    [
        {"application": "other"},
        {"protocol": 3},
        {"release_version": 0},
        {"release_version": True},
        {"published_utc": PAYLOAD["published_utc"] + 10**7},  # from the future
        {"expires_utc": PAYLOAD["published_utc"] + 91 * 86400},  # longer than 90 days
        {"expires_utc": PAYLOAD["published_utc"]},
        {"created_utc": PAYLOAD["published_utc"] + 301},
        {"size": 0},
        {"size": 64 * 1024 * 1024 + 1},
        {"size": "20213068"},
        {"revision": "5bad1f9"},
        {"sha256": PAYLOAD["sha256"].upper()},
        {"dll_sha256": None},
        {"download_url": "https://example.com/azur-en-patch-standalone.zip"},
        {"download_url": PAYLOAD["download_url"].replace("https", "http")},
    ],
)
def test_release_field_rules(change):
    english_dll.validate_fields(PAYLOAD, 1, False, now=_now())  # the original passes
    with pytest.raises(ReleaseError):
        english_dll.validate_fields({**PAYLOAD, **change}, 1, False, now=_now())


def test_minimum_release_of_the_trust_is_kept():
    with pytest.raises(ReleaseError, match="minimum"):
        english_dll.validate_fields(PAYLOAD, 24, False, now=_now())


# ------------------------------------------------------------------ packages
def _package(folder: Path, dll: bytes = b"patch", loader: bytes = b"loader", created=None):
    """A package like theirs (package.json listing the files) and a release naming it."""
    files = {english_dll.DLL: dll, english_dll.LOADER: loader, "LICENSE": b"AGPL"}
    listing = {
        "application": "azur-en-patch-standalone-v1",
        "created_utc": PAYLOAD["created_utc"] if created is None else created,
        "files": [{"path": p, "sha256": hashlib.sha256(d).hexdigest()} for p, d in files.items()],
    }
    folder.mkdir(parents=True, exist_ok=True)
    package = folder / "package.zip"
    with zipfile.ZipFile(package, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("package.json", json.dumps(listing))
    data = package.read_bytes()
    info = {
        **PAYLOAD,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "dll_sha256": hashlib.sha256(dll).hexdigest(),
    }
    return Release("", info, package), hashlib.sha256(loader).hexdigest()


def test_prepare_unpacks_only_the_checked_files_and_reuses_them(tmp_path):
    release, loader_sha = _package(tmp_path / "pkg")
    workspace = tmp_path / "ws"
    folder = english_dll.prepare(release, workspace, loader_sha)
    assert folder == workspace / release.info["sha256"][:16]
    unpacked = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert unpacked == ["azur-en-patch.dll", "package.json", "vendor/3dmloader/3dmloader.dll"]
    stamp = (folder / english_dll.DLL).stat().st_mtime_ns
    assert english_dll.prepare(release, workspace, loader_sha) == folder
    assert (folder / english_dll.DLL).stat().st_mtime_ns == stamp  # used as it was
    (folder / english_dll.DLL).write_bytes(b"changed")  # a changed copy is unpacked again
    assert english_dll.prepare(release, workspace, loader_sha) == folder
    assert (folder / english_dll.DLL).read_bytes() == b"patch"
    assert not list(workspace.glob(".unpack-*"))


def test_prepare_refuses_packages_that_differ_from_the_release(tmp_path):
    release, loader_sha = _package(tmp_path / "a")
    with pytest.raises(ReleaseError, match="loader"):
        english_dll.prepare(release, tmp_path / "ws", "0" * 64)
    other_dll = Release("", {**release.info, "dll_sha256": "1" * 64}, release.package)
    with pytest.raises(ReleaseError, match="DLL differs"):
        english_dll.prepare(other_dll, tmp_path / "ws", loader_sha)
    other_zip = Release("", {**release.info, "sha256": "2" * 64}, release.package)
    with pytest.raises(ReleaseError, match="checksum"):
        english_dll.prepare(other_zip, tmp_path / "ws", loader_sha)
    old, loader_sha = _package(tmp_path / "b", created=1)
    with pytest.raises(ReleaseError, match="not the one"):
        english_dll.prepare(old, tmp_path / "ws", loader_sha)
    assert not (tmp_path / "ws").exists() or not any((tmp_path / "ws").iterdir())


@pytest.mark.skipif(not CACHED_PACKAGE.is_file(), reason="release 23 not downloaded (build cache)")
def test_release_23_package_unpacks(tmp_path):
    release = Release(SIGNED, PAYLOAD, CACHED_PACKAGE)
    folder = english_dll.prepare(release, tmp_path)
    assert english_dll._sha256(folder / english_dll.LOADER) == english_dll.LOADER_SHA256


def _shipped(program: Path, size: int = PAYLOAD["size"]) -> None:
    program.mkdir(parents=True)
    (program / english_dll.SIGNED_NAME).write_text(SIGNED, encoding="utf-8")
    with (program / english_dll.PACKAGE_NAME).open("wb") as handle:
        handle.truncate(size)


def test_local_releases_lists_complete_releases_only(tmp_path):
    _shipped(tmp_path / "program")
    found = english_dll.local_releases(tmp_path / "program", tmp_path / "ws")
    assert [r.version for r in found] == [23]
    assert english_dll.status(tmp_path / "program", tmp_path / "ws")["release"] == 23
    _shipped(tmp_path / "cut", size=PAYLOAD["size"] - 1)
    assert english_dll.local_releases(tmp_path / "cut", tmp_path / "ws") == []
    assert english_dll.status(tmp_path / "cut", tmp_path / "ws")["available"] is False
    with pytest.raises(ReleaseError, match="not on this PC"):
        english_dll.current(tmp_path / "cut", tmp_path / "ws")


# ------------------------------------------------------------------ updates
def test_update_keeps_the_newest_release_and_never_goes_back(tmp_path):
    _shipped(tmp_path / "program")
    asked = []

    def fetch(url, limit):
        asked.append(url)
        assert url == english_dll.CHANNEL
        return SIGNED.encode()

    result = english_dll.update(
        tmp_path / "program", tmp_path / "ws", log=lambda _: None, fetch=fetch, now=_now()
    )
    assert result == {"release": 23, "updated": False} and asked == [english_dll.CHANNEL]
    assert (tmp_path / "ws" / english_dll.HIGHEST).is_file()

    older = {**PAYLOAD, "release_version": 22}
    english_dll._check_rollback(PAYLOAD, tmp_path / "ws", english_dll.load_trust())
    with pytest.raises(ReleaseError, match="older or conflicting"):
        english_dll._check_rollback(older, tmp_path / "ws", english_dll.load_trust())
    with pytest.raises(ReleaseError, match="older or conflicting"):
        english_dll._check_rollback(
            {**PAYLOAD, "revision": "0" * 40}, tmp_path / "ws", english_dll.load_trust()
        )
    (tmp_path / "ws" / english_dll.HIGHEST).write_text("{}", encoding="utf-8")
    with pytest.raises(ReleaseError, match="damaged"):
        english_dll._check_rollback(PAYLOAD, tmp_path / "ws", english_dll.load_trust())


def test_update_refuses_an_expired_channel_and_a_bad_download(tmp_path):
    def channel_only(url, limit):
        if url == english_dll.CHANNEL:
            return SIGNED.encode()
        return b"not the package"

    with pytest.raises(ReleaseError, match="expired"):
        english_dll.update(
            tmp_path / "none", tmp_path / "ws", log=lambda _: None, fetch=channel_only,
            now=PAYLOAD["expires_utc"] + 1,
        )  # fmt: skip
    with pytest.raises(ReleaseError, match="checksum"):
        english_dll.update(
            tmp_path / "none", tmp_path / "ws", log=lambda _: None, fetch=channel_only, now=_now()
        )
    assert not list((tmp_path / "ws").glob("downloads/*.json"))  # nothing listed


def test_downloads_must_stay_on_https():
    with pytest.raises(ReleaseError, match="HTTPS"):
        english_dll.download("http://gitlab.com/x", 10)


# ------------------------------------------------------------------ loading
def _status(folder: Path, pid: int, state: str, code: str = "") -> None:
    report = {"application": "azur-en-patch-status-v1", "pid": pid, "state": state, "code": code}
    (folder / f"azur-en-patch-status-{pid}.json").write_text(json.dumps(report), "utf-8")


def test_wait_status_follows_the_patch_report(tmp_path):
    _status(tmp_path, 7, "waiting")
    steps = iter([lambda: _status(tmp_path, 7, "ready")])

    def sleep(_):
        next(steps, lambda: None)()

    report = english_dll.wait_status(tmp_path, 7, 5, alive=lambda pid: True, sleep=sleep)
    assert report["state"] == "ready"
    assert english_dll.describe(report)["ok"] is True
    _status(tmp_path, 8, "error", "UnsupportedClient")
    failed = english_dll.describe(english_dll.wait_status(tmp_path, 8, 5, alive=lambda p: True))
    assert failed["ok"] is False and "not supported" in failed["message"]
    _status(tmp_path, 9, "ready")
    (tmp_path / "azur-en-patch-status-9.json").write_text('{"pid": 9, "state": "ready"}', "utf-8")
    gone = english_dll.wait_status(tmp_path, 9, 5, alive=lambda pid: False, sleep=lambda _: None)
    assert gone["code"] == "GameExited"  # a report without the patch's application is ignored
    late = english_dll.wait_status(tmp_path, 10, 0, alive=lambda pid: True)
    assert late["code"] == "HookStatusTimeout"


def test_attach_loads_into_the_started_game_and_reports(tmp_path, monkeypatch):
    _status(tmp_path, 41, "ready")  # stale, from an earlier session
    loaded = []
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: [42])

    def inject(loader, dll, pid, timeout=15):
        assert not list(tmp_path.glob("azur-en-patch-status-*.json"))
        loaded.append((loader.relative_to(tmp_path).as_posix(), dll.name, pid))
        _status(tmp_path, pid, "ready")

    monkeypatch.setattr(english_dll, "inject", inject)
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None)
    assert result["ok"] is True
    assert loaded == [("vendor/3dmloader/3dmloader.dll", "azur-en-patch.dll", 42)]

    def refused(loader, dll, pid, timeout=15):
        raise ReleaseError("Cannot open the game process (loader code 100).")

    monkeypatch.setattr(english_dll, "inject", refused)
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None)
    assert result == {
        "ok": False,
        "message": "English patch not loaded: Cannot open the game process (loader code 100).",
    }
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: [])
    result = english_dll.attach(tmp_path / "x.exe", tmp_path, log=lambda _: None, start_timeout=0)
    assert result["ok"] is False and "did not start" in result["message"]


def test_a_failure_while_loading_never_fails_the_start(monkeypatch):
    from ap_modding import launcher_api

    def broken(*args, **kwargs):
        raise KeyError("bug")

    monkeypatch.setattr(english_dll, "attach", broken)

    class Install:
        root = Path("game")

    release = Release(SIGNED, PAYLOAD, Path("x.zip"))
    result = launcher_api._load_english_dll(Install(), release, Path("f"), log=lambda _: None)
    assert result["ok"] is False and result["release"] == 23 and "bug" in result["message"]


def test_a_running_game_is_seen_in_the_process_list_only(monkeypatch):
    import os
    import subprocess
    import sys

    assert english_dll.process_alive(os.getpid())
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    assert not english_dll.process_alive(finished.pid)
    # the anti-cheat can refuse every handle to the game: none is asked for
    monkeypatch.setattr(english_dll, "_kernel32", lambda: _NoHandles())
    monkeypatch.setattr(english_dll, "_snapshot", lambda: [(42, "AzurPromiliaJP.exe")])
    assert english_dll.process_alive(42) and not english_dll.process_alive(43)


class _NoHandles:
    def __getattr__(self, name):
        raise AssertionError(f"no handle may be needed ({name})")


def test_attach_follows_the_game_into_its_new_process(tmp_path, monkeypatch):
    # started without administrator rights the game ends its first process and starts again
    running = {"pids": [100]}
    loaded = []
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: list(running["pids"]))

    def inject(loader, dll, pid, timeout=15):
        loaded.append(pid)

    def wait_status(folder, pid, timeout):
        if pid == 100:
            running["pids"] = [200]  # the first process closed, the game went on in 200
            return {"state": "error", "code": "GameExited"}
        return {"state": "ready"}

    monkeypatch.setattr(english_dll, "inject", inject)
    monkeypatch.setattr(english_dll, "wait_status", wait_status)
    lines = []
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lines.append)
    assert result["ok"] is True and loaded == [100, 200]
    assert any("new process (200)" in line for line in lines)

    # it closed for good: said so, after a short wait for a new process
    running["pids"], loaded[:] = [100], []
    monkeypatch.setattr(english_dll, "wait_status", lambda folder, pid, timeout: _gone(running))
    result = english_dll.attach(
        tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None, restart_timeout=0.2
    )
    assert loaded == [100] and result["ok"] is False and "closed" in result["message"]


def _gone(running):
    running["pids"] = []
    return {"state": "error", "code": "GameExited"}


def test_run_elevated_waits_and_passes_on_the_progress(tmp_path):
    import sys

    progress = tmp_path / "progress.log"
    script = (
        "import sys, time\n"
        "with open(sys.argv[1], 'a', encoding='utf-8') as f:\n"
        "    f.write('Starting the game ...\\n'); f.flush(); time.sleep(0.5)\n"
        "    f.write('English patch active\\n')\n"
        "sys.exit(3)\n"
    )
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    program = pythonw if pythonw.exists() else Path(sys.executable)
    lines = []
    code = english_dll.run_elevated(
        program, ["-c", script, str(progress)], progress, lines.append, timeout=30, verb="open"
    )
    assert code == 3
    assert lines == ["Starting the game ...", "English patch active"]
