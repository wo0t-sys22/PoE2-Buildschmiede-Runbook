"""The own Atlas tree read from pictures of the game's open tree (Fabi, 18.12.2026: "den ganzen Atlas-Tree mit 2
Screenshots abfotografieren").

An allocated node glows gold, a node a free point could take is flat orange, every other node's frame is grey stone. A
picture is read in five steps, without numpy or Pillow:

1. Gold pixels, many at a time in whole-number arithmetic (`gold_mask`).
2. Closed gold rings give the centres of some allocated or offered nodes (`rings`).
3. The game draws the tree at one size, PITCH pixels per tree unit and pixel of screen height. One ring laid on one
   node therefore says where the whole tree would lie. A place counts only when the frames of the other nodes stand
   where the tree has them (`_placed`): at the right place nearly all do, anywhere else at most one in ten. So a scene
   without a tree is not read as one, and a node under a window is not judged at all.
4. A node's frame says its state: colour tells gold from stone, evenness tells the flat orange of an offered node from
   the glow of an allocated one, both compared within the picture (`_states`).
5. An allocated choice node shows the number of its option, compared with the node's icon under every number it can
   have (`DigitReader`, digits from the client). A number that is not clear leaves the option open.

A tree whose allocated nodes do not hang together is not taken (`Look.reason` "stray"). The Atlas tree is taller than
the screen: pictures of its upper and lower part are merged, each node judged by the picture that shows it farthest
from its edge, the newest where they show it alike. The game's counter (24/35) is the check: points gained, so the
spent ones and the free ones. In a picture lit so strongly that the frames run into white (HDR), an offered node can
look like an allocated one, and the counter fits all the same: `Look.clipped` measures it, and the reading says so.
"""

from __future__ import annotations

import base64
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
import json
import math
from operator import mul
from pathlib import Path
import re
import time
import zlib

# A capture is scaled to this height before reading: the game's interface scales with the screen height, so nodes,
# rings and digits come out the same size at every resolution (the size of Fabi's 4K pictures halved).
READ_HEIGHT = 1080
# Pixels per tree unit and pixel of picture height, the same in every picture of the game's tree (0.6072 at 2160).
PITCH = .6072 / 2160
# Tree sizes tried when the known one fits nowhere, as shares of it: should the game ever zoom the tree.
ZOOM = (.45, 2.2)
# A node's frame in tree units: inner radius, middle of the frame, just outside it, and the frame's part that shows
# the node's state (measured on the four pictures of 18.12.2026).
RING = {"small": 23.5, "notable": 39.0, "choice": 62.5, "start": 27.0}
MIDDLE = {"small": 34.5, "notable": 53.0, "choice": 79.0, "start": 40.0}
OUTSIDE = {"small": 50.0, "notable": 78.0, "choice": 109.0, "start": 58.0}
BAND = {"small": (28.0, 40.0), "notable": (43.0, 62.0), "choice": (66.0, 98.0), "start": (33.0, 47.0)}
ANGLES = tuple((math.cos(step * math.pi / 12), math.sin(step * math.pi / 12)) for step in range(24))
# A frame stands at a node when so many of the 24 directions are brighter on the frame than outside it.
FRAMED = .7
# A tree lies at a place when so many nodes, and this share of all the picture has room for, show their frame there.
MIN_FRAMED = 8
FRAMED_SHARE = .5
COVERED_SHARE = .25  # so many frames, but less than FRAMED_SHARE: a tree with a window over it
# The share of a golden frame's pixels cut off at white: at most .02 in the game's own picture, .06 to .11 at one and a
# half times the light, .14 to .19 at twice. Just above that the first offered node counted as allocated (12 pictures).
CLIPPED = .13
WHITE = 252  # red and green from here on are cut off
# So far from the picture's edge, in pixels at READ_HEIGHT, a frame is whole: two pictures that show it differently show
# two trees.
CLEAR_MARGIN = 10
CHUNK = 1 << 18  # pixels per step of the gold mask
DIGITS_PATH = Path(__file__).with_name("poe2_atlas_digits.json")


@dataclass
class Picture:
    """Pixels as the game showed them: channels 3 is RGB, 4 is BGRA (Windows' screen captures)."""
    width: int
    height: int
    pixels: bytes
    channels: int = 3


@dataclass
class Reading:
    """What one picture shows of one sub-tree. seen: node -> (allocated, margin in pixels to the picture's edge), only
    for nodes whose frame the picture shows."""
    subtree: str
    seen: dict
    options: dict = field(default_factory=dict)  # choice node -> option index from 1, None when unreadable
    scale: float = 0.0
    matches: int = 0  # gold rings that lie on a node
    offered: set = field(default_factory=set)  # nodes a free point could take
    origin: tuple = (0.0, 0.0)  # where the tree's (0, 0) lies in the picture
    hidden: set = field(default_factory=set)  # nodes inside the picture whose frame it does not show: covered
    bright: bool = False  # the frames run into white: offered and allocated may be mixed up


@dataclass
class Look:
    """One picture looked at: its reading, or why there is none, with the numbers for the log.

    reason: "" with a reading, "gold" (no closed gold ring: no allocated node in the picture), "tree" (gold rings, but
    no tree fits them), "covered" (a tree under a window), "stray" (its allocated nodes do not hang together), "bright"
    (the same, in a picture whose frames run into white)."""
    reading: Reading | None = None
    reason: str = ""
    width: int = 0
    height: int = 0
    rings: int = 0
    subtree: str = ""
    scale: float = 0.0
    framed: int = 0  # nodes with their frame at the best place, of `room` the picture has room for
    room: int = 0
    stray: int = 0
    black: int = 0  # the picture's dark level: raised in a pale (HDR) picture
    clipped: float = 0.0  # the share of the golden frames cut off at white (HDR on a screen capture)
    seconds: float = 0.0

    def to_dict(self):
        data = dict(self.__dict__)
        reading = self.reading
        if reading is not None:
            data["reading"] = dict(reading.__dict__, offered=sorted(reading.offered), hidden=sorted(reading.hidden))
        return data

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        if data.get("reading") is not None:
            reading = Reading(**data["reading"])
            reading.seen = {ident: tuple(value) for ident, value in reading.seen.items()}
            reading.offered, reading.hidden = set(reading.offered), set(reading.hidden)
            reading.origin = tuple(reading.origin)
            data["reading"] = reading
        return cls(**data)


@dataclass
class Import:
    """The merged readings of one sub-tree: the allocated nodes (without its start), picked options and the nodes
    no picture showed."""
    subtree: str
    nodes: set
    choices: dict
    unread: set
    unseen: set
    offered: set = field(default_factory=set)
    bright: bool = False  # read from a picture whose frames run into white
    # Of the last picture only, which changes with every scroll and says nothing new about the tree.
    hidden: set = field(default_factory=set, compare=False)  # the unseen nodes it had room for: something covers them
    whole: bool = field(default=False, compare=False)  # it had room for the whole tree: scrolling shows nothing more

    @property
    def points(self):
        return len(self.nodes)


# Pixels -------------------------------------------------------------------------------------------------------------
def scaled(picture, height=READ_HEIGHT):
    """The picture at the reading height (nearest pixel); smaller pictures stay as they are."""
    if picture.height <= height:
        return picture
    factor = picture.height / height
    width = max(1, round(picture.width / factor))
    step, data = picture.channels, picture.pixels
    columns = [min(picture.width - 1, int((x + .5) * factor)) for x in range(width)]
    line = width * step
    out = bytearray(height * line)
    for y in range(height):
        begin = min(picture.height - 1, int((y + .5) * factor)) * picture.width * step
        for channel in range(step):
            row = data[begin + channel:begin + picture.width * step:step]
            out[y * line + channel:(y + 1) * line:step] = bytes([row[x] for x in columns])
    return Picture(width, height, bytes(out), step)


def planes(picture):
    """(red, green, blue, dark level) of the picture, one byte per pixel each. A pale picture (a raised dark level, as
    HDR gives one) is stretched back to black."""
    data, step = picture.pixels, picture.channels
    red, blue = (2, 0) if step == 4 else (0, 2)
    channels, dark = [], 0
    for channel in (red, 1, blue):
        plane = data[channel::step]
        sample = sorted(plane[::max(1, len(plane) // 5000)])
        black = sample[len(sample) // 100] if sample else 0
        if 12 <= black < 200:
            dark = max(dark, black)
            plane = plane.translate(bytes(max(0, round((value - black) * 255 / (255 - black)))
                                          for value in range(256)))
        channels.append(plane)
    return (*channels, dark)


def _wide(plane):
    """The bytes as one whole number with 16 bits for each: a sum or comparison of all of them is one step."""
    wide = bytearray(2 * len(plane))
    wide[::2] = plane
    return int.from_bytes(wide, "little")


def gold_mask(red, green, blue, pale=False):
    """One byte per pixel, 1 for the deep gold of frames and lit lines, not the grey stone or the pale lines: saturated,
    hue 15° to 50°. pale: for a picture with washed-out colours, where stone has almost none."""
    out = []
    for begin in range(0, len(red), CHUNK):
        r, g, b = (_wide(plane[begin:begin + CHUNK]) for plane in (red, green, blue))
        count = min(CHUNK, len(red) - begin)
        ones = int.from_bytes(b"\1\0" * count, "little")
        top = ones << 15

        def reaches(first, second):
            # The top bit of every 16 stays set where first >= second; both stay below it.
            return ((first | top) - second) & top

        found = reaches(r, 70 * ones) & reaches(r, g + ones) & reaches(g, b)
        found &= reaches(4 * g, r + 3 * b) & reaches(5 * r + b, 6 * g)
        found &= reaches(4 * r, 5 * b) if pale else reaches(r, 2 * b + ones)
        out.append((found >> 15).to_bytes(2 * count, "little")[::2])
    return b"".join(out)


# Rings --------------------------------------------------------------------------------------------------------------
def _dilated(width, height, mask):
    """The mask grown by one pixel to every side."""
    size = width * height
    value = int.from_bytes(mask, "little")
    value |= value << 8 | value >> 8
    value |= value << 8 * width | value >> 8 * width
    return (value & ((1 << 8 * size) - 1)).to_bytes(size, "little")


_GAPS = re.compile(rb"\0+")


def _holes(width, height, mask, longest):
    """(left, top, right, bottom) of every patch without gold that gold encloses, at most `longest` wide. The gaps of
    each row join those of the row above; a patch that meets a longer gap or the picture's edge is open."""
    parent, boxes, is_open = [], [], []

    def root(label):
        while parent[label] != label:
            parent[label] = parent[parent[label]]
            label = parent[label]
        return label

    above = []
    empty = bytes(width)
    for y in range(height):
        row = mask[y * width:(y + 1) * width]
        gaps = []
        edge = y == 0 or y == height - 1
        if row == empty:
            gaps.append((0, width, -1))
        else:
            for match in _GAPS.finditer(row):
                left, right = match.span()
                if edge or left == 0 or right == width or right - left > longest:
                    gaps.append((left, right, -1))
                else:
                    gaps.append((left, right, len(parent)))
                    parent.append(len(parent))
                    boxes.append([left, y, right - 1, y])
                    is_open.append(False)
        index, count = 0, len(above)
        for left, right, label in gaps:
            while index < count and above[index][1] <= left:
                index += 1
            at = index
            while at < count and above[at][0] < right:
                other = above[at][2]
                at += 1
                if label < 0:
                    if other >= 0:
                        is_open[root(other)] = True
                elif other < 0:
                    is_open[root(label)] = True
                else:
                    first, second = sorted((root(label), root(other)))
                    if first != second:
                        parent[second] = first
                        is_open[first] |= is_open[second]
                        box, more = boxes[first], boxes[second]
                        box[0], box[1] = min(box[0], more[0]), min(box[1], more[1])
                        box[2], box[3] = max(box[2], more[2]), max(box[3], more[3])
        above = gaps
    return [tuple(box) for label, box in enumerate(boxes) if parent[label] == label and not is_open[label]]


def rings(width, height, gold):
    """(x, y, inner radius) of the closed gold rings: centres of allocated nodes and some of the picture's chrome."""
    mask = _dilated(width, height, gold)
    found = []
    for left, top, right, bottom in _holes(width, height, mask, round(2 * ZOOM[1] * RING["choice"] * PITCH * height)):
        w, h = right - left + 1, bottom - top + 1
        if w < 5 or h < 5 or not .75 <= w / h <= 1.33:
            continue
        radius = (w + h) / 4
        x, y = (left + right) / 2, (top + bottom) / 2
        hits = 0
        for step in range(32):
            angle = step * math.pi / 16
            for extra in (1, 2, 3):
                px, py = round(x + (radius + extra) * math.cos(angle)), round(y + (radius + extra) * math.sin(angle))
                if 0 <= px < width and 0 <= py < height and mask[py * width + px]:
                    hits += 1
                    break
        if hits >= 23:
            found.append((x, y, radius))
    return found


# Placing the tree ---------------------------------------------------------------------------------------------------
class _Grid:
    """The picture's green plane and the pixels to look at around a node of each kind, for one size of the tree."""

    def __init__(self, width, height, green, scale):
        self.width, self.height, self.green, self.scale = width, height, green, scale
        self.reach = {kind: math.ceil(radius * scale) + 2 for kind, radius in OUTSIDE.items()}
        self.spots = {kind: [(self._at(MIDDLE[kind] * scale - .7, cos, sin),
                              self._at(MIDDLE[kind] * scale + .7, cos, sin),
                              self._at(OUTSIDE[kind] * scale, cos, sin)) for cos, sin in ANGLES] for kind in OUTSIDE}

    def _at(self, radius, cos, sin):
        return round(radius * sin) * self.width + round(radius * cos)

    def band(self, kind):
        """The offsets of the pixels of a node's frame that show its state."""
        inner, outer = (radius * self.scale for radius in BAND[kind])
        steps = max(1, round(outer - inner))
        return [self._at(inner + (outer - inner) * step / steps, cos, sin)
                for step in range(steps + 1) for cos, sin in ANGLES]

    def room(self, kind, x, y):
        reach = self.reach[kind]
        return reach <= x < self.width - reach and reach <= y < self.height - reach

    def framed(self, kind, x, y):
        """The share of directions in which a frame, brighter than what lies outside it, stands around (x, y)."""
        green, centre = self.green, round(y) * self.width + round(x)
        return sum((green[centre + a] + green[centre + b]) * 5 > green[centre + out] * 14 + 60
                   for a, b, out in self.spots[kind]) / len(ANGLES)


def _placed(grid, points, dx, dy, enough=0.0):
    """(nodes with a frame, number of nodes the picture has room for) with the tree at (dx, dy). enough: stop once the
    first nodes show that no tree lies there."""
    scale = grid.scale
    framed, room = [], 0
    for ident, (kind, tx, ty) in points.items():
        x, y = scale * tx + dx, scale * ty + dy
        if kind == "start" or not grid.room(kind, x, y):
            continue
        room += 1
        if grid.framed(kind, x, y) >= FRAMED:
            framed.append(ident)
        elif room >= 6 and len(framed) < room * enough:
            break
    return framed, room


def _in_picture(tree, grid, subtree, dx, dy):
    """The nodes the picture has room for with the tree at (dx, dy), without the start: what `_placed` counts."""
    return {ident for ident in tree.members(subtree) if (node := tree.nodes[ident])["kind"] != "start"
            and grid.room(node["kind"], grid.scale * node["x"] + dx, grid.scale * node["y"] + dy)}


def _votes(points, found, scale):
    """[(rings that agree, dx, dy)] for the tree at this size, most agreed first: a ring laid on a node of its size."""
    cells, places = defaultdict(set), []
    for index, (x, y, radius) in enumerate(found):
        for kind, tx, ty in points.values():
            if abs(radius - RING[kind] * scale) <= max(1.6, .1 * RING[kind] * scale):
                dx, dy = x - scale * tx, y - scale * ty
                places.append((dx, dy))
                cells[round(dx / 5), round(dy / 5)].add(index)
    ranked = {}
    for dx, dy in places:
        column, row = round(dx / 5), round(dy / 5)
        if (column, row) not in ranked:
            near = set()
            for a in (column - 1, column, column + 1):
                for b in (row - 1, row, row + 1):
                    near |= cells.get((a, b), set())
            ranked[column, row] = (len(near), dx, dy)
    return sorted(ranked.values(), reverse=True)


def _refined(points, found, scale, dx, dy):
    """(scale, dx, dy, matched rings): the place moved onto the rings that lie on a node there, by least squares. The
    second round sees the rings a size slightly off kept out of the first."""
    count = 0
    for _ in range(2):
        pairs = []
        for x, y, radius in found:
            for kind, tx, ty in points.values():
                if (abs(scale * tx + dx - x) < 5 and abs(scale * ty + dy - y) < 5
                        and abs(radius - RING[kind] * scale) <= max(2.5, .2 * RING[kind] * scale)):
                    pairs.append((tx, ty, x, y))
                    break
        if not pairs:
            break
        count = len(pairs)
        ax, ay, bx, by = (sum(pair[part] for pair in pairs) / count for part in range(4))
        spread = sum((pair[0] - ax) ** 2 + (pair[1] - ay) ** 2 for pair in pairs)
        if count >= 4 and spread > 0:
            better = sum((pair[0] - ax) * (pair[2] - bx) + (pair[1] - ay) * (pair[3] - by) for pair in pairs) / spread
            if .97 <= better / scale <= 1.03:
                scale = better
        dx, dy = bx - scale * ax, by - scale * ay
    return scale, dx, dy, count


def _sizes(points, found, pitch):
    """Other sizes of the tree that pairs of rings agree on, should the game zoom it: the likeliest few."""
    kinds = list(points.values())
    votes = Counter()
    use = found[:24]
    for first, (x1, y1, r1) in enumerate(use):
        for x2, y2, r2 in use[first + 1:]:
            length = math.hypot(x2 - x1, y2 - y1)
            if length < 30:
                continue
            for kind, ax, ay in kinds:
                size = r1 / RING[kind]
                if not ZOOM[0] <= size / pitch <= ZOOM[1]:
                    continue
                bx, by = ax + (x2 - x1) / size, ay + (y2 - y1) / size
                for other, tx, ty in kinds:
                    if abs(tx - bx) < 25 and abs(ty - by) < 25 and abs(r2 / RING[other] / size - 1) < .15:
                        real = length / max(1.0, math.hypot(tx - ax, ty - ay))
                        votes[round(math.log(real / pitch) * 60)] += 1
    return [pitch * math.exp(step / 60) for step, count in votes.most_common(3) if count >= 4]


def place(tree, width, height, green, found, subtrees=None):
    """((subtree, grid, dx, dy, matched rings, framed nodes, room), whether a tree lies there): the place whose node
    frames stand where the tree has them, or the one that came nearest. (None, False) without any."""
    pitch = PITCH * height
    points = {name: {ident: (tree.nodes[ident]["kind"], tree.nodes[ident]["x"], tree.nodes[ident]["y"])
                     for ident in tree.members(name)} for name in subtrees or tree.trees}
    best = near = None
    for known in (True, False):
        for name, nodes in points.items():
            for size in (pitch,) if known else _sizes(nodes, found, pitch) if len(found) >= 5 else ():
                grid = _Grid(width, height, green, size)
                ranked = _votes(nodes, found, size)
                for votes, dx, dy in ranked[:400]:
                    # Where rings agree on a place, the many places of a single ring need no look.
                    if votes < ranked[0][0] / 3:
                        break
                    # Several rings on one place are worth the whole count: a window may cover the first nodes.
                    if len(_placed(grid, nodes, dx, dy, .34 if votes < 4 else 0)[0]) < 3:
                        continue
                    scale, dx, dy, matches = _refined(nodes, found, size, dx, dy)
                    fitted = _Grid(width, height, green, scale)
                    framed, room = _placed(fitted, nodes, dx, dy)
                    result = name, fitted, dx, dy, matches, framed, room
                    if near is None or len(framed) > len(near[5]):
                        near = result
                    if len(framed) < MIN_FRAMED or len(framed) < FRAMED_SHARE * room:
                        continue
                    if best is None or _rank(tree, result) > _rank(tree, best):
                        best = result
                    if len(framed) >= .8 * room:
                        break  # this sub-tree lies here; another one may lie beside it
        if best is not None:
            return best, True
    return near, False


def _rank(tree, placed):
    """Which of two places wins: the one that shows clearly more of its frames, then the one nearer to the picture's
    middle (two trees side by side)."""
    _, grid, dx, _, _, framed, room = placed
    middle = sum(tree.nodes[ident]["x"] for ident in framed) / max(1, len(framed)) * grid.scale + dx
    return round(4 * len(framed) / max(1, room)), -abs(middle - grid.width / 2)


# The nodes' states --------------------------------------------------------------------------------------------------
def _split(values, usual, smallest):
    """The middle of the widest gap in the values when it parts them clearly, otherwise the usual limit."""
    values = sorted(values)
    width, middle = max(((b - a, (a + b) / 2) for a, b in zip(values, values[1:])), default=(0, usual))
    return middle if width >= smallest and width >= .4 * (values[-1] - values[0]) else usual


def _states(tree, grid, red, blue, dx, dy, idents):
    """(node -> 0 stone, 1 offered to a free point, 2 allocated, from its frame's colour and evenness; the share of the
    golden frames cut off at white)."""
    green, scale = grid.green, grid.scale
    bands = {kind: grid.band(kind) for kind in BAND}
    spots, warmth, cut = {}, {}, {}
    for ident in idents:
        node = tree.nodes[ident]
        centre = round(scale * node["y"] + dy) * grid.width + round(scale * node["x"] + dx)
        spots[ident] = [centre + offset for offset in bands[node["kind"]]]
        ratios = sorted(max(red[spot], 8) / max(blue[spot], 8) for spot in spots[ident])
        warmth[ident] = math.log(ratios[len(ratios) // 2])
        cut[ident] = sum(red[spot] >= WHITE and green[spot] >= WHITE for spot in spots[ident]) / len(ratios)
    # Red over blue on gold is about twice that on stone, however pale or tinted the picture is.
    limit = _split(warmth.values(), .48, .12)
    gold = [ident for ident in idents if warmth[ident] > limit]
    # The third of the frames with the most white: one or two may lie under the mouse or a flash of the game. Every
    # frame is asked: at ten times the light the gold itself is white and counts as stone.
    white = sorted((share for share in cut.values() if share > .02), reverse=True)[:3]
    clipped = white[-1] if len(white) > 1 else 0.0
    # Blue is the last of gold's colours to run into white: it still tells the two apart there.
    shown = blue if clipped >= CLIPPED else green
    evenness, bright = {}, {}
    for ident in gold:
        levels = sorted(shown[spot] for spot in spots[ident])
        bright[ident] = max(8, levels[int(len(levels) * .95)])
        evenness[ident] = levels[len(levels) // 5] / bright[ident]
    # An allocated node's glow runs from near white to dark brown (dark end over bright end .23 to .46), an offered
    # one's orange is one colour (.60 to .85) and only about half as bright.
    glow = sorted(bright[ident] for ident in gold if evenness[ident] < .5)
    glow = glow[len(glow) // 2] if glow else 0
    offered = {ident for ident in gold if evenness[ident] * max(1.0, glow / bright[ident]) > (.75 if glow else .5)}
    return ({ident: 1 if ident in offered else 2 if warmth[ident] > limit else 0 for ident in idents},
            round(clipped, 2))


def stray(tree, subtree, seen, allocated):
    """The allocated nodes that hang on nothing: no way over allocated nodes to the start or to a node the picture does
    not show. The game allocates only what is connected, so a stray node says the picture was read wrong."""
    start = tree.starts[subtree]
    members = set(tree.members(subtree))
    left, lost = set(allocated) - {start}, set()
    while left:
        group, queue, held = set(), [left.pop()], False
        while queue:
            ident = queue.pop()
            group.add(ident)
            for other in tree.links[ident]:
                if other == start or other in members and other not in seen:
                    held = True
                elif other in left:
                    left.discard(other)
                    queue.append(other)
        if not held:
            lost |= group
    return lost


# Reading a picture --------------------------------------------------------------------------------------------------
def look_at(tree, picture, subtrees=None):
    """A Look at one picture: the Reading of the sub-tree it shows, or why there is none."""
    started = time.perf_counter()
    picture = scaled(picture)
    width, height = picture.width, picture.height
    red, green, blue, black = planes(picture)
    look = Look(width=width, height=height, black=black)
    placed, fits = None, False
    for pale in (False, True):
        found = rings(width, height, gold_mask(red, green, blue, pale))
        look.rings = max(look.rings, len(found))
        other, fits = place(tree, width, height, green, found, subtrees) if found else (None, False)
        if fits or placed is None:
            placed = other
        if fits:
            break
    if placed is not None:
        subtree, grid, dx, dy, matches, framed, room = placed
        look.subtree, look.scale, look.framed, look.room = subtree, round(grid.scale, 4), len(framed), room
    if not fits:
        covered = look.framed >= MIN_FRAMED and look.framed >= COVERED_SHARE * look.room
        look.reason = "covered" if covered else "tree" if look.rings else "gold"
    else:
        states, look.clipped = _states(tree, grid, red, blue, dx, dy, framed)
        bright = look.clipped >= CLIPPED
        reading = Reading(subtree, {}, scale=grid.scale, matches=matches, origin=(dx, dy), bright=bright)
        reading.hidden = _in_picture(tree, grid, subtree, dx, dy) - set(framed)
        digits = DigitReader(tree, width, height, (red, green, blue), grid.scale)
        for ident in framed:
            node, state = tree.nodes[ident], states[ident]
            x, y = grid.scale * node["x"] + dx, grid.scale * node["y"] + dy
            margin = min(x, y, width - 1 - x, height - 1 - y) - grid.reach[node["kind"]]
            reading.seen[ident] = (state == 2, round(margin, 1))
            if state == 1:
                reading.offered.add(ident)
            elif state == 2 and node.get("choices"):
                reading.options[ident] = digits.read(ident, x, y)
        lost = stray(tree, subtree, reading.seen, {ident for ident, state in states.items() if state == 2})
        look.stray = len(lost)
        if lost:
            look.reason = "bright" if bright else "stray"
        else:
            look.reading = reading
    look.seconds = round(time.perf_counter() - started, 2)
    return look


def read_picture(tree, picture, subtrees=None):
    """The Reading of a picture, None when it shows no tree surely."""
    return look_at(tree, picture, subtrees).reading


def merge(tree, readings):
    """One Import from the readings of the same sub-tree, oldest first; None without readings. Each node counts as the
    picture shows it farthest from its edge, so a node cut by one picture's edge or the game's title comes from the
    other; of two that show it alike, the newer one counts."""
    readings = [reading for reading in readings if reading is not None]
    if not readings:
        return None
    subtree = Counter(reading.subtree for reading in readings).most_common(1)[0][0]
    readings = [reading for reading in readings if reading.subtree == subtree]
    best = {}  # node -> the reading that counts for it
    for reading in readings:
        for ident, (_, margin) in reading.seen.items():
            if ident not in best or margin >= best[ident].seen[ident][1]:
                best[ident] = reading
    start = tree.starts[subtree]
    nodes = {ident for ident, reading in best.items() if reading.seen[ident][0] and ident != start}
    choices, unread = {}, set()
    for ident in nodes:
        options = tree.nodes[ident].get("choices") or ()
        if not options:
            continue
        # A number that this picture does not show clearly may stand clear in another.
        number = next((reading.options[ident] for reading in reversed(readings) if reading.options.get(ident)), None)
        if number is None:
            unread.add(ident)
        else:
            choices[ident] = options[number - 1]["id"]
    members, last = set(tree.members(subtree)) - {start}, readings[-1]
    unseen = members - best.keys()
    return Import(subtree, nodes, choices, unread, unseen,
                  {ident for ident, reading in best.items() if ident in reading.offered},
                  any(reading.bright for reading in best.values()), unseen & last.hidden,
                  not members - last.seen.keys() - last.hidden)


def agree(first, second):
    """Whether two pictures taken shortly after one another say the same: of a tree that is opening, or whose card is
    just closing, each may show something else."""
    if first is None or second is None or first.subtree != second.subtree:
        return False
    common = first.seen.keys() & second.seen.keys()
    return bool(common) and all(first.seen[ident][0] == second.seen[ident][0] for ident in common)


def contradicts(first, second):
    """Whether two pictures of the same sub-tree show different trees: a node both show whole is allocated in one of
    them only. The player spent or took back points between them, or one was read wrong."""
    return any(first.seen[ident][0] != second.seen[ident][0]
               and min(first.seen[ident][1], second.seen[ident][1]) >= CLEAR_MARGIN
               for ident in first.seen.keys() & second.seen.keys())


def apply_import(allocation, result, keep_choices=None):
    """The allocation with result's sub-tree replaced by what the game showed. What no picture showed stays as it was:
    the nodes, and the option of a node whose number could not be read."""
    from poe2_atlas_tree import AtlasAllocation

    tree = allocation.tree
    keep_choices = allocation.choices if keep_choices is None else keep_choices
    others = {ident for ident in allocation.nodes if tree.tree_of(ident) != result.subtree or ident in result.unseen}
    choices = {ident: option for ident, option in allocation.choices.items() if ident in others}
    choices.update({ident: keep_choices[ident] for ident in result.unread if ident in keep_choices})
    choices.update(result.choices)
    return AtlasAllocation(tree, others | result.nodes, choices)


# The game's counter -------------------------------------------------------------------------------------------------
COUNTER = re.compile(r"(?<!\d)(\d{1,3})\s*/\s*(\d{1,3})(?!\d)")
# Windows' text recognition takes the counter's stroke for a digit or a letter at times: "47175" for 47/75.
COUNTER_RUN = re.compile(r"(?<!\d)(\d{1,3})[1lI|7](\d{2})(?!\d)")


def counters(lines, size=200):
    """The fractions such as 47/75 in the game's text (Windows' text recognition of the same picture), points gained
    of the points there are. size: the nodes of the tree; no counter goes beyond it."""
    texts = [line[0] if isinstance(line, (tuple, list)) else str(line) for line in lines]
    for pattern in (COUNTER, COUNTER_RUN):
        found = []
        for text in texts:
            for gained, points in pattern.findall(text):
                fraction = int(gained), int(points)
                if 0 < fraction[1] <= size and fraction[0] <= fraction[1] and fraction not in found:
                    found.append(fraction)
        if found:
            return found
    return []


def counter_check(result, fractions):
    """("ok", fraction) when the game's counter confirms the points read, ("free", fraction) when it fits with points
    still free, ("differs", fraction) when its one counter contradicts them, ("shows", fraction) when it proves nothing:
    the rest may lie in a part of the tree no picture showed, or the picture is so bright that an offered node may
    count as allocated and the counter, which counts the free point too, fits by that mistake. None without a counter.

    The counter shows the points gained: the spent ones and the free ones. While points are free, the game offers the
    nodes they could take. As many points found as the counter shows are therefore all, whatever no picture showed."""
    if result is None:
        return None
    for fraction in fractions:
        if fraction[0] == result.points and (len(fractions) == 1 or not result.unseen):
            return "shows" if result.bright else "ok", fraction
    if len(fractions) != 1:
        return None
    fraction, = fractions
    if result.unseen and fraction[0] > result.points:
        return "shows", fraction
    if result.offered and fraction[0] > result.points:
        return "shows" if result.bright else "free", fraction
    return "differs", fraction


def counter_area(tree, reading, width, height):
    """(left, top, width, height) of the picture's part in which the counter stands: below the start node, on every
    picture of the game's tree. None when it is not in the picture."""
    start = tree.nodes[tree.starts[reading.subtree]]
    x, y = (reading.scale * start[axis] + reading.origin[index] for index, axis in enumerate("xy"))
    left, top = x - 220 * reading.scale * 2, y + 60 * reading.scale
    right, bottom = x + 220 * reading.scale * 2, y + 560 * reading.scale
    left, top, right, bottom = max(0, left), max(0, top), min(width, right), min(height, bottom)
    if right - left < 60 or bottom - top < 20:
        return None
    return round(left), round(top), round(right - left), round(bottom - top)


# Digits on choice nodes ---------------------------------------------------------------------------------------------
class DigitReader:
    """The numbers on allocated choice nodes: the node's icon under each number its options can have, laid over the
    picture; the closest wins when it is clearly closer than the next. Icons and digits are the client's own, so a
    number needs no picture of the game to be known.

    Some nodes show another icon in the game than the Runbook's pack has (Overlord's Influence, The Chosen Path). The
    numbers are therefore laid on a plain ground as well: a close call counts only when both say the same."""

    ICON = 147.0  # the sides of the icon's and the digit's picture in tree units
    DIGIT = 107.0
    OFFSET = (2.5, 3.0)  # of the digit's picture from the node's middle
    BOX = (-33.0, -41.0, 36.0, 46.0)  # the part of a node that digits cover
    TINT = (1.0, .89, .66)
    # How much worse the second best explains the picture (what it leaves unexplained, as a share of the best's).
    CLEAR, CLOSE = 1.25, 1.04
    SURE = .6

    def __init__(self, tree, width, height, channels, scale):
        self.tree, self.width, self.height, self.channels, self.scale = tree, width, height, channels, scale

    def scores(self, ident, x, y):
        """[(likeness, option number, 0 for none)] best first, over the node's icon and over a plain ground; None when
        the node lies too near to the picture's edge."""
        scale, width = self.scale, self.width
        left, top, right, bottom = (round(value * scale) for value in self.BOX)
        cx, cy = round(x), round(y)
        if not (left + cx >= 1 and top + cy >= 1 and right + cx < width - 1 and bottom + cy < self.height - 1):
            return None
        across = [(column + cx - x) / scale for column in range(left, right + 1)]
        down = [(row + cy - y) / scale for row in range(top, bottom + 1)]
        shown = {}
        for shift_y in (-1, 0, 1):
            for shift_x in (-1, 0, 1):
                values = []
                for channel in self.channels:
                    for row in range(top + cy + shift_y, bottom + cy + shift_y + 1):
                        begin = row * width + cx + shift_x
                        values += channel[begin + left:begin + right + 1]
                shown[shift_x, shift_y] = values
        numbers = range(1, len(self.tree.nodes[ident]["choices"]) + 1)
        digits = {number: _sampled(_digit(number), [place - self.OFFSET[0] for place in across],
                                   [place - self.OFFSET[1] for place in down], self.DIGIT) for number in numbers}
        # The plain ground has the mean colour of the pixels no digit covers.
        size = len(across) * len(down)
        free = [spot for spot in range(size) if all(cover[spot] < .1 for cover, _ in digits.values())]
        planes_shown = [shown[0, 0][channel * size:(channel + 1) * size] for channel in range(3)]
        plain = [[sum(plane[spot] for spot in free) / max(1, len(free))] * size for plane in planes_shown]
        icon = _sampled(_icon(self.tree.nodes[ident].get("icon")), across, down, self.ICON)
        pictures = [_centred(values) for values in shown.values()]
        found = []
        for ground in (icon, plain):
            ranked = [(self._likeness([value for plane in ground for value in plane], pictures), 0)]
            for number, (cover, light) in digits.items():
                wanted = [below + (level * tint - below) * share for plane, tint in zip(ground, self.TINT)
                          for below, level, share in zip(plane, light, cover)]
                ranked.append((self._likeness(wanted, pictures), number))
            found.append(sorted(ranked, reverse=True))
        return found

    @staticmethod
    def _likeness(wanted, pictures):
        wanted = _centred(wanted)
        return max(0.0, *(sum(map(mul, wanted, values)) for values in pictures))

    @staticmethod
    def _lead(ranked):
        return (1 - ranked[1][0] ** 2) / max(1e-6, 1 - ranked[0][0] ** 2)

    def read(self, ident, x, y):
        """The option's number (from 1), None when the picture does not show it clearly."""
        scores = self.scores(ident, x, y)
        if scores is None:
            return None
        icon, plain = scores
        lead, number = self._lead(icon), icon[0][1]
        if lead >= self.CLEAR and icon[0][0] >= self.SURE:
            return number or None
        if number and number == plain[0][1] and min(lead, self._lead(plain)) >= self.CLOSE:
            return number
        return None


def _centred(values):
    """The values about their mean, of length 1: the sum of products of two such lists is their likeness."""
    mean = sum(values) / len(values)
    values = [value - mean for value in values]
    length = math.sqrt(sum(map(mul, values, values))) or 1.0
    return [value / length for value in values]


def _sampled(picture, across, down, extent):
    """The planes of a square picture at these places (tree units from its middle), between its pixels."""
    size, *found = picture

    def steps(places):
        for place in places:
            at = min(size - 1.001, max(0.0, (place / extent + .5) * size - .5))
            yield int(at), at - int(at)

    columns, out = list(steps(across)), [[] for _ in found]
    for row, part in steps(down):
        for plane, values in zip(found, out):
            upper, lower = plane[row * size:(row + 1) * size], plane[(row + 1) * size:(row + 2) * size]
            values += [(upper[at] * (1 - share) + upper[at + 1] * share) * (1 - part)
                       + (lower[at] * (1 - share) + lower[at + 1] * share) * part for at, share in columns]
    return out


@lru_cache(maxsize=None)
def _icon(number):
    """(size, red, green, blue) of a node's icon on the dark ground it stands on in the game."""
    from poe2_build_art import _pixels, _source

    read_pack, key = _source(f"atlas/tree/{number}")
    size = 40
    if key is None:
        return size, *(bytes([20]) * size * size for _ in range(3))
    pixels = bytes(_pixels(key, read_pack)[size])
    alpha = pixels[3::4]
    return size, *(bytes((value * cover + 12 * (255 - cover)) // 255 for value, cover in zip(pixels[channel::4], alpha))
                   for channel in range(3))


@lru_cache(maxsize=1)
def _digits():
    data = json.loads(DIGITS_PATH.read_text(encoding="utf-8"))
    return data["size"], {int(number): zlib.decompress(base64.b64decode(code))
                          for number, code in data["digits"].items()}


@lru_cache(maxsize=None)
def _digit(number):
    """(size, cover 0..1, brightness) of the client's digit."""
    size, digits = _digits()
    raw = digits[number]
    return size, [value / 255 for value in raw[:size * size]], raw[size * size:]
