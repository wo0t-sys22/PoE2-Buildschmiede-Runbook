"""The Farm tab of the Endgame reader (Fabi's choice of 20.12.2026); it takes the place of the Map Device tab.

It shows the farming strategy chosen in the Atlas planner (AtlasTreeState.strategy) as a way of six steps
(poe2_farm_card, layout A of 22.12.2026): Atlas, League, Master, Waystone, Tablets, Map. The page opens at the first
step without a tick; a click on the bar shows any other. The ticks are the planner's (AtlasTreeState.step_done; Fabi,
23.12.2026): each farm keeps its own until one takes them back, those of Waystone and Map until the next map
(EndgamePanel.farm_map_changed), and a ticked tree has its points set in both; in a map the card folds to one line.
Ticks from before, kept in a preference of their own (FARM_CHECKS), join them once. Below the Tablets stand the own
ones: copied in the game with Ctrl+C, each shows what it is worth (the market values of its modifiers and, on a click,
GGG's cheapest listings like it) and whether it fits the farm. The tablets' budgets come with the prices of today where
the Runbook read them (poe2_tablet_market): the page starts the day's reading once and shows them when they are there.

Without a strategy the tab shows the farms to choose from (the strategy is chosen here; Fabi, 23.12.2026). A link into
the former Map Device's parts (a tablet base's affixes, the tablet strategies and rules, crafting) still opens that
part below, to read.
"""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from queue import Empty, SimpleQueue

from poe2_atlas_looks import SELECT
from poe2_atlas_tree import MAIN_TREE
from poe2_atlas_tree_ui import FONT_STEP, OWN_VIEW, STRATEGY_FARM, TREE_STEPS
from poe2_device_strip import trade_league
from poe2_farm_card import FarmCard, OwnTablets, empty_view, farm_book, farm_view, text as card_text
from poe2_farm_steps import STEPS, Label, Tile, text as step_text
from poe2_farming_strategies import TABLET_USES, base_price, load_strategies, strategy as find_strategy, waystone_trade
from poe2_language import display_label
from poe2_tablet_market import tablets_today, use_league
from poe2_tablets import (base_name, estimate, load_tablets, market_value, mod_lines, mods_of, parse_tablet,
                          price_label, sought_after, tablet_art)

FARM_CHECKS = "farm_checks"  # until 23.12.2026 the profile's ticks of the Farm: strategy id -> steps (take_checks)
TRADE_TABS = 4  # "Alles auf Trade" opens that many searches at most, each a plain link in the browser
SECTIONS = ("explore", "strategies", "craft")  # the former Map Device's parts, below the Tablets step
TEXT = {
    "no_tablet": ("Keine Tafel in der Zwischenablage", "Kein Tablet in der Zwischenablage",
                  "No tablet on the clipboard"),
    "remove": ("Entfernen", "Entfernen", "Remove"),
    "valuable": ("Wertvoll", "Wertvoll", "Valuable"),
    "uses": ("{uses} Nutzungen", "{uses} Nutzungen", "{uses} uses"),
    "market": ("Marktwert ab ≈ {value}", "Marktwert ab ≈ {value}", "Market value from ≈ {value}"),
    "sought": ("begehrt", "begehrt", "sought"),
    "trade_now": ("Trade jetzt: ab {price} ({count} Angebote)", "Trade jetzt: ab {price} ({count} Angebote)",
              "Trade now: from {price} ({count} listings)"),
    "trade_none": ("Trade jetzt: keine gleichen Angebote", "Trade jetzt: keine gleichen Angebote",
                   "Trade now: no listings like it"),
    "trade_wait": ("Trade-Preis wird geprüft", "Trade-Preis wird geprüft", "Checking the trade price"),
    "trade_check": ("Trade-Preis prüfen", "Trade-Preis prüfen", "Check trade price"),
    "trade_note": ("Eine Suche bei GGG nach gleichen Tafeln, nur auf deinen Klick.",
                   "Eine Suche bei GGG nach gleichen Tablets, nur auf deinen Klick.",
                   "One search at GGG for tablets like it, only on your click."),
    "trade_off": ("Trade-Preis gerade nicht abrufbar", "Trade-Preis gerade nicht abrufbar",
                  "Trade price not available right now"),
    "fit_ok": ("Passt zur Farm", "Passt zur Farm", "Fits the farm"),
    "fit_missing": ("Pflicht-Mod fehlt", "Pflicht-Mod fehlt", "Required mod missing"),
    "fit_other": ("Keine Tafel dieser Farm", "Kein Tablet dieser Farm", "Not a tablet of this farm"),
    "lacking": ("fehlt", "fehlt", "missing"),
    "extra": ("Bonus", "Bonus", "Bonus"),
    "explore": ("Affixe erkunden", "Affixe erkunden", "Explore affixes"),
    "explore_hint": ("★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Sofortkäufen.",
                     "★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Instant Buyouts.",
                     "★ counts for {goal}, ◆ is sought on the market, prices from the cheapest instant buyouts."),
    "strategies": ("Strategien", "Strategien", "Strategies"),
    "craft": ("Tafeln craften", "Tablets craften", "Crafting tablets"),
    "market_stand": ("Marktstand {date} · {league}", "Marktstand {date} · {league}", "Market data {date} · {league}"),
    "prefix": ("Präfix", "Prefix", "Prefix"),
    "suffix": ("Suffix", "Suffix", "Suffix"),
}
RARITIES = {"normal": ("Normal", "Normal", "Normal"), "magic": ("Magisch", "Magic", "Magic"),
            "rare": ("Selten", "Rare", "Rare"), "unique": ("Einzigartig", "Unique", "Unique")}
VALUABLE = 2.0  # an own tablet is valuable once a sought-after modifier or GGG's listings put it this far over its base
COPY_FEEDBACK_MS = 1600
NOTICE_MS = 3000


def text(key, language, **values):
    if key in TEXT:
        return display_label(TEXT[key], language).format(**values)
    return card_text(key, language, **values)


def chosen_strategy(state):
    """The strategy the Atlas planner set, else None."""
    return find_strategy(load_strategies(), state.strategy) if getattr(state, "strategy", "") else None


def step_tree(entry, step):
    """The sub-tree of a farm's step, "" for a step without one."""
    return MAIN_TREE if step == "atlas" else entry["pillars"]["league_tree"].get("tree") or "" \
        if step == "league" else ""


def done_steps(state, entry):
    """The steps of the chosen farm that are done, as the planner has them (AtlasTreeState.step_done)."""
    done = set()
    for step in STEPS:
        subtree = step_tree(entry, step)
        if step in TREE_STEPS and subtree not in state.tree.trees or \
                step == "master" and not state.master_choices(entry["pillars"]["master"]["master"]):
            continue
        if state.step_done(step, STRATEGY_FARM + entry["id"], subtree):
            done.add(step)
    return done


def take_checks(state, preference):
    """The ticks the Farm kept apart from the planner's until 23.12.2026 join the state's (AtlasTreeState.take_checks);
    True when there were some, the preference is empty from then on."""
    stored = preference(FARM_CHECKS, {})
    if not isinstance(stored, dict) or not any(stored.values()):
        return False
    state.take_checks(stored)
    return True


def next_step(steps, key):
    """Where the way goes on after a tick at key: the next step without one, else the first open one, at the end the
    last. steps are the card's (farm_view), key's own tick is just set."""
    order = [step["key"] for step in steps]
    open_steps = [step["key"] for step in steps if not step["done"] and step["key"] != key]
    after = [step for step in open_steps if order.index(step) > order.index(key)]
    return (after or open_steps or order[-1:])[0]


def own_fit(tablet, groups):
    """("ok", name) when the own tablet is one of the farm's with every required modifier, ("missing", labels) when
    its kind is but modifiers are missing, ("other", "") else."""
    missing = None
    for group in groups:
        base = group["base"]
        if base.startswith("unique:"):
            same = tablet.rarity == "unique" and (tablet.name or "").casefold() in {
                base.removeprefix("unique:").casefold(), group["name"].casefold()}
        else:
            same = base == "any" or base == tablet.base
        if not same:
            continue
        lacking = [label or line for mod, line, label in group["required"] if mod not in tablet.mods]
        if not lacking:
            return "ok", group["name"]
        if missing is None or len(lacking) < len(missing):
            missing = lacking
    return ("missing", missing) if missing else ("other", "")


def own_view(index, tablet, groups, language, data, *, trade=None, checkable=False):
    """What the card of an own tablet shows (poe2_farm_card.OwnTablets), without Tk: its name and kind, whether it fits
    the farm, what it is worth and its modifiers whole, each with chips for what the farm wants and the market seeks;
    trade is GGG's answer (FarmPage.prices), checkable whether the button for GGG's price stands there."""
    name = tablet.name if tablet.rarity in ("rare", "unique") and tablet.name else ""
    kind = [base_name(tablet.base, language, data)] if name else []
    kind.append(display_label(RARITIES.get(tablet.rarity, RARITIES["normal"]), language))
    if tablet.uses:
        kind.append(text("uses", language, uses=tablet.uses))
    value, sought = estimate(tablet, data)
    # The plain base's price of the day (the planner's "Rohling"), else its stored market value; never the website's
    # row of the base: poe.ninja counts there whatever carries that name (Fabi, L138: a Breach Tablet at 54 Ex).
    base = base_price(tablet.base, data) or data.get("market", {}).get("base", {}).get(tablet.base, {}).get("median")
    value = base if value is None else value
    traded = trade[1] if trade and trade[0] == "ok" else None
    worth = []
    if sought or (traded is not None and base and traded >= VALUABLE * base):
        worth.append(Label(text("valuable", language), star=True))
    # The stored values are of a tablet still fresh: with three uses left it sells for far less (25.12.2026).
    if value is not None and (tablet.uses is None or tablet.uses >= TABLET_USES):
        worth.append(Label(text("market", language, value=price_label(value, data, language))))
    if trade:
        worth.append(Label(text("trade_now", language, price=price_label(trade[1], data, language), count=trade[2])
                           if trade[0] == "ok" else text(f"trade_{trade[0]}", language)))
    fits, detail = own_fit(tablet, groups)
    required = {mod for group in groups for mod, _, _ in group["required"]}
    bonus = {mod for group in groups for mod, _, _ in group["bonus"]}
    must, mods = step_text("required", language), []
    for position, mod in enumerate(tablet.mods):
        # The tablet's own roll as the game copied it, else the modifier's range.
        line = tablet.lines[position] if position < len(tablet.lines) else " · ".join(mod_lines(mod, language, data))
        chips = [Label(must if mod in required else text("extra", language))] if mod in required | bonus else []
        mods.append((line, chips + [Label(text("sought", language), star=True)] * sought_after(mod, data), False))
    if fits == "missing":
        mods += [(line, [Label(text("lacking", language))], True) for line in detail]
    actions = [("price", text("trade_check", language), Tile(text("trade_check", language), rows=(
        ("text", text("trade_note", language)),)))] if checkable else []
    return {"index": index, "art": tablet_art(tablet.base, data),
            "title": name or base_name(tablet.base, language, data),
            "kind": kind, "fits": fits, "verdict": text(f"fit_{fits}", language), "worth": worth, "mods": mods,
            "must": must, "actions": [*actions, ("remove", text("remove", language), None)]}


class FarmPage:
    """One render of the Farm tab into the panel's reader text."""

    # Trade prices of own tablets for this run of the Runbook: raw text -> ("ok", price, count) / ("none",) /
    # ("off",) / ("wait",). GGG counts every search of the computer, so a tablet is checked only on a click
    # (Fabi, 18.12.2026), one after another by a single worker and within the item check's limits.
    prices = {}
    price_jobs = None
    pasted = False

    def __init__(self, panel, state, on_change=None):
        self.panel, self.state, self.on_change = panel, state, on_change
        self.language = panel.get_language()
        self.px, self.palette = panel.px, panel.palette
        self.tone = panel.tab_colors.get("farm", panel.palette["gold"])
        self.league = trade_league(getattr(panel, "app", None))
        use_league(self.league)
        self.entry = chosen_strategy(state)
        self.view = None
        self.card = self.empty = self.own = None
        self.below = ()  # what this render wrote below the card (_shown_below)
        self.notice = ""  # nothing to paste: said for a moment at the button
        self.copied, self.copy_job = "", None
        self._arrive()
        panel.farm_page = self
        self._build()
        state.watch("hud", self._external_change)

    def _arrive(self):
        """The tab opened, a link leads here or the farm is another one: it starts at the link's step, else at the
        first open one. A link means the step, so in a map it opens the card too."""
        panel, ident = self.panel, self.entry["id"] if self.entry else ""
        # What a search leads to stands below the Tablets.
        jump = panel.farm_jump or ("tablets" if panel.focus_title and self._linked() else "")
        if panel.farm_opened and self.entry and not jump:
            panel.guide_sections.pop(("farm",), None)  # what an earlier link opened is read by now
        if panel.farm_opened or jump or panel.farm_shown != ident:
            panel.farm_step, panel.farm_list = jump or None, False
        if jump:
            panel.farm_folded = False
        panel.farm_opened, panel.farm_jump, panel.farm_shown = False, "", ident

    def _linked(self):
        """The part of the former Map Device a link or "Selbst craften" opened, "" without one."""
        linked = self.panel.guide_sections.get(("farm",), "")
        return linked if linked in SECTIONS else ""

    # Layout -----------------------------------------------------------------------------------------------------
    def _font(self, size, weight="normal", title=False):
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _band(self):
        frame = tk.Frame(self.panel.text, bg=self.panel.text["bg"])
        frame.detail_inset = frame.detail_right = 0
        frame.columnconfigure(0, weight=1)
        self.panel.card_grids.append((frame, 1, []))
        self.panel._embed_line(frame)
        return frame

    def _canvas(self, cls, on, **values):
        panel, palette = self.panel, self.palette
        band = self._band()
        canvas = cls(band, ground=panel.text["bg"], card=panel.card_fill(palette["control"]), raw=palette["control"],
                     text=palette["text"], muted=palette["muted"], px=self.px, font=self._font, on=on,
                     chosen=palette.get("active") or SELECT, **values)
        canvas.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))
        canvas.detail_at_point = canvas.tip_at
        canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(canvas)
        return canvas

    def _build(self):
        if self.entry is None:
            self.empty = self._canvas(FarmCard, {"farm": self.choose_farm, "planner": self.choose_strategy},
                                      room=self._room)
            self.empty.show(empty_view(self.state.tree, self.language))
        else:
            self._refresh_market()
            self.card = self._canvas(FarmCard, {
                "fold": self.toggle_fold, "change": self.toggle_list, "farm": self.choose_farm,
                "planner": self.choose_strategy, "step": self.show_step, "tick": self.toggle_tick,
                "plan": self.take_plan,
                "large": self.open_large, "copy": self.copy_search, "trade_waystone": self.trade_waystone,
                "level": self.choose_budget, "trade": self.open_trade, "trade_all": self.trade_all,
                "craft": self.open_crafting, "paste": self._paste, "map": self.open_map}, room=self._room)
            # A render after this one or the closed HUD: the "Kopiert" of this one has nothing left to reset.
            self.card.bind("<Destroy>", lambda _event: self._cancel_copy(), add="+")
            self._fill_card()
            self.below = self._shown_below()
            if "own" in self.below:
                self._own_tablets()
        linked = self._linked()
        if linked and (self.entry is None or linked in self.below):
            self._explore(only=linked)

    def _room(self):
        """The height the card may have before the HUD's arrows come (EndgamePanel.reader_room), None unsaid."""
        room = self.panel.reader_room()
        # The band's own gap (_canvas), the reader's after the band and its last, empty line.
        return None if room is None else room - 2 * self.px(2) - self.panel.block_gap - 1

    def keep_room(self):
        """The HUD is about to fit its height: the card first, for what it may have now; whether it changed."""
        card = self.card or self.empty
        return card is not None and bool(card.winfo_exists()) and card.keep_room()

    def backdrop_surfaces(self):
        """The cards a see-through HUD needs shaded from behind, in the reader's coordinates: (x1, y1, x2, y2, colour,
        radius) as EndgamePanel.backdrop_surfaces."""
        reader = self.panel.text
        for canvas in (self.card or self.empty, self.own):
            if canvas is None or not canvas.winfo_exists() or not canvas.winfo_viewable():
                continue
            left, top = canvas.winfo_rootx() - reader.winfo_rootx(), canvas.winfo_rooty() - reader.winfo_rooty()
            for x0, y0, x1, y1, radius in canvas.surfaces:
                yield left + x0, top + y0, left + x1, top + y1, canvas.raw, radius

    def _in_map(self):
        return bool(getattr(getattr(self.panel, "app", None), "in_endgame_map", False))

    def checks(self):
        return done_steps(self.state, self.entry) if self.entry else set()

    def _make_view(self):
        panel = self.panel
        return farm_view(self.entry, self.state.tree, self.language, checks=self.checks(), in_map=self._in_map(),
                         folded=panel.farm_folded, step=panel.farm_step, listing=panel.farm_list, state=self.state,
                         copied=self.copied, data=self.data, notice=self.notice,
                         budget_level=self.state.price_levels.get(self.entry["id"]))

    @property
    def data(self):
        """The tablets' data with the prices of today, the planner's too (poe2_tablet_market.tablets_today)."""
        return tablets_today(self.league)

    def _refresh_market(self):
        """The tablets' prices of today: the day's reading of the strategy's budgets once (poe2_tablet_market), only
        while the Runbook may go online; the page renders again when they are there."""
        if not self._can_check():
            return
        from poe2_tablet_market import cache_path, refresh
        app = getattr(self.panel, "app", None)
        try:
            reading = refresh([self.entry], load_tablets(), self.league, getattr(app, "market", None), cache_path())
        except Exception:  # noqa: BLE001 - the shipped prices stay
            return
        if reading is not None:
            self._await_market(reading)

    def _await_market(self, reading):
        """Looks again in a moment: one job per panel (EndgamePanel.destroy cancels it), as a reading takes minutes
        and every render in between asks for it again."""
        if self.panel.farm_market_job is not None:
            self.panel.after_cancel(self.panel.farm_market_job)
        self.panel.farm_market_job = self.panel.after(2000, self._market_done, reading)

    def _market_done(self, reading):
        """The day's reading, the planner's too where it started it: the page shows the new prices once it is done."""
        self.panel.farm_market_job = None
        if not reading.done():
            self._await_market(reading)
            return
        page = getattr(self.panel, "farm_page", None)
        if reading.cache and page is not None and page._alive():
            page._rerender()

    def _fill_card(self):
        self.view = self._make_view()
        self.card.show(self.view)
        self._fit()

    def _fit(self):
        self.panel._fit_card_grids()
        self.panel._schedule_fit()

    # The card's actions -----------------------------------------------------------------------------------------
    def _alive(self):
        return self.panel.farm_page is self and self.panel.tab == "farm" and self.panel.text.winfo_exists()

    def _rerender(self):
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _show(self):
        """The card anew from its top; the whole page only where something below it comes or goes."""
        self.notice = ""
        self._fill_card()
        if self.below or self._shown_below():
            self.panel.render()
        else:
            self.panel.text.yview_moveto(0)

    def show_step(self, key):
        """A click on the bar: the step below it, done or not."""
        self.panel.farm_step = key
        self._show()

    def toggle_tick(self, key):
        """A step done: its tick, here and in the planner, and on to the next open one. A second click on "Abgehakt"
        takes it back."""
        state, master = self.state, self.entry["pillars"]["master"]
        done = key in self.checks()
        if key == "master" and not done and not state.master_choices(master["master"]):
            state.set_master_choices(master["master"], master.get("options", ()))  # those the card shows
        state.set_step(key, not done, STRATEGY_FARM + self.entry["id"], step_tree(self.entry, key))
        self.panel.farm_step = key if done else next_step(self.view["steps"], key)
        self._save()
        state.notify("hud", "tick")
        self._show()

    def take_plan(self, key):
        """"Farm-Plan laden": the farm's plan of a tree in place of the own one, which stays behind "Eigene Planung"."""
        if self.state.take_farm_plan(step_tree(self.entry, key)):
            self._show_plans()
            self._save()
            self.state.notify("hud", "goal")
        self._show()

    def _show_plans(self):
        """The planner tab shows the plan just taken, also where "Eigene Planung" was on."""
        if self.panel._preference(OWN_VIEW, False):
            self.panel._save_preferences(**{OWN_VIEW: False})

    def toggle_fold(self):
        self.panel.farm_folded = not self.view["folded"]
        self.panel.render()

    def toggle_list(self):
        """"Strategie ändern" shows the farms by name in place of the steps, a second click the steps again."""
        self.panel.farm_list = not self.panel.farm_list
        self._show()

    def choose_farm(self, ident):
        """A farm of the list: the planner's strategy from now on, as chosen there. Going back to the one before finds
        its trees and masters as they were (AtlasTreeState.switch_farm); the same one again brings back the plans that
        gave way to the own tree."""
        entry = find_strategy(load_strategies(), ident)
        self.panel.farm_list = False
        if entry is None or (self.entry and ident == self.entry["id"]):
            if entry is not None and any([self.state.take_farm_plan(key) for key in list(self.state.strategy_goals)]):
                self._show_plans()
                self._save()
                self.state.notify("hud", "goal")
            self._show()
            return
        self.state.switch_farm(entry)
        self._show_plans()
        self._save()
        self.state.notify("hud", "strategy")
        self.panel.render()

    def choose_budget(self, level):
        """The tablets' price level: their prices and the Trade buttons follow it, here and in the planner."""
        if self.state.set_price_level(self.entry["id"], level):
            self._save()
            self.state.notify("hud", "price")
        self._fill_card()

    def open_crafting(self, _index=None):
        """Low as cheap as it gets (Fabi, 22.12.2026): the Runbook's tablet crafting, unfolded below and in view."""
        panel = self.panel
        panel.guide_sections[("farm",)] = "craft"
        panel.focus_title = text("craft", self.language)
        self._rerender()

    def open_large(self, step):
        """A tree or the master large, in the Atlas planner."""
        self.choose_strategy({"atlas": "atlas_tree", "league": "league_tree"}.get(step, step))

    def open_map(self, key):
        """A map's card with its tips."""
        found = self.panel.atlas_link("map", key)
        if found:
            found[2]()

    def choose_strategy(self, pillar=None):
        """The Atlas planner with its strategies, at the strategy and pillar; without the planner the planner tab."""
        panel = self.panel
        opener = getattr(panel, "open_atlas_planner", None)
        if not callable(opener):
            if getattr(panel, "on_tab_select", None):
                panel.on_tab_select("tree")
            return
        opener()
        planner = getattr(getattr(panel, "app", None), "atlas_planner", None)
        show = getattr(planner, "open_strategies", None)
        if callable(show):
            show(self.state.strategy or None, pillar)

    def copy_search(self, key):
        """The Waystone's search or that of the tablets for the stash."""
        value = self.view["regex" if key == "copy:waystone" else "stash"]
        try:
            self.panel.clipboard_clear()
            self.panel.clipboard_append(value)
        except tk.TclError:
            return
        self.copied, self.notice = key, ""
        self._fill_card()
        self._cancel_copy()
        self.copy_job = self.panel.after(COPY_FEEDBACK_MS, self._copy_done)

    def _cancel_copy(self):
        if self.copy_job is not None:
            try:
                self.panel.after_cancel(self.copy_job)
            except tk.TclError:
                pass
            self.copy_job = None

    def _copy_done(self):
        self.copy_job = None
        self.copied = self.notice = ""
        if self._alive() and self.card is not None and self.card.winfo_exists():
            self._fill_card()

    def _site_url(self, payload):
        from poe2_item_actions import market_trade_url
        from poe2_trade_site import trade_site_url
        app = getattr(self.panel, "app", None)
        return trade_site_url(market_trade_url(trade_league(app), payload), app) if payload else ""

    def trade_url(self, index):
        group = self.view["groups"][index]
        # The chosen budget's query: with as many bonus modifiers as it asks.
        return self._site_url(group["trades"].get(group["level"]) or group["payload"])

    def open_trade(self, index):
        if url := self.trade_url(index):
            webbrowser.open(url)

    def trade_waystone(self):
        if url := self._site_url(waystone_trade(self.entry["pillars"]["waystone"], farm_book(self.state.tree).rules)):
            webbrowser.open(url)

    def trade_all(self):
        """Every kind of tablet of the farm in its own tab: links for the browser, the Runbook asks GGG for nothing."""
        urls = [url for group in self.view["groups"] if (url := self.trade_url(group["index"]))]
        for url in list(dict.fromkeys(urls))[:TRADE_TABS]:
            webbrowser.open(url)

    # Own tablets ------------------------------------------------------------------------------------------------
    def _shown_below(self):
        """What stands below the card, only at the Tablets step: "own" once there are own tablets, and the part a link
        or "Selbst craften" opened."""
        if not self.view or self.view["step"] != "tablets" or self.view["folded"] or self.view["listing"]:
            return ()
        return (("own",) if self.state.own_tablets else ()) + ((self._linked(),) if self._linked() else ())

    def _own_tablets(self):
        panel = self.panel
        if FarmPage.pasted:
            # What the click brought stands below the card: the reader goes there.
            FarmPage.pasted = False
            panel.guide_section_index = panel.text.index("end-1c")
        self.own = self._canvas(OwnTablets, {"price": self._check_price, "remove": self._remove})
        self.own.show([own_view(
            index, tablet, self.view["groups"], self.language, self.data, trade=self.prices.get(tablet.raw),
            checkable=self._can_check() and self.prices.get(tablet.raw, ("off",))[0] == "off")
            for index, tablet in enumerate(map(parse_tablet, self.state.own_tablets)) if tablet is not None])

    def _can_check(self):
        app = getattr(self.panel, "app", None)
        return app is not None and bool(getattr(app, "website_enabled", True)) and not self.data.get("unpriced")

    def _check_price(self, index):
        """GGG's cheapest listings like the own tablet, on the click of its button: one worker checks the clicked
        tablets one after another, through the item check's search, so its limits and lock-outs hold for the whole
        Runbook."""
        app, tablet = getattr(self.panel, "app", None), parse_tablet(self.state.own_tablets[index])
        if not self._can_check() or tablet is None:
            return
        raw = tablet.raw
        FarmPage.prices[raw] = ("wait",)
        if FarmPage.price_jobs is None:
            FarmPage.price_jobs = SimpleQueue()
            threading.Thread(target=_price_worker, args=(FarmPage.price_jobs,), daemon=True).start()
        outcome = SimpleQueue()
        FarmPage.price_jobs.put((raw, trade_league(app), getattr(app, "market", None), outcome))
        self._rerender()
        self._poll_price(raw, outcome)

    def _poll_price(self, raw, outcome):
        try:
            FarmPage.prices[raw] = outcome.get_nowait()
        except Empty:
            self.panel.after(400, self._poll_price, raw, outcome)
            return
        if self.panel.tab == "farm" and self.panel.text.winfo_exists():
            self._rerender()

    # The former Map Device's parts, opened by a link -------------------------------------------------------------
    def _explore(self, only):
        panel, language, tone = self.panel, self.language, self.tone
        presets = panel.data["tablets"]["presets"]

        def crafting():
            with panel._detail_block(tone):
                panel._device_crafting()
        for key, show in (("explore", self._explore_rows),
                          ("strategies", lambda: panel._device_strategies(presets, tone)), ("craft", crafting)):
            if only == key:
                self._section(key, text(key, language), show)

    def _section(self, key, title, show):
        """A card that folds its part open below it."""
        panel, scope = self.panel, ("farm",)
        expanded = panel.guide_sections.get(scope, "") == key

        def toggle():
            panel.guide_sections[scope] = "" if expanded else key
            self._rerender()

        if expanded and title == panel.focus_title:
            panel.guide_section_index = panel.text.index("end-1c")
        panel._text_cards(((title + ("  ▾" if expanded else "  ▸"), self.tone, expanded, toggle),), 1)
        if expanded:
            panel._attach_next()
            show()

    def _explore_rows(self):
        panel, language, data, state = self.panel, self.language, self.data, self.state
        plan = state.device_plan()
        goal = state.device_goal()
        stars = set(plan.stars) if plan is not None else set()
        if self.view:
            # The farm's tablets count with their required modifiers and their extras, as in the Map Device strip.
            stars |= {mod for group in self.view["groups"] for mod, _, _ in (*group["required"], *group["bonus"])}
        bases = list(data["bases"])
        base = panel.device_explore if panel.device_explore in data["bases"] else bases[0]
        panel.device_explore = base
        panel._goal_icons([(base_name(key, language, data), self.tone, key == base,
                            lambda key=key: self._explore_base(key), tablet_art(key, data), "atlas_tablets")
                           for key in bases], 4, size=34)
        with panel._detail_block(self.tone):
            if goal is not None:
                panel._line(text("explore_hint", language, goal=display_label(goal.labels, language)), "muted",
                            checkable=False, color_terms=False, glossary=False)
            for mod in mods_of(base, data):
                entry = data["mods"][mod]
                value = market_value(mod, data)
                mark = "★ " if mod in stars else "·  "
                side = text(entry["side"], language)
                price = f"  ·  ≈ {price_label(value, data, language)}" if value is not None else ""
                panel._line(f"{mark}{side} · " + " · ".join(mod_lines(mod, language, data)) + price
                            + ("  ◆" if sought_after(mod, data) else ""), "list", checkable=False, color_terms=False,
                            glossary=False)
            market = data.get("market")
            if market:
                panel._line(text("market_stand", language, date=market.get("checked", ""),
                                 league=market.get("league", "")),
                            "muted", checkable=False, color_terms=False, glossary=False)

    def _explore_base(self, base):
        self.panel.device_explore = base
        self._rerender()

    # Changes ----------------------------------------------------------------------------------------------------
    def _save(self):
        if self.on_change:
            self.on_change(self.state)

    def _external_change(self, kind):
        """The planner changed the state. The step one is at done there: on to the next open one, as after a tick
        here."""
        if not self._alive():
            return
        if kind == "tick" and self.view and self.view["step"] in self.checks() - self.view["done"]:
            self.panel.farm_step = None
        self.panel.after_idle(lambda: self._alive() and self._rerender())

    def _paste(self):
        try:
            raw = self.panel.clipboard_get()
        except tk.TclError:
            raw = ""
        if self.state.add_own_tablet(raw) is None:
            self.notice = text("no_tablet", self.language)
            self._fill_card()
            self._cancel_copy()
            self.copy_job = self.panel.after(NOTICE_MS, self._copy_done)
            return
        FarmPage.pasted = True
        self._save()
        self.state.notify("hud", "device")
        self._rerender()

    def _remove(self, index):
        self.state.remove_own_tablet(index)
        self._save()
        self.state.notify("hud", "device")
        self._rerender()


def _price_worker(jobs):
    while True:
        raw, league, market, outcome = jobs.get()
        outcome.put(_trade_price(raw, league, market))


def _trade_price(raw, league, market):
    """("ok", cheapest in Exalted Orbs, listings) / ("none",) / ("off",) for the copied tablet: one search and one
    fetch with the item check's default filters."""
    try:
        from types import SimpleNamespace

        from poe2_build_interchange import _pob_item
        from poe2_item_actions import fetch_trade_offers, market_default_filters, market_search_payload, trade_item
        from poe2_market import market_exchange_rates
        item = trade_item(_pob_item(SimpleNamespace(text=raw)))
        selected = {row.id for row in market_default_filters(item) if row.selected}
        payload = market_search_payload(item, selected, status="securable")
        rates = None
        if market is not None:
            try:
                rates = market_exchange_rates(market.get("Currency", online=True, league=league).snapshot,
                                              league) or None
            except ValueError:
                rates = None
        page = fetch_trade_offers(league, payload, rates=rates)
        values = []
        for offer in page.offers[:5]:
            if rates and offer.currency in rates and "Exalted Orb" in rates:
                values.append(offer.amount * rates[offer.currency] / rates["Exalted Orb"])
            elif offer.currency == "Exalted Orb":
                values.append(offer.amount)
        return ("ok", min(values), len(page.offers)) if values else ("none",)
    except Exception:  # noqa: BLE001 - busy, offline or an item GGG cannot search: say so, nothing more
        return ("off",)
