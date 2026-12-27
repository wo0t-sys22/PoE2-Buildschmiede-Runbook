"""PlayStation controllers read straight from Windows' HID driver: XInput knows only Xbox pads, and most PlayStation
players have no driver such as DS4Windows. Reading never takes a button from the game or switches the pad's mode."""

import ctypes as c
from ctypes import wintypes as w
from threading import Event, Thread
import time

SONY = 0x054C
DUALSHOCK_4 = frozenset((0x05C4, 0x09CC, 0x0BA0))  # both models and Sony's USB adapter
DUALSENSE = frozenset((0x0CE6, 0x0DF2))  # and the Edge
GAMEPAD = 1, 5  # HID usage page and usage
STICK_PUSHED = 48  # a stick's way from its rest, of 128

UP, DOWN, LEFT, RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
HAT = UP, UP | RIGHT, RIGHT, DOWN | RIGHT, DOWN, DOWN | LEFT, LEFT, UP | LEFT  # clockwise, 8 at rest
# The bits of the two button bytes as poe2_hotkeys.PAD_BUTTONS: square, cross, circle and triangle above the hat …
FACES = (0x10, 0x4000), (0x20, 0x1000), (0x40, 0x2000), (0x80, 0x8000)
# … then L1, R1, L2, R2, Share or Create, Options, L3 and R3.
SHOULDERS = 0x0100, 0x0200, 0x10000, 0x20000, 0x0020, 0x0010, 0x0040, 0x0080


def pad_buttons(product, report):
    """Mask of the buttons held in a pad's input report (PAD_BUTTONS bits), None for a report of another kind."""
    if not report:
        return None
    kind, size = report[0], len(report)
    if product in DUALSENSE:
        if kind == 0x01:
            # Over Bluetooth the pad sends a short report until a game asks for more; by cable the full one.
            start = 5 if size in (10, 78) else 8
        elif kind == 0x31:
            start = 9
        else:
            return None
    elif kind == 0x01:
        start = 5
    elif 0x11 <= kind <= 0x19:
        start = 7
    else:
        return None
    if size < start + 2:
        return None
    first, second = report[start], report[start + 1]
    hat = first & 0x0F
    held = HAT[hat] if hat < len(HAT) else 0
    held |= sum(bit for mask, bit in FACES if first & mask)
    return held | sum(bit for index, bit in enumerate(SHOULDERS) if second >> index & 1)


def stick_pushed(product, report):
    """Whether one of the sticks is pushed in a report pad_buttons understands: their four bytes, 0x80 at rest."""
    if pad_buttons(product, report) is None:
        return False
    start = 2 if report[0] == 0x31 else 3 if report[0] >= 0x11 else 1
    return any(abs(value - 0x80) > STICK_PUSHED for value in report[start:start + 4])


class RawInputDevice(c.Structure):
    _fields_ = [("handle", w.HANDLE), ("kind", w.DWORD)]


class HidInfo(c.Structure):
    # RID_DEVICE_INFO with its RID_DEVICE_INFO_HID written out; the union's largest member needs 24 bytes.
    _fields_ = [("size", w.DWORD), ("kind", w.DWORD), ("vendor", w.DWORD), ("product", w.DWORD),
                ("version", w.DWORD), ("page", w.USHORT), ("usage", w.USHORT), ("rest", w.DWORD * 2)]


def _call(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, args
    return function


class Hid:
    """What Windows offers of the HID devices: the PlayStation pads connected and their reports."""

    INVALID = c.c_void_p(-1).value

    def __init__(self):
        user, hid = c.WinDLL("user32"), c.WinDLL("hid")
        kernel = c.WinDLL("kernel32", use_last_error=True)
        self.devices = _call(user, "GetRawInputDeviceList", w.UINT, c.POINTER(RawInputDevice), c.POINTER(w.UINT), w.UINT)
        self.info = _call(user, "GetRawInputDeviceInfoW", w.UINT, w.HANDLE, w.UINT, c.c_void_p, c.POINTER(w.UINT))
        self.create = _call(kernel, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD,
                            w.HANDLE)
        self.read_file = _call(kernel, "ReadFile", w.BOOL, w.HANDLE, c.c_void_p, w.DWORD, c.POINTER(w.DWORD),
                               c.c_void_p)
        self.close = _call(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self.keep_reports = _call(hid, "HidD_SetNumInputBuffers", w.BOOLEAN, w.HANDLE, w.ULONG)
        self.prepare = _call(hid, "HidD_GetPreparsedData", w.BOOLEAN, w.HANDLE, c.POINTER(c.c_void_p))
        self.release = _call(hid, "HidD_FreePreparsedData", w.BOOLEAN, c.c_void_p)
        self.capabilities = _call(hid, "HidP_GetCaps", w.LONG, c.c_void_p, c.c_void_p)

    def pads(self):
        """{path: product} of the PlayStation pads connected."""
        count, size = w.UINT(), c.sizeof(RawInputDevice)
        self.devices(None, c.byref(count), size)
        found = (RawInputDevice * (count.value + 4))()
        count.value = len(found)
        total, pads = self.devices(found, c.byref(count), size), {}
        if total > len(found):  # (UINT)-1: devices came meanwhile, the next look finds them
            return pads
        for device in found[:total]:
            if device.kind != 2:  # RIM_TYPEHID
                continue
            info = HidInfo(size=c.sizeof(HidInfo))
            length = w.UINT(c.sizeof(HidInfo))
            if (self.info(device.handle, 0x2000000B, c.byref(info), c.byref(length)) in (0, 0xFFFFFFFF)  # DEVICEINFO
                    or info.vendor != SONY or (info.page, info.usage) != GAMEPAD
                    or info.product not in DUALSHOCK_4 | DUALSENSE):
                continue
            name, length = c.create_unicode_buffer(512), w.UINT(512)
            if self.info(device.handle, 0x20000007, name, c.byref(length)) not in (0, 0xFFFFFFFF):  # DEVICENAME
                pads[name.value] = info.product
        return pads

    def open(self, path):
        """(handle, length of a report) of a device beside everyone else who reads it; None where that fails, as with
        a pad DS4Windows keeps to itself: XInput has its buttons then."""
        handle = self.create(path, 0x80000000, 3, None, 3, 0, None)  # GENERIC_READ, shared, OPEN_EXISTING
        if handle in (None, self.INVALID):
            return None
        length, data = 0, c.c_void_p()
        if self.prepare(handle, c.byref(data)):
            caps = (w.USHORT * 32)()  # HIDP_CAPS; its third field is InputReportByteLength
            if self.capabilities(data, caps) == 0x00110000:  # HIDP_STATUS_SUCCESS
                length = caps[2]
            self.release(data)
        if not length:
            self.close(handle)
            return None
        self.keep_reports(handle, 2)  # the newest reports only: an older one would show buttons let go long ago
        return handle, length

    def read(self, handle, length):
        """The next report, once the pad sends one; None when it is gone."""
        report, done = c.create_string_buffer(length), w.DWORD()
        if not self.read_file(handle, report, length, c.byref(done), None):
            return None
        return report.raw[:done.value]


class Pad:
    """One pad, read in a thread of its own since a report has to be waited for. It ends once the pad is gone or its
    buttons were not asked for in a while."""

    PAUSE = .01  # a pad sends up to 800 reports a second
    IDLE = 5.0

    def __init__(self, hid, path, product):
        self.hid, self.path, self.product = hid, path, product
        self.held, self.stick, self.asked, self.gone = 0, False, time.monotonic(), Event()
        Thread(target=self._run, name="playstation-pad", daemon=True).start()

    def buttons(self):
        self.asked = time.monotonic()
        return self.held

    def _run(self):
        opened = None
        try:
            opened = self.hid.open(self.path)
            while opened and time.monotonic() - self.asked < self.IDLE:
                report = self.hid.read(*opened)
                if report is None:
                    break
                held = pad_buttons(self.product, report)
                if held is not None:
                    self.held, self.stick = held, stick_pushed(self.product, report)
                time.sleep(self.PAUSE)
        finally:
            self.held, self.stick = 0, False
            self.gone.set()
            if opened:
                self.hid.close(opened[0])


class PlayStationPads:
    """The buttons held on every PlayStation pad; a pad connected later is found within RESCAN seconds."""

    RESCAN = 2.0

    def __init__(self, hid=None):
        try:
            self.hid = hid or Hid()
        except (OSError, AttributeError):
            self.hid = None
        self.connected = {}
        self.next_scan = 0.0

    def buttons(self):
        """Mask of the buttons held (PAD_BUTTONS bits), None without Windows' HID functions."""
        if self.hid is None:
            return None
        now = time.monotonic()
        if now >= self.next_scan:
            self.next_scan = now + self.RESCAN
            found = self.hid.pads()
            self.connected = {path: pad for path, pad in self.connected.items()
                              if path in found and not pad.gone.is_set()}
            for path in found.keys() - self.connected.keys():
                self.connected[path] = Pad(self.hid, path, found[path])
        held = 0
        for pad in self.connected.values():
            held |= pad.buttons()
        return held

    def stick(self):
        """Whether a stick is pushed on one of the pads last read."""
        return any(pad.stick for pad in self.connected.values())
