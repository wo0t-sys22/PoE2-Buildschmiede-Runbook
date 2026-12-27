"""What an open special stash tab is worth, read from the game's picture (prototype, Fabi 19.12.2026).

Fabi: "mit Alt+R auch ein komplettes Stash-Tab scannen … rechnet aus, wie viel der Stash insgesamt wert ist", with a
compact list of what the worth is made of.

The Currency, Ritual, Abyss, Essence, Delirium, Expedition, Fragment and Breach tabs and each page of the Augment tab
(Runes, Kalguuran Runes, Soul Cores, Idols, Ancient Augments) keep each item in a slot of its own
(poe2_stash_layouts.json, from the client's tables; tools/import_stash_layouts.py). The Fragment tab's pages of tablets
and trials and the Breach tab's page of wombgifts are not in these tables: they are not read. The Runeshape book's key
reads the game's picture once, in three steps, without numpy or Pillow:

1. Where the tab is (find_tab): every slot sits in a square frame. The game's interface scales with the screen height
   (1600 units high), so the frames' size is known; the tab whose frame edges line up with the picture's edges clearly
   better than any other tab's, at any place, is the one open, and the best place gives its corner.
2. What each slot holds (read_stacks): the stack size stands in white digits with a black outline in the slot's top left
   corner, also for a single item. The game draws them in its font Fontin Regular (`font` in the layouts), always at the
   same place of the slot: the reader draws each digit the same way and compares it with the picture there, pixel by
   pixel, one digit after the other. An item's slot whose number fits no digits stays "unsure". What lies in a slot
   that takes any item is told by its picture (poe2_stash_items).
3. What it is worth (stash_worth): each stack at the market price the price check has cached (poe2_market), summed in
   Divine Orbs, the largest stacks named. The sum is the tab's worth only when it is `complete`: every item read, named
   and priced (Fabi, 25.12.2026: it stood in green although items were missing). Otherwise the tab is worth at least that.

Nothing is sent to the game; where the picture cannot be read, the key does what it did before.
"""

from __future__ import annotations

from array import array
from base64 import b64decode
from dataclasses import dataclass, field, replace
from functools import lru_cache
from heapq import nlargest
from itertools import accumulate, repeat
import json
from math import ceil, floor, sqrt
from operator import add, itemgetter, mul, sub
from pathlib import Path
import sys

from poe2_market import market_item_key, market_quote
from poe2_stash_items import SINGLE, art_beside, kind_named, named_kind, number_ends, roman, shrunk

LAYOUT_FILE = Path(__file__).with_name("poe2_stash_layouts.json")
UNITS_HIGH = 1600
# The frames are found in a picture about this high (4K halved): a slot is 53 pixels wide there, its frame line one.
REG_HEIGHT = 1080
# Below this height the frame lines are thinner than a pixel: such a picture (a small window) is not searched.
MIN_HEIGHT = 700
# Where the tab's corner may stand, in interface units from the game's top left corner. The stash is the game's left
# panel; its tab begins near the left edge, below the title and the tab buttons.
LEFT_RANGE = (0, 240)
TOP_RANGE = (40, 640)
# On a full screen the tab stands there (units). Where the coloured line around the open tab shows (stash_open), its
# left edge is there, LEFT_REACH units off at most: tabs with a regular grid of slots fit a slot further on too.
TAB_CORNER = (26, 188)
LEFT_REACH = 4
# A slot's frame (StashItemBg, 88 units square) is drawn around the slot (78 units): its bright line lies about 2.9
# units outside the slot's edge, dark on both sides (measured on Fabi's Currency tab in 4K, 21.12.2026). Negative: outside
# the slot. The fine search also tries the line a little further out or in, as the game may draw it a pixel apart.
FRAME_LINE = -2.9
LINE_INSETS = (-4.3, -3.6, -2.9, -2.2, -1.5)
# On a 4K screen the place found is moved to the pixel by the lines of PIXEL_SLOTS slots, PIXEL_REACH units at most
# (to_the_pixel).
PIXEL_SLOTS = 16
PIXEL_REACH = 3
# The part of each frame side that counts: its middle (ornaments sit in the corners, an icon may cover the rest).
SIDE_SPAN = (.22, .78)
# The coarse search scores this many slots spread over the tab, on line maps of half the size.
COARSE_SLOTS = 12
# So many of its best places are looked at closely: a tooltip's edges or lines thinner than a pixel may shine brighter
# there than the right place.
CANDIDATES = 12
# A tab is looked at closely only where its lines shine COARSE_LEAST grey levels at least there (mean along them), and
# COARSE_NEAR as bright as the brightest tab's: the open tab reached 29, and .87 of the brightest, in all pictures put
# together from the game's art, with tooltips too (23.12.2026).
COARSE_LEAST = 12
COARSE_NEAR = .7
# The open tab fits TAB_MARGIN times as well as any other tab at its best place (its lines' brightness times the share of
# its frames seen: 1.5 times at least in the same pictures, most 3 times and more). A page the reader does not know fits
# several of them alike: then none is taken.
TAB_MARGIN = 1.4
# It adds whole rows of the line maps at once, packed into one integer with a FIELD-bit field per column; LINE_OFFSET
# keeps every line strength of a field positive, HALF_FIELD every sum.
FIELD = 32
LINE_OFFSET = 1 << 13
HALF_FIELD = 1 << 31
# A frame side is seen where its line is at least this much brighter than its sides (grey levels, mean along it);
# a tab is open when most of its frames are seen at the best place.
FRAME_SEEN = 10
# A slot is read only where its whole frame shows (a tooltip lies over none of it): its four sides in pieces of about
# FRAME_PIECE units, without FRAME_CORNER units at each end (the corners are drawn differently), each piece's line, up to
# FRAME_REACH units off, at least PIECE_SHARE as bright as on such slots of the tab. In Fabi's 4K picture every piece
# reaches three quarters of that; a tooltip, though slightly see-through, leaves much less.
FRAME_PIECE = 12
FRAME_CORNER = 14
FRAME_REACH = 2
PIECE_SHARE = .4
# A slot counts as covered from MISSING pieces of its frame on.
MISSING = 2
MIN_SEEN = .55
# With a tooltip over part of the tab, fewer frames show: LOW_SEEN of them at least, the ninths of the tab where fewer
# than COVERED_CELL show lie in a block of 2 x 2 (a tooltip's size), and in the others MIN_SEEN show.
LOW_SEEN = .35
COVERED_CELL = .3
# ... in a tab with TOOLTIP_SLOTS slots at least that show while empty.
TOOLTIP_SLOTS = 30
# Where more than COVERED_MOST of a tab's slots count as covered, no number is taken: such a tab may be a page whose slots
# lie differently (a patch), and a tooltip that large is better moved away.
COVERED_MOST = .5
# The open stash, whichever tab it shows: the tab lies in a line of its colour, at these places left and right (units,
# with the darker pixels beside it), the same colour all the way down (Fabi's 4K picture, 21.12.2026). BORDER_ROWS: where
# it is looked at; BORDER_SHARE of them must show it (a tooltip may hide the rest).
BORDER_LEFT = (19, 27)
BORDER_RIGHT = (959, 968)
BORDER_ROWS = (260, 1100, 10)
BORDER_SHARE = .6
BORDER_COLOUR = 40
BORDER_ALIKE = 12
BORDER_SIDES = 60  # left against right: the line may fall on the pixels differently
# A tab found is taken only where that line runs around it: a stash that slides in or a corner found a row or a column of
# slots off would give its numbers to the wrong items (23.12.2026). LINE_AROUND: where its brightest pixel lies left,
# right, above and below, in units from the tab's corner (Fabi's Currency and Runes in 4K), LINE_REACH units off at most (at
# 1080 lines a tab may be found two pixels off, its slots are 90 units apart); looked at in LINE_STEP units along
# LINE_SPAN. A side shows it where LINE_SHARE of these places have it, LINE_COLOUR grey levels clear of both sides, and
# counts with its brightest pixel: the line's core. Its soft edge is as even, and with the Runbook's button over one end
# the core of one side stood against the edge of another: Fabi's Currency tab was found and dropped five times in a row
# (25.12.2026). One of left and right and one of above and below must show it in the same colour (a tooltip may hide the
# others).
LINE_AROUND = (-3.7, 936.3, -4.4, 936.2)
LINE_REACH = 5
LINE_SPAN = (30, 910)
LINE_STEP = 11
LINE_SHARE = .4
LINE_COLOUR = 28
# A tab whose slots lie on a panel of its own may show them some units lower than the client's table says (Breach: 10,
# import_stash_layouts.PANEL_TOP). Most of its frames seen (PANEL_SEEN) and the line PANEL_DROPS units further up still
# make it that tab: the rows of slots lie ten times as far apart, so none is taken for another.
PANEL_SEEN = .7
PANEL_DROPS = (6, 10, 14, 18)
# The stack size: the game writes it in TEXT_SIZE units per em, in whole pixels (4K: 32 pixels), its pen and baseline
# PEN units right of and below the slot's corner. Up to PEN_REACH units off, as the tab's corner is found to a pixel or
# two only (measured on Fabi's Currency tab in 4K, 21.12.2026: every number at the same place to the pixel).
TEXT_SIZE = 24
PEN = (8, 21.8)
PEN_REACH = 2.2
# The part of a slot its number may take (units below its top edge).
NUMBER_HEIGHT = 32
# The part of a slot the digits of a number may take (left, top, right, bottom in units from its corner, four digits): with a
# window of the Runbook over it the number is not trusted, whatever was read (26.12.2026: its round button over the last
# digit made 41 a 4, 13 a 1, and the total stayed green).
NUMBER_PLACE = (5, 3, 66, 30)
# A digit is white, blended at its edges at this gamma, with a black outline one pixel wide. The game leaves cells covered
# less than FAINT out; those between FAINT and DRAWN may be either and are not compared.
GAMMA = 2.2
FAINT, DRAWN = .04, .2
# A digit is read where picture and drawing differ by at most DIGIT_MATCH grey levels (root of the mean square; Fabi's
# numbers: 3 to 34) and every other digit by DIGIT_MARGIN more (the next best: 92 and up). Beside a whole number no
# digit comes closer than NUMBER_ENDS (his numbers: 126 and up), or it may go on there.
DIGIT_MATCH = 48
DIGIT_MARGIN = 20
NUMBER_ENDS = 88
# The numbers are white. In a darker picture (the game's brightness, an HDR screen) the brightest pixel of most of them
# is this much darker or more: the picture is made as much brighter before it is read, down to DARKEST. Their outlines
# are black, up to BLACK.
WHITE = 245
DARKEST = 50
BLACK = 8
# The Roman numeral of an item with levels: in the same font, NUMERAL_SIZE units per em, its pen's end and baseline at
# NUMERAL_PEN units from the slot's corner, whatever its length (Fabi's Currency tab in 4K, 25.12.2026).
NUMERAL_SIZE = 23
NUMERAL_PEN = (71, 67)
NUMERAL_REACH = 2.4
# The part of the slot it may take, from its left edge and its top edge down to the slot's end.
NUMERAL_PLACE = (14, 46)
# An item's slot has a blue ground, an empty one a black or brown one with its item faint in it: the mean blue of its left
# edge, and how much more blue than red that is. Fabi's Runes (4K, 22.12.2026): an item's slot has 10 more at least, an
# empty one 2 at most, also where the faint rune is purple.
ITEM_BLUE = 18
ITEM_CAST = 6
# Fiery art may cover that edge (the Perfect Essences). An empty slot shows its item at a sixth of its brightness, so
# hardly a cell of it reaches ITEM_BRIGHT (its brightest channel): ITEM_SHARE of the cells inside the slot, ITEM_INSET
# units off its edges, every fourth pixel.
ITEM_BRIGHT = 110
ITEM_SHARE = .01
ITEM_INSET = 8
# A slot the game hides while empty shows the tab's own background then (Slot.bare: BARE_SIDE x BARE_SIDE cells of it, from
# the client). Anything else there, a window or a tooltip over it as well, may hide an item. How alike the two are: the
# correlation of their cells, each channel around its own mean, so a darker picture is as good (the backgrounds beside the
# slots on Fabi's pictures .99 and more, a unit off .92; a plain window 0).
BARE_SIDE = 8
BARE_ALIKE = .8


@dataclass(frozen=True)
class Slot:
    id: str
    x: int
    y: int
    size: int = 78
    w: int = 1
    h: int = 1
    style: str = "default"
    shown: bool = True
    name: str = ""
    de: str = ""
    open: bool = False
    read: bool = True  # False: a slot for gear or a jewel (crafting), which shows no number
    bare: str = ""  # hidden while empty: the tab's background there (BARE_SIDE), base64

    @property
    def width(self):
        return self.size * self.w

    @property
    def height(self):
        return self.size * self.h

    def label(self, language):
        return (self.de or self.name) if language == "de" else self.name


@dataclass(frozen=True)
class Tab:
    key: str
    names: tuple
    slots: tuple
    ground: tuple = ()

    def label(self, language):
        """The tab's name: German, hybrid (English) or English (language "de", "hybrid", "en")."""
        return self.names[{"de": 0, "hybrid": 1}.get(language, 2)]


@dataclass(frozen=True)
class Picture:
    """Pixels as the game showed them: BGRA rows top-down (capture_game_screen)."""
    width: int
    height: int
    pixels: bytes

    @property
    def scale(self):
        """Pixels per interface unit."""
        return self.height / UNITS_HIGH


@dataclass(frozen=True)
class Placement:
    """Where a tab stands in a picture: its top left corner in interface units, the share of its frames seen there
    and how bright their lines are (grey levels above their sides)."""
    tab: Tab
    left: float
    top: float
    seen: float
    score: float = 0.0
    inset: float = FRAME_LINE  # where the frame lines were found, units inside the slots' edges
    cells: tuple = ()  # the share of frames seen in each ninth of the tab (3 x 3, by rows), None without frames


@dataclass(frozen=True)
class Stack:
    slot: Slot
    count: int | None  # None: digits seen but not read
    digits: str = ""


@dataclass(frozen=True)
class StashReading:
    placement: Placement
    stacks: tuple
    unsure: tuple = ()  # slots with digits that could not be read
    covered: tuple = ()  # slots whose frame does not show (a tooltip over them): not read
    apart: tuple = ()  # slots for gear with an item in them: it has no price by its name

    @property
    def unnamed(self):
        """The stacks whose item is not known: in a slot that takes any, its picture told nothing for sure."""
        return tuple(stack for stack in self.stacks if not stack.slot.name)

    @property
    def complete(self):
        """Whether every item in the tab was read and is known."""
        return not (self.unsure or self.covered or self.apart or self.unnamed)


@dataclass
class Worth:
    """What a reading is worth in Divine Orbs: rows (stack, value) by value, the stacks without a price. complete: the
    total holds every item of the tab; otherwise the tab is worth at least that."""
    total: float = 0.0
    rows: list = field(default_factory=list)
    unpriced: list = field(default_factory=list)
    exalted_per_divine: float | None = None
    complete: bool = False


def _load():
    return json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def layouts():
    """{tab key: Tab} of the special tabs whose slots are fixed."""
    data = _load()
    tabs = {}
    for key, tab in data["tabs"].items():
        slots = tuple(Slot(**{name: value for name, value in slot.items() if name in Slot.__dataclass_fields__})
                      for slot in tab["slots"])
        tabs[key] = Tab(key, tuple(tab["names"]), slots, tuple(tab.get("ground", ())))
    return tabs


@dataclass(frozen=True)
class Digit:
    """A digit as the game draws it at one text size, in pixels from its pen on the baseline: {(x, y): brightness} of
    the cells it fills, the cells of the black outline around them, and how far the pen goes on."""
    char: str
    advance: float
    fill: dict
    outline: frozenset


def _coverage(shape, scale):
    """{(x, y): share} of the pixels a digit's shape (`font` in the layouts) covers, drawn with one pixel for `scale`
    of its own, the pen at (0, 0) on the baseline, y down."""
    left, top, width = shape["left"], shape["top"], shape["width"]
    rows = [int(row, 16) for row in shape["rows"].split()]
    columns = range(floor(left / scale), ceil((left + width) / scale))
    lines = []
    for row in rows:
        ink = [0, *accumulate(row >> (width - 1 - index) & 1 for index in range(width))]

        def before(at):
            at = min(max(at, 0), width)
            whole = int(at)
            return ink[whole] + (at - whole) * (ink[min(width, whole + 1)] - ink[whole])

        lines.append([before((x + 1) * scale - left) - before(x * scale - left) for x in columns])
    found = {}
    for y in range(floor(-top / scale), ceil((len(rows) - top) / scale)):
        first, last = max(0, y * scale + top), min(len(rows), (y + 1) * scale + top)
        parts = [(lines[row], min(last, row + 1) - max(first, row)) for row in range(int(first), ceil(last))]
        for index, x in enumerate(columns):
            share = sum(line[index] * part for line, part in parts) / scale ** 2
            if share >= FAINT:
                found[x, y] = share
    return found


@lru_cache(maxsize=8)
def drawn_digits(size, kind="digits"):
    """The ten Digits at a text size of `size` pixels per em; kind "numerals": the letters I, V and X."""
    font = _load()["font"]
    digits = []
    for char, shape in font[kind].items():
        covered = _coverage(shape, font["em"] / size)
        fill = {cell: 255 * share ** (1 / GAMMA) for cell, share in covered.items() if share >= DRAWN}
        around = {(x + dx, y + dy) for x, y in fill for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        digits.append(Digit(char, shape["advance"] * size, fill, frozenset(around - covered.keys())))
    return tuple(digits)


# --- 1. Where the tab is ---------------------------------------------------------------------------------------------


def brightness_plane(picture, step, box=None):
    """Rows of the green channel (a cheap brightness) of the picture's part `box` (left, top, right, bottom pixels;
    all of it without), each value the sum over a `step` x `step` block, so a thin line survives the shrinking.
    Sliced, without a Python loop per pixel."""
    left, top, right, bottom = box or (0, 0, picture.width, picture.height)
    left, top = max(0, left), max(0, top)
    right, bottom = min(picture.width, right), min(picture.height, bottom)
    columns = (right - left) // step
    if columns < 1:
        return []
    stride = picture.width * 4
    pixels = picture.pixels
    rows = []
    for y in range(top, bottom - step + 1, step):
        parts = [pixels[start:start + 4 * step * (columns - 1) + 1:4 * step]
                 for dy in range(step)
                 for start in range((y + dy) * stride + 4 * left + 1, (y + dy) * stride + 4 * (left + step), 4)]
        rows.append(list(map(sum, zip(*parts))) if step > 1 else list(parts[0]))
    return rows


def line_maps(rows, spread):
    """(vertical, horizontal) line strengths of a plane: how much brighter each pixel is than the pixels `spread`
    left and right of it (a vertical line), and than those `spread` above and below it (a horizontal line). Element-
    wise in C (map with operators), not a Python call per pixel."""
    width = min(len(row) for row in rows)
    rows = [row[:width] for row in rows]
    pad, zeros = [0] * spread, [0] * width
    vertical = [[*pad, *map(sub, map(add, row[spread:], row[spread:]), map(add, row, row[2 * spread:])), *pad]
                for row in rows]
    horizontal = [*([zeros] * spread),
                  *(list(map(sub, map(add, row, row), map(add, above, below)))
                    for above, row, below in zip(rows, rows[spread:], rows[2 * spread:])),
                  *([zeros] * spread)]
    return vertical, horizontal


def line_sums(vertical, horizontal):
    """Cumulative line strengths: (down, across). down[r][c] sums the vertical line strength of column c over the rows
    above r; across[r][c] sums the horizontal line strength of row r over the columns left of c."""
    down = [[0] * len(vertical[0])]
    for line in vertical:
        down.append(list(map(add, down[-1], line)))
    return down, [[0, *accumulate(line)] for line in horizontal]


def pooled(lines):
    """A line map at half the size, each value the strongest of its 2 x 2 pixels: a line one pixel off still counts
    in the coarse search."""
    return [list(map(max, upper[0::2], upper[1::2], lower[0::2], lower[1::2]))
            for upper, lower in zip(lines[0::2], lines[1::2])]


def frame_sides(slots, scale, inset):
    """The frame lines of `slots` in pixels from the tab's corner at `scale` pixels per unit, their line `inset` units
    inside: (vertical [(column, top, bottom)], horizontal [(row, left, right)])."""
    vertical, horizontal = [], []
    for slot in slots:
        left, top = slot.x * scale, slot.y * scale
        width, height = slot.width * scale, slot.height * scale
        span_x = (round(left + width * SIDE_SPAN[0]), round(left + width * SIDE_SPAN[1]))
        span_y = (round(top + height * SIDE_SPAN[0]), round(top + height * SIDE_SPAN[1]))
        line = inset * scale
        vertical += [(round(left + line), *span_y), (round(left + width - line) - 1, *span_y)]
        horizontal += [(round(top + line), *span_x), (round(top + height - line) - 1, *span_x)]
    return vertical, horizontal


def _sides(sums, sides, left, top):
    """The mean line strength of every frame side with the tab's corner at (left, top) pixels."""
    down, across = sums
    vertical, horizontal = sides
    found = []
    for column, start, end in vertical:
        column += left
        found.append((down[top + end][column] - down[top + start][column]) / (end - start))
    for row, start, end in horizontal:
        line = across[top + row]
        found.append((line[left + end] - line[left + start]) / (end - start))
    return found


def _packed(values, offset):
    """The values plus `offset` (each then 0 .. 2**FIELD) as one integer, FIELD bits per value, the first lowest."""
    fields = array("I", map(add, values, repeat(offset)))
    if sys.byteorder == "big":
        fields.byteswap()
    return int.from_bytes(fields.tobytes(), "little")


def _unpacked(number, count):
    """The `count` lowest FIELD-bit fields of a packed integer, less HALF_FIELD."""
    fields = array("I", (number & ((1 << FIELD * count) - 1)).to_bytes(FIELD // 8 * count, "little"))
    if sys.byteorder == "big":
        fields.byteswap()
    return map(sub, fields, repeat(HALF_FIELD))


def packed_sums(vertical, horizontal):
    """line_sums with every row packed into one integer (_packed): a field of down[r] is the column's sum over the
    rows above r plus LINE_OFFSET per row; a field of across[r] is the row's sum up to the column plus HALF_FIELD. A
    shift then moves a whole row by some columns, and the coarse search adds rows in one operation each."""
    down, total = [0], 0
    for line in vertical:
        total += _packed(line, LINE_OFFSET)
        down.append(total)
    return down, [_packed(accumulate(line, initial=0), HALF_FIELD) for line in horizontal]


def _coarse(packed, sides, lefts, tops, count):
    """The `count` best (strength, left, top) corners in the ranges given, by the summed line strength of the sides:
    the coarse search, on packed sums (packed_sums): for each top all lefts at once."""
    down, across = packed
    vertical, horizontal = sides
    first, size = lefts[0], len(lefts)
    every = ((1 << FIELD * size) - 1) // ((1 << FIELD) - 1)  # 1 in each field
    # The row offsets of the vertical sides out, HALF_FIELD in: every field ends up between 0 and 2**FIELD.
    bias = (HALF_FIELD - LINE_OFFSET * sum(end - start for _, start, end in vertical)) * every
    found = []
    for top in tops:
        total = bias
        for column, start, end in vertical:
            shift = FIELD * (first + column)
            total += (down[top + end] >> shift) - (down[top + start] >> shift)
        for row, start, end in horizontal:
            line = across[top + row]
            total += (line >> FIELD * (first + end)) - (line >> FIELD * (first + start))
        found += zip(_unpacked(total, size), lefts, repeat(top))
    return nlargest(count, found)


def _spread_slots(slots, count):
    """About `count` slots spread over the tab: every n-th in reading order."""
    slots = [slot for slot in slots if slot.shown]
    step = max(1, len(slots) // count)
    return slots[::step]


def _cells(sides, scale):
    """For each frame side the ninth of the tab it lies in (3 x 3 cells by rows, from the top left)."""
    third = 312 * scale
    vertical, horizontal = sides
    found = [min(2, int(column // third)) + 3 * min(2, int((start + end) / 2 // third))
             for column, start, end in vertical]
    found += [min(2, int((start + end) / 2 // third)) + 3 * min(2, int(row // third)) for row, start, end in horizontal]
    return found


def _fine(sums, tab, scale, weight, candidates, limits):
    """The best place of `tab` around the candidate corners (pixels of the plane), to the pixel and over the frame
    line's insets: ((left, top), score, seen, inset, cells), or None. `limits` (first left, last left, first top,
    last top) keep the frames inside the plane."""
    shown = [slot for slot in tab.slots if slot.shown]
    first_left, last_left, first_top, last_top = limits
    best, enough = None, FRAME_SEEN * weight
    # Each candidate with the line where it belongs, then the best place also a little further out and in.
    for inset in sorted(LINE_INSETS, key=lambda inset: abs(inset - FRAME_LINE)):
        sides = frame_sides(shown, scale, inset)
        for x0, y0 in candidates if best is None else [best[1]]:
            for left in range(max(first_left, x0 - 2), min(last_left, x0 + 2) + 1):
                for top in range(max(first_top, y0 - 2), min(last_top, y0 + 2) + 1):
                    strengths = _sides(sums, sides, left, top)
                    # How bright the sides are, times how many are seen: a place a line's width off may let half of
                    # the sides shine brighter than all of them do at the right one.
                    rank = max(0, sum(strengths)) * sum([value >= enough for value in strengths])
                    if best is None or rank > best[0]:
                        best = rank, (left, top), strengths, inset, sides
    if best is None:
        return None
    _, place, strengths, inset, sides = best
    score = sum(strengths) / len(strengths) / weight
    seen = [value >= enough for value in strengths]
    cells = [[] for _ in range(9)]
    for cell, side_seen in zip(_cells(sides, scale), seen):
        cells[cell].append(side_seen)
    shares = tuple(round(sum(part) / len(part), 3) if part else None for part in cells)
    return place, score, sum(seen) / len(seen), inset, shares


def find_tab(picture, tabs=None, corner=None, near=None):
    """The special tab open in the picture (Placement), or None. Every tab's frames are laid over the picture at
    every place the ranges allow; the best place is where the lines are brightest, and the tab counts as open when
    most of its frame lines are seen there. With the `corner` (left, top units) of a tab found before, only the place
    around it is tried: the stash stands where it stood, whichever of the tabs is open. A list as `near` gets the
    best place also when it is not enough for an open tab (for the scan's record)."""
    if picture.height < MIN_HEIGHT:
        return None
    tabs = tuple((tabs or layouts()).values())
    step = max(1, round(picture.height / REG_HEIGHT))
    scale = picture.scale / step
    if corner is not None:
        # The plane around the corner, a little larger than the tab, on the same grid of step x step pixels as the
        # whole picture's: the same places are tried, and the same one is found again.
        origin = tuple(max(0, int((value - 8) * picture.scale) // step * step) for value in corner)
        box = (*origin, round((corner[0] + 950) * picture.scale), round((corner[1] + 950) * picture.scale))
    else:
        # Wide enough for the tab at its rightmost corner.
        origin = (0, 0)
        box = (0, 0, round((LEFT_RANGE[1] + 940) * picture.scale) + 4 * step, picture.height)
    rows = brightness_plane(picture, step, box)
    if len(rows) < 16 or len(rows[0]) < 16:
        return None
    spread = max(1, round(1.5 * scale))
    vertical, horizontal = line_maps(rows, spread)
    sums = line_sums(vertical, horizontal)
    coarse_sums = None if corner is not None else packed_sums(pooled(vertical), pooled(horizontal))
    columns, height = len(vertical[0]), len(rows)
    offset_x, offset_y = origin[0] / step, origin[1] / step
    weight = step * step  # the plane sums step x step pixels
    lefts = LEFT_RANGE
    if corner is None and stash_open(picture):
        lefts = TAB_CORNER[0] - LEFT_REACH, TAB_CORNER[0] + LEFT_REACH
    trials = []  # (how bright the tab's lines are in the coarse search, tab, its candidate corners, their limits)
    for tab in tabs:
        shown = [slot for slot in tab.slots if slot.shown]
        if not shown:
            continue
        extent_x = max(round((slot.x + slot.width) * scale) for slot in shown) + 2
        extent_y = max(round((slot.y + slot.height) * scale) for slot in shown) + 2
        limits = (3, columns - extent_x - 3, 3, height - extent_y - 3)
        if corner is None:
            limits = (max(limits[0], round(lefts[0] * scale)), min(limits[1], round(lefts[1] * scale)),
                      max(limits[2], round(TOP_RANGE[0] * scale)), min(limits[3], round(TOP_RANGE[1] * scale)))
        if limits[1] < limits[0] or limits[3] < limits[2]:
            continue
        if corner is not None:
            strength = COARSE_LEAST
            candidates = [(round(corner[0] * scale - offset_x), round(corner[1] * scale - offset_y))]
        else:
            # Coarse: some frames on the halved line maps, every second pixel of the plane.
            half = scale / 2
            sample = frame_sides(_spread_slots(shown, COARSE_SLOTS), half, FRAME_LINE)
            coarse = _coarse(coarse_sums, sample, range(limits[0] // 2, limits[1] // 2 + 1),
                             range(limits[2] // 2, limits[3] // 2 + 1), 200)
            strength = coarse[0][0] / weight / sum(end - start for part in sample for _, start, end in part)
            # The best coarse places, each its own: the fine search looks around them to the pixel.
            candidates = []
            for _, x, y in coarse:
                if all(abs(2 * x - other_x) > 4 or abs(2 * y - other_y) > 4 for other_x, other_y in candidates):
                    candidates.append((2 * x, 2 * y))
                if len(candidates) == CANDIDATES:
                    break
        trials.append((strength, tab, candidates, limits))
    best, least = None, max([COARSE_LEAST, *(COARSE_NEAR * trial[0] for trial in trials)])
    fits = []
    for strength, tab, candidates, limits in trials:
        if corner is None and strength < least:
            continue
        fine = _fine(sums, tab, scale, weight, candidates, limits)
        if fine is None:
            continue
        (left, top), score, seen, inset, cells = fine
        fits.append(score * seen)
        if best is None or score * seen > best.score * best.seen:
            best = Placement(tab, (left + offset_x) / scale, (top + offset_y) / scale, seen, score, inset, cells)
    if best is not None and near is not None:
        near.append(best)
    if best is None or not is_open(best):
        return None
    fits.remove(max(fits))
    if best.score * best.seen < TAB_MARGIN * max(fits, default=0):
        return None
    if step > 1:
        best = to_the_pixel(picture, best)
    if not line_around(picture, best) and not (best.seen >= PANEL_SEEN and any(
            line_around(picture, replace(best, top=best.top - drop)) for drop in PANEL_DROPS)):
        return None
    if corner is not None:
        return best
    # Found by the coarse search: every tab once more at this very place.
    again = find_tab(picture, {tab.key: tab for tab in tabs}, corner=(best.left, best.top))
    return again if again is not None and again.tab.key == best.tab.key else None


def to_the_pixel(picture, placement):
    """The placement on the picture's own pixels: the search looks at blocks of them on a 4K screen, and a frame's line a
    little further out on one side and in on the other fits a place a few pixels off as well. Here both sides count
    together: the line stands as far left of the slots as right of them, and as far above as below."""
    scale, stride, pixels = picture.scale, picture.width * 4, picture.pixels
    spread, move = max(1, round(1.5 * scale)), ceil(PIXEL_REACH * scale)
    insets = range(floor(min(LINE_INSETS) * scale), min(-1, ceil(max(LINE_INSETS) * scale)) + 1)
    reach = move - insets[0] + spread
    # For each of the four sides the brightness of the lines 2 x reach + 1 pixels around the slots' edge, all slots summed.
    sides = [[0] * (2 * reach + 1) for _ in range(4)]
    for slot in _spread_slots(placement.tab.slots, PIXEL_SLOTS):
        left, top, width, height = slot_box(placement, slot, scale)
        rows = range(round(top + height * SIDE_SPAN[0]), round(top + height * SIDE_SPAN[1]), 3)
        across = round(left + width * SIDE_SPAN[0]), round(left + width * SIDE_SPAN[1])
        for side, edge in enumerate((round(left), round(left + width) - 1, round(top), round(top + height) - 1)):
            first, last = edge - reach, edge + reach + 1
            if first < 0 or last > (picture.width if side < 2 else picture.height):
                continue
            if side < 2:
                lines = zip(*(pixels[y * stride + 4 * first + 1:y * stride + 4 * last:4] for y in rows
                              if y < picture.height))
            else:
                lines = (pixels[y * stride + 4 * across[0] + 1:y * stride + 4 * across[1]:12] for y in range(first, last))
            sides[side] = list(map(add, sides[side], map(sum, lines)))
    strengths = [[2 * line[at] - line[at - spread] - line[at + spread] if spread <= at <= 2 * reach - spread else 0
                  for at in range(2 * reach + 1)] for line in sides]
    best = None
    for inset in insets:
        total, moves = 0, []
        for low, high in (strengths[:2], strengths[2:]):
            strength, _, step = max((low[reach + step + inset] + high[reach + step - inset], -abs(step), step)
                                    for step in range(-move, move + 1))
            total += strength
            moves.append(step)
        if best is None or total > best[0]:
            best = total, inset, moves
    _, inset, (right, down) = best
    return replace(placement, left=placement.left + right / scale, top=placement.top + down / scale, inset=inset / scale)


def is_open(placement):
    """Whether the frames seen at the best place make the tab open: most of them, or, with a tooltip over part of
    it, most of them outside a block of at most 2 x 2 ninths of the tab where hardly any show (the tooltip). Another
    tab with frames of its own (a tab of sockets) shows some of them all over, or misses them in a larger part."""
    if placement.seen >= MIN_SEEN:
        return True
    cells = placement.cells
    if placement.seen < LOW_SEEN or len(cells) != 9:
        return False
    if sum(1 for slot in placement.tab.slots if slot.shown) < TOOLTIP_SLOTS:
        return False  # too few frames in each ninth (the Abyss tab): any picture may miss them in such a block
    low = [index for index, share in enumerate(cells) if share is not None and share < COVERED_CELL]
    if not low:
        return False
    rows, columns = {index // 3 for index in low}, {index % 3 for index in low}
    if max(rows) - min(rows) > 1 or max(columns) - min(columns) > 1:
        return False
    rest = [share for index, share in enumerate(cells) if share is not None and index not in low]
    return bool(rest) and sum(rest) / len(rest) >= MIN_SEEN


def line_around(picture, placement):
    """Whether the coloured line around the open tab runs where the tab was found (LINE_AROUND)."""
    scale, stride, pixels = picture.scale, picture.width * 4, picture.pixels
    beside, along = round(5 * scale), range(*LINE_SPAN, LINE_STEP)
    sides = []
    for side, place in enumerate(LINE_AROUND):
        upright = side < 2
        start, other = (placement.left, placement.top) if upright else (placement.top, placement.left)
        limit, length = (picture.width, picture.height) if upright else (picture.height, picture.width)
        lines = [round((other + at) * scale) for at in along]
        lines = [line for line in lines if 0 <= line < length]

        def cells(at):
            """The line's pixel (blue, green, red) at `at` pixels, one for every place along it."""
            starts = [line * stride + 4 * at for line in lines] if upright else [at * stride + 4 * line for line in lines]
            return [pixels[start:start + 3] for start in starts]

        def clear(one, two):
            return max(map(abs, map(sub, one, two))) >= LINE_COLOUR

        best = None
        first, last = (start + place - LINE_REACH) * scale, (start + place + LINE_REACH) * scale
        for at in range(max(beside, round(first)), min(limit - beside - 1, round(last)) + 1):
            seen = [cell for cell, low, high in zip(cells(at), cells(at - beside), cells(at + beside))
                    if clear(cell, low) and clear(cell, high)]
            if len(seen) < LINE_SHARE * len(along):
                continue
            middle = tuple(sorted(channel)[len(seen) // 2] for channel in zip(*seen))
            alike = sum(max(map(abs, map(sub, cell, middle))) <= BORDER_ALIKE for cell in seen)
            if alike >= LINE_SHARE * len(along) and (best is None or sum(middle) > sum(best)):
                best = middle
        sides.append(best)
    return any(upright and level and max(map(abs, map(sub, upright, level))) <= BORDER_SIDES
               for upright in sides[:2] for level in sides[2:])


def _border_colours(picture, columns):
    """The colours of the columns (from, to units) that keep one colour down the rows of the tab's border, clearly
    coloured or brighter than the pixels a few units to both sides."""
    scale, stride, pixels = picture.scale, picture.width * 4, picture.pixels
    rows = [round(y * scale) * stride for y in range(*BORDER_ROWS)]
    beside = round(5 * scale)
    first, last = round(columns[0] * scale), round(columns[1] * scale)
    if first - beside < 0 or last + beside >= picture.width or rows[-1] >= len(pixels):
        return []

    def colour(x):
        cells = [pixels[row + 4 * x:row + 4 * x + 3] for row in rows]
        middle = tuple(sorted(channel)[len(rows) // 2] for channel in zip(*cells))
        alike = sum(all(abs(a - b) <= BORDER_ALIKE for a, b in zip(cell, middle)) for cell in cells)
        return middle, alike / len(rows)

    found = []
    for x in range(first, last + 1):
        middle, share = colour(x)
        if share >= BORDER_SHARE and all(
                max(abs(a - b) for a, b in zip(middle, colour(x + side)[0])) >= BORDER_COLOUR for side in (-beside, beside)):
            found.append(middle)
    return found


def stash_open(picture):
    """Whether the stash is open in the picture, whichever of its tabs it shows: the coloured line around the tab, the
    same left and right."""
    left = _border_colours(picture, BORDER_LEFT)
    right = _border_colours(picture, BORDER_RIGHT) if left else []
    return any(all(abs(a - b) <= BORDER_SIDES for a, b in zip(one, other)) for one in left for other in right)


# --- 2. What each slot holds -----------------------------------------------------------------------------------------


class _Stamp:
    """A digit laid over a slot's planes `width` pixels wide: how far the picture is from it at a place of its pen."""

    def __init__(self, digit, width, outline):
        cells = [*digit.fill, *outline]
        self.char, self.advance = digit.char, digit.advance
        self.left, self.top = min(x for x, _ in cells), min(y for _, y in cells)
        self.right, self.bottom = max(x for x, _ in cells), max(y for _, y in cells)

        def offsets(places):
            return [(y - self.top) * width + x - self.left for x, y in places]

        self.values = tuple(digit.fill.values())
        self.white = itemgetter(*offsets(digit.fill))
        self.dark = itemgetter(*offsets(outline))
        self.count = len(cells)
        self.span = (self.bottom - self.top) * width + self.right - self.left + 1
        # The cells it fills most, spread over the digit: a quick look at a few of them rules out most places.
        full = sorted(digit.fill, key=digit.fill.get)[-max(8, len(digit.fill) // 3):]
        self.probe = itemgetter(*offsets(sorted(full, key=lambda cell: (cell[1], cell[0]))[::max(1, len(full) // 8)]))
        self.least = .6 * min(digit.fill[cell] for cell in full)

    def distance(self, planes, x, y, quick=True):
        """The root of the mean square difference in grey levels with the pen at (x, y), None where it cannot be (or,
        `quick`, where its brightest cells rule it out)."""
        width, height, white, dark = planes
        if x + self.left < 0 or x + self.right >= width or y + self.top < 0 or y + self.bottom >= height:
            return None
        start = (y + self.top) * width + x + self.left
        part = white[start:start + self.span]
        if quick and min(self.probe(part)) < self.least:
            return None
        differences = list(map(sub, self.white(part), self.values))
        outline = self.dark(dark[start:start + self.span])
        return sqrt((sum(map(mul, differences, differences)) + sum(map(mul, outline, outline))) / self.count)


@lru_cache(maxsize=12)
def _stamps(size, width):
    """(first, next, last): the digits' stamps {char: _Stamp} for a number's first digit, for the ones after it, and for
    the digit it ends with. Where a neighbour may touch the digit, its outline does not count: right of all but the
    last, left of all but the first."""
    digits = drawn_digits(size)
    first = {digit.char: _Stamp(digit, width, [cell for cell in digit.outline if cell[0] < digit.advance - 1])
             for digit in digits}
    following = {digit.char: _Stamp(digit, width, [cell for cell in digit.outline if 0 < cell[0] < digit.advance - 1])
                 for digit in digits}
    last = {digit.char: _Stamp(digit, width, [cell for cell in digit.outline if cell[0] > 0]) for digit in digits}
    return first, following, last


def _planes(picture, left, top, width, height):
    """(width, height, white, dark) of a box of the picture: how white each pixel is (its darkest channel) and how
    dark (its brightest one), rows top-down."""
    left, top = max(0, left), max(0, top)
    width, height = min(width, picture.width - left), min(height, picture.height - top)
    if width < 1 or height < 1:
        return 0, 0, b"", b""
    stride = picture.width * 4
    data = b"".join(picture.pixels[y * stride + left * 4:y * stride + (left + width) * 4]
                    for y in range(top, top + height))
    channels = data[0::4], data[1::4], data[2::4]
    return width, height, bytes(map(min, *channels)), bytes(map(max, *channels))


def _best_digit(planes, stamps, places):
    """(distance, char, x, y) of the digit that fits best at one of the pen's places, and the distance of the next best
    other digit; (None, inf) when none comes near."""
    nearest = {}
    for char, stamp in stamps.items():
        for x, y in places:
            distance = stamp.distance(planes, x, y)
            if distance is not None and (char not in nearest or distance < nearest[char][0]):
                nearest[char] = distance, char, x, y
    ranked = sorted(nearest.values())
    return ranked[0] if ranked else None, ranked[1][0] if len(ranked) > 1 else float("inf")


def read_stack(picture, box, size=None):
    """(count or None, digits read, item seen) of the slot whose box in the picture is (left, top, width, height) pixels:
    the number in its top left corner, at a text size of `size` pixels per em. An item whose number cannot be read for
    sure gives (None, what was read, True), an empty slot (None, "", False)."""
    scale = picture.scale
    size = size or text_sizes(scale)[0]
    left, top, width, _ = box
    # A digit's width more on the left, to see whether one stands before the number.
    x0, y0 = max(0, round(left) - size), max(0, round(top))
    planes = _planes(picture, x0, y0, round(left + width) + 2 - x0, ceil(NUMBER_HEIGHT * scale))
    if not planes[0]:
        return None, "", False
    pen_x, pen_y = left - x0 + PEN[0] * scale, top - y0 + PEN[1] * scale
    first, following, last = _stamps(size, planes[0])
    reach = ceil(PEN_REACH * scale)
    places = [(x, y) for y in range(round(pen_y) - reach, round(pen_y) + reach + 1)
              for x in range(round(pen_x) - reach, round(pen_x) + reach + 1)]
    best, other = _best_digit(planes, first, places)
    text, sure, start, end = "", True, None, None
    while best is not None and best[0] <= DIGIT_MATCH:
        distance, char, x, y = best
        sure &= other - distance >= DIGIT_MARGIN
        text += char
        end = char, x, y
        start = start or end
        # The pen goes on by the digits' advances and is set to whole pixels.
        pen_x = x + first[char].advance if len(text) == 1 else pen_x + first[char].advance
        best, other = _best_digit(planes, following, [(round(pen_x) + step, y) for step in (-1, 0, 1)])
    if not text:
        return None, "", item_ground(picture, box) or item_art(picture, box) or (best is not None
                                                                                 and best[0] <= NUMBER_ENDS)
    # Something like a digit goes on after it (blurred, or partly covered), or stands before it (the tab was found a
    # digit's width off).
    beside = [stamp.distance(planes, at + step, end[2], quick=False) for stamp in following.values()
              for at in (round(pen_x), start[1] - round(stamp.advance)) for step in (-1, 0, 1)]
    if any(distance is not None and distance <= NUMBER_ENDS for distance in beside):
        sure = False
    closing = last[end[0]].distance(planes, *end[1:])
    if closing is None or closing > DIGIT_MATCH or text.startswith("0"):
        sure = False  # no outline on the right: the number goes on, or something lies over it
    return (int(text) if sure else None), text, True


def item_ground(picture, box):
    """Whether an item lies in the slot: the game then draws a blue ground, seen at the slot's left edge, where the
    item's art seldom reaches."""
    scale = picture.scale
    left, top, _, height = box
    columns = range(max(0, round(left + 2 * scale)), min(picture.width, round(left + 6 * scale) + 1))
    rows = range(max(0, round(top + 6 * scale)), min(picture.height, round(top + height - 6 * scale)), 2)
    stride = picture.width * 4
    pixels = picture.pixels
    cells = [(pixels[y * stride + x * 4], pixels[y * stride + x * 4 + 2]) for y in rows for x in columns]
    if not cells:
        return False
    blue, red = sum(cell[0] for cell in cells) / len(cells), sum(cell[1] for cell in cells) / len(cells)
    return blue >= ITEM_BLUE and blue - red >= ITEM_CAST


def item_art(picture, box):
    """Whether an item's art shows in the slot at full brightness, not faint as in an empty one."""
    left, top, width, height = box
    inset = ITEM_INSET * picture.scale
    first, last = max(0, round(left + inset)), min(picture.width, round(left + width - inset))
    stride, pixels = picture.width * 4, picture.pixels
    seen = count = 0
    for y in range(max(0, round(top + inset)), min(picture.height, round(top + height - inset)), 4):
        row = pixels[y * stride + first * 4:y * stride + last * 4]
        cells = list(map(max, row[0::16], row[1::16], row[2::16]))
        count += len(cells)
        seen += sum(value >= ITEM_BRIGHT for value in cells)
    return bool(count) and seen >= ITEM_SHARE * count


def bare_ground(picture, box, slot):
    """Whether the tab's own background shows where a slot the game hides while empty lies: nothing is there. Also True for
    a slot whose background is not known (the old Vision Runes, below the tab)."""
    if not slot.bare:
        return True
    cells = shrunk(picture.pixels, picture.width, picture.height, box, BARE_SIDE)
    if cells is None:
        return False
    both = one = other = 0
    for channel in range(3):
        seen, there = ([value for row in range(BARE_SIDE) for value in values[(3 * row + channel) * BARE_SIDE:][:BARE_SIDE]]
                       for values in (cells, b64decode(slot.bare)))
        means = sum(seen) / len(seen), sum(there) / len(there)
        for a, b in zip(seen, there):
            both += (a - means[0]) * (b - means[1])
            one += (a - means[0]) ** 2
            other += (b - means[1]) ** 2
    return both > 0 and both * both >= BARE_ALIKE ** 2 * one * other


@lru_cache(maxsize=4)
def _numeral_stamps(size, width):
    """({numeral: _Stamp} of I to XX, each drawn as a whole with its pen's end at (0, 0), {letter: _Stamp} of single
    letters at their pen); _Stamp.advance is the numeral's length."""
    letters, stamps = {digit.char: digit for digit in drawn_digits(size, "numerals")}, {}
    for number in range(1, 21):
        text = roman(number)
        length = round(sum(letters[char].advance for char in text))
        pen, fill, outline = 0, {}, set()
        for char in text:
            at = round(pen) - length
            for (x, y), value in letters[char].fill.items():
                fill[at + x, y] = max(value, fill.get((at + x, y), 0))
            outline |= {(at + x, y) for x, y in letters[char].outline}
            pen += letters[char].advance
        stamps[text] = _Stamp(Digit(text, length, fill, frozenset()), width, sorted(outline - fill.keys()))
    # Beside a numeral a letter's outline there does not count: the two may touch.
    return stamps, {char: _Stamp(letter, width, [cell for cell in letter.outline if cell[0] < letter.advance - 1])
                    for char, letter in letters.items()}


def read_numeral(picture, box):
    """The Roman numeral in the slot's lower right corner, "" where none stands, None where something like one does."""
    scale, (left, top, width, height) = picture.scale, box
    x0, y0 = round(left + NUMERAL_PLACE[0] * scale), round(top + NUMERAL_PLACE[1] * scale)
    planes = _planes(picture, x0, y0, round(left + width) - x0, round(top + height) - y0)
    if not planes[0]:
        return None
    pen_x, pen_y = left + NUMERAL_PEN[0] * scale - x0, top + NUMERAL_PEN[1] * scale - y0
    reach = ceil(NUMERAL_REACH * scale)
    places = [(x, y) for y in range(round(pen_y) - reach, round(pen_y) + reach + 1)
              for x in range(round(pen_x) - reach, round(pen_x) + reach + 1)]
    best = {}
    size = floor(NUMERAL_SIZE * scale)
    for each in (size, size + 1):
        for text, stamp in _numeral_stamps(each, planes[0])[0].items():
            for x, y in places:
                distance = stamp.distance(planes, x, y)
                if distance is not None and (text not in best or distance < best[text][0]):
                    best[text] = distance, each, x, y
    fits = [text for text, found in best.items() if found[0] <= DIGIT_MATCH]
    if not fits:
        return None if min((found[0] for found in best.values()), default=float("inf")) <= NUMBER_ENDS else ""
    # III ends with II and with I: of those that fit the longest stands there, unless another as long or longer nearly
    # fits as well or a letter goes on to the left of it.
    text = max(fits, key=lambda fit: (len(fit), -best[fit][0]))
    distance, each, x, y = best[text]
    if any(found[0] - distance < DIGIT_MARGIN for other, found in best.items()
           if other != text and len(other) >= len(text)):
        return None
    stamps, letters = _numeral_stamps(each, planes[0])
    before = [letter.distance(planes, round(x - stamps[text].advance - letter.advance) + step, y, quick=False)
              for letter in letters.values() for step in (-1, 0, 1)]
    return None if any(value is not None and value <= NUMBER_ENDS for value in before) else text


def text_sizes(scale):
    """The text sizes (pixels per em) the game may write the numbers in at `scale` pixels per unit: whole pixels, on a
    4K screen the lower one (32 of 32.4), so that one first."""
    size = floor(TEXT_SIZE * scale)
    return size, size + 1


def size_known(scale):
    """Whether the lower text size is the game's, cut off or rounded (32.4 on a 4K screen; at 1440 lines it is 21.6)."""
    return round(TEXT_SIZE * scale) == text_sizes(scale)[0]


def slot_box(placement, slot, scale):
    """The slot's box (left, top, width, height) in pixels of a picture of `scale` pixels per unit."""
    return ((placement.left + slot.x) * scale, (placement.top + slot.y) * scale, slot.width * scale,
            slot.height * scale)


def _line_strength(picture, line, span, vertical, spread, outward):
    """How much brighter a frame's line is than the pixels `spread` outside it (green channel, mean along it): at the
    column `line` of a vertical one, the row of a horizontal one. `outward` -1 or 1: left or above, right or below."""
    width, pixels = picture.width, picture.pixels
    limit = picture.width if vertical else picture.height
    other = picture.height if vertical else picture.width
    steps = range(max(0, round(span[0])), min(other, round(span[1])), 2)
    beside = line + outward * spread
    if not steps or not (0 <= line < limit and 0 <= beside < limit):
        return 0.0
    if vertical:
        total = sum(pixels[(y * width + line) * 4 + 1] - pixels[(y * width + beside) * 4 + 1] for y in steps)
    else:
        total = sum(pixels[(line * width + x) * 4 + 1] - pixels[(beside * width + x) * 4 + 1] for x in steps)
    return 2 * total / len(steps)


def frame_pieces(picture, placement, slot):
    """The slot's frame in pieces of about FRAME_PIECE units along its four sides: [(side, strength)], side 0 to 3 for
    left, right, top and bottom, each piece's line against the dark edge outside it. Each side's line is first looked
    for along the whole side, up to FRAME_REACH units from where the tab's frames have it; it lies outside the slot, so
    the item's art does not reach it. How far the frame of a wide slot stands off its ends is not known: only its long
    sides count."""
    scale = picture.scale
    left, top, width, height = slot_box(placement, slot, scale)
    spread = max(1, round(1.5 * scale))
    # Outside to the whole pixel: on a smaller screen the place found and the game's own rounding may each take half of one.
    reach = range(floor((placement.inset - FRAME_REACH) * scale), round((placement.inset + FRAME_REACH) * scale) + 1)
    pieces = []
    for side, (vertical, edge, inward, origin, length) in enumerate((
            (True, left, 1, top, slot.height), (True, left + width - 1, -1, top, slot.height),
            (False, top, 1, left, slot.width), (False, top + height - 1, -1, left, slot.width))):
        if vertical and slot.w > slot.h:
            continue
        corner = FRAME_CORNER * (slot.h if vertical else slot.w)  # stretched with the slot
        count = max(1, round((length - 2 * corner) / FRAME_PIECE))
        piece = (length - 2 * corner) / count
        starts = [origin + (corner + index * piece) * scale for index in range(count)]
        lines = [[_line_strength(picture, round(edge) + inward * inset, (start, start + piece * scale), vertical, spread,
                                 -inward) for start in starts] for inset in reach]
        # The line runs all along the side: the place where the median piece is brightest.
        pieces.extend((side, strength) for strength in max(lines, key=lambda line: sorted(line)[len(line) // 2]))
    return pieces


def covered_slots(picture, placement, slots):
    """(covered, hidden): the slots of `slots` a tooltip lies over. Some pieces of their frame do not show the line. How
    bright it is depends on the side and the slot's style; the measure is the tab's own, of the lines seen on
    such sides the one brighter than three quarters of them (a tooltip may lie over half of the tab). A slot the game
    hides while empty shows no frame then: such a slot without its whole frame (`hidden`) is empty where the tab's
    background shows (bare_ground), and covered otherwise."""
    measured = {slot: frame_pieces(picture, placement, slot) for slot in slots}
    seen = {}
    for slot, pieces in measured.items():
        for side, strength in pieces:
            if strength >= FRAME_SEEN:
                seen.setdefault((slot.style, side), []).append(strength)
    needed = {key: max(FRAME_SEEN, sorted(values)[len(values) * 3 // 4] * PIECE_SHARE) for key, values in seen.items()}
    covered, hidden = [], []
    for slot, pieces in measured.items():
        missing = sum(1 for side, strength in pieces if strength < needed.get((slot.style, side), FRAME_SEEN))
        if missing >= MISSING and slot.shown:
            covered.append(slot)
        elif missing and not slot.shown:
            hidden.append(slot)
    return covered, hidden


def _agreed(reading, other):
    """A slot's reading at one text size, checked against the `other` size's: read a size too small, a number may end
    early (3310 as 33). A longer number that goes on from it counts instead, or leaves it unsure when it is not sure
    itself; two different numbers are none."""
    count, digits, seen = reading
    if count is None or other[1] == digits:
        return reading
    if len(other[1]) > len(digits) and other[1].startswith(digits):
        return other if other[0] is not None else (None, other[1], True)
    if other[0] is not None and not digits.startswith(other[1]):
        return None, digits, True
    return reading


def brightened(picture, placement, slots):
    """The picture with its numbers in white and their outlines in black: as it is, or, where the game's picture is
    darker or washed out, stretched to that."""
    peaks, floors = [], []
    for slot in slots:
        left, top, width, _ = slot_box(placement, slot, picture.scale)
        _, _, white, dark = _planes(picture, round(left), round(top), round(width), ceil(NUMBER_HEIGHT * picture.scale))
        if white and (peak := max(white)) >= DARKEST:
            peaks.append(peak)
            floors.append(min(dark))
    if not peaks:
        return picture
    # An empty slot's faint art is far darker than the numbers of the others.
    numbers = sorted((peak, floor) for peak, floor in zip(peaks, floors) if peak >= .8 * max(peaks))
    level, black = numbers[len(numbers) // 2][0], sorted(floor for _, floor in numbers)[len(numbers) // 2]
    if level >= WHITE and black <= BLACK or black > level // 4:
        return picture
    stretched = bytes(min(255, max(0, round((value - black) * 255 / (level - black)))) for value in range(256))
    return replace(picture, pixels=picture.pixels.translate(stretched))


def named_stacks(picture, placement, stacks):
    """The stacks with the item named in each slot that takes any (poe2_stash_items). An uncut gem shows no number: one
    piece. Where the picture tells nothing for sure the stack stays as it is."""
    found, drift = [], (0.0, 0.0)
    for stack in stacks:
        if not stack.slot.open:
            found.append(stack)
            continue
        box = slot_box(placement, stack.slot, picture.scale)
        kind, drift = named_kind(picture, box, stack.digits, drift)
        items = kind.items if kind else {}
        numeral = read_numeral(picture, box) if len(items) > 1 else next(iter(items), None)
        if numeral is not None and (longer := [other for other in items if other != numeral and other.endswith(numeral)]):
            wide = {letter.char: letter.advance for letter in drawn_digits(NUMERAL_SIZE, "numerals")}
            begin, further = (NUMERAL_PEN[0] - sum(map(wide.get, text)) for text in (numeral, max(longer, key=len)))
            if not art_beside(picture, box, kind, drift, further - 2, begin - 1):
                numeral = None  # something lies where a longer one would stand
        if name := items.get(numeral):
            count = 1 if stack.count is None and not stack.digits and name[0].startswith(SINGLE) else stack.count
            stack = replace(stack, slot=replace(stack.slot, name=name[0], de=name[1]), count=count)
        found.append(stack)
    return found


def _under(box, areas):
    """Whether one of the areas (left, top, right, bottom) lies over a part of the box (left, top, width, height)."""
    left, top, width, height = box
    return any(left < right and top < bottom and left + width > x and top + height > y for x, y, right, bottom in areas)


def own_over(placement, slot, scale, own):
    """Whether one of the Runbook's own windows lies over the slot's number, or over any part of a slot that may hold
    something without one (a gem, gear)."""
    left, top, width, height = slot_box(placement, slot, scale)
    if not slot.open:
        x0, y0, x1, y1 = (value * scale for value in NUMBER_PLACE)
        left, top, width, height = left + x0, top + y0, min(width, x1) - x0, y1 - y0
    return _under((left, top, width, height), own)


def cut_short(picture, placement, stack):
    """Whether something else than the item shows right of the stack's number, where further digits may be hidden."""
    kind = kind_named(stack.slot.name)
    if kind is None or not stack.digits:
        return False
    scale = picture.scale
    size = text_sizes(scale)[0 if size_known(scale) else 1]
    wide = {digit.char: digit.advance / scale for digit in drawn_digits(size)}
    return not number_ends(picture, slot_box(placement, stack.slot, scale), kind,
                           PEN[0] + sum(map(wide.get, stack.digits)) + 1)


def read_stacks(picture, placement, own=()):
    """The reading of the placed tab in `picture` (_reading); where the game's picture is dark or washed out, of it
    stretched to white numbers (brightened). If that leaves something open the picture as it is is read too, and the one
    that reads more stacks, or knows more of their items, counts. An empty tab stays empty: its faint art gives no number
    however bright."""
    stretched = brightened(picture, placement, [slot for slot in placement.tab.slots if slot.read])
    other = _reading(stretched, placement, own)
    if stretched is picture or other.stacks and not (other.unsure or other.unnamed):
        return other
    reading = _reading(picture, placement, own)
    return max(reading, other, key=lambda each: (len(each.stacks), -len(each.unnamed)))


def _reading(picture, placement, own):
    """The reading of every slot of the placed tab in `picture` (its full resolution reads digits best). A slot
    under a tooltip (covered_slots) is not counted: the tooltip hides part of its number and shows numbers of its
    own. Of the text sizes the game may use (text_sizes) the one that reads most numbers counts, checked against the
    other (_agreed). Where most numbers cannot be read (the game's picture is scaled, its digits blurred), the few that
    can are not trusted either, nor are those of a tab that is mostly covered (COVERED_MOST). own: the areas of the
    Runbook's own windows in the picture (pixels): a slot whose number lies under one is covered, whatever was read. So is
    one with something else than its item right of the number (cut_short)."""
    slots = [slot for slot in placement.tab.slots if slot.read]
    covered, hidden = covered_slots(picture, placement, placement.tab.slots)
    hidden = [slot for slot in hidden if slot.read]
    for slot in hidden:
        box = slot_box(placement, slot, picture.scale)
        if item_ground(picture, box) or not bare_ground(picture, box, slot):
            covered.append(slot)
    mostly = len(covered) > COVERED_MOST * sum(slot.read and slot.shown for slot in placement.tab.slots)
    covered += [slot for slot in placement.tab.slots
                if slot not in covered and own and own_over(placement, slot, picture.scale, own)]
    apart = tuple(slot for slot in placement.tab.slots if not slot.read and slot not in covered
                  and item_ground(picture, slot_box(placement, slot, picture.scale)))
    if mostly:
        return StashReading(placement, (), (), tuple([*covered, *(slot for slot in slots if slot not in covered)]), apart)
    slots = [slot for slot in slots if slot not in covered and slot not in hidden]
    known, readings = size_known(picture.scale), []
    for size in text_sizes(picture.scale):
        readings.append([read_stack(picture, slot_box(placement, slot, picture.scale), size) for slot in slots])
        if known and not any(count is None and seen and (digits or not slot.open)
                             for slot, (count, digits, seen) in zip(slots, readings[0])):
            break  # each number read at the size the game writes it in: no other size to try (an uncut gem shows none)
    best = max(readings, key=lambda reading: sum(count is not None for count, _, _ in reading))
    if len(readings) > 1 and not (known and best is readings[0]):
        best = list(map(_agreed, best, readings[1] if best is readings[0] else readings[0]))
    stacks = [Stack(slot, count, digits) for slot, (count, digits, _) in zip(slots, best) if count is not None]
    unsure = [Stack(slot, None, digits) for slot, (count, digits, seen) in zip(slots, best) if count is None and seen]
    if len(unsure) > len(stacks):
        stacks, unsure = [], sorted([*unsure, *(Stack(stack.slot, None, stack.digits) for stack in stacks)],
                                    key=lambda stack: slots.index(stack.slot))
    under = [stack.slot for stack in unsure if own and _under(slot_box(placement, stack.slot, picture.scale), own)]
    unsure = [stack for stack in unsure if stack.slot not in under]
    named = named_stacks(picture, placement, [*stacks, *unsure])
    cut = [stack for stack in named if stack.count is not None and cut_short(picture, placement, stack)]
    return StashReading(placement, tuple(stack for stack in named if stack.count is not None and stack not in cut),
                        tuple(stack for stack in named if stack.count is None),
                        tuple([*covered, *under, *(stack.slot for stack in cut)]), apart)


# --- 3. What it is worth ---------------------------------------------------------------------------------------------


def price_categories(reading):
    """The market categories whose prices the reading needs."""
    categories = {"Currency"}
    for stack in (*reading.stacks, *reading.unsure):
        if stack.slot.name and (key := market_item_key(stack.slot.name)):
            categories.add(key[0])
    return categories


def divine_value(name, snapshots):
    """One piece of `name` in Divine Orbs from {category: snapshot}, None without a price."""
    if name == "Divine Orb":
        return 1.0
    key = market_item_key(name)
    quote = market_quote(snapshots.get(key[0]), *key) if key else None
    return dict(quote.values).get("Divine Orb") if quote else None


def exalted_per_divine(snapshots):
    quote = market_quote(snapshots.get("Currency"), "Currency", "divine orb")
    return dict(quote.values).get("Exalted Orb") if quote else None


def stash_worth(reading, snapshots):
    """The Worth of a reading's stacks at the market prices in {category: snapshot}."""
    worth = Worth(exalted_per_divine=exalted_per_divine(snapshots))
    for stack in reading.stacks:
        each = divine_value(stack.slot.name, snapshots) if stack.slot.name else None
        if each is None:
            worth.unpriced.append(stack)
            continue
        worth.rows.append((stack, each * stack.count))
        worth.total += each * stack.count
    worth.rows.sort(key=lambda row: -row[1])
    worth.complete = reading.complete and not worth.unpriced
    return worth
