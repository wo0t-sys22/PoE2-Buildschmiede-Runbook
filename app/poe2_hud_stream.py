"""The HUD as an OBS browser source: the same picture as on screen, with real transparency.

OBS's window capture records the HUD without the colour key and window alpha that Windows applies on screen,
so its transparent parts turn black. The browser source /hud-overlay.html shows the picture with an alpha
channel instead. While the page asks for frames, the HUD hands over its window and the translucent backdrops
behind it (see StandaloneOverlay._stream_hud). The server thread builds the PNG only when the page loads it.
"""

from __future__ import annotations

import struct
import threading
import time
import zlib

KEY = b"\x01\x01\x01"  # TRANSPARENT (#010101) as GDI stores it: B, G, R
FRAME_MS = 100  # how often the HUD hands over a picture while OBS shows the page
IDLE_MS = 500  # how often the HUD checks whether OBS asks
ACTIVE_SECONDS = 3.0  # after this long without a request from the page the HUD stops sending

_DRAWN = bytes([0] + [255] * 255)  # alpha byte -> mask byte


def _keyed(pixels, alpha):
    """B, G, R, A of a layer: the key colour clear, every other pixel at the layer's alpha."""
    data = bytearray(pixels)
    data[3::4] = b"\xff" * (len(data) // 4)
    # With every alpha byte at 255, the pattern can only match at a pixel boundary.
    data = data.replace(KEY + b"\xff", b"\x00\x00\x00\x00")
    if alpha < 255:
        data[3::4] = data[3::4].translate(bytes([0] + [alpha] * 255))
    return data


def _placed(layer, frame):
    """The layer's B, G, R, A cut to the frame rectangle."""
    x, y, width, height, pixels, alpha = layer
    fx, fy, fw, fh = frame
    data = _keyed(pixels, alpha)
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

    A layer is (x, y, width, height, pixels, alpha): GDI pixels whose key colour stays clear.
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
    """The latest HUD picture, shared by the Tk thread (publish) and the server threads (info, picture)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.asked = None
        self.frame_id = 0
        self.frame = (None, None, ())  # rect, monitor, layers
        self.image = None  # (frame_id, PNG)

    def wanted(self):
        with self.lock:
            return self.asked is not None and self.clock() - self.asked < ACTIVE_SECONDS

    def publish(self, rect, monitor, layers):
        """Store a new picture. rect None means the HUD is hidden. Returns whether anything changed."""
        frame = (rect, monitor, tuple(layers)) if rect else (None, None, ())
        with self.lock:
            if frame == self.frame:
                return False
            self.frame = frame
            self.frame_id += 1
            self.image = None
            return True

    def info(self):
        """The current frame number. Each request keeps the HUD sending for a while."""
        with self.lock:
            self.asked = self.clock()
            return {"id": self.frame_id, "visible": self.frame[0] is not None}

    def picture(self):
        """(frame number, PNG, HUD rect on its monitor, monitor size) or None while the HUD is hidden."""
        with self.lock:
            ident, (rect, monitor, layers), image = self.frame_id, self.frame, self.image
        if rect is None:
            return None
        left, top, right, bottom = monitor or (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
        placement = (rect[0] - left, rect[1] - top, rect[2], rect[3])
        if image is None or image[0] != ident:
            image = (ident, png(rect[2], rect[3], compose(rect, layers)))
            with self.lock:
                if self.frame_id == ident:
                    self.image = image
        return ident, image[1], placement, (right - left, bottom - top)


STREAM = HudStream()
