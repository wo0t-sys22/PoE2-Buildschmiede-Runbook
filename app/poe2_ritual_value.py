"""What the Ritual window offers, read from the game's picture (Fabi, 25.12.2026).

Fabi: one press of Alt+R in the open Ritual window ("Gaben"/"Favours") shows the prices of its Uniques and Omens. The
Runeshape book's key reads the game's picture once, without numpy or Pillow and without any text, so the game's
language does not matter:

1. Where the window is (find_panel): its grid of 12 x 10 cells stands at a fixed height, and the game's interface scales
   with the screen height (1600 units high). Only its place from left to right is searched: 12 upright lines a cell
   apart. The frame above the grid must look like the window's too (LOOK).
2. What lies where (read_offers): an item's cells have a blue ground, or a red one (occupied). A Unique carries an ornament in its top left and its
   bottom right corner, orange, or grey where the tribute is not enough or the item is already chosen: from corner to
   corner is the item. An Omen takes one cell and has none.
3. Which one it is: the item is scaled down to a few blocks per cell and compared with the client's pictures of all
   Uniques and Omens of its size (poe2_ritual_items.json.gz, tools/import_ritual_items.py), a grey one by its brightness
   alone. What resembles none of them closely stays unknown, an Omen newer than the pictures as well. Items that look alike all count (offer.options): some share
   one picture, and grey Omens of two colours cannot be told apart.
4. What it is worth (offer_price): the market prices of poe.ninja the price check has cached. No Trade search.

Nothing is sent to the game.
"""

from base64 import b85decode
from dataclasses import dataclass
from functools import lru_cache
import gzip
from itertools import accumulate, compress
import json
from math import ceil, floor, sqrt
from operator import add, mul, sub
from pathlib import Path

from poe2_market import market_item_key, market_quote
from poe2_overlay_lookup import search_text
from poe2_stash_value import MIN_HEIGHT, read_stack

ITEM_FILE = Path(__file__).with_name("poe2_ritual_items.json.gz")
COLUMNS, ROWS = 12, 10
# The market category of the Omens.
OMENS = "Ritual"
CELL_UNITS = 78
# The top of the grid's first cells, and its left edge where the inventory is open beside it (units): the window opens
# with it.
GRID_TOP = 395.6
GRID_LEFT = 455
# Blocks a cell's side is scaled down to: every item, and the ones of one cell a second time.
CELL, FINE = 8, 16

# --- Where the window is ---
# The upright lines are looked for in one row of pixels per row of cells, this share of a cell below its top.
LINE_ROW = .28
# How much brighter a line is than the pixels SPREAD units beside it counts at most, so no bright spot passes for one.
SPREAD, LINE_MOST = 1.5, 24
# The 12 lines right of the grid's cells are this bright on the mean at least: 16 to 23 on Fabi's pictures, also scaled to
# 768 lines, 5 in a full window on 1080 lines, whose items hide them. There a place a few cells beside the grid is the
# brightest (13), so in a picture whose brightest place stays below LINE_BRIGHT is no window (his passive tree: 3). Both
# only save looks at the frame, which decides.
LINE_LEAST, LINE_BRIGHT = 4, 7
# So many cells left and right of the brightest place the grid is looked for.
SHIFTS = 4
# The frame above the grid, LOOK_ROWS x LOOK_COLUMNS blocks a quarter of a cell wide and high, without the ones that hold
# the tribute and the game's own frame counter: its brightness must run like the window's.
LOOK_COLUMNS, LOOK_ROWS = 48, 7
LOOK_LEAST = .7
LOOK_FREE = frozenset((row, column) for row in range(1, LOOK_ROWS) for column in range(15, 34))
LOOK = ('2@47i5fBj*3=9nq5EB*~9UmeiBO@atBO@UqAt4_h9~l%95DpCu4-gO%3knDa0tN{bC@L=~5E>{XAsiYR8yzAhDJUf;B_$*!CMO~u'
        '92_4XBPt{mEipDM5D5hX0tE>g7Eo3d7$YzN0RaL60|*Zm3I+!U2L}cQ1qB2H0|Eg70WTyO9dm3I7zhLc0|*KhM}K!i791e}00000'
        '0wP!}5f~d96d@iQ84n&20ssI203I0>A7o@66$l0c2M7odG+<jG8xs=%000001{+5u4<aci7#1ZnFdZiy0ssI202dMvCW4Jl8V3gk'
        '3JMDjARr$f7Y+~t0s;a80}UJ(1q1^F0|W#F1qB2H0|W#E0uc-iDKIoF7Y79i2nY-g5f2az4GIej4Gj(r3=R+w5fBg#4i66y5fBg$'
        '4i63u3<?Pi4-F6t3I_%T')

# --- What lies where ---
# An item's ground is dark blue, or dark red where the character cannot use it (seen in Fabi's inventory): so many of
# the points along a cell's edges show at least this much more blue (red) than of the other colours. On a darker
# picture less is enough, GROUND_SHARE of the most a cell shows; below GROUND_DARK nothing lies there (empty cells: 5).
GROUND_CAST, GROUND_SHARE, GROUND_DARK = 9, .35, 6
GROUND_POINTS = 10
GROUND_LEAST = 6
# How much of its red an orange has more green than blue at least.
ORANGE_GREEN = .3
# The ornament of a Unique's top left corner, ORNAMENT x ORNAMENT blocks over ORNAMENT_SHARE of a cell.
ORNAMENT, ORNAMENT_SHARE = 8, .24
ORNAMENT_LEAST = .62
ORNAMENT_TOP = '^77r@!mpjC|M=R(tg(@2)WnySk&UQDt&V+AU3yYekz9W<9cqj#csg5SI#NzPNG%*HK|V<-M>q)p2N@Xy'
ORNAMENT_BOTTOM = 'C~1><CtLl-J<0F?`NqueH}Am0{r;)#7r=+Kl%dJZ0C0?yFH4EYAZBTzL_l%3k77x#Y+Y!QZDwa`g@uHO'
# Orange where the item can be had: its red over its blue.
ORANGE = 12
# An Omen without its tribute is grey: its red and green nowhere further apart.
GREY_CAST = 8

# --- Which one it is ---
# What an item's ground looks like behind its picture (red, green, blue), and one the character cannot use.
GROUND, RED_GROUND = (2, 2, 29), (44, 0, 1)
# How closely a picture must resemble the client's (1: the same). Fabi's items: .96 and up, the next best .75 at most
# but for Omens of one shape.
MATCH_LEAST = .86
FINE_LEAST = .9
# Two larger Uniques of one shape reach .88 (Redbeak and Bluetongue in grey), the right one .93 even on bad pictures.
LARGE_LEAST = .91
# An Omen in colour looks this much like its own picture, another one of its shape .962 at most: below it is one the
# pictures lack, as after a patch (tools/import_ritual_items.py), and stays unknown. In grey nothing tells them apart.
OMEN_LEAST = .965
# With only one of its ornaments in sight an item must resemble a Unique this closely: a rare weapon's own picture can
# pass for an ornament. Without any it stays unnamed, as some Uniques share a picture with their base.
ONE_LEAST = .93
# Pictures this close to the best one count as well: a part of them may be the same item.
TIE = .012
# Of the items of one cell so many of the best are compared a second time, in FINE blocks.
FINE_PLACES = 8


@dataclass(frozen=True)
class Panel:
    """The grid's first cell in the picture: its top left corner and its side, in pixels."""
    left: float
    top: float
    cell: float
    look: float = 0.0


@dataclass(frozen=True)
class Item:
    """A picture of the client: the names it stands for with their bases, its market ("" for an Omen, the market of
    which its name tells) and its size in cells. `art` and `fine`: its blocks, `named` False for the other things."""
    names: tuple
    bases: tuple
    market: str
    w: int
    h: int
    art: bytes
    fine: bytes = b""

    @property
    def named(self):
        return bool(self.names)


@dataclass(frozen=True)
class Option:
    """One item an offer may be."""
    name: str
    base: str = ""
    market: str = ""


@dataclass(frozen=True)
class Offer:
    """What lies in the window at a cell (column, row) over w x h cells: the items it may be, one as a rule; none where a
    Unique or an Omen was not recognised for sure."""
    column: int
    row: int
    w: int
    h: int
    options: tuple = ()
    unique: bool = False
    grey: bool = False
    count: int = 1
    score: float = 0.0


@dataclass(frozen=True)
class RitualReading:
    """The open window: every Unique and Omen in it, by rows; other things are left out. `blank`: nothing at all was seen
    in it, as in a very dark picture."""
    panel: Panel
    offers: tuple
    blank: bool = False


@lru_cache(maxsize=1)
def items():
    """Every Item the window's are compared with."""
    data = json.loads(gzip.decompress(ITEM_FILE.read_bytes()))
    found = [Item(tuple(row["names"]), tuple(row.get("bases") or ("",) * len(row["names"])), row.get("market", ""),
                  row["w"], row["h"], b85decode(row["art"]), b85decode(row.get("fine", ""))) for row in data["items"]]
    return (*found, *(Item((), (), "", 1, 1, b85decode(art)) for art in data["others"]))


# --- 1. Where the window is ------------------------------------------------------------------------------------------


def shrunk(picture, left, top, width, height, columns, rows, channels=(2, 1, 0)):
    """A part of the picture as columns x rows blocks, one tuple of mean values for each of the channels (blue, green, red
    are 0, 1, 2). The part and its blocks may start between two pixels; on a 4K screen every second row counts."""
    step = max(1, picture.height // 1000)
    stride, pixels = picture.width * 4, picture.pixels
    edges = [left + width * index / columns for index in range(columns + 1)]
    first, last = max(0, floor(edges[0])), min(picture.width, ceil(edges[-1]))
    places = [min(max(edge - first, 0), last - first) for edge in edges]
    whole = [min(int(place), last - first - 1) for place in places]
    parts = [place - at for place, at in zip(places, whole)]
    planes = [[0.0] * (columns * rows) for _ in channels]
    if last - first < columns:
        return planes
    block = height / rows
    for index in range(rows):
        start, end = top + block * index, top + block * (index + 1)
        weights, total = [], 0.0
        for y in range(floor(start / step) * step, ceil(end), step):
            share = min(end, y + step) - max(start, y)
            if share > 0 and 0 <= y < picture.height:
                weights.append((y * stride, share))
                total += share
        if not total:
            continue
        for plane, channel in zip(planes, channels):
            sums = [0.0] * (columns + 1)
            for row, share in weights:
                line = pixels[row + 4 * first + channel:row + 4 * last:4]
                ink = [0, *accumulate(line)]
                sums = [value + share * (ink[at] + part * line[at]) for value, at, part in zip(sums, whole, parts)]
            wide = total * width / columns
            plane[index * columns:(index + 1) * columns] = [(b - a) / wide for a, b in zip(sums, sums[1:])]
    return planes


def level(values):
    """The values less their mean, at length 1: the product of two such lists is how alike they run."""
    mean = sum(values) / len(values)
    values = [value - mean for value in values]
    length = sqrt(sum(map(mul, values, values))) or 1.0
    return [value / length for value in values]


def alike(one, other):
    return sum(map(mul, one, other))


@lru_cache(maxsize=1)
def _look():
    data = b85decode(LOOK)
    keep = [(index // LOOK_COLUMNS, index % LOOK_COLUMNS) not in LOOK_FREE for index in range(len(data))]
    return keep, level(list(compress(data, keep)))


def panel_look(picture, left, top, cell):
    """How much the picture above a grid at this place looks like the frame above the window's grid."""
    block = cell / 4
    plane, = shrunk(picture, left, top - LOOK_ROWS * block, LOOK_COLUMNS * block, LOOK_ROWS * block, LOOK_COLUMNS,
                    LOOK_ROWS, (1,))
    keep, look = _look()
    return alike(look, level(list(compress(plane, keep))))


def _line_places(picture, top, cell):
    """The left edges where 12 upright lines a cell apart shine brightest: the best and the ones some cells beside it,
    the brightest first: [(brightness, left)]."""
    width, stride, pixels = picture.width, picture.width * 4, picture.pixels
    spread = max(1, round(SPREAD * picture.scale))
    total = [0] * (width - 2 * spread)
    for row in range(ROWS):
        y = round(top + (row + LINE_ROW) * cell)
        if y >= picture.height:
            return []
        line = pixels[y * stride + 1:(y + 1) * stride:4]
        strength = map(sub, map(add, line[spread:], line[spread:]), map(add, line, line[2 * spread:]))
        total = list(map(add, total, [-LINE_MOST if value < -LINE_MOST else LINE_MOST if value > LINE_MOST else value
                                      for value in strength]))
    # The line right of the k-th cell stands k cells right of the grid's left line.
    places = width - 2 * spread - ceil(COLUMNS * cell) - 1
    if places < 1:
        return []
    sums = [0] * places
    for column in range(1, COLUMNS + 1):
        sums = list(map(add, sums, total[round(column * cell):]))
    best = max(range(places), key=sums.__getitem__)
    found = []
    # A grid a few cells further left or right shines nearly as bright: the frame above tells which it is.
    for step in range(-SHIFTS, SHIFTS + 1):
        near = round(best + step * cell)
        near = range(max(0, near - 2), min(places, near + 3))
        if near:
            left = max(near, key=sums.__getitem__)
            found.append((sums[left] / (COLUMNS * ROWS), left + spread))
    return sorted(found, reverse=True)


def find_panel(picture):
    """The Panel of the open Ritual window, None where there is none."""
    if picture.height < MIN_HEIGHT:
        return None
    cell, top = CELL_UNITS * picture.scale, GRID_TOP * picture.scale
    # Where it stands as a rule, however full it is; else by its lines, the first one a unit left of the first cell.
    def places():
        yield GRID_LEFT * picture.scale
        lines = _line_places(picture, top, cell)
        if lines and lines[0][0] >= LINE_BRIGHT:
            yield from (line + picture.scale for strength, line in lines if strength >= LINE_LEAST)

    for left in places():
        look = panel_look(picture, left, top, cell)
        if look >= LOOK_LEAST:
            return Panel(left, top, cell, look)
    return None


# --- 2. What lies where ----------------------------------------------------------------------------------------------


def occupied(picture, panel):
    """The cells in which something lies, as the blue or red ground of an item shows along their edges: {(column, row):
    (points with blue ground, with red ground)}."""
    stride, pixels, cell = picture.width * 4, picture.pixels, panel.cell
    along = [(index + .5) / GROUND_POINTS for index in range(GROUND_POINTS)]
    points = [*((.05, at) for at in along), *((.95, at) for at in along), *((at, .05) for at in along),
              *((at, .95) for at in along)]
    points = [(round(x * cell), round(y * cell) * stride) for x, y in points]
    casts = {}
    for row in range(ROWS):
        for column in range(COLUMNS):
            left, start = round(panel.left + column * cell), round(panel.top + row * cell) * stride
            blues, reds = [], []
            for x, y in points:
                at = start + y + 4 * (left + x)
                blue, green, red = pixels[at:at + 3]
                blues.append(blue - max(green, red))
                # Orange, as a Unique's ornaments are, is no red ground.
                reds.append(red - max(green, blue) if green - blue < ORANGE_GREEN * (red - green) else 0)
            casts[column, row] = blues, reds
    least = []
    for colour in (0, 1):
        most = max(sorted(cast[colour])[-GROUND_LEAST] for cast in casts.values())
        least.append(min(GROUND_CAST, GROUND_SHARE * most) if most >= GROUND_DARK else 256)
    found = {}
    for place, cast in casts.items():
        seen = tuple(sum(value >= enough for value in values) for values, enough in zip(cast, least))
        if max(seen) >= GROUND_LEAST:
            found[place] = seen
    return found


@lru_cache(maxsize=1)
def _ornaments():
    return [level(b85decode(text)) for text in (ORNAMENT_TOP, ORNAMENT_BOTTOM)]


def ornament(picture, panel, column, row, bottom=False):
    """(how much the cell's top left or bottom right corner looks like a Unique's ornament, whether it is orange)."""
    side = ORNAMENT_SHARE * panel.cell
    left, top = panel.left + column * panel.cell, panel.top + row * panel.cell
    if bottom:
        left, top = left + panel.cell - side, top + panel.cell - side
    red, blue = shrunk(picture, left, top, side, side, ORNAMENT, ORNAMENT, (2, 0))
    pattern = _ornaments()[bottom]
    cast = [r - b for r, b, bright in zip(red, blue, pattern) if bright > 0]
    return alike(pattern, level(red)), sum(cast) / len(cast) >= ORANGE


@lru_cache(maxsize=1)
def _by_size():
    """{(width, height, whether Uniques): their Items}; the things of one cell without a name stand with the Omens."""
    found = {}
    for item in items():
        found.setdefault((item.w, item.h, bool(item.market)), []).append(item)
    return found


@lru_cache(maxsize=None)
def _kept(columns, rows, blocks, unique):
    """Which blocks of an item count: not a Unique's ornaments, nor an Omen's number."""
    near, wide = ceil(.4 * blocks), columns * blocks
    high = rows * blocks

    def counts(x, y):
        if unique:
            return not (x < near and y < near or x >= wide - near and y >= high - near)
        return not (x < near and y < near)

    return [counts(x, y) for y in range(high) for x in range(wide)]


@lru_cache(maxsize=None)
def _expected(item, fine, grey, red=False):
    """What an item's blocks look like in the window (level): in colour, or grey by its brightness alone; `red`: on the
    ground of an item the character cannot use."""
    blocks = FINE if fine else CELL
    data = item.fine if fine else item.art
    count = len(data) // 4
    planes = [data[channel * count:(channel + 1) * count] for channel in range(4)]
    keep = _kept(item.w, item.h, blocks, bool(item.market))
    open_ground = [(255 - cover) / 255 for cover in planes[3]]
    if grey:
        # The game leaves a grey item's brightness; its ground stays blue and hardly shows in red and green.
        ground = 0 if red else GROUND[1]
        return level([(77 * r + 150 * g + 29 * b) / 256 + ground * free for r, g, b, free, kept
                      in zip(*planes[:3], open_ground, keep) if kept])
    return level([value + ground * free for plane, ground in zip(planes, RED_GROUND if red else GROUND)
                  for value, free, kept in zip(plane, open_ground, keep) if kept])


def _seen(planes, keep, grey, red=False):
    """The window's blocks (red, green, blue) as _expected has them."""
    if grey and red:
        return level(list(compress(planes[1], keep)))  # the red ground does not show in green
    if grey:
        return level(list(compress(map(add, planes[0], planes[1]), keep)))
    return level([value for plane in planes for value in compress(plane, keep)])


class _Window:
    """The picture of one open Ritual window: its cells scaled down as they are asked for."""

    def __init__(self, picture, panel):
        self.picture, self.panel = picture, panel
        self.cells = {}
        self.filled = occupied(picture, panel)

    def cell(self, column, row, blocks):
        key = column, row, blocks
        if key not in self.cells:
            panel = self.panel
            self.cells[key] = shrunk(self.picture, panel.left + column * panel.cell, panel.top + row * panel.cell,
                                     panel.cell, panel.cell, blocks, blocks)
        return self.cells[key]

    def box(self, column, row, w, h, blocks=CELL):
        """The blocks of w x h cells, red, green and blue, by rows."""
        planes = [[], [], []]
        for down in range(h):
            cells = [self.cell(column + right, row + down, blocks) for right in range(w)]
            for index in range(blocks):
                for plane, channel in zip(planes, range(3)):
                    for cell in cells:
                        plane += cell[channel][index * blocks:(index + 1) * blocks]
        return planes

    def fits(self, column, row, w, h):
        """Whether an item of w x h cells may lie there: inside the grid, on cells with something in them."""
        if column + w > COLUMNS or row + h > ROWS or column < 0 or row < 0:
            return False
        cells = [(column + right, row + down) for right in range(w) for down in range(h)]
        return 2 * sum(cell in self.filled for cell in cells) >= len(cells)

    def grounds(self, column, row, w, h):
        """The grounds the item in the box may have: (False,) blue, (True,) red; both where its own colours leave it
        open."""
        seen = [self.filled.get((column + right, row + down), (0, 0)) for right in range(w) for down in range(h)]
        blue, red = (sum(points) for points in zip(*seen))
        return (False,) if blue > 2 * red else (True,) if red > 2 * blue else (False, True)

    def match(self, column, row, w, h, unique, grey):
        """(score, Items) of what lies in the box: the best pictures of its size, several where they are as good; Items
        None where it is an Omen, but not surely one of them."""
        return max((self.match_on(red, column, row, w, h, unique, grey) for red in self.grounds(column, row, w, h)),
                   key=lambda found: (bool(found[1]), found[0]))

    def match_on(self, red, column, row, w, h, unique, grey):
        """match on one of the two grounds."""
        rows = _by_size().get((w, h, unique), ())
        if not rows:
            return 0.0, ()
        seen = _seen(self.box(column, row, w, h), _kept(w, h, CELL, unique), grey, red)
        ranked = sorted(((alike(_expected(item, False, grey, red), seen), index) for index, item in enumerate(rows)),
                        reverse=True)
        ranked = [(score, rows[index]) for score, index in ranked]
        if ranked[0][0] < (MATCH_LEAST if w == h == 1 else LARGE_LEAST) or not ranked[0][1].named:
            return ranked[0][0], ()
        if w == h == 1:
            seen = _seen(self.box(column, row, 1, 1, FINE), _kept(1, 1, FINE, unique), grey, red)
            near = [item for _, item in ranked[:FINE_PLACES] if item.named]
            ranked = sorted(((alike(_expected(item, True, grey, red), seen), index) for index, item in enumerate(near)),
                            reverse=True)
            ranked = [(score, near[index]) for score, index in ranked]
            if ranked[0][0] < FINE_LEAST:
                return ranked[0][0], ()
            if not unique and not grey and ranked[0][0] < OMEN_LEAST:
                return ranked[0][0], None
        best = ranked[0][0]
        return best, tuple(item for score, item in ranked if score >= best - TIE)


def read_offers(picture, panel):
    """The Offers of the open window, by rows. First the Uniques from corner to corner, then those of which only one
    corner shows, then the Omens in the cells left over."""
    window = _Window(picture, panel)
    sizes = sorted({(w, h) for w, h, unique in _by_size() if unique})
    tops, bottoms, orange = {}, {}, {}
    for cell in window.filled:
        for corners, bottom in ((tops, False), (bottoms, True)):
            strength, colour = ornament(picture, panel, *cell, bottom)
            if strength >= ORNAMENT_LEAST:
                corners[cell] = strength
                orange[cell, bottom] = colour
    offers, taken = [], set()

    def settle(boxes, least=MATCH_LEAST):
        """Takes the best matches of the boxes, none over another."""
        found = []
        for column, row, w, h, colour in boxes:
            cells = {(column + right, row + down) for right in range(w) for down in range(h)}
            if cells & taken or not window.fits(column, row, w, h):
                continue
            score, matches = window.match(column, row, w, h, True, not colour)
            if matches and score >= least:
                found.append((score, column, row, w, h, colour, matches, cells))
        for score, column, row, w, h, colour, matches, cells in sorted(found, key=lambda each: -each[0]):
            if not cells & taken:
                taken.update(cells)
                offers.append(Offer(column, row, w, h, _options(matches), True, not colour, 1, score))

    pairs = [(column, row, right - column + 1, low - row + 1, orange[(column, row), False])
             for column, row in tops for right, low in bottoms if (right - column + 1, low - row + 1) in sizes]
    settle(pairs)
    # Art lies over one of the corners: every size from the other one.
    settle([(column, row, w, h, orange[(column, row), False]) for column, row in tops for w, h in sizes]
           + [(right - w + 1, low - h + 1, w, h, orange[(right, low), True])
              for right, low in bottoms for w, h in sizes], ONE_LEAST)
    # A Unique that resembles none closely: from corner to corner, the clearest corners first, then the smallest box.
    def clearness(box):
        column, row, w, h, _ = box
        return -round(tops[column, row] + bottoms[column + w - 1, row + h - 1], 1), w * h

    for column, row, w, h, colour in sorted(pairs, key=clearness):
        cells = {(column + right, row + down) for right in range(w) for down in range(h)}
        if not cells & taken and window.fits(column, row, w, h):
            taken.update(cells)
            offers.append(Offer(column, row, w, h, (), True, not colour))
    for column, row in window.filled.keys() - taken:
        planes = window.box(column, row, 1, 1)
        kept = _kept(1, 1, CELL, False)
        grey = max(abs(r - g) for r, g, keep in zip(planes[0], planes[1], kept) if keep) < GREY_CAST
        score, matches = window.match(column, row, 1, 1, False, grey)
        if matches or matches is None:
            count, _, _ = read_stack(picture, (panel.left + column * panel.cell, panel.top + row * panel.cell,
                                               panel.cell, panel.cell))
            offers.append(Offer(column, row, 1, 1, _options(matches or ()), False, grey, count or 1, score))
    return tuple(sorted(offers, key=lambda offer: (offer.row, offer.column)))


def _options(matches):
    found = []
    for item in matches:
        for name, base in zip(item.names, item.bases):
            option = Option(name, base, item.market)
            if option not in found:
                found.append(option)
    return tuple(found)


def read_window(picture, panel):
    """The RitualReading of the window found there."""
    offers = read_offers(picture, panel)
    return RitualReading(panel, offers, not offers and not occupied(picture, panel))


def read_ritual(picture):
    """The RitualReading of the picture, None where no Ritual window is open in it."""
    panel = find_panel(picture)
    return None if panel is None else read_window(picture, panel)


# --- 3. What it is worth ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OfferPrice:
    """What an offer is worth: the MarketQuotes of its cheapest and its dearest option (the same one as a rule), and
    whether an option has no price."""
    low: object
    high: object
    open: bool = False


def option_key(option):
    """(market, search key, base) of an option for market_quote; base None for an Omen."""
    if option.market:
        return option.market, search_text(option.name), option.base
    # An Omen the Runbook's catalogue lacks (Omen of Recombination) is asked for where the market lists Omens.
    return *(market_item_key(option.name) or (OMENS, search_text(option.name))), None


def price_categories(reading):
    """The market categories whose prices the reading needs."""
    return {"Currency", *(option_key(option)[0] for offer in reading.offers for option in offer.options)}


@lru_cache(maxsize=1)
def _many_bases():
    """The Uniques of several bases (Grand Spectrum): a price of another base is not theirs."""
    bases = {}
    for item in items():
        for name, base in zip(item.names, item.bases):
            bases.setdefault(name, set()).add(base)
    return frozenset(name for name, found in bases.items() if len(found) > 1)


def option_quote(option, snapshots):
    """The option's MarketQuote, None without a price. The market lists a Unique by its base too: where it has none of
    the Runbook's (a base renamed), the one most listed counts, unless the Unique comes on several bases."""
    category, name, base = option_key(option)
    snapshot = snapshots.get(category)
    quote = market_quote(snapshot, category, name, base)
    if quote is None and base and option.name not in _many_bases():
        quote = market_quote(snapshot, category, name, "")
    return quote


def in_divines(quote):
    return dict(quote.values).get("Divine Orb", 0.0)


def offer_price(offer, snapshots):
    """The OfferPrice of one piece, None where no option has a price."""
    quotes = [option_quote(option, snapshots) for option in offer.options]
    priced = sorted((quote for quote in quotes if quote is not None), key=in_divines)
    return OfferPrice(priced[0], priced[-1], len(priced) < len(quotes)) if priced else None


def best_offer(offers, prices):
    """The index of the offer worth the most for sure (its cheapest option counts), None without a price."""
    worth = {index: in_divines(price.low) * offers[index].count for index, price in prices.items()
             if price is not None and offers[index].options}
    return max(worth, key=worth.get, default=None)
