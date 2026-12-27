"""The Atlas planner: its own window for a farm goal, from the first point of the Atlas tree to the open map.

Fabi, 22.12.2026, on the three tabs before: "alle Reiter in eine Seite", "Reiter Trees: ganz weg". One page
(poe2_atlas_page) shows everything for the farm goal chosen last: what one farms, both trees with signs on their
nodes, the master, Waystone, Tablets and maps, each with its step to tick off.

Looking at a strategy is not taking it: the page shows its trees and its master as "Übernehmen" would set them, and
only that fills the planner's pillars (AtlasTreeState.choose_strategy). The planner shares its state with the Endgame
reader's Atlas page: every change is stored with the own tree at once and the page follows it, and the other way
round. This window keeps what the page shows: the farm goal and its steps, the strategy looked at, its prices of
today, the master looked at, trade and stash searches.
"""

from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

from poe2_atlas_looks import LEVEL_COLORS, MECHANIC_COLORS, SAND, SAND_TEXT, STATUS_COLORS
from poe2_atlas_page import AtlasPage
from poe2_atlas_pieces import text
from poe2_atlas_strategy_ui import StrategyBook, level_trade, tablet_view, text as strategy_text
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE, TREE_ORDER, advise, summarize
from poe2_atlas_tree_ui import (FREE_FARM, MASTER_POINTS, STEPS, STRATEGY_FARM, TREE_STEPS, AtlasTreeState,
                                strategy_suggestions)
from poe2_atlas_tree_view import CardTip, points_label
from poe2_build_import_interface_controls import Notice, PlanLooks
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_device_strip import DeviceActions, device_view, trade_league, text as device_text
from poe2_farming_strategies import chosen_level, tablet_search, waystone_search, waystone_trade
from poe2_goal_tips import waystone_part, waystone_reason
from poe2_language import display_label
from poe2_overlay_controls import bind_own, brand_title
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color
from poe2_sheet import HeadBar, RoundHint
from poe2_tablet_market import use_league
from poe2_tool_dock import tool_window

# Where the HUD's Farm opens the planner for a pillar of the strategy: its step on the page.
PILLAR_STEPS = {"atlas_tree": "atlas", "league_tree": "league", "location": "map"}


class AtlasPlannerWindow:
    def __init__(self, app, state, save=None, resolve=None):
        self.app = app
        self.state = state
        self.tree = state.tree
        self.save = save
        self.resolve = resolve  # names and actions of links into the Endgame tabs (EndgamePanel.atlas_link)
        self.language = app.language
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        self.window = tool_window(app)
        self.window.title(brand_title(text("title", self.language)))
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        # A window opened before in the same colours lends its palette; the planner's own tones have to go into it.
        self.palette = self.looks.palette
        self.px = self.looks.px
        self.family = chrome_family(app)
        # The whole page at a glance where the screen has the room (Fabi plays on 4K at 200 %: 1920 × 1080).
        width = min(self.window.winfo_screenwidth() - 40, self.px(1920))
        height = min(self.window.winfo_screenheight() - 80, self.px(1080))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(980)), min(height, self.px(640)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", self._escape)
        self._book = None  # the strategies and masters, read on first use
        self._summaries = {}  # the rating of a sub-tree, worked out once per change
        self._previews = {}  # strategy id -> the planner's state as "Übernehmen" would leave it
        # The item check's league: the tablets' prices of today are that league's (poe2_tablet_market).
        self.league = trade_league(app)
        use_league(self.league)
        self.market_job = None
        self.market_shown = None  # the strategy whose prices of today were asked for last
        # The strategy the window shows: the one of the farm goal chosen last, or one looked at. Without a farm goal
        # and without a tree of one's own the first strategy, only to look at; in SSF mode the goals and the own trees.
        self.shown = self.strategy_of(state.current_farm())
        fresh = not state.current_farm() and state.farm != FREE_FARM and not state.mine.nodes
        if fresh and self.trade_open and self.book.strategies:
            self.shown = self.book.strategies[0]["id"]
        self.master_shown = None  # the master chosen by its face; else the strategy's
        self.master_edited = set()  # strategies only looked at whose master one changed: the own choices show
        self.own_ways = set()  # trees of a taken strategy one plans anew here: they show, also while still empty
        self.other_league = ""  # a league tree looked at instead of the farm goal's
        self.step = None  # the step one came for (open_strategies); None: the first open one
        self.hint = RoundHint(self)
        self.tip = CardTip(self.window, self.px, self.family)
        links = {"highlight": self.show_synergy}
        if resolve and (found := resolve("device", "")):
            links["device"] = found[2]
        self.device_actions = DeviceActions(state, self.window, app=app, changed=self.changed, redraw=self.refresh,
                                            links=links)
        self.build()
        self.refresh()
        if fresh and not self.trade_open:
            self.page.show_goals()
        bind_own(self.window, "<Destroy>", self.stop)  # also when it goes without close()
        state.watch("planner", self._external_change)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # ------------------------------------------------------------------ helpers

    def font(self, size=10, weight="normal"):
        return (self.family, self.looks.pt(size), weight)

    def stop(self):
        """The pending redraws and readings end with the window; each cancelled by the widget that set it."""
        self.page.close()
        for job in (self.market_job, self.device_actions.copy_job):
            if job:
                try:
                    self.window.after_cancel(job)
                except tk.TclError:
                    pass
        self.market_job = self.device_actions.copy_job = None
        self.hide_tips()

    def close(self):
        self.state.forget("planner")
        self.state.device_farm = ""
        self.stop()
        self.notice.hide()
        self.window.destroy()

    def _escape(self, _event=None):
        """Escape closes what is open over the page: a card, then the goals."""
        if not self.page.close_card() and self.page.goals_open:
            self.page.show_goals(False)

    def hide_tips(self):
        self.tip.hide()
        self.hint.hide()

    def notify(self, message):
        self.notice.show_beside(self.brand, message, right=self.px(64), seconds=4)

    @property
    def book(self):
        if self._book is None:
            self._book = StrategyBook(self.tree)
        # The tablets' prices of today, the one source of the HUD's Farm card and the Map Device too
        # (poe2_tablet_market.tablets_today: read again once the day's reading changed them).
        from poe2_tablet_market import tablets_today
        self._book.tablets = tablets_today(self.league)
        return self._book

    def summary(self, key):
        """The rating of a sub-tree as the page shows it."""
        state = self.shown_state()
        found = self._summaries.get((id(state), key))
        if found is None:
            found = self._summaries[id(state), key] = summarize(
                state.allocation_of(key), self.language, state.goals.get(key), hint_limit=99,
                budget=state.budgets[key], subtree=key)
        return found

    # Prices of today --------------------------------------------------------------------------------------------
    def refresh_market(self):
        """The prices of today of the shown strategy's tablets: read in the background once a day per league
        (poe2_tablet_market), only while the Runbook may go online; the page shows them once they are there."""
        entry = self.entry()
        if entry is None or self.market_job or not getattr(self.app, "website_enabled", False):
            return
        from poe2_tablet_market import cache_path, refresh
        from poe2_tablets import load_tablets
        try:
            outcome = refresh([entry], load_tablets(), self.league, getattr(self.app, "market", None), cache_path())
        except Exception:  # noqa: BLE001 - the shipped prices stay
            return
        if outcome is not None:
            self.market_job = self.window.after(2000, self._market_done, outcome)

    def _market_done(self, reading):
        """The day's reading, the Farm page's too where it started it: the prices show once it is done."""
        self.market_job = None
        if not self.window.winfo_exists():
            return
        if not reading.done():
            self.market_job = self.window.after(2000, self._market_done, reading)
            return
        if reading.cache:
            self.refresh()
        # Another strategy's reading: the shown one's own comes now, if it still needs one.
        self.refresh_market()

    def crafting(self):
        """The action that opens the Farm tab's tablet crafting in the HUD (EndgamePanel.atlas_link), else None."""
        found = self.resolve("craft", "") if self.resolve else None
        return found[2] if found else None

    def price_level(self, entry):
        """The price level of the strategy's tablets: the player's (AtlasTreeState.price_levels, the same on the HUD's
        Farm card), else the strategy's own."""
        return chosen_level(entry, self.state.price_levels.get(entry["id"]), self.book.tablets)

    def tablets(self, entry=None):
        """What there is to say about the shown strategy's tablets (poe2_atlas_strategy_ui.tablet_view)."""
        entry = entry or self.entry()
        return tablet_view(self.book, entry, self.language, self.price_level(entry),
                           craftable=self.crafting() is not None)

    def set_level(self, level):
        entry = self.entry()
        if entry is not None and self.state.set_price_level(entry["id"], level):
            self.changed("price")

    # The farm goal ------------------------------------------------------------------------------------------------
    def entry(self):
        """The strategy the window shows, or None."""
        return self.book.entry(self.shown) if self.shown else None

    def strategy_of(self, farm):
        """The strategy of a farm goal: its own, or the one that serves the goal (taken, else the first); "" without."""
        if farm.startswith(STRATEGY_FARM):
            return farm.removeprefix(STRATEGY_FARM)
        fitting = [entry["id"] for entry in self.book.strategies
                   if farm and entry.get("goal", {}).get("atlas_goal") == farm]
        return self.state.strategy if self.state.strategy in fitting else fitting[0] if fitting else ""

    def farm(self):
        """The key of the farm goal shown: "strategy:<id>", a goal's key, or FREE_FARM while one plans freely."""
        if self.shown:
            return STRATEGY_FARM + self.shown
        farm = self.state.current_farm()
        return farm if farm in GOAL_BY_KEY else FREE_FARM

    def farm_goal(self):
        """The goal of a farm goal without a strategy, or None."""
        return GOAL_BY_KEY.get(self.farm())

    def farm_name(self):
        entry, goal = self.entry(), self.farm_goal()
        if entry is not None:
            return self.book.title(entry, self.language)
        return display_label(goal.labels, self.language) if goal is not None else text("free_plan", self.language)

    def applied(self, entry):
        """Taken while the planner still has its trees: with another goal or an emptied tree (also from a state of
        2.2.1, Review 22.12.2026) "Übernehmen" sets them again."""
        state = self.state
        return state.strategy == entry["id"] and all(state.follows(key, goal)
                                                     for key, goal in state.strategy_goals.items())

    def pending(self):
        """True while the shown strategy is only looked at: "Übernehmen" is then the window's main button. A taken one
        whose tree the player changed (another goal, his own tree) shows that tree and lets him go on;
        "Übernehmen" then brings the strategy's back. One with an empty tree, as a state of 2.2.1 left it, still
        waits for "Übernehmen", unless he emptied it here."""
        entry, state = self.entry(), self.state
        if entry is None or self.applied(entry):
            return False
        return state.strategy != entry["id"] or not all(
            key in self.own_ways or state.allocation_of(key).spent(key) for key in state.strategy_goals)

    def goal_applied(self):
        """True while the farm goal's suggestion is the own tree."""
        goal = self.farm_goal()
        return goal is not None and self.state.goals.get(goal.tree) == goal.key and self.state.is_own(goal.tree)

    def shown_state(self):
        """What the trees show: the planner's state, or while a strategy is only looked at the one "Übernehmen" would
        make of it."""
        if not self.pending():
            return self.state
        if self.shown not in self._previews:
            state = self._previews[self.shown] = AtlasTreeState(self.tree, saved=self.state.to_dict())
            state.choose_strategy(self.entry())
        return self._previews[self.shown]

    def may_change(self):
        """A tree only looked at takes no clicks; the notice says what to do first."""
        if self.pending():
            self.notify(text("need_apply", self.language))
            return False
        return True

    def league_key(self):
        """The league tree of the farm goal, "" without one."""
        entry, goal = self.entry(), self.farm_goal()
        key = entry["pillars"]["league_tree"].get("tree") if entry is not None else \
            goal.tree if goal is not None else ""
        return key if key in self.tree.trees and key != MAIN_TREE else ""

    def league_shown(self):
        """The league tree the page shows: the farm goal's, else the one looked at last, else the first with points."""
        found = self.other_league or self.league_key()
        if not found:
            state = self.state
            found = state.subtree if state.subtree != MAIN_TREE else next(
                (key for key in TREE_ORDER[1:] if state.allocation_of(key).spent(key)), TREE_ORDER[1])
            self.other_league = found
        return found

    def show_league(self, key):
        """Another league tree than the farm goal's, or the farm goal's again."""
        self.other_league = "" if key == self.league_key() else key
        if not self.pending():
            self.use_tree(key)
        self.refresh()

    # Its steps ----------------------------------------------------------------------------------------------------
    def steps(self):
        """What to get ready for the farm goal, in its order (AtlasTreeState STEPS). Without a strategy nothing is
        known about the Waystone, and the Tablets are the Map Device's suggestion for the goal."""
        known = {"atlas", "master", "map"}
        if self.league_key() or self.entry() is None and self.state.allocation_of(self.league_shown()).spent(
                self.league_shown()):
            known.add("league")
        if self.entry() is not None:
            known |= {"waystone", "tablets"}
        elif self.device_plan() is not None:
            known.add("tablets")
        return tuple(step for step in STEPS if step in known)

    def tree_key(self, step):
        return MAIN_TREE if step == "atlas" else self.league_key() or self.league_shown()

    def held(self, step):
        """True while the planner has what the step sets in the game: a tree with points (the strategy's or the
        player's), a choice of the master."""
        if step in TREE_STEPS:
            key = self.tree_key(step)
            return not self.pending() and self.state.allocation_of(key).spent(key) > 0
        if step == "master":
            return not self.pending() and bool(self.state.master_choices(self.master_id()))
        return True

    def is_done(self, step):
        """A step is done once the player set it in the game (AtlasTreeState.step_done, as on the HUD's Farm)."""
        return self.held(step) and self.state.step_done(step, self.farm(), self.step_tree(step))

    def step_tree(self, step):
        return self.tree_key(step) if step in TREE_STEPS else ""

    def current_step(self, besides=None):
        """The step one came for, else the first open one; None when all are done. A tree without a plan and a master
        without a choice wait until the rest is done, except in a strategy that brings them. besides: a step taken as
        done."""
        opened = [step for step in self.steps() if step != besides and not self.is_done(step)]
        if self.step in opened:
            return self.step
        ready = opened if self.pending() else [step for step in opened if self.held(step)]
        return next(iter(ready or opened), None)

    def round_done(self):
        """True once every step is done that the planner has something for: a goal without a strategy may leave the
        Atlas tree or the master open."""
        if self.pending():
            return False
        done = [self.is_done(step) for step in self.steps() if self.held(step)]
        return bool(done) and all(done)

    def go_to(self, step):
        """A click on a step's name: its block, the next one while it is open."""
        self.step = step
        self.refresh()
        self.page.scroll_to(step)

    def toggle_step(self, step):
        """The tick of a step: done in the game, or open again with the points set before. What the planner does not
        have yet cannot be done."""
        done = self.is_done(step)
        if not done and not self.held(step):
            self.notify(text("need_apply" if self.pending() else "empty_master" if step == "master" else "empty_tree",
                             self.language))
            return
        self.state.set_step(step, not done, self.farm(), self.step_tree(step))
        self.step = None
        self.changed("tick")

    def next_round(self):
        """Another round with the same trees: Waystone, Tablets and map are to get again."""
        for step in ("waystone", "tablets", "map"):
            self.state.tick(step, False, self.farm())
        self.step = None
        self.changed("tick")

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px, language = self.palette, self.px, self.language
        lift = mix_color(colors.shell, colors.text, .09)
        colors.tones["quiet"] = (lift, lift, colors.text, mix_color(colors.shell, colors.text, .16))
        colors.tones["main"] = (SAND, SAND, SAND_TEXT, mix_color(SAND, "#ffffff", .16))
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        # What the stream shows of the window names the tool (Fabi, 20.12.2026).
        bar = HeadBar(content, self, text("title", language), alone=True)
        self.brand, self.close_mark = bar.brand, bar.close_mark
        self.page = AtlasPage(self, content)
        self.page.frame.pack(fill="both", expand=True)

    def set_language(self, language, resolve=None):
        """The open window in another language; its farm goal, its trees and what is ticked off stay."""
        self.hide_tips()
        self.notice.hide()
        self.language = language
        self.resolve = resolve or self.resolve
        self._summaries.clear()
        name = text("title", language)
        self.window.title(brand_title(name))
        for label in (self.brand.name, self.brand.low_name):
            label.configure(text=name)
        open_goals = self.page.goals_open
        self.page.close()
        self.page.frame.destroy()
        self.page = AtlasPage(self, self.content)
        self.page.goals_open = open_goals
        self.page.frame.pack(fill="both", expand=True)

    def refresh(self):
        """The whole page from the state."""
        self._summaries.clear()
        # Without a strategy the Map Device follows the farm goal, whichever tree shows.
        self.state.device_farm = self.farm() if self.farm_goal() is not None else ""
        self.hint.hide()
        self.page.refresh()
        entry = self.entry()
        ident = entry["id"] if entry is not None else ""
        if ident != self.market_shown:
            self.market_shown = ident
            self.refresh_market()

    # ------------------------------------------------------------------ another farm goal

    def look_at(self, ident):
        """A farm goal's strategy, "" without one; what belonged to the one before is forgotten."""
        self.shown, self.master_shown, self.step, self.other_league = ident, None, None, ""
        self.own_ways.clear()
        self.page.goals_open = False
        self.page.top()
        self.page.whole("atlas")
        self.page.whole("league")

    def show_strategy(self, ident):
        """A strategy in the window, without taking it."""
        if self.book.entry(ident) is None:
            return
        self.look_at(ident)
        if not self.pending():
            # Taken before: it is the farm goal again.
            self.state.farm = STRATEGY_FARM + ident
            self.changed("farm")
            return
        self.refresh()

    def open_strategies(self, ident=None, pillar=None):
        """The way in from the HUD's Farm (poe2_farm_page.choose_strategy): a strategy in the window, without taking
        it, at its pillar. Without a strategy the one shown, else the goals."""
        entry = self.book.entry(ident or self.shown or "")
        if entry is None:
            self.page.show_goals()
            return
        self.look_at(entry["id"])
        self.step = PILLAR_STEPS.get(pillar, pillar)
        self.refresh()
        if self.step:
            self.page.scroll_to(self.step)

    def plan_freely(self, key=None):
        """The own tree without a farm goal, key: only this sub-tree's own tree shows, the others keep their goal."""
        state = self.state
        league = self.league_shown()
        if state.strategy:
            state.leave_strategy()
        self.look_at("")
        if key != MAIN_TREE:
            self.other_league = league = key or league
        for each in (key,) if key else (league, MAIN_TREE):
            state.choose_subtree(each)
            state.choose_goal("")
        state.farm = FREE_FARM
        self.changed("goal")

    def choose_goal(self, key):
        """A goal as the farm goal, with its suggestion and the strategy that serves it (taken, else the first)."""
        state, shown = self.state, self.strategy_of(key)
        if state.strategy and state.strategy != shown:
            state.leave_strategy()
        state.farm = key
        state.choose_goal(key)
        self.look_at(shown)
        self.changed("goal")

    def apply_shown(self):
        """"Übernehmen": the strategy fills every pillar of the planner (AtlasTreeState.choose_strategy), a goal's
        suggestion becomes the own tree."""
        entry, goal, state = self.entry(), self.farm_goal(), self.state
        if entry is not None:
            state.choose_strategy(entry)
            self.look_at(entry["id"])
            self.master_edited.discard(entry["id"])
            if (league := self.league_key()):
                state.choose_subtree(league)
            self.changed("strategy")
            self.notify(strategy_text("applied_note", self.language, name=self.book.title(entry, self.language)))
        elif goal is not None:
            if state.goals.get(goal.tree) != goal.key:
                state.choose_goal(goal.key)
            self.adopt(goal.tree)

    # The Map Device's suggestion ----------------------------------------------------------------------------------
    def device_plan(self):
        """The Map Device's suggestion for the goal (poe2_device_strip.device_view); None while there is no plan."""
        extra = (("device", device_text("device", self.language), MECHANIC_COLORS[MAIN_TREE]),) \
            if "device" in self.device_actions.links else ()
        return device_view(self.state, self.language, extra=extra, copied=self.device_actions.copied)

    def device_slot(self, plan):
        """The slot of the suggestion the page tells about: the chosen one, else the first."""
        active = [number for number, _art, _selected, _own, on in plan.slots if on]
        return self.state.device_slot if self.state.device_slot in active else active[0]

    def show_slot(self, number):
        """Another slot of the suggestion; a click on the open one leaves it open."""
        if self.state.device_slot != number:
            self.device_actions.slot(number)

    # The Atlas master -------------------------------------------------------------------------------------------
    def master_id(self):
        entry = self.entry()
        if self.master_shown:
            return self.master_shown
        if entry is not None:
            return entry["pillars"]["master"]["master"]
        return self.state.master or self.book.master_ids()[0]

    def master_preview(self, master):
        """The shown strategy's choices of its master while one only looks at it (Fabi, 22.12.2026: marked as soon
        as it opens, not only after "Übernehmen"); None where the planner's own choices show."""
        entry = self.entry()
        if entry is None or self.state.strategy == entry["id"] or entry["id"] in self.master_edited:
            return None
        part = entry["pillars"]["master"]
        if master != part["master"]:
            return None
        return list(part.get("options", ()))[:MASTER_POINTS]

    def shown_choices(self, master):
        preview = self.master_preview(master)
        return preview if preview is not None else self.state.master_choices(master)

    def show_master(self, master):
        self.master_shown = master
        self.refresh()

    def toggle_master(self, option):
        master = self.master_id()
        preview = self.master_preview(master)
        if preview is not None and option not in preview and len(preview) >= MASTER_POINTS:
            self.notify(strategy_text("full", self.language, total=MASTER_POINTS))
            return
        if preview is not None:
            # A click in a strategy only looked at starts from what it shows: its choices become the planner's.
            self.state.set_master_choices(master, preview)
            self.master_edited.add(self.entry()["id"])
        if not self.state.toggle_master_choice(master, option):
            self.notify(strategy_text("full", self.language, total=MASTER_POINTS))
            return
        self.changed("master")

    # Trade, stash and maps --------------------------------------------------------------------------------------
    def open_url(self, url):
        import webbrowser
        webbrowser.open(url)

    def open_trade(self, payload):
        if payload is None:
            return
        from poe2_item_actions import market_trade_url
        from poe2_trade_site import trade_site_url
        self.open_url(trade_site_url(market_trade_url(trade_league(self.app), payload), self.app))

    @property
    def trade_open(self):
        """False in SSF mode: no Trade button, no price (Fabi, 23.12.2026)."""
        from poe2_item_actions import trade_closed
        return not trade_closed()

    def waystone_entry(self):
        """What the Waystone should have: the shown strategy, else the goal's tip in its shape (poe2_goal_tips), None
        without a goal."""
        if (entry := self.entry()) is not None:
            return entry
        goal = self.state.device_goal()
        part = waystone_part(goal.key if goal is not None else "")
        return {"pillars": {"waystone": part}} if part is not None else None

    def waystone_reason(self):
        goal = self.state.device_goal()
        return waystone_reason(goal.key if goal is not None else "", self.language)

    def trade_waystone(self):
        self.open_trade(waystone_trade(self.waystone_entry()["pillars"]["waystone"], self.book.rules))

    def copy_waystone(self):
        self.copy(waystone_search(self.waystone_entry()["pillars"]["waystone"], self.language, self.book.rules))

    def trade_tablet(self, index):
        entry = self.entry()
        self.open_trade(level_trade(entry["pillars"]["tablets"], index, self.price_level(entry), self.book.tablets))

    def copy_tablet(self, index):
        self.copy(tablet_search(self.entry()["pillars"]["tablets"], index, self.language, self.book.tablets))

    def craft_tablet(self):
        if (found := self.crafting()) is not None:
            found()

    def trade_all(self):
        """The Waystone's and every tablet's trade search, each in a tab of its own; without a strategy the Map
        Device's."""
        entry = self.entry()
        if entry is None:
            if self.waystone_entry() is not None:
                self.trade_waystone()
            if self.device_plan() is not None:
                self.device_actions.chip("trade")
            return
        self.trade_waystone()
        for index in range(len(entry["pillars"]["tablets"].get("slots", ()))):
            self.trade_tablet(index)

    def map_tips(self, key):
        """A map in the Runbook's lexicon."""
        found = self.resolve("map", key) if self.resolve is not None else None
        if found:
            found[2]()

    def link_state(self):
        """What the links to other places follow (poe2_atlas_tree_ui.link_chips): the farm goal, else the league
        tree's goal, else the league."""
        goal, league = self.farm_goal(), self.league_shown()
        key = goal.key if goal is not None else self.state.goals.get(league, "")
        return SimpleNamespace(goal=key, subtree=goal.tree if goal is not None else league, tree=self.tree)

    def copy(self, query):
        if not query:
            return
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(query)
        except tk.TclError:
            return
        self.notify(strategy_text("copied", self.language))

    # ------------------------------------------------------------------ a tree

    def use_tree(self, key):
        """The tree one works on is the one the Endgame page shows too."""
        if self.state.choose_subtree(key):
            self.store("subtree")

    def advice_goal(self, key):
        """The goal the advice of a tree follows: the chosen one, else the one its nodes serve best; none where the
        strategy set its nodes without a goal (AtlasTreeState.advice_goal)."""
        state = self.shown_state()
        if state.goals.get(key):
            return GOAL_BY_KEY[state.goals[key]]
        if key in state.strategy_set or not state.allocation_of(key).spent(key):
            return None
        return GOAL_BY_KEY.get(self.summary(key).goal)

    def verdict(self, key):
        """What a tree does (Fabi, 22.12.2026): its verdict in its colour and its fit; [(label, colour)]."""
        state, language = self.shown_state(), self.language
        if key in state.strategy_set and not state.goals.get(key):
            return [(text("no_goal_nodes", language), "")]
        if not state.allocation_of(key).spent(key):
            return []
        summary, found = self.summary(key), []
        if summary.level is not None:
            found.append((summary.title, LEVEL_COLORS[summary.level]))
        if summary.score is not None and summary.goal in GOAL_BY_KEY:
            found.append((text("fits", language, score=summary.score,
                               goal=display_label(GOAL_BY_KEY[summary.goal].labels, language)), ""))
        return found

    def picks_link(self, key):
        """The recommended choices of a tree: (label, colour, the node to open next), None without any."""
        state, goal = self.shown_state(), self.advice_goal(key)
        if goal is None or not state.allocation_of(key).spent(key):
            return None
        items = [item for item in advise(state.allocation_of(key), goal)
                 if item.option is not None and self.tree.tree_of(item.node) == key]
        if not items:
            return None
        waiting = [item for item in items if item.status in ("open", "change")]
        done = sum(1 for item in items if item.status == "ok")
        return (text("picks_open" if waiting else "picks", self.language, ok=done, total=len(items),
                     open=len(waiting)), STATUS_COLORS["change"] if waiting else "", (waiting or items)[0].node)

    def suggestion(self, key):
        """The generic goal a strategy suggests for a tree it plans nothing for, while the tree has another; or None."""
        entry = self.entry()
        found = strategy_suggestions(entry).get(key) if entry is not None else None
        return GOAL_BY_KEY[found] if found and self.state.goals.get(key) != found else None

    def place_next(self, key):
        """"Gesetzt, weiter": the next point of the plan is set in the game."""
        self.state.place_nodes(key, self.state.next_nodes(key)[:1])
        self.changed("tick")

    def place_all(self, key):
        self.state.place_nodes(key, self.state.planned_nodes(key))
        self.changed("tick")

    def take_back(self, key):
        """The point set last is open again."""
        self.state.take_back(key)
        self.changed("tick")

    def start_over(self, key):
        """Every point of a tree is open again."""
        self.state.take_back(key, everything=True)
        self.changed("tick")

    def set_budget(self, key, value):
        """The points one has in a tree; its suggestion is planned again for them."""
        self.use_tree(key)
        if self.state.set_budget(value):
            self.changed("budget")
            self.notify(text("budget_set", self.language, points=points_label(self.state.budgets[key], self.language)))

    def plan_goal(self, key, goal):
        """A goal of one tree; the farm goal stays. "" plans the own tree there."""
        self.use_tree(key)
        self.own_ways.add(key)
        self.state.choose_goal(goal)
        self.page.whole("atlas" if key == MAIN_TREE else "league")
        self.changed("goal")

    def show_synergy(self, nodes):
        """Atlas nodes that work with the league goal, ringed in the Atlas tree; a second time takes the rings away."""
        self.page.whole("atlas")
        if self.state.highlight == frozenset(nodes):
            self.state.highlight = frozenset()
        else:
            self.state.choose_subtree(MAIN_TREE, highlight=nodes)
        self.changed("subtree")

    def adopt(self, key=None):
        """The suggestion of a tree becomes the own tree there, without one every suggestion does."""
        self.state.adopt(key)
        self.changed("adopt")
        self.notify(text("adopted", self.language))

    def reset_suggestion(self, key):
        self.use_tree(key)
        self.state.reset_suggestion()
        self.changed("reset")

    def clear(self, key):
        self.use_tree(key)
        self.own_ways.add(key)
        self.state.allocation_of(key).clear(key)
        self.changed("clear")

    def choose_option(self, key, ident, option):
        """A choice node's option."""
        self.state.pick(self.state.allocation_of(key), ident, option)
        self.page.close_card()
        self.changed("option")

    def drop_node(self, key, ident):
        self.own_ways.add(key)
        self.state.allocation_of(key).deallocate(ident)
        self.page.close_card()
        self.changed("node")

    # ------------------------------------------------------------------ changes

    def store(self, kind):
        """A change is kept with the own tree and told to the reader."""
        self._previews.clear()
        if self.save:
            self.save(self.state)
        self.state.notify("planner", kind)

    def changed(self, kind):
        """After every change: store it, tell the reader, show it."""
        self.tip.hide()
        self.store(kind)
        self.refresh()

    def view_changed(self, kind, slot):
        """A tree changed the allocation or the selection."""
        if kind == "select":
            self.hide_tips()
            self.state.notify("planner", kind)
            self.page.draw_trees()
            return
        self.own_ways.add(self.page.tree_key(slot))
        self.changed(kind)

    def _external_change(self, kind):
        """The reader changed the state: the planner shows it at once."""
        if not self.window.winfo_exists():
            self.state.forget("planner")
            return
        self._previews.clear()
        if kind == "strategy":
            self.shown, self.other_league = self.state.strategy or self.shown, ""
        elif kind == "goal" and not self.shown:
            self.shown = self.strategy_of(self.state.current_farm())
        if kind == "subtree" and not self.league_key() and self.state.subtree != MAIN_TREE:
            self.other_league = self.state.subtree
        if kind in ("goal", "subtree", "adopt", "reset", "strategy"):
            self.page.whole("atlas")
            self.page.whole("league")
        self.refresh()
