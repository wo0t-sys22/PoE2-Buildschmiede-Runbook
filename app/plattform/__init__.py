"""Single place for operating-system decisions of the desktop guide.

The HUD talks to the operating system only through the object returned by
``create_native_overlay()``:

- ``plattform/windows.py``: ``WindowsOverlay`` (Win32).
- ``plattform/linux.py``: ``LinuxOverlay`` (X11, also XWayland under Wayland desktops).
- Any other system runs without a native backend (``None``): opaque HUD without click-through.

Backends set ``color_key``. Only a colour-key backend (Windows) can make the HUD
background see-through; the HUD then uses separate click-target and backdrop windows.
Without a colour key the HUD keeps an opaque background, and the backend limits mouse
input to the buttons through ``set_input_region``.

``window_origin`` and ``place_window`` (with ``frame_origin`` and ``frame_offset``) need no backend
object: KWin under Wayland frames X11 windows without reparenting them. A window with a title bar takes a
position it writes back from ``window_origin`` and is placed through ``place_window``.

``drops_title_bar``, ``hide_title_bar``, ``forget_title_bar``, ``move_with_mouse``, ``title_double_click`` and
``in_window_procedure`` need no backend object either:
the brand line of a pop-up in place of the system's title bar (Windows: ``plattform/windows_caption.py``).

Further platform specific spots outside this package:
- ``server._steam_paths`` / ``server.find_client_log``: Steam and Proton locations of Client.txt.
- ``server.GuideServer``: socket reuse differs between Windows and other systems.
- ``Windows/`` and ``Linux/`` in the project folder: starters, release manifests and packaging.
"""

from __future__ import annotations

from functools import lru_cache
import logging
import os
from pathlib import Path
import shutil
import struct
import sys
from tempfile import TemporaryDirectory
from typing import Protocol

IS_WINDOWS = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")
APP_USER_MODEL_ID = "Bildschmiede.PoE2Companion"
CLIPBOARD_IMAGE_MAX_PIXELS = 40_000_000
CLIPBOARD_IMAGE_MAX_BYTES = 160 * 1024 * 1024
CLIPBOARD_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class NoTextRecognition(OSError):
    """The system has no text recognition (Linux without Tesseract)."""


class NativeOverlay(Protocol):
    """Methods and attributes the HUD uses on the native backend."""

    color_key: bool  # True: TRANSPARENT pixels of the HUD are not drawn and let clicks through

    def claim(self) -> bool: ...  # single-instance handover, False: another guide takes over
    def close(self) -> None: ...
    def recovery_requested(self) -> bool: ...
    def hwnd(self, window): ...  # opaque handle, only passed back to this backend
    def dpi_for_window(self, hwnd) -> int: ...  # 0: let Tk decide
    def pointer(self) -> tuple[int, int] | None: ...
    def mouse_button_held(self) -> bool: ...  # left or right button, also over window frames
    def control_held(self) -> bool: ...  # Ctrl, whichever program has the keyboard
    # capture=True: screen recorders such as OBS's window capture list the window (HUD, speedrun timer).
    def set_click_mode(self, window, enabled, *, no_activate=False, alpha=255, owner=None,
                       capture=False) -> None: ...
    def set_desktop_mode(self, window) -> None: ...
    def set_input_region(self, window, rectangles) -> None: ...  # None: whole window takes input
    # Optional (Linux): transparent_background, mirror_update(window, alpha), mirror_hide(window)
    # and mirror_close(window, alpha) show the HUD see-through via an ARGB mirror window;
    # see poe2_overlay_controls.BackgroundMirror.
    # Optional: show_tray_icon(root, image, activate, menu, *, icon=None) docks a tray icon with show and quit:
    # on Linux from image, since the guide has no taskbar entry there, on Windows from the .ico file icon.
    def requested_commands(self) -> tuple[str, ...]: ...  # "settings", "quit" from a second start (Windows)
    def set_jump_list(self, tasks, *, icon=None) -> None: ...  # taskbar button tasks: (title, program, args)
    def set_opacity(self, window, alpha) -> None: ...
    def clipboard_images(self, window) -> tuple[bytes, ...]: ...  # PNG payloads, () for ordinary text
    def stack_below(self, window, target, rect) -> None: ...
    # The browser's window, of another process, directly below the HUD (poe2_browser_page; only on a colour key).
    def place_below(self, handle, window, rect) -> None: ...
    # The process a window belongs to, None when unknown (poe2_trade_panel): in front, and at a point of the screen.
    def front_pid(self) -> int | None: ...
    def window_pid_at(self, point) -> int | None: ...
    def note_game(self) -> None: ...  # the game in front is the one return_to_game means
    def set_wheel_target(self, owner, rect, exclude=None, *, hover_window=None) -> None: ...
    def start_hotkeys(self, queue) -> None: ...
    def configure_hotkeys(self, bindings, *, strict=False) -> None: ...
    # The options "Overlays nur über PoE2 und Runbook" and "Tasten nur in PoE2 und Runbook": with PoE2 or a Runbook
    # window in front everything works as before; with another program in front the Runbook's windows stop lying
    # above it (overlays) and the hotkeys reach that program unchanged (keys). window: the Tk root, from the Tk thread;
    # Windows lays the windows in that thread (WindowsOverlay._keep_overlays).
    def set_focus_rules(self, window, *, overlays: bool, keys: bool) -> None: ...
    focus_rules: tuple[bool, bool]  # (overlays, keys) as the backend applies them, (False, False) before the call
    controller_hotkeys: bool  # controller combinations (poe2_hotkeys.PAD_KEY) work as hotkeys; Windows only
    def controller_buttons(self) -> int | None: ...  # held controller buttons for the options, None: no controller
    game_chat_hotkey: bool  # keys can be sent to the focused game (/hideout, item copy)
    # Whether the controller was used last as the latest hotkey was pressed: since its last button or stick the mouse
    # did not move. None: this backend reads no controller (Linux).
    controller_last: bool | None
    controller_key: bool  # whether that hotkey itself is a button of the controller
    def allow_item_copy(self) -> None: ...  # the guide noted the clipboard: send the game's Ctrl+C now
    # Before allow_item_copy, only where controller_last is True: "look", the guide looks for the Runeshape book first,
    # however long that takes, and a player who went on meanwhile gets no late Ctrl+C ("went_on" below); "drop", the
    # book is there, this press sends none.
    def item_copy_look(self, word) -> None: ...
    item_copy_presses: int  # presses of the keys that copy an item, counted before the guide hears of one
    def clipboard_sequence(self) -> int | None: ...  # changes with every copy, None: compare the text
    # A second Ctrl+C, where the game missed the first (Windows), is sent by itself. The Runbook key also reads the
    # game's picture and has a say, once per press after allow_item_copy: "hold", not before the reading found
    # nothing; "send", it found nothing; "drop", what was open is found.
    def item_copy_retry(self, word) -> None: ...
    def item_copy_busy(self) -> bool: ...  # still waiting for the player's keys or trying the copy again
    def item_copy_unsent(self) -> bool: ...  # the game's first Ctrl+C is still to come: the keys are held
    # Why the last press copied nothing: "held", the keys held for too long, "no_game", no game to copy from, "went_on",
    # the player did something else before the second Ctrl+C.
    def item_copy_failure(self) -> str | None: ...
    # A price window is open: Escape with the game in front (Windows: any other program, and B on a controller)
    # sends poe2_hotkeys.PRICE_CLOSE_ACTION.
    def set_price_close(self, active) -> None: ...
    def return_to_game(self, companion=False) -> None: ...  # a price window that held the keyboard closed: the game gets it back
    def style_dialog(self, window, *, palette=None) -> None: ...
    def style_popup(self, window, *, border=None) -> None: ...  # rounded corners of a borderless popup menu
    def repaint_changed_only(self, window) -> None: ...  # no full repaint of a window on each size change
    def display_bounds(self, window) -> tuple[int, int, int, int]: ...
    def work_area(self, *, rect=None, point=None, full_monitor=False): ...
    def positioned_at(self, hwnd): ...
    # (x, y, width, height, B-G-R-0 pixels) of a window without colour key and alpha, or None (OBS browser source);
    # content: only the Tk window, without a frame's title bar.
    def window_pixels(self, window, content=False): ...
    def window_alpha(self, window) -> int: ...  # 0-255, the window's alpha on screen (OBS browser source)
    def place(self, hwnd, x, y, width, height) -> None: ...
    def move_child(self, widget, x, y) -> None: ...  # at once, ahead of Tk's next layout pass
    def game_panel_view(self): ...
    # The game's picture is taken only at a press of the player's: GGG allows a program to look at the screen once per
    # key press, not on its own (Fabi, 24.12.2026; before that the HUD watched for open panels and boss fights).
    # The Runeshape book's hotkey reads the game picture; False: it shows the overview.
    runeshape_reading: bool
    # Linux: one press of a key gets one picture of the game, whatever reads it. Windows takes a few more for a book
    # still opening (poe2_runeshape_ui.RETRY_PICTURES), none over a stash or a Ritual window. Within one_picture() every
    # capture hands out the same picture, on both.
    one_picture_per_press: bool
    def one_picture(self): ...  # context manager
    well_reading: bool  # the hotkey reads the Well of Souls' offers (Windows)
    def recognition_hint(self) -> str: ...  # how to install the text recognition or what it lacks, "" when complete
    # The game for that key: in front, or under the mouse while a Runbook window has the keyboard.
    def game_book_view(self): ...
    def foreground_program(self) -> str | None: ...  # the program in front, for the log of a key that found no game
    busy_hotkeys: frozenset  # actions whose key another program registered first: read as a fallback, both act on it
    # An opaque picture of the game, or of its part area (x, y, width, height), for read_game_lines; None: not in front.
    def capture_game_book(self, view, area=None): ...
    def book_part(self, capture): ...  # Windows: the part of a capture_game_book picture the open book stands in
    # Windows: how bright (0 to 255) a capture_game_book picture is behind a line of read_game_lines, box on screen.
    def line_ground(self, capture, box) -> int: ...
    # (text, x, y, w, h on screen) per line; NoTextRecognition where the system has none.
    def read_game_lines(self, capture) -> tuple[tuple[str, int, int, int, int], ...]: ...
    # The Atlas tree page takes the own tree over from the game's picture (poe2_atlas_import; Windows).
    atlas_reading: bool
    def capture_game_screen(self, view, height=1080) -> tuple[int, int, bytes] | None: ...  # BGRA, top-down
    own_windows_in_picture: bool  # the Runbook's windows over the game are on its picture (Windows)
    def screen_drawn(self) -> None: ...  # a window just closed is gone from the next picture


def clipboard_image_png(data):
    """Return PNG for a clipboard image, checking its size before Tk decodes it."""
    if len(data) > CLIPBOARD_IMAGE_MAX_BYTES:
        raise ValueError("Clipboard image is too large")
    if data.startswith(b"\xff\xd8\xff"):
        from .clipboard_jpeg import jpeg_to_png
        data = jpeg_to_png(data, CLIPBOARD_IMAGE_MAX_PIXELS)
    if len(data) < 33 or not data.startswith(PNG_SIGNATURE + b"\x00\x00\x00\x0dIHDR"):
        raise ValueError("Unsupported clipboard image")
    width, height = struct.unpack_from(">II", data, 16)
    if not width or not height or width * height > CLIPBOARD_IMAGE_MAX_PIXELS:
        raise ValueError("Invalid clipboard image dimensions")
    offset = len(PNG_SIGNATURE)
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        offset += length + 12
        if offset > len(data):
            break
        if kind == b"IEND" and length == 0:
            return data[:offset]
    raise ValueError("Incomplete clipboard PNG")


def clipboard_image_files(paths):
    images = []
    remaining = CLIPBOARD_IMAGE_MAX_BYTES
    for path in map(Path, paths):
        if path.suffix.casefold() not in CLIPBOARD_IMAGE_SUFFIXES:
            continue
        if not path.is_file():
            raise ValueError("Clipboard image file is unavailable")
        size = path.stat().st_size
        if size > remaining:
            raise ValueError("Clipboard images are too large")
        with path.open("rb") as source:
            data = source.read(size + 1)
        if len(data) != size:
            raise ValueError("Clipboard image file changed while reading")
        png = clipboard_image_png(data)
        remaining -= max(len(data), len(png))
        if remaining < 0:
            raise ValueError("Clipboard images are too large")
        images.append(png)
    return tuple(images)


def is_poe2_window(title):
    title = title.strip().casefold()
    return title == "path of exile 2" or title.startswith(
        ("path of exile 2 - ", "path of exile 2 – ", "path of exile 2 [", "path of exile 2 ("))


class FocusGate:
    """Whether the Runbook is "in front": PoE2 or one of the Runbook's own windows has the keyboard.

    Behind the options "Overlays nur über PoE2 und Runbook" and "Tasten nur in PoE2 und Runbook" (a player and Fabi,
    20.12.2026: the price check lay over the browser, and a hotkey H took every H typed elsewhere). The backends' hotkey
    threads hand it the window in front once a round. classify(window) names it "game", "runbook" or "other" (None: no
    answer). No window in front (0 or None, as during a switch) keeps the last answer; with empty_rounds it counts as
    another program once it lasts that many rounds (X11: with a Wayland program in front, some desktops leave
    _NET_ACTIVE_WINDOW empty; KWin names a window of its own).
    Until the first answer the Runbook counts as in front, as before the options.
    """

    RECHECK_ROUNDS = 25  # a window that counted as another program is looked at again (title set late)

    def __init__(self, classify, *, empty_rounds=None):
        self.classify = classify
        self.empty_rounds = empty_rounds
        self.front = None
        self.kind = "runbook"
        self.rounds = 0

    @property
    def active(self):
        return self.kind != "other"

    @property
    def game(self):
        return self.kind == "game"

    def update(self, front):
        """Note the window in front once a round. True when "in front" changed."""
        front = front or 0
        if front != self.front:
            self.front, self.rounds = front, 0
        else:
            self.rounds += 1
            if front and not (self.kind == "other" and self.rounds >= self.RECHECK_ROUNDS):
                return False
            if not front and self.rounds != self.empty_rounds:
                return False
        if front:
            kind = self.classify(front)
            self.rounds = 0
        else:
            kind = "other" if self.rounds == self.empty_rounds else None
        if kind is None:
            return False
        was, self.kind = self.active, kind
        return was != self.active


# Every mapped toplevel with Tk's -topmost, lowest first (wm stackorder). Tk keeps -topmost as the Runbook set it, also
# while a backend has the window out of the topmost band; Windows only knows the window's state right now.
TOPMOST_TOPLEVELS = ("set found {}\n"
                     "foreach window [wm stackorder .] {\n"
                     "    if {[wm attributes $window -topmost]} {lappend found [winfo id $window]}\n"
                     "}\n"
                     "set found")


def topmost_toplevels(root):
    """The native ids (winfo id) of the Runbook's windows that belong above others, lowest first. Tk thread only."""
    return [int(ident, 0) for ident in root.tk.splitlist(root.tk.eval(TOPMOST_TOPLEVELS))]


def is_poe_executable(name):
    executable = name.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return executable.removesuffix(".exe") in {
        "pathofexile", "pathofexile_steam", "pathofexilesteam", "pathofexile_x64", "pathofexile_x64steam",
        "pathofexile2", "pathofexile2_steam", "pathofexile2steam", "pathofexile2_x64", "pathofexile2_x64steam",
    }


def panel_bitmap(width, height, pixels):
    """Wrap a top-down BGRA image for the platform OCR decoder."""
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    return header + struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0,
                                len(pixels), 0, 0, 0, 0) + pixels


def bitmap_left(bitmap, width):
    """The left `width` pixels of a panel_bitmap, itself one; the same picture where it is no wider."""
    wide, high = struct.unpack_from("<ii", bitmap, 18)
    if width >= wide:
        return bitmap
    pixels = memoryview(bitmap)[54:]
    return panel_bitmap(width, -high, b"".join(pixels[row:row + width * 4] for row in range(0, len(pixels), wide * 4)))


def bitmap_ground(bitmap, left, top, width, height):
    """How bright (0 to 255) the ground of a line of text is in a panel_bitmap: the middle one of the brightnesses in its
    box, most of which is ground."""
    wide, high = struct.unpack_from("<ii", bitmap, 18)
    columns = range(max(0, left), min(wide, left + width), max(1, width // 60))
    rows = range(max(0, top), min(-high, top + height), max(1, height // 12))
    pixels = memoryview(bitmap)[54:]
    seen = sorted(sum(pixels[at:at + 3]) // 3 for row in rows for at in (4 * (row * wide + column) for column in columns))
    return seen[len(seen) // 2] if seen else 0


@lru_cache(maxsize=1)
def _migrate_windows_profile(legacy: Path, profile: Path) -> Path:
    def ignore_update_downloads(directory, _names):
        # An older updater may still be running from this folder during the first launch.
        return ("update-downloads",) if Path(directory) == legacy else ()

    try:
        profile.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".profile-migration-", dir=profile.parent) as staging:
            staged_profile = Path(staging) / profile.name
            shutil.copytree(legacy, staged_profile, symlinks=True, ignore=ignore_update_downloads)
            staged_profile.rename(profile)
    except OSError as error:
        if not profile.is_dir():
            logging.getLogger(__name__).warning("Runbook-Profil konnte nicht übernommen werden: %s", error)
            return legacy
    return profile


def windows_profile_dir(*, migrate: bool = False) -> Path:
    root = Path(os.environ["LOCALAPPDATA"])
    profile = root / "Buildschmiede" / "PoE2-Companion"
    legacy = root / "Bildschmiede" / "PoE2-Companion"
    if not profile.is_dir() and legacy.is_dir():
        return _migrate_windows_profile(legacy, profile) if migrate else legacy
    return profile


def data_dir(base_dir: Path, installed: bool) -> Path:
    """User data folder: per-user app data for the installed build, otherwise next to the app."""
    if installed and IS_WINDOWS:
        return windows_profile_dir(migrate=True)
    if installed:
        # Packaged Linux builds follow the XDG base directory convention.
        root = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        return Path(root) / "Buildschmiede" / "PoE2-Companion"
    return base_dir / "userdata"


def desktop_dir(environ=None, home=None, *, windows=None) -> Path:
    """The user's desktop folder (a desktop moved to OneDrive included, the XDG one on Linux); home without one.
    environ, home and windows stand in for this computer's in tests."""
    environ = os.environ if environ is None else environ
    windows = IS_WINDOWS if windows is None else windows
    real_home = home is None
    home = Path.home() if real_home else Path(home)
    if windows and real_home:
        try:
            import ctypes

            buffer = ctypes.create_unicode_buffer(260)
            # CSIDL_DESKTOPDIRECTORY: the folder the shell shows as the desktop.
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buffer) == 0 and buffer.value:
                return Path(buffer.value)
        except (AttributeError, OSError):
            pass
    if not windows:
        config = Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
        try:
            for line in config.read_text(encoding="utf-8").splitlines():
                if line.startswith("XDG_DESKTOP_DIR="):
                    value = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                    if value and Path(value).is_dir() and Path(value) != home:
                        return Path(value)
        except (OSError, UnicodeDecodeError):
            pass
    for name in ("Desktop", "Schreibtisch"):
        if (home / name).is_dir():
            return home / name
    return home


def send_command(name: str) -> bool:
    """Hand "settings" or "quit" to the running Runbook (Windows jump list). False: none runs that listens."""
    if IS_WINDOWS:
        from plattform.windows_shell import send_command as send

        try:
            return send(name)
        except OSError:
            return False
    return False


def set_app_id() -> None:
    """Group the guide windows under its own taskbar icon."""
    if IS_WINDOWS:
        from ctypes import windll
        windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


@lru_cache(maxsize=None)
def register_bundled_fonts(folder: Path) -> None:
    """Make bundled fonts available to this process before Tk chooses its fonts."""
    paths = tuple(sorted(folder.glob("*.ttf")))
    if not paths:
        return
    if IS_WINDOWS:
        from plattform.windows import register_private_fonts
    elif IS_LINUX:
        from plattform.linux import register_private_fonts
    else:
        return
    try:
        register_private_fonts(paths)
    except OSError as error:
        logging.warning("Mitgelieferte Schriften konnten nicht geladen werden: %s", error)


def frame_offset(window) -> tuple[int, int]:
    """(left, top) by which a mapped window lies inside a frame that Tk does not see.

    KWin under Wayland frames X11 windows without reparenting them: Tk reports such a window below its
    title bar, while geometry() places the frame. Subtract this from a read position before writing it
    back. Windows, reparenting window managers and windows without a frame give (0, 0).
    """
    if not IS_LINUX:
        return 0, 0
    from plattform.linux import frame_offset as linux_frame_offset
    return linux_frame_offset(window)


def frame_origin(window) -> tuple[int, int] | None:
    """Where geometry() would have to put a window that KWin frames without reparenting it, so that it
    stays where it is; None for any other window. It comes from the X server, because right after a
    request Tk still reports the requested position."""
    if not IS_LINUX:
        return None
    from plattform.linux import frame_origin as linux_frame_origin
    return linux_frame_origin(window)


def window_origin(window) -> tuple[int, int]:
    """The position to pass to geometry() so that a window with a title bar stays where it is.

    Use it instead of winfo_x()/winfo_y() wherever a read position is written back. Outside KWin's
    unreparented frames it is exactly (winfo_x(), winfo_y()).
    """
    return frame_origin(window) or (window.winfo_x(), window.winfo_y())


def place_window(window, x, y, width=None, height=None) -> None:
    """geometry() with a position, and with a size if given, for a window with a title bar.

    KWin under Wayland answers a request twice, and Tk waits for the first answer only. A late second one
    that arrives after the next geometry() but before Tk sends it puts the old position back in its place:
    the window then stays where it was or, as it grows, lands at the bottom of the screen. On KWin's frames
    the request therefore leaves at once; everywhere else this is geometry() alone.
    """
    window.geometry(f"+{x}+{y}" if width is None else f"{width}x{height}+{x}+{y}")
    if frame_origin(window) is not None:
        window.update_idletasks()


def drops_title_bar() -> bool:
    """True where a Runbook pop-up's brand line takes the place of the system's title bar, X and moving included
    (poe2_overlay_controls.title_close): Windows, see plattform.windows_caption.

    Elsewhere the title bar stays. X11 window managers know no frame without a title bar: KWin and others take a
    window's borders to resize it away together with its decoration (_MOTIF_WM_HINTS), so a pop-up could only be
    resized through shortcuts any more.
    """
    return IS_WINDOWS


def hide_title_bar(window) -> bool:
    """Takes the system's title bar off a mapped toplevel; frame, borders, taskbar entry and title stay. The frame
    keeps its place and gets shorter by the caption, the content moves up into its place and keeps its size. True
    once it is off (also when it went before), False where it stays: see drops_title_bar."""
    if not IS_WINDOWS:
        return False
    from plattform.windows_caption import hide_title_bar as hide
    return hide(window)


def forget_title_bar(window) -> None:
    """The toplevel of hide_title_bar closes: its frame window gets its own window procedure back."""
    if IS_WINDOWS:
        from plattform.windows_caption import forget_title_bar as forget
        forget(window)


def move_with_mouse(window) -> bool:
    """A press on a window's own title line (its brand line) moves it as a press on the title bar would: the system
    takes the held mouse button, with Aero Snap and moving between monitors. False where it cannot."""
    if not IS_WINDOWS:
        return False
    from plattform.windows_caption import move_window
    return move_window(window)


def title_double_click(window) -> bool:
    """A double click on a window's own title line as on the title bar: maximize and back where the window allows
    it. False where it cannot."""
    if not IS_WINDOWS:
        return False
    from plattform.windows_caption import double_click_window
    return double_click_window(window)


def keep_children_drawn(widget) -> None:
    """A Tk label or button leaves out what lies on it when it draws itself anew.

    Windows only: their windows lack WS_CLIPCHILDREN, so in the see-through HUD windows a new caption painted over the
    round corners placed on them, which stayed away (speedrun timer on a player's picture, 30.12.2026)."""
    if not IS_WINDOWS:
        return
    from plattform.windows import clip_children

    if widget.winfo_ismapped():
        clip_children(widget.winfo_id())
    else:
        # Asking for the window makes it: made ahead of its turn, the magnifier of the search bar stayed undrawn
        # after the start (Fabi, 30.12.2026).
        widget.bind("<Map>", lambda _event: clip_children(widget.winfo_id()), add="+")


def in_window_procedure() -> bool:
    """True while Python runs inside the window procedure that hide_title_bar gave a frame window: Windows calls it
    in the middle of Tcl, where no Python may call Tcl (poe2_overlay_controls.guard_tk_finalizers). False where no
    title bar went."""
    caption = sys.modules.get("plattform.windows_caption") if IS_WINDOWS else None
    return caption is not None and caption.in_window_procedure()


def create_native_overlay() -> NativeOverlay | None:
    if IS_WINDOWS:
        from plattform.windows import WindowsOverlay
        return WindowsOverlay()
    if IS_LINUX and os.environ.get("DISPLAY"):
        from plattform.linux import LinuxOverlay
        try:
            return LinuxOverlay()
        except OSError as error:
            logging.warning("X11-Anbindung nicht verfügbar, HUD läuft ohne Klickdurchlässigkeit: %s", error)
    return None
