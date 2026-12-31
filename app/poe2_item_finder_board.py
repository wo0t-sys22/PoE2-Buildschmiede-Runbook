"""The canvas the Item-Finder is drawn on: one for the whole page, so nothing flickers when it changes.

The page is drawn in parts (a tile, a row, a button). Each part knows how to draw itself and which spots of it take a
click or have a tooltip. A movement of the pointer draws again only the part it enters and the one it leaves; a click
changes the search and draws the page.
"""

from typing import NamedTuple
import time
import tkinter as tk

from poe2_atlas_looks import Painter, fit, linespace, measure, wrap_lines
from poe2_mod_icons import sign_icon
from poe2_sheet import split_words

WHEEL = "<MouseWheel>", "<Button-4>", "<Button-5>"
KEPT = 4000  # pictures the canvas holds before it drops the ones it holds twice
DOUBLE, STILL = .4, 6  # seconds and pixels within which a second click is a double click


class Spot(NamedTuple):
    """A place under the pointer. tip(): (title, text) or (title, text, card). quiet: it does not light up, although a
    click there does something."""
    box: tuple
    key: str
    command: object = None
    tip: object = None
    quiet: bool = False


class Part(NamedTuple):
    draw: object
    spots: list


class Board(tk.Canvas):
    def __init__(self, parent, owner, ground):
        super().__init__(parent, bg=ground, width=1, height=1, highlightthickness=0, bd=0)
        self.owner, self.ground = owner, ground
        self.paint = Painter(self)
        self.parts, self.now = {}, ""  # name -> Part; the one being drawn
        self.lanes, self.zones = [], {}  # what the wheel moves: (box, step); name -> box of the columns
        self.pointer = self.hot = self.pressed = None  # where it is, the key of the spot below it, the pressed one
        self.clicked = None  # the last click that did something: (key, x, y, when)
        self.said = []  # the texts drawn, for tests and checks
        self.turned = 0
        self.bind("<Motion>", self._moved)
        self.bind("<Leave>", self._left)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)

    # Parts ------------------------------------------------------------------------------------------------------------

    def begin(self):
        self.paint.reset()
        self.parts.clear()
        self.lanes.clear()
        self.zones.clear()
        self.said.clear()

    def part(self, name, draw):
        self.parts[name] = Part(draw, [])
        self._draw(name)

    def _draw(self, name):
        before, self.now = self.now, name
        self.parts[name].spots.clear()
        self.parts[name].draw()
        self.now = before

    def redraw(self, name):
        """One part again, between the same parts as before: new pictures would lie on top of the whole page."""
        if name not in self.parts:
            return
        self.delete(name)
        if len(self.paint.keep) > KEPT:  # a long way over the page without a click
            self.paint.keep = list(dict.fromkeys(self.paint.keep))
        said = len(self.said)
        self._draw(name)
        del self.said[said:]
        names = list(self.parts)
        above = next((other for other in names[names.index(name) + 1:] if self.find_withtag(other)), None)
        if above is not None and self.find_withtag(name):
            self.tag_lower(name, above)

    def done(self):
        """The page is drawn: what lies below the pointer now is lit."""
        spot = self.spot_at(*self.pointer) if self.pointer else None
        self._light(spot)

    # Spots ------------------------------------------------------------------------------------------------------------

    def spot(self, box, key, command=None, tip=None, quiet=False):
        self.parts[self.now].spots.append(Spot(tuple(box), key, command, tip, quiet))

    def spots(self):
        """The spots of the page, the uppermost first."""
        for part in reversed(self.parts.values()):
            yield from reversed(part.spots)

    def spot_at(self, x, y):
        return next((spot for spot in self.spots()
                     if spot.box[0] <= x < spot.box[2] and spot.box[1] <= y < spot.box[3]), None)

    def find_spot(self, key):
        return next((spot for spot in self.spots() if spot.key == key), None)

    def press(self, key):
        """What a click there does, also without a pointer."""
        self.find_spot(key).command()

    def tip(self, key):
        return self.find_spot(key).tip()

    def is_hot(self, *keys):
        return self.hot in keys

    def _owner_of(self, key):
        return next((name for name, part in self.parts.items() if any(spot.key == key for spot in part.spots)), None)

    def _light(self, spot):
        key = spot.key if spot is not None and spot.command is not None and not spot.quiet else None
        if key == self.hot:
            return
        names = {self._owner_of(old) for old in (self.hot, key) if old is not None}
        self.hot = key
        for name in names:
            self.redraw(name)
        cursor = "hand2" if key is not None else ""
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    # The pointer ------------------------------------------------------------------------------------------------------

    def _moved(self, event):
        self.point(event.x, event.y)

    def point(self, x, y):
        self.pointer = x, y
        self.owner.pointer_in(self.zone_at(x, y))
        spot = self.spot_at(x, y)
        self._light(spot)
        if spot is None or spot.tip is None:
            self.owner.hint.hide()
        elif spot.key != self.owner.hint.shown:
            title, text, *card = spot.tip()
            if spot.key.startswith("menu:"):  # beside the menu: below the pointer it hid the next entries
                x, y = spot.box[2], spot.box[1] - self.owner.px(18)
            self.owner.hint.later(spot.key, title, text, self.winfo_rootx() + x, self.winfo_rooty() + y, *card)

    def zone_at(self, x, y):
        return next((name for name, box in self.zones.items() if box[0] <= x < box[2] and box[1] <= y < box[3]), None)

    def _left(self, _event=None):
        """The pointer is gone, or over a field that lies on the page."""
        self.pointer = None
        below = self.winfo_containing(*self.winfo_pointerxy())
        if below is None or below is not self and below.master is not self:
            self.owner.pointer_in(None)
        self._light(None)
        self.owner.hint.hide()

    def _press(self, event):
        self.owner.leave_field()
        spot = self.spot_at(event.x, event.y)
        self.pressed = spot.key if spot is not None else None

    def _release(self, event):
        self.pointer = event.x, event.y
        spot, pressed, self.pressed = self.spot_at(event.x, event.y), self.pressed, None
        hint = self.owner.hint
        if spot is None or spot.key != pressed:
            hint.hide()
        elif spot.command is None:
            # Nothing happens here: why, at once and not after the pause.
            if spot.tip is not None and hint.window is None:
                hint.hide()
                hint.shown = spot.key
                title, text, *card = spot.tip()
                hint.show(title, text, self.winfo_rootx() + event.x, self.winfo_rooty() + event.y, *card)
        elif not self._second(spot.key, event.x, event.y):
            hint.hide()
            spot.command()

    def _second(self, key, x, y):
        """Whether it is the second half of a double click that would hit something else: the list has moved up after a
        click on ×, and the next row is below the pointer now."""
        before, now = self.clicked, time.monotonic()
        if before and before[0] != key and now - before[3] < DOUBLE and max(abs(before[1] - x), abs(before[2] - y)) < STILL:
            return True
        self.clicked = key, x, y, now
        return False

    def wheel(self, event):
        """Moves what lies below the pointer; one notch is one step."""
        if event.num in (4, 5):
            turn = -1 if event.num == 4 else 1
        else:
            self.turned -= event.delta
            turn = int(self.turned / 120)
            self.turned -= turn * 120
        x, y = event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty()
        lane = next((step for box, step in reversed(self.lanes)
                     if box[0] <= x < box[2] and box[1] <= y < box[3]), None)
        if lane is not None and turn:
            self.owner.hint.hide()
            lane(turn)
        return "break"

    # Pieces -----------------------------------------------------------------------------------------------------------

    def box(self, x0, y0, x1, y1, radius, fill, *, over=None):
        self.paint.box(x0, y0, x1, y1, self.owner.u(radius), fill, over=over, tags=(self.now,))

    def disc(self, x, y, size, fill, *, over=None):
        self.paint.disc(round(x), round(y), round(self.owner.u(size)), fill, over=over, tags=(self.now,))

    def image(self, photo, x, y):
        self.paint.image(photo, x, y, tags=(self.now,))

    def sign(self, name, x, y, size, color):
        self.image(sign_icon(self, name, max(6, round(self.owner.u(size))), color), x, y)

    def words(self, x, y, text, size, color, heavy=False, anchor="w"):
        """One line, its middle at y; returns its width."""
        font = self.owner.ink(size, heavy)
        self.said.append(text)
        self.create_text(round(x), round(y), text=text, font=font, fill=color, anchor=anchor, tags=(self.now,))
        return measure(self, font, text)

    def wide(self, text, size, heavy=False):
        return measure(self, self.owner.ink(size, heavy), text)

    def lines(self, text, width, sizes, heavy=False, most=2):
        """(the text's lines, their size): in one line as long as a size fits, else in up to `most`, the largest size
        first; cut with … only where nothing else is left."""
        for size in sizes[:2]:
            if self.wide(text, size, heavy) <= width:
                return [text], size
        for size in sizes[1:] if most > 1 else sizes:
            lines = wrap_lines(self, self.owner.ink(size, heavy), text, width)
            if len(lines) <= most and all(self.wide(line, size, heavy) <= width for line in lines):
                return lines, size
        size = sizes[-1]
        if most > 1 and (split := self._parted(text, width, 0, sizes[-2:], heavy, most)):
            return split[:2]
        lines = wrap_lines(self, self.owner.ink(size, heavy), text, width)
        kept = [*lines[:most - 1], " ".join(lines[most - 1:])] if len(lines) > most else lines
        return [fit(self, self.owner.ink(size, heavy), line, width) for line in kept], size

    def _parted(self, text, width, tail, sizes, heavy, most=2):
        """The same with the words that are too wide parted at a joint ("Platzierungs-geschwindigkeit") and `tail` free at
        the end of the last line or the first: (lines, size, which of them). None where that does not fit either."""
        for size in sizes:
            font = self.owner.ink(size, heavy)
            parted, clean = split_words(self, font, text, width)
            lines = wrap_lines(self, font, parted, width)
            free = [place for place in (len(lines) - 1, 0) if measure(self, font, lines[place]) <= width - tail]
            if clean and free and len(lines) <= most and all(measure(self, font, line) <= width for line in lines):
                return lines, size, free[0]
        return None

    def beside(self, text, width, tail):
        """A name with something `tail` wide at its right end: (lines, size, the line that stands in, None for beside all of
        them). A long name takes the whole width."""
        for sizes, most in (((14.5, 14), 1), ((13.5, 13, 12.5, 12), 2)):
            for size in sizes:
                font = self.owner.ink(size, True)
                lines = wrap_lines(self, font, text, width - tail)
                if len(lines) <= most and all(measure(self, font, line) <= width - tail for line in lines):
                    return lines, size, None
        for size in (13, 12.5, 12, 11.5, 11):
            if self.wide(text, size, True) <= width:
                return [text, ""], size, 1
        if found := self._parted(text, width, tail, (13, 12.5, 12, 11.5, 11, 10.5, 10, 9.5, 9), True):
            return found
        return *self.lines(text, width - tail, (12, 11.5, 11, 10.5, 10, 9.5, 9), True), None

    def block(self, x, y, lines, size, color, heavy=False, anchor="w"):
        """Lines below each other, their middle at y; returns the middle of each."""
        step = linespace(self, self.owner.ink(size, heavy)) * .98
        top = y - step * (len(lines) - 1) / 2
        for place, line in enumerate(lines):
            if line:
                self.words(x, top + place * step, line, size, color, heavy, anchor)
        return [top + place * step for place in range(len(lines))]

    def thumb(self, x, y0, y1, shown, first, count):
        """The mark of what a list shows of its rows: a bar at x between y0 and y1."""
        if count <= shown:
            return
        wide, high = round(self.owner.u(5)), y1 - y0
        long = max(self.owner.u(28), high * shown / count)
        top = y0 + (high - long) * first / (count - shown)
        self.paint.box(x, top, x + wide, top + long, wide / 2, self.owner.colors.thumb, tags=(self.now,))
