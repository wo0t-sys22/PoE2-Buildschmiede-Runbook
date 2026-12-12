"""Windows shell integration: the notification-area icon, the jump list of the taskbar button and the commands
a second start hands to the running Runbook."""

from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import logging
import uuid

COMMAND_EVENT = "Local\\terence.PoE2IngameGuide.{}"
COMMANDS = ("settings", "quit")
TRAY_MESSAGE = 0x8000 + 0x51  # WM_APP + n: the notification icon reports its clicks with it
TRAY_CLASS = "BuildschmiedeRunbookTray"
TRAY_POLL_MS = 60
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
NIM_ADD, NIM_DELETE = 0, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
LRESULT = c.c_ssize_t
WNDPROC = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


def _bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = args
    return function


class GUID(c.Structure):
    _fields_ = [("data1", w.DWORD), ("data2", w.WORD), ("data3", w.WORD), ("data4", c.c_ubyte * 8)]

    @classmethod
    def of(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class PROPERTYKEY(c.Structure):
    _fields_ = [("fmtid", GUID), ("pid", w.DWORD)]


class PROPVARIANT(c.Structure):
    _fields_ = [("vt", c.c_ushort), ("reserved1", c.c_ushort), ("reserved2", c.c_ushort),
                ("reserved3", c.c_ushort), ("value", c.c_void_p), ("extra", c.c_void_p)]


class WNDCLASSEXW(c.Structure):
    _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", c.c_int),
                ("cbWndExtra", c.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON), ("hCursor", w.HANDLE),
                ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
                ("hIconSm", w.HICON)]


class NOTIFYICONDATAW(c.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
                ("uCallbackMessage", w.UINT), ("hIcon", w.HICON), ("szTip", w.WCHAR * 128), ("dwState", w.DWORD),
                ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256), ("uVersion", w.UINT),
                ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD), ("guidItem", GUID),
                ("hBalloonIcon", w.HICON)]


# Commands --------------------------------------------------------------------------------------------------

def send_command(name):
    """Hand a command to the running Runbook. False: no Runbook runs that listens for it."""
    kernel = c.WinDLL("kernel32", use_last_error=True)
    open_event = _bind(kernel, "OpenEventW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
    set_event = _bind(kernel, "SetEvent", w.BOOL, w.HANDLE)
    close = _bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    handle = open_event(0x0002, False, COMMAND_EVENT.format(name))  # EVENT_MODIFY_STATE
    if not handle:
        return False
    # This start came from a click on the taskbar: the running Runbook may bring its window to the front.
    _bind(c.WinDLL("user32"), "AllowSetForegroundWindow", w.BOOL, w.DWORD)(0xFFFFFFFF)  # ASFW_ANY
    try:
        return bool(set_event(handle))
    finally:
        close(handle)


class CommandEvents:
    """The running Runbook's side of send_command: one auto-reset event per command."""

    def __init__(self):
        kernel = c.WinDLL("kernel32", use_last_error=True)
        create = _bind(kernel, "CreateEventW", w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
        self.wait = _bind(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
        self.close_handle = _bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self.events = {}
        for name in COMMANDS:
            handle = create(None, False, False, COMMAND_EVENT.format(name))
            if handle:
                self.events[name] = handle

    def requested(self):
        return tuple(name for name, handle in self.events.items() if self.wait(handle, 0) == 0)

    def close(self):
        for handle in self.events.values():
            self.close_handle(handle)
        self.events = {}


# Notification-area icon ------------------------------------------------------------------------------------

_TRAY_ICONS = {}  # hidden window -> its TrayIcon


def _default_procedure(hwnd, message, wparam, lparam):
    return _bind(c.WinDLL("user32"), "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(
        hwnd, message, wparam, lparam)


@WNDPROC
def _tray_procedure(hwnd, message, wparam, lparam):
    # One procedure for the class, kept for the whole process: Windows calls it until the class goes.
    icon = _TRAY_ICONS.get(hwnd)
    if icon is not None and icon.handle(message, lparam):
        return 0
    return _default_procedure(hwnd, message, wparam, lparam)

class TrayIcon:
    """The Runbook's icon beside the clock: a left click calls activate(), a right click menu(x, y).

    A hidden window of this thread receives the icon's messages; Tk's event loop dispatches them. The icon
    comes back when Explorer restarts. Tk is busy inside that loop and holds its lock there, so the window
    procedure only notes a click; a Tk timer runs it.
    """

    def __init__(self, root, icon_path, tip, activate, menu):
        self.root, self.activate, self.menu = root, activate, menu
        self.pending, self.job, self.icon = [], None, None
        user = c.WinDLL("user32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        self.shell_notify = _bind(c.WinDLL("shell32"), "Shell_NotifyIconW", w.BOOL, w.DWORD,
                                  c.POINTER(NOTIFYICONDATAW))
        self.cursor = _bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))
        self.foreground = _bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.destroy_window = _bind(user, "DestroyWindow", w.BOOL, w.HWND)
        self.destroy_icon = _bind(user, "DestroyIcon", w.BOOL, w.HICON)
        register = _bind(user, "RegisterClassExW", w.ATOM, c.POINTER(WNDCLASSEXW))
        create = _bind(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int,
                       c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p)
        load_image = _bind(user, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int, c.c_int, w.UINT)
        metric = _bind(user, "GetSystemMetrics", c.c_int, c.c_int)
        self.taskbar_created = _bind(user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)("TaskbarCreated")
        instance = _bind(kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)(None)
        window_class = WNDCLASSEXW(cbSize=c.sizeof(WNDCLASSEXW), lpfnWndProc=_tray_procedure,
                                   hInstance=instance, lpszClassName=TRAY_CLASS)
        if not register(c.byref(window_class)) and c.get_last_error() != 1410:  # ERROR_CLASS_ALREADY_EXISTS
            raise c.WinError(c.get_last_error())
        # A hidden top-level window: a message-only window would miss Explorer's TaskbarCreated broadcast.
        self.hwnd = create(0, TRAY_CLASS, "Buildschmiede Runbook", 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        _TRAY_ICONS[self.hwnd] = self
        # The small icon size of the primary monitor's DPI; the shell scales it for other monitors.
        self.icon = load_image(None, icon_path, 1, metric(49), metric(50), 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        self.data = NOTIFYICONDATAW(cbSize=c.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1,
                                    uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP, uCallbackMessage=TRAY_MESSAGE,
                                    hIcon=self.icon, szTip=tip[:127])
        if not self.shell_notify(NIM_ADD, c.byref(self.data)):
            logging.warning("Tray-Symbol: Explorer hat das Symbol nicht angenommen.")
        self.job = root.after(TRAY_POLL_MS, self._run_pending)

    def handle(self, message, lparam):
        """True once a message of the icon is handled."""
        try:
            if message == TRAY_MESSAGE:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_RBUTTONUP):
                    # The shell lets the icon's owner take the foreground for this click, as before a popup menu:
                    # Windows closes the flyout of hidden icons, and the window or menu that follows opens in
                    # front of everything instead of behind the flyout or the game.
                    self.foreground(self.hwnd)
                if event == WM_LBUTTONUP:
                    self.pending.append((self.activate,))
                elif event == WM_RBUTTONUP:
                    point = w.POINT()
                    self.cursor(c.byref(point))
                    self.pending.append((self.menu, point.x, point.y))
                return True
            if message == self.taskbar_created:
                self.shell_notify(NIM_ADD, c.byref(self.data))
                return True
        except Exception:
            logging.exception("Tray-Symbol: Nachricht nicht verarbeitet.")
        return False

    def _run_pending(self):
        self.job = None
        pending, self.pending = self.pending, []
        try:
            for callback, *arguments in pending:
                callback(*arguments)
        finally:
            if self.hwnd:
                self.job = self.root.after(TRAY_POLL_MS, self._run_pending)

    def close(self):
        if self.job is not None:
            try:
                self.root.after_cancel(self.job)
            except Exception:
                pass  # Tk is already gone at shutdown
            self.job = None
        if self.hwnd:
            self.shell_notify(NIM_DELETE, c.byref(self.data))
            _TRAY_ICONS.pop(self.hwnd, None)
            self.destroy_window(self.hwnd)
            self.hwnd = None
        if self.icon:
            self.destroy_icon(self.icon)
            self.icon = None


# Jump list -------------------------------------------------------------------------------------------------

CLSID_DESTINATION_LIST = GUID.of("77f10cf0-3db5-4966-b520-b7c54fd35ed6")
IID_CUSTOM_DESTINATION_LIST = GUID.of("6332debf-87b5-4670-90c0-5e57b408a49e")
CLSID_OBJECT_COLLECTION = GUID.of("2d3468c1-36a7-43b6-ac24-d3f02fd9607a")
IID_OBJECT_COLLECTION = GUID.of("5632b1a4-e38a-400a-928a-d4cd63230295")
IID_OBJECT_ARRAY = GUID.of("92ca9dcd-5622-4bba-a805-5e9f541bd8c9")
CLSID_SHELL_LINK = GUID.of("00021401-0000-0000-c000-000000000046")
IID_SHELL_LINK = GUID.of("000214f9-0000-0000-c000-000000000046")
IID_PROPERTY_STORE = GUID.of("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
PKEY_TITLE = PROPERTYKEY(GUID.of("f29f85e0-4ff9-1068-ab91-08002b27b3d9"), 2)
PKEY_SEPARATOR = PROPERTYKEY(GUID.of("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 6)


def _method(interface, index, *arguments):
    table = c.cast(interface, c.POINTER(c.POINTER(c.c_void_p)))[0]
    return c.WINFUNCTYPE(c.HRESULT, c.c_void_p, *arguments)(table[index])


def _release(interface):
    if interface:
        c.WINFUNCTYPE(c.c_ulong, c.c_void_p)(c.cast(interface, c.POINTER(c.POINTER(c.c_void_p)))[0][2])(interface)


def set_jump_list(app_id, tasks, icon=None):
    """Tasks of the taskbar button's right-click menu: (title, program, arguments) or None for a line."""
    ole = c.WinDLL("ole32")
    _bind(ole, "CoInitializeEx", c.c_long, c.c_void_p, w.DWORD)(None, 0x2)  # an existing apartment also works
    create = _bind(ole, "CoCreateInstance", c.HRESULT, c.POINTER(GUID), c.c_void_p, w.DWORD, c.POINTER(GUID),
                   c.POINTER(c.c_void_p))

    def instance(clsid, iid):
        pointer = c.c_void_p()
        create(c.byref(clsid), None, 0x1, c.byref(iid), c.byref(pointer))  # CLSCTX_INPROC_SERVER
        return pointer

    def query(interface, iid):
        pointer = c.c_void_p()
        _method(interface, 0, c.POINTER(GUID), c.POINTER(c.c_void_p))(interface, c.byref(iid), c.byref(pointer))
        return pointer

    held = []
    try:
        destinations = instance(CLSID_DESTINATION_LIST, IID_CUSTOM_DESTINATION_LIST)
        held.append(destinations)
        _method(destinations, 3, w.LPCWSTR)(destinations, app_id)  # SetAppID
        slots, removed = w.UINT(), c.c_void_p()
        _method(destinations, 4, c.POINTER(w.UINT), c.POINTER(GUID), c.POINTER(c.c_void_p))(
            destinations, c.byref(slots), c.byref(IID_OBJECT_ARRAY), c.byref(removed))  # BeginList
        held.append(removed)
        collection = instance(CLSID_OBJECT_COLLECTION, IID_OBJECT_COLLECTION)
        held.append(collection)
        for task in tasks:
            link = instance(CLSID_SHELL_LINK, IID_SHELL_LINK)
            held.append(link)
            store = query(link, IID_PROPERTY_STORE)
            held.append(store)
            value = PROPVARIANT()
            if task is None:
                value.vt, value.value, key = 11, 0xFFFF, PKEY_SEPARATOR  # VT_BOOL, VARIANT_TRUE
            else:
                title, program, arguments = task
                _method(link, 20, w.LPCWSTR)(link, program)  # SetPath
                _method(link, 11, w.LPCWSTR)(link, arguments)  # SetArguments
                _method(link, 7, w.LPCWSTR)(link, title)  # SetDescription
                if icon:
                    _method(link, 17, w.LPCWSTR, c.c_int)(link, icon, 0)  # SetIconLocation
                text = c.create_unicode_buffer(title)
                value.vt, value.value, key = 31, c.cast(text, c.c_void_p).value, PKEY_TITLE  # VT_LPWSTR
            _method(store, 6, c.POINTER(PROPERTYKEY), c.POINTER(PROPVARIANT))(store, c.byref(key), c.byref(value))
            _method(store, 7)(store)  # Commit
            _method(collection, 5, c.c_void_p)(collection, link)  # AddObject
        array = query(collection, IID_OBJECT_ARRAY)
        held.append(array)
        _method(destinations, 7, c.c_void_p)(destinations, array)  # AddUserTasks
        _method(destinations, 8)(destinations)  # CommitList
    finally:
        for interface in reversed(held):
            _release(interface)
