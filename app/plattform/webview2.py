"""Windows' own browser (WebView2, the engine of Edge) inside a window of ours, without a package: its COM interfaces
through ctypes. Everything runs in the thread that made it, whose message loop (Tk's) brings the answers."""

import ctypes
from ctypes import wintypes as w
from pathlib import Path

HRESULT, POINTER, VOID = ctypes.c_long, ctypes.POINTER, ctypes.c_void_p
E_NOINTERFACE = -2147467262
IID_UNKNOWN = b"\x00" * 8 + b"\xc0" + b"\x00" * 6 + b"\x46"


class Rect(ctypes.Structure):
    _fields_ = [("left", w.LONG), ("top", w.LONG), ("right", w.LONG), ("bottom", w.LONG)]


class WebViewError(OSError):
    pass


def call(pointer, index, *arguments):
    """Method `index` of a COM object's table. arguments: (type, value) pairs."""
    table = ctypes.cast(ctypes.cast(pointer, POINTER(VOID))[0], POINTER(VOID))
    method = ctypes.WINFUNCTYPE(HRESULT, VOID, *(kind for kind, _ in arguments))(table[index])
    result = method(pointer, *(value for _, value in arguments))
    if result < 0:
        raise WebViewError(f"WebView2: Methode {index} meldet 0x{result & 0xffffffff:08X}")
    return result


def pointer_of(pointer, index):
    found = VOID()
    call(pointer, index, (POINTER(VOID), ctypes.byref(found)))
    return found


def text_of(pointer, index):
    found = VOID()
    call(pointer, index, (POINTER(VOID), ctypes.byref(found)))
    if not found:
        return ""
    try:
        return ctypes.wstring_at(found)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)


class Handler:
    """A COM object with one method Invoke(first, second), which hands both pointers to `work`."""
    kept = set()  # the browser holds only a pointer

    def __init__(self, work, first=VOID):
        self.count = 1

        def query(this, iid, out):
            if ctypes.string_at(iid, 16) == IID_UNKNOWN:
                out[0] = this
                self.count += 1
                return 0
            out[0] = None
            return E_NOINTERFACE

        def add(_this):
            self.count += 1
            return self.count

        def release(_this):
            self.count -= 1
            return self.count

        def invoke(_this, one, two):
            try:
                work(one, two)
            except Exception:
                import logging
                logging.exception("WebView2-Rückruf")
            return 0

        self.methods = (ctypes.WINFUNCTYPE(HRESULT, VOID, VOID, POINTER(VOID))(query),
                        ctypes.WINFUNCTYPE(w.ULONG, VOID)(add), ctypes.WINFUNCTYPE(w.ULONG, VOID)(release),
                        ctypes.WINFUNCTYPE(HRESULT, VOID, first, VOID)(invoke))
        self.table = (VOID * 4)(*(ctypes.cast(method, VOID) for method in self.methods))
        self.object = VOID(ctypes.addressof(self.table))
        self.pointer = ctypes.byref(self.object)
        Handler.kept.add(self)


class WebView:
    """One page in the window `parent`; several share the engine's processes and one `folder`. on(kind, value) hears
    "ready", "failed", "address", "loading" (address, trip), "loaded" (good, status, trip), "outside" (a link that wants
    a window of its own) and "gone" (the engine ended). A trip is one navigation with all it is sent on to."""

    def __init__(self, parent, folder, loader, on):
        self.parent, self.on = parent, on
        self.environment = self.controller = self.view = None
        self.closed, self.falls = False, 0
        ctypes.windll.ole32.CoInitializeEx(None, 2)
        start = ctypes.WinDLL(str(loader)).CreateCoreWebView2EnvironmentWithOptions
        start.argtypes, start.restype = (w.LPCWSTR, w.LPCWSTR, VOID, VOID), HRESULT
        Path(folder).mkdir(parents=True, exist_ok=True)
        result = start(None, str(folder), None, Handler(self._environment, HRESULT).pointer)
        if result < 0:
            raise WebViewError(f"WebView2 fehlt oder startet nicht (0x{result & 0xffffffff:08X})")

    def _keep(self, pointer):
        call_add = ctypes.WINFUNCTYPE(w.ULONG, VOID)
        table = ctypes.cast(ctypes.cast(pointer, POINTER(VOID))[0], POINTER(VOID))
        call_add(table[1])(pointer)
        return VOID(pointer)

    def _environment(self, result, environment):
        if self.closed:
            return
        if result < 0 or not environment:
            return self.on("failed", f"0x{result & 0xffffffff:08X}")
        try:
            self.environment = self._keep(environment)
            call(self.environment, 3, (w.HWND, self.parent), (VOID, Handler(self._controller, HRESULT).pointer))
        except OSError as error:
            self.on("failed", str(error))

    def _controller(self, result, controller):
        if result < 0 or not controller:
            return self.on("failed", f"0x{result & 0xffffffff:08X}")
        self.controller = self._keep(controller)
        if self.closed:
            return self.close()
        try:
            self._begin()
        except OSError as error:
            self.on("failed", str(error))

    def _begin(self):
        self.view = pointer_of(self.controller, 25)
        settings = pointer_of(self.view, 3)
        # Web messages, status bar, developer tools and host objects stay off: a page reaches nothing of ours.
        for index in (6, 10, 12, 16):
            call(settings, index, (w.BOOL, False))
        for index, work in ((7, self._starting), (11, self._address), (15, self._loaded), (25, self._ended),
                            (44, self._window)):
            token = ctypes.c_int64()
            call(self.view, index, (VOID, Handler(work).pointer), (POINTER(ctypes.c_int64), ctypes.byref(token)))
        self.on("ready", None)

    def _starting(self, _view, arguments):
        self.on("loading", (text_of(arguments, 3), self._trip(arguments, 9)))

    @staticmethod
    def _trip(arguments, index):
        trip = ctypes.c_uint64()
        call(arguments, index, (POINTER(ctypes.c_uint64), ctypes.byref(trip)))
        return trip.value

    def _address(self, _view, _arguments):
        self.on("address", text_of(self.view, 4))

    def _loaded(self, _view, arguments):
        good, status = w.BOOL(), ctypes.c_int()
        call(arguments, 3, (POINTER(w.BOOL), ctypes.byref(good)))
        call(arguments, 4, (POINTER(ctypes.c_int), ctypes.byref(status)))
        self.on("loaded", (bool(good.value), status.value, self._trip(arguments, 5)))

    def _ended(self, _view, arguments):
        kind = ctypes.c_int()
        call(arguments, 3, (POINTER(ctypes.c_int), ctypes.byref(kind)))
        if kind.value == 0:  # the whole engine
            self.on("gone", None)
        elif kind.value == 1 and self.falls < 3:  # only this page's process: it loads anew, but not for ever
            self.falls += 1
            self.reload()

    def _window(self, _view, arguments):
        address = text_of(arguments, 3)
        clicked = w.BOOL()
        call(arguments, 8, (POINTER(w.BOOL), ctypes.byref(clicked)))
        call(arguments, 6, (w.BOOL, True))
        if clicked.value:  # a pop-up nobody clicked stays closed
            self.on("outside", address)

    def show(self, visible):
        """A page that does not show keeps its state and rests."""
        call(self.controller, 4, (w.BOOL, visible))

    def go(self, address):
        call(self.view, 5, (w.LPCWSTR, address))

    def back(self):
        possible = w.BOOL()
        call(self.view, 38, (POINTER(w.BOOL), ctypes.byref(possible)))
        if possible.value:
            call(self.view, 40)

    def reload(self):
        call(self.view, 31)

    def resize(self, width, height):
        if self.controller:
            call(self.controller, 6, (Rect, Rect(0, 0, width, height)))

    def moved(self):
        """Its menus and lists open at the right place after the window moved."""
        if self.controller:
            call(self.controller, 23)

    def run(self, script, answer=lambda text: None):
        """For checks only: the script's result as JSON."""
        call(self.view, 29, (w.LPCWSTR, script),
             (VOID, Handler(lambda _result, text: answer(ctypes.wstring_at(text) if text else ""), HRESULT).pointer))

    def close(self):
        self.closed = True
        controller, self.controller, self.view = self.controller, None, None
        if controller:
            call(controller, 24)
