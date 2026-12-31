"""Win32 window styles, monitor DPI and global guide shortcuts."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import logging
import os
import socket
import struct
import time
import zlib
from threading import Event, Thread
from types import SimpleNamespace

from plattform import (CLIPBOARD_IMAGE_MAX_BYTES, CLIPBOARD_IMAGE_MAX_PIXELS, PNG_SIGNATURE, FocusGate,
                       bitmap_ground, bitmap_left, clipboard_image_files, clipboard_image_png, is_poe2_window,
                       is_poe_executable, panel_bitmap, topmost_toplevels)
from .windows_panel_ocr import WindowsPanelOCR
from .windows_playstation import PlayStationPads
from .windows_shell import CommandEvents, TrayIcon, set_jump_list
from poe2_hotkeys import HUD_HOTKEYS, timer_bindings  # noqa: F401  (re-exported for older imports)
from poe2_hotkeys import (HIDEOUT_ACTION, HIDEOUT_COMMAND, ITEM_COPY_ACTIONS, ITEM_COPY_HANDS_WAIT,
                         ITEM_COPY_RETRY_LATEST, ITEM_COPY_RETRY_WAIT, ITEM_COPY_WAIT, HideoutHotkey,
                         HotkeyRegistrationError, HotkeyUpdates, ItemCopyHotkey, KEYPAD_ENTER, PAD_KEY, PAD_KNOWN,
                         PAD_MASK, PAD_TRIGGERS, PRICE_CLOSE_ACTION, PRICE_CLOSE_KEY, PadPresses, SYMBOL_KEY,
                         acts_everywhere, pad_close_pressed)
from poe2_overlay_version import APP_NAME, BUILD, BUILD_LABEL, LEGACY_WINDOW_TITLES, running_guide_build


WM_MOUSEWHEEL = 0x020A
CF_DIB = 8
CF_HDROP = 15
CF_DIBV5 = 17
GUIDE_WINDOWS = LEGACY_WINDOW_TITLES | {APP_NAME, f"{APP_NAME} – Kampagne", f"{APP_NAME} – Endgame & Atlas"}
# Window classes of tooltips: Windows 11 caption buttons ("Schließen") and the common controls.
TOOLTIP_CLASSES = frozenset({"MicrosoftWindowsTooltip", "tooltips_class32"})
WINDOW_PIXELS_LIMIT = 3840 * 2160  # largest window the HUD's OBS browser source reads
BOOK_MAX_WIDTH = 1920  # widest game picture the Runeshape book is read from (capture_game_book)
# How wide the open Runeshape book stands at the game's left edge, by the game's height (it ends at .69). Read with the
# scene beside it, Windows' text recognition took the picture for one turned by 24 degrees and read no more than a few
# scraps: at 14 of 15 presses of a player (BS-RC3H, 28.12.2026), in 6 of 31 frames of Fabi's video of 20.12.2026. The
# book alone was read upright in all 31, in a third of the time.
BOOK_SHARE = .72
# Hotkey id of Escape while a price window is open; the ids of the player's own shortcuts stay below it.
PRICE_CLOSE_IDENT = 0xBFFF
# How long buttons or a stick held without a change count as the controller in use (s, controller_last): a pad on the
# desk may lie on its trigger.
PAD_IN_USE = 1.0
# "Overlays nur über PoE2 und Runbook": the hotkey thread names the window in front (FocusGate, focus_front), the Tk
# thread that owns the windows lays them every OVERLAY_ROUND_MS (_keep_overlays): z-order only, and synchronous, so
# every round starts from the order Windows really has.
OVERLAY_FLAGS = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
OVERLAY_ROUND_MS = 50
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
GW_HWNDNEXT = 2
# The desktop takes the keyboard but stays at the bottom: the Runbook's windows only leave the topmost band there.
DESKTOP_CLASSES = frozenset({"Progman", "WorkerW"})


def _bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = args
    return function


def _dib_to_png(data):
    """Encode the padded BGR/BGRX rows used by Win32 screenshots."""
    if len(data) < 40:
        raise ValueError("Incomplete clipboard bitmap")
    header, width, height, planes, depth, compression = struct.unpack_from("<IiiHHI", data)
    if (header < 40 or header > len(data) or width <= 0 or not height or planes != 1
            or depth not in (24, 32) or compression not in (0, 3)):
        raise ValueError("Unsupported clipboard bitmap")
    rows = abs(height)
    if width * rows > CLIPBOARD_IMAGE_MAX_PIXELS:
        raise ValueError("Clipboard bitmap is too large")
    start = header
    if compression == 3:  # BI_BITFIELDS, with masks inside V4/V5 or after BITMAPINFOHEADER
        if len(data) < 52 or struct.unpack_from("<III", data, 40) != (0xFF0000, 0xFF00, 0xFF):
            raise ValueError("Unsupported clipboard bitmap colors")
        start = max(start, 52)
    stride = ((width * depth + 31) // 32) * 4
    if start + stride * rows > len(data):
        raise ValueError("Incomplete clipboard bitmap")
    step = depth // 8
    compressor = zlib.compressobj(3)
    compressed = bytearray()
    indices = range(rows - 1, -1, -1) if height > 0 else range(rows)
    for row in indices:
        offset = start + stride * row
        pixels = data[offset:offset + width * step]
        scanline = bytearray(width * 3 + 1)
        scanline[1::3] = pixels[2::step]
        scanline[2::3] = pixels[1::step]
        scanline[3::3] = pixels[::step]
        compressed.extend(compressor.compress(scanline))
    compressed.extend(compressor.flush())

    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(content, zlib.crc32(kind)))

    info = struct.pack(">IIBBBBB", width, rows, 8, 2, 0, 0, 0)
    return PNG_SIGNATURE + chunk(b"IHDR", info) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def clip_children(handle):
    """Gives a window WS_CLIPCHILDREN, see plattform.keep_children_drawn."""
    user = c.WinDLL("user32")
    style = _bind(user, "GetWindowLongW", w.LONG, w.HWND, c.c_int)(handle, -16)  # GWL_STYLE
    if style and not style & 0x02000000:
        _bind(user, "SetWindowLongW", w.LONG, w.HWND, c.c_int, w.LONG)(handle, -16, style | 0x02000000)


def register_private_fonts(paths) -> None:
    # GDI keeps a private copy for this process and releases it on exit.
    gdi = c.WinDLL("gdi32")
    register = _bind(gdi, "AddFontMemResourceEx", w.HANDLE, c.c_void_p, w.DWORD,
                     c.c_void_p, c.POINTER(w.DWORD))
    for path in paths:
        data = path.read_bytes()
        font_count = w.DWORD()
        if not register(c.create_string_buffer(data), len(data), None, c.byref(font_count)):
            logging.warning("Schrift konnte nicht geladen werden: %s", path.name)


class MonitorInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD),
    ]


class Message(c.Structure):
    _fields_ = [
        ("hwnd", w.HWND), ("message", w.UINT), ("wParam", w.WPARAM),
        ("lParam", w.LPARAM), ("time", w.DWORD), ("point", w.POINT), ("private", w.DWORD),
    ]


class MouseEvent(c.Structure):
    _fields_ = [
        ("point", w.POINT), ("data", w.DWORD), ("flags", w.DWORD),
        ("time", w.DWORD), ("extra_info", c.c_size_t),
    ]


class KeyInput(c.Structure):
    _fields_ = [("key", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra_info", c.c_size_t)]


class InputEvent(c.Structure):
    class Payload(c.Union):
        _fields_ = [("key", KeyInput), ("mouse", MouseEvent)]

    _fields_ = [("kind", w.DWORD), ("payload", Payload)]


class XInputState(c.Structure):
    # XINPUT_STATE with its XINPUT_GAMEPAD written out.
    _fields_ = [("packet", w.DWORD), ("buttons", w.WORD), ("left_trigger", w.BYTE), ("right_trigger", w.BYTE),
                ("thumb_lx", w.SHORT), ("thumb_ly", w.SHORT), ("thumb_rx", w.SHORT), ("thumb_ry", w.SHORT)]


class ControllerReader:
    """Buttons held on the controllers: Xbox and compatible pads through XInput, PlayStation pads through
    windows_playstation. A driver such as DS4Windows makes an XInput pad of a PlayStation one: its buttons are then
    the same ones twice. Reading never takes the buttons from the game. Empty slots are asked again only every few
    seconds, since XInput answers them slowly."""

    TRIGGER_THRESHOLD = 30  # XINPUT_GAMEPAD_TRIGGER_THRESHOLD
    STICK_PUSHED = 12000  # of 32767, well past XInput's own dead zones
    RESCAN = 2.0
    stick = False  # a stick was pushed as the buttons were last read

    def __init__(self):
        self.get_state = None
        for name in ("xinput1_4", "xinput9_1_0", "xinput1_3"):
            try:
                self.get_state = _bind(c.WinDLL(name), "XInputGetState", w.DWORD, w.DWORD, c.POINTER(XInputState))
                break
            except (OSError, AttributeError):
                continue
        self.playstation = PlayStationPads()
        self.connected = set()
        self.next_scan = 0.0

    def buttons(self):
        """Mask of the buttons held on any controller (PAD_BUTTONS bits), None where none can be read."""
        self.stick = False
        masks = [mask for mask in (self._xinput(), self.playstation.buttons()) if mask is not None]
        self.stick = self.stick or self.playstation.stick()
        return masks[0] | masks[-1] if masks else None

    def _xinput(self):
        if self.get_state is None:
            return None
        now = time.monotonic()
        slots = tuple(self.connected)
        if now >= self.next_scan:
            self.next_scan = now + self.RESCAN
            slots = range(4)
        state = XInputState()
        held = 0
        for slot in slots:
            if self.get_state(slot, c.byref(state)) == 0:  # ERROR_SUCCESS
                self.connected.add(slot)
                held |= state.buttons
                self.stick = self.stick or any(abs(way) > self.STICK_PUSHED for way in (
                    state.thumb_lx, state.thumb_ly, state.thumb_rx, state.thumb_ry))
                held |= PAD_TRIGGERS[0] if state.left_trigger > self.TRIGGER_THRESHOLD else 0
                held |= PAD_TRIGGERS[1] if state.right_trigger > self.TRIGGER_THRESHOLD else 0
            else:
                self.connected.discard(slot)
        return held & PAD_KNOWN


class PlayerWatch:
    """What the player does once the game got its Ctrl+C, over which the second one must not come (26.12.2026: with
    its Ctrl held a click moves an item out of the stash or to the vendor, and the item under the mouse is another
    one by then). look() is asked with every round of the hotkey thread."""

    REACH = 20  # px the mouse may shake
    OWN_KEYS = frozenset((0x11, 0xA2, 0x43))  # what the Runbook's own Ctrl+C pressed: Ctrl, its left one, C

    def __init__(self, overlay, target):
        self.overlay, self.target = overlay, target
        self.start = overlay.pointer()
        self.went_on = False
        # What was held already as the copy went out, such as a key to talk: no sign, but nothing is sent over it.
        self.held = {key for key, state in self._keys() if state & 0x8000}
        self.buttons, self.stick = overlay.pad_buttons, overlay.pad_stick

    @classmethod
    def moved(cls, start, point):
        """Whether the mouse went further than a hand shakes, also where one of the two places is unknown."""
        return start is None or point is None or max(abs(now - then) for now, then in zip(point, start)) > cls.REACH

    def _keys(self):
        # All of them in each round, so a key's "pressed since the last look" is from this watch's time.
        return [(key, self.overlay.key_state(key)) for key in range(1, 255)]

    def look(self, *, copying=False):
        """True once the player went on: another item, a click, a key, a controller button or stick, another window.
        copying: the Runbook holds its own Ctrl and C right now."""
        moved = self.moved(self.start, self.overlay.pointer())
        down = set()
        for key, state in self._keys():
            if copying and key in self.OWN_KEYS:
                continue
            if state & 0x8000:
                down.add(key)
            elif state & 1 and key not in self.held and key not in self.OWN_KEYS:
                down.add(key)  # pressed and let go between two looks
        # Only where the controller was used last: a pad beside the mouse that lies on its trigger is no hand on it.
        used = self.overlay.controller_last
        buttons, stick = used and self.overlay.pad_buttons, used and self.overlay.pad_stick
        self.went_on = (self.went_on or moved or self.overlay.foreground_window() != self.target
                        or bool(down - self.held) or bool(buttons & ~self.buttons) or stick and not self.stick)
        self.held &= down
        self.buttons &= buttons
        self.stick = self.stick and stick
        return self.went_on

    def hands_off(self):
        """Nothing is held at all, neither from before."""
        return not (self.look() or self.held or self.buttons or self.stick)


class WindowsOverlay:
    color_key = True  # the HUD's TRANSPARENT colour is invisible and lets clicks through
    # positioned_at reads the window's rectangle from Windows at once, and place() goes past Tk: OverlayLayout
    # checks the HUD's real width with both (OverlayLayout.repair_narrow).
    real_window_rect = True
    COLOR_KEY = 0x00010101
    LAYERED = 0x00080000
    APP_WINDOW = 0x00040000
    TOPMOST = 0x00000008
    TOOL_WINDOW = 0x00000080
    TRANSPARENT_STYLE = 0x00000020
    NO_ACTIVATE = 0x08000000
    PASS_THROUGH = TRANSPARENT_STYLE | NO_ACTIVATE
    controller_hotkeys = True
    game_chat_hotkey = True
    runeshape_reading = True  # the hotkey reads the Runeshape book on screen (Windows OCR)
    one_picture_per_press = False  # the book may take more (Fabi, 26.12.2026), over the stash and the Ritual none
    _shared_picture = None  # {window: (width, height, picture)} within one_picture
    own_windows_in_picture = True  # the picture is the screen's, with the Runbook's windows over the game
    well_reading = True
    atlas_reading = True  # the Atlas tree page takes the own tree over from a picture of the game
    companion_pids = frozenset()  # processes whose windows count as the Runbook's own (poe2_browser_window)
    price_close_active = False  # a price window is open: Escape and B close it, see set_price_close
    # Hotkeys another program registered first: the hotkey thread reads their keys' state instead, and both programs
    # act on the key (the Runeshape key's log names it).
    busy_hotkeys = frozenset()
    last_game = None  # the game window the last item check copied from
    # How often the Runbook sent a second Ctrl+C, and how often that one copied the item: then the game had missed the
    # first (Fabi, 19.12.2026). Both go to overlay_fehler.txt with each item saved that way.
    copy_retries = 0
    copy_rescues = 0
    pad_buttons = 0
    pad_stick = False  # as read with pad_buttons
    controller_last = False  # as of the latest hotkey: the mouse did not move since the controller's last button or stick
    controller_key = False  # the latest hotkey itself lies on the controller
    # (overlays, keys): only over and in PoE2 and the Runbook, see set_focus_rules. Off until the HUD sets them.
    focus_rules = (False, False)
    # (PoE2 or the Runbook in front, the window in front) as the hotkey thread last saw it; 0: none, a switch under way.
    focus_front = (True, 0)
    _overlay_root = None  # the Tk root whose thread lays the windows, and its pending round
    _overlay_job = None
    _overlay_failed = False  # a failed round is logged once

    def __init__(self):
        user = c.WinDLL("user32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        try:
            dpi_awareness = _bind(user, "SetProcessDpiAwarenessContext", w.BOOL, w.HANDLE)
            dpi_awareness(w.HANDLE(-4))  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            self.dpi_for_window = _bind(user, "GetDpiForWindow", w.UINT, w.HWND)
        except AttributeError:
            _bind(user, "SetProcessDPIAware", w.BOOL)()
            self.dpi_for_window = lambda hwnd: 0
        self.ancestor = _bind(user, "GetAncestor", w.HWND, w.HWND, w.UINT)
        self.monitor_from_window = _bind(user, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
        self.monitor_from_point = _bind(user, "MonitorFromPoint", w.HMONITOR, w.POINT, w.DWORD)
        self.monitor_from_rect = _bind(user, "MonitorFromRect", w.HMONITOR, c.POINTER(w.RECT), w.DWORD)
        self.monitor_info = _bind(user, "GetMonitorInfoW", w.BOOL, w.HMONITOR, c.POINTER(MonitorInfo))
        self.cursor_pos = _bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))
        self.window_from_point = _bind(user, "WindowFromPoint", w.HWND, w.POINT)
        self.window_rect = _bind(user, "GetWindowRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
        self.window_pos = _bind(user, "SetWindowPos", w.BOOL,
                                w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
        self.redraw_window = _bind(user, "RedrawWindow", w.BOOL, w.HWND, c.POINTER(w.RECT), w.HRGN, w.UINT)
        self.get_style = _bind(user, "GetWindowLongW", w.LONG, w.HWND, c.c_int)
        self.set_style = _bind(user, "SetWindowLongW", w.LONG, w.HWND, c.c_int, w.LONG)
        set_window_long = "SetWindowLongPtrW" if c.sizeof(c.c_void_p) == 8 else "SetWindowLongW"
        self.set_window_long_ptr = _bind(user, set_window_long, c.c_ssize_t, w.HWND, c.c_int, c.c_ssize_t)
        self.get_window = _bind(user, "GetWindow", w.HWND, w.HWND, w.UINT)
        self.create_window = _bind(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                                   c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        self.set_layered =_bind(user, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.COLORREF, w.BYTE, w.DWORD)
        self.get_layered = _bind(user, "GetLayeredWindowAttributes", w.BOOL, w.HWND, c.POINTER(w.COLORREF),
                                 c.POINTER(w.BYTE), c.POINTER(w.DWORD))
        self.register = _bind(user, "RegisterHotKey", w.BOOL, w.HWND, c.c_int, w.UINT, w.UINT)
        self.unregister = _bind(user, "UnregisterHotKey", w.BOOL, w.HWND, c.c_int)
        self.keyboard_layout = _bind(user, "GetKeyboardLayout", w.HANDLE, w.DWORD)
        self.scan_key = _bind(user, "VkKeyScanExW", w.SHORT, w.WCHAR, w.HANDLE)
        self.peek = _bind(user, "PeekMessageW", w.BOOL, c.POINTER(Message), w.HWND, w.UINT, w.UINT, w.UINT)
        self.key_state = _bind(user, "GetAsyncKeyState", w.SHORT, c.c_int)
        self.send_input = _bind(user, "SendInput", w.UINT, w.UINT, c.POINTER(InputEvent), c.c_int)
        self.clipboard_number = _bind(user, "GetClipboardSequenceNumber", w.DWORD)
        self.map_key = _bind(user, "MapVirtualKeyW", w.UINT, w.UINT, w.UINT)
        self.mouse_proc = c.WINFUNCTYPE(c.c_ssize_t, c.c_int, w.WPARAM, w.LPARAM)
        self.hook_mouse = _bind(user, "SetWindowsHookExW", w.HANDLE,
                                c.c_int, self.mouse_proc, w.HMODULE, w.DWORD)
        self.unhook_mouse = _bind(user, "UnhookWindowsHookEx", w.BOOL, w.HANDLE)
        self.next_mouse_hook = _bind(user, "CallNextHookEx", c.c_ssize_t,
                                     w.HANDLE, c.c_int, w.WPARAM, w.LPARAM)
        self.wait_input = _bind(user, "MsgWaitForMultipleObjectsEx", w.DWORD,
                                w.DWORD, c.POINTER(w.HANDLE), w.DWORD, w.DWORD, w.DWORD)
        self.module_handle = _bind(kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
        self.window_enum_proc = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        self.enum_windows = _bind(user, "EnumWindows", w.BOOL, self.window_enum_proc, w.LPARAM)
        self.top_window = _bind(user, "GetTopWindow", w.HWND, w.HWND)
        self.window_pid = _bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
        self.window_visible = _bind(user, "IsWindowVisible", w.BOOL, w.HWND)
        self.class_name = _bind(user, "GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.show_window = _bind(user, "ShowWindow", w.BOOL, w.HWND, c.c_int)
        self.open_process = _bind(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self.process_image = _bind(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR,
                                   c.POINTER(w.DWORD))
        self.window_title = _bind(user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.foreground_window = _bind(user, "GetForegroundWindow", w.HWND)
        self.set_foreground = _bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.is_window = _bind(user, "IsWindow", w.BOOL, w.HWND)
        self.is_iconic = _bind(user, "IsIconic", w.BOOL, w.HWND)
        self.client_rect = _bind(user, "GetClientRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
        self.client_to_screen = _bind(user, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT))
        self._book_ocr = None  # reads the Runeshape book (read_game_lines), started at its first use
        self.post_message = _bind(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self.create_event = _bind(kernel, "CreateEventW", w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
        self.signal = _bind(kernel, "SetEvent", w.BOOL, w.HANDLE)
        self.wait = _bind(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
        self.close_handle = _bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        shell = c.WinDLL("shell32", use_last_error=True)
        self._drag_query_file = _bind(shell, "DragQueryFileW", w.UINT, w.HANDLE, w.UINT, w.LPWSTR, w.UINT)
        self._open_clipboard = _bind(user, "OpenClipboard", w.BOOL, w.HWND)
        self._close_clipboard = _bind(user, "CloseClipboard", w.BOOL)
        self._get_clipboard_data = _bind(user, "GetClipboardData", w.HANDLE, w.UINT)
        self._global_size = _bind(kernel, "GlobalSize", c.c_size_t, w.HANDLE)
        self._global_lock = _bind(kernel, "GlobalLock", c.c_void_p, w.HANDLE)
        self._global_unlock = _bind(kernel, "GlobalUnlock", w.BOOL, w.HANDLE)
        register_format = _bind(user, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
        self._clipboard_image_formats = tuple(
            ident for name in ("PNG", "image/png", "JPEG", "JFIF", "image/jpeg")
            if (ident := register_format(name)))
        self.event = None
        self.capture_owner = None  # hidden owner of the windows OBS may capture, see set_click_mode
        self._gdi = None  # GDI calls for window_pixels, bound on first use
        self.commands = None  # commands a second start hands over, see plattform.windows_shell
        self.tray = None
        self.worker = None
        self.stop = Event()
        self.extra_hotkeys = {}
        self.hotkey_updates = HotkeyUpdates()
        self.item_copy_ready = Event()
        self.item_copy_state = self.item_copy_waiting = False
        self.wheel_target = None
        self.pad_buttons = 0  # held controller buttons as the hotkey thread last read them
        self._pad_capture = None  # reader for the options' hotkey fields, on the Tk thread

    def claim(self):
        deadline = time.monotonic() + 4
        requested = set()
        while True:
            c.set_last_error(0)
            handle = self.create_event(None, False, False, r"Local\terence.PoE2IngameGuide")
            error = c.get_last_error()
            if not handle:
                raise c.WinError(error)
            if error != 183:  # ERROR_ALREADY_EXISTS
                self.event = handle
                try:
                    self.commands = CommandEvents()
                except OSError:
                    logging.warning("Runbook-Befehle aus der Sprungliste sind nicht verfügbar.", exc_info=True)
                return True
            try:
                peer = self._running_overlay()
                if peer:
                    build, pid = peer
                    if build >= BUILD:
                        if not self.signal(handle):
                            raise c.WinError(c.get_last_error())
                        return False
                    if pid not in requested and self._request_guide_close(pid):
                        logging.info("Vorheriges Runbook-Fenster zum Schließen aufgefordert.")
                        requested.add(pid)
            finally:
                self.close_handle(handle)
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Eine andere Runbook-Instanz läuft noch. Beende ihn mit F10 und starte {BUILD_LABEL} erneut.")
            time.sleep(.08)

    def _running_overlay(self):
        listeners = self._local_listeners()
        pids = {pid for _, pid in listeners if pid != os.getpid()}
        windows = self._guide_windows(pids)
        peers = []
        for port, pid in listeners:
            if pid in windows:
                build = running_guide_build(port)
                if build is not None:
                    peers.append((build, pid))
        return max(peers, default=None, key=lambda peer: peer[0])

    def _local_listeners(self):
        ip_helper = c.WinDLL("iphlpapi")
        table = _bind(ip_helper, "GetExtendedTcpTable", c.c_uint32,
                      c.c_void_p, c.POINTER(c.c_uint32), w.BOOL, c.c_uint32, c.c_int, c.c_uint32)
        size = c.c_uint32()
        table(None, c.byref(size), False, socket.AF_INET, 3, 0)  # TCP_TABLE_OWNER_PID_LISTENER
        for _ in range(2):
            buffer = c.create_string_buffer(size.value)
            status = table(buffer, c.byref(size), False, socket.AF_INET, 3, 0)
            if status == 0:
                return self._loopback_listeners(buffer.raw)
            if status != 122:  # ERROR_INSUFFICIENT_BUFFER
                break
        return []

    @staticmethod
    def _loopback_listeners(data):
        if len(data) < 4:
            return []
        count, = struct.unpack_from("<I", data)
        row = struct.Struct("<6I")
        end = 4 + count * row.size
        if end > len(data):
            return []
        loopback = int.from_bytes(socket.inet_aton("127.0.0.1"), "little")
        return [
            (socket.ntohs(port & 0xffff), pid)
            for _, address, port, _, _, pid in row.iter_unpack(data[4:end])
            if address == loopback
        ]

    def _guide_windows(self, pids):
        windows = {}

        @self.window_enum_proc
        def find_window(hwnd, _):
            owner = w.DWORD()
            if not self.window_pid(hwnd, c.byref(owner)) or owner.value not in pids:
                return True
            title = c.create_unicode_buffer(96)
            if self.window_title(hwnd, title, len(title)) and title.value in GUIDE_WINDOWS:
                windows.setdefault(owner.value, hwnd)
            return True

        self.enum_windows(find_window, 0)
        return windows

    def hide_stale_tooltips(self):
        """Hide the tooltips this process still shows. Windows 11 leaves a caption button's tooltip ("Schließen")
        on screen when its window closes while the tooltip shows, until the mouse finds another caption button."""
        own, stale = os.getpid(), []

        @self.window_enum_proc
        def visit(hwnd, _):
            pid = w.DWORD()
            if self.window_pid(hwnd, c.byref(pid)) and pid.value == own and self.window_visible(hwnd):
                name = c.create_unicode_buffer(64)
                if self.class_name(hwnd, name, len(name)) and name.value in TOOLTIP_CLASSES:
                    stale.append(hwnd)
            return True

        self.enum_windows(visit, 0)
        for hwnd in stale:
            self.show_window(hwnd, 0)  # SW_HIDE; the tooltip shows again on the next hover
        return len(stale)

    def _request_guide_close(self, pid):
        window = self._guide_windows({pid}).get(pid)
        return bool(window and self.post_message(window, 0x0010, 0, 0))  # WM_CLOSE

    def recovery_requested(self):
        return self.event is not None and self.wait(self.event, 0) == 0

    def requested_commands(self):
        return self.commands.requested() if self.commands is not None else ()

    def show_tray_icon(self, root, image, activate, menu, *, icon=None):
        """The Runbook's icon beside the clock, from the .ico file; image serves the Linux tray."""
        if icon and self.tray is None:
            self.tray = TrayIcon(root, icon, APP_NAME, activate, menu)

    def set_jump_list(self, tasks, *, icon=None):
        from plattform import APP_USER_MODEL_ID

        set_jump_list(APP_USER_MODEL_ID, tasks, icon)

    def hwnd(self, window):
        child = window.winfo_id()
        return self.ancestor(child, 2) or child  # GA_ROOT

    def _clipboard_memory(self, handle):
        size = self._global_size(handle)
        if not size or size > CLIPBOARD_IMAGE_MAX_BYTES:
            raise ValueError("Invalid clipboard image size")
        address = self._global_lock(handle)
        if not address:
            raise OSError("Could not read the clipboard image")
        try:
            return c.string_at(address, size)
        finally:
            self._global_unlock(handle)

    def _clipboard_image_data(self, window):
        if not self._open_clipboard(self.hwnd(window)):
            return None, None
        try:
            for kind in (*self._clipboard_image_formats, CF_DIBV5, CF_DIB):
                if handle := self._get_clipboard_data(kind):
                    return kind, self._clipboard_memory(handle)
            if handle := self._get_clipboard_data(CF_HDROP):
                paths = []
                for index in range(self._drag_query_file(handle, 0xFFFFFFFF, None, 0)):
                    size = self._drag_query_file(handle, index, None, 0)
                    buffer = c.create_unicode_buffer(size + 1)
                    if self._drag_query_file(handle, index, buffer, len(buffer)):
                        paths.append(buffer.value)
                return CF_HDROP, paths
            return None, None
        finally:
            self._close_clipboard()

    def clipboard_images(self, window):
        kind, data = self._clipboard_image_data(window)
        if kind == CF_HDROP:
            return clipboard_image_files(data)
        if kind in (CF_DIB, CF_DIBV5):
            return (_dib_to_png(data),)
        return (clipboard_image_png(data),) if kind is not None else ()

    def work_area(self, *, rect=None, point=None, full_monitor=False):
        if point is not None:
            monitor = self.monitor_from_point(w.POINT(*point), 2)
        else:
            native_rect = w.RECT(*rect)
            monitor = self.monitor_from_rect(c.byref(native_rect), 2)
        info = MonitorInfo(size=c.sizeof(MonitorInfo))
        if monitor and self.monitor_info(monitor, c.byref(info)):
            bounds = info.monitor if full_monitor else info.work
            return bounds.left, bounds.top, bounds.right, bounds.bottom
        return None

    def display_bounds(self, window):
        info = MonitorInfo()
        info.size = c.sizeof(info)
        monitor = self.monitor_from_window(self.hwnd(window), 2)
        if self.monitor_info(monitor, c.byref(info)):
            r = info.monitor
            return r.left, r.top, r.right, r.bottom
        return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()

    def style_dialog(self, window, *, palette=None):
        # Supported attributes depend on the Windows build. The OS keeps its
        # standard title bar controls and ignores unsupported colour attributes.
        setter = _bind(c.WinDLL("dwmapi"), "DwmSetWindowAttribute", c.c_long,
                       w.HWND, w.DWORD, c.c_void_p, w.DWORD)
        colors = (0x44586D, 0x171717, 0xADCEE0)
        if palette:
            colors = tuple(int.from_bytes(bytes.fromhex(color[1:]), "little") for color in palette)
        hwnd = self.hwnd(window)
        for attribute, color in zip((20, 34, 35, 36), (1, *colors)):
            value = w.DWORD(color)
            setter(hwnd, attribute, c.byref(value), c.sizeof(value))

    def style_popup(self, window, *, border=None):
        # Windows 11 rounds the corners of a borderless popup like its own menus; older builds ignore it.
        setter = _bind(c.WinDLL("dwmapi"), "DwmSetWindowAttribute", c.c_long,
                       w.HWND, w.DWORD, c.c_void_p, w.DWORD)
        hwnd = self.hwnd(window)
        values = [(33, 3)]  # DWMWA_WINDOW_CORNER_PREFERENCE: DWMWCP_ROUNDSMALL
        if border:
            values.append((34, int.from_bytes(bytes.fromhex(border[1:]), "little")))
        for attribute, setting in values:
            value = w.DWORD(setting)
            setter(hwnd, attribute, c.byref(value), c.sizeof(value))

    def repaint_changed_only(self, window):
        # Tk's window classes carry CS_HREDRAW | CS_VREDRAW: every size change of a window made Windows repaint it
        # with all its content, although each Tk widget redraws itself when its own size changes. On a large
        # window that doubled the work of each drag step. The class style holds for every Tk window of the process.
        user = c.WinDLL("user32")
        try:
            get = _bind(user, "GetClassLongPtrW", c.c_size_t, w.HWND, c.c_int)
            put = _bind(user, "SetClassLongPtrW", c.c_size_t, w.HWND, c.c_int, c.c_size_t)
        except AttributeError:  # 32-bit Windows names them without Ptr
            get = _bind(user, "GetClassLongW", w.DWORD, w.HWND, c.c_int)
            put = _bind(user, "SetClassLongW", w.DWORD, w.HWND, c.c_int, w.DWORD)
        for hwnd in (self.hwnd(window), window.winfo_id()):  # the frame window and Tk's own windows
            style = get(hwnd, -26)  # GCL_STYLE
            if style & 0x3:
                put(hwnd, -26, style & ~0x3)

    def positioned_at(self, hwnd):
        rect = w.RECT()
        if self.window_rect(hwnd, c.byref(rect)):
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        return None

    def _window_gdi(self):
        if self._gdi is None:
            user, gdi = c.WinDLL("user32"), c.WinDLL("gdi32")
            hdc, handle = w.HDC, w.HANDLE
            self._gdi = SimpleNamespace(
                window_dc=_bind(user, "GetWindowDC", hdc, w.HWND),
                release_dc=_bind(user, "ReleaseDC", c.c_int, w.HWND, hdc),
                create_dc=_bind(gdi, "CreateCompatibleDC", hdc, hdc),
                delete_dc=_bind(gdi, "DeleteDC", w.BOOL, hdc),
                select=_bind(gdi, "SelectObject", handle, hdc, handle),
                delete=_bind(gdi, "DeleteObject", w.BOOL, handle),
                dib=_bind(gdi, "CreateDIBSection", handle, hdc, c.c_void_p, w.UINT, c.POINTER(c.c_void_p),
                          handle, w.DWORD),
                copy=_bind(gdi, "BitBlt", w.BOOL, hdc, c.c_int, c.c_int, c.c_int, c.c_int, hdc, c.c_int, c.c_int,
                           w.DWORD),
                flush=_bind(gdi, "GdiFlush", w.BOOL))
        return self._gdi

    def window_pixels(self, window, content=False):
        """The window's own pixels and screen rect for the HUD's OBS browser source, or None.

        BitBlt reads the surface DWM keeps for the window, in about a millisecond and also below other windows;
        neither the game nor another program comes along. Windows applies colour key and window alpha only on
        screen, so TRANSPARENT stays #010101 here. content: only the Tk window inside the frame, without the title
        bar and borders of a window with frame (a price check). Returns (x, y, width, height, pixels) with rows
        top-down and each pixel as B, G, R, 0.
        """
        hwnd = window.winfo_id() if content else self.hwnd(window)
        rect = self.positioned_at(hwnd)
        if not rect or rect[2] <= 0 or rect[3] <= 0 or rect[2] * rect[3] > WINDOW_PIXELS_LIMIT:
            return None
        width, height = rect[2], rect[3]
        gdi = self._window_gdi()
        source = gdi.window_dc(hwnd)
        if not source:
            return None
        memory = bitmap = old = None
        try:
            memory = gdi.create_dc(source)
            if not memory:
                return None
            pixels = c.c_void_p()
            header = c.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0))
            bitmap = gdi.dib(source, header, 0, c.byref(pixels), None, 0)
            if not bitmap or not pixels:
                return None
            old = gdi.select(memory, bitmap)
            if not old or not gdi.copy(memory, 0, 0, width, height, source, 0, 0, 0x00CC0020):  # SRCCOPY
                return None
            gdi.flush()
            return (*rect, c.string_at(pixels, width * height * 4))
        finally:
            if old:
                gdi.select(memory, old)
            if bitmap:
                gdi.delete(bitmap)
            if memory:
                gdi.delete_dc(memory)
            gdi.release_dc(hwnd, source)

    def window_alpha(self, window):
        """The alpha Windows lays over the window on screen, 0-255, for the HUD's OBS browser source."""
        hwnd = self.hwnd(window)
        if not self.get_style(hwnd, -20) & self.LAYERED:  # GWL_EXSTYLE
            return 255
        key, alpha, flags = w.COLORREF(), w.BYTE(), w.DWORD()
        if not self.get_layered(hwnd, c.byref(key), c.byref(alpha), c.byref(flags)):
            return 255
        return alpha.value if flags.value & 2 else 255  # LWA_ALPHA

    def game_panel_view(self):
        hwnd = self.foreground_window()
        title = c.create_unicode_buffer(128)
        if not hwnd or not self.window_title(hwnd, title, len(title)) or not is_poe2_window(title.value):
            return None
        return self._window_view(hwnd)

    def game_book_view(self):
        """The game window for the Runeshape key: the game in front, or, while a Runbook window has the keyboard (a
        price check opened from a gem's chip, a click into the HUD), the game under the mouse. Its picture is read the
        same, the Runbook's window in it."""
        view = self.game_panel_view()
        if view is not None or not self._own_foreground():
            return view
        hwnd = self._game_under_mouse()
        return self._window_view(hwnd) if hwnd else None

    def foreground_program(self):
        """The program whose window has the keyboard, for the log of a key that found no game: its file name,
        "Runbook" for the Runbook's own windows, None when unknown."""
        hwnd = self.foreground_window()
        pid = w.DWORD()
        if not hwnd or not self.window_pid(hwnd, c.byref(pid)) or not pid.value:
            return None
        if pid.value == os.getpid():
            return "Runbook"
        handle = self.open_process(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            name = c.create_unicode_buffer(1024)
            length = w.DWORD(len(name))
            return name.value.rsplit("\\", 1)[-1] if self.process_image(handle, 0, name, c.byref(length)) else None
        finally:
            self.close_handle(handle)

    # Only over and in PoE2 and the Runbook ---------------------------------------------------------------------------

    def set_focus_rules(self, window, *, overlays, keys):
        """The hotkey thread names the window in front within a round (FocusGate) and applies the keys rule itself.
        The overlays rule runs in the Tk thread of window, the Tk root: every OVERLAY_ROUND_MS while it is on, and
        once more when it goes off, so every window Tk keeps -topmost is back in the topmost band."""
        was = self.focus_rules[0]
        self.focus_rules = (bool(overlays), bool(keys))
        if window is not None:
            self._overlay_root = window
        if overlays and self._overlay_job is None:
            self._overlay_round()
        elif not overlays and was:
            self._stop_overlay_rounds()

    def _overlay_round(self):
        self._overlay_job = None
        root = self._overlay_root
        if not self.focus_rules[0] or root is None:
            return
        try:
            if not root.winfo_exists():
                return
        except Exception:  # the Tk root is gone
            return
        try:
            self._keep_overlays(root)
        except Exception:
            if not self._overlay_failed:
                self._overlay_failed = True
                logging.exception("Overlays nur über PoE2 und Runbook: Fenster nicht gelegt.")
        self._overlay_job = root.after(OVERLAY_ROUND_MS, self._overlay_round)

    def _stop_overlay_rounds(self):
        root, job = self._overlay_root, self._overlay_job
        self._overlay_job = None
        if root is None:
            return
        try:
            if job is not None:
                root.after_cancel(job)
            if root.winfo_exists():
                self._keep_overlays(root, front=(True, 0))
        except Exception:
            logging.exception("Overlays nur über PoE2 und Runbook: Fenster nicht zurückgelegt.")

    def _front_kind(self, hwnd):
        """FocusGate's name for the window in front: "runbook", "game" (title and process of PoE2, as for /hideout) or
        "other". A window title alone is not the game: a browser tab may carry it."""
        pid = w.DWORD()
        if not self.window_pid(hwnd, c.byref(pid)) or not pid.value:
            return None
        if pid.value == os.getpid() or pid.value in self.companion_pids:
            return "runbook"
        title = c.create_unicode_buffer(128)
        if (self.window_title(hwnd, title, len(title)) and is_poe2_window(title.value)
                and self._game_process(hwnd) is not False):
            return "game"
        return "other"

    def _class_of(self, hwnd):
        name = c.create_unicode_buffer(64)
        return name.value if self.class_name(hwnd, name, len(name)) else ""

    def _keep_overlays(self, root, front=None):
        """One round of "Overlays nur über PoE2 und Runbook", in the Tk thread. Which windows belong in the topmost
        band says Tk's own -topmost (topmost_toplevels), not what Windows shows right now.

        PoE2 or the Runbook in front: when one of them is out of the band, all go back, lowest first, so they keep
        their order. Another program in front: the ones above it lie directly below it, lowest first; that program
        covers them like any other window, over PoE2 behind it they stay visible (a second monitor). In front of the
        desktop or a topmost window (taskbar, Alt+Tab) they only leave the topmost band.

        Fabi, 20.12.2026: after a click into another program the HUD stayed invisible but clickable. Read on his PC
        with PoE2 in front: the HUD and its backdrop out of the band below the game, the HUD's own click window
        (alpha 1/255, owned by the HUD) back in the band above it. Before, the hotkey thread laid the windows from
        outside, posted to the Tk thread and judged from z-orders read meanwhile, and gave the band back only to the
        windows it had noted there itself. Returns how many windows moved."""
        active, front = self.focus_front if front is None else front
        windows = [self.ancestor(ident, 2) or ident for ident in topmost_toplevels(root)]
        if not windows:
            return 0
        topmost = [bool(self.get_style(hwnd, -20) & self.TOPMOST) for hwnd in windows]
        if active:
            if all(topmost):
                return 0
            moving, after = windows, HWND_TOPMOST
        elif not front:
            return 0  # a switch under way
        elif self.get_style(front, -20) & self.TOPMOST or self._class_of(front) in DESKTOP_CLASSES:
            moving, after = [hwnd for hwnd, up in zip(windows, topmost) if up], HWND_NOTOPMOST
        else:
            above = self._windows_above(front)
            if above is None:
                return 0  # the window in front is gone
            moving, after = [hwnd for hwnd in windows if hwnd in above], front
        for hwnd in moving:
            self.window_pos(hwnd, after, 0, 0, 0, 0, OVERLAY_FLAGS)
        return len(moving)

    def _windows_above(self, front):
        """Every window above front, walking down from the top of the z-order; None when front is not found."""
        above, hwnd = set(), self.top_window(None)
        for _ in range(4096):
            if not hwnd:
                return None
            if hwnd == front:
                return above
            above.add(hwnd)
            hwnd = self.get_window(hwnd, GW_HWNDNEXT)
        return None

    def _suspend_hotkeys(self, registered):
        """Another program is in front: its keys reach it unchanged, except those that bring the HUD back
        (acts_everywhere). `registered` stays as it is for the return."""
        for ident, held in registered.items():
            if not acts_everywhere(*held):
                self.unregister(None, ident)

    def _resume_hotkeys(self, registered, fallback, down, lost):
        """PoE2 or the Runbook came forward: the same registrations again. A key another program took meanwhile is
        read from the keyboard instead, as at the start, and tried again at the next return (lost)."""
        retry, kept = sorted(lost), {}
        for ident, (action, binding) in registered.items():
            modifiers, key = binding
            if acts_everywhere(action, binding) or self.register(None, ident, modifiers | 0x4000, key):  # MOD_NOREPEAT
                kept[ident] = action, binding
            else:
                fallback[action] = binding
                down[action] = True  # a key still held does not count
                lost.add(action)
                logging.warning("Hotkey %s belegt. Tastenzustand wird als Ersatz gelesen.", action)
        for action in retry:
            binding = fallback.get(action)
            if binding is None or binding[1] >= PAD_KEY:
                lost.discard(action)
                continue
            ident = next(value for value in range(0x100, PRICE_CLOSE_IDENT) if value not in kept)
            if self.register(None, ident, binding[0] | 0x4000, binding[1]):
                kept[ident] = action, binding
                del fallback[action]
                lost.discard(action)
        return kept

    def _window_view(self, hwnd):
        rect, point = w.RECT(), w.POINT()
        if not self.client_rect(hwnd, c.byref(rect)) or not self.client_to_screen(hwnd, c.byref(point)):
            return None
        width, height = rect.right, rect.bottom
        if width < 640 or height < 360:
            return None
        return hwnd, point.x, point.y, width, height

    def _focused_game_chat(self):
        view = self.game_panel_view()
        return view[0] if view and self._game_process(view[0]) else None

    def _game_under_mouse(self):
        """The game window under the mouse, also while another window has the keyboard."""
        point = w.POINT()
        if not self.cursor_pos(c.byref(point)):
            return None
        hwnd = self.ancestor(self.window_from_point(point), 2)  # GA_ROOT
        title = c.create_unicode_buffer(128)
        if (not hwnd or self.is_iconic(hwnd) or not self.window_title(hwnd, title, len(title))
                or not is_poe2_window(title.value)):
            return None
        return hwnd if self._game_process(hwnd) else None

    def _game_process(self, hwnd):
        pid = w.DWORD()
        self.window_pid(hwnd, c.byref(pid))
        handle = self.open_process(0x1000, False, pid.value) if pid.value else None  # QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            name = c.create_unicode_buffer(1024)
            length = w.DWORD(len(name))
            return bool(self.process_image(handle, 0, name, c.byref(length)) and is_poe_executable(name.value))
        finally:
            self.close_handle(handle)

    def _send_hideout(self, target, registered):
        if self.foreground_window() != target:
            return
        # Unicode input keeps the slash independent of the keyboard layout and the clipboard.
        keys = [(0x0D, 0, 0), *((0, ord(char), 4) for char in HIDEOUT_COMMAND), (0x0D, 0, 0)]
        events = (InputEvent * (2 * len(keys)))()
        for index, (key, scan, flags) in enumerate(keys):
            events[2 * index] = InputEvent(1, InputEvent.Payload(key=KeyInput(key, scan, flags)))
            events[2 * index + 1] = InputEvent(1, InputEvent.Payload(key=KeyInput(key, scan, flags | 2)))
        # A registered bare Enter would intercept our own chat opener and submit.
        skipped = [ident for ident, (_, binding) in registered.items()
                   if binding == (0, 0x0D) and self.unregister(None, ident)]
        try:
            if self.foreground_window() == target:
                self.send_input(len(events), events, c.sizeof(InputEvent))
        finally:
            for ident in skipped:
                self.register(None, ident, 0x4000, 0x0D)  # MOD_NOREPEAT

    copy_retry = "send"  # what item_copy_retry said last
    copy_look = None  # what item_copy_look said for the latest press
    item_copy_presses = 0  # of the keys that copy an item, counted before the guide hears of the press

    def allow_item_copy(self):
        self.copy_retry = "send"
        self.item_copy_ready.set()

    def item_copy_look(self, word):
        self.copy_look = word

    def item_copy_retry(self, word):
        self.copy_retry = word

    def set_price_close(self, active):
        self.price_close_active = bool(active)

    noted_front = None

    def note_game(self):
        """Remembers the game while it is in front, for return_to_game without an item before it."""
        front = self.foreground_window()
        if front != self.noted_front:
            self.noted_front = front
            if front and self._front_kind(front) == "game":
                self.last_game = front

    def return_to_game(self, companion=False):
        """The price window of an item from the game closed: the game takes the keyboard back, which Windows would
        otherwise hand to the HUD. Only while a Runbook window has it, never away from another program. companion:
        only while the browser's window has it, whose page in the HUD closes."""
        game = self.last_game
        own = self._own_foreground(companion) and not (companion and self._own_foreground())
        if game and own and self.is_window(game) and not self.is_iconic(game):
            self.set_foreground(game)

    def _pid_of(self, hwnd):
        pid = w.DWORD()
        return pid.value if hwnd and self.window_pid(hwnd, c.byref(pid)) else None

    def front_pid(self):
        return self._pid_of(self.foreground_window())

    def window_pid_at(self, point):
        """Of the window itself: the parts of a page belong to the engine's processes."""
        return self._pid_of(self.ancestor(self.window_from_point(w.POINT(*point)), 2))  # GA_ROOT

    def _own_foreground(self, companion=False):
        pid = w.DWORD()
        hwnd = self.foreground_window()
        return bool(hwnd) and self.window_pid(hwnd, c.byref(pid)) != 0 and (
            pid.value == os.getpid() or companion and pid.value in self.companion_pids)

    def _item_copy_target(self):
        """The game the item check copies from: the one in front, or, while its price window holds the keyboard,
        the game the last item came from. The copy then brings the game forward first."""
        if target := self._focused_game_chat():
            return target
        if not self._own_foreground(companion=True):
            return None
        game = self.last_game
        if game and self.price_close_active and self.is_window(game) and not self.is_iconic(game):
            return game
        # A click into the HUD keeps the keyboard with the Runbook: the game still shows the item under the mouse
        # but gets no keys, neither the Runbook's Ctrl+C nor the player's own. Over the game, it comes forward.
        return self._game_under_mouse()

    def clipboard_sequence(self):
        return int(self.clipboard_number())

    item_copy_waiting = False
    item_copy_reason = None

    def item_copy_busy(self):
        return self.item_copy_state

    def item_copy_unsent(self):
        return self.item_copy_waiting

    def item_copy_failure(self):
        return self.item_copy_reason

    def _note_copy_failure(self, reason):
        self.item_copy_reason = reason

    def _copy_game_item(self, target, registered, watch=None):
        """Ctrl+C to the focused game, which copies the item under the mouse. Returns the clipboard's copy counter
        from before, or None when the game was not in front. watch: the second try (_press_copy), sent only where the
        player did nothing since the first one and holds nothing (PlayerWatch)."""
        if self.foreground_window() != target:
            return None
        before = self.clipboard_number()
        # A Runbook shortcut on Ctrl+C would intercept the copy.
        skipped = [ident for ident, (_, binding) in registered.items()
                   if binding == (2, 0x43) and self.unregister(None, ident)]
        try:
            if self.foreground_window() != target or watch is not None and not watch.hands_off():
                return None
            if self._press_copy(watch) is False:
                return None
        finally:
            for ident in skipped:
                self.register(None, ident, 0x4000 | 2, 0x43)  # MOD_NOREPEAT | MOD_CONTROL
        return before

    def _copy_rescued(self):
        """Only now it is known that the game missed the first Ctrl+C: over no item neither of the two copies."""
        self.copy_rescues += 1
        logging.info("Item-Kopie: Das Spiel hat das erste Strg+C verpasst, das zweite hat kopiert (%d von %d zweiten "
                     "Versuchen seit dem Start).", self.copy_rescues, self.copy_retries)

    def _press_copy(self, watch=None):
        """Ctrl+C as four key events with scan codes, a few milliseconds apart. In a single batch the game can
        read Ctrl as already released when it handles the C, and then copies nothing. watch, for the second try: Ctrl
        stays .12 s after the C went down, over a few slow frames of the game (at a vendor it missed both quick tries,
        HotteMaxx, 20.12.2026), and not longer: a click meanwhile is one with Ctrl. Both are let go at once where the
        player does something. False where that was before the C: then none went out. Whatever happens in between, no
        key stays down."""
        keys = ((0x11, 0, .03, .03), (0x43, 0, .03, .08), (0x43, 2, 0, .04), (0x11, 2, 0, 0))
        down = []

        def send(key, flags):
            event = (InputEvent * 1)(InputEvent(1, InputEvent.Payload(key=KeyInput(key, self.map_key(key, 0), flags))))
            self.send_input(1, event, c.sizeof(InputEvent))

        try:
            for key, flags, quick, patient in keys:
                if watch is not None and key == 0x43 and not flags and watch.look(copying=True):
                    return False
                if not flags:
                    down.append(key)
                send(key, flags)
                if flags:
                    down.remove(key)
                if watch is None:
                    if quick:
                        time.sleep(quick)
                    continue
                for _ in range(round(patient / .01)):
                    if watch.look(copying=True):
                        break
                    time.sleep(.01)
            return True
        finally:
            for key in reversed(down):
                send(key, 2)

    @contextmanager
    def one_picture(self):
        """Every capture within is cut from one picture per game window: the stash and the book of one press of the key."""
        self._shared_picture = {}
        try:
            yield
        finally:
            self._shared_picture = None

    def _capture_game_area(self, view, area, max_width, *, behind_own=False):
        hwnd, _, _, width, height = view
        if self.foreground_window() != hwnd and not (behind_own and self._own_foreground()):
            return None
        shared = self._shared_picture
        if shared is None:
            return self._picture(view, area, max_width)
        if hwnd not in shared:
            shared[hwnd] = self._picture(view, (0, 0, width, height), width)
        whole = shared[hwnd]
        if whole is None or area == (0, 0, width, height) and max_width >= width:
            return whole
        return self._picture(view, area, max_width, whole)

    def _picture(self, view, area, max_width, whole=None):
        """(width, height, BGRA rows top-down) of the game's `area`, at most `max_width` wide: from the screen, or from
        `whole`, a picture of the game's window taken before."""
        _, screen_x, screen_y, _, _ = view
        user, gdi = c.WinDLL("user32"), c.WinDLL("gdi32")
        hdc, handle, integer = w.HDC, w.HANDLE, c.c_int
        get_dc = _bind(user, "GetDC", hdc, w.HWND)
        release_dc = _bind(user, "ReleaseDC", integer, w.HWND, hdc)
        create_dc = _bind(gdi, "CreateCompatibleDC", hdc, hdc)
        delete_dc = _bind(gdi, "DeleteDC", w.BOOL, hdc)
        select = _bind(gdi, "SelectObject", handle, hdc, handle)
        delete = _bind(gdi, "DeleteObject", w.BOOL, handle)
        dib = _bind(gdi, "CreateDIBSection", handle, hdc, c.c_void_p, w.UINT, c.POINTER(c.c_void_p), handle, w.DWORD)
        scale = _bind(gdi, "SetStretchBltMode", integer, hdc, integer)
        copy = _bind(gdi, "StretchBlt", w.BOOL, hdc, integer, integer, integer, integer, hdc,
                     integer, integer, integer, integer, w.DWORD)
        flush = _bind(gdi, "GdiFlush", w.BOOL)
        x, y, width, height = area
        out_w = min(width, max_width)
        out_h = round(height * out_w / width)
        screen = get_dc(None)
        if not screen:
            return None
        held = []  # (memory, bitmap, the bitmap it had before)

        def canvas(wide, high):
            """A picture in memory to draw on, and where its pixels are."""
            pixels, memory = c.c_void_p(), create_dc(screen)
            if not memory:
                return None, None
            header = c.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0))
            bitmap = dib(screen, header, 0, c.byref(pixels), None, 0)
            old = select(memory, bitmap) if bitmap and pixels else None
            held.append((memory, bitmap, old))
            return (memory, pixels) if old else (None, None)

        try:
            memory, pixels = canvas(out_w, out_h)
            source, left, top = screen, screen_x + x, screen_y + y
            if memory and whole is not None:
                source, data = canvas(*whole[:2])
                left, top = x, y
                if source:
                    c.memmove(data, whole[2], len(whole[2]))
            if memory and source:
                scale(memory, 4)  # HALFTONE
                # Once layered windows such as the HUD stayed out of a SRCCOPY. The desktop is composed now, and they are
                # on the picture (Fabi's stash scans, 25.12.2026: the HUD's button and an old note).
                if copy(memory, 0, 0, out_w, out_h, source, left, top, width, height, 0x00CC0020):
                    flush()
                    data = c.string_at(pixels, out_w * out_h * 4)
                    # A blank frame is common when the graphics driver withholds the game surface.
                    if any(data[i:i+3] != data[:3] for i in range(0, len(data), 4092)):
                        return out_w, out_h, data
            return None
        finally:
            for memory, bitmap, old in held:
                if old:
                    select(memory, old)
                if bitmap:
                    delete(bitmap)
                delete_dc(memory)
            release_dc(None, screen)

    def capture_game_book(self, view, area=None):
        """The game picture without the Runbook's layered windows (HUD, chips, notes), for read_game_lines; None
        while neither the game nor a Runbook window is in front (game_book_view) or the driver withholds the game's
        picture. Wide pictures shrink to BOOK_MAX_WIDTH: the book's lines stay large enough to read and the OCR stays
        fast. area: only this part of the game (x, y, width, height), such as the Atlas tree's counter, which a wide
        screen shrunk as a whole would make too small to read."""
        _, screen_x, screen_y, width, height = view
        left, top, width, height = area or (0, 0, width, height)
        frame = self._capture_game_area(view, (left, top, width, height), BOOK_MAX_WIDTH, behind_own=True)
        if not frame:
            return None
        out_w, out_h, data = frame
        return panel_bitmap(out_w, out_h, data), screen_x + left, screen_y + top, width / out_w

    def book_part(self, capture):
        """The left part of a capture_game_book picture, BOOK_SHARE of its height wide: the open book without the scene
        beside it, for a reading of its own (read_game_lines)."""
        bitmap, x, y, scale = capture
        return bitmap_left(bitmap, round(abs(c.c_int.from_buffer_copy(bitmap, 22).value) * BOOK_SHARE)), x, y, scale

    def line_ground(self, capture, box):
        """How bright (0 to 255) a capture_game_book picture is behind the box (left, top, width, height) on screen."""
        bitmap, x, y, scale = capture
        left, top, width, height = box
        return bitmap_ground(bitmap, round((left - x) / scale), round((top - y) / scale), round(width / scale),
                             round(height / scale))

    def screen_drawn(self):
        """Waits until the desktop is drawn anew, twice to be sure (some 20 ms): a window just closed is then gone from
        the next picture of the game."""
        try:
            flush = _bind(c.WinDLL("dwmapi"), "DwmFlush", c.c_long)
            if not flush():
                flush()
        except (AttributeError, OSError):
            logging.debug("DwmFlush fehlt.", exc_info=True)

    def capture_game_screen(self, view, height=1080):
        """The whole game picture, scaled to about `height` pixels high (never enlarged): (width, height, BGRA rows
        top-down) for poe2_atlas_import and the stash value. None while the game is not in front. The Runbook's own
        windows over the game are on it (own_windows_in_picture)."""
        _, _, _, width, full_height = view
        target = max(1, round(width * min(1.0, height / full_height)))
        return self._capture_game_area(view, (0, 0, width, full_height), target)

    def read_game_lines(self, capture):
        """((text, x, y, width, height), ...) of every line of text in a capture_game_book picture, on screen."""
        if self._book_ocr is None:
            self._book_ocr = WindowsPanelOCR()
        bitmap, x, y, scale = capture
        return tuple((text, round(x + left * scale), round(y + top * scale), round(width * scale),
                      round(height * scale)) for text, left, top, width, height in self._book_ocr.read_lines(bitmap))

    def place(self, hwnd, x, y, width, height):
        if not self.window_pos(hwnd, None, x, y, width, height, 0x0004 | 0x0010):
            raise c.WinError(c.get_last_error())

    def move_child(self, widget, x, y):
        """Move a Tk child window now; Tk applies the same position on its next layout pass."""
        self.window_pos(widget.winfo_id(), None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # NOSIZE | NOZORDER | NOACTIVATE

    def set_input_region(self, window, rectangles):
        """Not needed on Windows: the colour key and the click-target window route the input."""

    def set_opacity(self, window, alpha):
        """Apply the colour key and window alpha to an already layered window."""
        self.set_layered(self.hwnd(window), self.COLOR_KEY, alpha, 3)  # LWA_COLORKEY | LWA_ALPHA

    def place_below(self, handle, window, rect):
        """The window `handle` of another process at rect directly below ours. Posted: one that hangs holds nothing up."""
        top = self.hwnd(window)
        flags = 0x0010 | 0x4000  # NOACTIVATE | ASYNCWINDOWPOS
        below = self.get_window(top, 2)  # GW_HWNDNEXT
        for _ in range(40):  # what is not visible (the keyboard's own windows) does not count
            if not below or below == handle or self.window_visible(below):
                break
            below = self.get_window(below, 2)
        if below == handle:
            if self.positioned_at(handle) == tuple(rect):
                return
            flags |= 0x0004  # NOZORDER
        self.window_pos(handle, top, *rect, flags)

    def stack_below(self, window, target, rect):
        """Place the window at rect directly below the native target window."""
        self.window_pos(self.hwnd(window), target, *rect, 0x0010)  # SWP_NOACTIVATE

    def pointer(self):
        point = w.POINT()
        if self.cursor_pos(c.byref(point)):
            return point.x, point.y
        return None

    def mouse_button_held(self):
        return any(self.key_state(key) & 0x8000 for key in (0x01, 0x02))  # VK_LBUTTON, VK_RBUTTON

    def control_held(self):
        return bool(self.key_state(0x11) & 0x8000)  # VK_CONTROL

    def _style(self, hwnd):
        c.set_last_error(0)
        style = self.get_style(hwnd, -20)  # GWL_EXSTYLE
        if not style and c.get_last_error():
            raise c.WinError(c.get_last_error())
        return style

    def _set_extended_style(self, hwnd, style):
        c.set_last_error(0)
        if not self.set_style(hwnd, -20, style) and c.get_last_error():
            raise c.WinError(c.get_last_error())

    def _capture_owner(self):
        """The hidden owner of capturable windows, created once on the Tk thread that owns them.

        Its title stays empty: a WM_CLOSE meant for a guide window would destroy it and every window it owns.
        """
        if not self.capture_owner:
            c.set_last_error(0)
            owner = self.create_window(0, "Static", "", 0x80000000, 0, 0, 0, 0,  # WS_POPUP, never shown
                                       None, None, self.module_handle(None), None)
            if not owner:
                raise c.WinError(c.get_last_error())
            self.capture_owner = owner
        return self.capture_owner

    def _set_owner(self, hwnd, owner):
        c.set_last_error(0)
        if not self.set_window_long_ptr(hwnd, -8, owner or 0) and c.get_last_error():  # GWLP_HWNDPARENT
            raise c.WinError(c.get_last_error())

    def set_click_mode(self, window, enabled, *, no_activate=False, alpha=255, owner=None, capture=False):
        """capture: OBS's window capture lists the window. OBS skips tool windows, so a hidden owner keeps the
        window off the taskbar and out of Alt+Tab instead of the tool window style."""
        hwnd = self.hwnd(window)
        if owner is not None:
            # An owned window stays above its guide even if Tk raises the guide
            # while returning focus from a dialog. This does not make it a child.
            self._set_owner(hwnd, self.hwnd(owner))
        elif capture:
            self._set_owner(hwnd, self._capture_owner())
        original = self._style(hwnd)
        desired = (original | self.LAYERED | self.TOOL_WINDOW) & ~(self.PASS_THROUGH | self.APP_WINDOW)
        if capture:
            desired &= ~self.TOOL_WINDOW
        if enabled:
            desired |= self.PASS_THROUGH
        elif no_activate:
            desired |= self.NO_ACTIVATE
        try:
            if original != desired:
                self._set_extended_style(hwnd, desired)
            flags = 1 if alpha == 255 else 3  # LWA_COLORKEY, plus LWA_ALPHA for the input window
            if not self.set_layered(hwnd, self.COLOR_KEY, alpha, flags):
                raise c.WinError(c.get_last_error())
            flags = 0x0001 | 0x0002 | 0x0010 | 0x0020
            if not self.window_pos(hwnd, w.HWND(-1), 0, 0, 0, 0, flags):  # HWND_TOPMOST
                raise c.WinError(c.get_last_error())
            if (self._style(hwnd) & self.PASS_THROUGH) != (desired & self.PASS_THROUGH):
                raise OSError("Windows hat den Klickmodus nicht übernommen.")
        except OSError:
            self._set_extended_style(hwnd, original)
            raise

    def set_desktop_mode(self, window):
        hwnd = self.hwnd(window)
        if self.capture_owner and self.get_window(hwnd, 4) == self.capture_owner:  # GW_OWNER
            # The desktop window has its own taskbar button and must minimise on its own.
            self._set_owner(hwnd, None)
        original = self._style(hwnd)
        desired = (original | self.APP_WINDOW) & ~(self.LAYERED | self.TOOL_WINDOW | self.PASS_THROUGH)
        was_topmost = bool(original & self.TOPMOST)
        if original == desired and not was_topmost:
            return
        if original != desired:
            self._set_extended_style(hwnd, desired)
        flags = 0x0001 | 0x0002 | 0x0010 | 0x0020  # NOSIZE | NOMOVE | NOACTIVATE | FRAMECHANGED
        insert_after = w.HWND(-2) if was_topmost else None  # HWND_NOTOPMOST
        if not was_topmost:
            flags |= 0x0004  # NOZORDER
        if not self.window_pos(hwnd, insert_after, 0, 0, 0, 0, flags):
            raise c.WinError(c.get_last_error())
        if original & self.LAYERED:
            # Discard the old composited HUD surface and repaint the desktop frame and its children.
            flags = 0x0001 | 0x0004 | 0x0080 | 0x0400  # INVALIDATE | ERASE | ALLCHILDREN | FRAME
            self.redraw_window(hwnd, None, None, flags)

    def start_hotkeys(self, queue):
        self.worker = Thread(target=self._hotkeys, args=(queue,), daemon=True)
        self.worker.start()

    def configure_hotkeys(self, bindings, *, strict=False):
        if strict:
            self.hotkey_updates.apply(dict(bindings))
        else:
            self.extra_hotkeys = dict(bindings)

    def controller_buttons(self):
        """Controller buttons held right now, for a hotkey field in the options. None where none can be read."""
        if self._pad_capture is None:
            self._pad_capture = ControllerReader()
        return self._pad_capture.buttons()

    def _resolve_hotkey(self, modifiers, key, layout):
        if key < KEYPAD_ENTER:
            return modifiers, key
        if SYMBOL_KEY <= key < SYMBOL_KEY + 0x10000:
            scan = self.scan_key(chr(key - SYMBOL_KEY), layout)
            shift = scan >> 8
            if scan != -1 and not shift & ~7:
                # VkKeyScanEx uses SHIFT=1, CTRL=2, ALT=4, unlike RegisterHotKey.
                modifiers |= (shift & 1) << 2 | (shift & 2) | (shift & 4) >> 2
                return modifiers, scan & 0xFF
        return None

    def _install_hotkeys(self, wanted, previous, registered, fallback, *, strict=False):
        layout = self.keyboard_layout(self.window_pid(self.foreground_window(), None))
        existing = {binding: ident for ident, (_, binding) in registered.items()}
        installed, polled, seen = {}, {}, set()
        try:
            for action, raw in wanted.items():
                changed = strict and previous.get(action) != raw
                if raw[1] >= PAD_KEY:
                    # Controller buttons have no Windows hotkey: the hotkey thread reads them like the fallback keys.
                    if raw in seen:
                        if changed or strict:
                            raise HotkeyRegistrationError("duplicate", action)
                        continue
                    seen.add(raw)
                    polled[action] = raw
                    continue
                binding = self._resolve_hotkey(*raw, layout)
                if binding is None or binding in seen:
                    reason = "layout" if binding is None else "duplicate"
                    if changed or strict and reason == "duplicate":
                        raise HotkeyRegistrationError(reason, action)
                    logging.warning("Hotkey %s wird auf dieser Tastatur übersprungen (%s).", action, reason)
                    continue
                seen.add(binding)
                if binding in existing:
                    installed[existing[binding]] = action, binding
                    continue
                if not changed and fallback.get(action) == binding:
                    polled[action] = binding
                    continue
                ident = next(value for value in range(0x100, PRICE_CLOSE_IDENT)
                             if value not in registered and value not in installed)
                modifiers, key = binding
                if self.register(None, ident, modifiers | 0x4000, key):  # MOD_NOREPEAT
                    installed[ident] = action, binding
                elif changed:
                    raise HotkeyRegistrationError("busy", action)
                else:
                    polled[action] = binding
                    logging.warning("Hotkey %s belegt. Tastenzustand wird als Ersatz gelesen.", action)
        except HotkeyRegistrationError:
            for ident in installed.keys() - registered.keys():
                self.unregister(None, ident)
            raise
        for ident in registered.keys() - installed.keys():
            self.unregister(None, ident)
        return installed, polled

    def set_wheel_target(self, owner, rect, exclude=None, *, hover_window=None):
        if rect is not None:
            hwnd = self.hwnd(hover_window) if hover_window is not None else None
            self.wheel_target = (owner, rect, exclude, hwnd)
        elif self.wheel_target is not None and self.wheel_target[0] is owner:
            self.wheel_target = None

    def _pointer_over_wheel_target(self):
        """Whether the mouse hook is needed: only while the pointer is over the area that takes the wheel. The
        low-level hook runs Python for every mouse event of the whole desktop, and each waits for the GIL, about 5 ms
        while another thread computes. Hooked all the time the mouse dragged for seconds behind Alt+R at the Well
        (Fabi, 19.12.2026: the offers' classes are matched in a thread, 1000 Hz mice send more events than that)."""
        target = self.wheel_target
        if target is None:
            return False
        point = w.POINT()
        if not self.cursor_pos(c.byref(point)):
            return True
        left, top, right, bottom = target[1]
        return left <= point.x < right and top <= point.y < bottom

    def _wheel_event(self, queue, code, message, address):
        target = self.wheel_target
        if code >= 0 and message == WM_MOUSEWHEEL and target is not None:
            owner, (left, top, right, bottom), exclude, hover_hwnd = target
            mouse = c.cast(address, c.POINTER(MouseEvent)).contents
            x, y = mouse.point.x, mouse.point.y
            covered = exclude and exclude[0] <= x < exclude[2] and exclude[1] <= y < exclude[3]
            if not covered and left <= x < right and top <= y < bottom:
                delta = c.c_short(mouse.data >> 16).value
                # The active desktop window already receives normal Tk events.
                # Use the actual window under the pointer when the guide is in the background.
                if delta and (hover_hwnd is None or (
                        self.foreground_window() != hover_hwnd
                        and self.ancestor(self.window_from_point(mouse.point), 2) == hover_hwnd)):
                    queue.put((owner, delta))
                    return 1
        return self.next_mouse_hook(None, code, message, address)

    def _hotkeys(self, queue):
        message = Message()
        # Create the worker thread's message queue before registering thread hotkeys.
        self.peek(c.byref(message), None, 0, 0, 0)
        callback = self.mouse_proc(lambda code, msg, address: self._wheel_event(queue, code, msg, address))
        hook = None
        wheel_active = False
        bindings, registered, fallback, down = {}, {}, {}, {}
        hideout = HideoutHotkey(self._focused_game_chat, self._chat_keys_released,
                               lambda target: self._send_hideout(target, registered))
        copy_check = copy_watch = hands_due = None

        def copy_item(target):
            nonlocal copy_check, copy_watch, hands_due
            if self.foreground_window() != target and self._own_foreground(companion=True):
                # A Runbook window holds the keyboard: the game comes forward again and takes the Ctrl+C.
                self.set_foreground(target)
                deadline = time.monotonic() + .3
                while self.foreground_window() != target and time.monotonic() < deadline:
                    time.sleep(.02)
                # Keys right after the switch can get lost.
                time.sleep(.05)
            before = self._copy_game_item(target, registered)
            if before is not None:
                self.last_game = target
            else:
                item_copy.gave_up("no_game")
            copy_check = None if before is None else (target, before, time.monotonic() + .45, False)
            copy_watch, hands_due = None if before is None else PlayerWatch(self, target), None

        item_copy = ItemCopyHotkey(self._item_copy_target, self._chat_keys_released, copy_item, self.item_copy_ready,
                                   ITEM_COPY_WAIT, self._note_copy_failure)
        pads, pad_presses = None, PadPresses()
        # Where the mouse stood as the controller was last used, None once it moved (controller_last). press_watch: what
        # the player does since a key that copies an item, pressed after the controller (item_copy_look).
        pad_point = press_watch = None
        pad_changed = 0.0  # when the buttons or the stick last changed
        # Escape while a price window is open: "hotkey" registered, "polled" when another program holds it.
        close_key, close_down = None, True
        # Only over and in PoE2 and the Runbook (set_focus_rules): keys_on says whether the registrations are with
        # Windows right now. The windows themselves are laid by the Tk thread (_keep_overlays, from focus_front).
        gate, keys_on = FocusGate(self._front_kind), True
        lost = set()  # keys another program registered while the Runbook's were away, see _resume_hotkeys

        def notify(action, key):
            nonlocal copy_check, press_watch
            self.controller_last, self.controller_key = pad_point is not None, key >= PAD_KEY
            self.item_copy_presses += action in ITEM_COPY_ACTIONS
            if action == HIDEOUT_ACTION:
                hideout.press(key)
            elif action in ITEM_COPY_ACTIONS and item_copy.press(key):
                copy_check = None  # the press before gets no second Ctrl+C any more
                self.copy_look = None
                press_watch = PlayerWatch(self, self.foreground_window()) if self.controller_last else None
                self.item_copy_state = self.item_copy_waiting = True
                # In game the item under the mouse comes along: the guide notes the clipboard, then the game copies.
                queue.put(ITEM_COPY_ACTIONS[action])
            else:
                queue.put(action)

        try:
            while not self.stop.is_set():
                wanted_wheel = self._pointer_over_wheel_target()
                if wanted_wheel != wheel_active:
                    wheel_active = wanted_wheel
                    if wheel_active:
                        hook = self.hook_mouse(14, callback, self.module_handle(None), 0)  # WH_MOUSE_LL
                        if not hook:
                            logging.warning("Mausrad-Weiterleitung konnte nicht gestartet werden.")
                    elif hook:
                        self.unhook_mouse(hook)
                        hook = None
                overlays_rule, keys_rule = self.focus_rules
                copies = any(action in bindings for action in ITEM_COPY_ACTIONS)
                if overlays_rule or keys_rule or copies:
                    gate.update(self.foreground_window())
                if overlays_rule or keys_rule:
                    self.focus_front = gate.active, gate.front
                # Keys act only with PoE2 or the Runbook in front; elsewhere they belong to the program in front, all
                # but the ones that bring the HUD back (acts_everywhere).
                keys_live = gate.active or not keys_rule
                requested, result = self.hotkey_updates.take()
                wanted = self.extra_hotkeys if result is None else requested
                if wanted != bindings:
                    if not keys_on:
                        # A change starts from the real registrations; the step below takes them back again.
                        registered, keys_on = self._resume_hotkeys(registered, fallback, down, lost), True
                    try:
                        registered, wanted_fallback = self._install_hotkeys(
                            wanted, bindings, registered, fallback, strict=result is not None)
                    except HotkeyRegistrationError as error:
                        result.set_exception(error)
                        result = None
                    else:
                        down = {action: down.get(action, True) if fallback.get(action) == binding else True
                                for action, binding in wanted_fallback.items()}
                        fallback, bindings = wanted_fallback, wanted
                        self.busy_hotkeys = frozenset(action for action, (_, key) in fallback.items() if key < PAD_KEY)
                if result is not None:
                    self.extra_hotkeys = wanted
                    result.set_result(None)
                if keys_live != keys_on:
                    if keys_live:
                        registered = self._resume_hotkeys(registered, fallback, down, lost)
                        self.busy_hotkeys = frozenset(action for action, (_, key) in fallback.items() if key < PAD_KEY)
                    else:
                        self._suspend_hotkeys(registered)
                    keys_on = keys_live
                pad_masks = {action: key & PAD_MASK for action, (_, key) in fallback.items() if key >= PAD_KEY}
                closing = self.price_close_active
                if pad_point is not None and PlayerWatch.moved(pad_point, self.pointer()):
                    pad_point = None
                if pad_masks or closing or copies and gate.game:
                    # An open price window reads the controller too: B closes it. In game it is read for controller_last:
                    # 0.02 ms a round, 0.2 ms where every RESCAN seconds the empty slots are asked (29.12.2026).
                    pads = pads or ControllerReader()
                    last_pad, self.pad_buttons = self.pad_buttons, pads.buttons() or 0
                    last_stick, self.pad_stick = self.pad_stick, pads.stick is True
                    if (last_pad, last_stick) != (self.pad_buttons, self.pad_stick):
                        pad_changed = time.monotonic()
                    if copies and (self.pad_buttons or self.pad_stick) and (
                            time.monotonic() - pad_changed < PAD_IN_USE):
                        pad_point = self.pointer()
                    for action in pad_presses.update(pad_masks, self.pad_buttons):
                        if keys_live:
                            notify(action, fallback[action][1])
                    if closing and keys_live and pad_close_pressed(last_pad, self.pad_buttons, pad_masks):
                        queue.put(PRICE_CLOSE_ACTION)
                elif self.pad_buttons or self.pad_stick or pad_presses.masks:
                    # Without controller bindings the last read buttons would hold a keyboard item check back.
                    self.pad_buttons, self.pad_stick, pad_presses = 0, False, PadPresses()
                for ident, (mods, key) in fallback.items():
                    if key >= PAD_KEY:
                        continue
                    held = bool(self.key_state(key) & 0x8000)
                    if (held and not down[ident] and (keys_live or acts_everywhere(ident, (mods, key)))
                            and self._modifiers() == mods):
                        notify(ident, key)
                    down[ident] = held
                # Escape closes the price window in the game or another program, and the game does not see it. In
                # the Runbook's own windows Tk takes Escape, so a field or a dropdown closes first. With "Tasten nur
                # in PoE2 und Runbook" only the game's Escape: another program keeps its own.
                wanted_close = (closing and (0, PRICE_CLOSE_KEY) not in bindings.values()
                                and (gate.game if keys_rule else not self._own_foreground()))
                if wanted_close and close_key is None:
                    close_key = "hotkey" if self.register(None, PRICE_CLOSE_IDENT, 0x4000, PRICE_CLOSE_KEY) else "polled"
                    close_down = True  # an Escape held from before does not count
                elif not wanted_close and close_key is not None:
                    if close_key == "hotkey":
                        self.unregister(None, PRICE_CLOSE_IDENT)
                    close_key = None
                if close_key == "polled":
                    held = bool(self.key_state(PRICE_CLOSE_KEY) & 0x8000)
                    if held and not close_down and not self._modifiers():
                        queue.put(PRICE_CLOSE_ACTION)
                    close_down = held
                while self.peek(c.byref(message), None, 0x0312, 0x0312, 1):  # WM_HOTKEY, PM_REMOVE
                    if int(message.wParam) == PRICE_CLOSE_IDENT:
                        queue.put(PRICE_CLOSE_ACTION)
                        continue
                    binding = registered.get(int(message.wParam))
                    if binding:
                        notify(binding[0], binding[1][1])
                if HIDEOUT_ACTION in bindings:
                    hideout.poll()
                else:
                    hideout.pending = None
                if any(action in bindings for action in ITEM_COPY_ACTIONS):
                    if item_copy.pending is not None and press_watch is not None:
                        went_on = press_watch.look()
                        if self.copy_look == "drop":
                            item_copy.pending = None
                        elif self.copy_look == "look" and went_on:
                            # A Ctrl+C this late would turn the game to its keyboard interface in the middle of a fight.
                            item_copy.pending = None
                            self._note_copy_failure("went_on")
                        elif self.copy_look == "look":
                            item_copy.guide_looks()
                    item_copy.poll()
                else:
                    item_copy.pending = None
                if copy_check is not None:
                    target, before, deadline, retried = copy_check
                    if self.clipboard_number() != before:
                        copy_check = None
                        if retried:
                            self._copy_rescued()
                    elif not retried and copy_watch.look():
                        # The player went on: no second Ctrl+C over what they do now, whatever the reading says.
                        copy_check = None
                        self._note_copy_failure("went_on")
                    elif time.monotonic() >= deadline:
                        word = self.copy_retry
                        if retried or word == "drop":
                            copy_check = None
                        elif word == "hold":
                            # The Runbook key: a second Ctrl+C only once the reading found no book, Ritual window, stash
                            # tab or well (GGG: one action per key press, 26.12.2026), and none long after the press.
                            if time.monotonic() >= deadline + ITEM_COPY_RETRY_LATEST:
                                copy_check = None
                        elif not copy_watch.hands_off():
                            # Still holding what was held before the first one: a moment to let go, then none.
                            hands_due = hands_due or time.monotonic() + ITEM_COPY_HANDS_WAIT
                            if time.monotonic() >= hands_due:
                                copy_check = None
                                self._note_copy_failure("went_on")
                        else:
                            # The game missed the copy, for example during a frame hitch, or there is no item: one more
                            # try, its keys held longer, and the guide waits for it (ITEM_COPY_RETRY_WAIT). Kept
                            # because at a vendor with both inventories open the game missed the quick tries
                            # (HotteMaxx, 20.12.2026); the log counts how often it copies.
                            if self._copy_game_item(target, registered, copy_watch) is None:
                                copy_check = None
                                self._note_copy_failure("went_on")
                            else:
                                self.copy_retries += 1
                                copy_check = target, before, time.monotonic() + ITEM_COPY_RETRY_WAIT, True
                self.item_copy_state = item_copy.pending is not None or copy_check is not None
                self.item_copy_waiting = item_copy.pending is not None
                if hook:
                    # Wake on sent mouse events rather than delaying them by the polling interval.
                    self.wait_input(0, None, 20, 0x0040 | 0x0080, 0x0004)
                else:
                    self.stop.wait(.02)
        finally:
            if hook:
                self.unhook_mouse(hook)
            for ident in registered:
                self.unregister(None, ident)
            if close_key == "hotkey":
                self.unregister(None, PRICE_CLOSE_IDENT)
            self.focus_front = (True, 0)  # without the thread the Tk thread's next round brings the windows back

    def _modifiers(self):
        flags = sum(mask for key, mask in ((0x12, 1), (0x11, 2), (0x10, 4)) if self.key_state(key) & 0x8000)
        return flags | (8 if (self.key_state(0x5B) | self.key_state(0x5C)) & 0x8000 else 0)

    def _chat_keys_released(self, key):
        if key >= PAD_KEY:
            return not (self.pad_buttons & key & PAD_MASK or self._modifiers())
        return not (self.key_state(key) & 0x8000 or self._modifiers())

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=.3)
        if self._book_ocr is not None:
            self._book_ocr.close()
        if self.tray is not None:
            self.tray.close()
            self.tray = None
        if self.commands is not None:
            self.commands.close()
            self.commands = None
        if self.event:
            self.close_handle(self.event)
            self.event = None
