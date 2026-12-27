"""PoE2 item cards in the look of the Buildschmiede website: framed header, centred lines, game colours.

The header art comes from poe2_item_frames.zip (tools/import_item_frames.py, from the website's tooltip art):
a left cap, a tiled middle and a right cap per rarity, scaled here to any header height without Pillow. The headers of
passive skill tooltips come from the game client in poe2_passive_frames.zip (tools/import_passive_frames.py).
"""

from functools import lru_cache
import json
from pathlib import Path
import struct
import tkinter as tk
from tkinter import font as tkfont
import zipfile
import zlib

PACK = Path(__file__).with_name("poe2_item_frames.zip")
PASSIVE_PACK = Path(__file__).with_name("poe2_passive_frames.zip")
PASSIVE_KINDS = ("passive-normal", "passive-notable", "passive-keystone", "passive-ascendancy", "passive-jewel")
KINDS = ("normal", "magic", "rare", "unique", "gem", "currency", *PASSIVE_KINDS)

# Colours of the website card (shared-ui/craft-form.css, modules/editor/editor.css).
CARD = {
    "window": "#090908", "border": "#554b34", "header": "#191918", "base": "#e2d5a4", "text": "#f1e9d7",
    "label": "#aaa49a", "value": "#d8d1e4", "requires": "#cbc4b4", "mod": "#b5acff", "crafted": "#b8daf2",
    "fractured": "#e4c782", "corrupted": "#e36a62", "rule": "#625840", "footer": "#0d0d0b",
    "footer_line": "#383027", "hover": "#363735", "key": "#665d4c", "key_text": "#dfd3b8",
    "line_dark": "#705732", "line_light": "#ae8b53",
}
NAME_COLORS = {"normal": "#c8c8c8", "magic": "#8888ff", "rare": "#ffff77", "unique": "#af6025",
               "gem": "#1ba29b", "currency": "#aa9e82",
               # Passive names in colours of the client's UI palette (metadata/ui/uisettings.xml): "normal" for small
               # passives and sockets, the light header colour for notables, "title" for keystones, "TitleTextColour2"
               # for ascendancy nodes.
               "passive-normal": "#c8c8c8", "passive-notable": "#e3cd97", "passive-keystone": "#e7b478",
               "passive-ascendancy": "#cab888", "passive-jewel": "#c8c8c8"}
ACTION_COLORS = {"copy": "#e0d9c9", "trade": "#96cfc1", "affixes": "#95cddd", "regex": "#adcf86",
                 "crafting": "#e7bc83", "compare": "#c6a9ec", "inspect": "#cac3b6"}


@lru_cache(maxsize=2)
def _pack(path=PACK):
    try:
        archive = zipfile.ZipFile(path)
        return archive, json.loads(archive.read("manifest.json"))["pieces"]
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None, {}


def _piece(name):
    archive, pieces = _pack(PASSIVE_PACK if name.startswith("passive-") else PACK)
    if archive is None or name not in pieces:
        return None
    width, height = pieces[name]
    return width, height, archive.read("rgba/" + name)


def _scale(raw, width, height, target_width, target_height):
    """Bilinear resampling of opaque or alpha RGBA pixels to any rectangle."""
    result = bytearray(target_width * target_height * 4)

    def positions(source, target):
        rows = []
        for index in range(target):
            position = max(0.0, (index + .5) * source / target - .5)
            low = min(int(position), source - 1)
            rows.append((low, min(low + 1, source - 1), int((position - low) * 256)))
        return rows

    xs, ys = positions(width, target_width), positions(height, target_height)
    dest = 0
    stride = width * 4
    for y0, y1, fy in ys:
        top, bottom = y0 * stride, y1 * stride
        for x0, x1, fx in xs:
            a, b, c, d = top + 4 * x0, top + 4 * x1, bottom + 4 * x0, bottom + 4 * x1
            wa, wb, wc, wd = (256 - fx) * (256 - fy), fx * (256 - fy), (256 - fx) * fy, fx * fy
            for k in range(4):
                result[dest + k] = (wa * raw[a + k] + wb * raw[b + k] + wc * raw[c + k] + wd * raw[d + k]
                                    + 32768) >> 16
            dest += 4
    return bytes(result)


def _png(pixels, width, height):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))

    stride = width * 4
    rows = b"".join(b"\0" + pixels[n:n + stride] for n in range(0, len(pixels), stride))
    header = struct.pack(">2I5B", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b"")


def frame_piece(master, name, height):
    """A header piece scaled to height, keeping its aspect ratio; None when the pack is missing."""
    height = max(1, int(height))
    root = master._root()
    cache = getattr(root, "_poe2_item_frames", None)
    if cache is None:
        root._poe2_item_frames = cache = {}
    key = name, height
    if key not in cache:
        piece = _piece(name)
        if piece is None:
            return None
        width, source_height, raw = piece
        target_width = max(1, round(width * height / source_height))
        try:
            cache[key] = tk.PhotoImage(master=root, data=_png(_scale(raw, width, source_height, target_width, height),
                                                              target_width, height), format="png")
        except tk.TclError:
            return None
    return cache[key]


def _resolves(widget, family):
    # Fonts registered privately for the process (the bundled Cinzel) are missing from the family list,
    # but Tk still finds them by name.
    try:
        return tkfont.Font(root=widget._root(), family=family, size=12).actual("family").casefold() == family.casefold()
    except tk.TclError:
        return False


def game_family(widget):
    """The game's Fontin SmallCaps when installed, else the bundled Cinzel, whose lower case are small caps."""
    root = widget._root()
    cached = getattr(root, "_poe2_game_family", False)
    if cached is False:
        cached = next((name for name in ("Fontin SmallCaps", "Fontin Small Caps", "Cinzel") if _resolves(root, name)),
                      None)
        root._poe2_game_family = cached
    return cached


def fontin_installed(widget):
    return (game_family(widget) or "").casefold().startswith("fontin")


class ItemHeader(tk.Canvas):
    """The framed title of an item card: caps and tiled middle in the rarity's art, name and base centred."""

    def __init__(self, parent, kind, title, base, *, px, title_font, base_font):
        super().__init__(parent, bg=CARD["header"], highlightthickness=0, bd=0, height=px(44))
        self.kind = kind if kind in KINDS else "normal"
        self.title, self.base = title, base
        self.px, self.title_font, self.base_font = px, title_font, base_font
        self.drawn = None
        self.bind("<Configure>", self._draw)

    def _seams(self, text, font, room):
        """`text` with a new line after the hyphen of a word that is wider than the header: Tk broke the
        "Schlangenschuppen-Wams" into "W" and "ams" (23.12.2026)."""
        def wide(word):
            return self.tk.call("font", "measure", font, "-displayof", self, word) > room
        return " ".join(word.replace("-", "-\n") if wide(word) else word for word in text.split(" "))

    def set(self, kind, title, base):
        """Another card in the same header, such as the next node of a route."""
        self.kind = kind if kind in KINDS else "normal"
        self.title, self.base = title, base
        self._draw()

    def _title_font(self, title, room):
        """The title's font, smaller where its longest word is wider than the room: Tk breaks a word anywhere."""
        font = tkfont.Font(root=self, font=self.title_font)
        wide = max(map(font.measure, title.split()), default=0)
        if wide <= room:
            return self.title_font
        size = int(font.cget("size"))
        while wide > room and abs(size) > 7:
            size -= 1 if size > 0 else -1
            font.configure(size=size)
            wide = max(map(font.measure, title.split()))
        self.small_title = font  # Tk forgets a font nobody holds
        return font

    def _draw(self, _event=None):
        width = self.winfo_width()
        if width <= 1:
            return
        px = self.px
        wrap = max(px(60), width - 2 * px(30))
        self.delete("all")
        lines = []
        if self.title:
            title = self._seams(self.title, self.title_font, wrap)
            lines.append(self.create_text(0, 0, text=title, fill=NAME_COLORS.get(self.kind, NAME_COLORS["normal"]),
                                          font=self._title_font(title, wrap),
                                          width=wrap, justify="center", anchor="n"))
        if self.base:
            lines.append(self.create_text(0, 0, text=self._seams(self.base, self.base_font, wrap),
                                          fill=CARD["base"], font=self.base_font, width=wrap, justify="center",
                                          anchor="n"))
        heights = [self.bbox(item)[3] - self.bbox(item)[1] for item in lines]
        content = sum(heights) + px(1) * max(0, len(lines) - 1)
        height = max(px(44), content + px(12))
        if int(self.cget("height")) != height:
            self.configure(height=height)
        middle = frame_piece(self, f"{self.kind}-middle", height)
        if middle is not None:
            step = middle.width()
            start = width // 2 - step // 2
            x = start - step * (start // step + 1)
            while x < width:
                self.create_image(x, 0, image=middle, anchor="nw")
                x += step
            left, right = (frame_piece(self, f"{self.kind}-{side}", height) for side in ("left", "right"))
            if left is not None:
                self.create_image(0, 0, image=left, anchor="nw")
            if right is not None:
                self.create_image(width, 0, image=right, anchor="ne")
        y = (height - content) // 2
        for item, line_height in zip(lines, heights):
            self.coords(item, width // 2, y)
            self.tag_raise(item)
            y += line_height + px(1)
        self.drawn = (width, height)


def separator(parent, px, *, share=.86):
    """The card's thin gold rule: dark at the ends, light in the middle."""
    canvas = tk.Canvas(parent, height=px(1) + 2 * px(3), bg=CARD["window"], highlightthickness=0, bd=0)

    def draw(_event=None):
        canvas.delete("all")
        width = canvas.winfo_width()
        span = int(width * share)
        left = (width - span) // 2
        steps = 24
        for step in range(steps):
            t = step / (steps - 1)
            weight = 1 - abs(t - .5) * 2
            color = _mix(CARD["window"], _mix(CARD["line_dark"], CARD["line_light"], weight), min(1, weight * 2.2))
            x0 = left + span * step // steps
            x1 = left + span * (step + 1) // steps
            canvas.create_line(x0, px(3), x1, px(3), fill=color, width=px(1))

    canvas.bind("<Configure>", draw)
    return canvas


def _mix(one, two, amount):
    a = [int(one[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(two[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))
