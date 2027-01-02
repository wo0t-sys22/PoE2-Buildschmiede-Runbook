"""The HUD as an OBS browser source: the same picture as on screen, with real transparency.

OBS's window capture records the HUD without the colour key and window alpha that Windows applies on screen,
so its transparent parts turn black, and the Runbook's other windows over the game (price check, item filter,
rune book, stash value …) do not come along at all. The browser source /hud-overlay.html shows them with an alpha
channel instead. While the page asks for frames, the HUD hands over every Runbook window shown on its monitor,
each as its own picture with its place: the HUD with the translucent backdrops behind it, then the others from
bottom to top (see StandaloneOverlay._stream_frame). The page draws each where it stands on the monitor. A window
that only moves keeps its picture; the server thread builds a window's PNG only when the page loads it.
"""

from __future__ import annotations

import struct
import threading
import time
import zlib

KEY = b"\x01\x01\x01"  # TRANSPARENT (#010101) as GDI stores it: B, G, R
HUD = "hud"  # the HUD's own window among the windows of a frame
TRADE = "trade"  # the Trade site beside the price check
TRADE_PREF = "stream_trade_site"  # off unless switched on: the site shows the player's account name
FRAME_MS = 100  # how often the HUD hands over a picture while OBS shows the page
TIMER_MS = 40  # the same while the speedrun timer runs, whose hundredths would jump otherwise
IDLE_MS = 500  # how often the HUD checks whether OBS asks
ACTIVE_SECONDS = 3.0  # after this long without a request from the page the HUD stops sending
MIN_ALPHA = 8  # a window more see-through than this is shown to nobody (a click target) and stays out

_DRAWN = bytes([0] + [255] * 255)  # alpha byte -> mask byte


def _keyed(pixels, alpha, translucent=()):
    """B, G, R, A of a layer: the key colour clear, every other pixel at the layer's alpha.

    translucent: ((r, g, b) key, ((r, g, b) colour, alpha)) pairs, the Linux HUD's half-transparent surfaces
    (StandaloneOverlay.translucent_colors); such a pixel shows its colour at its own alpha times the layer's.
    """
    data = bytearray(pixels)
    data[3::4] = b"\xff" * (len(data) // 4)
    # With every alpha byte at 255, the pattern can only match at a pixel boundary. Key colours never contain
    # 0xFF, so every match of a further key holds exactly one alpha byte as well (as in linux.color_key_to_alpha).
    data = data.replace(KEY + b"\xff", b"\x00\x00\x00\x00")
    for (red, green, blue), ((r, g, b), value) in translucent:
        data = data.replace(bytes((blue, green, red, 255)), bytes((b, g, r, value)))
    if alpha < 255:
        data[3::4] = data[3::4].translate(bytes(value * alpha // 255 for value in range(256)))
    return data


def _placed(layer, frame):
    """The layer's B, G, R, A cut to the frame rectangle."""
    x, y, width, height, pixels, alpha, *translucent = layer
    fx, fy, fw, fh = frame
    data = _keyed(pixels, alpha, *translucent)
    if (x, y, width, height) == (fx, fy, fw, fh):
        return data
    out = bytearray(fw * fh * 4)
    left, top = max(x, fx), max(y, fy)
    right, bottom = min(x + width, fx + fw), min(y + height, fy + fh)
    if right <= left or bottom <= top:
        return out
    span = (right - left) * 4
    for row in range(top, bottom):
        source = ((row - y) * width + left - x) * 4
        target = ((row - fy) * fw + left - fx) * 4
        out[target:target + span] = data[source:source + span]
    return out


def compose(frame, layers):
    """B, G, R, A of the frame (x, y, width, height) with the layers drawn from bottom to top.

    A layer is (x, y, width, height, pixels, alpha[, translucent]): GDI pixels whose key colour stays clear.
    Where an upper layer draws, its colour wins and the lower layer still adds to the alpha.
    """
    result = None
    for layer in layers:
        upper = _placed(layer, frame)
        if result is None:
            result = upper
            continue
        alpha = layer[5]
        mask = upper[3::4].translate(_DRAWN)
        wide = bytearray(len(upper))
        for channel in range(4):
            wide[channel::4] = mask
        upper[3::4] = result[3::4].translate(bytes(alpha + value * (255 - alpha) // 255 for value in range(256)))
        drawn = int.from_bytes(wide, "little")
        merged = (int.from_bytes(upper, "little") & drawn) | (int.from_bytes(result, "little") & ~drawn)
        result = bytearray(merged.to_bytes(len(upper), "little"))
    return result if result is not None else bytearray(frame[2] * frame[3] * 4)


def png(width, height, bgra):
    """A PNG with alpha channel from B, G, R, A rows."""
    rgba = bytearray(bgra)
    rgba[0::4] = bgra[2::4]
    rgba[2::4] = bgra[0::4]
    stride = width * 4
    raw = b"".join(b"\x00" + rgba[row:row + stride] for row in range(0, len(rgba), stride))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


class HudStream:
    """The latest windows, shared by the Tk thread (publish) and the server threads (info, picture).

    The frame number counts every change the page has to draw; each window's picture has a number of its own that
    changes only with its content, so a window that moves keeps its PNG.
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.asked = None
        self.pace = FRAME_MS  # ms until the page asks again
        self.frame_id = 0
        self.monitor = None
        self.windows = ()  # (key, picture number, (x, y, width, height)) from bottom to top
        self.contents = {}  # key -> (picture number, ((width, height), layers placed in the window))
        self.images = {}  # key -> (picture number, PNG)
        self.pictures = 0

    def wanted(self):
        with self.lock:
            return self.asked is not None and self.clock() - self.asked < ACTIVE_SECONDS

    def publish(self, monitor, windows):
        """Store the windows shown now, from bottom to top. Returns whether anything changed.

        monitor: (left, top, right, bottom) the page stands for. A window is (key, (x, y, width, height), layers),
        its layers placed on the screen as compose() takes them. No windows: nothing of the Runbook is shown.
        """
        shown = []
        for key, rect, layers in windows:
            x, y, width, height = rect
            shown.append((key, rect, ((width, height), tuple((lx - x, ly - y, *rest) for lx, ly, *rest in layers))))
        with self.lock:
            contents, placed = {}, []
            for key, rect, content in shown:
                known = self.contents.get(key)
                if known is None or known[1] != content:
                    self.pictures += 1
                    known = (self.pictures, content)
                contents[key] = known
                placed.append((key, known[0], tuple(rect)))
            self.contents = contents
            self.images = {key: image for key, image in self.images.items() if key in contents}
            frame = (tuple(monitor) if monitor and placed else None, tuple(placed))
            if frame == (self.monitor, self.windows):
                return False
            self.monitor, self.windows = frame
            self.frame_id += 1
            return True

    def _screen(self):
        """(left, top, right, bottom) of the page: the monitor, or else the windows' bounds."""
        if self.monitor:
            return self.monitor
        rects = [rect for _, _, rect in self.windows] or [(0, 0, 0, 0)]
        return (min(x for x, _, _, _ in rects), min(y for _, y, _, _ in rects),
                max(x + width for x, _, width, _ in rects), max(y + height for _, y, _, height in rects))

    def info(self):
        """The frame number and the windows to draw. Each request keeps the HUD sending for a while."""
        with self.lock:
            now = self.clock()
            if self.asked is not None and now - self.asked >= ACTIVE_SECONDS and self.windows:
                # Nobody published while nobody asked: what was shown then may be closed or no longer for the stream.
                self.monitor, self.windows, self.contents, self.images = None, (), {}, {}
                self.frame_id += 1
            self.asked = now
            left, top, right, bottom = self._screen()
            windows = [{"key": key, "id": picture, "rect": [x - left, y - top, width, height]}
                       for key, picture, (x, y, width, height) in self.windows]
            return {"id": self.frame_id, "pace": self.pace, "visible": any(entry["key"] == HUD for entry in windows),
                    "screen": [right - left, bottom - top], "windows": windows}

    def picture(self, key=HUD):
        """(frame number, picture number, PNG, window rect on its monitor, monitor size), or None while the window
        is not shown."""
        with self.lock:
            rect = next((rect for shown, _, rect in self.windows if shown == key), None)
            if rect is None:
                return None
            ident, (number, (size, layers)), image = self.frame_id, self.contents[key], self.images.get(key)
            left, top, right, bottom = self._screen()
        if image is None or image[0] != number:
            image = (number, png(*size, compose((0, 0, *size), layers)))
            with self.lock:
                if self.contents.get(key, (None,))[0] == number:
                    self.images[key] = image
        x, y, width, height = rect
        return ident, number, image[1], (x - left, y - top, width, height), (right - left, bottom - top)


class PageShots:
    """The pictures of a browser window of ours, read in a thread: that window is another process, and one that hangs
    must not hold the Runbook."""

    def __init__(self, read, clock=time.monotonic):
        self.read, self.clock = read, clock  # read(handle): (x, y, width, height, pixels) or None
        self.handle = self.shot = self.asked = self.wanted = None
        self.run = 0  # a picture belongs to the run it was asked in, not to a later one of the same window
        self.thread = None

    def latest(self, handle):
        """The newest picture of the window, None: none yet. Asks for the next one. handle None: forgets it."""
        now = self.clock()
        if handle != self.handle or self.wanted is None or now - self.wanted > 1:
            self.run += 1
            self.handle, self.shot, self.asked = handle, None, None
        self.wanted = now
        if handle is None:
            return None
        if (self.thread is None or not self.thread.is_alive()) and (
                self.asked is None or now - self.asked >= FRAME_MS / 1000 * .9):
            self.asked = now
            self.thread = threading.Thread(target=self._take, args=(handle, self.run), daemon=True)
            self.thread.start()
        return self.shot

    def _take(self, handle, run):
        try:
            shot = self.read(handle)
        except OSError:
            shot = None  # it closes just now
        if run == self.run:
            self.shot = shot


STREAM = HudStream()
