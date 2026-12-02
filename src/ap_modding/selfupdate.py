"""The launcher's own updates, from the GitHub releases of ph1-st/ap-mod-launcher.

Every release publishes three files: the full zip (with Python and Blender), an update zip
(every program file except python/ and blender/app/, which rarely change) and the release's
file list (release.json: path, size and SHA-256 of every program file). Updating:

1. `check` asks GitHub for the latest release (no account, nothing personal sent).
2. `prepare` compares the new file list with the installed one (release.json), downloads
   the update zip, or the full zip when Python or Blender changed, unpacks only the changed
   files into .ap-update/files, checks each against the new list and writes .ap-update/
   plan.json. Nothing of the program is changed yet; the workspace is never touched.
3. The launcher then closes, and a copy of it started from the temp folder (App.cs,
   --apply-update) moves the files into place, with a backup of every file it replaces,
   puts everything back if any step fails, and starts the updated launcher.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO_NAME = "ph1-st/ap-mod-launcher"
LATEST = f"https://api.github.com/repos/{REPO_NAME}/releases/latest"
STAGE = ".ap-update"  # in the program folder, next to release.json
RUNTIMES = ("python/", "blender/app/")  # only in the full zip
MAX_LIST = 32 * 1024 * 1024
MAX_ZIP = 2 * 1024 * 1024 * 1024
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


class UpdateError(RuntimeError):
    """An update that cannot be made (the message says why); the program is unchanged."""


def version_key(text: str) -> tuple[int, int, int] | None:
    match = _VERSION.fullmatch(text.strip())
    return tuple(int(part) for part in match.groups()) if match else None


def _safe(path: str) -> str:
    """A release path: relative, written plainly (a/b), inside the program folder, never the
    workspace. The launcher's last step (App.cs, SelfUpdate.Safe) checks the same."""
    parts = path.split("/") if isinstance(path, str) else [""]
    odd = any(part in ("", ".", "..") or ":" in part or "\\" in part for part in parts)
    if odd or parts[0].casefold() in ("workspace", STAGE):
        raise UpdateError(f"The release lists an unsafe path: {path!r}")
    return path


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise UpdateError("The download was redirected away from HTTPS.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: float):
    if not url.startswith("https://"):
        raise UpdateError("Downloads must use HTTPS.")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AP-Mod-Launcher",
            "Accept": "application/vnd.github+json, application/octet-stream",
        },
    )
    try:
        return urllib.request.build_opener(_HttpsOnly).open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise UpdateError("GitHub is busy (rate limit); try again later.") from exc
        raise UpdateError(f"GitHub answered {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Could not reach GitHub: check the internet connection.") from exc


def fetch(url: str, limit: int, timeout: float = 60.0) -> bytes:
    with _open(url, timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("The download is larger than allowed.")
    return data


def download_to(url: str, target: Path, size: int, log=print, timeout: float = 120.0) -> None:
    """Stream a release asset to `target`; it must be exactly `size` bytes."""
    if not 0 < size <= MAX_ZIP:
        raise UpdateError("The release's package has an unexpected size.")
    partial = target.with_name(target.name + ".part")
    done, shown = 0, -1
    try:
        with _open(url, timeout) as response, partial.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                done += len(chunk)
                if done > size:
                    raise UpdateError("The download is larger than the release says.")
                out.write(chunk)
                percent = done * 100 // size
                if percent // 10 != shown:
                    shown = percent // 10
                    log(f"Downloading the update: {percent}% of {size / 2**20:.0f} MB")
        if done != size:
            raise UpdateError("The download was cut off; try again.")
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def latest(get=fetch) -> dict:
    """The newest published release: its version and its files (name -> url, size)."""
    try:
        data = json.loads(get(LATEST, 1024 * 1024).decode("utf-8"))
        version = version_key(data["tag_name"])
        assets = {
            a["name"]: (a["browser_download_url"], int(a["size"]))
            for a in data["assets"]
            if a.get("state", "uploaded") == "uploaded"  # not one still being uploaded
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise UpdateError("GitHub's answer about the latest release is unreadable.") from exc
    if version is None or data.get("draft") or data.get("prerelease"):
        raise UpdateError("The latest release has no version number.")
    return {"version": ".".join(map(str, version)), "assets": assets, "page": data.get("html_url")}


def installed_files(root: Path) -> dict[str, dict] | None:
    """The installed release's file list (path -> entry), or None outside a release."""
    path = Path(root) / "release.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {_safe(e["path"]): e for e in data["files"]}


def check(root: Path, current: str, get=fetch) -> dict:
    """Is a newer release out, and can this folder update itself to it?"""
    info = latest(get)
    newer = version_key(info["version"]) > version_key(current)
    return {
        "available": newer,
        "version": info["version"],
        "page": info["page"],
        "installable": newer and installed_files(root) is not None,
    }


def plan_update(old: dict[str, dict], new_list: dict) -> dict:
    """What changes from the installed file list to the new one."""
    if new_list.get("schema") != 1 or not isinstance(new_list.get("files"), list):
        raise UpdateError("The release's file list is unreadable.")
    new, seen = {}, set()
    for entry in new_list["files"]:
        path = _safe(entry["path"])
        if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
            raise UpdateError(f"The release's file list has no checksum for {path}.")
        if path.casefold() in seen:
            raise UpdateError(f"The release's file list names {path} twice.")
        seen.add(path.casefold())
        new[path] = {"path": path, "size": int(entry["size"]), "sha256": entry["sha256"]}
    changed = [e for p, e in new.items() if old.get(p, {}).get("sha256") != e["sha256"]]
    # Windows paths ignore case: a file renamed only in case is the new file, not obsolete
    obsolete = sorted(p for p in old if p.casefold() not in seen)
    full = any(e["path"].startswith(RUNTIMES) for e in changed)
    return {
        "version": new_list.get("version"),
        "files": changed,
        "obsolete": obsolete,
        "full": full,
    }


def _sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def prepare(root: Path, current: str, log=print, get=fetch, download=download_to) -> dict:
    """Download and check the newest release's changed files into .ap-update (see the
    module notes); the program itself is not changed here."""
    root = Path(root)
    old = installed_files(root)
    if old is None:
        raise UpdateError("This folder is not an installed release (release.json is missing).")
    # a listed file that is gone, or has another size, counts as changed: it comes again
    old = {p: e for p, e in old.items() if _has_size(root / p, e.get("size"))}
    info = latest(get)
    version = info["version"]
    if version_key(version) <= version_key(current):
        return {"ready": False, "version": current}
    name = f"AP-Mod-Launcher-{version}"
    assets = info["assets"]
    if f"{name}-release.json" not in assets:
        raise UpdateError(f"Release {version} has no file list; download it from GitHub.")
    list_url, _list_size = assets[f"{name}-release.json"]
    try:
        new_list = json.loads(get(list_url, MAX_LIST).decode("utf-8"))
    except ValueError as exc:
        raise UpdateError("The release's file list is unreadable.") from exc
    if new_list.get("version") != version:
        raise UpdateError("The release's file list is for another version.")
    plan = plan_update(old, new_list)
    package = f"{name}.zip" if plan["full"] else f"{name}-update.zip"
    if package not in assets:
        package = f"{name}.zip"
        if package not in assets:
            raise UpdateError(f"Release {version} has no package to update from.")
    stage = root / STAGE
    if stage.exists():
        shutil.rmtree(stage)
    url, size = assets[package]
    log(f"Updating to {version}: {len(plan['files'])} changed files ({package})")
    try:
        _stage(stage, name, plan, new_list, lambda target: download(url, target, size, log), log)
    except BaseException:  # a half-made update must never be applied
        shutil.rmtree(stage, ignore_errors=True)
        raise
    log(f"Update to {version} is ready: the launcher restarts to finish it.")
    return {"ready": True, "version": version, "files": len(plan["files"])}


def _has_size(path: Path, size) -> bool:
    try:
        return path.stat().st_size == size
    except OSError:
        return False


def _stage(stage: Path, name: str, plan: dict, new_list: dict, download, log) -> None:
    """Download the package and unpack and check the changed files into `stage`."""
    (stage / "files").mkdir(parents=True)
    archive = stage / "download.zip"
    download(archive)
    log("Checking the update ...")
    with zipfile.ZipFile(archive) as zf:
        for entry in plan["files"]:
            member = f"{name}/{entry['path']}"
            target = stage / "files" / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with zf.open(member) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
            except KeyError as exc:
                raise UpdateError(f"The update package lacks {entry['path']}.") from exc
            if target.stat().st_size != entry["size"] or _sha256(target) != entry["sha256"]:
                raise UpdateError(f"{entry['path']} in the update failed its checksum.")
    archive.unlink()
    (stage / "release.json").write_text(json.dumps(new_list, indent=2) + "\n", encoding="utf-8")
    plan_file = {k: plan[k] for k in ("version", "files", "obsolete")}
    (stage / "plan.json").write_text(json.dumps(plan_file, indent=2) + "\n", encoding="utf-8")
