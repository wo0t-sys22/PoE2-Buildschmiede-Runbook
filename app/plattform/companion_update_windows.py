"""Install confirmed Runbook upgrades from a separate Windows process.

The Runbook confirms the setup with the immutable GitHub release (poe2_companion_update.verified_setup), downloads
it and hands it to a copy of PoE2-Companion-Updater.exe. That helper waits until the Runbook has quit, checks the
file once more against the confirmed size and SHA-256, runs the setup silently and starts the new Runbook.
"""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from threading import Lock
from time import monotonic, sleep

from plattform import windows_profile_dir
from poe2_overlay_version import APP_NAME


APP_EXE = "PoE2-Companion.exe"
UPDATER_EXE = "PoE2-Companion-Updater.exe"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{28A332EB-B392-4BB5-A80E-B7F89784A463}_is1"
UPDATE_MUTEX = r"Local\Buildschmiede.PoE2-Companion.Update"
SHA256 = re.compile(r"[0-9a-f]{64}")
JOB_NAME = re.compile(r"apply-[a-z0-9_]{8}")
SETUP_NAME = re.compile(r"setup-[a-z0-9_]{8}\.(?:exe|part)")  # as stage_setup names its downloads
RUNTIME_NAME = re.compile(r"_internal(-[0-9a-z-]+)?")
MAX_METADATA_BYTES = 4096
SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
ALREADY_EXISTS = 183
SETUP_RESTART_REQUIRED = 3010
DLL_PATH_LOCK = Lock()


@dataclass(frozen=True)
class PendingInstall:
    process: subprocess.Popen
    job: Path


def _windows_function(name, result, *args):
    function = getattr(ctypes.WinDLL("kernel32", use_last_error=True), name)
    function.restype = result
    function.argtypes = args
    return function


def _close_handle(handle):
    _windows_function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)(handle)


def _open_process(pid):
    handle = _windows_function("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
                               wintypes.DWORD)(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _process_creation_time(handle):
    creation, exit_time, kernel, user = (wintypes.FILETIME() for _ in range(4))
    filetime = ctypes.POINTER(wintypes.FILETIME)
    get = _windows_function("GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, filetime, filetime, filetime, filetime)
    if not get(handle, ctypes.byref(creation), ctypes.byref(exit_time), ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    return (creation.dwHighDateTime << 32) | creation.dwLowDateTime


def _frozen_windows():
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def _registered_installation(directory):
    import winreg

    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_READ | view) as key:
                location, kind = winreg.QueryValueEx(key, "InstallLocation")
            if kind != winreg.REG_SZ or not isinstance(location, str) or not Path(location).is_absolute():
                continue
            if Path(location).resolve(strict=True) == directory:
                return True
        except (OSError, RuntimeError, ValueError):
            continue
    return False


def _managed_installation():
    if not _frozen_windows():
        return None
    try:
        executable = Path(sys.executable).resolve(strict=True)
        if executable.name.casefold() == APP_EXE.casefold() and _registered_installation(executable.parent):
            return executable.parent
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _runtime_directory(directory):
    """The folder of the running version's files: a name of its own for each build, so that Setup can put the next
    version beside it (Windows/installer/companion.iss). The helper belongs to its version and lies in there."""
    return Path(getattr(sys, "_MEIPASS", directory / "_internal"))


def can_install_update():
    """A setup installation registered for this user with the updater helper among the Runbook's files."""
    if not (directory := _managed_installation()):
        return False
    helper = _runtime_directory(directory) / UPDATER_EXE
    return helper.is_file() and not helper.is_symlink()


def update_in_progress():
    if not _frozen_windows():
        return False
    handle = _windows_function("OpenMutexW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
                               wintypes.LPCWSTR)(SYNCHRONIZE, False, UPDATE_MUTEX)
    if not handle:
        return False
    _close_handle(handle)
    return True


@contextmanager
def _external_dll_search():
    if not _frozen_windows():
        yield
        return
    with DLL_PATH_LOCK:
        previous = ctypes.create_unicode_buffer(32768)
        get = _windows_function("GetDllDirectoryW", wintypes.DWORD, wintypes.DWORD, wintypes.LPWSTR)
        set_directory = _windows_function("SetDllDirectoryW", wintypes.BOOL, wintypes.LPCWSTR)
        if get(len(previous), previous) >= len(previous) or not set_directory(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            set_directory(previous.value or None)


def _spawn_external(command, **kwargs):
    with _external_dll_search():
        return subprocess.Popen(command, **kwargs)


def _independent_environment():
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _verified_package(package, expected_bytes, expected_sha256):
    """The staged setup still has exactly the size and SHA-256 the GitHub release confirmed."""
    if (type(expected_bytes) is not int or expected_bytes <= 0 or
            not isinstance(expected_sha256, str) or not SHA256.fullmatch(expected_sha256)):
        return False
    try:
        if not package.is_file() or package.is_symlink() or package.stat().st_size != expected_bytes:
            return False
        digest = hashlib.sha256()
        with package.open("rb") as stream:
            remaining = expected_bytes
            while data := stream.read(min(1024 * 1024, remaining + 1)):
                remaining -= len(data)
                if remaining < 0:
                    return False
                digest.update(data)
        return remaining == 0 and hmac.compare_digest(digest.hexdigest(), expected_sha256)
    except (OSError, RuntimeError, ValueError):
        return False


def prepare_update_installer(package, expected_bytes, expected_sha256):
    return bool(can_install_update() and _verified_package(Path(package), expected_bytes, expected_sha256))


def _write_request_file(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def _download_directory():
    return windows_profile_dir() / "update-downloads"


def _staged_package(package, *, require_file=True):
    path = Path(package)
    if path.is_symlink():
        raise OSError("Update package is not a regular staged file")
    path = path.resolve(strict=require_file)
    if (path.parent != _download_directory().resolve(strict=True)
            or (require_file and not path.is_file())
            or not path.name.startswith("setup-") or path.suffix != ".exe"):
        raise OSError("Update package is outside the download directory")
    return path


def _discard(*paths):
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _wait_for_ready(pending):
    deadline = monotonic() + 20
    while monotonic() < deadline:
        if pending.process.poll() is not None:
            break
        if (pending.job / "ready").is_file():
            return
        sleep(.05)
    raise OSError("The Runbook updater did not become ready")


def cleanup_finished_updaters():
    """Remove completed bridge copies once their processes have released them."""
    if not _frozen_windows():
        return
    try:
        directory = _download_directory().resolve(strict=True)
        for job in directory.iterdir():
            if not JOB_NAME.fullmatch(job.name) or job.is_symlink() or not job.is_dir():
                continue
            if job.resolve(strict=True).parent != directory:
                continue
            finished = job / "finished"
            if not finished.is_file() or finished.is_symlink():
                continue
            try:
                (job / UPDATER_EXE).unlink(missing_ok=True)
                finished.unlink(missing_ok=True)
                job.rmdir()
            except OSError:
                continue  # A bridge can still be exiting. Keep failed setup logs.
    except (KeyError, OSError, RuntimeError, ValueError):
        pass


def _written(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def cleanup_old_setups():
    """Remove the Runbook's own downloaded setups (about 100 MB each) from before the last installation: one left by a
    Runbook that quit during the download, or kept after a failed update. One downloaded since stays, and nothing goes
    while an update waits or runs."""
    installation = _managed_installation()
    if not installation or update_in_progress():
        return
    try:
        # Its folder is new with every installation and stays as it was when Setup kept the previous version (code 20).
        installed = _runtime_directory(installation).stat().st_mtime
        directory = _download_directory().resolve(strict=True)
        jobs = [job for job in directory.iterdir()
                if JOB_NAME.fullmatch(job.name) and not job.is_symlink() and job.is_dir()
                and job.resolve(strict=True).parent == directory]
        for folder in (directory, *jobs):
            # A failed setup keeps its log beside it: only an installation after that one has done its work.
            failed = max(_written(folder / name) for name in ("setup.log", "setup-sichtbar.log"))
            for setup in list(folder.iterdir()):
                if (SETUP_NAME.fullmatch(setup.name) and setup.is_file() and not setup.is_symlink()
                        and max(setup.stat().st_mtime, failed) < installed):
                    _discard(setup)  # one still open stays until the next check
    except (KeyError, OSError, RuntimeError, ValueError):
        pass


def _release_request(build, expected_bytes, expected_sha256):
    """What the helper installs: the confirmed build with the exact size and SHA-256 of its setup."""
    from poe2_overlay_version import BUILD

    if (type(build) is not int or not BUILD < build <= 2_147_483_647 or type(expected_bytes) is not int
            or expected_bytes <= 0 or not isinstance(expected_sha256, str) or not SHA256.fullmatch(expected_sha256)):
        return None
    return {"build": build, "bytes": expected_bytes, "sha256": expected_sha256}


def _read_release_request(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_METADATA_BYTES + 1)
        data = json.loads(raw) if 0 < len(raw) <= MAX_METADATA_BYTES else None
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return _release_request(data.get("build"), data.get("bytes"), data.get("sha256"))


def _runtime_name(path):
    """The folder the closing Runbook ran from, as it told the helper."""
    try:
        name = json.loads(path.read_bytes())["runtime"]
        return name if isinstance(name, str) and RUNTIME_NAME.fullmatch(name) else "_internal"
    except (KeyError, OSError, TypeError, ValueError):
        return "_internal"


def start_update_installer(package, expected_bytes, expected_sha256, *, build, language="de"):
    """Start the helper and leave it waiting for an explicit commit."""
    directory = _managed_installation()
    if not directory:
        raise OSError("No registered Windows setup installation")
    request = _release_request(build, expected_bytes, expected_sha256)
    if request is None:
        raise OSError("Invalid update request")
    package = _staged_package(package)
    if package.is_relative_to(directory):
        raise OSError("Update files must be staged outside the installation")
    job = Path(mkdtemp(prefix="apply-", dir=package.parent))
    helper = job / UPDATER_EXE
    runtime = _runtime_directory(directory)
    request_file = job / "release.json"
    pending = None
    try:
        _write_request_file(request_file, json.dumps({**request, "runtime": runtime.name}).encode("ascii"))
        with (runtime / UPDATER_EXE).open("rb") as source, helper.open("xb") as target:
            shutil.copyfileobj(source, target)
        pid = os.getpid()
        parent = _open_process(pid)
        try:
            creation = _process_creation_time(parent)
        finally:
            _close_handle(parent)
        process = _spawn_external(
            [str(helper), "--install", str(pid), str(creation), str(directory), str(package), language],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, env=_independent_environment(),
        )
        pending = PendingInstall(process, job)
        _wait_for_ready(pending)
        return pending
    except BaseException:
        if pending is not None and pending.process.poll() is None:
            cancel_update_install(pending)
            raise
        _discard(helper, request_file, job / "finished")
        try:
            job.rmdir()
        except OSError:
            pass
        raise


def approve_update_install(pending):
    if pending.process.poll() is not None:
        raise OSError("The Runbook updater exited before installation")
    _write_request_file(pending.job / "commit", b"")


def cancel_update_install(pending):
    try:
        _write_request_file(pending.job / "cancel", b"")
    except OSError:
        pass


def _program_state(directory, runtime):
    """Size and time of the Runbook and the number of files in its folder, else None: tells whether a failed Setup
    left the installed version whole. Folders of other versions beside it do not count."""
    try:
        found = (directory / APP_EXE).stat()
        files = sum(1 for _ in (directory / runtime).rglob("*"))
        return (found.st_size, found.st_mtime_ns, files) if files else None
    except OSError:
        return None


def _start_previous(directory, runtime, before):
    """After a failed update: the previous Runbook again if Setup left it as it was."""
    if before is not None and _program_state(directory, runtime) == before:
        try:
            _spawn_external([str(directory / APP_EXE)], cwd=directory, env=_independent_environment())
        except OSError:
            pass


def _relaunch(directory, expected_build):
    executable = directory / APP_EXE
    if not _registered_installation(directory) or not executable.is_file() or executable.is_symlink():
        raise OSError("Could not find the installed Runbook after Setup")
    _spawn_external([str(executable), "--updated-build", str(expected_build)],
                    cwd=directory, env=_independent_environment())


def _error_message(language, english, german):
    # 0x40000 MB_TOPMOST: the helper runs in the background, its box would open behind the game.
    ctypes.windll.user32.MessageBoxW(None, english if language == "en" else german, APP_NAME, 0x40010)


def _ask(language, english, german):
    """Yes/No question with a warning icon; True for Yes."""
    return ctypes.windll.user32.MessageBoxW(None, english if language == "en" else german, APP_NAME, 0x40034) == 6


def _await_confirmation(parent, job):
    wait = _windows_function("WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    _write_request_file(job / "ready", b"")
    deadline = None
    while not (job / "cancel").exists():
        if deadline is None and (job / "commit").is_file():
            deadline = monotonic() + 60  # the Runbook closes right after the commit; a cancel still counts
        state = wait(parent, 100)
        if state == WAIT_OBJECT_0:
            return not (job / "cancel").exists() and (job / "commit").is_file()
        if state != WAIT_TIMEOUT:
            raise OSError("Could not wait for Runbook")
        if deadline is not None and monotonic() > deadline:
            raise OSError("Runbook did not exit")
    return False


def _run_setup(package, directory, log, *, silent):
    quiet = ["/VERYSILENT", "/SUPPRESSMSGBOXES"] if silent else []
    with _spawn_external(
        [str(package), *quiet, "/NORESTART", "/NOCLOSEAPPLICATIONS", f"/RESTARTEXITCODE={SETUP_RESTART_REQUIRED}",
         "/NORESTARTAPPLICATIONS", f"/DIR={directory}", f"/LOG={log}"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=_independent_environment(),
    ) as process:
        return process.wait()


def _retry_visibly(package, directory, job, language, result, authorized):
    """A failed silent setup leaves the previous version in place. Keep the confirmed setup and its log in the
    job folder and offer to run it visibly (review 22.12.2026). True once the visible setup has finished."""
    kept = job / package.name
    for attempt in range(20):  # a virus scanner may still hold it
        try:
            package.replace(kept)
            break
        except OSError:
            sleep(.25)
    else:
        kept = package
    where = f"\n\n{kept}\n{job / 'setup.log'}"
    if not _ask(language,
                f"Setup could not finish the update (code {result}). Run it again now with its window?{where}",
                f"Das Setup konnte das Update nicht abschließen (Code {result}). Jetzt mit Fenster erneut ausführen?"
                f"{where}"):
        _error_message(language, f"Run this setup later to finish the update:{where}",
                       f"Starte dieses Setup später, um das Update abzuschließen:{where}")
        return False
    if (not _verified_package(kept, authorized["bytes"], authorized["sha256"])
            or _run_setup(kept, directory, job / "setup-sichtbar.log", silent=False)):
        _error_message(language, f"Setup could not finish the update.{where}",
                       f"Das Setup konnte das Update nicht abschließen.{where}")
        return False
    _discard(kept)
    return True


def _apply(parent, directory, package, job, language):
    if not _registered_installation(directory) or package.is_relative_to(directory):
        raise OSError("Not a registered installation")
    mutex = _windows_function("CreateMutexW", wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL,
                              wintypes.LPCWSTR)(None, False, UPDATE_MUTEX)
    already_running = ctypes.get_last_error() == ALREADY_EXISTS
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    runtime = _runtime_name(job / "release.json")
    before = None  # set once the Runbook has quit for this update
    installed = False
    try:
        if already_running:
            return 1
        if not _await_confirmation(parent, job):
            return 0
        before = _program_state(directory, runtime)
        authorized = _read_release_request(job / "release.json")
        if not authorized or not _verified_package(package, authorized["bytes"], authorized["sha256"]):
            _error_message(language, "The update failed verification.", "Die Prüfung des Updates ist fehlgeschlagen.")
            return 1
        result = _run_setup(package, directory, job / "setup.log", silent=True)
        if result == SETUP_RESTART_REQUIRED:
            _error_message(language, "Restart Windows to finish installing the update.",
                           "Starte Windows neu, um die Installation des Updates abzuschließen.")
            return 1
        if result and not _retry_visibly(package, directory, job, language, result, authorized):
            return 1
        _discard(job / "setup.log", job / "setup-sichtbar.log")
        installed = True
    finally:
        _close_handle(mutex)
        if not installed:
            _start_previous(directory, runtime, before)
    _relaunch(directory, authorized["build"])
    return 0


def main():
    args = sys.argv[1:]
    if not _frozen_windows() or len(args) != 6 or args[0] != "--install":
        return 1
    _, pid, creation, folder, path, language = args
    staged = None
    try:
        pid = int(pid)
        if not 0 < pid < 2 ** 32:
            return 1
        job = Path(sys.executable).resolve(strict=True).parent
        package = _staged_package(path, require_file=False)
        if not JOB_NAME.fullmatch(job.name) or job.parent != package.parent:
            return 1
        staged = job, package
        parent = _open_process(pid)
        try:
            if _process_creation_time(parent) != int(creation):
                return 1
            return _apply(parent, Path(folder).resolve(strict=True), package, job, language)
        finally:
            _close_handle(parent)
    except (KeyError, OSError, RuntimeError, ValueError):
        if staged and (staged[0] / "commit").is_file():
            _error_message(language, "The Runbook update could not be completed.",
                           "Das Runbook-Update konnte nicht abgeschlossen werden.")
        return 1
    finally:
        if staged:
            job, package = staged
            if not (job / "setup.log").exists():  # else the message named this setup, and a later check removes it
                _discard(package)
            _discard(*(job / name for name in ("release.json", "ready", "cancel", "commit")))
            try:
                _write_request_file(job / "finished", b"")
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
