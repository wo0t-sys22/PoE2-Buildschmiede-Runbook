"""The large pictures of the Blueprint planner: a build's ascendancy or class across a card, on a tile or as a disc.

app/poe2_blueprint_art.zip holds one PNG of 640 px per ascendancy and class (tools/import_blueprint_art.py). Names are
the plan's own, such as BlueprintData.art: "Disciple of Varashta", "Sorceress".

    picture(master, name, 640, 470, corners=(18, 18, 0, 0), fade=("#1a1d22", .45))   runs into the card below
    picture(master, name, 190, 330, corners=(18, 0, 0, 18), zoom=1.3, focus=(.5, .5))
    disc(master, name, 44)

Each returns a PhotoImage, None for a name without a picture. They stay cached at the root, the last LIMIT of them.
"""

from array import array
from collections import OrderedDict
import math
from pathlib import Path
import tkinter as tk
from zipfile import BadZipFile, ZipFile

from poe2_build_art import _png_rows
from poe2_round_art import _clamp, _crop, _photo_rgb, _rgb, _scale

PACK = Path(__file__).with_name("poe2_blueprint_art.zip")
LIMIT = 48
SOURCES = 6  # decoded pictures kept, 1.6 MB each
ZOOM = 1.25
FOCUS = (.5, .5)  # the point of the picture that stays in the middle
RIM = .49  # the pictures are round on black: this share of their size is the radius a cut may use


def art_file(name):
    """"Smith of Kitava" -> "smith-of-kitava.png"."""
    return "-".join("".join(c if c.isalnum() else " " for c in (name or "").casefold()).split()) + ".png"


def _cache(master, kind):
    return master._root().__dict__.setdefault(f"_blueprint_{kind}", OrderedDict())


def _keep(cache, key, value, limit):
    cache[key] = value
    while len(cache) > limit:
        cache.popitem(last=False)
    return value


def _source(master, name):
    """(width, height, RGBA) of a picture, None without it."""
    cache, file = _cache(master, "sources"), art_file(name)
    if file in cache:
        cache.move_to_end(file)
        return cache[file]
    try:
        with ZipFile(PACK) as pack:
            photo = tk.PhotoImage(master=master._root(), format="png", data=pack.read(file))
    except (KeyError, OSError, BadZipFile, tk.TclError):
        return None
    width, height = photo.width(), photo.height()
    rgb = _photo_rgb(photo, width, height)
    pixels = bytearray(b"\xff") * (width * height * 4)
    for channel in range(3):
        pixels[channel::4] = rgb[channel::3]
    return _keep(cache, file, (width, height, pixels), SOURCES)


def _mean(one, other):
    """The mean of two pictures' bytes, all of them in one step as big integers."""
    size, mask = len(one), b"\xfe" * len(one)
    one, other = int.from_bytes(one, "little"), int.from_bytes(other, "little")
    return ((one & other) + (((one ^ other) & int.from_bytes(mask, "little")) >> 1)).to_bytes(size, "little")


def _halve(pixels, width, height):
    """Half the size of an even one, each pixel the mean of four: scaled down at once, a disc of 44 px would pick
    single pixels of the 640 and look like noise."""
    words = array("I", pixels)
    pixels, stride = _mean(words[::2].tobytes(), words[1::2].tobytes()), width * 2
    upper, lower = (b"".join(pixels[row * stride:(row + 1) * stride] for row in range(first, height, 2))
                    for first in (0, 1))
    return _mean(upper, lower)


def _fade(pixels, width, height, ground, share):
    """The lowest share of the picture runs into the ground, row by row."""
    ground, rows = _rgb(ground), max(1, min(height, round(height * share)))
    for y in range(height - rows, height):
        part = (y - (height - rows) + 1) / rows
        part = part * part * (3 - 2 * part)
        start, stop = y * width * 4, (y + 1) * width * 4
        for channel in range(3):
            table = bytes(round(value + (ground[channel] - value) * part) for value in range(256))
            pixels[start + channel:stop:4] = pixels[start + channel:stop:4].translate(table)


def _round(pixels, width, height, corners):
    """Cuts the corners (nw, ne, se, sw), each by its own radius."""
    for index, radius in enumerate(corners):
        radius = min(round(radius), width, height)
        right, low = index in (1, 2), index in (2, 3)
        for y in range(radius):
            for x in range(radius):
                cover = _clamp(radius - math.hypot(x + .5 - radius, y + .5 - radius) + .5)
                if cover < 1:
                    column, row = width - 1 - x if right else x, height - 1 - y if low else y
                    pixels[(row * width + column) * 4 + 3] = round(255 * cover)


def picture(master, name, width, height, *, zoom=ZOOM, focus=FOCUS, corners=(0, 0, 0, 0), fade=None):
    """The picture of a class or ascendancy, cut to width × height around `focus`; zoom 1 shows as much as fits.
    Every cut stays within the round picture: it zooms in and moves back to the middle as far as that takes.
    fade, (colour, share of the height), lets its lower part run into the card it lies on."""
    width, height = max(1, round(width)), max(1, round(height))
    cache = _cache(master, "pictures")
    key = art_file(name), width, height, zoom, focus, corners, fade
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    source = _source(master, name)
    if source is None:
        return None
    full_width, full_height, pixels = source
    full, whole = min(full_width, full_height), min(corners) >= min(width, height) / 2
    half = (max(width, height) if whole else math.hypot(width, height)) / 2
    scale = max(width / full_width * max(1, zoom), height / full_height * max(1, zoom), half / (full * RIM))
    part_width, part_height = min(full_width, round(width / scale)), min(full_height, round(height / scale))
    aside, below = full_width * (focus[0] - .5), full_height * (focus[1] - .5)
    keep = min(1, max(0, full * RIM - half / scale) / (math.hypot(aside, below) or 1))
    left = min(max(0, round(full_width / 2 + aside * keep - part_width / 2)), full_width - part_width)
    top = min(max(0, round(full_height / 2 + below * keep - part_height / 2)), full_height - part_height)
    halves = 0
    while min(part_width / width, part_height / height) >= 2 ** (halves + 1):
        halves += 1
    part_width, part_height = (size >> halves << halves for size in (part_width, part_height))
    pixels = _crop(pixels, full_width, left, top, part_width, part_height)
    for _ in range(halves):
        pixels = _halve(pixels, part_width, part_height)
        part_width, part_height = part_width // 2, part_height // 2
    pixels = _scale(pixels, part_width, part_height, width, height)
    if fade:
        _fade(pixels, width, height, *fade)
    _round(pixels, width, height, corners)
    stride = width * 4
    rows = [pixels[row * stride:(row + 1) * stride] for row in range(height)]
    return _keep(cache, key, tk.PhotoImage(master=master._root(), format="png", data=_png_rows(rows, width, 6)), LIMIT)


def disc(master, name, size, *, zoom=ZOOM, focus=FOCUS):
    """The picture as a round one, such as the build's in the window's head."""
    size = round(size)
    return picture(master, name, size, size, zoom=zoom, focus=focus, corners=(size / 2,) * 4)
