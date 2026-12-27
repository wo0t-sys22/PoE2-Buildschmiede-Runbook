"""Where the signs of a farm stand beside its Atlas tree, without Tk.

A sign names a node of the farm ("Ulaman", "+1 Rogue Exile") and points at it with a thin line. Every farm and every
goal has its own nodes, so the places are searched, never set by hand (Fabi, 22.12.2026, draft "Atlas-Planer Runde 2"):

  near    the closest free place around its node, inside the tree or in the room beside, above or below it
  column  one below the other in a column beside the tree, on the side most of its signs point to; the lines run
          between the nodes

Neither a sign nor its line ever lies on a node, and signs never overlap. arrange() tries both, with the tree in the
middle or at a side, as large as it gets or a little smaller, and takes the one that keeps the tree large and the lines
short; the view (poe2_atlas_tree_view) draws the result.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import permutations
import math

FRAME = 1.3  # a node's frame reaches this much further than its picture
FAR = 110  # steps (3 pixels at 100 %) a line may take around other nodes
LEAST = .62  # a tree never gets smaller than this share of what its canvas allows, for its signs' sake
SHRINKS = 1, .92, .84, .76, .68  # how large the tree is tried
LOST = 1000  # what a sign without a place counts
UNSEEN = 110  # and one that a straight line does not reach: the way around the nodes costs about that
LONG = 70  # a line longer than this (pixels at 100 %) counts for more and more: no loop around the tree
GOOD_ENOUGH = 34  # a layout this good ends the search
ASIDE = 90  # what a tree at the very side of its signs counts
TRIES = 10  # how many places of the tree get the thorough search
TURNS = 5  # how often the sign that stands worst chooses first in the next try
CROWDED = 300  # a layout worse than this gets another try with smaller letters
CLOSEST = 60  # how many of the closest free places around a node are looked at
KEPT = 160  # layouts kept: every farm in every size one looks at
_layouts = OrderedDict()


@dataclass(frozen=True)
class Sign:
    """What stands on a sign and how large it is. choice: it names a picked option (blue), else a node (grey)."""
    node: str
    lines: tuple
    width: int
    height: int
    choice: bool = False


@dataclass(frozen=True)
class Place:
    sign: Sign
    box: tuple  # x0, y0, x1, y1
    path: tuple  # the line's points from the node to the sign


@dataclass(frozen=True)
class Layout:
    scale: float
    shift: tuple  # a tree point (x, y) stands at x * scale + shift[0], y * scale + shift[1]
    places: tuple = ()
    score: float = field(default=0.0, compare=False)  # how good arrange finds it, 0 is best


def distance(point, start, end):
    """How far a point is from a line."""
    (px, py), (ax, ay), (bx, by) = point, start, end
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    share = 0 if not length else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - ax - share * dx, py - ay - share * dy)


def crosses(first, second):
    """True when two lines cross each other."""
    (ax, ay), (bx, by) = first
    (cx, cy), (dx, dy) = second

    def side(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)
    return (side(ax, ay, bx, by, cx, cy) * side(ax, ay, bx, by, dx, dy) < 0
            and side(cx, cy, dx, dy, ax, ay) * side(cx, cy, dx, dy, bx, by) < 0)


def meets(box, start, end, room=0):
    """True when a line touches a box."""
    x0, y0, x1, y1 = box[0] - room, box[1] - room, box[2] + room, box[3] + room
    if max(start[0], end[0]) < x0 or min(start[0], end[0]) > x1 or max(start[1], end[1]) < y0 or \
            min(start[1], end[1]) > y1:
        return False
    if x0 <= start[0] <= x1 and y0 <= start[1] <= y1 or x0 <= end[0] <= x1 and y0 <= end[1] <= y1:
        return True
    corners = (x0, y0), (x1, y0), (x1, y1), (x0, y1)
    return any(crosses((start, end), (one, other)) for one, other in zip(corners, (*corners[1:], corners[0])))


def length_of(path):
    return sum(math.dist(one, two) for one, two in zip(path, path[1:]))


def burden(place, unit):
    """How much a sign's line disturbs, in pixels at 100 %: its length, a long one more and more, and its bends."""
    far = length_of(place.path) / unit
    return far + 1.6 * max(0, far - LONG) + 6 * max(0, len(place.path) - 2)


@lru_cache(maxsize=8)
def _whole(columns, rows, size):
    """Every cell of a ground as one number."""
    return int.from_bytes(((1 << columns) - 1).to_bytes(size, "little") * rows, "little")


class Ground:
    """What is taken on the canvas as one number, a bit a cell, row after row: a free place for a sign is found with a few
    shifts. A row ends with at least one cell that nothing takes and nothing passes."""

    def __init__(self, width, height, cell):
        self.cell = cell
        self.columns, self.rows = max(1, int(width / cell)), max(1, int(height / cell))
        self.size = self.columns // 8 + 1  # bytes a row
        self.stride = 8 * self.size
        self.whole = _whole(self.columns, self.rows, self.size)
        self.taken = 0

    def take(self, first, rows):
        """Rows of bits from the first one on."""
        size = self.size
        self.taken |= int.from_bytes(b"".join([row.to_bytes(size, "little") for row in rows]), "little") \
            << first * self.stride

    def block(self, x0, y0, x1, y1):
        first, last = max(0, math.floor(x0 / self.cell)), min(self.columns, math.ceil(x1 / self.cell))
        top, bottom = max(0, math.floor(y0 / self.cell)), min(self.rows, math.ceil(y1 / self.cell))
        if last > first and bottom > top:
            self.take(top, [((1 << (last - first)) - 1) << first] * (bottom - top))

    def disc(self, x, y, radius):
        cell, columns, square, rows = self.cell, self.columns, radius * radius, []
        top = max(0, int((y - radius) / cell))
        for row in range(top, min(self.rows, math.ceil((y + radius) / cell))):
            above, below = row * cell - y, y - (row + 1) * cell
            off = above if above > 0 else below if below > 0 else 0
            half = math.sqrt(square - off * off) if off < radius else 0
            left, right = max(0, int((x - half) / cell)), min(columns, math.ceil((x + half) / cell))
            rows.append(((1 << (right - left)) - 1) << left if right > left else 0)
        self.take(top, rows)

    def line(self, start, end, room):
        """A line with room around it, row by row."""
        (x0, y0), (x1, y1) = (start, end) if start[1] <= end[1] else (end, start)
        cell, slope, rows = self.cell, (x1 - x0) / (y1 - y0) if y1 - y0 > .01 else 0, []
        top = max(0, int((y0 - room) / cell))
        for row in range(top, min(self.rows, math.ceil((y1 + room) / cell))):
            if slope:
                # The part of the line this row sees.
                low, high = row * cell - room, (row + 1) * cell + room
                first = x0 + slope * ((low if low > y0 else y0) - y0)
                last = x0 + slope * ((high if high < y1 else y1) - y0)
            else:
                first, last = x0, x1
            if first > last:
                first, last = last, first
            left, right = max(0, int((first - room) / cell)), min(self.columns, math.ceil((last + room) / cell))
            rows.append(((1 << (right - left)) - 1) << left if right > left else 0)
        self.take(top, rows)

    def free(self, width, height):
        """The left upper cells where a box of this size lies on nothing, as bytes, `size` a row: nothing runs over the end
        of a row, and below the last one nothing is free."""
        bits = self.whole ^ self.taken
        for cells, stride in ((width, 1), (height, self.stride)):
            most, done = math.ceil(cells / self.cell) + 1, 1
            while done < most and bits:
                step = min(done, most - done)
                bits &= bits >> step * stride
                done += step
        return bits.to_bytes(self.size * self.rows, "little")


class Ways:
    """The ways a line may take between the nodes: a flood from one node outwards. The whole canvas is one number, a
    bit a cell, row after row with one cell between them that nothing passes, so a step outwards is a few shifts."""

    def __init__(self, board, own, lines=(), boxes=()):
        self.cell = cell = board.way_cell
        taken = Ground(board.width, board.height, cell)
        self.stride, self.rows, self.columns = taken.stride, taken.rows, taken.columns
        for box in boxes:
            taken.block(*box)
        for start, end in lines:
            taken.line(start, end, 1.2 * cell)
        blocked = taken.taken
        for ident, bits in board.discs().items():
            if ident != own:
                blocked |= bits
        self.open = taken.whole & ~blocked
        x, y, radius = board.nodes[own]
        start = Ground(board.width, board.height, cell)
        start.disc(x, y, max(radius * .8, cell))
        self.start = start.taken

    def layers(self):
        """The steps outwards one after the other, each the cells reached new."""
        layer, left, stride = self.start, self.open & ~self.start, self.stride
        for _step in range(FAR):
            yield layer
            wide = layer | layer << 1 | layer >> 1
            layer = (wide | wide << stride | wide >> stride) & left
            if not layer:
                return
            left ^= layer

    def back(self, layers, at):
        """The way back to the node from a cell reached last, as points from the node on."""
        stride, cells = self.stride, [at]
        beside = (0, -1, 1, -stride, stride, -stride - 1, -stride + 1, stride - 1, stride + 1)
        for layer in reversed(layers[:-1]):
            at = next(at + step for step in beside if at + step >= 0 and layer >> (at + step) & 1)
            cells.append(at)
        return [((at % stride + .5) * self.cell, (at // stride + .5) * self.cell) for at in reversed(cells)]


class Board:
    """A tree at one scale and place on its canvas: the nodes as (x, y, radius) and what its lines take."""

    def __init__(self, tree, scale, shift, width, height, unit):
        self.scale, self.shift, self.width, self.height, self.unit = scale, shift, width, height, unit
        radii = tree.radii(scale)
        self.nodes = {ident: (x * scale + shift[0], y * scale + shift[1], radii[ident] * FRAME)
                      for ident, (x, y) in tree.points.items()}
        self.tree, self.way_cell, self._discs, self._ground, self._crowds = tree, 3 * unit, None, {}, {}
        self._around, self._blocker = {}, 0  # for clear(): room -> the nodes with that much room, and the last one hit
        self._numbers = {ident: number for number, ident in enumerate(self.nodes)}
        self._places = {}  # near() asks for the same sign beside the same others again in another order
        # The dots below a choice node belong to it.
        self.marks = {}
        for ident, count in tree.dots.items():
            x, y, radius = self.nodes[ident]
            half = max(radius, radius * .36 * count) / 1.3
            self.marks[ident] = x - half, y + radius * .7, x + half, y + radius * 1.12 + 3 * unit

    def discs(self):
        """What each node takes from the ways, as numbers of Ways."""
        if self._discs is None:
            cell, self._discs = self.way_cell, {}
            ways = Ground(self.width, self.height, cell)
            columns, rows, stride = ways.columns, ways.rows, ways.stride
            for ident, (x, y, radius) in self.nodes.items():
                reach, bits = radius + self.unit, 0
                top = max(0, int((y - reach) / cell))
                for row in range(top, min(rows, int((y + reach) / cell) + 1)):
                    half = reach * reach - ((row + .5) * cell - y) ** 2
                    if half > 0:
                        # A cell is taken where its middle is.
                        half = math.sqrt(half)
                        first = max(0, math.ceil((x - half) / cell - .5))
                        last = min(columns - 1, math.floor((x + half) / cell - .5))
                        if last >= first:
                            bits |= ((1 << (last - first + 1)) - 1) << first + (row - top) * stride
                self._discs[ident] = bits << top * stride
        return self._discs

    def clear(self, start, end, own, room):
        """True when a line passes every node but its own with that much room."""
        if room not in self._around:
            self._around[room] = [(x - reach, x + reach, y - reach, y + reach, (x, y), reach, ident)
                                  for ident, (x, y, radius) in self.nodes.items() for reach in (radius + room,)]
        (low_x, low_y), (high_x, high_y) = start, end
        if low_x > high_x:
            low_x, high_x = high_x, low_x
        if low_y > high_y:
            low_y, high_y = high_y, low_y
        nodes = self._around[room]
        for left, right, top, bottom, middle, reach, ident in (nodes[self._blocker], *nodes):
            if right < low_x or left > high_x or bottom < low_y or top > high_y or ident == own:
                continue
            if distance(middle, start, end) < reach:
                # The node in the way of this line is most often in the way of the next one too.
                self._blocker = self._numbers[ident]
                return False
        return True

    def ground(self, over):
        """What the tree takes from the signs; over: they may cover the lines between its nodes."""
        ground, unit = Ground(self.width, self.height, 4 * self.unit), self.unit
        if over not in self._ground:
            for x, y, radius in self.nodes.values():
                ground.disc(x, y, radius + 3 * unit)
            for box in self.marks.values():
                ground.block(*box)
            if not over:
                for one, two in self.tree.edges:
                    ground.line(self.nodes[one][:2], self.nodes[two][:2], unit)
            self._ground[over] = ground.taken
        ground.taken = self._ground[over]
        return ground

    def near(self, signs, limit, over=False, most=math.inf, first=(), quick=False):
        """Every sign at the closest free place around its node; over: a sign may cover the lines between nodes. A sign
        without a place within the limit stays away. first: the nodes whose signs choose before the others, else the
        most enclosed one does. Stops as soon as the signs together stand worse than `most`; returns (the Layout or
        None, the node whose sign stands worst, and how badly). quick: straight lines only."""
        unit, ground = self.unit, self.ground(over)
        placed, cost, worst = {}, 0, (-1, "")
        order = {ident: index for index, ident in enumerate(first)}
        for sign in sorted(signs, key=lambda sign: (order.get(sign.node, 99), -self.crowd(sign.node), sign.node)):
            # A place found before is the same object, so its id stands for it.
            key = sign.node, id(sign), limit, over, quick, frozenset(map(id, placed.values()))
            if key not in self._places:
                self._places[key] = self.closest(ground, sign, placed.values(), limit, quick)
            place = self._places[key]
            stands = LOST if place is None else burden(place, unit)
            cost, worst = cost + stands, max(worst, (stands, sign.node))
            if cost > most:
                return None, worst[1], worst[0]
            if place is None:
                continue
            placed[sign.node] = place
            ground.block(place.box[0] - 5 * unit, place.box[1] - 5 * unit, place.box[2] + 5 * unit,
                         place.box[3] + 5 * unit)
            for start, end in zip(place.path, place.path[1:]):
                ground.line(start, end, 2 * unit)
        places = tuple(placed[sign.node] for sign in signs if sign.node in placed)
        return Layout(self.scale, self.shift, places), worst[1], worst[0]

    def crowd(self, own):
        """How many nodes stand around one: the most enclosed sign chooses its place first."""
        if own not in self._crowds:
            x, y, _radius = self.nodes[own]
            self._crowds[own] = sum(1 for ident, (other_x, other_y, _r) in self.nodes.items()
                                    if ident != own and math.hypot(other_x - x, other_y - y) < 90 * self.unit)
        return self._crowds[own]

    def closest(self, ground, sign, placed, limit, quick=False):
        """The Place of a sign at the closest free spot a line from its node reaches, straight or around other nodes;
        None without one."""
        x, y, radius = self.nodes[sign.node]
        cell, unit = ground.cell, self.unit
        found = []
        middle = max(0, int(x / cell) - math.ceil(sign.width / cell) // 2)
        left_half = (1 << (middle + 1)) - 1
        free, size = ground.free(sign.width, sign.height), ground.size
        # Only the rows a line of this length reaches.
        first = max(0, int((y - sign.height - radius - limit) / cell) - 1)
        last = min(ground.rows, int((y + radius + limit) / cell) + 2, int((self.height - sign.height) / cell) + 2)
        for row in range(first, last):
            bits = int.from_bytes(free[row * size:(row + 1) * size], "little")
            if not bits:
                continue
            top, bottom = row * cell, row * cell + sign.height
            if bottom > self.height:
                break
            off = (top if y < top else bottom if y > bottom else y) - y
            below, above = bits & left_half, bits >> middle
            for at in (below.bit_length() - 1, middle + (above & -above).bit_length() - 1 if above else -1):
                left, right = at * cell, at * cell + sign.width
                if at < 0 or right > self.width:
                    continue
                far = math.hypot((left if x < left else right if x > right else x) - x, off) - radius
                if far <= limit:
                    found.append((far, at, row))
        found.sort()

        def stands(at, row):
            """The box of a place, and where a line from the node meets it."""
            box = (at * cell, row * cell, at * cell + sign.width, row * cell + sign.height)
            return box, (max(box[0], min(box[2], x)), max(box[1], min(box[3], y)))
        others = [(one, two) for place in placed for one, two in zip(place.path, place.path[1:])]
        straight = None
        for _far, at, row in found[:CLOSEST]:
            box, end = stands(at, row)
            if self.clear((x, y), end, sign.node, 2 * unit) and \
                    not any(crosses(((x, y), end), line) for line in others) and \
                    not any(meets(place.box, (x, y), end, 2 * unit) for place in placed):
                straight = Place(sign, box, self.leave(sign.node, ((x, y), end)))
                break
        if not found or quick or straight is not None and burden(straight, unit) < 60:
            return straight
        # Around other nodes: the first of the closest places the flood from the node reaches.
        ways, layers = Ways(self, sign.node, others, [place.box for place in placed]), []
        flood, stride, every, near = ways.cell, ways.stride, 0, []
        for _far, at, row in found[:CLOSEST]:
            box, _end = stands(at, row)
            first, top = int(box[0] / flood), int(box[1] / flood)
            bits = ((1 << (min(ways.columns, math.ceil(box[2] / flood)) - first)) - 1) << first
            wanted = 0
            for row in range(min(ways.rows, math.ceil(box[3] / flood)) - top):
                wanted |= bits << row * stride
            wanted <<= top * stride
            near.append((box, wanted))
            every |= wanted
        longest = min(1.3 * limit, length_of(straight.path) if straight is not None else limit * 1.3)
        for layer in ways.layers():
            layers.append(layer)
            if len(layers) * flood > longest:
                break
            if not layer & every:
                continue
            box, bits = next((box, layer & wanted) for box, wanted in near if layer & wanted)
            points = ways.back(layers, (bits & -bits).bit_length() - 1)
            last = points[-2] if len(points) > 1 else (x, y)
            points = [(x, y), *points[:-1], (max(box[0], min(box[2], last[0])), max(box[1], min(box[3], last[1])))]
            path = self.pull(sign.node, points, others, [place.box for place in placed])
            return Place(sign, box, self.leave(sign.node, path))
        return straight

    def pull(self, own, points, lines=(), boxes=()):
        """A way with as few bends as the nodes, the other lines and the signs beside it allow."""
        def free(start, end):
            return self.clear(start, end, own, self.unit) and not any(crosses((start, end), line) for line in lines) \
                and not any(meets(box, start, end, self.unit) for box in boxes)
        path, at = [points[0]], 0
        while at < len(points) - 1:
            # Every third step will do for the bends: the way itself is always free.
            step = next((far for far in range(len(points) - 1, at + 1, -3) if free(points[at], points[far])), at + 1)
            path.append(points[step])
            at = step
        return tuple(path)

    def leave(self, own, points):
        """A line from the edge of its node on, not from its middle."""
        x, y, radius = self.nodes[own]
        points = list(points)
        while len(points) > 2 and math.dist((x, y), points[1]) < radius:
            del points[1]
        length = max(1, math.dist((x, y), points[1]))
        share = min(1, radius / length)
        return ((x + (points[1][0] - x) * share, y + (points[1][1] - y) * share), *points[1:])

    def column(self, signs, gap):
        """The signs in a column right of the tree, each at the height of its line; one whose line finds no way or that
        has no room left stays away."""
        unit = self.unit
        edge = max(x + radius for x, _y, radius in self.nodes.values())
        ways, room, high = {}, 6 * unit, 0
        for sign in sorted(signs, key=lambda sign: -self.nodes[sign.node][0]):
            way = self.way_out(sign, edge, ways)
            if way is not None and high + sign.height <= self.height:
                ways[sign.node] = way
                high += sign.height + room
        signs = [sign for sign in signs if sign.node in ways]
        order = sorted(signs, key=lambda sign: ways[sign.node][0][-1][1])
        # Every sign at the height of its line, moved apart as little as possible.
        middles = [ways[sign.node][0][-1][1] for sign in order]
        for _turn in range(400):
            moved = False
            for index in range(1, len(order)):
                lack = (order[index].height + order[index - 1].height) / 2 + room - (middles[index] - middles[index - 1])
                if lack > .5:
                    middles[index] += lack / 2
                    middles[index - 1] -= lack / 2
                    moved = True
            for index, sign in enumerate(order):
                inside = max(sign.height / 2, min(self.height - sign.height / 2, middles[index]))
                moved, middles[index] = moved or inside != middles[index], inside
            if not moved:
                break
        left, places = edge + gap, {}
        for sign, middle in zip(order, middles):
            points, _far = ways[sign.node]
            box = left, middle - sign.height / 2, left + sign.width, middle + sign.height / 2
            places[sign.node] = Place(sign, box, (*points, (left, middle)))
        boxes = [place.box for place in places.values()]
        if not boxes or any(two[1] < one[3] for one, two in zip(boxes, boxes[1:])):
            return Layout(self.scale, self.shift)
        return Layout(self.scale, self.shift, tuple(places[sign.node] for sign in signs))

    def way_out(self, sign, edge, ways):
        """(the line's points up to the tree's right edge, its cost): straight where nothing stands there, else between
        the nodes; over another line only where there is no other way."""
        x, y, _radius = self.nodes[sign.node]
        unit, end = self.unit, edge + 2 * self.unit
        lines = [(one, two) for points, _cost in ways.values() for one, two in zip(points, points[1:])]
        if self.clear((x, y), (end, y), sign.node, 2 * unit) and \
                not any(crosses(((x, y), (end, y)), line) or abs(line[1][1] - y) < 6 * unit for line in lines):
            return self.leave(sign.node, ((x, y), (end, y))), 0
        for taken, price in ((lines, 0), ((), 60)):
            found, layers = Ways(self, sign.node, taken), []
            column, stride = min(found.columns - 1, int(end / found.cell) + 1), found.stride
            goal = sum(1 << row * stride + column for row in range(found.rows))
            for layer in found.layers():
                layers.append(layer)
                if bits := layer & goal:
                    rows = [row for row in range(found.rows) if bits >> row * stride + column & 1]
                    row = min(rows, key=lambda row: abs((row + .5) * found.cell - y))
                    points = self.pull(sign.node, [(x, y), *found.back(layers, row * stride + column)], taken)
                    bend = abs(points[-1][1] - y)
                    return self.leave(sign.node, points), (bend + price * unit)
        return None


def moved_by(layout, move, lower=0):
    """A layout with every x changed: aside, or left and right in each other's place (TreeShape.mirrored); lower: how
    far everything goes down."""
    def turned(place):
        x0, y0, x1, y1 = place.box
        x0, x1 = sorted((move(x0), move(x1)))
        return Place(place.sign, (x0, y0 + lower, x1, y1 + lower), tuple((move(x), y + lower) for x, y in place.path))
    return replace(layout, shift=(move(layout.shift[0]), layout.shift[1] + lower),
                   places=tuple(map(turned, layout.places)))


class TreeShape:
    """What arrange needs of a tree: points {node: (x, y)}, edges [(node, node)], dots {choice node: its options} and
    radius(node, scale), the size of its picture."""

    def __init__(self, key, points, edges, dots, radius):
        self.key, self.points, self.edges, self.dots, self.radius = key, points, tuple(edges), dots, radius
        xs, ys = [x for x, _y in points.values()], [y for _x, y in points.values()]
        self.left, self.top, self.right, self.bottom = min(xs), min(ys), max(xs), max(ys)
        self._mirrored, self._radii = None, {}

    def radii(self, scale):
        """radius of every node at a scale, kept for the last few: a search looks at each size again and again."""
        if scale not in self._radii:
            if len(self._radii) > 12:
                self._radii.clear()
            self._radii[scale] = {ident: self.radius(ident, scale) for ident in self.points}
        return self._radii[scale]

    @property
    def mirrored(self):
        """The same tree with left and right changed."""
        if self._mirrored is None:
            self._mirrored = TreeShape(self.key, {ident: (-x, y) for ident, (x, y) in self.points.items()}, self.edges,
                                       self.dots, self.radius)
        return self._mirrored

    def rims(self, scale, unit):
        """How far the nodes and their dots reach beyond their outermost middles: left, top, right, bottom."""
        rims, radii = [9 * unit] * 4, self.radii(scale)
        for ident, (x, y) in self.points.items():
            radius = radii[ident]
            reach = radius * FRAME + 4 * unit
            low = max(reach, radius * 1.12 + .4 * radius + 5 * unit) if ident in self.dots else reach
            for side, (off, far) in enumerate((((x - self.left), reach), ((y - self.top), reach),
                                               ((self.right - x), reach), ((self.bottom - y), low))):
                rims[side] = max(rims[side], far - off * scale)
        return rims

    def spare(self, width, height, scale, unit):
        """What the tree leaves of a canvas: beside it, above and below it together."""
        rims = self.rims(scale, unit)
        return (max(0, width - rims[0] - rims[2] - scale * (self.right - self.left)),
                max(0, height - rims[1] - rims[3] - scale * (self.bottom - self.top)))

    def frame(self, width, height, unit, left=0, top=0, right=0, bottom=0, push=.5, share=1):
        """(scale, shift) of the tree as large as the room lets it, share: or so much smaller; push: where it stands
        when the room is wider."""
        scale, rims = 1, [21 * unit] * 4
        for _round in range(3):
            # A large node reaches further out than a small one, and how far depends on the scale again.
            wide, high = width - left - right - rims[0] - rims[2], height - top - bottom - rims[1] - rims[3]
            scale = share * max(.004 * unit, min(wide / max(1, self.right - self.left),
                                                 high / max(1, self.bottom - self.top)))
            rims = self.rims(scale, unit)
        wide, high = width - left - right - rims[0] - rims[2], height - top - bottom - rims[1] - rims[3]
        x = left + rims[0] + (wide - scale * (self.right - self.left)) * push
        y = top + rims[1] + (high - scale * (self.bottom - self.top)) / 2
        return scale, (x - self.left * scale, y - self.top * scale)


def whole(steps):
    """What a search in steps finds, at once."""
    while True:
        try:
            next(steps)
        except StopIteration as end:
            return end.value


def arrange(tree, signs, width, height, unit, narrow=(), last=False):
    """The Layout of a tree with its signs in a canvas: the tree as large as it gets, every sign in its place. A sign
    that finds none stays away; its node still says everything on hover. narrow: the same signs with their words in
    more lines, taken where they stand better. last: there are no smaller letters to try, so it looks longer for a sign
    without a place."""
    return whole(arranging(tree, signs, width, height, unit, narrow, last))


def arranging(tree, signs, width, height, unit, narrow=(), last=False):
    """arrange in steps of a few milliseconds, so that a page can look ahead while nothing happens."""
    signs, narrow = tuple(signs), tuple(narrow)
    key = tree.key, signs, narrow, round(width), round(height), round(unit, 3), last
    if key not in _layouts:
        found = yield from _arrange(tree, [signs, narrow] if narrow and narrow != signs else [signs], width, height,
                                    unit, 3 * TRIES if last else TRIES)
        _layouts[key] = found
        while len(_layouts) > KEPT:
            _layouts.popitem(last=False)
    _layouts.move_to_end(key)
    return _layouts[key]


def _arrange(tree, variants, width, height, unit, tries):
    full, middle = tree.frame(width, height, unit)
    count = len(variants[0])
    if not count:
        return Layout(full, middle)
    best = None

    def less_of(share):
        """What a smaller tree costs."""
        return (1 - share) * 500

    def rate(layout, extra=0, lost=LOST):
        """Long lines are bad, the longest one again, a smaller tree is worse, a sign without a place worst."""
        stands = [burden(place, unit) for place in layout.places]
        return (sum(stands) / count + max(stands, default=0) / 4 + lost * (count - len(stands)) + extra
                + less_of(layout.scale / full))

    def ends_of(layout, axis=0):
        """How far the tree reaches to the left and right (axis 1: up and down), and the tree with its signs."""
        radii = tree.radii(layout.scale)
        own = [point[axis] * layout.scale + layout.shift[axis] + side * radii[ident] * FRAME
               for ident, point in tree.points.items() for side in (-1, 1)]
        every = own + [end for place in layout.places for point in (place.box, *place.path)
                       for end in (point[axis], point[axis - 2])]
        return min(own), max(own), min(every), max(every)

    def take(layout, extra=0):
        nonlocal best
        score = rate(layout, extra)
        if best is not None and score >= best.score:
            return
        # Best with the tree in the middle and signs on both sides of it.
        left, right, first, last = ends_of(layout)
        score += abs(right + left - last - first) / 2 / width * ASIDE
        if best is None or score < best.score:
            best = replace(layout, score=score)

    def near(signs, board, limit, over=False, extra=0, every=False):
        """The signs around their nodes, tried again with the one that stood worst choosing first; every: in every
        order, where they are few."""
        first, seen = (), set()
        orders = iter(permutations([sign.node for sign in signs])) if every and count <= 4 else None
        for _turn in range(24 if orders else TURNS):
            if orders:
                if (first := next(orders, None)) is None:
                    return
            # No better than the best one: not worth finishing.
            most = math.inf if best is None else (best.score - extra - less_of(board.scale / full)) * count
            if most <= 0:
                return
            yield
            layout, worst, stands = board.near(signs, limit * unit, over, most, first)
            if layout is not None:
                take(layout, extra)
            if orders:
                continue
            first = (worst, *(ident for ident in first if ident != worst))
            if stands < 40 or first in seen:
                return
            seen.add(first)

    def boards(share):
        """The tree at one size, in the middle and at the sides of its canvas, with room for a row of signs above or
        below it."""
        scale, (x, y) = tree.frame(width, height, unit, share=share)
        spare_x, spare_y = (each / 2 for each in tree.spare(width, height, scale, unit))
        row, seen = max(sign.height for sign in variants[-1]) + 6 * unit, set()
        for aside, lower in ((0, 0), (-spare_x, 0), (spare_x, 0), (0, row - spare_y), (0, spare_y - row),
                             (-spare_x, row - spare_y), (spare_x, row - spare_y)):
            where = round((x + aside) / unit / 8), round((y + lower) / unit / 8)
            if abs(lower) <= spare_y and where not in seen:
                seen.add(where)
                board = Board(tree, scale, (x + aside, y + lower), width, height, unit)
                yield board, 0 if not aside and not lower else 3
    # A quick try with straight lines everywhere ...
    tried, gap = [], 20 * unit
    for share in SHRINKS:
        if tried and min(tried, key=lambda each: each[0])[0] <= max(GOOD_ENOUGH, less_of(share) + 8):
            break
        for board, extra in boards(share):
            for signs in variants:
                yield
                layout = board.near(signs, 200 * unit, first=(), quick=True)[0]
                tried.append((rate(layout, extra, UNSEEN), len(tried), signs, board, extra))
    tried.sort(key=lambda each: each[:2])
    # Not five times nearly the same place.
    sizes = Counter()
    tried.sort(key=lambda each: (sizes.update([each[3].scale]) or sizes[each[3].scale] > 2))
    # ... then the signs choose in another order where it went best, and their lines may bend.
    # Enough once every sign stands and three more places of the tree were no better.
    since = 0
    for index, (_score, _at, signs, board, extra) in enumerate(tried):
        placed = best is not None and len(best.places) == count
        if index >= (TRIES if placed else tries) or placed and since >= 3:
            break
        before = best
        yield from near(signs, board, 260, extra=extra, every=index < 5 or tries > TRIES and not placed)
        since = 0 if best is not before else since + 1
    for signs in variants:
        for shape in (tree, tree.mirrored):
            yield
            # The tree at the side as large as a column of signs leaves it.
            scale, shift = shape.frame(width, height, unit, push=0, right=max(sign.width for sign in signs) + gap)
            if scale >= LEAST * full and best is not None and best.score > less_of(scale / full) + 30:
                layout = Board(shape, scale, shift, width, height, unit).column(signs, gap)
                take(layout if shape is tree else moved_by(layout, lambda x: width - x), 22)
    if best is None or best.score > 260:
        # At last a sign may cover the lines between the nodes.
        for _score, _at, signs, board, _extra in tried[:6]:
            yield from near(signs, board, 400, True, 35)
    # The tree and its signs together in the middle.
    first, last = ends_of(best)[2:]
    above, below = ends_of(best, 1)[2:]
    aside = (width - last - first) / 2
    return moved_by(best, lambda x: x + aside, (height - below - above) / 2)


def beside(tree, signs, scale, shift, width, height, unit):
    """The signs of a tree one has zoomed or moved: each close to its node where that one shows and there is room."""
    board = Board(tree, scale, shift, width, height, unit)
    places = []
    for sign in signs:
        x, y, radius = board.nodes[sign.node]
        if not (radius < x < width - radius and radius < y < height - radius):
            continue
        for box in ((x + radius + 8 * unit, y - sign.height / 2),
                    (x - radius - 8 * unit - sign.width, y - sign.height / 2),
                    (x - sign.width / 2, y - radius - 8 * unit - sign.height),
                    (x - sign.width / 2, y + radius * 1.3 + 8 * unit)):
            area = (*box, box[0] + sign.width, box[1] + sign.height)
            if area[0] < 2 or area[1] < 2 or area[2] > width - 2 or area[3] > height - 2:
                continue
            if any(area[0] < x + r and x - r < area[2] and area[1] < y + r and y - r < area[3]
                   for x, y, r in board.nodes.values()) or \
                    any(area[0] < other.box[2] and other.box[0] < area[2] and area[1] < other.box[3]
                        and other.box[1] < area[3] for other in places):
                continue
            places.append(Place(sign, area, ()))
            break
    return Layout(scale, shift, tuple(places))
