"""The market as its own large window, beside the HUD's market page and never in its place (Fabi, 22.12.2026, L286:
"nur eine größere Variante anbietet, die man als neues Fenster separat öffnen kann").

Draft A, the shelf: the categories with their pictures on the left, the items of one as tiles in the middle, the chosen
item large on the right with its price history and a small converter. Prices, leagues and histories come from the same
store as the HUD's page (MarketViewMixin._market_view); this module asks for nothing of its own.

The tiles are drawn on one canvas and only those in view exist: the wheel, a search or another category fills the same
ones again.
"""

from __future__ import annotations

import re
import tkinter as tk
import tkinter.font as tkfont
from bisect import bisect_left, bisect_right
from collections import deque
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from time import monotonic, time

from poe2_atlas_looks import SlimScroll, fit, linespace, measure, wrap_lines
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import PlanLooks, PlanMenu
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_market import (MARKET_TYPES, MARKET_UNITS, SHORT_NAMES, TABLET_TYPES, market_art, market_rows,
                         market_unit_art)
from poe2_market_history import HOUR, ROW_HOURS, history_series, series_stats, trend_direction
from poe2_market_history_ui import UNIT_LABELS, draw_line
from poe2_market_view import MarketViewMixin
from poe2_mod_icons import sign_icon
from poe2_overlay_base import DANGER, SUCCESS
from poe2_overlay_controls import bind_own, brand_title, watch
from poe2_overlay_lookup import QUERY_LIMIT, search_text
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color, status_color
from poe2_round_art import pill_image
from poe2_sheet import ART_LIMIT, HeadBar, Hint, KeptPlace, Panel, SearchField, Sheet
from poe2_tool_dock import tool_window

JOINT = re.compile(r"(?:ungs|keiten)(?=[a-zäöü]{4})")
WHOLE = re.compile(r"\([^()]*\)|\w+-\w+[’']\w+")  # "(Stufe 20)" and "Uul-Netol's" stay on one line
SPACE, HYPHEN = "\ue000", "\ue001"  # stand for a space and a hyphen where no line may break
TILE_HOURS = 24  # the change a tile shows
RANGES = ((24, "24 h", "24 h"), (48, "48 h", "48 h"), (336, "2 Wochen", "2 weeks"))
SINCE = {24: ("seit gestern", "since yesterday"), 48: ("in 48 h", "in 48 h"), 336: ("in 2 Wochen", "in 2 weeks")}
RISING, RISING_FILL = "#8fd79d", "#1d2f22"
FALLING, FALLING_FILL = "#f09b8f", "#36211f"
OLD = "#e3a84c"  # prices older than STALE
STALE = 3 * HOUR
SEARCH_DELAY = 160  # ms after the last keystroke
POLL, TICK = 120, 60_000  # ms between two looks at prices on their way, and at an open window's prices
SEARCH_MARKETS = 3  # a search asks for the prices of at most this many categories, more only show what is loaded
OPEN_STEP = 40  # ms between two parts of the window on its first opening: each shows before the next is drawn
ART_SLICE = .012  # seconds of picture work at a time, so the window stays quick while a category fills


# Numbers ----------------------------------------------------------------------------------------------------------

def price_text(value, fine=False):
    """A price as Fabi's draft writes it: whole from 100 on, one decimal below, two below a tenth ("53.630", "27,6",
    "0,09"); German separators in all interface languages like format_price. fine: the converter's amounts, below ten
    with one decimal more ("0,14", "0,022")."""
    if value is None:
        return "—"
    if value <= 0:
        return "0"
    if fine and value < 10:
        step = "0.01" if value >= .1 else "0.001" if value >= .01 else "0.0001"
    else:
        step = "1" if value >= 100 else "0.1" if value >= .1 else "0.01"
    shown = Decimal(str(value)).quantize(Decimal(step), rounding=ROUND_HALF_UP)
    if not shown:
        return "<" + step.replace(".", ",")
    text = f"{shown:,}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))


def parse_amount(text):
    """A typed amount as a number: "1.500" and "1500" are 1500, "1,5" and "1.5" one and a half; None for no number."""
    text = re.sub(r"[\s'’]", "", text)
    if "," in text and "." in text:
        decimal = max(text.rfind(","), text.rfind("."))
        text = re.sub(r"[.,]", "", text[:decimal]) + "." + text[decimal + 1:]
    elif re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", text) or text.count(".") > 1:
        text = text.replace(".", "")
    else:
        text = text.replace(",", ".")
    if not re.fullmatch(r"\d+\.?\d*|\.\d+", text) or len(text) > 24:
        return None
    return float(text)


def change_text(percent):
    """ "+80 %", "−14 %", "0 %"."""
    if percent is None or abs(percent) < .5:
        return "0 %"
    amount = int(Decimal(str(abs(percent))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return f"{'+' if percent > 0 else '−'}{amount:,} %".replace(",", ".")


def row_key(category, row):
    """An item's identity, the same before its price arrives (offline catalogue) and after."""
    return category, row.id if category in TABLET_TYPES else search_text(row.name), row.variant


# Text widths ------------------------------------------------------------------------------------------------------

class Ruler:
    """Measures a font by the widths of its characters: a category has up to 150 names, and under X11 each Tk measure
    takes about a millisecond. It stands in for a font in poe2_atlas_looks.wrap_lines and fit."""

    def __init__(self, root, font):
        self.font, self.widths = tkfont.Font(root=root, font=font), {}

    @classmethod
    def of(cls, widget, font):
        root = widget._root()
        known = root.__dict__.setdefault("_market_rulers", {})
        if font not in known:
            known[font] = cls(root, font)
        return known[font]

    def measure(self, text):
        widths = self.widths
        total = 0
        for letter in text.replace(SPACE, " ").replace(HYPHEN, "-"):
            if letter not in widths:
                widths[letter] = self.font.measure(letter)
            total += widths[letter]
        return total


def name_lines(widget, owner, name, width, sizes, limit=3):
    """(font size, lines) of an item's name: the largest size that keeps it on one line, else at the first size in up
    to `limit` lines. A level in brackets stays whole. A German word that is too long breaks at its joint
    ("Unterstützungs-gemme"); a name still too long keeps what tells it apart, the part after its colon."""
    for size in sizes:
        if Ruler.of(widget, owner.font(size, "bold")).measure(name) <= width:
            return size, [name]
    kept = WHOLE.sub(lambda part: part[0].replace(" ", SPACE).replace("-", HYPHEN), name)
    for shown, broken in ((kept, False), (kept, True), (name, False), (name, True)):
        for size in sizes:
            ruler = Ruler.of(widget, owner.font(size, "bold"))
            words = [JOINT.sub(r"\g<0>- ", word, count=1) if broken and ruler.measure(word) > width else word
                     for word in shown.split()]
            lines = wrap_lines(widget, ruler, " ".join(words), width)
            if len(lines) <= limit and all(ruler.measure(line) <= width for line in lines):
                return size, [line.replace(SPACE, " ").replace(HYPHEN, "-") for line in lines]
    head, colon, tail = name.partition(": ")
    if colon:
        ends = wrap_lines(widget, ruler, tail, width)[:limit - 1]
        return size, [fit(widget, ruler, head, width), *(fit(widget, ruler, line, width) for line in ends)]
    lines = [*lines[:limit - 1], " ".join(lines[limit - 1:])]
    return size, [fit(widget, ruler, line, width) for line in lines if line]


# The shelf --------------------------------------------------------------------------------------------------------

class Tile:
    """One tile's canvas items; `index` says which entry it shows now."""

    def __init__(self, canvas):
        self.index = self.ref = self.photo = None
        self.plate = canvas.create_image(0, 0, anchor="nw")
        self.art = canvas.create_image(0, 0)
        self.name = canvas.create_text(0, 0, justify="center")
        self.price = canvas.create_text(0, 0, anchor="w")
        self.coin = canvas.create_image(0, 0, anchor="w")
        self.chip = canvas.create_image(0, 0, anchor="w")
        self.change = canvas.create_text(0, 0)
        self.items = self.plate, self.art, self.name, self.price, self.coin, self.chip, self.change


class Shelf(SlimScroll):
    """The items of a category, or the hits of a search, as tiles that scroll."""

    def __init__(self, parent, owner):
        colors = owner.palette
        super().__init__(parent, colors.shell, owner.px, thumb=mix_color(colors.shell, colors.text, .25))
        self.owner = owner
        canvas = self.canvas
        canvas.delete(self.slot)  # the tiles lie on the canvas itself
        self.entries, self.names = (), []
        self.tops = [0]  # the top of every line of tiles, and the end of the last
        self.columns, self.width, self.height, self.tile = 1, 0, 0, 0
        self.shown_at, self.spare = {}, []  # index: its tile in view; tiles without an entry
        self.waiting, self.job = deque(), None
        self.on_hold, self.wanted = None, None  # as Sheet.on_hold, with the size to show then
        self.plates, self.lit, self.pressed = {}, None, None
        self.bind_wheel(canvas)
        canvas.bind("<Motion>", self._point)
        canvas.bind("<Leave>", lambda _event: self._light(None))
        canvas.bind("<ButtonPress-1>", lambda event: setattr(self, "pressed", self.index_at(event.x, event.y)))
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Destroy>", lambda _event: self.stop())

    # Layout ---------------------------------------------------------------------------------------------------

    def _fit(self, event):
        if self.on_hold is not None:
            self.wanted = event.width, event.height
            self.on_hold()
            return
        self.show(event.width, event.height)

    def draw(self):
        """The tiles, held back until now."""
        if self.wanted is not None:
            self.show(*self.wanted)

    def show(self, width, height):
        """Takes the size of the shelf; tests call it without a window on the screen."""
        resized = width != self.width
        self.width, self.height = width, height
        if resized:
            self.arrange()
        else:
            self.fill()

    def _show(self, first, last):
        super()._show(first, last)
        self.fill()

    def _scroll(self, event):
        first, last = self.shown
        if first <= 0 and last >= 1:
            return None
        self.canvas.yview_scroll(-4 if event.num == 4 or (event.num != 5 and event.delta > 0) else 4, "units")
        return "break"

    def set(self, entries, *, top=False):
        """Shows other entries [(category, row)]; top: from the first line on."""
        same = [row.name for _category, row in entries] == [row.name for _category, row in self.entries]
        self.entries = tuple(entries)
        if same and not top:
            self.repaint()
            return
        if top:
            self.canvas.yview_moveto(0)
        self.arrange()

    def arrange(self):
        """Lines the tiles up at the shelf's width: every line as high as its longest name needs."""
        if self.width <= 1:
            return
        px, owner = self.px, self.owner
        gap, room = px(12), self.width - px(10)
        self.columns = max(1, (room + gap) // (px(160) + gap))
        tile = (room - gap * (self.columns - 1)) // self.columns
        for shown in self.shown_at.values():
            self._put_away(shown)
        self.shown_at.clear()
        if tile != self.tile:
            self.tile = tile
            self.plates.clear()
        labels = [row.label(owner.language) for _category, row in self.entries]
        self.names = [name_lines(self.canvas, owner, label, tile - 2 * px(9), (12, 11)) for label in labels]
        for start in range(0, len(labels), self.columns):  # one size in a line of tiles
            line = range(start, min(start + self.columns, len(labels)))
            if (size := min(self.names[index][0] for index in line)) < 12:
                for index in line:
                    self.names[index] = name_lines(self.canvas, owner, labels[index], tile - 2 * px(9), (size,))
        step = round(linespace(self.canvas, owner.font(12, "bold")) * 1.02)
        self.tops = [0]
        for start in range(0, len(self.names), self.columns):
            lines = max(len(lines) for _size, lines in self.names[start:start + self.columns])
            self.tops.append(self.tops[-1] + px(188) + (lines - 1) * step + gap)
        self.canvas.configure(scrollregion=(0, 0, self.width, max(1, self.tops[-1] - gap)))
        self.fill()

    def box(self, index):
        line, column = divmod(index, self.columns)
        x = column * (self.tile + self.px(12))
        return x, self.tops[line], x + self.tile, self.tops[line + 1] - self.px(12)

    def index_at(self, x, y):
        y = self.canvas.canvasy(y)
        line = bisect_right(self.tops, y) - 1
        index = line * self.columns + int(x // (self.tile + self.px(12))) if self.tile else -1
        if not 0 <= index < len(self.entries) or line < 0 or x // (self.tile + self.px(12)) >= self.columns:
            return None
        left, top, right, bottom = self.box(index)
        return index if left <= x < right and top <= y < bottom else None

    def reveal(self, index):
        """Scrolls just as far as the entry needs to be seen whole."""
        if not self.entries or self.height <= 1:
            return
        _left, top, _right, bottom = self.box(index)
        first, total = self.canvas.canvasy(0), max(1, self.tops[-1] - self.px(12))
        if top < first or bottom > first + self.height:
            self.canvas.yview_moveto(max(0, top - self.px(12) if top < first else bottom - self.height) / total)

    # Tiles ----------------------------------------------------------------------------------------------------

    def fill(self):
        """Gives every entry in view a tile, those that left it first."""
        if self.tile <= 0 or self.height <= 1:
            return
        first = self.canvas.canvasy(0)
        begin = max(0, bisect_right(self.tops, first) - 1) * self.columns
        end = min(len(self.entries), bisect_left(self.tops, first + self.height) * self.columns)
        for index in [index for index in self.shown_at if not begin <= index < end]:
            self._put_away(self.shown_at.pop(index))
        for index in range(begin, end):
            if index not in self.shown_at:
                self.shown_at[index] = tile = self.spare.pop() if self.spare else Tile(self.canvas)
                self._put(tile, index)
        self._paint_art()

    def repaint(self):
        for index, tile in self.shown_at.items():
            self._put(tile, index)
        self._paint_art()

    def _put_away(self, tile):
        tile.index = None
        self.canvas.itemconfigure(tile.plate, image="")  # the plates of another width go with it
        for item in tile.items:
            self.canvas.itemconfigure(item, state="hidden")
        self.spare.append(tile)

    def _put(self, tile, index):
        canvas, owner, px = self.canvas, self.owner, self.px
        category, row = self.entries[index]
        left, top, right, bottom = self.box(index)
        middle, tile.index = (left + right) / 2, index
        canvas.coords(tile.plate, left, top)
        self._paint_plate(tile)
        canvas.coords(tile.art, middle, top + px(62))
        ref = market_art(row) or f"topics/market/{category}"
        if ref != tile.ref:
            tile.ref, tile.photo = ref, None
            canvas.itemconfigure(tile.art, image="")
            self.waiting.append(tile)
        elif tile.photo is None:
            self.waiting.append(tile)
        size, lines = self.names[index]
        area = bottom - px(48) - (top + px(108))
        canvas.coords(tile.name, middle, top + px(108) + area / 2)
        canvas.itemconfigure(tile.name, text="\n".join(lines), font=owner.font(size, "bold"),
                             fill=mix_color(owner.palette.text, owner.palette.card, .1))
        for item in (tile.plate, tile.art, tile.name):
            canvas.itemconfigure(item, state="normal")
        self._put_price(tile, category, row, middle, bottom - px(33))

    def _put_price(self, tile, category, row, middle, y):
        """"74,5 [Chaos] (+80 %)" in the middle of the tile; a grey bar while the price is on its way."""
        canvas, owner, px = self.canvas, self.owner, self.px
        price, waits = owner.price(category, row), owner.waits(category)
        hidden = [tile.price, tile.coin, tile.chip, tile.change]
        if price is None and waits:
            width, high = px(86), px(18)
            canvas.itemconfigure(tile.chip, image=pill_image(canvas, width, high, owner.palette.field))
            canvas.coords(tile.chip, middle - width / 2, y)
            hidden.remove(tile.chip)
        else:
            direction, change = owner.change(category, row) if price is not None else (0, "")
            size, coin, gap = 14, px(24) if price is not None else 0, px(8)
            while True:
                text = price_text(price)
                font, chip_font = owner.font(size, "bold"), owner.font(min(11, size - 2), "bold")
                number = Ruler.of(canvas, font).measure(text)
                chip = Ruler.of(canvas, chip_font).measure(change) + 2 * px(9) if change else 0
                chip = -(-chip // px(6)) * px(6)  # few widths, few pictures
                total = number + (px(5) + coin if coin else 0) + (gap + chip if chip else 0)
                if total <= self.tile - 2 * px(7) or size <= 10:
                    break
                size, gap = size - 1, px(6)
            x = middle - total / 2
            canvas.coords(tile.price, x, y)
            canvas.itemconfigure(tile.price, text=text, font=font,
                                 fill=owner.palette.text if price is not None else owner.palette.muted)
            hidden.remove(tile.price)
            x += number + px(5)
            if coin:
                canvas.coords(tile.coin, x, y)
                canvas.itemconfigure(tile.coin, image=owner.coin(coin))
                hidden.remove(tile.coin)
                x += coin + gap
            if chip:
                ink, fill = owner.tint(direction)
                canvas.coords(tile.chip, x, y)
                canvas.itemconfigure(tile.chip, image=pill_image(canvas, chip, px(28), fill))
                canvas.coords(tile.change, x + chip / 2, y)
                canvas.itemconfigure(tile.change, text=change, font=chip_font, fill=ink)
                hidden = [item for item in hidden if item not in (tile.chip, tile.change)]
        for item in (tile.price, tile.coin, tile.chip, tile.change):
            canvas.itemconfigure(item, state="hidden" if item in hidden else "normal")

    def _paint_plate(self, tile):
        owner, colors = self.owner, self.owner.palette
        _left, top, _right, bottom = self.box(tile.index)
        if owner.item is not None and row_key(*self.entries[tile.index]) == row_key(*owner.item):
            fill = colors.tones["selected"][0]
        elif tile.index == self.lit:
            fill = mix_color(colors.card, colors.text, .06)
        else:
            fill = colors.card
        self.canvas.itemconfigure(tile.plate, image=self.plate(fill, bottom - top))

    def plate(self, fill, height):
        """The round ground of a tile: the interface's nine-slice surface, its middle repeated by Tk."""
        key = fill, height
        image = self.plates.get(key)
        if image is None:
            width = self.tile
            source, border = self.owner.looks.image(fill, fill, self.owner.palette.shell, radius=self.px(16))
            image = self.plates[key] = tk.PhotoImage(master=self.canvas, width=width, height=height)
            size_x, size_y = source.width(), source.height()
            columns = ((0, border, 0, border), (border, size_x - border, border, width - border),
                       (size_x - border, size_x, width - border, width))
            rows = ((0, border, 0, border), (border, size_y - border, border, height - border),
                    (size_y - border, size_y, height - border, height))
            for from_x, to_x, left, right in columns:
                for from_y, to_y, top, bottom in rows:
                    image.tk.call(image, "copy", source, "-from", from_x, from_y, to_x, to_y,
                                  "-to", left, top, right, bottom)
        return image

    def _paint_art(self):
        """The pictures still missing, a few at a time: one that was not shown yet costs up to 20 ms."""
        if self.job is not None:
            self.canvas.after_cancel(self.job)
            self.job = None
        until, size = monotonic() + ART_SLICE, self.px(84)
        while self.waiting:
            tile = self.waiting.popleft()
            if tile.index is not None and tile.photo is None:
                category = self.entries[tile.index][0]
                tile.photo = build_icon(self.canvas, tile.ref, size, limit=ART_LIMIT) \
                    or build_icon(self.canvas, f"topics/market/{category}", size, limit=ART_LIMIT)
                self.canvas.itemconfigure(tile.art, image=tile.photo or "")
                if monotonic() > until and self.waiting:
                    self.job = self.canvas.after(1, self._paint_art)
                    return

    def stop(self):
        if self.job is not None:
            self.canvas.after_cancel(self.job)
            self.job = None
        self.waiting.clear()

    # Pointer --------------------------------------------------------------------------------------------------

    def _point(self, event):
        index = self.index_at(event.x, event.y)
        self._light(index)
        if index is None:
            return
        name = self.entries[index][1].label(self.owner.language)
        change = self.owner.change(*self.entries[index])[1]
        if change and self.canvas.canvasy(event.y) >= self.box(index)[3] - self.px(52):
            # The tiles always show a day, whatever range the item on the right has.
            self.owner.hint.later((self, index, "change"), "", f"{change} {self.owner.text(*SINCE[TILE_HOURS])}",
                                  event.x_root, event.y_root)
        elif "…" in "".join(self.names[index][1]):
            self.owner.hint.later((self, index), "", name, event.x_root, event.y_root)
        else:
            self.owner.hint.hide()

    def _light(self, index):
        if index is None:
            self.owner.hint.hide()
        if index == self.lit:
            return
        before, self.lit = self.lit, index
        for each in (before, index):
            if each in self.shown_at:
                self._paint_plate(self.shown_at[each])
        self.canvas.configure(cursor="hand2" if index is not None else "")

    def _release(self, event):
        index, pressed = self.index_at(event.x, event.y), self.pressed
        self.pressed = None
        if index is not None and index == pressed:
            self.owner.hint.hide()
            self.owner.pick(self.entries[index])

    def said(self):
        """[(name, price, change)] of the tiles in view, for tests and checks."""
        def text(item):
            return self.canvas.itemcget(item, "text") if self.canvas.itemcget(item, "state") != "hidden" else ""

        return [tuple(text(item) for item in (tile.name, tile.price, tile.change))
                for _index, tile in sorted(self.shown_at.items())]


# The window -------------------------------------------------------------------------------------------------------

class _Reader(MarketViewMixin):
    """Asks the store as the HUD's market page does, for a league and a currency of its own."""

    market_poll_job, content_hidden = "the window looks again itself", False

    def __init__(self, app, league, unit):
        self.app, self.market_league, self.market_league_auto, self.market_unit = app, league, False, unit
        self.market_type = "Currency"

    def state(self, category, *, online, refresh=False):
        """(MarketState with its history, league options)."""
        self.market_type = category
        state, leagues, _source = self._market_view(online=online, refresh=refresh)
        return state, leagues


class MarketWindow(KeptPlace):
    """app: root, market, website_enabled, language, theme, prefs and save_preferences of the Runbook."""
    place_key = "market_window"

    def __init__(self, app, category=None, league=None):
        self.app = app
        kept = getattr(app, "market_window_state", None) or {}
        self.load_place()
        unit = self.saved.get("unit")
        self.reader = _Reader(app, kept.get("league", "") if league is None else league,
                              unit if unit in MARKET_UNITS else "Chaos Orb")
        self.category = category if category in MARKET_TYPES else kept.get("category", "Currency")
        self.chosen = dict(kept.get("chosen", {}))  # category: the key of its chosen item
        self.hours = kept.get("hours", TILE_HOURS)
        self.states, self.leagues, self.entries, self.item = {}, (), [], None
        self.markets = set()  # the categories a search asks for
        self.detail, self.detail_waits = None, False
        self.changes, self.converting, self.edited, self.setting = {}, False, "amount", False
        self.graph, self.graph_photo = None, None
        self.jobs = {}
        self.window = tool_window(app)
        self.query = tk.StringVar(self.window)
        self.amount, self.worth = tk.StringVar(self.window, "1"), tk.StringVar(self.window)
        self.hint = Hint(self)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.dress()
        self.place()
        self.build()
        self.held = []
        if not kept:
            self.hold()
        self.load()
        self.run("tick", TICK, self.tick)
        self.window.bind("<Escape>", self.escape)
        for sequence in ("<Control-f>", "<Control-F>"):
            self.window.bind(sequence, lambda _event: self.search.focus_set())
        bind_own(self.window, "<Configure>", lambda: self.run("place", 600, self.remember_place))
        # Also when the window goes without close(), with the Runbook or its tab: a job left behind would call a
        # deleted command ("bgerror … begin").
        bind_own(self.window, "<Destroy>", self.stop)
        bind_own(self.window, "<Destroy>", self.hint.hide)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # Opening --------------------------------------------------------------------------------------------------

    def hold(self):
        """The first opening of a run cuts all its pictures. In one piece that held the HUD for over half a second
        (25.12.2026): now the categories, the tiles and the chosen item follow one another, each at its final place."""
        self.held = [self.categories.sheet, self.shelf, self.panel.sheet]
        for part in self.held:
            part.on_hold = lambda: self.run("open", OPEN_STEP, self.open_part)

    def open_part(self):
        if self.held:
            part = self.held.pop(0)
            part.on_hold = None
            part.draw()
        if self.held:
            self.run("open", OPEN_STEP, self.open_part)

    # Helpers --------------------------------------------------------------------------------------------------

    @property
    def unit(self):
        return self.reader.market_unit

    @property
    def online(self):
        return bool(getattr(self.app, "website_enabled", False))

    def text(self, de, en, hybrid=None):
        if self.language == "en":
            return en
        return hybrid if self.language == "hybrid" and hybrid is not None else de

    def font(self, size=10, weight="normal"):
        return self.family, self.looks.pt(size), weight

    def words(self):
        return self.query.get().strip()[:QUERY_LIMIT]

    @property
    def shown(self):
        """The category of the item on the right: during a search the hit's own."""
        return self.item[0] if self.item and self.words() else self.category

    def run(self, name, delay, work):
        """Runs work after a pause, in place of what waits under that name; the window's end calls all of it off."""
        self.stop(name)

        def begin():
            self.jobs.pop(name, None)
            work()

        self.jobs[name] = self.window.after(delay, begin)

    def stop(self, *names):
        for name in names or tuple(self.jobs):
            if name in self.jobs:
                self.window.after_cancel(self.jobs.pop(name))

    def category_name(self, category, short=True):
        return self.text(*(SHORT_NAMES.get(category) if short and category in SHORT_NAMES else MARKET_TYPES[category]))

    def coin(self, size, unit=None):
        return build_icon(self.window, market_unit_art(unit or self.unit), size, limit=ART_LIMIT)

    def tint(self, direction):
        """(ink, ground) of a change: green up, red down, grey for none; blue and orange with the colour aid."""
        return self.tints[direction]

    # What it shows --------------------------------------------------------------------------------------------

    def snapshot(self, category):
        state = self.states.get(category)
        return state.snapshot if state else None

    def waits(self, category):
        state = self.states.get(category)
        return state is None or state.status == "loading"

    def price(self, category, row):
        snapshot = self.snapshot(category)
        return snapshot.quote(row, self.unit) if snapshot is not None and row is not None else None

    def series(self, category, row, hours):
        """(time, price) of an item over the last hours, up to its category's newest prices."""
        state = self.states.get(category)
        history = state.history if state else None
        if hours > ROW_HOURS and self.detail is not None and self.detail.points(row.id):
            history = self.detail
        if history is None or not history.newest:
            return ()
        return history_series(history.points(row.id), self.unit, history.newest - hours * HOUR, history.newest)

    def change(self, category, row):
        """(direction, text) of a tile's change since yesterday; no text without a history."""
        key = row_key(category, row)
        if key not in self.changes:
            stats = series_stats(self.series(category, row, TILE_HOURS))
            self.changes[key] = trend_direction(stats), change_text(stats.percent) if stats else ""
        return self.changes[key]

    def load(self, refresh=False):
        """Takes what the store holds now and looks again while prices or a history are on their way. The requests are
        those of the HUD's page, a thread of the store reads and fetches them."""
        self.stop("poll")
        searching = bool(self.words())
        states, leagues, waits = {}, self.leagues, False
        for category in MARKET_TYPES if searching else (self.category,):
            wanted = category == self.category or category in self.markets
            states[category], leagues = self.reader.state(category, online=self.online and wanted,
                                                          refresh=refresh and category == self.shown)
            waits |= states[category].status == "loading" or states[category].history_loading
        waits |= bool(self.app.market.leagues_pending)
        changed = states != self.states or leagues != self.leagues
        self.states, self.leagues = states, leagues
        if changed:
            self.changes.clear()
            self.arrange()
        detail = self.two_weeks()
        changed |= detail[0] is not self.detail or detail[1] != self.detail_waits
        self.detail, self.detail_waits = detail
        if waits or self.detail_waits:
            self.run("poll", POLL, self.load)
        if changed:
            self.draw()

    def tick(self):
        """An open window keeps its prices current; the store asks the website only once an hour."""
        self.load()
        self.draw_stamp()
        self.run("tick", TICK, self.tick)

    def two_weeks(self):
        """(history, loading) of the chosen item where the range is longer than its category's history."""
        snapshot = self.snapshot(self.item[0]) if self.item else None
        if self.hours <= ROW_HOURS or snapshot is None:
            return None, False
        category, row = self.item
        batch = self.states[category].history
        return self.app.market.get_history_detail(batch.source(row.id) if batch is not None else category,
                                                  snapshot.league_id, row.id, online=self.online)

    def arrange(self):
        """The entries of the shelf and the chosen item, from the prices at hand."""
        query = self.words()

        def rows(category):
            return [(category, row) for row in market_rows(category, self.snapshot(category), "", show_all=True)]

        if query:
            found, wanted = {}, search_text(query)
            for category in MARKET_TYPES:
                for row in market_rows(category, self.snapshot(category), query):
                    # Some markets borrow items of another one (poe2_market.BORROWED_ROWS): each shows once.
                    found.setdefault(row.label("en"), (category, row))

            def rank(entry):
                names = [search_text(entry[1].label(language)) for language in ("en", "de")]
                return 0 if wanted in names else 1 if any(name.startswith(wanted) for name in names) else 2

            self.entries = sorted(found.values(), key=rank)
        else:
            self.entries = rows(self.category)
        hits = self.entries if query else ()
        self.markets = {category for category, _row in hits}
        if len(self.markets) > SEARCH_MARKETS:
            self.markets = {hits[0][0]}
        # A search shows its best hit at once; without one the item stays that was chosen before.
        own = hits or (rows(self.category) if query else self.entries)
        key = self.chosen.get(self.category)
        self.item = next((entry for entry in own if row_key(*entry) == key), own[0] if own else None)
        self.convert()

    # Choices --------------------------------------------------------------------------------------------------

    def show(self, category=None, league=None):
        """The HUD's button again while the window is open: its category and league."""
        if league is not None and league != self.reader.market_league:
            self.pick_league(league)
        if category in MARKET_TYPES and (category != self.category or self.words()):
            self.pick_category(category)

    def pick_category(self, category):
        self.stop("search")
        self.category = category
        self.setting = True
        self.query.set("")
        self.setting = False
        self.states, self.markets = {}, set()
        self.shelf.canvas.yview_moveto(0)
        self.load()

    def pick(self, entry):
        before = self.shown
        self.category, self.item = entry[0], entry
        self.chosen[self.category] = row_key(*entry)
        self.detail, self.detail_waits = None, False
        self.convert()
        self.load()
        if before != self.category:
            self.categories.draw()
        self.shelf.repaint()
        self.panel.draw()
        self.panel.top()

    def pick_league(self, league):
        self.reader.market_league, self.reader.market_league_auto = league, False
        self.states = {}
        self.load()

    def pick_unit(self, unit):
        self.reader.market_unit = unit
        self.changes.clear()
        self.states = {}  # another currency may need its rate first
        self.load()
        self.remember_place()

    def pick_hours(self, hours):
        self.hours = hours
        self.detail, self.detail_waits = None, False
        self.load()
        self.panel.draw()

    def reload(self):
        self.load(refresh=True)
        self.draw_stamp()

    def searched(self):
        """The shelf follows the search; an empty one shows the chosen item in its category again."""
        self.states = {}
        if self.words():
            self.shelf.canvas.yview_moveto(0)
        self.load()
        if self.markets - {self.category}:
            self.load()  # now also for the prices of the categories with hits
        if not self.words() and self.item in self.entries:
            self.shelf.reveal(self.entries.index(self.item))

    def typed(self, *_):
        if not self.setting:
            self.run("search", SEARCH_DELAY, self.searched)

    def clear_search(self):
        self.query.set("")
        self.run("search", 0, self.searched)

    def escape(self, _event=None):
        if self.words():
            self.clear_search()
        elif self.converting:
            self.toggle_converter()
        else:
            self.close()
        return "break"

    # Converter ------------------------------------------------------------------------------------------------

    def toggle_converter(self):
        self.converting = not self.converting
        self.convert()
        self.panel.draw()
        if self.converting:
            self.amount_entry.focus_set()
            self.amount_entry.select_range(0, "end")
        else:
            self.window.focus_set()

    def entered(self, side):
        if not self.setting:
            self.edited = side
            self.convert()

    def convert(self):
        """The side typed last stays, the other one follows the price."""
        price = self.price(*self.item) if self.item else None
        forward = self.edited == "amount"
        value = parse_amount((self.amount if forward else self.worth).get())
        result = None if value is None or not price else value * price if forward else value / price
        self.setting = True
        (self.worth if forward else self.amount).set("" if result is None else price_text(result, fine=True))
        (self.worth_entry if forward else self.amount_entry).selection_clear()
        self.setting = False

    # Layout ---------------------------------------------------------------------------------------------------

    def style_key(self):
        return self.app.language, repr(self.app.theme), chrome_family(self.app), chrome_family(self.app, heading=True), \
            text_share(self.app)

    def dress(self):
        """Language, colours and fonts of the Runbook as they are now."""
        app = self.app
        self.styled = self.style_key()
        self.language = app.language
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = colors = plan_palette(app.theme)
        self.family = chrome_family(app)
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, colors, self.family, scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        self.px = self.looks.px
        self.tints = {1: (RISING, RISING_FILL), -1: (FALLING, FALLING_FILL)}
        if getattr(app.theme, "red_green_aid", False):
            for direction, color in ((1, SUCCESS), (-1, DANGER)):
                ink = status_color(app.theme, color)
                self.tints[direction] = ink, mix_color(colors.card, ink, .17)
        self.tints[0] = mix_color(colors.text, colors.card, .25), colors.field
        self.window.title(brand_title(self.text("Markt", "Market")))
        self.window.configure(bg=colors.shell)

    def restyle(self):
        """Follows another language, theme or font; what is chosen and typed stays."""
        if not self.window.winfo_exists() or self.styled == self.style_key():
            return
        self.hint.hide()
        self.menu.unpost()
        self.stop()
        self.held = []
        self.content.destroy()
        self.dress()
        self.build()
        self.states = {}
        self.load()
        self.run("tick", TICK, self.tick)
        self.looks.dress(self.window, caption=self.palette.bar)

    def build(self):
        colors, px = self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        bar = self.bar = HeadBar(content, self, self.text("Markt", "Market"))
        self.brand, self.close_mark = bar.brand, bar.close_mark
        self.league = Sheet(bar, self, self._draw_league, colors.bar)
        self.league.pack(side="right")
        self.menu = PlanMenu(self.league, self.looks, size=12)
        self.build_search(bar)
        self.stamp = Sheet(bar, self, self._draw_stamp, colors.bar)
        self.stamp.pack(side="right")
        self.tight = False
        bar.bind("<Configure>", lambda _event: self.fit_bar())

        stage = self.stage = tk.Frame(content, bg=colors.shell, padx=px(24), pady=px(20))
        stage.pack(fill="both", expand=True)
        stage.rowconfigure(0, weight=1)
        stage.columnconfigure(1, weight=1)
        stage.bind("<Configure>", lambda event: self.fit_stage(event.width))
        self.categories = Panel(stage, self, self._draw_categories)
        self.categories.grid(row=0, column=0, sticky="nsew")
        self.shelf = Shelf(stage, self)
        self.shelf.frame.grid(row=0, column=1, sticky="nsew", padx=(px(20), px(10)))
        # In place of the shelf where there is nothing to show.
        self.notice = Panel(stage, self, self._draw_notice, ground=colors.shell)
        self.panel = Panel(stage, self, self._draw_item, self._draw_foot)
        self.panel.grid(row=0, column=2, sticky="nsew")
        self.fit_stage(px(1500))
        sheet = self.panel.sheet
        sheet.bind("<Motion>", self._point_graph, add="+")
        sheet.bind("<Leave>", lambda _event: sheet.delete("hover"), add="+")
        self.amount_entry = self.converter_entry(sheet, self.amount, "amount")
        self.worth_entry = self.converter_entry(sheet, self.worth, "worth")

    def converter_entry(self, sheet, variable, side):
        colors = self.palette
        entry = tk.Entry(sheet, textvariable=variable, width=1, bd=0, highlightthickness=0, relief="flat",
                         bg=colors.field, fg=colors.text, insertbackground=colors.text, font=self.font(18, "bold"),
                         selectbackground=colors.tones["selected"][0], selectforeground=colors.text)
        watch(entry, variable, lambda *_: self.entered(side))
        return entry

    def build_search(self, bar):
        px = self.px
        place = self.search_card = tk.Frame(bar, bg=self.palette.bar, width=px(300), height=px(42))
        place.pack_propagate(False)
        place.pack(side="right", padx=px(14))
        entry = self.search = SearchField(place, self.looks, self.text("Item suchen", "Search items"),
                                          variable=self.query, on_clear=self.clear_search)
        entry.pack(fill="both", expand=True)
        entry.bind("<Return>", lambda _event: self.run("search", 0, self.searched))
        self.setting = True
        self.typed()
        self.setting = False
        watch(entry, self.query, self.typed)

    def fit_bar(self):
        """In a narrow window the button to reload tells the time of the prices, and the search is shorter."""
        px = self.px
        parts = [self.league, self.close_mark, None if self.bar.docked else self.brand]
        need = sum(part.winfo_reqwidth() for part in parts if part is not None) + px(300 + 200 + 80)
        tight = self.bar.winfo_width() < need
        if tight != self.tight:
            self.tight = tight
            self.search_card.configure(width=px(190 if tight else 300))
            self.draw_stamp()

    def fit_stage(self, width):
        px = self.px
        self.stage.columnconfigure(0, minsize=px(276))
        self.stage.columnconfigure(2, minsize=max(px(340), min(px(400), round(width * .27))))

    def draw(self):
        """Everything after new prices or another choice."""
        self.league.configure(width=self.league_width())
        self.league.draw()
        self.draw_stamp()
        self.categories.draw()
        self.shelf.set(self.entries)
        kind = self.missing()
        if kind:
            self.shelf.frame.grid_remove()
            self.notice.grid(row=0, column=1, sticky="nsew", padx=(self.px(20), self.px(20)))
            self.notice.draw()
        else:
            self.notice.grid_remove()
            self.shelf.frame.grid()
        self.panel.draw()

    # The bar --------------------------------------------------------------------------------------------------

    def league_name(self):
        name = next((league.name for league in self.leagues if league.id == self.reader.market_league), "")
        return name.removesuffix(" · Softcore")

    def league_width(self):
        return measure(self.window, self.font(12, "bold"), self.league_name()) + self.px(20 + 16 + 8 + 16)

    def _draw_league(self, sheet, width):
        px, colors = self.px, self.palette
        high, font = px(42), self.font(12, "bold")
        name, tags = self.league_name(), ("league",)
        sheet.said.append(name)
        sheet.paint.box(0, 0, width, high, high / 2, colors.field, tags=tags)
        sheet.create_text(px(20), high / 2, text=fit(sheet, font, name, width - px(60)), anchor="w", font=font,
                          fill=colors.text, tags=tags)
        sheet.paint.image(self.looks.glyph("caret", colors.text), width - px(24), high / 2, tags=tags)
        sheet.click("league", self.open_leagues)
        return high

    def open_leagues(self):
        if self.menu.index("end") is not None:
            self.menu.delete(0, "end")
        for index, league in enumerate(self.leagues):
            self.menu.add_command(label=league.name, command=lambda ident=league.id: self.pick_league(ident))
            if league.id == self.reader.market_league:
                self.menu.current = index
        # The menu ends where the pill ends, inside the window.
        sheet, px = self.league, self.px
        longest = max((measure(sheet, self.font(12, "bold"), league.name) for league in self.leagues), default=0)
        width = max(sheet.winfo_width(), longest + 2 * px(12 + 5) + px(4))
        self.menu.post(sheet.winfo_rootx() + sheet.winfo_width() - width,
                       sheet.winfo_rooty() + sheet.winfo_height() + px(4), width=width)

    def stamp_chip(self):
        """The time of the prices as a chip, amber once they are old; None while there is nothing to say."""
        state = self.states.get(self.shown)
        snapshot = state.snapshot if state else None
        if state is None or state.status == "loading" and snapshot is None:
            return {"text": self.text("lädt …", "loading …"), "tone": "dim"}
        if snapshot is None:
            return None
        taken = datetime.fromtimestamp(snapshot.timestamp)
        old = state.status == "cached" or not self.online or time() - snapshot.timestamp > STALE
        today = taken.date() == datetime.now().date()
        when = taken.strftime("%H:%M" if today else self.text("%d.%m. %H:%M", "%b %d, %H:%M"))
        lines = [taken.strftime(self.text("%d.%m.%Y · %H:%M", "%Y-%m-%d · %H:%M")),
                 self.text("Stündliche Preisdaten", "Hourly price data")]
        if not self.online:
            lines[1] = self.text("Website-Inhalte sind in den Optionen deaktiviert.",
                                 "Website content is disabled in Settings.")
        elif old and state.status != "loading":
            lines[1] = self.text("Neuere Preise gibt es gerade nicht.", "There are no newer prices right now.")
            if state.problem:
                lines.append(state.problem[self.language == "en"])
        chip = {"text": f"{self.text('Stand', 'As of')} {when}", "tone": "dim",
                "tip": (self.text("Preisstand", "Price data"), "\n".join(lines))}
        return {**chip, "color": OLD} if old else chip

    def draw_stamp(self):
        chip = None if self.tight else self.stamp_chip()
        width = self.px(42) + (self.stamp.chip_size(chip) + self.px(12) if chip else 0)
        self.stamp.configure(width=width)
        self.stamp.draw()

    def _draw_stamp(self, sheet, width):
        px, colors, chip = self.px, self.palette, self.stamp_chip()
        high = px(42)
        if chip and not self.tight:
            sheet.chip(width - high - px(12) - sheet.chip_size(chip), high / 2, chip["text"],
                       **{key: chip[key] for key in ("tone", "tip", "color") if key in chip})
        busy = self.waits(self.shown)
        sheet.paint.disc(width - high / 2, high / 2, high, colors.field, tags=("again",))
        ink = chip["color"] if chip and "color" in chip and self.tight else colors.text
        sheet.paint.image(sign_icon(sheet, "refresh", px(20), colors.muted if busy else ink),
                          width - high / 2, high / 2, tags=("again",))
        sheet.click("again", self.reload)
        again = self.text("Preise neu laden", "Reload prices")
        sheet.tips["again"] = (again, f'{chip["tip"][0]} {chip["tip"][1]}') if self.tight and chip and "tip" in chip \
            else ("", again)
        return high

    # The categories -------------------------------------------------------------------------------------------

    def _draw_categories(self, sheet, width):
        px, colors = self.px, self.palette
        gap = px(6)
        cell, step = (width - gap) // 2, round(linespace(sheet, self.font(11, "bold")) * 1.02)
        cells = [(category, *name_lines(sheet, self, self.category_name(category), cell - px(4), (11, 10), limit=2))
                 for category in MARKET_TYPES]
        lines_of = [max(len(cell[2]) for cell in cells[start:start + 2]) for start in range(0, len(cells), 2)]
        # Eight rows of the draft fill its 900 pixels; a lower window gets smaller pictures before it scrolls.
        natural = sum(px(74) + step * lines for lines in lines_of) + gap * (len(lines_of) - 1)
        less = min(px(16), max(0, -(-(natural - sheet.room) // len(lines_of)))) if sheet.room else 0
        picture, y = px(50) - less, 0
        for index, (category, size, lines) in enumerate(cells):
            row, column = divmod(index, 2)
            height = px(74) + step * lines_of[row] - less
            x, tag = column * (cell + gap), f"category-{category}"
            on = category == self.shown
            fill = colors.tones["selected"][0] if on else sheet.ground
            sheet.paint.box(x, y, x + cell, y + height, px(12), fill, tags=(tag,))
            sheet.art(f"topics/market/{category}", x + cell / 2, y + px(9) + picture / 2, picture, tags=(tag,))
            name = "\n".join(lines)
            sheet.said.append(name)
            sheet.create_text(round(x + cell / 2), round(y + px(9) + picture + px(6) + step * len(lines) / 2),
                              text=name, justify="center", font=self.font(size, "bold"), tags=(tag,),
                              fill=colors.text if on else mix_color(colors.text, colors.card, .15))
            sheet.click(tag, lambda category=category: self.pick_category(category))
            whole = self.category_name(category, short=False)
            if whole != " ".join(lines):
                sheet.tips[tag] = "", whole
            if column or index == len(cells) - 1:
                y += height + gap
        return y - gap

    # Nothing to show ------------------------------------------------------------------------------------------

    def missing(self):
        """Why the shelf stays empty: "search", "loading", "league" or "prices"; "" where it has tiles."""
        if self.words():
            return "" if self.entries else "search"
        state = self.states.get(self.category)
        if state is None or state.status == "loading" and (state.snapshot is None or not state.snapshot.rows):
            return "" if self.entries else "loading"
        if state.snapshot is None:
            return "prices"
        return "" if state.snapshot.rows else "league"

    def _draw_notice(self, sheet, width):
        px, kind = self.px, self.missing()
        text = {"search": self.text("Kein Item gefunden", "No item found"),
                "loading": self.text("Preise werden geladen …", "Loading prices …"),
                "league": self.text("Keine Preise für diese Liga", "No prices for this league"),
                "prices": self.text("Gerade keine Preise", "No prices right now")}.get(kind)
        if text is None:
            return 1
        y = max(px(20), (sheet.room - px(290)) / 2)
        sheet.art(f"topics/market/{self.category}", width / 2, y + px(60), px(120), shade=.55)
        y = sheet.words(width / 2, y + px(136), text, 18, "bold", align="center", width=width)
        state = self.states.get(self.category)
        if kind == "prices":
            why = (self.text("Website-Inhalte sind in den Optionen deaktiviert.",
                             "Website content is disabled in Settings.") if not self.online
                   else state.problem[self.language == "en"] if state and state.problem
                   else self.text("Marktpreise für diese Liga sind derzeit nicht verfügbar",
                                  "Market prices for this league are currently unavailable"))
            chip = {"text": self.text("Warum?", "Why?"), "tip": ("", why)}
            y = sheet.chips(0, width, y + px(12), [chip], align="center", size=12, height=34)
        action = {"search": (self.text("Suche leeren", "Clear search"), self.clear_search),
                  "prices": (self.text("Erneut laden", "Try again"), self.reload)}.get(kind)
        if action:
            half = measure(sheet, self.font(13, "bold"), action[0]) / 2 + px(28)
            y = sheet.button(width / 2 - half, y + px(18), width / 2 + half, *action, tone="plain", size=13, height=46)
        return y

    # The chosen item ------------------------------------------------------------------------------------------

    def _draw_item(self, sheet, width):
        px, colors, middle = self.px, self.palette, width / 2
        self.graph = None
        category, row = self.item or (self.category, None)
        name = row.label(self.language) if row else self.category_name(category, short=False)
        size, lines = name_lines(sheet, self, name, width, (18, 16, 14))
        step = round(linespace(sheet, self.font(size, "bold")) * 1.02)
        price = self.price(category, row)
        series = self.series(category, row, self.hours) if row is not None and price is not None else ()
        # Picture and graph share the height that the rest leaves them.
        fixed = step * len(lines) + px(14 + 68 + 40 + 16 + 14 + 38)
        spare = sheet.room - fixed
        disc = min(px(190), round(spare * .5), spare - px(12 + 104))
        if disc < px(76):
            disc = -px(14)  # a low window: the picture stands on the tile already
        graph = max(px(90), min(px(300), spare - disc - px(12)))
        art = (market_art(row) if row is not None else "") or f"topics/market/{category}"
        if disc > 0:
            sheet.paint.disc(middle, disc / 2, disc, colors.field)
            sheet.art(art, middle, disc / 2, disc * .82 if row is not None else disc * .6)
        y = disc + px(14)
        sheet.said.append(name)
        for line in lines:
            sheet.create_text(round(middle), round(y + step / 2), text=line, font=self.font(size, "bold"),
                              fill=colors.text)
            y += step
        self._draw_price(sheet, middle, y + px(34), width, price, self.waits(category))
        y += px(68)
        self._draw_change(sheet, width, y, series, price)
        y += px(40) + px(16)
        if self.converting:
            self._draw_converter(sheet, width, y + (graph + px(14 + 38) - px(172)) / 2, name, art)
        else:
            self._draw_graph(sheet, width, y, graph, series, price)
            self._draw_ranges(sheet, width, y + graph + px(14))
        return y + graph + px(14 + 38)

    def _draw_price(self, sheet, middle, y, width, price, waits):
        px, colors = self.px, self.palette
        if price is None and waits:
            sheet.paint.box(middle - px(80), y - px(18), middle + px(80), y + px(18), px(18), colors.field)
            return
        text, size = price_text(price), 37 if price is not None else 24
        sheet.said.append(text)
        while True:
            font, coin = self.font(size, "bold"), round(px(50) * size / 37)
            number = measure(sheet, font, text)
            total = number + (px(14) + coin if price is not None else 0)
            if total <= width or size <= 18:
                break
            size -= 2
        x = middle - total / 2
        sheet.create_text(round(x), round(y), text=text, anchor="w", font=font,
                          fill=colors.text if price is not None else colors.muted)
        if price is not None:
            sheet.paint.image(self.coin(coin), x + number + px(14) + coin / 2, y)

    def since(self, series):
        """The time a change covers: the range's words, or its real length where the history is shorter."""
        hours = (series[-1][0] - series[0][0]) / HOUR
        if hours >= self.hours * .9:
            return self.text(*SINCE[self.hours])
        if hours < 48:
            return f"in {max(1, round(hours))} h"
        return f"in {round(hours / 24)} {self.text('Tagen', 'days')}"

    def _draw_change(self, sheet, width, y, series, price):
        stats = series_stats(series)
        if stats is not None:
            direction = trend_direction(stats)
            change = {"text": change_text(stats.percent), **({"color": self.tint(direction)[0]} if direction else {})}
            sheet.chips(0, width, y, [change, {"text": self.since(series)}], align="center", size=13, height=36, gap=10)

    def _draw_graph(self, sheet, width, y, height, series, price):
        px = self.px
        if len(series) < 2:
            if price is None and self.waits(self.shown):
                return  # the grey bar in place of the price says it
            state = self.states.get(self.item[0]) if self.item else None
            if state is None or state.status == "loading" or state.history_loading or self.detail_waits:
                chip = {"text": self.text("lädt …", "loading …"), "tone": "dim"}
            else:
                chip = {"text": self.text("Kein Verlauf", "No history"), "tone": "dim", "tip": (
                    "", self.text("Den Preisverlauf gibt es nur für die aktuelle Liga und Items mit genug Preisen.",
                                  "Price histories cover the current league and items with enough prices."))}
            sheet.chips(0, width, y + (height - px(32)) / 2, [chip], align="center", size=12, height=32)
            return
        ink = self.tint(trend_direction(series_stats(series)))[0]
        box = px(3), y + px(6), width - px(6), y + height
        points = draw_line(sheet, series, series[0][0], series[-1][0], box, ink, sheet.ground,
                           width=px(3) if self.hours <= ROW_HOURS else px(2), dot=px(4))
        self.graph = box, series, points, ink

    def _point_graph(self, event):
        """The price under the pointer: a line, a dot and a chip with price, currency and time."""
        sheet, px = self.panel.sheet, self.px
        sheet.delete("hover")
        self.graph_photo = None
        if self.graph is None:
            return
        (left, top, right, bottom), series, points, ink = self.graph
        x, y = sheet.canvasx(event.x), sheet.canvasy(event.y)
        if not (left - px(8) <= x <= right + px(8) and top - px(8) <= y <= bottom):
            return
        index = min(range(len(points)), key=lambda n: abs(points[n][0] - x))
        (moment, value), (at, height) = series[index], points[index]
        when = datetime.fromtimestamp(moment).strftime("%H:%M" if self.hours <= 24
                                                       else self.text("%d.%m. %H:%M", "%b %d, %H:%M"))
        font, coin, text = self.font(12, "bold"), px(22), price_text(value)
        number, small = measure(sheet, font, text), self.font(11)
        width = px(14) + number + px(4) + coin + px(10) + measure(sheet, small, when) + px(14)
        width = -(-width // px(8)) * px(8)
        fill = mix_color(sheet.ground, self.palette.text, .14)
        self.graph_photo = pill_image(sheet, width, px(34), fill), self.coin(coin)
        x = max(left, min(at - width / 2, right - width))
        middle = max(top + px(17), height - px(34)) if height - px(52) >= top else height + px(34)
        sheet.create_line(at, top, at, bottom, fill=mix_color(sheet.ground, self.palette.text, .25), tags="hover")
        sheet.create_oval(at - px(5), height - px(5), at + px(5), height + px(5), fill=ink, outline="", tags="hover")
        sheet.create_image(x, middle, image=self.graph_photo[0], anchor="w", tags="hover")
        sheet.create_text(x + px(14), middle, text=text, font=font, fill=self.palette.text, anchor="w", tags="hover")
        sheet.create_image(x + px(18) + number, middle, image=self.graph_photo[1] or "", anchor="w", tags="hover")
        sheet.create_text(x + px(28) + number + coin, middle, text=when, font=small, fill=self.palette.muted,
                          anchor="w", tags="hover")

    def _draw_ranges(self, sheet, width, y):
        px, colors, font = self.px, self.palette, self.font(12, "bold")
        names = [(hours, self.text(de, en)) for hours, de, en in RANGES]
        widths = [measure(sheet, font, name) + 2 * px(16) for _hours, name in names]
        x = (width - sum(widths) - px(8) * (len(names) - 1)) / 2
        for (hours, name), wide in zip(names, widths):
            tag, on = f"range-{hours}", hours == self.hours
            sheet.said.append(name)
            sheet.paint.box(x, y, x + wide, y + px(38), px(19), colors.tones["selected"][0] if on else colors.field,
                            tags=(tag,))
            sheet.create_text(round(x + wide / 2), round(y + px(19)), text=name, font=font, fill=colors.text,
                              tags=(tag,))
            sheet.click(tag, lambda hours=hours: self.pick_hours(hours))
            x += wide + px(8)

    def _draw_converter(self, sheet, width, y, name, art):
        """Two fields with an equals sign between: so many of the item, so much in the chosen currency. The item's name
        stands over its field: the Perfect Chaos Orb has the picture of the Chaos Orb."""
        px, colors, high = self.px, self.palette, self.px(60)
        size, lines = name_lines(sheet, self, name, width - px(26 + 10), (12, 11, 10), limit=1)
        sheet.create_text(round(px(26)), round(y + px(8)), text=lines[0], anchor="w", font=self.font(size, "bold"),
                          fill=colors.muted)
        y += px(22)
        focus = str(sheet.tk.call("focus"))
        for entry, picture in ((self.amount_entry, build_icon(sheet, art, px(42), limit=ART_LIMIT)),
                               (self.worth_entry, self.coin(px(38)))):
            sheet.paint.box(0, y, width, y + high, high / 2, colors.field)
            sheet.create_window(round(px(26)), round(y + high / 2), window=entry, anchor="w",
                                width=round(width - px(26 + 76)))
            sheet.paint.image(picture, width - px(42), y + high / 2)
            if entry is self.amount_entry:
                sheet.create_text(round(width / 2), round(y + high + px(15)), text="=", font=self.font(18, "bold"),
                                  fill=colors.muted)
            y += high + px(30)
        if focus in (str(self.amount_entry), str(self.worth_entry)):
            sheet.tk.call("focus", focus)  # drawn anew the field keeps the keyboard

    def _draw_foot(self, sheet, width):
        px, colors = self.px, self.palette
        label, font = self.text("Preis in", "Price in"), self.font(12, "bold")
        words, wide, high = measure(sheet, font, label), px(52), px(46)
        gap = min(px(10), (width - words - 4 * wide) / 4)
        x = (width - words - px(2) - 4 * (wide + gap)) / 2
        sheet.said.append(label)
        sheet.create_text(round(x), round(high / 2), text=label, anchor="w", font=font, fill=colors.muted)
        x += words + px(2) + gap
        for unit in MARKET_UNITS:
            tag, on = f"unit-{unit}", unit == self.unit
            sheet.paint.box(x, 0, x + wide, high, px(12), colors.tones["selected"][0] if on else colors.field,
                            tags=(tag,))
            sheet.paint.image(self.coin(px(32), unit), x + wide / 2, high / 2, tags=(tag,))
            sheet.click(tag, lambda unit=unit: self.pick_unit(unit))
            sheet.tips[tag] = "", UNIT_LABELS[unit][self.language != "de"]
            x += wide + gap
        text = self.text("Fertig", "Done") if self.converting else self.text("Umrechnen", "Convert")
        half = max(px(84), measure(sheet, self.font(15, "bold"), text) / 2 + px(28))
        usable = self.converting or bool(self.item and self.price(*self.item))
        return sheet.button(width / 2 - half, high + px(16), width / 2 + half, text,
                            self.toggle_converter if usable else self.hint.hide, tone="main" if usable else "dim",
                            size=15, height=58) + px(4)

    # Place on the screen --------------------------------------------------------------------------------------

    def kept_choices(self):
        return {"unit": self.unit}

    def close(self):
        self.stop()
        self.hint.hide()
        self.menu.unpost()
        self.remember_place()
        self.app.market_window_state = {"category": self.category, "league": self.reader.market_league,
                                        "hours": self.hours, "chosen": self.chosen}
        self.window.destroy()
        if getattr(self.app, "market_window", None) is self:
            self.app.market_window = None
