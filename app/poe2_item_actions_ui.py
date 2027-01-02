"""Clipboard and price-check controls shared by the item cards."""

from collections import Counter
import math
import tkinter as tk
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from threading import Thread
from time import monotonic
from tkinter import font as tkfont, ttk
from types import SimpleNamespace
import webbrowser

from poe2_build_art import build_icon, socket_icon
from poe2_build_import_interface_controls import (PlanLooks, PlanMenu, Pill, RoundCard, SteadyLayout, Switch,
                                                  bind_split, ground_of, photo, surface_grid)
from poe2_build_import_interface_workspace import plan_palette
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITY_HEADER, _display_line, display_lines, item_card, rarity_color, render_item_card
from poe2_hotkeys import display_hotkey, price_key
from poe2_click_beside import ClickBeside, closes_beside
from poe2_hud_icons import hud_icon
from poe2_item_actions import (BASE_LEVEL_CLASSES, BASE_RARITIES, CORRUPTION_STATES, EXACT_SEARCHES_PREF,
                               GEM_RARITY, MOST_COMPLEX, _complexity, _market_number,
                               BOTH_WAYS, DEFAULT_WAY, EXPLICIT_GROUPS, NO_BETTER, NO_WORSE, OPEN_END, TOLERANCE_SIGNS, TOLERANCE_WAYS,
                               TradeFilter, TradeOfferError, WIDE_WAYS, crafter_url, less_is_better, market_lifted,
                               market_opposed, market_own_value, market_row_name, market_shifted,
                               summed_stat, fetch_trade_offers, market_corruption_scope,
                               item_clipboard_text, listing_age, listing_time,
                               market_affix_choices, market_affix_details, market_affix_limits,
                               market_affix_slots,
                               market_alone_resistances, market_default_filters, market_dps_beside,
                               market_dps_choice, market_dps_covers,
                               market_key_rows,
                               market_offered_totals, market_preselected_totals, market_pseudo_totals,
                               market_search_payload,
                               market_summed_filter, market_summed_parts, market_summed_slots, market_total_label, market_weapon_filters, market_map_filters,
                               market_defence_filters, market_defence_covers,
                               market_tier_ladder, market_tier_of, market_trade_bases, market_trade_bounds,
                               market_trade_filters, market_trade_unmatched, market_unmatched_lines,
                               market_base_level, market_exact, market_open_sides, market_exceptional, market_extra_sockets, market_hybrids, market_level_bounds, market_runes, market_sockets, market_trade_url,
                               market_twin, market_twins,
                               item_levels, market_price_lookup, takes_every_modifier, trade_closed, trade_item,
                               trade_league_name, trade_leagues,
                               trade_limit_state, trade_search_rules, warm_trade_tables, TradeOfferPage)
from poe2_language import pair_text, span_text
from poe2_market import (exchange_only, market_art, market_exchange_rates, market_item_key, market_quote, market_unique_key,
                         market_unit_art, not_listed_yet)
from poe2_item_source_ui import SOURCE_ROW, SourceMixin
from poe2_money import money_text, show_money
from poe2_price_modes import ModeMixin
from poe2_price_opening import BACKSTAGE, LeadMixin, spare_of
from poe2_price_start import show_start
from poe2_price_summary import price_text, short_label, unit_label
from poe2_price_switch import ViewSwitchMixin, newest_window
from poe2_price_tip import TipMixin
from poe2_price_whatif_ui import WhatIfMixin
from poe2_pseudo_list import PseudoList, TitleButtons, covered_lines, pseudo_rows, says_more
from poe2_search_memory import memory_of
from poe2_ssf import read as read_craft_card, ssf_mode
from poe2_stack_amounts import stacks
from poe2_stat_words import StatCaption, has_stat_word
from poe2_tier_ladder import TierLadder, bound_value, ladder_number, reachable
from poe2_trade_panel import open_beside, panel_in_front
from poe2_trade_site import trade_site_url
from poe2_overlay_controls import (BRAND_POINTS, BrandTitle, FlowRow, MarginScrollbar, RoundButton, brand_sand,
                                   brand_title, overwrite_on_click, round_off, title_close)
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color, theme_family
from poe2_well_of_souls import in_well_of_souls, veiled_side, veiled_sides, well_pool
from poe2_website_content import TIMEOUT as WEBSITE_TIMEOUT
from plattform import IS_WINDOWS, place_window, window_origin

SAMPLES = tuple((step + .5) / 4 for step in range(4))
# The tolerance a check starts with, in percent of each value. Back to 10 % (Fabi, 21.12.2026): at ±5 % too many
# checks found too few listings and came out unsure. Before (20.12.2026) his Tasalian Focus came out at 4-5 Divine Orbs
# with ±10 %, at 22-25 with its Energy Shield as the minimum; a unique's rolls search the own value anyway
# (_check_rolls). Too few listings at ±10 % offer 20 (poe2_price_verdict.loosen_choices); nothing keeps a typed value
# beyond its window but the item's last search (poe2_search_memory). The same goes for its way (DEFAULT_WAY).
DEFAULT_TOLERANCE = "10"


def _plan_theme(theme):
    """The HUD theme with the surfaces the planner's palette reads; older themes lack some of them."""
    field = getattr(theme, "field_color", theme.control)
    return SimpleNamespace(panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
                           field_color=field, edge=getattr(theme, "edge", field),
                           active=getattr(theme, "active", theme.control), text=theme.text, accent=theme.accent)


def hud_zoom(app):
    """The zoom of the options (80 to 160 %) as a factor; 1 without a HUD."""
    scale = getattr(getattr(getattr(app, "current", None), "layout", None), "scale", 100)
    return scale / 100 if isinstance(scale, (int, float)) and scale > 0 else 1


def check_scale(app):
    """(zoom, writing) of the check as the options have them now: what its distances and its fonts are scaled by. At
    100 % it writes as large as the HUD (Fabi, 28.12.2026: a tenth larger was too much, the slider is there for that)."""
    zoom = hud_zoom(app)
    return zoom, zoom * text_share(app)


def _family(app, *, heading=False):
    """The theme's font, as in the Blueprint planner; without a Runbook the neutral sans-serif font."""
    try:
        return theme_family(app, heading=heading) or "Segoe UI"
    except AttributeError:
        return "Segoe UI"


def _distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


@lru_cache(maxsize=None)
def _tick_cover(size):
    """How much of each pixel the tick of a checked box covers."""
    first, middle, last = ((x * size, y * size) for x, y in ((.27, .52), (.44, .69), (.75, .32)))
    half = max(.75, size * .08)
    return tuple(tuple(sum(min(_distance(x + dx, y + dy, first, middle), _distance(x + dx, y + dy, middle, last)) <= half
                           for dx in SAMPLES for dy in SAMPLES) / 16 for x in range(size)) for y in range(size))


@lru_cache(maxsize=None)
def _dash_cover(size):
    """How much of each pixel the dash in the box of a resting total covers."""
    middle, half = (size // 2 + .5 * (size % 2)), max(1, size * .07)
    return tuple(tuple(sum(_distance(x + dx, y + dy, (size * .31, middle), (size * .69, middle)) <= half
                           for dx in SAMPLES for dy in SAMPLES) / 16 for x in range(size)) for y in range(size))


def _box_photo(master, size, radius, fill, edge, ground, *, tick=None, gap=0, cover=_tick_cover):
    """A rounded check box, ticked in the given colour, with room for its caption on the right; `cover` draws the
    tick."""
    grid = surface_grid(size, size, radius, fill, edge, ground)
    if tick:
        grid = tuple(tuple(mix_color(color, tick, hit) if hit else color for color, hit in zip(row, hits))
                     for row, hits in zip(grid, cover(size)))
    if gap:
        grid = tuple(row + (ground,) * gap for row in grid)
    return photo(master, grid)


class _LeagueMenu(PlanMenu):
    """The league menu in the planner's look; closing it like a tk.Menu."""

    def destroy(self):
        self.unpost()


def at_the_well():
    """True while the game's log puts the player in the Well of Souls."""
    try:
        import server
        return in_well_of_souls(server.get_location_status())
    except Exception:
        return False


def open_trade_dialog(parent, theme, language, px, app=None, *, listing=None, card=None, existing=None,
                      item_text=None, gear=None, view=None, selection=None, handover=None, missed=False, state=None,
                      change=None, asked=False, home=None):
    """_open_trade_dialog, and what it opens for an item from the game stays one from the game: a window it replaces was
    the last price check for a moment, and with that the app forgot to give the game its keyboard back."""
    from_game = getattr(app, "price_from_game", None) is True
    with BACKSTAGE.opening():
        window = _open_trade_dialog(parent, theme, language, px, app, listing=listing, card=card, existing=existing,
                                    item_text=item_text, gear=gear, view=view, selection=selection, handover=handover,
                                    missed=missed, state=state, change=change, asked=asked, home=home)
    if from_game and window is not None and window.winfo_exists():
        app.price_from_game = True
    return window


def _open_trade_dialog(parent, theme, language, px, app, *, listing, card, existing, item_text, gear, view, selection,
                       handover, missed, state, change, asked, home):
    """Open the price check in the view chosen in the options. An item copied in game may open a small view
    (quick look, sidebar, notice); a check without one, or of an item from a card, opens a full window.
    `selection` carries the checked modifiers over from a small view to the full one, `handover` its listings; `state`
    the whole search and how far it has come (ViewSwitchMixin).
    `change`: what the crafting workbench did to the item of `item_text` (poe2_crafting_recheck.Recheck).
    `home`: where the window it follows stood (_spot).
    `asked`: an unidentified unique is none of those its base can be; every unique of the base is searched.
    `missed`: the key in game copied no item ("held": its keys were held for too long, "controller": it was pressed
    after the controller). The window waits empty and says so; an open one still showing the item before makes way for
    it (HotteMaxx, 20.12.2026: at a vendor every press showed the item checked before)."""
    from poe2_price_views import view_class

    # An item that still hides a desecrated modifier opens the detailed window, whatever view the options name for
    # other checks: its Well of Souls pool is where the search is put together, and it does not start by itself
    # (`search_on_open`). The next item opens in the chosen view again.
    veiled = bool(item_text) and any(veiled_side(line) for line in item_text.splitlines())
    copied = TradeDialog._copied_gear(item_text) if item_text and not listing else None
    found = trade_item(copied) if copied else None
    unknown = ()
    if found and not found.unique and found.rarity in ("unique", "relic") and not asked and state is None:
        # An unidentified unique: which one it is decides its price (poe2_price_unknown).
        from poe2_price_unknown import UniqueChoiceView, certain_text, unknown_unique

        unknown, named = unknown_unique(found, item_text), certain_text(found, item_text)
        if named != item_text:
            item_text, copied = named, TradeDialog._copied_gear(named)
            found = trade_item(copied)
    # An item the market prices know opens in the market view, unless a view was asked for by name ("Detailed").
    market = view is None and not veiled and market_item(app, found, item_text)
    kind = view_class(app, view, small=bool(item_text) and not veiled, veiled=veiled, market=market)
    if veiled and view is None and found is not None and at_the_well():
        # At the Well of Souls the item gets the helper made for it: the three offers first (Fabi, 18.12.2026).
        from poe2_well_view import WellView

        kind = WellView
    elif listing is None and ssf_mode(getattr(app, "prefs", None)):
        # Playing without trade: the crafting card alone, whatever the item and the chosen view (Espiroth, L188).
        from poe2_price_views import SsfView

        kind = SsfView
    elif len(unknown) > 1:
        kind = UniqueChoiceView
    guide = getattr(app, "current", None)
    if getattr(guide, "window", None) is not parent.winfo_toplevel():
        guide = None
    active = guide.lookup_dialog if guide else newest_window(existing)
    if active and active.winfo_exists():
        current = getattr(active, "trade_dialog", None)
        # Drawn in the language, the colours or the zoom of before, or still showing the item before the one not copied.
        stale = current is not None and ((current.language, current.theme, current.zoom, current.writing) != (
            language, theme, *check_scale(app)) or missed and (
            current.listing is not None or type(current) is not kind))
        if not stale and not (item_text and current is not None and type(current) is not kind):
            if current is None or current.TAKES_FOCUS:
                active.lift()
                active.focus_force()
            if item_text and current is not None:
                current.back = change
                current.load_item_text(item_text)
            elif missed and current is not None:
                current.copy_missed(missed)
            return active
        # The view changed in the options since this window opened: the next item opens in the new one.
        active.destroy()
    if found and selection is None and handover is None and kind.REMEMBERS and not veiled:
        if (memory := memory_of(app)) is not None:
            every = takes_every_modifier(getattr(app, "prefs", None))
            recalled = memory.item(item_text, every) or change and (memory.checks(item_text, every), None)
        if memory is not None and recalled:
            selection, handover = recalled
    if found:
        # The window shows at once with the item's name; the rest follows in one step (poe2_price_opening).
        card, spare = item_card(copied, language), spare_of(app) if state is None else None
        dialog = spare.take(kind, parent, theme, language, px) if spare is not None else None
        if dialog is None:
            dialog = kind(parent, found, theme, language, px, app, card, guide=guide, gear=copied, checked=True,
                          raw=item_text, selection=selection, state=state, leading=state is None, home=home)
        else:
            dialog.adopt(found, card, guide=guide, gear=copied, raw=item_text, selection=selection, home=home)
        try:
            if not dialog.window.winfo_exists():
                pass  # closed while it opened
            elif state is not None:
                dialog.take_on(state)
            else:
                dialog.back = change
                dialog.search_on_open(handover)
        finally:
            dialog.land()
        return dialog.window
    dialog = kind(parent, listing, theme, language, px, app, card, guide=guide, gear=gear)
    if item_text:
        dialog.load_item_text(item_text)
    elif missed:
        dialog.copy_missed(missed)
    return dialog.window


def market_item(app, listing, raw):
    """True for an item the market prices may know by its name (currency, runes, essences, omens …): the
    price check shows their price instead of searching the Trade."""
    if getattr(app, "market", None) is None:
        return False
    lookup = market_price_lookup(listing, raw)
    return bool(lookup) and market_item_key(*lookup[:2]) is not None


# A rare weapon with prefixes, suffixes and damage lines: checking it reads every table "Item prüfen" needs.
WARM_ITEM = """Item Class: Daggers
Rarity: Rare
Gloom Sliver
Parrying Dagger
--------
Physical Damage: 59-102 (augmented)
Elemental Damage: 22-43 (lightning)
Critical Hit Chance: 6.50%
Attacks per Second: 1.45
--------
Item Level: 79
--------
120% increased Physical Damage
Adds 22 to 43 Lightning Damage
+24% to Cold Resistance
+60 to maximum Life"""
# The game copies in its own language: a German item reads the German stat names and GGG's English stat patterns,
# and its hidden suffix the pool of the Well of Souls (each 0.1 to 0.2 s the first time, 18.12.2026).
WARM_GERMAN_ITEM = """Gegenstandsklasse: Handschuhe
Seltenheit: Selten
Rachefäustlinge
Gebundene Armschienen
--------
Gegenstandsstufe: 24
--------
Fügt Angriffen 6 bis 9 Kälteschaden hinzu
Erhaltet 15 Leben pro getötetem Gegner
Entweihtes Suffix"""
# A unique: its rolls read the catalogue's ranges against GGG's stat texts.
WARM_UNIQUE = """Item Class: Rings
Rarity: Unique
Death Rush
Emerald Ring
--------
Item Level: 79
--------
+123 to Accuracy Rating (implicit)
--------
+90 to Accuracy Rating
+125 to Evasion Rating
Leech 5% of Physical Attack Damage as Life
You gain Onslaught for 4 seconds on Kill"""


def warm_item_check(language, pause=lambda: None):
    """Read the lexicon, the affix database and the trade tables ahead of the first item check, so the first
    copied item opens as fast as the ones after it. Touches no widget: it may run off the Tk thread, and calls
    pause() between its steps (Backstage)."""
    from poe2_item_source import warm_sources
    from poe2_price_verdict import unique_rolls

    pause()
    warm_sources()
    for raw in (WARM_ITEM, WARM_GERMAN_ITEM, WARM_UNIQUE):
        pause()
        gear = TradeDialog._copied_gear(raw)
        pause()
        listing = trade_item(gear) if gear else None
        if not listing:
            continue
        pause()
        # The first crafting card reads the crafting database (0.3 s cold); it stands behind the switch of every check,
        # and its words behind the modifier an Omen of Whittling takes.
        read_craft_card(raw)
        import poe2_ssf_view  # noqa: F401
        item_card(gear, language)
        market_trade_bases(listing, language)
        pause()
        market_default_filters(listing)
        pause()
        market_key_rows(listing)
        market_pseudo_totals(listing)
        for side in ("Prefix", "Suffix"):
            pause()
            market_affix_slots(listing, side)
            market_affix_choices(listing, side, language)
        for side in veiled_sides(listing):
            import poe2_well_tile  # noqa: F401 - its first import, ahead of the first tile

            well_pool(listing, side, language)
        if listing.rarity == "unique":
            unique_rolls(listing)
    pause()
    warm_trade_tables()


def render_item_actions(parent, gear, theme, language, px, app=None, *, card=None, footer=False):
    """Copy and trade for an item. footer=True draws them as the website card's footer: small coloured words."""
    def text(de, en):
        return en if language == "en" else de

    clipboard_text = item_clipboard_text(gear)
    listing = trade_item(gear)
    if not clipboard_text and listing is None:
        return None

    if footer:
        from poe2_item_frame import ACTION_COLORS, CARD

        ground = CARD["footer"]
        actions = FlowRow(parent, bg=ground, gap=px(1))
    else:
        actions = FlowRow(parent, bg=theme.control, gap=px(4))
    field = getattr(theme, "field_color", theme.control)
    active = getattr(theme, "active", theme.control)

    def button(label, command, role="copy"):
        if footer:
            ink = ACTION_COLORS[role]
            return tk.Button(actions, text=label, command=command, bg=ground, fg=ink, bd=0, pady=px(4),
                             activebackground=CARD["hover"], activeforeground=ink, relief="flat",
                             highlightthickness=0, cursor="hand2", padx=px(8),
                             font=(getattr(app, "neutral_family", None) or "TkDefaultFont", -px(12), "bold"))
        return RoundButton(actions, radius=px(13), text=label, command=command, bg=field, fg=theme.text, bd=0,
                           pady=px(3), activebackground=active, activeforeground=theme.text, relief="flat",
                           highlightthickness=1, highlightbackground=field, highlightcolor=theme.accent,
                           cursor="hand2", padx=px(10))

    if clipboard_text:
        copy_label = text("Item kopieren", "Copy item")
        notice = None

        def reset_caption():
            nonlocal notice
            notice = None
            copied.config(text=copy_label)
            actions.reflow()

        def copy():
            nonlocal notice
            try:
                actions.clipboard_clear()
                actions.clipboard_append(clipboard_text)
            except tk.TclError:
                copied.config(text=text("Kopieren fehlgeschlagen", "Copy failed"))
            else:
                copied.config(text=text("Für PoB kopiert", "Copied for PoB"))
            actions.reflow()
            if notice:
                copied.after_cancel(notice)
            notice = copied.after(1400, reset_caption)

        copied = button(copy_label, copy)
        copied.bind("<Destroy>", lambda _: copied.after_cancel(notice) if notice else None)
    if listing and not trade_closed():
        def open_dialog():
            actions.trade_dialog = open_trade_dialog(parent, theme, language, px, app, listing=listing, card=card,
                                                     existing=getattr(actions, "trade_dialog", None), gear=gear)

        button(text("Handel …", "Trade …"), open_dialog, "trade")
    actions.reflow()
    return actions


@dataclass
class _ModifierControls:
    """The search state of one modifier. Its widgets appear only where a view draws the row: the adjust button,
    the Min/Max panel (on its first opening), the lock and a chip."""
    modifier: TradeFilter
    checked: tk.BooleanVar
    minimum: tk.StringVar
    maximum: tk.StringVar
    tolerance: tk.StringVar
    details: ttk.Button | None = None
    inputs: list = field(default_factory=list)
    lock: ttk.Button | None = None
    roll: int | float | None = None
    saved_bounds: tuple[str, str] | None = None
    manual_bounds: bool = False
    updating: bool = False
    side: str = ""
    added: bool = False
    holder: tk.Frame | None = None
    # A pseudo total: the filter ids of the lines it stands in for, and those it unchecked when it was checked.
    covers: tuple[str, ...] = ()
    replaced: tuple = ()
    # Switched off by the player himself: such a total does not rest (DetailRows.rests).
    dropped: bool = False
    # Tier column ("T3", "Impl.", "Σ" …), the pseudo total it shows and whether the roll can be locked.
    tier: object = None
    total: object = None
    bounds: object = None
    tile: object = None
    caption: object = None
    chips: list = field(default_factory=list)
    # "in Σ enthalten" below a line a checked total counts (_mark_covered).
    covered_tag: object = None
    # The group the row stands in (_section_key), and whether that is on the quiet tile below prefixes and suffixes.
    group: str = ""
    quiet: bool = False

    @property
    def counts(self):
        """Filter ids of every line a total, DPS or defence counts, also of one it stands in for only together with
        another total ("Cold and Chaos Resistances")."""
        return tuple(ident for ident, _parts in self.total.counted) if self.total else self.covers

    def takes(self, ident):
        """Whether this row stands in for the line `ident`, alone or with another total (PseudoTotal.takes)."""
        return self.total.takes(ident) if self.total else ident in self.covers
    # The tiers of the modifier on the base and the quiet line below them, in the Min/Max panel (_tier_ladder).
    ladder: object = None
    ladder_note: object = None


def _limit_duration(seconds, language):
    """"8 s", "4:12 Min." / "4:12 min", "5 Std. 12 Min." / "5 h 12 min" for a countdown."""
    seconds = max(0, math.ceil(seconds))
    if seconds < 60:
        return f"{seconds} s"
    if seconds >= 3600:
        hours, minutes = seconds // 3600, seconds % 3600 // 60
        text = f"{hours} " + ("h" if language == "en" else "Std.")
        return text + (f" {minutes} " + ("min" if language == "en" else "Min.") if minutes else "")
    return f"{seconds // 60}:{seconds % 60:02d} " + ("min" if language == "en" else "Min.")


def _limit_window(seconds, language):
    """A window of GGG's limits: "10 s", "5 Min.", "6 Std." / "10 s", "5 min", "6 h"."""
    english = language == "en"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} " + ("h" if english else "Std.")
    if seconds % 60 == 0:
        return f"{seconds // 60} " + ("min" if english else "Min.")
    return f"{seconds} s"


def _sentence(text):
    """Ends the text with a full stop, unless an abbreviation ("5 Min.") already does."""
    return text if text.endswith(".") else text + "."


def _limit_kind(state, language):
    if state.kind == "fetch":
        return "listing fetches" if language == "en" else "Angebotsabrufen"
    return "searches" if language == "en" else "Suchen"


def _limit_usage(state, language):
    """"3 von 4 Suchen in 10 s" as the Runbook counts them, GGG's hits from other tools included."""
    used, window = min(state.used, state.allowed), _limit_window(state.seconds, language)
    if language == "en":
        return f"{used} of {state.allowed} {_limit_kind(state, language)} in {window}"
    return f"{used} von {state.allowed} {_limit_kind(state, language)} in {window}"


class TradeLimitPopup(tk.Toplevel):
    """GGG's trade limit was reached: how long the lock lasts, why, and how to stay clear of it next time. In the
    look of the Runbook's prompts, but neither modal nor taking the keyboard from the game unless the check had it.
    One at a time: a further lockout updates the open one."""
    WIDTH = 470
    current = None

    @classmethod
    def show(cls, dialog, wait=None):
        popup = cls.current
        try:
            alive = popup is not None and popup.winfo_exists()
        except tk.TclError:
            # Its Tk is gone (the Runbook restarted its interface).
            alive = False
        if alive:
            popup.extend(wait)
            popup.lift()
            return popup
        cls.current = popup = cls(dialog, wait)
        return popup

    def __init__(self, dialog, wait=None):
        # Beside the HUD, not the check: a notice that closes by itself does not take the explanation with it.
        super().__init__(dialog.parent)
        self.withdraw()
        self.language, self.px, self.job = dialog.language, dialog.px, None
        colors = self.colors = dialog.colors
        looks = self.looks = PlanLooks.of(self, colors, dialog.family, dialog.looks.scale, zoom=dialog.writing,
                                          heading_family=dialog.heading_family,
                                          native=getattr(dialog.app, "native", None))
        self.deadline = monotonic() + (wait or 0)
        title = self.text("Trade-Limit erreicht", "Trade limit reached")
        self.title(brand_title(title))
        self.configure(bg=colors.shell)
        self.resizable(False, False)
        px, family, heading = self.px, dialog.family, dialog.heading_family
        wrap = px(self.WIDTH - 44)
        bar = tk.Frame(self, bg=colors.bar, padx=px(18), pady=px(12))
        bar.pack(side="bottom", fill="x")
        body = self.body = tk.Frame(self, bg=colors.shell, padx=px(22), pady=px(18))
        body.pack(fill="both", expand=True)

        def label(text, *, color=colors.text, font=(family, dialog.pt(10)), pady=(px(4), 0)):
            widget = tk.Label(body, text=text, bg=colors.shell, fg=color, anchor="w", justify="left",
                              wraplength=wrap, font=font)
            widget.pack(fill="x", pady=pady)
            return widget

        label(title, color=colors.accent, font=(heading, dialog.pt(13), "bold"), pady=0)
        self.countdown = label("", font=(heading, dialog.pt(20), "bold"), pady=(px(8), 0))
        self.detail = label("", color=colors.muted, font=(family, dialog.pt(9)), pady=(px(2), 0))
        label(self.text("WARUM?", "WHY?"), color=colors.muted, font=(family, dialog.pt(10), "bold"), pady=(px(14), 0))
        rules = trade_search_rules()
        label(self.text(
            "Das Limit setzt die Trade-API von GGG, nicht das Runbook. GGG zählt alle Suchen deiner "
            "Internetverbindung, auch die der Trade-Seite im Browser und anderer Preistools, und sperrt bei zu "
            f"vielen schnellen Suchen überall gleich. {_sentence('GGG erlaubt gerade ' + self._rules(rules))} "
            "Das Runbook nutzt dieses Limit wie andere Preistools voll und wartet, sobald GGG ein Zeitfenster "
            "voll zählt, damit keine längere Sperre folgt.",
            "The limit comes from GGG's Trade API, not from the Runbook. GGG counts every search from your "
            "connection, including the trade site in your browser and other price tools, and locks all of them "
            f"alike when searches come too fast. {_sentence('GGG currently allows ' + self._rules(rules))} "
            "Like other price tools, the Runbook uses that limit in full and waits as soon as GGG counts a window "
            "full, so no longer lockout follows."))
        label(self.text("SO VERMEIDEST DU ES", "HOW TO AVOID IT"), color=colors.muted,
              font=(family, dialog.pt(10), "bold"), pady=(px(14), 0))
        for tip in (
                self.text("Items nicht schnell hintereinander prüfen: Zwischen zwei Suchen ein paar Sekunden lassen.",
                          "Don't check items in quick succession: leave a few seconds between two searches."),
                self.terms("Währung, Runen, Essenzen, Omen und Co. brauchen keine Trade-Suche. Der Preis-Check "
                           "zeigt für sie den Marktpreis.",
                           "Currency, Runes, Essences, Omens und Co. brauchen keine Trade-Suche. Der Price Check "
                           "zeigt für sie den Marktpreis.",
                           "Currency, runes, essences, omens and the like need no trade search: the price check "
                           "shows their market price."),
                self.text("Bei Ritual-Belohnungen erst die Marktpreise ansehen und nur die aussichtsreichen Items "
                          "per Trade prüfen.",
                          "For Ritual rewards, look at the market prices first and check only the promising items "
                          "on trade.")):
            label(f"•  {tip}", pady=(px(4), 0))
        Pill(bar, self.text("Verstanden", "Got it"), self.close, looks=looks, tone="primary", size=10,
             padx=14).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())
        self.bind("<Return>", lambda _event: self.close())
        # Gone with its HUD window as well: the next lockout opens a new one.
        self.bind("<Destroy>", self._destroyed, add="+")
        self._tick()
        self.update_idletasks()
        width, height = max(px(self.WIDTH), self.winfo_reqwidth()), self.winfo_reqheight()
        anchor = dialog.window if dialog.window.winfo_exists() and dialog.window.winfo_viewable() else None
        if anchor is not None:
            x = anchor.winfo_rootx() + (anchor.winfo_width() - width) // 2
            y = anchor.winfo_rooty() + max(0, (anchor.winfo_height() - height) // 3)
        else:
            x, y = (self.winfo_screenwidth() - width) // 2, (self.winfo_screenheight() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        # In front of the check and the game, however their windows lie.
        self.attributes("-topmost", True)
        self.deiconify()
        self.lift()
        looks.dress(self)
        if dialog.TAKES_FOCUS:
            self.focus_set()

    def text(self, de, en):
        return pair_text(de, en, self.language)

    def terms(self, de, hybrid, en):
        """German, hybrid (German sentences, English game names) or English."""
        return en if self.language == "en" else hybrid if self.language == "hybrid" else de

    def _rules(self, rules):
        """"5 Suchen in 10 s, 15 in 1 Min. und 30 in 5 Min." from GGG's search limits."""
        what = self.text(" Suchen", " searches")
        parts = [f"{hits}{what if not index else ''} in {_limit_window(seconds, self.language)}"
                 for index, (hits, seconds) in enumerate(rules)]
        if len(parts) > 1:
            return ", ".join(parts[:-1]) + self.text(" und ", " and ") + parts[-1]
        return "".join(parts)

    def _lock_sentence(self, state):
        """What locks: searching or loading listings, and the rule GGG locked or counted full."""
        fetch = state.kind == "fetch"
        what = self.text("das Laden der Angebote", "loading listings") if fetch else self.text("die Suche",
                                                                                               "searching")
        kind, number, seconds = (*state.cause, "", 0, 0)[:3]
        noun = self.text("Abrufe", "fetches") if fetch else self.text("Suchen", "searches")
        rule = f"{number} {noun} in {_limit_window(seconds, self.language)}" if number and seconds else ""
        if kind == "restricted" and rule:
            return _sentence(self.text(f"GGG hat {what} gesperrt, Regel: {rule}",
                                       f"GGG has locked {what}, rule: {rule}"))
        if kind == "full" and rule:
            return _sentence(self.text(f"GGG hat die Regel {rule} voll gezählt. Das Runbook wartet, bis sie wieder "
                                       "frei ist", f"GGG counted the rule {rule} full. The Runbook waits until it "
                                       "clears"))
        if kind == "status":
            return self.text(f"GGG hat {what} abgewiesen (HTTP {number}).", f"GGG refused {what} (HTTP {number}).")
        return self.text(f"GGG hat {what} gesperrt.", f"GGG has locked {what}.")

    def extend(self, wait):
        """A further lockout while the popup is open: count down to whichever ends later."""
        self.deadline = max(self.deadline, monotonic() + (wait or 0))
        if self.job is not None:
            self.after_cancel(self.job)
        self._tick()

    def left(self):
        """Seconds until the next search may go: the lockout GGG named or what the limits count now."""
        state = trade_limit_state()
        return max(0.0, self.deadline - monotonic(), state.wait if state else 0.0)

    def _tick(self):
        self.job = None
        left = self.left()
        state = trade_limit_state()
        detail = []
        if state and state.blocked >= 1:
            detail.append(self._lock_sentence(state))
        if state and state.allowed:
            usage = _limit_usage(state, self.language)
            detail.append(_sentence(self.text(f"Gezählt: {usage}", f"Counted: {usage}")))
        if state and state.others:
            # GGG counts per connection: then the Runbook was not alone (Fabi, 18.12.2026).
            noun = self.text("Abrufe", "fetches") if state.kind == "fetch" else self.text("Suchen", "searches")
            detail.append(self.text(f"GGG hat auch {noun} anderer Programme oder des Browsers auf deiner Verbindung "
                                    "mitgezählt.", f"GGG also counted {noun} of other programs or the browser on your "
                                    "connection."))
        self.detail.configure(text=" ".join(detail))
        if left >= 1:
            duration = _limit_duration(left, self.language)
            self.countdown.configure(text=self.text(f"Nächste Suche in {duration}", f"Next search in {duration}"),
                                     fg=self.colors.text)
            self.job = self.after(500, self._tick)
        else:
            self.countdown.configure(text=self.text("Du kannst wieder suchen.", "You can search again."),
                                     fg=self.colors.accent)

    def close(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        self.destroy()

    def _destroyed(self, event):
        if event.widget is self and TradeLimitPopup.current is self:
            TradeLimitPopup.current = None


class GroupHead(tk.Frame):
    """The heading of a group of modifiers, an arrow before its name: a click anywhere on it folds the group or opens
    it (Fabi, 26.12.2026). Bold and light on both tiles, larger than the rows below it: as small print nobody saw that
    a folded group opens (Fabi, 27.12.2026). Folded, it is one low line that says how many it holds and which, small
    and quiet, cut to its width."""

    def __init__(self, dialog, parent, key, title, main):
        ground, px, colors = parent.cget("bg"), dialog.px, dialog.colors
        super().__init__(parent, bg=ground, cursor="hand2")
        self.dialog, self.key, self.title = dialog, key, title
        self.ground, self.lit = ground, False
        self.points = dialog.HEADING_POINTS if main else dialog.SIDE_HEADING_POINTS
        self.shown, self.full = None, ""
        self.name = dialog._label(self, title, bold=True, points=self.points, color=colors.text)
        self.size = round(tkfont.Font(root=self, font=self.name.cget("font")).metrics("linespace") * .6)
        self.arrow = tk.Label(self, bg=ground, bd=0, padx=0, pady=0)
        # On the quiet tile the name begins where the rows' texts do.
        self.arrow.pack(side="left", padx=(px(2), px(6)))
        self.name.pack(side="left", pady=0 if main else px(1))
        self.line = dialog._label(self, "", points=dialog.SIDE_POINTS, color=colors.muted)
        for widget in (self, self.arrow, self.name, self.line):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _event: dialog._toggle_group(key))
        round_off(self, px(6))
        self.bind("<Enter>", lambda _event: self._light(True), add="+")
        self.bind("<Leave>", self._left, add="+")
        self.bind("<Configure>", lambda event: self._cut(event.width), add="+")

    def retitle(self, title):
        if self.name.cget("text") != title:
            self.name.configure(text=title)

    def _left(self, event):
        # Onto its own name or arrow the pointer has not left the line.
        x, y = event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            self._light(False)

    def _light(self, on):
        """Under the pointer the whole line lights up, as a button does."""
        if on == self.lit:
            return
        self.lit, colors = on, self.dialog.colors
        ground = mix_color(self.ground, colors.text, .09) if on else self.ground
        for widget in (self, self.arrow, self.name, self.line):
            widget.configure(bg=ground)
        self.name.configure(fg=colors.accent if on else colors.text)
        self._draw_arrow()
        self.round_again()

    def _draw_arrow(self):
        colors = self.dialog.colors
        self.arrow.configure(image=self.dialog.looks.triangle(colors.accent if self.lit else colors.text,
                                                              bool(self.shown), self.size))

    def show(self, shown):
        if shown != self.shown:
            self.shown = shown
            self._draw_arrow()
            if shown:
                self.line.pack_forget()
            else:
                self.line.pack(side="left", padx=(self.dialog.px(10), 0))
        self.refresh()

    def refresh(self):
        """What the folded line says: "2 · Armour 563, Evasion 509"."""
        if self.shown is not False:
            return
        dialog = self.dialog
        rows = [controls for controls in dialog.filter_rows if controls.group == self.key]
        chosen = sum(controls.checked.get() for controls in rows)
        count = (dialog.text(f"{chosen} von {len(rows)} gewählt", f"{chosen} of {len(rows)} selected") if chosen
                 else str(len(rows)))
        texts = ", ".join(" / ".join(dialog._row_text(controls.modifier).split("\n")).replace(": ", " ")
                          for controls in rows)
        self.full = f"{count} · {texts}" if rows else ""
        self.line.configure(fg=dialog.colors.text if chosen else dialog.colors.muted)
        self._cut(self.winfo_width())

    def _cut(self, width):
        if self.shown is not False or width <= 1:
            return
        dialog, text = self.dialog, self.full
        room = width - self.name.winfo_reqwidth() - self.arrow.winfo_reqwidth() - dialog.px(2 + 6 + 10 + 6)
        font = tkfont.Font(root=self, font=self.line.cget("font"))
        if font.measure(text) > room:
            low, high = 0, len(text)
            while low < high:
                middle = (low + high + 1) // 2
                low, high = (middle, high) if font.measure(text[:middle].rstrip() + " …") <= room else (low, middle - 1)
            # Whole words, unless not even one fits.
            whole = text[:low] if text[low:low + 1] == " " else text[:low].rpartition(" ")[0] or text[:low]
            text = whole.rstrip(" ,·") + " …" if low else ""
        if self.line.cget("text") != text:
            self.line.configure(text=text)


class NoOffersTile(RoundCard):
    """"Keine Angebote gefunden", large and with a sign, across the listings (Fabi, 26.12.2026: a small grey line below
    poe.ninja's price was missed). Only for a search GGG answered with nothing: a failed or waiting one says so in the
    status line."""
    SIGN, SIGN_GROUND = "#f0a79b", "#4a2320"
    # The same tile where a view's listings fold open.
    twin = None

    def __init__(self, dialog, parent, *, points, small=False):
        ground, px, colors = parent.cget("bg"), dialog.px, dialog.colors
        fill = mix_color(ground, colors.text, .06)
        super().__init__(parent, dialog.looks, fill=fill, edge=fill, ground=ground, padx=10 if small else 14,
                         pady=7 if small else 12)
        body, size = self.body, 28 if small else 40
        body.columnconfigure(1, weight=1)
        sign = tk.Label(body, bg=self.SIGN_GROUND, bd=0, padx=0, pady=0, width=px(size), height=px(size))
        sign.image = hud_icon(sign, "lookup", px(15 if small else 20), self.SIGN)
        sign.configure(image=sign.image)
        sign.grid(row=0, column=0, rowspan=2, padx=(0, px(9 if small else 13)))
        round_off(sign, px(size) // 2)
        self.title = dialog._label(body, dialog.text("Keine Angebote gefunden", "No listings found"), bold=True,
                                   points=points)
        self.title.grid(row=0, column=1, sticky="sew")
        checked = [controls for controls in dialog.filter_rows if controls.checked.get()]
        # A higher tolerance changes nothing about values held by their padlock.
        searched, open_ = bool(checked), any(controls.saved_bounds is None for controls in checked)
        self.hint = dialog._label(
            body, dialog.text("Weniger Mods anhaken oder die Toleranz erhöhen.",
                              "Check fewer modifiers or raise the tolerance.") if open_ else
            dialog.text("Weniger Mods anhaken oder ein Schloss öffnen.",
                        "Check fewer modifiers or open a padlock.") if searched else
            dialog.text("Weniger Filter setzen oder später noch einmal suchen.",
                        "Set fewer filters or search again later."),
            points=9 if small else 10, color=mix_color(colors.muted, colors.text, .35))
        self.hint.grid(row=1, column=1, sticky="new")
        for label in (self.title, self.hint):
            dialog._wrap(label)


class CardFold:
    """A card of the detailed view that folds behind its title, by the same button as "Weitere Filter" (Fabi,
    24.12.2026). `tools` holds what stands beside the title while the card is open, `body` its content; folded, one
    quiet word of `summary` says what it holds. With several `lists` {key: title} the title is a button for each: the
    open one folds the card, another tells `pick` (TitleButtons)."""

    def __init__(self, dialog, card, title, icon, summary, changed=None, *, lists=None, chosen="", pick=None):
        panel = dialog.panel
        self.dialog, self.summary, self.changed, self.pick = dialog, summary, changed, pick
        self.bar = tk.Frame(card, bg=panel)
        self.bar.pack(fill="x")
        self.titles = TitleButtons(dialog, self.bar, lists or {"": title}, chosen if lists else "", self._pressed, icon)
        self.titles.pack(side="left")
        self.tools, self.beside = tk.Frame(card, bg=panel), None
        self.line = dialog._label(self.bar, color=dialog.colors.muted, points=dialog.SMALL)
        self.body = tk.Frame(card, bg=panel)
        self.bar.bind("<Configure>", self._place_tools, add="+")
        self.show(True)

    @property
    def button(self):
        """The button that folds the card: the title, or the list that is open."""
        return self.titles.buttons[self.titles.chosen]

    def _pressed(self, key):
        if key == self.titles.chosen:
            self.toggle()
            return
        if not self.shown:
            self.toggle()
        self.pick(key)

    def choose(self, key):
        """The list that is open now; its tools may be others."""
        self.titles.chosen, self.beside = key, None
        self.titles.paint(self.shown)
        self._place_tools()

    def _place_tools(self, _event=None):
        """Beside the title, or below it where a column or a large writing leaves no room for both."""
        if not self.shown or not self.tools.winfo_exists():
            return
        width, gap = self.bar.winfo_width(), self.dialog.px(12)
        needed = self.titles.winfo_reqwidth() + gap + self.tools.winfo_reqwidth()
        beside = width <= 1 or needed <= width
        if beside == self.beside:
            return
        self.beside = beside
        self.tools.pack_forget()
        if beside:
            self.tools.pack(in_=self.bar, side="right")
        else:
            self.tools.pack(anchor="w", after=self.bar, pady=(self.dialog.px(6), 0))

    def show(self, shown):
        self.shown = shown
        self.titles.paint(shown)
        if shown:
            self.line.pack_forget()
            self.body.pack(fill="x", after=self.bar, pady=(self.dialog.px(4), 0))
            self.beside = None
            self._place_tools()
        else:
            self.tools.pack_forget()
            self.body.pack_forget()
            self.line.pack(side="left", padx=(self.dialog.px(10), 0))
        self.refresh()

    def refresh(self):
        if self.line.winfo_exists():
            self.line.configure(text="" if self.shown else self.summary())

    def toggle(self):
        self.show(not self.shown)
        if self.changed is not None:
            self.changed(self.shown)
        self.dialog._fit_to_content()


class TradeDialog(LeadMixin, ViewSwitchMixin, WhatIfMixin, ModeMixin, SourceMixin, TipMixin):
    """The detailed price check: every modifier with its section, the further filters and the listings below.
    poe2_price_views builds the other views on the same search state. WhatIfMixin changes the item: a modifier
    off, another on, searched as it would be. ModeMixin puts the crafting card in the place of the price."""
    VIEW = "classic"
    LEADS = True
    # The function after the brand (German, hybrid, English); the market view of currency names its own.
    FUNCTION = ("Preis-Check", "Price Check", "Price Check")
    WIDTH = 710
    # Rune sockets and quality beside the item's name.
    SOCKET_ICON, TRAIT_POINTS = 32, 11
    # The socket's ring and its art as parts of SOCKET_ICON.
    SOCKET_RIM, SOCKET_ART = .05, .92
    # The item's picture and name as large as in the Verdict (Fabi, 24.12.2026).
    ITEM_ICON, ITEM_POINTS = 90, 18
    # The footer's buttons and the count of chosen modifiers.
    FOOTER_POINTS = 11
    SMALL, BODY = 10, 11
    # A listing's name, its line of details, its price (points) and the currency's picture (pixels).
    OFFER_SMALL, OFFER_LARGE = (10, 9, 10, 23), (11, 10, 14, 30)
    OFFER_LOOK = OFFER_LARGE
    MIN_VIEWPORT_HEIGHT = 520
    # The size no check goes below, whatever item it shows (Fabi, 24.12.2026: "eine Grundgröße"): the Verdict with
    # its parts closed. A window grows from there and comes back to it; before, each item had a size of its own. Not
    # for a currency with its market price (MarketView, Fabi 26.12.2026).
    BASE_WIDTH, BASE_HEIGHT = 620, 660
    # A small notice over the game takes no keyboard focus away from it.
    TAKES_FOCUS = True
    # Escape and × close the window. A click beside it, back into the game, closes it only with the option "Beim
    # Klick daneben schließen" turned on (off by default since Fabi's wish of 18.12.2026; the option is saved only
    # when switched, so whoever never switched it gets the new default). Only another program taking the focus
    # counts: the Runbook's own dropdowns, menus and windows do not. LEAVE_DELAY lets the focus settle first; for
    # BROWSER_GRACE seconds after "Trade ↗" the window stays.
    CLOSE_ON_LEAVE = True
    LEAVE_DELAY = 200
    # How far the window's content lies inside the frame geometry() places: Windows' border and title bar (8 and 31
    # pixels at 100 %), KWin's title bar. Measured on each shown window, so a new one opens in the middle at once.
    frame_insets = (0, 0)
    BROWSER_GRACE = 4
    # A line above the check while GGG's trade limit is nearly or fully used; the one-line notice has no room.
    LIMIT_NOTE = True
    # Whether an item copied again within minutes shows its last search (poe2_search_memory), and whether the message
    # says how old its listings are.
    REMEMBERS = AGE_AS_STATUS = True
    # The window opens where the player last put it, until they move it elsewhere (Fabi, 24.12.2026). Views with a
    # place of their own, beside the mouse or the Well of Souls, do not.
    KEEPS_PLACE, PLACE_PREF = True, "item_check_place"
    # And as wide as the player last dragged it (Fabi, 27.12.2026), one width for every view, kept as a share of
    # _kept_base, so it follows zoom and writing. The height stays the content's: every item needs another one.
    WIDTH_PREF = "item_check_width"
    # The detailed view leaves the price to the listings (Fabi, 24.12.2026). Of a unique it names poe.ninja's in a small
    # line that says what it is worth (_usual_price; Fabi, the same evening). Currency keeps its rate everywhere: GGG's
    # Trade lists none.
    SHOWS_PRICES = False
    # The examples of the tutorial ask GGG for nothing, its league list included.
    ASKS_LEAGUES = True
    # The mouse resting this long (ms) on a search button searches; the click right after it, within REST_GRACE
    # seconds of the answer, is the same wish and asks nothing again.
    SEARCH_REST, REST_GRACE = 250, 2
    REST_REASON = "Maus auf dem Suchknopf"
    # "Show more listings" below the list; a small view shows only the cheapest few.
    SHOW_MORE = True
    MORE_CAPTION = ("Weitere Filter", "More filters")
    CURRENCIES = (("exalted", "Exalted Orb", "Erhabene Sphäre"),
                  ("divine", "Divine Orb", "Göttliche Sphäre"),
                  ("chaos", "Chaos Orb", "Chaossphäre"),
                  ("annul", "Orb of Annulment", "Sphäre der Annullierung"))
    # Seller status as on the Trade site; Instant Buyout is what most listings use.
    STATUSES = (("securable", "Sofortkauf", "Instant Buyout"),
                ("available", "Sofortkauf & persönlich", "Instant Buyout and In Person"),
                ("onlineleague", "Persönlich (online in Liga)", "In Person (Online in League)"),
                ("online", "Persönlich (online)", "In Person (Online)"),
                ("any", "Beliebig", "Any"))
    LISTED = (("", "Gelistet: jederzeit", "Listed: any time"),
              ("1hour", "Gelistet: letzte Stunde", "Listed: last hour"),
              ("3hours", "Gelistet: letzte 3 Stunden", "Listed: last 3 hours"),
              ("12hours", "Gelistet: letzte 12 Stunden", "Listed: last 12 hours"),
              ("1day", "Gelistet: letzter Tag", "Listed: last day"),
              ("3days", "Gelistet: letzte 3 Tage", "Listed: last 3 days"),
              ("1week", "Gelistet: letzte Woche", "Listed: last week"),
              ("2weeks", "Gelistet: letzte 2 Wochen", "Listed: last 2 weeks"),
              ("1month", "Gelistet: letzter Monat", "Listed: last month"),
              ("2months", "Gelistet: letzte 2 Monate", "Listed: last 2 months"))
    RARITIES = (("normal", "Normal", "Normal"), ("magic", "Magisch", "Magic"), ("rare", "Selten", "Rare"),
                ("unique", "Einzigartig", "Unique"), ("nonunique", "Beliebig", "Any"))
    # The modifiers that make the price stand first, in one light tile (Fabi, 26.12.2026: prefixes and suffixes "gehen
    # so ein bisschen unter in diesen ganzen Feldern"). "loose": the item's own ones whose side nobody can tell.
    # The implicit stands above them, as on the item in the game (Fabi, 27.12.2026).
    MAIN_SECTIONS = (("implicit", "Implizit", "Implicit"), ("Prefix", "Präfixe", "Prefixes"),
                     ("Suffix", "Suffixe", "Suffixes"), ("loose", "Präfix oder Suffix", "Prefix or suffix"))
    # Everything else below them in one quiet tile. The pseudo totals have a list of their own (poe2_pseudo_list).
    SIDE_SECTIONS = (("map", "Wegstein", "Waystone"), ("weapon", "Waffen-DPS", "Weapon DPS"),
                     ("defence", "Verteidigung gesamt", "Total defences"), ("rune", "Runen", "Runes"),
                     ("other", "Weitere Mods", "Other modifiers"))
    # The writing (points) of the rows on both tiles and of the headings: those of the light tile are the largest, a
    # heading on the quiet one is larger than its rows all the same (Fabi, 27.12.2026).
    MAIN_POINTS, SIDE_POINTS = 11, 9
    HEADING_POINTS, SIDE_HEADING_POINTS = 13, 11
    # A search GGG answered without a listing: the size of its words, and the smaller layout of a notice.
    NONE_POINTS, NONE_SMALL = 14, False
    none_tile = None
    # How many listings GGG found for the search shown, None where its answer did not say.
    found_total = None
    # Listings came, but none that can be shown: that is not "Keine Angebote".
    left_out = False
    # The two lists of the modifiers, as in Exiled Exchange 2 (Fabi, 27.12.2026): the totals with what they do not count,
    # and the item's own lines by group. An item without a total has only the second.
    MOD_LISTS = (("pseudo", ("Pseudo", "Pseudo", "Pseudo")), ("base", ("Basis-Item", "Base Item", "Base Item")))
    # The one a check opens with where the item has both; a unique compares by its own rolls.
    FIRST_LIST = "pseudo"
    mod_box = mod_titles = pseudo_list = base_box = empty_switch = None
    # Groups the item check computes from several lines; the others list the item's own lines.
    COMPUTED = ("map", "weapon", "defence", "pseudo")
    # Rune sockets and quality of the item; each range filters once it is turned on or edited.
    TRAITS = (("sockets", "Sockel", "Sockets"), ("quality", "Qualität", "Quality"))
    # Item states as the game prints them; each narrows the search to listings in the same state.
    STATES = (("corrupted", "Verderbt", "Corrupted"), ("twice_corrupted", "Doppelt verderbt", "Twice Corrupted"),
              ("sanctified", "Geheiligt", "Sanctified"), ("fractured_item", "Brüchig", "Fractured"))
    CORRUPTED = "#e04848"
    # The game's colour of fractured modifiers; their tier shows in it.
    FRACTURED = "#e4c782"
    # Where a modifier comes from, as a small tag after its text in its colour (Fabi's choice B, 21.12.2026): the
    # abyss green of desecrated modifiers and the light blue of runes (poe2_price_views.CHIP_COLORS).
    DESECRATED = "#b8d77d"
    RUNE = "#b8daf2"
    # A Min above what the item can roll at its level (_tier_ladder): a warm warning, not the corrupted red.
    LADDER_WARNING = "#e0b48c"
    # Tier column for rows the affix database does not rank.
    TIERS = {"implicit": ("Impl.", "Impl."), "corrupted": ("Verd.", "Corr."), "sanctified": ("Heil.", "Sanct."),
             "pseudo": ("Σ", "Σ")}
    # How long a market price may take to load, and how often the check looks, in ms; then the Trade search runs.
    # The wait outlasts one request to the website (its TIMEOUT): 6 s gave up on a slower answer that was still
    # allowed to come (Sadred, 20.12.2026).
    MARKET_WAIT = (WEBSITE_TIMEOUT + 2) * 1000
    MARKET_POLL = 40
    # A view whose content stands only once its first answer is there (the market view: price and history) keeps
    # its window hidden until then, SHOW_WAIT ms at most: it opens once, complete, instead of changing size on screen
    # several times (Fabi, 18.12.2026: "flackert richtig beim Aufmachen").
    SHOW_WHEN_READY = False
    SHOW_WAIT = 400
    # A small window shows itself as it is built, a full one once Tk is idle.
    SHOWS_AT_ONCE = False
    # The pixels the brand line has (_fit_brand), and the width of the tier column once measured (_tier_room).
    brand_room = 0
    tier_room = None
    # Looks once Tk is idle whether the start button is still in sight (SaleView._scrolled).
    sight_job = None
    show_job = None
    shown = False
    open_width = None
    focus_on_show = None
    # _fit_to_content waits while a block changes several parts (_one_fit) and fits the window once at its end.
    fit_paused = 0
    fit_pending = False

    def __init__(self, parent, listing, theme, language, px, app, card, *, guide=None, gear=None, checked=False,
                 raw=None, selection=None, state=None, spare=False, leading=False, home=None):
        """spare: the empty window alone, hidden, until adopt() brings its item (SpareWindow). leading: the window
        shows with the item's name before the rest is built; whoever says so calls land() at the end."""
        self.listing, self.card, self.spare = listing, card, spare
        # Which groups of modifiers are open ({key: bool}), and what was checked in them when last looked at.
        self.group_shown, self.group_checked = {}, {}
        # The open list of the modifiers (MOD_LISTS), None before the item said which it has.
        self.mod_list = None
        self.pseudo_tab = False
        self.pseudo_seen = set()  # the rows the Pseudo list has shown (PseudoList._wanted)
        self._take_state(state)
        if home is not None:
            self.home = home
        # The copied item text, for a view that hands the item on, and modifiers checked in a previous view.
        self.raw = raw
        self.selection = selection or {}
        # A unique's rolled lines {filter id: Roll} and its search (poe2_price_verdict.unique_selection), None else.
        self.rolls, self.unique_choice = {}, None
        # Enchantments of a corruption: searched without a value (corruption_enchants).
        self.open_enchants = frozenset()
        self.parent, self.guide = parent, guide
        # The item as imported; the website's crafting workbench takes its text.
        self.gear = gear
        self.language, self.app = language, app
        # The zoom of the options scales the whole check, writing and spacing alike (Fabi, 24.12.2026). A view opened
        # from this one takes plain_px and zooms by itself.
        self.plain_px = px
        self._take_scale()
        self._take_theme(theme, _family(app), _family(app, heading=True))
        colors = self.colors
        self.league_job = None
        # The search a copied item starts by itself waits for GGG's league list (`search_on_open`).
        self.open_search_waits = False
        self.request_job = None
        self.fit_job = None
        self.centered_at = None
        self.placed_with, self.frame_fixed = TradeDialog.frame_insets, False
        self.generation = 0
        self.league_touched = False
        self.next_cursor = None
        self.preview = None
        self.preview_card = None
        self.preview_pinned = False
        self.hover_job = None
        self.filter_rows = []
        # (variable, trace) pairs: Tcl holds each trace callback, and with it the whole dialog, until it is removed.
        self.traces = []
        # Every check starts folded: free affixes and further filters open on request, the listings get the room.
        self.show_empty = tk.BooleanVar(parent, value=False)
        self.affix_sections = None
        # The tiles of hidden desecrated modifiers by side (WellTile), and the stats their picks raise (_lift_bounds).
        self.veiled_pools, self.lifted, self.raised = {}, frozenset(), False
        self.offers = []
        self.offer_rates = None
        # (MarketQuote, stack size) of an item the market prices know: shown instead of a search of its own.
        self.market_quote = None
        self.market_job = None
        # The top of the content where the player put the window (centered_at then holds that place), its last known
        # place while they move it, and the wait for the mouse button to come up.
        self.kept_top = self.known_spot = self.place_job = None
        # Whether the player moved the window, and the width they dragged it to, until both are kept; the width it had
        # before the mouse took hold of it, and the scale of its monitor then.
        self.moved, self.dragged_width = False, None
        self.resting_width = self.resting_dpi = None
        # The folding cards of the detailed view (CardFold).
        self.mods_card = self.offers_card = None
        # The listing the mouse rests on before its card shows, and where the mouse stood as the wheel last turned.
        self.hover_card = self.wheel_at = None
        self.wheel_rest = 0  # what a fine wheel turned with Ctrl since the last whole notch (_turn_tolerance)
        # The parts of the view that set up a Trade search (_filter_part), and those a market price standing alone
        # put aside: (widget, how it was placed, its neighbours then).
        self.filter_parts = []
        self.hidden_parts = []
        self.trade_searched = False
        # (league, query) of the listings shown, once their search answered; a view opened for the same item takes
        # them over instead of searching again (Fabi, 18.12.2026: one search per check).
        self.found_with = None
        # When GGG answered the listings shown, for a search of the last minutes; None for a new one.
        self.answered_at = None
        self.limit_box = None
        self.limit_job = None
        self.leave_job = None
        self.had_focus = False
        self.keyboard_away = True  # no focus will tell of a click into the game: the mouse does (ClickBeside)
        self.browser_opened = None
        # The mouse resting on a search button (_search_on_rest), and when a search it started answered.
        self.rest_job, self.rest_spent, self.rest_answered = None, False, None
        self.view_job = None
        # The search this item was last checked with, while load_item_text takes the item over.
        self.recalled = None

        owner = parent.winfo_toplevel()
        window = self.window = tk.Toplevel(parent)
        window.trade_dialog = self
        window.withdraw()
        # The brand first, in the window and in the system's title (Fabi, 20.12.2026: "Buildschmiede Runbook und dann
        # halt ein goldener Punkt dazwischen, Price Check oder Item Check").
        self.function = self._function_name(listing, checked)
        window.title(brand_title(self.function))
        if not spare:
            # A window waiting for its item belongs to nobody: hung on a HUD that hides meanwhile it would hide too.
            self._stand_over(owner)
        window.bind("<Escape>", lambda _: self.close())
        window.protocol("WM_DELETE_WINDOW", self.close)
        # The window's own Destroy, Configure and Map only: Tcl leaves out those of the widgets inside (bind_split).
        bind_split(window, "<Destroy>", self._on_destroy)
        window.bind("<FocusIn>", self._focus_entered, add="+")
        window.bind("<FocusOut>", self._focus_left, add="+")
        window.configure(bg=colors.shell)
        self._take_looks()

        default, pending = self._first_league()
        self.league = tk.StringVar(window, value=default)
        self.league_draft = tk.StringVar(window)

        self._build_shell()
        # Dragging or resizing with the mouse lays the content out once on release.
        self.steady = SteadyLayout(window, self.content, getattr(app, "native", None))
        window.bind("<MouseWheel>", lambda e: self._scroll(e, -1 if e.delta > 0 else 1))
        window.bind("<Button-4>", lambda e: self._scroll(e, -1))
        window.bind("<Button-5>", lambda e: self._scroll(e, 1))
        self._wheel_tolerance(window)
        window.bind("<KeyPress-Alt_L>", self._inspect_hovered, add="+")
        window.bind("<KeyPress-Alt_R>", self._inspect_hovered, add="+")
        bind_split(window, "<Configure>", self._moved_by_hand)
        if not spare:
            self._open(pending, leading, taken=state is not None)

    # Which ground the brand line has: the bar's, or the page's.
    HEAD_GROUND = "bar"

    def _page_colors(self, theme):
        """The surfaces of the window; a view may shift them."""
        return plan_palette(_plan_theme(theme))

    def _stand_over(self, owner):
        if owner.winfo_viewable():
            self.window.transient(owner)
        if self.guide:
            self.window.attributes("-topmost", True)

    def _first_league(self):
        """(the league the check opens with, whether GGG's list is still on its way)."""
        prefs = getattr(self.app, "prefs", {})
        self.previous_league = trade_league_name(prefs.get("item_trade_league"))
        # The first league of GGG's list when the league was saved; a new season puts its own league first.
        self.previous_season = trade_league_name(prefs.get("item_trade_season"))
        self.available, pending = trade_leagues.snapshot(refresh=self.ASKS_LEAGUES and not self.spare)
        season_league = None if pending else self._retire_previous_league()
        item_league = trade_league_name(self.listing.league) if self.listing else None
        return (item_league or self.previous_league or season_league or (self.available or ("Standard",))[0]), pending

    def adopt(self, listing, card, *, guide, gear, raw, selection=None, home=None):
        """The window built ahead (spare) takes the item a check brings, and opens."""
        self.spare, self.home = False, home
        self.listing, self.card, self.gear, self.raw, self.guide = listing, card, gear, raw, guide
        self.selection = selection or {}
        self._stand_over(self.parent.winfo_toplevel())
        default, pending = self._first_league()
        if self.league.get() != default:
            self.league.set(default)
        self._open(pending, leading=True)

    def rehearse(self):
        """The window built ahead goes through a check once, unseen and without a search, and closes: pictures, styles
        and patterns are loaded before the first item (SpareWindow)."""
        try:
            gear = self._copied_gear(WARM_ITEM)
            self.listing, self.card, self.gear = trade_item(gear), item_card(gear, self.language), gear
            self.raw = WARM_ITEM
            self._opening_width(self.parent.winfo_toplevel())
            self._render_item()
            self._fit_to_content()
            self._keep_landing()
        finally:
            self.window.destroy()

    def _open(self, pending, leading, *, taken=False):
        """The item, or an empty window's import, and the window on screen. taken: another view handed its search on."""
        window, app, guide = self.window, self.app, self.guide
        if leading:
            self._lead()
            if not window.winfo_exists():
                return
        if self.listing:
            try:
                self._render_item()
            except Exception:
                if self.lead is not None:
                    window.destroy()  # else the item's name alone would stand there for good
                raise
            focus = self.search_button
        else:
            self._toggle_import()
            focus = self.paste
        if pending:
            self.league_job = window.after(150, self._update_league_choices)
        if self.lead is not None and self.lead_opens:
            pass  # on screen already; land() gives it its height
        elif taken and self.SHOWS_AT_ONCE:
            # Laid out at its width meanwhile; it shows with the listings it takes over (_finish_show).
            self.show_waits = True
            self.canvas.itemconfigure(self.contents, width=max(1, self.wanted_width() - 2))
        else:
            self._show(self.parent.winfo_toplevel())
        if guide:
            guide.track_lookup_dialog(window)
        if self.TAKES_FOCUS:
            # A window not on screen yet takes the focus once it shows (_reveal).
            self.focus_on_show = (focus, bool(guide))
            if self.shown:
                self._take_focus()
        track = getattr(app, "track_price_window", None)
        if callable(track):
            track(window)
        self._limit_tick()

    # ---- the size of writing and distances, and all that is built in it

    def _take_theme(self, theme, family, heading_family):
        """The Blueprint planner's look: its palette, rounded controls and the theme's font."""
        self.theme, self.family, self.heading_family = theme, family, heading_family
        self.colors = colors = self._page_colors(theme)
        self.field, self.active = colors.field, colors.tones["selected"][0]
        # Everything sits on cards; the window itself shows the planner's page colour. A tile on a card (a listing, a
        # hint) is a little lighter than it, without an edge.
        self.panel, self.shell = colors.card, colors.shell
        self.tile = mix_color(colors.card, colors.text, .045)
        # The tile of prefixes and suffixes, a step lighter.
        self.main_tile = mix_color(colors.card, colors.text, .085)

    def _theme_now(self):
        """(theme, family, heading family) as the options have them now, those of the window without a HUD."""
        theme = getattr(getattr(self.app, "current", None), "theme", None) or self.theme
        return theme, _family(self.app), _family(self.app, heading=True)

    def _drawn_as_set(self):
        """Whether the window stands in the size, the theme and the font of the options."""
        return ((self.zoom, self.writing) == check_scale(self.app)
                and (self.theme, self.family, self.heading_family) == self._theme_now())

    def _take_scale(self):
        self.zoom, self.writing = check_scale(self.app)
        plain_px, zoom = self.plain_px, self.zoom
        self.px = plain_px if zoom == 1 else lambda length: plain_px(length * zoom)
        self.tier_room = None

    def _take_looks(self):
        self.looks = PlanLooks.of(self.window, self.colors, self.family,
                                  max(1.0, self.plain_px(100) / 100) * self.zoom, zoom=self.writing,
                                  heading_family=self.heading_family, native=getattr(self.app, "native", None))
        self._styles()

    def _build_shell(self):
        """The brand line, the scrolled body with the places of the item's parts, and the foot: everything in the
        window but the item itself (_render_item)."""
        window, colors, px = self.window, self.colors, self.px
        content = self.content = tk.Frame(window, bg=colors.shell)
        header = self.header = tk.Frame(content, bg=getattr(colors, self.HEAD_GROUND), padx=px(16), pady=px(9))
        header.pack(fill="x")
        self._build_header(header)
        # A narrow view writes the brand smaller or puts the function under it, beside "Item wechseln" as well.
        header.bind("<Configure>", self._fit_brand, add="+")
        self._fit_brand()

        self.actions = tk.Frame(content, bg=colors.bar)
        viewport = self.viewport = tk.Frame(content, bg=colors.shell)
        viewport.pack(fill="both", expand=True)
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewport, bg=colors.shell, width=1, height=1, bd=0, highlightthickness=0,
                                yscrollincrement=px(18))
        self.canvas.grid(sticky="nsew")
        # Over the margin: beside the content it made the price 10 px narrower than the crafting card (22.12.2026).
        self.scrollbar = self._make_scrollbar(viewport, orient="vertical", command=self.canvas.yview,
                                              style=self.looks.scrollbar(colors.shell))
        self.canvas.configure(yscrollcommand=self._scrolled)
        self.body = tk.Frame(self.canvas, bg=colors.shell, padx=px(self.BODY_PAD[0]), pady=px(self.BODY_PAD[1]))
        self.contents = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._body_configured)
        self.canvas.bind("<Configure>", self._canvas_configured)

        # Without an item: a scene and the market's categories, until one comes.
        self.start = [] if self.listing or self.spare else show_start(self)
        self._item_import()
        # The price view (form) and the crafting card take turns in `pages` (ModeMixin).
        self.pages = tk.Frame(self.body, bg=colors.shell)
        self.pages.pack(fill="x")
        self.form = tk.Frame(self.pages, bg=colors.shell)
        self.form.pack(fill="x")

    # The page's margins beside and above its cards, and those of the foot's line.
    BODY_PAD = 12, 12
    FOOT_PAD = 16
    _make_scrollbar = MarginScrollbar

    def _build_header(self, header):
        """The brand line: icon, "Buildschmiede Runbook", the sand dot and the function; the league quietly below the
        name. Then the X and "Item wechseln"."""
        window, colors, px, theme = self.window, self.colors, self.px, self.theme
        brand = self.brand = BrandTitle(header, self.function, px=px, family=self.family,
                                        heading_family=self.heading_family, text=colors.text, sand=brand_sand(theme),
                                        points=self.pt(BRAND_POINTS))
        brand.pack(side="left")
        self.window_title = brand.name
        self._league_link(brand.detail)
        self._build_view_link(brand.detail)
        brand.show_detail()
        # Windows: the brand line is the title bar, its X at the right end, "Item wechseln" beside it (Fabi, 20.12.2026:
        # "das obere weg und der Platz eingespart werden, sofern das mit dem X-Button nicht sich beißt").
        self.close_mark = title_close(window, header, brand, looks=self.looks)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(10), 0), before=brand)
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)

    # The options' slider sends a size with every step: the check is drawn anew once it rests.
    RESTYLE_WAIT = 120
    restyle_job = None

    def restyle(self):
        """The options' zoom, text size, theme or font changed: the open window takes them on where it stands, with the same item,
        search, listings and groups (Fabi, 26.12.2026: "Die bleibt dort einfach, egal was man einstellt")."""
        if self.retired or not self.window.winfo_exists():
            return
        if self.restyle_job is not None:
            self.window.after_cancel(self.restyle_job)
            self.restyle_job = None
        if not self._drawn_as_set():
            self.restyle_job = self.window.after(self.RESTYLE_WAIT, self._restyle_now)

    def _restyle_waits(self):
        """Whether the window is in the middle of something that ends by itself: it is drawn anew after that."""
        return self.window.state() == "withdrawn"

    def _restyle_now(self):
        """Everything in the window built anew in its new size and look, below the old content until it stands; the window
        itself stays, so it neither flickers nor comes to the front or takes the keyboard. No search is sent that was
        not on its way: the listings go over as they do from view to view (ViewSwitchMixin)."""
        self.restyle_job = None
        if self.retired or self._drawn_as_set():
            return
        if self._restyle_waits():
            self.restyle_job = self.window.after(self.RESTYLE_WAIT, self._restyle_now)
            return
        window, old = self.window, self.content
        state = self._handed_state() if self.listing is not None else None
        parts, first, usual = self._parts_shown(), self.canvas.yview()[0], self._usual_width()
        importing, pasted = bool(self.importbox.winfo_manager()), self.paste.get("1.0", "end-1c")
        note, league = self.import_message.cget("text"), self.league_job is not None
        self._stop_jobs()
        for name in ("fit_job", "sight_job"):
            if (job := getattr(self, name)) is not None:
                window.after_cancel(job)
                setattr(self, name, None)
        self._close_preview()
        self._hide_tip()
        if self.tip is not None and self.tip.winfo_exists():
            self.tip.destroy()
        self.tip = None
        self._unwatch(self.traces)
        with self._one_fit():
            self._take_scale()
            self._take_theme(*self._theme_now())
            window.configure(bg=self.shell)
            self._take_looks()
            # They go with the old content.
            self.mode_switch = self.craft_box = self.craft_card = self.limit_box = self.none_tile = None
            self.mods_card = self.offers_card = None
            self._build_shell()
            self.steady.take(self.content)
            self.content.lower(old)
            if self.listing is not None:
                # As a new view begins: one that searches by itself would take what follows for the player's change.
                self.handed, self.searched, self.found_with = state, False, None
                self._render_item()
                self.take_on(state)
                if state.message and state.found is None and state.flight is None and not state.due:
                    # A search that failed: poe.ninja's price of the unique, asked for again, spoke over it.
                    self.trade_searched = state.searched
                    self._status(state.message)
                self._show_parts(parts)
            if importing != bool(self.importbox.winfo_manager()):
                self._toggle_import()
            if importing:
                self.paste.insert("1.0", pasted)
                self.paste.edit_modified(False)
                self.import_message.configure(text=note)
            if league:
                self.league_job = window.after(150, self._update_league_choices)
            old.destroy()
            self.fit_pending = False
        if self.view_job is not None:
            # The listings taken over are not new: nothing scrolls to them.
            window.after_cancel(self.view_job)
            self.view_job = None
        self._refit(usual)
        self.canvas.yview_moveto(first)
        self._limit_tick()

    def _parts_shown(self):
        """Which parts of the view are folded open, for _show_parts of the same view."""
        cards = [card.shown for card in (self.mods_card, self.offers_card) if card is not None]
        return cards, getattr(self, "more_summary", None) is not None and self.more_shown

    def _show_parts(self, parts):
        cards, more = parts
        for card, shown in zip((card for card in (self.mods_card, self.offers_card) if card is not None), cards):
            if card.shown != shown:
                card.show(shown)
        if getattr(self, "more_summary", None) is not None and self.more_shown != more:
            self._show_more_filters(more)

    def _usual_width(self):
        """The width the window opens with: the player's own once they dragged it."""
        prefs = getattr(self.app, "prefs", None)
        share = prefs.get(self.WIDTH_PREF) if self.KEEPS_PLACE and isinstance(prefs, dict) else None
        if type(share) in (int, float) and .3 <= share <= 10:
            return round(self._kept_base() * share)
        return self.width_px(self.WIDTH)

    def _refit(self, usual):
        """The window's width in its new size, as much wider or narrower than `usual` as the player made it, then the
        height its content asks for. It stays where it is, inside the screen."""
        window = self.window
        if window.winfo_ismapped() and window.state() == "normal":
            left, top, right, _bottom = self._work_area(window)
            old = window.winfo_width()
            width = max(self.px(300), min(self._usual_width() + old - usual, right - left - self.px(20)))
            if width != old:
                x, y = window_origin(window)
                x = max(left, min(self._refit_left(x, old, width), right - width))
                self.open_width = width
                if self.centered_at is not None:
                    self.centered_at = (x + window.winfo_rootx() - window_origin(window)[0], self.centered_at[1])
                # Before it is placed: Windows holds a window at the least size of the larger writing it had. Back from
                # 130 % the quick view, narrower than that, stayed as wide as it was (27.12.2026).
                window.minsize(min(self._least_width(), width), min(self.px(305), window.winfo_height()))
                place_window(window, x, y, width, window.winfo_height())
                self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        self._fit_to_content()
        if self.centered_at is None and window.winfo_ismapped() and window.state() == "normal":
            _left, top, _right, bottom = self._work_area(window)
            over = window.winfo_rooty() + window.winfo_height() - bottom
            if over > 0:
                x, y = window_origin(window)
                place_window(window, x, max(top, y - over), window.winfo_width(), window.winfo_height())

    def _refit_left(self, x, old, width):
        """A window nobody moved stays in the middle, any other keeps its left edge."""
        return x if self.centered_at is None or self.kept_top is not None else x - (width - old) // 2

    def text(self, de, en):
        return pair_text(de, en, self.language)

    def terms(self, de, hybrid, en):
        """German, hybrid (German sentences, the game's English names) or English."""
        return en if self.language == "en" else hybrid if self.language == "hybrid" else de

    # ---- the brand line

    def _function_name(self, listing, checked):
        """The function the brand line and the system's title name: "Preis-Check", or "Ähnliches Item finden" for a
        listing of a card that was not checked yet."""
        if listing and not checked:
            return self.text("Ähnliches Item finden", "Find a similar item")
        return self.terms(*self.FUNCTION)

    def _set_function(self, name):
        """Another function for the same window (the Well of Souls, the sidebar): in its brand line and its title."""
        self.function = name
        self.brand.set_name(name)
        self.window.title(brand_title(name))
        self._fit_brand()

    def _fit_brand(self, _event=None):
        """The brand line in the room the header leaves beside "Item wechseln" and the X (BrandTitle.fit)."""
        header, px = self.header, self.px
        width = header.winfo_width() if header.winfo_width() > 1 else self._usual_width()
        room = width - 2 * px(16)
        if self.change_item.winfo_manager():
            room -= self.change_item.winfo_reqwidth() + px(12)
        if self.close_mark is not None:
            room -= self.close_mark.winfo_reqwidth() + px(10)
        self.brand_room = room
        self.brand.fit(room)
        self._paint_view_link()

    # ---- GGG's trade limit

    def _limit_tick(self):
        """Shows, once a second, how near GGG's trade limit is: from a fifth of the allowed searches left, and
        when none is left until the next one may go. Hidden again once the limit has room."""
        self.limit_job = None
        if not self.LIMIT_NOTE or not self.window.winfo_exists():
            return
        state = trade_limit_state()
        if state and state.wait >= 1:
            duration = _limit_duration(state.wait, self.language)
            text = _sentence(self.text(f"Trade-Limit erreicht: Nächste Suche in {duration}",
                                       f"Trade limit reached: next search in {duration}"))
            tone = "danger"
        elif state and state.near:
            usage, free = _limit_usage(state, self.language), _limit_duration(state.free_in, self.language)
            # Full after GGG's lock is over: a click may ask again, GGG may lock again.
            full = state.used >= state.allowed
            text = _sentence(self.text(
                f"Trade-Limit {'ausgeschöpft' if full else 'fast erreicht'}: {usage} genutzt, ganz frei in {free}",
                f"Trade limit {'used up' if full else 'almost reached'}: {usage} used, fully clear in {free}"))
            tone = "warning"
        else:
            if self.limit_box is not None and self.limit_box.winfo_exists():
                self.limit_box.pack_forget()
            return
        self._show_limit(text, tone)
        self.limit_job = self.window.after(1000, self._limit_tick)

    def _show_limit(self, text, tone):
        px, colors = self.px, self.colors
        if self.limit_box is None or not self.limit_box.winfo_exists():
            box = self.limit_box = RoundCard(self.body, self.looks, fill=colors.card, ground=colors.shell, padx=14,
                                             pady=9)
            self.limit_mark = tk.Frame(box.body, width=px(3), bg=colors.accent)
            self.limit_mark.pack(side="left", fill="y", padx=(0, px(10)))
            self.limit_why = self._button(box.body, self.text("Warum?", "Why?"),
                                          lambda: TradeLimitPopup.show(self))
            self.limit_why.pack(side="right", padx=(px(8), 0))
            self.limit_label = self._label(box.body, "", points=9)
            self.limit_label.pack(side="left", fill="x", expand=True)
            self._wrap(self.limit_label)
        self.limit_mark.configure(bg=colors.tones[tone][1])
        self.limit_label.configure(text=text)
        if not self.limit_box.winfo_manager():
            self._place_limit(self.limit_box)

    def _place_limit(self, box):
        box.pack(fill="x", before=self.pages, pady=(0, self.px(10)))

    def close(self, to_game=True):
        """Escape, the close button or B on a controller. A window that held the keyboard tells the Runbook, which
        hands it back to the game the item came from; not when another window of the Runbook takes its place."""
        window = self.window
        if not window.winfo_exists():
            return
        try:
            focus = window.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        held = focus is not None and str(focus.winfo_toplevel()) == str(window)
        if IS_WINDOWS:
            # Off the screen at once: Tk takes its some 250 parts away one by one, 60 to 100 ms (27.12.2026).
            window.withdraw()
        window.destroy()
        closed = getattr(self.app, "price_window_closed", None)
        if held and to_game and callable(closed):
            closed()

    # ---- closing on a click beside the window

    def closes_on_leave(self):
        return self.CLOSE_ON_LEAVE and self.TAKES_FOCUS and closes_beside(self.app)

    def _exact_searches(self):
        """"Genauere Suchen" in the options: a check may spend a second search on Exalted and Divine listings."""
        prefs = getattr(self.app, "prefs", None) or {}
        return prefs.get(EXACT_SEARCHES_PREF, False) is True

    def _focus_entered(self, _event=None):
        self.had_focus, self.keyboard_away = True, False
        if self.leave_job is not None:
            self.window.after_cancel(self.leave_job)
            self.leave_job = None

    def _focus_left(self, _event=None):
        self.keyboard_away = True
        # A window that never had the keyboard (opened behind the game) is not left by a click into the game.
        if self.retired or not self.had_focus or not self.closes_on_leave() or not self.window.winfo_exists():
            return
        self._leave_soon()

    def _clicked_beside(self):
        """A click beside a window without the keyboard, opened behind the game or left for another one of the
        Runbook: no focus leaves it then."""
        if not self.retired and self.keyboard_away and self.closes_on_leave():
            self._leave_soon()

    def _leave_soon(self):
        if self.leave_job is not None:
            self.window.after_cancel(self.leave_job)
        self.leave_job = self.window.after(self.LEAVE_DELAY, self._left)

    def _left(self):
        self.leave_job = None
        window = self.window
        if not window.winfo_exists() or self._runbook_focused():
            return
        if self.browser_opened is not None and monotonic() - self.browser_opened < self.BROWSER_GRACE:
            return
        if self.importbox.winfo_manager():
            # Waiting for an item: the player is copying one in game.
            return
        if IS_WINDOWS:
            window.withdraw()  # off the screen at once, as in close()
        window.destroy()

    def _runbook_focused(self):
        """True while one of the Runbook's windows has the keyboard: a dropdown, a menu, the HUD, another dialog."""
        if panel_in_front(self.app):
            return True
        try:
            return bool(self.window.tk.call("focus"))
        except tk.TclError:
            return True

    def _styles(self):
        """Footer buttons under their own names; everything else takes the planner's styles."""
        bar, size = self.colors.bar, self.FOOTER_POINTS
        self._alias("Primary.Trade.TButton", self.looks.button("primary", bar, size=size))
        self._alias("Outline.Trade.TButton", self.looks.button("manage", bar, size=size))
        # "Neu suchen" is the window's main button.
        self._alias("Search.Trade.TButton", self.looks.button("primary", bar, size=size))
        self.styles = self.looks.__dict__.setdefault("_trade_styles", {})

    def _alias(self, alias, source):
        style = self.looks.style
        style.layout(alias, style.layout(source))
        style.configure(alias, **style.configure(source))
        for option, states in style.map(source).items():
            style.map(alias, **{option: states})
        return alias

    def _named(self, key, kind):
        name = self.styles.get(key)
        return name, name is None and self.styles.setdefault(key, f"{self.looks.prefix}Trade{len(self.styles)}.{kind}")

    def _check(self, ground, color=None, *, points=10, bold=False, gap=True, tinted=False, box=16):
        """A check button with a rounded box of `box` pixels that ticks in the accent colour. `tinted`: on a coloured tile
        the empty box is a lighter shade of that colour instead of the fields' grey. In the state "invalid", which
        nothing but DetailRow.refresh sets, it holds a dash."""
        colors, px = self.colors, self.px
        known, name = self._named(("check", ground, color, points, bold, gap, tinted, box), "TCheckbutton")
        if known:
            return known
        style, root = self.looks.style, self.looks.root
        size, radius, room = max(12, px(box)), max(3, px(box // 4)), px(8) if gap else 0
        plain = ground if tinted else colors.field
        edge, hover = mix_color(plain, colors.text, .1 + .06 * tinted), mix_color(plain, colors.text, .24)
        ink = mix_color(colors.shell, "#000000", .2)
        images = self.styles.setdefault("images", [])
        empty = _box_photo(root, size, radius, edge, edge, ground, gap=room)
        lit = _box_photo(root, size, radius, hover, hover, ground, gap=room)
        ticked = _box_photo(root, size, radius, colors.accent, colors.accent, ground, tick=ink, gap=room)
        ticked_lit = _box_photo(root, size, radius, mix_color(colors.accent, "#ffffff", .14),
                                mix_color(colors.accent, "#ffffff", .14), ground, tick=ink, gap=room)
        rest = mix_color(colors.accent, ground, .35)
        resting = _box_photo(root, size, radius, rest, rest, ground, tick=ink, gap=room, cover=_dash_cover)
        rest = mix_color(colors.accent, ground, .2)
        resting_lit = _box_photo(root, size, radius, rest, rest, ground, tick=ink, gap=room, cover=_dash_cover)
        faint = mix_color(edge, ground, .5)
        quiet = _box_photo(root, size, radius, faint, faint, ground, gap=room)
        quiet_ticked = _box_photo(root, size, radius, mix_color(colors.accent, ground, .55),
                                  mix_color(colors.accent, ground, .55), ground, tick=mix_color(ink, ground, .3),
                                  gap=room)
        images.extend((empty, lit, ticked, ticked_lit, resting, resting_lit, quiet, quiet_ticked))
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.box", "image", empty, ("disabled", "selected", quiet_ticked),
                             ("disabled", quiet), ("selected", "active", ticked_lit), ("selected", ticked),
                             ("invalid", "active", resting_lit), ("invalid", resting), ("active", lit), sticky="")
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Checkbutton.padding", {"sticky": "nsew", "children": [
                (f"{base}.box", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=(0, px(2)),
                        font=(self.family, self.pt(points), "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _link(self, ground, color=None, *, points=10, bold=True):
        """Text that acts as a button: folding bars and listing titles."""
        colors = self.colors
        known, name = self._named(("link", ground, color, points, bold), "TButton")
        if known:
            return known
        style = self.looks.style
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=0, anchor="w", relief="flat",
                        borderwidth=0, font=(self.family, self.pt(points), "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("active", colors.accent), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _caret(self, color=None):
        return self.looks.glyph("caret", color or self.colors.text)

    def _label(self, parent, value="", *, color=None, points=10, bold=False):
        return tk.Label(parent, text=value, anchor="w", justify="left", bg=parent.cget("bg"),
                        fg=color or self.theme.text, bd=0, padx=0, pady=0,
                        font=(self.family, self.pt(points), "bold" if bold else "normal"))

    def _money_note(self, parent, value="", *, color=None, points=10):
        """A label like _label for a line that can name a price: its currency as its picture, never its word
        ("77 Stück je [Exalted]", poe2_money.money_text; Fabi, 22.12.2026)."""
        return money_text(parent, value, bg=parent.cget("bg"), fg=color or self.theme.text,
                          font=(self.family, self.pt(points), "normal"))

    def _wrap(self, widget, reserve=0):
        def resize(event):
            width = max(1, event.width - reserve)
            if widget.winfo_pixels(widget["wraplength"]) != width:
                widget.configure(wraplength=width)
        widget.bind("<Configure>", resize)

    def _button(self, parent, title, action, *, role="", tone=None, points=9):
        """A rounded button of the planner: plain on the bars, a field-coloured one on cards."""
        ground = ground_of(parent)
        if tone is None:
            tone = {"Primary": "primary", "Outline": "manage"}.get(role) or self._quiet_tone(ground)
        return ttk.Button(parent, text=title, command=action, cursor="hand2",
                          style=self.looks.button(tone, ground, size=points),
                          padding=(self.px(10), self.px(3)))

    def _quiet_tone(self, ground):
        """The tone of a button that is neither the main one nor chosen, a shade off what it stands on."""
        if ground == self.main_tile:
            return "light"
        return "manage" if ground == self.colors.bar else "plain" if ground == self.colors.shell else "card"

    def _card(self, parent, *, pady=(0, 10)):
        """A section of the dialog: a rounded card on the page colour."""
        card = RoundCard(parent, self.looks, fill=self.colors.card, ground=self.colors.shell, padx=16, pady=13)
        card.pack(fill="x", pady=tuple(self.px(value) for value in pady))
        return card

    def _gap(self, parent, room):
        """Room between two groups; no line parts them."""
        tk.Frame(parent, bg=ground_of(parent), height=self.px(room)).pack(fill="x")

    def _tag(self, parent, text, color, *, on_click=None, points=9):
        """A small round word in its colour on a dark tint of it: "Rune", "TOP", "in Σ enthalten"."""
        tag = tk.Label(parent, text=text, bg=mix_color(color, parent.cget("bg"), .84), fg=color, bd=0, padx=self.px(9),
                       pady=0, font=(self.family, self.pt(points), "bold"))
        if on_click is not None:
            tag.configure(cursor="hand2")
            tag.bind("<Button-1>", lambda _event: on_click())
        return round_off(tag, self.px(9))

    def _combo(self, parent, values, *, variable=None, width=10, readonly=True):
        field = ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                             state="readonly" if readonly else "normal", style=self.looks.combobox(ground_of(parent)),
                             font=(self.family, self.pt(10)))
        if readonly:
            # Choices open the planner's own menu.
            self.looks.dropdown(field)
        else:
            # Typed suggestions stay; the arrow lists every choice in the dialog's colours.
            colors = self.colors
            dropdown = field.tk.call("ttk::combobox::PopdownWindow", field)
            field.tk.call(dropdown + ".f.l", "configure", "-background", colors.card, "-foreground", colors.text,
                          "-selectbackground", self.active, "-selectforeground", colors.accent,
                          "-highlightthickness", 0, "-borderwidth", 0, "-font", (self.family, self.pt(10)))
        # The wheel scrolls the dialog, never the choice: passing over the sort order would search on every notch.
        field.bind("<MouseWheel>", lambda event: self._wheel_past(-1 if event.delta > 0 else 1, event.delta))
        field.bind("<Button-4>", lambda _: self._wheel_past(-1))
        field.bind("<Button-5>", lambda _: self._wheel_past(1))
        self._wheel_tolerance(field)
        return field

    def _wheel_past(self, direction, delta=0):
        if self._control_held():
            return self._turn_tolerance(delta or -direction * self.NOTCH)
        self._wheel_turned()
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _entry(self, parent, variable, *, width=8):
        return overwrite_on_click(ttk.Entry(parent, textvariable=variable, width=width,
                                            style=self.looks.entry(ground_of(parent)), font=(self.family, self.pt(10))))

    def _field(self, label, widget):
        caption = self._label(widget.master, label, color=self.colors.muted, points=9)
        caption.pack(anchor="w")
        widget.pack(fill="x", pady=(self.px(3), 0))
        return caption

    def _league_link(self, header):
        """The league reads like a link in the quiet line under the brand ("Liga Runes of Aldur"); leagues rarely
        change, so a click opens a short menu."""
        px, muted = self.px, self.colors.muted
        self.league_dot = self._label(header, self.text("Liga", "League"), color=muted, points=9)
        self.league_dot.pack(side="left", padx=(0, px(5)))
        link = self.league_link = self._label(header, color=self.theme.accent, points=9)
        link.configure(cursor="hand2", takefocus=True)
        link.pack(side="left")
        link.bind("<Enter>", lambda _: link.configure(font=(self.family, self.pt(9), "underline")))
        link.bind("<Leave>", lambda _: link.configure(font=(self.family, self.pt(9))))
        link.bind("<Button-1>", self._choose_league)
        link.bind("<Return>", self._choose_league)
        link.bind("<space>", self._choose_league)
        self.league_entry = self._entry(header, self.league_draft, width=22)
        self.league_entry.bind("<Return>", lambda _: self._finish_league(True))
        self.league_entry.bind("<Escape>", lambda _: self._finish_league(False))
        self.league_entry.bind("<FocusOut>", lambda _: self._finish_league(True))
        self._watch(self.league, self._show_league)
        self._show_league()

    def _show_league(self, *_):
        self.league_link.configure(text=self.league.get() or self.text("Liga wählen", "Choose league"))
        self._paint_view_link()

    def _league_menu(self):
        menu = _LeagueMenu(self.window, self.looks, max_rows=12)
        choices = self._league_choices()
        for name in choices:
            menu.add_command(label=name, command=lambda name=name: self._pick_league(name))
        menu.current = choices.index(self.league.get()) if self.league.get() in choices else None
        menu.add_separator()
        menu.add_command(label=self.text("Andere Liga eingeben …", "Enter another league …"), command=self._edit_league)
        return menu

    def _pick_league(self, name):
        self.league.set(name)
        self._league_changed()

    def _choose_league(self, _=None):
        menu = self._league_menu()
        link = self.league_link
        try:
            menu.tk_popup(link.winfo_rootx(), link.winfo_rooty() + link.winfo_height() + self.px(4))
        finally:
            menu.grab_release()
        return "break"

    def _edit_league(self):
        self.league_draft.set(self.league.get())
        self.league_link.pack_forget()
        self.league_entry.pack(side="left", after=self.league_dot)
        self.league_entry.focus_set()
        self.league_entry.select_range(0, "end")

    def _finish_league(self, keep):
        if not self.league_entry.winfo_manager():
            return "break"
        name = trade_league_name(self.league_draft.get())
        self.league_entry.pack_forget()
        self.league_link.pack(side="left", after=self.league_dot)
        if keep and name and name != self.league.get():
            self.league.set(name)
            self._league_changed()
        return "break"

    def _league_changed(self):
        self.league_touched = True
        self._remember_league(self.league.get())
        if self.listing and getattr(self, "results", None) is not None:
            self._invalidate_results()
            if self.market_quote is not None or self._exchange_item():
                # The price of the other league, or none: then the search button finds listings (currency says why
                # it has no price, _no_exchange_price).
                self._cancel_market()
                self.market_quote = None
                if not self._check_market():
                    self._draw_market()
                    self._market_alone(False)
                    self._offers_changed()

    def _item_import(self):
        px, colors = self.px, self.colors
        self.importbox = RoundCard(self.body, self.looks, fill=colors.card, ground=colors.shell, padx=16, pady=13)
        box = self.importbox.body
        self._label(box, self.text("Gegenstand aus dem Spiel", "Item from game"), bold=True).pack(anchor="w")
        well = RoundCard(box, self.looks, fill=colors.field, ground=colors.card, padx=8, pady=6)
        well.pack(fill="x", pady=(px(6), 0))
        self.paste = tk.Text(well.body, bg=colors.field, fg=colors.text, insertbackground=colors.text,
                             height=3, width=1, wrap="word", highlightthickness=0, bd=0, relief="flat",
                             selectbackground=mix_color(colors.field, colors.accent, .35),
                             selectforeground=colors.text, font=(self.family, self.pt(9)), padx=0, pady=0)
        self.paste.pack(fill="x")
        self._button(box, self.text("Aus Zwischenablage einfügen", "Paste from clipboard"),
                     self._paste_item).pack(anchor="w", pady=(px(8), 0))
        self.import_message = self._label(box, color=colors.muted, points=9)
        self.import_message.pack(fill="x", pady=(px(6), 0))
        self._wrap(self.import_message)
        self.paste.bind("<<Modified>>", self._accept_item)
        self.paste.bind("<<Paste>>", self._paste_item)

    def _paste_item(self, _=None):
        try:
            raw = self.paste.clipboard_get()
        except tk.TclError:
            self.import_message.configure(text=self.text("Die Zwischenablage enthält keinen Itemtext.",
                                                           "There is no item text on the clipboard."))
        else:
            self.paste.delete("1.0", "end")
            self.paste.insert("1.0", raw)
        return "break"

    def _toggle_import(self):
        if self.importbox.winfo_manager():
            self.importbox.pack_forget()
            return
        self.import_message.configure(text=self.text("Item im Spiel mit Strg+C kopieren und hier mit Strg+V einfügen.",
                                                       "Copy the item in game and paste it here."))
        self.paste.delete("1.0", "end")
        self.paste.edit_modified(False)
        below = next((part for part in self.start if isinstance(part, tk.Frame)), self.pages)
        self.importbox.pack(fill="x", before=below, pady=(0, self.px(10)))
        self.paste.focus_set()

    def copy_missed(self, why=True):
        """The key in game copied no new item (HotteMaxx, 20.12.2026: at a vendor the game missed nine of ten
        copies). The window waits for one and says why; the clipboard still holds the item before. why "held": the
        keys were not let go in time, the game never got the copy. "controller": see after_controller
        (poe2_runeshape_ui)."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        key = display_hotkey(price_key(self.app), self.language == "en")
        if why == "held":
            self.import_message.configure(text=self.text(
                f"Taste zu lange gehalten. Maus über das Item halten, {key or 'die Taste'} kurz drücken und loslassen.",
                f"Key held too long. Hover the item, press {key or 'the key'} briefly and let go."))
            return
        if why == "controller":
            self.import_message.configure(text=self.text(
                "Kein neues Item kopiert. Mit dem Controller klappt das noch nicht immer. Beweg die Maus auf das Item "
                f"und drück {key or 'die Taste'} nochmal.",
                "No new item copied. This does not always work with the controller yet. Move the mouse over the item "
                f"and press {key or 'the key'} again."))
            return
        self.import_message.configure(text=self.text(
            f"Kein neues Item kopiert. Maus über das Item halten und {key or 'die Taste'} nochmal drücken. "
            "Die Zwischenablage enthält noch das vorige Item.",
            f"No new item copied. Hover the item and press {key or 'the key'} again. "
            "The clipboard still holds the previous item."))

    def _accept_item(self, _):
        if not self.paste.edit_modified():
            return
        self.paste.edit_modified(False)
        raw = self.paste.get("1.0", "end-1c").strip()
        if not raw:
            return
        gear = self._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if not listing:
            self.import_message.configure(text=self.text("Itemtext nicht erkannt. Kopiere das vollständige Item im Spiel.",
                                                           "Item text not recognized. Copy the full item in game."))
            return
        if not listing.unique and listing.rarity in ("unique", "relic"):
            from poe2_price_unknown import certain_text

            if (named := certain_text(listing, raw)) != raw:
                raw, gear = named, self._copied_gear(named)
                listing = trade_item(gear)
            elif self._ask_unique(raw, listing):
                return
        if self._elsewhere(raw, listing):
            return
        self._item_changed()
        # A new item from the game ends a what-if and starts with its groups folded anew.
        self.whatif = None
        # Nobody searched for it yet: the answer of the item before is none for this one.
        self.found_with = self.answered_at = self.found_total = None
        self.group_shown, self.group_checked = {}, {}
        self.mod_list = self.every_saved = None
        self.pseudo_tab = False
        self.pseudo_seen = set()  # the rows the Pseudo list has shown (PseudoList._wanted)
        self.loosened = frozenset()
        self.listing, self.gear, self.raw = listing, gear, raw
        self.selection = self.recalled[0] if self.recalled else {}
        self.card = item_card(gear, self.language)
        if league := trade_league_name(listing.league):
            self.league.set(league)
        self.importbox.pack_forget()
        while self.start:
            self.start.pop().destroy()
        self._lead()
        try:
            if not self.window.winfo_exists():
                return
            self._render_item()
            self.canvas.yview_moveto(0)
        finally:
            if not self.loading:
                self.land()

    # load_item_text goes on with the search before the cover goes.
    loading = False

    def _item_changed(self):
        """A view notes the item it showed before the next one replaces it."""

    def _ask_unique(self, raw, listing):
        """True once an unidentified unique went on to the window that asks which one it is. A game copy got there
        already (open_trade_dialog); this is a pasted one."""
        from poe2_price_unknown import UniqueChoiceView, unknown_unique

        if self.SSF or isinstance(self, UniqueChoiceView) or len(unknown_unique(listing, raw)) < 2:
            return False
        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        home = self._spot()
        self.window.destroy()
        open_trade_dialog(parent, theme, language, px, app, item_text=raw, home=home)
        return True

    def _elsewhere(self, raw, listing):
        """True once the item went on to the view made for it: one that still hides a desecrated modifier to the
        detailed view, where its Well of Souls pool shows, one the market prices know to the market view. The
        detailed view keeps every item."""
        return False

    def load_item_text(self, raw):
        """Take an item the game just copied, as if it had been pasted, and search its price right away."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        self.paste.delete("1.0", "end")
        self.paste.insert("1.0", raw)
        memory = memory_of(self.app) if self.REMEMBERS else None
        every = takes_every_modifier(getattr(self.app, "prefs", None))
        self.recalled = memory.item(raw, every) if memory else None
        if memory and self.recalled is None and self.back is not None:
            # Back from the workbench after a while: the choice stays, only the listings are too old.
            self.recalled = memory.checks(raw, every), None
        self.loading = True
        try:
            self._accept_item(None)
            recalled, self.recalled = self.recalled, None
            if self.window.winfo_exists() and not self.importbox.winfo_manager():
                self.search_on_open(recalled[1] if recalled else None)
        finally:
            self.loading = False
            self.land()

    def search_on_open(self, handover=None):
        """The search a copied item starts by itself. An item the market prices know (currency, runes, essences …)
        shows that price and spends no trade request. An item that still hides a desecrated modifier waits: hardly
        anyone sells one like that, and the search would spend a trade request. The Well of Souls pool shows what the
        item can get, the button searches. `handover` (from `handover()` of the view this one replaces) brings the
        listings of the same search along, as does the memory of the last minutes for an item checked before: then
        nothing is asked at GGG. While the crafting card shows, all of it waits
        for the switch back to the price."""
        self.joined = self._drop_late_search()
        change, self.back = self.back, None
        try:
            if change is None or not self._open_changed(change, handover):
                self._start_open_search(handover)
        finally:
            self.joined = None

    def _drop_late_search(self):
        """Another item came while the search of the one before was on its way: nobody waits for that answer, and it
        must not keep the new item's search from starting (Review 26.12.2026: two items within a second ended without
        listings). Returns it: the same item once more takes its answer over instead of asking GGG again."""
        if self.request_job is None or self.flight is None or self.flight_of == self.generation:
            return None
        self.window.after_cancel(self.request_job)
        flight, self.flight, self.request_job = self.flight, None, None
        self.search_button.configure(state="normal")
        self.more.configure(state="normal")
        return flight

    def _start_open_search(self, handover):
        if self._search_held(handover):
            return
        if self._take_over(handover):
            if self.listing.unique and self.market_quote is None and self.market_job is None:
                # poe.ninja's price stands above the listings of a unique, if it is at hand.
                self._check_market(tries=self.MARKET_WAIT)
            return
        if self._league_unsettled():
            # GGG's league list is on its way and may still replace the league (a saved league that ended with the
            # season). Searched before, the request went to the old league, was rejected (HTTP 400) and then
            # dropped by the switch, after every start of the Runbook (Fabi, 18.12.2026).
            self.open_search_waits = True
            self._status(self.text("Liga wird geprüft …", "Checking the league …"))
            return
        if not self._check_market():
            self._search_on_open()

    def _waits_for_button(self):
        """With "Alle Mods auswählen" nothing searches by itself (Fabi, 24.12.2026): one first takes out the modifiers
        that do not matter, then points at the search button. The same in every view, the notice included."""
        return self._every_modifier()

    def _price_elsewhere(self):
        """An item whose market price this view leaves out: as beside that price in the other views, its search waits
        for the button and spends no request by itself."""
        return (not self.SHOWS_PRICES and getattr(self.app, "market", None) is not None
                and self._market_key()[1] is not None)

    def _usual_price(self):
        """Whether poe.ninja's price of a unique stands small beside the modifiers and listings of this view."""
        return not self.SHOWS_PRICES and self.listing is not None and bool(self.listing.unique)

    def _listings_in_view(self):
        """The detailed view scrolls to the listings of a new search where the screen has no room for all of it."""
        self.view_job = None
        title = getattr(self, "offer_title", None)
        if (title is None or not title.winfo_exists() or not self.offers
                or self.body.winfo_reqheight() <= self.canvas.winfo_height() + 1):
            return
        offset = title.winfo_rooty() - self.body.winfo_rooty() - self.px(16)
        self.canvas.yview_moveto(max(0.0, offset / max(1, self.body.winfo_height())))

    def _league_unsettled(self):
        """Whether GGG's league list, still loading, may yet choose the league: no league named by the item or
        picked by the player."""
        return (self.league_job is not None and not self.league_touched
                and not (self.listing is not None and self.listing.league))

    def _adopt_bounds(self, query):
        """Write a search's bounds into the checked rows it names; returns what they held, to undo it."""
        search = query.get("query", {})
        values = {record.get("id"): record.get("value") or {} for group in search.get("stats", ())
                  for record in group.get("filters", ()) if isinstance(record, dict)}
        for kind in ("equipment_filters", "map_filters"):  # DPS, defences and waystones: under the ids of their rows
            values.update(search.get("filters", {}).get(kind, {}).get("filters", {}))
        saved = []
        lines = Counter(market_summed_filter(controls.modifier) for controls in self.filter_rows if controls.checked.get())
        for controls in self.filter_rows:
            key = market_summed_filter(controls.modifier)
            if key and lines[key] > 1:
                continue  # its filter holds the sum of several rows
            value = values.get(key or controls.modifier.id)
            if not isinstance(value, dict) or not controls.checked.get():
                continue
            held = controls.minimum.get(), controls.maximum.get()
            saved.append((controls, *held, controls.manual_bounds, controls.saved_bounds))
            taken = self._number(value.get("min")), self._number(value.get("max"))
            self._write_bounds(controls, *taken)
            controls.manual_bounds = True
            if taken != held:
                # The other view searched this row with its padlock open: it is open here, too (Review 22.12.2026).
                controls.saved_bounds = None
        return saved

    def handover(self):
        """The listings shown with the search that found them, for a view of the same item; None without, as while a
        new search runs. Further listings on their way leave the ones shown."""
        if self.found_with is None:
            return None
        return SimpleNamespace(criteria=self.found_with, offers=tuple(offer for offer, _, _ in self.offers),
                               rates=self.offer_rates, cursor=self.next_cursor, at=self.answered_at,
                               left_out=self.left_out, total=self.found_total)

    def _sends(self, criteria):
        try:
            return self._criteria() == criteria
        except ValueError:
            return False

    def _take_over(self, handover):
        """Show the listings another view found, if this view sends the very same search once it takes over that
        search's bounds (a bound the other view's tolerance or padlock set)."""
        if handover is None or not trade_league_name(self.league.get()):
            return False
        # The rows as they open often send that search already, or do with the tolerance it was set up with: then they
        # keep following the tolerance. Remembered rows come back either way, a padlock on the value searched anyhow, too.
        room, kept_room = self._room_now(), getattr(handover, "room", None)
        if kept_room is not None and not self._sends(handover.criteria):
            self._set_room(kept_room)
        kept, rows = getattr(handover, "tolerance", None), getattr(handover, "rows", None)
        if kept is not None and (rows is not None or not self._sends(handover.criteria)):
            opened = self._tolerance_now(), self._rows_now()
            self._set_rows(kept, rows)
            if not self._sends(handover.criteria):
                self._set_rows(*opened)
        saved = [] if self._sends(handover.criteria) else self._adopt_bounds(handover.criteria[1])
        try:
            criteria = self._criteria()
        except ValueError:
            criteria = None
        if criteria != handover.criteria:
            for controls, lower, upper, manual, locked in saved:
                self._write_bounds(controls, lower, upper)
                controls.manual_bounds, controls.saved_bounds = manual, locked
            self._set_room(room)
            return False
        league, query = criteria
        self.trade_searched = True
        self._market_alone(False)
        self._query_changed()
        self.offer_rates = handover.rates
        self.answered_at = getattr(handover, "at", None)
        self.found_total = getattr(handover, "total", None)
        self._publish_offers(TradeOfferPage(handover.offers, None), self._offer_levels(query),
                             query["query"].get("status", {}).get("option", ""))
        self.left_out = getattr(handover, "left_out", False)
        self.found_with = criteria
        self._name_search()
        self._keep_item()
        self.next_cursor = handover.cursor
        if self.next_cursor and self.SHOW_MORE:
            self.more.pack(fill="x", pady=(self.px(5), 0))
        notes = []
        if self.answered_at is not None and self.AGE_AS_STATUS:
            notes.append(self._age_note(sentence=True))
        self._status(" ".join(notes))
        self._bring_listings()
        return True

    # ---- searches of the last minutes, and the mouse on a search button

    def _search_variant(self, rates):
        return self._exact_searches(), rates is not None

    def _keep_item(self):
        """The item's last search for the next time it is copied; a what-if and a tried affix are not that item."""
        memory = memory_of(self.app)
        if (memory is None or not self.REMEMBERS or not self.raw or self.found_with is None or self.whatif is not None
                or getattr(self, "trial", None) is not None or veiled_sides(self.listing)):
            return
        memory.keep_item(self.raw, takes_every_modifier(getattr(self.app, "prefs", None)), self.selected_modifiers(),
                         self.found_with, self._search_variant(self.offer_rates), self._tolerance_now(), self.mod_list,
                         self._room_now(), self._rows_now())

    def _room_now(self):
        """(sockets with their bounds, free affixes) as the search asks for them, for _set_room."""
        return (tuple(variable.get() for variable in self.trait_filters["sockets"]),
                {side: flag.get() for side, flag in self.open_filters.items()})

    def _set_room(self, kept):
        sockets, sides = kept
        restoring, self.restoring = self.restoring, True
        try:
            for variable, value in zip(self.trait_filters["sockets"], sockets):
                variable.set(value)
            for side, flag in self.open_filters.items():
                flag.set(sides.get(side, flag.get()))
        finally:
            self.restoring = restoring

    def _rows_now(self):
        """({filter: (its text, own tolerance, bounds, those behind its padlock, whether set by hand)}, the loosened
        ones, the totals the player switched off), for _set_rows."""
        return ({controls.modifier.id: (controls.modifier.text, controls.tolerance.get(), controls.minimum.get(),
                                        controls.maximum.get(), controls.saved_bounds, controls.manual_bounds)
                 for controls in self.filter_rows if not controls.added}, self.loosened, self._dropped_now())

    def _dropped_now(self):
        return frozenset(controls.modifier.id for controls in self.filter_rows if controls.dropped)

    def _keep_dropped(self, idents):
        """For rows drawn anew: those the player had switched off."""
        if idents:
            self._set_dropped(idents)
            self._refresh_filters()

    def _set_dropped(self, idents):
        for controls in self.filter_rows:
            controls.dropped = controls.modifier.id in idents

    def _set_rows(self, tolerance, kept=None):
        """The window's (percent, way) and, with `kept`, the rows as they stood: a loosened one goes on following it."""
        restoring, self.restoring = self.restoring, True
        try:
            self._set_tolerance(tolerance)
        finally:
            self.restoring = restoring
        if kept is None:
            return
        rows, self.loosened, dropped = kept
        self._set_dropped(dropped)
        for controls in self.filter_rows:
            if controls.added or controls.modifier.id not in rows:
                continue
            text, own, lower, upper, locked, manual = rows[controls.modifier.id]
            if text != controls.modifier.text:
                # Another view names a defence at 20 % quality: bounds of the other value stay as if set by hand.
                if (lower, upper) == (controls.minimum.get(), controls.maximum.get()):
                    continue
                own, manual = "", True
            controls.saved_bounds, controls.manual_bounds = locked, manual
            self._write_bounds(controls, lower, upper)
            controls.updating = True
            try:
                controls.tolerance.set(own)
            finally:
                controls.updating = False

    def _age_note(self, sentence=False):
        """How old the remembered listings on screen are."""
        minutes = int((monotonic() - self.answered_at) // 60)
        if minutes < 1:
            note = self.text("gerade eben gesucht", "searched just now")
        else:
            note = self.text(f"vor {minutes} Minuten gesucht" if minutes > 1 else "vor 1 Minute gesucht",
                             f"searched {minutes} min ago")
        return f"{note[0].upper()}{note[1:]}." if sentence else note

    def _search_on_rest(self, button):
        """The mouse resting on a search button searches, too (Fabi, 24.12.2026). Bound to the mouse's movement: a
        window that opens under the mouse searches nothing."""
        button.bind("<Enter>", self._rest_left, add="+")
        button.bind("<Motion>", self._rest_begun, add="+")
        button.bind("<Leave>", self._rest_left, add="+")
        return button

    def _rest_left(self, _event=None):
        self.rest_spent = False
        if self.rest_job is not None:
            self.window.after_cancel(self.rest_job)
            self.rest_job = None

    def _rest_begun(self, _event=None):
        if self.rest_job is None and not self.rest_spent and self._rest_searches():
            self.rest_job = self.window.after(self.SEARCH_REST, self._rest_search)

    def _rest_searches(self):
        """Whether resting on the button starts a search: not for the listings shown already, not while one runs or
        GGG's limit is reached or its last count was full. A click still searches again or says why not."""
        limit = trade_limit_state()
        return (self.listing is not None and self.found_with is None and self.request_job is None
                and not self.open_search_waits and not self._exchange_item()
                and not (limit is not None and (limit.wait or limit.allowed and limit.used >= limit.allowed)))

    def _rest_search(self):
        self.rest_job = None
        if self._rest_searches():
            self.rest_spent = True
            self.rest_answered = None
            self._search_offers(reason=self.REST_REASON)

    def _search_clicked(self, reason=None):
        """A click on a search button. With the listings of this search on screen it asks GGG for new ones, else a
        search of the last minutes answers. The click that follows the mouse's rest right away is the same wish."""
        self._rest_left()
        self.rest_spent = True
        if self.found_with is not None:
            if self.rest_answered is not None and monotonic() - self.rest_answered < self.REST_GRACE:
                return
            if (memory := memory_of(self.app)) is not None:
                memory.forget(self.found_with, self._search_variant(self.offer_rates))
        self._search_offers(reason=reason)

    def _search_on_open(self):
        if self.listing is not None and veiled_sides(self.listing):
            if self.veiled_pools and not any(tile.searchable for tile in self.veiled_pools.values()):
                self._status(self.terms(
                    "Das Item hat noch einen verborgenen entweihten Mod. Starte die Suche, um Angebote mit den übrigen "
                    "Mods zu laden.",
                    "Das Item hat noch einen verborgenen Desecrated Modifier. Starte die Suche, um Angebote mit den "
                    "übrigen Mods zu laden.",
                    "The item still hides a desecrated modifier. Start the search to load listings with the other "
                    "modifiers."))
                return
            self._status(self.terms(
                "Das Item hat noch einen verborgenen entweihten Mod. Tippe oben im Brunnen der Seelen an, welche Mods du "
                "nehmen würdest, und starte dann die Suche.",
                "Das Item hat noch einen verborgenen Desecrated Modifier. Tippe oben im Well of Souls an, welche Mods du "
                "nehmen würdest, und starte dann die Suche.",
                "The item still hides a desecrated modifier. Tap the modifiers you would take in the Well of Souls "
                "above, then start the search."))
            return
        if self._waits_for_button() or self._price_elsewhere():
            self._status("" if self._usual_price() and self.market_quote else self._initial_message())
            return
        if str(self.search_button.cget("state")) != "disabled":
            self._search_offers(reason="Prüfung geöffnet")

    # ---- market prices

    def _market_key(self):
        """(lookup, key) of the item for the market prices: market_price_lookup and market_item_key, or None. A
        unique goes by its name, base and state (market_unique_key): poe.ninja's price without its rolls."""
        lookup = market_price_lookup(self.listing, self.raw)
        if lookup is None and not self._exceptional_unique() and not self._trade_lines() \
                and (unique := market_unique_key(self.listing)) is not None:
            return (self.listing.unique, None, 1), unique
        return lookup, market_item_key(*lookup[:2]) if lookup else None

    def _exceptional_unique(self):
        """Whether the item is a unique with a socket more than its base can have, from an Exceptional base or a
        corruption (_extra_sockets). poe.ninja prices the usual copy: cephblub's Constricting Command with two sockets
        was worth about 100 Divine Orbs and showed a few Chaos Orbs (21.12.2026). Such a unique goes to GGG's Trade,
        by its sockets."""
        return self.listing is not None and bool(self.listing.unique) and self._extra_sockets()

    def _extra_sockets(self):
        """Whether the item is an Exceptional one, or a corruption gave it a socket beyond its base's."""
        raw = self.raw or ""
        return bool(market_exceptional(self.listing, raw)) or market_extra_sockets(self.listing, raw)

    def _trade_lines(self):
        """Filter ids of the lines a unique is always searched by instead of poe.ninja's price (unique_trade_lines)."""
        from poe2_price_verdict import unique_trade_lines

        return unique_trade_lines(self.listing)

    def _exceptional_note(self):
        """Why a unique has no poe.ninja price and what the search compares, "" for any other item: an Exceptional
        one by its sockets, one of UNIQUE_TRADE_LINES by the line that makes its price."""
        if not self._exceptional_unique():
            if not (lines := self._trade_lines()):
                return ""
            opening, closing = ("“", "”") if self.language == "en" else ("„", "“")
            named = ", ".join(f"{opening}{' '.join(self._row_text(controls.modifier).split())}{closing}"
                              for controls in self.filter_rows if controls.modifier.id in lines)
            return self.text(f"Bei diesem Unique macht {named} den Preis, poe.ninja unterscheidet das nicht. Gesucht "
                             "wird deshalb bei GGG, mit diesem Mod.",
                             f"For this unique {named} makes the price, which poe.ninja does not tell apart. It is "
                             "searched at GGG instead, with that modifier.")
        sockets = self.listing.sockets or 0
        checked, lower, _ = self.trait_filters["sockets"]
        if least := checked.get() and lower.get().strip():
            searched = self.text(f"Gesucht wird deshalb bei GGG, ab {least} Sockeln.",
                                 f"It is searched at GGG instead, with at least {least} sockets.")
        else:
            searched = self.text("Die Sockel stehen nicht in der Suche, der Preis kann zu tief liegen.",
                                 "The sockets are not in the search, the price may be too low.")
        if not market_exceptional(self.listing, self.raw or ""):
            return self.text(f"Mit {sockets} Sockeln ist dieses Unique oft viel mehr wert als der Preis von poe.ninja, "
                             f"der die Sockel nicht kennt. {searched}",
                             f"With {sockets} sockets this unique is often worth far more than poe.ninja's price, which "
                             f"does not know the sockets. {searched}")
        return self.text(f"Außergewöhnlich: Mit {sockets} Sockeln ist dieses Unique oft viel mehr wert als der Preis "
                         f"von poe.ninja, der nur gewöhnliche Stücke kennt. {searched}",
                         f"Exceptional: with {sockets} sockets this unique is often worth far more than poe.ninja's "
                         f"price of the usual copy. {searched}")

    def _exchange_item(self):
        """Whether the item trades only at the Currency Exchange (exchange_only): GGG's Trade lists none."""
        return self.listing is not None and exchange_only(self._market_key()[1])

    def _check_market(self, tries=0, refresh=False):
        """Shows the market price of an item the market prices list by its name; False if there is none, so the
        Trade search runs as before. While the prices of the league still load, it waits up to MARKET_WAIT. An item
        of the Currency Exchange never goes on to that search: without a price it says why (_no_exchange_price).
        `refresh` asks the website again even in the pause the prices keep after a failed request."""
        market = getattr(self.app, "market", None)
        lookup, key = self._market_key()
        league = trade_league_name(self.league.get())
        exchange = exchange_only(key)
        if not exchange and not self.SHOWS_PRICES and not self._usual_price():
            return False
        if market is None or key is None or not league:
            return self._no_exchange_price() if exchange else False
        try:
            # Chaos Orbs need the league's currency prices beside the category's own.
            state = market.get(key[0], online=True, league=league, unit="Chaos Orb", refresh=refresh)
            if not refresh and state.snapshot is None and state.status != "loading":
                # No prices at all, as after a request that failed: the store waits minutes before it asks again,
                # across a restart too, and each check meanwhile went to the Trade search; a Divine Orb found
                # nothing there (Sadred, 20.12.2026). A check asks once more right away; MarketStore.get lets one
                # such request through every MANUAL_RETRY_SECONDS, longer than MARKET_WAIT.
                state = market.get(key[0], online=True, league=league, unit="Chaos Orb", refresh=True)
        except ValueError:
            return self._no_exchange_price() if exchange else False
        if quote := market_quote(state.snapshot, *key):
            # The snapshot finds the price history of the quote's category (MarketView).
            self.market_snapshot = state.snapshot
            self._show_market_quote(quote, lookup[2])
            return True
        if state.status == "loading" and tries < self.MARKET_WAIT // self.MARKET_POLL:
            self._status(self.text("Marktpreis wird geladen …", "Loading the market price …"))
            self.market_job = self.window.after(self.MARKET_POLL, lambda: self._retry_market(tries + 1))
            return True
        return self._no_exchange_price(state) if exchange else False

    def _no_exchange_price(self, state=None):
        """An item of the Currency Exchange without a market price: instead of the Trade search, which lists no
        currency and answered "Keine Angebote", the check says why there is no price and what helps. `state` holds
        the league's prices (MarketState), which may have come without this item, or why they did not come.
        Returns True: the check is handled."""
        snapshot = state.snapshot if state is not None else None
        problem = getattr(state, "problem", ()) or ()
        self._market_alone(True)
        button = getattr(self, "search_button", None)
        again = button.cget("text") if button is not None else self.text("Suchen", "Search")
        exchange = ("Währung wird nur im Währungsmarkt gehandelt, die Trade-Suche findet sie nicht.",
                    "Währung wird nur über die Currency Exchange gehandelt, die Trade-Suche findet sie nicht.",
                    "Currency trades only at the Currency Exchange; the Trade search does not find it.")
        if not trade_league_name(self.league.get()):
            reason = ("Kein Kurs: Wähle oben eine Liga.",) * 2 + ("No rate: pick a league above.",)
            retry = ("", "", "")
        elif snapshot is None and not (state is not None and not_listed_yet(self._market_key()[1][0], state)):
            why = (f" ({problem[0]})", f" ({problem[1]})") if problem else ("", "")
            reason = (f"Gerade kein Kurs: Die Marktpreise der Website kamen nicht an{why[0]}.",) * 2 + (
                f"No rate right now: the website's market prices did not arrive{why[1]}.",)
            # The notice's button has no words.
            retry = (f"„{again}“ lädt sie noch einmal.",) * 2 + (f"“{again}” loads them once more.",) if again else (
                "", "", "")
        else:
            reason = ("Kein Kurs: Die Marktpreise dieser Liga nennen dafür keinen.",) * 2 + (
                "No rate: the market prices of this league name none for it.",)
            retry = ("", "", "")
        self._status(" ".join(filter(None, (self.terms(*reason), self.terms(*exchange), self.terms(*retry)))))
        return True

    def _retry_market(self, tries):
        self.market_job = None
        if not self._check_market(tries):
            self._search_on_open()

    def _cancel_market(self):
        if self.market_job is not None:
            self.window.after_cancel(self.market_job)
            self.market_job = None

    def _show_market_quote(self, quote, stack):
        self.market_quote = (quote, stack)
        # An item the catalogue has no picture for, such as a lineage gem, wears the market's (Fabi, 20.12.2026:
        # Vruun's Aftermath showed its picture only in the chip of "Preis in [Divine]").
        self._header_picture(market_art(quote.row))
        self._draw_market()
        if self._usual_price():
            # The modifiers stay: only a search by them tells what this copy is worth.
            self._offers_changed()
            if not self.trade_searched:
                self._status("")  # the line beside the price names the search already
            return
        self._market_alone(not self.trade_searched)
        self._offers_changed()
        if self._uncorrupted_price(quote):
            from poe2_price_verdict import replaced_by_vaal

            # The Vertex: 9.43 Divine Orbs uncorrupted, from 0.3 with a Vaal modifier in place of its own (25.12.2026).
            vaal, top = replaced_by_vaal(self.listing), ", ".join(self._top_rolls())
            self._status(" ".join(filter(None, (
                self.terms("Marktpreis der unverderbten Fassung von poe.ninja, für verderbte gibt es dort keinen.",
                           "Marktpreis von poe.ninja für Items, die nicht Corrupted sind, für andere gibt es dort keinen.",
                           "poe.ninja's market price of the uncorrupted version; it has none for corrupted ones."),
                self.text("Ein Vaal-Mod hat hier einen eigenen Mod ersetzt, das kann viel weniger wert sein.",
                          "A Vaal modifier replaced one of its own here, which can be worth far less.") if vaal else "",
                # A top roll is said here too, its owner should not sell it for the usual price (Fabi, 21.12.2026).
                self.text(f"Höchstwurf: {top}, das ist oft mehr wert.",
                          f"Top roll: {top}, often worth more.") if top else "",
                self.terms("Der Knopf unten sucht verderbte bei GGG.",
                           "Der Knopf unten sucht bei GGG nach Corrupted Items.",
                           "The button below searches GGG for corrupted ones.")))))
        elif self.listing is not None and self.listing.unique and (top := self._top_rolls()):
            # A top roll stays with poe.ninja's price, yet says so at once: such a copy often sells above the usual
            # one, and its owner should not sell it for that (Fabi, 21.12.2026).
            listed = ", ".join(top)
            self._status(self.text(
                f"Marktpreis dieses Uniques von poe.ninja, ohne seine Würfe. "
                f"{'Höchstwurf' if len(top) == 1 else 'Höchstwürfe'}: {listed}. Damit ist es oft mehr wert als bei "
                f"poe.ninja: Eine Suche bei GGG kann sich lohnen, der Knopf unten sucht nach den Würfen.",
                f"poe.ninja's market price of this unique, its rolls aside. {'Top roll' if len(top) == 1 else 'Top rolls'}"
                f": {listed}. Such a copy is often worth more than poe.ninja says: a search at GGG may pay off, the "
                f"button below searches by the rolls."))
        elif self.listing is not None and self.listing.unique:
            # poe.ninja prices a unique as most copies sell, its rolls aside (feedback, 21.12.2026).
            self._status(self.text("Marktpreis dieses Uniques von poe.ninja, ohne seine Würfe. Gute Würfe sind oft mehr "
                                   "wert: Der Knopf unten sucht nach ihnen bei GGG.",
                                   "poe.ninja's market price of this unique, its rolls aside. Good rolls are often "
                                   "worth more: the button below searches GGG by them."))
        else:
            self._status(self.text("Preis aus den Marktpreisen von poe.ninja. Angebote bei GGG sucht der Knopf unten.",
                                   "Price from poe.ninja's market prices. The button below searches GGG's listings."))
        self._market_shown()

    def _uncorrupted_price(self, quote):
        """Whether poe.ninja's price is of the uncorrupted version while the unique is corrupted (_unique_row)."""
        return bool(self.listing is not None and self.listing.unique and not quote.row.corrupted
                    and any(state in CORRUPTION_STATES for state in self.listing.states))

    def _market_shown(self):
        """A view reacts to a market price that came instead of listings (the notice counts down)."""

    @contextmanager
    def _filter_part(self, parent):
        """Notes what the block adds to `parent` as part of the search set-up: modifiers, filters, tolerance."""
        before = set(parent.winfo_children())
        yield
        self.filter_parts.extend(child for child in parent.winfo_children() if child not in before)

    def _market_alone(self, alone):
        """While the market price stands alone, the modifiers and filters step aside and the window takes the
        height of what is left: no one needs them for a price the market lists. A Trade search brings them back."""
        if alone and not self.hidden_parts:
            shown = [part for part in self.filter_parts if part.winfo_exists() and part.winfo_manager()]
            # Each part's neighbours as they stood before any of them stepped aside.
            neighbours = {part: part.nametowidget(part.winfo_parent()).pack_slaves() for part in shown
                          if part.winfo_manager() == "pack"}
            for part in shown:
                if part in neighbours:
                    self.hidden_parts.append((part, part.pack_info(), neighbours[part]))
                    part.pack_forget()
                else:
                    self.hidden_parts.append((part, None, ()))
                    part.grid_remove()
            if self.hidden_parts:
                self._fit_to_content()
        elif not alone and self.hidden_parts:
            hidden, self.hidden_parts = self.hidden_parts, []
            for part, info, neighbours in hidden:
                if not part.winfo_exists():
                    continue
                if info is None:
                    part.grid()
                    continue
                info = {key: value for key, value in info.items() if key != "in"}
                # Back in its place: after the nearest neighbour above that shows, else before the one below.
                index = neighbours.index(part)
                above = [item for item in neighbours[:index] if item.winfo_exists() and item.winfo_manager() == "pack"]
                below = [item for item in neighbours[index + 1:]
                         if item.winfo_exists() and item.winfo_manager() == "pack"]
                if above:
                    part.pack(after=above[-1], **info)
                elif below:
                    part.pack(before=below[0], **info)
                else:
                    part.pack(**info)

    @contextmanager
    def _one_fit(self):
        """One fit of the window for everything the block changes: no size in between shows on screen."""
        self.fit_paused += 1
        try:
            yield
        finally:
            self.fit_paused -= 1
            if not self.fit_paused and self.fit_pending:
                self.fit_pending = False
                if self.window.winfo_exists():
                    self._fit_to_content()

    def _fit_to_content(self):
        """Shrinks the window to its content, where `_fit_height` only grows it; a window the player has not moved
        stays in the middle."""
        if self.fit_paused:
            self.fit_pending = True
            return
        # The window's own growth (_fit_height, queued by each Configure of the content) waits while the content is
        # measured here: the idle tasks below would run it, and the window would grow in steps past its size before
        # this sets it once (brunnen-herz found it in the Well's window, round 2 of the night run 19.12.2026).
        fitting, self.fitting = self.fitting, True
        try:
            self._fit_now()
        finally:
            self.fitting = fitting

    def pt(self, points):
        """A font size of the check at the options' zoom (PlanLooks.pt)."""
        return self.looks.pt(points)

    def wanted_width(self):
        return self.px(self.WIDTH)

    def window_px(self, length):
        """A measure of the window itself: it grows with the zoom, but no zoom makes the check smaller than its base
        size (Fabi, 24.12.2026)."""
        return max(self.px(length), self.plain_px(length))

    def width_px(self, length):
        """A width of the window: as much more than window_px as a larger writing needs, so its lines break as they do
        in the base size."""
        return round(self.window_px(length) * max(1, self.writing / self.zoom))

    def _kept_base(self):
        """What the player's own width is a share of: the base width while the check wrote a tenth larger (until
        28.12.2026), so the widths kept then stay as they are, at every size of the writing."""
        return round(self.window_px(self.BASE_WIDTH) * max(1, 1.1 * self.writing / self.zoom))

    def _least_width(self):
        """How narrow the player may drag the window: the brand line has room for its league."""
        return round(self.px(420) * max(1, self.writing / self.zoom))

    def _least_height(self):
        """BASE_HEIGHT, or what the screen has room for."""
        _, top, _, bottom = self._work_area(self.window)
        return max(1, min(self.window_px(self.BASE_HEIGHT), bottom - top - self.px(52)))

    def _natural_height(self):
        """The window height that shows this check whole, without scrolling and without room below it: what stands
        around the scrolled body (brand line, buttons) and the body as tall as it asks to be. A maximised or hand-sized
        window, or a tall check before, so leaves no larger height behind (review, 19.12.2026). None once the body is
        gone.

        Read from the heights asked for, not from the window's: Windows sizes the window at once and its content only
        in Tk's idle tasks after. Read in between, the window's new height stood beside the canvas's old one and the
        check kept 194 px too much, or 498 px (suite on Windows, 22.12.2026). The heights asked for change only with
        what the check shows, never with the window's size."""
        try:
            around = self.content.winfo_reqheight() - self.viewport.winfo_reqheight()
            return around + self.body.winfo_reqheight()
        except tk.TclError:
            return None

    def _fit_now(self):
        window, px = self.window, self.px
        window.update_idletasks()
        self.canvas.configure(height=max(1, self.body.winfo_reqheight()))
        window.update_idletasks()
        _, top, _, bottom = self._work_area(window)
        # A window not on screen yet opens at the height _show would give it (a view may ask for more).
        content = self.content.winfo_reqheight()
        height = min(content if self.shown and not self.landing else self._opening_height(content),
                     max(1, self._most_height(top, bottom)))
        height = max(height, self._least_height(), window.winfo_height() if self.landing and self.fits_later else 0)
        # A window not on screen yet has no size to read: the width _show gave it (its content may have narrowed
        # since, beside a scrollbar it no longer needs).
        width = window.winfo_width() if window.winfo_ismapped() else self.open_width or int(float(
            self.canvas.itemcget(self.contents, "width"))) + 2
        window.minsize(min(self._least_width(), width), min(px(305), height))
        if self.centered_at is not None:
            x, y = self.centered_at[0], self._centered_top(top, bottom, height)
            self.centered_at = (x, y)
            self._place_content(x, y, width, height)
        elif window.winfo_ismapped():
            place_window(window, *window_origin(window), width, height)
        else:
            window.geometry(f"{width}x{height}")

    # Whether the note names poe.ninja and the age of every price; False names only a price older than
    # MARKET_STALE (the market view, Fabi 18.12.2026: poe.ninja's prices are about an hour old anyway).
    MARKET_SOURCE = True
    MARKET_STALE = 3 * 3600

    def _market_parts(self):
        """["poe.ninja", "vor 12 Min."], without MARKET_SOURCE only the age of an old price, and "zuletzt gehandelt".
        The currency stands beside the price as its picture, never as a word next to it (Fabi, 20.12.2026)."""
        quote = self.market_quote[0]
        parts = ["poe.ninja"] if self.MARKET_SOURCE else []
        old = datetime.now(timezone.utc).timestamp() - quote.timestamp > self.MARKET_STALE
        if (self.MARKET_SOURCE or old) and (age := listing_age(
                datetime.fromtimestamp(quote.timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), self.language)):
            parts.append(age)
        if self._uncorrupted_price(quote):
            parts.append(self.terms("unverderbt", "nicht Corrupted", "uncorrupted"))
        if quote.row.historical:
            parts.append(self.text("zuletzt gehandelt", "last traded"))
        return parts

    def _market_note(self, *, short=False):
        """"poe.ninja · vor 12 Min." and, for a stack, its value: "3 Stück: 3,6"."""
        quote, stack = self.market_quote
        unit = unit_label(quote.unit, self.language)
        if short:
            return self.text("Marktpreis", "Market price")
        parts = self._market_parts()
        if stack > 1:
            total = price_text(quote.value * stack, self.language, quote.unit)
            parts.append(self.text(f"{stack} Stück: {total}", f"{stack} in stack: {total}"))
        if 0 < quote.value < 1 and stacks(quote.row.name, quote.category):
            # Worth less than one orb: how many of it one orb buys reads better than 0.013.
            count = round(1 / quote.value)
            parts.append(self.text(f"{count} Stück je {unit}", f"{count} per {unit}"))
        return " · ".join(parts)

    def _draw_market(self):
        """The market price above the listings, in a view without a price line of its own."""
        box = getattr(self, "market_box", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        if self.market_quote is None or getattr(self, "price_big", None) is not None:
            box.pack_forget()
            return
        px, quote = self.px, self.market_quote[0]
        row = tk.Frame(box, bg=self.panel)
        row.pack(fill="x")
        row.columnconfigure(1, weight=1)
        if art := build_icon(row, market_art(quote.row), px(30)):
            picture = tk.Label(row, image=art, bg=self.panel, bd=0)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(9)))
        usual = self._usual_price()
        self._label(row, self.text("poe.ninja-Standardpreis", "poe.ninja standard price") if usual else
                    self.text("Marktpreis", "Market price"), bold=True).grid(row=0, column=1, sticky="w")
        words = self._market_note()
        if usual and not self.none_found:
            words = self.text("Für eine genauere Einschätzung starte die Trade-Suche.",
                              "For a closer estimate, start the Trade search.")
            if self._uncorrupted_price(self.market_quote[0]):  # The Vertex: 9.43 Divine Orbs uncorrupted, from 0.3 else
                words = self.terms("Das ist der Preis der unverderbten Fassung.",
                                   "Der Preis gilt für ein Item, das nicht Corrupted ist.",
                                   "This is the price of the uncorrupted version.") + " " + words
        note = self.market_note = self._money_note(row, words, color=self.colors.muted, points=9)
        note.grid(row=1, column=1, sticky="ew")
        self._wrap(note)
        price = self.market_price = show_money(self._label(row, bold=True, points=13),
                                               price_text(quote.value, self.language, quote.unit), quote.unit, px(22),
                                               padx=px(4), language=self.language)
        price.grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(8), 0))
        box.pack(fill="x", before=self.results, pady=(0, px(8)))

    @staticmethod
    def _copied_gear(raw):
        raw = raw.strip().lstrip("\ufeff").strip()
        if not raw or len(raw) > 32000 or not RARITY_HEADER.search(raw):
            return None
        return _pob_item(SimpleNamespace(text=raw))

    def _clear_form(self):
        """The price view of the item before goes."""
        for child in self.form.winfo_children():
            child.destroy()

    def _render_item(self):
        # Packed before the brand: in a window too narrow for both the button keeps its room, the brand gives way.
        self.change_item.pack(side="right", before=self.brand)
        self._fit_brand()
        self.generation += 1
        self._cancel_market()
        self.market_quote = None
        self.filter_parts = []
        self.hidden_parts = []
        self.trade_searched = False
        self._close_preview()
        self._clear_form()
        for child in self.actions.winfo_children():
            child.destroy()
        # The rows of the item before end here: their traces held its tiles and pictures until the window closed, some
        # 70 commands and 30 pictures an item (26.12.2026). The league's belongs to the window.
        self._unwatch([entry for entry in self.traces if entry[0] is not self.league])
        self.filter_rows.clear()
        self.open_bounds = None
        self.affix_sections = None
        self.mod_box = self.mod_titles = self.pseudo_list = self.base_box = self.empty_switch = None
        self.veiled_pools, self.lifted, self.raised = {}, frozenset(), False
        self.more_summary = None
        self.unit_buttons = {}
        self.price_box = self.limits = None
        self.count = self.title_label = None
        self.offers.clear()
        self.seen_offers = set()
        self.next_cursor = None
        self.base_values = market_trade_bases(self.listing, self.language)
        self.availability = tk.StringVar(self.window, value=self._choice_label(self.STATUSES[0]))
        self._take_rarity()
        self.listed = tk.StringVar(self.window, value=self._choice_label(self.LISTED[0]))
        self.tolerance = tk.StringVar(self.window, value=self._usual_tolerance())
        self.tolerance_way, self.way_buttons, self.way_labels = DEFAULT_WAY, [], []
        self.currency = ""
        self.price_minimum = tk.StringVar(self.window)
        self.price_maximum = tk.StringVar(self.window)
        self.price_order = tk.StringVar(self.window, value=self.text("Günstigste zuerst", "Cheapest first"))
        self._filter_state()
        self._build_controls()
        if self.handed is None:
            # A remembered choice of modifiers stays as it is. What goes beside them, a socket or the room for a modifier,
            # goes as on the first copy, or the same item was searched anew and above the limit; _take_over brings back
            # what was chosen there by hand.
            chosen = self.selected_modifiers()
            for controls in self.filter_rows:
                controls.checked.set(self.first_checks[controls.modifier.id])
            self._drop_beyond_limit()
            self.first_checks = self.selected_modifiers()
            if self.selection:
                for controls in self.filter_rows:
                    controls.checked.set(chosen[controls.modifier.id])
        self._restore_search()
        # Read before the rows are drawn, so the omen's picture stands behind its modifier from the start.
        self.craft = self._read_craft()
        self.omen_rows = self._whittle_rows()
        self._compose()
        self._refresh_filters()
        self._summarize_more_filters()
        # Starts loading the league's exchange rates while the player picks filters.
        self._exchange_rates(trade_league_name(self.league.get()))
        self._watch(self.tolerance, self._update_tolerance)
        for variable in (self.price_minimum, self.price_maximum, self.price_order, self.availability, self.listed,
                         self.base_choice):
            self._watch(variable, self._query_changed)
        self._watch(self.rarity, self._rarity_changed)
        self._modes_render()

    def _compose(self):
        """The detailed view: the item, its modifiers with the further filters below them, then the listings; in the
        look of the Verdict since 24.12.2026 (Fabi)."""
        self._item_cards(self.form)
        self._offers_in_card(self.form)
        self._footer()

    def _item_cards(self, parent):
        """The item, its modifiers and the further filters, a card each."""
        item = self._card(parent)
        self._item_header(item.body, tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        # What a hidden modifier can become is the first thing to choose: a tile of its own above the modifiers.
        wells = None
        if veiled_sides(self.listing):
            wells = tk.Frame(parent, bg=self.shell)
            wells.pack(fill="x")
            self.filter_parts.append(wells)
        mods = self._card(parent)
        self.filter_parts.append(mods)
        self._filters(mods.body, wells=wells)
        if (getattr(self.app, "prefs", None) or {}).get(self.MODS_FOLDED_PREF) is True:
            self.mods_card.show(False)
        more = self._card(parent)
        self.filter_parts.append(more)
        self._more_filters(more.body)

    def _offers_in_card(self, parent):
        """The listings in a card that folds, with currency and order above them."""
        offers = self.offers_card = CardFold(self, self._card(parent, pady=(0, 0)).body,
                                             self.text("Passende Angebote", "Matching listings"), "checklist",
                                             self._offer_count)
        self.offer_title = offers.button
        self._offer_panel(offers.body, title="", gap=True)

    MODS_FOLDED_PREF = "item_check_mods_folded"

    def _mods_folded(self, shown):
        """The modifiers stay folded for the next items too, until their button opens them again."""
        save = getattr(self.app, "save_preferences", None)
        if save is not None:
            save(**{self.MODS_FOLDED_PREF: not shown})

    def _mod_count(self):
        selected = sum(controls.checked.get() for controls in self.filter_rows)
        return self.text(f"{selected} von {len(self.filter_rows)} gewählt",
                         f"{selected} of {len(self.filter_rows)} selected")

    def _offer_count(self):
        count = len(self.offers)
        return "" if not count else self.text(f"{count} Angebot{'' if count == 1 else 'e'}",
                                              f"{count} listing{'' if count == 1 else 's'}")

    def _fold_tones(self):
        """The colours of a card's buttons: grey, the open one in the chosen blue."""
        tones, text = self.looks.palette.tones, self.colors.text
        fill, hover = mix_color(self.panel, text, .07), tones["plain"][3]
        tones["fold-button"] = (fill, fill, text, hover)
        tones["fold-button-open"] = (self.active, self.active, text, hover)

    def _drop_beyond_limit(self, kept=()):
        """GGG refuses a search of too many filters without a login. What says least about the price goes then, and its box
        shows it: on a magic item, compared by all it has (three lines below one name, two implicits, sockets, 31.12.2026),
        as on a rare one with "Alle Mods" (armour of three defences, sockets and six modifiers). The rows in `kept` stay."""
        while self._beyond_limit() and self._leave_one_out(kept):
            pass

    def _beyond_limit(self):
        try:
            return _complexity(self._payload()["query"]) > MOST_COMPLEX
        except ValueError:
            return False

    def _leave_one_out(self, kept=()):
        """Uncheck the filter the search misses least, False with none left: a line down to two, then the socket every such
        item can have, then the room for a modifier, the suffix's first. A socket beyond that makes the price and stays:
        for it a magic base's defence goes, which its base and its modifiers in the search tell already. The website's price
        check does the same. A rare item's totals count as lines, and all of them go by what buyers pay for (_keeps):
        Strength before a resistance, an implicit first, for the listings are of every base. Its DPS and defences stay,
        they are what such a piece is compared by."""
        rows = [controls for controls in self.filter_rows if controls.checked.get() and not controls.added
                and not controls.modifier.well and controls.side not in ("map", "weapon", "defence")]
        loose = [controls for controls in rows if not any(controls is row for row in kept)]
        if len(rows) > 2 and loose:
            implicits = [controls for controls in loose if controls.side == "implicit" and market_exact(self.listing)]
            # One implicit is enough to tell the base.
            least = (implicits[-1] if len(implicits) > 1 else min(loose, key=self._keeps)).checked
        elif self.trait_filters["sockets"][0].get() and not self._extra_sockets():
            least = self.trait_filters["sockets"][0]
        elif sides := self._open_sides():
            least = self.open_filters[sides[-1]]
        elif self.trait_filters["sockets"][0].get() and market_exact(self.listing) and (told := [
                controls.checked for controls in self.filter_rows
                if controls.side == "defence" and controls.checked.get() and not controls.replaced]):
            least = told[-1]
        else:
            return False
        least.set(False)
        return True

    def _keeps(self, controls):
        """What stays longest above GGG's limit, the highest last: what filters nothing goes first, a unique's line that every
        copy has or its roll at the bottom of the range; what was searched before "Alle Mods" stays before what it added;
        then what buyers pay for. A total without a score of its own is worth its best line: Chaos Resistance more than
        Strength or mana."""
        ident, score = controls.modifier.id, self._drop_score(controls)
        if controls.total and ident.startswith("pseudo."):
            from poe2_price_verdict import TOTAL_SCORES

            if ident not in TOTAL_SCORES:
                score = max((self._drop_score(line) for line in self.filter_rows
                             if line.side not in self.COMPUTED and controls.takes(line.modifier.id)), default=score)
        before = [row for row in self.filter_rows if (self.every_saved or {}).get(row.modifier.id, (False,))[0]]
        held = any(row is controls or row.takes(ident) or controls.takes(row.modifier.id) for row in before)
        roll = self.rolls.get(ident)
        return roll.quality > 0 if roll else held or not self.listing.unique, held, score

    def _drop_score(self, controls):
        """How much a row is worth keeping when the search loosens; among lines worth the same the lower tier goes
        first (a tenth of a point at most, below any difference of interest)."""
        from poe2_price_verdict import TOTAL_SCORES, filter_score
        from poe2_trade_interest import interest, tier_quality

        score = filter_score(self.listing, controls.modifier.id)
        if controls.side == "implicit" and market_exact(self.listing):
            return TOTAL_SCORES["dps"]  # it tells the base
        if controls.modifier.id.startswith("enchant.") and not market_exact(self.listing):
            # +1 to Level of all Melee Skills by a corruption: no check rates it, buyers do.
            score = interest(self.listing.category, market_row_name(controls.modifier)) ** 2
        if controls.side in self.COMPUTED:
            return score
        tier = self.affix_details.get(controls.modifier.id, ("other", None))[1]
        return score + tier_quality(tier) / 10

    def _usual_tolerance(self):
        """What a check starts with: a magic item is compared exactly (Fabi, 31.12.2026; poe2_price_exact)."""
        return "0" if self.listing is not None and market_exact(self.listing) else DEFAULT_TOLERANCE

    def _tolerance_field(self, parent):
        """"Toleranz [≥] [10] %" in a row of its own in `parent`: (row, entry). Every field is the window's one
        tolerance, the sign its way (_way_button)."""
        px, muted = self.px, self.colors.muted
        row = tk.Frame(parent, bg=self.panel)
        self._label(row, self.text("Toleranz", "Tolerance"), color=muted, points=self.BODY).pack(
            side="left", padx=(0, px(8)))
        self._way_button(row).pack(side="left", fill="y", padx=(0, px(5)))
        entry = self._entry(row, self.tolerance, width=4)
        entry.configure(font=(self.family, self.pt(self.BODY)))
        entry.pack(side="left")
        self._label(row, "%", color=muted, points=self.BODY).pack(side="left", padx=(px(4), 0))
        return row, entry

    def _tolerance_cell(self, cell):
        """The same below its caption, as the fields beside it stand."""
        fields = tk.Frame(cell, bg=self.panel)
        self._way_button(fields).pack(side="left", fill="y", padx=(0, self.px(5)))
        self._entry(fields, self.tolerance, width=6).pack(side="left")
        self._field(self.text("Toleranz %", "Tolerance %"), fields)

    WAY_WIDTH = 42

    def _way_button(self, parent):
        """The sign before the percent as a small round button in the field's colour, as high as the field beside it:
        a click goes on from ≥ to ± to − to + (Fabi's choice C, 26.12.2026). Blue while it is not the usual way."""
        tones, text = self.looks.palette.tones, self.colors.text
        for tone, fill in (("way", self.field), ("way-set", self.active)):
            tones[tone] = (fill, fill, text, mix_color(fill, text, .1))
        holder = tk.Frame(parent, bg=parent.cget("bg"), width=self.px(self.WAY_WIDTH), height=1)
        holder.pack_propagate(False)
        button = holder.button = ttk.Button(holder, command=lambda: self._next_way(button), cursor="hand2",
                                            takefocus=False, padding=0)
        button.pack(fill="both", expand=True)
        button.bind("<Enter>", lambda _event: self._tip_later(button, self._way_tip()), add="+")
        button.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        self.way_buttons.append(button)
        self._paint_ways()
        return holder

    def _way_sign(self):
        return TOLERANCE_SIGNS[self.tolerance_way]

    def _way_word(self):
        """The sign before a percentage in a text, "" for the usual way: "Toleranz 20 %", "Toleranz ±20 %"."""
        return "" if self.tolerance_way == DEFAULT_WAY else self._way_sign()

    def _way_caption(self):
        """Above a row's own percentage: "Toleranz %", or "± %" once the way is another."""
        return f"{self._way_word() or self.text('Toleranz', 'Tolerance')} %"

    def _paint_ways(self):
        """Every sign of the window's tolerance: the buttons, and the rows' own fields (_bounds_panel)."""
        self.way_buttons[:] = [button for button in self.way_buttons if button.winfo_exists()]
        self.way_labels[:] = [label for label in self.way_labels if label.winfo_exists()]
        tone = "way" if self.tolerance_way == DEFAULT_WAY else "way-set"
        for button in self.way_buttons:
            button.configure(text=self._way_sign(), style=self.looks.button(tone, ground_of(button.master), size=self.BODY))
        for label in self.way_labels:
            label.configure(text=self._way_caption())

    def _way_tip(self):
        """(title, text) of the button: what the search shows now, with the numbers of a value of 100."""
        wheel = self.text(" Strg + Mausrad ändert die Toleranz in 5er-Schritten.",
                          " Ctrl + mouse wheel changes the tolerance in steps of 5.")
        typed = self.tolerance.get().strip()
        percent = float(typed.replace(",", ".")) if self._valid_tolerance(typed) else float(DEFAULT_TOLERANCE)
        low, high = (self._number(100 + side * percent) for side in (-1, 1))
        if self.tolerance_way == BOTH_WAYS:
            return (self.text("Nur ähnliche", "Similar ones only"),
                    self.text(f"Zeigt etwas schlechtere und etwas bessere Items: Bei 100 sucht es {low} bis {high}. "
                              "Ein Klick blendet die besseren aus.",
                              f"Shows slightly worse and slightly better items: 100 searches {low} to {high}. A click "
                              "hides the better ones.") + wheel)
        reverse = self.text(" Ist bei einem Mod weniger besser, gilt es andersherum.",
                            " Where less is better on a modifier, it works the other way round.")
        if any(controls.checked.get() and controls.saved_bounds is not None for controls in self.filter_rows):
            reverse += self.text(" Werte mit geschlossenem Schloss bleiben, wie sie sind.",
                                 " Values behind a closed padlock stay as they are.")
        reverse += wheel
        if any(controls.checked.get() and self._top_span(controls) for controls in self.filter_rows):
            reverse = self.text(" T1-Mods sucht es ab dem kleinsten Wert von T1, ohne Toleranz.",
                                " T1 modifiers are searched from the lowest value of T1, without a tolerance.") + reverse
        if self.tolerance_way == OPEN_END and not percent:
            return (self.text("Bessere immer dabei", "Better ones included"),
                    self.text("Zeigt gleich gute und alle besseren Items: Bei 100 sucht es ab 100. Ein Klick begrenzt die "
                              "Suche auch nach oben.",
                              "Shows equal and all better items: 100 searches from 100 on. A click limits the better ones "
                              "as well.") + reverse)
        if self.tolerance_way == OPEN_END:
            return (self.text("Bessere immer dabei", "Better ones included"),
                    self.text(f"Zeigt etwas schlechtere und alle besseren Items: Bei 100 sucht es ab {low}. Ein Klick "
                              "begrenzt die Suche auch nach oben.",
                              f"Shows slightly worse and all better items: 100 searches from {low} on. A click limits "
                              "the better ones as well.") + reverse)
        if self.tolerance_way == NO_BETTER:
            return (self.text("Keine besseren", "No better ones"),
                    self.text(f"Zeigt nur gleich gute und schlechtere Items: Bei 100 sucht es {low} bis 100.",
                              f"Shows only equal and worse items: 100 searches {low} to 100.") + reverse)
        return (self.text("Keine schlechteren", "No worse ones"),
                self.text(f"Zeigt nur gleich gute und bessere Items: Bei 100 sucht es 100 bis {high}.",
                          f"Shows only equal and better items: 100 searches 100 to {high}.") + reverse)

    def _next_way(self, button):
        self._set_way(TOLERANCE_WAYS[(TOLERANCE_WAYS.index(self.tolerance_way) + 1) % len(TOLERANCE_WAYS)])
        self._tip_later(button, self._way_tip())

    def _set_way(self, way):
        """The values follow as after another percentage: not those set by hand or behind a closed padlock."""
        if way == self.tolerance_way:
            return
        self.tolerance_way = way
        self._paint_ways()
        # The end that reaches beyond the best tier is another one then: kept, more tolerance searched less.
        self._follow_window()
        for controls in self.filter_rows:
            if controls.saved_bounds is None and not controls.manual_bounds:
                self._set_bounds(controls)
        if not self.restoring:
            self._query_changed()

    def _tolerance_now(self):
        """(percent, way) as they stand, for _set_tolerance."""
        return self.tolerance.get(), self.tolerance_way

    def _set_tolerance(self, kept):
        percent, way = kept
        self._set_way(way)
        if percent != self.tolerance.get():
            self.tolerance.set(percent)

    def _choice_label(self, choice):
        # Rarities are the game's names: Hybrid writes them in English, "Beliebig" stays a German word (19.12.2026).
        if choice in self.RARITIES and choice[0] != "nonunique":
            return self.terms(choice[1], choice[2], choice[2])
        return self.text(choice[1], choice[2])

    def _choice_key(self, choices, variable):
        label = variable.get()
        return next((choice[0] for choice in choices if label in choice[1:]), choices[0][0])

    def _take_rarity(self):
        """The rarity the search starts with; the item's name shows in its colour."""
        # A unique whose name the catalogue does not know (unidentified, new in a patch) searches its base as unique.
        rarity = {"relic": "unique"}.get(self.listing.rarity, self.listing.rarity)
        rarity = rarity if rarity in ("normal", "magic", "rare", "unique") else "nonunique"
        self.rarity = tk.StringVar(self.window, value=self._choice_label({row[0]: row for row in self.RARITIES}[rarity]))

    def _rarity_key(self):
        return "" if self.listing.unique else self._choice_key(self.RARITIES, self.rarity)

    def _title_color(self):
        rarity = self._rarity_key()
        return rarity_color(rarity if rarity in ("normal", "magic", "rare", "unique") else self.listing.rarity or "normal")

    def _rarity_changed(self, *_):
        if self.title_label is not None:
            self.title_label.configure(fg=self._title_color())
        self._render_empty_slots()
        self._query_changed()

    def _item_title(self):
        card = self.card
        # A card without a base line is the item itself (a currency): its title in the Runbook's language, "Göttliche
        # Sphäre" in German rather than the trade name (L113, 19.12.2026). A gem's card keeps the name of the copy:
        # outside German a German copy goes by the English one ("Ice Nova", not "Eisnova", Review 22.12.2026).
        title = self.listing.base
        if card and card.base:
            title = card.base
        elif card and card.title and (self.language == "de" or not GEM_RARITY.search(self.raw or "")):
            title = card.title
        if self.listing.unique and card and card.title and card.title != title:
            title = f"{card.title} · {title}"
        return title

    def _item_header(self, parent, *, tolerance=True, icon=46, points=16):
        px = self.px
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(8)))
        upper = tk.Frame(hero, bg=self.panel)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        card = self.card
        self.header_upper, self.header_icon, self.header_picture = upper, icon, None
        if chip := self._source_chip(upper):
            # Beside the picture and below whatever else a view puts under the name.
            chip.grid(row=SOURCE_ROW, column=1, columnspan=3, sticky="ew", pady=(px(6), 0))
        if card and card.icon:
            self._header_picture(card.icon)
        heading = self.title_label = self._label(upper, self._item_title(), points=points)
        heading.configure(fg=self._title_color(), font=(self.heading_family, self.pt(points), "bold"))
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self._item_traits(upper)
        self._whatif_header(upper)
        if tolerance:
            # The tolerance applies to every selected modifier; it sits beside the name as in the website's price
            # check.
            cell = tk.Frame(upper, bg=self.panel)
            cell.grid(row=0, column=2, sticky="e", padx=(px(12), 0))
            self._tolerance_cell(cell)
            self.filter_parts.append(cell)
        return hero

    def _header_picture(self, ref):
        """The item's picture beside its name, free on the card without a frame (Fabi, 18.12.2026)."""
        upper = getattr(self, "header_upper", None)
        if upper is None or not upper.winfo_exists() or getattr(self, "header_picture", None) is not None:
            return
        if art := build_icon(upper, ref, self.px(self.header_icon), limit=160):
            picture = tk.Label(upper, bg=upper.cget("bg"), image=art, bd=0, padx=0, pady=0, highlightthickness=0)
            picture.image = art
            rows = SOURCE_ROW + 1 if self.source_chip is not None else 2
            picture.grid(row=0, column=0, rowspan=rows, padx=(0, self.px(12)))
            self.header_picture = picture

    def _item_traits(self, parent):
        """Rune sockets as the game draws them, with the socketed art, and the item's quality."""
        px = self.px
        sockets, quality = market_sockets(self.listing), self.listing.quality
        self.socket_images = []
        if not sockets and not quality:
            return
        # The line takes the header's whole width; only the strip in it, as wide as its text, is clickable.
        line = self.traits_strip = tk.Frame(parent, bg=self.panel)
        line.grid(row=1, column=1, sticky="ew", pady=(px(4), 0))
        strip = tk.Frame(line, bg=self.panel, cursor="hand2")
        strip.pack(side="left")
        ring = mix_color(self.theme.accent, self.colors.muted, .45)
        for art in sockets:
            image = socket_icon(strip, art, px(self.SOCKET_ICON), ring=ring,
                                hollow=mix_color(self.field, "#000000", .55), rim=self.SOCKET_RIM,
                                art=self.SOCKET_ART)
            if image is None:
                continue
            picture = tk.Label(strip, image=image, bg=self.panel, bd=0, padx=0, pady=0, cursor="hand2")
            picture.image = image
            picture.pack(side="left", padx=(0, px(3)))
            self.socket_images.append(picture)
        parts = []
        if sockets:
            filled = sum(art != "" for art in sockets)
            parts.append(self.text(f"{len(sockets)} Sockel" + (f", {filled} belegt" if filled else ""),
                                   f"{len(sockets)} socket{'s' if len(sockets) != 1 else ''}"
                                   + (f", {filled} filled" if filled else "")))
        if quality:
            parts.append(self.text(f"Qualität +{quality} %", f"Quality +{quality}%"))
        self.traits_label = self._label(strip, " · ".join(parts), color=self.colors.muted, points=self.TRAIT_POINTS)
        self.traits_label.configure(cursor="hand2")
        self.traits_label.pack(side="left", padx=(px(4) if self.socket_images else 0, 0))
        label, text = self.traits_label, " · ".join(parts)
        beside = sum(picture.winfo_reqwidth() + px(3) for picture in self.socket_images)
        beside += px(4) if self.socket_images else 0
        width = tkfont.Font(root=self.window, font=label.cget("font")).measure(text)

        def fit(event):
            # In a narrow column with large writing the quality goes to a line of its own, whole.
            room = max(1, event.width - beside)
            shown = text if width <= room else "\n".join(parts)
            if label.cget("text") != shown or label.winfo_pixels(label.cget("wraplength")) != room:
                label.configure(text=shown, wraplength=room)

        line.bind("<Configure>", fit)
        # A click opens the socket and quality filters below.
        for widget in (strip, *strip.winfo_children()):
            widget.bind("<Button-1>", lambda _: self._open_traits())

    def _open_traits(self):
        self._reveal_filters()

    def _reveal_filters(self):
        """Open the further filters and bring them into view: a click on sockets or quality goes there."""
        if self.more_summary is None:
            return
        if not self.more_shown:
            self._toggle_more_filters()
        self.window.update_idletasks()
        offset = self.more_bar.winfo_rooty() - self.body.winfo_rooty()
        self.canvas.yview_moveto(max(0.0, offset / max(1, self.body.winfo_height())))

    def _filter_state(self):
        """Base, rarity, levels, sockets, quality and item states as search state; the widgets for them appear
        when the further filters open."""
        if self.listing.unique:
            # A unique is searched by its name; its rarity stays as it is.
            self.rarity.set(self.text("Relikt", "Relic") if self.listing.rarity == "relic"
                            else self.text("Einzigartig", "Unique"))
        self.initial_rarity = self.rarity.get()
        self.base_choice = tk.StringVar(self.window, value=self.base_values[0][1] if self.base_values else "")
        self.base_field = None
        self.detected_ranges = {}
        level = market_base_level(self.listing)
        detected = {"item_level": level or self.listing.item_level, "required_level": self.listing.required_level}
        # Comparable listings: at least this item level, equippable no later than this item.
        self.level_filters = self._range_vars(self.LEVELS, detected, lower=("item_level",))
        self.detected_ranges["item_level"] = self.listing.item_level
        if level:
            # A base sells by base and item level: lower ones fetch less and stay out of the comparison.
            self.level_filters["item_level"][0].set(True)
        detected = {"sockets": self.listing.sockets, "quality": self.listing.quality}
        self.trait_filters = self._range_vars(self.TRAITS, detected, lower=("sockets", "quality"))
        if self.listing.sockets and self._sockets_price():
            # At least as many sockets: fewer fetch less and stay out of the comparison.
            self.trait_filters["sockets"][0].set(True)
        # Sanctified or fractured, only when the item says so; checked, the search keeps to that state. Fractured is
        # off until one asks for it (Fabi, 28.12.2026).
        self.state_filters = {key: tk.BooleanVar(self.window, value=key != "fractured_item") for key, _, _ in self.STATES
                              if key in self.listing.states and key not in CORRUPTION_STATES}
        # Room for a modifier: a magic base sells by it, a rare is asked for it on demand (chat, 31.12.2026).
        self.open_filters = {side: tk.BooleanVar(self.window, value=market_exact(self.listing))
                             for side in market_open_sides(self.listing)}
        # A corrupted item compares with corrupted listings, any other with uncorrupted ones; checked, with both.
        self.corrupted_item = any(state in CORRUPTION_STATES for state in self.listing.states)
        self.both_corruptions = tk.BooleanVar(self.window, value=False)
        self.corruption_toggle = None
        self.more_shown = False
        self.more_box = None

    def _sockets_price(self):
        """Whether the sockets make the price: a base (normal or magic gear) sells by its sockets, and an Exceptional
        or corrupted item by the sockets it has beyond its base's. Fabi (18.12.2026): an Exceptional Trarthan Cannon
        with three sockets came out at 1 Exalted without the filter, at 18-20 with "Sockel (3)" checked."""
        if self.listing.unique:
            return self._exceptional_unique()
        if self.listing.rarity in BASE_RARITIES and (self.listing.category or "").startswith(BASE_LEVEL_CLASSES):
            return True
        # "Exceptional <base>" (ClientStrings ExceptionalItem) in the name or base line, or a rare with a socket more
        # than its class can have: Fabi's Tasalian Focus with two (20.12.2026) carried no such word. A corruption's
        # socket counts the same.
        return self._extra_sockets()

    def _base_value(self):
        labels = [label for _, label in self.base_values]
        index = labels.index(self.base_choice.get()) if self.base_choice.get() in labels else 0
        return self.base_values[index][0] if self.base_values else None

    def _corruption_check(self, parent):
        """"Auch verderbte" for an uncorrupted item, "Auch unverderbte" for a corrupted one; it stays in sight, as it
        decides which listings the price compares with."""
        label = (("Auch unverderbte", "Auch nicht Corrupted", "Also uncorrupted") if self.corrupted_item else
                 ("Auch verderbte", "Auch Corrupted", "Also corrupted"))
        color = self.CORRUPTED if self.corrupted_item else self.colors.muted
        self.corruption_toggle = ttk.Checkbutton(parent, text=self.terms(*label), variable=self.both_corruptions,
                                                 command=self._query_changed,
                                                 style=self._check(self.panel, color, points=9,
                                                                   bold=self.corrupted_item),
                                                 cursor="hand2", takefocus=False)
        return self.corruption_toggle

    def _corruption_shown(self):
        return self.corruption_toggle is not None and self.corruption_toggle.winfo_exists()

    def _corruption_scope(self):
        """"unverderbt", "verderbt" or both: which listings the price compares with."""
        if self.both_corruptions.get():
            return self.terms("verderbt und unverderbt", "Corrupted oder nicht", "corrupted or not")
        return (self.terms("verderbt", "Corrupted", "corrupted") if self.corrupted_item
                else self.terms("unverderbt", "nicht Corrupted", "uncorrupted"))

    def _corruption_note(self):
        """The scope where it is not the default: an uncorrupted item compares with uncorrupted listings without
        saying so; "verderbt" or both are said (Fabi, 18.12.2026). The further filters still set it."""
        if not self.corrupted_item and not self.both_corruptions.get():
            return ""
        return self._corruption_scope()

    def _item_states(self, parent):
        """Sanctified or fractured, only when the item says so; checked, the search keeps to the same state. The
        corruption check stands here, too, when the view has no bar for it."""
        px, theme = self.px, self.theme
        corruption = not self._corruption_shown()
        if not self.state_filters and not self.open_filters and not corruption:
            return
        badges = tk.Frame(parent, bg=self.panel)
        badges.pack(fill="x", pady=(px(2), 0))
        if corruption:
            self._corruption_check(badges).pack(side="left", padx=(0, px(14)))
        for key, german, english in self.STATES:
            if key not in self.state_filters:
                continue
            color = (theme.accent if key == "sanctified" else self.FRACTURED if key == "fractured_item" else
                     self.CORRUPTED)
            ttk.Checkbutton(badges, text=self.terms(german, english, english), variable=self.state_filters[key],
                            command=self._query_changed,
                            style=self._check(self.panel, color, points=9, bold=True), cursor="hand2",
                            takefocus=False).pack(side="left", padx=(0, px(14)))

        for side, flag in self.open_filters.items():
            ttk.Checkbutton(badges, text=self._open_word(side), variable=flag, command=self._query_changed,
                            style=self._check(self.panel, self.colors.muted, points=9), cursor="hand2",
                            takefocus=False).pack(side="left", padx=(0, px(14)))

    def _open_word(self, side):
        return (self.terms("Präfix frei", "Präfix frei", "Open prefix") if side == "Prefix"
                else self.terms("Suffix frei", "Suffix frei", "Open suffix"))

    def _open_sides(self):
        """The sides a listing needs room on; a modifier tried out there takes the place."""
        taken = {controls.side for controls in self.filter_rows if controls.added and controls.checked.get()}
        return tuple(side for side, flag in self.open_filters.items() if flag.get() and side not in taken)

    def _more_filters(self, parent, *, prices=False, tolerance=False):
        """Base, rarity, status, listing age, levels and item state stay folded, as in the website's price check.
        `prices` adds currency, order and price limits to the fold, `tolerance` the tolerance field; their
        widgets appear on the first opening."""
        px = self.px
        bar = tk.Frame(parent, bg=self.panel)
        bar.pack(fill="x", pady=(px(6) if parent.pack_slaves() else 0, 0))
        self.more_toggle = ttk.Button(bar, command=self._toggle_more_filters, style=self._fold_style(False),
                                      cursor="hand2", takefocus=False)
        # The sign of the Verdict's "Mods & Filter" button.
        self.more_toggle.picture = hud_icon(bar, "modifier", px(16), self.colors.text)
        self.more_toggle.configure(image=self.more_toggle.picture, compound="left", padding=(px(12), px(6)))
        self.more_toggle.pack(side="left")
        self._corruption_check(bar).pack(side="right", padx=(px(10), 0))
        self.more_summary = self._label(bar, color=self.colors.muted, points=self.SMALL)
        self.more_summary.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        self._wrap(self.more_summary)
        self.more_bar = bar
        self.more_parent = parent
        self.more_extras = (prices, tolerance)
        self.more_box = None
        self._show_more_filters(False)

    def _fold_style(self, shown, points=11):
        """The button that opens a part of the window: a grey pill, blue while the part is open."""
        self._fold_tones()
        return self.looks.button("fold-button-open" if shown else "fold-button", self.panel, size=points)

    def _fill_more_filters(self, box):
        px = self.px
        prices, tolerance = self.more_extras
        if tolerance or (prices and len(self.base_values) > 1):
            top = tk.Frame(box, bg=self.panel)
            top.pack(fill="x", pady=(px(10), 0))
            if tolerance:
                cell = tk.Frame(top, bg=self.panel)
                cell.pack(side="left", padx=(0, px(10)))
                self._tolerance_cell(cell)
            if len(self.base_values) > 1:
                cell = tk.Frame(top, bg=self.panel)
                cell.pack(side="left", fill="x", expand=True)
                self._base_combo(cell)
        elif len(self.base_values) > 1:
            cell = tk.Frame(box, bg=self.panel)
            cell.pack(fill="x", pady=(px(10), 0))
            self._base_combo(cell)
        self._scope(box)
        # Levels, sockets and quality side by side; a narrow window wraps them into two rows.
        ranges = self.range_row = FlowRow(box, bg=self.panel, gap=px(10), distribute=True, max_columns=4,
                                          balance=True)
        ranges.pack(fill="x", pady=(0, px(8)))
        self._draw_ranges(ranges, self.LEVELS, self.level_filters)
        self._draw_ranges(ranges, self.TRAITS, self.trait_filters)
        self._item_states(box)
        if prices:
            self._price_controls(box)

    def _base_combo(self, cell):
        self.base_field = self._combo(cell, tuple(label for _, label in self.base_values), variable=self.base_choice,
                                      width=19)
        self._field(self.text("Basis", "Base"), self.base_field)

    def _show_more_filters(self, shown):
        self.more_shown = shown
        caption = self.text(*self.MORE_CAPTION)
        self.more_toggle.configure(text=f"{caption}  {'▾' if shown else '▸'}", style=self._fold_style(shown))
        if shown:
            if self.more_box is None:
                self.more_box = tk.Frame(self.more_parent, bg=self.panel)
                self._fill_more_filters(self.more_box)
            self.more_box.pack(fill="x", after=self.more_bar)
        elif self.more_box is not None:
            self.more_box.pack_forget()
        self._summarize_more_filters()

    def _toggle_more_filters(self):
        self._show_more_filters(not self.more_shown)

    def _more_filter_parts(self):
        """The filters besides the modifiers that still narrow the search."""
        parts = []
        if self._base_value():
            parts.append(self.base_choice.get())
        if not self.listing.unique and self.rarity.get() != self.initial_rarity:
            parts.append(self.rarity.get())
        if self._choice_key(self.STATUSES, self.availability) != self.STATUSES[0][0]:
            parts.append(self.availability.get())
        if self._choice_key(self.LISTED, self.listed):
            parts.append(self.listed.get())
        for choices, ranges in ((self.LEVELS, self.level_filters), (self.TRAITS, self.trait_filters)):
            for key, german, english in choices:
                checked, lower, upper = ranges[key]
                if checked.get():
                    bounds = span_text(lower.get().strip(), upper.get().strip(), self.language)
                    parts.append(f"{self.text(german, english)} {bounds}")
        parts.extend(self.terms(german, english, english) for key, german, english in self.STATES
                     if key in self.state_filters and self.state_filters[key].get())
        parts.extend(map(self._open_word, self._open_sides()))
        return parts

    def _summarize_more_filters(self):
        """While folded, the bar names the filters that still narrow the search."""
        summary = getattr(self, "more_summary", None)
        if summary is None:
            return
        summary.configure(text="" if self.more_shown else " · ".join(self._more_filter_parts()))

    def _scope(self, parent):
        px = self.px
        scope = tk.Frame(parent, bg=self.panel)
        scope.pack(fill="x", pady=(px(10), px(10)))
        for column, label in enumerate((self.text("Seltenheit", "Rarity"), "Status",
                                        self.text("Gelistet", "Listed"))):
            scope.columnconfigure(column, weight=1, uniform="scope")
            cell = tk.Frame(scope, bg=self.panel)
            cell.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(10), 0))
            if column == 0:
                if self.listing.unique:
                    fixed = self.rarity.get()
                    widget = self.rarity_field = self._combo(cell, (fixed,), variable=self.rarity, width=12)
                    widget.configure(state="disabled")
                else:
                    widget = self.rarity_field = self._combo(cell, tuple(map(self._choice_label, self.RARITIES)),
                                                             variable=self.rarity, width=12)
            elif column == 1:
                widget = self._combo(cell, tuple(map(self._choice_label, self.STATUSES)),
                                     variable=self.availability, width=16)
            else:
                widget = self._combo(cell, tuple(map(self._choice_label, self.LISTED)), variable=self.listed,
                                     width=16)
            self._field(label, widget)

    LEVELS = (("item_level", "Gegenstandsstufe", "Item level"),
              ("required_level", "Benötigte Stufe", "Required level"))

    def _range_vars(self, choices, detected, *, lower):
        """A checked state with Min and Max per choice, prefilled from the item: `lower` keys as minimum, others as
        maximum; each range filters the search once it is turned on or edited. {key: (checked, minimum, maximum)}."""
        filters = {}
        self.detected_ranges.update(detected)
        for key, _, _ in choices:
            value = detected[key]
            checked = tk.BooleanVar(self.window, value=False)
            minimum = tk.StringVar(self.window, value=str(value) if value and key in lower else "")
            maximum = tk.StringVar(self.window, value=str(value) if value and key not in lower else "")
            for variable in (minimum, maximum):
                self._watch(variable, lambda *_, checked=checked: self._level_edited(checked))
            filters[key] = (checked, minimum, maximum)
        return filters

    def _draw_ranges(self, parent, choices, filters):
        """A checkbox with Min and Max per choice; the caption names the item's own value in brackets."""
        px = self.px
        for key, german, english in choices:
            tile = tk.Frame(parent, bg=self.panel)
            value = self.detected_ranges.get(key)
            shown = self.text(f"{value} %", f"{value}%") if key == "quality" and value else value
            caption = self.text(german, english) + (f" ({shown})" if value else "")
            checked, minimum, maximum = filters[key]
            ttk.Checkbutton(tile, text=caption, variable=checked, command=self._query_changed,
                            style=self._check(self.panel, points=9), cursor="hand2",
                            takefocus=False).pack(fill="x", pady=(0, px(3)))
            fields = tk.Frame(tile, bg=self.panel)
            fields.pack(fill="x")
            for label, variable in (("Min", minimum), ("Max", maximum)):
                cell = tk.Frame(fields, bg=self.panel)
                cell.pack(side="left", padx=(0, px(6)))
                self._field(label, self._entry(cell, variable, width=6))

    def _level_edited(self, checked):
        if self.restoring:
            return
        checked.set(True)
        self._query_changed()

    def _level_ranges(self):
        ranges = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.level_filters.items() if checked.get()}
        try:
            for levels in ranges.values():
                market_level_bounds(levels)
        except ValueError:
            raise ValueError(self.text("Stufen sind ganze Zahlen von 1 bis 100, Min nicht über Max.",
                                       "Levels are whole numbers from 1 to 100, with min not above max.")) from None
        traits = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.trait_filters.items() if checked.get()}
        try:
            market_level_bounds(traits.get("sockets"), 0, 6)
            market_level_bounds(traits.get("quality"), 0, 100)
        except ValueError:
            raise ValueError(self.text("Sockel sind ganze Zahlen von 0 bis 6, Qualität von 0 bis 100, Min nicht über Max.",
                                       "Sockets are whole numbers from 0 to 6, quality from 0 to 100, with min not "
                                       "above max.")) from None
        return {**ranges, **traits}

    def _league_choices(self):
        saved = (self.listing.league, self.previous_league, self.league.get())
        names = [name for value in saved if (name := trade_league_name(value))]
        return tuple(dict.fromkeys((*self.available, *names)))

    def _retire_previous_league(self):
        """The saved league gives way to the new season's league once GGG's live list is in: when the saved
        league has ended, or a new league leads the list since it was saved. Hardcore stays Hardcore."""
        previous, available = self.previous_league, self.available
        if not previous or not available or not trade_leagues.live:
            return None
        if previous in available and self.previous_season in ("", available[0]):
            return None
        self.previous_league = None
        hardcore = tuple(name for name in available if name.casefold().startswith(("hc ", "hardcore")))
        return hardcore[0] if hardcore and previous.casefold().startswith(("hc ", "hardcore")) else available[0]

    def _update_league_choices(self):
        self.available, pending = trade_leagues.snapshot()
        self.league_job = self.window.after(150, self._update_league_choices) if pending else None
        if pending:
            return
        season_league = self._retire_previous_league()
        item_league = self.listing.league if self.listing else None
        if not self.previous_league and not item_league and not self.league_touched and self.available:
            self.league.set(season_league or self.available[0])
            if self.listing:
                self._invalidate_results()
        if self.open_search_waits:
            self.open_search_waits = False
            self.search_on_open()


    def _build_controls(self):
        """The search state of every modifier of the item, in the order the rows list them."""
        # The open window takes the next item: a new row must not read its bounds from the previous unique's rolls
        # (a ring's 20 % rarity after Greed's Embrace searched from 38 %, Review 22.12.2026). _check_rolls sets them.
        self.rolls, self.unique_choice, self.open_enchants = {}, None, frozenset()
        self.tops, self.shares = {}, {}
        if market_exact(self.listing):
            from poe2_price_exact import part_shares, top_spans, total_shares

            self.tops = top_spans(self.listing)
            self.shares = {**total_shares(self.listing, self.raw or ""), **part_shares(self.listing)}
        self.hybrids = market_hybrids(self.listing)
        rows = self.item_rows = market_default_filters(self.listing)
        self.affix_details = market_affix_details(self.listing)
        self.key_rows = market_key_rows(self.listing)
        # {rune line: (rune, whether it is the rune's first line)}; the first line names the rune.
        self.rune_lines = {line: (rune, index == 0) for rune in market_runes(self.listing)
                           for index, line in enumerate(rune.lines)}
        for row in rows:
            self._new_controls(row, side=self._section_of(row))
        # Computed from the item; created last, so the modifier rows keep their order. As in Exiled Exchange 2,
        # total elemental resistance, total life and total DPS start checked and stand in for their lines.
        preset = market_preselected_totals(self.listing)
        for row in market_map_filters(self.listing):
            self._new_controls(replace(row, selected=row.id in preset), side="map", tier="")
        # The DPS the weapon is compared by (physical, elemental or total) stands in for its damage lines.
        compared = market_dps_choice(self.listing)
        for row in market_weapon_filters(self.listing):
            covers = market_dps_covers(self.listing) if row.id == compared else ()
            controls = self._new_controls(replace(row, selected=row.id in preset), side="weapon", tier="",
                                          covers=covers)
            if controls.checked.get():
                self._stand_in(controls)
        # The armour piece's total Armour, Evasion or Energy Shield, whichever lines give it: checked, it takes the
        # place of those lines in the search.
        for row in market_defence_filters(self.listing):
            controls = self._new_controls(replace(row, selected=row.id in preset), side="defence", tier="",
                                          covers=market_defence_covers(self.listing, row.id))
            # A defence total can be fixed, too, in every view: the padlock searches from the item's own value on.
            controls.roll = int(row.text.rpartition(": ")[2])
            if controls.checked.get():
                self._stand_in(controls)
        for total in market_offered_totals(self.listing):
            controls = self._new_controls(replace(total.row, selected=total.row.id in preset), side="pseudo",
                                          tier="pseudo", total=total)
            if controls.checked.get():
                self._stand_in(controls)
        self._check_rolls()
        self._check_every_modifier()
        self._start_on_list()
        self.first_checks = self.selected_modifiers()
        # Opened from a smaller view: the modifiers stay as they were chosen there.
        for controls in self.filter_rows:
            if controls.modifier.id in self.selection:
                controls.checked.set(self.selection[controls.modifier.id])

    def _every_modifier(self):
        """Whether this check is one of a copied item with "Alle Mods auswählen" switched on."""
        return bool(self.raw) and self.listing is not None and takes_every_modifier(getattr(self.app, "prefs", None))

    def _start_on_list(self):
        """A view whose first list is the item's own lines searches by them (poe2_price_detail.DetailMixin)."""

    def _check_every_modifier(self):
        """Every modifier of the item in the search, but no rune, which anyone can put in. With a Pseudo list its rows
        are checked, as in Exiled Exchange 2: each defence, the DPS the weapon is compared by and each total in place of
        the lines they count, then the lines nothing counts (Fabi, 27.12.2026: gloves had every line checked beside
        unchecked totals). Without one each modifier goes by its own line. A resistance above 75 % goes by its own total
        as well. A unique keeps its rolls (_check_rolls), a waystone its tier."""
        if not self._every_modifier() or self.listing.unique or self.listing.category == "map.waystone":
            return
        # What the search starts with by itself decides whether there is a list, and none of its totals goes.
        self._take_every_modifier(says_more(self.filter_rows, self.listing.rarity == "rare"))

    def _take_every_modifier(self, listed):
        """Every modifier checked, but no rune; `listed`: by the rows of the Pseudo list."""
        before = {id(row) for row in self.filter_rows if row.checked.get()}
        for controls in self.filter_rows:
            controls.checked.set(False)
            controls.replaced = ()
        alone = market_alone_resistances(self.listing)
        chosen = [controls for controls in self.filter_rows if controls.modifier.id in alone]
        if listed:
            compared = (market_dps_choice(self.listing), market_dps_beside(self.listing))
            chosen += [controls for controls in pseudo_rows(self.filter_rows) if controls not in chosen and (
                id(controls) in before or not controls.total.rune_only if controls.total else controls.side == "defence"
                or controls.side == "weapon" and controls.modifier.id in compared)]
        for controls in self.filter_rows:
            controls.checked.set(controls.side not in (*self.COMPUTED, "rune"))
        for controls in chosen:
            controls.checked.set(True)
            self._stand_in(controls)

    def _check_rolls(self):
        """A unique compares by its rolls in every view (Fabi, 18.12.2026): each line that rolls within a range is
        checked and searched fixed from its own roll on, a top roll at exactly its value; a corrupted implicit is
        checked as well. Still one search: the lines are filters of it. The tolerance comes second (Fabi, 21.12.2026):
        a unique's price follows its rolls, 16 of 14-17 sells for clearly more than 15, so a search from 15 mixes in
        cheaper copies. The padlock of a row, or "Feste Werte mit Toleranz" when too few listings come, searches from
        the own roll less the tolerance of its range."""
        self.rolls, self.unique_choice = {}, None
        self.open_enchants = frozenset()
        if not self.listing.unique:
            return
        from poe2_price_verdict import Selection, corruption_enchants, unique_search

        rolls, corrupted = unique_search(self.listing)
        if not rolls and not corrupted:
            return
        self.rolls, self.unique_choice = rolls, Selection(frozenset(rolls) | corrupted, frozenset(), {})
        self.open_enchants = corruption_enchants(self.listing)
        for controls in self.filter_rows:
            if controls.modifier.id in self.open_enchants:
                self._set_bounds(controls)
            if controls.modifier.id in self.unique_choice.checked:
                controls.checked.set(True)
            if (roll := rolls.get(controls.modifier.id)) is not None:
                controls.roll = roll.value
                self._set_bounds(controls)
                self._fix_roll(controls)

    def _top_rolls(self):
        """"Ausweichwert 125/125" of each line of a unique at its best roll (Roll.perfect), in the order of the rows."""
        return [f"{short_label(self._row_text(controls.modifier))} {self._number(roll.value)}/{self._number(roll.high)}"
                for controls in self.filter_rows
                if (roll := self.rolls.get(controls.modifier.id)) is not None and roll.perfect
                and self._rates_roll(controls)]

    def _rates_roll(self, controls):
        from poe2_price_verdict import rates_roll

        return rates_roll(self.listing, controls.modifier, self.rolls[controls.modifier.id])

    def _fix_roll(self, controls):
        """A unique's roll searched fixed from its own value on (Fabi, 21.12.2026); the tolerance's bounds wait behind
        the padlock (_toggle_lock). A top roll searches exactly its value anyway."""
        roll = self.rolls.get(controls.modifier.id)
        if roll is None or roll.perfect:
            return
        controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
        self._write_fixed(controls, roll)

    def _write_fixed(self, controls, roll):
        from poe2_price_verdict import fixed_bounds

        self._write_bounds(controls, *map(self._number, fixed_bounds(roll)))

    def selected_modifiers(self):
        return {controls.modifier.id: controls.checked.get() for controls in self.filter_rows}

    def _filters(self, parent, *, heading=True, wells=None):
        """The modifiers in one of two lists, "Pseudo" or "Base Item" (MOD_LISTS), the same in every view (Fabi,
        25.12.2026). Without `heading` the view names the modifiers itself and offers the tolerance and the free
        affixes its own way. The tiles of hidden desecrated modifiers stand in `wells`, else above the list."""
        px = self.px
        lists = self._mod_lists()
        if self.mod_list not in lists:
            self.mod_list = self.FIRST_LIST if self.FIRST_LIST in lists and not self.listing.unique else "base"
        if heading:
            fold = self.mods_card = CardFold(self, parent, "", "detailed", self._mod_count, self._mods_folded,
                                             lists=lists, chosen=self.mod_list, pick=self.show_mods)
            tools, parent = fold.tools, fold.body
            # The tolerance widens every selected modifier: it stands above them (as in the Verdict).
            self._tolerance_field(tools)[0].pack(side="right", padx=(px(18), 0))
            if not self.listing.unique:
                self.empty_switch = Switch(tools, self.looks, self.text("Leere Affixe einblenden", "Show empty affixes"),
                                           self.show_empty, self._toggle_empty)
        elif len(lists) > 1:
            self.mod_titles = TitleButtons(self, parent, lists, self.mod_list, self.show_mods)
            self.mod_titles.pack(anchor="w", pady=(px(4), px(4)))
        self.veiled_pools = {}
        for side in dict.fromkeys(veiled_sides(self.listing)):
            from poe2_well_tile import WellTile

            self.veiled_pools[side] = WellTile(self, wells or parent, side, ground=self.shell if wells else self.panel,
                                               pady=(0, px(10)) if wells else (px(7), 0))
        self.mod_box = tk.Frame(parent, bg=self.panel)
        self.mod_box.pack(fill="x", pady=(px(3), 0))
        self.affix_sections = self.base_box = self.pseudo_list = None
        if self.veiled_pools:
            # The picks of the Well of Souls are drawn with the item's own lines.
            self._base_rows()
        self._draw_mods()
        self._refresh_filters()
        # The placeholder of a hidden desecrated modifier has its own row above.
        count = market_trade_unmatched(self.listing) - len(veiled_sides(self.listing))
        if count:
            unknown = tk.Frame(parent, bg=self.panel)
            unknown.pack(fill="x", pady=(px(8), 0))
            content = tk.Frame(unknown, bg=self.panel)
            toggle = self._button(unknown, self.text(f"Ohne eindeutigen Handelsfilter ({count})",
                                                     f"No verified trade filter ({count})"),
                                  lambda: content.pack_forget() if content.winfo_manager() else content.pack(fill="x"))
            toggle.configure(image=self._caret(), compound="right")
            toggle.pack(anchor="w")
            lines = [line for line in market_unmatched_lines(self.listing) if not veiled_side(line)]
            for line in display_lines(lines, self.language):
                label = self._label(content, line, points=9)
                label.pack(fill="x")
                self._wrap(label)

    def _mod_lists(self):
        """{key: title} of the lists this item has: "Pseudo" only with a total to show (Fabi, 27.12.2026), and then
        for as long as the item is here."""
        self.pseudo_tab = self.pseudo_tab or says_more(self.filter_rows, self.listing.rarity == "rare", self._twin)
        has = self.pseudo_tab
        return {key: self.terms(*title) for key, title in self.MOD_LISTS if key == "base" or has}

    def show_mods(self, key):
        """One of the two lists in the place of the other. Both show the one search, so nothing is searched anew, unless
        a searched line has a twin on other bases, which only "Pseudo" asks for (market_twins): then it returns True."""
        if key == self.mod_list or key not in self._mod_lists():
            return False
        before = self._asked()
        self.mod_list = key
        anew = self._asked() != before
        self.pseudo_seen.clear()
        if self.mod_box is None or not self.mod_box.winfo_exists():
            if anew:
                self._query_changed()
            return anew
        if self.mods_card is not None:
            self.mods_card.choose(key)
        if self.mod_titles is not None:
            self.mod_titles.chosen = key
        self._draw_mods()
        (self._query_changed if anew else self._refresh_filters)()
        self._fit_to_content()
        return anew

    def _asked(self):
        """The search the view would send now, None for bounds that are no numbers."""
        try:
            return self._criteria()
        except ValueError:
            return None

    def _twin(self, controls):
        """The other kind the row's stat has on other bases: "implicit.stat_1" of "explicit.stat_1", else None."""
        added = tuple(row.modifier for row in self.filter_rows if row.added and row.checked.get())
        row = controls.modifier
        key = market_summed_filter(row)
        # A fractured line beside an ordinary one of the same stat: one filter searches the sum of both.
        lines = [other for other in self.filter_rows if other is controls or key and other.checked.get()
                 and market_summed_filter(other.modifier) == key]
        try:
            numbers = [_market_number(line.minimum.get()) for line in lines]
        except (AttributeError, ValueError):
            numbers = [None]
        least = None if None in numbers else sum(numbers)
        return market_twin(self.listing, market_twins(self.listing, added), key or row.id, least)

    def _finds_twin(self, controls):
        """The twin the open list searches with the row, None where its search leaves it out."""
        twin = self._twin(controls) if self.mod_list == "pseudo" else None
        if twin and controls.checked.get():
            asked = self._asked()
            if asked is None or twin not in {row["id"] for group in asked[1]["query"]["stats"] for row in group["filters"]}:
                return None
        return twin

    def _draw_mods(self):
        """The chosen list, drawn before the other leaves, so the card is never empty. The item's own lines are drawn
        the first time they are asked for and stay, the totals anew each time: what they hold follows the search."""
        old = self.pseudo_list
        if self.mod_list == "pseudo":
            card = RoundCard(self.mod_box, self.looks, fill=self.main_tile, ground=self.panel, padx=11, pady=5)
            self.pseudo_list = PseudoList(self, card)
            self.pseudo_list.pack(fill="x")
            self.pseudo_list.card = card
            if self.base_box is not None:
                self.base_box.pack_forget()
            card.pack(fill="x", pady=(self.px(7), 0))
        else:
            if self.base_box is None:
                self._base_rows()
            self.pseudo_list = None
            if old is not None:
                old.card.pack_forget()
            self.base_box.pack(fill="x")
        if old is not None:
            old.card.destroy()
        if self.mod_titles is not None:
            self.mod_titles.paint(True, arrow=False)
        if self.empty_switch is not None:
            # Free prefixes and suffixes belong to the item's own lines.
            if self.mod_list == "base":
                self.empty_switch.pack(side="right")
            else:
                self.empty_switch.pack_forget()
            self.mods_card.beside = None
            self.window.after_idle(self.mods_card._place_tools)

    def _line_text(self, line):
        return _display_line(line, self.language)

    def _base_rows(self):
        """The item's own lines by section: implicit, prefixes and suffixes in a light tile, the rest in a quiet one
        below (Fabi's choice C, 26.12.2026). Only the picture has this order, the search keeps its own
        (filter_rows)."""
        self.base_box = tk.Frame(self.mod_box, bg=self.panel)
        self.affix_sections, self.sections_shown = {}, None
        self.main_card = RoundCard(self.base_box, self.looks, fill=self.main_tile, ground=self.panel, padx=11, pady=10)
        self.side_card = RoundCard(self.base_box, self.looks, fill=self.tile, ground=self.panel, padx=11, pady=6)
        for key, german, english in self.MAIN_SECTIONS:
            self._mod_section(self.main_card, key, self.text(german, english), True)
        for key, german, english in self.SIDE_SECTIONS:
            self._mod_section(self.side_card, key, self.text(german, english), False)
        for controls in self.filter_rows:
            if controls.total is None:
                self._draw_row(controls, self.affix_sections[self._section_key(controls)].rows)
        for side in self.veiled_pools:
            self._veiled_row(self.affix_sections[side.capitalize()].rows, side)
        # A group nothing of which is searched starts folded, so the window opens small (Fabi, 26.12.2026); one drawn
        # again keeps what it was.
        for key, section in self.affix_sections.items():
            if section.rows.winfo_children():
                self.group_shown.setdefault(key, section.rows.main or any(
                    controls.group == key and controls.checked.get() for controls in self.filter_rows))
        self._whatif_ghosts()
        self._render_empty_slots()

    def _section_of(self, row):
        return self.affix_details.get(row.id, ("other", ""))[0]

    def _section_key(self, controls):
        """The section a row stands in. A modifier of the item whose side is unknown stays among the main ones; on a
        unique with prefixes or suffixes its own lines are the "other" ones."""
        if controls.side != "other" or controls.modifier.id.partition(".")[0] not in EXPLICIT_GROUPS:
            return controls.side
        sided = self.listing.unique and (self.veiled_pools or any(
            other.side in ("Prefix", "Suffix") for other in self.filter_rows))
        return "other" if sided else "loose"

    def _mod_section(self, card, key, title, main):
        """A group of rows on one of the two tiles under its heading, with a place for its free slots. `rows` says how
        its rows are written: large and bold on the light tile (`main`), small on the quiet one."""
        ground = card.body.cget("bg")
        section = self.affix_sections[key] = tk.Frame(card.body, bg=ground)
        section.heading = GroupHead(self, section, key, title, main)
        section.rows, section.empty = tk.Frame(section, bg=ground), tk.Frame(section, bg=ground)
        section.rows.key, section.rows.main = key, main
        section.rows.points = self.MAIN_POINTS if main else self.SIDE_POINTS

    def _toggle_group(self, key):
        """A click on a group's heading folds it or opens it; it stays so while the window shows this item."""
        self.group_shown[key] = not self.group_shown.get(key, True)
        self._arrange_sections()
        self._fit_to_content()

    def _open_searched_groups(self):
        """A box checked in a folded group ("Standard", every modifier, a total giving back its lines) opens it, so
        nothing is searched out of sight. Unchecking folds nothing."""
        checked = {}
        for controls in self.filter_rows:
            if controls.group and controls.checked.get():
                checked.setdefault(controls.group, set()).add(controls.modifier.id)
        opened = [key for key, shown in self.group_shown.items()
                  if not shown and checked.get(key, set()) - self.group_checked.get(key, set())]
        self.group_checked = checked
        self.group_shown.update(dict.fromkeys(opened, True))
        if opened:
            self._arrange_sections()
        for section in self.affix_sections.values():
            section.heading.refresh()

    def _covered_rows(self):
        """The item's unchecked lines that a checked total, DPS or defence stands in for, in the order of the rows."""
        covered = covered_lines(self.filter_rows)
        return tuple(controls for controls in self.filter_rows
                     if controls.side not in self.COMPUTED and not controls.added and not controls.checked.get()
                     and controls.modifier.id in covered)

    def _mark_covered(self):
        """The lines a checked total, DPS or defence counts stay in the list, muted, with a small "in Σ enthalten"
        below their text: the search leaves them to the total. Checking one drops the total instead
        (_checked_changed), so nothing filters twice (Fabi, 18.12.2026; before, a compact view folded them away).
        On the quiet tile only what is searched is written in the light colour."""
        if not self.affix_sections:
            return
        covered = {id(controls) for controls in self._covered_rows()}
        px = self.px
        for controls in self.filter_rows:
            caption = controls.caption
            if caption is None or not caption.winfo_exists():
                continue
            inside = id(controls) in covered
            color = self.colors.muted if inside or controls.quiet and not controls.checked.get() else self.theme.text
            if caption.cget("fg") != color:
                caption.configure(fg=color)
            if controls.side in self.COMPUTED:
                continue
            tag = controls.covered_tag
            if inside and (tag is None or not tag.winfo_exists()):
                tag = controls.covered_tag = self._tag(controls.tile, self.text("in Σ enthalten", "counted in Σ"),
                                                       self.colors.muted,
                                                       on_click=lambda controls=controls: self._flip(controls))
            if tag is not None and tag.winfo_exists():
                if inside:
                    tag.grid(row=2, column=2, sticky="w", pady=(px(1), px(1)))
                else:
                    tag.grid_remove()

    def _tier_text(self, tier):
        muted = self.colors.muted
        if type(tier) is int:
            return f"T{tier}", self.theme.text
        if tier in self.TIERS:
            color = self.CORRUPTED if tier == "corrupted" else self.theme.accent if tier == "sanctified" else muted
            return self.terms(*self.TIERS[tier], self.TIERS[tier][1]), color
        return ("–" if tier is None else ""), muted

    def _row_start(self, tile, checked, tier, rows=None, *, fractured=False):
        """Checkbox and tier column, shared by modifier rows and free slots so their texts line up.

        A fractured modifier shows its tier in the fractured colour. On the quiet tile (`rows`, _mod_section) and for
        an implicit the heading says what the rows are; only a corrupted or sanctified one says that in front of it."""
        ground = tile.cget("bg")
        px, quiet = self.px, rows is not None and not rows.main
        said = tier not in ("corrupted", "sanctified") and (quiet or rows is not None and rows.key == "implicit")
        tile.columnconfigure(1, minsize=0 if said and quiet else self._tier_room())
        tile.columnconfigure(2, weight=1)
        toggle = ttk.Checkbutton(tile, variable=checked, command=self._query_changed,
                                 style=self._check(ground, gap=False, tinted=not quiet),
                                 cursor="hand2" if checked else "",
                                 state="normal" if checked else "disabled", takefocus=False)
        toggle.grid(row=0, column=0, sticky="w", pady=px(1 if quiet else 3))
        text, color = self._tier_text(tier)
        column = tk.Label(tile, text="" if said else text, anchor="w", bg=ground,
                          fg=self.FRACTURED if fractured else color, bd=0, padx=0, pady=0,
                          font=(self.family, self.pt(9), "bold"))
        column.grid(row=0, column=1, sticky="w", padx=(px(5), px(4)))
        return toggle

    def _tier_room(self):
        """The width of the tier column: "Impl." in the writing chosen and a fixed gap, so all texts begin in one line
        whatever tier stands before them."""
        if self.tier_room is None:
            font = tkfont.Font(root=self.window, font=(self.family, self.pt(9), "bold"))
            widest = max(font.measure(self.terms(*names, names[1])) for names in self.TIERS.values())
            self.tier_room = max(self.px(42), widest + self.px(5 + 8))
        return self.tier_room

    def _arrange_sections(self):
        """Only the groups that hold something, in their order, folded or open, and only the tiles that hold a group."""
        px, sections = self.px, self.affix_sections
        shown = {key: (bool(section.rows.winfo_children()), bool(section.empty.winfo_children()),
                       self.group_shown.get(key, True)) for key, section in sections.items()}
        if shown == self.sections_shown:
            return
        self.sections_shown = shown
        for card, keys in ((self.main_card, self.MAIN_SECTIONS), (self.side_card, self.SIDE_SECTIONS)):
            first, keys = True, [key for key, *_names in keys]
            for key in keys:
                section, (*filled, opened) = sections[key], shown[key]
                for part in (section, section.rows, section.empty, section.heading):
                    part.pack_forget()
                if not any(filled):
                    continue
                # Modifiers of unknown side standing alone need no name: the card has it already.
                if first and key == "loose":
                    opened = True
                else:
                    if key == "loose":
                        # Below the implicit alone nothing speaks of sides: they are the explicit ones.
                        section.heading.retitle(section.heading.title if any(shown["Prefix"][:2] + shown["Suffix"][:2])
                                                else self.text("Explizit", "Explicit"))
                    section.heading.show(opened)
                    section.heading.pack(fill="x", pady=(0, px(3) if card is self.main_card and opened else 0))
                for part, used in zip((section.rows, section.empty), filled):
                    if used and opened:
                        part.pack(fill="x")
                if card is self.side_card:
                    # Folded groups stand close, an open one keeps off the next.
                    section.pack(fill="x", pady=(0, px(5) if opened else 0))
                else:
                    section.pack(fill="x", pady=(0 if first else px(12), 0))
                first = False
            card.pack_forget()
            if not first:
                card.pack(fill="x", pady=(px(7), 0))

    def _toggle_empty(self):
        if self.show_empty.get():
            self.group_shown.update(Prefix=True, Suffix=True)
            self.show_mods("base")
        self._render_empty_slots()

    def _free_slots(self):
        """Free prefix and suffix slots up to the chosen rarity: {side: count}, only sides with affix choices."""
        rarity = self._rarity_key()
        limits = market_affix_limits(self.listing, rarity) if rarity else {}
        hidden = veiled_sides(self.listing)
        free = {}
        for side in ("Prefix", "Suffix"):
            # Advanced text names each affix: a hybrid of two lines takes one slot, rarity as prefix and suffix two.
            own = market_affix_slots(self.listing, side)
            if own is None:
                own = (sum(controls.side == side and not controls.added for controls in self.filter_rows)
                       + market_summed_slots(self.listing).count(side)
                       + hidden.count(side.casefold()))
            added = [controls for controls in self.filter_rows if controls.side == side and controls.added]
            # The offers of the Well stand for the hidden modifier, which counts already: three of them took the free
            # slots away (feedback 25.12.2026). Without it, removed to try something, they stand for one.
            offers = sum(bool(controls.modifier.well) for controls in added)
            used = own + len(added) - offers + (offers > 0 and side.casefold() not in hidden)
            if market_affix_choices(self.listing, side, self.language):
                free[side] = max(0, limits.get(side, 0) - used)
        return free

    def _render_empty_slots(self):
        """Free prefix and suffix slots up to the chosen rarity, each ready for a modifier from the affix database."""
        if not self.affix_sections:
            self._slots_changed()
            return
        free = self._free_slots() if self.show_empty.get() else {}
        for side in ("Prefix", "Suffix"):
            box = self.affix_sections[side].empty
            for child in box.winfo_children():
                child.destroy()
            if free.get(side):
                choices = market_affix_choices(self.listing, side, self.language)
                for _ in range(free[side]):
                    self._empty_slot(box, side, choices)
        self._arrange_sections()
        self._slots_changed()

    def _slots_changed(self):
        """A view names the free affixes in its fold."""

    def _empty_slot(self, parent, side, choices):
        ground = parent.cget("bg")
        px, theme = self.px, self.theme
        muted = self.colors.muted
        holder = tk.Frame(parent, bg=ground)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=ground)
        tile.pack(fill="x", pady=px(1))
        self._row_start(tile, None, "")
        caption = self.text("Freies Präfix", "Open prefix") if side == "Prefix" else self.text("Freies Suffix", "Open suffix")
        self._label(tile, caption, color=muted, points=self.MAIN_POINTS).grid(row=0, column=2, sticky="w")
        labels = tuple(row.text for row in choices)
        hint = self.text("+ Mod hinzufügen …", "+ Add modifier …")
        field = holder.field = self._combo(tile, labels, width=38, readonly=False)
        field.set(hint)
        field.configure(foreground=muted)
        field.grid(row=0, column=3, columnspan=3, sticky="e")
        # Suggestions while typing; the arrow still lists every modifier of this side.
        hints = holder.hints = tk.Frame(tile, bg=self.field)
        shown = SimpleNamespace(rows=(), index=0)

        def matching(text):
            words = text.casefold().split()
            rows = [row for row in choices if words and all(word in row.text.casefold() for word in words)]
            # Whole words first, then the shortest text: "leben" lists "+# zu maximalem Leben" before longer lines.
            return sorted(rows, key=lambda row: (sum(f" {word}" not in f" {row.text.casefold()}" for word in words),
                                                 len(row.text)))

        def mark(position):
            shown.index = position
            for index, label in enumerate(hints.winfo_children()):
                label.configure(bg=self.active if index == position else self.field)

        def show(rows):
            if not hints.winfo_exists():
                return
            for child in hints.winfo_children():
                child.destroy()
            shown.rows, shown.index = tuple(rows[:8]), 0
            if not shown.rows:
                hints.grid_remove()
                return
            for position, row in enumerate(shown.rows):
                label = tk.Label(hints, text=row.text, anchor="w", bg=self.field, fg=theme.text, bd=0,
                                 padx=px(7), pady=px(3), font=(self.family, self.pt(10)), cursor="hand2")
                label.pack(fill="x")
                label.bind("<Button-1>", lambda _, row=row: choose(row))
                # Only a moving mouse marks a suggestion: the list opening under a resting pointer sends <Enter>
                # too, and Enter then took that row instead of the first (VM, 18.12.2026).
                label.bind("<Motion>", lambda _, position=position: mark(position))
            mark(0)
            hints.grid(row=1, column=3, columnspan=3, sticky="ew", pady=(px(2), 0))

        def choose(row):
            self.window.after_idle(lambda: self._add_affix(side, row))

        def focus_in(_):
            if field.get() == hint:
                field.set("")
                field.configure(foreground=theme.text)

        def focus_out(_):
            show(())
            if field.winfo_exists() and not field.get().strip():
                field.set(hint)
                field.configure(foreground=muted)

        def typed(event):
            if event.keysym not in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
                show(matching(field.get()))

        def move(step):
            if not shown.rows:
                return None  # The combobox opens its full list instead.
            mark((shown.index + step) % len(shown.rows))
            return "break"

        def pick(_=None):
            text = field.get().strip()
            row = shown.rows[shown.index] if shown.rows else next(
                (row for row in choices if row.text == text), None) or next(iter(matching(text)), None)
            if row:
                choose(row)
            return "break"

        def close(_):
            if shown.rows:
                show(())
                return "break"
            return None

        field.bind("<FocusIn>", focus_in, add="+")
        field.bind("<FocusOut>", focus_out, add="+")
        field.bind("<KeyRelease>", typed, add="+")
        field.bind("<Down>", lambda _: move(1))
        field.bind("<Up>", lambda _: move(-1))
        field.bind("<Escape>", close)
        field.bind("<<ComboboxSelected>>", pick, add="+")
        field.bind("<Return>", pick, add="+")
        field.bind("<KP_Enter>", pick, add="+")

    def _veiled_row(self, parent, side):
        """The place of a hidden desecrated modifier among the item's own: one line in the green of its tile, which
        lists what it can become. A click goes there."""
        from poe2_well_tile import abyss_ground, hidden_name

        px, tile = self.px, self.veiled_pools[side]
        ground = abyss_ground(self.panel)
        line = tile.line = tk.Frame(parent, bg=ground)
        line.pack(fill="x", pady=(px(4), px(2)))
        name = hidden_name(self, side, tile.count)
        name = f"{tile.count} {name}" if tile.count > 1 else name[0].upper() + name[1:]
        caption = self._label(line, name, color=self.DESECRATED)
        caption.pack(side="left", padx=(px(10), 0), pady=px(5))
        where = self._label(line, self.terms("im Brunnen der Seelen wählen  ▴", "im Well of Souls wählen  ▴",
                                             "pick in the Well of Souls  ▴") if tile.pool else "", points=9)
        where.pack(side="right", padx=(px(8), px(10)), pady=px(5))
        round_off(line, px(9))
        for widget in (line, caption, where):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _event: self._show_well(tile))

    def _show_well(self, tile):
        """Bring the tile of a hidden modifier into view."""
        if tile.card.winfo_exists():
            offset = tile.card.winfo_rooty() - self.body.winfo_rooty() - self.px(8)
            self.canvas.yview_moveto(max(0.0, offset / max(1, self.body.winfo_height())))

    def _lift_bounds(self):
        """Rows whose upper end the listings searched for may exceed lose it, and get it back afterwards.

        With a pick of the Well of Souls (`raised`) these items have one modifier more than this one: totals and the
        item's own line of a picked stat. And of two lines of one stat (82 % Evasion Rating, a fractured 34 %) a single
        chosen one: the Trade counts both together, so "74 to 90" would leave out the item itself; what an unchosen
        line takes away (15 % less beside 10 % more) comes off the least. Bounds set by hand stay; a fixed value stays
        the least."""
        picks = {summed_stat(controls.modifier.id) for controls in self.filter_rows
                 if controls.modifier.well and controls.checked.get()}
        lines = {}
        for controls in self.filter_rows:
            if not controls.added and market_summed_filter(controls.modifier):
                lines.setdefault(summed_stat(controls.modifier.id), []).append(controls)
        lifted, opposed = set(picks), {}
        for stat, rows in lines.items():
            chosen = [controls.modifier for controls in rows if controls.checked.get()]
            if len(chosen) < len(rows) > 1 or len(chosen) == 1 and chosen[0].against:
                lifted.add(stat)
                if len(chosen) == 1 and (by := market_opposed(chosen[0], [
                        controls.modifier for controls in rows if not controls.checked.get()])):
                    opposed[stat] = by
        lifted = frozenset(lifted)
        if (lifted, bool(picks), opposed) == (self.lifted, self.raised, self.opposed):
            return
        changed, self.lifted, self.raised, self.opposed = lifted ^ self.lifted, lifted, bool(picks), opposed
        for controls in self.filter_rows:
            if controls.saved_bounds is not None:
                if summed_stat(controls.modifier.id) in changed and controls.modifier.id not in self.rolls:
                    self._write_lock(controls)
            elif not controls.manual_bounds:
                self._set_bounds(controls)

    def _share(self, share):
        number = "<1" if share < .005 else f"{share * 100:.0f}"
        return number + (" %" if self.language != "en" else "%")

    def _add_affix(self, side, row):
        known = next((controls for controls in self.filter_rows if controls.modifier.id == row.id), None)
        if known:
            known.checked.set(True)
            self._checked_changed(known)  # a total that counts it goes, as at a click on its box
        else:
            # The item as it is stays at hand: "Original" brings it back with its listings.
            self._whatif_begin()
            controls = self._new_controls(row, side=side, added=True)
            if self.affix_sections:
                self._draw_row(controls, self.affix_sections[side].rows)
        self._render_empty_slots()
        self._query_changed()
        self._whatif_settle()

    def _remove_affix(self, controls):
        if self.open_bounds and self.open_bounds is controls.bounds:
            self.open_bounds = None
        self.filter_rows.remove(controls)
        if controls.holder is not None:
            controls.holder.destroy()
        for chip in controls.chips:
            if chip.winfo_exists():
                chip.destroy()
        self._render_empty_slots()
        self._query_changed()
        self._whatif_settle()

    def _new_controls(self, row, *, side="", added=False, tier=None, total=None, covers=()):
        """The search state of a modifier: checked, its bounds from the tolerance, a lockable roll. `total` is a
        pseudo total, which names its lines and stands in for them; `covers` names the lines another computed
        filter (total DPS) stands in for."""
        checked = tk.BooleanVar(self.window, value=row.selected)
        lo, hi, override = (tk.StringVar(self.window) for _ in range(3))
        if tier is None:
            tier = "" if added else "pseudo" if row.sources else self.affix_details.get(row.id, ("other", ""))[1]
        controls = _ModifierControls(row, checked, lo, hi, override, side=side, added=added, tier=tier, total=total,
                                     covers=total.covers if total else tuple(covers))
        exact_low, exact_high = market_trade_bounds(row, 0)
        if exact_low is not None and exact_low == exact_high:
            controls.roll = exact_low
        self.filter_rows.append(controls)
        self._set_bounds(controls)
        self._watch(override, lambda *_: self._update_row_tolerance(controls))
        for value in (lo, hi):
            self._watch(value, lambda *_: self._bounds_edited(controls))
        return controls

    def _checked_changed(self, controls):
        """A row's box was clicked: a total stands in for its lines. A line a checked total counts takes its place:
        the total goes, so the stat is not filtered twice, and gives back its other lines. Any other row just
        changes the search."""
        if controls.counts:
            self._total_toggled(controls)
            return
        if controls.checked.get():
            # Chosen by hand it counts by itself: the totals that count it rest, also one switched off before.
            for total in self.filter_rows:
                total.dropped = total.dropped and not total.takes(controls.modifier.id)
        if controls.checked.get() and controls.modifier.id in covered_lines(self.filter_rows):
            # "+17% to Cold and Chaos Resistances" takes the place of both its totals.
            totals = [other for other in self.filter_rows if other.checked.get() and other.takes(controls.modifier.id)]
            for total in totals:
                total.checked.set(False)
            for total in totals:
                self._release(total, chosen=controls)
        self._query_changed()

    def _flip(self, controls):
        """Toggle a modifier from a chip."""
        controls.checked.set(not controls.checked.get())
        self._checked_changed(controls)

    def _row_text(self, row):
        return (market_total_label(row, self.language) if row.group in ("pseudo", "weapon", "defence", "map")
                else _display_line(row.text, self.language))

    def _row_caption(self, parent, row, shown, rows):
        """A modifier's text with the word of its stat in that stat's colour ("Feuerwiderstand", "Leben"; Fabi's
        choice B, 21.12.2026); totals and lines without such a word stay a plain label. As large as its tile writes."""
        caption = self._caption_widget(parent, self._coloured(row, shown), rows)
        caption.configure(text=shown)
        return caption

    @staticmethod
    def _coloured(row, shown):
        """Whether the row's text has a stat word in a colour of its own."""
        return row.group not in ("pseudo", "weapon", "defence", "map") and has_stat_word(shown)

    def _caption_widget(self, parent, coloured, rows):
        if not coloured:
            return self._label(parent, points=rows.points, bold=rows.main)
        return StatCaption(parent, "", font=(self.family, self.pt(rows.points), "bold" if rows.main else "normal"),
                           fg=self.theme.text, bg=parent.cget("bg"))

    def _row_source(self, row, side):
        """(word, colour) of a modifier that is more than an ordinary affix: fractured, desecrated or a rune."""
        group = getattr(row, "group", "")
        if group == "fractured" or row.id.startswith("fractured."):
            return self.terms("brüchig", "fractured", "fractured"), self.FRACTURED
        if group == "desecrated" or row.id.startswith("desecrated."):
            return self.terms("entweiht", "desecrated", "desecrated"), self.DESECRATED
        if side == "rune" or group == "rune":
            return self.terms("Rune", "Rune", "rune"), self.RUNE
        return None

    def _draw_row(self, controls, parent):
        """A filter row: box, tier, text, the bounds button and, for an exact roll, the lock. A pick of the Well of
        Souls keeps its place in the tile it was picked in."""
        if (tile := self.veiled_pools.get(controls.modifier.well)) is not None and tile.take(controls):
            return controls.holder
        ground = parent.cget("bg")
        theme, px = self.theme, self.px
        row, side, checked = controls.modifier, controls.side, controls.checked
        holder = controls.holder = tk.Frame(parent, bg=ground)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=ground)
        tile.pack(fill="x", pady=px(1))
        rune, first = self.rune_lines.get(" ".join(row.text.split()), (None, False)) if side == "rune" else (None, False)
        controls.group, controls.quiet = parent.key, not parent.main
        toggle = self._row_start(tile, checked, controls.tier, parent, fractured=row.id.startswith("fractured."))
        toggle.configure(command=lambda: self._checked_changed(controls))
        shown = self._row_text(row)
        key = row.id in self.key_rows
        source = self._row_source(row, side)
        omen = None if controls.added or side in self.COMPUTED else self.omen_rows.get(row.id)
        hybrid = self.hybrid_lines(controls)
        cell = tk.Frame(tile, bg=ground) if key or source or omen or hybrid else tile
        art, indent = None, 0
        if source and rune and rune.icon and (image := build_icon(cell, rune.icon, px(20))) is not None:
            art = cell.rune_art = tk.Label(cell, image=image, bg=ground, bd=0, padx=0, pady=0, cursor="hand2")
            art.image, indent = image, image.width() + px(6)
            art.bind("<Button-1>", lambda _: toggle.invoke())
            art.pack(side="left", anchor="n", padx=(0, px(6)))
        caption = controls.caption = self._row_caption(cell, row, shown, parent)
        caption.configure(cursor="hand2")
        caption.bind("<Button-1>", lambda _: toggle.invoke())
        if key or source or omen or hybrid:
            tags, size, drop = [], 9 if parent.main else 8, px(2 if parent.main else 1)
            if source:
                # Fractured, desecrated or a rune: its word in its colour on a dark tint of it.
                text, color = source
                tags.append(self._tag(cell, text, color, on_click=toggle.invoke, points=size))
                cell.source_tag = tags[-1]
            if key:
                # A modifier buyers pay extra for (poe2_trade_interest.KEY_MODIFIERS): a "TOP" tag right after its
                # text. A tag, not a star, so it does not read as a favourite to click.
                tags.append(self._tag(cell, "TOP", theme.accent, on_click=toggle.invoke, points=size))
                cell.key_tag = tags[-1]
            if hybrid:
                tags.append(self._tag(cell, "Hybrid", self.colors.muted, on_click=toggle.invoke, points=size))
                cell.hybrid_tag = tag = tags[-1]
                tag.bind("<Enter>", lambda _event: self._tip_later(tag, ("Hybrid", "\n".join(hybrid))), add="+")
                tag.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
            caption.pack(side="left", anchor="n")
            for tag in tags:
                tag.pack(side="left", anchor="n", padx=(px(6), 0), pady=(drop, 0))
            if omen:
                tags.append(self._omen_sign(cell, omen, toggle.invoke, points=parent.points))
                cell.omen_sign = tags[-1]
                tags[-1].pack(side="left", anchor="n", padx=(px(6), 0))
            cell.grid(row=0, column=2, sticky="ew")

            def fit(event, room=indent + sum(tag.winfo_reqwidth() + px(6) for tag in tags)):
                width = max(1, event.width - room)
                if caption.winfo_pixels(caption["wraplength"]) != width:
                    caption.configure(wraplength=width)
            cell.bind("<Configure>", fit)
        else:
            caption.grid(row=0, column=2, sticky="ew")
            self._wrap(caption)
        if rune and rune.ident and first:
            name = self.terms(rune.german or rune.name, rune.name, rune.name)
            note = self._label(tile, f"{rune.count}× {name}" if rune.count > 1 else name, color=self.colors.muted,
                               points=9)
            note.grid(row=1, column=2, sticky="ew", padx=(indent, 0))
        total = controls.total
        if total:
            # What the total sums, e.g. "3 × +16% to all Elemental Resistances · +12% to Lightning Resistance".
            parts = " · ".join((f"{factor} × " if factor > 1 else "") + _display_line(line, self.language)
                               for _, line, factor in total.sources)
            note = self._label(tile, self.text("Summe aus: ", "Sum of: ") + parts, color=self.colors.muted, points=9)
            note.grid(row=1, column=2, sticky="ew")
            self._wrap(note)
        elif not total and row.sources and (summed := market_summed_parts(self.listing).get(row.id)):
            # Several affixes of one stat, which the game and GGG add up: "Präfix T2 12% … · Suffix T3 15% …".
            parts = " · ".join(" ".join(part for part in (self._part_side(section), self._part_tier(tier),
                                                          _display_line(line, self.language)) if part)
                               for section, tier, line in summed)
            note = self._label(tile, self.text("Summe aus: ", "Sum of: ") + parts, color=self.colors.muted, points=9)
            note.grid(row=1, column=2, sticky="ew")
            self._wrap(note)
        if row.against:
            # "15% reduced Attack Speed" beside "23% increased" is the same stat: the search asks for the increase.
            under = tk.Frame(tile, bg=ground)
            under.grid(row=3 if row.sources else 1, column=2, sticky="ew", pady=(0, px(2)))
            lines = " · ".join(_display_line(line, self.language) for line in row.against)
            chip = tile.against_tag = self._tag(under, self.text("nicht gesucht: ", "not searched: ") + lines,
                                                self.colors.muted, on_click=toggle.invoke)
            chip.configure(justify="left")
            chip.pack(anchor="w")
            under.bind("<Configure>", lambda event: chip.configure(wraplength=max(1, event.width - 2 * px(9))))
        controls.tile = tile
        controls.bounds = None
        controls.inputs = []
        controls.details = adjust = self._button(tile, "", lambda: self._toggle_bounds(controls))
        adjust.configure(width=0, image=self._caret(), compound="right", padding=(px(8), px(2)))
        adjust.grid(row=0, column=3, sticky="e", padx=(px(6), 0))
        if controls.added:
            # Added from the affix database: no roll of this item to lock, but it can go again.
            remove = self._button(tile, "", lambda: self._remove_affix(controls))
            remove.image = hud_icon(remove, "close", px(12), self.colors.text)
            remove.configure(image=remove.image, padding=(px(6), px(4)))
            remove.grid(row=0, column=5, sticky="e", padx=(px(4), 0))
        controls.lock = None
        if controls.roll is not None and "|" not in row.id:
            controls.lock = self._button(tile, "", lambda: self._toggle_lock(controls))
            controls.lock.configure(padding=(px(9), px(4)))
            controls.lock.grid(row=0, column=4, sticky="e", padx=(px(4), 0))
        self._whatif_mark_row(controls, tile)
        return holder

    # Whether a row has its Min and Max itself (poe2_price_detail): then its panel leaves them out.
    BOUNDS_IN_ROW = False

    def _bounds_panel(self, controls):
        """Min, Max and the row's own tolerance, built on the first opening: most checks never open them. Above them
        the modifier's tiers on this base, where the affix database knows them (_tier_ladder)."""
        ground = controls.tile.cget("bg")
        px, row = self.px, controls.modifier
        lo, hi, override = controls.minimum, controls.maximum, controls.tolerance
        bounds = RoundCard(controls.tile, self.looks, fill=self.colors.rail, ground=ground, padx=10, pady=9)
        ladder = market_tier_ladder(self.listing, row) if not controls.added else ()
        if ladder:
            self._tier_ladder(controls, bounds.body, ladder)
        # A line of their own: what follows them stands below.
        fields = tk.Frame(bounds.body, bg=self.colors.rail)
        fields.pack(fill="x", pady=(px(8) if ladder else 0, 0))
        if "|" not in row.id:
            for label, variable in (("Min", lo), ("Max", hi), (self._way_caption(), override)):
                if variable is override and (row.well or not (lo.get() or hi.get())):
                    continue
                if variable is not override and self.BOUNDS_IN_ROW and not row.well:
                    continue
                cell = tk.Frame(fields, bg=self.colors.rail)
                cell.pack(side="left", anchor="s", padx=(0, px(8)))
                entry = self._entry(cell, variable, width=7)
                caption = self._field(label, entry)
                if variable is override:
                    self.way_labels.append(caption)
                controls.inputs.append(entry)
            reset = self._button(fields, self.text("Standard", "Default"), lambda: controls.tolerance.set(""))
            reset.pack(side="left", anchor="s")
            controls.inputs.append(reset)
        only = self._button(fields, self.text("Nur diesen Mod", "Only this modifier"),
                            lambda: self._only_filter(controls.checked))
        only.pack(side="left", anchor="s", padx=(px(6), 0))
        if not row.well:  # a second click on the pick takes it out again
            self._whatif_remove_buttons(controls, bounds.body)
        return bounds

    def _tier_ladder(self, controls, parent, ladder):
        """The modifier's tiers on the item's base as a bar with a quiet line below (poe2_tier_ladder; Dom's wish,
        Fabi's choice A of 21.12.2026): a beginner sees which values exist and which the item level allows. A click
        on a tier searches from its start. A Min above what the item can roll is only named: other listings may have
        a higher item level."""
        px, colors, theme = self.px, self.colors, self.theme
        rail = colors.rail
        level = self.listing.item_level or 0
        roll = market_own_value(controls.modifier)
        tier = controls.tier if type(controls.tier) is int else None
        own = market_tier_of(ladder, roll, tier) if roll is not None else None
        chosen = self.active
        locked = mix_color(rail, "#000000", .22)
        palette = {"tier": mix_color(rail, theme.text, .1), "chosen": chosen, "chosen_text": theme.text,
                   "text": theme.text, "muted": colors.muted, "faint": mix_color(colors.muted, rail, .35),
                   "locked": locked, "hatch": mix_color(locked, theme.text, .12), "roll": theme.accent}

        def pick(step):
            if not controls.checked.get():
                controls.checked.set(True)
                self._checked_changed(controls)
            controls.saved_bounds = None
            controls.minimum.set(self._number(step.low))
            controls.maximum.set("")

        bar = controls.ladder = TierLadder(parent, ladder, ground=rail, px=px, family=self.family, pt=self.pt,
                                           colors=palette,
                                           language=self.language, level=level, roll=roll,
                                           own=own.tier if own else None, on_pick=pick)
        bar.pack(fill="x")
        note = controls.ladder_note = self._label(parent, "", color=colors.muted, points=9)
        note.configure(bg=rail)
        note.pack(fill="x", pady=(px(4), 0))
        self._wrap(note)
        best = (reachable(ladder, level) or ladder)[0]
        top = ladder[0]
        item_level = self.terms("Gegenstandsstufe", "Itemlevel", "item level")

        def update(*_):
            if not bar.winfo_exists():
                return
            bar.show(controls.minimum.get(), controls.maximum.get(), controls.checked.get())
            lower = bound_value(controls.minimum.get())
            most = ladder_number(best.high, self.language)
            if level and lower is not None and lower > best.high:
                note.configure(text=self.text(f"Dein Item kann höchstens {most} haben ({item_level} {level}).",
                                              f"Your item can roll at most {most} ({item_level} {level})."),
                               fg=self.LADDER_WARNING)
                return
            text = self.text("Ein Klick auf eine Stufe sucht ab ihr.", "A click on a tier searches from it.")
            if best is not top:
                text = self.text(f"Mehr als {most} geht bei {item_level} {level} nicht (T{top.tier} erst ab "
                                 f"{top.level}). ", f"At {item_level} {level} at most {most} (T{top.tier} from "
                                 f"{top.level}). ") + text
            note.configure(text=text, fg=colors.muted)

        for variable in (controls.minimum, controls.maximum, controls.checked):
            self._watch(variable, update)
        update()

    def _part_side(self, section):
        return {"Prefix": self.text("Präfix", "Prefix"), "Suffix": self.text("Suffix", "Suffix"),
                "implicit": self.text("Impl.", "Impl.")}.get(section, "")

    def _part_tier(self, tier):
        return (f"T{tier}" if type(tier) is int else self.terms(*self.TIERS[tier], self.TIERS[tier][1])
                if tier in self.TIERS else "")

    def _total_toggled(self, controls):
        """Checked, a pseudo total stands in for the lines it sums; unchecked, the lines it unchecked come back
        unless another checked total still stands in for them."""
        controls.dropped = not controls.checked.get()
        if controls.checked.get():
            self._stand_in(controls)
        else:
            self._release(controls)
        self._query_changed()

    def _release(self, controls, chosen=None):
        """An unchecked total gives back the lines it unchecked, unless another checked total still counts them."""
        kept = covered_lines(self.filter_rows)
        back = [other for other in controls.replaced if other in self.filter_rows and other is not chosen
                and other.modifier.id not in kept]
        for other in back:
            other.checked.set(True)
        for total in self.filter_rows:
            if total.replaced:
                # A line two totals stood in for together is given back once.
                total.replaced = tuple(other for other in total.replaced if other not in back and other is not chosen)
        controls.replaced = ()

    def _stand_in(self, controls):
        """A checked total, DPS or defence unchecks the checked lines it stands in for, alone or together with the other
        checked ones. Each of them remembers these, also those another one unchecked before, so the last of them to go
        gives them back, whatever the order."""
        controls.dropped = False
        covered = covered_lines(self.filter_rows)
        gone = [other for other in self.filter_rows if other.checked.get() and other.modifier.id in covered
                and controls.takes(other.modifier.id)]
        others = [total for total in self.filter_rows if total is not controls and total.counts and total.checked.get()]
        known = dict.fromkeys(id(other) for other in gone)
        known.update(dict.fromkeys(id(other) for total in others for other in total.replaced))
        controls.replaced = tuple(other for other in self.filter_rows
                                  if id(other) in known and controls.takes(other.modifier.id))
        for total in others:
            total.replaced += tuple(other for other in gone if total.takes(other.modifier.id))
        for other in gone:
            other.checked.set(False)

    def _toggle_bounds(self, controls):
        if controls.bounds is None:
            controls.bounds = self._bounds_panel(controls)
            self._refresh_filters()
        bounds = controls.bounds
        if self.open_bounds and self.open_bounds.winfo_exists():
            self.open_bounds.grid_remove()
        self.open_bounds = None if bounds is self.open_bounds else bounds
        if self.open_bounds:
            # Below the caption and a rune row's name.
            self.open_bounds.grid(row=2, column=0, columnspan=10, sticky="ew", pady=(self.px(5), self.px(4)))

    def _only_filter(self, chosen):
        for controls in self.filter_rows:
            controls.checked.set(controls.checked is chosen)
        self._query_changed()

    def _number(self, number):
        if number is None:
            return ""
        value = f"{number:g}"
        return value.replace(".", ",") if self.language != "en" else value

    def _write_bounds(self, controls, lower, upper):
        controls.updating = True
        try:
            controls.minimum.set(lower)
            controls.maximum.set(upper)
        finally:
            controls.updating = False

    def _set_bounds(self, controls):
        bounds = self._free_bounds(controls)
        if bounds is None:
            return False
        self._write_bounds(controls, *map(self._number, bounds))
        return True

    def _free_bounds(self, controls, *, percent=None, way=None, loosened=None):
        """(least, most) of a row that follows the tolerance, its own percentage or the window's, one way or both;
        None while no valid percentage stands there. A percentage of the own value can lie within what the best tier
        rolls: a `loosened` row never searches less than it did before (_loosen)."""
        percent = percent or controls.tolerance.get().strip() or self.tolerance.get()
        way, row = way or self.tolerance_way, controls.modifier
        loosened = self._loosened(controls) if loosened is None else loosened
        if (roll := self.rolls.get(row.id)) is not None:
            from poe2_price_verdict import roll_bounds

            if way not in WIDE_WAYS and less_is_better(row):
                roll = replace(roll, less=True)
            bounds = roll_bounds(roll, percent, way)
            if summed_stat(row.id) in self.lifted:
                bounds = (None, bounds[1]) if roll.less else (bounds[0], None)
                return market_shifted(bounds, self.opposed.get(summed_stat(row.id), 0))
            return bounds
        if row.id in self.open_enchants:
            return None, None
        if (tile := self.veiled_pools.get(row.well)) is not None:
            return tile.least(controls), None
        if not loosened and (span := self._top_span(controls)) is not None:
            from poe2_price_exact import top_bounds

            return top_bounds(row, span, way, (OPEN_END, NO_BETTER, NO_WORSE))
        try:
            bounds = market_trade_bounds(row, percent, way)
        except ValueError:
            return None
        if loosened and (span := self.tops.get(row.id)) is not None:
            from poe2_price_exact import top_bounds

            least, most = top_bounds(row, span, way, (OPEN_END, NO_BETTER, NO_WORSE))
            bounds = (None if None in (bounds[0], least) else min(bounds[0], least),
                      None if None in (bounds[1], most) else max(bounds[1], most))
        if row.id in self.shares and not controls.added and (loosened or not controls.tolerance.get().strip()):
            from poe2_price_exact import widened

            bounds = widened(row, bounds, self.shares[row.id], way, (OPEN_END, NO_BETTER, NO_WORSE))
        if self.raised and controls.side in self.COMPUTED or summed_stat(row.id) in self.lifted:
            bounds = market_lifted(row, bounds, way)
            return market_shifted(bounds, self.opposed.get(summed_stat(row.id), 0)) if controls.checked.get() else bounds
        return bounds

    # What the unchosen lines of a stat take back from the chosen one: {stat: value} (_lift_bounds).
    opposed = {}
    # Whether the further filters are open; a window without an item has none.
    more_shown = False
    # A magic item's modifiers of the best tier and the totals they raise (poe2_price_exact), its hybrids.
    tops, shares, hybrids = {}, {}, ()
    # The filters of them whose own tolerance came from loosening the search, not by hand (_loosen).
    loosened = frozenset()

    def _loosened(self, controls):
        return (controls.modifier.id in self.loosened and not controls.added
                and bool(controls.tolerance.get().strip()))

    def _top_span(self, controls):
        """(least, most) of its tier where a magic item's row goes by the best tier, not by the tolerance; None once
        the row has a tolerance of its own."""
        if controls.added or controls.total or controls.tolerance.get().strip():
            return None
        return self.tops.get(controls.modifier.id)

    def hybrids_of(self, controls):
        """The hybrid modifiers behind a row of the item itself."""
        if controls.added or controls.total or controls.side in self.COMPUTED:
            return ()
        return tuple(hybrid for hybrid in self.hybrids if controls.modifier.id in hybrid.idents)

    def hybrid_lines(self, controls):
        """What the tooltip says of them: "Hybrid „Dictator's“ (T1): 78% increased Physical Damage + +185 to …"."""
        return [self.text(f"Ein Hybrid-Mod „{hybrid.name}“", f'One hybrid mod "{hybrid.name}"')
                + (f" (T{hybrid.tier})" if type(hybrid.tier) is int else "") + ": "
                + " · ".join(self._line_text(line) for line in hybrid.lines) for hybrid in self.hybrids_of(controls)]

    def _frees(self, controls):
        """Whether opening the padlock of a row (_toggle_lock) searches wider: a magic base without a tolerance and, with
        NO_WORSE, a unique's roll start at the own value either way. Values set by hand behind it must narrow neither end."""
        bounds = None if controls.manual_bounds else self._free_bounds(controls)
        opened = controls.saved_bounds if bounds is None else bounds
        try:
            low, high, least, most = map(_market_number, (*opened, controls.minimum.get(), controls.maximum.get()))
        except ValueError:
            return False
        if controls.manual_bounds and (low is not None and (least is None or low > least)
                                       or high is not None and (most is None or high < most)):
            return False
        return (least is not None and (low is None or low < least)
                or most is not None and (high is None or high > most))

    def _free_top(self, controls):
        """Whether a row goes by its best tier and not by a value of its own: loosened, the tier below counts too."""
        return bool(self._top_span(controls)) and controls.saved_bounds is None and not controls.manual_bounds

    def _below_top(self, controls, percent):
        """The tolerance, `percent` or a further one, that reaches beyond the best tier: 10 % below a high roll may still
        lie within it. More `percent` never gives less: where 10 took 20, 15 does as well. The end that counts is the
        worse one, without worse items the better one."""
        row, span = controls.modifier, self.tops[controls.modifier.id]
        below = less_is_better(row) == (self.tolerance_way == NO_WORSE)
        for step in (*range(1, 11), *range(20, 100, 10)):
            low, high = market_trade_bounds(row, step, BOTH_WAYS)
            if low is None or high is None or (low < span[0] if below else high > span[1]):
                break
        return max(int(percent), step)

    def _following(self, total, steps):
        """The tolerance of a DPS or defence total that lets in what its loosened modifiers (`steps`) let in; 0 where the
        own value stays the least."""
        if self.tolerance_way == NO_WORSE:
            return 0
        reach, left = 0, self.shares[total.modifier.id][0]
        for controls in self.filter_rows:
            if (step := steps.get(controls.modifier.id)) is None:
                continue
            own, low = market_own_value(controls.modifier), self.tops[controls.modifier.id][0]
            left *= 1 - step / 100
            loosened = market_trade_bounds(controls.modifier, step, BOTH_WAYS)[0]
            if None not in (own, loosened) and own > low:
                reach = max(reach, float(own - loosened) / float(own - low))
        # Never further than the modifiers themselves: an own roll beside the least of its tier (66 of 65-78) reaches far.
        return math.ceil(100 * min((1 - self.shares[total.modifier.id][0]) * reach, 1 - left))

    def _percent(self, text):
        """A typed percentage as a number, None for none or no valid one."""
        text = str(text).strip()
        return float(text.replace(",", ".")) if self._valid_tolerance(text) else None

    def _own_steps(self, percent, followed=False):
        """{filter: tolerance of its own} that the rows of the best tier and the totals they raise need to search
        `percent` % wider; `followed`: those loosened before, after the window's tolerance was changed by hand."""
        window, steps, held = max(percent, self._percent(self.tolerance.get()) or 0), {}, {}
        for controls in self.filter_rows:
            if controls.modifier.id not in self.tops:
                continue
            by_hand = controls.saved_bounds is not None or controls.manual_bounds
            if by_hand:
                wider = False
            elif self._loosened(controls):
                wider = followed or (self._percent(controls.tolerance.get()) or 0) < percent
            else:
                wider = not followed and controls.checked.get() and self._free_top(controls)
            if wider:
                steps[controls.modifier.id] = self._below_top(controls, percent)
            elif followed and (by_hand or controls.tolerance.get().strip()):
                # Set by hand since, it still counts for the total loosened with it, or more tolerance searched less.
                held[controls.modifier.id] = self._below_top(controls, percent)
        totals = {}
        for controls in self.filter_rows:
            ident = controls.modifier.id
            own = controls.tolerance.get().strip()
            if (ident in steps or ident not in self.shares or controls.saved_bounds is not None or controls.manual_bounds
                    or not (self._loosened(controls) if own else controls.checked.get())):
                continue
            if followed and own and self.tolerance_way == NO_WORSE:
                totals[ident] = own  # of no effect there, it counts again with the next way
                continue
            follows, least = self._following(controls, {**steps, **held} if own else steps), self._percent(own) or 0
            if follows > max(window, 0 if followed else least):
                totals[ident] = follows
            elif own and (followed or least < percent):
                totals[ident] = ""  # the window's reaches as far
        return {**steps, **totals}

    def _loosen_rows(self, steps):
        for controls in self.filter_rows:
            if (step := steps.get(controls.modifier.id)) is None or controls.added:
                continue
            controls.tolerance.set(str(step))  # taken for one typed by hand (_update_row_tolerance)
            if str(step):
                self.loosened |= {controls.modifier.id}
                self._set_bounds(controls)

    def _follow_window(self):
        """The rows loosened with the window's tolerance go on with it, in every view; at 0 they search as the check
        started."""
        percent = self._percent(self.tolerance.get())
        if percent is not None and not self.restoring and any(map(self._loosened, self.filter_rows)):
            steps = self._own_steps(percent, followed=True)
            self._loosen_rows(steps if percent else dict.fromkeys(steps, ""))

    def _update_tolerance(self, *_):
        self._follow_window()
        for controls in self.filter_rows:
            if controls.saved_bounds is None and not controls.manual_bounds and not controls.tolerance.get().strip():
                self._set_bounds(controls)
        if not self.restoring:
            self._query_changed()

    def _update_row_tolerance(self, controls):
        if controls.updating:
            return
        self.loosened -= {controls.modifier.id}
        if self._set_bounds(controls):
            controls.manual_bounds = False
        self._query_changed()

    def _bounds_edited(self, controls):
        if not controls.updating:
            controls.manual_bounds = True
            if controls.tolerance.get():
                controls.updating = True
                try:
                    controls.tolerance.set("")
                finally:
                    controls.updating = False
            self._query_changed()

    def _toggle_lock(self, controls):
        saved = controls.saved_bounds
        if saved is not None:
            controls.saved_bounds = None
            if controls.manual_bounds or not self._set_bounds(controls):
                self._write_bounds(controls, *saved)
        else:
            controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
            if (rolled := self.rolls.get(controls.modifier.id)) is not None:
                # A unique's roll is fixed from its own value on, as the window opened with it (_fix_roll).
                self._write_fixed(controls, rolled)
            else:
                self._write_lock(controls)
        self._query_changed()

    def _write_lock(self, controls):
        """The row's own value behind the padlock, only as the end of the worse side where more counts
        (_lift_bounds)."""
        value = self._number(controls.roll)
        bounds = value, value
        if controls.modifier.at_least or summed_stat(controls.modifier.id) in self.lifted:
            bounds = ("", value) if less_is_better(controls.modifier) else (value, "")
        self._write_bounds(controls, *bounds)

    def _bounds_text(self, controls):
        lower, upper = controls.minimum.get(), controls.maximum.get()
        return lower if lower == upper else span_text(lower, upper, self.language)

    def _refresh_filters(self):
        self._lift_bounds()
        for controls in self.filter_rows:
            locked = controls.saved_bounds is not None
            checked = controls.checked.get()
            controls.chips[:] = [chip for chip in controls.chips if chip.winfo_exists()]
            for chip in controls.chips:
                self._paint_chip(chip, checked)
            if controls.details is None or not controls.details.winfo_exists():
                continue
            controls.details.configure(text=self._bounds_text(controls) or (
                self.text("beliebig", "any") if controls.modifier.well else self.text("Optionen", "Options")))
            if controls.lock:
                self._paint_lock(controls.lock, locked, checked)
            for entry in controls.inputs:
                entry.configure(state="normal" if checked and not locked else "disabled")
        if self.count is not None:
            selected = sum(controls.checked.get() for controls in self.filter_rows)
            self.count.configure(text=self._count_text(selected, len(self.filter_rows)))
        if self.mods_card is not None:
            self.mods_card.refresh()
        for tile in self.veiled_pools.values():
            tile.refresh()
        if self.affix_sections:
            self._open_searched_groups()
        self._mark_covered()
        if self.pseudo_list is not None and self.pseudo_list.winfo_exists():
            self.pseudo_list.sync()
        self._filters_refreshed()

    def _count_text(self, selected, count):
        """What the foot says of the chosen modifiers."""
        return f"{selected} / {count} " + self.text("Mods gewählt", "mods selected")

    def _paint_lock(self, lock, locked, checked):
        """The padlock alone says it: open to fix the roll, closed while fixed."""
        symbol = "locked" if locked else "unlocked"
        if getattr(lock, "symbol", "") != symbol:
            lock.symbol = symbol
            lock.image = hud_icon(lock, symbol, self.px(14), self.theme.accent if locked else self.theme.text)
        ground = lock.master.cget("bg")
        lock.configure(text="", image=lock.image, compound="image",
                       style=self.looks.button("selected" if locked else self._quiet_tone(ground), ground, size=9),
                       state="normal" if checked else "disabled")

    def _filters_refreshed(self):
        """A view updates what names the chosen modifiers: chips, fold summaries."""

    def _chip(self, parent, controls, text=None):
        """A modifier as a small toggle: blue when it is part of the search."""
        px = self.px
        chip = tk.Label(parent, text=text or self._row_text(controls.modifier), bd=0, padx=px(12), pady=px(3),
                        font=(self.family, self.pt(10)), cursor="hand2")
        chip.bind("<Button-1>", lambda _: self._flip(controls))
        round_off(chip, px(12))
        controls.chips.append(chip)
        self._paint_chip(chip, controls.checked.get())
        return chip

    def _paint_chip(self, chip, checked):
        if not chip.winfo_exists():
            return
        colors = self.colors
        chip.configure(bg=self.active if checked else colors.field, fg=colors.text if checked else colors.muted)
        chip.round_again()

    def _offer_panel(self, parent, *, title=None, prices=True, gap=False):
        """The listings with their status line and "show more". `prices` puts currency, order and price limits
        above them; a view without them offers these in its filter fold."""
        px = self.px
        if title is None:
            title = self.text("Passende Angebote", "Matching listings")
        if title:
            self.offer_title = self._label(parent, title, bold=True)
            self.offer_title.pack(anchor="w")
        if prices:
            self._price_controls(parent)
        ground = ground_of(parent)
        status_area = self.status_area = tk.Frame(parent, bg=ground)
        status_area.pack(fill="x", pady=(px(10) if title or prices or gap else 0, 0))
        # The market price of a currency item, above any listings a search adds (_draw_market).
        self.market_box = tk.Frame(status_area, bg=ground)
        self.results = tk.Frame(status_area, bg=ground)
        self.results.pack(fill="x")
        self.message = self._label(status_area, self._initial_message(), color=self.colors.muted)
        self.message.pack(fill="x", pady=(px(8), 0))
        self._wrap(self.message)
        self.more = self._button(status_area, self.text("Weitere Angebote anzeigen", "Show more listings"),
                                 lambda: self._search_offers(self.next_cursor))

    def _price_controls(self, parent):
        """The currencies as round pills and the order in one line; a chosen currency adds Min and Max price below."""
        px = self.px
        box = self.price_box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x")
        controls = tk.Frame(box, bg=self.panel)
        controls.pack(fill="x", pady=(px(9), 0))
        units = tk.Frame(controls, bg=self.panel)
        units.pack(side="left", fill="y")
        self.unit_buttons = {}
        kinds = (("", "", ""), *self.CURRENCIES)
        for ident, unit, german in kinds:
            art = build_icon(units, market_unit_art(unit), px(22)) if ident else None
            # The game's names of the orbs: in English in Hybrid as well (19.12.2026).
            title = self.terms(german, unit, unit) if ident else self.text("Alle", "All")
            button = ttk.Button(units, text=title, image=art or "", compound="image" if art else "text",
                                command=lambda ident=ident: self._pick_currency(ident), cursor="hand2",
                                takefocus=False, style=self._unit_style(ident == self.currency),
                                padding=(px(9), px(3)) if art else (px(12), px(3)))
            button.image = art
            button.pack(side="left", fill="y", padx=(px(4) if self.unit_buttons else 0, 0))
            self.unit_buttons[ident] = button
        self._combo(controls, (self.text("Günstigste zuerst", "Cheapest first"),
                               self.text("Teuerste zuerst", "Most expensive first")),
                    variable=self.price_order, width=17).pack(side="right")

        self.limits = tk.Frame(box, bg=self.panel)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=self.panel)
            cell.pack(side="left", padx=(0, px(10)))
            self._field(label, self._entry(cell, variable))
        if self.currency:
            self.limits.pack(fill="x", pady=(px(8), 0))

    def _unit_style(self, chosen):
        return self.looks.button("selected" if chosen else "card", self.panel, size=9)

    def _initial_message(self):
        return self.text("Starte die Suche, um Angebote zu laden.", "Start a search to load listings.")

    def _pick_currency(self, ident):
        if ident == self.currency:
            return
        self.currency = ident
        for key, button in self.unit_buttons.items():
            button.configure(style=self._unit_style(key == ident))
        if self.limits is not None:
            if ident:
                self.limits.pack(fill="x", pady=(self.px(8), 0))
            else:
                self.limits.pack_forget()
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _footer_bar(self):
        px = self.px
        self.actions.pack(side="bottom", fill="x", before=self.viewport)
        footer = tk.Frame(self.actions, bg=self.colors.bar, padx=px(self.FOOT_PAD), pady=px(9))
        footer.pack(fill="x")
        # Too narrow for everything in one row (a window of 420 px cut "Im Crafter öffnen" and hid "Ausführlich",
        # L240): the buttons wrap from the right, the primary one stays at the bottom right.
        footer.flow = None
        footer.bind("<Configure>", lambda _event: self._flow_footer(footer), add="+")
        return footer

    def _flow_footer(self, footer):
        """One row while everything fits. Else rows from the bottom up: the buttons right-aligned in the order they
        stand, what stands on the left (the number of chosen modifiers) on the top row beside them or above them."""
        if not footer.winfo_exists():
            return
        flow = footer.flow
        if flow is None:
            slaves = footer.pack_slaves()
            if not slaves:
                return
            items = [(widget, {key: value for key, value in widget.pack_info().items() if key != "in"})
                     for widget in slaves]
            flow = footer.flow = {"items": items, "rows": [], "shape": None}
        items = [(widget, info) for widget, info in flow["items"] if widget.winfo_exists()]
        room = footer.winfo_width() - 2 * footer.winfo_pixels(footer.cget("padx"))
        if room <= 1:
            return
        gap = self.px(8)
        lefts = [widget for widget, info in items if info.get("side") == "left"]
        # Packed from the right: the first is the rightmost.
        rights = [widget for widget, info in items if info.get("side") != "left"]
        width = [widget.winfo_reqwidth() for widget in lefts + rights]
        shape = None
        if sum(width) + gap * max(0, len(width) - 1) > room:
            rows, row, used = [], [], 0
            for widget in rights:
                need = widget.winfo_reqwidth() + (gap if row else 0)
                if row and used + need > room:
                    rows.append(row)
                    row, used = [], 0
                    need = widget.winfo_reqwidth()
                row.append(widget)
                used += need
            rows.append(row)
            top = sum(widget.winfo_reqwidth() + gap for widget in rows[-1])
            beside = top + sum(widget.winfo_reqwidth() + gap for widget in lefts) <= room
            shape = (tuple(tuple(map(str, row)) for row in rows), beside)
        if shape == flow["shape"]:
            return
        flow["shape"] = shape
        # A button shown or hidden meanwhile (_footer_show) has left the footer's own packing.
        for widget, _ in items:
            widget.pack_forget()
        for frame in flow["rows"]:
            frame.destroy()
        flow["rows"] = []
        if shape is None:
            for widget, info in items:
                widget.pack(in_=footer, **info)
            return
        ordered = list(reversed(rows))
        if lefts and not beside:
            ordered.insert(0, [])
        for index, row in enumerate(ordered):
            frame = tk.Frame(footer, bg=footer.cget("bg"))
            frame.pack(side="top", fill="x", pady=(self.px(6) if index else 0, 0))
            flow["rows"].append(frame)
            for position, widget in enumerate(row):
                widget.pack(in_=frame, side="right", padx=(0, gap if position else 0))
                widget.lift()
        for position, widget in enumerate(lefts):
            widget.pack(in_=flow["rows"][0], side="left", anchor="w", padx=(gap if position else 0, 0))
            widget.lift()

    def _footer_show(self, widget, shown):
        """Shows a button of the footer as its rightmost one or hides it, also while the footer wraps."""
        footer = widget.master
        flow = getattr(footer, "flow", None)
        if flow is None:
            if shown and not widget.winfo_manager():
                slaves = footer.pack_slaves()
                widget.pack(side="right", **({"before": slaves[0]} if slaves else {}))
            elif not shown and widget.winfo_manager():
                widget.pack_forget()
            return
        items = [item for item in flow["items"] if item[0] is not widget]
        if shown:
            items.insert(0, (widget, {"side": "right"}))
        if [item[0] for item in items] != [item[0] for item in flow["items"]]:
            if not shown:
                widget.pack_forget()
            flow["items"], flow["shape"] = items, "stale"
            self._flow_footer(footer)

    def _footer(self, *, search=None, trade=None, crafter=None, count=True):
        """Search, Trade and crafter on the right, the number of chosen modifiers on the left. A view passes
        shorter captions for Trade and crafter; crafter=False leaves the crafter out."""
        px = self.px
        footer = self._footer_bar()
        padding = (px(14), px(5))
        self.search_button = ttk.Button(footer, text=search or self._search_caption(),
                                        command=self._search_clicked, style="Search.Trade.TButton", cursor="hand2",
                                        padding=padding)
        self.search_button.renamed = search is None
        self._search_on_rest(self.search_button)
        self.search_button.pack(side="right")
        if self.request_job is not None:
            self.search_button.configure(state="disabled")
        ttk.Button(footer, text=trade or self.text("PoE2 Trade öffnen ↗", "Open PoE2 Trade ↗"), command=self._open_trade,
                   style="Outline.Trade.TButton", cursor="hand2", padding=padding).pack(side="right", padx=(0, px(8)))
        self.crafter_button = None
        if crafter is not False and self.gear and crafter_url(self.gear, self.language):
            self.crafter_button = ttk.Button(footer, text=crafter or self.text("Im Crafter öffnen ↗", "Open in crafter ↗"),
                                             command=self._open_crafter, style="Outline.Trade.TButton", cursor="hand2",
                                             padding=padding)
            self.crafter_button.pack(side="right", padx=(0, px(8)))
        if count:
            self.count = self._label(footer, color=self.colors.muted, points=self.FOOTER_POINTS)
            self.count.pack(side="left")
        return footer

    def _search_caption(self):
        return self.text("Angebote suchen", "Search listings") if self.found_with is None else \
            self.text("Neu suchen", "Search again")

    def _name_search(self):
        """"Angebote suchen" until listings are there, "Neu suchen" beside them (Fabi, 25.12.2026)."""
        button = getattr(self, "search_button", None)
        if getattr(button, "renamed", False) and button.winfo_exists() and \
                button.cget("text") != (caption := self._search_caption()):
            button.configure(text=caption)
            # The shorter word may leave room for one row. Not from the button's own <Configure>: a row taken apart
            # while Tk lays it out crashes the process.
            if getattr(button.master, "flow", None) is not None:
                self._flow_footer(button.master)

    def _query_changed(self, *_):
        self._refresh_filters()
        self._summarize_more_filters()
        self._invalidate_results()

    def _invalidate_results(self):
        self.generation += 1
        self.found_with = self.answered_at = self.found_total = None
        self._name_search()
        self.next_cursor = None
        self.seen_offers.clear()
        self.offers.clear()
        self._close_preview()
        for child in self.results.winfo_children():
            child.destroy()
        self.more.pack_forget()
        self._status(self._initial_message())
        self._offers_changed()

    def _offers_changed(self):
        """A view updates what it derives from the listings: price, verdict, counts."""
        if self.offers_card is not None:
            self.offers_card.refresh()

    def _open_offers(self):
        """A search opens the folded listings again."""
        if self.offers_card is not None and not self.offers_card.shown:
            self.offers_card.show(True)

    def _criteria(self, limits=None):
        """(league, payload) of the search as it stands. limits(controls): (least, most) of a row, its two fields
        without it."""
        league = trade_league_name(self.league.get())
        if not league:
            self._edit_league()
            raise ValueError(self.text("Gib den Namen deiner Liga ein.", "Enter the name of your league."))
        return league, self._payload(limits)

    def _payload(self, limits=None):
        enabled = [controls for controls in self.filter_rows if controls.checked.get()]
        if any(controls.saved_bounds is None and not controls.manual_bounds and controls.tolerance.get().strip()
               and not self._valid_tolerance(controls.tolerance.get()) for controls in enabled):
            raise ValueError(self.text("Die Toleranz muss zwischen 0 und 100 liegen.", "Tolerance must be between 0 and 100."))
        selected = {controls.modifier.id for controls in enabled}
        limits = limits or (lambda controls: (controls.minimum.get(), controls.maximum.get()))
        bounds = {controls.modifier.id: limits(controls) for controls in enabled}
        base = self._base_value()
        levels = self._level_ranges()
        corruption, uncorrupted = market_corruption_scope(self.listing, self.both_corruptions.get())
        try:
            query = market_search_payload(self.listing, selected, self.tolerance.get(), way=self.tolerance_way, base=base,
                                          status=self._choice_key(self.STATUSES, self.availability), bounds=bounds,
                                          rarity=self._rarity_key(), listed=self._choice_key(self.LISTED, self.listed),
                                          extra=tuple(controls.modifier for controls in enabled if controls.added),
                                          states=(*corruption, *(key for key, checked in self.state_filters.items()
                                                                 if checked.get())),
                                          uncorrupted=uncorrupted,
                                          currency=self.currency, minimum=self.price_minimum.get(),
                                          maximum=self.price_maximum.get(),
                                          sort="asc" if self.price_order.get() == self.text("Günstigste zuerst",
                                              "Cheapest first") else "desc",
                                          item_level=levels.get("item_level"),
                                          required_level=levels.get("required_level"),
                                          sockets=levels.get("sockets"), quality=levels.get("quality"),
                                          across=self.mod_list == "pseudo", open_sides=self._open_sides())
        except ValueError:
            raise ValueError(self.text("Prüfe Toleranz, Suchfilter und Preisgrenzen.",
                                       "Check tolerance, filters and price limits.")) from None
        return query

    @staticmethod
    def _valid_tolerance(value):
        try:
            return 0 <= float(value.replace(",", ".")) <= 100
        except ValueError:
            return False

    def _status(self, message):
        self.message.configure(text=message, fg=self.colors.muted)
        if message:
            if not self.message.winfo_manager():
                self.message.pack(fill="x", after=self.results, pady=(self.px(8), 0))
        else:
            self.message.pack_forget()
        self._draw_none_found()

    @property
    def none_found(self):
        """Whether GGG answered the search as it stands, with no listing at all."""
        return self.found_with is not None and not self.offers and not self.left_out

    def _draw_none_found(self):
        tile = self.none_tile
        if tile is not None and (not self.none_found or not tile.winfo_exists()):
            self.none_tile = None
            for part in (tile, tile.twin):
                if part is not None:
                    part.destroy()
            self._draw_market()
        if self.none_found and self.none_tile is None:
            self.none_tile = self._place_none_tile()
            # Its note no longer asks for the search that found nothing.
            self._draw_market()

    def _place_none_tile(self):
        """Across the listings, right below the search and above poe.ninja's price."""
        tile = NoOffersTile(self, self.status_area, points=self.NONE_POINTS, small=self.NONE_SMALL)
        above = [part for part in self.status_area.pack_slaves() if part is not tile]
        tile.pack(fill="x", pady=(0, self.px(8)), **({"before": above[0]} if above else {}))
        return tile

    def _open_trade(self):
        try:
            league, query = self._criteria()
            uri = market_trade_url(league, query)
        except ValueError as error:
            self._status(str(error))
            return
        if not self._open_browser(uri):
            return
        self._remember_league(league)

    def _remember_league(self, league):
        """Keep the league for the next checks until the player picks another one. Only the trade button saved it,
        so a league picked in the title fell back on every check (Terence, 19.12.2026: Hardcore each time)."""
        league = trade_league_name(league)
        season = self.available[0] if trade_leagues.live and self.available else self.previous_season
        if not league or not hasattr(self.app, "save_preferences") \
                or (self.previous_league, self.previous_season) == (league, season):
            return
        try:
            self.app.save_preferences(item_trade_league=league, **({"item_trade_season": season} if season else {}))
        except OSError:
            self._status(self.text("Die Liga konnte nicht gespeichert werden.", "Could not save the league."))
        else:
            self.previous_league, self.previous_season = league, season

    def _open_crafter(self):
        """The item in the crafting workbench on buildschmiede.de, as pasted there."""
        if uri := crafter_url(self.gear or {}, self.language):
            self._open_browser(uri)

    def _open_browser(self, uri):
        """A Trade address opens beside the window (poe2_trade_panel), any other in the player's browser."""
        if open_beside(self, uri):
            return True
        # The browser takes the focus: the window stays for the player to come back to.
        self.browser_opened = monotonic()
        try:
            # A Trade link opens on the site in the game client's language (Abena_White, 20.12.2026).
            opened = webbrowser.open(trade_site_url(uri, self.app))
        except webbrowser.Error:
            opened = False
        if not opened:
            self._status(self.text("Der Browser konnte nicht geöffnet werden.", "Could not open the browser."))
        return opened


    def _search_offers(self, cursor=None, reason=None):
        """One search at GGG, or with `cursor` the next listings of it. `reason` names it in the log."""
        if self.request_job is not None:
            return
        # Started by hand while the search of the copied item waits for the league list: that one is this one.
        self.open_search_waits = False
        if cursor is None and self._exchange_item():
            # Currency trades only at the Currency Exchange: the button asks the market prices again instead of
            # GGG's Trade, which lists none (Sadred, 20.12.2026: a Divine Orb found "Keine Angebote").
            self._cancel_market()
            self._check_market(refresh=True)
            return
        reason = reason or ("Mehr laden" if cursor else "Suchen-Knopf")
        self.trade_searched = True
        self._market_alone(False)
        if cursor is None:
            self._open_offers()
        try:
            league, query = self._criteria()
        except ValueError as error:
            self._status(str(error))
            return
        if cursor is None:
            self._invalidate_results()
        joined = self.joined
        if joined is not None and (joined.league, joined.query, joined.cursor) == (league, query, cursor):
            # Another view sent this very search: its answer is this one's, too.
            if cursor is None:
                self.offer_rates = joined.rates
            self._await_offers(joined)
            return
        rates = None if cursor else self._exchange_rates(league)
        if cursor is None:
            self.offer_rates = rates
        # Without rates GGG orders mixed currencies by its own, which ranked Chaos below Exalted at 1.0 launch.
        unranked = (cursor is None and rates is None and not self.currency
                    and getattr(self.app, "market", None) is not None)
        memory = memory_of(self.app)
        variant = self._search_variant(self.offer_rates)
        if cursor is None and memory is not None and (known := memory.search((league, query), variant)) is not None:
            self.offer_rates = known.rates
            self._show_page(known.page, league, query, unranked, at=known.at)
            return
        exact = self._exact_searches()
        flight = SimpleNamespace(league=league, query=query, cursor=cursor, reason=reason, rates=self.offer_rates,
                                 variant=variant, unranked=unranked, answer=None)

        def load():
            # GGG's Trade API, asked from this computer; the website gives only the exchange rates.
            try:
                flight.answer = (fetch_trade_offers(league, query, cursor=cursor, rates=rates, reason=reason,
                                                    exact=exact), None)
            except TradeOfferError as error:
                flight.answer = None, error
            except (OSError, ValueError):
                flight.answer = None, TradeOfferError("source_unavailable")

        Thread(target=load, daemon=True, name="item-market-offers").start()
        self._await_offers(flight)

    # How often a window looks whether GGG has answered, in ms: a look costs nothing.
    ANSWER_POLL = 25

    def _await_offers(self, flight):
        """The window while a search is on its way, sent by this view or by the one it replaces (`flight`)."""
        self.more.configure(state="disabled")
        self.search_button.configure(state="disabled")
        self._status(" ".join(filter(None, (self._exceptional_note(),
                                            self.text("Angebote werden gesucht …", "Searching listings …")))))
        self.flight, self.flight_of = flight, self.generation
        self.request_job = self.window.after(self.ANSWER_POLL, self._poll_offers)

    def _poll_offers(self):
        flight = self.flight
        if flight.answer is None:
            self.request_job = self.window.after(self.ANSWER_POLL, self._poll_offers)
            return
        with self.landed_fit():
            self._take_answer(flight)

    def _take_answer(self, flight):
        result, error = flight.answer
        league, query, cursor, variant = flight.league, flight.query, flight.cursor, flight.variant
        self.flight = self.request_job = None
        memory = memory_of(self.app)
        self.search_button.configure(state="normal")
        self.more.configure(state="normal")
        if self.flight_of != self.generation:
            # Dropped by a change of league or filters on its way: the views show what that change left, not
            # the search still running.
            self._offers_changed()
            return
        if self.limit_job is None:
            self._limit_tick()
        if error:
            if error.code == "expired" and memory is not None:
                memory.extend((league, query), variant, (), None)
            self._offer_error(error.code, error.retry_after)
            return
        following = result.next_cursor if result.next_cursor != cursor else None
        if memory is not None:
            if cursor is None:
                memory.keep((league, query), variant, result, self.offer_rates)
            else:
                memory.extend((league, query), variant, result.offers, following)
        rested = flight.reason == self.REST_REASON
        if rested:
            self.rest_answered = monotonic()
        self._show_page(replace(result, next_cursor=following), league, query, flight.unranked)
        if rested:
            # Drawing the listings takes seconds on a slow PC: the click's grace counts from when they stand there.
            self.window.update_idletasks()
            self.rest_answered = monotonic()

    def _bring_listings(self):
        if not self.SHOWS_PRICES:
            if self.view_job is not None:
                self.window.after_cancel(self.view_job)
            # Once the window has grown as far as the screen lets it (_fit_height).
            self.view_job = self.window.after(150, self._listings_in_view)

    def _show_page(self, page, league, query, unranked, at=None):
        """The listings of a search; `at`: when GGG answered it, for one of the last minutes."""
        further = bool(self.offers)
        self.answered_at = at
        if not further:
            self.found_total = page.total
        # Before the listings are drawn: the foot takes its rows, and a view measures its height with them.
        self.found_with = (league, query)
        self._name_search()
        outside = self._publish_offers(page, self._offer_levels(query),
                                       query["query"].get("status", {}).get("option", ""))
        self._keep_item()
        self.next_cursor = page.next_cursor
        if self.next_cursor and self.SHOW_MORE:
            self.more.pack(fill="x", pady=(self.px(5), 0))
        else:
            self.more.pack_forget()
        notes = [note] if (note := self._exceptional_note()) else []
        if outside:
            notes.append(self.text(f"{outside} Angebote liegen außerhalb der gewählten Stufen und sind ausgeblendet.",
                                   f"{outside} listings fall outside the chosen levels and are hidden."))
        if not notes and page.offers and not self.offers:
            notes.append(self.text("Die Angebote enthalten keinen lesbaren Itemtext.",
                                   "The listings contain no readable item text."))
        if unranked and self.offers:
            notes.append(self.text("Ohne Marktkurse für diese Liga sortiert GGG die Währungen nach eigenen Kursen.",
                                   "Without market rates for this league, GGG orders currencies by its own rates."))
        if at is not None and self.AGE_AS_STATUS:
            notes.append(self._age_note(sentence=True))
        self._status(" ".join(notes))
        if not further:
            self._bring_listings()

    def _exchange_rates(self, league):
        """Buildschmiede's exchange rates of the league, so all currencies list by value; None while unknown."""
        return None if self.currency or self.spare else self._league_rates(league)

    def _league_rates(self, league):
        market = getattr(self.app, "market", None)
        if market is None or not league:
            return None
        try:
            state = market.get("Currency", online=True, league=league)
        except ValueError:
            return None
        return market_exchange_rates(state.snapshot, league) or None

    def _offer_error(self, code, wait=None):
        if code == "expired":
            self.next_cursor = None
            self.more.pack_forget()
        if code == "busy":
            TradeLimitPopup.show(self, wait)
        if code == "busy" and wait:
            duration = _limit_duration(wait, self.language)
            busy = self.text(f"GGG lässt gerade keine weitere Suche zu. Versuche es in {duration} erneut.",
                             _sentence(f"GGG allows no further search right now. Try again in {duration}"))
        else:
            busy = self.text("GGG lässt gerade keine weitere Suche zu. Versuche es gleich erneut.",
                             "GGG allows no further search right now. Please try again shortly.")
        messages = {
            "busy": busy,
            "expired": self.text("Die Suche ist abgelaufen. Starte sie erneut.",
                                 "This search expired. Start a new search."),
            "query": self.text("Die Trade-Seite konnte diese Filter nicht verarbeiten.",
                               "The trade site could not process these filters."),
            "ssf": self.text("SSF-Modus: Das Runbook fragt nichts bei GGGs Handel an.",
                             "SSF mode: the Runbook asks GGG's trade nothing."),
        }
        self._status(messages.get(code, self.text("Angebote konnten nicht geladen werden.",
                                                  "Could not load listings.")))
        # Lighter than the quiet notes of a search that went well.
        self.message.configure(fg=self.colors.text)

    @staticmethod
    def _offer_levels(query):
        """Level ranges sent with the search; listings outside them are not shown."""
        filters = query["query"].get("filters", {})
        return (filters.get("type_filters", {}).get("filters", {}).get("ilvl", {}),
                filters.get("req_filters", {}).get("filters", {}).get("lvl", {}))

    def _publish_offers(self, page, levels=({}, {}), status="securable"):
        """Show new listings; returns how many fall outside the levels."""
        hidden = 0
        for offer in page.offers:
            if offer.id in self.seen_offers:
                continue
            gear = self._copied_gear(offer.text)
            if not gear:
                continue
            self.seen_offers.add(offer.id)
            if any(levels):
                # Kept even where the listing source ignores level filters.
                values = item_levels(gear)
                if any(value is not None and not limits.get("min", value) <= value <= limits.get("max", value)
                       for value, limits in zip(values, levels)):
                    hidden += 1
                    continue
            if offer.sockets:
                gear["socketed"] = [{"name": name} if name else None for name in offer.sockets]
            card = item_card(gear, self.language)
            self.offers.append((offer, gear, card))
            self._draw_offer(offer, gear, card, status)
        self.left_out = bool(page.offers) and not self.offers
        self._offers_changed()
        return hidden

    def _offer_details(self, offer, card, status):
        details = [card.base] if card.base and card.base != card.title else []
        if age := listing_age(offer.listed, self.language):
            details.append(age)
        if not offer.instant and status != "securable":
            # Only a trade in person needs the seller online; Instant Buyout works either way.
            details.append("Online" if offer.online else "Offline")
        return " · ".join(details)

    def _price_label(self, parent, offer, *, points=OFFER_SMALL[2], icon=OFFER_SMALL[3]):
        # As the HUD writes prices (Fabi, 20.12.2026): whole Exalted and Chaos Orbs, one decimal in any other.
        number = price_text(offer.amount, self.language, offer.currency)
        return show_money(self._label(parent, bold=True, points=points), number, offer.currency, self.px(icon),
                          padx=self.px(4), language=self.language)

    def _hover_target(self, row, targets, card, offer):
        """Resting the mouse on a listing's name or picture shows its item card, a click there keeps it open. The rest
        of the tile shows nothing: scrolling over the listings opened one card after another (Fabi, 24.12.2026)."""
        row.hover_targets = targets
        for widget in targets:
            # Motion too: after the wheel only a mouse that moves counts (_hover_offer).
            for event in ("<Enter>", "<Motion>"):
                widget.bind(event, lambda _, row=row, card=card, offer=offer: self._hover_offer(row, card, offer),
                            add="+")
            widget.bind("<Leave>", lambda _, row=row: self._leave_offer(row), add="+")

    def _draw_offer(self, offer, gear, card, status, *, parent=None, compact=False):
        """A listing as a round tile: title, base and age, price and the Trade button. `compact` leaves out the button.
        Its picture only where it is not the item's own, which stands at the top already."""
        px = self.px
        parent = parent or self.results
        name, small, price, money = self.OFFER_SMALL if compact else self.OFFER_LOOK
        row = tk.Frame(parent, bg=self.tile, padx=px(11), pady=px(6))
        row.pack(fill="x", pady=(px(6), 0))
        round_off(row, px(12))
        row.columnconfigure(1, weight=1)
        size = 28 if compact else 36
        targets = []
        own = getattr(self.card, "icon", None)
        if card.icon and card.icon != own and (art := build_icon(row, card.icon, px(size))):
            picture = tk.Label(row, bg=self.tile, image=art, bd=0, padx=0, pady=0)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(8 if compact else 10)))
            picture.configure(cursor="hand2")
            picture.bind("<Button-1>", lambda _: self._inspect_offer(row, card, offer))
            targets.append(picture)
        label = ttk.Button(row, text=card.title or card.base,
                           style=self._link(self.tile, rarity_color(card.rarity), points=name),
                           command=lambda row=row, card=card, offer=offer: self._inspect_offer(row, card, offer),
                           cursor="hand2", takefocus=False)
        details = self._offer_details(offer, card, status)
        # The name alone stands level with the price.
        # No wider than the name: beside it the mouse opens no card.
        label.grid(row=0, column=1, rowspan=1 if details else 2, sticky="w")
        label.trade_card, label.trade_offer, label.trade_row = card, offer, row
        if details:
            self._label(row, details, color=self.colors.muted, points=small).grid(row=1, column=1, sticky="ew")
        self._price_label(row, offer, points=price, icon=money).grid(
            row=0, column=2, rowspan=2, padx=(px(8), 0 if compact else px(8)), sticky="e")
        if offer.trade_url and not compact:
            self._button(row, self.text("Zum Trade", "Trade"),
                         lambda url=offer.trade_url: self._open_browser(url)).grid(row=0, column=3, rowspan=2,
                                                                                   sticky="e")
        self._hover_target(row, (*targets, label), card, offer)
        return row

    def _inspect_hovered(self, _):
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget and hasattr(widget, "trade_card"):
            self._inspect_offer(getattr(widget, "trade_row", widget), widget.trade_card,
                                getattr(widget, "trade_offer", None))
            return "break"

    # Resting the mouse on a listing's name shows its item; a click keeps the card open.
    HOVER_DELAY = 250

    def _hover_offer(self, row, card, offer):
        if self.hover_card is card:
            return  # The wait runs already; the mouse only moves on the name.
        if self.wheel_at is not None and self.wheel_at == self.window.winfo_pointerxy():
            return  # The wheel moved the name below a resting mouse.
        self.wheel_at = None
        self._cancel_hover()
        if self.preview_pinned or self.preview_card is card and self.preview and self.preview.winfo_exists():
            return
        self.hover_card = card
        self.hover_job = self.window.after(self.HOVER_DELAY,
                                           lambda: self._show_offer(row, card, offer, pinned=False))

    def _leave_offer(self, row):
        self._cancel_hover()
        self.hover_job = self.window.after(120, lambda: self._hover_ended(row))

    def _hover_ended(self, row):
        self.hover_job = None
        if self.preview_pinned or not row.winfo_exists():
            return
        if self.window.winfo_containing(*self.window.winfo_pointerxy()) not in row.hover_targets:
            self._close_preview()

    def _wheel_turned(self):
        """Scrolling closes a card that only shows while the mouse rests, and opens none below the moving list."""
        self.wheel_at = self.window.winfo_pointerxy()
        if not self.preview_pinned:
            self._close_preview()

    def _cancel_hover(self):
        self.hover_card = None
        if self.hover_job is not None:
            self.window.after_cancel(self.hover_job)
            self.hover_job = None

    def _inspect_offer(self, row, card, offer=None):
        self._cancel_hover()
        if self.preview_pinned and self.preview and self.preview.winfo_exists() and self.preview_card is card:
            self._close_preview()
            return
        self._show_offer(row, card, offer, pinned=True)

    def _offer_notes(self, offer):
        """Captions over the listed modifiers: side, tier, affix name and roll range, as GGG names them."""
        notes = {}
        sides = {"P": self.text("Präfix", "Prefix"), "S": self.text("Suffix", "Suffix")}
        for line, tier, name, ranges in getattr(offer, "affixes", ()):
            letter, number = (tier[:1].upper(), tier[1:]) if tier[:1].isalpha() else ("", tier)
            parts = [" ".join(part for part in (sides.get(letter, ""), f"T{number}" if number else "") if part)]
            parts += [name, ranges]
            note = " · ".join(part for part in parts if part)
            if note:
                notes[_display_line(line, self.language)] = note
        return notes

    def _show_offer(self, row, card, offer, *, pinned):
        self._cancel_hover()
        if not row.winfo_exists():
            return
        self._close_preview()
        popup = self.preview = tk.Toplevel(self.window)
        # Shown once at its size and place: mapped by the idle tasks below, it showed at its first measure (416x296)
        # and jumped twice (round 2 of the night run 19.12.2026).
        popup.withdraw()
        self.preview_card, self.preview_pinned = card, pinned
        popup.transient(self.window)
        if not pinned:
            # A hover card takes no focus and has no title bar; it closes when the mouse leaves the listing.
            popup.overrideredirect(True)
        popup.attributes("-topmost", True)  # the trade window it belongs to stays on top, too
        popup.title(card.title)
        popup.bind("<Escape>", lambda _: self._close_preview())
        popup.configure(bg=self.shell)
        # The game's fonts on the card follow px: with the writing it grows as the window does.
        share = self.writing / self.zoom
        rendered = render_item_card(popup, card, self.theme, px=lambda length: self.px(length * share),
                                    font=lambda size, weight: (self.family, self.pt(size), weight),
                                    notes=self._offer_notes(offer))
        inset = self.px(8)
        footer = None
        if offer and (when := listing_time(offer.listed, self.language)):
            listed = self.text(f"Eingestellt {listing_age(offer.listed, 'de')} · {when}",
                               f"Listed {listing_age(offer.listed, 'en')} · {when}")
            # Packed first at the bottom, so a card taller than measured cannot push it out.
            footer = self._label(popup, listed, color=self.colors.muted, points=9)
            footer.pack(side="bottom", fill="x", padx=inset, pady=(self.px(5), inset))
        rendered.pack(fill="both", expand=True, padx=inset, pady=(inset, 0 if footer else inset))
        width = self.px(310 * share)
        # The card wraps its lines to its width; tell it that width before measuring its height.
        # Tk delivers the event only to a window that exists, so create it first.
        rendered.winfo_id()
        rendered.event_generate("<Configure>", width=width - 2 * inset)
        popup.update_idletasks()
        height = popup.winfo_reqheight()
        left = row.winfo_rootx() - width - self.px(7)
        if left < 0:
            # Beside the window on the right; the card must not cover the listing the mouse rests on.
            right = self.window.winfo_rootx() + self.window.winfo_width() + self.px(7)
            left = right if right + width <= popup.winfo_screenwidth() else row.winfo_rootx()
        top = min(row.winfo_rooty(), popup.winfo_screenheight() - height - self.px(42))
        popup.geometry(f"{width}x{height}{left:+d}{max(0, top):+d}")
        # At its real width the card can wrap a line more than measured; then it grows to fit.
        popup.update_idletasks()
        if (needed := popup.winfo_reqheight()) > height:
            top = min(row.winfo_rooty(), popup.winfo_screenheight() - needed - self.px(42))
            popup.geometry(f"{width}x{needed}{left:+d}{max(0, top):+d}")
        settled = []

        def on_screen(event):
            # The card's header draws at its real width only (poe2_item_frame.ItemHeader), which Tk lays out once the
            # window is mapped: a name on two lines took 4 pixels more on screen and cut the card's last line. Laid
            # out then, the card grows to fit, in place.
            if event.widget is not popup or settled:
                return
            settled.append(True)
            popup.update_idletasks()
            shown = popup.winfo_height()
            if popup.winfo_exists() and (more := popup.winfo_reqheight()) > shown > 1:
                top = min(row.winfo_rooty(), popup.winfo_screenheight() - more - self.px(42)) if row.winfo_exists() \
                    else popup.winfo_rooty()
                popup.geometry(f"{width}x{more}{left:+d}{max(0, top):+d}")

        popup.bind("<Map>", on_screen, add="+")
        popup.deiconify()
        if pinned:
            self.looks.dress(popup, caption=self.colors.bar)

    def _close_preview(self):
        self._cancel_hover()
        if self.preview and self.preview.winfo_exists():
            self.preview.destroy()
        self.preview, self.preview_card, self.preview_pinned = None, None, False

    # Ctrl and the wheel change the tolerance by this many percent a notch (Fabi, 27.12.2026).
    TOLERANCE_NOTCH, NOTCH = 5, 120

    def _wheel_tolerance(self, widget):
        widget.bind("<Control-MouseWheel>", lambda event: self._turn_tolerance(event.delta))
        widget.bind("<Control-Button-4>", lambda _: self._turn_tolerance(self.NOTCH))
        widget.bind("<Control-Button-5>", lambda _: self._turn_tolerance(-self.NOTCH))

    def _control_held(self):
        """Ctrl as the system knows it: Windows sends the wheel to the window below the mouse, and while another
        program has the keyboard, its event does not tell of the key."""
        held = getattr(getattr(self.app, "native", None), "control_held", None)
        return held is not None and held() is True

    def _turn_tolerance(self, delta):
        """Up widens the tolerance to the next multiple of 5 %, down narrows it, between 0 and 100 %; the list does not
        scroll. A view that searches by itself waits for the last notch, as after any other change (_query_changed)."""
        turned = self.wheel_rest + delta if delta * self.wheel_rest > 0 else delta
        notches, step = int(turned / self.NOTCH), self.TOLERANCE_NOTCH
        self.wheel_rest = turned - notches * self.NOTCH
        if not notches or self.listing is None or not self.filter_rows:
            return "break"
        typed = self.tolerance.get().strip()
        percent = float(typed.replace(",", ".")) if self._valid_tolerance(typed) else float(DEFAULT_TOLERANCE)
        start = math.floor(percent / step) if notches > 0 else math.ceil(percent / step)
        percent = f"{min(100, max(0, (start + notches) * step))}"
        if percent != typed:
            self._hide_tip()
            self.tolerance.set(percent)
        return "break"

    def _scroll(self, event, direction):
        if self._control_held():
            return self._turn_tolerance(getattr(event, "delta", 0) or -direction * self.NOTCH)
        if isinstance(event.widget, (ttk.Combobox, tk.Text)):
            return
        self._wheel_turned()
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _scrolled(self, first, last):
        self.scrollbar.set(first, last)

    def _canvas_configured(self, event):
        self.canvas.itemconfigure(self.contents, width=event.width)
        self._update_region()

    def _update_region(self):
        """The scroll region is never shorter than the view. A shorter one lets Tk scroll the content down and
        leaves an empty band above it."""
        canvas = self.canvas
        bottom = (canvas.bbox(self.contents) or (0, 0, 0, 0))[3]
        canvas.configure(scrollregion=(0, 0, max(1, canvas.winfo_width()), max(bottom, self._least_region(), 1)))

    def _least_region(self):
        return self.canvas.winfo_height()

    # The size of the page the window last grew for.
    body_size = None

    def _body_configured(self, event):
        self._update_region()
        if not self.window.winfo_ismapped() or self.body_size == (event.width, event.height):
            # Scrolled, the page only moves: a window made smaller by hand must not spring back.
            return
        self.body_size = event.width, event.height
        if self.fit_job is None:
            self.fit_job = self.window.after_idle(self._fit_height)

    # True while _fit_to_content measures the content and sizes the window itself.
    fitting = False

    def _fit_height(self):
        self.fit_job = None
        if self.fitting:
            return
        window, px = self.window, self.px
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            # A window the player made smaller keeps its size: its content did not grow.
            return
        # The packer arranges in idle tasks of its own: read at once, the content's height fell short of its final
        # one and the window grew twice (detailed view 784, 934, 1148 px; round 2 of the night run 19.12.2026).
        # Settled first, one growth; a growth the settling queues waits meanwhile.
        self._settle()
        if not window.winfo_exists():
            return
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            return
        x, y = window_origin(window)
        width, height = window.winfo_width(), window.winfo_height()
        _, top, _, bottom = self._work_area(window)
        fitted = min(height + extra, self._most_height(top, bottom))
        if fitted > height:
            if self.centered_at is not None:
                # A window the player has not moved stays in the middle of the screen as it grows.
                x, y = self.centered_at[0], self._centered_top(top, bottom, fitted)
                self.centered_at = (x, y)
                self._place_content(x, y, width, fitted)
            else:
                y = max(top, min(y, bottom - fitted - px(40)))
                place_window(window, x, y, width, fitted)

    def _most_height(self, top, bottom):
        """How tall the window may get on this screen."""
        return bottom - top - self.px(52)

    def _opening_height(self, height):
        """The height the window opens at, given its content's; a view may ask for more."""
        return height

    def _opening_left(self, left, right, width):
        """Where the content opens: in the middle of the screen the HUD is on, wherever the HUD itself sits."""
        return left + max(0, right - left - width) // 2

    def _centered_top(self, top, bottom, height):
        """The top of the content: the window with its title bar centred, the title bar never above the screen and the
        actions never closer to the bottom than they need to stay clear of the taskbar. A window with a place of its
        own keeps that top, and moves up only as far as a taller check needs."""
        title = self._frame_insets()[1]
        if (kept := self.kept_top if self.kept_top is not None else self.open_top) is not None:
            return max(top + title, min(kept, bottom - height))
        frame = max(top, min(top + (bottom - top - height - title) // 2, bottom - height - title - self.px(40)))
        return frame + title

    def _frame_insets(self):
        window = self.window
        if window.winfo_ismapped():
            origin = window_origin(window)
            insets = (window.winfo_rootx() - origin[0], window.winfo_rooty() - origin[1])
            # A window still on its way to the screen reports nonsense, a frame is never that wide; and before KWin
            # has framed it, it reads as having none: a frame once seen stays.
            if all(0 <= inset <= self.px(80) for inset in insets) and any(insets):
                TradeDialog.frame_insets = insets
        return TradeDialog.frame_insets

    def _place_content(self, x, y, width, height):
        """Puts the window's content at (x, y): geometry() places the frame around it."""
        left, top = self._frame_insets()
        place_window(self.window, x - left, y - top, width, height)

    def _frame_settled(self, event=None):
        """The first window of a session learns its frame only once it shows (KWin frames it a moment after it is
        mapped, its Configure says so): it moves by that much, once."""
        if (event is not None and event.widget is not self.window) or self.frame_fixed:
            return
        if self.centered_at is not None and (insets := self._frame_insets()) != self.placed_with:
            # Once only: each move answers with a Configure of its own.
            self.placed_with, self.frame_fixed = insets, True
            _, top, _, bottom = self._work_area(self.window)
            height = self.window.winfo_height()
            self.centered_at = (self.centered_at[0], self._centered_top(top, bottom, height))
            self._place_content(*self.centered_at, self.window.winfo_width(), height)

    def _moved_by_hand(self, event):
        # Moving or resizing happens with a mouse button held; from then on the window stays where it was put.
        if event.widget is not self.window:
            return
        if not self.steady.held():
            self.resting_width, self.resting_dpi = self.window.winfo_width(), self._window_dpi()
            return
        if self.centered_at is not None:
            self.known_spot, self.centered_at = self.centered_at, None
        spot = self.window.winfo_rootx(), self.window.winfo_rooty()
        if not self.KEEPS_PLACE:
            return
        if spot != self.known_spot:
            self.known_spot, self.moved = spot, True
        self._width_by_hand()
        if self.place_job is None and (self.moved or self.dragged_width is not None):
            self.place_job = self.window.after(self.PLACE_WAIT, self._keep_place)

    def _width_by_hand(self):
        """Takes note of the width the player drags the window to. Moving it changes the width too, but not for good:
        off the edge it was snapped to, down from full size, or onto a monitor with another scale."""
        width = self.window.winfo_width()
        if self.dragged_width is None:
            if width in (self.resting_width, self.open_width) or self._maximised():
                return
            if self.resting_dpi != (dpi := self._window_dpi()):
                self.resting_width, self.resting_dpi = width, dpi
                return
        self.dragged_width = width

    def _window_dpi(self):
        """The scale of the monitor the window is on, 0 where the system does not say."""
        native = getattr(self.app, "native", None)
        try:
            return int(native.dpi_for_window(native.hwnd(self.window)))
        except (AttributeError, OSError, TypeError, ValueError, tk.TclError):
            return 0

    def _maximised(self):
        window = self.window
        return window.state() == "zoomed" or (window.tk.call("tk", "windowingsystem") == "x11"
                                              and bool(window.attributes("-zoomed")))

    PLACE_WAIT = 200

    def _keep_place(self):
        """The mouse button is up: this is the window's place and width now, for this check and the next ones."""
        self.place_job = None
        if self.steady.held():
            self.place_job = self.window.after(self.PLACE_WAIT, self._keep_place)
            return
        if self.moved:
            self.centered_at = self.known_spot = self.window.winfo_rootx(), self.window.winfo_rooty()
            self.kept_top = self.known_spot[1]
        if self.dragged_width is not None:
            self.dragged_width = self.resting_width = self.open_width = self.window.winfo_width()
        self._save_by_hand()

    def _save_by_hand(self):
        """Keeps what the player changed on the window, its place, its width or both."""
        if self.moved:
            self.moved = False
            self._save_place()
        if self.dragged_width is not None:
            share, self.dragged_width = self.dragged_width / self._kept_base(), None
            save = getattr(self.app, "save_preferences", None)
            if callable(save):
                save(**{self.WIDTH_PREF: round(share, 5)})

    def _save_place(self):
        save = getattr(self.app, "save_preferences", None)
        if callable(save):
            save(**{self.PLACE_PREF: list(self.known_spot)})

    def _kept_place(self):
        """Where the player last put a price check (x, y of its content), None before they ever moved one. Another view
        of the same check stands where the one before it did."""
        if self.home is not None:
            return self.home
        prefs = getattr(self.app, "prefs", None)
        if self.KEEPS_PLACE and isinstance(prefs, dict):
            # A check with a place of its own takes the item check's until it was moved itself.
            for spot in (prefs.get(self.PLACE_PREF), prefs.get(TradeDialog.PLACE_PREF)):
                if isinstance(spot, (list, tuple)) and len(spot) == 2 and all(type(value) is int for value in spot):
                    return tuple(spot)
        return None

    def _area_at(self, spot):
        """The work area of the screen `spot` lies on, else of the nearest one (that screen may be gone)."""
        native = getattr(self.app, "native", None)
        return native.work_area(point=(spot[0] + self.px(60), spot[1] + self.px(10))) if native else None

    def _on_destroy(self, event):
        if event.widget is not self.window:
            return
        if self.place_job is not None:
            # Closed right after the move.
            self.window.after_cancel(self.place_job)
            self.place_job = None
            self._save_by_hand()
        # A timer left behind calls a command that is gone, or by then another one of the same name: a tooltip's switched
        # on the item level of the next check (28.12.2026).
        for job in (self.league_job, self.request_job, self.fit_job, self.market_job, self.limit_job, self.leave_job,
                    self.show_job, self.hover_job, self.rest_job, self.view_job, self.give_job, self.sight_job,
                    self.restyle_job, self.tip_job):
            if job is not None:
                self.window.after_cancel(job)
        # Without this every closed price window stayed in memory with all its widgets and pictures: Tcl still held
        # the trace callbacks, and they the dialog (Dauertest 19.12.2026).
        self._unwatch(self.traces)

    def _unwatch(self, traces):
        """Take these entries of `traces` off their variables."""
        for variable, trace in traces:
            try:
                variable.trace_remove("write", trace)
            except tk.TclError:
                pass
        self.traces = [entry for entry in self.traces if entry not in traces]

    def _watch(self, variable, callback):
        """trace_add that ends with the window, see _on_destroy."""
        self.traces.append((variable, variable.trace_add("write", callback)))

    def _work_area(self, anchor):
        native = getattr(self.app, "native", None)
        if anchor is self.window and self.kept_top is not None and not anchor.winfo_viewable():
            if area := self._area_at(self.centered_at):
                return area
        if native and not anchor.winfo_viewable():
            # A hidden HUD ("Nur Preis-Check") has no place of its own: the check opens where the mouse is, in game.
            return native.work_area(point=anchor.winfo_pointerxy()) or (
                0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty()
        w, h = anchor.winfo_width(), anchor.winfo_height()
        workarea = native.work_area(rect=(x, y, x + w, y + h)) if native else None
        return workarea or (0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())

    def _opening_width(self, owner):
        """(the place the player gave the check or None, the screen's work area, the width it opens with)."""
        kept = self._kept_place()
        area = kept and self._area_at(kept) or self._work_area(owner)
        width = self.open_width = min(self._usual_width(), max(1, area[2] - area[0] - self.px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        return kept, area, width

    def _open_window(self, kept, area, width, height):
        """Size and place of the window about to show."""
        window = self.window
        left, top, right, bottom = area
        x = self._opening_left(left, right, width)
        if kept:
            x, self.kept_top = max(left, min(kept[0], right - width)), kept[1]
        y = self._centered_top(top, bottom, height)
        self.centered_at = (x, y)
        self.placed_with = left_in, top_in = self._frame_insets()
        window.geometry(f"{width}x{height}+{x - left_in}+{y - top_in}")
        window.minsize(min(self._least_width(), width), min(self.px(305), height))
        bind_split(window, "<Map>", self._frame_settled)
        bind_split(window, "<Configure>", self._frame_settled)

    def _show(self, owner):
        window, px = self.window, self.px
        kept, area, width = self._opening_width(owner)
        _, top, _, bottom = area
        window.update_idletasks()
        self.canvas.configure(height=max(px(self.MIN_VIEWPORT_HEIGHT), self.body.winfo_reqheight()))
        window.update_idletasks()
        # The content is placed, so the window takes its height from it rather than from Tk's request.
        height = min(max(self.window_px(self.BASE_HEIGHT), self._opening_height(self.content.winfo_reqheight())),
                     max(1, bottom - top - px(52)))
        self._open_window(kept, area, width, height)
        if self.SHOW_WHEN_READY:
            self.show_job = window.after(self.SHOW_WAIT, self._reveal)
            return
        # Shown once what the opening starts right after this stands: the search a copied item starts by itself
        # (search_on_open) puts its state into the window, in the Verdict a line and a price more, and the window
        # grew by them on screen right after it showed (round 2 of the night run 19.12.2026).
        self.show_job = window.after_idle(self._reveal_fitted)

    def _reveal_fitted(self):
        self.show_job = None
        if not self.shown and self.window.winfo_exists():
            # Only ever larger: an empty check keeps the room _show gives it (MIN_VIEWPORT_HEIGHT).
            self._settle()
            if self.window.winfo_exists() and self.body.winfo_reqheight() > float(self.canvas.cget("height")):
                self._fit_to_content()
        self._reveal()

    def _settle(self):
        """Lays the content out now; the window's own growth it queues waits meanwhile (_fit_height)."""
        fitting, self.fitting = self.fitting, True
        try:
            self.window.update_idletasks()
        finally:
            self.fitting = fitting

    def _reveal(self):
        """Puts the window on screen, once: at once, or for SHOW_WHEN_READY once its content stands."""
        if self.show_job is not None:
            self.window.after_cancel(self.show_job)
            self.show_job = None
        window = self.window
        if self.shown or not window.winfo_exists():
            return
        self.shown = True
        window.deiconify()
        self.looks.dress(window, caption=getattr(self.colors, self.HEAD_GROUND))
        if self.focus_on_show is not None:
            self._take_focus()
        if self.CLOSE_ON_LEAVE and self.TAKES_FOCUS:
            self.click_beside = ClickBeside(window, self.app, self._clicked_beside, caption=self._frame_insets()[1])

    def _take_focus(self):
        focus, forced = self.focus_on_show
        self.focus_on_show = None
        if focus is not None and focus.winfo_exists():
            if forced:
                focus.focus_force()
            else:
                focus.focus_set()
