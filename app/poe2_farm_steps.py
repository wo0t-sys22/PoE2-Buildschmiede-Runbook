"""The way of a farm on the HUD's Farm tab (Fabi's choice of 22.12.2026, layout A of Doku/Entwurf-HUD-Farm-Atlas):
Atlas, League, Master › Waystone, Tablets › Map, and below the bar only the step one is at.

The first half reads a step's content without Tk (tree_part, master_part, waystone_part, tablets_part, map_part) from
the same functions as the Atlas planner (poe2_atlas_strategy_ui, poe2_farming_strategies), so both show the same nodes,
prices and searches. The second half holds the pieces it is drawn with (StepCanvas): chips, buttons, the i with its tile
and the small tree with numbered nodes. poe2_farm_card puts them together.

Grey is the ground, blue only what is chosen, sand only the one main button; no frames, no rings, nothing cut with
"…": a text too long wraps, a word too long breaks at a joint. Letters grow with the HUD's zoom, pictures and gaps stay.
"""

from __future__ import annotations

import math
import re
import tkinter as tk
from collections import OrderedDict
from dataclasses import dataclass, replace

from poe2_atlas_looks import (MECHANIC_COLORS, SAND, SAND_TEXT, SELECT, TEXT_LIGHT, TREE_ART, LookCanvas, draw_money,
                              linespace, measure, measure_money, wrap_money)
from poe2_atlas_strategy_ui import (FORTRESS_ART, LAYOUT_SHORT, RATING_SHORT, WAYSTONE_ART, _facts_view, bonus_count,
                                    bonus_title, day_label, location_view, master_art, mod_facts, need_text, option_art,
                                    region_of, targets_view, text as planner_text, waystone_view)
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE
from poe2_build_art import build_icon, disc_icon
from poe2_build_tree_ui import _arc
from poe2_farming_strategies import (BUDGET_LEVELS, UNIQUE_PREFIX, game_language, node_note, tablet_mods,
                                     tablet_prices, text as data_text)
from poe2_hud_icons import SHAPES, svg_path
from poe2_language import display_label
from poe2_mod_icons import FILLED, sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_round_art import as_font
from poe2_tablet_market import checked_day
from poe2_tablets import price_label
from poe2_temple_play import play_view

STEPS = ("atlas", "league", "master", "waystone", "tablets", "map")
GROUPS = (("atlas", "league", "master"), ("waystone", "tablets"), ("map",))  # understand › get › go
SIGN_LIMIT = 5  # "höchstens vier bis fünf" numbered nodes beside a tree
MAP_ROWS = 8
# What a HUD of 432 × 900 leaves a page (Fabi, 23.12.2026: 20 % more than the 750 the Farm was drawn for), and from
# which room on a page counts on it. In pixels of the display, not of the letters (px, not rem): the room goes into
# pictures.
TALL, AMPLE = 675, 590

# Letters: pixels at 100 %, as points of the HUD (poe2_overlay_layout: points × 1.15 × dpi / 72) less the step every
# font of the reader gets on top (poe2_atlas_tree_ui.FONT_STEP, in the page's font). The sizes are those of the Farm's
# former card (10, 11 and 13 points; "große Schrift, nicht kleiner als heute", 22.12.2026), not the draft's smaller ones.
POINT, STEP_POINTS = 72 / 96 / 1.15, 1
SMALL, BODY, TITLE, NAME, LEAD = 15.3, 15.3, 16.9, 19.9, 19.9
STOP = 14  # the names on the bar where the narrow HUD has no room for SMALL

DONE, DONE_TEXT = "#294d2b", "#d9f0d0"  # a ticked step's button, the planner's green
TICK, TICK_TEXT = "#3f7a3c", "#eafbe2"
WISH, WISH_FILL, WISH_TEXT = "#a9a9ff", "#24273a", "#c4c4ff"  # a modifier's roll and "Pflicht", the game's blue
OPEN_CHOICE = "#c9604f"
NUMBER, NUMBER_TEXT = "#eceae5", "#14171a"
CHOICE_MARK = "#36506b"  # the i on a chosen node's blue sign
LEVEL_INK = {"low": "#a9d98f", "mid": "#d8c58a", "high": "#eeb078"}
LEVEL_FILL = {"low": "#1f3420", "mid": "#322d1f", "high": "#3a2a1c"}
LACK, LACK_TEXT = LEVEL_FILL["high"], LEVEL_INK["high"]  # what is missing or went wrong
MAP_BAR = "#8fb35f"
TILE, TILE_LINE, TILE_CHIP = "#30353c", "#3a4048", "#3f454d"
GOOD, VERY_GOOD, FAIR, TIGHT = "#7fc96a", "#b9c65c", "#d9a441", "#e27a69"

SHAPES.update({
    "farm_out": svg_path("M8 6h10v10M18 6L6.5 17.5"),
    "farm_copy": svg_path("M9 9h10v11H9zM15 9V4H5v11h4"),
    "farm_right": svg_path("M9 5l7 7-7 7"),
    "farm_down": svg_path("M5 9l7 7 7-7"),
    "farm_up": svg_path("M5 16l7-7 7 7"),
    "farm_large": svg_path("M14 5h5v5M10 19H5v-5M19 5l-6 6M5 19l6-6"),
    "farm_any": svg_path("M8.5 9a3.5 3.5 0 1 1 5 3.2c-1 .5-1.5 1.2-1.5 2.3M12 18.5v.1"),
    "farm_check": svg_path("M5 12.8L10 17.6L19.2 7"),
    "farm_close": svg_path("M6 6l12 12M18 6L6 18"),
    "farm_paste": svg_path("M8 5H5v15.5h14V5h-3M9 3.5h6v3.5H9zM8.5 13.5l2.7 2.7 4.5-5"),
    "farm_craft": svg_path("M4 20.5l8.5-8.5M10.5 7.5l5-4.5 5.5 5.5-4.5 5z"),
})
FILLED["farm_map"] = svg_path("M2.6 6.4L8 4.2V17.6L2.6 19.8ZM9.3 4.2L14.7 6.4V19.8L9.3 17.6Z"
                              "M16 6.4L21.4 4.2V17.6L16 19.8Z")
FILLED["farm_star"] = svg_path("M12 2.6l2.9 6 6.5.9-4.7 4.6 1.1 6.5L12 17.5l-5.8 3.1 1.1-6.5L2.6 9.5l6.5-.9z")

TEXT = {
    "atlas": ("Atlas", "Atlas", "Atlas"),
    "league": ("Liga", "League", "League"),
    "master": ("Meister", "Master", "Master"),
    "waystone": ("Wegstein", "Waystone", "Waystone"),
    "tablets": ("Tafeln", "Tablets", "Tablets"),
    "map": ("Map", "Map", "Map"),
    "enough": ("{count} Punkte reichen", "{count} Points reichen", "{count} points are enough"),
    "any_tree": ("Hier fast egal", "Hier fast egal", "Hardly matters"),
    "placed": ("{placed} / {total} gesetzt", "{placed} / {total} gesetzt", "{placed} / {total} set"),
    "planned": ("{total} geplant", "{total} geplant", "{total} planned"),
    "own_points": ("{spent} / {size} Punkte", "{spent} / {size} Points", "{spent} / {size} points"),
    "own_tree": ("Eigener Baum", "Eigener Tree", "My own tree"),
    "open_choice": ("Wahl offen", "Wahl offen", "Open choice"),
    "open_tip": ("{count} Knoten mit freier Wahl. Die Farm gibt hier nichts vor.",
                 "{count} Nodes mit freier Wahl. Die Farm gibt hier nichts vor.",
                 "{count} nodes with a free choice. The farm leaves it to you."),
    "goal_tip": ("Ziel dieses Baums", "Ziel dieses Trees", "The goal of this tree"),
    "tick_tree": ("Baum abhaken", "Tree abhaken", "Tick off tree"),
    "tick_choices": ("Wahlen abhaken", "Choices abhaken", "Tick off choices"),
    "tick": ("Abhaken", "Abhaken", "Tick off"),
    "ticked": ("Abgehakt", "Abgehakt", "Ticked off"),
    "load_plan": ("Farm-Plan laden", "Farm-Plan laden", "Load farm plan"),
    "large": ("Groß öffnen", "Groß öffnen", "Open large"),
    # The planner's words (branch atlas-eine-seite): the tier and nothing about Irradiated or the master.
    "tier": ("T16 oder T15 mit 8 Mods", "T16 oder T15 mit 8 Mods", "T16 or T15 with 8 mods"),
    "regex": ("Regex kopieren", "Regex kopieren", "Copy regex"),
    "regex_tip": ("Suche fürs Lager", "Suche für den Stash", "Stash search"),
    "regex_note": ("Im Lager mit Strg+F einfügen: Passende Wegsteine leuchten auf. Bei Stufe 15 auf 8 Mods achten.",
                   "Im Stash mit Strg+F einfügen: Passende Waystones leuchten auf. Bei T15 auf 8 Mods achten.",
                   "Paste it into the stash with Ctrl+F: fitting Waystones light up. Mind the 8 mods on a T15."),
    # A Waystone with a title of its own: no wanted values, no number of mods.
    "regex_plain": ("Im Lager mit Strg+F einfügen: Passende Wegsteine leuchten auf.",
                    "Im Stash mit Strg+F einfügen: Passende Waystones leuchten auf.",
                    "Paste it into the stash with Ctrl+F: fitting Waystones light up."),
    "trade_tip": ("Auf Trade suchen", "Auf Trade suchen", "Search on trade"),
    "trade_note": ("Sucht T{tier} mit den gewünschten Werten, die billigsten zuerst.",
                   "Sucht T{tier} mit den gewünschten Werten, die billigsten zuerst.",
                   "Looks for T{tier} with the wanted values, the cheapest first."),
    "trade_plain": ("Sucht Wegsteine ab Stufe {tier}, die billigsten zuerst.",
                    "Sucht Waystones ab T{tier}, die billigsten zuerst.",
                    "Looks for Waystones of T{tier} or higher, the cheapest first."),
    "search_note": ("Im Lager mit Strg+F einfügen: Nur Tafeln mit dem Pflicht-Mod leuchten auf.",
                    "Im Stash mit Strg+F einfügen: Nur Tablets mit dem Pflicht-Mod leuchten auf.",
                    "Paste it into the stash with Ctrl+F: only tablets with the required mod light up."),
    "copied": ("Kopiert", "Kopiert", "Copied"),
    "last": ("{count} Tafeln reichen {uses} Maps", "{count} Tablets reichen {uses} Maps",
             "{count} tablets last {uses} maps"),
    "last_one": ("1 Tafel reicht {uses} Maps", "1 Tablet reicht {uses} Maps", "1 tablet lasts {uses} maps"),
    "last_short": ("reichen {uses} Maps", "reichen {uses} Maps", "last {uses} maps"),
    "per_map": ("je Map", "je Map", "per map"),
    "per_tablet": ("je Tafel", "je Tablet", "per tablet"),
    "one_per_map": ("{count} je Map", "{count} je Map", "{count} per map"),
    "required": ("Pflicht", "Pflicht", "Required"),
    "bonus": ("+ {count} Bonus", "+ {count} Bonus", "+ {count} bonus"),
    "price_of": ("Preis je Map", "Preis je Map", "Price per map"),
    "unique_note": ("Das Unique kommt dazu, 1 je Map.", "Das Unique kommt dazu, 1 je Map.",
                    "The unique comes on top, 1 per map."),
    "aside": ("Preise ohne Wegstein.", "Preise ohne Waystone.", "Prices without the Waystone."),
    "see_tablets": ("Tafeln ansehen", "Tablets ansehen", "Show the tablets"),
    "on_trade": ("Auf Trade suchen", "Auf Trade suchen", "Search on trade"),
    "craft": ("Selbst craften", "Selbst craften", "Craft it"),
    "own": ("Eigene Tafel prüfen", "Eigenes Tablet prüfen", "Check an own tablet"),
    "paste": ("Einfügen", "Einfügen", "Paste"),
    "own_note_free": ("Im Spiel mit der Maus über die Tafel, Strg+C drücken, dann hier einfügen. Das Runbook zeigt, "
                      "ob sie zur Farm passt.",
                      "Im Spiel mit der Maus über das Tablet, Strg+C drücken, dann hier einfügen. Das Runbook zeigt, "
                      "ob es zur Farm passt.",
                      "Hover the tablet in the game, press Ctrl+C, then paste it here. The Runbook shows whether it "
                      "fits the farm."),
    "own_note": ("Im Spiel mit der Maus über die Tafel, Strg+C drücken, dann hier einfügen. Das Runbook zeigt, ob sie "
                 "zur Farm passt und was sie wert ist.",
                 "Im Spiel mit der Maus über das Tablet, Strg+C drücken, dann hier einfügen. Das Runbook zeigt, ob es "
                 "zur Farm passt und was es wert ist.",
                 "Hover the tablet in the game, press Ctrl+C, then paste it here. The Runbook shows whether it fits "
                 "the farm and what it is worth."),
    "maps_city": ("Stadt-Maps nach {mechanic}-Gruben", "City Maps nach {mechanic}-Pits",
                  "City maps by {mechanic} pits"),
    "maps_plain": ("Maps für diese Farm", "Maps für diese Farm", "Maps for this farm"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


# The content, without Tk --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Label:
    """A chip: its words, a mechanic's or a level's colour, a picture, a star before it, struck through to avoid, the
    red ? of an open choice."""
    text: str
    mechanic: str = ""
    art: str = ""
    level: str = ""
    strike: bool = False
    star: bool = False
    round: bool = True
    open: bool = False


@dataclass(frozen=True)
class Tile:
    """What stands behind an i: a title with its place and picture, then rows in order: ("text", words), ("line", a
    line of the game), ("chips", labels) or ("price", level, name, what it asks, value)."""
    title: str
    place: str = ""
    art: str = ""
    rows: tuple = ()

    def plain(self):
        out = [self.place] if self.place else []
        for kind, *values in self.rows:
            if kind == "chips":
                out.append(" · ".join(label.text for label in values[0]))
            elif kind == "price":
                out.append(" · ".join(part for part in values[1:] if part))
            else:
                out.append(values[0])
        return "\n".join(out)


@dataclass(frozen=True)
class Sign:
    """A numbered node beside its tree: node, number, words, whether it is a choice, the tile behind its i."""
    node: str
    number: int
    text: str
    choice: bool
    tile: Tile


@dataclass(frozen=True)
class Kind:
    """A kind of tablet as the Tablets step shows it."""
    index: int
    name: str
    count: int
    art: str
    mechanic: str = ""
    any: bool = False
    unique: bool = False
    price: str = ""
    prices: tuple = ()  # one's price at every level: the row keeps its room whichever is chosen
    lines: tuple = ()
    trade: bool = True
    craft: str = ""
    tile: Tile | None = None  # what the farm says about its tablets

    @property
    def title(self):
        return f"{self.count}× {self.name}" if self.count > 1 else self.name


def tree_title(tree, subtree, language):
    return planner_text("atlas_tree", language) if subtree == MAIN_TREE else \
        planner_text("league_tree", language, tree=tree.tree_name(subtree, language))


def sign_words(words):
    """"+25 % Effectiveness der Rares" as "Effectiveness der Rares +25 %": beside its own number a sign starts with
    what the node does, else two numbers stand side by side."""
    found = re.match(r"^(\+\d+)( ?%) (.*(?:Effectiveness|Schlagkraft).*)$", words)
    return f"{found[3]} {found[1]}{found[2]}" if found else words


def tree_signs(book, entry, pillar, subtree, language, state=None):
    """The farm's few important nodes of a tree, numbered from the top: its choices with the option it takes and the
    nodes it explains (node_notes); a tree without either shows the nodes it names. A farm with a place of its own
    (play) says what to take first and last: its numbers follow the order one sets the nodes in (state)."""
    tree, part = book.tree, entry["pillars"][pillar]
    labels = {key: data_text(value, language) for key, value in part.get("labels", {}).items()}
    picks = [(ident, option) for ident, option in part.get("choices", {}).items() if option and ident in tree.nodes]
    taken = {ident for ident, _option in picks}
    named = [ident for ident in part.get("nodes", ()) if ident in tree.nodes and ident not in taken]
    noted = [ident for ident in named if node_note(part, ident, language)]
    found = picks + [(ident, None) for ident in (noted if picks or noted else named)]
    found = sorted(found[:SIGN_LIMIT], key=lambda pick: (tree.nodes[pick[0]]["y"], tree.nodes[pick[0]]["x"]))
    if state is not None and entry.get("play"):
        order = {ident: place for place, ident in enumerate(state.node_order(subtree))}
        found.sort(key=lambda pick: order.get(pick[0], len(order)))
    place, game = tree_title(tree, subtree, language), game_language(language)
    tablets = entry["pillars"].get("tablets", {})
    facts, behind = _facts_view(book, tablets, language), str(tablets.get("facts", {}).get("node", ""))
    signs = []
    for number, (ident, option) in enumerate(found, 1):
        node = tree.nodes[ident]
        name, art = tree.name(ident, language), f"atlas/tree/{node['icon']}" if "icon" in node else ""
        note = node_note(part, ident, language)
        rows = [("text", note)] if note else []
        if option:
            words = labels.get(option) or tree.option_text(ident, option, language)
            rows += [("line", line) for line in tree.option_text(ident, option, language).split(" / ")
                     if line and line != words]
            tile = Tile(words, f"{place} · {name}", art, tuple(rows))
        else:
            words = name
            lines = list(node.get("stats", {}).get(game) or node.get("stats", {}).get("en") or ())
            if facts and ident == behind and facts["chips"]:
                # What the node adds to the tablets stands once, as chips ("nur noch hinter dem i", 22.12.2026).
                rows += [("line", line) for line in lines[:1]]
                rows += [("text", facts["lead"])] if facts["lead"] else []
                rows.append(("chips", tuple(Label(chip.label) for chip in facts["chips"])))
            else:
                rows += [("line", line) for line in lines]
            tile = Tile(name, place, art, tuple(rows))
        signs.append(Sign(ident, number, sign_words(words), bool(option), tile))
    return signs


def tree_hint(entry, pillar, language):
    """The words behind "Baum fast egal" where the farm only suggests a goal for a tree, else None."""
    from poe2_atlas_tree_ui import suggestion_only
    note = data_text(entry["pillars"][pillar].get("note"), language)
    if not note or not entry.get("play") or not suggestion_only(entry, pillar):
        return None
    label = text("any_tree", language)
    return Label(label), Tile(label, rows=(("text", sentence(note)),))


def pillar_tile(entry, pillar, title, language, *more):
    """What a farm with a place of its own (play) says about a pillar as the tile behind an i, then the lines of more;
    None without a word."""
    note = data_text(entry["pillars"][pillar].get("note"), language) if entry.get("play") else ""
    return Tile(title, rows=tuple(("text", sentence(line)) for line in (note, *more) if line)) if note else None


def tree_part(book, entry, state, pillar, subtree, language, ticked):
    """A tree of the farm as the planner has it: its planned nodes and picks, how many are set, the goal, the choices
    left open and the numbered signs. A tree done (ticked) asks for no choice any more; the own tree without a plan is
    what one has set."""
    tree = book.tree
    planned = set(state.planned_nodes(subtree))
    picks = dict(state.allocation_of(subtree).choices)
    signs = tree_signs(book, entry, pillar, subtree, language, state)
    own = not state.is_planned(subtree)
    placed = planned if own else set(state.placed_nodes(subtree))
    left_open = [] if ticked else sorted(
        (ident for ident in planned if tree.nodes[ident].get("choices") and not picks.get(ident)),
        key=lambda ident: tree.nodes[ident]["y"])
    goal = GOAL_BY_KEY.get(state.goals.get(subtree) or "")
    label = display_label(goal.labels, language) if goal is not None else ""
    if label in {sign.text for sign in signs}:
        label = ""  # "Omens" stands on a sign already
    title, enough = tree_title(tree, subtree, language), entry["pillars"][pillar].get("enough", 0)
    if entry.get("play") and label == data_text(entry["title"], language):
        label = ""  # the farm's name stands above the way
    open_tile = Tile(text("open_choice", language), rows=(
        ("text", text("open_tip", language, count=len(left_open))),
        ("chips", tuple(Label(tree.name(ident, language)) for ident in left_open[:8])))) if left_open else None
    return {"subtree": subtree, "title": title, "planned": planned, "picks": picks,
            "placed": placed, "open": left_open, "signs": signs,
            "goal": Label(label, art=goal.icon or TREE_ART.get(subtree, "")) if label else None,
            "goal_tile": Tile(label, text("goal_tip", language), goal.icon or "") if label else None,
            "count": text("own_points", language, spent=len(planned), size=tree.size(subtree)) if own else
            text("planned" if ticked and not placed else "placed", language, placed=len(placed), total=len(planned)),
            # The own tree in place of the farm's plan: the step says so and offers the plan.
            "own": text("own_tree", language) if own else "", "lacks_plan": state.lacks_farm_plan(subtree),
            "hint": tree_hint(entry, pillar, language) if own else None,
            # The own tree's hint says it already.
            "note": None if own and tree_hint(entry, pillar, language) else pillar_tile(entry, pillar, title, language),
            "enough": Label(text("enough", language, count=enough)) if enough and not own else None,
            "open_label": text("open_choice", language) if left_open else "", "open_tile": open_tile}


def master_part(book, entry, language, state=None):
    """The master with all his choices as the game lays them out, the farm's marked, and these with their names. Of
    the farm taken in the planner (state) they are those chosen there, also after the player changed one."""
    part = entry["pillars"]["master"]
    master = part["master"]
    own = state.master_choices(master) if state is not None and state.strategy == entry["id"] else ()
    chosen = [ident for ident in own or part.get("options", ()) if ident in book.options]
    name = book.master_name(master, language)

    def tile(ident):
        return Tile(book.option_name(ident, language), name, option_art(ident, True),
                    tuple(("line", line) for line in book.option_lines(ident, language)))

    return {"master": master, "name": name, "face": master_art(master, face=True),
            "note": pillar_tile(entry, "master", name, language),
            "rows": [[(option["id"], option["id"] in chosen, tile(option["id"])) for option in row]
                     for row in book.rows(master)],
            "choices": [(ident, book.option_name(ident, language), tile(ident)) for ident in chosen]}


def sentence(words):
    """The words with a capital, as a chip or a text of its own."""
    return words[:1].upper() + words[1:]


def waystone_part(book, entry, language):
    """The Waystone in one line and the values wanted on top of it, the one to avoid struck through."""
    view = waystone_view(book, entry, language)
    wanted = tuple(Label(chip.label, strike=chip.strike, star=chip.bold and not chip.strike) for chip in view["mods"])
    part = entry["pillars"]["waystone"]
    plain = "plain" if part.get("title") else "note"
    return {"art": WAYSTONE_ART, "title": data_text(part["title"], language) if part.get("title") else
            text("tier", language), "wanted": view["label"], "values": wanted,
            "tile": Tile(view["label"] if wanted else text("waystone", language), rows=(
                *((("text", sentence(view["hint"])),) if part.get("title") and view["hint"] else ()),
                ("text", sentence(view["note"])), *((("chips", wanted),) if wanted else ()))),
            "regex_tile": Tile(text("regex_tip", language), rows=(("text", text(f"regex_{plain}", language)),)),
            # The title names T15 too, GGG's search cannot tell its number of mods.
            "trade_tile": Tile(text("trade_tip", language), rows=(
                ("text", text(f"trade_{plain}", language, tier=part["tier"])),))}


def tablets_part(book, entry, groups, level, options, language, data):
    """The tablets at the price level: the levels with their price alone, what the level asks for, how long the
    tablets last and what that makes per map, then each kind. A unique tablet stands apart: it is in none of the
    prices and lasts a single map."""
    part = entry["pillars"]["tablets"]
    prices = tablet_prices(part, level, data)
    count, uses, total = prices["count"], prices["uses"], prices["total"].get(level)
    kinds = [Kind(group["index"], group["name"], group["count"], group["art"],
                  mechanic="" if group["any"] or group["unique"] else group["color"] or "",
                  any=group["any"], unique=group["unique"],
                  price="" if group["unique"] or group["each"] is None else
                  f"≈ {price_label(group['each'], data, language)}",
                  prices=tuple(f"≈ {price_label(value, data, language)}" for value in group["budgets"].values()
                               if value is not None and not group["unique"]),
                  lines=tuple(group["lines"]), trade=not data.get("unpriced") and bool(group["trades"].get(group["level"]) or group["payload"]),
                  craft=planner_text("craft_base", language, value=price_label(group["craft"], data, language))
                  if group["craft"] is not None and group["level"] == "low" else "") for group in groups]
    mods, extra = next(((mods, extra) for base, _count, mods, extra in tablet_mods(part)
                        if not base.startswith(UNIQUE_PREFIX)), ((), ()))

    def facts(found):
        return [mod_facts(book, part, mod, language) for mod in found if mod in data["mods"]]

    bonus = bonus_count(part, prices, level, data)
    day = checked_day(data, part)
    levels = [own for own in BUDGET_LEVELS if own in prices["total"]]
    rows = []
    for own in levels:
        value = prices["total"].get(own)
        rows.append(("price", own, planner_text(f"level_{own}", language),
                     need_text(bonus_count(part, prices, own, data), language),
                     f"≈ {price_label(value / uses, data, language)}" if value else "–"))
    if prices["uniques"]:
        rows.append(("text", text("unique_note", language)))
    rows.append(("text", text("aside", language)))
    more = facts([mod for mod in extra if mod not in mods])
    return {
        "levels": [(own, name, price, chosen) for own, name, price, chosen, _need in options],
        "kinds": [replace(kind, tile=pillar_tile(entry, "tablets", kind.name, language)) for kind in kinds
                  if not kind.unique], "uniques": [kind for kind in kinds if kind.unique],
        "count": count, "uses": uses, "total": f"≈ {price_label(total, data, language)}" if total else "",
        "last": text("last_one" if count == 1 else "last", language, count=count, uses=uses),
        "per_map": f"≈ {price_label(total / uses, data, language)}" if total else "",
        "last_tile": Tile(text("price_of", language),
                          planner_text("market_day", language, date=day_label(day, language)) if day else "",
                          rows=tuple(rows)) if levels else None,
        "required": [(name, value, Tile(name, text("required", language), rows=(("line", line),)))
                     for name, value, line in facts(mods)],
        # Low asks for none: no chip then, the price's i says so.
        "bonus": text("bonus", language, count=bonus) if bonus else "",
        # Of every level: the card looks the same whichever is chosen, only the words change.
        "bonuses": [text("bonus", language, count=found) for own in levels or [level]
                    if (found := bonus_count(part, prices, own, data))],
        "crafts": any(group["craft"] is not None for group in groups),
        "per_maps": [f"≈ {price_label(value / uses, data, language)}" for own in levels
                     if (value := prices["total"].get(own))],
        "bonus_tile": Tile(bonus_title(bonus, language, data),
                           rows=tuple(("line", f"{name}  {value}".rstrip()) for name, value, _line in more))
        if bonus and more else None,
        "search_tile": Tile(planner_text("copy", language), rows=(("text", text("search_note", language)),)),
        "own_tile": Tile(text("own", language), rows=(("text", text("own_note_free" if data.get("unpriced") else "own_note", language)),)),
    }


def _map_colors(language):
    """The colour of a map's chip by its word: green for the best, red where it is tight."""
    shades = {FAIR: ("some-narrow", "narrow-long", "awkward", "long", "ledges", "hallways"),
              TIGHT: ("narrow", "very-narrow", "cramped", "chokepoints")}
    colors = {display_label(LAYOUT_SHORT[key], language): color for color, keys in shades.items() for key in keys}
    for key, color in (("very-good", VERY_GOOD), ("good", VERY_GOOD), ("mid", FAIR), ("bad", TIGHT)):
        colors[display_label(RATING_SHORT[key], language)] = color
    colors[planner_text("top", language)] = GOOD
    return colors


def map_part(book, entry, language):
    """Where to play it: any map or certain ones, the best first with its share of the most pits."""
    view = location_view(book, entry, language, limit=MAP_ROWS, clickable=True)
    city = entry["pillars"]["location"].get("kind", "any") == "city"
    league = entry.get("league", "")
    mechanic = book.tree.tree_name(league, language) if league in book.tree.trees else ""
    most = max((row["value"] or 0 for row in view["rows"]), default=0)
    title = text("maps_city", language, mechanic=mechanic) if city and most else \
        view["info"] or text("maps_plain", language)
    facts = _facts_view(book, entry["pillars"].get("tablets", {}), language)
    if city and facts and not facts["head"]:
        # "4 Tablets nur in City Maps" says both, the place and its fourth slot.
        chips = [Label(chip.label, "city", FORTRESS_ART) for chip in facts["chips"]]
    else:
        chips = [Label(chip.label, chip.mechanic, chip.art, round=chip.circle) for chip in view["chips"]]
    colors, plain = _map_colors(language), MECHANIC_COLORS["city"]
    rows = [{"key": row["key"], "name": row["name"], "value": row["value_label"] if row["value"] else "",
             "share": (row["value"] or 0) / most if most else 0, "tag": row["tag"].label if row["tag"] else "",
             "color": plain if row["tag"] is None or row["tag"].mechanic == "city" else
             colors.get(row["tag"].label, plain)} for row in view["rows"]]
    return {"title": title, "tile": pillar_tile(entry, "location", title, language, view["note"]) or
            Tile(title, rows=(("text", sentence(view["note"])),)), "chips": chips,
            "play": play_view(entry, language), "rows": rows, "tips": planner_text("map_tips", language).rstrip(" ↗")}


def farm_chips(entry, language):
    """The head's small chips: for beginners, and where the farm asks for certain maps. The budget is left to the
    price levels, which the player picks."""
    chips = [Label(planner_text("beginner", language))] if entry.get("beginner") else []
    location = entry["pillars"]["location"]
    if location.get("kind") == "city":
        chips.append(Label(planner_text("city", language), art=FORTRESS_ART))
    elif isinstance(location.get("value"), dict):
        chips.append(Label(data_text(location["value"], language)))
    elif region := region_of(entry, language):
        chips.append(Label(region, "city"))
    return chips


def farm_tile(book, entry, language):
    view = targets_view(book, entry, language)
    rows = [("text", view["text"])] if view["text"] else []
    rows += [("chips", tuple(Label(chip.label, art=chip.art, round=False) for chip in view["chips"]))]
    return Tile(book.title(entry, language), view["headline"], rows=tuple(rows))


# Drawing ------------------------------------------------------------------------------------------------------------
JOINTS = re.compile(r"(?:heits|keits|ungs|schafts|ions|stands|gebiets|gruppen|karten|wächters|monster|vorher)(?=\w{4})",
                    re.I)
# The last parts of the game's long German compounds: a word that needs two lines divides before them.
COMPOUND_ENDS = tuple(sorted((
    "geschmiedete", "geschmiedeter", "geschmiedetes", "geschmiedeten", "gesehene", "handschuhe", "geschwindigkeit",
    "trächtigungen", "trächtigung", "gemme", "gemmen", "schwelle", "wirkung", "wirkungen", "regeneration",
    "regenerations-", "aufbau", "gewinnung", "füllungen", "füllung", "schuppen-", "fertigkeiten", "fertigkeit", "rune",
    "durchdringung", "widerstand", "widerstände", "minderung", "dauer", "haltung", "robe", "schienen", "sphäre",
    "verwaltung", "schaden", "magnitude", "chance", "bereich", "rüstung", "schild", "fläschchen", "juwel", "tafel",
    "stiefel", "gürtel", "erzeugung", "reduktion", "erhöhung", "verstärkung", "effektdauer", "verbrauch", "trefferchance",
    "multiplikator", "abklingzeit", "wiederherstellung", "generierung", "meisterschaft", "beherrschung"),
    key=len, reverse=True))
ENDS = re.compile(rf"(?<=\w{{3}})(?=(?:{'|'.join((*COMPOUND_ENDS, 'schetten', 'preise', 'geister'))})\b)"
                  r"|(?<=\bgegen)(?=stand)", re.I)


def break_words(widget, font, words, width):
    """The words with a hyphen in every one wider than width: at a joint of a German compound ("Sicherheits-
    vorrichtungen"), else where it just fits. So no text ever needs a "…"."""
    def parted(piece, *joints):
        pieces = []
        while len(piece) > 6 and measure(widget, font, piece) > width:
            cuts = [found.end() for joint in joints for found in joint.finditer(piece)]
            fitting = [cut for cut in cuts if measure(widget, font, piece[:cut] + "-") <= width]
            # Without a joint at least four letters go on below: no "Monsterseltenh-eit".
            cut = max(fitting) if fitting else next((end for end in range(len(piece) - 4, 2, -1)
                                                     if measure(widget, font, piece[:end] + "-") <= width), 0)
            if not cut:
                break
            pieces.append(piece[:cut] + "-")
            piece = piece[cut:]
        return [*pieces, piece]

    # Before a last part only where the word gets no more pieces by it: "gesehene" had to divide once more.
    return " ".join("".join("".join(min(parted(piece, JOINTS, ENDS), parted(piece, JOINTS), key=len))
                            for piece in re.findall(r"[^-]+-?|-", word)) for word in words.split())


def word_pieces(widget, font, value, start, end, room):
    """[(start, end, "-" or "")] of a word too long for the room, [] where it stays whole."""
    word, pieces, at = value[start:end], [], 0
    for piece in re.findall(r"[^-]+-?|-", break_words(widget, font, word, room)):
        size = len(piece) if word.startswith(piece, at) else len(piece) - 1
        pieces.append((start + at, start + at + size, piece[size:]))
        at += size
    # Its own hyphens part it only where the piece would not fit beside the one before it.
    joined = pieces[:1]
    for a, b, sign in pieces[1:]:
        first, _, open_sign = joined[-1]
        if not open_sign and measure(widget, font, value[first:b] + sign) <= room:
            joined[-1] = first, b, sign
        else:
            joined.append((a, b, sign))
    return joined if len(joined) > 1 and at == len(word) else []


def whole_words(widget, font, text, room):
    """The text with a hyphen and a line break in every word wider than the room: Tk breaks such a word anywhere and
    without a sign."""
    if isinstance(font, str):  # a widget's font by its name: the size behind it changes, its widths are not kept
        font = as_font(widget, font)

    def part(found):
        word = found[0]
        if measure(widget, font, word) <= room:
            return word
        return "\n".join(word[a:b] + sign for a, b, sign in word_pieces(widget, font, word, 0, len(word), room)) or word

    return re.sub(r"\S+", part, text)


class StepCanvas(LookCanvas):
    """The shared pieces of the Farm's canvases, in the draft's measures: letters and the heights that hold them grow
    with the HUD's zoom (rem), pictures and gaps do not (px)."""

    def __init__(self, parent, *, ground, card, raw=None, text, muted, px, font, on=None, height=160, chosen=SELECT):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(height))
        # card is what a card is painted with: in the see-through HUD the ground's own colour, shaded from behind
        # (EndgamePanel.backdrop_surfaces). What lies on it is mixed from its real colour, raw.
        self.card, self.raw, self.text_color, self.muted, self.chosen = card, raw or card, text, muted, chosen
        self.field, self.field2, self.field3 = (mix_color(self.raw, "#ffffff", part) for part in (.049, .088, .146))
        self.side = mix_color(muted, text, .55)
        self.surfaces = []  # the cards: (x0, y0, x1, y1, radius)
        self.on = dict(on or {})
        self.tips = []  # (x0, y0, x1, y1, key, title, summary, art, tile)
        self.zoom = 1.0
        self.letters = 1.0  # what a drawing with more room makes of the letters and the heights that hold them
        self.faces = {}  # (pixels, weight) -> font, for one drawing

    # Letters ------------------------------------------------------------------------------------------------------
    def face(self, pixels, weight="normal"):
        """The reader's font at the draft's pixels (100 %), described: only of those the widths are kept
        (poe2_atlas_looks._measures), and a step measures some hundred texts."""
        pixels = round(pixels * self.letters, 2)
        found = self.faces.get((pixels, weight))
        if found is None:
            font = self.font(pixels * POINT - STEP_POINTS, weight)
            if isinstance(font, tuple):
                found = font[0], max(1, round(font[1])), *font[2:]
            else:
                found = font.cget("family"), int(font.cget("size")), str(font.cget("weight"))
            self.faces[pixels, weight] = found
        return found

    def family(self):
        return self.face(BODY, "bold")[0]

    def read_zoom(self):
        """The HUD's zoom, from the size its fonts really have."""
        self.faces.clear()
        self.letters = 1.0
        size = self.face(LEAD, "bold")[1]
        self.zoom = -size / self.px(LEAD) if size < 0 else 1.0

    def rem(self, pixels):
        """A height that holds letters: the draft's pixels with the HUD's zoom."""
        return max(1, round(self.px(pixels * 100) * self.zoom * self.letters / 100))

    def wrap(self, font, words, width, balance=False):
        """The text in lines no wider than width; balance evens the lines out, as on a sign."""
        width = max(1, width)
        words = break_words(self, font, words, width)
        lines = wrap_money(self, font, words, width)
        if balance and len(lines) > 1:
            low, high = 1, width
            while high - low > 2:
                middle = (low + high) // 2
                tried = wrap_money(self, font, words, middle)
                if len(tried) > len(lines) or max(measure_money(self, font, line) for line in tried) > middle:
                    low = middle
                else:
                    high, lines = middle, tried
        return lines

    def fitted(self, words, width, sizes):
        """(font, lines): bold at the largest of the sizes that keeps the words on one line, else the first, its lines
        about as long as each other."""
        for size in sizes:
            font = self.face(size, "bold")
            if measure(self, font, words) <= width:
                return font, [words]
        font = self.face(sizes[0], "bold")
        return font, self.wrap(font, words, width, balance=True)

    def write(self, x, y, lines, font, fill, *, anchor="nw", tags=()):
        """Lines below each other from y; returns the bottom. anchor: nw, n or ne."""
        for line in lines:
            draw_money(self, x, y, line, font, fill, anchor=anchor, tags=tags)
            y += linespace(self, font)
        return y

    # Clicks and tiles -----------------------------------------------------------------------------------------------
    def act(self, tag, name, *args):
        command = self.on.get(name)
        if command:
            self.click(tag, lambda: command(*args))

    def tip(self, box, key, title, summary="", art=None, tile=None):
        if title:
            self.tips.append((*box, key, title, summary, art, tile))

    def tile(self, box, key, tile):
        """The tile behind a spot of the card (Tile), drawn by TileCard beside the pointer."""
        if tile is not None:
            self.tip(box, key, tile.title, tile.plain(), tile.art or None, tile)

    def tip_at(self, x, y):
        """The hover of what lies under the pointer: (key, (title, summary, None, art, tile card)), else None."""
        for x0, y0, x1, y1, key, title, summary, art, tile in reversed(self.tips):
            if x0 <= x <= x1 and y0 <= y <= y1:
                entry = title, summary, None, art
                return key, (*entry, TileCard(tile, self)) if tile is not None else entry
        return None

    # Shapes ---------------------------------------------------------------------------------------------------------
    def surface(self, x0, y0, x1, y1, radius=14, tags=()):
        """A card on the ground."""
        self.surfaces.append((round(x0), round(y0), round(x1), round(y1), self.px(radius)))
        self.paint.box(x0, y0, x1, y1, self.px(radius), self.card, tags=tags)

    def lift(self, over, part):
        """A surface a bit lighter than the one it lies on."""
        return mix_color(self.raw if over == self.card else over, "#ffffff", part)

    def sign(self, name, x, y, size, color, tags=()):
        self.paint.image(sign_icon(self, name, max(6, round(size)), color), x, y, tags=tags)

    def picture(self, ref, x, y, size, *, circle=False, tags=(), zoom=1.0, shade=1.0):
        """Game art centred at x, y; sharp also at 4K sizes."""
        if ref:
            self.paint.image(build_icon(self, ref, round(size), circle=circle, limit=224, zoom=zoom, shade=shade),
                             x, y, tags=tags)

    def info(self, x, middle, over, tile=None, key="", *, size=20, fill=None, tags=()):
        """The small i from x, centred on middle, with its tile; returns its right edge."""
        size, room = self.rem(size), self.px(4)
        self.paint.disc(x + size / 2, middle, size, fill or self.lift(over, .1), over=over, tags=tags)
        self.create_text(round(x + size / 2), round(middle), text="i", fill=self.side, tags=tags,
                         font=("Georgia", -self.rem(13), "bold italic"))
        self.tile((x - room, middle - size / 2 - room, x + size + room, middle + size / 2 + room), key, tile)
        return x + size

    def label_width(self, label, *, size=SMALL, height=22):
        """The width of a chip (Label)."""
        px = self.px
        width = measure_money(self, self.face(size, "bold"), label.text) + 2 * px(9)
        if label.art:
            width += self.rem(height - 4) + px(1)
        if label.star or label.open:
            width += self.rem(13 if label.star else 16) + px(5)
        return width

    def label(self, x, middle, label, over, *, size=SMALL, height=22, fill=None, ink=None, tags=()):
        """A chip from x centred on middle, tinted in its mechanic's or level's colour; returns its right edge."""
        px, font = self.px, self.face(size, "bold")
        width, tall = self.label_width(label, size=size, height=height), self.rem(height)
        if fill is None and label.level:
            fill, ink = LEVEL_FILL[label.level], ink or LEVEL_INK[label.level]
        elif fill is None and label.mechanic in MECHANIC_COLORS:
            color = MECHANIC_COLORS[label.mechanic]
            fill = mix_color(self.raw if over == self.card else over, color, .19)
            ink = ink or mix_color(TEXT_LIGHT, color, .55)
        fill = fill or self.lift(over, .06)
        ink = ink or (self.muted if label.strike else TEXT_LIGHT)
        self.paint.box(x, middle - tall / 2, x + width, middle + tall / 2, tall // 2, fill, over=over, tags=tags)
        left = x + px(9)
        if label.art:
            icon = self.rem(height - 4)
            self.picture(label.art, x + px(4) + icon / 2, middle, icon, circle=label.round, tags=tags)
            left = x + px(4) + icon + px(6)
        if label.star:
            self.sign("farm_star", left + self.rem(13) / 2, middle, self.rem(13), ink, tags)
            left += self.rem(13) + px(5)
        if label.open:
            mark = self.rem(16)
            left -= px(3)
            self.paint.disc(left + mark / 2, middle, mark, OPEN_CHOICE, over=fill, tags=tags)
            self.create_text(round(left + mark / 2), round(middle), text="?", fill="#ffffff", tags=tags,
                             font=self.face(12, "bold"))
            left += mark + px(5)
        end = draw_money(self, left, middle, label.text, font, ink, tags=tags)
        if label.strike:
            self.create_line(left, round(middle), end, round(middle), fill=ink, width=max(1, px(2)), tags=tags)
        return x + width

    def labels(self, x0, x1, y, labels, over, *, gap=5, size=SMALL, height=22, **options):
        """Chips in rows from x0 to x1; returns the bottom."""
        x, tall, gap = x0, self.rem(height), self.px(gap)
        for label in labels:
            width = self.label_width(label, size=size, height=height)
            if x > x0 and x + width > x1:
                x, y = x0, y + tall + gap
            x = self.label(x, y + tall / 2, label, over, size=size, height=height, **options) + gap
        return y + tall

    def button_width(self, spec, pad=14):
        label = spec["label"]
        if not label:
            return self.rem(spec.get("height", 35))
        font = self.face(spec.get("size", BODY), "bold")
        width = max(measure(self, font, label), measure(self, font, spec.get("room", ""))) + 2 * self.px(pad)
        for sign, size in (("lead", 17), ("trail", 15)):
            if spec.get(sign):
                width += self.rem(size) + self.px(7)
        return width

    def button(self, x0, x1, y, spec, over):
        """A round button from x0 to x1 with its top at y: label, tag, act (name, arguments), kind main (sand), done
        (green) or plain, a sign before (lead) or behind (trail) the label, a tile. Without a label the lead alone."""
        height = self.rem(spec.get("height", 35))
        tag, tags, middle = spec["tag"], (spec["tag"],), y + height / 2
        fill, ink = {"main": (SAND, SAND_TEXT), "done": (DONE, DONE_TEXT)}.get(
            spec.get("kind"), (self.lift(over, .07), TEXT_LIGHT))
        self.paint.box(x0, y, x1, y + height, height // 2, fill, over=over, tags=tags)
        lead, trail, gap = self.rem(17), self.rem(15), self.px(7)
        if spec["label"]:
            font = self.face(spec.get("size", BODY), "bold")
            width = measure(self, font, spec["label"])
            signs = (lead + gap if spec.get("lead") else 0) + (trail + gap if spec.get("trail") else 0)
            x = (x0 + x1 - width - signs) / 2
            if spec.get("lead"):
                self.sign(spec["lead"], x + lead / 2, middle, lead, ink, tags)
                x += lead + gap
            self.create_text(round(x), round(middle), text=spec["label"], anchor="w", fill=ink, font=font, tags=tags)
            if spec.get("trail"):
                self.sign(spec["trail"], x + width + gap + trail / 2, middle, trail, ink, tags)
        else:
            self.sign(spec["lead"], (x0 + x1) / 2, middle, lead, ink, tags)
        name, *args = spec["act"]
        self.act(tag, name, *args)
        if spec.get("tile"):
            self.tile((x0, y, x1, y + height), f"farm-{tag}", spec["tile"])
        return y + height

    def buttons(self, x0, x1, y, specs, over):
        """Buttons side by side over the width, a second row where they do not fit; one without a label keeps its own
        width, the others share the rest as evenly as their labels allow. Returns the bottom."""
        gap, rows, used = self.px(7), [[]], 0
        for spec in specs:
            width = self.button_width(spec, 10)
            if rows[-1] and used + gap + width > x1 - x0:
                rows.append([])
                used = 0
            used += (gap if rows[-1] else 0) + width
            rows[-1].append((spec, width))
        for number, row in enumerate(rows):
            y += gap if number else 0
            widths = {spec["tag"]: width for spec, width in row}
            rest = x1 - x0 - gap * (len(row) - 1) - sum(width for spec, width in row if not spec["label"])
            left = [spec["tag"] for spec, _width in row if spec["label"]]
            while left:
                share = rest / len(left)
                wide = [tag for tag in left if widths[tag] > share]
                for tag in wide or left:
                    widths[tag] = max(widths[tag], share) if wide else share
                    rest -= widths[tag]
                left = [tag for tag in left if tag not in wide] if wide else []
            x, bottom = x0, y
            for spec, _width in row:
                bottom = max(bottom, self.button(x, x + widths[spec["tag"]], y, spec, over))
                x += widths[spec["tag"]] + gap
            y = bottom
        return y

    def round_button(self, right, middle, sign, tag, act, over, *, size=32, tile=None, fill=None):
        """A round button with a sign, ending at right; returns its left edge."""
        size = self.rem(size)
        self.paint.disc(right - size / 2, middle, size, fill or self.lift(over, .1), over=over, tags=(tag,))
        self.sign(sign, right - size / 2, middle, self.rem(16), TEXT_LIGHT, (tag,))
        name, *args = act
        self.act(tag, name, *args)
        if tile is not None:
            self.tile((right - size, middle - size / 2, right, middle + size / 2), f"farm-{tag}", tile)
        return right - size

    def tiled(self, x0, x1, y, labels, *, right=False):
        """Small chips in rows, some with a tile; right sets the row at the right edge. Returns the bottom."""
        px, tall, x = self.px, self.rem(22), x0
        if right:
            x = x1 - sum(self.label_width(label) for label, _key, _tile in labels) - px(5) * (len(labels) - 1)
        for label, key, tile in labels:
            wide = self.label_width(label)
            if x > x0 and x + wide > x1 + 1:
                x, y = x0, y + tall + px(5)
            self.label(x, y + tall / 2, label, self.card)
            self.tile((x, y, x + wide, y + tall), key, tile)
            x += wide + px(5)
        return y + tall

    def bar(self, width, y, groups, shown, name, *, icon=32):
        """Groups of round fields with arrows between, each a cell {"key", "label", "art", "done"; "circle", "sign",
        "scale", "shade"}: the shown one blue with its name, a tick on what is done. Narrow, only the shown one keeps its
        name, the others say it in their tile. A click is the act `name` with the key. Returns the bottom."""
        px, cells = self.px, [cell for group in groups for cell in group]
        pad, arrow = px(3), px(15)
        for size, least, side, gap, named in ((SMALL, 46, 4, 2, True), (STOP, 42, 4, 1, True),
                                              (STOP, 39, 2, 1, True), (SMALL, 34, 2, 1, False)):
            font = self.face(size)
            wide = {cell["key"]: max(px(least), measure(self, font, cell["label"]) + 2 * px(side)
                                     if named or cell["key"] == shown else 0) for cell in cells}
            gap = px(gap)
            total = sum(wide.values()) + sum(2 * pad + gap * (len(group) - 1) for group in groups) \
                + arrow * (len(groups) - 1)
            if total <= width:
                break
        rest = max(0, width - total) / len(groups)
        icon = min(px(icon), min(wide.values()))
        tall = px(4) + icon + px(2) + linespace(self, font) + px(3)
        middle, x = y + pad + px(4) + icon / 2, 0
        for number, group in enumerate(groups):
            if number:
                self.sign("farm_right", x + arrow / 2, y + pad + tall / 2, px(13), "#8b929b")
                x += arrow
            left, x = x, x + pad
            for position, cell in enumerate(group):
                x += gap if position else 0
                across = wide[cell["key"]] + rest / len(group)
                self._cell(cell, x, across, y + pad, tall, middle, icon, font, cell["key"] == shown, named, name)
                x += across
            x += pad
            self.surface(left, y, x, y + tall + 2 * pad, 13, tags=("ground",))
        return y + tall + 2 * pad

    def _cell(self, cell, x, across, y, tall, middle, icon, font, on, named, name):
        px, tag = self.px, f"{name}:{cell['key']}"
        surface = self.chosen if on else self.card
        # The whole field takes the click, also where nothing is drawn.
        self.paint.box(x, y, x + across, y + tall, px(11), surface, over=self.card, tags=("field", tag))
        named = named or on
        centre, middle = x + across / 2, middle if named else y + tall / 2
        if cell.get("sign"):
            self.sign(cell["sign"], centre, middle, icon * .875, TEXT_LIGHT if on else self.side, (tag,))
        else:
            # scale: an emblem with a margin of its own.
            self.picture(cell["art"], centre, middle, icon * cell.get("scale", 1), circle=cell.get("circle", False),
                         shade=cell.get("shade", 1.0), tags=(tag,))
        if cell["done"]:
            size = px(17)
            at = centre + icon / 2 + px(7) - size / 2, middle + icon / 2 + px(3) - size / 2
            self.paint.disc(*at, size, TICK, over=surface, tags=(tag, f"done:{cell['key']}"))
            self.sign("farm_check", *at, px(13), TICK_TEXT, (tag, f"done:{cell['key']}"))
        if named:
            self.create_text(round(centre), y + px(4) + icon + px(2), text=cell["label"], anchor="n", font=font,
                             fill=TEXT_LIGHT if on else self.side, tags=(tag,))
        else:
            self.tile((x, y, x + across, y + tall), f"farm-{tag}", Tile(cell["label"]))
        self.act(tag, name, cell["key"])

    # The small tree -------------------------------------------------------------------------------------------------
    def tree(self, tree, part, box, rim, number_size=13):
        """The real tree in the box: the plan gold, what is set orange, the farm's nodes with the numbers of their
        signs. Returns {node: (x, y, radius)}."""
        unit = self.px(100) / 100
        x0, y0, x1, y1 = box
        left, top, right, bottom = tree_bounds(tree, part["subtree"])
        scale = min((x1 - x0 - 2 * rim) / (right - left), (y1 - y0 - 2 * rim) / (bottom - top))
        off_x, off_y = (x0 + x1) / 2 - (left + right) / 2 * scale, (y0 + y1) / 2 - (top + bottom) / 2 * scale
        nodes, members = tree.nodes, tree.members(part["subtree"])
        level = {ident: 2 if ident in part["placed"] or ident in tree.start_ids else int(ident in part["planned"])
                 for ident in members}
        spot = {ident: (nodes[ident]["x"] * scale + off_x, nodes[ident]["y"] * scale + off_y) for ident in members}
        near = _neighbours(tree, part["subtree"])
        kind = {ident: "start" if ident in tree.start_ids else nodes[ident]["kind"] if nodes[ident]["kind"] in WORLD
                else "small" for ident in members}
        wanted = {ident: max(LEAST[kind[ident]] * unit, WORLD[kind[ident]] * scale) for ident in members}
        radius = {}
        for ident in members:
            other, distance = near[ident]
            radius[ident] = min(wanted[ident],
                                .94 * distance * scale * wanted[ident] / (wanted[ident] + wanted.get(other, 0)))
        self._tree_lines(tree, part["subtree"], (scale, off_x, off_y), level, unit)
        tags = (f"tree:{part['subtree']}",)
        blocked = []  # (x, y, radius) of what else lies on the tree: a choice's dots, the ? of an open one
        for ident in members:
            (x, y), r, step = spot[ident], radius[ident], level[ident]
            if kind[ident] == "start":
                for share, color in ((1, "#f0a35e"), (.8, "#14171a"), (.42, "#f0a35e")):
                    self.paint.disc(x, y, 2 * r * share, color, over=self.card, tags=tags)
                continue
            if r < 3.6 * unit:
                self.paint.disc(x, y, max(3, 2 * r), ("#5b5346", "#b0844f", "#f0a35e")[step], over=self.card, tags=tags)
            else:
                frames = tree.frames.get({"notable": "Notable", "small": "Normal"}.get(kind[ident], "Keystone"))
                self.paint.image(_node_picture(self, r, nodes[ident].get("icon"), step, frames), x, y, tags=tags)
            options = nodes[ident].get("choices") or ()
            if options and r >= 11 * unit:
                dot = max(2 * unit, r * .17)
                gap = dot * 2 + 3 * unit
                for index, option in enumerate(options):
                    picked = step and option["id"] == part["picks"].get(ident)
                    at = x - gap * (len(options) - 1) / 2 + index * gap, y + r * 1.14 + dot
                    self.paint.disc(*at, 2 * dot, "#e4e6ea" if picked else "#4a5058", over=self.card, tags=tags)
                    blocked.append((*at, dot))
            if ident in part["open"]:
                mark = max(8 * unit, r * .45)
                self.paint.disc(x + r * .82, y - r * .82, 2 * mark, OPEN_CHOICE, over=self.card, tags=tags)
                blocked.append((x + r * .82, y - r * .82, mark))
                self.create_text(round(x + r * .82), round(y - r * .82), text="?", fill="#ffffff", tags=tags,
                                 font=(self.family(), -max(8, round(mark * 1.45)), "bold"))
        self._numbers(part["signs"], spot, radius, box, number_size, blocked)
        return {ident: (*spot[ident], radius[ident]) for ident in members}

    def _tree_lines(self, tree, subtree, place, level, unit):
        scale, off_x, off_y = place
        width = min(1.2, max(.62, scale / unit / .3)) * unit
        lines = [], [], []  # none, planned, set
        for first, second in tree.edges(subtree):
            if first not in level or second not in level:
                continue
            start, end = tree.nodes[first], tree.nodes[second]
            points = [(start["x"], start["y"])]
            if orbit := tree.curves.get((first, second)):
                points += _arc(orbit, start, end, 3 / scale)
            points.append((end["x"], end["y"]))
            lines[min(level[first], level[second])].append(
                [value for x, y in points for value in (x * scale + off_x, y * scale + off_y)])
        for found, color, thick in ((lines[0], "#4e4a42", max(unit, 1.4 * width)),
                                    (lines[1], "#8a744f", max(1.4 * unit, 3 * width)), (lines[2], "#5c3525", 7 * width),
                                    (lines[2], "#c07a52", 4 * width), (lines[2], "#ffe0cc", 1.5 * width)):
            for line in found:
                self.create_line(*line, fill=color, width=max(1, round(thick)), capstyle="round", joinstyle="round")

    def _numbers(self, signs, spot, radius, box, size, blocked):
        """The signs' numbers at the rim of their nodes, each at the side where everything else is furthest: none lies
        between two nodes or on a neighbour."""
        spill = self.px(8)  # a number may stand a bit beside the tree
        x0, y0, x1, y1 = box[0] - spill, box[1] - spill / 2, box[2] + spill, box[3] + spill / 2
        half, font = self.px(size * .68), (self.family(), -self.px(size), "bold")
        for sign in signs:
            if sign.node not in spot:
                continue
            (x, y), r = spot[sign.node], radius[sign.node]
            near = [(*place, radius[ident]) for ident, place in spot.items()
                    if ident != sign.node and math.dist(place, (x, y)) < 12 * half] + blocked
            at, room = None, -math.inf
            for turn in range(16):  # from the upper left clockwise; a later side has to be better by a hair
                angle = math.pi * (turn / 8 - .75)
                place = (min(max(x + math.cos(angle) * (r + .45 * half), x0 + half), x1 - half),
                         min(max(y + math.sin(angle) * (r + .45 * half), y0 + half), y1 - half))
                free = min((math.dist(place, other[:2]) - other[2] for other in near), default=math.inf)
                if free > room + .06 * half:
                    at, room = place, free
            blocked.append((*at, half + 1))
            tags = (f"number:{sign.node}",)
            self.paint.disc(*at, 2 * half, NUMBER, over=self.card, tags=tags)
            self.create_text(round(at[0]), round(at[1]), text=str(sign.number), fill=NUMBER_TEXT, font=font, tags=tags)
            for (left, top), size_ in (((x, y), r), (at, half)):
                self.tile((left - size_, top - size_, left + size_, top + size_), f"farm-node:{sign.node}", sign.tile)


# World sizes of the nodes in tree units and the least radius a node is drawn with, as the draft's tree.
WORLD = {"small": 31, "notable": 56, "keystone": 81, "choice": 81, "start": 70}
LEAST = {"small": 6, "notable": 9, "keystone": 12, "choice": 12, "start": 11}
SHADES = (.52, .72, 1.0)  # a node's icon: not taken, planned, set
NODE_PICTURES = 700


def tree_bounds(tree, subtree):
    """The sub-tree with room for its outer nodes, below a bit more for the dots of a choice."""
    nodes = [tree.nodes[ident] for ident in tree.members(subtree)]
    xs, ys = [node["x"] for node in nodes], [node["y"] for node in nodes]
    return min(xs) - 90, min(ys) - 90, max(xs) + 90, max(ys) + 110


def _neighbours(tree, subtree):
    """{node: (closest other node, distance)} of a sub-tree, kept with the tree."""
    kept = tree.__dict__.setdefault("_farm_neighbours", {})
    if subtree not in kept:
        nodes = {ident: (tree.nodes[ident]["x"], tree.nodes[ident]["y"]) for ident in tree.members(subtree)}
        kept[subtree] = {ident: min(((other, math.dist(place, there)) for other, there in nodes.items()
                                     if other != ident), key=lambda found: found[1], default=(ident, 1000))
                         for ident, place in nodes.items()}
    return kept[subtree]


def _node_picture(canvas, radius, icon, level, frames):
    """Disc, round icon and frame of the client in one picture, as in the planner's tree; kept per Tk root."""
    root = canvas._root()
    cache = root.__dict__.setdefault("_farm_tree_nodes", OrderedDict())
    size = max(4, round(2 * radius * .94))
    frame = frames[level] if frames and level < len(frames) else None
    key = size, icon, level, frame
    if key not in cache:
        outer = round(size * 1.27)
        layers = (disc_icon(canvas, size, "#14171a"),
                  build_icon(canvas, f"atlas/tree/{icon}", round(size * .96), shade=SHADES[level], circle=True,
                             limit=outer) if icon is not None else None,
                  build_icon(canvas, f"atlas/tree/{frame}", outer, limit=outer) if frame is not None else None)
        picture = tk.PhotoImage(master=root, width=outer, height=outer)
        for layer in layers:
            if layer is not None:
                offset = max(0, (outer - layer.width()) // 2)
                picture.tk.call(picture, "copy", layer, "-to", offset, offset, "-compositingrule", "overlay")
        cache[key] = picture
        while len(cache) > NODE_PICTURES:
            cache.popitem(last=False)
    cache.move_to_end(key)
    return cache[key]


class TileCard:
    """The tile of an i for the tooltip window: poe2_term_tooltip shows what build_card returns."""

    def __init__(self, tile, canvas):
        self.tile, self.canvas = tile, canvas

    def build_card(self, parent, px, family=None):
        parent.configure(bg=TILE)  # no frame around it
        return TilePicture(parent, self.tile, self.canvas)


class TilePicture(StepCanvas):
    """A tile drawn once at its own width: as wide as its words need, up to 380 px; the prices of the levels side by
    side may take what the HUD's zoom makes of that."""

    def __init__(self, parent, tile, source):
        super().__init__(parent, ground=TILE, card=TILE, text=source.text_color, muted=source.muted,
                         px=source.px, font=source.font, height=1)
        self.content = tile
        self.read_zoom()
        prices = any(kind == "price" for kind, *_values in tile.rows)
        self.fixed = round(min(self._wanted(), max(self.px(380), self.rem(380) if prices else 0)))
        self.configure(width=self.fixed)
        self.draw()

    def draw(self):
        self.drawn_width = self.fixed
        self.paint.reset()
        self.commands.clear()
        self.configure(height=round(self.render(self.fixed)))

    def _wanted(self):
        px, body, tile = self.px, self.face(SMALL), self.content
        art = px(46) if tile.art else 0
        wide = [measure(self, self.face(TITLE, "bold"), tile.title) + art, measure(self, body, tile.place) + art]
        for kind, *values in tile.rows:
            if kind == "chips":
                wide.append(sum(self.label_width(label) + px(5) for label in values[0]))
            elif kind != "price":
                wide.append(measure_money(self, body, values[0]) + (px(20) if kind == "line" else 0))
        level, need, value = self._price_columns()
        wide.append(level + px(8) + need + px(14) + value)
        return max(px(180), max(wide) + 2 * px(15) + 2)

    def _price_columns(self):
        """The widths of the levels' names, of what they ask for and of their prices."""
        rows = [values for kind, *values in self.content.rows if kind == "price"]
        body, bold = self.face(SMALL), self.face(SMALL, "bold")
        return (max((self.label_width(Label(name)) for _own, name, _need, _value in rows), default=0),
                max((measure(self, body, need) for _own, _name, need, _value in rows), default=0),
                max((measure_money(self, bold, value) for _own, _name, _need, value in rows), default=0))

    def render(self, width):
        px, tile = self.px, self.content
        x0, x1, y, gap = px(15), width - px(15), px(13), px(8)
        level, _need, price = self._price_columns()
        title, body, bold = self.face(TITLE, "bold"), self.face(SMALL), self.face(SMALL, "bold")
        art = px(38) if tile.art else 0
        left = x0 + (art + px(8) if art else 0)
        lines = self.wrap(title, tile.title, x1 - left)
        place = self.wrap(body, tile.place, x1 - left) if tile.place else []
        tall = len(lines) * linespace(self, title) + len(place) * linespace(self, body)
        block = max(tall, art)
        top = self.write(left, y + (block - tall) / 2, lines, title, TEXT_LIGHT)
        self.write(left, top, place, body, self.muted)
        self.picture(tile.art, x0 + art / 2, y + block / 2, art)
        y += block
        for kind, *values in tile.rows:
            y += gap
            if kind == "text":
                y = self.write(x0, y, self.wrap(body, values[0], x1 - x0), body, self.text_color)
            elif kind == "line":
                lines = self.wrap(body, values[0], x1 - x0 - 2 * px(10))
                bottom = y + len(lines) * linespace(self, body) + 2 * px(6)
                self.paint.box(x0, y, x1, bottom, px(9), TILE_LINE, over=TILE)
                self.write(x0 + px(10), y + px(6), lines, body, TEXT_LIGHT)
                y = bottom
            elif kind == "chips":
                y = self.labels(x0, x1, y, values[0], TILE, fill=TILE_CHIP)
            else:
                own, name, need, value = values
                left = x0 + level + px(8)
                lines = self.wrap(body, need, x1 - price - px(14) - left)
                tall = max(self.rem(24), len(lines) * linespace(self, body))
                middle = y + tall / 2
                self.label(x0, middle, Label(name, level=own), TILE)
                self.write(left, middle - len(lines) * linespace(self, body) / 2, lines, body, self.text_color)
                draw_money(self, x1, middle, value, bold, TEXT_LIGHT, anchor="e")
                y += tall
        return y + px(13)
