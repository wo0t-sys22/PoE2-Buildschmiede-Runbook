"""Which item lies in a stash slot that takes any (the Currency and Essence tab's free slots).

Such a slot has no item of its own in the client's table, so the item in it is told by its picture. The game draws an
item's art over the whole slot, on the blue ground: shrunk to SIDE x SIDE cells the slot in the game's picture and the
item's art look the same. ITEM_FILE holds every item of the market's catalogue shrunk this way (tools/build_stash_items.py).
A slot is named only where one art fits well (FIT) and clearly better than every other (APART): of two that look alike
none is taken, and an item the file lacks stays without a name.

Levels and tiers of one item share its art (Thaumaturgic Flux I to XX, the Greater and Perfect orbs): the Roman numeral
in the slot's lower right corner tells them apart, read as the stack sizes are. No numpy, no Pillow.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
import gzip
from heapq import nsmallest
from itertools import accumulate
import json
from math import ceil, floor, sqrt
from operator import mul, sub
from pathlib import Path

ITEM_FILE = Path(__file__).with_name("poe2_stash_items.json.gz")
SIDE = 16
SLOT = 78  # units of a slot's side
# The ground of a slot with an item in it (blue, green, red; Fabi's Currency tab, 25.12.2026).
GROUND = (29, 2, 2)
# What is not compared (units from the slot's corner): the stack size's place, for a number of three digits and of four,
# and the numeral's, where the item has one.
NUMBER = (52, 27)
LONG_NUMBER = (65, 27)
NUMERAL = (30, 45, 72)
# How far picture and art may differ: the root of the mean square difference as a share of the picture's own brightness,
# once the art is as bright as the picture (GAIN: that much darker or brighter at most). Over 175 items in Fabi's tabs
# (4K) the right art came first each time, at .17 at most, the next one 1.35 times as far or more; made smaller to 1440 and
# 1080 lines at .21.
FIT = .21
APART = 1.25
AHEAD = .01  # and at least this much, for a picture that fits to the pixel
GAIN = .6, 1.6
# Every COARSE-th cell first; NEAREST arts are then compared whole.
COARSE = 5
NEAREST = 16
# The tab is found to a pixel or two only: where no art is told at once, the slot is looked at this many units further to
# each side, unless every art is SO_FAR off.
STEPS = (1.2, .6)
SO_FAR = .6
# Beside a numeral the art must show as far as a longer one would reach (XIX with something over its X reads as IX): so
# far apart its cells may be there, in grey levels (Fabi's tabs: 16 at most, 35 and more with a letter covered).
BESIDE = 26
# Right of the last digit of a stack size the item shows again: its art, or the blue ground. Something small over the rest
# of a number (the Runbook's round button, 26.12.2026: 41 read as 4) leaves another picture there. On Fabi's 134 stacks the
# cells there are 14 grey levels at most from the art, under a dark or a grey patch 16 and more where art lies; on bare
# ground (GROUND_SHOWN of its blue there at least) a dark patch takes the blue away, at least GROUND_KEPT of which shows
# otherwise.
AFTER = 15.5
GROUND_SHOWN = .8
GROUND_KEPT = .25
GROUND_PURE = .5  # its green and red at most, as a share of its blue: a dark blue window is greyer
TONES = (1, .8, 1.25)
# The digits' height in the slot, and how far right of the number is looked: a digit's width (units).
AFTER_ROWS = (4, 25)
AFTER_WIDTH = 13
FOUND_TO_THE_PIXEL = 1.2  # from so many pixels a unit on (poe2_stash_value.to_the_pixel), give or take one
# Items that lie there without a stack size: one piece each. Every other item shows its number, also a single one.
SINGLE = "Uncut "


@dataclass(frozen=True)
class Kind:
    """An art of the file and its items {numeral: (English name, German name)}, "" for one without a numeral."""
    items: dict
    art: bytes


def roman(number):
    """1 to 39 as a Roman numeral, as the game writes an item's level."""
    tens, ones = divmod(number, 10)
    return "X" * tens + ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")[ones]


@lru_cache(maxsize=1)
def _kinds_by_name():
    return {name: kind for kind in kinds() for name, _ in kind.items.values()}


def kind_named(name):
    """The Kind of an item by its English name, None for one the file lacks."""
    return _kinds_by_name().get(name)


@lru_cache(maxsize=1)
def kinds():
    data = json.loads(gzip.decompress(ITEM_FILE.read_bytes()))
    return tuple(Kind({numeral: tuple(names) for numeral, names in item["items"].items()},
                      base64.b64decode(item["art"])) for item in data["items"])


def shrunk(pixels, width, height, box, side=SIDE):
    """The box (left, top, width, height; any fraction of a pixel) of a BGRA picture as side x side cells, each the mean
    of its part: row by row, in a row first every blue, then green, then red."""
    left, top, wide, high = box
    x0, x1 = max(0, floor(left)), min(width, ceil(left + wide))
    if x1 <= x0:
        return None
    columns = [min(max(left + wide * index / side - x0, 0), x1 - x0) for index in range(side + 1)]
    columns = [(int(at), at - int(at)) for at in columns]
    edges = [top + high * index / side for index in range(side + 1)]
    sums = [[0.0] * (3 * side) for _ in range(side)]
    row = 0
    for y in range(max(0, floor(top)), min(height, ceil(top + high))):
        line, values = pixels[(y * width + x0) * 4:(y * width + x1) * 4], []
        for channel in range(3):
            ink = list(accumulate(line[channel::4], initial=0))
            ink.append(ink[-1])
            at = [ink[whole] + (ink[whole + 1] - ink[whole]) * part for whole, part in columns]
            values += map(sub, at[1:], at)
        while row < side - 1 and edges[row + 1] <= y:
            row += 1
        for index in range(row, side):  # a pixel's row may lie in two rows of cells
            share = min(edges[index + 1], y + 1) - max(edges[index], y)
            if share <= 0:
                break
            sums[index] = [value + more * share for value, more in zip(sums[index], values)]
    cells = side * side / (wide * high)
    return bytes(min(255, round(value * cells)) for line in sums for value in line)


@lru_cache(maxsize=8)
def _mask(long_number, numeral):
    """1 for each value of `shrunk` that counts, 0 under the stack size and the numeral."""
    wide, high = LONG_NUMBER if long_number else NUMBER
    left, top, bottom = NUMERAL
    mask = []
    for row in range(SIDE):
        y = (row + .5) / SIDE * SLOT
        mask += [int(not (x < wide and y < high or numeral and x > left and top < y < bottom))
                 for x in ((column + .5) / SIDE * SLOT for column in range(SIDE))] * 3
    return tuple(mask)


@lru_cache(maxsize=8)
def _weights(long_number, step):
    """For each Kind the sum of its art's squares where it counts, every `step`-th value."""
    found = []
    for kind in kinds():
        mask, art = _mask(long_number, len(kind.items) > 1)[::step], kind.art[::step]
        found.append(sum(map(mul, map(mul, art, art), mask)))
    return found


def _distances(cells, long_number, step, chosen):
    """[(distance, index of the Kind)] of the chosen Kinds."""
    masked = {}
    for numeral in (False, True):
        part = list(map(mul, cells[::step], _mask(long_number, numeral)[::step]))
        masked[numeral] = part, sum(map(mul, part, part))
    weights, every, found = _weights(long_number, step), kinds(), []
    for index in chosen:
        kind = every[index]
        part, own = masked[len(kind.items) > 1]
        both, art = sum(map(mul, part, kind.art[::step])), weights[index]
        if not own or not art:
            continue
        gain = min(GAIN[1], max(GAIN[0], both / art))
        found.append((sqrt(max(0, own - 2 * gain * both + gain * gain * art) / own), index))
    return found


def named_kind(picture, box, digits="", drift=(0.0, 0.0)):
    """(Kind or None, drift) of the item in the slot whose box is given in pixels, with `digits` as its stack size. drift:
    how far in units the art was found beside its place, for the tab's next slot."""
    scale, long_number = box[2] / SLOT, len(digits) > 3

    def look(at):
        moved = (box[0] + at[0] * scale, box[1] + at[1] * scale, *box[2:])
        return shrunk(picture.pixels, picture.width, picture.height, moved)

    cells = look(drift)
    if cells is None:
        return None, drift
    near = [index for _, index in nsmallest(
        NEAREST, _distances(cells, long_number, COARSE, range(len(kinds()))))]
    ranked = sorted(_distances(cells, long_number, 1, near))
    if not ranked:
        return None, drift

    def told():
        return ranked[0][0] <= FIT and (len(ranked) < 2 or ranked[1][0] >= max(APART * ranked[0][0],
                                                                               ranked[0][0] + AHEAD))

    if not told() and ranked[0][0] < SO_FAR:
        for step in STEPS:
            for at in [(drift[0] + dx, drift[1] + dy) for dx, dy in ((-step, 0), (step, 0), (0, -step), (0, step),
                                                                     (-step, -step), (step, step), (-step, step), (step, -step))]:
                other = sorted(_distances(look(at) or cells, long_number, 1, near))
                if other[0][0] < ranked[0][0]:
                    ranked, drift = other, at
    return (kinds()[ranked[0][1]] if told() else None), drift


@lru_cache(maxsize=4)
def _toned(tone):
    """A byte table: the brightness `value` as a picture with another gamma shows it."""
    return bytes(round(255 * (value / 255) ** tone) for value in range(256))


def number_ends(picture, box, kind, end):
    """Whether the Kind's art and ground show right of a stack size that ends at `end` units: nothing lies there that may
    hide further digits. Where the art does not show, looked at a little to each side too (STEPS), on a smaller screen
    further, as the tab is found to a pixel or two only, and in the game's other brightness settings (TONES)."""
    scale, (left, top, width, height) = picture.scale, box
    # The art is square: in a wide slot (Head of the King) it reaches above and below it.
    side = max(width, height)
    left, above = left - (side - width) / 2, (side - height) / 2
    cell = side / SIDE / scale
    rows = [row for row in range(SIDE) if row * cell - above / scale >= AFTER_ROWS[0]
            and (row + 1) * cell - above / scale <= AFTER_ROWS[1]]
    end += (side - width) / 2 / scale
    columns = [column for column in range(SIDE) if column * cell >= end - .3 and (
        (column + 1) * cell <= end + AFTER_WIDTH + .3 or (column - 1) * cell < end - .3)]
    places = [(row, column) for row in rows for column in columns]
    moves = [(0, 0), *((dx * step, dy * step) for step in (STEPS[1:] if scale >= FOUND_TO_THE_PIXEL else STEPS[::-1])
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)]
    for dx, dy in moves:
        cells = shrunk(picture.pixels, picture.width, picture.height,
                       (left + dx * scale, top - above + dy * scale, side, side))
        if cells is not None and any(_shows(cells, kind.art.translate(_toned(tone)),
                                            bytes(GROUND).translate(_toned(tone)), places) for tone in TONES):
            return True
    return False


def _shows(cells, art, ground, places):
    """Whether the art, or the bare ground beside it, shows at the places (row, column) of a slot's cells."""
    mask = _mask(True, True)
    both, own = sum(map(mul, map(mul, cells, art), mask)), sum(map(mul, map(mul, art, art), mask))
    gain = min(GAIN[1], max(GAIN[0], both / own)) if own else 1
    cast = gain * (ground[0] - ground[2])
    apart, bare = [], [0, 0, 0]
    for row, column in places:
        seen, there = ([values[(3 * row + channel) * SIDE + column] for channel in range(3)] for values in (cells, art))
        blue = seen[0] - seen[2] >= .5 * cast and max(seen[1:]) <= GROUND_PURE * seen[0]
        looks = [there, ground] if blue else [there]
        apart += min(([(one - min(255, gain * other)) / gain for one, other in zip(seen, look)] for look in looks),
                     key=lambda differences: sum(value * value for value in differences))
        if there[0] - there[2] >= GROUND_SHOWN * (ground[0] - ground[2]):
            if seen[0] - seen[2] < GROUND_KEPT * cast:
                return False
            if max(there[1:]) <= GROUND_PURE * there[0]:
                bare = [one + other for one, other in zip(bare, seen)]
    if max(bare[1:]) > GROUND_PURE * bare[0]:
        return False
    return not apart or sqrt(sum(value * value for value in apart) / len(apart)) <= AFTER


def art_beside(picture, box, kind, drift, left, right):
    """Whether the Kind's art shows in the slot between `left` and `right` units, at the height of its numeral."""
    scale = box[2] / SLOT
    cells = shrunk(picture.pixels, picture.width, picture.height,
                   (box[0] + drift[0] * scale, box[1] + drift[1] * scale, *box[2:]))
    mask = _mask(True, True)
    both, art = sum(map(mul, map(mul, cells, kind.art), mask)), sum(map(mul, map(mul, kind.art, kind.art), mask))
    if not art:
        return False
    gain, cell = min(GAIN[1], max(GAIN[0], both / art)), SLOT / SIDE
    apart = [cells[at] / gain - kind.art[at] for row in range(SIDE) if NUMERAL[1] + 5 < (row + .5) * cell < NUMERAL[2] - 4
             for column in range(SIDE) if column * cell >= left and (column + 1) * cell <= right
             for at in (row * 3 * SIDE + channel * SIDE + column for channel in range(3))]
    return not apart or sqrt(sum(value * value for value in apart) / len(apart)) <= BESIDE
