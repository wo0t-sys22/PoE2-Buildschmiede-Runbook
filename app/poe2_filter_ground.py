"""Loot on the ground as the game draws it: the preview all three tabs of the item filter window share (Fabi, 22.12.2026).

    ground = Ground(parent, owner, on_pick=pick, head=chips)     owner as in poe2_sheet: window, palette, px, font
    ground.pack(fill="both", expand=True)                        it fills its place, at any size
    ground.show(state.drops, picked=state.index, note="")        Drops of poe2_item_filter_build.roll_loot
    ground.musts = {index}                                       before show: these lie there whatever the room
    ground.least = 6                                             at least so many drops, if need be with smaller letters

on_pick(index) makes the drops clickable, the picked one lies on a blue card. `head` is called at every drawing and
returns the chips above the loot, each a dict:

    {"text": "Neue Beute", "sign": "refresh", "command": call, "side": "right"}     sign: a name of poe2_hud_icons
    {"segments": [(key, text)], "chosen": key, "command": call_with_key, "side": "left"}

The drops keep their places as long as they are the same items: when the player moves the slider, a hidden one fades
where it lies. What finds no room stays out, hidden drops first (`Ground._wanted`). Places are given out with the
largest letters a filter has, so no label ever meets another, whatever its look. `ground.boxes` {index: (x0, y0, x1,
y1)} and `ground.said` tell tests what is where.
"""

from __future__ import annotations

import math
import random
import tkinter as tk

from poe2_atlas_looks import SELECT, LookCanvas, SlimScroll, fit, linespace, measure
from poe2_build_art import _magnify, _png_rows, build_icon
from poe2_filter_state import drop_art, words
from poe2_hud_icons import hud_icon
from poe2_item_filter_build import GOLD, WORN_ARMOUR
from poe2_item_filter_rules import GEAR_CLASSES, JEWELLERY_CLASSES
from poe2_item_filter_ui import BEAMS, _over
from poe2_item_frame import game_family
from poe2_overlay_theme_art import mix_color
from poe2_sheet import REST, Sheet, Tab

STONE = "#17140f"  # the dark ground the labels blend with
LIGHT, CHIP = "#f0ede7", "#121315"
GONE_TEXT, GONE_EDGE = "#a5aab0", "#6a7078"
LARGEST, GONE_SIZE = 45, 32  # font sizes of a filter: the largest label; a hidden one, whatever the filter says
LETTER = .52  # logical pixels per size of a filter: 45 is 23 pixels high
PICTURE, HEAD, SIDE, TALL_BEAM = 62, 70, 22, 150  # logical pixels
LOW = 560  # a ground no higher than this has smaller pictures
BEAM = (56, 118)  # room above the first row for its pillars of light: on a low ground, and at most
NO_LOOT = ("Kein Filter von FilterBlade gefunden", "Kein Filter von FilterBlade gefunden", "No FilterBlade filter found")
SCALES = (1, .92, .84, .76, .68)  # of letters and pictures, where the drops that have to lie there need the room
LONG = .62  # share of the ground's width a single name may take before its letters get smaller
STONES = 6  # pictures of the ground kept, one per size


def _noise(dice, width, height, cell_x, cell_y):
    """Smooth noise from 0 to 1 for a small picture: random values on a grid, blended between."""
    across, down = width // cell_x + 2, height // cell_y + 2
    grid = [[dice.random() for _ in range(across)] for _ in range(down)]
    rows = []
    for y in range(height):
        row, part = divmod(y, cell_y)
        part /= cell_y
        upper, lower = grid[row], grid[row + 1]
        line = [a + (b - a) * part for a, b in zip(upper, lower)]
        rows.append([line[x // cell_x] + (line[x // cell_x + 1] - line[x // cell_x]) * (x % cell_x) / cell_x
                     for x in range(width)])
    return rows


def _stone_rows(width, height):
    """The ground: dark stone, lighter in the middle, made small and drawn large."""
    factor = max(4, math.ceil(min(width, height) / 130))
    wide, high = width // factor + 2, height // factor + 2
    dice = random.Random(22)
    layers = [(_noise(dice, wide, high, 26, 12), .34), (_noise(dice, wide, high, 9, 4), .3),
              (_noise(dice, wide, high, 2, 1), .22)]
    rows = []
    for y in range(high):
        line = bytearray()
        for x in range(wide):
            far = math.hypot((x / wide - .5) / .62, (y / high - .46) / .66)
            value = 1.62 - 1.0 * min(1.25, far) ** 2 + sum((layer[y][x] - .5) * share for layer, share in layers)
            line += bytes(max(8, min(74, round(part * value))) for part in (27, 24, 19))
        rows.append(bytes(line))
    return _magnify(rows, wide, factor), (wide - 1) * factor


def stone(master, width, height):
    """The ground as a picture, kept per Tk root: a round through the item filter's pages has five sizes. With two of
    them kept, each opening worked out two again (night run 23.12.2026)."""
    cache = master._root().__dict__.setdefault("_filter_stone", {})
    key = width, height
    if key not in cache:
        while len(cache) >= STONES:
            cache.pop(next(iter(cache)))
        rows, wide = _stone_rows(width, height)
        rows = [row[:width * 3] for row in rows[:height]]
        cache[key] = tk.PhotoImage(master=master._root(), data=_png_rows(rows, min(wide, width), 2), format="png")
    return cache[key]


def beam(master, color, width, height, strength=1.0):
    """A pillar of light, fading upwards."""
    cache = master._root().__dict__.setdefault("_filter_beams", {})
    key = color, width, height, strength
    if key not in cache:
        if len(cache) > 60:
            cache.clear()
        red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
        middle, core = (width - 1) / 2, width / 10
        across = [min(1.0, max(0.0, core + .5 - abs(x - middle)) + .34 * math.exp(-((x - middle) / (width / 5)) ** 2))
                  for x in range(width)]
        rows = []
        for y in range(height):
            share = 235 * strength * ((y + 1) / height) ** 1.35
            rows.append(b"".join(bytes((red, green, blue, round(share * part))) for part in across))
        cache[key] = tk.PhotoImage(master=master._root(), data=_png_rows(rows, width, 6), format="png")
    return cache[key]


def outer_corner(master, radius, color, which):
    """What lies outside a round corner, in the colour around the ground."""
    cache = master._root().__dict__.setdefault("_filter_corners", {})
    key = radius, color, which
    if key not in cache:
        rgb = bytes(int(color[index:index + 2], 16) for index in (1, 3, 5))
        rows = []
        for y in range(radius):
            line = b""
            for x in range(radius):
                far = math.hypot((radius - .5 - x) if "w" in which else x + .5 - 0,
                                 (radius - .5 - y) if "n" in which else y + .5 - 0)
                line += rgb + bytes((max(0, min(255, round(255 * (far - radius + .5)))),))
            rows.append(line)
        cache[key] = tk.PhotoImage(master=master._root(), data=_png_rows(rows, radius, 6), format="png")
    return cache[key]


def label_font(widget, px, size, shown=True):
    """The game's letters at a filter's font size."""
    family = game_family(widget) or "Segoe UI"
    height = max(11, px(size * LETTER))
    return (family, -height, "bold") if shown else (family, -height, "overstrike")


def label_size(canvas, px, text, size, shown=True):
    """(width, height) of a label."""
    font = label_font(canvas, px, size, shown)
    letter = -font[1]
    return measure(canvas, font, text) + 2 * round(letter * .55), linespace(canvas, font) + 2 * max(2, letter // 9)


def draw_label(canvas, px, x, y, text, look, *, ground=STONE, tags=(), size=None):
    """An item's label centred at x with its top at y; returns its box. canvas needs `paint` (LookCanvas). Any tab can
    draw one, such as the four levels of an item."""
    shown = look.shown
    size = size or (look.size if shown else GONE_SIZE)
    width, height = label_size(canvas, px, text, size, shown)
    x0, x1 = round(x - width / 2), round(x + width / 2)
    y0, y1 = round(y), round(y + height)
    edge = max(1, px(1.5))
    if shown:
        fill = _over(look.ground, ground)
        canvas.create_rectangle(x0, y0, x1, y1, fill=fill, width=edge,
                                outline=_over(look.border, ground) if look.border else fill, tags=tags)
        ink = _over(look.text, fill)
    else:
        canvas.create_rectangle(x0, y0, x1, y1, fill=ground, outline=GONE_EDGE, width=1, dash=(px(4), px(3)), tags=tags)
        ink = GONE_TEXT
    canvas.create_text(round(x), round((y0 + y1) / 2), text=text, fill=ink, font=label_font(canvas, px, size, shown),
                       tags=tags)
    return x0, y0, x1, y1


class Ground(LookCanvas):
    """See the module text."""

    def __init__(self, parent, owner, *, on_pick=None, head=None):
        super().__init__(parent, ground=STONE, px=owner.px, font=owner.font)
        self.owner, self.on_pick, self.head = owner, on_pick, head or (lambda: ())
        self.drops, self.picked, self.note = (), None, ""
        self.places, self.placed_for = {}, None  # index -> (middle, top), given out once per loot and size
        self.musts, self.least = frozenset(), 0
        self.names, self.picture, self.scale = {}, self.px(PICTURE), 1
        self.boxes, self.said, self.tops = {}, [], {}
        self.drawn, self.job = None, None
        self.bind("<Destroy>", lambda _event: self._cancel(), add="+")

    # Drawing --------------------------------------------------------------------------------------------------

    def _cancel(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None

    def _configured(self, event):
        size = event.width, event.height
        if size == self.drawn or min(size) <= 1:
            return
        self._cancel()
        if self.drawn is None:
            self.draw()
        else:
            self.job = self.after(REST, self.draw)

    def draw(self):
        self._cancel()
        self.render_at(self.winfo_width(), self.winfo_height())

    def show(self, drops, picked=None, note=""):
        self.drops, self.picked, self.note = tuple(drops), picked, note
        self.draw()

    def room_for(self, drops):
        """How many of these drops find room; nothing is drawn."""
        self.drops = tuple(drops)
        width, height = self.winfo_width(), self.winfo_height()
        if width > 1 and height > 1:
            self._arrange(width, height)
        return len(self.places)

    def render_at(self, width, height):
        """Draws at a size, also without a window on the screen."""
        if width <= 1 or height <= 1:
            return
        self.drawn = width, height
        self.paint.reset()
        self.commands.clear()
        self.boxes, self.said, self.tops = {}, [], {}
        self.paint.image(stone(self, width, height), 0, 0, "nw")
        self._arrange(width, height)
        for index, (middle, top) in self.places.items():
            self.boxes[index] = self._box(index, middle, top)
        for index in self.places:
            self._beam(index)
        for index in self.places:
            self._drop(index)
        if self.note:
            self._note(width, height)
        self._head(width)
        radius = self.px(18)
        for which, x, y in (("nw", 0, 0), ("ne", width, 0), ("sw", 0, height), ("se", width, height)):
            self.paint.image(outer_corner(self, radius, self.owner.palette.shell, which), x, y, which)

    def tag_at(self, x, y):
        # The whole place of a drop counts, not only its painted pixels.
        found = super().tag_at(x, y)
        if found or not self.on_pick:
            return found
        return next((f"drop{index}" for index, (x0, y0, x1, y1) in self.boxes.items()
                     if x0 <= x <= x1 and y0 <= y <= y1), None)

    # Places ---------------------------------------------------------------------------------------------------

    def _named(self, index, width):
        """(name, share of its letters): a name too long for the ground gets smaller letters before it is cut."""
        px, text, largest = self.px, self.drops[index].name(self.owner.language), LARGEST * self.scale
        room = (width - 2 * px(SIDE)) * (LONG if index and len(self.drops) > 2 else 1)
        share = 1.0
        while share > .5 and label_size(self, px, text, largest * share)[0] > room:
            share -= .04
        room = width - 2 * px(SIDE)
        letter = -label_font(self, px, largest * share)[1]
        return fit(self, label_font(self, px, largest * share), text, room - 2 * round(letter * .55)), share

    def _wanted(self):
        """(the drops that have to lie there, all of them as they are given room). First the Divine Orb, what the
        player chose or fetched, a piece of each kind of gear they wear, and the two orbs at the limit: the cheapest
        that shows and the dearest that does not. Then what shows, at last what is hidden."""
        drops = self.drops
        shown = [index for index in range(1, len(drops)) if drops[index].shown]
        shown.sort(key=self._rank)
        gone = [index for index in range(1, len(drops)) if not drops[index].shown]
        worn = {}
        for index in shown:
            klass = drops[index].item.item_class
            if drops[index].mine and klass in GEAR_CLASSES:
                worn.setdefault((klass in JEWELLERY_CLASSES, klass in WORN_ARMOUR), index)

        def orbs(indexes, side):
            return sorted((index for index in indexes if drops[index].item.item_class == "Stackable Currency"
                           and drops[index].item.base != GOLD and drops[index].price),
                          key=lambda index: side * drops[index].price)[:1]

        needed = list(dict.fromkeys((0, *sorted(self.musts), *worn.values(), *orbs(shown, 1))))
        gone = list(dict.fromkeys((*orbs(gone, -1), *gone)))
        if self.least:
            gone = gone[:max(2, self.least - len(shown) - 1)]
        return needed, list(dict.fromkeys((*needed, *gone[:1], *shown, *gone)))

    def _rank(self, index):
        """Pillars of light on top, what is gone at the bottom."""
        drop = self.drops[index]
        return (index != 0, not drop.shown, not (drop.look.beam and not drop.look.beam[1]), -drop.look.size, index)

    def _arrange(self, width, height):
        """Where each drop lies: rows of about the same length, each drop a little off its row. The letters get
        smaller only where what has to lie there would find no room."""
        key = tuple(drop.item for drop in self.drops), width, height, self.owner.language
        if key == self.placed_for and self.musts <= set(self.places):
            return
        self.placed_for, self.places, self.names = key, {}, {}
        if not self.drops:
            return
        px, low = self.px, height <= self.px(LOW)
        top = px(HEAD) + (px(BEAM[0]) if low else min(px(BEAM[1]), round(height * .17)))
        bottom, side, gap = px(16), px(SIDE), px(18)
        inner = width - 2 * side
        needed, wanted = self._wanted()
        best = None
        for scale in SCALES:
            self.scale = scale
            names = {index: self._named(index, width) for index in wanted}
            picture = px(PICTURE * scale * (.74 if low else 1))
            tall = label_size(self, px, "Orb", LARGEST * scale)[1] + px(6) + picture
            rows = max(1, int((height - top - bottom + px(12)) // (tall + px(12))))
            sizes = {index: max(picture, label_size(self, px, name, LARGEST * scale * share)[0])
                     for index, (name, share) in names.items()}
            packed = self._fill(wanted, sizes, rows, inner, gap)
            lying = {index for row in packed for index in row}
            if best is None or len(lying) > len(best[1]):
                best = scale, lying, names, picture, tall, rows, sizes, packed
            if self.musts <= lying and (not self.least or lying >= set(needed)
                                        and len(lying) >= min(self.least, len(wanted))):
                best = scale, lying, names, picture, tall, rows, sizes, packed
                break
        self.scale, lying, self.names, self.picture, tall, rows, sizes, packed = best
        first = packed[0]
        first.insert(len(first) // 2, first.pop(0))
        dice = random.Random(repr([self.drops[index].item.base for index in sorted(lying)]))
        pitch = (height - top - bottom + px(12)) / max(len(packed), min(rows, len(packed) + 1))
        for number, row in enumerate(packed):
            free = inner - sum(sizes[index] for index in row) - gap * (len(row) - 1)
            shares = [dice.uniform(.6, 1.4) for _ in range(len(row) + 1)]
            x = side + free * shares[0] / sum(shares)
            for place, index in enumerate(row):
                sway = dice.random() * max(0, min(pitch - tall - px(12), px(40)))
                self.places[index] = (round(x + sizes[index] / 2), round(top + number * pitch + sway))
                x += sizes[index] + gap + free * shares[place + 1] / sum(shares)

    def _fill(self, wanted, sizes, rows, inner, gap):
        """Rows of the drops that find room, given out in this order."""
        lying, packed = [], [wanted[:1]]
        for index in wanted:
            tried = sorted([*lying, index], key=self._rank)
            found = self._pack(tried, sizes, rows, inner, gap)
            if found is not None:
                lying, packed = tried, found
        return packed

    @staticmethod
    def _pack(order, sizes, rows, inner, gap):
        """The drops in at most `rows` rows no longer than `inner`, as even as they get; None when they do not fit."""
        total = sum(sizes[index] + gap for index in order)
        for step in range(13):
            limit = total / rows + (inner - total / rows) * step / 12
            packed, used = [], inner + 1
            for index in order:
                if used + gap + sizes[index] > limit or not packed:
                    packed.append([])
                    used = -gap
                packed[-1].append(index)
                used += gap + sizes[index]
            if len(packed) <= rows and total / rows <= inner:
                return packed
        return None

    def _letters(self, index):
        look = self.drops[index].look
        return (look.size if look.shown else GONE_SIZE) * self.names[index][1] * self.scale

    def _box(self, index, middle, top):
        px, look = self.px, self.drops[index].look
        width, height = label_size(self, px, self.names[index][0], self._letters(index), look.shown)
        slot = label_size(self, px, "Orb", LARGEST * self.scale)[1]
        # A smaller label hangs just above its picture, so the pair stays together.
        self.tops[index] = top + slot - height
        half = max(width, self.picture) / 2
        return round(middle - half), top + slot - height, round(middle + half), top + slot + px(6) + self.picture

    # One drop -------------------------------------------------------------------------------------------------

    def _beam(self, index):
        look, px = self.drops[index].look, self.px
        if not look.shown or not look.beam:
            return
        color, short = look.beam
        middle, bottom = self.places[index][0], self.tops[index]
        half = px(8)
        # It may pass behind a picture above, never through a label.
        above = [box[3] - self.picture for other, box in self.boxes.items() if other != index and box[3] <= bottom
                 and box[0] < middle + half and box[2] > middle - half]
        height = min(px(TALL_BEAM if not short else TALL_BEAM * .55), bottom - max([px(HEAD), *above]) - px(4))
        if height >= px(18):
            self.paint.image(beam(self, BEAMS.get(color, BEAMS["White"]), px(56), height, .7 if short else 1.0),
                             middle, bottom, "s")

    def _drop(self, index):
        px, drop, middle, name = self.px, self.drops[index], self.places[index][0], self.names[index][0]
        tags = (f"drop{index}",)
        x0, y0, x1, y1 = self.boxes[index]
        ground = STONE
        if index == self.picked:
            ground = SELECT
            self.paint.box(x0 - px(9), y0 - px(9), x1 + px(9), y1 + px(6), px(16), SELECT, over=STONE, tags=tags)
        shade = 1.0 if drop.shown else .38
        size = self.picture if drop.shown else self.picture - px(6)
        self.paint.image(build_icon(self, drop_art(drop), size, shade=shade, limit=220), middle,
                         y1 - self.picture / 2, tags=tags)
        draw_label(self, px, middle, y0, name, drop.look, ground=ground, tags=tags, size=self._letters(index))
        self.said.append(name)
        if self.on_pick:
            self.click(tags[0], lambda: self.on_pick(index))

    def _note(self, width, height):
        """A few words in the middle: the first loot is on its way, or what went wrong."""
        self.said.append(self.note)
        self.create_text(width // 2, height // 2, text=self.note, fill=LIGHT, font=self.font(13), justify="center",
                         width=max(1, width - 2 * self.px(40)))

    # The chips above ------------------------------------------------------------------------------------------

    def _head(self, width):
        px, entries = self.px, [entry for entry in self.head() if entry]
        side, gap = px(18), px(10)
        size = 12
        while size > 9 and sum(self._chip_width(entry, size) + gap for entry in entries) > width - 2 * side:
            size -= 1
        if sum(self._chip_width(entry, size) + gap for entry in entries) > width - 2 * side:
            entries = [entry for entry in entries if entry.get("command")]  # words that only name the picture go
        left, right = side, width - side
        for entry in entries:
            if entry.get("side") != "right":
                left += self._chip(entry, left, size) + gap
        for entry in reversed(entries):
            if entry.get("side") == "right":
                right -= self._chip_width(entry, size)
                self._chip(entry, right, size)
                right -= gap

    def _chip_width(self, entry, size):
        px, font = self.px, self.font(size, "bold")
        if "segments" in entry:
            return sum(measure(self, font, text) + 2 * px(16) for _key, text in entry["segments"]) + 2 * px(4)
        return measure(self, font, entry["text"]) + 2 * px(18) + (px(28) if entry.get("sign") else 0)

    def _chip(self, entry, x, size):
        px, font, width = self.px, self.font(size, "bold"), self._chip_width(entry, size)
        y0, y1 = px(16), px(16) + px(44)
        middle = (y0 + y1) // 2
        if "segments" in entry:
            self.paint.box(x, y0, x + width, y1, px(22), CHIP, over=STONE)
            left = x + px(4)
            for key, text in entry["segments"]:
                right, tag = left + measure(self, font, text) + 2 * px(16), f"segment:{key}"
                chosen = key == entry.get("chosen")
                fill = SELECT if chosen else CHIP
                self.paint.box(left, y0 + px(4), right, y1 - px(4), px(18), fill, over=CHIP, tags=(tag,))
                self.create_text(round((left + right) / 2), middle, text=text, font=font, tags=(tag,),
                                 fill=LIGHT if chosen else "#b3b6ba")
                self.said.append(text)
                self.click(tag, lambda key=key: entry["command"](key))
                left = right
            return width
        tag = f"chip:{entry['text']}"
        tags = (tag,) if entry.get("command") else ()
        self.paint.box(x, y0, x + width, y1, px(22), CHIP, over=STONE, tags=tags)
        left = x + px(18)
        if entry.get("sign"):
            self.paint.image(hud_icon(self, entry["sign"], px(19), LIGHT), left + px(9), middle, tags=tags)
            left += px(28)
        self.create_text(left, middle, text=entry["text"], anchor="w", fill=LIGHT, font=font, tags=tags)
        self.said.append(entry["text"])
        if tags:
            self.click(tag, entry["command"])
        return width


class Page:
    """A sheet on the window's own ground that fills its place and scrolls where it is too long: content(sheet, width)
    draws the cards itself and returns the height; sheet.room is the height there is. The scroll bar has a gutter of
    10 logical pixels at the right."""

    def __init__(self, parent, owner, content, gutter=True):
        colors, px = owner.palette, owner.px
        self.scroll = SlimScroll(parent, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.frame = self.scroll.frame
        self.sheet = Sheet(self.scroll.body, owner, content, colors.shell)
        self.sheet.pack(fill="x")
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.sheet)
        if not gutter:  # cards up to the edge; the bar of a page too long for its place lies over them
            canvas, slot = self.scroll.canvas, self.scroll.slot
            canvas.bind("<Configure>", lambda event: canvas.itemconfigure(slot, width=event.width))
        self.scroll.canvas.bind("<Configure>", self.resized, add="+")

    def resized(self, event):
        if event.height != self.sheet.room:
            self.sheet.room = event.height
            self.sheet.follow()

    def draw(self):
        self.sheet.draw()

    def top(self):
        self.scroll.canvas.yview_moveto(0)


class FilterTab(Tab):
    """A tab of the item filter window (poe2_filter_window). `owner` is the window: palette, looks, px, font, hint,
    language, notice, and show_page(key) to lead to another page. `state` (poe2_filter_state) is all it reads and
    changes. The window calls changed(what) while the tab shows, and once when it comes to show."""

    def __init__(self, owner, parent):
        self.state, self.pages, self.grounds = owner.state, [], []
        super().__init__(owner, parent)

    def w(self, names, /, **values):
        """One of (de, hybrid, en), filled in."""
        return words(names, self.owner.language).format(**values)

    def page(self, content, parent=None, gutter=True):
        page = Page(parent or self.frame, self.owner, content, gutter)
        self.pages.append(page)
        return page

    def ground(self, parent=None, **options):
        ground = Ground(parent or self.frame, self.owner, **options)
        self.grounds.append(ground)
        return ground

    def changed(self, what):
        """"plan": an answer, rule or price changed, the loot follows; "loot": the drops are there; "pick": another
        drop is chosen; "saved": the filter was written; "show": the tab comes to show."""
        self.refresh()

    def show_loot(self, ground):
        """The state's drops on a ground, or what keeps them away."""
        state = self.state
        note = "" if state.ready else state.error or ("" if state.result is None else self.w(NO_LOOT))
        ground.show(state.drops, state.index if ground.on_pick else None, note)

    def refresh(self):
        super().refresh()
        for page in self.pages:
            page.draw()
        for ground in self.grounds:
            self.show_loot(ground)

    def sheets(self):
        return [*super().sheets(), *(page.sheet for page in self.pages)]
