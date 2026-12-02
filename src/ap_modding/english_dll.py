"""Azur EN Patch by kowa-lski, the second English choice: loaded into the game as it starts.

The patch (https://gitlab.com/kowa-lski/azur-en-patch, GNU AGPLv3) is one DLL that hooks the
game's text functions while the game runs, so the game files stay original. kowa-lski's own
launcher loads it with 3dmloader.dll from XXMI (GPLv3): Inject(pid, path, timeout) as soon as
the game process appears. This module does the same and keeps their release rules
(launcher/ReleaseSecurity.cs and Updater.cs in their repository):

- A release is a signed JSON envelope whose payload names the package zip by size and
  SHA-256: RSA-4096, PKCS#1 v1.5 over SHA-256 of b"AzurEnPatch/release/v2\\n" + payload. The
  key is pinned in data/english_dll_trust.json (their UpdateTrust.json).
- The release this launcher ships with is in english-dll/ (the envelope and the zip exactly
  as published). `update` gets newer ones from their channel into
  workspace/english-dll/downloads: a release from the channel must not have expired and
  must not be older than the newest one seen (workspace/english-dll/highest-...json).
- `current` unpacks the newest release into workspace/english-dll/<sha>: package.json, the
  DLL (checked against the signed hash and the package list) and the loader (checked
  against the hash their scripts pin). The DLL writes its status file there and its log
  (azur-en-patch.log) beside the game's exe.
- `attach` runs after the game was started: it finds the game process by its full path,
  loads the DLL and waits for the patch to report its text hooks.
"""

from __future__ import annotations

import base64
import ctypes
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

PROGRAM = Path("english-dll")  # shipped with the launcher (program files)
WORKSPACE = Path("workspace/english-dll")  # downloads, the unpacked release, its status files
TRUST = Path(__file__).parent / "data" / "english_dll_trust.json"
SIGNED_NAME = "release-stable.json"
PACKAGE_NAME = "azur-en-patch-standalone.zip"
HIGHEST = "highest-signed-release.json"
HOME = "https://gitlab.com/kowa-lski/azur-en-patch"
PROJECT = "https://gitlab.com/api/v4/projects/89439849/"
CHANNEL = PROJECT + "repository/files/release-stable.json/raw?ref=main"
ALGORITHM = "rsa4096-sha256"
DOMAIN = b"AzurEnPatch/release/v2\n"
MAX_METADATA = 65536
MAX_DOWNLOAD = 64 * 1024 * 1024
DLL = "azur-en-patch.dll"
LOADER = "vendor/3dmloader/3dmloader.dll"
# 3dmloader.dll of XXMI-Libs-Package v1.3.3, the build their scripts accept (Patch.psm1)
LOADER_SHA256 = "9ceda59fe398659dc804189ccc5e55db64284de7515679a067061e2512bb74cd"
CREDITS = (
    "Azur EN Patch by kowa-lski (gitlab.com/kowa-lski/azur-en-patch, GNU AGPLv3, source "
    "included), loaded with 3dmloader from XXMI by SpectrumQT (GPLv3)."
)
_DIGEST = re.compile(r"[a-f0-9]{64}")
_REVISION = re.compile(r"[a-f0-9]{40}")
_ARTIFACT = re.compile(
    r"https://gitlab\.com/api/v4/projects/89439849/jobs/[0-9]+/artifacts/zig-out/"
    r"azur-en-patch-standalone\.zip"
)
# Inject's return codes, as kowa-lski's scripts explain them
LOADER_ERRORS = {
    100: "Cannot open the game process",
    110: "Invalid DLL path",
    120: "Cannot find kernel32.dll",
    130: "Cannot find LoadLibraryW",
    200: "Cannot allocate memory",
    300: "Cannot write the DLL path",
    400: "Cannot create the loading thread",
    500: "Loading timed out",
    510: "Cannot wait for the loading thread",
    600: "Windows could not load the patch DLL",
    700: "Cannot read the loading result",
}
# The patch's status codes (azur-en-patch-status-<pid>.json), as their scripts explain them
STATUS_MESSAGES = {
    "UnsupportedClient": "This game version is not supported by the English patch yet; a new "
    "release follows game updates (Settings > Azur EN Patch > Check for update).",
    "NativeTextHookFailed": "The English patch could not install its UI text hooks.",
    "LanguageHookFailed": "The English patch could not hook the translation table.",
    "MissingStringFactory": "The game is missing a text function the English patch needs.",
    "LauncherAlreadyTranslating": "Another copy of the English patch is already active in the "
    "game.",
    "GameAssemblyTimeout": "The game's code did not load in time, so the English text hooks "
    "were not installed.",
    "GameExited": "The game closed before the English patch confirmed its text hooks.",
    "HookStatusTimeout": "The English patch loaded but did not confirm its text hooks in time.",
}


class ReleaseError(RuntimeError):
    """A release, package or loading step that failed a check (the message says which)."""


@dataclass(frozen=True)
class Release:
    """A verified signed release and the package zip it names."""

    signed: str  # the envelope exactly as published
    info: dict  # its verified payload
    package: Path

    @property
    def version(self) -> int:
        return self.info["release_version"]


# ------------------------------------------------------------------ signed releases
def load_trust(path: Path = TRUST) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _key_id(modulus: str, exponent: str) -> str:
    return hashlib.sha256(f"{modulus}.{exponent}".encode("ascii")).hexdigest()


def _match(pattern: re.Pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _number(info: dict, key: str) -> int:
    value = info.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ReleaseError("The signed release contains invalid package metadata.")
    return value


def validate_fields(info, floor: int, allow_expired: bool, now: float | None = None) -> None:
    """The payload rules of their ReleaseSecurity.ValidateFields."""
    now = int(time.time() if now is None else now)
    if not isinstance(info, dict) or info.get("application") != "azur-en-patch-update-v2":
        raise ReleaseError("The signed release manifest is invalid.")
    if info.get("protocol") != 2:
        raise ReleaseError("This Azur EN Patch release needs a newer AP Mod Launcher.")
    version = _number(info, "release_version")
    if version < max(1, floor) or version > 2**31 - 1:
        raise ReleaseError("This release is older than the minimum trusted release.")
    published, expires = _number(info, "published_utc"), _number(info, "expires_utc")
    if (
        published <= 0
        or published > now + 300
        or expires <= published
        or expires - published > 90 * 86400
    ):
        raise ReleaseError("The signed release dates are invalid (is the PC's clock right?).")
    if not allow_expired and expires <= now:
        raise ReleaseError("The signed release has expired; wait for a renewed release.")
    created, size = _number(info, "created_utc"), _number(info, "size")
    if (
        created <= 0
        or created > published + 300
        or not 0 < size <= MAX_DOWNLOAD
        or not _match(_REVISION, info.get("revision"))
        or not _match(_DIGEST, info.get("sha256"))
        or not _match(_DIGEST, info.get("dll_sha256"))
        or not _match(_ARTIFACT, info.get("download_url"))
    ):
        raise ReleaseError("The signed release contains invalid package metadata.")


def read_release(
    signed: str, trust: dict | None = None, *, allow_expired: bool, now: float | None = None
) -> dict:
    """The payload of a signed release envelope after its signature and fields check out
    (their ReleaseSecurity.Read). Releases already on this PC are read with allow_expired:
    expiry only keeps an old release from being offered again as an update."""
    from Crypto.Hash import SHA256
    from Crypto.PublicKey import RSA
    from Crypto.Signature import pkcs1_15

    trust = trust or load_trust()
    if not signed or len(signed.encode("utf-8")) > MAX_METADATA:
        raise ReleaseError("The signed release is missing or too large.")
    try:
        envelope = json.loads(signed)
        if (
            trust["algorithm"] != ALGORITHM
            or trust["minimum_release"] < 1
            or envelope["application"] != "azur-en-patch-signed-release-v2"
            or envelope["algorithm"] != ALGORITHM
            or envelope["key_id"] != trust["key_id"]
        ):
            raise ReleaseError("Release signature refused: unsigned or an untrusted key.")
        payload = base64.b64decode(envelope["payload"], validate=True)
        signature = base64.b64decode(envelope["signature"], validate=True)
        modulus = base64.b64decode(trust["modulus"], validate=True)
        exponent = base64.b64decode(trust["exponent"], validate=True)
    except ReleaseError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise ReleaseError("The signed release is malformed.") from exc
    if not 0 < len(payload) <= 32768 or len(signature) != 512:
        raise ReleaseError("The release signature is invalid.")
    if len(modulus) != 512 or _key_id(trust["modulus"], trust["exponent"]) != trust["key_id"]:
        raise ReleaseError("The release verification key is invalid.")
    key = RSA.construct((int.from_bytes(modulus, "big"), int.from_bytes(exponent, "big")))
    try:
        pkcs1_15.new(key).verify(SHA256.new(DOMAIN + payload), signature)
    except ValueError as exc:
        raise ReleaseError("Release signature refused: the release was changed.") from exc
    try:  # only now, with the bytes authenticated, are they parsed
        info = json.loads(payload.decode("utf-8"))
    except ValueError as exc:
        raise ReleaseError("The signed release manifest is invalid.") from exc
    validate_fields(info, trust["minimum_release"], allow_expired, now)
    return info


def local_releases(
    program: Path = PROGRAM, workspace: Path | None = WORKSPACE, trust: dict | None = None
) -> list[Release]:
    """The verified releases on this PC, newest first: the shipped one and the downloads
    (none for workspace=None). A package is only measured here; `prepare` checks its hash
    before it is used."""
    trust = trust or load_trust()
    pairs = [(Path(program) / SIGNED_NAME, Path(program) / PACKAGE_NAME)]
    downloads = Path(workspace) / "downloads" if workspace is not None else None
    if downloads is not None and downloads.is_dir():
        pairs += [(path, path.with_suffix(".zip")) for path in sorted(downloads.glob("*.json"))]
    found = []
    for signed_path, package in pairs:
        try:
            if not signed_path.is_file() or signed_path.stat().st_size > MAX_METADATA:
                continue
            signed = signed_path.read_text(encoding="utf-8")
            info = read_release(signed, trust, allow_expired=True)
            if not package.is_file() or package.stat().st_size != info["size"]:
                continue
        except (ReleaseError, OSError, ValueError):
            continue
        found.append(Release(signed, info, package))
    found.sort(key=lambda release: release.version, reverse=True)
    return found


# ------------------------------------------------------------------ the package
def _sha256(path: Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def package_files(release: Release) -> dict[str, str]:
    """Check the package zip against the signed release; its file list (path -> sha256)."""
    info = release.info
    if release.package.stat().st_size != info["size"] or _sha256(release.package) != info["sha256"]:
        raise ReleaseError("The Azur EN Patch package failed its checksum.")
    try:
        with zipfile.ZipFile(release.package) as archive:
            entry = archive.getinfo("package.json")
            if entry.file_size > 262144:
                raise ReleaseError("The Azur EN Patch package list is too large.")
            manifest = json.loads(archive.read(entry).decode("utf-8"))
        files = {item["path"]: item["sha256"] for item in manifest["files"]}
        same = (
            manifest["application"] == "azur-en-patch-standalone-v1"
            and manifest["created_utc"] == info["created_utc"]
        )
    except ReleaseError:
        raise
    except (KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise ReleaseError("The Azur EN Patch package list is invalid.") from exc
    if not same:
        raise ReleaseError("The Azur EN Patch package is not the one of the signed release.")
    for name in (DLL, LOADER):
        if not _match(_DIGEST, files.get(name)):
            raise ReleaseError(f"The Azur EN Patch package has no {name}.")
    return files


def _unpacked(folder: Path, info: dict, loader_sha256: str) -> bool:
    try:
        return (
            _sha256(folder / DLL) == info["dll_sha256"]
            and _sha256(folder / LOADER) == loader_sha256
        )
    except OSError:
        return False


def prepare(
    release: Release, workspace: Path = WORKSPACE, loader_sha256: str = LOADER_SHA256
) -> Path:
    """Unpack the DLL and the loader of `release` into workspace/english-dll/<sha>, checked
    file by file. An unpacked copy that still checks out is used as it is."""
    info, workspace = release.info, Path(workspace)
    name = info["sha256"][:16]
    folder = workspace / name
    for candidate in [folder, *sorted(workspace.glob(name + "-*"))]:
        if candidate.is_dir() and _unpacked(candidate, info, loader_sha256):
            return candidate
    files = package_files(release)
    if files[DLL] != info["dll_sha256"]:
        raise ReleaseError("The Azur EN Patch DLL differs from the signed release.")
    if files[LOADER] != loader_sha256:
        raise ReleaseError("The package's DLL loader is not the expected 3dmloader build.")
    stage = workspace / f".unpack-{uuid.uuid4().hex}"
    stage.mkdir(parents=True)
    try:
        with zipfile.ZipFile(release.package) as archive:
            for member in ("package.json", DLL, LOADER):
                target = stage / member
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
        if not _unpacked(stage, info, loader_sha256):
            raise ReleaseError("The unpacked Azur EN Patch files failed their checksum.")
        if folder.exists():  # changed since it was unpacked; still loaded if the game runs
            try:
                shutil.rmtree(folder)
            except OSError:
                folder = workspace / f"{name}-{uuid.uuid4().hex[:8]}"
        try:
            os.replace(stage, folder)
        except OSError:
            if _unpacked(folder, info, loader_sha256):  # another start unpacked it meanwhile
                return folder
            raise
        return folder
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def current(program: Path = PROGRAM, workspace: Path = WORKSPACE) -> tuple[Release, Path]:
    """The newest release on this PC, unpacked and checked: ready to load."""
    problems = []
    for release in local_releases(program, workspace):
        try:
            return release, prepare(release, workspace)
        except (ReleaseError, OSError) as exc:
            problems.append(f"release {release.version}: {exc}")
    if problems:
        raise ReleaseError("No usable Azur EN Patch release (" + "; ".join(problems) + ").")
    raise ReleaseError(
        "The Azur EN Patch is not on this PC yet: Settings > Azur EN Patch > Check for update."
    )


def status(program: Path = PROGRAM, workspace: Path = WORKSPACE) -> dict:
    """For the launcher window: is a release here, which one, and the credits."""
    try:
        releases = local_releases(program, workspace)
    except (OSError, ValueError):
        releases = []
    shipped = Path(program)
    base = {
        "credits": CREDITS,
        "home": HOME,
        "folder": str(shipped.resolve()) if shipped.is_dir() else "",
    }
    if not releases:
        return {
            **base,
            "available": False,
            "release": 0,
            "note": "Not on this PC yet: Settings > Azur EN Patch > Check for update.",
        }
    version = releases[0].version
    return {
        **base,
        "available": True,
        "release": version,
        "note": f"Azur EN Patch by kowa-lski (release {version}), loaded into the game "
        "when it starts from here. F9 switches English and Japanese.",
    }


# ------------------------------------------------------------------ updates
class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise ReleaseError("The download was redirected away from HTTPS.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, limit: int, timeout: float = 120.0) -> bytes:
    """GET over HTTPS (redirects too, GitLab sends artifacts through its CDN), at most
    `limit` bytes. No personal data is sent: a generic User-Agent only."""
    if not url.startswith("https://"):
        raise ReleaseError("Downloads must use HTTPS.")
    request = urllib.request.Request(
        url, headers={"User-Agent": "AP-Mod-Launcher", "Cache-Control": "no-cache"}
    )
    try:
        with urllib.request.build_opener(_HttpsOnly).open(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > limit:
                raise ReleaseError("The download is larger than allowed.")
            data = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ReleaseError("No signed Azur EN Patch release is published.") from exc
        raise ReleaseError(f"GitLab answered {exc.code}; try again later.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ReleaseError("Could not reach GitLab: check the internet connection.") from exc
    if len(data) > limit:
        raise ReleaseError("The download is larger than allowed.")
    return data


def _write_atomic(path: Path, data: bytes) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _check_rollback(info: dict, workspace: Path, trust: dict) -> None:
    """Never accept an older (or a different same-numbered) release than the newest seen."""
    path = workspace / HIGHEST
    if not path.exists():
        return
    try:
        highest = read_release(path.read_text(encoding="utf-8"), trust, allow_expired=True)
    except (ReleaseError, OSError, ValueError) as exc:
        raise ReleaseError(
            f"The record of the newest Azur EN Patch release ({path}) is damaged: delete it "
            "and check again."
        ) from exc
    version, newest = info["release_version"], highest["release_version"]
    if version < newest or (version == newest and info != highest):
        raise ReleaseError("Update refused: the server sent an older or conflicting release.")


def _prune(workspace: Path, keep: set[str]) -> None:
    """Remove downloads and unpacked copies of other releases (`keep`: sha256 values).
    Unpacked copies only while no game runs: the game keeps its DLL open."""
    for path in (workspace / "downloads").glob("*"):
        if path.is_file() and path.stem not in keep:
            path.unlink(missing_ok=True)
    if running_games():
        return
    names = {sha[:16] for sha in keep}
    for folder in workspace.iterdir():
        if folder.is_dir() and re.fullmatch(r"[0-9a-f]{16}(-[0-9a-f]{8})?", folder.name):
            if folder.name[:16] not in names:
                shutil.rmtree(folder, ignore_errors=True)


def update(
    program: Path = PROGRAM,
    workspace: Path = WORKSPACE,
    log=print,
    fetch=download,
    now: float | None = None,
) -> dict:
    """Get the newest release from kowa-lski's signed channel if it is newer than the newest
    one on this PC; it is downloaded, checked and unpacked before it is used."""
    trust = load_trust()
    workspace = Path(workspace)
    try:
        signed = fetch(CHANNEL, MAX_METADATA).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReleaseError("The signed release is malformed.") from exc
    info = read_release(signed, trust, allow_expired=False, now=now)
    workspace.mkdir(parents=True, exist_ok=True)
    _check_rollback(info, workspace, trust)
    _write_atomic(workspace / HIGHEST, signed.encode("utf-8"))
    local = local_releases(program, workspace, trust)
    have = local[0].version if local else 0
    if info["release_version"] <= have:
        log(f"Azur EN Patch release {have} is the newest.")
        return {"release": have, "updated": False}
    log(
        f"Downloading Azur EN Patch release {info['release_version']} "
        f"({info['size'] / 2**20:.0f} MB) ..."
    )
    data = fetch(info["download_url"], info["size"])
    if len(data) != info["size"] or hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise ReleaseError("The download failed its checksum; nothing was changed.")
    downloads = workspace / "downloads"
    downloads.mkdir(exist_ok=True)
    package = downloads / f"{info['sha256']}.zip"
    _write_atomic(package, data)
    release = Release(signed, info, package)
    prepare(release, workspace)  # every file checked before the release is listed
    _write_atomic(downloads / f"{info['sha256']}.json", signed.encode("utf-8"))
    shipped = {r.info["sha256"] for r in local_releases(program, None, trust)}
    _prune(workspace, {info["sha256"], *shipped})
    log(f"Azur EN Patch release {info['release_version']} is ready.")
    return {"release": info["release_version"], "updated": True}


# ------------------------------------------------------------------ loading into the game
if sys.platform == "win32":
    from ctypes import wintypes

    class _ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]


@functools.lru_cache(maxsize=1)
def _kernel32():
    """kernel32 with its own prototypes (not the shared ctypes.windll one)."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, boolean = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    entry, size = ctypes.POINTER(_ProcessEntry), ctypes.POINTER(dword)
    prototypes = {
        "CreateToolhelp32Snapshot": ([dword, dword], handle),
        "Process32FirstW": ([handle, entry], boolean),
        "Process32NextW": ([handle, entry], boolean),
        "OpenProcess": ([dword, boolean, dword], handle),
        "QueryFullProcessImageNameW": ([handle, dword, wintypes.LPWSTR, size], boolean),
        "WaitForSingleObject": ([handle, dword], dword),
        "GetExitCodeProcess": ([handle, size], boolean),
        "CloseHandle": ([handle], boolean),
        "FreeLibrary": ([wintypes.HMODULE], boolean),
    }
    for name, (args, result) in prototypes.items():
        function = getattr(k, name)
        function.argtypes, function.restype = args, result
    return k


def _snapshot() -> list[tuple[int, str]]:
    """(id, exe name) of every running process."""
    k = _kernel32()
    snapshot = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    found = []
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = k.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((int(entry.th32ProcessID), entry.szExeFile))
            more = k.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        k.CloseHandle(snapshot)
    return found


def _processes(exe_name: str) -> list[int]:
    """Ids of the processes with this exe name (a snapshot of all processes)."""
    return [pid for pid, name in _snapshot() if name.casefold() == exe_name.casefold()]


def running_games() -> list[int]:
    from ap_modding.installer import GAME_EXE

    return _processes(GAME_EXE)


def image_path(pid: int) -> str | None:
    """The full path of the exe of process `pid`; None when the process is gone."""
    k = _kernel32()
    process = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        error = ctypes.get_last_error()
        if error == 87:  # ERROR_INVALID_PARAMETER: no such process (any more)
            return None
        raise ReleaseError(
            "Cannot read the game process. Start the AP Mod Launcher the same way as the game "
            "(not one of them as administrator)."
        )
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not k.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        k.CloseHandle(process)


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def game_processes(exe: Path) -> list[int]:
    """The running processes started from exactly this exe: the full path is compared, so
    another copy of the game is never touched."""
    found = []
    for pid in _processes(Path(exe).name):
        path = image_path(pid)
        if path is not None and _same_file(path, str(exe)):
            found.append(pid)
    return found


def process_alive(pid: int) -> bool:
    """Is process `pid` still in Windows' process list? No handle to it is asked for: the
    game's anti-cheat can take the rights away from one, and a wait on such a handle fails
    as if the game had closed."""
    return any(found == pid for found, _ in _snapshot())


def inject(loader: Path, dll: Path, pid: int, timeout: int = 15) -> None:
    """Load `dll` into process `pid` with 3dmloader's Inject(pid, path, timeout), the direct
    loading of XXMI's launcher. The loader is loaded from its own folder and System32 only."""
    if sys.maxsize <= 2**32:
        raise ReleaseError("Loading the English patch needs the 64-bit Python of the launcher.")
    loader, dll = Path(loader).resolve(), Path(dll).resolve()
    if not dll.is_file():
        raise ReleaseError(f"The patch DLL is missing: {dll}")
    # LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32
    module = ctypes.CDLL(str(loader), winmode=0x100 | 0x800)
    try:
        function = module.Inject
        function.argtypes = [wintypes.DWORD, ctypes.c_wchar_p, ctypes.c_int]
        function.restype = ctypes.c_int
        code = function(pid, str(dll), timeout)
    finally:
        _kernel32().FreeLibrary(module._handle)
    if code != 0:
        reason = LOADER_ERRORS.get(code, "Unknown loader error")
        raise ReleaseError(f"{reason} (loader code {code}).")


def read_status(folder: Path, pid: int) -> dict | None:
    """The patch's own report for process `pid` (written beside the DLL), if complete."""
    try:
        report = json.loads(
            (Path(folder) / f"azur-en-patch-status-{pid}.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):  # not written yet, or being written
        return None
    if (
        isinstance(report, dict)
        and report.get("application") == "azur-en-patch-status-v1"
        and report.get("pid") == pid
        and report.get("state") in ("waiting", "ready", "error")
    ):
        return report
    return None


def wait_status(
    folder: Path, pid: int, timeout: float = 60.0, alive=process_alive, sleep=time.sleep
) -> dict:
    """Wait until the patch reports "ready" or "error" for process `pid`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        report = read_status(folder, pid)
        if report is not None and report["state"] != "waiting":
            return report
        if not alive(pid):
            return {"state": "error", "code": "GameExited"}
        sleep(0.1)
    return {"state": "error", "code": "HookStatusTimeout"}


def describe(report: dict) -> dict:
    """The patch's report as the launcher shows it: {"ok", "message"}."""
    if report.get("state") == "ready":
        return {"ok": True, "message": "English patch active (F9 switches English/Japanese)."}
    code = str(report.get("code") or "")
    reason = STATUS_MESSAGES.get(code, f"The English patch reported a problem ({code}).")
    return {"ok": False, "message": reason + " Details: azur-en-patch.log in the game folder."}


def attach(
    exe: Path,
    folder: Path,
    log=print,
    start_timeout: float = 60.0,
    hook_timeout: float = 60.0,
    restart_timeout: float = 20.0,
    attempts: int = 3,
) -> dict:
    """After the game was started: find its process, load the patch into it and wait for the
    patch's report. The game runs either way, so problems come back as the result
    ({"ok": False, "message": ...}) instead of an error."""
    folder = Path(folder)
    tried: list[int] = []  # game processes the patch went into
    try:
        for old in folder.glob("azur-en-patch-status-*.json"):
            old.unlink(missing_ok=True)
        while True:
            # The game can end its first process and go on in a new one (it does to get
            # administrator rights when it has none): the patch then goes into the new one.
            wait = start_timeout if not tried else restart_timeout
            deadline = time.monotonic() + wait
            found = [p for p in game_processes(exe) if p not in tried]
            while not found and time.monotonic() < deadline:
                time.sleep(0.1)
                found = [p for p in game_processes(exe) if p not in tried]
            if not found:
                if tried:
                    return describe({"state": "error", "code": "GameExited"})
                return {"ok": False, "message": "English patch not loaded: the game did not start."}
            pid = found[0]
            if tried:
                log(f"The game went on in a new process ({pid}): loading the patch again ...")
            else:
                log("Loading the English patch (Azur EN Patch by kowa-lski) ...")
            inject(folder / LOADER, folder / DLL, pid)
            tried.append(pid)
            log("Waiting for the English patch to hook the game's text ...")
            report = wait_status(folder, pid, hook_timeout)
            if report.get("code") != "GameExited" or len(tried) >= attempts:
                return describe(report)
    except (ReleaseError, OSError) as exc:
        return {"ok": False, "message": f"English patch not loaded: {exc}"}


class ElevationDeclined(ReleaseError):
    """Windows' administrator prompt was answered with No."""


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def _forward(progress: Path, offset: int, log) -> int:
    """Log the complete lines added to `progress` since `offset`; the new offset."""
    try:
        with open(progress, "rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return offset
    end = data.rfind(b"\n") + 1
    for line in data[:end].decode("utf-8", "replace").splitlines():
        if line.strip():
            log(line.strip())
    return offset + end


def run_elevated(
    program: Path,
    arguments: list[str],
    progress: Path,
    log=print,
    timeout: float = 420.0,  # the game's start, up to three loads and their reports
    verb: str = "runas",
) -> int:
    """Run `program` as administrator (Windows asks the user) and wait for it; the lines it
    writes to `progress` are logged meanwhile. Its exit code; ElevationDeclined when the
    user said No. `verb` "open" runs it without the prompt (tests)."""
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40 | 0x100 | 0x400  # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    info.hwnd = user32.GetForegroundWindow()  # the prompt comes up in front of the launcher
    info.lpVerb = verb
    info.lpFile = str(program)
    info.lpParameters = subprocess.list2cmdline([str(a) for a in arguments])
    info.lpDirectory = str(Path(program).parent)
    info.nShow = 1  # SW_SHOWNORMAL
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            raise ElevationDeclined("Windows' administrator prompt was declined.")
        raise ctypes.WinError(error)
    if not info.hProcess:
        raise ReleaseError("Windows did not start the administrator step.")
    k = _kernel32()
    try:
        deadline, offset = time.monotonic() + timeout, 0
        while True:
            finished = k.WaitForSingleObject(info.hProcess, 200) == 0  # WAIT_OBJECT_0
            offset = _forward(progress, offset, log)
            if finished:
                break
            if time.monotonic() > deadline:
                raise ReleaseError("The administrator step did not finish in time.")
        code = wintypes.DWORD()
        if not k.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(code.value)
    finally:
        k.CloseHandle(info.hProcess)
