"""Self-update and application menu entry of the Linux AppImage.

The website feed names the new AppImage with its size and SHA-256. The running file is only replaced when the
immutable GitHub release of that version holds an AppImage with the same size and digest
(poe2_companion_update.github_asset, shared with the Windows setup). Without that confirmation the Runbook offers
the download.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess

from poe2_companion_update import (APPIMAGE_ASSET, UpdateError, UpdatePackage, UpdateRelease, github_asset,
                                   stage_download)


DESKTOP_ID = "buildschmiede-runbook-appimage"
ICON = Path(__file__).resolve().parents[1] / "web" / "images" / "buildschmiede-runbook.png"
MAX_DESKTOP_BYTES = 64 * 1024
# Set by the AppImage runtime and AppRun for the running image; a restarted AppImage sets its own.
LAUNCH_VARIABLES = ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "BUILDSCHMIEDE_RUNBOOK_APP", "BUILDSCHMIEDE_RUNBOOK_PYTHON")
# Start the new AppImage once the old Runbook has exited; give up after 60 s instead of starting a second copy.
RESTART_AFTER_EXIT = 'n=0; while kill -0 "$1" 2>/dev/null; do [ "$n" -lt 300 ] || exit 0; n=$((n+1)); sleep 0.2; done; exec "$2"'


@dataclass(frozen=True)
class AppImageUpdate:
    package: UpdatePackage
    name: str
    current: Path


def appimage_name(label: str) -> str:
    """File name of a release AppImage, as tools/build_appimage.py writes it."""
    return f"Buildschmiede-Runbook-{label}-x86_64.AppImage"


def is_appimage(path: Path) -> bool:
    """An ELF file with the AppImage type 2 magic bytes."""
    try:
        with path.open("rb") as stream:
            head = stream.read(11)
    except OSError:
        return False
    return path.is_file() and head[:4] == b"\x7fELF" and head[8:11] == b"AI\x02"


def running_appimage(environ=os.environ) -> Path | None:
    """The AppImage file this Runbook was started from, as the AppImage runtime reports it."""
    value = environ.get("APPIMAGE", "")
    path = Path(value)
    return path if value and path.is_absolute() and is_appimage(path) else None


def confirmed_asset(release: UpdateRelease, package: UpdatePackage) -> str | None:
    """Name of the AppImage in the immutable GitHub release with the feed's exact size and digest."""
    return github_asset(release, package, APPIMAGE_ASSET)


def verified_update(release: UpdateRelease, environ=os.environ) -> AppImageUpdate | None:
    """The update the running AppImage can apply itself, or None for the manual download."""
    package = release.packages.get("linux-appimage")
    current = running_appimage(environ)
    if package is None or current is None or not os.access(current.parent, os.W_OK | os.X_OK):
        return None
    name = confirmed_asset(release, package)
    return AppImageUpdate(package, name, current) if name else None


def install_update(update: AppImageUpdate, running_label: str, environ=os.environ) -> Path:
    """Replace the running AppImage with the verified download and return the path of the new file.

    A file still named after the running version takes the name of the new release, a renamed file keeps its
    name. The mounted image keeps running from the replaced file until the Runbook exits.
    """
    current = update.current
    target = current.parent / update.name if current.name == appimage_name(running_label) else current
    staged = stage_download(update.package, current.parent, prefix=".buildschmiede-runbook-", suffix=".AppImage")
    try:
        if not is_appimage(staged):
            raise UpdateError("The update download is not an AppImage")
        staged.chmod(0o755)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    if target != current:
        current.unlink(missing_ok=True)
    try:
        refresh_desktop_entry(target, environ)
    except (OSError, ValueError):
        pass
    return target


def restart_after_exit(appimage: Path, pid: int, environ=os.environ) -> None:
    """Start the new AppImage once the process pid has exited."""
    env = {key: value for key, value in environ.items() if key not in LAUNCH_VARIABLES}
    folder = environ.get("OWD", "")
    subprocess.Popen(["/bin/sh", "-c", RESTART_AFTER_EXIT, "sh", str(pid), str(appimage)], env=env,
                     cwd=folder if folder and os.path.isdir(folder) else str(Path.home()),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def _data_home(environ) -> Path:
    value = environ.get("XDG_DATA_HOME", "")
    return Path(value) if value and Path(value).is_absolute() else Path.home() / ".local" / "share"


def desktop_entry_path(environ=os.environ) -> Path:
    return _data_home(environ) / "applications" / f"{DESKTOP_ID}.desktop"


def _icon_path(environ) -> Path:
    return _data_home(environ) / "icons" / "hicolor" / "256x256" / "apps" / f"{DESKTOP_ID}.png"


def _string(value: str) -> str:
    """Escape a value of the desktop entry string type."""
    if any(ord(char) < 32 for char in value):
        raise ValueError("Control characters cannot be written to a desktop entry")
    return value.replace("\\", "\\\\")


def _exec_argument(path: Path) -> str:
    """Quote one Exec argument: quoting rules of the Exec key, then string escapes and %% for a literal %."""
    quoted = "".join("\\" + char if char in '"`$\\' else char for char in str(path))
    return _string(f'"{quoted}"').replace("%", "%%")


def desktop_entry(appimage: Path, icon: Path) -> str:
    return "\n".join((
        "[Desktop Entry]",
        "Type=Application",
        "Name=Buildschmiede Runbook",
        "Comment=Runbook for Path of Exile 2",
        "Comment[de]=Runbook für Path of Exile 2",
        f"TryExec={_string(str(appimage))}",
        f"Exec={_exec_argument(appimage)}",
        f"Icon={_string(str(icon))}",
        "Terminal=false",
        "Categories=Game;",
        "StartupWMClass=Buildschmiede-Runbook",
        "",
    ))


def _update_menu(folder: Path) -> None:
    if tool := shutil.which("update-desktop-database"):
        try:
            subprocess.run([tool, str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


def write_desktop_entry(appimage: Path, environ=os.environ) -> Path:
    """Add the AppImage to the application menu of the user, with a copy of the icon."""
    entry, icon = desktop_entry_path(environ), _icon_path(environ)
    content = desktop_entry(appimage, icon)
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICON, icon)
    entry.parent.mkdir(parents=True, exist_ok=True)
    partial = entry.with_name(f".{entry.name}.part")
    partial.write_text(content, encoding="utf-8")
    os.replace(partial, entry)
    _update_menu(entry.parent)
    return entry


def remove_desktop_entry(environ=os.environ) -> None:
    entry = desktop_entry_path(environ)
    entry.unlink(missing_ok=True)
    _icon_path(environ).unlink(missing_ok=True)
    _update_menu(entry.parent)


def has_desktop_entry(environ=os.environ) -> bool:
    return desktop_entry_path(environ).is_file()


def refresh_desktop_entry(appimage: Path, environ=os.environ) -> bool:
    """Point an existing menu entry at the current file, for example after a move or an update."""
    entry = desktop_entry_path(environ)
    try:
        current = entry.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if current == desktop_entry(appimage, _icon_path(environ)) and _icon_path(environ).is_file():
        return False
    write_desktop_entry(appimage, environ)
    return True


def integrated_elsewhere(appimage: Path, environ=os.environ) -> bool:
    """Another menu entry already starts this file, for example from AppImageLauncher or Gear Lever."""
    folder = desktop_entry_path(environ).parent
    own = desktop_entry_path(environ).name
    try:
        entries = [path for path in folder.glob("*.desktop") if path.name != own]
    except OSError:
        return False
    for path in entries:
        try:
            with path.open("rb") as stream:
                text = stream.read(MAX_DESKTOP_BYTES).decode("utf-8", "replace")
        except OSError:
            continue
        if str(appimage) in text:
            return True
    return False
