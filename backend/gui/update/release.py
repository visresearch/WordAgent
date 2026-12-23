"""Release discovery and verified downloads from WordAgent's GitHub releases."""

import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import threading
from functools import cache
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import certifi
from packaging.version import InvalidVersion, Version

REPOSITORY = "https://github.com/visresearch/WordAgent"
RELEASES_API = "https://api.github.com/repos/visresearch/WordAgent/releases?per_page=100"
MIRROR = "https://gh-proxy.com/"
PUBLISHED_RELEASES = "https://visresearch.github.io/WordAgent/desktop-releases.json"


def _sources(url):
    return url, MIRROR + url


CHECK_URLS = (*_sources(RELEASES_API), PUBLISHED_RELEASES)
RELEASE_URL = REPOSITORY + "/releases"


@cache
def _tls_context() -> ssl.SSLContext:
    # Frozen macOS Python may have no usable default CA file. Keep any
    # system / enterprise roots and add the bundle shipped in the app.
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def read_local_version() -> str:
    if getattr(sys, "frozen", False):
        from dotenv import dotenv_values

        # A parent process or an editable .env can still carry the previous version.
        version = dotenv_values(Path(sys._MEIPASS) / ".env").get("APP_VERSION")
        if version:
            return version
    try:
        from app.core.config import settings
        return settings.APP_VERSION or ""
    except Exception:
        return os.environ.get("APP_VERSION", "")


def version_key(tag):
    try:
        return Version(tag.strip())
    except InvalidVersion:
        return None


def _release(url, check_cancel=None):
    # Releases can be published out of version order (e.g. a backported fix).
    best_version = None
    best_release = None
    page = 1
    while True:
        if check_cancel:
            check_cancel()
        page_url = url if page == 1 else f"{url}&page={page}"
        request = Request(page_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "WenCeAI-Updater"})
        with urlopen(request, timeout=8, context=_tls_context()) as response:
            payload = json.load(response)
            links = response.headers.get("Link", "")
        if not isinstance(payload, list):
            raise ValueError("Expected a list of published releases")
        for item in payload:
            if not isinstance(item, dict) or item.get("draft"):
                continue
            tag = item.get("tag_name")
            version = version_key(tag) if isinstance(tag, str) else None
            if version is not None and (best_version is None or version > best_version):
                best_version, best_release = version, item
        if 'rel="next"' not in links or url not in _sources(RELEASES_API):
            break
        page += 1
    if best_release is None:
        raise ValueError("No published release has a valid version")
    return best_release["tag_name"].strip(), best_release


def _first_release(urls, check_cancel=None):
    errors = []
    for url in urls:
        try:
            return _release(url, check_cancel)
        except (OSError, HTTPException, EOFError, ValueError) as exc:
            errors.append(f"{url}: {exc}")
    raise ValueError("\n".join(errors))


def check_latest_release(api_urls=CHECK_URLS, *, release_url=RELEASE_URL):
    try:
        tag, _ = _first_release(api_urls)
        return {"ok": True, "latest_tag": tag, "latest_url": release_url, "error": ""}
    except ValueError as exc:
        return {"ok": False, "latest_tag": "", "latest_url": release_url, "error": str(exc)}


def check_latest_release_async(notify):
    def run():
        notify(check_latest_release())

    threading.Thread(target=run, daemon=True).start()


def has_newer_version(current, latest):
    local = version_key(current)
    remote = version_key(latest)
    return remote is not None and (local is None or remote > local)


class _InvalidDownload(ValueError):
    """The response cannot be used to resume or verify the requested asset."""


def _receive(url, out, size, check_cancel, progress):
    offset = out.tell()
    headers = {"User-Agent": "WenCeAI-Updater"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with urlopen(Request(url, headers=headers), timeout=10, context=_tls_context()) as response:
        if response.status == 206:
            if response.headers.get("Content-Range") != f"bytes {offset}-{size - 1}/{size}":
                raise _InvalidDownload("Unexpected download range")
        elif response.status == 200:
            if offset:
                out.seek(0)
                out.truncate()
                progress(0)
        else:
            raise _InvalidDownload(f"Unexpected HTTP status {response.status}")

        while out.tell() < size:
            check_cancel()
            chunk = response.read1(min(256 * 1024, size - out.tell()))
            if not chunk:
                raise EOFError(f"Download interrupted at {out.tell()} of {size} bytes")
            out.write(chunk)
            progress(100 * out.tell() // size)
        if response.read(1):
            raise _InvalidDownload("The downloaded package exceeds its published size")


def _download_from_sources(url, out, size, digest, check_cancel, progress):
    errors = []
    for source in _sources(url):
        for attempt in range(2):
            check_cancel()
            offset = out.tell()
            try:
                _receive(source, out, size, check_cancel, progress)
                check_cancel()
                out.seek(0)
                if hashlib.file_digest(out, "sha256").hexdigest() != digest:
                    raise _InvalidDownload("The downloaded package failed SHA-256 verification")
                return
            except (_InvalidDownload, HTTPError) as exc:
                # A partial file from the previous source may be bad or unsupported.
                reset = isinstance(exc, _InvalidDownload) or exc.code == 416
                if reset:
                    out.seek(0)
                    out.truncate()
                    progress(0)
                retry = reset and offset > 0
                error = str(exc)
            except (HTTPException, EOFError, URLError, TimeoutError, ConnectionError) as exc:
                # Resume a partially received response. Switch sources immediately
                # when a connection fails before it delivers any data.
                retry = offset < out.tell() < size
                error = str(exc)
            if attempt == 1 or not retry:
                errors.append(f"{source}: {error}")
                break
    raise ValueError("; ".join(errors))


def download_asset(tag, name, directory: Path, check_cancel, progress) -> Path:
    # The project publishes the official API digest on its own Pages origin as well.
    # Neither a mirror's metadata nor its browser_download_url can authorize a binary.
    latest, release = _first_release((RELEASES_API, PUBLISHED_RELEASES), check_cancel)
    if latest != tag or release.get("draft"):
        raise ValueError("The latest release changed. Check for updates again.")
    asset = next((item for item in release.get("assets", []) if item.get("name") == name), None)
    if not asset:
        raise ValueError(f"The release does not contain {name}")
    size, digest = asset.get("size"), asset.get("digest")
    if not isinstance(size, int) or size <= 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest or ""):
        raise ValueError("The release has no verifiable package size or SHA-256 digest")
    url = f"{REPOSITORY}/releases/download/{quote(tag, safe='')}/{quote(name, safe='')}"
    target = directory / name
    progress(0)
    with tempfile.TemporaryDirectory(dir=directory) as stage:
        partial = Path(stage) / "download.part"
        with partial.open("w+b") as out:
            _download_from_sources(url, out, size, digest[7:], check_cancel, progress)
        check_cancel()
        partial.replace(target)
    return target
