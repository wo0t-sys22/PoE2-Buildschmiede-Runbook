"""The detailed price check as Fabi chose it on 27.12.2026 (L349: "C mit A so wie du es vorgeschlagen hast"), close to
Exiled Exchange 2, and calmer since 28.12.2026 (his choice A: one line for each modifier).

A brand line with league and view, the item with one quiet line and poe.ninja's price of a unique, its base, sockets and
levels as chips, then the modifiers: a box, a short tag ("P1", "S3", "Imp"), the text, the padlock and Min and Max as
fields. A click on the tag opens what the line leaves out: the bar with the roll, on which one drags the bound, the tiers
and a tolerance of the row's own. The search button stands right below the last row, in
line with the boxes: click, click, click, and further down to the search. Neither a tick nor a search moves a row, the
button or the window's top (Fabi, 27.12.2026); whatever a search brings stands below. A listing takes one line.

DetailMixin lays that out on the search state of TradeDialog; DetailView is "Ausführlich", ColumnsView (poe2_price_views)
puts the listings beside the modifiers, VerdictView the price between the chips and the rows.
"""

from copy import copy
from decimal import Decimal
import re
from time import monotonic
import tkinter as tk
from tkinter import ttk

from poe2_atlas_looks import LookCanvas, Painter, fit, linespace, measure
from poe2_build_art import build_icon, socket_icon
from poe2_build_import_interface_controls import PlanMenu, RoundCard, Switch, ground_of
from poe2_build_import_interface_workspace import plan_palette
from poe2_build_items import RANGE, display_lines
from poe2_hud_icons import hud_icon
from poe2_item_actions import (DEFAULT_WAY, _market_roll_text, less_is_better, listing_age, market_affix_choices, market_exact,
                               market_sockets, market_summed_parts, market_tier_ladder, market_own_value,
                               market_unmatched_lines)
from poe2_item_actions_ui import TradeDialog, _plan_theme
from poe2_item_finder_mini import WeightedFormMixin
from poe2_item_source import chip_words, item_source
from poe2_language import span_text
from poe2_market import market_unit_art
from poe2_money import show_money
from poe2_overlay_controls import FlowRow, MarginScrollbar, brand_icon, overwrite_on_click, round_off, title_close
from poe2_overlay_theme_art import mix_color
from poe2_price_modes import second_mode
from poe2_price_order import OrderMixin
from poe2_price_summary import price_text
from poe2_price_verdict import Roll
from poe2_pseudo_list import GOLD, PROPERTIES, OwnLines, PseudoList, pseudo_rows
from poe2_tier_ladder import bound_value
from poe2_weighted_ui import WORDS as WEIGHTED_WORDS, points_differ, weighted_link
from poe2_well_of_souls import veiled_side, veiled_sides

CHIP_TALL, CHIP_PAD, CHIP_ROUND = 26, 10, 9
# A row: its height, its box, its column of tags and the gap between its parts in logical pixels, and the sizes of its
# writing (Fabi, 28.12.2026: "immer noch zu unruhig", "bei 100 % zu groß"; draft A, one line for each modifier).
ROW_TALL, BOX, TAG_ROOM, TAG_GAP, GAP = 33, 14, 46, 4, 9
# How low the rows may get in a list that also shows what its ticks would bring in (close_rows, 01.01.2027).
ROW_LEAST = 26
ROW_POINTS, TAG_POINTS, FIELD_POINTS = 11, 9, 10
LEAST_TEXT = 130  # the least room of a row's text beside its fields
# The room of a listing's price in its line.
OFFER_PRICE = 84
# How many rows the window built ahead has ready, and the pause between two of them in ms.
ROWS_AHEAD, STOCK_PAUSE = 15, 15
ROLLED = re.compile(r"(\d+(?:[.,]\d+)?)" + RANGE.pattern.replace(r"\.\d", r"[.,]\d"))


def close_rows(rows, more, tall, least):
    """The height of each row, so that a list of `rows` and `more` takes no more room than `rows` alone would at `tall`:
    the window does not grow for what stands there ahead of a tick (01.01.2027). Never below `least`. A row is (the
    height of a text that breaks or 0, what stands below it), as such a row does not get lower."""
    def room(every, height):
        return sum(max(height, fixed) + below for fixed, below in every)

    most = room(rows, tall)
    return next((height for height in range(tall, least, -1) if room([*rows, *more], height) <= most), min(tall, least))


def row_range(row):
    """The Roll of a line whose copy names its range, "104(90-125)% increased Armour": the item's own value and both ends
    as GGG's Trade counts them, a line of two numbers by its mean. None without a range."""
    found = [tuple(Decimal(part.replace(",", ".")) for part in match) for match in ROLLED.findall(row.text)]
    if not found or "|" in row.id:
        return None
    own = market_own_value(row)
    value, low, high = (sum(numbers) / len(found) for numbers in zip(*found))
    low, high = min(low, high), max(low, high)
    if own is None or low == high:
        return None
    if own < 0 < value:
        value, low, high = -value, -high, -low
    # GGG counts some lines in another unit than the item prints them.
    if abs(Decimal(str(own)) - value) > Decimal(".51"):
        return None
    return Roll(float(value), float(low), float(high), less_is_better(row))


class LineTitle(tk.Frame):
    """The brand line in one row: icon, function, then league and view (`detail`), which go below the function where the
    room ends. Answers like the BrandTitle it stands in for."""

    def __init__(self, parent, name, *, px, family, points, text, icon=26):
        bg = parent.cget("bg")
        super().__init__(parent, bg=bg)
        self.px = px
        self.image = brand_icon(self, px(icon))
        self.mark = tk.Label(self, image=self.image or "", bg=bg, bd=0, padx=0, pady=0)
        self.mark.grid(row=0, column=0, rowspan=2, padx=(0, px(9)))
        self.name = tk.Label(self, text=name, bg=bg, fg=text, bd=0, padx=0, pady=0, font=(family, points, "bold"))
        self.name.grid(row=0, column=1, sticky="w")
        self.detail = tk.Frame(self, bg=bg)
        self.beside = None

    def first(self):
        """The width up to the function's end."""
        return (self.image.width() + self.px(9) if self.image is not None else 0) + self.name.winfo_reqwidth()

    def show_detail(self, shown=True):
        if not shown:
            self.detail.grid_remove()
        elif self.beside is not None:
            self.detail.grid()

    def fit(self, room, needed=0):
        beside = self.first() + self.px(12) + needed <= room
        if beside != self.beside:
            self.beside = beside
            self.detail.grid(row=0 if beside else 1, column=2 if beside else 1, sticky="w",
                             padx=(self.px(12) if beside else 0, 0))

    def set_name(self, name):
        self.name.configure(text=name)

    def grips(self):
        return self, self.mark, self.name, self.detail


class Chip(LookCanvas):
    """A rounded word to press, as wide as what it says: parts are (text, colour, bold) or pictures. Blue once `lit`.
    `still`: it only shows something, a click does nothing; `fade` how far it steps back into the ground meanwhile. A
    chip whose words change keeps its place with a width of its own (`least`)."""

    def __init__(self, dialog, parent, press=None, *, points=10, tall=CHIP_TALL, pad=CHIP_PAD, fill=None, tip=None):
        super().__init__(parent, ground=ground_of(parent), px=dialog.px, height=dialog.px(tall),
                         font=lambda size, *style: (dialog.family, dialog.pt(size), *style))
        self.dialog, self.press_chip, self.points, self.tall, self.pad = dialog, press, points, tall, pad
        # A chip on the page is a little quieter than a card, one on a card as light as a field.
        self.rest = fill or (dialog.page_chip if self.ground != dialog.panel else dialog.field)
        self.parts, self.lit, self.over, self.tip = (), False, False, tip
        self.still, self.fade, self.least = False, 0, 0
        self.inline_links = False
        self.bind("<Enter>", lambda _event: self._light(True), add="+")
        self.bind("<Leave>", lambda _event: self._light(False), add="+")

    @property
    def text(self):
        return "".join(part[0] for part in self.parts if isinstance(part, tuple))

    def show(self, *parts, lit=False, still=False, fade=0):
        if (parts, lit, still, fade) != (self.parts, self.lit, self.still, self.fade):
            self.parts, self.lit, self.still, self.fade = parts, lit, still, fade
            self.configure(width=max(self.least, self._needs()))
            self.draw()
        return self

    def _font(self, part):
        return self.font(self.points, "bold") if part[2] else self.font(self.points)

    def _needs(self):
        return 2 * self.px(self.pad) + sum(
            measure(self, self._font(part), part[0]) if isinstance(part, tuple) else part.width() for part in self.parts)

    @property
    def cut(self):
        """Whether its words have no room and end in dots."""
        return self.winfo_width() < self._needs()

    def _light(self, over):
        if self.press_chip is None:
            return
        self.over = over
        if not self.still:
            self.draw()
        if self.tip is not None:
            if over and (tip := self.tip() if callable(self.tip) else self.tip):
                self.dialog._tip_later(self, tip)
            else:
                self.dialog._hide_tip()

    def invoke(self):
        if self.press_chip is not None and not self.still:
            self.dialog._hide_tip()  # a chip that goes with its click hears no <Leave>
            self.press_chip()

    def render(self, width):
        height = max(self.px(self.tall), linespace(self, self.font(self.points, "bold")) + self.px(4))
        if not self.parts:
            return height
        fill = self.dialog.active if self.lit else self.rest
        if self.over and not self.still:
            fill = mix_color(fill, self.dialog.colors.text, .08)
        if self.fade:
            fill = mix_color(fill, self.ground, self.fade)
        if fill != self.ground:
            self.paint.box(0, 0, width, height, self.px(CHIP_ROUND), fill, tags=("chip",))
        x, room = self.px(self.pad) + max(0, width - self._needs()) // 2, width - 2 * self.px(self.pad)
        for part in self.parts:
            if isinstance(part, tuple):
                font = self._font(part)
                text = fit(self, font, part[0], room)
                self.create_text(x, height / 2, text=text, anchor="w", fill=part[1], font=font, tags=("chip",))
                used = measure(self, font, text)
            else:
                self.paint.image(part, x, height / 2, anchor="w", tags=("chip",))
                used = part.width()
            x, room = x + used, max(0, room - used)
        if self.press_chip is not None and not self.still:
            self.click("chip", self.invoke)
        return height


class Tabs(LookCanvas):
    """Pseudo | Base Item | Crafting on one bar, so that they read as buttons (Fabi, 28.12.2026), the open one blue."""
    TALL, POINTS, PAD, EDGE = 36, 12, 16, 2  # larger since 31.12.2026 (Fabi)

    def __init__(self, dialog, parent, pick):
        super().__init__(parent, ground=ground_of(parent), px=dialog.px, height=dialog.px(self.TALL),
                         font=lambda size, *style: (dialog.family, dialog.pt(size), *style))
        self.dialog, self.pick, self.entries, self.chosen = dialog, pick, (), None
        self.track = dialog.shell if self.ground == dialog.panel else dialog.panel
        self.inline_links = False

    def show(self, entries, chosen):
        """entries: (key, title)."""
        entries = tuple(entries)
        if (entries, chosen) != (self.entries, self.chosen):
            self.entries, self.chosen = entries, chosen
            self.configure(width=sum(self._cells()) + 2 * self.px(self.EDGE))
            self.draw()

    def _cells(self):
        """Each as wide as in bold: opening one moves none."""
        return [measure(self, self.font(self.POINTS, "bold"), title) + 2 * self.px(self.PAD)
                for _key, title in self.entries]

    def render(self, width):
        px, bold = self.px, self.font(self.POINTS, "bold")
        height, x = max(px(self.TALL), linespace(self, bold) + px(8)), px(self.EDGE)
        self.paint.box(0, 0, width, height, px(9), self.track)
        for (key, title), cell in zip(self.entries, self._cells()):
            on, tag = key == self.chosen, f"tab_{key}"
            if on:
                self.paint.box(x, px(self.EDGE), x + cell, height - px(self.EDGE), px(8), self.dialog.active,
                               over=self.track, tags=(tag,))
            else:
                self.create_rectangle(x, 0, x + cell, height, outline="", fill="", tags=(tag,))
            self.create_text(x + cell / 2, height / 2, text=title, tags=(tag,),
                             fill=self.dialog.colors.text if on else self.dialog.colors.muted,
                             font=bold if on else self.font(self.POINTS))
            self.click(tag, lambda key=key: self.pick(key))
            x += cell
        return height


class HeadRow(tk.Frame):
    """What stands at the left of a card's head one after the other, and `rights` at its right end. Where a narrow window
    or a large writing leaves no room, the right ones go on in the next line, the left ones only among themselves."""

    def __init__(self, parent, px, gap=6):
        super().__init__(parent, bg=ground_of(parent), height=1)
        self.px, self.gap, self.lefts, self.rights, self.job = px, px(gap), [], [], None
        self.bind("<Configure>", self.reflow)

    def show(self, lefts, rights):
        """Which parts stand in the row now."""
        for part in (*self.lefts, *self.rights):
            if part.winfo_exists() and part not in lefts and part not in rights:
                part.place_forget()
        self.lefts, self.rights = list(lefts), list(rights)
        self.reflow()

    def reflow(self, _event=None):
        if self.job is None:
            self.job = self.after_idle(self._layout)

    def _layout(self):
        self.job = None
        width = self.winfo_width()
        if width <= 1:
            return
        rows, x = [[]], 0
        for part in self.lefts:
            need = min(width, part.winfo_reqwidth())
            if x and x + need > width:
                rows.append([])
                x = 0
            rows[-1].append((part, x, need))
            x += need + self.gap
        # All of them beside the left ones, else as many a line as it holds.
        needs = [(part, min(width, part.winfo_reqwidth())) for part in self.rights]
        lines, room = [[]], width - x
        if needs and sum(need for _part, need in needs) + self.gap * (len(needs) - 1) > room and x:
            lines, room = [[], []], width
        for part, need in needs:
            used = sum(taken + self.gap for _part, taken in lines[-1])
            if lines[-1] and used + need > room:
                lines.append([])
                room = width
            lines[-1].append((part, need))
        for index, line in enumerate(lines):
            left = width - sum(need for _part, need in line) - self.gap * max(0, len(line) - 1)
            if index:
                rows.append([])
            for part, need in line:
                rows[-1].append((part, left, need))
                left += need + self.gap
        y = 0
        for row in rows:
            tall = max((part.winfo_reqheight() for part, *_ in row), default=0)
            for part, x, need in row:
                part.place(x=x, y=y + (tall - part.winfo_reqheight()) // 2, width=need, height=part.winfo_reqheight())
            y += tall + self.gap
        height = max(1, y - self.gap)
        if int(self.cget("height")) != height:
            self.configure(height=height)

    def destroy(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        super().destroy()


class SourceWords(tk.Label):
    """"Base droppt ab Level 40 ⓘ" at the end of the item's quiet line. In a narrow window the map stays in the tooltip
    and a long name ends in "…"."""

    def __init__(self, dialog, strip, words, rest):
        super().__init__(strip, bg=strip.cget("bg"), fg=dialog.colors.muted, bd=0, padx=0, pady=0, cursor="hand2",
                         font=(dialog.family, dialog.pt(10)), compound="right")
        self.words, self.rest, self.shown = words, rest, (words, rest)
        self.sign = hud_icon(self, "info", dialog.px(13), dialog.colors.muted)
        self.configure(text=words + rest + " ", image=self.sign)

    def fit_font(self):
        """What the line has room for; FlowRow asks before it places its parts. Whether that changed."""
        font = self.cget("font")
        room = self.master.winfo_width() - self.sign.width() - 2 * measure(self, font, " ")
        rest = self.rest if measure(self, font, self.words + self.rest) <= room else ""
        shown = fit(self, font, self.words, room), rest
        if shown == self.shown:
            return False
        self.shown = shown
        self.configure(text="".join(shown) + " ")
        return True


class SearchButton(ttk.Button):
    """The search below the last row, with a twin in the foot that shows while this one is scrolled out of sight."""
    twin = None

    def configure(self, cnf=None, **options):
        shared = {key: options[key] for key in ("text", "state") if key in options}
        if shared and self.twin is not None and self.twin.winfo_exists():
            self.twin.configure(**shared)
        return super().configure(cnf, **options)


class RollBar(tk.Canvas):
    """What a modifier can roll, from its least to its most: light where the search looks, a white mark at the item's own
    value. Dragging sets the bound the search uses, the minimum, or the maximum where less is better."""
    TALL = 17

    def __init__(self, dialog, parent, moved):
        super().__init__(parent, bg=ground_of(parent), width=1, height=dialog.px(self.TALL), bd=0, highlightthickness=0,
                         cursor="sb_h_double_arrow")
        self.dialog, self.moved, self.controls, self.roll, self.places = dialog, moved, None, None, 0
        self.ground = self.cget("bg")
        self.paint, self.seen, self.dragging = Painter(self), None, False
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._drop)

    def take(self, controls, roll):
        self.controls, self.roll = controls, roll
        self.places = max(self._places(value) for value in (roll.value, roll.low, roll.high))

    def release(self):
        self.controls = self.roll = self.seen = None
        self.dragging = False

    @staticmethod
    def _places(value):
        return min(2, len(f"{value:g}".partition(".")[2]))

    def _at(self, value, width):
        share = (float(value) - self.roll.low) / (self.roll.high - self.roll.low)
        return round(max(0, min(1, share)) * width)

    def draw(self):
        width, dialog, px = self.winfo_width(), self.dialog, self.dialog.px
        if width <= 1 or self.controls is None:
            return
        checked = bool(self.controls.checked.get())
        lower, upper = (bound_value(variable.get()) for variable in (self.controls.minimum, self.controls.maximum))
        look = width, checked, lower, upper
        if look == self.seen:
            return
        self.seen = look
        font = dialog.family, dialog.pt(9), "bold"
        height = max(px(self.TALL), linespace(self, font) + 1)
        if int(self.cget("height")) != height:
            self.configure(height=height)
        self.paint.reset()
        text, panel, radius = dialog.colors.text, self.cget("bg"), px(5)
        ground, fill = mix_color(panel, text, .1), mix_color(panel, text, .52 if checked else .25)
        self.paint.box(0, 0, width, height, radius, ground)
        left = 0 if lower is None else self._at(lower, width)
        right = width if upper is None else self._at(upper, width)
        if right - left > 2 and (lower is not None or upper is not None):
            self.paint.box(left, 0, right, height, radius, fill, over=ground)
            for start, end, end_of_bar in ((left, left + radius, left == 0), (right - radius, right, right == width)):
                if not end_of_bar and right - left > 2 * radius:
                    self.create_rectangle(start, 0, end, height, fill=fill, width=0)
        else:
            left = right = -1
        dark = mix_color(dialog.colors.shell, "#000000", .2)
        mark = max(px(2), min(width - px(2), self._at(self.roll.value, width)))
        half = max(1, px(3) / 2)
        # The item's own mark pushes a number aside instead of covering it, and so does an end of the light part, where
        # one colour is not readable on both sides. A number without room in its half of a short bar stays away.
        in_way = [(mark - half - px(3), mark + half + px(4))]
        if checked and right > left:
            in_way += [(edge, edge + px(3)) for edge in (left, right) if 0 < edge < width]
        for value, end in ((self.roll.low, 1), (self.roll.high, -1)):
            word = dialog._number(value)
            wide = measure(self, font, word)
            start = px(7) if end == 1 else width - px(7) - wide
            for low, high in sorted(in_way, reverse=end == -1):
                if low < start + wide and high > start:
                    start = high if end == 1 else low - wide
            if start + wide > width / 2 if end == 1 else start < width / 2:
                continue
            lit = left <= start + wide / 2 <= right
            self.create_text(start, height / 2, text=word, anchor="w", font=font,
                             fill=dark if lit and checked else text if lit else dialog.colors.muted)
        self.create_rectangle(mark - half - 1, 0, mark + half + 1, height, fill=dark, width=0)
        self.create_rectangle(mark - half, 0, mark + half, height, fill=text, width=0)

    def value_at(self, x):
        width = max(1, self.winfo_width())
        value = self.roll.low + max(0, min(1, x / width)) * (self.roll.high - self.roll.low)
        return round(value, self.places)

    def _drag(self, event):
        if self.controls is None:
            return
        self.dragging = True
        self.moved(self.controls, self.value_at(event.x), self.roll.less, False)
        self.draw()

    def _drop(self, event):
        if self.dragging:
            self.dragging = False
            self.moved(self.controls, self.value_at(event.x), self.roll.less, True)


class RowTag(tk.Canvas):
    """The narrow first column of a row: what it is and its tier, "P1", "P1 S3", "Imp", each word in its colour."""

    def __init__(self, parent, *, font, bg, width, height):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=width, height=height, cursor="hand2",
                         takefocus=False)
        self.font, self.height, self.words, self.items = font, height, (), []

    @property
    def text(self):
        return " ".join(word for word, _color in self.words)

    def show(self, words, gap):
        if words == self.words:
            return
        self.words, x = words, 0
        while len(self.items) < len(words):
            self.items.append(self.create_text(0, 0, anchor="w", font=self.font))
        for index, item in enumerate(self.items):
            word, color = words[index] if index < len(words) else ("", "")
            self.itemconfigure(item, text=word, fill=color)
            self.coords(item, x, self.height / 2)
            x += measure(self, self.font, word) + gap


class DetailRow:
    """One modifier in one line: box, tag, text, padlock and the two fields. What it can roll, its tiers and its own
    tolerance wait in the panel a click on the tag opens. Its widgets outlive the item: `take` puts a modifier into them,
    `release` takes everything of it out again (DetailRows.spare)."""

    def __init__(self, rows):
        self.rows, self.controls, self.roll, self.text = rows, None, None, ""
        dialog = self.dialog = rows.dialog
        px, ground = dialog.px, rows.ground
        holder = self.holder = tk.Frame(rows.box, bg=ground)
        holder.detail_row = self
        holder.columnconfigure(5, weight=1)
        # Its caption is empty and as small as can be: the row's height goes by its text and its fields.
        self.toggle = ttk.Checkbutton(holder, cursor="hand2", takefocus=False, variable="",
                                      style=dialog._check(ground, gap=False, tinted=True, box=BOX, points=1),
                                      command=lambda: rows.clicked(self.controls))
        self.toggle.grid(row=0, column=0, sticky="ns", padx=(0, px(GAP)))
        self._explains(self.toggle)
        self.toggle.bind("<Button-1>", lambda _event: dialog._hide_tip(), add="+")  # what it says changes with the click
        tag = self.tag = RowTag(holder, font=rows.tag_font, bg=ground, width=rows.tag_room(),
                                height=linespace(holder, rows.tag_font))
        tag.grid(row=0, column=1, padx=(0, px(GAP)))
        tag.bind("<Button-1>", lambda _event: self.open())
        self._explains(tag)
        # The text as {coloured stat word or not: widget}, made when first asked for.
        self.captions, self.caption, self.lock, self.pair, self.sign = {}, None, None, (), None
        self.omen_sign = self.bar = self.remove = None
        self.fields, self.art, self.extras, self.words, self.covered, self.rests = (), 0, [], "", False, False
        # The room of the text, and the line below it that holds the fields in a narrow column (_place_fields).
        self.wrap, self.below, self.under = None, False, None
        self.tall, self.air = None, None
        self.stand(px(ROW_TALL))

    def breaks(self):
        """Whether the text takes more than one line."""
        return self.caption.winfo_reqheight() > 1.5 * self.rows.line

    def needs(self):
        """(the height of a text that breaks or 0, the fields below it), for close_rows."""
        px = self.dialog.px
        return (self.caption.winfo_reqheight() + 2 * px(3) if self.breaks() else 0,
                self.rows.field_most + px(5) if self.below and self.fields else 0)

    def stand(self, tall):
        """As high as `tall` pixels, its one line of text with less air where that is little."""
        if tall != self.tall:
            self.tall = tall
            self.holder.rowconfigure(0, minsize=tall)
        if self.caption is not None:
            most = self.dialog.px(3)
            air = most if self.breaks() else min(most, max(0, tall - self.caption.winfo_reqheight()) // 2)
            if (self.caption, air) != self.air:
                self.air = self.caption, air
                self.caption.grid_configure(pady=air)

    def _explains(self, widget):
        widget.bind("<Enter>", lambda _event: self.controls is not None and self.dialog._tip_later(
            widget, self.tip(), above=self.holder), add="+")
        widget.bind("<Leave>", lambda _event: self.dialog._hide_tip(), add="+")

    def stock(self):
        """What most modifiers need, made ahead."""
        for coloured in (False, True):
            self._caption(coloured)
        self._make_fields()
        # Laid out once as a row with all of it, so the screen has made every part of it.
        self._caption(True).grid()
        self.dialog.window.update_idletasks()
        self.captions[True].grid_remove()

    def take(self, controls):
        dialog, px = self.dialog, self.dialog.px
        self.controls, modifier = controls, controls.modifier
        controls.holder = controls.tile = self.holder
        controls.bounds, controls.inputs, controls.details, controls.lock = None, [], None, None
        self.roll, self.covered = self.rows.roll_of(controls), False
        self.toggle.configure(variable=controls.checked)
        self.art = self._rune_art()
        # The panel says the range, the text only the item's own value.
        shown = (dialog._row_text(modifier) if controls.side in dialog.COMPUTED
                 else dialog._line_text(_market_roll_text(modifier.text)))
        # The game breaks a long line where its own window ends.
        shown = self.text = re.sub(r"\n(?=[a-z])", " ", shown)
        self._show_caption(modifier, shown)
        self._draw_signs()
        if "|" not in modifier.id and (re.search(r"\d", shown) or controls.added and "#" in shown):
            self._show_fields()
        elif self.pair:
            self._place_fields(False)  # the item before may have had them below its text
            for part in (self.lock, *self.pair):
                part.grid_remove()
        if controls.added:
            remove = self.remove = dialog._button(self.holder, "", lambda: dialog._remove_affix(controls))
            remove.image = hud_icon(remove, "close", px(10), dialog.colors.text)
            remove.configure(image=remove.image, padding=(px(5), px(3)))
            remove.grid(row=0, column=9, padx=(px(4), 0))
            self.extras.append(remove)
        self.wrap = None
        self.fit(self.rows.wide)
        return self

    def release(self):
        """Nothing of the modifier stays: the row waits for another one."""
        controls, self.controls, dialog = self.controls, None, self.dialog
        if controls is None:
            return
        if controls.bounds is not None and controls.bounds.winfo_exists():
            controls.bounds.destroy()
        controls.holder = controls.tile = controls.bounds = controls.details = controls.lock = None
        controls.inputs = []
        self.toggle.configure(variable="")
        if self.fields and dialog.window.focus_lastfor() in self.fields:
            dialog.window.focus_set()  # as after the end of the field one wrote in
        for field in self.fields:
            field.configure(textvariable="")
            field.delete(0, "end")
            if field.hint is not None:  # made anew where the next item has an open bound: most have none
                field.hint.destroy()
                field.hint = None
        for extra in self.extras:
            extra.destroy()
        self.tag.show((), 0)
        self.rests = False
        self.toggle.state(["!invalid"])
        self.extras, self.fields, self.art, self.words = [], (), 0, ""
        self.roll = self.bar = self.sign = self.omen_sign = self.remove = None

    # ---- its text

    def _caption(self, coloured):
        caption = self.captions.get(coloured)
        if caption is None:
            caption = self.captions[coloured] = self.dialog._caption_widget(self.holder, coloured, self.rows)
            caption.configure(cursor="hand2")
            caption.bind("<Button-1>", lambda _event: self.toggle.invoke())
            self._explains(caption)
            caption.grid(row=0, column=3, sticky="w", pady=self.dialog.px(3))
            caption.grid_remove()
        return caption

    def _show_caption(self, modifier, shown):
        caption = self._caption(self.dialog._coloured(modifier, shown))
        if caption is not self.caption:
            if self.caption is not None:
                self.caption.grid_remove()
            self.caption = caption
            caption.grid()
        caption.configure(text=shown)

    def _rune(self):
        """The rune of a rune's line."""
        if self.controls.side != "rune":
            return None
        return self.dialog.rune_lines.get(" ".join(self.controls.modifier.text.split()), (None, False))[0]

    def _rune_art(self):
        rune, px = self._rune(), self.dialog.px
        image = build_icon(self.holder, rune.icon, px(18)) if rune is not None and rune.icon else None
        if image is None:
            return 0
        art = tk.Label(self.holder, image=image, bg=self.rows.ground, bd=0, padx=0, pady=0, cursor="hand2")
        art.image = image
        art.bind("<Button-1>", lambda _event: self.toggle.invoke())
        self._explains(art)
        art.grid(row=0, column=2, padx=(0, px(6)))
        self.extras.append(art)
        return image.width() + px(6)

    def _draw_signs(self):
        """Right behind the text: "TOP" and "neu" as small words, the picture of the omen that helps."""
        dialog, controls, px = self.dialog, self.controls, self.dialog.px
        words = [word for word, stands in (("TOP", controls.modifier.id in dialog.key_rows),
                                           (dialog.text("neu", "new"), dialog._whatif_new(controls))) if stands]
        shown = [("  ".join(words), dialog.theme.accent)] if words else []
        if dialog.hybrids_of(controls):
            shown.append(("Hybrid", dialog.colors.muted))  # the tooltip names its other line (Dom, 31.12.2026)
        self.words = "  ".join(word for word, _color in shown)
        if shown:
            sign = self.sign = tk.Frame(self.holder, bg=self.rows.ground)
            sign.wide = 0  # a new frame does not know its width yet
            for word, color in shown:
                part = tk.Label(sign, text=word, bg=self.rows.ground, fg=color, bd=0, padx=0, pady=0,
                                font=self.rows.tag_font, cursor="hand2")
                gap = px(6) if sign.wide else 0
                part.pack(side="left", padx=(gap, 0))
                sign.wide += gap + part.winfo_reqwidth()
                part.bind("<Button-1>", lambda _event: self.toggle.invoke())
                self._explains(part)
            self.extras.append(sign)
        if not controls.added and controls.side not in dialog.COMPUTED and (
                omen := dialog.omen_rows.get(controls.modifier.id)):
            # A click on its picture is one on the row, as it was.
            sign = self.omen_sign = dialog._omen_sign(self.holder, omen, self.toggle.invoke, points=9)
            self.extras.append(sign)
            sign.grid(row=0, column=5, sticky="w", padx=(px(6), 0))

    def fit(self, width):
        """The text has what box, tag and fields leave of the row; it breaks only where that is too little."""
        if width <= 1 or self.controls is None:
            return
        px, caption = self.dialog.px, self.caption
        room = width - self.toggle.winfo_reqwidth() - self.rows.tag_room() - 2 * px(GAP)
        if self.fields:
            beside = px(8) + self.rows.lock_room + px(4) + sum(field.winfo_reqwidth() for field in self.fields) + px(3)
            # A few letters a line would help nobody: in a narrow column the fields go below the text, in every row.
            self._place_fields(room - beside < px(LEAST_TEXT))
            room -= 0 if self.below else beside
        room -= self.art
        for part, gap in ((self.omen_sign, 6), (self.remove, 4)):
            if part is not None:
                room -= part.winfo_reqwidth() + px(gap)
        if self.words:
            # No word behind the text breaks it: then the tooltip says it alone.
            font, beside = caption.cget("font"), px(6) + self.sign.wide
            needs = max(measure(caption, font, line) for line in self.text.split("\n")) + px(4)
            if needs + beside <= room or needs > room:
                room -= beside
                self.sign.grid(row=0, column=4, padx=(px(6), 0))
            else:
                self.sign.grid_remove()
        room = max(px(60), room)
        if room != self.wrap:
            self.wrap = room
            caption.configure(wraplength=room)

    # ---- what it is

    def open(self):
        if self.controls is not None:
            self.dialog._hide_tip()
            self.dialog._toggle_bounds(self.controls)

    def tip(self):
        """(title, text): all the quiet line leaves out."""
        dialog, rows, controls = self.dialog, self.rows, self.controls
        row, parts, lines = controls.modifier, market_summed_parts(dialog.listing), []
        summed = parts.get(row.id, ())
        title = dialog.text("Summe aus", "Sum of") if controls.side in PROPERTIES else rows.kind(controls)
        tiers = [tier for _section, tier in rows.sources(controls)]
        if controls.total:
            title = "Pseudo: " + dialog.text("Summe aus", "sum of")
            lines += rows._sum_of(controls, parts)[1].split("\n")
        elif summed:
            title = dialog.text("Summe aus", "Sum of")
            lines += [dialog._part(*part) for part in summed]
        elif controls.side in PROPERTIES:
            texts = {other.modifier.id: other.modifier.text for other in dialog.filter_rows}
            lines += [dialog._line_text(_market_roll_text(texts[ident])) for ident in controls.counts if ident in texts]
            if not lines:
                title = dialog._row_text(row)
        elif tiers and type(tiers[0]) is int:
            title += f" T{tiers[0]}"
        if "corrupted" in tiers:
            lines.append(dialog.terms("Verderbt", "Corrupted", "Corrupted"))
        lines += [dialog.terms(german, english, english) for key, german, english in dialog.STATES
                  if key == "sanctified" and key in tiers]
        if (rune := self._rune()) is not None and rune.ident:
            name = dialog.terms(rune.german or rune.name, rune.name, rune.name)
            lines.append(f"{rune.count}× {name}" if rune.count > 1 else name)
        elif (source := dialog._row_source(row, controls.side)) is not None and controls.side != "rune":
            lines.append(source[0][:1].upper() + source[0][1:])
        lines += dialog.hybrid_lines(controls)
        if spans := rows.spans(row, self.roll):
            lines.append(dialog.text("Rollt ", "Rolls ") + dialog.text(" und ", " and ").join(spans))
        if row.id in dialog.key_rows:
            lines.append(dialog.text("TOP: Käufer zahlen dafür mehr", "TOP: buyers pay more for it"))
        if row.against:
            lines.append(dialog.text("Nicht gesucht: ", "Not searched: ") + " · ".join(map(dialog._line_text, row.against)))
        if twin := dialog._finds_twin(controls):
            word = dialog.terms(*(("Implizit", "Implicit", "Implicit") if twin.startswith("implicit.") else
                                  ("Explizit", "Explicit", "Explicit")))
            lines.append(dialog.text(f"Findet auch Items, die ihn als {word} haben",
                                     f"Also finds items that have it as an {word.lower()}"))
        if self.rests:
            lines.append(dialog.text("Ruht, weil ihre Zeilen einzeln zählen. Ein Klick nimmt wieder die Summe.",
                                     "Resting, as its lines count one by one. A click takes the sum again."))
        if self.covered:
            lines.append(dialog.text("Eine angehakte Summe zählt ihn schon mit", "A checked total already counts it"))
        # Only what the panel has (_bounds_panel): most rows know no tiers, one without a number has no tolerance.
        offers = [dialog.terms("Stufen", "Tiers", "tiers")] if (
            not controls.added and market_tier_ladder(dialog.listing, row)) else []
        if "|" not in row.id and (controls.minimum.get() or controls.maximum.get()):
            offers.append(dialog.text("eigene Toleranz", "a tolerance of its own"))
        if offers:
            tag = " ".join(word for word, _color in rows.tag_words(controls))
            lines.append(dialog.text(f"Klick auf {tag}: ", f"Click {tag}: ") + dialog.text(" und ", " and ").join(offers))
        return title, "\n".join(lines)

    # ---- fields

    def _make_fields(self):
        dialog, px = self.dialog, self.dialog.px
        lock = self.lock = tk.Label(self.holder, bg=self.rows.ground, bd=0, padx=0, pady=0, cursor="hand2",
                                    image=self.rows.lock_image("unlocked"))
        lock.symbol = "unlocked"
        lock.bind("<Button-1>", self._lock_clicked)
        lock.bind("<Enter>", lambda _event: dialog._tip_later(lock, self._lock_tip(), above=self.holder))
        lock.bind("<Leave>", lambda _event: dialog._hide_tip())
        lock.grid(row=0, column=6, padx=(px(8), px(4)))
        self.pair = tuple(self._field(hint) for hint in ("min", "max"))
        for column, field in enumerate(self.pair, 7):
            field.grid(row=0, column=column, padx=(px(3) * (column - 7), 0))

    def _place_fields(self, below):
        if below == self.below:
            return
        self.below = below
        if below and self.under is None:
            self.under = tk.Frame(self.holder, bg=self.rows.ground)
            self.under.lower()
        if below:
            self.under.grid(row=1, column=3, columnspan=6, sticky="e", pady=(0, self.dialog.px(5)))
        else:
            self.under.grid_remove()
        for part in (self.lock, *self.pair):
            shown = part is not self.lock or self.controls.roll is not None
            part.grid(in_=self.under if below else self.holder)
            if not shown:
                part.grid_remove()

    def _show_fields(self):
        controls = self.controls
        if not self.pair:
            self._make_fields()
        self.fields = self.pair
        for field, variable in zip(self.fields, (controls.minimum, controls.maximum)):
            field.configure(textvariable=variable, width=self.rows.field_width())
            field.icursor(0)
            field.xview(0)
            field.grid()
        if controls.roll is not None:
            self.lock.grid()
        else:
            self.lock.grid_remove()

    def _lock_tip(self):
        dialog = self.dialog
        if self.controls.saved_bounds is not None:
            return (dialog.text("Fester Wert", "Fixed value"),
                    dialog.text("Die Toleranz ändert ihn nicht. Ein Klick löst ihn.",
                                "The tolerance leaves it alone. A click frees it."))
        if dialog._top_span(self.controls):
            return (dialog.text("Sucht ganz T1", "Searches all of T1"),
                    dialog.text("Der kleinste Wert von T1 genügt, die Toleranz ändert nichts. Ein Klick hält den Wert des "
                                "Items fest.", "The lowest value of T1 is enough, the tolerance changes nothing. A click "
                                "fixes the item's own value."))
        return (dialog.text("Folgt der Toleranz", "Follows the tolerance"),
                dialog.text("Ein Klick hält den Wert des Items fest.", "A click fixes the item's own value."))

    def _lock_clicked(self, _event=None):
        if not self.controls.checked.get():
            self.controls.checked.set(True)
            self.rows.clicked(self.controls)
        self.dialog._hide_tip()
        self.dialog._toggle_lock(self.controls)
        return "break"

    def _field(self, word):
        """A bound to write in, "min" or "max" in it while it is empty. A click into it takes the row into the search and
        frees a fixed value."""
        dialog = self.dialog
        field = overwrite_on_click(ttk.Entry(self.holder, justify="center", style=self.rows.field_style(False),
                                             width=self.rows.field_width(), font=(dialog.family, dialog.pt(FIELD_POINTS))))

        def begin(_event=None):
            controls = self.controls
            if controls is None:
                return
            if controls.saved_bounds is not None:
                controls.saved_bounds, controls.manual_bounds = None, True
                if controls.checked.get():
                    dialog._refresh_filters()
            if not controls.checked.get():
                controls.checked.set(True)
                self.rows.clicked(controls)
            if field.winfo_exists():
                field.focus_set()

        field.word, field.hint, field.begin, field.lit = word, None, begin, (False, self.rows.field_most)
        field.bind("<Button-1>", begin, add="+")
        return field

    def _hint(self, field):
        dialog = self.dialog
        if field.hint is None:
            field.hint = tk.Label(field, text=field.word, bg=dialog.field, fg=dialog.colors.muted, bd=0, padx=0, pady=0,
                                  font=(dialog.family, dialog.pt(9)), cursor="xterm")
            field.hint.bind("<Button-1>", field.begin)
        field.hint.place(relx=.5, rely=.5, anchor="center")

    # ---- after every change

    def refresh(self, covered, rests=False):
        dialog, controls = self.dialog, self.controls
        if rests != self.rests:
            self.rests = rests
            self.toggle.state(["invalid" if rests else "!invalid"])
        checked, locked = bool(controls.checked.get()), controls.saved_bounds is not None
        color = dialog.colors.text if checked else dialog.colors.muted
        if self.caption.cget("fg") != color:
            self.caption.configure(fg=color)
        if self.bar is not None:
            self.bar.draw()
        for field in self.fields:
            # A fixed value stays as bright as any; a click into it frees it (_field), the Tab key leaves it out.
            if field.lit != (look := (checked, self.rows.field_tall)):
                field.lit = look
                field.configure(style=self.rows.field_style(*look))
            field.configure(takefocus=not locked)
            if not field.get():
                self._hint(field)
            elif field.hint is not None:
                field.hint.place_forget()
        if self.fields and self.lock.symbol != (symbol := "locked" if locked else "unlocked"):
            self.lock.symbol = symbol
            self.lock.configure(image=self.rows.lock_image(symbol))
        for entry in controls.inputs:
            entry.configure(state="normal" if checked and not locked else "disabled")
        # A checked total counts the line: the search leaves it to the total.
        self.covered = covered
        self.tag.show(self.rows.tag_words(controls), dialog.px(TAG_GAP))


class DetailRows(PseudoList):
    """The rows of the open list, "Pseudo" or "Base Item". A row is drawn once and stays: both lists draw from the same.
    What the switch below them holds back comes last; a checked row always shows, and what a tick would bring in stands
    there from the start (DetailMixin._due_rows)."""
    # The list whose rows were chosen last, {list: (what it shows ahead, what it opened with the first time)} and, of the
    # open one, the rows it has beyond that (ids).
    opened, ahead, late = None, {}, frozenset()

    def __init__(self, dialog, parent):
        ground = dialog.panel
        tk.Frame.__init__(self, parent, bg=ground)
        self.dialog, self.ground, self.rows, self.known = dialog, ground, [], {}
        # As _caption_widget asks for: how large the rows write, and that they do not write bold.
        self.points, self.main, self.order = ROW_POINTS, False, None
        self.tag_font = dialog.family, dialog.pt(TAG_POINTS), "bold"
        self.styles, self.locks, self.room, self.digits, self.shorts = {}, {}, None, None, {}
        self.lock_room, self.wide = dialog.px(11), 0
        # The height of a line of text and of a number in its field, and that of a field: at most, and in the open list.
        self.line, self.number = (linespace(self, (dialog.family, dialog.pt(points))) for points in (ROW_POINTS, FIELD_POINTS))
        self.field_most = self.field_tall = max(2 * (dialog.looks.radius + 1), self.number + 2 * dialog.px(3))
        self.stands = None, ()  # the height of its rows, and the rows that height goes by
        self.spare, self.lines, self.listed, self.hidden = [], (), [], 0
        self.box = tk.Frame(self, bg=ground)
        self.box.pack(fill="x")
        self.box.bind("<Configure>", self._fit_rows)
        self.others = tk.Frame(self, bg=ground)
        self.ghosts = tk.Frame(self, bg=ground)

    # ---- its rows outlive the item

    def stock(self):
        """One more row made ahead."""
        row = DetailRow(self)
        row.holder.pack(fill="x")
        row.stock()
        self.spare.append(row)
        return row

    def release(self):
        """The item goes: its rows wait for the next one where they stand, so that few have to move."""
        shown = [row for row in self.rows if row.holder.winfo_exists()]
        self.spare = shown + [row for row in (*self.known.values(), *self.spare)
                              if row not in shown and row.holder.winfo_exists()]
        for row in self.spare:
            row.release()
        self.known, self.order, self.digits, self.room, self.lines = {}, None, None, None, ()
        self.opened, self.ahead, self.stands = None, {}, (None, ())
        self.shorts = {}
        for box in (self.others, self.ghosts):
            box.pack_forget()
            for child in box.winfo_children():
                child.destroy()

    def fill(self):
        """The rows of the dialog's item."""
        self.opened, self.ahead, self.stands = None, {}, (None, ())
        self.lines = [line for line in market_unmatched_lines(self.dialog.listing) if not veiled_side(line)]
        self._ghosts()
        self.sync()

    # ---- which rows

    def _wanted(self):
        """(the rows that show, those behind the switch). No row leaves while its list is open: unchecking a box must not
        take the row from under the pointer (`pseudo_seen`). None comes in either: what a tick or "Alle Mods" would
        bring stands there unchecked from the start, and the search button stays where it is (01.01.2027)."""
        dialog = self.dialog
        if self.opened != dialog.mod_list:
            self.opened = dialog.mod_list
            shown = self._ahead()
        else:
            shown = self._shown()
        dialog.pseudo_seen.update(controls.modifier.id for controls in shown)
        return shown, [controls for controls in dialog.filter_rows if not controls.modifier.well
                       and controls.total is None and controls not in shown]

    def _ahead(self):
        """The rows of the list as it opens, with what a tick would bring in. Opened again it has the same ones, whatever
        was chosen meanwhile."""
        dialog, first = self.dialog, self.dialog.first_checks
        plain = {controls.modifier.id for controls in self._shown()}
        known, opening = self.ahead.get(dialog.mod_list, (frozenset(), None))
        due = known | dialog._due_rows(plain)
        # Each row it has without them stays: a total of one line, too, beside that line (_shown).
        dialog.pseudo_seen.update(plain, due)
        shown = self._shown()
        if opening is None:
            # In "Base Item" an item copied again goes by what it opened with the first time, not by what is searched now.
            opening = plain if dialog.mod_list != "base" else {controls.modifier.id for controls in shown if not (
                not first.get(controls.modifier.id)
                and (controls.total is not None or controls.side in ("weapon", "defence", "rune")))} or plain
        self.ahead = {**self.ahead, dialog.mod_list: (due, opening)}
        self.late = frozenset(controls.modifier.id for controls in shown) - opening
        self.stands = None, ()
        return shown

    def _shown(self):
        dialog = self.dialog
        every = [controls for controls in dialog.filter_rows if not controls.modifier.well]
        seen = dialog.pseudo_seen

        def stays(controls):
            return controls.checked.get() or controls.modifier.id in seen

        if dialog.mod_list == "pseudo":
            # The total of a single line does not come in beside that line once it is unchecked.
            listed = [controls for controls in pseudo_rows(dialog.filter_rows, seen) if controls.total is None
                      or stays(controls) or len(controls.total.sources) > 1 or not seen.intersection(controls.covers)]
            return [controls for controls in listed if controls.side != "rune" or stays(controls)]
        else:
            # A searched total stands first: the resistances', and what another view searched by one.
            order = ("pseudo", "map", "enchant", "implicit", "Prefix", "Suffix", "other", "corrupted", "weapon", "defence", "rune")
            parts = market_summed_parts(dialog.listing)

            def place(controls):
                side = "enchant" if controls.modifier.id.startswith("enchant.") else controls.side
                if "corrupted" in self._tiers(controls, parts):
                    side = "corrupted"
                return order.index(side) if side in order else order.index("other")

            return sorted((controls for controls in every if stays(controls) or controls.total is None
                           and controls.side not in ("weapon", "defence", "rune")), key=place)

    def rests(self, controls):
        """Whether a total gave way to lines checked one by one: its box holds a dash. Not one the player switched off
        himself."""
        return bool(controls.counts) and not controls.checked.get() and not controls.dropped and any(
            line.checked.get() and not line.counts and controls.takes(line.modifier.id)
            for line in self.dialog.filter_rows)

    def sync(self):
        dialog = self.dialog
        shown, rest = self._wanted()
        self.listed = shown
        # Lines without a filter wait behind the switch, unless the list had nothing else to show.
        waiting = self.lines if shown else ()
        self.hidden = len(rest) + len(waiting)
        every = dialog.show_rest.get()
        wanted = shown + rest if every else shown
        for key, row in tuple(self.known.items()):
            if not row.holder.winfo_exists() or row.controls not in dialog.filter_rows:
                if row.holder.winfo_exists():
                    row.release()
                    self.spare.append(row)
                del self.known[key]
        before = [row for row in self.rows if row.holder.winfo_exists()]
        # A row checked behind the switch stays in its place.
        kept, self.order = self.order, (dialog.mod_list, every)
        if kept == self.order and {id(controls) for controls in wanted} == {id(row.controls) for row in before
                                                                                  if row.controls is not None}:
            wanted = [row.controls for row in before if row.controls is not None]
        self._measure_tags()
        rows = []
        for controls in wanted:
            row = self.known.get(id(controls))
            if row is None:
                row = self.spare.pop(0) if self.spare else DetailRow(self)
                self.known[id(controls)] = row.take(controls)
            rows.append(row)
        # The finished rows stand in the box while they wait: only what stands elsewhere is moved.
        packed = [holder.detail_row for holder in self.box.pack_slaves()]
        if rows != packed:
            for row in packed:
                if row not in rows:
                    row.holder.pack_forget()
            packed = [row for row in packed if row in rows]
            for index, row in enumerate(rows):
                if index >= len(packed):
                    row.holder.pack(fill="x")
                elif row is not packed[index]:
                    row.holder.pack(fill="x", before=packed[index].holder)
                    packed = [other for other in packed if other is not row]
                    packed.insert(index, row)
            if not rows:
                self.box.configure(height=1)  # an empty frame keeps the height it had
        self.rows = rows
        self._stand()
        self._unmatched(every or not waiting)
        self.refresh()

    def refresh(self):
        if self.digits is not None and (longest := self.longest_value()) > self.digits:
            self.digits = longest
            for row in self.known.values():
                for field in row.fields:
                    field.configure(width=self.field_width())
                row.fit(self.wide)
        covered = {id(controls) for controls in self.dialog._covered_rows()}
        for row in self.rows:
            row.refresh(id(row.controls) in covered, self.rests(row.controls))

    def _stand(self, anew=False):
        """Each row as high as the list leaves it: closer where it shows more than it opened with (close_rows). That
        height stays while the list is open, `anew` once its width changed."""
        dialog, px = self.dialog, self.dialog.px
        tall, counted = self.stands
        if not counted:
            counted, anew = [row for row in self.rows if row.controls in self.listed], True
        if anew:
            tall = px(ROW_TALL)
            if self.late:
                plain, late = ([row.needs() for row in counted if row.controls is not None
                                and (row.controls.modifier.id in self.late) == more] for more in (False, True))
                tall = close_rows(plain, late, tall, max(px(ROW_LEAST), self.line, self.number + px(3)))
            # A gap stays between the fields of two rows.
            self.field_tall = min(self.field_most, tall - px(3)) if self.late else self.field_most
            self.stands = tall, counted
        for row in self.rows:
            row.stand(tall)

    def draw(self, wanted=None):
        self.sync()

    def _unmatched(self, shown):
        """Lines GGG's Trade has no filter for."""
        dialog, px = self.dialog, self.dialog.px
        if not shown or not self.lines:
            self.others.pack_forget()
            return
        if not self.others.winfo_children():
            for line in display_lines(map(_market_roll_text, self.lines), dialog.language):
                label = dialog._label(self.others, line + "  ", color=dialog.colors.muted,
                                      points=ROW_POINTS)
                label.image = hud_icon(label, "info", px(12), dialog.colors.muted)
                label.configure(image=label.image, compound="right", padx=0)
                label.pack(fill="x", padx=(self._text_start(), 0), pady=px(4))
                label.bind("<Enter>", lambda _event, label=label: dialog._tip_later(label, (
                    dialog.text("Ohne Handelsfilter", "No trade filter"),
                    dialog.text("Danach kann GGGs Trade nicht suchen.", "GGG's Trade cannot search for it.")), above=label))
                label.bind("<Leave>", lambda _event: dialog._hide_tip())
                dialog._wrap(label, reserve=px(14))
        self.others.pack(fill="x", after=self.box)

    def _text_start(self):
        """Where the texts of the rows begin, for the lines without a box and a tag."""
        px = self.dialog.px
        return px(BOX) + self.tag_room() + 2 * px(GAP)

    def _ghosts(self):
        """Modifiers a what-if took off, struck through, with the way back."""
        dialog, state, px = self.dialog, self.dialog.whatif, self.dialog.px
        self._measure_tags()
        for affix in state.origin.affixes if state is not None else ():
            if affix.key not in state.removed:
                continue
            tile = tk.Frame(self.ghosts, bg=self.ground)
            tile.whatif_ghost = affix.key
            tile.pack(fill="x", pady=px(4))
            back = dialog._button(tile, dialog.text("Zurückholen", "Restore"),
                                  lambda key=affix.key: dialog.window.after_idle(lambda: dialog._whatif_unremove(key)))
            back.pack(side="right", padx=(px(8), 0))
            dialog._tag(tile, dialog.text("entfernt", "removed"), dialog.colors.muted).pack(side="right", padx=(px(8), 0))
            text = " / ".join(display_lines(affix.lines, dialog.language))
            label = dialog._label(tile, text, color=dialog.colors.muted)
            label.configure(font=(dialog.family, dialog.pt(self.points), "overstrike"))
            label.pack(side="left", fill="x", expand=True, padx=(self._text_start(), 0))
            dialog._wrap(label)
        if self.ghosts.winfo_children():
            self.ghosts.pack(fill="x")

    # ---- what a row needs

    def kind(self, controls):
        """"Prefix", "Implicit", "Unique", "Pseudo": what the row is."""
        dialog = self.dialog
        if controls.total:
            return "Pseudo"
        if controls.side == "rune":
            return "Rune"
        if controls.side in ("Prefix", "Suffix") and not dialog.listing.unique:
            return dialog.terms({"Prefix": "Präfix"}.get(controls.side, controls.side), controls.side, controls.side)
        group = controls.modifier.id.partition(".")[0]
        if group == "enchant":
            return dialog.terms("Verzauberung", "Enchant", "Enchant")
        if group == "implicit" or controls.side == "implicit":
            return dialog.terms("Implizit", "Implicit", "Implicit")
        if dialog.listing.unique:
            return dialog.terms("Einzigartig", "Unique", "Unique")
        return dialog.terms("Explizit", "Explicit", "Explicit")

    def sources(self, controls):
        """[(section, tier), …] of the lines the row counts, prefixes first."""
        dialog, parts = self.dialog, market_summed_parts(self.dialog.listing)
        if controls.added:
            return [(controls.side, controls.tier)]
        found = []
        for ident in controls.counts if controls.side in dialog.COMPUTED else (controls.modifier.id,):
            found += [(section, tier) for section, tier, _line in parts[ident]] if ident in parts else [
                dialog.affix_details.get(ident, ("other", ""))]
        order = "Prefix", "Suffix", "implicit"
        return sorted(found, key=lambda source: (order.index(source[0]) if source[0] in order else len(order),
                                                 source[1] if type(source[1]) is int else 99))

    def _short(self, controls):
        """((word, colour), …) of the row's tag: "P1" or "S3" for an affix and its tier, the best one gold, else a short
        word for what it is. The tooltip says it in full."""
        dialog = self.dialog
        quiet = mix_color(dialog.colors.muted, dialog.colors.text, .2)
        computed, unique = controls.side in dialog.COMPUTED, bool(dialog.listing.unique)
        words = []
        for section, tier in self.sources(controls):
            if tier in ("corrupted", "sanctified"):
                word, color = dialog._tier_text(tier)
                word = word.rstrip("."), color
            elif section in ("Prefix", "Suffix") and not unique and (type(tier) is int or not computed):
                word = section[0] + (str(tier) if type(tier) is int else ""), GOLD if tier == 1 else quiet
            elif type(tier) is int and not unique:
                word = f"T{tier}", GOLD if tier == 1 else quiet
            elif section == "implicit":
                word = "Imp", quiet
            elif computed:
                continue
            elif controls.side == "rune":
                word = "Rune", dialog.RUNE
            elif controls.modifier.id.startswith("enchant."):
                word = dialog.terms("Verz", "Ench", "Ench"), quiet
            else:
                word = dialog.terms("Einz", "Uni", "Uni") if unique else "Mod", quiet
            if type(tier) is int or word not in words:
                words.append(word)
        if computed and any(type(tier) is int for _section, tier in self.sources(controls)):
            words = [word for word in words if word[0] != "Imp"]
        if len(words) > 3:
            words = [*words[:2], (f"+{len(words) - 2}", quiet)]
        # "Σ" is a sum; a plain value of the item (Pack Size, DPS) only has the arrow to its panel.
        return tuple(words) or (("Σ" if controls.total or controls.counts else "▾", quiet),)

    def tag_words(self, controls):
        words = self.shorts.get(id(controls))
        if words is None:
            words = self.shorts[id(controls)] = self._short(controls)
        return words

    def _measure_tags(self):
        """The tags' column is as wide as the item's widest tag."""
        dialog = self.dialog
        room = dialog.px(TAG_ROOM)
        for controls in dialog.filter_rows:
            if not controls.modifier.well:
                words = self.tag_words(controls)
                room = max(room, sum(measure(self, self.tag_font, word) for word, _color in words)
                           + dialog.px(TAG_GAP) * (len(words) - 1) + dialog.px(2))
        if room != self.room:
            self.room = room
            for row in (*self.known.values(), *self.spare):
                row.tag.configure(width=room)
                row.fit(self.wide)

    def tag_room(self):
        return self.room or self.dialog.px(TAG_ROOM)

    def _fit_rows(self, event):
        if event.width != self.wide:
            self.wide = event.width
            for row in self.known.values():
                row.fit(event.width)
            if self.rows:
                tall = self.field_tall
                self._stand(anew=True)
                if tall != self.field_tall:
                    self.refresh()

    def spans(self, row, roll):
        """What the modifier can roll in words, "6–15", "12–19" and "22–32" of a line with two numbers."""
        if roll is None:
            return []
        found = ROLLED.findall(row.text)
        if len(found) > 1:
            return [f"{low}–{high}" if self.dialog.language == "en" else f"{low}–{high}".replace(".", ",")
                    for _value, low, high in found]
        return [f"{self.dialog._number(roll.low)}–{self.dialog._number(roll.high)}"]

    def roll_of(self, controls):
        """What the modifier can roll, None for a value that does not."""
        if controls.side in self.dialog.COMPUTED or controls.added or controls.total:
            return None
        roll = self.dialog.rolls.get(controls.modifier.id) or row_range(controls.modifier)
        return roll if roll is not None and roll.high > roll.low else None

    def longest_value(self):
        """The digits of the longest bound, 9 at most: a bow's DPS has seven."""
        return min(9, max((len(variable.get()) for controls in self.dialog.filter_rows
                           for variable in (controls.minimum, controls.maximum)), default=0))

    def field_width(self):
        if self.digits is None:
            self.digits = self.longest_value()
        return max(5, self.digits)

    def field_style(self, checked, tall=None):
        """A small field, `tall` pixels high; its number as quiet as its row while that is not searched."""
        dialog, tall = self.dialog, tall or self.field_most
        name = self.styles.get((checked, tall))
        if name is None:
            radius = None if tall == self.field_most else min(dialog.looks.radius, tall // 2 - 1)
            style, colors = dialog.looks.entry(self.ground, faint=not checked, radius=radius), dialog.colors
            name = self.styles[checked, tall] = dialog._alias(f"{'Row' if checked else 'Rest'}{tall}{style}", style)
            dialog.looks.style.configure(name, padding=(dialog.px(6), min(dialog.px(3), max(0, tall - self.number) // 2)))
            if not checked:
                dialog.looks.style.map(name, foreground=[("focus", colors.text), ("!focus", colors.muted)])
        return name

    def lock_image(self, symbol):
        """The padlock, open and quiet, or closed and as bright as a value that is fixed."""
        if symbol not in self.locks:
            dialog = self.dialog
            shade = dialog.colors.text if symbol == "locked" else mix_color(self.ground, dialog.colors.text, .38)
            self.locks[symbol] = hud_icon(self, symbol, dialog.px(11), shade)
        return self.locks[symbol]

    def clicked(self, controls):
        """In the Pseudo list a total switched off is off, its lines stay out (PseudoList); in the other one a total,
        defence or DPS gives its lines back: they stand below it."""
        if self.dialog.mod_list == "pseudo":
            self._clicked(controls)
        elif controls.total and not controls.checked.get():
            controls.dropped = True
            self.dialog._give_back(controls, every=True)
            self.dialog._query_changed()
        else:
            self.dialog._checked_changed(controls)

    def moved(self, controls, value, most, done):
        """The bar was dragged to `value`: the bound the search uses, the most where less is better. The search changes
        once the mouse lets go."""
        dialog = self.dialog
        own, other = (controls.maximum, controls.minimum) if most else (controls.minimum, controls.maximum)
        controls.updating = True
        try:
            own.set(dialog._number(value))
            limit = bound_value(other.get())
            if limit is not None and (limit > value if most else limit < value):
                other.set("")
            if done:
                controls.tolerance.set("")
        finally:
            controls.updating = False
        if not done:
            return
        controls.saved_bounds, controls.manual_bounds = None, True
        if controls.checked.get():
            dialog._query_changed()
        else:
            controls.checked.set(True)
            self.clicked(controls)


class _NoSwitch:
    """The place of the large Preis | Crafting switch, which these views have as a tab (DetailMixin._paint_tabs)."""

    def __init__(self, changed=None):
        self.changed = changed

    def show(self, _mode, _second=None):
        if self.changed is not None:
            self.changed()

    def pack_forget(self):
        pass


class Floor(tk.Frame):
    """The listings' ground, a level below the cards and from one edge of the window to the other (Fabi, 28.12.2026:
    "A, zwei Ebenen"). It goes on in the foot; `edges` fills the page's margins beside and below it. It begins right
    below the search button, listings or not, with the line that says how the search goes: a search moves its edge only
    when GGG's limit has to stand above it."""

    def __init__(self, dialog, parent, *, above=0):
        ground, px, (side, below) = dialog.colors.bar, dialog.px, dialog.BODY_PAD
        super().__init__(parent, bg=ground)
        self.body = tk.Frame(self, bg=ground)
        # In line with what stands on the cards above.
        self.body.pack(fill="both", expand=True, padx=px(12), pady=(above, 0))
        self.edges = tk.Frame(dialog.body, bg=ground)
        self.edges.place(in_=self, x=-px(side), y=0, relwidth=1, width=2 * px(side), relheight=1, height=px(below))
        self.edges.lower()
        self.bind("<Destroy>", self._gone, add="+")

    def _gone(self, event):
        if event.widget is self and self.edges.winfo_exists():
            self.edges.destroy()


class LevelScrollbar(MarginScrollbar):
    """The bar in the page's margin where a floor begins somewhere beside it: from there on a second one shows, on the
    floor's ground, so that no strip of the upper level runs down its edge."""

    def __init__(self, dialog, viewport, **options):
        super().__init__(viewport, **options)
        self.dialog = dialog
        self.clip = tk.Frame(viewport, bg=dialog.colors.bar)
        self.deep = ttk.Scrollbar(self.clip, **{**options, "style": dialog.looks.scrollbar(dialog.colors.bar)})

    def set(self, first, last):
        super().set(first, last)
        self.deep.set(first, last)
        self.part()

    def part(self):
        """Cuts the two where the floor begins now."""
        floor, clip = self.dialog.floor, self.clip
        if floor is None or not floor.winfo_exists() or not floor.winfo_ismapped() or not self.winfo_manager():
            clip.place_forget()
            return
        height = self.master.winfo_height()
        top = min(height, max(0, floor.winfo_rooty() - self.master.winfo_rooty()))
        clip.place(in_=self, x=0, y=top, relwidth=1, height=max(1, height - top))
        self.deep.place(x=0, y=-top, relwidth=1, height=height)

    def lift(self, aboveThis=None):
        super().lift(aboveThis)
        self.clip.lift(self)

    def lower(self, belowThis=None):
        self.clip.lower(belowThis)
        super().lower(belowThis)


class PageHead:
    """What stands at the top of a TradeDialog's page, and its colours: the brand line in one row (function, league and
    view, the switch to another item, the X) and the item's place below it."""
    HEAD_GROUND = "shell"
    BODY_PAD = 12, 8
    ITEM_ICON, ITEM_POINTS = 44, 13

    def _page_colors(self, theme):
        """The page and its cards a step lighter than in the other windows, the foot a step darker: what one sets stands
        out from what was found (Fabi, 28.12.2026: "A, zwei Ebenen"). On a ground near black, where no step darker is
        left, the upper level rises more."""
        plain, base = super()._page_colors(theme), _plan_theme(theme)
        dark = sum(int(plain.shell[at:at + 2], 16) for at in (1, 3, 5)) / 3
        more = min(3, max(1, 1 + (17 - dark) / 8))
        base.desktop_panel, base.control, base.field_color = (mix_color(color, plain.text, more * share) for color, share in (
            (plain.shell, .03), (plain.card, .04), (plain.field, .06)))
        colors = plan_palette(base)
        # On the dark foot the buttons keep the quieter grey.
        return colors._replace(bar=mix_color(plain.shell, "#000000", .4),
                               tones={**colors.tones, "manage": plain.tones["manage"]})

    def _head_strip(self, parent):
        """The place of the item: on the page itself, no card behind it (Fabi's draft of 28.12.2026)."""
        px = self.px
        strip = tk.Frame(parent, bg=self.shell)
        strip.body = strip
        strip.pack(fill="x", padx=px(3), pady=(0, px(9)))
        return strip

    def _build_header(self, header):
        window, colors, px = self.window, self.colors, self.px
        header.configure(padx=px(14), pady=px(7))
        brand = self.brand = LineTitle(header, self.function, px=px, family=self.family, points=self.pt(12),
                                       text=colors.text)
        brand.pack(side="left")
        self.window_title = brand.name
        self._league_link(brand.detail)
        self._build_view_link(brand.detail)
        self.close_mark = title_close(window, header, *brand.grips(), looks=self.looks)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(6), 0), before=brand)
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)
        self.change_item.image = hud_icon(self.change_item, "switch", px(15), colors.text)
        self.change_item.configure(image=self.change_item.image, compound="image", padding=(px(7), px(3)))
        tip = self.text("Item wechseln", "Change item"), self.text(
            "Ein anderes Item einfügen.", "Paste another item.")
        self.change_item.bind("<Enter>", lambda _event: self._tip_later(self.change_item, tip), add="+")
        self.change_item.bind("<Leave>", lambda _event: self._hide_tip(), add="+")

    def _league_link(self, header):
        super()._league_link(header)
        # The name says it: no "Liga" before it.
        self.league_dot.configure(text="")
        self.league_dot.pack_configure(padx=0)
        for link in (self.league_link,):
            link.configure(fg=self.colors.muted, font=(self.family, self.pt(10)))
            link.bind("<Enter>", lambda _event: link.configure(fg=mix_color(self.colors.muted, self.colors.text, .6)))
            link.bind("<Leave>", lambda _event: link.configure(fg=self.colors.muted))

    def _build_view_link(self, parent):
        super()._build_view_link(parent)
        self.view_link.configure(font=(self.family, self.pt(10)))

    def _show_league(self, *_):
        self.league_words = self.league.get() or self.text("Liga wählen", "Choose league")
        self.league_link.configure(text=self.league_words + " ▾")
        if self.view_link is not None and self.view_link.winfo_exists():
            self._fit_brand()

    def _fit_brand(self, _event=None):
        header, px = self.header, self.px
        width = header.winfo_width() if header.winfo_width() > 1 else self._usual_width()
        room = width - 2 * px(14)
        for button, gap in ((getattr(self, "change_item", None), 12), (getattr(self, "close_mark", None), 6)):
            if button is not None:
                room -= button.winfo_reqwidth() + px(gap)
        self.brand_room = room
        self._paint_view_link()

    def _paint_view_link(self):
        """League and view, each with its arrow: behind the function, below it, or one below the other."""
        link, brand, gap = self.view_link, self.brand, self.px(12)
        if link is None or not link.winfo_exists():
            return
        self.league_link.configure(text=self.league_words + " ▾")
        league, view = self.league_link.winfo_reqwidth(), 0
        if self._offers_views():
            link.configure(text=f"{self._view_name()} ▾")
            view = link.winfo_reqwidth()
        brand.fit(self.brand_room, league + (gap + view if view else 0))
        room = self.brand_room - (brand.image.width() + self.px(9) if brand.image is not None else 0)
        below = bool(view) and not brand.beside and league + gap + view > room
        if not brand.beside and league > room:
            # A league of one's own can have a long name: its end goes, the arrow stays.
            font = self.league_link.cget("font")
            self.league_link.configure(text=fit(self.league_link, font, self.league_words, max(
                1, room - measure(self.league_link, font, " ▾") - self.px(4))) + " ▾")
        side = None if not view else "bottom" if below else "left"
        if side != getattr(link, "stands", None):
            link.stands = side
            link.pack_forget()
            if side == "bottom":
                link.pack(side="bottom", anchor="w", before=self.league_dot)
            elif side:
                link.pack(side="left", padx=(gap, 0))


class _Flag:
    """What a BooleanVar says, without one."""

    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class DetailMixin(PageHead, OwnLines, OrderMixin, WeightedFormMixin):
    """The layout on a TradeDialog's search state."""
    WIDTH = TradeDialog.BASE_WIDTH
    # Whether the listings lie on a floor of their own (Floor) instead of on a card, and where that begins.
    FLOOR, floor = False, None
    # Count and buttons of the foot, and the sign and the field of the tolerance.
    FOOT_POINTS, WAY_WIDTH = 10, 38
    BOUNDS_IN_ROW = True
    # The listings' own line says how old they are (_found_ago).
    AGE_AS_STATUS = False
    # Whether the listings' card waits for the first search; beside the modifiers it is there from the start.
    OFFERS_WAIT = True
    # The room kept free below the window as it opens, so that the listings find some without anything moving.
    LISTINGS_ROOM = 350
    chip_row = more_card = offers_box = price_cell = mods_tabs = craft_tabs = foot_button = say = None
    listings_folded = False
    # The window's top stays where it is once it is shown.
    pinned = False
    foot_job = stock_job = None
    # The modifiers' card and its rows, which stay from item to item (_make_mods).
    mods_page = mods_list = None
    KEEPS_MODS = True

    # ---- the two levels

    @property
    def page_chip(self):
        """A chip on the page: between the page and a card."""
        return mix_color(self.shell, self.panel, .55)

    def _make_scrollbar(self, viewport, **options):
        return LevelScrollbar(self, viewport, **options) if self.FLOOR else MarginScrollbar(viewport, **options)

    def _show_mode(self):
        super()._show_mode()
        self._paint_floor()

    def _paint_floor(self):
        """Below a page shorter than the window the floor goes on; under the crafting card and the Weighted Sum form,
        which leave the page's margins free, there is none."""
        if not self.FLOOR:
            return
        ground = self.colors.bar if self.mode == "price" and self.weighted_form is None else self.shell
        for part in (self.canvas, self.viewport, *(box.edges for box in (self.floor, self.offers_box)
                                                   if box is not None and box.winfo_exists())):
            part.configure(bg=ground)

    def show_weighted_form(self, answers=None):
        super().show_weighted_form(answers)
        self._paint_floor()

    def _drop_weighted_form(self):
        dropped = super()._drop_weighted_form()
        if dropped and self.canvas.winfo_exists():
            self._paint_floor()
        return dropped

    # ---- how the page opens

    def _strip_card(self, parent):
        card = RoundCard(parent, self.looks, fill=self.panel, ground=self.shell, padx=12, pady=8)
        card.pack(fill="x", pady=(0, self.px(8)))
        return card

    def _make_cover(self):
        """The cover begins as the page does: with the item."""
        px = self.px
        cover = tk.Frame(self.content, bg=self.shell, padx=px(self.BODY_PAD[0]), pady=px(self.BODY_PAD[1]))
        card = self._head_strip(self._cover_page(cover))
        cover.place(in_=self.viewport, x=0, y=0, relwidth=1, relheight=1, height=px(200))
        return cover, _NoSwitch(), card

    # ---- the page

    def _compose(self):
        self.pinned = False
        self._item_cards(self.form)
        self._say_line(self.form)
        self._offers_in_card(self.form)
        self._footer(trade="PoE2 Trade ↗", crafter="Crafter ↗")

    # ---- nothing moves under the mouse

    def _pin(self):
        """Shown, the window keeps its top, whatever is clicked or arrives."""
        if self.window.winfo_ismapped() and self.lead is None and not self.landing:
            self.pinned = True

    def _search_offers(self, *args, **options):
        self._pin()
        super()._search_offers(*args, **options)

    def _invalidate_results(self):
        self.by_points, self.points = False, {}
        self._pin()
        super()._invalidate_results()

    def _fit_to_content(self):
        self._pin()
        super()._fit_to_content()

    def _least_region(self):
        """Listings that go leave their room empty while one has scrolled down: a shorter page would move the rows."""
        return round(self.canvas.canvasy(0)) + super()._least_region()

    def _most_height(self, top, bottom):
        """Pinned, the window grows down to the end of the screen and no further: the rest scrolls."""
        most = super()._most_height(top, bottom)
        if not self.pinned:
            return most
        window = self.window
        below = bottom - window.winfo_rooty() - (0 if self.centered_at is not None else self.px(40))
        return max(min(most, below), window.winfo_height())

    def _centered_top(self, top, bottom, height):
        if self.pinned and self.centered_at is not None:
            return self.centered_at[1]
        if self.kept_top is None and self.open_top is None and self.OFFERS_WAIT and not self.offers:
            height = max(height, min(height + self.px(self.LISTINGS_ROOM), super()._most_height(top, bottom)))
        return super()._centered_top(top, bottom, height)

    def _listings_in_view(self):
        """New listings scroll nothing: the rows and the button stay under the mouse."""
        self.view_job = None

    def _place_limit(self, box):
        """GGG's limit below the rows, above the listings."""
        offers = self.floor if self.FLOOR else self.offers_box
        if offers is None or not offers.winfo_exists():
            super()._place_limit(box)
            return
        place = {"before": offers} if offers.winfo_manager() else {}
        box.pack(in_=offers.master, fill="x", pady=(0, self.px(8)), **place)

    # ---- the search button

    def _search_line(self, parent):
        """The search button in its own holder, as wide as the longer of its two captions."""
        px = self.px
        holder = tk.Frame(parent, bg=self.panel)
        button = SearchButton(holder, command=self._search_clicked, cursor="hand2", padding=(px(14), px(5)),
                              style=self.looks.button("primary", self.panel, size=self.FOOTER_POINTS))
        button.pack(fill="both", expand=True)
        holder.pack_propagate(False)
        self._search_on_rest(button)
        return holder, button

    def _fit_search(self):
        holder, button = self.search_holder, self.line_button
        button.renamed, wide = True, 1
        for caption in (self.text("Angebote suchen", "Search listings"), self.text("Neu suchen", "Search again"),
                        self._search_caption()):
            button.configure(text=caption)
            wide = max(wide, button.winfo_reqwidth())
        holder.configure(width=wide, height=button.winfo_reqheight())

    def _footer(self, **options):
        """Count, crafter and Trade. The search button the foot had shows there, at its left, only while the one below
        the rows is out of sight."""
        footer, px = super()._footer(**options), self.px
        self.weighted_link = weighted_link(self, footer, self.crafter_button)
        for button in footer.pack_slaves():
            if isinstance(button, ttk.Button) and button is not self.search_button:
                self._quiet_button(button)
                button.pack_configure(padx=(0, px(6)) if button.pack_info()["padx"] else 0)
        self.count.configure(font=(self.family, self.pt(self.FOOT_POINTS)))
        twin, self.search_button = self.search_button, self.line_button
        # In the writing of its neighbours: the smallest window still holds all of them in one row.
        twin.configure(style=self.looks.button("primary", self.colors.bar, size=self.FOOT_POINTS), padding=(px(11), px(4)))
        # As high as its neighbours: the foot keeps its height when it comes and goes.
        others = [button.winfo_reqheight() for button in footer.pack_slaves()
                  if isinstance(button, ttk.Button) and button is not twin]
        if others and (extra := twin.winfo_reqheight() - max(others)) > 0:
            twin.configure(padding=(px(11), max(0, px(4) - (extra + 1) // 2)))
        twin.pack_forget()
        twin.renamed = False
        self.foot_button = self.search_button.twin = twin
        self.search_button.configure(state="disabled" if self.request_job is not None else "normal",
                                     text=self._search_caption())
        return footer

    def _quiet_button(self, button):
        """A button of the foot in its small, quiet writing."""
        button.configure(style=self.looks.button("manage", self.colors.bar, size=self.FOOT_POINTS, bold=False),
                         padding=(self.px(11), self.px(4)))
        return button

    def _detailed_button(self, parent, **options):
        return self._quiet_button(super()._detailed_button(parent, **options))

    def _scrolled(self, first, last):
        self.scrollbar.set(first, last)
        self._look_for_button()

    def _on_destroy(self, event):
        if event.widget is self.window:
            for name in ("foot_job", "stock_job"):
                if (job := getattr(self, name)) is not None:
                    self.window.after_cancel(job)
                    setattr(self, name, None)
        super()._on_destroy(event)

    def _look_for_button(self):
        """A timer, no idle task: where the foot wraps with its button, that takes the row the page needs to show its own.
        Between the packer's idle tasks each saw the other's size of before, and both took turns for ever
        (update_idletasks never came back, 28.12.2026). When a timer runs, all of them are through."""
        if self.foot_job is None and self.window.winfo_exists():
            self.foot_job = self.window.after(1, self._show_foot_button)

    def _show_foot_button(self):
        self.foot_job = None
        twin, canvas = self.foot_button, self.canvas
        if twin is None or not twin.winfo_exists() or not canvas.winfo_ismapped():
            return
        button = self.search_button
        if not button.winfo_exists():
            return
        top = button.winfo_rooty() - canvas.winfo_rooty()
        # Any part of it is enough: never two search buttons at once.
        seen = button.winfo_viewable() and top + button.winfo_height() > 0 and top < canvas.winfo_height()
        seen = seen or self.weighted_form is not None  # the form brings its own
        if seen != bool(twin.winfo_manager()):
            return
        footer, padx = twin.master, (0, self.px(10))
        flow = getattr(footer, "flow", None)
        if flow is None:
            if seen:
                twin.pack_forget()
            else:
                twin.pack(side="left", before=self.count, padx=padx)
            self._flow_footer(footer)
            return
        items = [item for item in flow["items"] if item[0] is not twin]
        if seen:
            twin.pack_forget()
        else:
            items.insert(next((index for index, item in enumerate(items) if item[1].get("side") == "left"), len(items)),
                         (twin, {"side": "left", "padx": padx}))
        flow["items"], flow["shape"] = items, "stale"
        self._flow_footer(footer)

    def _item_cards(self, parent):
        px = self.px
        self._item_header(self._head_strip(parent), tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        self.chip_row = FlowRow(parent, bg=self.shell, gap=px(6))
        self.chip_row.pack(fill="x", pady=(0, px(8)))
        self.chip_row.chips, self.chip_row.shown = {}, None
        self.filter_parts.append(self.chip_row)
        # The whole of the further filters, below their chips.
        self.more_parent = tk.Frame(parent, bg=self.shell)
        self.more_parent.pack(fill="x")
        self.more_extras, self.more_box, self.more_card = (False, False), None, None
        self.filter_parts.append(self.more_parent)
        self._above_mods(parent)
        wells = None
        if veiled_sides(self.listing):
            wells = tk.Frame(parent, bg=self.shell)
            wells.pack(fill="x")
            self.filter_parts.append(wells)
        mods = self.mods_page
        if mods is None or mods.master is not parent:
            mods = self._make_mods(parent)
        before = [widget for widget in parent.pack_slaves() if widget is not mods]
        mods.pack(fill="x", pady=(0, px(8)), after=before[-1])
        tk.Misc.tkraise(mods)  # the Tab key goes through what stands above it first
        self.filter_parts.append(mods)
        self._filters(mods.body, wells=wells)

    def _above_mods(self, parent):
        """What a view shows between the chips and the modifiers."""

    def _say_line(self, parent):
        """How the search goes, right below its button, in room kept free from the start: the window then grows once,
        with the listings (Fabi, 27.12.2026)."""
        if self.FLOOR:
            floor = self.floor = Floor(self, parent, above=self.px(12))
            floor.bind("<Configure>", lambda _event: self.scrollbar.part(), add="+")
            floor.pack(fill="x", pady=(self.px(8), 0))
            holder = floor.body
        else:
            holder = tk.Frame(parent, bg=self.shell, height=1)
            holder.pack(fill="x", padx=self.px(12))
        self.say = self._label(holder, "", color=self.colors.muted)
        self.say.pack(fill="x", pady=(0, self.px(6)))
        self._wrap(self.say)

    def _say(self):
        """The message in its line. Before the first search the button says it all."""
        if self.say is None or not self.say.winfo_exists():
            return
        self.message.pack_forget()
        words = self.message.cget("text")
        if words == self._initial_message():
            words = ""
        self.say.configure(text=words, fg=self.message.cget("fg"))
        # What the search found needs no empty line above it.
        if words or not (self.offers or self.FLOOR and self.none_found):
            if not self.say.winfo_manager():
                self.say.pack(fill="x", pady=(0, self.px(6)))
        else:
            self.say.pack_forget()
            self.say.master.configure(height=1)

    # ---- the item in one strip

    def _item_name(self):
        """A unique's own name; its base stands in the line below."""
        card = self.card
        return card.title if self.listing.unique and card and card.title else self._item_title()

    def _item_header(self, parent, *, tolerance=True, icon=46, points=16):
        """Picture, name, one quiet line with base or item level, quality, where it drops and the sockets, and at the
        right the room for poe.ninja's price (_draw_market)."""
        px, card = self.px, self.card
        ground = parent.cget("bg")
        upper = tk.Frame(parent, bg=ground)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        self.header_upper, self.header_icon, self.header_picture = upper, icon, None
        self.source_chip = None
        if card and card.icon:
            self._header_picture(card.icon)
        heading = self.title_label = self._label(upper, self._item_name(), points=points)
        heading.configure(fg=self._title_color(), font=(self.heading_family, self.pt(points), "bold"))
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self._item_traits(upper)
        self.price_cell = tk.Frame(upper, bg=ground)
        if self._usual_price():
            # Its room from the start: the price comes later and must not break the name anew.
            font = self.family, self.pt(9)
            words = "poe.ninja, " + self.terms("ohne Verderbte", "ohne Corrupted", "uncorrupted only")
            upper.columnconfigure(2, minsize=measure(upper, font, words) + px(14))
        self._whatif_header(upper)
        return upper

    def _item_traits(self, parent):
        px, listing = self.px, self.listing
        parts = []
        title = self._item_title()
        if listing.unique and " · " in title:
            parts.append(title.split(" · ", 1)[1])
        # The item level stands on its chip below, once (Fabi, 28.12.2026).
        if listing.quality:
            parts.append(self.text(f"Qualität +{listing.quality} %", f"Quality +{listing.quality}%"))
        sockets, self.socket_images = market_sockets(listing), []
        ground = parent.cget("bg")
        strip = self.traits_strip = FlowRow(parent, bg=ground, gap=px(4))
        # Each part a label of its own: a narrow window puts it into the next line whole.
        for index, part in enumerate(parts):
            text = self._label(strip, part, color=self.colors.muted, points=10)
            text.bind("<Button-1>", lambda _event: self._open_traits())
            if index:
                strip.last.configure(text=strip.last.cget("text") + " ·")
            strip.last = text
        if parts and (text := self._other_unique(strip)) is not None:
            strip.last.configure(text=strip.last.cget("text") + " ·")
            strip.last = text
        if (source := self._source_chip(strip)) is not None and parts:
            strip.last.configure(text=strip.last.cget("text") + " ·")
        if not parts and not sockets and source is None:
            strip.destroy()
            return
        strip.grid(row=1, column=1, sticky="ew", pady=(px(1), 0))
        ring = mix_color(self.theme.accent, self.colors.muted, .45)
        runes = tk.Frame(strip, bg=ground)  # they break into the next line together, none alone
        for art in sockets:
            image = socket_icon(runes, art, px(18), ring=ring, hollow=mix_color(self.field, "#000000", .55),
                                rim=self.SOCKET_RIM, art=self.SOCKET_ART)
            if image is None:
                continue
            picture = tk.Label(runes, image=image, bg=ground, bd=0, padx=0, pady=0, cursor="hand2")
            picture.image = image
            picture.pack(side="left", padx=(px(4) if self.socket_images else 0, 0))
            picture.bind("<Button-1>", lambda _event: self._open_traits())
            self.socket_images.append(picture)
        if not self.socket_images:
            runes.destroy()

    def _other_unique(self, parent):
        """The way back to the choice for an unidentified unique (poe2_price_unknown), or, where its base has only one,
        to a search of the base: a patch may have added another. None for any other item."""
        if not self.listing.unique or self.whatif is not None:
            return None
        from poe2_price_unknown import possible_uniques, unnamed_text

        if not (raw := unnamed_text(self.listing, self.raw)):
            return None
        only = len(possible_uniques(self.listing.base)) < 2
        words = self._label(parent, self.text("Nicht dieses Unique?", "Not this unique?") if only else
                            self.text("Anderes Unique wählen", "Choose another unique"),
                            color=self.colors.text, points=10)
        words.configure(cursor="hand2", takefocus=True)
        for sequence in ("<ButtonRelease-1>", "<Return>", "<space>"):
            words.bind(sequence, lambda _event: self._ask_again(raw, asked=only))
        return words

    def _ask_again(self, raw, *, asked=False):
        from poe2_item_actions_ui import open_trade_dialog

        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        home = self._spot()
        self.window.destroy()
        open_trade_dialog(parent, theme, language, px, app, item_text=raw, asked=asked, home=home)
        return "break"

    def _source_chip(self, parent):
        """Where it drops, as the last words of the quiet line, with an i for the tooltip."""
        self._hide_tip()
        self.source_chip = None
        self.source = item_source(self.listing) if self.SHOWS_SOURCE else None
        if self.source is not None:
            words = self.source_chip = SourceWords(self, parent, *chip_words(self.source, self.language))
            words.bind("<Enter>", lambda _event: self._source_tip(True), add="+")
            words.bind("<Leave>", lambda _event: self._source_tip(False), add="+")
            words.bind("<Button-1>", lambda _event: self._source_tip(True, now=True), add="+")
        return self.source_chip

    def _draw_market(self):
        """poe.ninja's price at the right of the strip, with a small note; no block of its own above the listings."""
        cell = self.price_cell
        if cell is None or not cell.winfo_exists():
            return
        for child in cell.winfo_children():
            child.destroy()
        if self.market_quote is None:
            cell.grid_remove()
            return
        px, quote, usual = self.px, self.market_quote[0], self._usual_price()
        price = self.market_price = show_money(self._label(cell, bold=True, points=14),
                                               price_text(quote.value, self.language, quote.unit), quote.unit, px(20),
                                               padx=px(4), language=self.language)
        price.pack(anchor="e")
        words, tip = self._market_note(), None
        if usual:
            uncorrupted = self._uncorrupted_price(quote)
            words = "poe.ninja" + (", " + self.terms("ohne Verderbte", "ohne Corrupted", "uncorrupted only")
                                   if uncorrupted else "")
            tip = self.text("Üblicher Preis", "Usual price"), " ".join(filter(None, (
                self.terms("Das ist der Preis der unverderbten Fassung.",
                           "Der Preis gilt für ein Item, das nicht Corrupted ist.",
                           "This is the price of the uncorrupted version.") if uncorrupted else "",
                self.text("Was deine Rolls wert sind, zeigen die Angebote unten.",
                          "What your rolls are worth, the listings below show."))))
        note = self.market_note = self._money_note(cell, words, color=self.colors.muted, points=9)
        note.configure(justify="right")
        note.pack(anchor="e")
        labels = [price, note]
        if usual and (top := self._top_rolls()):
            # Its owner should not sell a top roll for the usual price (Fabi, 21.12.2026). In the note's place: a third
            # line would push everything down as the price comes.
            note.configure(text=self.text("Höchstwurf, oft mehr wert", "Top roll, often worth more"),
                           fg=self.colors.text, font=(self.family, self.pt(9), "bold"))
            tip = self.text("Höchstwurf", "Top roll"), "\n".join((*top, "", f"{words}. {tip[1]}"))
        for label in labels if tip else ():
            label.bind("<Enter>", lambda _event, label=label: self._tip_later(label, tip), add="+")
            label.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        cell.grid(row=0, column=2, rowspan=2, sticky="ne", padx=(px(10), 0))

    # ---- the filters as chips

    def _toggle_flag(self, variable):
        variable.set(not variable.get())
        self._query_changed()

    def _chip_specs(self):
        """(key, words, lit, colour, what a click does, tip) of each chip in its order."""
        listing, specs = self.listing, []
        choices = len(self.base_values) > 1
        name = self._item_name() if listing.unique else self.base_choice.get() or self._item_title()
        specs.append(("base", name + (" ▾" if choices else ""), bool(listing.unique) or bool(self._base_value()), None,
                      self._choose_base if choices else None, None))
        removes = self.text("Ein Klick nimmt den Filter heraus.", "A click takes the filter out.")

        def ranged(key, ranges, words, plain):
            checked, lower, upper = ranges[key]
            on = checked.get()
            bounds = span_text(lower.get().strip(), upper.get().strip(), self.language)
            return (key, words(bounds) if on and bounds else plain, on, None, lambda: self._toggle_flag(checked), None)

        if listing.sockets or self.trait_filters["sockets"][0].get():
            count = listing.sockets or 0
            word = self.text("Sockel", "socket" if count == 1 else "sockets")
            specs.append(ranged("sockets", self.trait_filters,
                                lambda bounds: f"{bounds} {self.text('Sockel', 'sockets')}", f"{count} {word}"))
        if listing.item_level and not listing.unique or self.level_filters["item_level"][0].get():
            specs.append(ranged("item_level", self.level_filters, lambda bounds: f"ilvl {bounds}",
                                f"ilvl {listing.item_level or ''}"))
        both = self.both_corruptions.get()
        word = self._corruption_words()[both]
        # Red for a corrupted item, else a button like its neighbours, never the blue of a choice (Fabi, 28.12.2026).
        specs.append(("corrupted", word, False, self.CORRUPTED if self.corrupted_item and not both else None,
                      lambda: self._toggle_flag(self.both_corruptions), self._corruption_tip))
        for key, german, english in self.STATES:
            # Fractured waits behind "+ Filter" (Fabi, 28.12.2026), a chip only while it narrows the search.
            if (flag := self.state_filters.get(key)) is not None and (key != "fractured_item" or flag.get()):
                narrow = key == "fractured_item"
                specs.append((key, self.terms(german, english, english) + ("  ✕" if narrow else ""), flag.get(),
                              self.theme.accent if key == "sanctified" else None,
                              lambda flag=flag: self._toggle_flag(flag), removes if narrow else None))
        for side, flag in self.open_filters.items():
            # A magic base always shows it, a rare once "+ Filter" asks for it.
            if (exact := market_exact(listing)) or flag.get():
                specs.append((f"open-{side}", self._open_word(side) + ("" if exact else "  ✕"),
                              side in self._open_sides(), None, lambda flag=flag: self._toggle_flag(flag),
                              self._open_tip(flag) if exact else removes))
        # Whatever else narrows the search is a chip as well, and goes with a click.
        if not listing.unique and self.rarity.get() != self.initial_rarity:
            specs.append(("rarity", self.rarity.get() + "  ✕", True, None,
                          lambda: self.rarity.set(self.initial_rarity), removes))
        for key, choices, variable in (("status", self.STATUSES, self.availability), ("listed", self.LISTED, self.listed)):
            if self._choice_key(choices, variable) != choices[0][0]:
                specs.append((key, variable.get() + "  ✕", True, None,
                              lambda variable=variable, first=choices[0]: variable.set(self._choice_label(first)), removes))
        for key, ranges, german, english in (("required_level", self.level_filters, "Benötigte Stufe", "Required level"),
                                             ("quality", self.trait_filters, "Qualität", "Quality")):
            checked, lower, upper = ranges[key]
            if checked.get():
                bounds = span_text(lower.get().strip(), upper.get().strip(), self.language)
                specs.append((key, f"{self.text(german, english)} {bounds}  ✕", True, None,
                              lambda checked=checked: self._toggle_flag(checked), removes))
        specs.append(("more", self.text("+ Filter", "+ Filter"), self.more_shown, None, self._toggle_more_filters,
                      None))
        return specs

    def _open_tip(self, flag):
        if flag.get():
            return self.text("Sucht nur Items, bei denen dieser Platz wie bei deinem noch frei ist. Ein Klick sucht alle.",
                             "Searches only items with this slot still open, like yours. A click searches all.")
        return self.text("Sucht auch Items, bei denen dieser Platz belegt ist. Ein Klick sucht nur freie.",
                         "Also searches items with this slot taken. A click searches only open ones.")

    def _corruption_words(self):
        """What the chip says while only items like the own one are searched, and while both are."""
        return (self.terms("Verderbt", "Corrupted", "Corrupted") if self.corrupted_item else
                self.terms("Unverderbt", "Nicht Corrupted", "Uncorrupted"),
                self.terms("Verderbt egal", "Corrupted egal", "Corrupted or not"))

    def _corruption_tip(self):
        title = self.terms("Verderbt oder nicht", "Corrupted oder nicht", "Corrupted or not")
        if self.both_corruptions.get():
            return title, self.terms("Sucht beide. Ein Klick sucht wieder nur solche wie dein Item.",
                                     "Sucht beide. Ein Klick sucht wieder nur solche wie dein Item.",
                                     "Searches both. A click searches only items like yours again.")
        return title, self.terms("Sucht nur solche wie dein Item. Ein Klick sucht beide.",
                                 "Sucht nur solche wie dein Item. Ein Klick sucht beide.",
                                 "Searches only items like yours. A click searches both.")

    def _draw_chips(self):
        """The chips as the search stands; only what changed is drawn anew."""
        row = self.chip_row
        if row is None or not row.winfo_exists():
            return
        specs = self._chip_specs()
        order = tuple(spec[0] for spec in specs)
        if row.shown != order:
            for chip in row.chips.values():
                chip.destroy()
            # FlowRow lays its children out in the order they were made.
            row.chips = {key: Chip(self, row, press) for key, _words, _lit, _color, press, _tip in specs}
            row.shown = order
        for key, words, lit, color, press, tip in specs:
            chip = row.chips[key]
            chip.press_chip = press
            chip.tip = tip if tip is None or callable(tip) else (words.removesuffix("  ✕"), tip)
            if key == "corrupted":
                rest = mix_color(self.panel, color, .3) if color else self.page_chip
                color = color and mix_color(color, self.colors.text, .6)
                if chip.rest != rest:
                    chip.rest, chip.parts = rest, ()
                # As wide as the longer of its words: a click moves neither the chips beside it nor the card below.
                chip.least = max(measure(chip, chip.font(chip.points), one) for one in self._corruption_words()) + (
                    2 * chip.px(chip.pad))
            ink = color or (self.colors.text if lit else mix_color(self.colors.muted, self.colors.text, .35))
            chip.show((words, ink if lit or not color or key == "corrupted" else mix_color(color, self.panel, .3), False),
                      lit=lit)
        self.corruption_toggle = row.chips["corrupted"]
        row.reflow()

    def _summarize_more_filters(self):
        self._draw_chips()

    def _choose_base(self):
        """The bases one can compare with: the own one, its attribute type, the whole class, or another."""
        menu = self.base_menu = PlanMenu(self.window, self.looks, max_rows=12)
        labels = [label for _value, label in self.base_values]
        for label in labels:
            menu.add_command(label=label, command=lambda label=label: self.base_choice.set(label))
        menu.current = labels.index(self.base_choice.get()) if self.base_choice.get() in labels else None
        chip = self.chip_row.chips["base"]
        menu.tk_popup(chip.winfo_rootx(), chip.winfo_rooty() + chip.winfo_height() + self.px(4))

    def _item_states(self, parent):
        """Corruption, sanctified and a magic base's open sides are chips; whether only fractured items count, or those
        with room for a modifier, is asked here."""
        choices = []
        if (flag := self.state_filters.get("fractured_item")) is not None:
            choices.append((self.terms("Nur brüchige", "Nur Fractured", "Only fractured"), flag))
        if not market_exact(self.listing):
            choices.extend((self._open_word(side), flag) for side, flag in self.open_filters.items())
        if not choices:
            return
        box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x", pady=(self.px(8), 0))
        for words, flag in choices:
            ttk.Checkbutton(box, text=words, variable=flag, command=self._query_changed,
                            style=self._check(self.panel, points=10), cursor="hand2",
                            takefocus=False).pack(side="left", padx=(0, self.px(14)))

    def _scope(self, parent):
        """Rarity, status and age beside each other, in a narrow window below each other instead of cut."""
        super()._scope(parent)
        scope, gap = parent.winfo_children()[-1], self.px(10)
        cells = scope.winfo_children()
        scope.columns = 3

        def lay(event):
            need = max(cell.winfo_reqwidth() for cell in cells)
            columns = max(1, min(3, (event.width + gap) // (need + gap)))
            if columns == scope.columns:
                return
            scope.columns = columns
            for index, cell in enumerate(cells):
                scope.columnconfigure(index, weight=1 if index < columns else 0,
                                      uniform="scope" if index < columns else "")
                cell.grid(row=index // columns, column=index % columns, padx=(gap if index % columns else 0, 0),
                          pady=(gap if index >= columns else 0, 0))

        scope.bind("<Configure>", lay, add="+")

    def _show_more_filters(self, shown):
        self.more_shown = shown
        if shown and self.more_card is None:
            self.more_card = RoundCard(self.more_parent, self.looks, fill=self.panel, ground=self.shell, padx=12, pady=4)
            self.more_box = self.more_card.body
            self._fill_more_filters(self.more_box)
        if self.more_card is not None:
            if shown:
                self.more_card.pack(fill="x", pady=(0, self.px(8)))
            else:
                self.more_card.pack_forget()
                self.more_parent.configure(height=1)
        self._draw_chips()

    def _toggle_more_filters(self):
        self._show_more_filters(not self.more_shown)
        self._fit_to_content()

    def _reveal_filters(self):
        if self.chip_row is None:
            return
        if not self.more_shown:
            self._toggle_more_filters()
        self.canvas.yview_moveto(0)

    # ---- the modifiers

    def _make_mods(self, parent):
        """The modifiers' card without an item: tabs, tolerance, the rows' list and the line with the search button.
        In a view of one column it stays for the next item, with its finished rows (Fabi, 27.12.2026: "Ja, danach
        bauen", the check as fast as Exiled Exchange 2, which only changes what its window says)."""
        px, colors = self.px, self.colors
        page = RoundCard(parent, self.looks, fill=self.panel, ground=self.shell, padx=12, pady=9)
        self.mods_page = page if parent is self.form else None
        self.show_rest = tk.BooleanVar(self.window, value=False)
        head = self.mods_head = HeadRow(page.body, px)
        head.pack(fill="x")
        self.mods_tabs = Tabs(self, head, self._pick_tab)
        tolerance, self.head_tolerance = self._tolerance_field(head)
        word, way, _entry, percent = tolerance.winfo_children()
        word.destroy()  # "≥ 10 %" needs no word before it
        way.pack_configure(padx=(0, px(4)))
        percent.configure(font=(self.family, self.pt(FIELD_POINTS)))
        self.head_way = way.button
        head.show([self.mods_tabs], [tolerance])
        self.mod_box = tk.Frame(page.body, bg=self.panel)
        self.mod_box.pack(fill="x", pady=(px(4), 0))
        self.rows_box = tk.Frame(self.mod_box, bg=self.panel)
        self.rows_box.pack(fill="x")
        self.mods_list = DetailRows(self, self.rows_box)
        self.mods_list.pack(fill="x")
        self.head_tolerance.configure(justify="center", width=4, font=(self.family, self.pt(FIELD_POINTS)),
                                      style=self.mods_list.field_style(True))
        self.slot_box = tk.Frame(self.rows_box, bg=self.panel)
        # Straight below the boxes: the search button, and what widens the list at the right.
        foot = self.mods_foot = HeadRow(self.rows_box, px)
        foot.pack(fill="x", pady=(px(7), 0))
        self.search_holder, self.line_button = self._search_line(foot)
        # Another item or an added modifier lays the page out anew, and nothing scrolls when it fits.
        self.line_button.bind("<Map>", lambda _event: self._look_for_button(), add="+")
        self.rest_switch = Switch(foot, self.looks, "", self.show_rest, self._toggle_rest, size=(28, 15))
        self.rest_switch.label.configure(fg=colors.muted)
        self.slot_chip = Chip(self, foot, self._toggle_slots, tip=lambda: (
            self.text("Mod hinzufügen", "Add a modifier"),
            self.text("Zeigt freie Plätze: Was wäre das Item mit diesem Mod wert?",
                      "Shows the free places: what would the item be worth with that modifier?")))
        self.every_chip = Chip(self, foot, self._toggle_every, tip=lambda: (
            self.text("Alle Mods", "All mods"),
            self.text("Hakt alle an. Ein zweiter Klick holt deine Auswahl zurück.",
                      "Checks them all. A second click brings your choice back.")))
        return page

    def _clear_form(self):
        """The modifiers' card stays for the next item."""
        page = self.mods_page
        if page is None or not page.winfo_exists() or page.master is not self.form:
            self.mods_page = None  # it goes with the content of another size (_restyle_now)
            super()._clear_form()
            return
        self._hide_tip()  # no Leave comes from a tag that stays
        self.mods_list.release()
        for child in self.form.winfo_children():
            if child is not page:
                child.destroy()

    def lay_out_ahead(self):
        if self.KEEPS_MODS:
            # Neither shown nor asked for before an item comes.
            self.tolerance, self.tolerance_way = tk.StringVar(self.window), DEFAULT_WAY
            self.way_buttons, self.way_labels = [], []
            self._make_mods(self.form).pack(fill="x")
            self._stock_rows()
        super().lay_out_ahead()

    def _stock_rows(self):
        """A finished row every few milliseconds: the HUD of the running game never waits for them."""
        self.stock_job = None
        if self.spare and len(self.mods_list.spare) < ROWS_AHEAD:
            self.mods_list.stock()
            self.stock_job = self.window.after(STOCK_PAUSE, self._stock_rows)

    def adopt(self, *args, **options):
        if self.stock_job is not None:
            self.window.after_cancel(self.stock_job)
            self.stock_job = None
        if self.mods_page is not None:
            self.mods_page.pack_forget()  # not drawn below the cover before the item is in it
        super().adopt(*args, **options)

    def _filters(self, parent, *, heading=True, wells=None):
        lists = self._mod_lists()
        if self.mod_list not in lists:
            self.mod_list = self.FIRST_LIST if self.FIRST_LIST in lists and not self.listing.unique else "base"
        self.every_saved = None
        self.pseudo_seen = set()
        self.affix_sections = self.base_box = self.mods_card = self.mod_titles = self.empty_switch = None
        if self.show_rest.get():
            self.show_rest.set(False)
        self.head_tolerance.configure(textvariable=self.tolerance)
        if self.head_way not in self.way_buttons:
            self.way_buttons.append(self.head_way)
        self._paint_ways()
        self.veiled_pools = {}
        for side in dict.fromkeys(veiled_sides(self.listing)):
            from poe2_well_tile import WellTile

            self.veiled_pools[side] = WellTile(self, wells, side, ground=self.shell, pady=(0, self.px(8)))
        self._take_picks()
        self._fit_search()
        self._rest_left()  # the mouse may rest on the button since the item before
        self.mod_box = self.rows_box.master
        self.pseudo_list = self.mods_list
        self.pseudo_list.fill()
        self._render_empty_slots()
        self._refresh_filters()

    def _tab_entries(self):
        entries = list(self._mod_lists().items())
        if self._has_switch():
            german, english, _sign = second_mode(self.craft)
            entries.append(("craft", self.text(german, english)))
        return tuple(entries)

    def _paint_tabs(self):
        for tabs in (self.mods_tabs, self.craft_tabs):
            if tabs is not None and tabs.winfo_exists():
                tabs.show(self._tab_entries(), "craft" if self.mode == "craft" else self.mod_list)
                if isinstance(tabs.master, HeadRow):
                    tabs.master.reflow()

    def _pick_tab(self, key):
        if key == "craft":
            self.set_mode("craft")
            return
        if self.mode != "craft" and key == self.mod_list:
            return  # nothing folds the rows away (Fabi, 27.12.2026: "das verwirrt nur")
        with self._one_fit():
            self.show_mods(key)
            self.set_mode("price")

    def _draw_mods(self):
        self.pseudo_list.sync()
        self._paint_tabs()

    def _render_empty_slots(self):
        """The free prefixes and suffixes below the rows, each ready for a modifier."""
        box = getattr(self, "slot_box", None)
        if box is None or not box.winfo_exists():
            return
        self._take_picks()
        for child in box.winfo_children():
            child.destroy()
        free = {} if self.listing.unique else self._free_slots()
        shown = self.show_empty.get()
        for side in ("Prefix", "Suffix"):
            if shown and free.get(side):
                choices = market_affix_choices(self.listing, side, self.language)
                for _ in range(free[side]):
                    self._empty_slot(box, side, choices)
        if box.winfo_children():
            box.pack(fill="x", before=self.mods_foot, pady=(self.px(4), 0))
        else:
            box.pack_forget()
        ink = self.colors.text if shown else self.colors.muted
        self.slot_chip.show(("+ Mod", ink, False), lit=shown)
        self.slots_free = bool(sum(free.values()))
        self._place_tools()

    def _place_tools(self):
        """Beside the search button: the switch while there is something behind it, "+ Mod" while a place is free."""
        self.mods_foot.show([self.search_holder], [part for part, shown in (
            (self.rest_switch, self.pseudo_list.hidden), (self.slot_chip, self.slots_free),
            (self.every_chip, self._has_every()))
            if shown])

    def _row_start(self, tile, checked, tier, rows=None, *, fractured=False):
        """The empty box before a free place, its words in line with the rows' texts."""
        ground, px = tile.cget("bg"), self.px
        tile.columnconfigure(1, minsize=self.mods_list.tag_room() + px(GAP))
        tile.columnconfigure(2, weight=1)
        toggle = ttk.Checkbutton(tile, style=self._check(ground, gap=False, tinted=True, box=BOX), state="disabled",
                                 takefocus=False)
        toggle.grid(row=0, column=0, sticky="w", padx=(0, px(GAP)), pady=px(3))
        return toggle

    def _toggle_slots(self):
        with self._one_fit():
            self.show_empty.set(not self.show_empty.get())
            self._render_empty_slots()
            self._fit_to_content()

    def _toggle_empty(self):
        self._render_empty_slots()

    def _take_picks(self):
        """A pick of the Well of Souls keeps its row in the tile it was picked in."""
        for controls in self.filter_rows:
            tile = self.veiled_pools.get(controls.modifier.well)
            if tile is not None and (controls.holder is None or not controls.holder.winfo_exists()):
                tile.take(controls)

    def _toggle_rest(self):
        self.pseudo_list.sync()
        self._fit_to_content()

    def _has_every(self):
        """Whether "Alle Mods" says something: not without a modifier, and a waystone goes by its tier."""
        return self.listing.category != "map.waystone" and any(
            controls.side not in self.COMPUTED for controls in self.filter_rows)

    def _due_rows(self, shown):
        """The ids of the rows a tick in the open list may bring in beside those `shown`: the lines a total took the place
        of, which come back once it goes, and what "Alle Mods" checks. In "Pseudo" a total that goes keeps them, unless
        one of its lines takes its place."""
        rows = [self.filter_rows]
        if self._has_every():
            rows.append(self._tried(DetailMixin._take_every))
        if self.every_saved is not None and self.every_seen[0] != self.mod_list:
            rows.append(self._tried(DetailMixin._take_back))  # its second click, after the list was changed
        due = {controls.modifier.id for tried in rows[1:] for controls in tried if controls.checked.get()}
        while True:  # a line that comes back may itself send a further total away
            more = due.union(line.modifier.id for tried in rows for total in tried for line in total.replaced
                             if self.mod_list == "base" or any(map(total.takes, due.union(shown))))
            if more == due:
                return due
            due = more

    def _tried(self, change):
        """Copies of the rows as `change` would leave them."""
        trial = copy(self)
        trial.filter_rows = [copy(controls) for controls in self.filter_rows]
        for controls in trial.filter_rows:
            controls.checked = _Flag(bool(controls.checked.get()))
        change(trial)
        return trial.filter_rows

    def _take_every(self):
        # No line beside an unchecked defence or resistance total that counts it (Fabi, 27.12.2026), in either list.
        self._take_every_modifier("pseudo" in self._mod_lists() and not self.listing.unique)
        self._go_by(self.mod_list, every=True)

    def _take_back(self):
        """The choice from before "Alle Mods"."""
        self._set_checks(self.every_saved)
        listed, _seen, self.turned = self.every_seen
        if self.mod_list != listed:  # the other list was opened since
            self._turn_list(listed, self.mod_list)

    def _toggle_every(self):
        """Every modifier checked, a second click brings the choice back. One then takes out what does not matter: no
        search starts by itself, whatever the view (Fabi, 24.12.2026)."""
        if self.every_saved is None:
            self.every_saved = self._checks()
            self.every_seen, self.turned = (self.mod_list, set(self.pseudo_seen), self.turned), None
            self._take_every()
            self._drop_beyond_limit()
            self._query_changed()
            return
        listed, seen, _turned = self.every_seen
        self.pseudo_seen.update(seen if self.mod_list == listed else ())  # no row leaves, whatever was chosen since
        self._take_back()
        self._query_changed()
        self.every_saved = None
        self._detail_refreshed()

    def _waits_for_button(self):
        return self.every_saved is not None or super()._waits_for_button()

    def _part(self, section, tier, line):
        """"P1 19% increased Rarity of Items found": one of the lines a row sums, its affix as the row's tag writes it."""
        place = (f"{section[0]}{tier}" if section in ("Prefix", "Suffix") and type(tier) is int
                 else f"{self._part_side(section)} {self._part_tier(tier)}".strip())
        return f"{place} {self._line_text(line)}".strip()

    def _bounds_panel(self, controls):
        """What the row has no room for: tiers, its own tolerance, "Nur diesen Mod", the what-if; and what it sums."""
        bounds = super()._bounds_panel(controls)
        line = getattr(controls.holder, "detail_row", None)
        if line is not None and line.roll is not None:
            first = bounds.body.pack_slaves()[0]
            bar = line.bar = RollBar(self, bounds.body, self.mods_list.moved)
            bar.take(controls, line.roll)
            bar.pack(fill="x", pady=(0, self.px(8)), before=first)
        row, notes = controls.modifier, []
        if controls.total:
            notes.append(self.text("Summe aus: ", "Sum of: ") + " · ".join(
                (f"{factor} × " if factor > 1 else "") + self._line_text(line)
                for _group, line, factor in controls.total.sources))
        elif row.sources and (summed := market_summed_parts(self.listing).get(row.id)):
            notes.append(self.text("Summe aus: ", "Sum of: ") + " · ".join(
                self._part(*part) for part in summed))
        if row.against:
            notes.append(self.text("Nicht gesucht: ", "Not searched: ") + " · ".join(map(self._line_text, row.against)))
        for note in notes:
            label = self._label(bounds.body, note, color=self.colors.muted, points=9)
            label.pack(fill="x", pady=(self.px(6), 0))
            self._wrap(label)
        return bounds

    def _toggle_bounds(self, controls):
        with self._one_fit():
            super()._toggle_bounds(controls)
            self._fit_to_content()

    def _filters_refreshed(self):
        super()._filters_refreshed()
        self._detail_refreshed()

    def _detail_refreshed(self):
        """What the card says beside its rows: tabs, the switch and "Alle Mods"."""
        if getattr(self, "every_chip", None) is None or not self.every_chip.winfo_exists():
            return
        self._paint_tabs()
        count = self.pseudo_list.hidden
        self.rest_switch.label.configure(text=self.terms(*(f"{words} ({count})" for words in (
            "Weitere Zeilen", "Weitere Zeilen", "More lines"))))
        on = self.every_saved is not None
        self.every_chip.show((self.text("Alle Mods", "All mods"), self.colors.text if on else self.colors.muted, False),
                             lit=on)
        self._place_tools()

    def _count_text(self, selected, count):
        return f"{selected} / {count} Mods"

    # ---- listings, one line each

    def _offers_in_card(self, parent):
        px = self.px
        card = self.offers_box = Floor(self, parent) if self.FLOOR else RoundCard(
            parent, self.looks, fill=self.panel, ground=self.shell, padx=12, pady=9)
        ground = ground_of(card.body)
        self.offers_card, self.listings_folded = None, False
        self.by_points, self.points = False, {}
        head = self.offer_title = self.price_box = HeadRow(card.body, px, gap=5)
        head.pack(fill="x")
        self.unit_buttons = {}
        for ident, unit, german in (("", "", ""), *self.CURRENCIES):
            title = self.terms(german, unit, unit) if ident else self.text("Alle", "All")
            chip = self.unit_buttons[ident] = Chip(self, head, lambda ident=ident: self._pick_currency(ident),
                                                   pad=6 if ident else CHIP_PAD, fill=ground,
                                                   tip=(title, "") if ident else None)
            chip.art = build_icon(chip, market_unit_art(unit), px(18)) if ident else None
            chip.title = title
        self.hits = Chip(self, head, self._fold_listings, fill=ground, pad=8, tip=lambda: (self.text(
            "Angebote", "Listings"), self.text("Ein Klick klappt sie zu oder auf.", "A click folds them or opens them.")))
        self.order_chip = Chip(self, head, self._turn_order, fill=ground, pad=8, tip=lambda: (
            self.price_order.get(), self.text("Ein Klick dreht die Reihenfolge um.", "A click turns the order around.")))
        self.points_chip = Chip(self, head, self._toggle_points, fill=ground, pad=8, tip=lambda: (
            self.terms(*WEIGHTED_WORDS["points"]), self.terms(*WEIGHTED_WORDS["points_tip"])))
        self.limits = tk.Frame(card.body, bg=ground)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=ground)
            cell.pack(side="left", padx=(0, px(10)))
            self._field(label, self._entry(cell, variable))
        self._offer_panel(card.body, title="", prices=False)
        self.status_area.pack_configure(pady=(px(5), 0))
        if self.say is None:
            self.message.pack_configure(before=self.results, pady=(px(3), px(3)))
        self._say()
        self._paint_offers_head()
        self._show_offers_box()
        if self.limit_job is not None and (limit := self.limit_box) is not None and limit.winfo_exists():
            self._place_limit(limit)  # another item: it stood in the page before

    def _paint_offers_head(self):
        head = self.price_box
        if head is None or not head.winfo_exists():
            return
        colors = self.colors
        for ident, chip in self.unit_buttons.items():
            on = ident == self.currency
            chip.show(chip.art or (chip.title, colors.text if on else colors.muted, False), lit=on)
        total = self.found_total if self.found_total is not None else len(self.offers)
        text = ""
        if self.offers:
            number = f"{total:,}" if self.language == "en" else f"{total:,}".replace(",", ".")
            text = f"{number} " + self.text("Treffer", "result" if total == 1 else "results")
        text = " · ".join(filter(None, (text, self._found_ago())))
        if text:
            self.hits.show((text + (" ▸" if self.listings_folded else ""), colors.muted, False))
        arrow = "…" if self.turning is not None else "▴" if self.price_order.get() == self._orders()[0] else "▾"
        self.order_chip.show((f"{self.text('Preis', 'Price')} {arrow}", colors.muted, False))
        limited = bool(self.currency)
        if limited != bool(self.limits.winfo_manager()):
            if limited:
                self.limits.pack(fill="x", after=head, pady=(self.px(8), 0))
            else:
                self.limits.pack_forget()
        # Where every listing has the same points ("Fester Wert" on all of them) the order says nothing (Fabi, 28.12.2026).
        ranked = len(self.offers) > 1 and (self.by_points or points_differ(self))
        if ranked:
            self.points_chip.show((self.terms(*WEIGHTED_WORDS["points"]), colors.text if self.by_points else colors.muted,
                                   False), lit=self.by_points)
        head.show([*self.unit_buttons.values(), *([self.hits] if text else [])],
                  [*([self.points_chip] if ranked else []), *([self.order_chip] if len(self.offers) > 1 else [])])

    def _found_ago(self):
        """"vor 3 Min. gesucht" beside the hits: listings the check still had from an earlier search (Fabi, 28.12.2026);
        nothing for those just searched."""
        if self.answered_at is None:
            return ""
        minutes = int((monotonic() - self.answered_at) // 60)
        return self.text(f"vor {minutes} Min. gesucht", f"searched {minutes} min ago") if minutes > 0 else \
            self.text("gerade eben gesucht", "searched just now")

    def _fold_listings(self, folded=None):
        self.listings_folded = not self.listings_folded if folded is None else folded
        if self.listings_folded:
            self.status_area.pack_forget()
        elif not self.status_area.winfo_manager():
            self.status_area.pack(fill="x", pady=(self.px(5), 0))
        self._paint_offers_head()

    def _open_offers(self):
        if self.listings_folded:
            self._fold_listings(False)

    def _pick_currency(self, ident):
        if ident == self.currency:
            return
        self.currency = ident
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _show_page(self, *args, **options):
        super()._show_page(*args, **options)
        if self.by_points and self.offers:
            if points_differ(self):
                self._order_listings()  # further listings take their place among the others
            else:
                self.by_points = False
                self._paint_offers_head()

    def _has_listings(self):
        """Whether the listings' card has something to show: listings, that there are none, or the currency one chose."""
        return not self.OFFERS_WAIT or bool(self.offers or self.none_found or self.currency)

    def _show_offers_box(self):
        """The listings' card comes with the listings and goes with them; nothing above it moves."""
        box = self.offers_box
        if box is None or not box.winfo_exists():
            return
        shown = self._has_listings()
        if shown and not box.winfo_manager():
            box.pack(fill="x", pady=0 if self.FLOOR else (0, self.px(8)))
        elif not shown and box.winfo_manager():
            box.pack_forget()
            if box.master is not self.form:
                box.master.configure(height=1)

    def _status(self, message):
        super()._status(message)
        if self.say is None and message:
            self.message.pack_configure(before=self.results, pady=(self.px(3), self.px(3)))
        self._say()
        self._show_offers_box()

    def _offer_error(self, *args, **options):
        super()._offer_error(*args, **options)
        self._say()

    def _offers_changed(self):
        super()._offers_changed()
        if not self.offers:
            self._open_offers()  # "Keine Angebote" is never out of sight
        self._say()
        self._show_offers_box()
        self._look_for_button()
        self._paint_offers_head()
        self._detail_refreshed()

    def _offer_details(self, offer, card, status):
        """The age, Online or Offline where a trade in person needs it, and the base where it is another."""
        own = getattr(self.card, "base", "") or getattr(self.card, "title", "")
        base = card.base or card.title
        details = [base] if not self.listing.unique and base and own and base != own else []
        if (points := self.points.get(offer.id)) is not None:
            details.insert(0, f"{points:.0f} " + self.terms(*WEIGHTED_WORDS["points"]))
        if age := listing_age(offer.listed, self.language):
            details.append(age)
        if not offer.instant and status != "securable":
            details.append("Online" if offer.online else "Offline")
        return " · ".join(details)

    def _draw_offer(self, offer, gear, card, status, *, parent=None, compact=False):
        """A listing in one line: price, age, the way to the Trade. The item shows over the words in the middle."""
        px, colors = self.px, self.colors
        parent = parent or self.results
        ground = ground_of(parent)
        # Every other line is a little lighter, on the floor beginning with the first.
        plain = len(parent.winfo_children()) % 2 == self.FLOOR
        rest, lit = ground if plain else mix_color(ground, colors.text, .035), mix_color(ground, colors.text, .1)
        row = tk.Frame(parent, bg=rest, padx=px(10), pady=px(3))
        row.pack(fill="x")
        round_off(row, px(6))
        row.columnconfigure(1, weight=1)
        row.columnconfigure(0, minsize=px(OFFER_PRICE))
        price = self._price_label(row, offer, points=12, icon=18)
        price.grid(row=0, column=0, sticky="w")
        label = self._label(row, self._offer_details(offer, card, status) or card.title or card.base, color=colors.muted)
        label.grid(row=0, column=1, sticky="w")
        label.configure(cursor="hand2")
        label.trade_card, label.trade_offer, label.trade_row = card, offer, row
        label.bind("<Button-1>", lambda _event: self._inspect_offer(row, card, offer))
        parts = [row, price, label]
        row.bind("<Configure>", lambda event: self._wrap_offer(row, price, label, event.width), add="+")
        row.trade_link = None
        if offer.trade_url:
            link = row.trade_link = self._label(row, self.text("Zum Trade ↗", "Trade ↗"), color=colors.muted)
            link.configure(cursor="hand2")
            link.bind("<Button-1>", lambda _event: self._open_browser(offer.trade_url))
            link.bind("<Enter>", lambda _event: link.configure(fg=colors.text), add="+")
            link.bind("<Leave>", lambda _event: link.configure(fg=colors.muted), add="+")
            link.grid(row=0, column=2, sticky="e", padx=(px(8), 0))
            parts.append(link)

        def paint(color):
            for part in parts:
                part.configure(bg=color)
            row.round_base = color
            row.round_again()

        for part in parts:
            part.bind("<Enter>", lambda _event: paint(lit), add="+")
            part.bind("<Leave>", lambda _event: paint(rest), add="+")
        self._hover_target(row, (label,), card, offer)
        return row

    def _wrap_offer(self, row, price, label, width):
        """Another base and an age may need two lines in a narrow window. In a narrow column the prices leave the rest more
        room."""
        px, link = self.px, row.trade_link
        prices = max(px(OFFER_PRICE if width >= px(320) else 62), price.winfo_reqwidth())
        row.columnconfigure(0, minsize=prices)
        room = max(1, width - 2 * px(10) - prices - (link.winfo_reqwidth() + px(8) if link else 0))
        if label.winfo_pixels(label.cget("wraplength")) != room:
            label.configure(wraplength=room)

    # ---- the crafting tab

    def _show_switch(self):
        if self.mode_switch is None:
            self.mode_switch = _NoSwitch(self._paint_tabs)
        self._paint_tabs()

    def _show_craft_card(self):
        super()._show_craft_card()
        # The same strip above the card: the way back.
        first = self.craft_box.pack_slaves()[0]
        self.craft_tabs = Tabs(self, self.craft_box, self._pick_tab)
        self.craft_tabs.pack(anchor="w", before=first, pady=(0, self.px(8)))
        self._paint_tabs()

    # ---- after a new size of writing

    def _parts_shown(self):
        return (self.more_shown, self.show_rest.get() if self.listing is not None else False, self.listings_folded,
                self.every_saved)

    def _show_parts(self, parts):
        more, rest, listings, every = parts
        if self.show_rest.get() != rest:
            self.show_rest.set(rest)
            self.pseudo_list.sync()
        if more != self.more_shown:
            self._show_more_filters(more)
        if every is not None:
            self.every_saved = every
            self._detail_refreshed()
        if listings != self.listings_folded and self.offers:
            self._fold_listings(listings)


class DetailView(DetailMixin, TradeDialog):
    """"Ausführlich": the listings on a floor of their own, from edge to edge."""
    FLOOR, FOOT_PAD = True, 24
