"""Smooth round shapes for Design C: rounded boxes, discs, rings and art in a disc.

Tk draws neither rounded corners nor smooth edges. Every shape here is a small RGBA picture; Tk 8.6 blends its
alpha into whatever lies below. A rounded box is four such corners and plain rectangles, so it stays cheap at any
size. The pictures are kept per Tk root, so every window and test has its own.

Hard edges (`set_hard_edges`): Windows makes only pixels of exactly the colour key (TRANSPARENT, #010101) see-through.
A smooth edge mixes its colour with the key below into dark near-key pixels that stay on screen as a dark fringe
around every rounded card (Fabi, 18.12.2026, picture 179). With hard edges each pixel is the border, the fill or
nothing, never a mix with the key, and boxes get a 2 px border so the round stays even (Fabi's choice C4). Linux
keeps the smooth edges: its mirror window has real partial transparency.
"""

from __future__ import annotations

from array import array
from collections import OrderedDict
from contextlib import contextmanager
from functools import lru_cache
from itertools import islice
import math
import re
from threading import Lock, Thread
import tkinter as tk

from poe2_build_art import _clip_circle, _png, _png_rows, _positions, _resize, build_icon
from poe2_hud_icons import hud_icon
from poe2_overlay_theme_art import mix_color

DISC = "#1b1d21"
KEY = (1, 1, 1)  # TRANSPARENT of the HUD as RGB, the Windows colour key
# Hard edges on the Windows HUD with its colour key; see the module text.
_HARD = [False]
# Design C's corner radii in logical pixels: cards, and the pills of buttons and chips.
CARD_RADIUS = 10
PILL_RADIUS = 13
ROUND_KEPT = 500  # round icons and pills kept after use; an open page shows less than a hundred


def _rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def _clamp(value):
    return 0.0 if value <= 0 else 1.0 if value >= 1 else value


def set_hard_edges(hard):
    """Draw every edge from now on without half tones (the HUD on the Windows colour key), or smooth again."""
    _HARD[0] = bool(hard)


def hard_edges():
    return _HARD[0]


@contextmanager
def smooth_edges():
    """Pictures made inside keep their half tones, also on the Windows HUD: for shapes on a solid ground."""
    hard = _HARD[0]
    _HARD[0] = False
    try:
        yield
    finally:
        _HARD[0] = hard


def edge_width(width):
    """The border width of a box: at least 2 px with hard edges, so a stepped round stays closed and even."""
    return max(width, 2) if _HARD[0] and width else width


def _cached(master, key, paint):
    key = (*key, _HARD[0])
    root = master._root()
    cache = root.__dict__.setdefault("_atlas_looks", {})
    if key not in cache:
        size, pixels = paint()
        cache[key] = tk.PhotoImage(master=root, data=_png(bytes(pixels), size), format="png")
    if key[0] == "pill":
        _used(root, cache, key)
    return cache[key]


def _used(root, cache, key):
    """Keeps the round icons and pills last asked for: their number follows from the entries one looks at, and a round
    through the Lexicon left two thousand of them (24.12.2026). One a widget still shows stays."""
    order = root.__dict__.setdefault("_atlas_looks_used", OrderedDict())
    order[key] = None
    order.move_to_end(key)
    if len(order) <= ROUND_KEPT:
        return
    for old in list(islice(order, 4)):
        if old not in cache or not root.tk.getboolean(root.tk.call("image", "inuse", cache[old].name)):
            del order[old]
            cache.pop(old, None)
        else:
            order.move_to_end(old)


def _put(pixels, index, color, alpha):
    if _HARD[0]:
        # A pixel is the shape or the ground: half covered ones would mix with the colour key below.
        alpha = 1.0 if alpha >= .5 else 0.0
    pixels[index:index + 4] = bytes((*color, round(255 * alpha)))


def _blend(first, second, share):
    """first over second with first's share of the colour."""
    if _HARD[0] and KEY in (first, second):
        # A fill of the key colour stays the key or becomes the other colour, never a dark mix of both.
        share = 1.0 if share >= .5 else 0.0
    return tuple(round(a * share + b * (1 - share)) for a, b in zip(first, second))


def solid(color):
    """A colour Tk can name as #rrggbb, or None for an empty or system colour."""
    return color if isinstance(color, str) and len(color) == 7 and color.startswith("#") else None


@lru_cache(maxsize=256)
def _quarter(count, radius, width, soft):
    """The upper left quarter of a disc as count rows of count pixels: (clear ones, ((share of the fill, cover), …)
    along the edge, plain ones). Its colours do not matter to it, so the many colours of a few shapes share it: a
    window's first page paints up to a hundred corners (night run 30.12.2026). width None: no edge."""
    rows = []
    for y in range(count):
        clear, mixed, plain = 0, [], 0
        for x in range(count):
            distance = math.hypot(radius - x - .5, radius - y - .5)
            outer = _clamp(radius - distance + soft)
            if not outer:
                clear += 1
                continue
            inner = outer if width is None else _clamp(radius - width - distance + soft)
            if inner == outer == 1:
                plain = count - x  # and so is the rest of the row, nearer to the middle
                break
            mixed.append((inner / outer, outer))
        rows.append((clear, tuple(mixed), plain))
    return tuple(rows)


def _quarter_rows(count, radius, fill, edge, width, soft):
    """The rows of _quarter as RGBA bytes."""
    inside, rim, painted = _rgb(fill), _rgb(edge or fill), {}
    plain, rows = bytes((*inside, 255)), []
    for clear, mixed, rest in _quarter(count, radius, width if edge else None, soft):
        for part in mixed:
            if part not in painted:
                pixel = bytearray(4)
                _put(pixel, 0, _blend(inside, rim, part[0]), part[1])
                painted[part] = bytes(pixel)
        rows.append(bytes(4 * clear) + b"".join([painted[part] for part in mixed]) + plain * rest)
    return rows


def _mirrored(row):
    """The pixels of a row from the right to the left."""
    return array("I", row)[::-1].tobytes()


def _disc_rows(size, fill, edge, width):
    """A quarter of the disc is worked out, the rest is its mirror."""
    half = [row + _mirrored(row[:size // 2 * 4])
            for row in _quarter_rows((size + 1) // 2, size / 2, fill, edge, width, 0)]
    return half + half[:size // 2][::-1]


def corner(master, radius, fill, edge=None, width=1, which="nw"):
    """One corner of a rounded box: a quarter disc, its edge `width` pixels wide."""
    def paint():
        rows = _quarter_rows(radius, radius, fill, edge, width, .5)
        if which in ("ne", "se"):
            rows = [_mirrored(row) for row in rows]
        return radius, b"".join(rows[::-1] if which in ("sw", "se") else rows)
    return _cached(master, ("corner", radius, fill, edge, width, which), paint)


def disc(master, size, fill, edge=None, width=1):
    """A filled disc with an optional ring at its edge."""
    return _cached(master, ("disc", size, fill, edge, width),
                   lambda: (size, b"".join(_disc_rows(size, fill, edge, width))))


def ring(master, size, stroke, parts, track=None, gap=0.0):
    """A ring of `stroke` pixels: parts (start, end, colour) as shares of the turn from the top, clockwise, on a
    track colour. gap leaves pixels free between the parts."""
    parts = tuple(parts)

    def paint():
        pixels = bytearray(size * size * 4)
        centre = size / 2
        middle = size / 2 - stroke / 2 - .25
        back = _rgb(track) if track else None
        coloured = [(start, end, _rgb(colour)) for start, end, colour in parts if end > start]
        for y in range(size):
            for x in range(size):
                dx, dy = x + .5 - centre, y + .5 - centre
                distance = math.hypot(dx, dy)
                radial = _clamp(stroke / 2 - abs(distance - middle) + .5)
                if not radial:
                    continue
                turn = (math.atan2(dx, -dy) / math.tau) % 1
                share, colour = 0.0, None
                for start, end, rgb in coloured:
                    if start <= turn < end or end - start >= 1:
                        along = min(turn - start, end - turn) * math.tau * distance if end - start < 1 else 99
                        share, colour = _clamp(along - gap / 2 + .5), rgb
                        break
                if back is None:
                    if colour is None or not share:
                        continue
                    _put(pixels, (y * size + x) * 4, colour, radial * share)
                else:
                    shown = _blend(colour, back, share) if colour else back
                    _put(pixels, (y * size + x) * 4, shown, radial)
        return size, pixels
    return _cached(master, ("ring", size, stroke, parts, track, gap), paint)


def draw_box(canvas, x0, y0, x1, y1, radius, fill, edge=None, width=1, tags=()):
    """A rounded box from pixel x0, y0 up to x1, y1 on a canvas: four smooth corners and plain rectangles.

    Returns the corner pictures, which the caller keeps alive as long as the box is shown."""
    x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
    radius = max(1, min(round(radius), (x1 - x0) // 2, (y1 - y0) // 2))
    width = edge_width(width)
    fill, edge = solid(fill), solid(edge)
    if fill is None:
        return []
    pictures = []
    for which, x, y in (("nw", x0, y0), ("ne", x1, y0), ("sw", x0, y1), ("se", x1, y1)):
        picture = corner(canvas, radius, fill, edge, width, which)
        pictures.append(picture)
        canvas.create_image(x, y, image=picture, anchor=which, tags=tags)
    canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, width=0, tags=tags)
    canvas.create_rectangle(x0, y0 + radius, x0 + radius, y1 - radius, fill=fill, width=0, tags=tags)
    canvas.create_rectangle(x1 - radius, y0 + radius, x1, y1 - radius, fill=fill, width=0, tags=tags)
    if edge and width:
        for strip in ((x0 + radius, y0, x1 - radius, y0 + width), (x0 + radius, y1 - width, x1 - radius, y1),
                      (x0, y0 + radius, x0 + width, y1 - radius), (x1 - width, y0 + radius, x1, y1 - radius)):
            canvas.create_rectangle(*strip, fill=edge, width=0, tags=tags)
    return pictures


def safe_inset(radius, inset, edge=1):
    """The smallest inset that keeps square content inside the rounded edge of a box."""
    return max(inset, math.ceil(radius - (radius - edge) / math.sqrt(2)))


def disc_icon(master, size, *, art=None, glyph=None, color="#f0ede7", ground=DISC, edge=None, width=1,
              shade=1.0, fill_share=.72, badge=None, zoom=0):
    """Art cut to a circle, or a HUD glyph, centred in a dark disc with an optional ring: the round icons of
    Design C. One picture, so it works as the image of a plain Tk button or label. badge, a colour, adds the
    round check mark of a chosen goal at the lower right. zoom fills the whole disc with the middle of the art (a
    scene, an emblem with a margin) instead of setting it inside the disc."""
    # No ring any more: at HUD sizes it never looked sharp (Fabi, 18.12.2026). The disc alone carries the icon.
    edge = None
    size = max(8, round(size))
    key = ("disc-icon", size, art, glyph, color, ground, edge, width, shade, fill_share, badge, zoom, _HARD[0])
    root = master._root()
    cache = root.__dict__.setdefault("_atlas_looks", {})
    if key in cache:
        _used(root, cache, key)
        return cache[key]
    base = disc(master, size, ground, edge, width)
    picture = tk.PhotoImage(master=root, width=size, height=size)
    picture.tk.call(picture.name, "copy", base.name)
    inner = None
    if art and zoom:
        inner = build_icon(master, art, size, shade=shade, circle=True, zoom=zoom)
    elif art:
        inner = build_icon(master, art, max(4, size - 2 * max(width, 1) - max(2, size // 9)), shade=shade,
                           circle=True)
    if inner is None and glyph:
        inner = hud_icon(master, glyph, max(4, round(size * fill_share * .78)), color)
    if inner is not None:
        x = (size - inner.width()) // 2
        y = (size - inner.height()) // 2
        picture.tk.call(picture.name, "copy", inner.name, "-to", x, y, "-compositingrule", "overlay")
    if badge:
        mark = round_check(master, max(8, round(size * .36)), True, badge)
        spot = size - mark.width()
        picture.tk.call(picture.name, "copy", mark.name, "-to", spot, spot, "-compositingrule", "overlay")
    cache[key] = picture
    _used(root, cache, key)
    return picture


_PPM_HEAD = re.compile(rb"P6\s+(\d+)\s+(\d+)\s+255\s")


def _photo_rgb(source, width, height):
    """The RGB bytes of a Tk photo, row by row. Tk hands them over as a binary PPM in well under a millisecond; its
    list of "#rrggbb" words took 150 ms for a screenshot of 840 x 323 (maps-fehlend, 19.12.2026). The words stay the
    way when a Tk gives no PPM."""
    try:
        data = source.tk.call(source.name, "data", "-format", "ppm")
    except tk.TclError:
        data = None
    if isinstance(data, (bytes, bytearray)):
        head = _PPM_HEAD.match(data)
        if head and (int(head.group(1)), int(head.group(2))) == (width, height) \
                and len(data) - head.end() == width * height * 3:
            return bytes(data[head.end():])
    rows = source.tk.splitlist(source.tk.call(source.name, "data"))
    # Each row is "#rrggbb #rrggbb …": one hex string, read in C instead of pixel by pixel.
    text = "".join(" ".join(row) if isinstance(row, tuple) else str(row) for row in rows)
    return bytes.fromhex(text.replace("#", "").replace(" ", ""))


def _photo(master, path):
    """(width, height, opaque RGBA bytes) of a PNG photo, a screenshot from the game; None when it cannot be read."""
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    cache = master._root().__dict__.setdefault("_atlas_looks", {})
    key = ("photo", str(path), stamp)
    if key not in cache:
        try:
            source = tk.PhotoImage(master=master._root(), file=str(path))
        except tk.TclError:
            return None
        width, height = source.width(), source.height()
        rgb = _photo_rgb(source, width, height)
        pixels = bytearray(b"\xff") * (width * height * 4)
        for channel in range(3):
            pixels[channel::4] = rgb[channel::3]
        cache[key] = width, height, pixels
    return cache[key]


def warm_photo(master, path):
    """Reads a photo ahead: whoever scales or cuts it later finds it ready."""
    _photo(master, path)


def photo_size(master, path):
    """(width, height) of a photo, None without it."""
    photo = _photo(master, path)
    return photo[:2] if photo else None


def _crop(pixels, width, left, top, crop_width, crop_height):
    stride = width * 4
    return b"".join(bytes(pixels[(top + row) * stride + left * 4:(top + row) * stride + (left + crop_width) * 4])
                    for row in range(crop_height))


def _lanes(row):
    """The bytes of a row as one integer with a 16-bit lane per byte, so a whole row is weighted in C."""
    spread = bytearray(2 * len(row))
    spread[0::2] = row
    return int.from_bytes(spread, "little")


def _scale(pixels, width, height, target_width, target_height):
    """Bilinear scaling of opaque RGBA pixels to another size: Tk scales pictures only by whole steps.

    Both steps weigh whole rows or columns as big integers in C instead of pixel by pixel (maps-fehlend, 19.12.2026:
    a map's banner 420 px wide took 10 ms instead of 42, to the bit the same picture). First the upper and lower
    source rows of each target row are mixed, a 16-bit lane per colour byte (at most 255 · 256); then each target
    column mixes its left and right source columns in 32-bit lanes (at most 255 · 256 · 256 + 32768) and keeps the
    third byte of each lane, the value >> 16."""
    stride = width * 4
    rows, parts = {}, []
    for y0, y1, fy in _positions(height, target_height):
        for y in (y0, y1):
            if y not in rows:
                rows[y] = _lanes(pixels[y * stride:(y + 1) * stride])
        parts.append((rows[y0] * (256 - fy) + rows[y1] * fy).to_bytes(2 * stride, "little"))
        rows = {y: rows[y] for y in rows if y >= y0}
    mixed, step = b"".join(parts), 2 * stride
    half = int.from_bytes((32768).to_bytes(4, "little") * target_height, "little")
    columns = {}

    def column(lane):
        if lane not in columns:
            spread = bytearray(4 * target_height)
            spread[0::4] = mixed[2 * lane::step]
            spread[1::4] = mixed[2 * lane + 1::step]
            columns[lane] = int.from_bytes(spread, "little")
        return columns[lane]

    result = bytearray(b"\xff") * (target_width * target_height * 4)
    for x, (x0, x1, fx) in enumerate(_positions(width, target_width)):
        for k in (0, 1, 2):
            value = column(4 * x0 + k) * (256 - fx) + column(4 * x1 + k) * fx + half
            result[4 * x + k::4 * target_width] = value.to_bytes(4 * target_height, "little")[2::4]
        if len(columns) > 64:
            columns = {lane: columns[lane] for lane in columns if lane >= 4 * x0}
    return result


def _dots(pixels, width, height, count, chosen, size, gap):
    """Smooth round dots drawn into opaque pixels at the bottom middle: which of several pictures shows."""
    left = (width - count * size - (count - 1) * gap) // 2
    top = height - size - max(size, 4)
    radius = size / 2
    for number in range(count):
        colour = (240, 237, 231) if number == chosen else (150, 145, 140)
        strength = 1.0 if number == chosen else .75
        for y in range(size):
            for x in range(size):
                cover = _clamp(radius - math.hypot(x + .5 - radius, y + .5 - radius) + .5) * strength
                column, row = left + number * (size + gap) + x, top + y
                if not cover or not (0 <= column < width and 0 <= row < height):
                    continue
                at = (row * width + column) * 4
                for k in (0, 1, 2):
                    pixels[at + k] = round(pixels[at + k] * (1 - cover) + colour[k] * cover)


def photo_disc(master, path, size):
    """A PNG photo, a screenshot from the game, cut to a circle of size pixels from its middle square (a boss in its
    bar, Fabi 18.12.2026). None without it."""
    size = max(8, round(size))
    photo = _photo(master, path)
    if photo is None:
        return None
    cache = master._root().__dict__.setdefault("_atlas_looks", {})
    key = ("photo-disc", str(path), id(photo[2]), size)
    if key not in cache:
        width, height, pixels = photo
        side = min(width, height)
        pixels = _crop(pixels, width, (width - side) // 2, (height - side) // 2, side, side)
        if side != size:
            pixels = _resize(pixels, side, size)
        cache[key] = tk.PhotoImage(master=master._root(), data=_png(_clip_circle(pixels, size), size), format="png")
    return cache[key]


SCENES_KEPT = 14  # scenes kept ready: the options' start page, its search and the eight tiles, with room for a resize
_SCENES, _SCENES_LOCK = OrderedDict(), Lock()


def photo_scene(master, path, width, height, ground, cover, top=.2):
    """A scene of the game over width × height, cut and never stretched, blended into `ground` row by row: cover is
    ((height, share of the ground), …) from the top to the bottom, `top` how far down the scene the cut begins. The
    caller keeps the picture; None without the photo."""
    key = str(path), width, height, ground, cover, top
    with _SCENES_LOCK:
        data = _SCENES.get(key)
    if data is None:
        photo = _photo(master, path)
        if photo is None:
            return None
        data = _keep_scene(photo, key)
    return tk.PhotoImage(master=master._root(), data=data, format="ppm")


def warm_scene(master, path, width, height, ground, cover, top=.2):
    """Scales and blends a scene ahead, in the background: a tenth of a second when a page asks for it."""
    key = str(path), width, height, ground, cover, top
    with _SCENES_LOCK:
        if key in _SCENES:
            return
    if (photo := _photo(master, path)) is not None:
        Thread(target=_keep_scene, args=(photo, key), name="scene-warm", daemon=True).start()


def _keep_scene(photo, key):
    data = _scene_ppm(photo, *key[1:])
    with _SCENES_LOCK:
        _SCENES[key] = data
        _SCENES.move_to_end(key)
        while len(_SCENES) > SCENES_KEPT:
            _SCENES.popitem(last=False)
    return data


def _scene_ppm(photo, width, height, ground, cover, top):
    wide, high, pixels = photo
    crop_width = min(wide, max(1, round(high * width / height)))
    crop_height = min(high, max(1, round(crop_width * height / width)))
    pixels = _crop(pixels, wide, (wide - crop_width) // 2, round((high - crop_height) * top), crop_width, crop_height)
    pixels = _scale(pixels, crop_width, crop_height, width, height)
    color, stride, tables, rows = _rgb(ground), 4 * width, {}, [b"P6 %d %d 255\n" % (width, height)]
    for y in range(height):
        place = (y + .5) / height
        share = next((a + (b - a) * (place - y0) / (y1 - y0) for (y0, a), (y1, b) in zip(cover, cover[1:])
                      if place <= y1), 1)
        row, step = pixels[y * stride:(y + 1) * stride], round(255 * share)
        if step not in tables:
            tables[step] = [bytes((value * (255 - step) + part * step + 127) // 255 for value in range(256))
                            for part in color]
        line = bytearray(3 * width)
        for channel, table in enumerate(tables[step]):
            line[channel::3] = row[channel::4].translate(table)
        rows.append(line)
    return b"".join(rows)


def _rounded_cover(x, y, width, inset, radius):
    """How much of the pixel (x, y) lies in a box open at the bottom, inset from the left, top and right, with
    round upper corners."""
    left, right, top = inset, width - inset, inset
    cx, cy = x + .5, y + .5
    if cx < left or cx > right or cy < top:
        return 0.0
    if cy < top + radius:
        corner = left + radius if cx < left + radius else right - radius if cx > right - radius else None
        if corner is not None:
            return _clamp(radius - math.hypot(cx - corner, cy - top - radius) + .5)
    return 1.0


def photo_banner(master, path, width, height, radius=0, marks=None, *, edge=None, fade=None):
    """A photo filling width × height from its middle (cut, never stretched), its upper corners rounded by radius:
    a map's screenshot across the whole top of its card (Fabi, 18.12.2026). marks, (count, chosen, size, gap), puts
    that many round dots at the bottom middle, the chosen one light. edge, (colour, inset), draws the card's line
    over the top and the sides; fade, (colour, rows), lets the last rows run into the card's fill. None without it."""
    width, height = max(1, round(width)), max(1, round(height))
    photo = _photo(master, path)
    if photo is None:
        return None
    cache = master._root().__dict__.setdefault("_atlas_looks", {})
    key = ("photo-banner", str(path), id(photo[2]), width, height, radius, marks, edge, fade, _HARD[0])
    if key not in cache:
        source_width, source_height, pixels = photo
        # The largest part of the photo with the banner's proportions.
        crop_width = min(source_width, round(source_height * width / height))
        crop_height = min(source_height, round(crop_width * height / width))
        pixels = _crop(pixels, source_width, (source_width - crop_width) // 2, (source_height - crop_height) // 2,
                       crop_width, crop_height)
        pixels = _scale(pixels, crop_width, crop_height, width, height)
        radius = min(radius, width // 2, height)
        if fade:
            # The picture runs into the card below it instead of ending in a hard edge (Fabi, 18.12.2026).
            ground, rows = _rgb(fade[0]), max(1, min(height, round(fade[1])))
            for y in range(height - rows, height):
                share = (y - (height - rows) + 1) / rows
                share = share * share * (3 - 2 * share)
                for x in range(width):
                    index = (y * width + x) * 4
                    pixels[index:index + 3] = bytes(_blend(ground, tuple(pixels[index:index + 3]), share))
        if marks and marks[0] > 1:
            _dots(pixels, width, height, *marks)
        if edge:
            # The card's line goes on over the picture (Fabi, 18.12.2026: else it stops halfway down the card).
            line, inset = _rgb(edge[0]), edge[1]
            band = inset + radius + 2
            for y in range(height):
                columns = range(width) if y < band else (*range(band), *range(width - band, width))
                for x in columns:
                    outer = _rounded_cover(x, y, width, inset, radius)
                    inner = _rounded_cover(x, y, width, inset + 1, max(0, radius - 1))
                    if _HARD[0]:
                        outer, inner = float(outer >= .5), float(inner >= .5)
                    index = (y * width + x) * 4
                    color = _blend(tuple(pixels[index:index + 3]), line, inner / outer) if outer else line
                    pixels[index:index + 4] = bytes((*color, round(255 * outer)))
        else:
            for y in range(radius):
                for x in range(radius):
                    cover = _clamp(radius - math.hypot(x + .5 - radius, y + .5 - radius) + .5)
                    if _HARD[0]:
                        cover = 1.0 if cover >= .5 else 0.0
                    for column in (x, width - 1 - x):
                        pixels[(y * width + column) * 4 + 3] = round(255 * cover)
        stride = width * 4
        cache[key] = tk.PhotoImage(master=master._root(), format="png", data=_png_rows(
            [pixels[row * stride:(row + 1) * stride] for row in range(height)], width, 6))
    return cache[key]


def arrow_disc(master, size, direction, fill, edge, ink, *, horizontal=False, margin=0):
    """A round page button: a disc with a smooth chevron pointing up (direction -1) or down (1), or with horizontal
    left (-1) or right (1). `margin` leaves that many clear pixels right of the disc, the gap to a caption beside
    it (Tk's compound="left" puts none)."""
    width = size + margin

    def paint():
        mark, radius = _rgb(ink), size / 2
        stroke = max(1.6, size / 11)
        half_width, half_height = size * .19, size * .095
        centre = radius + direction * size * .015
        apex = (radius, centre + direction * half_height)
        left, right = ((radius + side * half_width, centre - direction * half_height) for side in (-1, 1))
        pixels = bytearray(b"".join(row + bytes(4 * margin) for row in _disc_rows(size, fill, edge, 1)))
        # Only pixels this near to the chevron have some of it.
        reach = stroke / 2 + .5
        across = range(max(0, int(left[0] - reach - .5)), min(size, math.ceil(right[0] + reach + .5)))
        along = range(max(0, int(min(left[1], apex[1]) - reach - .5)),
                      min(size, math.ceil(max(left[1], apex[1]) + reach + .5)))
        for b in along:
            for a in across:
                line = min(_segment_distance(a + .5, b + .5, left, apex), _segment_distance(a + .5, b + .5, apex, right))
                share, at = _clamp(stroke / 2 - line + .5), 4 * (a * width + b if horizontal else b * width + a)
                if share and any(pixels[at:at + 4]):
                    pixels[at:at + 3] = bytes(_blend(mark, tuple(pixels[at:at + 3]), share))
        return width, pixels

    return _cached(master, ("arrow", size, direction, fill, edge, ink, horizontal, margin), paint)


def fold_disc(master, size, opened, ground, ink, *, margin=0):
    """The sign of everything that folds: a disc a little lighter than its ground, without a ring (Fabi, 22.12.2026:
    no rings), its chevron down while closed and up while open. ground is the solid colour below it."""
    fill = mix_color(ground, ink, .16)
    return arrow_disc(master, size, -1 if opened else 1, fill, fill, ink, margin=margin)


def fold_chevron(button, opened, accent, *, ground=None, gap=5):
    """Design C for a fold that used to read "▸ Title" (Fabi, 18.12.2026): the title alone, a chevron in a small
    disc before it, pointing down while closed and up while open. button.fold_open keeps the state."""
    ground = solid(ground or str(button.cget("bg"))) or "#202226"
    size = max(10, as_font(button, button.cget("font")).metrics("linespace") - 2)
    image = fold_disc(button, size, opened, ground, accent, margin=gap)
    button.configure(image=image, compound="left")
    button.fold_image, button.fold_open = image, opened
    return button


def spaced(widget, picture, gap):
    """A button's picture with the gap to its words: Tk sets them right beside it."""
    image = tk.PhotoImage(master=widget, width=picture.width() + gap, height=picture.height())
    image.tk.call(image.name, "copy", picture.name)
    return image


def pill_image(master, width, height, fill, edge=None, stroke=1):
    """A capsule of width × height, the round chips of Design C: as a Tk picture it can stand behind a label's
    text (compound="center"), so a chip stays a plain label."""
    width, height = max(2, round(width)), max(2, round(height))

    def paint():
        inside, rim = _rgb(fill), _rgb(edge or fill)
        radius = height / 2
        # A pixel's colour follows from its distance to the capsule's middle line alone: worked out once per
        # distance (night run 22.12.2026: the first Well helper painted 15000 pixels in Python). Both ends, and the
        # upper and the lower half, have the same distances; along the straight part a row has a single one.
        columns = [abs(x + .5 - min(max(x + .5, radius), width - radius)) for x in range(width)]
        beside, painted, rows = set(columns), {}, []
        for y in range((height + 1) // 2):
            row = {}
            for across in beside:
                distance = math.hypot(across, y + .5 - radius)
                if distance not in painted:
                    pixel, outer = bytearray(4), _clamp(radius - distance)
                    if outer:
                        inner = _clamp(radius - stroke - distance) if edge else outer
                        _put(pixel, 0, _blend(inside, rim, inner / outer), outer)
                    painted[distance] = bytes(pixel)
                row[across] = painted[distance]
            rows.append(b"".join([row[across] for across in columns]))
        return width, b"".join(rows + rows[:height // 2][::-1])

    return _cached(master, ("pill", width, height, fill, edge, stroke), paint)


def split_pill(master, width, height, split, left_fill, right_fill, edge=None):
    """A capsule in two parts: left_fill up to pixel `split`, right_fill after it, one edge around both. The patch
    badge's version and status (Fabi's B4, 18.12.2026)."""
    width, height, split = max(2, round(width)), max(2, round(height)), max(1, round(split))
    key = ("split-pill", width, height, split, left_fill, right_fill, edge, _HARD[0])
    root = master._root()
    cache = root.__dict__.setdefault("_atlas_looks", {})
    if key not in cache:
        right = pill_image(master, width, height, right_fill, edge)
        left = pill_image(master, width, height, left_fill, edge)
        picture = tk.PhotoImage(master=root, width=width, height=height)
        picture.tk.call(picture.name, "copy", right.name, "-compositingrule", "set")
        picture.tk.call(picture.name, "copy", left.name, "-from", 0, 0, split, height, "-to", 0, 0,
                        "-compositingrule", "set")
        cache[key] = picture
    return cache[key]


def hold_font(widget, font):
    """Keeps a font loaded that no widget shows, and returns it: Tk drops an unused font after every measurement and
    loads it again for the next one, under X11 half the time of a new page in the Build tab (night run 23.12.2026).
    The texts of a canvas nobody sees use them, one for all fonts of a Tk root."""
    root = widget._root()
    holder = root.__dict__.get("_held_fonts")
    if holder is None or not holder.winfo_exists():
        holder = root._held_fonts = tk.Canvas(root, width=1, height=1)
    holder.create_text(0, 0, font=font)
    return font


def as_font(widget, font):
    """A Tk font object for a font the HUD gives as a font or as a description such as ("Arial", 9, "bold")."""
    if hasattr(font, "measure"):
        return font
    from tkinter import font as tkfont
    return tkfont.Font(root=widget, font=font)


def art_lead(font, padx, pady, *, line=False):
    """Room for a small picture at the start of a pill: (spaces before the text, picture size, its left edge). The
    text stays centred on its capsule, so the spaces hold the picture's place (Fabi, 18.12.2026: the game's icons on
    the chips, such as Abyss). line: a sign drawn in lines does not fill the round end as a picture does; it keeps the
    distance the words have at the other end."""
    height = font.metrics("linespace") + 2 * pady
    size = max(6, round(height * (.66 if line else .78)))
    left = max(1, round((height - size) / 2) + 1, padx if line else 0)
    need = left + size + max(3, size // 5) - padx
    space = max(1, font.measure(" "))
    return " " * max(1, -(-need // space)), size, left


def pill_with_art(master, capsule, art, size, left):
    """The capsule with the small picture at its left end; the capsule alone when the art is missing. art names a
    picture, or as (glyph, colour) one of the HUD's own signs. It is kept with the capsule and goes with it, as in
    disc_with: capsules are made anew under another Tk name by now (_used)."""
    kept = capsule.__dict__.setdefault("_with_art", {})
    key = art, size, left
    if key not in kept:
        icon = hud_icon(master, art[0], size, art[1]) if isinstance(art, tuple) else build_icon(master, art, size)
        if icon is None:
            return capsule
        picture = tk.PhotoImage(master=master._root(), width=capsule.width(), height=capsule.height())
        picture.tk.call(picture.name, "copy", capsule.name)
        picture.tk.call(picture.name, "copy", icon.name, "-to", left, max(0, (capsule.height() - size) // 2))
        kept[key] = picture
    return kept[key]


def fit_pill(widget, font, padx, pady, paint):
    """Keeps a capsule picture as wide as the text in front of it. The HUD resizes its named fonts when the DPI
    or the zoom changes (OverlayLayout._resize_fonts), after the picture was made: the text then outgrew its
    pill (Fabi, 18.12.2026). paint(width, height) makes the pictures; it runs now and again whenever the widget
    changes size and the text measures differently."""
    font = as_font(widget, font)

    def fit(_event=None, new=None):
        nonlocal font
        font = as_font(widget, new) if new else font
        size = font.measure(str(widget.cget("text"))) + 2 * padx, font.metrics("linespace") + 2 * pady
        if getattr(widget, "pill_size", None) != size:
            widget.pill_size = size
            paint(*size)
    fit()
    widget.fit_pill = fit  # for a caller that changes the text
    widget.bind("<Configure>", fit, add="+")
    return widget


def pill_button(button, fill, *, edge=None, hover=None, padx=8, pady=2):
    """Gives a plain Tk button the look of a round pill: a capsule picture behind its text, lit under the
    pointer. The button stays a real button for focus, keyboard and invoke()."""
    from tkinter import font as tkfont
    font = tkfont.nametofont(str(button.cget("font")), root=button)
    ground = button.master.cget("bg")
    button.configure(compound="center", padx=0, pady=0, bd=0, highlightthickness=0,
                     bg=ground, activebackground=ground, relief="flat", overrelief="flat", cursor="hand2")
    button.pill_lit = False

    def paint(width, height):
        button.pill_images = (pill_image(button, width, height, fill, edge),
                              pill_image(button, width, height, hover or fill, edge))
        button.configure(image=button.pill_images[button.pill_lit])

    def light(lit):
        button.pill_lit = lit
        button.configure(image=button.pill_images[lit])

    fit_pill(button, font, padx, pady, paint)
    button.bind("<Enter>", lambda _event: light(True), add="+")
    button.bind("<Leave>", lambda _event: light(False), add="+")
    return button


def art_pill(button, text, font, art, fill, hover, *, padx, pady):
    """Makes a plain Tk button a round pill with a small picture at its start, all of it one picture: the sign of the
    footer's pill stood on a piece of its own, a pixel off the rest (Fabi, 22.12.2026). It may run again whenever the
    page is styled anew."""
    font = as_font(button, font)
    lead, size, left = art_lead(font, padx, pady, line=isinstance(art, tuple))
    caption, ground = lead + text, button.master.cget("bg")
    width, height = font.measure(caption) + 2 * padx, font.metrics("linespace") + 2 * pady
    button.pill_images = tuple(pill_with_art(button, pill_image(button, width, height, color), art, size, left)
                               for color in (fill, hover))
    button.configure(text=caption, font=font, image=button.pill_images[bool(getattr(button, "pill_lit", False))],
                     compound="center", padx=0, pady=0, bd=0, highlightthickness=0, bg=ground, activebackground=ground,
                     relief="flat", overrelief="flat", anchor="center", cursor="hand2")
    if not getattr(button, "art_pill_bound", False):
        def light(lit):
            button.pill_lit = lit
            button.configure(image=button.pill_images[lit])

        button.bind("<Enter>", lambda _event: light(True), add="+")
        button.bind("<Leave>", lambda _event: light(False), add="+")
        button.art_pill_bound = True
    return button


def disc_with(master, size, inner, *, ground=DISC, edge=None, width=1):
    """A picture already made (any Tk photo) centred in a dark disc with an optional ring. The disc is kept with the
    picture and goes with it: under the picture's Tk name a disc stayed for good each time build_icon had to make its
    picture anew, 56 more on every round through the pages (night run 23.12.2026)."""
    size = max(8, round(size))
    key = size, ground, edge, width, _HARD[0]
    kept = inner.__dict__.setdefault("_discs", {})
    if key in kept:
        return kept[key]
    base = disc(master, size, ground, edge, width)
    picture = tk.PhotoImage(master=master._root(), width=size, height=size)
    picture.tk.call(picture.name, "copy", base.name)
    x, y = (size - inner.width()) // 2, (size - inner.height()) // 2
    picture.tk.call(picture.name, "copy", str(inner), "-to", x, y, "-compositingrule", "overlay")
    kept[key] = picture
    return picture


def _segment_distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    share = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - share * dx, y - ay - share * dy)


def check_box(canvas, x, y, side, done, box, ground, mark, tags=()):
    """A sharp check box drawn on a canvas from rectangles and a line, without a picture: antialiased round checks
    looked blurry in the HUD (Fabi, 18.12.2026). Its corners are cut by a pixel. Open, a frame in box round the
    ground; done, a full box with a check mark."""
    x, y, side = round(x), round(y), max(8, round(side))
    stroke = max(2, round(side / 8))

    def block(inset, color):
        left, top, right, bottom = x + inset, y + inset, x + side - inset, y + side - inset
        canvas.create_rectangle(left + 1, top, right - 1, bottom, fill=color, width=0, tags=tags)
        canvas.create_rectangle(left, top + 1, right, bottom - 1, fill=color, width=0, tags=tags)

    block(0, box)
    if not done:
        block(stroke, ground)
        return
    points = (x + side * .24, y + side * .52, x + side * .42, y + side * .70, x + side * .77, y + side * .31)
    canvas.create_line(*points, fill=mark, width=stroke, capstyle="round", joinstyle="round", tags=tags)


def check_box_image(master, side, box, ground):
    """The open check box of check_box as a picture for a button: a frame in box round the ground, its corners cut
    by a pixel, every pixel either drawn or clear, so it stays sharp."""
    side = max(8, round(side))
    stroke = max(2, round(side / 8))
    frame, inner = _rgb(box), _rgb(ground)

    def paint():
        pixels = bytearray(side * side * 4)
        last = side - 1
        for y in range(side):
            for x in range(side):
                if (x in (0, last)) and (y in (0, last)):
                    continue
                edge = min(x, y, last - x, last - y) < stroke
                inside_corner = (x in (stroke, last - stroke)) and (y in (stroke, last - stroke))
                color = frame if edge or inside_corner else inner
                pixels[(y * side + x) * 4:(y * side + x) * 4 + 4] = bytes((*color, 255))
        return side, pixels

    return _cached(master, ("check-box", side, box, ground), paint)


def round_check(master, size, done, color, ink="#14161a"):
    """The round checkbox of Design C: an open ring, or a filled disc with a check mark."""
    size = max(8, round(size))

    def paint():
        pixels = bytearray(size * size * 4)
        centre, radius = size / 2, size / 2
        stroke = max(1.4, size / 9)
        tone, mark = _rgb(color), _rgb(ink)
        points = [(size * .29, size * .52), (size * .44, size * .67), (size * .72, size * .37)]
        for y in range(size):
            for x in range(size):
                px, py = x + .5, y + .5
                distance = math.hypot(px - centre, py - centre)
                outer = _clamp(radius - distance)
                if not outer:
                    continue
                if not done:
                    alpha = _clamp(stroke - (radius - distance) + .5) * outer
                    if alpha:
                        _put(pixels, (y * size + x) * 4, tone, alpha)
                    continue
                line = min(_segment_distance(px, py, points[0], points[1]),
                           _segment_distance(px, py, points[1], points[2]))
                cover = _clamp(stroke * .75 - line + .5)
                _put(pixels, (y * size + x) * 4, _blend(mark, tone, cover), outer)
        return size, pixels
    return _cached(master, ("round-check", size, done, color, ink), paint)


def progress_ring(master, size, done, total, color, track="#2b2e33"):
    """A ring that fills clockwise with the share done of total."""
    share = 0 if not total else max(0.0, min(1.0, done / total))
    stroke = max(2, round(size / 8))
    parts = ((0, share, color),) if share else ()
    return ring(master, max(8, round(size)), stroke, parts, track=track)


class RoundPill(tk.Label):
    """A pill of Design C to toggle or press: a label with its capsule as picture, blue when chosen, dim when it
    cannot be used, else grey. A label and not a button: Tk stipples the picture of a disabled button."""

    def __init__(self, view, parent, text, action, *, primary=False, points=9, art=None, toggle=False):
        # toggle: a choice that is on or off. It looks like any other button until it is chosen.
        self.view, self.action, self.primary, self.toggle = view, action, primary, toggle
        self.ground = parent.cget("bg")
        self.font = view.ui_font(points, "bold")
        px = view.layout.px
        self.selected, self.enabled, self.hovered = False, True, False
        # art: a small picture at the pill's start, such as the Abyss on an Atlas state.
        self.art, self.art_spot = art or None, None
        if self.art:
            lead, size, left = art_lead(as_font(parent, self.font), px(10), px(3), line=isinstance(self.art, tuple))
            text, self.art_spot = lead + text, (size, left)
        super().__init__(parent, text=text, compound="center", padx=0, pady=0, font=self.font, bd=0,
                         bg=self.ground, highlightthickness=0, cursor="hand2")
        self.bind("<Enter>", lambda _event: self._hover(True), add="+")
        self.bind("<Leave>", lambda _event: self._hover(False), add="+")
        self.bind("<ButtonRelease-1>", lambda _event: self.invoke(), add="+")
        fit_pill(self, self.font, px(10), px(3), self._resize)

    def _resize(self, width, height):
        self.size = max(width, height), height  # a single letter's pill is a disc, its ends whole
        self.paint()

    def _hover(self, inside):
        self.hovered = inside
        self.paint()

    def invoke(self):
        if self.enabled and self.action:
            self.action()

    def set(self, *, selected=None, enabled=None):
        if selected is not None:
            self.selected = selected
        if enabled is not None:
            self.enabled = enabled
        self.paint()

    def paint(self):
        theme, ground = self.view.theme, self.ground
        text = theme.text
        if not self.enabled:
            fill, ink = mix_color(ground, text, .04), mix_color(text, ground, .55)
            edge = fill
        elif self.selected:
            # Button design 1 (Fabi, 18.12.2026): what is chosen is the theme's active blue, solid, without a frame.
            active = getattr(theme, "active", "") or mix_color(ground, theme.accent, .3)
            fill = mix_color(active, text, .06) if self.hovered else active
            edge, ink = fill, text
        elif self.primary:
            # The main button solid in the theme's sand with dark type.
            primary = getattr(theme, "primary_color", "") or theme.accent
            fill = mix_color(primary, "#ffffff", .1) if self.hovered else primary
            edge, ink = fill, mix_color(primary, "#000000", .8)
        else:
            # A button or a choice not taken: grey, without a frame (Fabi, 22.12.2026: blue is what is chosen).
            fill = mix_color(ground, text, .14 if self.hovered else .08)
            edge, ink = fill, text
        image = pill_image(self, *self.size, fill, edge)
        if self.art:
            # A drawn sign is as pale as the words of a pill that cannot be used.
            art = (self.art[0], ink) if isinstance(self.art, tuple) and not self.enabled else self.art
            image = pill_with_art(self, image, art, *self.art_spot)
        self.configure(image=image, fg=ink, cursor="hand2" if self.enabled else "")
        self.picture = image
