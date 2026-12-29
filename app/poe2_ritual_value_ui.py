"""Alt+R over the open Ritual window: a price at every Unique and Omen it offers (Fabi, 25.12.2026).

The stash scan (poe2_stash_value_ui.StashScanner) reads the window once per press (poe2_ritual_value). The tags lie in
one window over its grid through which every click goes to the game, each at the bottom edge of its item, as large as
the grid's cells: readable on 4K and on 1080p. As in the Runeshape book the most valuable one is green, and the prices
are the market's, with the currency's picture. Escape closes them, and so does the key while the window still offers the
same. A click on the window's buttons (reroll, defer, close, offer tribute) closes them too: the items change then, and
the old prices would lie on the new ones. For that only the mouse is looked at, never the game's picture.

Between the tags the game shows: on Windows through the colour key, on Linux through the backend's ARGB mirror, as with
the HUD (tags_float). Without either the window would cover the items, then the key does not look for the Ritual.
"""

from __future__ import annotations

import logging
import os
import tkinter.font as tkfont

from poe2_build_import_interface_controls import RoundCard
from poe2_click_beside import closes_beside, on_runbook
from poe2_money import show_money
from poe2_overlay_base import TRANSPARENT
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text, shown_price
from poe2_ritual_value import CELL_UNITS, COLUMNS, ROWS, best_offer, offer_price, price_categories
from poe2_runeshape_ui import BEST, _PriceWindow

# A tag's writing, picture and height as shares of the grid's cell, and the smallest writing (pixels).
WRITING, UNIT, HEIGHT = .33, .33, .42
SMALLEST = 9
# How far a tag stays inside its item's box (share of a cell).
INSET = .03
# The window around its grid, where its buttons lie: this far left, above, right and below of it (units of the game's
# interface). How often the mouse is looked at (ms); a click lasts longer.
AROUND = (55, 205, 60, 170)
WATCH_MS = 30
# How often the prices are looked for while a market still loads (each poe2_runeshape_ui.PRICE_POLL): two minutes. The
# first press with a market never loaded may wait longer than the book's few seconds.
PATIENCE = 400
# Linux: when the mirror takes the tags' first picture and how often a new one (ms); only a changed one is drawn.
MIRROR_FIRST_MS, MIRROR_MS = 40, 300
# What stands in place of a price: a Unique the market lists no price for, one that was not recognised.
NO_PRICE, UNKNOWN = "–", "?"


def _mirrored(app):
    """Whether the tags float through the Linux backend's mirror; POE2_SHAPE=0 switches it off, as the HUD's."""
    return (not getattr(app, "color_key", False) and os.environ.get("POE2_SHAPE", "1") != "0"
            and getattr(getattr(app, "native", None), "transparent_background", False) is True)


def tags_float(app):
    """Whether the game shows between the tags; only Linux can lack it (no mirror)."""
    return not hasattr(getattr(app, "native", None), "transparent_background") or _mirrored(app)


def tag_text(offer, price, language):
    """(text, currency) of an offer's price: "17"; "3–12" where it can be one of several, both in the dearer one's
    currency; with "?" where one of them has no price."""
    def shown(quote, unit=None):
        start = quote.priced_in(None)
        rates = {each: 1 / value for each, value in quote.values if value}
        if unit is None:
            return shown_price(start.value * offer.count, start.unit, rates)
        return dict(quote.values)[unit] * offer.count, unit

    value, unit = shown(price.high)
    text = price_text(value, language, unit)
    if price.low is not price.high and unit in dict(price.low.values):
        low = price_text(shown(price.low, unit)[0], language, unit)
        if low != text:
            text = f"{low}–{text}"
    return text + (UNKNOWN if price.open else ""), unit


class RitualPrices(_PriceWindow):
    """The price tags over the open Ritual window."""
    WATCHES_CLICKS = False  # it has its own eye on the mouse (watch)

    def __init__(self, app, reading, view, scanner):
        super().__init__(app, scanner)
        self.reading = reading
        _, view_x, view_y, *_ = view
        panel = reading.panel
        self.cell = panel.cell
        self.mirrored = _mirrored(app)
        self.ground = TRANSPARENT if getattr(app, "color_key", False) or self.mirrored else self.colors.shell
        self.window.configure(bg=self.ground)
        self.body.configure(bg=self.ground)
        self.tags = []
        self.shown = None
        self.draw()
        self.grid = (view_x + round(panel.left), view_y + round(panel.top), round(COLUMNS * panel.cell),
                     round(ROWS * panel.cell))
        self.mirror_job = self.watch_job = None
        if self.mirrored and not self.start_mirror():
            return
        self.show(*self.grid, through=True)
        native = getattr(app, "native", None)
        if all(callable(getattr(native, name, None)) for name in ("pointer", "mouse_button_held")):
            self.held = bool(native.mouse_button_held())  # a button down since before is no click beside them
            self.watch()

    def start_mirror(self):
        """The mirror before the window shows, which stays as good as invisible from then on; False: there is none."""
        try:
            self.app.native.mirror_update(self.window)
        except Exception:
            logging.exception("Ritual-Preise: kein durchsichtiges Fenster.")
            self.window.destroy()
            return False
        self.mirror_job = self.window.after(MIRROR_FIRST_MS, self.mirror_when_idle)
        return True

    def mirror_when_idle(self):
        """After the redraws Tk has queued, like the HUD's BackgroundMirror."""
        self.mirror_job = self.window.after_idle(self.mirror)

    def mirror(self):
        """Takes the tags' picture over, again and again: the prices may still load."""
        self.mirror_job = None
        try:
            self.app.native.mirror_update(self.window)
        except Exception:
            logging.exception("Ritual-Preise: durchsichtiges Fenster nicht gezeichnet.")
            self.window.destroy()
            return
        self.mirror_job = self.window.after(MIRROR_MS, self.mirror)

    def _destroyed(self, event):
        super()._destroyed(event)
        if event.widget is self.window and self.mirrored:
            self.app.native.mirror_close(self.window)

    def watch(self):
        """Closes the prices at a click on the window beside the grid, with "Beim Klick daneben schließen" anywhere
        beside it. Clicks on the items keep them: nothing moves."""
        self.watch_job = None
        native, before = self.app.native, self.held
        self.held = bool(native.mouse_button_held())
        if self.held and not before and (self.beside_the_grid(point := native.pointer()) or closes_beside(self.app)
                                           and self.off_the_grid(point)):
            self.window.destroy()
            return
        self.watch_job = self.window.after(WATCH_MS, self.watch)

    def off_the_grid(self, point):
        """Anywhere beside the items, but on no window of the Runbook."""
        if point is None or on_runbook(self.window, point):
            return False
        x, y, width, height = self.grid
        return not (x <= point[0] < x + width and y <= point[1] < y + height)

    def beside_the_grid(self, point):
        if point is None:
            return False
        x, y = point[0] - self.grid[0], point[1] - self.grid[1]
        width, height = self.grid[2:]
        left, above, right, below = (side * self.cell / CELL_UNITS for side in AROUND)
        return (-left <= x < width + right and -above <= y < height + below
                and not (0 <= x < width and 0 <= y < height))

    def draw(self):
        offers = self.reading.offers
        snapshots, loading = self.snapshots(price_categories(self.reading))
        prices = {index: offer_price(offer, snapshots) for index, offer in enumerate(offers)}
        shown = tuple(prices.values()), loading
        if shown != self.shown:
            self.shown = shown
            best = best_offer(offers, prices)
            old, self.tags = self.tags, [self.tag(offer, prices[index], index == best, loading)
                                         for index, offer in enumerate(offers)]
            for tag in old:
                tag.destroy()
        self.wait_for_prices(loading, PATIENCE)

    def redraw(self):
        super().redraw()
        self.draw()

    def tag(self, offer, price, best, loading):
        """One offer's tag, in the middle of its box's bottom edge. The writing shrinks until it fits the box."""
        cell, inset = self.cell, max(1, round(INSET * self.cell))
        width = offer.w * cell - 2 * inset
        fill = mix_color(self.colors.card, BEST, .14) if best else self.colors.card
        text, unit = (tag_text(offer, price, self.app.language) if price is not None else
                      (UNKNOWN if not offer.options else "…" if loading else NO_PRICE, None))
        picture = round(UNIT * cell) if unit else 0
        pad = max(3, round(.075 * cell))
        size = max(SMALLEST, round(WRITING * cell))
        while True:
            font = self.pixels(size, "bold")
            wide = tkfont.Font(root=self.window, font=font).measure(text) + picture + (pad // 2 if unit else 0) + 2 * pad
            if wide <= width or size <= SMALLEST:
                break
            size -= 1
            picture = min(picture, round(1.1 * size)) if unit else 0
        height = round(HEIGHT * cell)
        card = RoundCard(self.body, self.looks, fill=fill, edge=fill, ground=self.ground, radius=max(3, height // 3),
                         padx=0, pady=0)
        card.body.pack_forget()
        label = self.label(card, text, bg=fill, font=font, padx=0, pady=0,
                           color=BEST if best else self.colors.muted if price is None else self.colors.text)
        if unit:
            show_money(label, text, unit, picture, padx=0, language=self.app.language)
        label.place(relx=.5, rely=.5, anchor="center")
        wide = min(round(width), max(wide, height))
        card.place(x=round((offer.column + offer.w / 2) * cell), y=round((offer.row + offer.h) * cell) - inset,
                   width=wide, height=height, anchor="s")
        card.offer, card.label = offer, label
        return card
