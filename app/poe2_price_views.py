"""The price check views the options offer. All share TradeDialog's search state; each lays it out differently.

verdict  what the item sells for, with its own search, how sure it is and what a free affix adds
classic  every modifier in a row with its bounds and its roll, the listings below (poe2_price_detail)
toast    one line beside the mouse that closes by itself
columns  modifiers left, listings right, searching again by itself after a change
quick    a small window beside the mouse, the full view on request
sidebar  a strip at the screen edge that keeps every check of the session
market   an item the market prices know, whatever the options name: its price in a currency of choice

Compact, price first, tabs, table and comparison were removed on 25.12.2026 (Fabi: "Es sind zu viele"); whoever had
chosen one gets another by poe2_experience.REMOVED_PRICE_VIEWS.
"""

from dataclasses import replace
import math
from pathlib import Path
import re
from threading import Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from types import SimpleNamespace

from poe2_atlas_looks import (LEVEL_COLORS, STATUS_COLORS as STATUS_TONES, LookCanvas, disc, fit, linespace, measure,
                              wrap_lines)
from poe2_build_import_interface_controls import Pill, RoundCard, ground_of
from poe2_build_art import build_icon
from poe2_build_items import item_card
from poe2_experience import kept_price_view
from poe2_hud_icons import hud_icon
from poe2_item_actions import (ATTRIBUTE_BASES, BASE_RARITIES, BOTH_WAYS, DEFAULT_WAY, NO_BETTER, NO_WORSE,
                               WIDE_WAYS, listing_age, listing_seconds,
                               market_archetype, market_archetype_first, market_base_pair, market_exceptional,
                               market_high_resistances, market_own_base, market_socket_limit, trade_item,
                               trade_league_name)
from poe2_item_actions_ui import NoOffersTile, TradeDialog
from poe2_market import MARKET_UNITS, market_art, market_exchange_rates, market_unit_art
from poe2_market_history import DETAIL_HOURS, HOUR, ROW_HOURS, history_series, series_stats
from poe2_market_history_ui import draw_line, open_market_history, row_series
from poe2_language import span_text
from poe2_overlay_base import DANGER, GOLD, MUTED, SUCCESS
from poe2_overlay_controls import FlowRow, brand_icon, round_off
from poe2_overlay_theme_art import mix_color
from poe2_price_detail import Chip, DetailMixin, DetailView, HeadRow
from poe2_prose import prose_label
from poe2_pseudo_list import OwnLines, covered_lines
from poe2_round_art import pill_image
import poe2_price_log as price_log
from poe2_price_summary import (count_text, listed_text, price_text, sale_prices, sale_range, short_label, shown_quote,
                                shown_text, summarize_prices, unit_label, whole_label)
from poe2_price_verdict import (BONE_PARTS, FAIR, STRONG_ROLL, TOLERANCE_STEPS, TOTAL_NAMES, TOTAL_SCORES, Loosen,
                                Reason, affix_upgrades, assess,
                                desecrate_text, filter_score, loosen_choices, missing_drivers, price_reasons, slam_text,
                                kombi_reason, rarity_reason, resistance_name, smart_selection, socket_reason,
                                under_market, under_market_sentence, verdict_sentences)
from poe2_stack_amounts import stack_amounts, stacks
from poe2_trade_interest import every_line
from poe2_tablets import chip_text, parse_tablet, sell_tip, text as tablet_text, tablet_chip
from poe2_well_of_souls import veiled_sides
from plattform import place_window, window_origin

DEFAULT_VIEW = "classic"
# Opened without a copied item, a small view opens this full one instead; "Full view" opens it, too.
# Every other view hands over to the detailed one: all modifiers, filters and ways to refine the search.
FULL_VIEW = "classic"
# A change of the search runs it again after this pause, so typing a bound does not search on every key.
AUTO_DELAY = 700
TOAST_SECONDS = 4
# The notice right after it was chosen in another view's menu: time to read what changed and to go back.
SWITCHED_SECONDS = 15
HISTORY_LIMIT = 20
# Verdict's chips by the kind of value, from the colours the Runbook already gives them: white for totals and the
# base (Fabi, 18.12.2026: no gold), blue and violet for prefix and suffix, the rune teal for implicits, the abyss
# green for desecrated modifiers and the item card's colours for fractured, crafted and corrupted ones. The colour
# marks the dot and the bounds; a chosen chip itself is the theme's blue.
CHIP_COLORS = {"total": "#ece8e1", "Prefix": "#7fa6ea", "Suffix": "#b9a3f0", "implicit": "#8bd4dd",
               "desecrated": "#b8d77d", "fractured": "#e4c782", "crafted": "#b8daf2", "rune": "#b8daf2",
               "corrupted": "#e36a62", "other": "#b9b5ad", "base": "#d6dbe2", "unique": "#d38b52"}
NUMBER_TEXT = re.compile(r"\d+(?:\.\d+)?")
DECIMAL_POINT = re.compile(r"(?<=\d)\.(?=\d)")
# A copied tablet's chips (Fabi's choice A, 20.12.2026): as large as in the design under the name, smaller in the quick
# look; blue for a good tablet and green for a great one, the colours of "good" and of the top level of the Atlas
# planner's ratings.
TABLET_CHIP = {"points": 13, "tall": 34, "icon": 18}
SMALL_TABLET_CHIP = {"points": 11, "tall": 27, "icon": 14}
TABLET_COLORS = {"good": LEVEL_COLORS[2], "great": LEVEL_COLORS[3]}
# The two prices to list for as tiles, each captioned by a small chip (Fabi's choice A, 20.12.2026: "Schnell weg wird
# dann grün und Mit Geduld wird gelb"): "Schnell weg" in the green of "Sicher", "Mit Geduld" in the HUD's gold. The
# website's sand (#b9a482) reads beige beside that green, the amber of "Mittel" (#e3a84c) as a warning in the same box.
SALE_TONES = {"quick": STATUS_TONES["ok"], "patient": GOLD}
SALE_ICONS = {"quick": "bolt", "patient": "hourglass"}
# Logical pixels between the tiles.
SALE_GAP = 10


class _Fold:
    """A grey pill, blue while open, that opens and closes a part of a view; the part is built on its first
    opening."""

    def __init__(self, dialog, parent, caption, summary, build, *, shown=False, eager=False, pady=(8, 0)):
        self.dialog, self.parent, self.caption, self.summary, self.build = dialog, parent, caption, summary, build
        px = dialog.px
        self.bar = tk.Frame(parent, bg=dialog.panel)
        self.bar.pack(fill="x", pady=tuple(px(value) for value in pady))
        self.button = ttk.Button(self.bar, command=self.toggle, cursor="hand2", takefocus=False)
        self.button.pack(side="left")
        self.note = dialog._label(self.bar, color=dialog.colors.muted, points=getattr(dialog, "FOLD_NOTE_POINTS", 9))
        self.note.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        dialog._wrap(self.note)
        self.body = None
        self.shown = False
        if eager:
            self._build()
        self.show(shown)
        dialog.folds.append(self)

    def _build(self):
        self.body = tk.Frame(self.parent, bg=self.dialog.panel)
        self.build(self.body)

    def show(self, shown):
        self.shown = shown
        if shown and self.body is None:
            self._build()
        if self.body is not None:
            if shown:
                self.body.pack(fill="x", after=self.bar)
            else:
                self.body.pack_forget()
                if not self.parent.pack_slaves() and not self.parent.grid_slaves():
                    # Tk keeps the size of a frame whose last part left: the closed part's room stayed below the
                    # buttons, and the window could not shrink (Fabi, 21.12.2026). Asked for anew, it is empty.
                    self.parent.configure(height=1)
        self.refresh()

    def toggle(self):
        """Opened or closed by its bar, the window takes the part's height and gives it back."""
        self.show(not self.shown)
        if self.dialog.shown and self.dialog.window.winfo_exists():
            self.dialog._fit_to_content()

    def refresh(self):
        if not self.button.winfo_exists():
            return
        caption = self.caption() if callable(self.caption) else self.dialog.text(*self.caption)
        self.button.configure(text=f"{caption}  {'▾' if self.shown else '▸'}",
                              style=self.dialog._fold_style(self.shown, getattr(self.dialog, "FOLD_POINTS", 10)))
        # A summary may end in a picture: (text, picture), such as the cheapest price and its currency.
        summary = "" if self.shown else self.summary()
        text, art = summary if isinstance(summary, tuple) else (summary, None)
        self.note.configure(text=text, image=art or "", compound="right" if art else "none")
        self.note.image = art


class PriceView(TradeDialog):
    """What the views beside the detailed one share: the price line, parts that fold away, searching again after a
    change, a copied tablet's chips and the way into the detailed view. Each lays itself out in _compose."""
    SHOWS_PRICES = True
    WIDTH = TradeDialog.BASE_WIDTH
    MORE_CAPTION = ("Filter", "Filters")
    # Search again by itself once a search ran and the search changed.
    AUTO_SEARCH = False
    # The currency icon beside the price as a part of the price's line height (_price_icon_px); the orbs' art
    # leaves a margin, so a little more than the line stands as tall as the digits.
    PRICE_ICON_LINE = 1.1

    def __init__(self, *args, **options):
        self.folds = []
        self.auto_job = None
        self.searched = False
        # A copied tablet's chips (_draw_tablet): their row and what it shows.
        self.tablet_row = self.tablet_shown = None
        # True while a search is being started: its listings are cleared before its request is on its way.
        self.search_starting = False
        super().__init__(*args, **options)

    def _parts_shown(self):
        return super()._parts_shown(), [fold.shown for fold in self.folds]

    def _show_parts(self, parts):
        cards, folds = parts
        for fold, shown in zip(tuple(self.folds), folds):
            if fold.shown != shown:
                fold.show(shown)
        super()._show_parts(cards)

    # ---- layout pieces shared by the views

    def _compact_footer(self):
        footer = self._footer(trade="Trade ↗", crafter="Crafter ↗")
        self._detailed_button(footer).pack(side="right", padx=(0, self.px(8)))
        return footer

    def _detailed_button(self, parent, *, close=True, ground=None):
        """The way into the detailed view, with this item and the modifiers chosen here. ground: the colour of the
        card it stands on, where that is not the foot of the window."""
        px = self.px
        self.detailed_button = ttk.Button(
            parent, text=self.text("Ausführlich", "Detailed"), command=lambda: self._open_full(close=close),
            style=self.looks.button("card", ground, size=self.FOOTER_POINTS) if ground else "Outline.Trade.TButton",
            cursor="hand2", padding=(px(14), px(5)))
        return self.detailed_button

    def _compact_mods(self, parent):
        """The tiles of the modifiers and the free affixes behind "+ Add modifier"."""
        self._filters(parent, heading=False)
        if not self.listing.unique:
            self.slot_fold = _Fold(self, parent, ("+ Mod hinzufügen", "+ Add modifier"), self._slot_summary,
                                   lambda _: None)
            self.slot_fold.button.configure(command=self._toggle_slots)
            # The free slots stay open for the next item of the same window.
            self.slot_fold.shown = self.show_empty.get()
            self.slot_fold.refresh()
        else:
            self.slot_fold = None

    def _toggle_slots(self):
        self.show_empty.set(not self.show_empty.get())
        self.slot_fold.shown = self.show_empty.get()
        if self.show_empty.get():
            self.show_mods("base")
        self._render_empty_slots()

    def _slot_summary(self):
        free = self._free_slots()
        parts = []
        for side, one, many, one_en, many_en in (("Prefix", "freies Präfix", "freie Präfixe", "open prefix",
                                                  "open prefixes"),
                                                 ("Suffix", "freies Suffix", "freie Suffixe", "open suffix",
                                                  "open suffixes")):
            if count := free.get(side):
                parts.append(f"{count} " + self.text(one if count == 1 else many, one_en if count == 1 else many_en))
        return " · ".join(parts) or self.text("Kein Slot frei", "No open slot")

    def _slots_changed(self):
        fold = getattr(self, "slot_fold", None)
        if fold is not None:
            fold.refresh()

    def _more_filter_parts(self):
        """The fold names rarity and status, and everything else that differs from the defaults."""
        parts = [self.rarity.get(), self.availability.get()]
        if self._choice_key(self.LISTED, self.listed):
            parts.append(self.listed.get())
        if self._base_value():
            parts.append(self.base_choice.get())
        for choices, ranges in ((self.LEVELS, self.level_filters), (self.TRAITS, self.trait_filters)):
            for key, german, english in choices:
                checked, lower, upper = ranges[key]
                if checked.get():
                    bounds = span_text(lower.get().strip(), upper.get().strip(), self.language)
                    parts.append(f"{self.text(german, english)} {bounds}")
        if not self._corruption_shown() and (scope := self._corruption_note()):
            parts.append(scope)
        parts.extend(self.terms(german, english, english) for key, german, english in self.STATES
                     if key in self.state_filters and self.state_filters[key].get())
        parts.extend(map(self._open_word, self._open_sides()))
        if tolerance := self._tolerance_part():
            parts.append(tolerance)
        if self.currency:
            parts.append(next(self.terms(german, unit, unit) for ident, unit, german in self.CURRENCIES
                              if ident == self.currency))
        if self.price_minimum.get().strip() or self.price_maximum.get().strip():
            parts.append(f"{self.text('Preis', 'Price')} {self.price_minimum.get().strip() or '…'}–"
                         f"{self.price_maximum.get().strip() or '…'}")
        return parts

    def _tolerance_part(self):
        """"Toleranz 20 %" or "− 10 %" where the tolerance is not the usual one, else ""."""
        usual = self._usual_tolerance()
        percent = self.tolerance.get().strip() or usual
        if self.tolerance_way == DEFAULT_WAY:
            return "" if percent == usual else self.text(f"Toleranz {percent} %", f"tolerance {percent}%")
        return f"{self._way_sign()} {percent} %"

    def _refine_summary(self):
        chosen = sum(controls.checked.get() for controls in self.filter_rows)
        mods = self.text(f"{chosen} von {len(self.filter_rows)} Mods", f"{chosen} of {len(self.filter_rows)} mods")
        return " · ".join([mods, *self._more_filter_parts()])

    def _filters_refreshed(self):
        for fold in self.folds:
            fold.refresh()

    # ---- prices

    def _summary(self):
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        return summarize_prices(((offer.amount, offer.currency) for offer, _, _ in self._valued()), rates)

    def _valued(self):
        """The listings the price is read from: the cheapest, whichever way they stand (poe2_price_order)."""
        return self.offers

    def _assess(self, rates):
        """The listings' Assessment, those of one seller at one price as one."""
        found = self._valued()
        return assess([(offer.amount, offer.currency) for offer, _, _ in found], rates,
                      [offer.seller for offer, _, _ in found], [listing_seconds(offer.listed) for offer, _, _ in found])

    def _shown(self, amount, currency, rates=None):
        """(text, currency) of a price the listings give, as the HUD writes prices (shown_text): 1,43 Chaos Orbs
        "10" Exalted Orbs."""
        rates = rates or self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        return shown_text(amount, currency, rates, self.language)

    def _price_line(self, parent, *, points=26, wrap=True, note=9):
        """"ab 1 ⬤ Exalted · 7 ähnliche Angebote" with the cheapest listing's currency icon. `wrap` breaks the note
        to the width it gets; a line in a row of its own (the notice) keeps it on one line, as breaking it there
        would change the row's width again and again."""
        line = tk.Frame(parent, bg=ground_of(parent))
        # Digits in the plain writing: in the Vaal theme's heading font "11" read like a Roman two (26.12.2026).
        self.price_big = tk.Label(line, text="…", bg=line.cget("bg"), fg=self.colors.text, bd=0,
                                  font=(self.family, self.pt(points), "bold"))
        self.price_big.pack(side="left")
        self.price_icon = tk.Label(line, bg=line.cget("bg"), bd=0)
        self.price_icon.pack(side="left", padx=(self.px(5), self.px(8)))
        # The note can name a price ("· 3 Stück je Chaos"): its currency as its picture (poe2_money).
        self.price_note = self._money_note(line, "", color=self.colors.muted, points=note)
        self.price_note.pack(side="left", fill="x", expand=True)
        if wrap:
            self._wrap(self.price_note)
        return line

    def _price_icon_px(self, icon):
        """The currency icon's size in pixels: at least `icon`, and a little more than the price's line, so the orb
        (its art leaves a margin) stands as tall as the digits whatever the screen's scale makes of the font
        (Fabi, 18.12.2026: the Regal Orb read smaller than "1–1,2")."""
        # The price's font is a description such as ("Segoe UI", 26, "bold"): measured once per view, not for
        # every price (night run 22.12.2026: a new Font and its metrics take about 1 ms under X11).
        font = str(self.price_big.cget("font"))
        lines = self.__dict__.setdefault("price_linespaces", {})
        line = lines.get(font)
        if line is None:
            try:
                line = tkfont.Font(font=font).metrics("linespace")
            except tk.TclError:
                line = 0
            lines[font] = line
        return max(self.px(icon), round(line * self.PRICE_ICON_LINE))

    def _show_price(self, summary, *, icon=22):
        if summary is None and self.market_quote is not None:
            # An item the market prices know: their price, until a search finds listings.
            quote = self.market_quote[0]
            self.price_big.configure(text=price_text(quote.value, self.language, quote.unit))
            art = build_icon(self.price_icon, market_unit_art(quote.unit), self._price_icon_px(icon))
            self.price_icon.configure(image=art or "")
            self.price_icon.image = art
            self.price_note.configure(text=self._market_note())
            return
        if summary is None:
            self.price_big.configure(text="–" if self.searched and self.request_job is None else "…")
            self.price_icon.configure(image="")
            # The reason stands in the message below; beside the price only that there is none.
            missing = self.searched and self.request_job is None
            self.price_note.configure(text=self.text("Gerade kein Kurs", "No price right now") if missing else
                                      self.message.cget("text"))
            return
        amount, unit = self._shown(summary.amount, summary.currency)
        self.price_big.configure(text=f"{self.text('ab', 'from')} {amount}")
        art = build_icon(self.price_icon, market_unit_art(unit), self._price_icon_px(icon))
        self.price_icon.configure(image=art or "")
        self.price_icon.image = art
        # The currency is the picture beside the price, not a word as well (Fabi, 20.12.2026).
        note = [self.text(f"{summary.count} ähnliche Angebote" if summary.count != 1 else "1 ähnliches Angebot",
                          f"{summary.count} similar listings" if summary.count != 1 else "1 similar listing")]
        if summary.alike > 1:
            note.append(self.text(f"{summary.alike} davon für {amount}", f"{summary.alike} of them at {amount}"))
        if scope := self._corruption_note():
            note.append(scope)
        self.price_note.configure(text=" · ".join(note))

    def _status(self, message):
        super()._status(message)
        if getattr(self, "price_note", None) is not None and self.price_note.winfo_exists() and not self.offers:
            self._show_price(None)

    # ---- searching again by itself

    def _search_offers(self, cursor=None, reason=None):
        self.searched = True
        if self.auto_job is not None:
            self.window.after_cancel(self.auto_job)
            self.auto_job = None
        self.search_starting = True
        try:
            super()._search_offers(cursor, reason)
        finally:
            self.search_starting = False
        if self.tablet_row is not None and self.request_job is None:
            # The search did not start (no league): the tablet's chips go by what stands.
            self._offers_changed()

    def _offer_error(self, code, wait=None):
        super()._offer_error(code, wait)
        if self.tablet_row is not None:
            # GGG answered with no listings (busy, limit, offline): the tablet's chips go by what stands, a full
            # Delirium tablet by its base.
            self._offers_changed()

    def _take_over(self, handover):
        taken = super()._take_over(handover)
        self.searched = self.searched or taken
        return taken

    def _query_changed(self, *_):
        if self.auto_job is not None:
            # Also when the changed search waits for the button: one planned just before would send it by itself.
            self.window.after_cancel(self.auto_job)
            self.auto_job = None
        super()._query_changed()
        if self.AUTO_SEARCH and self.searched and self.listing and not self._waits_for_button():
            self.auto_job = self.window.after(AUTO_DELAY, self._auto_search)

    def _auto_search(self):
        self.auto_job = None
        if self._waits_for_button():
            return
        if self.request_job is not None:
            self.auto_job = self.window.after(AUTO_DELAY // 2, self._auto_search)
            return
        self._search_offers(reason="Filter geändert, Ansicht sucht selbst")

    def _on_destroy(self, event):
        if event.widget is self.window and self.auto_job is not None:
            self.window.after_cancel(self.auto_job)
            self.auto_job = None
        if event.widget is self.window and self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        super()._on_destroy(event)

    # ---- a copied tablet's worth

    def _tablet_row(self, parent, place, *, small=False):
        """The row of a copied tablet's chips in `parent`, None for any other item; `place(row)` shows it there.
        Empty and unshown until the price check, or a Delirium tablet's base, has a word on it."""
        self.tablet_row = self.tablet_shown = None
        if getattr(self.listing, "category", "") != "map.tablet" or not self.raw:
            return None
        row = FlowRow(parent, bg=ground_of(parent), gap=self.px(8))
        row.place_row, row.small = place, small
        self.tablet_row, self.tablet_shown = row, None
        return row

    def _tablet_searching(self):
        """True while a search for this check runs, starts or waits to start by itself."""
        return (self.request_job is not None or self.auto_job is not None or self.open_search_waits
                or self.search_starting)

    def _draw_tablet(self, found, rates):
        """The chips of a copied tablet by what the price check found for it (`found`, its Assessment or None),
        Fabi's choice A of 20.12.2026: "Gutes Tablet" from about 10 Chaos Orbs, "Sehr gutes Tablet" from 1 Divine Orb
        with "Lieber verkaufen" and its i beside it, the reason after a dot (poe2_tablets.tablet_chip). None while a
        free affix is tried: that price is not this item's."""
        row = self.tablet_row
        if row is None or not row.winfo_exists():
            return
        tablet = parse_tablet(self.raw) if self.raw and getattr(self, "trial", None) is None else None
        price = (found.low, found.summary.currency) if found is not None else None
        chip = tablet_chip(tablet, price, rates, reliable=found is not None and found.level != "unsure",
                           searching=self._tablet_searching())
        if chip == self.tablet_shown:
            return
        self.tablet_shown = chip
        self._hide_tip()
        for child in row.winfo_children():
            child.destroy()
        if chip is None:
            if row.winfo_manager() == "grid":
                row.grid_remove()
            elif row.winfo_manager():
                row.pack_forget()
            return
        color, sizes = TABLET_COLORS[chip.tier], SMALL_TABLET_CHIP if row.small else TABLET_CHIP
        ground = row.cget("bg")
        label, reason = chip_text(chip, self.language)
        _TabletChip(row, ground=ground, px=self.px, font=self._tablet_font, **sizes).show(label, color, reason=reason)
        if chip.sell:
            title = tablet_text("chip_sell", self.language)
            tip = (title, sell_tip(chip, self.language))
            advice = _TabletChip(row, ground=ground, px=self.px, font=self._tablet_font, **sizes)
            advice.show(title, color, info=True, command=lambda: self._show_tip(advice, tip))
            advice.bind("<Enter>", lambda _event: self._tip_later(advice, tip), add="+")
            advice.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        if not row.winfo_manager():
            row.place_row(row)
        row.reflow()

    def _tablet_font(self, points, *style):
        return (self.family, self.pt(points), *style)

    def _elsewhere(self, raw, listing):
        from poe2_item_actions_ui import market_item, open_trade_dialog

        if veiled_sides(listing):
            # The detailed view, or at the Well of Souls its helper: open_trade_dialog decides.
            view = None
        elif market_item(self.app, listing, raw) != isinstance(self, MarketView):
            # Into the market view, or out of it into the view the options name; a full window stays a full one.
            view = view_key(self.app) if isinstance(self, MarketView) else None
            if view in SMALL_VIEWS:
                view = FULL_VIEW
        else:
            return False
        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        self.window.destroy()
        open_trade_dialog(parent, theme, language, px, app, item_text=raw, view=view)
        return True

    def _open_full(self, view=FULL_VIEW, *, close=True):
        """The full window with this item, the whole search as it stands here and its listings; returns it. A free
        affix being tried stays here: the item goes on as it is."""
        from poe2_item_actions_ui import open_trade_dialog

        if getattr(self, "trial", None) is not None:
            self._back_to_original()
        raw, selection, handover = self._handed_item()
        if not raw:
            return
        state = self._handed_state() if self.whatif is None else self._original_state()
        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        if close:
            self.window.destroy()
            return open_trade_dialog(parent, theme, language, px, app, item_text=raw, view=view, selection=selection,
                                     handover=handover, state=state)
        # Beside a window that stays (the sidebar): its own window, not the one the hotkey fills.
        copied = self._copied_gear(raw)
        from poe2_item_actions import trade_item
        from poe2_build_items import item_card

        listing = trade_item(copied) if copied else None
        if listing is None:
            return
        dialog = view_class(app, view, small=False)(parent, listing, theme, language, px, app,
                                                    item_card(copied, language), gear=copied, checked=True, raw=raw,
                                                    selection=selection, state=state)
        dialog.window.attributes("-topmost", True)
        dialog.take_on(state)
        return dialog.window


class ColumnsView(DetailMixin, PriceView):
    """The detailed view side by side: item, filters and modifiers on the left, the listings on the right; every change
    searches again by itself. Like the detailed view it leaves the price to the listings (Fabi, 25.12.2026)."""
    VIEW = "columns"
    WIDTH = 1000
    WIDTH_PREF = "columns_check_width"  # the width drawn for one column would leave two no room for their words
    AUTO_SEARCH = True
    OFFERS_WAIT = KEEPS_MODS = False

    def _cover_page(self, cover):
        return self._sides(cover)[0]

    def _sides(self, parent):
        px = self.px
        grid = tk.Frame(parent, bg=self.shell)
        grid.pack(fill="both", expand=True)
        left, right = (tk.Frame(grid, bg=self.shell) for _ in range(2))
        for column, side in enumerate((left, right)):
            grid.columnconfigure(column, weight=1, uniform="half")
            side.grid(row=0, column=column, sticky="nsew", padx=(px(5), 0) if column else (0, px(5)))
        return left, right

    def _compose(self):
        self.folds, self.pinned = [], False
        left, right = self._sides(self.form)
        self._item_cards(left)
        self._offers_in_card(right)
        self.again_note = self._label(self.offers_box.body, color=self.colors.muted, points=9)
        self._compact_footer()

    def _filters_refreshed(self):
        super()._filters_refreshed()
        self._name_again()

    def _offers_changed(self):
        super()._offers_changed()
        self._name_again()

    def _take_over(self, handover):
        taken = super()._take_over(handover)
        self._name_again()
        return taken

    def _usual_price(self):
        """poe.ninja's price of a unique as in the detailed view: small above the listings, its rolls stay in view."""
        return self.listing is not None and bool(self.listing.unique)

    def _name_again(self):
        note = getattr(self, "again_note", None)
        if note is not None and note.winfo_exists():
            note.configure(text=self.text("Sucht nach jeder Änderung neu", "Searches again after every change")
                           if self.searched else "")
            if self.searched and not note.winfo_manager():
                note.pack(anchor="w", pady=(self.px(6), 0))


def pill_height(canvas, tall, points):
    """`tall` logical pixels, or as much as a larger writing (the options' text size) needs inside a pill."""
    return max(canvas.px(tall), linespace(canvas, canvas.font(points, "bold")) + canvas.px(3))


class _QuietChip(LookCanvas):
    """A calm chip of numbers and currency pictures side by side in the field's colour (Fabi, 20.12.2026: no colour, it
    only sums up). parts: ("t", text, colour, points, bold) | ("i", picture) | ("g", gap in px)."""

    def __init__(self, parent, *, ground, px, font, tall, fill, pad=11):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.tall, self.fill, self.pad = tall, fill, pad
        self.parts = ()
        self.inline_links = False

    def _width(self, part):
        if part[0] == "t":
            return measure(self, self.font(part[3], *(("bold",) if part[4] else ())), part[1])
        if part[0] == "i":
            return part[1].width() if part[1] else 0
        return self.px(part[1])

    def show(self, parts):
        self.parts = tuple(parts)
        self.configure(width=self.px(self.pad) * 2 + sum(self._width(part) for part in self.parts))
        self.draw()
        return self

    def render(self, width):
        height = pill_height(self, self.tall, max((part[3] for part in self.parts if part[0] == "t"), default=1))
        self.paint.box(0, 0, width, height, height // 2, self.fill)
        x = self.px(self.pad)
        for part in self.parts:
            if part[0] == "t":
                self.create_text(x, height / 2, text=part[1], anchor="w", fill=part[2], tags=("chip_text",),
                                 font=self.font(part[3], *(("bold",) if part[4] else ())))
            elif part[0] == "i" and part[1]:
                self.paint.image(part[1], x, height / 2, anchor="w", tags=("chip_image",))
            x += self._width(part)
        return height


class _AmountSwitch(LookCanvas):
    """×1 · ×10 beside the market price (Fabi's choice C, 20.12.2026): a calm pill, the chosen amount blue in bold
    white, the others in a softer tone. on_pick(count) chooses."""

    def __init__(self, parent, *, ground, px, font, tall, fill, chosen_fill, text, muted, points, on_pick):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.tall, self.fill, self.chosen_fill = tall, fill, chosen_fill
        self.text_color, self.muted, self.points, self.on_pick = text, muted, points, on_pick
        self.amounts, self.chosen, self.cells = (), 1, ()

    def show(self, amounts, chosen):
        self.amounts, self.chosen = tuple(amounts), chosen
        self.cells = tuple(measure(self, self.font(self.points, "bold"), self.label(count)) + self.px(24)
                           for count in self.amounts)
        self.configure(width=sum(self.cells) + self.px(4))
        self.draw()
        return self

    @staticmethod
    def label(count):
        return f"×{count:,}".replace(",", ".")

    def render(self, width):
        height = pill_height(self, self.tall, self.points)
        self.paint.box(0, 0, width, height, height // 2, self.fill)
        x = self.px(2)
        for count, cell in zip(self.amounts, self.cells):
            tag, chosen = f"amount_{count}", count == self.chosen
            if chosen:
                self.paint.box(x, self.px(2), x + cell, height - self.px(2), (height - self.px(4)) // 2,
                               self.chosen_fill, over=self.fill, tags=(tag,))
            else:
                self.create_rectangle(x, 0, x + cell, height, outline="", fill="", tags=(tag,))
            self.create_text(x + cell / 2, height / 2, text=self.label(count), tags=(tag, "amount_label"),
                             fill=self.text_color if chosen else self.muted,
                             font=self.font(self.points, "bold" if chosen else "normal"))
            self.click(tag, lambda count=count: self.on_pick(count))
            x += cell
        return height


class MarketView(PriceView):
    """An item the market prices know (currency, runes, essences, omens …), whatever view the options name: its price
    large at the top in a currency of choice, "Auto" picking the one it reads best in (Fabi, 17.12.2026). The other
    views' modifiers and filters have nothing to do for such an item. Once its market price is there, the window shows
    only that, the currency choice and the price history (Fabi, 18.12.2026): no listings, no search, no other item. An
    item the market has no price for searches the Trade: the cheapest price large at the top, a bar per listing below it,
    then the listings and the search folded at the bottom.

    The price line (Fabi's choice C, 20.12.2026): the price of the amount chosen in the switch beside it, ×1 and the
    stacks that make sense for the item (poe2_stack_amounts); the currency only as its picture, and for an item worth
    less than one orb a chip "310 [Exalted] = 1 [Divine]" below."""
    VIEW = "market"
    LEADS = False
    # Currency, runes, essences, omens: what the market prices know (Fabi, 20.12.2026: "Currency Price Check").
    FUNCTION = ("Währungs-Check", "Currency-Check", "Currency Check")
    MARKET_SOURCE = False
    # As small as price and history are (Fabi, 26.12.2026: "vorher eigentlich perfekt"). The base size is for a search
    # on the Trade alone: _take_size gives it to an item the market has no price for.
    WIDTH, BASE_HEIGHT = 560, 0
    # A place of its own, once the player moved this smaller window; until then it opens where the item check stands.
    PLACE_PREF = "currency_check_place"
    WIDTH_PREF = "currency_check_width"
    # The currency chosen by hand, for the rest of the session or until "Auto" again; None: Auto.
    unit = None
    # The amount chosen, for the rest of the session; an item without it shows ×1.
    amount = 1
    UNIT_NAMES = {"": ("Auto", "Auto"), "Divine Orb": ("Göttlich", "Divine"), "Exalted Orb": ("Erhaben", "Exalted"),
                  "Chaos Orb": ("Chaos", "Chaos"), "Orb of Annulment": ("Annullierung", "Annulment")}
    # The calm chips: numbers a little larger than the words beside them, pictures as large as the digits.
    CHIP_NUMBER, CHIP_WORD, CHIP_TALL, CHIP_ICON, UNIT_ICON = 14, 13, 36, 24, 24
    # The price history in a card of its own below the price (Fabi, 18.12.2026, draft 1): its change as a chip,
    # 48 hours or the two weeks the website keeps, low and high at the axis, each price under the pointer; a click
    # opens the HUD's history window. While the website's history loads it is asked again.
    HISTORY_HEIGHT = 150
    HISTORY_SPANS = ((ROW_HOURS, "48 h", "48 h"), (DETAIL_HOURS, "2 Wochen", "2 weeks"))
    # The span chosen, for the rest of the session.
    span = ROW_HOURS
    HISTORY_POLL, HISTORY_TRIES = 150, 40
    history_job = None
    history_tries = 0
    history_series = ()
    history_points = ()
    history_shown = None
    # The window shows once price and history stand (TradeDialog.SHOW_WHEN_READY).
    SHOW_WHEN_READY = True

    def search_on_open(self, handover=None):
        super().search_on_open(handover)
        if self.market_quote is None and self.market_job is None:
            # No market price on its way: the window shows what it has.
            self._take_size(trade=not self._exchange_item())
            self._reveal()

    def _search_on_open(self):
        self._take_size(trade=True)
        self._reveal()
        super()._search_on_open()

    def window_px(self, length):
        """Without a base size the window follows the zoom below 100 % as well, as its content does."""
        return super().window_px(length) if self.BASE_HEIGHT else self.px(length)

    def _take_size(self, trade):
        """The base size of the price checks for a search on the Trade, else the small window of a market price. One
        window can show both in turn: each brings its own width, also after the player resized it for the other."""
        width, height = (self.BASE_WIDTH, TradeDialog.BASE_HEIGHT) if trade else (MarketView.WIDTH, 0)
        if (width, height) == (self.WIDTH, self.BASE_HEIGHT):
            return
        self.WIDTH, self.BASE_HEIGHT = width, height
        self.WIDTH_PREF = (TradeDialog if trade else MarketView).WIDTH_PREF
        left, _, right, _ = self._work_area(self.window)
        old = self.window.winfo_width() if self.window.winfo_ismapped() else self.open_width
        new = self.open_width = min(self._usual_width(), max(1, right - left - self.px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, new - 2))
        if self.centered_at is not None:
            x, y = self.centered_at
            # The wider window stays on the screen; the small one after it is back where the player put it.
            spot = self.kept_top is not None and (self.known_spot or self._kept_place())
            x = max(left, min(spot[0], right - new)) if spot else x + (old - new) // 2
            self.centered_at = (x, y)
        if self.window.winfo_ismapped():
            x, y = window_origin(self.window)
            over = max(0, self.window.winfo_rootx() + new - right)
            place_window(self.window, x - over, y, new, self.window.winfo_height())
        self._fit_to_content()

    def _compose(self):
        self.folds = []
        px = self.px
        item = self.item_card = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=40, points=15)
        self._price_line(item.body).pack(fill="x", pady=(px(10), 0))
        self.strip = tk.Canvas(item.body, bg=self.panel, height=px(30), bd=0, highlightthickness=0)
        self.strip.pack(fill="x", pady=(px(6), 0))
        self.strip.bind("<Configure>", lambda _: self._draw_strip())
        self.strip_hint = self._label(item.body, "", color=self.colors.muted, points=9)
        self.strip_hint.pack(fill="x", pady=(px(2), 0))
        offers = self.offer_card = self._card(self.form)
        self._offer_panel(offers.body, title="", prices=False)
        refine = self._card(self.form, pady=(0, 0))
        self.refine = _Fold(self, refine.body, ("Suche verfeinern", "Refine search"), self._refine_summary,
                            self._build_refine, pady=(0, 0))
        # The listings' price strip has nothing to show beside a market price.
        self.filter_parts.extend((self.strip, self.strip_hint, refine))
        self._compact_footer()
        self._show_price(None)
        line = self.price_big.master
        theme = self.theme
        self.chip_colors = SimpleNamespace(
            field=getattr(theme, "field_color", None) or mix_color(self.panel, self.colors.text, .06),
            soft=mix_color(self.colors.text, self.colors.muted, .45))
        chips = self.chip_colors
        self.amount_switch = _AmountSwitch(
            line, ground=line.cget("bg"), px=px, font=self._chip_font, tall=self.CHIP_TALL - 2, fill=chips.field,
            chosen_fill=self.active, text=self.colors.text, muted=chips.soft, points=self.CHIP_WORD,
            on_pick=self._pick_amount)
        self.rate_row = tk.Frame(line.master, bg=line.cget("bg"))
        self.rate_chip = None
        row = self.unit_row = tk.Frame(line.nametowidget(line.winfo_parent()), bg=self.panel)
        self._label(row, self.text("Preis in", "Price in"), color=self.colors.muted, points=9).pack(
            side="left", padx=(0, px(8)))
        self.unit_choices = {}
        units = ("", *MARKET_UNITS)
        for unit in units:
            # Currency names are game terms: English in Hybrid, as the HUD's market prices name them. A currency shows
            # only its picture, a little larger, and names itself as a tooltip (Fabi, 20.12.2026); "Auto" stays a word.
            german, english = self.UNIT_NAMES[unit]
            name = german if self.language == "de" else english
            art = build_icon(row, market_unit_art(unit), px(self.UNIT_ICON)) if unit else None
            button = ttk.Button(row, text="" if art else name, image=art or "",
                                compound="image" if art else "text", command=lambda unit=unit: self._pick_unit(unit),
                                cursor="hand2", takefocus=False, style=self._unit_style(False),
                                padding=(px(7), px(1)) if art else (px(8), px(3)))
            button.image, button.name = art, name
            button.pack(side="left", fill="y", padx=(px(4) if unit else 0, 0))
            if art:
                button.tip = (name, "")
                button.bind("<Enter>", lambda _event, button=button: self._tip_later(button, button.tip), add="+")
                button.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
            self.unit_choices[unit] = button
        self._history_card()

    def _build_refine(self, body):
        self._compact_mods(body)
        self._more_filters(body, prices=True, tolerance=True)
        self._refresh_filters()

    def _reveal_filters(self):
        if not self.refine.shown:
            self.refine.show(True)
        if self.more_summary is not None and not self.more_shown:
            self._toggle_more_filters()

    def _offers_changed(self):
        summary = self._summary()
        self._show_price(summary)
        self._draw_strip(summary)

    def _draw_strip(self, summary=None):
        """One bar per listing, its height the price; white where it matches the cheapest."""
        canvas = getattr(self, "strip", None)
        if canvas is None or not canvas.winfo_exists():
            return
        summary = summary if summary is not None else self._summary()
        canvas.delete("all")
        known = [value for value in summary.values] if summary else []
        if not known or not any(value is not None for value in known):
            self.strip_hint.configure(text="")
            return
        width, height, px = max(1, canvas.winfo_width()), int(canvas.cget("height")), self.px
        top = max(value for value in known if value is not None)
        low = min(value for value in known if value is not None)
        # On a log scale one Divine among Exalted listings leaves the others readable.
        spread = math.log(top / low) if top > low * 1.01 else 0
        gap = px(3)
        bar = max(px(4), (width - gap * (len(known) - 1)) // max(1, len(known)))
        for index, value in enumerate(known):
            x = index * (bar + gap)
            if value is None:
                canvas.create_rectangle(x, height - px(3), x + bar, height, fill=self.field, width=0)
                continue
            share = math.log(value / low) / spread if spread else 1
            tall = px(5) + round((height - px(5)) * share)
            cheap = value <= summary.amount * 1.01
            canvas.create_rectangle(x, height - tall, x + bar, height, width=0,
                                    fill=self.colors.text if cheap else mix_color(self.colors.muted, self.panel, .35))
        self.strip_hint.configure(text=self.text("Jeder Balken ist ein Angebot, höher heißt teurer.",
                                                 "Each bar is a listing; taller means more expensive."))

    def _chip_font(self, points, *style):
        return (self.family, self.pt(points), *style)

    def _amounts(self):
        """The amounts the switch offers for the item of the market price: (1,) offers none."""
        if self.market_quote is None:
            return (1,)
        quote = self.market_quote[0]
        return stack_amounts(quote.row.name, quote.category)

    def _show_amount(self, shown):
        """The switch beside the price and the rate's chip below it, or neither."""
        switch, rate = getattr(self, "amount_switch", None), getattr(self, "rate_row", None)
        if switch is None or not switch.winfo_exists():
            return
        quote = self.market_quote[0] if shown and self.market_quote is not None else None
        amounts = self._amounts() if quote is not None else (1,)
        count = MarketView.amount if MarketView.amount in amounts else 1
        if quote is not None:
            self.price_big.configure(text=price_text(quote.value * count, self.language, quote.unit))
        if len(amounts) > 1:
            switch.show(amounts, count)
            if not switch.winfo_manager():
                switch.pack(side="left", before=self.price_note, padx=(0, self.px(8)))
        elif switch.winfo_manager():
            switch.pack_forget()
        for child in rate.winfo_children():
            child.destroy()
        self.rate_chip = None
        if quote is not None and 0 < quote.value < 1 and stacks(quote.row.name, quote.category):
            # Worth less than one orb: how many of it one orb buys, "310 [Exalted] = 1 [Divine]", reads better than
            # 0,003 (it stood as "310 Stück je Göttliche" in the note before); "2,5" rather than a rounded 2. Only
            # for an item that stacks: "300 Gems für eine Divine ist halt absurd" (Fabi, 20.12.2026).
            px, chips = self.px, self.chip_colors
            icon = px(self.CHIP_ICON)
            parts = (("t", count_text(1 / quote.value, self.language), self.colors.text, self.CHIP_NUMBER, True),
                     ("g", 6), ("i", build_icon(rate, market_art(quote.row), icon)), ("g", 8),
                     ("t", "=", chips.soft, self.CHIP_WORD, False), ("g", 8),
                     ("t", "1", self.colors.text, self.CHIP_NUMBER, True), ("g", 6),
                     ("i", build_icon(rate, market_unit_art(quote.unit), icon)))
            self.rate_chip = _QuietChip(rate, ground=rate.cget("bg"), px=px, font=self._chip_font,
                                        tall=self.CHIP_TALL, fill=chips.field).show(parts)
            self.rate_chip.pack(side="left")
            if not rate.winfo_manager():
                rate.pack(fill="x", pady=(px(8), 0), after=self.price_big.master)
        elif rate.winfo_manager():
            rate.pack_forget()

    def _pick_amount(self, count):
        MarketView.amount = count
        self._show_amount(True)
        self._fit_to_content()

    def _market_note(self, *, short=False):
        """Only an old price's age and "zuletzt gehandelt": the amount stands in the switch, the rate in its chip."""
        return " · ".join(self._market_parts())

    def _compact_footer(self):
        """Without the number of chosen modifiers and the crafter: a currency item has neither."""
        footer = self._footer(search=self.text("Neu suchen", "Search again"), trade=self.text("Trade ↗", "Trade ↗"),
                              crafter=False, count=False)
        self._detailed_button(footer).pack(side="right", padx=(0, self.px(8)))
        return footer

    def _history_card(self):
        """The card of the price history, below the item's card once a history is there."""
        px = self.px
        card = self.history_card = self._card(self.form)
        card.pack_forget()
        head = tk.Frame(card.body, bg=self.panel)
        head.pack(fill="x")
        self._label(head, self.text("Preisverlauf", "Price history"), bold=True, points=11).pack(side="left")
        spans = tk.Frame(head, bg=self.panel)
        spans.pack(side="right")
        self.span_choices = {}
        for hours, german, english in self.HISTORY_SPANS:
            button = ttk.Button(spans, text=self.text(german, english), command=lambda hours=hours: self._pick_span(hours),
                                cursor="hand2", takefocus=False, style=self._unit_style(hours == MarketView.span),
                                padding=(px(9), px(2)))
            button.pack(side="left", fill="y", padx=(px(4) if self.span_choices else 0, 0))
            self.span_choices[hours] = button
        self.history_trend = tk.Label(head, text="", compound="center", bd=0, padx=0, pady=0, bg=self.panel,
                                      font=(self.family, self.pt(10), "bold"))
        self.history_trend.pack(side="right", padx=(0, px(10)))
        chart = self.history_chart = tk.Canvas(card.body, height=px(self.HISTORY_HEIGHT), bg=self.panel, bd=0,
                                               highlightthickness=0, cursor="hand2")
        chart.pack(fill="x", pady=(px(8), 0))
        chart.bind("<Configure>", lambda _event: self._paint_history())
        chart.bind("<Motion>", self._hover_history)
        chart.bind("<Leave>", lambda _event: chart.delete("hover"))
        chart.bind("<ButtonRelease-1>", lambda _event: self._open_history(self.history_shown))
        # The HUD's click layer calls invoke() when the HUD lets clicks through to the game.
        chart.invoke = lambda: self._open_history(self.history_shown)
        self.history_text = self._label(card.body, self.text("Klicken öffnet den großen Verlauf",
                                                             "Click for the large history"),
                                        color=self.colors.muted, points=9)
        self.history_text.configure(cursor="hand2")
        self.history_text.bind("<ButtonRelease-1>", lambda _event: self._open_history(self.history_shown))
        self.history_text.pack(fill="x", pady=(px(4), 0))

    @staticmethod
    def _priced(quote):
        """The quote in the currency chosen by hand; in "Auto" in the one it reads in as the HUD writes prices
        (shown_price, Fabi 20.12.2026): 1,43 Chaos Orbs as "10 [Exalted]", not "1 [Chaos]"."""
        return quote.priced_in(MarketView.unit) if MarketView.unit is not None else shown_quote(quote)

    def _show_market_quote(self, quote, stack):
        quote = self._priced(quote)
        # A price the market knows needs neither a search nor another item (Fabi, 18.12.2026): the listings' card,
        # the footer with Search, Trade and Detailed and "Change item" step aside before the window fits itself,
        # once for all of it, and only then the window shows.
        with self._one_fit():
            if self.offer_card not in self.filter_parts:
                self.filter_parts.append(self.offer_card)
            self.actions.pack_forget()
            self.change_item.pack_forget()
            self._fit_brand()
            self.market_quote = (quote, stack)
            self.history_tries = 0
            self._take_size(trade=False)
            # The currency choice takes its room before the window fits itself to the market price.
            self._show_price(self._summary())
            super()._show_market_quote(quote, stack)
        self._reveal()

    def _show_price(self, summary, *, icon=22):
        super()._show_price(summary, icon=icon)
        self._show_amount(summary is None and self.market_quote is not None)
        row = getattr(self, "unit_row", None)
        if row is None or not row.winfo_exists():
            return
        if summary is None and self.market_quote is not None:
            if not row.winfo_manager():
                # Below the price and the rate's chip.
                rate = self.rate_row
                row.pack(fill="x", pady=(self.px(10), 0), after=rate if rate.winfo_manager() else self.price_big.master)
            self._mark_units()
        elif row.winfo_manager():
            row.pack_forget()
        self._draw_history(summary is None and self.market_quote is not None)

    def _market_history(self):
        """(history, loading) of the quote's category: the website's last 48 hours, as the HUD's price list asks."""
        snapshot, market = getattr(self, "market_snapshot", None), getattr(self.app, "market", None)
        if snapshot is None or market is None or not hasattr(market, "get_history"):
            return None, False
        try:
            history, loading = market.get_history(self.market_quote[0].category, snapshot,
                                                  online=True)
        except (TypeError, ValueError):
            # A market without a history (a test's or a preview's) shows none.
            return None, False
        return history, bool(loading)

    def _draw_history(self, shown=True):
        """The history card: shown while the market price is, once its history has two prices or more."""
        card = getattr(self, "history_card", None)
        if card is None or not card.winfo_exists():
            return
        if self.history_job is not None:
            self.window.after_cancel(self.history_job)
            self.history_job = None
        quote = self.market_quote[0] if shown and self.market_quote is not None else None
        history, loading = self._market_history() if quote is not None else (None, False)
        series = row_series(history, quote.row.id, quote.unit) if quote is not None else ()
        if quote is not None and history is not None and MarketView.span > ROW_HOURS:
            longer, more = self._long_history(history, quote)
            series, loading = longer or series, loading or more
        if loading and self.history_tries < self.HISTORY_TRIES:
            self.history_tries += 1
            self.history_job = self.window.after(self.HISTORY_POLL, self._draw_history)
        if len(series) < 2 and self.history_job is not None:
            # The website's history is on its way: its card holds the room it needs, so the window does not grow
            # when the history comes.
            self.history_series, self.history_shown = (), None
            self._show_trend(None)
            if not card.winfo_manager():
                card.pack(fill="x", pady=(0, self.px(10)), after=self.item_card)
                self._fit_to_content()
            self._paint_history()
            return
        if len(series) < 2:
            self.history_series, self.history_shown = (), None
            if card.winfo_manager():
                card.pack_forget()
                self._fit_to_content()
            return
        self.history_series, self.history_shown = series, history
        self._show_trend(series_stats(series))
        if not card.winfo_manager():
            card.pack(fill="x", pady=(0, self.px(10)), after=self.item_card)
            self._fit_to_content()
        self._paint_history()

    def _long_history(self, history, quote):
        """(series, loading) of the two weeks the HUD's history window asks for."""
        market = getattr(self.app, "market", None)
        if market is None or not hasattr(market, "get_history_detail"):
            return (), False
        ident = quote.row.id
        try:
            detail, loading = market.get_history_detail(history.source(ident), history.league_id, ident,
                                                        online=True)
        except (TypeError, ValueError):
            return (), False
        if detail is None or not detail.newest:
            return (), bool(loading)
        end = detail.newest
        return history_series(detail.points(ident), quote.unit, end - MarketView.span * HOUR, end), bool(loading)

    def _pick_span(self, hours):
        MarketView.span = hours
        for key, button in self.span_choices.items():
            button.configure(style=self._unit_style(key == hours))
        self.history_tries = 0
        self._draw_history()

    def _show_trend(self, stats):
        """The change over the span as a chip: green rising, red falling, grey within half a percent."""
        label, px = self.history_trend, self.px
        percent = stats.percent if stats is not None else None
        if percent is None:
            label.configure(text="", image="")
            return
        direction = 0 if abs(percent) < .5 else 1 if percent > 0 else -1
        amount = f"{abs(percent):.0f}" if abs(percent) >= 10 else f"{abs(percent):.1f}".replace(".", self.text(",", "."))
        text = {1: f"▲ +{amount} %", -1: f"▼ −{amount} %", 0: f"≈ {amount} %"}[direction]
        tone = {1: SUCCESS, -1: DANGER, 0: MUTED}[direction]
        font = tkfont.Font(font=label.cget("font"))
        width, height = font.measure(text) + 2 * px(9), font.metrics("linespace") + 2 * px(2)
        picture = pill_image(label, width, height, mix_color(tone, self.panel, .8))
        label.configure(text=text, image=picture, fg=tone if direction else self.colors.text)
        label.picture = picture

    def _ago(self, moment, end):
        hours = round((end - moment) / HOUR)
        if hours < 1:
            return self.text("jetzt", "now")
        if hours < 72:
            return self.text(f"vor {hours} Std.", f"{hours} h ago")
        days = round(hours / 24)
        return self.text(f"vor {days} Tagen", f"{days} days ago")

    def _paint_history(self):
        """Line and area of the span, low and high at the axis, the time below: draft 1 of 18.12.2026."""
        chart = getattr(self, "history_chart", None)
        if chart is None or not chart.winfo_exists():
            return
        chart.delete("all")
        series = self.history_series
        if len(series) < 2:
            self.history_points = ()
            if self.history_job is not None:
                chart.create_text(max(1, chart.winfo_width()) // 2, int(chart.cget("height")) // 2,
                                  text=self.text("Preisverlauf wird geladen …", "Loading the price history …"),
                                  fill=self.colors.muted, font=(self.family, self.pt(9)), tags="loading")
            return
        px = self.px
        width, height = max(1, chart.winfo_width()), int(chart.cget("height"))
        font = (self.family, self.pt(9))
        measure = tkfont.Font(font=font)
        low, high = min(value for _, value in series), max(value for _, value in series)
        # The prices as the window writes them (Fabi, 20.12.2026: "0,569" had too many decimals); where low and high
        # read alike, the top line alone carries its number.
        labels = self._history_price(low), self._history_price(high)
        left = max(measure.measure(text) for text in labels) + px(10)
        right, top, bottom = width - px(6), px(8), height - measure.metrics("linespace") - px(6)
        pad = (high - low) * .12 or abs(high) * .05 or 1
        floor, ceiling = low - pad, high + pad
        self.history_box = (left, top, right, bottom)
        grid = mix_color(self.panel, self.colors.text, .1)
        for value, text in zip((low, high), labels):
            y = top + (ceiling - value) / (ceiling - floor) * (bottom - top)
            chart.create_line(left, y, right, y, fill=grid, tags="grid")
            if value == low and labels[0] == labels[1] and high > low:
                continue
            chart.create_text(left - px(6), y, text=text, anchor="e", fill=self.colors.muted, font=font, tags="axis")
        start, end = series[0][0], series[-1][0]
        for moment, anchor in ((start, "sw"), ((start + end) / 2, "s"), (end, "se")):
            x = left + (moment - start) / max(1, end - start) * (right - left)
            chart.create_text(x, height - px(1), text=self._ago(moment, end), anchor=anchor, fill=self.colors.muted,
                              font=font, tags="axis")
        stats = series_stats(series)
        tone = SUCCESS if stats.percent and stats.percent >= .5 else DANGER if stats.percent and stats.percent <= -.5 \
            else MUTED
        self.history_color = tone
        self.history_points = draw_line(chart, series, start, end, (left, top, right, bottom), tone, self.panel,
                                        width=max(1.0, px(20) / 10), dot=max(2, px(4)), low=floor, high=ceiling)

    def _hover_history(self, event):
        """Line, dot and price of the stand under the pointer, with its age."""
        chart, points = self.history_chart, self.history_points
        chart.delete("hover")
        if len(points) < 2:
            return
        px = self.px
        index = min(range(len(points)), key=lambda position: abs(points[position][0] - event.x))
        x, y = points[index]
        moment, value = self.history_series[index]
        left, top, right, bottom = self.history_box
        chart.create_line(x, top, x, bottom, fill=mix_color(self.colors.text, self.panel, .55), dash=(3, 3),
                          tags="hover")
        radius = max(3, px(5))
        chart.create_oval(x - radius, y - radius, x + radius, y + radius, fill=self.history_color, outline=self.panel,
                          width=max(1, px(2)), tags="hover")
        # "2,53 [Chaos] · jetzt": the currency as its picture, not its name (Fabi, 20.12.2026).
        font = tkfont.Font(font=(self.family, self.pt(9), "bold"))
        price, ago = self._history_price(value), f"· {self._ago(moment, self.history_series[-1][0])}"
        unit = self.market_quote[0].unit if self.market_quote is not None else ""
        art = self.history_unit_art = build_icon(chart, market_unit_art(unit), px(15)) if unit else None
        gap = px(4)
        wide = font.measure(price) + gap + (art.width() + gap if art else 0) + font.measure(ago)
        tall = max(font.metrics("linespace"), art.height() if art else 0)
        place_x = min(max(left, x - wide / 2), right - wide)
        place_y = y - tall - px(12) if y - tall - px(12) >= 0 else y + px(12)
        pad = px(5)
        chart.create_rectangle(place_x - pad, place_y - pad // 2, place_x + wide + pad, place_y + tall + pad // 2,
                               fill=mix_color(self.panel, "#000000", .35), outline="", tags="hover")
        middle = place_y + tall / 2
        chart.create_text(place_x, middle, text=price, fill=self.colors.text, anchor="w", font=font,
                          tags=("hover", "hover_value"))
        cursor = place_x + font.measure(price) + gap
        if art:
            chart.create_image(cursor, middle, image=art, anchor="w", tags=("hover", "hover_unit"))
            cursor += art.width() + gap
        chart.create_text(cursor, middle, text=ago, fill=self.colors.text, anchor="w", font=font,
                          tags=("hover", "hover_age"))

    def _history_price(self, value):
        """A price of the history in the quote's currency, as the price above it reads."""
        unit = self.market_quote[0].unit if self.market_quote is not None else "Divine Orb"
        return price_text(value, self.language, unit)

    def _open_history(self, history):
        """The HUD's detail window of the price history, as a click on the graph in its price list opens it."""
        guide = self.guide or getattr(self.app, "current", None)
        if self.market_quote is None or getattr(guide, "window", None) is None:
            return None
        quote = self.market_quote[0]
        return open_market_history(guide, quote.row, quote.category, history.league_id, quote.unit, history,
                                   quote.value, anchor=self.window.winfo_pointerxy())

    def _mark_units(self):
        """"Auto" or the currency chosen by hand; a currency without a rate, or the item itself, cannot be chosen."""
        values = dict(self.market_quote[0].values)
        chosen = MarketView.unit if MarketView.unit in values else ""
        for unit, button in self.unit_choices.items():
            button.configure(style=self._unit_style(unit == chosen))
            button.state(["!disabled"] if not unit or unit in values else ["disabled"])

    def _pick_unit(self, unit):
        MarketView.unit = unit or None
        if self.market_quote is not None:
            quote, stack = self.market_quote
            self.market_quote = (self._priced(quote), stack)
        self._offers_changed()


class FilterChips(LookCanvas):
    """The search as round chips, coloured by the kind of value: a click takes a value in or out of the search, the
    padlock at its end searches the item's own value without tolerance. A name too long for the line goes on in the
    next one inside its chip, never cut (26.12.2026)."""

    def __init__(self, parent, *, ground, colors, px, font, chosen, points=9):
        self.points = points
        # A value out of the search: a shade above the card or tile it lies on.
        self.rest = mix_color(ground, colors.text, .07)
        super().__init__(parent, ground=ground, px=px, font=font, height=px(points * 3 + 1))
        self.colors = colors
        # The fill of a chosen chip: the theme's blue.
        self.chosen = chosen
        self.chips = ()

    def show(self, chips):
        """chips: (label, bounds, colour, checked, locked, flip, lock); locked is None for a value without a fixed
        roll, colour None for the "+ Mod" chip at the end."""
        self.chips = tuple(chips)
        self.draw()

    def _lines(self, font, label, room):
        """The label in lines of at most `room` pixels; a single word wider than that parts where the line ends."""
        lines = []
        for line in wrap_lines(self, font, label, room) or [label]:
            while len(line) > 1 and measure(self, font, line) > room:
                end = len(line) - 1
                while end > 1 and measure(self, font, line[:end]) > room:
                    end -= 1
                lines.append(line[:end])
                line = line[end:]
            lines.append(line)
        return lines

    def render(self, width):
        px, paint, colors = self.px, self.paint, self.colors
        points = self.points
        height, gap, dot, lock_size = pill_height(self, points * 3 - 1, points), px(6), px(7), px(points * 2)
        font, bold = self.font(points), self.font(points, "bold")
        x = y = 0
        tall = height  # of the row
        for index, (label, bounds, color, checked, locked, flip, lock) in enumerate(self.chips):
            if color is None:
                # "+ Mod": opens the folded search, where every modifier and free affix waits.
                lines = self._lines(font, label, max(px(40), width - px(20)))
                named = max(measure(self, font, line) for line in lines)
                chip = named + px(20)
                fill, ink = self.rest, colors.text
            else:
                padlock = locked is not None and checked
                bounds = bounds if checked else ""
                extra = (measure(self, bold, bounds) + px(6) if bounds else 0) + (lock_size + px(6) if padlock else 0)
                lines = self._lines(font, label, max(px(40), width - px(24) - dot - px(6) - extra))
                named = max(measure(self, font, line) for line in lines)
                chip = px(10) + dot + px(6) + named + extra + (px(5) if padlock else px(10))
                if checked:
                    fill, ink = self.chosen, colors.text
                else:
                    fill, ink = self.rest, colors.muted
            if x and x + chip > width:
                x, y, tall = 0, y + tall + gap, height
            high = height + (len(lines) - 1) * linespace(self, font)
            tall = max(tall, high)
            shown = "\n".join(lines)
            tag, middle = f"chip:{index}", y + high / 2
            paint.box(x, y, x + chip, y + high, height // 2, fill, tags=(tag,))
            if color is None:
                self.create_text(x + px(10), middle, text=shown, anchor="w", fill=ink, font=font, tags=(tag,))
            else:
                paint.image(disc(self, dot, color if checked else mix_color(self.rest, color, .45)),
                            x + px(10) + dot / 2, middle, tags=(tag,))
                text_x = x + px(10) + dot + px(6)
                self.create_text(text_x, middle, text=shown, anchor="w", fill=ink, font=font, tags=(tag,))
                text_x += named
                if bounds:
                    self.create_text(text_x + px(6), middle, text=bounds, anchor="w", fill=color, font=bold,
                                     tags=(tag,))
                if padlock:
                    centre = x + chip - px(5) - lock_size / 2
                    lock_tag = f"lock:{index}"
                    paint.image(disc(self, lock_size, color if locked else mix_color(self.ground, color, .28)),
                                centre, middle, tags=(lock_tag,))
                    paint.image(hud_icon(self, "locked" if locked else "unlocked", px(11),
                                         mix_color(color, "#000000", .7) if locked else colors.text),
                                centre, middle, tags=(lock_tag,))
                    self.click(lock_tag, lock)
            self.click(tag, flip)
            # A chip of several lines stands alone in its row.
            x = x + chip + gap if len(lines) == 1 else width
        return y + tall if self.chips else 1


class _Badge(LookCanvas):
    """A round label, such as how sure the verdict is; everything in it grows with its writing."""

    def __init__(self, parent, *, ground, px, font, points=8):
        self.points, self.tall = points, round(points * 2.5)
        super().__init__(parent, ground=ground, px=px, font=font, height=px(self.tall))
        self.value = None
        self.inline_links = False

    def show(self, text, color):
        self.value = (text, color) if text else None
        # Drawn anew once it has its width: hidden for a search, the same word came back at the width drawn before and
        # stayed empty.
        self.drawn_width = None
        self.configure(width=self.room(self.points))
        self.draw()

    def room(self, points):
        """The width it needs with its writing in `points`."""
        return measure(self, self.font(points, "bold"), self.value[0]) + self.px(points * 2.7) if self.value else 1

    def resize(self, points):
        if points != self.points:
            self.points, self.tall = points, round(points * 2.5)
            # Its height at once: one that is not drawn yet keeps the place it will need.
            self.configure(height=pill_height(self, self.tall, points))
            self.show(*(self.value or ("", "")))

    def render(self, width):
        if not self.value:
            return 1
        text, color = self.value
        px, height = self.px, pill_height(self, self.tall, self.points)
        self.paint.box(0, 0, width, height, height // 2, mix_color(self.ground, color, .15))
        self.paint.image(disc(self, px(self.points * .6), color), px(self.points * 1.1), height / 2)
        self.create_text(px(self.points * 1.8), height / 2, text=text, anchor="w", fill=color,
                         font=self.font(self.points, "bold"))
        return height


class _TabletChip(LookCanvas):
    """A copied tablet's worth as a chip (Fabi's choice A, 20.12.2026): a tinted pill like the badge "Mittel", only
    larger, the diamond that marks sought-after modifiers in the Map Device, the tier bold in its colour and the reason
    after a dot in a lighter tint. With `info` it is the second chip: "Lieber verkaufen" with a small i, its tooltip
    names what to do instead."""

    def __init__(self, parent, *, ground, px, font, points=13, tall=34, icon=18):
        self.points, self.tall, self.icon = points, tall, icon
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.value = None
        self.command = None
        self.inline_links = False

    def show(self, text, color, *, reason="", info=False, command=None):
        self.value = (text, color, reason, info) if text else None
        self.command = command
        width = 1
        if text:
            px = self.px
            width = measure(self, self.font(self.points, "bold"), text)
            if reason:
                width += measure(self, self.font(self.points), f" · {reason}")
            # Before the text the diamond, or room; after it the i with its room, or room.
            width += px(13) if info else px(self.icon + 15)
            width += px(self.points + 22) if info else px(15)
        self.configure(width=width)
        self.draw()

    def render(self, width):
        if not self.value:
            return 1
        text, color, reason, info = self.value
        px, height = self.px, pill_height(self, self.tall, self.points)
        tags = ("chip",) if self.command else ()
        fill = mix_color(self.ground, color, .06 if info else .16)
        self.paint.box(0, 0, width, height, height // 2, fill, tags=tags)
        if info:
            x = px(13)
        else:
            self.paint.image(hud_icon(self, "gem", px(self.icon), color), px(8 + self.icon / 2), height / 2, tags=tags)
            x = px(self.icon + 15)
        bold = self.font(self.points, "bold")
        self.create_text(x, height / 2, text=text, anchor="w", fill=color, font=bold, tags=tags)
        if reason:
            self.create_text(x + measure(self, bold, text), height / 2, text=f" · {reason}", anchor="w",
                             fill=mix_color(color, "#ffffff", .45), font=self.font(self.points), tags=tags)
        if info:
            size = px(self.points + 4)
            middle = width - px(10) - size / 2
            self.paint.disc(middle, height / 2, size, mix_color(fill, color, .2), over=fill, tags=tags)
            self.create_text(middle, height / 2, text="i", fill=color, font=self.font(max(7, self.points - 3), "bold"),
                             tags=tags)
        if self.command:
            self.click("chip", self.command)
        return height


class _SaleChip(LookCanvas):
    """The caption of a price tile, "Schnell weg" or "Mit Geduld" (Fabi's choice A, 20.12.2026): a small pill
    tinted in its tone without an edge, its symbol and word in the tone itself."""

    def __init__(self, parent, *, ground, px, font, points=10):
        self.points, self.tall = points, round(points * 2.5)
        super().__init__(parent, ground=ground, px=px, font=font, height=px(self.tall))
        self.value = None
        self.inline_links = False

    def _symbol(self):
        """(size, room) of the symbol before the word: its pixels and the space it takes with the gap after it."""
        size = self.px(self.points + 3)
        return size, size + self.px(5)

    def show(self, text, color, icon=None):
        self.value = (text, color, icon) if text else None
        width = 1
        if text:
            width = measure(self, self.font(self.points, "bold"), text) + 2 * self.px(10)
            if icon:
                width += self._symbol()[1]
        self.configure(width=width)
        self.draw()

    def render(self, width):
        if not self.value:
            return 1
        text, color, icon = self.value
        px, height = self.px, pill_height(self, self.tall, self.points)
        self.paint.box(0, 0, width, height, height // 2, mix_color(self.ground, color, .16))
        x = px(10)
        if icon:
            size, room = self._symbol()
            self.paint.image(hud_icon(self, icon, size, color), x + size / 2, height / 2)
            x += room
        self.create_text(x, height / 2, text=text, anchor="w", fill=color, font=self.font(self.points, "bold"))
        return height


def _refine_glyph(master, shape, size, color, gap):
    """A small sign drawn pixel by pixel (no font has the same ◆ and ☰), with room after it for the text."""
    image = tk.PhotoImage(master=master, width=size + gap, height=size)
    middle = (size - 1) / 2
    if shape == "diamond":
        for y in range(size):
            reach = middle - abs(y - middle)
            left, right = round(middle - reach), round(middle + reach)
            if right >= left:
                image.put(color, to=(left, y, right + 1, y + 1))
    else:
        bar = max(1, round(size / 5))
        for index in range(3):
            top = round(index * (size - bar) / 2)
            image.put(color, to=(0, top, size, top + bar))
    return image


class SaleView(PriceView):
    """What the item sells for, as every view that names a price shows it (Fabi, 25.12.2026: one design in all of them):
    the search the Verdict picks, "Schnell weg" and "Mit Geduld" as tiles, how sure they are, one sentence on the
    listings and the ways to loosen a search that finds too few. The Verdict lays them out between its chips and rows
    and adds the free affix, the small views show the same parts smaller."""
    PRICE_POINTS, PRICE_ICON = 30, 42
    # The sentence below the price; a small view's tiles, chips and side notes.
    VERDICT = 12
    # How sure the price is and "verderbt" (Fabi, 27.12.2026: larger, "da ist noch genug Platz"); smaller, down to
    # SMALL, only where they do not fit beside the caption (_fit_badges).
    BADGE, BADGE_GAP = 13, 7
    # The room inside the box of the price and inside each of its tiles, in logical pixels.
    SALE_BOX_PAD, SALE_TILE_PAD = (14, 12), (12, 10)
    # A tile's chip above its number, or beside it in one row.
    SALE_INLINE = False
    # Why the search compares as it does stands below the sentence; a small view tells it behind the badge.
    SHOWS_REASONS = True
    # "+ Mod" at the end of the search's chips, where the view has a list to open.
    MOD_CHIP = False
    CONFIDENCE = {"sure": (("Sicher", "Reliable"), STATUS_TONES["ok"]),
                  "fair": (("Mittel", "Fair"), STATUS_TONES["change"]),
                  "unsure": (("Unsicher", "Uncertain"), STATUS_TONES["open"])}

    def __init__(self, *args, **options):
        self.smart = None
        self.assessment = None
        self.answered = None
        # The free affix the Verdict tries: SimpleNamespace(upgrade, original) with the item as it was.
        self.trial = None
        super().__init__(*args, **options)

    def _look_font(self, points, *style):
        return (self.family, self.pt(points), *style)

    # ---- the search Verdict chooses

    def _build_controls(self):
        chosen, self.selection, listed = self.selection, {}, self.mod_list
        self.smart = smart_selection(self.listing)
        super()._build_controls()
        if self.smart is None:
            # A unique whose lines roll compares by its rolls, not only by its name (rule 7); the base checked them.
            self.smart = self.unique_choice
        self.selection, self.mod_list = chosen, listed
        if self.smart is not None:
            rows = {controls.modifier.id: controls for controls in self.filter_rows}
            for controls in self.filter_rows:
                controls.checked.set(controls.modifier.id in self.smart.checked)
                controls.replaced = ()
                # A value whose price rises steeply is searched in the narrower span a night run found (rule 9).
                # Only one narrower than the window's: at 5 % a learned 5 % is the usual span, no other.
                learned = self._learned_span(controls.modifier.id)
                # A unique's fixed roll stays fixed (_check_rolls): the span waits behind its padlock.
                if learned is not None and not controls.tolerance.get().strip() and controls.saved_bounds is None:
                    # Set while the view is built: no search waits for it yet.
                    controls.updating = True
                    controls.tolerance.set(str(learned))
                    controls.updating = False
                    self._set_bounds(controls)
            covered = covered_lines(self.filter_rows)
            for controls in self.filter_rows:
                if controls.checked.get() and controls.counts:
                    controls.replaced = tuple(rows[ident] for ident in controls.counts
                                              if ident in covered and ident in rows and controls.takes(ident))
        self._check_every_modifier()
        self._start_on_list()
        self._drop_beyond_limit()
        # The item's lines the Verdict searches on its own: one of them left out makes the price at best fair
        # (_left_out_reason).
        self.default_lines = frozenset(controls.modifier.id for controls in self.filter_rows
                                       if controls.checked.get() and controls.side not in self.COMPUTED)
        for controls in self.filter_rows:
            if controls.side != "defence":
                continue
            name = controls.modifier.text.rpartition(": ")[0]
            scaled = self.smart.scaled.get(controls.modifier.id) if self.smart else None
            if scaled is not None:
                controls.modifier = replace(controls.modifier, text=f"{name}: {scaled}")
                self._set_bounds(controls)
                controls.roll = int(scaled)
        self.first_checks = self.selected_modifiers()
        for controls in self.filter_rows:
            if controls.modifier.id in chosen:
                controls.checked.set(chosen[controls.modifier.id])

    def _show_price(self, summary, *, icon=None):
        super()._show_price(summary, icon=icon or self.PRICE_ICON)
        if summary is None:
            self._show_sale(None)
        if summary is None and self.market_quote is None:
            # The status stands once, in the verdict's sentence below (Fabi, 18.12.2026: it stood twice).
            self.price_note.configure(text="")
        # The currency is the large picture beside the price; its name no longer stands beside it as well (Fabi,
        # 20.12.2026: "1,5–1,6 [Divine]" instead of "1,5–1,6 [Divine] Divine").
        self._show_start()

    def _awaits_search(self):
        """No price yet and nothing on the way: the search has not started, or a changed search waits for it."""
        return (not self.offers and self.market_quote is None and self.request_job is None
                and self.auto_job is None and not self.open_search_waits
                and self.message.cget("text") == self._initial_message())

    def _show_start(self):
        """The start button in the price's place while a search waits. "Neu suchen" below shows from the first
        search on, and wherever the start button does not stand (a market price, a message)."""
        button, text = getattr(self, "start_button", None), getattr(self, "verdict_text", None)
        if button is None or not button.winfo_exists() or text is None or not text.winfo_exists():
            return
        waiting = self._awaits_search()
        if waiting and not button.winfo_manager():
            self._bare_sale(False)
            for part in (self.price_big, self.price_icon, self.range_rest, self.range_icon):
                part.pack_forget()
            button.pack(side="left", before=self.price_note, pady=(self.px(4), self.px(4)))
            # The button says it all: no empty line of the verdict's sentence below it.
            text.pack_forget()
        elif not waiting and button.winfo_manager():
            button.pack_forget()
            self.price_big.pack(side="left", before=self.price_note)
            self.price_icon.pack(side="left", after=self.price_big, padx=(self.px(5), self.px(8)))
            if self.price_row.winfo_manager():
                text.pack(fill="x", pady=(self.px(6), 0), after=self.price_row)
            if not self.offers:
                text.configure(text=self.message.cget("text"))
        self._show_search_below()

    def _show_search_below(self):
        """One main button at a time (26.12.2026): the search's button at the foot steps aside while the start button
        stands in the price's place, and takes over once that is scrolled out of sight. Not while the search of the
        copied item waits for the league list: it starts by itself."""
        footer = getattr(self, "search_button", None)
        if footer is None or not footer.winfo_exists():
            return
        waiting = bool(self.start_button.winfo_manager())
        self._footer_show(footer, not self._start_in_sight() if waiting else self.searched or not self.open_search_waits)

    def _start_in_sight(self):
        """Whether the start button shows in the part of the check on screen; before it is laid out it counts as
        shown."""
        button, canvas = self.start_button, self.canvas
        if not button.winfo_ismapped() or not canvas.winfo_ismapped():
            return True
        top = button.winfo_rooty() - canvas.winfo_rooty()
        return top >= 0 and top + button.winfo_height() <= canvas.winfo_height()

    def _scrolled(self, first, last):
        self.scrollbar.set(first, last)
        start = getattr(self, "start_button", None)
        if self.sight_job is None and start is not None and start.winfo_exists() and start.winfo_manager():
            # Not at once: this may come while Tk lays the window out.
            self.sight_job = self.window.after_idle(self._look_for_start)

    def _look_for_start(self):
        self.sight_job = None
        self._show_search_below()

    def _search_offers(self, cursor=None, reason=None):
        super()._search_offers(cursor, reason)
        self._show_start()

    def _query_changed(self, *_):
        super()._query_changed(*_)
        # A changed search that the view runs again by itself shows no start button meanwhile.
        self._show_start()

    def _span_of(self, controls):
        """The span in percent a row is searched with, its own or the window's; None for a fixed or hand-set row, for
        a unique's top roll, which searches exactly its value, and for a line without a number (Mastered Domain's
        biome): a wider tolerance would send the same search again (Review 22.12.2026)."""
        if controls.saved_bounds is not None or controls.manual_bounds or self._top_span(controls):
            return None
        if not controls.minimum.get().strip() and not controls.maximum.get().strip():
            return None
        if (roll := self.rolls.get(controls.modifier.id)) is not None and roll.perfect:
            return None
        if self.tolerance_way not in WIDE_WAYS and (self._free_bounds(controls, percent="0")
                                                == self._free_bounds(controls, percent="100")):
            # Without worse items a unique's roll or a tablet's line has the own value as its only end.
            return None
        value = controls.tolerance.get().strip() or self.tolerance.get().strip()
        return float(value.replace(",", ".")) if self._valid_tolerance(value) else None

    def _learned_span(self, ident):
        """The span a night run learned for the filter `ident` (rule 9) as the rules give it, only where it is
        narrower than the window's tolerance: with the check's 5 % a learned 5 % is no narrower span; None
        otherwise."""
        learned = getattr(self.smart, "tolerances", {}).get(ident) if self.smart else None
        if learned is None:
            return None
        window = self.tolerance.get().strip()
        if self._valid_tolerance(window) and float(learned) >= float(window.replace(",", ".")):
            return None
        return learned

    def _compose_sale(self, parent):
        """The price with how sure it is, and what the listings say of it."""
        px, colors = self.px, self.colors
        fill = mix_color(self.panel, "#ffffff", .035)
        box = self.sale_box = RoundCard(parent, self.looks, fill=fill, ground=self.panel, padx=self.SALE_BOX_PAD[0],
                                        pady=self.SALE_BOX_PAD[1])
        box.pack(fill="x", pady=(px(10), 0))
        ground = box.body.cget("bg")
        top = self.verdict_top = tk.Frame(box.body, bg=ground)
        top.pack(fill="x")
        self.verdict_caption = tk.Label(top, bg=ground, fg=colors.text, bd=0,
                                        font=(self.family, self.pt(self.BODY), "bold"),
                                        anchor="w")
        self.verdict_badges = tk.Frame(top, bg=ground)
        self._sale_badges(self.verdict_badges).pack(side="right")
        top.columnconfigure(1, weight=1)
        self.verdict_caption.grid(row=0, column=0, sticky="w")
        self.verdict_badges.grid(row=0, column=1, sticky="e")
        top.bind("<Configure>", self._fit_badges, add="+")
        self._sale_parts(box.body)

    def _fit_badges(self, _event=None):
        """The badges as large as they fit beside the caption, below it where even the smallest do not."""
        top, badges = self.verdict_top, getattr(self, "verdict_badges", None)
        if badges is None or not badges.winfo_exists() or (width := top.winfo_width()) <= 1:
            return
        px, chips = self.px, [chip for chip in (self.badge, self.scope_chip) if chip.value]
        room = width - self.verdict_caption.winfo_reqwidth() - px(12)
        gaps = px(self.BADGE_GAP) * (len(chips) - 1)
        points = next((points for points in range(self.BADGE, self.SMALL - 1, -1)
                       if sum(chip.room(points) for chip in chips) + gaps <= room), None)
        for chip in (self.badge, self.scope_chip):
            chip.resize(points or self.SMALL)
        row, place = (0, 1) if points else (1, 0)
        badges.grid_configure(row=row, column=place, columnspan=2 - place, sticky="e" if points else "w",
                              pady=0 if points else (px(5), 0))

    def _estimate_note(self):
        return self.text("Schätzung aus aktuellen Angeboten, keine Verkaufspreise.",
                         "An estimate from current listings, not sales.")

    def _sale_badges(self, top):
        """How sure the price is, and beside it "verderbt" where the search says so: a chip, not a loose word behind
        the price (25.12.2026)."""
        self.badge, self.scope_chip = (_Badge(top, ground=top.cget("bg"), px=self.px, font=self._look_font,
                                              points=self.BADGE) for _ in range(2))
        return self.badge

    def _sale_parts(self, body):
        """Below `verdict_top` in `body`: the price as a line or as two tiles, the sentence and the notice."""
        px, colors = self.px, self.colors
        ground = self.verdict_ground = body.cget("bg")
        if self.SALE_INLINE:
            # A single price, a range or a market price on one tile as wide as the two prices' (26.12.2026).
            tile = self.price_row = self._sale_tile(body)
            self.price_caption = tk.Label(tile.body, bg=tile.fill, fg=colors.muted, bd=0,
                                          font=(self.family, self.pt(self.SMALL), "bold"))
            self.price_caption.pack(side="left", padx=(0, px(10)))
            line = self._price_line(tile.body, points=self.PRICE_POINTS, note=self.BODY, wrap=False)
            line.pack(side="right")
        else:
            line = self.price_row = self._price_line(body, points=self.PRICE_POINTS, note=self.BODY)
        self.price_row.pack(fill="x", pady=(px(4), 0))
        plate = line.cget("bg")
        # The range's upper end where it lists in another currency (option "Spanne", Fabi, 20.12.2026):
        # "10 [Exalted] – 2 [Chaos]". It stands in the price line behind the first currency's picture (_show_sale).
        self.range_rest = tk.Label(line, text="", bg=plate, fg=colors.text, bd=0,
                                   font=(self.family, self.pt(self.PRICE_POINTS), "bold"))
        self.range_icon = tk.Label(line, bg=plate, bd=0)
        # Two prices a player can list instead of the listings' range (Fabi's variant C, 20.12.2026): "Schnell weg"
        # and "Mit Geduld", each a whole number with its currency's picture, as two tiles side by side (his choice A
        # of the same day). They take the price line's place where they differ (_show_sale); the listings' own price
        # stands small below them.
        self.sale_row = tk.Frame(body, bg=ground)
        self.sale_quick = self._sale_price(self.sale_row, "quick", self.text("Schnell weg", "Sells fast"))
        self.sale_patient = self._sale_price(self.sale_row, "patient", self.text("Mit Geduld", "With patience"))
        self.sale_apart = None
        self._fit_sale()
        self.sale_row.bind("<Configure>", self._fit_sale)
        self.offers_from = prose_label(body, self.app, self.language, bg=ground, fg=colors.muted,
                                       font=(self.family, self.pt(self.BODY)))
        self._wrap(self.offers_from)
        # Before the first search the price's place holds the button that starts it; "Neu suchen" below is for searching
        # again (Fabi, 18.12.2026).
        self.start_button = Pill(line, self.text("Angebote suchen", "Search listings"),
                                 lambda: self._search_clicked("Suche-starten-Knopf"), looks=self.looks,
                                 tone="primary", size=self.VERDICT, padx=16, pady=5, ground=plate)
        self._search_on_rest(self.start_button.button)
        # The sentence in the term look of the HUD: terms in their colour, numbers bold, a price as its number with
        # the currency's picture (poe2_prose, Fabi's choice B, L144, 19.12.2026).
        self.verdict_text = prose_label(body, self.app, self.language, bg=ground, fg=colors.text,
                                        font=(self.family, self.pt(self.VERDICT)))
        self.verdict_text.pack(fill="x", pady=(px(6), 0))
        self._wrap(self.verdict_text)
        # Why the search compares as it does, with what a night run saw (rule 9); empty where no rule applies.
        self.reason_text = tk.Label(body, bg=ground, fg=colors.muted, bd=0, anchor="w", justify="left",
                                    font=(self.family, self.pt(self.BODY)))
        self._wrap(self.reason_text)
        self.notice = tk.Frame(body, bg=ground)
        # The notice stands above the end of the box, in the Well's helper above the line on what the price is.
        self.sale_end = tk.Frame(body, bg=ground, height=1)
        self.sale_end.pack(fill="x")

    def _sale_tile(self, parent):
        ground = parent.cget("bg")
        fill = mix_color(ground, "#ffffff", .045)
        return RoundCard(parent, self.looks, fill=fill, edge=fill, ground=ground, padx=self.SALE_TILE_PAD[0],
                         pady=self.SALE_TILE_PAD[1], radius=self.px(12))

    def _sale_price(self, parent, key, caption):
        """One price of the sale as a tile (Fabi's choice A, 20.12.2026): a grey card without an edge, the caption
        as a small chip in the price's tone (SALE_TONES), below it the number as large as the price line's with the
        currency's picture. The chip says it all: no line of text under the number. SALE_INLINE: both in one row."""
        px, tile = self.px, self._sale_tile(parent)
        fill = tile.fill
        chip = _SaleChip(tile.body, ground=fill, px=px, font=self._look_font, points=self.SMALL)
        chip.pack(**({"side": "left"} if self.SALE_INLINE else {"anchor": "w"}))
        chip.show(caption, SALE_TONES[key], SALE_ICONS[key])
        row = tk.Frame(tile.body, bg=fill)
        row.pack(**({"side": "right"} if self.SALE_INLINE else {"anchor": "w", "pady": (px(6), 0)}))
        big = tk.Label(row, text="", bg=fill, fg=self.colors.text, bd=0,
                       font=(self.family, self.pt(self.PRICE_POINTS), "bold"))
        big.pack(side="left")
        icon = tk.Label(row, bg=fill, bd=0)
        icon.pack(side="left", padx=(px(5), 0))
        return SimpleNamespace(tile=tile, chip=chip, big=big, icon=icon)

    def _tile_width(self, shown):
        """The pixels a price tile needs for its chip, or its number and picture, whichever is wider."""
        price = shown.big.winfo_reqwidth() + self.px(5) + shown.icon.winfo_reqwidth()
        chip = shown.chip.winfo_reqwidth()
        return (chip + self.px(10) + price if self.SALE_INLINE else max(chip, price)) + 2 * self.px(
            self.SALE_TILE_PAD[0])

    def _fit_sale(self, _event=None):
        """The two tiles side by side as equal halves, or one under the other where the window is too narrow for
        both: stacked rather than cut off (Fabi, 20.12.2026)."""
        row = getattr(self, "sale_row", None)
        if row is None or not row.winfo_exists():
            return
        gap, width = self.px(SALE_GAP), row.master.winfo_width()
        shown = (self.sale_quick, self.sale_patient)
        # Before the box has its width it stands side by side; its first <Configure> checks again.
        apart = width <= 1 or tiles_side_by_side(width, [self._tile_width(price) for price in shown], gap)
        if apart == self.sale_apart:
            return
        self.sale_apart = apart
        quick, patient = (price.tile for price in shown)
        if apart:
            for column in (0, 1):
                row.columnconfigure(column, weight=1, uniform="sale")
            quick.grid(row=0, column=0, sticky="nsew", padx=(0, gap // 2), pady=0)
            patient.grid(row=0, column=1, sticky="nsew", padx=(gap - gap // 2, 0), pady=0)
        else:
            row.columnconfigure(0, weight=1, uniform="")
            row.columnconfigure(1, weight=0, uniform="")
            quick.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
            patient.grid(row=1, column=0, sticky="ew", padx=0, pady=(gap, 0))

    def _set_sale_price(self, shown, price):
        big, icon = shown
        big.configure(text=str(price[0]))
        art = build_icon(icon, market_unit_art(price[1]), self._price_icon_px(self.PRICE_ICON))
        icon.configure(image=art or "")
        icon.image = art

    def _show_scope(self, scope):
        self.scope_chip.show(scope, CHIP_COLORS["corrupted" if self.corrupted_item else "other"])
        if scope:
            self.scope_chip.pack(side="right", padx=(0, self.px(self.BADGE_GAP)))
        else:
            self.scope_chip.pack_forget()

    def _quick_word(self, found):
        """(word, tone, symbol) over the lower price: "Schnell weg", but not where the cheapest listings already stand
        for hours (rule 14)."""
        if found is not None and found.stale:
            return self.text("Am ehesten", "Most likely"), self.colors.muted, None
        return self.text("Schnell weg", "Sells fast"), SALE_TONES["quick"], SALE_ICONS["quick"]

    def _show_sale(self, found, rates=None):
        """The price to list the item for, from the Assessment `found` (Fabi's variant C, 20.12.2026: "1,4–2 Chaos"
        cannot be listed). One price stands in the price line; two take its place side by side as "Schnell weg" and
        "Mit Geduld". Below, small, the listings' own price where it reads otherwise: "Angebote ab 1,4 [Chaos]".
        With the option "Spanne" both stand in the price line as the old range, in the same whole numbers: "10–14
        [Exalted]" or "10 [Exalted] – 2 [Chaos]" (Fabi, 20.12.2026). Without `found` the price line shows what it shows
        before a search or with a market price."""
        row, below = getattr(self, "sale_row", None), getattr(self, "offers_from", None)
        if row is None or not row.winfo_exists():
            return
        self._bare_sale(False)
        line = self.price_row
        top, pady = self.verdict_top, (self.px(4), 0)
        currency = found.summary.currency if found is not None else None
        quick, patient = sale_prices(found.low, found.high, currency, rates) if found is not None else (None, None)
        self.sale_shown = (quick, patient) if found is not None else None
        # Two prices side by side, or one line: a single price, or both as a range.
        apart = patient is not None and price_style(self.app) == "sale"
        if not apart:
            row.pack_forget()
            if not line.winfo_manager():
                line.pack(fill="x", pady=pady, after=top)
        else:
            line.pack_forget()
            if not row.winfo_manager():
                row.pack(fill="x", pady=pady, after=top)
            self.sale_quick.chip.show(*self._quick_word(found))
            self._set_sale_price((self.sale_quick.big, self.sale_quick.icon), quick)
            self._set_sale_price((self.sale_patient.big, self.sale_patient.icon), patient)
            # Longer numbers may no longer fit side by side, shorter ones again.
            self._fit_sale()
        ends = sale_range(quick, None if apart else patient) if quick is not None else ()
        if ends:
            self._set_sale_price((self.price_big, self.price_icon), ends[0])
        if len(ends) > 1:
            self._set_sale_price((self.range_rest, self.range_icon), (f"– {ends[1][0]}", ends[1][1]))
            self.range_rest.pack(side="left", after=self.price_icon)
            self.range_icon.pack(side="left", after=self.range_rest, padx=(self.px(5), self.px(8)))
        else:
            self.range_rest.pack_forget()
            self.range_icon.pack_forget()
        parts = []
        # The cheapest listing as the HUD writes prices: 1,43 Chaos Orbs read "10 [Exalted]" like the quick price and
        # go unsaid, 1,5 Divine Orbs beside "30 [Chaos]" stand below (Fabi, 20.12.2026: fewer decimals).
        shown = self._shown(found.low, currency, rates) if quick is not None else None
        if shown is not None and shown != (price_text(quick[0], self.language, quick[1]), quick[1]):
            listed = f"{shown[0]} {unit_label(shown[1], self.language)}"
            parts.append(self.text(f"Angebote ab {listed}", f"Listings from {listed}"))
        if not parts:
            below.pack_forget()
            return
        below.configure(text=" · ".join(parts))
        if not below.winfo_manager():
            below.pack(fill="x", pady=(self.px(2), 0), after=row if apart else line)

    def _chip_name(self, controls, *, value=True, whole=False):
        """"Σ Ausweichwert 833" for a total, the short line for a modifier. `whole` never cuts it: a chip's name goes
        on in the next line where its line ends (FilterChips)."""
        row = controls.modifier
        if controls.side in self.COMPUTED and row.id in TOTAL_NAMES:
            name = TOTAL_NAMES[row.id][self.language != "de"]
            number = NUMBER_TEXT.search(row.text.rpartition(": ")[2] if ": " in row.text else row.text)
            shown = f"Σ {name}"
            return f"{shown} {number[0].replace('.', ',') if self.language != 'en' else number[0]}" \
                if value and number else shown
        label = (whole_label if whole else short_label)(self._row_text(row))
        if self.language != "en":
            label = DECIMAL_POINT.sub(",", label)  # "6,2% des …" beside its bounds "5,6–6,8"
        if value and (roll := self.rolls.get(row.id)) is not None:
            # A unique's roll beside its best: "Ausweichwert 125/125".
            return f"{label} {self._number(roll.value)}/{self._number(roll.best)}"
        return f"Σ {label}" if controls.total else label

    # ---- the base: every base of the archetype or the own one

    def _sells_by_base(self):
        """Normal items, magic jewellery, jewels and flasks sell by their base and item level (Fabi, 17.12.2026):
        their own base leads the search (market_trade_bases puts it first) and a search across the whole class is
        never "reliable". Magic armour and weapons start on their archetype instead (Fabi, 20.12.2026)."""
        values = getattr(self, "base_values", ())
        return (self.listing.rarity in BASE_RARITIES and not self.listing.unique and len(values) > 1
                and bool(values[0][0]) and not values[0][0].startswith(ATTRIBUTE_BASES))

    def _whole_class(self):
        """True while a normal or magic item is compared with every base of its class, or of one attribute type."""
        if not self._sells_by_base():
            return False
        key = self._base_value()
        return not key or key.startswith(ATTRIBUTE_BASES)

    # ---- the verdict

    def _publish_offers(self, page, levels=({}, {}), status="securable"):
        # The listings of this search: a notice below the verdict may speak of them.
        self.answered = self.generation
        return super()._publish_offers(page, levels, status)

    # ---- a unique's rolls

    def _name_only(self):
        """True while a unique whose lines roll is searched without any of its rolls."""
        return bool(self.rolls) and not any(controls.checked.get() for controls in self.filter_rows
                                            if controls.modifier.id in self.rolls)

    def _roll_sentence(self):
        """The strong rolls by name: a unique's price follows them."""
        strong = [(controls, self.rolls[controls.modifier.id]) for controls in self.filter_rows
                  if controls.modifier.id in self.rolls and self.rolls[controls.modifier.id].quality >= STRONG_ROLL
                  and self._rates_roll(controls)]
        if not strong:
            return ""
        parts = []
        for controls, roll in strong:
            name = self._chip_name(controls, value=False)
            best = self.text(" (perfekt)", " (perfect)") if roll.perfect else ""
            parts.append(f"{name} {self._number(roll.value)}/{self._number(roll.high)}{best}")
        listed = ", ".join(parts)
        return self.text(f"Der Preis richtet sich nach den Würfen: {listed}.",
                         f"The price follows the rolls: {listed}.")

    def _missing_drivers(self):
        checked = {controls.modifier.id for controls in self.filter_rows if controls.checked.get()}
        found = missing_drivers(self.listing, self.smart, checked, self.language) if self.smart else ()
        sockets = socket_reason(self.listing, self._sockets_checked(), self.language)
        found += (sockets,) if sockets is not None and sockets.kind == "missing" else ()
        # Rarity out of the search: the price misses what drives it, never "sure" (rule 10, Fabi 19.12.2026).
        rarity = rarity_reason(self.listing, checked, self.language)
        found += (rarity,) if rarity is not None and rarity.kind == "missing" else ()
        # A combination a night run found raising the price, partly out of the search (round 3, 19.12.2026).
        kombi = kombi_reason(self.listing, checked, self.language) if self.smart else None
        # Flat modifiers another warning names already stay out of it.
        named = {ident for reason in found for ident in reason.idents}
        found += (kombi,) if kombi is not None and kombi.kind == "missing" and not set(kombi.idents) <= named else ()
        named.update(ident for reason in found for ident in reason.idents)
        left = self._left_out_reason(named)
        wide = self._wide_tolerance_reason()
        return found + tuple(reason for reason in (left, self._one_way_reason(), wide) if reason is not None)

    # From this tolerance on, the listings' values differ too far for a sure price (Fabi, 21.12.2026).
    SURE_TOLERANCE = 10

    def _left_out_reason(self, named=()):
        """A line the Verdict searches on its own is out of the search (the player, or "Ohne … suchen"): the
        listings need not have it, so the price is at best fair (Fabi, 21.12.2026: in doubt "Mittel"). Not while a
        free affix or a what-if is tried: their rows follow the changed item."""
        if self.trial is not None or getattr(self, "whatif", None) is not None:
            return None
        covered = covered_lines(self.filter_rows)
        left = [controls for controls in self.filter_rows
                if controls.modifier.id in getattr(self, "default_lines", ()) and not controls.checked.get()
                and controls.modifier.id not in covered and controls.modifier.id not in named]
        if not left:
            return None
        names = ", ".join(f"„{self._chip_name(controls, value=False, whole=True)}“" if self.language != "en"
                          else f"“{self._chip_name(controls, value=False, whole=True)}”" for controls in left)
        one = len(left) == 1
        return Reason("missing", self.text(
            f"Ohne {names} gesucht: Die Angebote haben {'diesen Mod' if one else 'diese Mods'} nicht unbedingt, "
            "dein Item ist eher mehr wert.",
            f"Searched without {names}: the listings need not have {'it' if one else 'them'}, your item is likely "
            "worth more."), tuple(controls.modifier.id for controls in left))

    def _wide_tolerance_reason(self):
        """A checked value searched wider than SURE_TOLERANCE: the listings' rolls differ, the price is at best
        fair."""
        spans = [span for controls in self.filter_rows
                 if controls.checked.get() and (span := self._span_of(controls)) is not None]
        widest = max(spans, default=0)
        if widest <= self.SURE_TOLERANCE:
            return None
        shown = f"{widest:g}" if self.language == "en" else f"{widest:g}".replace(".", ",")
        sign = self._way_word()
        return Reason("missing", self.text(f"Toleranz {sign}{shown} %: Die Werte der Angebote weichen stärker ab.",
                                           f"Tolerance {sign}{shown}%: the listings' values differ more."))

    def _one_way_reason(self):
        """Only better or only worse items beside the own values: their prices say where the item's own ends, not what
        it is, so the price is at best fair (Fabi, 26.12.2026). Not where the way changes no search: values set by
        hand, small counts, and a unique's rolls without worse ones, which are searched like that anyway
        (_check_rolls)."""
        way = self.tolerance_way
        if way in WIDE_WAYS or not any(
                controls.checked.get() and controls.saved_bounds is None and not controls.manual_bounds
                and not (way == NO_WORSE and controls.modifier.id in self.rolls)
                and self._free_bounds(controls) != self._free_bounds(controls, way=BOTH_WAYS)
                for controls in self.filter_rows):
            return None
        return Reason("missing", self.text("Ohne schlechtere Items gesucht: Der Preis liegt eher zu hoch.",
                                           "Searched without worse items: the price is likely too high.")
                      if way == NO_WORSE else
                      self.text("Ohne bessere Items gesucht: Der Preis liegt eher zu niedrig.",
                                "Searched without better items: the price is likely too low."))

    def _sockets_checked(self):
        sockets = getattr(self, "trait_filters", {}).get("sockets")
        return bool(sockets and sockets[0].get())

    def _reasons(self, shown):
        """The reasons for the search, once listings stand; none for a trial or an item no learned rule touches."""
        reasons = price_reasons(self.listing, self.smart, self.language) if shown and self.trial is None else ()
        # Only what still holds: a reason for a value the player took out of the search goes, a warning takes its
        # place.
        checked = {controls.modifier.id for controls in self.filter_rows if controls.checked.get()}
        reasons = [reason for reason in reasons if set(reason.idents) <= checked]
        if shown and self.trial is None:
            sockets = socket_reason(self.listing, self._sockets_checked(), self.language)
            reasons += [sockets] if sockets is not None and sockets.kind == "sockets" else []
            kombi = kombi_reason(self.listing, checked, self.language) if self.smart else None
            reasons += [kombi] if kombi is not None and kombi.kind == "kombi" else []
            rarity = rarity_reason(self.listing, checked, self.language)
            reasons += [rarity] if rarity is not None and rarity.kind == "rarity" else []
        if shown:
            # The warnings also stand while a free affix is tried: they hold for its search, and they are why the
            # badge says at best "fair" (review, 19.12.2026).
            reasons += list(self._missing_drivers())
        return reasons

    def _draw_reasons(self, shown):
        """The reasons for the search below the verdict, one line each."""
        label, reasons = self.reason_text, self._reasons(shown)
        label.configure(text="\n".join(f"· {reason.text}" for reason in reasons))
        if reasons and self.SHOWS_REASONS and not label.winfo_manager():
            label.pack(fill="x", pady=(self.px(6), 0), after=self.verdict_text)
        elif not reasons and label.winfo_manager():
            label.pack_forget()

    def _loosen_ways(self):
        """(title, hint, ways) to compare more where a search found too few listings: each a Loosen; None otherwise."""
        found = self.assessment
        answered = self.answered == self.generation and self.request_job is None
        if not answered or (found is not None and found.level != "unsure"):
            return None
        # What a night run found raising the price (a combination of flat attack modifiers) is never the weakest
        # filter: left out, it would only bring the warning that the price is likely too low (review, 19.12.2026).
        backed = set(self.smart.combined) if self.smart else set()
        rows = [(controls.modifier.id, controls.checked.get(),
                 controls.saved_bounds is not None and self._frees(controls),
                 max(filter_score(self.listing, controls.modifier.id), TOTAL_SCORES["dps"])
                 if controls.modifier.id in backed else self._drop_score(controls))
                for controls in self.filter_rows]
        whole, by_name = self._whole_class(), self._name_only()
        if whole:
            choices = [Loosen("base", value=self.base_values[0][1])]
        elif by_name:
            choices = [Loosen("rolls")]
        else:
            # The narrowest span a checked free row is searched with: a learned ±3 % is still narrow when the
            # window's own field says 20 (second review, 19.12.2026).
            narrowest = min((span for controls in self.filter_rows
                             if controls.checked.get() and (span := self._span_of(controls)) is not None), default=None)
            # No checked row searched with a span (a unique's fixed rolls, Fabi 21.12.2026): a wider tolerance would
            # change nothing.
            widen = any(controls.checked.get() and (self._span_of(controls) is not None or self._free_top(controls))
                        for controls in self.filter_rows)
            choices = list(loosen_choices(rows, self.tolerance.get() if narrowest is None else f"{narrowest:g}",
                                          widen=widen))
            if step := next((choice for choice in choices if choice.kind == "tolerance"), None):
                # Without worse items the best tier may hold the wider range as well: then the next step, or none.
                wider = next((each for each in TOLERANCE_STEPS if each >= int(step.value) and self._widens(each)), None)
                at = choices.index(step)
                choices[at:at + 1] = [] if wider is None else [replace(step, value=str(wider))]
            if found is None and every_line(self.listing.category):
                # A jewel searches every line (Fabi, 21.12.2026): without any listing, leaving out its weakest line
                # comes first.
                choices.sort(key=lambda choice: choice.kind != "drop")
            if sides := self._open_sides():
                choices.append(Loosen("open", sides))
            if self._own_base_chosen() and market_archetype_first(self.listing):
                # Searched by its own base, an item that starts on its archetype finds its way back first (Fabi,
                # 20.12.2026): every base of the same kind.
                wide = next(label for key, label in self._base_pair() if key != market_own_base(self.listing))
                choices.insert(0, Loosen("archetype", value=wide))
        if not choices:
            return None
        if whole:
            title = self.text("Basis wählen", "Choose the base")
            scope = self.base_choice.get()
            hint = self.text(f"Verglichen wurde mit „{scope}“. Normale und magische Items handelt man nach ihrer "
                             "Basis:", f"Compared with “{scope}”. Normal and magic items trade by their base:")
        elif by_name:
            title = self.text("Nur nach dem Namen verglichen", "Compared by name only")
            hint = self.text("Bei diesem Unique richtet sich der Preis nach den Würfen:",
                             "This unique's price follows its rolls:")
        elif found is None and choices[0].kind == "drop" and every_line(self.listing.category):
            by_id = {controls.modifier.id: controls for controls in self.filter_rows}
            weakest = self._chip_name(by_id[choices[0].idents[0]], value=False, whole=True).removeprefix("Σ ")
            title = self.text("Suche lockern", "Loosen the search")
            hint = self.text(f"Am wenigsten zählt „{weakest}“. Ohne diesen Mod findet die Suche eher Angebote. Jeder "
                             "Knopf sucht einmal bei GGG:", f"“{weakest}” counts least. Without it the search finds "
                             "listings more likely. Each button searches GGG once:")
        else:
            # "Keine Angebote gefunden" stands above it.
            title = (self.text("Suche lockern", "Loosen the search") if found is None else
                     self.text("Spanne unsicher", "Range uncertain"))
            # Offered, never done by itself: each way is one more search at GGG (Fabi, 18.12.2026).
            hint = self.text("Lockere die Suche, dann vergleicht der Preis mehr Angebote. Jeder Knopf sucht einmal "
                             "bei GGG:", "Loosen the search to compare more listings. Each button searches GGG once:")
        return title, hint, choices

    def _loosen_text(self, choice, *, search=True):
        """What a way to loosen says on its button; `search` names the search as well."""
        by_id = {controls.modifier.id: controls for controls in self.filter_rows}
        # The way stays when the search widens, and the button says so.
        sign = self._way_word()
        names = [self._chip_name(by_id[ident], value=False).removeprefix("Σ ")
                 for ident in choice.idents if ident in by_id]
        name = names[0] if len(names) == 1 else ""
        value, last = choice.value, " suchen" if search else ""
        return {"unlock": self.text(f"{name} mit Toleranz", f"{name} with tolerance") if name else
                self.text("Feste Werte mit Toleranz", "Fixed values with tolerance"),
                "tolerance": self.text(f"Toleranz {sign}{value} %", f"Tolerance {sign}{value}%"),
                "drop": self.text(f"Ohne {name}{last}", f"Search without {name}" if search else f"Without {name}"),
                "base": self.text(f"Nur {value}{last}", f"Search {value} only" if search else f"{value} only"),
                "open": self.text("Freier Platz egal", "Open slot or not"),
                "archetype": self.text(f"{value}{last}",
                                       f"Search {value[:1].lower()}{value[1:]}" if search else value),
                "rolls": self.text(f"Nach Würfen{last}", "Search by rolls" if search else "By rolls")}[choice.kind]

    def _draw_notice(self):
        """Too few listings: why the range is unsure, and the ways to compare more, each one click."""
        notice = self.notice
        for child in notice.winfo_children():
            child.destroy()
        ways = self._loosen_ways()
        if ways is None:
            notice.pack_forget()
            return
        title, hint, choices = ways
        px, warn = self.px, STATUS_TONES["change"]
        ground = self.verdict_ground
        card = RoundCard(notice, self.looks, fill=mix_color(ground, self.colors.text, .06), ground=ground, padx=12,
                         pady=10)
        card.pack(fill="x")
        body = card.body
        head = self._label(body, title, color=warn, points=self.BODY, bold=True)
        head.pack(fill="x", pady=(0, 0 if self.SHOWS_REASONS else px(6)))
        if self.SHOWS_REASONS:
            hint = self._label(body, hint, color=self.colors.muted, points=self.SMALL)
            hint.pack(fill="x", pady=(px(2), px(6)))
            self._wrap(hint)
        else:
            # A small window keeps the title and the buttons; the sentence shows under the mouse.
            tip = title, hint.removesuffix(":") + "."
            head.bind("<Enter>", lambda _event: self._tip_later(head, tip))
            head.bind("<Leave>", lambda _event: self._hide_tip())
        row = FlowRow(body, bg=body.cget("bg"), gap=px(6))
        row.pack(fill="x")
        # The ways to loosen read as buttons on the notice, which is lighter than the cards.
        tones, text = self.looks.palette.tones, self.colors.text
        fill, hover = (mix_color(body.cget("bg"), text, share) for share in (.1, .18))
        tones["notice-button"] = (fill, fill, text, hover)
        for choice in choices:
            Pill(row, self._loosen_text(choice), lambda choice=choice: self._loosen(choice), looks=self.looks, tone="notice-button",
                 size=self.SMALL, padx=10, pady=3, ground=body.cget("bg"))
        row.reflow()
        notice.pack(fill="x", pady=(self.px(10), 0), before=self.sale_end)

    def _own_narrower(self, controls, percent):
        """Whether a row has a tolerance of its own below `percent` (a span a night run learned, one typed). A fixed or
        hand-set row stays as it is (second review, 19.12.2026)."""
        own = self._percent(controls.tolerance.get())
        return (controls.checked.get() and own is not None and own < percent and controls.saved_bounds is None
                and not controls.manual_bounds and not self._loosened(controls))

    def _widens(self, percent):
        """Whether a tolerance of `percent` % changes the search."""
        steps, typed = self._own_steps(percent), self._percent(self.tolerance.get())
        for controls in self.filter_rows:
            if not controls.checked.get() or controls.saved_bounds is not None or controls.manual_bounds:
                continue
            step = steps.get(controls.modifier.id)
            if step is None and not self._own_narrower(controls, percent) and (
                    controls.tolerance.get().strip() or typed is not None and typed >= percent):
                continue
            bounds = self._free_bounds(controls, percent=f"{step or percent:g}", loosened=step is not None)
            if bounds is not None and tuple(map(self._number, bounds)) != (controls.minimum.get(), controls.maximum.get()):
                return True
        return False

    def _loosen(self, choice):
        chosen = [controls for controls in self.filter_rows if controls.modifier.id in choice.idents]
        if choice.kind == "tolerance":
            percent = float(choice.value)
            # A wider one of the window's stays: only the rows with a narrower one of their own widen then.
            if (self._percent(self.tolerance.get()) or 0) < percent:
                # The rows loosened before wait for their steps below: following by themselves, they forget a line set by
                # hand since, and the total it raises searched narrower.
                self.restoring = True
                try:
                    self.tolerance.set(choice.value)
                finally:
                    self.restoring = False
            steps = self._own_steps(percent)
            # A row with its own narrower tolerance (a span a night run learned) widens along, or the button would
            # leave the search as it was.
            for controls in self.filter_rows:
                if self._own_narrower(controls, percent):
                    controls.tolerance.set(choice.value)
            self._loosen_rows(steps)
            self._query_changed()
            self._refresh_filters()
        elif choice.kind == "open":
            for side in choice.idents:
                self.open_filters[side].set(False)
            self._query_changed()
        elif choice.kind in ("base", "archetype"):
            self.base_choice.set(choice.value)
        elif choice.kind == "rolls":
            for controls in self.filter_rows:
                if controls.modifier.id in self.smart.checked and not controls.checked.get():
                    controls.checked.set(True)
                    self._set_bounds(controls)
                    # The rolls fixed again, as the check started (Fabi, 21.12.2026).
                    self._fix_roll(controls)
            self._query_changed()
        for controls in chosen:
            if choice.kind == "unlock" and controls.saved_bounds is not None:
                self._toggle_lock(controls)
            elif choice.kind == "drop":
                # Left out, a total does not bring back the lines it stood in for.
                controls.replaced, controls.dropped = (), True
                controls.checked.set(False)
                self._query_changed()
        self._search_offers(reason=f"Lockern ({choice.kind})")

    def _status(self, message):
        super()._status(message)
        if getattr(self, "verdict_text", None) is not None and self.verdict_text.winfo_exists() and not self.offers:
            self._say_status(message)

    def _say_status(self, message):
        # The start button says it already.
        self.verdict_text.configure(text="" if self._awaits_search() else message)
        self._bare_sale(self.none_found and self.market_quote is None)

    def _place_none_tile(self):
        """In the price's place, above poe.ninja's."""
        body = self.sale_end.master
        tile = NoOffersTile(self, body, points=self.NONE_POINTS, small=self.NONE_SMALL)
        self._bare_sale(False)
        tile.pack(fill="x", pady=(0, self.px(8)), before=self.verdict_top)
        return tile

    # Whether the box of the price holds only "Keine Angebote gefunden" and the ways to loosen the search.
    bare = False

    def _bare_sale(self, bare):
        """Without a listing and a market price nothing of the price stands below "Keine Angebote gefunden": no
        caption, no dash, no empty line."""
        if not bare and not self.bare:
            return
        self.bare = bare
        parts = [self.verdict_top, self.price_row]
        if not self.verdict_text.cget("text"):
            parts.append(self.verdict_text)
        if (disclaimer := getattr(self, "disclaimer", None)) is not None and disclaimer.winfo_exists():
            parts.append(disclaimer)
        if bare:
            for part in parts:
                part.pack_forget()
            if not self.sale_end.pack_slaves():
                self.sale_end.configure(height=1)  # Tk keeps the height of a frame's last packed content
            return
        tile = self.none_tile
        first = {"after": tile} if tile is not None and tile.winfo_exists() and tile.winfo_manager() else {}
        others = self.verdict_top.master.pack_slaves()
        if not self.verdict_top.winfo_manager():
            self.verdict_top.pack(fill="x", **(first or {"before": others[0]}))
        if not self.price_row.winfo_manager():
            self.price_row.pack(fill="x", pady=(self.px(4), 0), after=self.verdict_top)
        if not self.verdict_text.winfo_manager():
            self.verdict_text.pack(fill="x", pady=(self.px(6), 0), after=self.price_row)
        if disclaimer is not None and disclaimer.winfo_exists() and not disclaimer.winfo_manager():
            disclaimer.pack(fill="x", pady=(self.px(10), 0))

    def _base_pair(self):
        """(choice, choice) the base chips flip between, the search's first; None without (market_base_pair)."""
        return market_base_pair(self.listing, self.language) if getattr(self, "base_values", ()) else None

    def _own_base_chosen(self):
        return self._base_value() == market_own_base(self.listing) if self._base_pair() else False

    # ---- the search as chips

    def _chip_kind(self, controls):
        if controls.side in self.COMPUTED:
            return "total"
        group = controls.modifier.id.partition(".")[0]
        if self.listing.unique and group == "explicit":
            return "unique"
        if group in ("desecrated", "fractured", "crafted", "rune"):
            return group
        if controls.tier == "corrupted":
            return "corrupted"
        return controls.side if controls.side in CHIP_COLORS else "other"

    def _chip_bounds(self, controls):
        lower, upper = controls.minimum.get().strip(), controls.maximum.get().strip()
        if lower and not upper:
            return f"≥ {lower}"
        if upper and not lower:
            return f"≤ {upper}"
        if lower and lower == upper:
            return f"= {lower}"
        return span_text(lower, upper, self.language) if lower else ""

    def _filters_refreshed(self):
        super()._filters_refreshed()
        chips = getattr(self, "chip_row", None)
        if not isinstance(chips, FilterChips) or not chips.winfo_exists():
            return
        covered = covered_lines(self.filter_rows)
        shown = []
        by_base = self._sells_by_base()
        bases = self._base_chips()
        if by_base:
            # A normal item, magic jewellery, a jewel or a flask: base and item level come first, they are most of its
            # price.
            shown.extend(bases)
        hint = getattr(self, "chip_hint", None)
        if hint is not None and hint.winfo_exists():
            hint.configure(text=self._chip_hint_text(by_base))
        own_base = self._own_base_chosen()
        # Totals first, then the item's lines in their order; a click never moves a chip.
        for controls in sorted(self.filter_rows, key=lambda controls: controls.side not in self.COMPUTED):
            checked = controls.checked.get()
            # An unchecked total and the lines a checked total counts would say the same twice. The base's own
            # implicit comes with the base.
            # A rolling unique's fixed lines are on every copy of it.
            if not checked and (controls.side in self.COMPUTED or controls.added
                                or controls.modifier.id in covered
                                or own_base and self._chip_kind(controls) == "implicit"
                                or self.rolls and controls.modifier.id not in self.rolls):
                continue
            locked = None if controls.roll is None else controls.saved_bounds is not None
            shown.append((self._chip_name(controls, whole=True), self._chip_bounds(controls),
                          CHIP_COLORS[self._chip_kind(controls)], checked, locked,
                          lambda controls=controls: self._flip(controls),
                          lambda controls=controls: self._toggle_lock(controls)))
        if not by_base:
            # Magic and rare armour and weapons: the values lead, the bases they are compared across follow.
            shown.extend(bases)
        if self.MOD_CHIP:
            shown.append((self.text("+ Mod", "+ Mod"), "", None, True, None, self._reveal_mods, None))
        chips.show(self._folded_chips(shown))
        for fold in self.folds:
            fold.refresh()

    def _folded_chips(self, chips):
        """The chips a view shows of `chips`."""
        return chips

    def _chip_field(self, parent, ground):
        """The search as chips on `ground`."""
        return FilterChips(parent, ground=ground, colors=self.colors, px=self.px, font=self._look_font,
                           chosen=self.active, points=self.SMALL)

    def _archetype_chosen(self):
        """True while the search spans every base of the archetype, as it starts for magic and rare armour and
        weapons."""
        return bool(self._base_pair()) and market_archetype_first(self.listing) and \
            self._base_value() == market_archetype(self.listing)

    def _base_chips(self):
        """Every base of the archetype ("Alle Handschuhe (Intelligenz)", "Alle Kampfstäbe") and the own base ("Basis
        Vaal-Handschuhe") as two chips, the chosen one blue: a click on the other searches its bases, on the chosen
        one the other's. A normal or magic item adds its item level."""
        pair = self._base_pair()
        if not pair:
            return []
        chosen, own = self._base_value(), market_own_base(self.listing)
        chips = [(self.text(f"Basis {label}", f"Base {label}") if key == own else label, "", CHIP_COLORS["base"],
                  chosen == key, None, lambda key=key: self._pick_base(key), None) for key, label in pair]
        checked, lower, _ = self.level_filters["item_level"]
        if self.listing.item_level and self.listing.rarity in BASE_RARITIES:
            level = lower.get().strip()
            chips.append((self.text("Gegenstandsstufe", "Item level"), f"≥ {level}" if level else "",
                          CHIP_COLORS["base"], checked.get(), None, self._flip_item_level, None))
        return chips

    def _pick_base(self, key):
        """Search the bases of a base chip; a click on the chosen one searches the other of the pair."""
        pair = self._base_pair()
        if not pair:
            return
        if self._base_value() == key:
            key = next(other for other, _ in pair if other != key)
        self.base_choice.set(dict(pair)[key])

    def _flip_item_level(self):
        checked = self.level_filters["item_level"][0]
        checked.set(not checked.get())
        self._query_changed()

    # ---- what the listings say

    def _offers_changed(self):
        if getattr(self, "verdict_text", None) is None or not self.verdict_text.winfo_exists():
            return
        self._bare_sale(False)
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        found = said = self._assess(rates)
        if found is not None and (self._whole_class() or self._name_only()):
            # Among every base of its class, a normal or magic item's price says little; a rolling unique by its
            # name alone neither: never more than unsure.
            found = replace(found, level="unsure")
        if found is not None and found.level == "sure" and self._missing_drivers():
            # A price driver a night run found, or rarity (rule 10), is out of the search: the listings miss it
            # (Fabi, 19.12.2026).
            found = replace(found, level="fair")
        if found is not None and found.level == "sure" and found.stale:
            # The listings agree, but nobody buys at their price (rule 14, Fabi, 28.12.2026).
            found = replace(found, level="fair")
        # poe.ninja's price stands from before the search (_check_market); an Exceptional unique has none.
        quote = self.market_quote[0] if self.market_quote is not None and self.listing.unique else None
        market = under_market(found, quote) if found and quote else None
        if market is not None and found.level == "sure":
            found = replace(found, level="fair")
        self.assessment = found
        self._show_answer(found, said, market, rates)
        self._sale_changed(found)
        self._draw_tablet(found, rates)
        for fold in self.folds:
            fold.refresh()
        self._bare_sale(self.none_found and self.market_quote is None)

    def _answer_sentences(self, said, market, rates):
        """What the listings say, a sentence each: as they are, only the badge says how far they compare."""
        ranged = price_style(self.app) == "range"
        return [*verdict_sentences(said, self.language, rates, ranged=ranged),
                *filter(None, (market and under_market_sentence(market, self.language), self._roll_sentence()))]

    def _show_answer(self, found, said, market, rates):
        """The Assessment `found` as the view shows it, None without listings; `said` is what the listings alone say,
        `market` poe.ninja's price far above them."""
        self.verdict_caption.configure(text=self.text("MIT DEM MOD ETWA", "WITH THE MODIFIER ABOUT") if self.trial
                                       else self.text("SO GEÄNDERT ETWA", "AS CHANGED, ABOUT") if self.whatif
                                       else self.text("VERKAUFEN FÜR", "SELL FOR"))
        if found is None:
            self._show_price(None, icon=self.PRICE_ICON)
            if self.market_quote is None:
                # The status stands once, in the verdict's sentence below; before a search the start button says it.
                self.price_note.configure(text="")
            self.verdict_text.configure(text="" if self.offers or self._awaits_search() else self.message.cget("text"))
            self.badge.show("", "")
            self._show_scope("")
        else:
            self._show_price(found.summary, icon=self.PRICE_ICON)
            # Whole numbers a player can list for, not the listings' range (Fabi's variant C, 20.12.2026).
            self._show_sale(found, rates)
            # The currency is the picture beside the price, what differs from the default search a chip above it.
            self.price_note.configure(text="")
            self._show_scope(self._corruption_note())
            self.verdict_text.configure(text=" ".join(self._answer_sentences(said, market, rates)))
            label, color = self.CONFIDENCE[found.level]
            self.badge.show(self.text(*label), color)
        self._fit_badges()
        self._draw_reasons(found is not None)
        self._draw_notice()

    def _sale_changed(self, found):
        """What else a view shows from the Assessment `found`, None without listings."""


class _RefineRow:
    """The buttons above a view's modifiers, "+ Mod hinzufügen", "Nur diese Basis" and "Weitere Filter", with the
    tolerance at their end: the Well helper's "Suche verfeinern"."""

    # ---- a row of buttons above the modifiers

    # (key, German, hybrid, English) of the buttons above the modifiers, in their order.
    REFINE_BUTTONS = (("slots", "+ Mod hinzufügen", "+ Mod hinzufügen", "+ Add modifier"),
                      ("base", "Nur diese Basis", "Nur diese Base", "This base only"),
                      ("more", "Weitere Filter", "Weitere Filter", "More filters"))
    REFINE_POINTS, REFINE_PADDING, REFINE_GAP = 10, (8, 4), 6

    def _build_refine(self, body):
        """Under the buttons everything tidy, the actions as buttons of their own (Fabi, 21.12.2026: "+ Mod
        hinzufügen", "nur Base anzeigen"): one row with "+ Mod hinzufügen", "Nur diese Basis" and "Weitere Filter",
        the tolerance at its end, above the values it widens (Fabi, 20.12.2026). Below it the modifiers; free slots
        open among them, the further filters below them with "Auch verderbte" (_item_states). Before, two blue chips
        with quiet summaries stood under the list."""
        px = self.px
        self._fold_tones()
        actions = self.refine_actions = tk.Frame(body, bg=self.panel)
        actions.pack(fill="x", pady=(px(8), px(4)))
        row, self.refine_tolerance = self._tolerance_field(actions)
        self.refine_tolerance_row, self.refine_wide = row, None
        self.refine_line = tk.Frame(actions, bg=self.panel)
        self.refine_lines, self.refine_split = [tk.Frame(self.refine_line, bg=self.panel) for _ in range(3)], None
        actions.bind("<Configure>", lambda _event: self._fit_refine_actions(), add="+")
        padx, pady = self.REFINE_PADDING
        commands = {"slots": self._toggle_slots, "base": self._toggle_own_base, "more": self._toggle_more_filters}
        # A sign before two of them (Fabi's choice B, 21.12.2026): the sand of "yours" for the item's own base, a
        # quiet ☰ for the filters; "+ Mod hinzufügen" says its sign in its text.
        glyphs = {"base": _refine_glyph(actions, "diamond", px(11) | 1, self.theme.accent, px(6)),
                  "more": _refine_glyph(actions, "bars", px(10), self.colors.muted, px(6))}
        self.refine_pills = {key: Pill(self.refine_line, "", commands[key], looks=self.looks, tone="fold-button",
                                       size=self.REFINE_POINTS, padx=padx, pady=pady, ground=self.panel,
                                       image=glyphs.get(key))
                             for key, *_ in self.REFINE_BUTTONS}
        self.refine_glyphs = glyphs
        self.refine_shown = ()
        self._filters(body, heading=False)
        self.slot_fold = None
        self._more_filters(body, prices=True, tolerance=False)
        self._refresh_filters()

    def _fit_refine_actions(self):
        """The tolerance at the end of the buttons' row, or below them on the right where the row is too narrow
        for both (a German window of 620 px)."""
        actions, row, line = self.refine_actions, self.refine_tolerance_row, self.refine_line
        if not actions.winfo_exists():
            return
        need = self._split_refine_buttons(actions.winfo_width()) + row.winfo_reqwidth() + self.px(12)
        wide = actions.winfo_width() <= 1 or actions.winfo_width() >= need
        if wide == self.refine_wide:
            return
        self.refine_wide = wide
        row.pack_forget()
        line.pack_forget()
        if wide:
            row.pack(side="right", anchor="n", pady=(self.px(3), 0))
            line.pack(side="left", fill="x", expand=True)
        else:
            line.pack(side="top", fill="x")
            row.pack(side="top", anchor="e", pady=(self.px(2), 0))

    def _split_refine_buttons(self, room):
        """The buttons in as many lines as `room` asks for (27.12.2026: a window drawn narrow cut "Weitere Filter"
        off); how wide they are in one."""
        gap, lines, taken, whole = self.px(self.REFINE_GAP), [[]], 0, 0
        for key in self.refine_shown:
            width = self.refine_pills[key].winfo_reqwidth() + gap
            whole += width
            if lines[-1] and room > 1 and taken + width - gap > room:
                lines.append([])
                taken = 0
            lines[-1].append(key)
            taken += width
        if lines != self.refine_split:
            self.refine_split = lines
            for line in self.refine_lines:
                line.pack_forget()
            for pill in self.refine_pills.values():
                pill.pack_forget()
            for line, keys in zip(self.refine_lines, lines):
                line.pack(side="top", fill="x")
                for key in keys:
                    self.refine_pills[key].pack(in_=line, side="left", padx=(0, gap), pady=(0, self.px(4)))
        return whole

    def _more_filters(self, parent, *, prices=False, tolerance=False):
        """No bar of their own: "Weitere Filter" above the modifiers opens the further filters below them."""
        self.more_bar = tk.Frame(parent, bg=self.panel, height=1)
        self.more_bar.pack(fill="x")
        self.more_toggle = self.more_summary = None
        self.more_parent, self.more_extras, self.more_box = parent, (prices, tolerance), None
        self._show_more_filters(False)

    def _show_more_filters(self, shown):
        self.more_shown = shown
        if shown:
            if self.more_box is None:
                self.more_box = tk.Frame(self.more_parent, bg=self.panel)
                self._fill_more_filters(self.more_box)
            self.more_box.pack(fill="x", after=self.more_bar, pady=(self.px(6), 0))
        elif self.more_box is not None:
            self.more_box.pack_forget()
        # The search line names "Auch verderbte" only while the further filters are folded.
        self._paint_refine_buttons()
        if (fold := getattr(self, "search_fold", None)) is not None:
            fold.refresh()

    def _tolerance_part(self):
        """The search line names the tolerance already ("Toleranz 10 %")."""
        return ""

    def _toggle_slots(self):
        """Free slots open among the modifiers; with none free the button says so and stays."""
        if not any(self._free_slots().values()) and not self.show_empty.get():
            return
        if self.mod_list == "base" or not self.show_empty.get():
            self.show_empty.set(not self.show_empty.get())
        self.show_mods("base")
        self._render_empty_slots()

    def _slots_changed(self):
        self._paint_refine_buttons()

    def _filters_refreshed(self):
        super()._filters_refreshed()
        self._paint_refine_buttons()

    def _toggle_own_base(self):
        """Only listings of the item's own base, or again every base of its archetype."""
        pair = self._base_pair()
        if not pair:
            return
        own = market_own_base(self.listing)
        labels = dict(pair)
        if self._own_base_chosen():
            self.base_choice.set(next(label for key, label in pair if key != own))
        elif own in labels:
            self.base_choice.set(labels[own])

    def _refine_buttons(self):
        """{key: (title, open)} of the buttons the item has: no free slots for a unique, no base button without a
        pair of bases to switch between."""
        buttons = {}
        if not self.listing.unique:
            free = any(self._free_slots().values())
            title = self.text("+ Mod hinzufügen", "+ Add modifier") if free or self.show_empty.get() else \
                self.text("Kein Slot frei", "No open slot")
            buttons["slots"] = (title, free and self.show_empty.get())
        if self._base_pair():
            buttons["base"] = (self.terms("Nur diese Basis", "Nur diese Base", "This base only"),
                               self._own_base_chosen())
        buttons["more"] = (self.text("Weitere Filter", "More filters"), bool(getattr(self, "more_shown", False)))
        return buttons

    def _paint_refine_buttons(self):
        pills = getattr(self, "refine_pills", None)
        if not pills or not pills["more"].winfo_exists():
            return
        buttons = self._refine_buttons()
        for key, (title, opened) in buttons.items():
            pill = pills[key]
            if pill.button.cget("text") != title:
                pill.button.configure(text=title)
            pill.set_tone("fold-button-open" if opened else "fold-button")
        shown = tuple(key for key, *_ in self.REFINE_BUTTONS if key in buttons)
        if shown != self.refine_shown:
            self.refine_shown = shown
            self._fit_refine_actions()
            # Another set of buttons may need the room of the tolerance, once they are laid out.
            self.window.after_idle(self._fit_refine_actions)

    def _corruption_shown(self):
        """"Auch verderbte" stands in the further filters: while they are folded, the search line names it."""
        return super()._corruption_shown() and bool(getattr(self, "more_shown", False))


class _ItemSale(SaleView):
    """What the Verdict and the Well helper's "Verkaufen" share: the free affix one can try, the log of the player's own
    checks and the height the next window opens with."""

    def __init__(self, *args, **options):
        self.upgrades = ()
        super().__init__(*args, **options)

    def _offers_changed(self):
        super()._offers_changed()
        if self.offers and getattr(self, "verdict_text", None) is not None and self.verdict_text.winfo_exists():
            self._watch_height()

    def _sale_changed(self, found):
        self._log_check(found)
        self._draw_craft()
        self._draw_recipes()

    def _search_note(self):
        if not self.smart or not self.smart.scaled:
            return ""
        return self.text("Verteidigung bei 20 % Qualität, wie GGG sie vergleicht",
                         "Defences at 20% quality, as GGG compares them")

    def _log_check(self, found):
        """Keep the Verdict of the player's own search on this computer (poe2_price_log), once per item, search and
        answer; not a free affix being tried, not a what-if, not the Well helper's offers."""
        folder = getattr(getattr(self.app, "market", None), "directory", None)
        if (found is None or self.trial is not None or self.whatif is not None or self.VIEW != "verdict"
                or not isinstance(folder, Path) or not self.raw):
            return
        filters = tuple((controls.modifier.id, controls.minimum.get().strip(), controls.maximum.get().strip())
                        for controls in self.filter_rows if controls.checked.get())
        said = (self.raw, filters, found.level, round(found.low, 3), round(found.high, 3), found.count)
        if said == getattr(self, "_logged", None):
            return
        self._logged = said
        entry = price_log.check_entry(self.raw, league=trade_league_name(self.league.get()),
                                      category=getattr(self.listing, "category", ""),
                                      rarity=getattr(self.listing, "rarity", ""), filters=filters, assessment=found)
        # <data>/website/market is the market's folder; the log sits in <data>.
        Thread(target=price_log.record, args=(folder.parent.parent, entry), daemon=True).start()

    # ---- the height the next check opens with

    def _opening_height(self, height):
        """At least the height of the last Verdict window that showed listings (Fabi, 19.12.2026: the window
        flickered: it opened at its height before the search and grew in four or five steps once listings, reasons
        and the craft card stood, moving up each time as it stays centred). The next check opens at its finished
        size, also after a restart (the settings keep it); a shorter item leaves room below."""
        known = self._known_heights().get(self.VIEW)
        return max(height, known) if isinstance(known, int) else height

    def _known_heights(self):
        prefs = getattr(self.app, "prefs", None)
        stored = prefs.get("item_check_heights") if isinstance(prefs, dict) else None
        return stored if isinstance(stored, dict) else {}

    def _on_destroy(self, event):
        save = getattr(self.app, "save_preferences", None)
        if event.widget is self.window and self.offers and callable(save):
            # Read while the check stood: by now its body is gone.
            heights, height = self._known_heights(), getattr(self, "finished_height", None)
            if height is not None and height > 1 and heights.get(self.VIEW) != height:
                save(item_check_heights={**heights, self.VIEW: height})
        if event.widget is self.window and getattr(self, "height_job", None) is not None:
            # Else Tk runs it after the window is gone: "invalid command name" (second review, 19.12.2026).
            try:
                self.window.after_cancel(self.height_job)
            except tk.TclError:
                pass
            self.height_job = None
        super()._on_destroy(event)

    def _watch_height(self):
        """From the first listings on, keep the height this check needs (_natural_height) as its body or the window
        changes: a fold opened, the craft card drawn, the window resized."""
        if not getattr(self, "height_watched", False):
            self.height_watched = True
            for widget in (self.body, self.canvas):
                widget.bind("<Configure>", lambda _: self._remember_height(), add="+")
        if getattr(self, "height_job", None) is None:
            self.height_job = self.window.after_idle(self._remember_height)

    def _remember_height(self):
        """The tallest check this window showed: items switched in it vary, and the next window opens at the
        tallest, so it does not grow again (measured 19.12.2026: kept the last, smaller item, it grew twice on
        reopening). A later window keeps its own, so the height also shrinks again."""
        self.height_job = None
        if self.offers and self.window.winfo_exists() and (height := self._natural_height()) is not None:
            # The parts behind the three buttons are left out: a check opens with them closed, and with an open one
            # kept every later check opened as tall, with empty room below (Fabi, 21.12.2026).
            height -= self._open_parts()
            self.finished_height = max(height, getattr(self, "finished_height", None) or 0)

    def _open_parts(self):
        """The height of what the player opened by hand."""
        return 0

    # ---- a free affix

    def _craft_rates(self, league):
        """The exchange rates of the listings or the league, with the Abyss bones' prices from Buildschmiede's market
        data in the same unit; None while unknown. The market loads in the background, a first card may lack bones."""
        rates = dict(self.offer_rates or self._exchange_rates(league) or {})
        market = getattr(self.app, "market", None)
        if market is None or not league or not rates.get("Divine Orb"):
            return rates or None
        try:
            state = market.get("Abyss", online=True, league=league)
            abyss = market_exchange_rates(state.snapshot, league)
        except (ValueError, AttributeError):
            abyss = {}
        if abyss.get("Divine Orb"):
            for name, value in abyss.items():
                if isinstance(name, str) and name.endswith(BONE_PARTS):
                    rates.setdefault(name, value / abyss["Divine Orb"] * rates["Divine Orb"])
        return rates

    def _draw_craft(self):
        holder = getattr(self, "craft_holder", None)
        if holder is None or not holder.winfo_exists():
            return
        trial = self.trial
        upgrade = trial.upgrade if trial else (self.upgrades[0] if self.upgrades else None)
        if upgrade is None:
            self._clear_proposal(holder)
            return
        one, many = ("Präfix", "Präfixe") if upgrade.side == "Prefix" else ("Suffix", "Suffixe")
        side = self.text(one, upgrade.side)
        line = upgrade.german if self.language == "de" else upgrade.line
        mod = f"T{upgrade.tier} „{line}“" if self.language != "en" else f"T{upgrade.tier} “{line}”"
        if trial is None:
            free = upgrade.free
            sides = side if free == 1 else self.text(many, f"{upgrade.side}es")
            title = self.text(f"{free} {sides} frei", f"{free} open {sides.lower()}")
            caption = self.text("passenden Mod ausprobieren", "try a fitting modifier")
            gain = self._gain_text(upgrade)
            text = self.text(f"Ein passender Mod in der Stufe deiner übrigen Mods: {mod} ({upgrade.values}){gain}.",
                             f"A fitting modifier at the tier of your other modifiers: {mod} ({upgrade.values})"
                             f"{gain}.")
            # What a night run saw such a modifier add on the class (rule 9), never a guess.
            if getattr(upgrade, "evidence", None) is not None:
                text += " " + upgrade.evidence.text(self.language)
                # And how likely the crafting bench's weights make it with an Exalted Orb, and an Abyss bone the Well
                # of Souls offer one (Fabi, 19.12.2026): each its own paragraph, one way of crafting each.
                rates = self._craft_rates(trade_league_name(self.league.get()))
                # Both weigh the crafting bench's pools (~20 ms together) and change with the item and the rates,
                # not with the listings: worked out once, not on every answer (Phase 2, 19.12.2026).
                key = (upgrade.raw, upgrade.line, self.language, repr(sorted((rates or {}).items())))
                cached = getattr(self, "craft_cache", None)
                if cached is None or cached[0] != key:
                    cached = self.craft_cache = (key, (slam_text(self.listing, upgrade, self.language, rates),
                                                       desecrate_text(self.listing, upgrade, self.language, rates)))
                text = "\n".join(filter(None, (text, *cached[1])))
            button = (self.text("Passenden Mod einsetzen und nachsehen", "Insert a fitting modifier and check"),
                      self._try_upgrade)
        else:
            title, caption = self.text(f"Probe mit {side}", f"Trial with {side.lower()}"), ""
            text = self._trial_text(trial)
            button = (self.text("Zurück zum Original", "Back to the original"), self._back_to_original)
        self._draw_proposal(holder, title, caption, text.split("\n"), (button,))

    def _draw_proposal(self, holder, title, caption, paragraphs, buttons, *, color=None):
        """A way to make more of the item, as a card in `holder`: its `title`, the paragraphs, what one can press."""
        # Every answer redraws the Verdict; the card only when it says something else (Phase 2, 19.12.2026: its
        # frame and images cost ~12 ms each time).
        drawn = title, tuple(paragraphs), tuple(label for label, _command in buttons)
        if drawn == getattr(holder, "drawn", None):
            return
        holder.drawn = drawn
        for child in holder.winfo_children():
            child.destroy()
        px = self.px
        card = RoundCard(holder, self.looks, fill=self.tile, ground=self.panel, padx=14, pady=11)
        card.pack(fill="x", pady=(px(12), 0))
        self._label(card.body, title.upper(), color=color or self.colors.muted, points=self.SMALL,
                    bold=True).pack(fill="x")
        self._proposal_text(card.body, paragraphs, buttons)

    def _proposal_text(self, body, paragraphs, buttons):
        px, ground = self.px, body.cget("bg")
        for index, paragraph in enumerate(paragraphs):
            # In the term look of the verdict's sentence: a price such as "1,5–2 Divine" as its number with the
            # currency's picture instead of its name (Fabi, 20.12.2026).
            label = prose_label(body, self.app, self.language, text=paragraph, bg=ground, fg=self.colors.text,
                                font=(self.family, self.pt(self.BODY)))
            label.pack(fill="x", pady=(px(3 if index == 0 else 6), 0))
            self._wrap(label)
        row = FlowRow(body, bg=ground, gap=px(6))
        row.pack(fill="x", pady=(px(8), 0))
        for label, command in buttons:
            # Later: the card is drawn anew with the changed item.
            Pill(row, label, lambda command=command: self.window.after_idle(command), looks=self.looks, tone="card",
                 size=self.SMALL, padx=10, pady=3, ground=ground)
        row.reflow()

    def _clear_proposal(self, holder):
        holder.drawn = None
        for child in holder.winfo_children():
            child.destroy()
        holder.configure(height=1)

    def _gain_text(self, upgrade):
        parts = []
        for key, before, after in upgrade.changes:
            name = TOTAL_NAMES[key][self.language != "de"]
            parts.append(self.text(f"etwa {self._number(after)} {name} statt {self._number(before)}",
                                   f"about {self._number(after)} {name} instead of {self._number(before)}"))
        return f", {', '.join(parts)}" if parts else ""

    def _trial_text(self, trial):
        line = trial.upgrade.german if self.language == "de" else trial.upgrade.line
        now, before = self.assessment, trial.original.assessment
        if now is None:
            return self.text(f"Das Item mit „{line}“, so wie es mit dem Mod aussähe.",
                             f"The item with “{line}”, as it would be with the modifier.")
        side = self.text("Ein Präfix" if trial.upgrade.side == "Prefix" else "Ein Suffix",
                         f"An {trial.upgrade.side.lower()}")
        worth = self._range_text(now)
        if before is None:
            return self.text(f"{side} ist frei: Mit „{line}“ könnte das Item etwa {worth} wert sein.",
                             f"{side} is open: with “{line}” the item could be worth about {worth}.")
        return self.text(f"{side} ist frei: Mit „{line}“ könnte das Item etwa {worth} wert sein, statt "
                         f"{self._range_text(before)} heute.",
                         f"{side} is open: with “{line}” the item could be worth about {worth}, instead of "
                         f"{self._range_text(before)} now.")

    def _range_text(self, found):
        """"10–11 Erhabene" or "10 Erhabene bis 2 Chaos": what the item lists for, as the verdict above shows it
        (_show_sale)."""
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        quick, patient = sale_prices(found.low, found.high, found.summary.currency, rates)
        if patient is None:
            return listed_text(quick, self.language)
        if patient[1] == quick[1]:
            return f"{quick[0]}–{listed_text(patient, self.language)}"
        return self.text(f"{listed_text(quick, self.language)} bis {listed_text(patient, self.language)}",
                         f"{listed_text(quick, self.language)} to {listed_text(patient, self.language)}")

    def _try_upgrade(self):
        if not self.upgrades or self.request_job is not None:
            return
        upgrade = self.upgrades[0]
        gear = self._copied_gear(upgrade.raw)
        listing = trade_item(gear) if gear else None
        if listing is None:
            return
        if getattr(self, "unturned", None) is not None:
            self._turn_back()
        original = SimpleNamespace(raw=self.raw, gear=self.gear, listing=self.listing, card=self.card,
                                   offers=list(self.offers), rates=self.offer_rates, cursor=self.next_cursor,
                                   total=self.found_total, at=self.answered_at, left_out=self.left_out,
                                   assessment=self.assessment,
                                   selection=self.selected_modifiers(), tolerance=self._tolerance_now(),
                                   upgrades=self.upgrades, spans=self._row_spans(), found_with=self.found_with,
                                   state=self._search_state())
        self.trial = SimpleNamespace(upgrade=upgrade, original=original)
        self._swap_item(upgrade.raw, gear, listing, original.selection, original.tolerance, original.spans)
        self._search_offers(reason="Probe: freies Affix")

    def _back_to_original(self):
        """The item as it is, with the listings it had: no second request."""
        if self.trial is None:
            return
        original, self.trial = self.trial.original, None
        self.upgrades = original.upgrades
        self.handed, self.mod_list = original.state, original.state.mod_list
        self._swap_item(original.raw, original.gear, original.listing, original.selection, original.tolerance,
                        original.spans)
        self.found_with = original.found_with
        self._name_search()
        if original.offers:
            self._whatif_offers(original)
        else:
            self.offer_rates = original.rates
            self._offers_changed()

    def _swap_item(self, raw, gear, listing, selection, tolerance, spans=None):
        self.listing, self.gear, self.raw = listing, gear, raw
        self.selection = dict(selection)
        self.card = item_card(gear, self.language)
        dropped = self._dropped_now()
        self._render_item()
        self._keep_dropped(dropped)
        self._set_tolerance(tolerance)
        # The rows' own spans as they were, loosened or typed: else the trial searches 5 % where the original
        # searched 20, and back at the original its listings stand beside a 5 the row says (second review).
        for controls in self.filter_rows:
            span = (spans or {}).get(controls.modifier.id)
            if (span is None or span == controls.tolerance.get().strip() or controls.saved_bounds is not None
                    or controls.manual_bounds):
                continue
            controls.updating = True
            controls.tolerance.set(span)
            controls.updating = False
            self._set_bounds(controls)

    def _row_spans(self):
        """Each free row's own span as typed (learned, loosened or by hand; "" for the window's)."""
        return {controls.modifier.id: controls.tolerance.get().strip() for controls in self.filter_rows
                if controls.saved_bounds is None and not controls.manual_bounds}

    def _item_changed(self):
        super()._item_changed()
        # A new item from the game ends a trial.
        self.trial = None


class FoldedSale(_RefineRow, _ItemSale):
    """The sale with its search as chips and the refinement folded behind captions: how the Well of Souls' helper shows
    what the item is worth as it is."""
    FOLD_POINTS, FOLD_NOTE_POINTS = 11, 11
    MOD_CHIP = True

    def _compose_sale(self, parent):
        """The price, what it is, and the free affix below it."""
        super()._compose_sale(parent)
        self.disclaimer = self._label(self.sale_end, self._estimate_note(), points=self.SMALL,
                                      color=mix_color(self.colors.muted, self.verdict_ground, .2))
        self.disclaimer.pack(fill="x", pady=(self.px(10), 0))
        self._wrap(self.disclaimer)
        self.craft_holder = tk.Frame(parent, bg=self.panel)
        self.craft_holder.pack(fill="x")

    def _fold_row(self, parent):
        """A further fold of the card of folds."""
        row = tk.Frame(parent, bg=self.panel)
        row.pack(fill="x")
        self._gap(row, 14)
        return row

    def _search_fold(self, parent):
        """The search as chips, folded under a rule in `parent`; returns its row."""
        row = self._fold_row(parent)
        self.search_fold = _Fold(self, row, ("Suche", "Search"), self._search_summary, self._compose_search,
                                 eager=True, pady=(0, 0))
        return row

    def _search_summary(self):
        """The folded search in a few words: by base, how many values and the tolerance."""
        chosen = sum(controls.checked.get() for controls in self.filter_rows)
        by_base = self._sells_by_base()
        # "Basis" while the own base is searched; every base of the archetype is the usual search and goes unsaid.
        parts = [self.text("Basis", "Base")] if self._own_base_chosen() else []
        if chosen:
            parts.append(self.text(f"{chosen} Werte" if chosen != 1 else "1 Wert",
                                   f"{chosen} values" if chosen != 1 else "1 value"))
            tolerance, sign = self.tolerance.get().strip(), self._way_word()
            # A row's own tolerance (learned at night or set by hand) counts as well: else the summary says 10 %
            # while the reason above says 3 % (screenshot, 19.12.2026).
            numbers = sorted({span for controls in self.filter_rows
                              if controls.checked.get() and (span := self._span_of(controls)) is not None})

            def shown(value):
                # A decimal comma wherever the text is German, hybrid included (second review, 19.12.2026).
                return f"{value:g}".replace(".", ",") if self.language != "en" else f"{value:g}"

            if len(numbers) > 1:
                low, high = shown(numbers[0]), shown(numbers[-1])
                parts.append(self.text(f"Toleranz {sign}{low}–{high} %", f"tolerance {sign}{low}–{high}%"))
            elif numbers:
                parts.append(self.text(f"Toleranz {sign}{shown(numbers[0])} %",
                                       f"tolerance {sign}{shown(numbers[0])}%"))
            elif any(controls.checked.get() and self._span_of(controls) is None for controls in self.filter_rows):
                # Only fixed values: a unique's rolls (Fabi, 21.12.2026) or rows set by hand.
                parts.append(self.text("feste Werte", "fixed values"))
            elif tolerance:
                parts.append(self.text(f"Toleranz {sign}{tolerance} %", f"tolerance {sign}{tolerance}%"))
        elif not by_base:
            parts.append(self.text("nur nach Name", "by name only"))
        return " · ".join(parts)

    def _compose_search(self, search):
        """The search as chips with the tolerance, in the search's fold."""
        px, colors = self.px, self.colors
        self.chip_row = self._chip_field(search, self.panel)
        self.chip_row.pack(fill="x", pady=(px(8), 0))
        head, self.tolerance_entry = self._tolerance_field(search)
        head.pack(fill="x", pady=(px(8), 0))
        self.search_note = self._label(head, self._search_note(), color=colors.muted, points=self.SMALL)
        self.search_note.pack(side="left", padx=(px(14), 0))
        self.chip_hint = self._label(search, self._chip_hint_text(self._sells_by_base()),
                                     color=mix_color(colors.muted, self.panel, .2), points=self.SMALL)
        self.chip_hint.pack(fill="x", pady=(px(5), 0))
        self._wrap(self.chip_hint)

    def _chip_hint_text(self, by_base):
        if self.rolls:
            # Without worse items the padlock adds nothing: the search starts at the own roll either way.
            lock = {NO_WORSE: "", NO_BETTER: self.text("„Keine besseren“ gilt für einen Wurf erst mit offenem Schloss. ",
                                                       "“No better ones” holds for a roll once its padlock is open. "),
                    }.get(self.tolerance_way, self.text("Das Schloss nimmt die Toleranz dazu. ",
                                                        "The padlock adds the tolerance. "))
            return self.text("Ein Unique zählt nach seinen Würfen: Wurf/Bestwert, gesucht fest ab dem eigenen Wurf, "
                             f"ein Höchstwurf genau mit seinem Wert. {lock}Feste Zeilen hat jedes Exemplar, sie "
                             "bleiben aus.",
                             "A unique counts by its rolls: roll/best, searched fixed from the own roll on, a top roll "
                             f"at exactly its value. {lock}Every copy has the fixed lines; they stay out.")
        if by_base:
            return self.text("Normale und magische Items handelt man nach Basis und Gegenstandsstufe. Ein Klick "
                             "nimmt einen Wert in die Suche oder heraus.",
                             "Normal and magic items trade by base and item level. A click takes a value in or out "
                             "of the search.")
        if self._archetype_chosen():
            return self.text("Verglichen wird mit allen Basen derselben Art, bei guten Werten zählt die Basis kaum. Σ "
                             "zählt alle Zeilen des Items, die den Wert geben, das Schloss sucht genau deinen Wert.",
                             "Compared with every base of the same kind: with good values the base hardly matters. "
                             "Σ counts every line of the item that gives the value, the padlock searches your exact "
                             "value.")
        return self.text("Σ zählt alle Zeilen des Items, die den Wert geben. Ein Klick nimmt einen Wert in die Suche "
                         "oder heraus, das Schloss sucht genau deinen Wert.",
                         "Σ counts every line of the item that gives the value. A click takes a value in or out of "
                         "the search, the padlock searches your exact value.")

    def _reveal_filters(self):
        if not self.refine.shown:
            self.refine.show(True)
        if not self.more_shown:
            self._show_more_filters(True)

    def _reveal_mods(self):
        if not self.refine.shown:
            self.refine.show(True)

    def _offers_fold_caption(self):
        count = len(self.offers)
        return self.text(f"{count} Angebote" if count != 1 else "1 Angebot",
                         f"{count} listings" if count != 1 else "1 listing") if count else self.text("Angebote", "Listings")

    def _offers_fold_summary(self):
        summary = self._summary()
        if summary is None:
            return ""
        # "günstigstes 1,5 [Divine]": the currency as its picture behind the number (Fabi, 20.12.2026).
        cheapest, unit = self._shown(summary.amount, summary.currency)
        art = build_icon(self.window, market_unit_art(unit), self.px(18))
        return self.text(f"günstigstes {cheapest} ", f"cheapest {cheapest} "), art


class VerdictView(DetailMixin, _ItemSale):
    """What the item sells for: Verdict picks its own search (poe2_price_verdict), reads the listings without lures, says
    how sure the price is and how to loosen a search that finds too few. Laid out like "Ausführlich", with the price
    between the chips and the modifiers; its card has its height from the start, so the rows and the search button stay
    where they are when the price comes (Fabi, 27.12.2026). The listings and what a free affix would add wait behind one
    line each."""
    VIEW = "verdict"
    PRICE_POINTS, PRICE_ICON, SALE_TILE_PAD = 22, 34, (13, 7)
    LEAST_PRICE = 12
    # The listings stay behind their line: little is added below the search.
    LISTINGS_ROOM = 130
    # A price as long as this has its place beside the tile's word; a longer one is written smaller.
    USUAL_PRICE = "888"
    sale_row = offer_line = loosen_row = below = None
    # Which of the free affix's and the omen's lines are open.
    opened = frozenset()

    # ---- layout

    def _compose(self):
        self.folds, self.pinned = [], False
        if self.trial is None:
            self.upgrades = affix_upgrades(self.listing, self.raw) if self.raw else ()
        self._item_cards(self.form)
        self._reserve_tablet()
        self._say_line(self.form)
        below = self.below = tk.Frame(self.form, bg=self.shell, height=1)
        below.pack(fill="x")
        self.loosen_row = FlowRow(below, bg=self.shell, gap=self.px(6))
        offers = tk.Frame(self.form, bg=self.shell, height=1)
        offers.pack(fill="x")
        self._offers_in_card(offers)
        self.craft_holder = tk.Frame(self.form, bg=self.shell, height=1)
        self.craft_holder.pack(fill="x")
        self.filter_parts.extend((below, self.craft_holder))
        self._footer(trade="PoE2 Trade ↗", crafter="Crafter ↗")
        self._offers_changed()

    def _reserve_tablet(self):
        """A copied tablet's chips below its name (Fabi's choice A, 20.12.2026), their line kept free from the start."""
        upper = self.header_upper
        row = self._tablet_row(upper, lambda row: row.grid(row=2, column=1, columnspan=2, sticky="ew",
                                                           pady=(self.px(6), 0)), small=True)
        if row is not None:
            upper.rowconfigure(2, minsize=self.px(SMALL_TABLET_CHIP["tall"] + 7))

    def _usual_price(self):
        """poe.ninja's price of a unique stands at the right of its name, its rolls stay in view."""
        return self.listing is not None and bool(self.listing.unique)

    def _above_mods(self, parent):
        """The price: two flat tiles in one line, below them a sentence on the listings and how sure the price is."""
        px, colors = self.px, self.colors
        card = self.sale_box = self._strip_card(parent)
        self.filter_parts.append(card)
        self.verdict_ground = self.panel
        self.sale_shown = self.prices_shown = self.sale_look = None
        row = self.sale_row = tk.Frame(card.body, bg=self.panel)
        row.pack(fill="x", pady=(px(2), 0))
        self.sale_quick, self.sale_patient = self._price_tile(row), self._price_tile(row)
        self.price_big, self.price_icon = self.sale_quick.big, self.sale_quick.icon
        row.bind("<Configure>", lambda _event: self._lay_prices(), add="+")
        line = self.verdict_line = tk.Frame(card.body, bg=self.panel)
        line.pack(fill="x", pady=(px(7), 0))
        line.columnconfigure(0, weight=1)
        self.verdict_text = prose_label(line, self.app, self.language, bg=self.panel, fg=colors.text,
                                        font=(self.family, self.pt(self.BODY)))
        self.verdict_text.grid(row=0, column=0, sticky="w")
        self.badge = _TabletChip(line, ground=self.panel, px=px, font=self._look_font, points=self.BODY, tall=26)
        self.badge.grid(row=0, column=1, sticky="e", padx=(px(10), 0))
        for part in (self.badge, self.verdict_text):
            part.bind("<Enter>", lambda _event, part=part: self._sale_reasons(part), add="+")
            part.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        # Its room from the start, or the sentence would break anew once it says how sure the price is.
        for label, color in self.CONFIDENCE.values():
            self.badge.show(self.text(*label), color, info=True)
            line.columnconfigure(1, minsize=max(line.grid_columnconfigure(1)["minsize"],
                                                int(self.badge.cget("width")) + px(10)))
        self.badge.show("", "")
        self.sentences, self.unsaid, self.quiet = (), (), True
        line.bind("<Configure>", lambda _event: self._write_sentences(), add="+")
        self._paint_prices(None)

    def _price_tile(self, parent):
        """A number with its currency's picture at the left, the word for it as a chip at the right."""
        tile = self._sale_tile(parent)
        big, icon, rest, rest_icon = (tk.Label(tile.body, bg=tile.fill, fg=self.colors.text, bd=0, padx=0, pady=0)
                                      for _ in range(4))
        chip = _SaleChip(tile.body, ground=tile.fill, px=self.px, font=self._look_font, points=self.BODY)
        tile.body.columnconfigure(4, weight=1)
        for column, part in enumerate((big, icon, rest, rest_icon)):
            part.grid(row=0, column=column, sticky="w", padx=(self.px(6) if part in (icon, rest_icon) else 0, 0))
        return SimpleNamespace(tile=tile, chip=chip, big=big, icon=icon, rest=rest, rest_icon=rest_icon)

    # ---- the price

    def _price_font(self, points):
        return self.family, self.pt(points), "bold"

    def _lay_prices(self):
        """The two tiles as equal halves; their words stand below the numbers where a narrow window or a large writing
        has no room for both side by side. Decided by the width alone, never by the price."""
        row = self.sale_row
        if row is None or not row.winfo_exists() or row.winfo_width() <= 1:
            return
        px, both, width = self.px, self.sale_patient.tile.winfo_manager() != "", row.winfo_width()
        room = (width - px(SALE_GAP)) // 2 - 2 * px(self.SALE_TILE_PAD[0])
        words = max(measure(self.window, self._look_font(self.BODY, "bold"), word) + 2 * px(10) for word in (
            self.text("Schnell weg", "Sells fast"), self.text("Mit Geduld", "With patience")))
        art = self._icon_room()
        beside = words + px(16) + measure(self.window, self._price_font(self.PRICE_POINTS), self.USUAL_PRICE) + art <= room
        for column in (0, 1):
            row.columnconfigure(column, weight=1, uniform="sale")
        if (beside, both) != self.sale_look:
            self.sale_look = beside, both
            self.sale_quick.tile.grid(row=0, column=0, columnspan=1 if both else 2, sticky="nsew",
                                      padx=(0, px(SALE_GAP) // 2 if both else 0))
            if both:
                self.sale_patient.tile.grid(row=0, column=1, sticky="nsew", padx=(px(SALE_GAP) - px(SALE_GAP) // 2, 0))
            for price in (self.sale_quick, self.sale_patient):
                price.chip.grid(row=0 if beside else 1, column=4 if beside else 0, columnspan=1 if beside else 5,
                                sticky="e" if beside else "w", padx=(px(10) if beside else 0, 0),
                                pady=(0 if beside else px(4), 0))
        self._fit_prices()

    def _icon_room(self):
        """The largest picture of a currency with the gap before it, in pixels."""
        line = linespace(self.window, self._price_font(self.PRICE_POINTS))
        return max(self.px(self.PRICE_ICON), round(line * self.PRICE_ICON_LINE)) + self.px(6)

    def _paint_prices(self, prices):
        """`prices`: None before there are any, else ((word, tone, ends), …) for one tile across or for both; `ends` are
        the (number, currency) of a price or of a range."""
        if self.sale_row is None or not self.sale_row.winfo_exists():
            return
        self.prices_shown = prices
        # Read by the caller of a price: the tile's number and the picture beside it.
        shown = prices or ((self.text("Schnell weg", "Sells fast"), None, ()),
                           (self.text("Mit Geduld", "With patience"), None, ()))
        for tile, (word, tone, _ends) in zip((self.sale_quick, self.sale_patient), shown):
            tile.chip.show(word, tone or self.colors.muted)
        # A label is a little taller than its font's line.
        height = max(self._icon_room() - self.px(6), linespace(self.window, self._price_font(self.PRICE_POINTS))) + 3
        for price in (self.sale_quick, self.sale_patient):
            price.tile.body.rowconfigure(0, minsize=height)
        both = len(shown) > 1
        if both != bool(self.sale_patient.tile.winfo_manager()):
            if both:
                self.sale_patient.tile.grid(row=0, column=1, sticky="nsew")
            else:
                self.sale_patient.tile.grid_remove()
        self._lay_prices()
        if self.sale_look is None:
            self._fit_prices()

    def _fit_prices(self):
        """The numbers as large as their tiles allow: a long one is written smaller, never cut."""
        shown = self.prices_shown or ((None, None, ()), (None, None, ()))
        tiles = (self.sale_quick, self.sale_patient)[:len(shown)]
        width = self.sale_row.winfo_width()
        room = ((width - self.px(SALE_GAP)) // 2 if len(shown) > 1 else width) - 2 * self.px(self.SALE_TILE_PAD[0])
        for points in range(self.PRICE_POINTS, self.LEAST_PRICE - 1, -1):
            font, needed = self._price_font(points), 0
            for tile, (_word, _tone, ends) in zip(tiles, shown):
                for big, icon, end, dash in ((tile.big, tile.icon, ends[:1], ""), (tile.rest, tile.rest_icon, ends[1:],
                                                                                "– ")):
                    big.configure(font=font)
                    if end:
                        self._set_sale_price((big, icon), (f"{dash}{end[0][0]}", end[0][1]))
                        big.configure(fg=self.colors.text)
                    else:
                        big.configure(text="–" if tile.big is big else "", fg=self.colors.muted)
                        icon.configure(image="")
                        icon.image = None
                parts = tile.big, tile.icon, tile.rest, tile.rest_icon
                price = sum(part.winfo_reqwidth() for part in parts) + self.px(12)
                beside = self.sale_look is None or self.sale_look[0]
                needed = max(needed, price + (tile.chip.winfo_reqwidth() + self.px(10) if beside else 0))
            if width <= 1 or needed <= room:
                return

    def _show_price(self, summary, *, icon=None):
        """The price goes into the tiles (_show_answer)."""

    def _show_answer(self, found, said, market, rates):
        self._draw_notice()
        if found is None:
            self.sale_shown = None
            self._paint_prices(None)
            self.badge.show("", "")
            self._say_status("")
            return
        quick, patient = sale_prices(found.low, found.high, found.summary.currency, rates)
        self.sale_shown = quick, patient
        slow = SALE_TONES["patient"]
        if patient is None:
            word = self.text("Einziger Preis", "Only price") if found.count == 1 else self.text("Preis", "Price")
            prices = ((word, slow, (quick,)),)
        elif price_style(self.app) == "sale":
            prices = ((*self._quick_word(found)[:2], (quick,)),
                      (self.text("Mit Geduld", "With patience"), slow, (patient,)))
        else:
            prices = ((self.text("Spanne", "Range"), slow, tuple(sale_range(quick, patient))),)
        self._paint_prices(prices)
        label, color = self.CONFIDENCE[found.level]
        self.badge.show(self.text(*label), color, info=True)
        self._write_sentences(self._answer_sentences(said, market, rates))

    def _answer_sentences(self, said, market, rates):
        # What poe.ninja asks for a unique that is listed far below comes first: its owner must not miss it.
        sentences = super()._answer_sentences(said, market, rates)
        warning = under_market_sentence(market, self.language) if market else None
        return sorted(sentences, key=lambda sentence: sentence != warning)

    def _write_sentences(self, sentences=None, *, quiet=False):
        """As many whole sentences as the line's fixed height holds; the others wait in the badge's tooltip."""
        line = getattr(self, "verdict_line", None)
        if line is None or not line.winfo_exists():
            return
        if sentences is not None:
            self.sentences, self.quiet = tuple(sentences), quiet
        text = self.verdict_text
        width = line.winfo_width()
        room = max(1, width - line.grid_columnconfigure(1)["minsize"]) if width > 1 else 0
        font = self.family, self.pt(self.BODY)
        # Two lines, or as many as the usual sentence needs in a narrow window; measured, never shown.
        usual = self.text("Das günstigste ähnliche Item steht für 88 Währungen, die nächsten ab 88 Währungen.",
                          "The cheapest similar item is listed at 88 orbs, the next ones from 88 orbs.")
        lines = max(2, len(wrap_lines(text, font, usual, room))) if room else 2
        tall = lines * linespace(text, font) + self.px(4)
        line.rowconfigure(0, minsize=max(tall, self.badge.winfo_reqheight()))
        text.configure(wraplength=room, fg=self.colors.muted if self.quiet else self.colors.text)
        shown = []
        for sentence in self.sentences:
            text.configure(text=" ".join((*shown, sentence)))
            if not shown or text.winfo_reqheight() <= tall:
                shown.append(sentence)
        text.configure(text=" ".join(shown))
        self.unsaid = tuple(sentence for sentence in self.sentences if sentence not in shown)

    @property
    def badge_tip(self):
        """How sure the price is and why, as it stands when the mouse comes; None without a price."""
        if self.assessment is None or self.quiet:
            return None
        few, count = "", self.assessment.count
        if self.assessment.level == "unsure":
            few = (self.text("Nur 1 ähnliches Angebot, das reicht nicht für einen sicheren Preis.",
                             "Only 1 similar listing, not enough for a sure price.") if count == 1 else
                   self.text(f"Nur {count} ähnliche Angebote, das reicht nicht für einen sicheren Preis.",
                             f"Only {count} similar listings, not enough for a sure price.") if count < FAIR else
                   self.text(f"Nur {count} ähnliche Angebote, und ihre Preise liegen weit auseinander.",
                             f"Only {count} similar listings, and their prices are far apart."))
        return self.text(*self.CONFIDENCE[self.assessment.level][0]), "\n".join(filter(None, (
            few and f"· {few}", *self.unsaid, *(f"· {reason.text}" for reason in self._reasons(True)),
            self._search_note() and f"· {self._search_note()}.", self.message.cget("text"),
            self._age_note(sentence=True) if self.answered_at is not None else "", self._estimate_note())))

    def _sale_reasons(self, part):
        if (tip := self.badge_tip) is not None:
            self._tip_later(part, tip)

    def _say_status(self, _message):
        """Without listings the sentence only says why no price stands above it; the message itself is below the search."""
        if self.request_job is not None or self.search_starting:
            words = self.text("Der Preis wird gesucht …", "Looking for the price …")
        elif self.none_found:
            words = self.text("Ohne ähnliche Angebote gibt es keinen Preis.", "Without similar listings there is no price.")
        elif self._usual_price() and self.market_quote is not None:
            words = self.text("Oben steht der übliche Preis. Was deine Rolls wert sind, zeigt eine Suche.",
                              "The usual price stands above. A search shows what your rolls are worth.")
        else:
            words = self.text("Der Preis kommt mit der Suche.", "The price comes with the search.")
        self._write_sentences((words,), quiet=True)

    def _fit_badges(self, _event=None):
        """The badge has its place from the start."""

    def _bare_sale(self, _bare):
        """The price keeps its place also without one."""

    # ---- below the search: nothing found, how to compare more

    def _place_none_tile(self):
        tile = NoOffersTile(self, self.below, points=self.NONE_POINTS, small=self.NONE_SMALL)
        # Below the ways to loosen the search: under a long item its foot may be out of sight, they may not.
        tile.pack(fill="x", pady=(0, self.px(8)))
        return tile

    def _draw_none_found(self):
        super()._draw_none_found()
        if self.below is not None and self.below.winfo_exists() and not self.below.pack_slaves():
            self.below.configure(height=1)

    def _draw_notice(self):
        """The ways to compare more listings, each one click and one search at GGG."""
        row = self.loosen_row
        for child in row.winfo_children():
            child.destroy()
        ways = self._loosen_ways()
        if ways is None:
            row.pack_forget()
            if not self.below.pack_slaves():
                self.below.configure(height=1)
            return
        title, hint, choices = ways
        if self.assessment is not None and choices[0].kind not in ("base", "rolls"):
            title = self.text("Mehr Angebote vergleichen", "Compare more listings")
        self._label(row, f"{title}:", color=self.colors.muted)
        for choice in choices:
            words = self._loosen_text(choice, search=False)
            chip = Chip(self, row, lambda choice=choice: self._loosen(choice),
                        tip=(words, hint.removesuffix(":") + "."))
            chip.show((words, self.colors.text, True))
        others = [part for part in self.below.pack_slaves() if part is not row]
        row.pack(fill="x", pady=(0, self.px(8)), **({"before": others[0]} if others else {}))
        row.reflow()

    def _draw_reasons(self, _shown):
        """The reasons stand in the badge's tooltip."""

    # ---- the listings behind one line

    def _offers_in_card(self, parent):
        super()._offers_in_card(parent)
        px = self.px
        line = HeadRow(self.offers_box.body, px, gap=4)
        line.pack(fill="x", before=self.price_box)
        self.offer_open = Chip(self, line, self._fold_listings, fill=self.panel, pad=2)
        self.offer_note = self._label(line, self.text("günstigstes zuerst", "cheapest first"), color=self.colors.muted)
        self.offer_note.configure(cursor="hand2")
        self.offer_note.bind("<Button-1>", lambda _event: self._fold_listings())
        self.offer_line = line
        self._fold_listings(True)

    def _fold_listings(self, folded=None):
        folded = not self.listings_folded if folded is None else folded
        moved = folded != self.listings_folded
        self.listings_folded = folded
        if folded:
            for part in (self.price_box, self.limits, self.status_area):
                part.pack_forget()
        elif not self.price_box.winfo_manager():
            self.price_box.pack(fill="x", pady=(self.px(6), 0))
            self.status_area.pack(fill="x", pady=(self.px(5), 0))
        self._paint_offers_head()
        if moved and self.shown:
            self._fit_to_content()

    def _open_offers(self):
        """A search leaves them as the player had them."""

    def _paint_offers_head(self):
        if self.price_box is None or not self.price_box.winfo_exists():
            return
        if self.price_box.winfo_manager():
            super()._paint_offers_head()
        line = self.offer_line
        if line is None or not line.winfo_exists():
            return
        count = len(self.offers)
        if count:
            caption = self.text(f"{count} Angebote ansehen" if count != 1 else "1 Angebot ansehen",
                                f"See {count} listings" if count != 1 else "See 1 listing")
            self.offer_open.show((caption + (" ▾" if self.listings_folded else " ▴"), self.colors.text, True))
            first = self.price_order.get() == self.text("Günstigste zuerst", "Cheapest first")
            order = (self.text("günstigstes zuerst", "cheapest first") if first else
                     self.text("teuerstes zuerst", "most expensive first"))
            self.offer_note.configure(text=" · ".join(filter(None, (order, self._found_ago()))))
            line.show([self.offer_open, self.offer_note], [])
        else:
            line.show([], [])

    def _has_listings(self):
        """"Keine Angebote gefunden" has its own tile."""
        return bool(self.offers or self.currency and not self.listings_folded)

    def _open_parts(self):
        """Every check opens with its lines closed."""
        parts = [part for part in (self.price_box, self.limits, self.status_area) if part.winfo_manager()]
        parts += [holder.open for holder in (getattr(self, "craft_holder", None), getattr(self, "recipe_holder", None))
                  if holder is not None and holder.winfo_exists() and getattr(holder, "open", None) is not None]
        return sum(part.winfo_reqheight() + self.px(6) for part in parts)

    # ---- a free affix, an Omen of Light

    def _draw_proposal(self, holder, title, caption, paragraphs, buttons, *, color=None):
        """One line, "1 Suffix frei ▾", that opens what the modifier would be worth; open while it is tried."""
        kind = "craft" if holder is self.craft_holder else "recipe"
        tried = self.trial is not None if kind == "craft" else self.whatif is not None
        shown = tried or kind in self.opened
        drawn = title, tuple(paragraphs), tuple(label for label, _command in buttons)
        if (drawn, shown) == (getattr(holder, "drawn", None), getattr(holder, "shown", None)):
            return
        holder.drawn, holder.shown, holder.open = drawn, shown, None
        for child in holder.winfo_children():
            child.destroy()
        px = self.px
        card = RoundCard(holder, self.looks, fill=self.panel, ground=self.shell, padx=12, pady=8)
        card.pack(fill="x", pady=(0, px(8)))

        def turn():
            self.opened = self.opened ^ {kind}
            holder.drawn = None
            self._draw_craft()
            self._draw_recipes()
            self._fit_to_content()

        line = HeadRow(card.body, px, gap=4)
        line.pack(fill="x")
        head = Chip(self, line, None if tried else turn, fill=self.panel, pad=2)
        head.show((title + ("" if tried else " ▴" if shown else " ▾"), color or self.colors.text, True))
        note = self._label(line, caption, color=self.colors.muted)
        if not tried:
            note.configure(cursor="hand2")
            note.bind("<Button-1>", lambda _event: turn())
        line.show([head, note] if caption else [head], [])
        if shown:
            holder.open = tk.Frame(card.body, bg=self.panel)
            holder.open.pack(fill="x")
            self._proposal_text(holder.open, paragraphs, buttons)

    def _item_changed(self):
        super()._item_changed()
        self.opened = frozenset()

    # ---- what the item adds to the chips

    def _chip_specs(self):
        """Beside the usual chips: "Exceptional" with why, each high resistance to check on its own, and the free affix
        being tried."""
        specs = super()._chip_specs()
        own, quiet = [], mix_color(self.colors.text, self.colors.muted, .45)
        if self.trial is not None:
            side = self.trial.upgrade.side
            own.append(("trial", self.text(f"Probe mit {'Präfix' if side == 'Prefix' else 'Suffix'}",
                                           f"Trial with {side.lower()}") + "  ✕", True, None, self._back_to_original,
                        self.text("Ein Klick zeigt wieder das Item, wie es ist.",
                                  "A click shows the item as it is again.")))
        self.exceptional = market_exceptional(self.listing, self.raw or "")
        if self.exceptional:
            own.append(("exceptional", self.terms("Außergewöhnlich", "Exceptional", "Exceptional"), False, quiet,
                        lambda: None, self._exceptional_tip))
        if self.trial is None:
            for high in market_high_resistances(self.listing):
                row = next((controls for controls in self.filter_rows if controls.modifier.id == high.ident), None)
                if high.level == "alone" or row is None:
                    continue
                value = f"{resistance_name(high.part, self.language)} {high.value:f}" + self.text(" %", "%")
                own.append((high.ident, value, row.checked.get(), STATUS_TONES["change"] if high.level == "urge" else quiet,
                            lambda row=row: self._turn_resistance(row), lambda high=high: self._resistance_tip(high)))
        return [*specs[:-1], *own, specs[-1]]

    def _due_rows(self, shown):
        """Also the high resistances the chips put into the search."""
        return super()._due_rows(shown).union(high.ident for high in market_high_resistances(self.listing))

    def _turn_resistance(self, controls):
        """A high resistance as a value of its own in the search, or out of it; the search waits for its button."""
        controls.checked.set(not controls.checked.get())
        self._checked_changed(controls)

    def _exceptional_tip(self):
        """(title, text) of the Exceptional chip's tooltip: what makes the base exceptional and what the search does
        about it, as it stands when the mouse comes."""
        item = self.listing
        if "sockets" in self.exceptional:
            limit = market_socket_limit(item)
            parts = [self.text(f"{item.sockets} Sockel, wo die Basis sonst höchstens {limit} hat.",
                               f"{item.sockets} sockets where the base otherwise has at most {limit}.")]
        else:
            parts = [self.text("So nennt das Spiel eine Basis mit einem Sockel mehr oder mehr Qualität als sonst.",
                               "The game's name for a base with one socket more or more quality than usual.")]
        checked, lower, _ = self.trait_filters["sockets"]
        if checked.get() and lower.get().strip():
            parts.append(self.text(f"Verglichen wird nur mit Angeboten ab {lower.get().strip()} Sockeln.",
                                   f"It compares only with listings with at least {lower.get().strip()} sockets."))
        else:
            parts.append(self.text("Die Sockel stehen nicht in der Suche, der Preis kann zu tief liegen.",
                                   "The sockets are not in the search, the price may be too low."))
        return self.terms("Außergewöhnlich", "Exceptional", "Exceptional"), " ".join(parts)

    def _resistance_tip(self, high):
        name, value = resistance_name(high.part, self.language), f"{high.value:f}"
        return (self.text("Auch einzeln prüfen?", "Check it on its own too?"), self.text(
            f"{name} kommt aus allen Zeilen zusammen auf {value} %. Ein einzelner Widerstand so hoch ist selten, die "
            "Summe aller Elementarwiderstände bewertet ihn zu niedrig. Ein Klick nimmt ihn als eigenen Wert in die "
            "Suche.",
            f"All lines together give {value}% {name}. A single resistance this high is rare, the total of all "
            "elemental resistances undervalues it. A click adds it to the search as a value of its own."))


class _SmallWindow(OwnLines, SaleView):
    """A view that opens beside the mouse instead of in the middle of the screen: the Verdict's price in small, then
    only the cheapest few listings. Quick look and sidebar share head, distances and buttons (Fabi, 25.12.2026)."""
    SHOW_MORE = False
    LEADS = False
    KEEPS_PLACE = False
    BASE_HEIGHT = 0
    # The three buttons at the foot in one row, also as "Angebote suchen" (400 broke them into two, 26.12.2026).
    WIDTH = 420
    SHOWN_OFFERS = 3
    ITEM_ICON, ITEM_POINTS = 46, 14
    SOCKET_ICON, TRAIT_POINTS = 24, 10
    PRICE_POINTS, PRICE_ICON, VERDICT = 20, 28, 11
    NONE_POINTS = 13
    SALE_BOX_PAD, SALE_TILE_PAD = (12, 10), (9, 8)
    SHOWS_REASONS = False

    # Every chip of the search instead of "+ 2 weitere", and the chips that stood in it since the item came.
    all_chips = False
    seen_chips = frozenset()

    def wanted_width(self):
        """WIDTH, and as much more as a larger writing needs: these windows are only as wide as their lines."""
        return round(self.px(self.WIDTH) * max(1, self.writing / self.zoom))

    _usual_width = wanted_width

    def _compose_item(self, parent):
        """The item and what it sells for, the same in every small window."""
        self.change_item.pack_forget()
        self._fit_brand()
        self.body.configure(padx=self.px(10), pady=self.px(10))
        self._item_header(parent, tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        # A tablet's chips under its name and before the price, as in the Verdict (Fabi's choice A, 20.12.2026).
        self._tablet_row(parent, lambda row: row.pack(fill="x", before=self.sale_box), small=True)
        self._compose_sale(parent)

    def _small_title(self, parent, title):
        """The caption of a part, like "VERKAUFEN FÜR" above the price."""
        return self._label(parent, title.upper(), points=self.BODY, bold=True)

    def _compose_searched(self, parent):
        """"Gesucht nach": the search as chips on a tile of its own."""
        px = self.px
        self.all_chips, self.seen_chips = False, set()
        tile = RoundCard(parent, self.looks, fill=self.tile, ground=self.panel, padx=11, pady=8)
        self._small_title(tile.body, self.text("Gesucht nach", "Searched by")).pack(fill="x")
        self.chip_row = self._chip_field(tile.body, self.tile)
        self.chip_row.pack(fill="x", pady=(px(5), 0))
        if self.filter_rows or self._base_pair():
            tile.pack(fill="x", pady=(px(10), 0))
            self.filter_parts.append(tile)

    def _folded_chips(self, chips):
        """What the search takes; the rest waits behind "+ 2 weitere", so the card stays small (26.12.2026). A chip
        taken out of the search keeps its place."""
        self.seen_chips.update(label for label, _, _, chosen, *_ in chips if chosen)
        shown = [chip for chip in chips if chip[0] in self.seen_chips]
        rest = len(chips) - len(shown)
        if not shown or not rest:
            return chips
        title = self.text("Weniger", "Fewer") if self.all_chips else self.text(f"+ {rest} weitere", f"+ {rest} more")
        return [*(chips if self.all_chips else shown), (title, "", None, True, None, self._toggle_chips, None)]

    def _toggle_chips(self):
        self._hide_tip()
        self.all_chips = not self.all_chips
        self._filters_refreshed()
        self._fit_mode()

    def _compose_offers(self, parent):
        self._offer_panel(parent, title="", prices=False, gap=True)
        self.offer_heading = self._small_title(self.status_area, self.text("Passende Angebote", "Matching listings"))

    def _name_offers(self):
        """The listings' caption stands while there are any."""
        heading = getattr(self, "offer_heading", None)
        if heading is None or not heading.winfo_exists():
            return
        if self.offers and not heading.winfo_manager():
            heading.pack(fill="x", before=self.results)
        elif not self.offers and heading.winfo_manager():
            heading.pack_forget()

    def _small_footer(self, *, close=True):
        footer = self._footer(trade="Trade ↗", crafter=False, count=False)
        self._detailed_button(footer, close=close).pack(side="right", padx=(0, self.px(8)))
        self.message.pack_forget()
        return footer

    def _sale_badges(self, top):
        badge = super()._sale_badges(top)
        badge.bind("<Enter>", lambda _: self._tip_later(badge, tip) if (tip := self._sale_tip()) else None, add="+")
        badge.bind("<Leave>", lambda _: self._hide_tip(), add="+")
        return badge

    def _sale_tip(self):
        """(title, text) behind the badge: what the Verdict says around its price and this window has no room for."""
        if self.assessment is None:
            return None
        lines = [self.verdict_text.cget("text"), self.reason_text.cget("text"), self._estimate_note()]
        return self.text(*self.CONFIDENCE[self.assessment.level][0]), "\n".join(filter(None, lines))

    def _sale_changed(self, found):
        """The cheapest listings stand right below the price: the sentence on them only where it warns and no notice
        does, else behind the badge."""
        self._name_offers()
        text = self.verdict_text
        if self.notice.winfo_manager() or found is not None and found.level != "unsure" and not found.outliers:
            text.pack_forget()
        elif not text.winfo_manager() and not self.start_button.winfo_manager():
            text.pack(fill="x", pady=(self.px(6), 0),
                      before=self.notice if self.notice.winfo_manager() else self.sale_end)

    def _unpriced(self):
        """True while neither a price nor the start button has a place in the price line."""
        return not self.offers and self.market_quote is None and not self.start_button.winfo_manager()

    def _show_price(self, summary, *, icon=None):
        super()._show_price(summary, icon=icon)
        if getattr(self, "start_button", None) is not None and self._unpriced():
            # The status below says it; no lone dash above it.
            self.price_row.pack_forget()

    def _status(self, message):
        super()._status(message)
        if not self.offers:
            # The status stands in the price's place, not below it once more.
            self.message.pack_forget()

    def _draw_offer(self, offer, gear, card, status, **_):
        if len(self.offers) <= self.SHOWN_OFFERS:
            TradeDialog._draw_offer(self, offer, gear, card, status, compact=True)

    SHOWS_AT_ONCE = True

    def _search_on_open(self):
        super()._search_on_open()
        if self.start_button.winfo_manager():
            # Without the search's button at the foot, and its row, the card is shorter than it opened.
            self._fit_mode()

    def _place(self, width, height):
        window, px = self.window, self.px
        if self.home is not None:
            # The content in the place of the content it was chosen in, a title bar above it on the screen.
            left, top, right, bottom = self._area_at(self.home) or self._work_area(window)
            top += 0 if window.overrideredirect() else self._frame_insets()[1]
            x, y = self.home
            return max(left, min(x, right - width)), max(top, min(y, bottom - height - px(8)))
        x, y = window.winfo_pointerxy()
        left, top, right, bottom = self._work_area(window)
        native = getattr(self.app, "native", None)
        if native is not None:
            area = native.work_area(point=(x, y))
            if area:
                left, top, right, bottom = area
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(40)), bottom - height - px(8))
        # A mouse the system reports off the screen must not take the notice along (26.12.2026).
        return max(left, min(place_x, right - width)), max(top, place_y)

    def _show(self, owner):
        window, px = self.window, self.px
        width = self.wanted_width()
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        window.update_idletasks()
        self.canvas.configure(height=self.body.winfo_reqheight())
        window.update_idletasks()
        _, top, _, bottom = self._work_area(window)
        height = min(self.content.winfo_reqheight(), max(1, bottom - top - px(52)))
        x, y = self._place(width, height)
        self.centered_at = None
        if self.home is not None:
            # `home` is where the content of the view before stood: placed like a frame, the window went down by its
            # title bar with every switch (36 px a round trip, 26.12.2026).
            self._place_content(x, y, width, height)
        else:
            window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)


class QuickView(_SmallWindow):
    """A small card beside the mouse: the price, chips to choose the modifiers and the cheapest listings."""
    VIEW = "quick"
    AUTO_SEARCH = True

    def _compose(self):
        self.folds = []
        card = self._card(self.form, pady=(0, 0))
        self._compose_item(card.body)
        self._compose_searched(card.body)
        self._compose_offers(card.body)
        self._small_footer()
        self._offers_changed()


class SidebarView(_SmallWindow):
    """A strip at the edge of the screen that keeps the checks of this session: the newest on top."""
    VIEW = "sidebar"
    # The strip stays beside the game while the player plays on.
    CLOSE_ON_LEAVE = False
    # The checks of this session, newest first: (time, name, rarity colour, (price text, currency or None), item
    # text, base). The currency shows as its picture behind the price (Fabi, 20.12.2026).
    # A subclass may keep its own list, such as the tutorial's example.
    history = []

    @property
    def SHOWN_OFFERS(self):
        """The strip has room for more listings than a small card, fewer where the checks before stand below them."""
        return 5 if any(entry[4] != self.raw for entry in self.history) else 8

    def _compose(self):
        self.folds = []
        card = self._card(self.form)
        self._compose_item(card.body)
        self._compose_searched(card.body)
        self._compose_offers(card.body)
        self.history_box = tk.Frame(self.form, bg=self.shell)
        self.history_box.pack(fill="x")
        # The sidebar stays: the detailed view opens as a window of its own.
        self._small_footer(close=False)
        self._offers_changed()
        self._draw_history()

    def _on_destroy(self, event):
        if event.widget is self.window:
            # Closing keeps the last check in the history of the session.
            self._item_changed()
        super()._on_destroy(event)

    def _history_price(self):
        """(text, currency) the history keeps of the check: the prices to list for as they stood above, else the
        market's."""
        if shown := getattr(self, "sale_shown", None):
            quick, patient = shown
            if patient is not None and patient[1] == quick[1]:
                return f"{quick[0]}–{patient[0]}", quick[1]
            return (str(quick[0]) if patient is None else f"{self.text('ab', 'from')} {quick[0]}"), quick[1]
        if self.market_quote is not None:
            quote = self.market_quote[0]
            return price_text(quote.value, self.language, quote.unit), quote.unit
        return self.text("kein Angebot", "no listing"), None

    def _item_changed(self):
        """The item shown so far moves into the history with its price."""
        if not self.listing or not self.raw or self.spare:
            return
        # A unique's title names it and its base: below its name the base alone.
        base = self.card.base if self.listing.unique and self.card and self.card.base else self._item_title()
        entry = (time.time(), self.card.title or base if self.card else base, self._title_color(),
                 self._history_price(), self.raw, base)
        history = [old for old in self.history if old[4] != self.raw]
        self.history[:] = [entry, *history][:HISTORY_LIMIT]

    def _draw_history(self):
        """The checks before this one as tiles like the listings, a click checks the item again."""
        box = getattr(self, "history_box", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        px = self.px
        entries = [entry for entry in self.history if entry[4] != self.raw]
        if not entries:
            # Tk keeps the height of a frame's last packed content.
            box.configure(height=1)
            return
        card = self._card(box, pady=(0, 0)).body
        head = tk.Frame(card, bg=self.panel)
        head.pack(fill="x")
        self._label(head, self.text("FRÜHER GEPRÜFT", "CHECKED BEFORE"), points=self.BODY, bold=True).pack(side="left")
        self.clear_button = ttk.Button(head, text=self.text("Verlauf leeren", "Clear history"),
                                       command=self._clear_history, cursor="hand2", takefocus=False,
                                       style=self.looks.button("card", self.panel, size=9), padding=(px(10), px(3)))
        self.clear_button.pack(side="right")
        name_points, small, points, money = self.OFFER_SMALL
        for when, title, color, price, raw, base in entries:
            row = tk.Frame(card, bg=self.tile, padx=px(11), pady=px(6), cursor="hand2")
            row.pack(fill="x", pady=(px(6), 0))
            round_off(row, px(12))
            row.columnconfigure(0, weight=1)
            name = self._label(row, title, color=color, points=name_points, bold=True)
            name.grid(row=0, column=0, sticky="ew")
            self._wrap(name)
            age = listing_age(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when)), self.language)
            # A rare's name tells two rings apart, its base what it is.
            line = age if base == title else f"{base} · {age}"
            note = self._label(row, line, color=self.colors.muted, points=small)
            note.grid(row=1, column=0, sticky="ew")
            self._wrap(note)
            text, unit = price
            amount = self._label(row, text, points=points if unit else small, bold=bool(unit),
                                 color=None if unit else self.colors.muted)
            if unit and (art := build_icon(row, market_unit_art(unit), px(money))):
                amount.configure(text=f"{text} ", image=art, compound="right")
                amount.image = art
            amount.grid(row=0, column=1, rowspan=2, sticky="e", padx=(px(8), 0))
            for widget in (row, *row.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _, raw=raw: self.load_item_text(raw))

    def _clear_history(self):
        self.history.clear()
        self._draw_history()

    def _show(self, owner):
        window, px = self.window, self.px
        width = self.wanted_width()
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or self._work_area(owner)
        # As tall as what it holds (26.12.2026: most of the strip was empty), at most to the foot of the screen.
        self.strip_room = max(px(300), bottom - top - px(120))
        window.update_idletasks()
        self.canvas.configure(height=self.body.winfo_reqheight())
        window.update_idletasks()
        height = min(self.content.winfo_reqheight(), self.strip_room)
        self.centered_at = None
        window.geometry(f"{width}x{height}+{right - width - px(16)}+{top + px(60)}")
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)

    def _fit_height(self):
        """The strip grows down with its content, never jumps back and never moves; at the foot of the screen its
        content scrolls."""
        self.fit_job = None
        window = self.window
        if self.fitting:
            return
        self._settle()
        if not window.winfo_exists():
            return
        height = min(self.strip_room, window.winfo_height() + self.body.winfo_reqheight() - self.canvas.winfo_height())
        if height > window.winfo_height():
            window.geometry(f"{window.winfo_width()}x{height}")

    def _fit_mode(self):
        if self.fit_job is None:
            self.fit_job = self.window.after_idle(self._fit_height)

    def _refit(self, usual):
        """In its new size it stands at the edge of the screen again, as tall as what it holds."""
        window = self.window
        width = max(self.px(300), self._usual_width() + window.winfo_width() - usual)
        x, y = window_origin(window)
        _, _, right, bottom = self._work_area(window)
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        self._settle()
        self.canvas.configure(height=self.body.winfo_reqheight())
        self._settle()
        self.strip_room = max(self.px(300), bottom - self.px(60) - y)
        place_window(window, min(x + window.winfo_width(), right) - width, y, width,
                     min(self.content.winfo_reqheight(), self.strip_room))


class ToastView(_SmallWindow):
    """A notice beside the mouse: name and how sure the price is, below them the two prices to list for, small. It
    closes by itself."""
    VIEW = "toast"
    WIDTH = 440
    TAKES_FOCUS = False
    LIMIT_NOTE = False
    SHOWS_MODES = False
    # The mouse is on the notice: no countdown starts, also not after the search its resting on the button started.
    mouse_on = mouse_bound = False
    # The widest name in logical pixels: the notice grows with it (notice_size).
    NAME_WIDTH = 300
    PRICE_POINTS, PRICE_ICON, VERDICT = 16, 24, 10
    # As high as "mehr" and the X beside it: the notice stays one low line.
    BADGE = 11
    NONE_POINTS, NONE_SMALL = 11, True
    SALE_TILE_PAD, SALE_INLINE = (9, 6), True

    def _notice_body(self):
        """The bare notice without a header; returns the frame its lines stand in."""
        px, ground = self.px, self.colors.bar
        # A new item in an open notice: the countdown of the previous one stops, the new one starts after its search.
        if getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
        self.timer_job = None
        self.counting = False
        self.window.overrideredirect(True)
        # Round corners like the menus' where the system draws them.
        native = getattr(self.looks, "native", None)
        if native is not None and hasattr(native, "style_popup"):
            native.style_popup(self.window, border=ground)
        self.header.pack_forget()
        self.body.configure(padx=0, pady=0, bg=ground)
        self.form.configure(bg=ground)
        body = tk.Frame(self.form, bg=ground, padx=px(12), pady=px(9))
        body.pack(fill="x")
        self.timer = tk.Canvas(self.form, bg=ground, height=max(2, px(2)), bd=0, highlightthickness=0)
        self.timer.pack(fill="x")
        # The mouse on the notice holds the countdown; leaving it starts it again once the price is there.
        if not self.mouse_bound:
            self.mouse_bound = True
            self.window.bind("<Enter>", lambda _: self._mouse_over(True))
            self.window.bind("<Leave>", lambda _: self._mouse_over(False))
        return body

    def _mouse_over(self, on):
        self.mouse_on = on
        if on:
            self._pause()
        elif self.counting:
            self._countdown()

    def _notice_head(self, body, title, color, more, *, badges=False):
        """The notice's first line: whose it is, what it is about, "mehr" and the X."""
        px, ground = self.px, body.cget("bg")
        head = self.verdict_top = tk.Frame(body, bg=ground)
        head.pack(fill="x")
        # The packer squeezes what it packs last: the buttons go first, so a long name never hides them. The X is
        # large enough to hit, and stands apart from "mehr" (26.12.2026).
        self.toast_close = close = tk.Label(head, bg=ground, cursor="hand2", bd=0, padx=0, pady=0)
        close.image = hud_icon(close, "close", px(14), self.colors.muted)
        close.configure(image=close.image, width=px(28), height=px(28))
        close.pack(side="right", padx=(px(12), 0))
        lit = mix_color(ground, self.colors.text, .12)
        close.bind("<Enter>", lambda _: close.configure(bg=lit))
        close.bind("<Leave>", lambda _: close.configure(bg=ground))
        close.bind("<Button-1>", lambda _: self.window.destroy())
        self.toast_more = button = ttk.Button(head, text=self.text("mehr", "more"), command=more,
                                              style=self.looks.button("card", ground, size=10),
                                              cursor="hand2", padding=(px(9), px(2)))
        button.pack(side="right", padx=(px(8), 0))
        if badges:
            self._sale_badges(head).pack(side="right")
        # The Runbook's icon before the name: the notice over the game names the tool, too (Fabi, 20.12.2026).
        self.toast_mark = mark = tk.Label(head, bg=ground, bd=0)
        mark.image = brand_icon(mark, px(26))
        if mark.image is not None:
            mark.configure(image=mark.image)
            mark.pack(side="left", padx=(0, px(8)))
        name = self.toast_name = self._label(head, color=color, points=11, bold=True)
        name.configure(text=fit(name, name.cget("font"), title, round(px(self.NAME_WIDTH) * max(
            1, self.writing / self.zoom))))
        name.pack(side="left")

    def _compose(self):
        self.folds = []
        px = self.px
        body = self._notice_body()
        # A unique goes by its name alone: with its base "Matsya's Judgement · …" was cut (26.12.2026).
        title = self.card.title if self.listing.unique and self.card and self.card.title else self._item_title()
        self._notice_head(body, title, self._title_color(), self._open_full, badges=True)
        self.toast_count = self._label(self.verdict_top, color=self.colors.muted, points=self.SMALL)
        self.toast_count.pack(side="left", padx=(px(6), px(12)))
        self._sale_parts(body)
        self.verdict_text.configure(wraplength=self.wanted_width() - px(24))
        if self.switched_from is not None:
            self._switched_line(body)
        self.verdict_caption = tk.Label(body)
        # The listings themselves show in the full view.
        hidden = tk.Frame(self.form, bg=body.cget("bg"))
        self._offer_panel(hidden, title="", prices=False)
        self.search_button = ttk.Button(tk.Frame(hidden), command=self._search_offers)
        self._offers_changed()

    def _switched_line(self, body):
        """Chosen in the menu of another view, that window went: the notice says what it is now and leads back."""
        px, ground = self.px, body.cget("bg")
        row = tk.Frame(body, bg=ground)
        row.pack(side="bottom", fill="x", pady=(px(8), 0))
        name = self._view_name(self.switched_from)
        self.toast_back = ttk.Button(row, text=self.text(f"Zurück zu {name}", f"Back to {name}"),
                                     command=lambda: self._pick_view(self.switched_from),
                                     style=self.looks.button("card", ground, size=10), cursor="hand2",
                                     padding=(px(9), px(2)))
        self.toast_back.pack(side="right", padx=(px(12), 0))
        self._label(row, self.text("So zeigt sich der Preis-Check ab jetzt.", "Price checks look like this now."),
                    color=self.colors.muted, points=self.SMALL).pack(side="left")

    def _item_changed(self):
        super()._item_changed()
        self.switched_from = None

    # ---- a text that is no item

    def load_item_text(self, raw):
        gear = self._copied_gear(raw)
        if gear is None or trade_item(gear) is None:
            self._show_unread(raw)
            return
        super().load_item_text(raw)

    def _show_unread(self, raw=""):
        """The key copied something the Runbook does not read as an item (26.12.2026: the notice failed on it): one
        line says so, "mehr" opens the window an item can be pasted into."""
        for name in ("request_job", "auto_job"):
            if (job := getattr(self, name)) is not None:
                self.window.after_cancel(job)
                setattr(self, name, None)
        self._cancel_market()
        self.generation += 1
        self.listing = self.raw = self.card = self.gear = self.found_with = self.market_quote = None
        self.offers.clear()
        self.importbox.pack_forget()
        while self.start:
            self.start.pop().destroy()
        for child in self.form.winfo_children():
            child.destroy()
        self._notice_head(self._notice_body(), self.text("Itemtext nicht erkannt", "Item text not recognized"), None,
                          lambda: self._open_unread(raw))
        self._fit_soon()
        self._countdown()

    def _open_unread(self, raw):
        from poe2_item_actions_ui import open_trade_dialog

        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        self.window.destroy()
        return open_trade_dialog(parent, theme, language, px, app, item_text=raw or None, view=FULL_VIEW)

    def _draw_offer(self, offer, gear, card, status, **_):
        """The notice names only the price; the full view lists the offers."""

    def _place_none_tile(self):
        tile = NoOffersTile(self, self.verdict_top.master, points=self.NONE_POINTS, small=self.NONE_SMALL)
        tile.pack(fill="x", pady=(self.px(7), 0), after=self.verdict_top)
        return tile

    def _bare_sale(self, bare):
        """The head stays: it names the item; _arrange sees to the rest."""

    def _draw_notice(self):
        """No room for the ways to loosen the search: "mehr" opens them."""

    def _show_price(self, summary, *, icon=None):
        super()._show_price(summary, icon=icon)
        # The caption at the left of the tile names the price: no words behind it.
        self.price_note.configure(text="")
        self._arrange()

    def _arrange(self):
        """Either the price or, while there is none, what the search is at: never both, and no empty line."""
        text = getattr(self, "verdict_text", None)
        if text is None or not text.winfo_exists():
            return
        self.offers_from.pack_forget()
        if not self._unpriced() or self.none_found and not text.cget("text"):
            text.pack_forget()
        elif not text.winfo_manager():
            text.pack(fill="x", pady=(self.px(6), self.px(2)), after=self.none_tile or self.verdict_top)
        self.price_caption.configure(text=self.text("Verkaufen für", "Sell for") if self.offers
                                     else self._market_note(short=True) if self.market_quote is not None
                                     else self.text("Noch nicht gesucht", "Not searched yet"))
        count = len(self.offers)
        self.toast_count.configure(text="" if not count else self.text(
            f"{count} Angebot{'' if count == 1 else 'e'}", f"{count} listing{'' if count == 1 else 's'}"))
        self._fit_soon()

    def _sale_changed(self, found):
        self._arrange()

    def _market_shown(self):
        # The market price is the result: the notice counts down as after a search.
        self._countdown()

    def _offers_changed(self):
        super()._offers_changed()
        if self.offers:
            self._countdown()

    def _status(self, message):
        super()._status(message)
        self._arrange()
        # A search that ended without listings: the notice names the reason and closes, too. While the search
        # runs its button is disabled; the message a new search starts with is no result either.
        if (not self.offers and (message or self.none_found) and self.searched and message != self._initial_message()
                and str(self.search_button.cget("state")) == "normal"):
            self._countdown()

    def _pause(self):
        if getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
            self.timer_job = None
        if self.timer.winfo_exists():
            self.timer.delete("all")

    def _countdown(self, started=None):
        """A line that shrinks over TOAST_SECONDS, longer right after the view was chosen (SWITCHED_SECONDS); the
        mouse on the notice holds it."""
        if not self.timer.winfo_exists():
            return
        if started is None:
            self._pause()
            self.counting = True
            if self.mouse_on:
                return
            started = time.monotonic()
        left = 1 - (time.monotonic() - started) / (TOAST_SECONDS if self.switched_from is None else SWITCHED_SECONDS)
        if left <= 0:
            self.window.destroy()
            return
        width = max(1, self.timer.winfo_width())
        self.timer.delete("all")
        self.timer.create_rectangle(0, 0, width * left, self.timer.winfo_height(), fill=self.colors.muted, width=0)
        self.timer_job = self.window.after(50, lambda: self._countdown(started))

    def _on_destroy(self, event):
        if event.widget is self.window and getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
            self.timer_job = None
        super()._on_destroy(event)

    def notice_size(self):
        """(width, height) of the notice with what it shows now: as wide as its two lines need, never narrower than
        WIDTH, so a price or a message in place of the other moves nothing."""
        self._settle()
        needs = [self.wanted_width(), self.form.winfo_reqwidth()]
        row = getattr(self, "sale_row", None)
        if row is not None and row.winfo_exists() and row.winfo_manager():
            # Equal halves need twice the wider tile.
            needs.append(2 * max(map(self._tile_width, (self.sale_quick, self.sale_patient))) + self.px(SALE_GAP + 24))
        width = max(needs)
        self.canvas.itemconfigure(self.contents, width=width)
        self._settle()
        height = self.form.winfo_reqheight()
        self.canvas.configure(height=height, width=width)
        return width, height

    def _show(self, owner):
        window = self.window
        if self.listing is None:
            self._show_unread()
        width, height = self.notice_size()
        x, y = self._place(width, height)
        self.centered_at = None
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.attributes("-topmost", True)
        window.deiconify()

    def restyle(self):
        # A text that is no item: the notice on it goes in a few seconds.
        if self.listing is not None:
            super().restyle()

    def _refit(self, usual):
        self._fit_height()

    def _fit_soon(self):
        if self.fit_job is None and self.window.winfo_ismapped():
            self.fit_job = self.window.after_idle(self._fit_height)

    def _fit_height(self):
        """The open notice takes the size of what it shows, in place and on its screen."""
        self.fit_job = None
        if self.fitting or not self.window.winfo_exists():
            return
        window = self.window
        size = self.notice_size()
        if not window.winfo_exists() or size == (window.winfo_width(), window.winfo_height()):
            return
        x, y = window.winfo_x(), window.winfo_y()
        native = getattr(self.app, "native", None)
        left, top, right, bottom = (native.work_area(point=(x, y)) if native is not None else None) \
            or self._work_area(window)
        x, y = max(left, min(x, right - size[0])), max(top, min(y, bottom - size[1]))
        window.geometry(f"{size[0]}x{size[1]}+{x}+{y}")

    def _fit_now(self):
        self._fit_height()


class SsfView(TradeDialog):
    """The item check of SSF mode (Espiroth, L188): the crafting card alone. No price, no search, no league; what the
    price check keeps of them stays out of sight."""
    VIEW = "ssf"
    LEADS = False
    FUNCTION = ("Item-Check", "Item Check", "Item Check")
    WIDTH = TradeDialog.BASE_WIDTH
    MIN_VIEWPORT_HEIGHT = 240
    SSF, SHOWS_MODES, SHOWS_SOURCE, LIMIT_NOTE = True, False, False, False
    REMEMBERS = False
    mode = "craft"

    def _compose(self):
        self.brand.show_detail(False)
        hidden = tk.Frame(self.form, bg=self.panel)
        self._offer_panel(hidden, title="", prices=False)
        self.search_button = ttk.Button(hidden, state="disabled")

    def search_on_open(self, handover=None):
        """Nothing is searched."""


# key: (class, German name, English name, German description, English description), in the order of the options: the
# three shown as pictures there, then the others.
VIEWS = {
    "verdict": (VerdictView, "Verdikt", "Verdict",
                "Der Preis groß oben, ein Satz, wie schnell es weggeht, und welcher freie Affix sich lohnt. "
                "Darunter stehen die Mods wie in Ausführlich, die Angebote klappst du bei Bedarf auf.",
                "The price large at the top, one sentence on how fast it sells, and which open affix pays off. "
                "Below it the modifiers as in Detailed; the listings fold out when you need them."),
    "classic": (DetailView, "Ausführlich", "Detailed",
                "Jeder Mod in einer Zeile mit Min und Max, darunter die Angebote. Klick auf P1 oder S3: Wurf und Tiers.",
                "Every modifier in one line with Min and Max, the listings below. Click P1 or S3: roll and tiers."),
    "toast": (ToastView, "Mini-Hinweis", "Mini notice",
              "Klein neben der Maus: Name, „Schnell weg“ und „Mit Geduld“. Schließt sich nach 4 Sekunden von selbst, "
              "„mehr“ zeigt alle Details.", "Small beside the mouse: name, “Sells fast” and “With patience”. Closes "
              "by itself after 4 seconds, “more” shows every detail."),
    "columns": (ColumnsView, "Zwei Spalten", "Two columns",
                "Wie Ausführlich, nur nebeneinander: Mods links, Angebote rechts. Jede Änderung sucht nach kurzer Pause von selbst neu.",
                "Like Detailed, side by side: modifiers left, listings right. Every change searches again after a short pause."),
    "quick": (QuickView, "Schnellblick", "Quick look",
              "Kleine Karte neben der Maus mit Preis und den günstigsten Angeboten. „Ausführlich“ öffnet alle "
              "Mods und Filter.", "A small card beside the mouse with the price and the cheapest listings. "
              "“Detailed” opens every modifier and filter."),
    "sidebar": (SidebarView, "Seitenleiste", "Sidebar",
                "Bleibt am Bildschirmrand offen und sammelt alle Checks dieser Sitzung mit Preis.",
                "Stays open at the screen edge and keeps every check of this session with its price."),
}
SMALL_VIEWS = {"quick", "sidebar", "toast"}


def view_key(app, view=None):
    key = kept_price_view(view or getattr(app, "prefs", {}).get("item_check_view"))
    return key if key in VIEWS else DEFAULT_VIEW


def view_class(app, view=None, *, small=False, veiled=False, market=False):
    """The class of the chosen view. Without an item copied in game a small view gives way to the full one; an
    item that still hides a desecrated modifier always opens the full one, where its Well of Souls pool shows what
    it can get; an item the market prices know opens the market view, as the other views' filters do nothing for
    it."""
    key = view_key(app, view)
    if veiled or (key in SMALL_VIEWS and not small and not market):
        key = FULL_VIEW
    elif market:
        return MarketView
    return VIEWS[key][0]


def view_choices(language):
    """(key, name, description) of each view for the options."""
    english = language == "en"
    return tuple((key, entry[1 + english], entry[3 + english]) for key, entry in VIEWS.items())


# How the Verdict and the small views show what an item sells for (option "Verkaufspreis", Fabi, 20.12.2026): two prices to list for side by
# side, "Schnell weg" and "Mit Geduld" (variant C), or the old range in the same whole numbers.
PRICE_STYLES = {"sale": ("Zwei Preise", "Two prices"), "range": ("Spanne", "Range")}
DEFAULT_PRICE_STYLE = "sale"


def price_style(app):
    """The chosen way to show the selling price, "sale" or "range"."""
    style = getattr(app, "prefs", {}).get("item_check_price_style")
    return style if style in PRICE_STYLES else DEFAULT_PRICE_STYLE


def tiles_side_by_side(width, needs, gap):
    """True where tiles that need `needs` pixels each fit side by side into `width` pixels as equal columns with
    `gap` between them: each column is as wide as the widest tile needs."""
    return bool(needs) and len(needs) * max(needs) + gap * (len(needs) - 1) <= width
