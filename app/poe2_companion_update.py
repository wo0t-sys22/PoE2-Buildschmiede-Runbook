"""Read the Companion release feed, confirm a package with the GitHub release and stage its download.

The website feed names the new package with its size and SHA-256. A package only installs itself when the immutable
GitHub release of that version holds a file with the same size and digest, so a compromised website alone cannot
ship a different program. Without that confirmation the Runbook offers the download.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request

from poe2_overlay_version import BUILD_LABEL, VERSION
from poe2_website_connection import website_opener


SCHEMA = "buildschmiede.companion-update.v1"
FEED_URL = "https://buildschmiede.de/wp-json/buildschmiede/v1/companion/update"
DOWNLOAD_ROOT = "https://buildschmiede.de/wp-content/uploads/buildschmiede-downloads/"
PACKAGE_SUFFIX = {"windows-setup": ".exe", "windows-portable": ".zip", "linux": ".tar.gz",
                  "linux-appimage": ".AppImage"}
MAX_FEED_BYTES = 128 * 1024
MAX_PACKAGE_BYTES = 512 * 1024 * 1024
MAX_DOWNLOAD_SECONDS = 600
BLOCK_BYTES = 256 * 1024
GITHUB_RELEASE = "https://api.github.com/repos/wo0t-sys22/PoE2-Buildschmiede-Runbook/releases/tags/"
MAX_RELEASE_BYTES = 512 * 1024
# Names in the GitHub release, as tools/build_release.py, build_appimage.py and the setup build write them.
SETUP_ASSET = re.compile(r"Buildschmiede-Runbook-[A-Za-z0-9._-]{1,100}-Setup\.exe")
APPIMAGE_ASSET = re.compile(r"Buildschmiede-Runbook-[A-Za-z0-9._-]{1,100}\.AppImage")


class UpdateError(ValueError):
    """The release or its download could not be verified."""


@dataclass(frozen=True)
class UpdatePackage:
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class UpdateRelease:
    build: int
    version: str
    packages: dict[str, UpdatePackage]


def release_label(version: str) -> str:
    """The feed's "1.3.0" as the Runbook names its versions: "v.1.3"."""
    parts = version.split(".")
    while len(parts) > 2 and parts[-1] == "0":
        parts.pop()
    return "v." + ".".join(parts)


def version_key(version: str) -> tuple[int, ...]:
    """2.3, 2.3.0 and 2.3.0.0 compare equal; 2.3.1 is newer than all three."""
    parts = [int(part) for part in version.split(".")]
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def newer_version(version: str) -> bool:
    try:
        return version_key(version) > version_key(VERSION)
    except ValueError:
        return False


def parse_release(data: object) -> UpdateRelease:
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise UpdateError("Unknown update feed schema")
    build, version, packages = (data.get(key) for key in ("build", "version", "packages"))
    if (type(build) is not int or not 1 <= build <= 2_147_483_647
            or not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){2}", version)
            or not isinstance(packages, dict)):
        raise UpdateError("Invalid release metadata")
    available = {}
    for platform, suffix in PACKAGE_SUFFIX.items():
        raw = packages.get(platform)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            raise UpdateError("Invalid update package")
        url, size, digest = (raw.get(key) for key in ("url", "bytes", "sha256"))
        filename = url.removeprefix(DOWNLOAD_ROOT) if isinstance(url, str) and url.startswith(DOWNLOAD_ROOT) else ""
        if (not re.fullmatch(r"(?:PoE2-Companion|Buildschmiede-Runbook)-[A-Za-z0-9._-]{1,110}", filename)
                or not filename.endswith(suffix) or type(size) is not int or not 1 <= size <= MAX_PACKAGE_BYTES
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise UpdateError("Invalid update package")
        available[platform] = UpdatePackage(url, size, digest)
    if not available:
        raise UpdateError("The release has no supported packages")
    # An older feed may still carry a signed envelope ("signed"); since 2.3 the GitHub release vouches instead.
    return UpdateRelease(build, version, available)


class _DirectDownloads(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise UpdateError("The update server redirected the download")


def _download(url, *, timeout, media_type):
    request = Request(url, headers={"Accept": media_type, "Accept-Encoding": "identity",
                                    "User-Agent": f"Buildschmiede-Runbook/{BUILD_LABEL}"})
    # buildschmiede.de over the way that reaches it (poe2_website_connection); GitHub as before.
    return website_opener(_DirectDownloads()).open(request, timeout=timeout)


def check_for_update(installed_build: int) -> UpdateRelease | None:
    with _download(FEED_URL, timeout=6, media_type="application/json") as response:
        if response.status == 204:
            return None
        raw = response.read(MAX_FEED_BYTES + 1)
    if len(raw) > MAX_FEED_BYTES:
        raise UpdateError("The update feed exceeds its size limit")
    release = parse_release(json.loads(raw))
    return release if release.build > installed_build else None


def github_asset(release: UpdateRelease, package: UpdatePackage, name: re.Pattern) -> str | None:
    """Name of the file in the immutable GitHub release of the feed's version (tag v.2.3 for 2.3.0) that matches
    name and has the package's exact size and SHA-256, else None."""
    # GitHub confirms the version (its tag), not the feed's build number. Only a strictly newer version installs, so a
    # forged feed cannot roll an installation back to an older genuine release (review 22.12.2026).
    if not newer_version(release.version):
        return None
    tag = release_label(release.version)
    with _download(GITHUB_RELEASE + quote(tag), timeout=8, media_type="application/vnd.github+json") as response:
        raw = response.read(MAX_RELEASE_BYTES + 1)
    if len(raw) > MAX_RELEASE_BYTES:
        return None
    data = json.loads(raw)
    assets = data.get("assets") if isinstance(data, dict) else None
    if (not isinstance(assets, list) or data.get("tag_name") != tag or data.get("immutable") is not True
            or data.get("draft") is not False):
        return None
    for asset in assets:
        if (isinstance(asset, dict) and isinstance(asset.get("name"), str) and name.fullmatch(asset["name"])
                and asset.get("state") == "uploaded" and type(asset.get("size")) is int
                and asset["size"] == package.size and asset.get("digest") == f"sha256:{package.sha256}"):
            return asset["name"]
    return None


def verified_setup(release: UpdateRelease) -> UpdatePackage | None:
    """The feed's Windows setup once the GitHub release confirms it, else None for the manual download."""
    package = release.packages.get("windows-setup")
    return package if package is not None and github_asset(release, package, SETUP_ASSET) else None


def stage_download(package: UpdatePackage, directory: Path, *, prefix: str, suffix: str) -> Path:
    """Download into directory and keep the file only with the exact size and SHA-256 of the release."""
    directory.mkdir(parents=True, exist_ok=True)
    digest = sha256()
    received = 0
    deadline = monotonic() + MAX_DOWNLOAD_SECONDS
    with NamedTemporaryFile(dir=directory, prefix=prefix, suffix=".part", delete=False) as handle:
        partial = Path(handle.name)
    try:
        with partial.open("wb") as handle:
            with _download(package.url, timeout=15, media_type="application/octet-stream") as response:
                length = response.headers.get("Content-Length")
                if length is not None and length != str(package.size):
                    raise UpdateError("The update download has an unexpected size")
                while chunk := response.read(BLOCK_BYTES):
                    received += len(chunk)
                    if received > package.size or monotonic() > deadline:
                        raise UpdateError("The update download exceeded its limits")
                    digest.update(chunk)
                    handle.write(chunk)
            if received != package.size or digest.hexdigest() != package.sha256:
                raise UpdateError("The update download does not match the release")
        return partial.rename(partial.with_suffix(suffix))
    finally:
        partial.unlink(missing_ok=True)


def stage_setup(package: UpdatePackage, directory: Path) -> Path:
    return stage_download(package, directory, prefix="setup-", suffix=".exe")
