"""Atlas skill tree page of the Endgame reader and the state it shares with the Atlas planner window.

The page shows the trees and nothing else (Fabi, 23.12.2026: "der Atlas Planer hat noch eigene Strategien, die im Farm
Bereich inzwischen vollständig unabhängig ausgebaut sind"): on top quietly the farm chosen on the Farm tab, whose name
leads there, on a planned tree with "Eigene Planung" beside it as the switch to the own one; the sub-trees on a bar
like the Farm's; the shown one across the page, larger than on the Farm and with the same numbers at its important
nodes, a plan golden and what is set in the game glowing. The Atlas tree is taller than the page: it opens at the node
to set next, "Ganzer Baum" shows all of it. The general goals of a tree
(Currency, Wombgifts, …) are the planner's ("Andere Ziele"). Every value and the node cards live in the planner window
(poe2_atlas_planner) too, which shares the page's state (AtlasTreeState): what one sets there, the page shows at once,
and the other way round.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from dataclasses import replace

from poe2_atlas_tree import (EXPLORE_ICON, FORMAT_VERSION, GOAL_BY_KEY, LEAGUE_LINKS, MAIN_TREE, TAGS, TREE_ORDER,
                             AtlasAllocation, Key, goal_links, goal_values, known_goal, offered_goals,
                             league_matches, load_tree, map_title, plan, point_order, region_maps, region_nodes,
                             summarize, synergies)
from poe2_atlas_looks import EXPLORE_COLOR, SELECT, TEXT_LIGHT, TREE_ART, TREE_COLORS, PillButton, goal_color
from poe2_atlas_import_ui import AtlasImport, text as import_text
from poe2_atlas_strategy_ui import target_art
from poe2_atlas_tree_head import TreeFoot, TreeGoals, TreeHead, TreeTitle
from poe2_atlas_tree_view import AtlasTreeView, waiting_choices
from poe2_farm_steps import AMPLE, SMALL, TALL, Label, Tile, text as step_text, tree_signs, tree_title
from poe2_farming_strategies import (BUDGET_LEVELS, load_masters, load_strategies, master_options,
                                     status as farming_status, strategy as find_strategy, text as strategy_text)
from poe2_language import display_label
from poe2_overlay_controls import FlowRow, bind_own
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc
from poe2_tablets import REGULAR_SLOTS, TREE_PLANS, load_tablets, parse_tablet, plan_for, slots as device_slots


TREE_TONE = "#8fb8de"
SOURCE_URL = "https://poe2db.tw/us/atlas-skill-tree/"
# Changes that rebuild the reader's page (the goal icons and the bands follow them); the rest update in place.
STRUCTURE = frozenset({"goal", "budget", "adopt", "reset", "subtree", "clear", "import", "strategy"})
# At most this many Atlas nodes and league goals a link chip names.
LINK_LIMIT = 3
OWN_LIMIT = 12  # own tablets the Map Device keeps
MASTER_POINTS = 4  # choices of one Atlas master that work at once; the Atlas master quests give the points


def _tree_pillars(entry):
    pillars = entry["pillars"]
    return (("atlas_tree", MAIN_TREE), ("league_tree", pillars["league_tree"].get("tree")))


def suggestion_only(entry, pillar):
    """True for a tree pillar that names a goal but no nodes and is only "generisch": a suggestion the planner offers
    beside the own tree, not a goal that replaces it (Fabi, 20.12.2026: for a dedicated farm the normal Atlas tree
    matters little)."""
    part = entry["pillars"][pillar]
    return (part.get("goal") is not None and not part.get("nodes") and not part.get("choices")
            and farming_status(entry, pillar) == "generisch")


def strategy_trees(entry, tree):
    """The goals a strategy sets per tree and its picks of choice nodes: ({tree: goal}, {node: option}). A tree
    pillar's own goal counts unless it is only a suggestion, else the strategy's goal when it belongs to that tree."""
    goals, picks = {}, {}
    wanted = entry.get("goal", {}).get("atlas_goal")
    for pillar, key in _tree_pillars(entry):
        part = entry["pillars"][pillar]
        goal = None if suggestion_only(entry, pillar) else part.get("goal")
        if goal is None and wanted in GOAL_BY_KEY and GOAL_BY_KEY[wanted].tree == key:
            goal = wanted
        if goal in GOAL_BY_KEY and GOAL_BY_KEY[goal].tree == key:
            goals[key] = goal
        picks.update({ident: option for ident, option in part.get("choices", {}).items()
                      if option and ident in tree.nodes})
    return goals, picks


def strategy_suggestions(entry):
    """{tree: goal} of the tree pillars that only suggest a goal (suggestion_only)."""
    return {key: entry["pillars"][pillar]["goal"] for pillar, key in _tree_pillars(entry)
            if suggestion_only(entry, pillar) and entry["pillars"][pillar]["goal"] in GOAL_BY_KEY}


def strategy_placed(entry, tree):
    """{tree: (nodes, {node: option or None})} of the tree pillars that name nodes but set no goal there: the
    strategy puts these nodes into the own tree (Heart of the Well's Rogue Exile nodes), it does not only ring them."""
    goals, _picks = strategy_trees(entry, tree)
    placed = {}
    for pillar, key in _tree_pillars(entry):
        part = entry["pillars"][pillar]
        if key in goals or key not in tree.trees:
            continue
        nodes = tuple(ident for ident in part.get("nodes", ()) if ident in tree.nodes)
        choices = {ident: option for ident, option in part.get("choices", {}).items() if ident in tree.nodes}
        if nodes or choices:
            placed[key] = (nodes, choices)
    return placed


STRATEGY_FARM = "strategy:"  # a farm goal that is a strategy: this and its id, else the key of a goal
FREE_FARM = "free"  # the player plans the own tree, without a farm goal
STEPS = ("atlas", "league", "master", "waystone", "tablets", "map")  # what one gets ready for a farm goal, in order
TREE_STEPS = ("atlas", "league")  # done once their planned points are set in the game
PER_MAP = ("waystone", "map")  # their ticks start again with every map; the Tablets stay, they last ten maps
STRATEGY_WEIGHT = 3  # a strategy's pick weighs as much as a goal's most important node


def strategy_goal(goal, picks, tree):
    """The goal with the strategy's picks of its tree as key nodes of their own (Key with the picked option, weight
    STRATEGY_WEIGHT), so the suggestion for the goal's points takes them: Abyss's Atlas tree plans Waystones and the
    two Effectiveness choices with them (Fabi, 22.12.2026: "der Baum muss auch auf Monster Effectiveness
    aufbauen"). Picks of other trees stay out; a node the goal has already takes the pick's option."""
    members = set(tree.members(goal.tree))
    own = {ident: option for ident, option in picks.items() if ident in members}
    if not own:
        return goal
    keys = tuple(Key(key.node, (own[key.node],), max(key.weight, STRATEGY_WEIGHT)) if key.node in own else key
                 for key in goal.keys)
    known = {key.node for key in goal.keys}
    keys += tuple(Key(ident, (option,) if option else (), STRATEGY_WEIGHT) for ident, option in own.items()
                  if ident not in known)
    return replace(goal, keys=keys)


OVERVIEW_WIDEST = 420  # the reader width (px) up to which the page's tree grows with it
OWN_VIEW = "atlas_own_view"  # profile preference: the page shows the own tree instead of the farm's
FONT_STEP = 1  # the quick view's letters, one point above the reader's (Fabi, 18.12.2026)
# The tree's window is this much taller than the tree needs, room above and below it (Fabi, 18.12.2026).
TREE_ROOM = 1.1
SIDE = 28  # more air (px) left and right of a whole tree: its outer nodes stand inside the card, not on its edge
SIDE_LARGE = 8  # the same for a tree across the page
TALLER = 1.15  # a tree across the page is worth a button only where it gets this much larger than the whole one
MAP_ART = "topics/waystones.webp"
TABLET_ART = "atlas/tablet-generic.webp"

TEXT = {
    # The planner's card of a tree (poe2_atlas_cards).
    "every": ("Alle", "Alle", "All"),
    "adopt": ("Als eigenen Baum übernehmen", "Als eigenen Tree übernehmen", "Use as my tree"),
    "reset": ("Vorschlag zurücksetzen", "Vorschlag zurücksetzen", "Reset suggestion"),
    "clear": ("Baum leeren", "Tree leeren", "Clear tree"),
    "planner": ("Atlas-Planer öffnen", "Atlas-Planer öffnen", "Open Atlas planner"),
    "choose_farm": ("Strategie wählen", "Strategie wählen", "Choose a strategy"),
    "own_view": ("Eigene Planung", "Eigene Planung", "My own tree"),
    "whole": ("Ganzer Baum", "Ganzer Tree", "Whole tree"),
    "larger": ("Größer", "Größer", "Larger"),
    "own_tree": ("Eigener Baum", "Eigener Tree", "My own tree"),
    "points": ("{spent} / {size} Punkte", "{spent} / {size} Punkte", "{spent} / {size} points"),
    # No goal: one plans the tree freely, a sandbox (Fabi, 18.12.2026: "Planungsmodus", not "Erkunden").
    "explore": ("Eigener Baum", "Eigener Tree", "My own tree"),
    "source": ("Quelle: PoE2DB", "Quelle: PoE2DB", "Source: PoE2DB"),
    "source_tip": ("Bäume aus Path of Exile 2 {patch}. Ein Klick öffnet die Seite im Browser.",
                   "Trees aus Path of Exile 2 {patch}. Ein Klick öffnet die Seite im Browser.",
                   "Trees of Path of Exile 2 {patch}. A click opens the page in the browser."),
    "link_tablet": ("Tafel · {name}", "Tablet · {name}", "Tablet · {name}"),
    "link_preset": ("Strategie · {name}", "Strategie · {name}", "Strategy · {name}"),
    "link_device": ("Apparat · {name}", "Device · {name}", "Device · {name}"),
    "link_lexicon": ("Lexikon · {name}", "Lexikon · {name}", "Lexicon · {name}"),
    "link_map": ("{name}", "{name}", "{name}"),
    "link_region": ("{name} · {count} Maps", "{name} · {count} Maps", "{name} · {count} maps"),
    "link_synergy": ("Atlas · {name} · {count} Knoten", "Atlas · {name} · {count} Nodes",
                     "Atlas · {name} · {count} nodes"),
    "link_goal": ("{tree} · {name}", "{tree} · {name}", "{tree} · {name}"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def goal_items(state, language):
    """Explore and the goals of the shown sub-tree: (key, label, art, colour) for the goal icons."""
    items = [("", text("explore", language), EXPLORE_ICON, EXPLORE_COLOR)]
    for goal in offered_goals(state.subtree, getattr(state, "goal", "")):
        items.append((goal.key, display_label(goal.labels, language), goal.icon, goal_color(goal.key)))
    return items


def region_art(tree, region, subtree):
    """The picture of a region's own Atlas node, else of the league it belongs to."""
    icons = [tree.nodes[ident]["icon"] for ident in region_nodes(tree, region) if "icon" in tree.nodes[ident]]
    return f"atlas/tree/{icons[0]}" if icons else TREE_ART.get(subtree, MAP_ART)


def link_chips(state, language, resolve=None, *, on_goal=None, on_synergy=None):
    """Where the shown goal (or the shown league without a goal) goes on: (label, art, colour, command) chips.

    resolve(kind, target) gives (name, art, command) for links into other Endgame tabs and the Lexicon, or None when
    there is no such entry; without it those links name only what they point at.
    """
    tree = state.tree
    goal = GOAL_BY_KEY.get(state.goal)
    subtree = state.subtree
    color = TREE_COLORS.get(subtree, EXPLORE_COLOR)
    if goal is not None:
        links = goal_links(goal)
    else:
        links = LEAGUE_LINKS.get(subtree, ())
    chips = []
    for kind, target in links:
        if kind == "region":
            found = region_maps(target)
            if found:
                labels, count = found
                chips.append((text("link_region", language, name=display_label(labels, language), count=count),
                              region_art(tree, target, subtree), color, None))
            continue
        found = resolve(kind, target) if resolve else None
        if kind == "map":
            name = map_title(target, language)
            if name:
                chips.append((text("link_map", language, name=name), MAP_ART, color, found[2] if found else None))
            continue
        if kind == "lexicon":
            name = tree.tree_name(subtree, language)
            chips.append((text("link_lexicon", language, name=name), TREE_ART.get(subtree), color,
                          found[2] if found else None))
            continue
        if found:
            name, art, command = found
            named = kind == "preset" and "strateg" in name.casefold()  # "Ritual Farming Strategy" says it itself
            label = name if named else text(f"link_{kind}", language, name=name)
            chips.append((label, art or TABLET_ART, color, command))
    if goal is not None:
        for tag, nodes in synergies(tree, goal)[:LINK_LIMIT]:
            name = next((display_label(item.labels, language) for item in TAGS if item.key == tag), tag)
            chips.append((text("link_synergy", language, name=name, count=len(nodes)), TREE_ART[MAIN_TREE],
                          TREE_COLORS[MAIN_TREE], (lambda nodes=nodes: on_synergy(nodes)) if on_synergy else None))
        for other in league_matches(tree, goal)[:LINK_LIMIT]:
            chips.append((text("link_goal", language, tree=tree.tree_name(other.tree, language),
                               name=display_label(other.labels, language)), other.icon,
                          TREE_COLORS.get(other.tree, color),
                          (lambda key=other.key: on_goal(key)) if on_goal else None))
    return chips


class AtlasTreeState:
    """What the page and the planner show: the own tree, a goal and the points one has per sub-tree, the shown
    sub-tree.

    Every sub-tree has its own goal and points: the Atlas tree plans for currency while the Breach tree plans for
    Hiveblood. A sub-tree with a goal shows the goal's suggestion, one without it the own tree. goal and budget are
    those of the shown sub-tree. Both views register a listener; notify(source, kind) tells the other one what changed.
    """

    def __init__(self, tree=None, saved=None):
        self.tree = tree or load_tree()
        self.goals = {}
        self.budgets = {key: self.tree.size(key) for key in self.tree.trees}
        self.subtree = MAIN_TREE
        self.mine = AtlasAllocation(self.tree)
        # A tree read from the game (poe2_atlas_import_ui): its sub-tree shows it until one takes it over or not.
        self.preview = None
        self.preview_tree = None
        self.suggested = {}
        self.bare = {}  # every suggestion as it was worked out: one that differs now has the player's changes
        self.selected = None
        self.highlight = frozenset()  # Atlas nodes a league goal's link rings in the Atlas tree
        self.values_open = False
        # The Map Device (poe2_tablets): the City map's fourth slot, a base chosen per slot instead of the plan's,
        # the player's own tablets as the game copied them and which slot holds one of them; the open slot.
        self.device_city = False
        self.device_bases = {}
        self.own_tablets = []
        self.device_own = {}
        self.device_slot = None
        self.device_key = ""  # the goal the device planned for last: the bare Atlas tree keeps showing it
        # Farming strategies and the Atlas masters (poe2_farming_strategies): the chosen strategy, the choices
        # of every master, as in the game each master keeps its own, and the master the setup uses. A strategy's
        # picks in a tree (Steve's Ulaman where the goal's suggestion would take Amanamu) go into the suggestion of
        # that tree's goal while the strategy is chosen.
        self.strategy = ""
        self.masters = {}
        self.master = ""
        self.strategy_goals = {}
        self.strategy_picks = {}
        # Sub-trees where the strategy put its nodes into the own tree without a goal: no best goal is picked there.
        self.strategy_set = frozenset()
        # The price level of each strategy's tablets the player chose, the same in the planner and on the HUD's Farm
        # card (Fabi, 22.12.2026): strategy id -> low, mid or high.
        self.price_levels = {}
        # The Atlas planner's way to a farm (Fabi's choice L285): the farm goal chosen last, which it opens with, the
        # steps ticked off for each farm goal and the nodes one has set in the game already, per sub-tree.
        self.farm = ""
        self.ticked = {}
        self.placed = {}
        # The option of each choice node set in the game, "" where the plan left it open: another farm may want
        # another one there (Review 23.12.2026: Heart's Atlas tree counted as done with the picks of Abyss).
        self.placed_picks = {}
        self.before_tick = {}  # (farm goal, sub-tree) -> the points set in the game before the step was ticked off
        self.orders = {}  # the order of a planned sub-tree's points: sub-tree -> (what it rests on, nodes)
        self.tree_whole = False  # the HUD's page shows a tree taller than the page whole, not across it; not saved
        self.device_farm = ""  # while the planner shows a farm goal: the Map Device plans for this goal, not saved
        self.listeners = {}
        self.left_farms, self.after_switch = {}, None  # switch_farm: what each farm looked at was left with, not saved
        self.restore(saved)

    def restore(self, data):
        if not isinstance(data, dict):
            return
        self.mine = AtlasAllocation.from_dict(self.tree, data.get("mine"))
        goals = data.get("goals") if isinstance(data.get("goals"), dict) else {MAIN_TREE: data.get("goal")}
        for key, value in goals.items():
            goal = GOAL_BY_KEY.get(known_goal(value))
            if goal is not None and goal.tree == key:
                self.goals[key] = goal.key
        if data.get("subtree") in self.tree.trees:
            self.subtree = data["subtree"]
        budgets = data.get("budgets") if isinstance(data.get("budgets"), dict) else {MAIN_TREE: data.get("budget")}
        for key, value in budgets.items():
            if key in self.budgets and isinstance(value, int) and not isinstance(value, bool):
                self.budgets[key] = max(0, min(self.tree.size(key), value))
        device = data.get("device") if isinstance(data.get("device"), dict) else {}
        self.device_city = device.get("city") is True
        self.device_key = known_goal(device.get("goal"))
        bases = load_tablets()["bases"]
        slot_range = range(1, REGULAR_SLOTS + 2)
        self.device_bases = {int(key): value for key, value in (device.get("bases") or {}).items()
                             if str(key).isdecimal() and int(key) in slot_range and value in bases}
        own = device.get("own") if isinstance(device.get("own"), list) else []
        self.own_tablets = [raw for raw in own if isinstance(raw, str) and 0 < len(raw) <= 8000][:OWN_LIMIT]
        self.device_own = {int(key): value for key, value in (device.get("slots") or {}).items()
                           if str(key).isdecimal() and int(key) in slot_range and isinstance(value, int)
                           and not isinstance(value, bool) and 0 <= value < len(self.own_tablets)}
        masters = data.get("masters") if isinstance(data.get("masters"), dict) else {}
        known = master_options(load_masters())
        self.masters = {}
        for master, chosen in masters.items():
            if isinstance(chosen, list):
                kept = [ident for ident in dict.fromkeys(chosen) if known.get(ident, ("",))[0] == master]
                if kept:
                    self.masters[master] = kept[:MASTER_POINTS]
        owners = {owner for owner, _option in known.values()}
        self.master = data.get("master") if data.get("master") in owners else ""
        prices = data.get("prices") if isinstance(data.get("prices"), dict) else {}
        self.price_levels = {key: value for key, value in prices.items()
                             if isinstance(key, str) and 0 < len(key) <= 100 and value in BUDGET_LEVELS}
        entry = find_strategy(load_strategies(), data.get("strategy")) if isinstance(data.get("strategy"), str) \
            else None
        self.strategy = entry["id"] if entry else ""
        self.strategy_goals, self.strategy_picks = strategy_trees(entry, self.tree) if entry else ({}, {})
        self.strategy_set = frozenset(strategy_placed(entry, self.tree)) if entry else frozenset()
        farm = data.get("farm")
        self.farm = self._todays_farm(farm) if isinstance(farm, str) else ""
        if self.strategy and self.farm.startswith(STRATEGY_FARM) and "farm_alone" not in data:
            # Up to 2.2 the goals of earlier farms stayed chosen in the other league trees (choose_strategy).
            self.goals = {key: goal for key, goal in self.goals.items()
                          if key == MAIN_TREE or self.strategy_goals.get(key) == goal}
        ticked = data.get("ticked") if isinstance(data.get("ticked"), dict) else {}
        self.ticked = {}
        for key, steps in ticked.items():
            farm = self._todays_farm(key)
            if farm and isinstance(steps, list) and (farm == key or farm not in ticked):
                self.ticked.setdefault(farm, set()).update(step for step in steps if step in STEPS)
        placed = data.get("placed") if isinstance(data.get("placed"), dict) else {}
        self.placed = {key: {str(ident) for ident in nodes} & set(self.tree.members(key)) - self.tree.start_ids
                       for key, nodes in placed.items() if key in self.tree.trees and isinstance(nodes, list)}
        # A suggestion taken over with the player's own changes shows them, not the bare suggestion of the goal.
        own = data.get("own") if isinstance(data.get("own"), list) else []
        self.suggested.update({self.goals[key]: self._part_of_mine(key) for key in TREE_ORDER
                               if key in own and key in self.goals})
        # One changed and not taken over keeps the changes as well.
        # The changes to the suggestion of a goal that is gone belong to that suggestion: they go with it.
        changed = data.get("changed") if isinstance(data.get("changed"), dict) else {}
        self.suggested.update({goal: AtlasAllocation.from_dict(self.tree, changed[goal])
                               for goal in self.goals.values() if isinstance(changed.get(goal), dict)})
        picks = data.get("placed_picks")
        if isinstance(picks, dict):
            self.placed_picks = {key: self._known_picks(chosen) for key, chosen in picks.items()
                                 if key in self.placed and isinstance(chosen, dict)}
        else:
            # Until 23.12.2026 only the points were kept: they were set for the plan the profile shows.
            for key, nodes in self.placed.items():
                if nodes:
                    self._keep_picks(key, nodes)

    def _known_picks(self, picks):
        """The picks of a profile that the tree still has, "" of a choice left open."""
        return {ident: option for ident, option in picks.items() if isinstance(option, str) and
                self.tree.nodes.get(ident, {}).get("choices") and (not option or self.tree.choice(ident, option))}

    @staticmethod
    def _todays_farm(key):
        """A saved farm goal under today's name, "" for one that is gone."""
        if key.startswith(STRATEGY_FARM):
            return key if find_strategy(load_strategies(), key.removeprefix(STRATEGY_FARM)) is not None else ""
        return key if key == FREE_FARM else known_goal(key)

    def to_dict(self):
        # Only what has been worked out already: a goal nobody has looked at has no changes.
        own = [key for key, goal in self.goals.items()
               if goal in self.suggested and self._is_mine(key, self.suggested[goal])]
        # "goal" and "budget" keep the Atlas tree's for older Runbooks.
        return {"version": FORMAT_VERSION, "goal": self.goals.get(MAIN_TREE, ""), "goals": dict(self.goals),
                "subtree": self.subtree, "budget": self.budgets[MAIN_TREE], "budgets": dict(self.budgets),
                "mine": self.mine.to_dict(),
                "device": {"city": self.device_city, "goal": self.device_key, "own": list(self.own_tablets),
                           "bases": {str(key): value for key, value in self.device_bases.items()},
                           "slots": {str(key): value for key, value in self.device_own.items()}},
                "strategy": self.strategy, "master": self.master,
                "masters": {key: list(value) for key, value in self.masters.items() if value},
                "prices": dict(self.price_levels), "farm": self.farm,
                "ticked": {key: [step for step in STEPS if step in steps]
                           for key, steps in self.ticked.items() if steps},
                "placed": {key: sorted(nodes, key=int) for key, nodes in self.placed.items() if nodes},
                "placed_picks": {key: dict(sorted(picks.items())) for key, picks in self.placed_picks.items()
                                 if picks},
                "own": own, "farm_alone": True,
                "changed": {goal: self.suggested[goal].to_dict() for key, goal in self.goals.items()
                            if key not in own and goal in self.suggested
                            and self.suggested[goal] != self.bare.get(goal)}}

    def set_price_level(self, strategy_id, level):
        """The price level of a strategy's tablets; True when it changed."""
        if level not in BUDGET_LEVELS or not strategy_id or self.price_levels.get(strategy_id) == level:
            return False
        self.price_levels[strategy_id] = level
        return True

    # The way to a farm --------------------------------------------------------------------------------------------
    def current_farm(self):
        """The farm goal the planner opens with: the strategy taken, the one the HUD's Farm shows (Fabi, 23.12.2026:
        both always the same), else the goal chosen last, else a league goal, else the Atlas goal; "" without any and
        while the player plans the own tree."""
        if self.strategy:
            return STRATEGY_FARM + self.strategy
        if self.farm == FREE_FARM:
            return ""
        if self.farm:
            return self.farm
        return next((self.goals[key] for key in (*TREE_ORDER[1:], MAIN_TREE) if key in self.goals), "")

    def is_ticked(self, step, farm=None):
        return step in self.ticked.get(self.current_farm() if farm is None else farm, ())

    def tick(self, step, on=True, farm=None):
        """A step of the farm goal ticked off or open again; the ticks stay with the farm goal (farm: another one than
        the current, such as a strategy only looked at)."""
        steps = self.ticked.setdefault(self.current_farm() if farm is None else farm, set())
        if on:
            steps.add(step)
        else:
            steps.discard(step)

    def step_done(self, step, farm=None, subtree=""):
        """Whether a step of the farm goal is done in the game, the same for the planner and the HUD's Farm (Fabi,
        23.12.2026): a tree (subtree, for the steps of TREE_STEPS) once every planned point is set, so a changed plan
        opens it again, as a farm that wants other picks does, and never an empty one (Review 22.12.2026: 0 of 80
        points were ticked off); the rest by its tick."""
        if step in TREE_STEPS:
            if not self.allocation_of(subtree).spent(subtree):
                return False
            if self.is_planned(subtree):
                return bool(self.planned_nodes(subtree)) and not self.next_nodes(subtree)
        return self.is_ticked(step, farm)

    def set_step(self, step, done, farm=None, subtree=""):
        """A step done in the game or open again; a tree gets back the points set one by one before its tick."""
        farm = self.current_farm() if farm is None else farm
        if step in TREE_STEPS and done:
            self.before_tick[farm, subtree] = set(self.placed_nodes(subtree))
            self.place_nodes(subtree, self.planned_nodes(subtree))
        elif step in TREE_STEPS:
            self.take_back(subtree, everything=True)
            self.place_nodes(subtree, self.before_tick.pop((farm, subtree), set()) & self.planned_nodes(subtree))
        self.tick(step, done, farm)

    def new_map(self):
        """The player went into a map: what one gets ready for every map is open again. True when a tick went."""
        gone = [(steps, step) for steps in self.ticked.values() for step in PER_MAP if step in steps]
        for steps, step in gone:
            steps.discard(step)
        return bool(gone)

    def take_checks(self, checks):
        """The ticks of the HUD's Farm from before it shared the planner's (until 23.12.2026: strategy id -> steps, in
        a preference of their own) join the state's; none of either is lost. A ticked tree of the chosen strategy has
        its points set; where the former planner tab left an empty own tree in its place, it gets the farm's plan
        back, else its tick would be gone."""
        for ident, steps in checks.items():
            entry = find_strategy(load_strategies(), ident) if isinstance(ident, str) else None
            if entry is None or not isinstance(steps, list):
                continue
            league = entry["pillars"]["league_tree"].get("tree")
            for step in STEPS:
                if step not in steps:
                    continue
                subtree = MAIN_TREE if step == "atlas" else league if step == "league" else ""
                self.tick(step, True, STRATEGY_FARM + ident)
                if subtree in self.tree.trees and self.strategy == ident:
                    if not self.allocation_of(subtree).spent(subtree):
                        self.take_farm_plan(subtree)
                    self.place_nodes(subtree, self.planned_nodes(subtree))

    def is_planned(self, subtree):
        """True while the sub-tree shows a plan one still sets in the game: a goal's suggestion or the nodes of the
        strategy. The own tree without a goal is what one has."""
        return bool(self.goals.get(subtree)) or subtree in self.strategy_set

    def lacks_farm_plan(self, subtree):
        """True while the chosen strategy plans the sub-tree and the own tree shows there instead ("Eigener Baum" in the
        planner, a tree taken over from the game until 23.12.2026)."""
        return subtree in self.strategy_goals and not self.goals.get(subtree)

    def take_farm_plan(self, subtree):
        """The chosen strategy's plan of the sub-tree again; the own tree stays beside it. True when it was not there."""
        if not self.lacks_farm_plan(subtree):
            return False
        self.goals[subtree] = self.strategy_goals[subtree]
        self.selected = None
        return True

    def planned_nodes(self, subtree):
        members = set(self.tree.members(subtree)) - self.tree.start_ids
        return self.allocation_of(subtree).nodes & members

    def placed_nodes(self, subtree):
        """The planned nodes that are set in the game already, a choice node with the option the plan takes."""
        return self.planned_nodes(subtree) & self._set_nodes(subtree)

    def _set_nodes(self, subtree):
        wanted, picks = self.allocation_of(subtree).choices, self.placed_picks.get(subtree, {})
        return {ident for ident in self.placed.get(subtree, ())
                if picks.get(ident, wanted.get(ident)) == wanted.get(ident) or not wanted.get(ident)}

    def _keep_picks(self, subtree, nodes):
        """What is picked at set choice nodes: the plan's option; where it leaves the choice open the one known of a
        point set before stays."""
        wanted, picks = self.allocation_of(subtree).choices, self.placed_picks.setdefault(subtree, {})
        for ident in nodes:
            if self.tree.nodes[ident].get("choices"):
                before = picks.get(ident, "") if ident in self.placed.get(subtree, ()) else ""
                picks[ident] = wanted.get(ident) or before

    def node_order(self, subtree):
        """The planned nodes in the order one sets them (poe2_atlas_tree.point_order): the goal's most important ones
        first, for a strategy's own nodes these."""
        nodes = self.planned_nodes(subtree)
        goal = GOAL_BY_KEY.get(self.goals.get(subtree, ""))
        if goal is not None and self.strategy_goals.get(subtree) == goal.key and self.strategy_picks:
            goal = strategy_goal(goal, self.strategy_picks, self.tree)
        key = frozenset(nodes), goal, self.strategy
        if self.orders.get(subtree, (None,))[0] != key:
            if goal is not None:
                values = goal_values(self.tree, goal)
            else:
                entry = find_strategy(load_strategies(), self.strategy) if self.strategy else None
                named = strategy_placed(entry, self.tree).get(subtree, ((), {})) if entry else ((), {})
                values = {ident: STRATEGY_WEIGHT for ident in (*named[0], *named[1])}
            self.orders[subtree] = key, point_order(self.tree, nodes, subtree, values,
                                                    goal.last if goal is not None else ())
        return self.orders[subtree][1]

    def next_nodes(self, subtree):
        """The planned nodes still to set, in their order."""
        placed = self._set_nodes(subtree)
        return [ident for ident in self.node_order(subtree) if ident not in placed]

    def place_nodes(self, subtree, nodes):
        """Points set in the game, their choices as the plan has them now."""
        self._keep_picks(subtree, nodes)
        self.placed.setdefault(subtree, set()).update(nodes)

    def pick(self, allocation, ident, option):
        """An option of a choice node. On a point set while the plan left its choice open this is what one took there;
        any other change of the plan is still to set in the game."""
        allocation.choose(ident, option)
        subtree = self.tree.tree_of(ident)
        picks = self.placed_picks.get(subtree, {})
        if picks.get(ident) == "" and allocation is self.allocation_of(subtree):
            picks[ident] = option or ""

    def take_back(self, subtree, everything=False):
        """The last point set open again, or all of them."""
        done = self._set_nodes(subtree)
        placed = [ident for ident in self.node_order(subtree) if ident in done]
        self.placed.get(subtree, set()).difference_update(placed if everything else placed[-1:])

    # Farming strategies and the Atlas masters ---------------------------------------------------------------------
    def master_choices(self, master):
        return list(self.masters.get(master, ()))

    def set_master_choices(self, master, options):
        """A master's choices as given (at most MASTER_POINTS of his own)."""
        known = master_options(load_masters())
        self.masters[master] = [ident for ident in dict.fromkeys(options)
                                if known.get(ident, ("",))[0] == master][:MASTER_POINTS]
        self.master = master

    def toggle_master_choice(self, master, option):
        """A master's choice on or off; True when it changed. Without a free point a choice does not go in: the game
        lets 4 work at once (Points: free (all))."""
        chosen = self.masters.setdefault(master, [])
        if option in chosen:
            chosen.remove(option)
        elif len(chosen) >= MASTER_POINTS:
            return False
        else:
            chosen.append(option)
        self.master = master
        return True

    def choose_strategy(self, entry):
        """A strategy fills every pillar: the master and its choices, the goals of the Atlas and league tree with the
        strategy's picks, the full league tree where the strategy takes all of it, the Map Device's tablets and
        the City map's fourth slot. A tree pillar with nodes but no goal puts its nodes into the own tree (they are
        set, not only ringed); one that only suggests a goal leaves the own tree as it is (strategy_suggestions).
        None forgets the strategy and its picks; what it set stays."""
        self.suggested.clear()
        if not entry:
            self.strategy, self.strategy_goals, self.strategy_picks = "", {}, {}
            self.strategy_set = frozenset()
            return
        self.strategy = entry["id"]
        self.farm = STRATEGY_FARM + entry["id"]
        self.strategy_goals, self.strategy_picks = strategy_trees(entry, self.tree)
        pillars = entry["pillars"]
        part = pillars["master"]
        self.master = part["master"]
        self.masters[self.master] = list(part.get("options", ()))[:MASTER_POINTS]
        # The other league trees go back to the own one: the goal of an earlier farm stayed chosen there.
        for key in [key for key in self.goals if key not in (MAIN_TREE, *self.strategy_goals)]:
            del self.goals[key]
        self.goals.update(self.strategy_goals)
        own_trees = strategy_placed(entry, self.tree)
        for key, own in own_trees.items():
            # The own tree shows there: its nodes stay, the strategy's come on top.
            self.goals.pop(key, None)
            self._lay(*own)
        self.strategy_set = frozenset(own_trees)
        league = pillars["league_tree"]
        if league.get("all") and league.get("tree") in self.budgets:
            self.budgets[league["tree"]] = self.tree.size(league["tree"])
        bases = load_tablets()["bases"]
        numbers = iter(range(1, REGULAR_SLOTS + 2))
        self.device_bases, self.device_own, self.device_slot, placed = {}, {}, None, 0
        for slot in pillars["tablets"].get("slots", ()):
            base = slot.get("tablet") or slot["base"]
            for _ in range(slot.get("count", 1)):
                number = next(numbers, None)
                if number is None:
                    break
                placed += 1
                if base in bases:
                    self.device_bases[number] = base
        self.device_city = pillars["location"].get("kind") == "city" or placed > REGULAR_SLOTS
        league_goal = self.strategy_goals.get(league.get("tree")) or TREE_PLANS.get(league.get("tree"), "")
        self.device_key = league_goal if league_goal in GOAL_BY_KEY else self.device_key
        self.selected = None
        self.highlight = frozenset()

    def _lay(self, nodes, choices):
        """A strategy's nodes and options on top of the own tree."""
        for ident in nodes:
            if ident not in self.mine.nodes:
                self.mine.allocate(ident)
        for ident, option in choices.items():
            if option:
                self.mine.choose(ident, option)
            elif ident not in self.mine.nodes:
                self.mine.allocate(ident)

    def take_read_tree(self, subtree, read):
        """A sub-tree as the game has it (poe2_atlas_import) becomes the own tree there; the others stay as they are.
        What it shows is what is set there. A plan of the strategy at work stays to be set: its goal, or the nodes it
        puts into the own tree; any other goal gives way. True when such a plan stays."""
        tree, mine = self.tree, self.mine
        self.mine = AtlasAllocation(
            tree, {*(ident for ident in mine.nodes if tree.tree_of(ident) != subtree),
                   *(ident for ident in read.nodes if tree.tree_of(ident) == subtree)},
            {**{ident: option for ident, option in mine.choices.items() if tree.tree_of(ident) != subtree},
             **{ident: option for ident, option in read.choices.items() if tree.tree_of(ident) == subtree}})
        nodes = read.nodes & set(tree.members(subtree)) - tree.start_ids
        self.placed[subtree] = set(nodes)
        self.placed_picks[subtree] = {ident: read.choices.get(ident) or "" for ident in nodes
                                      if tree.nodes[ident].get("choices")}
        stays = subtree in self.goals and self.goals[subtree] == self.strategy_goals.get(subtree)
        if not stays:
            self.goals.pop(subtree, None)
        if subtree in self.strategy_set:
            entry = find_strategy(load_strategies(), self.strategy)
            self._lay(*strategy_placed(entry, tree).get(subtree, ((), {})))
        return stays or subtree in self.strategy_set

    # What another farm changes, without the ticks, set points and price levels each farm keeps anyway.
    FARM_PICKS = ("goals", "budgets", "mine", "device", "strategy", "master", "masters", "farm", "own")

    def farm_picks(self):
        saved = self.to_dict()
        return {key: saved[key] for key in self.FARM_PICKS}

    @staticmethod
    def _by_hand(picks):
        """The part of farm_picks only the player changes: a page works out suggestions and the device's goal."""
        return {**{key: value for key, value in picks.items() if key != "own"},
                "device": {**picks["device"], "goal": ""}}

    def switch_farm(self, entry):
        """choose_strategy from a list where a click is the only way to look at a farm: back at one that was left, the
        own tree, goals, masters and Map Device are as they were there, unless one changed something meanwhile."""
        before = self.farm_picks()
        if self.after_switch != self._by_hand(before):
            self.left_farms = {}
        if self.strategy:
            self.left_farms[self.strategy] = before, dict(self.suggested), dict(self.bare)
        if entry["id"] in self.left_farms:
            picks, suggested, bare = self.left_farms[entry["id"]]
            self.goals = {}
            self.restore({**self.to_dict(), **picks})
            self.suggested, self.bare = dict(suggested), dict(bare)
            self.selected, self.highlight, self.device_slot = None, frozenset(), None
        else:
            self.choose_strategy(entry)
        self.after_switch = self._by_hand(self.farm_picks())

    def leave_strategy(self):
        """Another farm goal than the strategy's: the Map Device is the goal's again; the trees stay."""
        self.choose_strategy(None)
        self.device_bases, self.device_own, self.device_slot, self.device_city = {}, {}, None, False

    # The Map Device ---------------------------------------------------------------------------------------------
    def device_goal(self):
        """The goal the device plans for: the planner's farm goal, else the shown one, else the league tree's first,
        else the last one (the bare Atlas tree, also when the tablet nodes are ringed there)."""
        goal = GOAL_BY_KEY.get(self.device_farm) or GOAL_BY_KEY.get(self.goal) or \
            GOAL_BY_KEY.get(TREE_PLANS.get(self.subtree, ""))
        if goal is not None:
            self.device_key = goal.key
        return goal or GOAL_BY_KEY.get(self.device_key)

    def device_plan(self):
        goal = self.device_goal()
        return plan_for(goal.key) if goal is not None else None

    def device_slots(self):
        """[(Slot, OwnTablet or None)]: the plan's slots with the bases one chose and the own tablets one put in."""
        plan = self.device_plan()
        if plan is None:
            return []
        if self.device_bases:
            bases = [self.device_bases.get(number, base)
                     for number, base in enumerate((*plan.slots, plan.city), 1)]
            plan = replace(plan, slots=tuple(bases[:REGULAR_SLOTS]), city=bases[REGULAR_SLOTS])
        result = []
        for slot in device_slots(plan, self.device_city):
            own = self.device_own.get(slot.number)
            tablet = parse_tablet(self.own_tablets[own]) if own is not None and own < len(self.own_tablets) else None
            if tablet is not None:
                slot = replace(slot, base=tablet.base)
            result.append((slot, tablet))
        return result

    def add_own_tablet(self, raw):
        """A tablet from the game's copied text; returns it, or None when the text is no tablet."""
        tablet = parse_tablet(raw)
        if tablet is None:
            return None
        if raw not in self.own_tablets:
            self.own_tablets.insert(0, raw)
            # Slots keep their tablet: every index moves one down; the oldest beyond the limit goes.
            self.device_own = {number: index + 1 for number, index in self.device_own.items()
                               if index + 1 < OWN_LIMIT}
            del self.own_tablets[OWN_LIMIT:]
        return tablet

    def remove_own_tablet(self, index):
        if not 0 <= index < len(self.own_tablets):
            return
        del self.own_tablets[index]
        self.device_own = {number: own - (own > index) for number, own in self.device_own.items() if own != index}

    def put_own_tablet(self, number, index):
        """An own tablet into a slot; None or the same tablet again takes it out."""
        if index is None or self.device_own.get(number) == index:
            self.device_own.pop(number, None)
        elif 0 <= index < len(self.own_tablets):
            self.device_own = {key: value for key, value in self.device_own.items() if value != index}
            self.device_own[number] = index

    def set_device_base(self, number, base):
        """Another base in a slot; the plan's base again forgets the choice."""
        plan = self.device_plan()
        planned = (*plan.slots, plan.city)[number - 1] if plan is not None and 0 < number <= len(plan.slots) + 1 else None
        if base == planned or base not in load_tablets()["bases"]:
            self.device_bases.pop(number, None)
        else:
            self.device_bases[number] = base
        self.device_own.pop(number, None)

    @property
    def goal(self):
        """The goal of the shown sub-tree, or "" while it shows the own tree."""
        return self.goals.get(self.subtree, "")

    @property
    def budget(self):
        """The points one has in the shown sub-tree."""
        return self.budgets[self.subtree]

    def allocation_of(self, subtree):
        """What a sub-tree shows: a tree read from the game, else the suggestion of its goal, else the own tree."""
        if self.preview is not None and subtree == self.preview_tree:
            return self.preview
        key = self.goals.get(subtree)
        return self.suggestion(subtree, key) if key else self.mine

    def own_allocation(self, subtree):
        """The own tree, whatever the sub-tree plans for; a tree read from the game while it is only a preview."""
        return self.preview if self.preview is not None and subtree == self.preview_tree else self.mine

    def suggestion(self, subtree, key):
        """The goal's plan for the sub-tree's points, with what the player changed in it."""
        if key not in self.suggested:
            goal = GOAL_BY_KEY[key]
            mine = self.strategy_goals.get(subtree) == key and self.strategy_picks
            if mine:
                # The strategy's picks are key nodes of the plan, not only options of nodes it happens to take.
                goal = strategy_goal(goal, self.strategy_picks, self.tree)
            planned = plan(self.tree, goal, self.budgets[subtree])
            if mine:
                planned = AtlasAllocation(self.tree, planned.nodes, {**planned.choices, **self.strategy_picks})
            self.suggested[key], self.bare[key] = planned, planned.copy()
        return self.suggested[key]

    def follows(self, subtree, key):
        """True while the sub-tree has the goal's plan: the goal is chosen, or the own tree shows and is this very plan,
        taken over before (Review 22.12.2026). An empty tree has none."""
        if not self.allocation_of(subtree).spent(subtree):
            return False
        chosen = self.goals.get(subtree)
        return chosen == key if chosen else self._is_mine(subtree, self.suggestion(subtree, key))

    @property
    def allocation(self):
        return self.allocation_of(self.subtree)

    def spent_by_tree(self):
        """The points every sub-tree spends as shown: by its suggestion or by the own tree."""
        return {key: self.allocation_of(key).spent(key) for key in self.tree.trees}

    def summary(self, language, *, hint_limit=3):
        return summarize(self.allocation, language, self.goal or None, hint_limit=hint_limit, budget=self.budget,
                         subtree=self.subtree)

    def advice_goal(self, summary=None):
        """The goal the picks follow: the chosen one, else the one the own tree serves best; none where the strategy
        set its nodes without a goal (it did not pick them for a goal of the tree)."""
        if self.goal:
            return GOAL_BY_KEY[self.goal]
        if self.subtree in self.strategy_set:
            return None
        return GOAL_BY_KEY.get(summary.goal) if summary is not None else None

    def set_budget(self, value):
        """The points one has in the shown sub-tree; its suggestion is planned again. True when they changed."""
        value = max(0, min(self.tree.size(self.subtree), int(value)))
        if value == self.budget:
            return False
        self.budgets[self.subtree] = value
        for key in [key for key in self.suggested if GOAL_BY_KEY[key].tree == self.subtree]:
            del self.suggested[key]
        return True

    def choose_goal(self, key):
        """A goal shows its sub-tree with the suggestion; "" goes back to the own tree of the shown sub-tree. It is
        the farm goal too unless a strategy or the goal of another league tree is."""
        goal = GOAL_BY_KEY.get(key)
        if goal is None:
            if self.goals.pop(self.subtree, "") == self.farm:
                self.farm = ""
        else:
            farm = GOAL_BY_KEY.get(self.farm)
            if self.farm in ("", FREE_FARM) or farm is not None and farm.tree in (goal.tree, MAIN_TREE):
                self.farm = key
            self.goals[goal.tree] = key
            self.subtree = goal.tree
        self.selected = None
        self.highlight = frozenset()
        self.device_goal()

    def choose_subtree(self, key, highlight=()):
        """Show another sub-tree; highlight rings nodes of it, such as the Atlas nodes of a league goal."""
        self.device_goal()  # the device keeps the goal of the tree one leaves
        changed = key in self.tree.trees and key != self.subtree
        if changed:
            self.subtree = key
            self.selected = None
        if changed or highlight:
            self.highlight = frozenset(highlight)
        return changed or bool(highlight)

    def reset_suggestion(self):
        self.suggested.pop(self.goal, None)

    def adopt(self, subtree=None):
        """The shown suggestion of a sub-tree becomes the own tree there, without one every suggestion does; the others
        and sub-trees without a goal keep the own picks. The goals stay chosen: the reader then shows the overview of
        the strategy one took, not the planning mode (Fabi, 18.12.2026)."""
        tree = self.tree
        planned = {key: self.allocation_of(key) for key in self.goals if subtree in (None, key)}
        kept = {ident for ident in self.mine.nodes if tree.tree_of(ident) not in planned}
        choices = {ident: option for ident, option in self.mine.choices.items() if ident in kept}
        nodes = set(kept)
        for key, allocation in planned.items():
            part = {ident for ident in allocation.nodes if tree.tree_of(ident) == key}
            nodes |= part
            choices.update({ident: option for ident, option in allocation.choices.items() if ident in part})
        self.mine = AtlasAllocation(tree, nodes, choices)

    def is_own(self, subtree=None):
        """True when what the sub-tree shows is the own tree there: no goal, or its suggestion taken over."""
        key = subtree or self.subtree
        return not self.goals.get(key) or self._is_mine(key, self.allocation_of(key))

    def _part_of_mine(self, key):
        """The own tree of one sub-tree as an allocation of its own."""
        part = {ident for ident in self.mine.nodes if self.tree.tree_of(ident) == key}
        return AtlasAllocation(self.tree, part, {ident: option for ident, option in self.mine.choices.items()
                                                 if ident in part})

    def _is_mine(self, key, planned):
        """True when the own tree has the plan's nodes and picks in the sub-tree, no more and no fewer."""
        tree = self.tree
        part = {ident for ident in planned.nodes if tree.tree_of(ident) == key}
        own = {ident for ident in self.mine.nodes if tree.tree_of(ident) == key}
        return part == own and all(self.mine.choices.get(ident) == option
                                   for ident, option in planned.choices.items() if ident in part)

    def take_advice(self, items):
        """Apply the recommended option of each advice item; returns how many picks changed."""
        allocation, changed = self.allocation, 0
        for item in items:
            if item.option is not None and item.status in ("open", "change"):
                self.pick(allocation, item.node, item.option)
                changed += 1
        return changed

    def watch(self, key, callback):
        self.listeners[key] = callback

    def forget(self, key):
        self.listeners.pop(key, None)

    def notify(self, source, kind):
        for key, callback in list(self.listeners.items()):
            if key != source:
                callback(kind)


class AtlasTreePage:
    """One render of the page into the panel's reader text: the farm's name with the switch to the own tree, the
    sub-trees and the shown one as large as the HUD has room (Fabi, 23.12.2026)."""

    def __init__(self, panel, state, on_change=None):
        self.panel = panel
        self.state = state
        self.tree = state.tree
        self.on_change = on_change
        self.language = panel.get_language()
        self.px = panel.px
        self.palette = panel.palette
        self.tone = panel.tab_colors.get("tree", TREE_TONE) if panel.color_headings else panel.palette["gold"]
        self.entry = find_strategy(load_strategies(), state.strategy) if state.strategy else None
        # What the switch chose stays over a restart. A tree nobody plans is the own one anyway: nothing to switch
        # there (Review 23.12.2026: on five of seven trees the switch changed nothing but its colour).
        self.switch = state.is_planned(state.subtree)
        self.own_view = bool(panel._preference(OWN_VIEW, False))
        self.own = self.switch and self.own_view
        self.rerender_job = None
        self.rerender_whole = False  # the waiting drawing builds the page anew, not only the take-over's step
        self.import_top = False  # the next drawing shows the page from its top, with the take-over's card
        self.import_flow = self.import_band = None
        self.taller = False  # the shown tree is taller than the page where it goes across it
        self._build()
        state.watch("hud", self._external_change)

    # Layout -----------------------------------------------------------------------------------------------------
    def _font(self, size, weight="normal", title=False):
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _band(self, wraps=None):
        """A frame on a line of its own as wide as the reader; the panel sizes it and wraps its labels."""
        frame = tk.Frame(self.panel.text, bg=self.panel.text["bg"])
        frame.detail_inset = frame.detail_right = 0
        frame.columnconfigure(0, weight=1)
        self.panel.card_grids.append((frame, 1, wraps if wraps is not None else []))
        self.panel._embed_line(frame)
        return frame

    def _reader_width(self):
        """The reader's inner width. Like the quest pictures, a later resize draws the page anew."""
        panel = self.panel
        width = panel.text.winfo_width()
        if width > 1:
            panel.variant_content_width = width
        else:
            width = max(panel.winfo_width(), self.px(270))
        return width - 2 * (int(panel.text["padx"]) + int(panel.text["highlightthickness"]))

    def _tips(self, canvas, detail):
        """Hover text for a drawn row of icons, through the reader's term tooltips."""
        panel = self.panel
        canvas.detail_at_point = detail
        canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(canvas)

    def _pill(self, parent, label, command, *, primary=False, ground=None, tall=28, size=9):
        ground = ground or parent["bg"]
        return PillButton(parent, label, command, ground=ground, fill=mix_color(ground, "#ffffff", .1), line=None,
                          text=self.palette["text"], px=self.px, font=self._font, primary=primary, tall=tall,
                          size=size)

    def _piece(self, cls, row, on, card, gap=0):
        """One of the drawn parts around the tree (poe2_atlas_tree_head), below the one before."""
        palette = self.palette
        canvas = cls(self.holder, ground=self.panel.text["bg"], card=card, raw=palette["control"],
                     text=palette["text"], muted=palette["muted"], px=self.px, font=self._font, on=on,
                     chosen=palette.get("active") or SELECT)
        canvas.grid(row=row, column=0, sticky="ew", pady=(0, gap))
        self._tips(canvas, canvas.tip_at)
        return canvas

    def _build(self):
        panel, language, state, palette = self.panel, self.language, self.state, self.palette
        card = palette["control"]
        self._import_card(language)
        holder = self.holder = self._band()
        self.head = self._piece(TreeHead, 0, {"farm": self._open_farm, "own": self._switch_own,
                                              "subtree": self._choose_subtree}, panel.card_fill(card), self.px(8))
        # The tree's card: its name, the tree itself, the ways on. In a see-through HUD it keeps its ground, as the
        # game behind it would hide the tree's thin lines.
        self.title = self._piece(TreeTitle, 1, {"source": lambda: webbrowser.open(SOURCE_URL)}, card)
        self.goals = self._piece(TreeGoals, 2, {"goal": self._choose_goal}, card)
        self.view = AtlasTreeView(holder, state, mode="overview", px=self.px, language=language, tone=self.tone,
                                  danger=palette["danger"], font=self._font, on_change=self._view_changed,
                                  hide_tips=panel.term_tips.hide if panel.term_tips else None, edge=None,
                                  surface=card)
        self.view.own = self.own
        self.import_subtree = state.subtree  # the one shown: a take-over leads to the one the game shows
        self.view.bare = True
        self.view.numbers = self._numbers()
        self.view.framing = self._frame_tree
        self.view.on_view = self._view_moved
        self.canvas = self.view.canvas
        bind_own(self.canvas, "<Destroy>", self._forget_render)
        self.hits = self.view.hits
        self.canvas.grid(row=3, column=0, sticky="ew")
        self.canvas.detail_at_point = self.view.hover
        # Tooltips over the canvas count only where the reader shows it, not behind the footer. The wheel over the
        # tree zooms it, dragging moves it; once it shows the whole sub-tree, the wheel scrolls the reader again.
        self.canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(self.canvas)
        views = getattr(panel, "wheel_zoom_views", None)
        if views is not None:
            views.add(self.canvas)
        # A new page (the switch, a sub-tree) keeps the player's zoom on the same sub-tree.
        kept = getattr(state, "overview_view", None)
        if kept and kept[0] == state.subtree and kept[1].user_view:
            self.view.user_view, self.view.zoom, self.view.center = True, kept[1].zoom, kept[1].center
        self.foot = self._piece(TreeFoot, 4, {"import": self._start_import,
                                              "planner": lambda: panel.open_atlas_planner()}, card)
        self.foot.show(self._ways(language))
        self.whole_button = self._pill(holder, text("whole", language), lambda: self._show_whole(True), ground=card,
                                       tall=26)
        self.large_button = self._pill(holder, text("larger", language), lambda: self._show_whole(False), ground=card,
                                       tall=26)
        self._view_moved()
        self.canvas.configure(height=self._canvas_height())
        self._refresh()

    def _numbers(self):
        """[(node, number)] of the farm's important nodes in the shown tree, as the Farm numbers them."""
        entry, subtree = self.entry, self.state.subtree
        if entry is None:
            return []
        from poe2_farm_card import farm_book
        pillar = "atlas_tree" if subtree == MAIN_TREE else "league_tree"
        if subtree != MAIN_TREE and entry["pillars"]["league_tree"].get("tree") != subtree:
            return []
        return [(sign.node, sign.number) for sign in tree_signs(farm_book(self.tree), entry, pillar, subtree,
                                                                self.language, self.state)]

    def _ways(self, language):
        """The buttons below the tree: reading the own one from the game (Fabi, 18.12.2026), unless a take-over is
        under way, and the Atlas planner."""
        ways = []
        if self.import_card is None and AtlasImport.available(self.panel):
            ways.append({"label": import_text("button", language), "tag": "import", "act": ("import",), "size": SMALL})
        if getattr(self.panel, "open_atlas_planner", None):
            ways.append({"label": text("planner", language), "tag": "planner", "act": ("planner",), "kind": "main",
                         "trail": "farm_out"})
        return ways

    def _import_card(self, language):
        """The running take-over as the page's first card: what was read or what is in the way, and the way on. Below
        the tree it lay outside the reader at every usual size of the HUD, so nobody saw what the Runbook said."""
        panel = self.panel
        self.import_card = None
        flow = getattr(panel, "atlas_import", None)
        if flow is None:
            return
        raw = self.palette["control"]
        wraps = []
        band = self.import_band = self._band(wraps)
        card = panel.make_card(band, bg=band["bg"], fill=raw, border=raw, radius=self.px(14), inset=self.px(3))
        card.grid(row=0, column=0, sticky="ew", pady=(0, self.px(6)))
        body = card.body
        body.columnconfigure(0, weight=1)
        ground = body["bg"]
        pad = self.px(10)
        tk.Label(body, text=import_text("title", language), bg=ground, fg=TEXT_LIGHT, font=self._font(10, "bold"),
                 anchor="w", padx=0, bd=0).grid(row=0, column=0, sticky="ew", padx=(pad, 0), pady=(self.px(6), 0))
        self._import_info(body, language).grid(row=0, column=1, sticky="e", padx=(self.px(6), pad),
                                               pady=(self.px(6), 0))
        # The lines and the buttons change from step to step, the card itself stays (_import_step).
        self.import_lines = tk.Frame(body, bg=ground)
        self.import_lines.grid(row=1, column=0, columnspan=2, sticky="new", padx=pad)
        self.import_lines.columnconfigure(0, weight=1)
        # An unseen strut beside them both keeps the card's height (_hold_card); what is too much stands above the
        # buttons.
        self.import_strut = tk.Frame(body, bg=ground, width=1, height=1)
        self.import_strut.grid(row=1, column=1, rowspan=2, sticky="ne")
        self.import_strut.lower()
        body.rowconfigure(1, weight=1)
        # The row breaks where the reader is narrow and bears being taken down meanwhile. Laying the buttons out from
        # the row's own <Configure> did not: the event of a card already gone raised a TclError.
        self.import_buttons = FlowRow(body, bg=ground, gap=self.px(6))
        self.import_buttons.grid(row=2, column=0, columnspan=2, sticky="new", padx=pad, pady=(self.px(8), self.px(8)))
        self.import_flow, self.import_card, self.import_wraps, self.import_pills = flow, card, wraps, None
        self._fill_import_card()

    def _fill_import_card(self):
        """What the take-over says now, in the lines and buttons already there where it can."""
        flow, language, palette, wraps = self.import_flow, self.language, self.palette, self.import_wraps
        ground = self.import_lines["bg"]
        inks = {"text": palette["text"], "muted": palette["muted"], "danger": palette["danger"],
                "note": palette.get("gold", palette["text"]), "ok": palette.get("success", palette["text"])}
        lines = flow.lines(language)
        for label in wraps[len(lines):]:
            label.destroy()
        for row, (line, role) in enumerate(lines):
            if row == len(wraps):
                label = tk.Label(self.import_lines, bg=ground, font=self._font(9), anchor="w", justify="left",
                                 wraplength=1, padx=0, bd=0)
                label.grid(row=row, column=0, sticky="ew", pady=(self.px(3), 0))
                # The panel leaves room for the two pads only; without the card's own edge in the sum, a full line
                # pushed the card past the reader's right side.
                label.row_indent = 2 * self.import_card.inset
                wraps.append(label)
                # A new width while the card is taken down reaches only the lines still there.
                label.bind("<Destroy>", lambda _event, gone=label: wraps.remove(gone))
            wraps[row].configure(text=line, fg=inks.get(role, palette["text"]))
            wraps[row].whole_caption = line
        self.import_band.card_width = None  # the panel wraps the lines again
        pills = flow.buttons(language)
        if pills != self.import_pills:
            self.import_pills = pills
            for child in self.import_buttons.winfo_children():
                child.destroy()
            for label, action, primary in pills:
                self._pill(self.import_buttons, label, action, primary=primary, ground=ground)
            self.import_buttons.reflow()

    def _hold_card(self, measure=False):
        """The card keeps the height it once had while the take-over lasts: shorter words in between made the tree and
        the HUD jump at every step. measure: takes its height as it stands. Whether something changed."""
        flow, strut, width = self.import_flow, self.import_strut, getattr(self.import_band, "card_width", None)
        if width is None or not strut.winfo_exists():  # the card is being taken down
            return False
        key = width, self.px(100), self.language
        kept = flow.card_space[1] if flow.card_space and flow.card_space[0] == key else 1
        if measure:
            kept = max(kept, self.import_lines.winfo_reqheight() + int(self.import_buttons["height"])
                       + 2 * self.px(8))
            flow.card_space = key, kept
        if int(strut["height"]) == kept:
            return False
        strut.configure(height=kept)
        return True

    def _import_step(self):
        """The take-over's next step in the page as it stands: its card, the preview's sub-tree and the tree. A page
        built anew for each covered the reader for a moment and changed the HUD's height several times
        (feedback on the 2.3 beta, 25.12.2026: "das Fenster zuckt")."""
        state, view = self.state, self.view
        self._hold_card(measure=True)
        self._fill_import_card()
        self.switch = state.is_planned(state.subtree)
        self.own = view.own = self.switch and self.own_view
        view.numbers = self._numbers()
        if self.import_subtree != state.subtree:
            self.import_subtree, view.popup = state.subtree, None
            view.user_view = False
            self._view_moved()
        self._refresh()
        self.panel._fit_card_grids()
        if self.import_top:
            self.import_top = False
            self.panel.text.yview_moveto(0)
        self.panel._schedule_fit()

    def _import_info(self, parent, language):
        """The card's i: which picture of the game stays on this PC when the reading goes wrong."""
        palette, size, ground = self.palette, self.px(16), parent["bg"]
        info = tk.Canvas(parent, width=size, height=size, bg=ground, highlightthickness=0, bd=0,
                         cursor="question_arrow")
        info.create_image(size / 2, size / 2, image=disc(info, size, mix_color(ground, "#ffffff", .16)))
        info.create_text(size / 2, size / 2, text="i", fill=palette["text"], font=self._font(8, "bold"))
        self._tips(info, lambda _x, _y: ("atlas-import", (*AtlasImport.kept_tip(language), None)))
        return info

    def _start_import(self):
        panel = self.panel
        flow = panel.atlas_import = AtlasImport(panel, self.state)
        flow.start()
        self._import_changed(saved=True)

    def _import_changed(self, saved=False):
        """The take-over went a step on: the page shows its card and the preview in the tree. At a new step the page
        goes to its top, where the card is."""
        if saved:
            self._save()
        self.state.notify("hud", "import")
        panel = self.panel
        flow = getattr(panel, "atlas_import", None)
        step = flow.step if flow is not None else None
        if step != getattr(panel, "atlas_import_step", None):
            panel.atlas_import_step = step
            self.import_top = step is not None
        if self.import_card is None or flow is not self.import_flow:
            self.rerender_whole = True  # the card comes or goes
        if self.rerender_job is None:
            self.rerender_job = self.canvas.after_idle(self._render_again)

    # The tree's room --------------------------------------------------------------------------------------------
    def _around(self):
        """What stands above and below the tree on the page's own line."""
        return sum(int(canvas["height"]) for canvas in (self.head, self.title, self.goals, self.foot)) + self.px(8)

    def _room(self):
        """What the HUD leaves the tree before the reader scrolls (EndgamePanel.reader_room), None unsaid."""
        room = self.panel.reader_room()
        if room is None:
            return None
        if self.import_card is not None:
            room -= self.import_band.winfo_reqheight() + self.panel.block_gap
        # The reader's gap after the band and its last, empty line.
        return room - self._around() - self.panel.block_gap - 1

    def keep_room(self):
        """The HUD is about to fit its height: the tree first, for what it may have now; whether it changed."""
        if not self.canvas.winfo_exists():
            return False
        held = self.import_card is not None and self._hold_card()
        ample = self._ample()
        if ample != self.head.ample:
            self.head.ample = ample
            self.head.draw()
        tall = self._canvas_height()
        if abs(tall - int(self.canvas["height"])) <= 1:
            return held
        self.canvas.configure(height=tall)
        return True

    def _ample(self):
        """Whether the HUD is one of the taller ones, as on the Farm."""
        room = self.panel.reader_room()
        return room is not None and room >= self.px(AMPLE)

    def _largest_scale(self):
        """Nodes no larger than in a reader about 420 px wide: a wider reader shows more of the tree, not bigger
        nodes."""
        left, _, right, _ = self.view.bounds()
        return (self.px(OVERVIEW_WIDEST) - self._margin()) / max(400, right - left)

    def _margin(self):
        """What the width keeps free of the tree: its outer nodes stand inside the card, not on its edge."""
        return self.view.margin() + self.px(SIDE)

    def _canvas_height(self):
        """As tall as the shown sub-tree needs at the reader's width, no taller than the HUD has room without
        scrolling."""
        width = self._reader_width()
        view = self.view
        left, top, right, bottom = view.bounds()
        margin = view.margin()
        scale = min((width - self._margin()) / max(400, right - left), self._largest_scale())
        # Some air above and below the league trees, which are wider than tall.
        wanted = (max(400, bottom - top) * scale + margin) * TREE_ROOM
        limit = max(self.px(360), min(self.px(560), width)) * TREE_ROOM
        room = self._room()
        if room is not None:
            goal = self.px(TALL) - self._around()
            limit = max(self.px(200), min(room, goal))
            if self._ample():
                wanted = goal  # as tall as the Farm, whichever tree: the HUD does not jump between them
        return round(max(self.px(160), min(limit, wanted)))

    def _frame_tree(self, width, height):
        """The sub-tree across the page, its nodes at most their size in a narrow reader. The Atlas tree is taller
        than that (Review 23.12.2026: whole, it was smaller here than on the Farm): it opens where one goes on
        (_middle), or whole once "Ganzer Baum" asked for it."""
        view = self.view
        left, top, right, bottom = view.bounds()
        margin = view.margin()
        fitted = min((width - margin) / max(400, right - left), (height - margin) / max(400, bottom - top))
        if fitted <= 0:
            return
        largest = min(self._largest_scale(), (width - self._margin()) / max(400, right - left))
        whole, middle = min(fitted, largest), (top + bottom) / 2
        across = min((self.px(OVERVIEW_WIDEST) - margin - self.px(SIDE_LARGE)) / max(400, right - left),
                     (width - margin - self.px(SIDE_LARGE)) / max(400, right - left))
        self.taller = across > whole * TALLER
        scale = whole
        if self.taller and not self.state.tree_whole:
            scale, half = across, (height - margin) / across / 2
            middle = min(max(self._middle(middle), top + half), bottom - half)
        view.zoom = scale / fitted
        view.center = (left + right) / 2, middle
        self._place_pills()

    def _middle(self, middle):
        """Where a tree taller than the page opens: a plan under way at the node to set next, a new one at the farm's
        numbered nodes, the own tree in its middle."""
        state, nodes, subtree = self.state, self.tree.nodes, self.state.subtree
        if not self._planned():
            return middle
        if state.placed_nodes(subtree) and (following := state.next_nodes(subtree)):
            return nodes[following[0]]["y"]
        found = [nodes[ident]["y"] for ident, _number in self.view.numbers]
        return (min(found) + max(found)) / 2 if found else middle

    def _show_whole(self, whole):
        """"Ganzer Baum" and "Größer": the tree framed again, whichever way the player had zoomed or moved it."""
        self.state.tree_whole = whole
        self.view.fit()

    def backdrop_surfaces(self):
        """The head's cards for a see-through HUD, as FarmPage.backdrop_surfaces."""
        canvas, reader = self.head, self.panel.text
        if canvas.winfo_exists() and canvas.winfo_viewable():
            left, top = canvas.winfo_rootx() - reader.winfo_rootx(), canvas.winfo_rooty() - reader.winfo_rooty()
            for x0, y0, x1, y1, radius in canvas.surfaces:
                yield left + x0, top + y0, left + x1, top + y1, canvas.raw, radius

    # Filling ----------------------------------------------------------------------------------------------------
    def _planned(self, subtree=None):
        """True while the tree is a plan (the farm's, a goal's), not the own one or one read from the game."""
        state, subtree = self.state, subtree or self.state.subtree
        return not self.own and state.is_planned(subtree) and state.preview_tree != subtree

    def _refresh(self):
        self._fill()
        self.view.draw()

    def _fill(self):
        state, language, view = self.state, self.language, self.view
        subtree, planned = state.subtree, self._planned()
        view.goal = self._advice_goal()
        # A plan as on the Farm: what is set glows, what is still to set is golden, and a tree done asks for nothing.
        # It is changed in the planner; here one looks at it and picks what it leaves open.
        view.progress, view.fixed = state.placed_nodes(subtree) if planned else None, planned
        view.marks = not planned or bool(state.next_nodes(subtree))
        self.head.ample = self._ample()
        self.head.show({
            "name": strategy_text(self.entry["title"], language) if self.entry else text("choose_farm", language),
            "arts": [art for art in target_art(self.entry) if art] if self.entry else [TABLET_ART],
            "own": self.own, "switch": text("own_view", language) if self.switch else "",
            "trees": [self._cell(key) for key in TREE_ORDER], "shown": subtree})
        self.goals.show({"goals": self._goal_cells(), "chosen": state.goal if planned else ""})
        self.title.show({"title": tree_title(self.tree, subtree, language), "labels": self._labels(subtree, planned),
                         "keep": max(button.winfo_reqwidth() for button in (self.whole_button, self.large_button)),
                         "source": Tile(text("source", language), rows=(
                             ("text", text("source_tip", language, patch=self.tree.patch)),))})

    def _goal_cells(self):
        """(key, label, art, tile) of the shown tree's goals, the own tree first."""
        language, cells = self.language, []
        for key, label, art, _color in goal_items(self.state, language):
            words = text("own_tree", language) if not key else display_label(GOAL_BY_KEY[key].summaries, language)
            cells.append((key, label, art if key else "", Tile(label, art=art if key else "",
                                                               rows=(("text", words),) if key else ())))
        return cells

    def _choose_goal(self, key):
        state = self.state
        if self.own:
            self.panel._save_preferences(**{OWN_VIEW: False})
        elif key == state.goal:
            return
        state.choose_goal(key)
        self._rerender("goal")

    def _cell(self, key):
        """A sub-tree on the bar: a tick once its whole plan is set, dark while it has no points."""
        state = self.state
        allocation = state.own_allocation(key) if self.own_view else state.allocation_of(key)
        return {"key": key, "label": self.tree.tree_name(key, self.language), "art": TREE_ART.get(key),
                "done": not self.own_view and self._planned(key) and state.step_done(TREE_STEPS[0], subtree=key),
                "shade": 1.0 if allocation.spent(key) or key == state.subtree else .5}

    def _labels(self, subtree, planned):
        """The chips beside the tree's name: how much is set, what a goal's tree is for, a choice left open."""
        state, language, view = self.state, self.language, self.view
        if planned:
            count = step_text("placed", language, placed=len(state.placed_nodes(subtree)),
                              total=len(state.planned_nodes(subtree)))
        else:
            count = text("points", language, spent=view.allocation.spent(subtree), size=self.tree.size(subtree))
        labels = [(Label(count), "tree-count", None)]
        if (self.entry or state.goals) and not self.switch and state.preview_tree != subtree:
            # Beside a farm a tree nobody plans says whose it is; on a planned one the switch does.
            labels.append((Label(text("own_tree", language)), "tree-own", None))
        waiting = waiting_choices(view.allocation, view.goal, self.tree.members(subtree)) if view.marks else ()
        if waiting:
            labels.append((Label(step_text("open_choice", language), open=True), "tree-open",
                           Tile(step_text("open_choice", language), rows=(
                               ("chips", tuple(Label(self.tree.name(ident, language)) for ident in waiting[:8])),))))
        return labels

    def _advice_goal(self):
        """The goal the ★ of the choices follow: the plan's; the own tree's is the one it serves best."""
        state, subtree = self.state, self.state.subtree
        if not self.own:
            return state.advice_goal(None if state.goal else state.summary(self.language))
        allocation = state.own_allocation(subtree)
        if not allocation.spent(subtree):
            return None
        return GOAL_BY_KEY.get(summarize(allocation, self.language, None, hint_limit=0, budget=state.budgets[subtree],
                                         subtree=subtree).goal)

    # Changes ----------------------------------------------------------------------------------------------------
    def _alive(self):
        return self.panel.atlas_tree_page is self and self.canvas.winfo_exists()

    def _changed(self, kind="node"):
        """In place after a change of the allocation or selection; the planner follows."""
        self._refresh()
        self.panel._fit_card_grids()
        self._save()
        self.state.notify("hud", kind)
        self.panel._schedule_fit()

    def _view_moved(self):
        """The player zoomed, moved or fitted the tree: the view is kept."""
        view = self.view
        # The view itself: its zoom and centre as they are when the next page is built.
        self.state.overview_view = (self.state.subtree, view) if view.user_view else None
        self._place_pills()

    def _place_pills(self):
        """On the title's line "Ganzer Baum" while not all of the tree shows as framed, else "Größer" where it can be:
        in the tree's corner the button lay on its nodes (23.12.2026)."""
        view, whole = self.view, self.state.tree_whole or not self.taller
        shown = self.whole_button if view.user_view or not whole else self.large_button if self.taller else None
        for button in (self.whole_button, self.large_button):
            if button is not shown:
                button.place_forget()
            elif button.winfo_manager() != "place":
                x, y = self.title.spot()
                button.place(in_=self.title, relx=1, x=x, y=y, anchor="e")

    def _view_changed(self, kind):
        if kind == "select":
            self.view.draw()
            self.state.notify("hud", kind)
            return
        self._changed(kind)

    def _save(self):
        if self.on_change:
            self.on_change(self.state)

    def _rerender(self, kind):
        self._save()
        self.state.notify("hud", kind)
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _external_change(self, kind):
        """The planner changed the state: the page shows it at once."""
        if not self._alive():
            return
        if kind == "device":
            return  # the tablets are on the Farm
        if kind in STRUCTURE:
            self.rerender_whole = True
            if self.rerender_job is None:
                self.rerender_job = self.canvas.after_idle(self._render_again)
            return
        self._refresh()
        self.panel._fit_card_grids()
        self.panel._schedule_fit()

    def _forget_render(self):
        """A page drawn anew takes its waiting drawing with it, or Tcl calls a command that is gone."""
        if self.rerender_job is not None:
            self.canvas.after_cancel(self.rerender_job)
            self.rerender_job = None

    def _render_again(self):
        self.rerender_job = None
        if not self._alive():
            return
        if not self.rerender_whole and self.import_card.winfo_exists():
            self._import_step()
        else:
            self.panel.render(top_index="1.0" if self.import_top else self.panel.text.index("@0,0"))

    def _open_farm(self):
        """The farm's name leads to the Farm, where one chooses it."""
        select = getattr(self.panel, "on_tab_select", None)
        if callable(select):
            select("farm")

    def _switch_own(self):
        """"Eigene Planung": the own tree instead of the plan, or the plan again. Only the view changes: the farm, the
        goals and the own tree stay as they are."""
        self.panel._save_preferences(**{OWN_VIEW: not self.own})
        self.state.selected = None
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _choose_subtree(self, key):
        if self.state.choose_subtree(key):
            self._rerender("subtree")
