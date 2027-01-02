"""An unidentified unique tells only its base. The price check asks which of the base's uniques it is, as Exiled
Exchange does, and then checks that one (Fabi, 31.12.2026: any unique Diamond stood at 5 Chaos Orbs, the Pale
Sovereign's Demand alone is worth 45 Divine Orbs)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
import re
import tkinter as tk
from tkinter import font as tkfont

from poe2_atlas_looks import smooth_edges, wrap_lines
from poe2_build_art import build_icon
from poe2_build_items import _gear_data, _items, item_card
from poe2_market import market_quote, market_unique_key
from poe2_money import money_art
from poe2_overlay_theme_art import mix_color
from poe2_price_detail import PageHead
from poe2_price_summary import price_text
from poe2_price_views import PriceView
from poe2_round_art import draw_box
from poe2_settings_tiles import CanvasButton, margins
from poe2_item_actions import market_trade_name, market_trade_type, trade_league_name

UNIDENTIFIED = re.compile(r"^(?:Unidentified|Nicht identifiziert)\b", re.I | re.M)
RARITY_LINE = re.compile(r"^(?:Rarity|Seltenheit):.*$", re.I | re.M)
# Bases GGG's Trade lists a unique on beside, or instead of, the one the catalogue names (its item list, 31.12.2026).
OTHER_BASES = {
    "Anemic Flask": ("Cradle of Blood",), "Buckled Wraps": ("Killjoy",), "Conscripted Instrument": ("Penance",),
    "Covetous Blade": ("Sable Edge",), "Cursed Blade": ("Makoto",), "Emerald": ("Grand Spectrum",),
    "Featherweight Boots": ("Seven-League Step",), "Furtive Wraps": ("Hand of Wisdom and Action",),
    "Ironclad Vestments": ("Voll's Protector",), "Irradiated Tablet": ("Anoint in Blood",),
    "Knight Armour": ("Irongrasp",), "Linen Belt": ("Midnight Braid",), "Loaded Belt": ("Belmund's Bandolier",),
    "Maji Platemail": ("Pragmatism",), "Plated Mace": ("Seeing Stars",), "Rawhide Belt": ("Umbilicus Immortalis",),
    "Reckoner Jacket": ("Zerphi's Serape",), "Ruby": ("Grand Spectrum",), "Scarlet Pendant": ("Reins of the Lord",),
    "Runemastered Plumed Focus": ("Rathpith Globe",), "Runemastered Verisium Cuffs": ("The Prisoner's Manacles",),
    "Stone Tower Shield": ("The Surrender",), "Threaded Shoes": ("Beetlebite",)}
# A runeforged or runemastered base has the uniques of the plain one, but for these.
RUNE_BASE = re.compile(r"^(?:Runeforged|Runemastered) ")
PLAIN_ONLY = frozenset({"Headhunter", "Zerphi's Genesis", "The Deepest Tower", "Blessed Bonds",
                        "Mahuxotl's Machination", "Forbidden Gaze", "Assailum", "Geofri's Sanctuary",
                        "Hand of Wisdom and Action"})
COLUMNS = 2
TWO_COLUMNS = 560  # the narrowest page two columns of names fit in


@lru_cache(maxsize=1)
def _by_base():
    """{base: names of its uniques}, both by the names the game has now, each unique once."""
    renamed = {row["name10"] for row in _gear_data()["bases"].values() if row.get("name10")}
    found = defaultdict(set)
    for name, row in _items().items():
        if row.get("kind") == "unique" and row.get("base"):
            # The catalogue writes a renamed base either way; 1.0 swapped a few (Greatbow, Double Limb Bow).
            base = row["base"] if row["base"] in renamed else market_trade_type(row["base"])
            found[base].add(market_trade_name(name))
    for base, names in OTHER_BASES.items():
        found[base].update(names)
    return {base: tuple(sorted(names)) for base, names in found.items()}


def possible_uniques(base):
    """The English names of the uniques an unidentified one of this base can be."""
    base = market_trade_type(base)
    names = _by_base().get(base, ())
    if RUNE_BASE.match(base):
        plain = _by_base().get(RUNE_BASE.sub("", base), ())
        names = tuple(sorted({*names, *(name for name in plain if name not in PLAIN_ONLY)}))
    return names


def unknown_unique(listing, raw):
    """The names an unidentified unique can have, () for any other item or one whose name is known."""
    if (listing is None or listing.unique or listing.rarity not in ("unique", "relic")
            or not UNIDENTIFIED.search(raw or "")):
        return ()
    return possible_uniques(listing.base)


def named_text(raw, name):
    """The copied text with the unique's name above its base, as the game writes it once the item is identified."""
    return RARITY_LINE.sub(lambda line: f"{line.group(0).rstrip()}\n{name}", raw, count=1)


def certain_text(listing, raw):
    """The text with its name where only one unique has the base, else as it is."""
    names = unknown_unique(listing, raw)
    return named_text(raw, names[0]) if len(names) == 1 else raw


def unnamed_text(listing, raw):
    """The text without the name chosen for it, "" for an item nobody chose one for."""
    if listing is None or not listing.unique or not UNIDENTIFIED.search(raw or ""):
        return ""
    lines = raw.splitlines()
    at = next((index for index, line in enumerate(lines) if RARITY_LINE.match(line.strip())), None)
    if at is None or at + 2 >= len(lines) or lines[at + 1].strip() != market_trade_name(listing.unique):
        return ""
    return "\n".join(lines[:at + 1] + lines[at + 2:])


class UniqueTile(CanvasButton):
    """Picture and name of one unique, at the right what it costs on poe.ninja."""

    def __init__(self, parent, view, name, title, art):
        super().__init__(parent, lambda: view.choose(name))
        self.view, self.name, self.title, self.ground, self.price = view, name, title, view.shell, None
        self.art = art
        self.configure(bg=self.ground, height=view.px(66))

    def show_price(self, price):
        if price != self.price:
            self.price = price
            self.draw()

    def draw(self, _event=None):
        view, px, colors = self.view, self.view.px, self.view.colors
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1:
            return
        self.delete("all")
        fill = mix_color(colors.card, colors.text, .07) if self.lit else colors.card
        left, right = px(66), width - px(12)
        with smooth_edges():
            self.keep = draw_box(self, 0, 0, width, height, px(12), fill)
        if art := self.art and build_icon(self, self.art, px(48), limit=160):
            self.keep.append(art)
            self.create_image(px(34), height // 2, image=art)
        if self.price:
            number, unit = self.price
            if coin := build_icon(self, money_art(unit), px(22)):
                self.keep.append(coin)
                self.create_image(right - px(11), height // 2, image=coin)
            self.create_text(right - (px(26) if coin else 0), height // 2, anchor="e", fill=colors.text,
                             text=price_text(number, view.language, unit), font=(view.family, view.pt(11), "bold"))
        # The price's room stays free from the start: the name does not break anew once it comes.
        room = right - px(74) - left
        for points in (10, 9, 8):
            font = view.family, view.pt(points), "bold"
            lines = wrap_lines(self, font, self.title, room)
            measured = tkfont.Font(root=self, font=font)
            if len(lines) <= 2 and all(measured.measure(line) <= room for line in lines):
                break
        self.words = self.create_text(left, height // 2, anchor="w", text="\n".join(lines), fill=view.unique_color,
                                      font=font)


class UniqueChoiceView(PageHead, PriceView):
    """Which unique is it? A tile for each the base can be; one opens the check of that unique in the chosen view."""
    VIEW = "unknown"
    LEADS = False
    SHOWS_MODES = SHOWS_SOURCE = LIMIT_NOTE = REMEMBERS = False
    MIN_VIEWPORT_HEIGHT = 240
    price_job = None
    tiles = ()

    def _offers_views(self):
        return False

    def _compose(self):
        px = self.px
        self.folds = []
        self.unique_color = self._title_color()
        hidden = tk.Frame(self.form, bg=self.panel)
        self._offer_panel(hidden, title="", prices=False)
        self.search_button = tk.Button(hidden, state="disabled")
        self._item_header(self._head_strip(self.form))
        line = tk.Frame(self.form, bg=self.shell)
        line.pack(fill="x", pady=(px(4), px(8)))
        self._label(line, self.text("Welches Unique ist es?", "Which unique is it?"), bold=True,
                    points=12).pack(side="left")
        self.source_note = self._label(line, "", color=self.colors.muted, points=9)
        self.source_note.pack(side="right")
        grid = self.grid = tk.Frame(self.form, bg=self.shell)
        grid.pack(fill="x")
        cards = {name: item_card({"unique": name, "base": self.listing.base}, self.language)
                 for name in unknown_unique(self.listing, self.raw)}
        self.tiles = [UniqueTile(grid, self, name, cards[name].title or name, cards[name].icon)
                      for name in sorted(cards, key=lambda name: (cards[name].title or name).casefold())]
        self.columns = 0
        # The width the window opens at, the player's own if there is one: else it is measured for the wrong rows.
        self._place_tiles(self._usual_width() - 2 - 2 * px(self.BODY_PAD[0]))
        grid.bind("<Configure>", lambda event: self._place_tiles(event.width))
        self._none_of_these(self.form).pack(anchor="w", pady=(px(2), 0))
        self._load_prices()

    def _item_header(self, parent):
        """The item stands where the check of the chosen unique shows it: nothing moves with the choice."""
        px = self.px
        upper = self.header_upper = tk.Frame(parent, bg=self.shell)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        self.header_icon, self.header_picture, self.source_chip = self.ITEM_ICON, None, None
        if self.card and self.card.icon:
            self._header_picture(self.card.icon)
        heading = self.title_label = self._label(upper, self._item_title(), points=self.ITEM_POINTS)
        heading.configure(fg=self.unique_color, font=(self.heading_family, self.pt(self.ITEM_POINTS), "bold"))
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self._label(upper, self.terms("Nicht identifiziert", "Unidentified", "Unidentified"), color=self.colors.muted,
                    points=10).grid(row=1, column=1, sticky="w", pady=(px(1), 0))

    def _place_tiles(self, width):
        """Side by side, below each other in a narrow window."""
        px = self.px
        columns = COLUMNS if width >= px(TWO_COLUMNS) * max(1, self.writing / self.zoom) else 1
        if columns == self.columns:
            return
        self.columns = columns
        for column in range(COLUMNS):
            self.grid.columnconfigure(column, weight=int(column < columns), uniform="uniques" if column < columns else "")
        for index, tile in enumerate(self.tiles):
            row, column = divmod(index, columns)
            tile.grid(row=row, column=column, sticky="ew", pady=(0, px(8)), padx=margins(column, columns, px(8)))

    def _none_of_these(self, parent):
        """A unique the catalogue does not know yet: the search of the whole base."""
        quiet, lit = self.colors.muted, mix_color(self.colors.muted, self.colors.text, .6)
        words = self._label(parent, self.terms("Nicht dabei? Alle Uniques dieser Basis suchen",
                                               "Nicht dabei? Alle Uniques dieser Base suchen",
                                               "Not listed? Search every unique of this base"), color=quiet, points=9)
        words.configure(cursor="hand2", takefocus=True)
        for sequence, color in (("<Enter>", lit), ("<Leave>", quiet), ("<FocusIn>", lit), ("<FocusOut>", quiet)):
            words.bind(sequence, lambda _event, color=color: words.configure(fg=color))
        for sequence in ("<ButtonRelease-1>", "<Return>", "<space>"):
            words.bind(sequence, lambda _event: self._open_check(self.raw, asked=True))
        return words

    def choose(self, name):
        return self._open_check(named_text(self.raw, name))

    def _open_check(self, raw, *, asked=False):
        from poe2_item_actions_ui import open_trade_dialog

        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        home = self._spot()
        self.window.destroy()
        return open_trade_dialog(parent, theme, language, px, app, item_text=raw, asked=asked, home=home)

    # ---- the prices of poe.ninja

    def _load_prices(self, tries=0):
        """The tiles' prices, at once where they are at hand; loading ones are asked for until they come."""
        self._stop_prices()
        market, league = getattr(self.app, "market", None), trade_league_name(self.league.get())
        keys = {tile: market_unique_key(replace(self.listing, unique=tile.name)) for tile in self.tiles}
        kind = next((key[0] for key in keys.values() if key), None)
        state = None
        if market is not None and kind and league:
            try:
                state = market.get(kind, online=True, league=league, unit="Chaos Orb")
            except ValueError:
                pass
        for tile, key in keys.items():
            quote = market_quote(state.snapshot, *key) if state is not None and key else None
            tile.show_price((quote.value, quote.unit) if quote else None)
        self.source_note.configure(text="poe.ninja" if any(tile.price for tile in self.tiles) else "")
        if state is not None and state.status == "loading" and tries < self.PRICE_TRIES:
            self.price_job = self.window.after(self.PRICE_POLL, lambda: self._load_prices(tries + 1))

    PRICE_POLL, PRICE_TRIES = 150, 60

    def _stop_prices(self):
        if self.price_job is not None:
            self.window.after_cancel(self.price_job)
            self.price_job = None

    def _stop_jobs(self):
        super()._stop_jobs()
        self._stop_prices()

    def _clear_form(self):
        self._stop_prices()
        super()._clear_form()

    def _on_destroy(self, event):
        if event.widget is self.window:
            self._stop_prices()
        super()._on_destroy(event)

    def _league_changed(self):
        super()._league_changed()
        self._other_prices()

    def _update_league_choices(self):
        """GGG's league list came and may replace a league that ended."""
        league = self.league.get()
        super()._update_league_choices()
        if self.league.get() != league:
            self._other_prices()

    def _other_prices(self):
        if self.tiles and self.tiles[0].winfo_exists():
            self._load_prices()

    # ---- no search before the choice

    def search_on_open(self, handover=None):
        """Nothing is searched: the cheapest unique of the base says nothing about this one."""

    def _search_offers(self, cursor=None, reason=None):
        """See search_on_open."""

    def _elsewhere(self, raw, listing):
        if len(unknown_unique(listing, raw)) > 1:
            return False
        self._open_check(raw)
        return True
