"""Farming strategies and the Atlas masters: what the Atlas planner, the Map Device and the HUD's Farm card say about a
strategy.

The *_view functions turn a strategy into names, chips, prices and pictures without drawing: strip_card (its card),
targets_view (what it farms), waystone_view, tablet_view (the Tablets with their price levels: the required modifier
alone, one or two bonus modifiers besides, with the budgets of poe2_farming_strategies read fresh every day by
poe2_tablet_market) and location_view (the maps that suit it, from the map data). The planner's page draws them
(poe2_atlas_page), the HUD's Farm card too (poe2_farm_card, with the panels of this module).

The chips of a mechanic take its colour from poe2_atlas_looks.MECHANIC_COLORS (mechanic_chip); a pillar names its
mechanic in the data (poe2_farming_strategies.pillar_mechanic), never by comparing texts. SetupCard stays as the
compact overview for the HUD.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from poe2_atlas_looks import (MECHANIC_COLORS, SAND, SAND_TEXT, TEXT_LIGHT, TREE_ART, LookCanvas, draw_money,
                              fit, linespace, measure, measure_money, mechanic_chip, wrap_money)
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE, load_tree, map_title
from poe2_build_art import build_icon
from poe2_farming_strategies import (ANY_TABLET, BUDGET_BONUS, PILLARS, UNIQUE_PREFIX,  # noqa: F401
                                     budget_trade, chosen_level, craft_offer, game_language, grid_position,
                                     level_bonus, load_grid, load_masters, load_rules, load_strategies, location_maps,
                                     master_color, master_entry, master_grid, master_options, pillar_mechanic,
                                     price_levels, slot_level, slot_name, status, strategy, tablet_budgets,
                                     tablet_mods, tablet_prices, tablet_search, tablet_trade, text as data_text)
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablet_market import checked_day
from poe2_tablets import ART_ROOT, load_tablets, mod_lines, price_label, short_name, tablet_art

ART = "ui/atlas-masters/"  # tools/import_atlas_master_art.py
WAYSTONE_ART = "topics/waystones.webp"
IRRADIATED_ART = "atlas/tree/66"  # the Atlas node of irradiated maps
FORTRESS_ART = "topics/precursor-fortress.webp"  # the city maps
TABLET_GENERIC = f"{ART_ROOT}/tablet-generic.webp"
UNIQUE_TABLETS = "topics/market/UniqueTablets"
CHIP_WORDS = 32  # letters of an option's words that still make a chip
# Quiet chips of the four statuses: a hint of colour on the card, the writing a little lighter. The blue stays the
# chosen entry's (Fabi, 18.12.2026).
STATUS_CHIPS = {"generisch": ("#2b2e34", "#a7abb2"), "community": ("#28303a", "#aebfd2"),
                "fabi-erklaert": ("#332d22", "#d3c19c"), "fabi-geprueft": ("#25321f", "#a8cf94")}
FIELD_NAMES = {"nodes": ("Knoten", "Nodes", "Nodes"), "choices": ("Wahlen", "Choices", "Choices"),
               "options": ("Wahlen", "Choices", "Choices"), "extra": ("weitere Werte", "weitere Stats", "more stats"),
               "tier_min": ("Mindeststufe", "Min Tier", "minimum tier"), "slots": ("Plätze", "Slots", "Slots"),
               "mods": ("Werte", "Stats", "stats"), "master": ("Meister", "Master", "master")}
# The modifiers of a tablet in the game's blue (the item card's magic colour), the wanted ones lighter.
MAGIC, MAGIC_LIGHT = "#8888ff", "#a3a3ff"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

TEXT = {
    "masters": ("Atlas-Meister", "Atlas Master", "Atlas masters"),
    "strategies": ("Farming-Strategien", "Farming-Strategien", "Farming strategies"),
    "strategy": ("Farming-Strategie", "Farming-Strategie", "Farming strategy"),
    "points": ("Punkte: {free} ({total})", "Punkte: {free} ({total})", "Points: {free} ({total})"),
    "place": ("Reihe {row} · Nr. {column}", "Reihe {row} · Nr. {column}", "Row {row} · no. {column}"),
    "full": ("Alle {total} Punkte vergeben: erst eine Wahl abwählen.",
             "Alle {total} Punkte vergeben: erst eine Wahl abwählen.",
             "All {total} points are spent: turn a choice off first."),
    "none_chosen": ("Noch keine Wahl.", "Noch keine Choice.", "No choice yet."),
    "in": ("in: {name}", "in: {name}", "in: {name}"),
    "goal": ("Ziel", "Ziel", "Goal"),
    "beginner": ("Einsteiger", "Einsteiger", "Beginner"),
    "low": ("wenig Budget", "Low Budget", "low budget"),
    "mid": ("mittleres Budget", "Mid Budget", "mid budget"),
    "high": ("viel Budget", "High Budget", "high budget"),
    "apply": ("Übernehmen", "Übernehmen", "Apply"),
    "applied_note": ("Strategie übernommen: {name}. Ziele, Meister und Kartenapparat sind gesetzt.",
                     "Strategie übernommen: {name}. Ziele, Master und Map Device sind gesetzt.",
                     "Strategy applied: {name}. Goals, master and Map Device are set."),
    "nodes": ("{count} Knoten", "{count} Nodes", "{count} nodes"),
    "whole_tree": ("ganzer Baum", "ganzer Tree", "whole tree"),
    "choices": ("{count} Wahlen", "{count} Choices", "{count} choices"),
    "irradiated": ("bestrahlt", "Irradiated", "irradiated"),
    "irradiated_tablet": ("bestrahlt per Tafel", "Irradiated per Tablet", "irradiated by Tablet"),
    "tier_min": ("ab T{tier}", "ab T{tier}", "from T{tier}"),
    "any": ("beliebige Maps", "beliebige Maps", "any maps"),
    "city": ("Stadt-Maps", "City Maps", "City maps"),
    "biome": ("Biom", "Biome", "biome"),
    "map": ("Map", "Map", "map"),
    "fourth": ("4. Tafel", "4. Tablet", "4th Tablet"),
    "irradiated_chip": ("Bestrahlt", "Irradiated", "Irradiated"),
    "irradiated_tablet_chip": ("Bestrahlt per Tafel", "Irradiated per Tablet", "Irradiated by Tablet"),
    "or_master": ("oder {master}: {choice}", "oder {master}: {choice}", "or {master}: {choice}"),
    "waystone_name": ("Wegstein · Stufe {tier}", "Waystone · Tier {tier}", "Waystone · tier {tier}"),
    # Not modifiers of their own (Fabi, 22.12.2026): what the prefixes and suffixes add up to on top of the Waystone.
    "wanted": ("Gewünschte Werte", "Gewünschte Werte", "Wanted values"),
    "wanted_note": ("oben auf dem Wegstein: Jeder Präfix und Suffix gibt Wegstein-Chance und einen davon.",
                    "oben auf dem Waystone: Jeder Prefix und Suffix gibt Waystone Chance und einen davon.",
                    "on top of the Waystone: every prefix and suffix grants Waystone chance and one of them."),
    "trade": ("Trade ↗", "Trade ↗", "Trade ↗"),
    "copy": ("Suche kopieren", "Suche kopieren", "Copy search"),
    "copied": ("Suche kopiert: im Lager mit Strg+F einfügen.", "Suche kopiert: im Stash mit Strg+F einfügen.",
               "Search copied: paste it into the stash with Ctrl+F."),
    "any_tablet": ("Tafel nach Wahl", "Tablet nach Wahl", "Tablet of your choice"),
    # Every price says what it is for (Fabi, 22.12.2026: "über 1 Div oder sind damit alle 3 Tablets gemeint?"): one
    # tablet, all of them, and what that makes per map, as a tablet lasts ten maps.
    "market_each": ("≈ {value} je Tafel", "≈ {value} je Tablet", "≈ {value} per tablet"),
    "map_sum": ("{count} × {each} ≈ {total}", "{count} × {each} ≈ {total}", "{count} × {each} ≈ {total}"),
    "per_use": ("≈ {value} je Map", "≈ {value} je Map", "≈ {value} per map"),
    "market_day": ("Markt vom {date}", "Markt vom {date}", "market of {date}"),
    # The price level (Fabi, 22.12.2026): it sets which modifiers the Trade search asks for; each says which.
    "level": ("Preisstufe · {count} Tafeln, reichen {uses} Maps", "Preisstufe · {count} Tablets, reichen {uses} Maps",
              "Price level · {count} tablets, last {uses} maps"),
    # A strategy's unique tablet is in none of these prices, and it lasts a single map.
    "unique_besides": ("dazu {count} Unique je Map", "dazu {count} Unique je Map", "plus {count} unique per map"),
    "level_low": ("Wenig", "Low", "Low"),
    "level_mid": ("Mittel", "Mid", "Mid"),
    "level_high": ("Viel", "High", "High"),
    "need_none": ("nur Pflicht-Mod", "nur Pflicht-Mod", "required mod only"),
    "need_some": ("Pflicht + {count} Bonus", "Pflicht + {count} Bonus", "required + {count} bonus"),
    "bonus_none": ("Bonus · nicht in der Suche", "Bonus · nicht in der Suche", "Bonus · not searched"),
    # In SSF mode nothing is searched: as many as a tablet has room for.
    "bonus_room": ("Bonus · {count} davon je Tafel", "Bonus · {count} davon je Tablet",
                   "Bonus · {count} of them per tablet"),
    "bonus_some": ("Bonus · mind. {count} davon in der Suche", "Bonus · mind. {count} davon in der Suche",
                   "Bonus · at least {count} of them searched"),
    # Crafting where buying the required modifier costs much more than a plain tablet (craft_offer).
    "craft": ("Selbst craften ↗", "Selbst craften ↗", "Craft it ↗"),
    "craft_base": ("Tafel ohne Mod ≈ {value}", "Tablet ohne Mod ≈ {value}", "plain tablet ≈ {value}"),
    "extra_each": ("dazu auf jeder normalen Tafel:", "dazu auf jedem normalen Tablet:", "on every normal Tablet:"),
    "most_pits": ("Am meisten {mechanic}-Gruben", "Am meisten {mechanic}-Pits", "Most {mechanic} pits"),
    "pits": ("{count} Gruben", "{count} Pits", "{count} pits"),
    "source_pits": ("Gruben je Map aus den Map-Daten (Stand {patch})",
                    "Pits je Map aus den Map-Daten (Stand {patch})",
                    "pits per map from the map data (patch {patch})"),
    "source_city": ("Stadt-Maps im Atlas, nach {mechanic}-Gruben (Stand {patch})",
                    "City Maps im Atlas, nach {mechanic}-Pits (Stand {patch})",
                    "city maps of the Atlas, by {mechanic} pits (patch {patch})"),
    "source_maps": ("Maps aus dem Map-Lexikon", "Maps aus dem Map-Lexikon", "maps of the map lexicon"),
    "fourth_slot": ("4. Tafelplatz", "4. Tablet-Slot", "4th Tablet slot"),
    "top": ("überragend", "überragend", "outstanding"),
    "map_tips": ("Map-Tipps ↗", "Map-Tipps ↗", "Map tips ↗"),
    "before": ("Vor dem Öffnen", "Vor dem Öffnen", "Before you open"),
    "all_trade": ("Alles auf Trade ↗", "Alles auf Trade ↗", "All on trade ↗"),
    "atlas_tree": ("Atlasbaum", "Atlas Tree", "Atlas tree"),
    "league_tree": ("Liga-Baum · {tree}", "League Tree · {tree}", "League tree · {tree}"),
    "tablet_count": ("{count} Tafeln", "{count} Tablets", "{count} Tablets"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def option_art(ident, active=False):
    return f"{ART}{ident}{'-active' if active else ''}.png"


def master_art(master, face=False):
    return f"{ART}{master}{'-face' if face else ''}.png"


def day_label(day, language):
    """"2026-12-18" as "18.12." (de, hybrid) or "Dec 18" (en)."""
    parts = str(day).split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return str(day)
    year, month, date = (int(part) for part in parts)
    if language == "en":
        return f"{MONTHS[month - 1]} {date}"
    return f"{date}.{month}."


# The data ------------------------------------------------------------------------------------------------------
class StrategyBook:
    """The data of strategies and masters, read once per planner window."""

    def __init__(self, tree=None):
        self.data = load_strategies()
        self.rules = load_rules()
        self.masters = load_masters()
        self.grid = load_grid()
        self.tablets = load_tablets()
        self.tree = tree or load_tree()
        self.options = master_options(self.masters)

    @property
    def strategies(self):
        return self.data["strategies"]

    def entry(self, ident):
        return strategy(self.data, ident) if ident else None

    def title(self, entry, language):
        return data_text(entry["title"], language)

    def status_label(self, key, language):
        return data_text(self.data["status"][key], language)

    def pillar_label(self, pillar, language):
        return data_text(self.data["pillars"][pillar], language)

    def master(self, ident):
        return master_entry(self.masters, ident)

    def master_ids(self):
        return [entry["id"] for entry in self.masters["masters"]]

    def master_name(self, ident, language):
        return self.master(ident)["name"][game_language(language)]

    def rows(self, master):
        return master_grid(self.masters, self.grid, master)

    def color(self, master):
        return master_color(self.grid, master)

    def position(self, option):
        return grid_position(self.masters, self.grid, option)

    def option(self, ident):
        return self.options[ident][1]

    def option_name(self, ident, language):
        return self.option(ident)["name"][game_language(language)]

    def option_lines(self, ident, language):
        return list(self.option(ident)["stats"][game_language(language)])

    def strategies_with(self, option):
        """Strategies whose master pillar takes the choice."""
        return [entry for entry in self.strategies if option in entry["pillars"]["master"].get("options", ())]


@dataclass(frozen=True)
class Item:
    """One piece of a pillar's row: big (a name with its art), chip, strike (a value to avoid), icon (art alone),
    glow (a master's active icon on its colour), muted (a quiet word). mechanic colours a chip (MECHANIC_COLORS)."""
    kind: str
    text: str = ""
    art: str = ""
    color: str = ""
    mechanic: str = ""


@dataclass(frozen=True)
class Row:
    pillar: str
    label: str
    status: str
    summary: str
    items: tuple
    parts: tuple  # (name, status) of parts whose status differs from the pillar's
    note: str


def _labels(part, language):
    return {key: data_text(value, language) for key, value in part.get("labels", {}).items()}


def _tree_items(book, part, language, league, mechanic=""):
    tree, labels, items = book.tree, _labels(part, language), []
    goal = GOAL_BY_KEY.get(part.get("goal") or "")
    if goal is not None:
        items.append(Item("chip", display_label(goal.labels, language)))
    for ident, option in part.get("choices", {}).items():
        if ident not in tree.nodes or not option:
            continue
        # A short name of the pillar, else the option's words while they fit a chip, else the node's name.
        words = tree.option_text(ident, option, language)
        items.append(Item("chip", labels.get(option) or (words if len(words) <= CHIP_WORDS else
                                                          tree.name(ident, language)), mechanic=mechanic))
    nodes = [ident for ident in part.get("nodes", ()) if ident in tree.nodes]
    open_choices = [ident for ident, option in part.get("choices", {}).items() if not option and ident in tree.nodes]
    if league:
        items.extend(Item("chip", labels.get(ident) or tree.name(ident, language), mechanic=mechanic)
                     for ident in nodes)
        if part.get("all"):
            items.append(Item("muted", text("whole_tree", language)))
    elif nodes or open_choices:
        items.append(Item("chip", text("nodes", language, count=len(nodes) + len(part.get("choices", {})))))
    return items


def _summary(book, pillar, part, items, language):
    chips = [item.text for item in items if item.kind in ("chip", "big") and item.text]
    if pillar == "league_tree":
        name = book.tree.tree_name(part.get("tree"), language) if part.get("tree") in book.tree.trees else ""
        return " · ".join(filter(None, [name, *chips[:1]]))
    if pillar == "master":
        return " · ".join(filter(None, [chips[0] if chips else "",
                                        text("choices", language, count=len(part.get("options", ())))]))
    if pillar == "tablets":
        return ", ".join(f"{slot.get('count', 1)}× {slot_name(slot, language, book.tablets)}"
                         for slot in part.get("slots", ()))
    return " · ".join(chips[:2])


def setup_rows(book, entry, language):
    """[Row] of a strategy in the order of the pillars: what B and C show."""
    rows = []
    kinds = book.rules.get("stat_kinds", {})
    for pillar in PILLARS:
        part = entry["pillars"][pillar]
        mechanic = pillar_mechanic(entry, pillar)
        items = []
        if pillar in ("atlas_tree", "league_tree"):
            items = _tree_items(book, part, language, pillar == "league_tree", mechanic)
        elif pillar == "master":
            master = part["master"]
            color = book.color(master)
            items.append(Item("big", master, master_art(master, face=True), mechanic=mechanic))
            items.extend(Item("glow", book.option_name(ident, language), option_art(ident, True), color)
                         for ident in part.get("options", ()))
        elif pillar == "waystone":
            heat = {"preferred": "irradiated", "required": "irradiated", "tablet": "irradiated_tablet"}.get(
                part.get("irradiated", "no"))
            big = " · ".join(filter(None, [f"T{part['tier']}", text(heat, language) if heat else ""]))
            items.append(Item("big", big, WAYSTONE_ART, mechanic="irradiated" if heat else ""))
            if part.get("tier_min") and part["tier_min"] != part["tier"]:
                items.append(Item("muted", text("tier_min", language, tier=part["tier_min"])))
            items.extend(Item("chip", data_text(kinds[kind], language), kinds[kind].get("art", ""))
                         for kind in part.get("mods", {}).get("want", ()) if kind in kinds)
            items.extend(Item("strike", data_text(kinds[kind], language), kinds[kind].get("art", ""))
                         for kind in part.get("mods", {}).get("avoid", ()) if kind in kinds)
        elif pillar == "tablets":
            for slot in part.get("slots", ()):
                base = slot.get("tablet") or slot["base"]
                art = tablet_art(base, book.tablets) if base in book.tablets["bases"] else \
                    f"{ART_ROOT}/tablet-generic.webp"
                name = slot_name(slot, language, book.tablets)
                for _ in range(slot.get("count", 1)):
                    items.append(Item("icon", name, art))
            labels = _labels(part, language)
            own_mods = set(part.get("mods", ()))
            for mod in dict.fromkeys([*part.get("mods", ()), *part.get("extra", ())]):
                kind = _kind_of(kinds, mod)
                label = labels.get(mod) or (data_text(kinds[kind], language) if kind else "")
                # The pillar's own mods (why the tablets are there) in its mechanic's colour, the others plain.
                items.append(Item("chip", label or short_name(mod, language, book.tablets),
                                  mechanic=mechanic if mod in own_mods else ""))
        elif pillar == "location":
            kind = part.get("kind", "any")
            value = part.get("value")
            label = data_text(value, language) if isinstance(value, dict) else value or text(kind, language)
            items.append(Item("chip", label, mechanic=mechanic))
            if kind == "city":
                items.append(Item("chip", text("fourth", language), mechanic=mechanic))
        own = status(entry, pillar)
        parts = [(display_label(FIELD_NAMES.get(field, (field,) * 3), language), value)
                 for field, value in part.get("field_status", {}).items() if value != own]
        if pillar == "tablets":
            parts += [(slot_name(slot, language, book.tablets), slot["status"]) for slot in part.get("slots", ())
                      if slot.get("status") and slot["status"] != own]
        rows.append(Row(pillar, book.pillar_label(pillar, language), own,
                        _summary(book, pillar, part, items, language), tuple(items), tuple(parts),
                        data_text(part.get("note"), language)))
    return rows


def goal_line(entry, language):
    """What a strategy farms, in the game's names of the language (hybrid: English)."""
    return " · ".join(data_text(target, game_language(language)) for target in entry.get("goal", {}).get("targets", ()))


# Drawing helpers ---------------------------------------------------------------------------------------------------
def status_chip(canvas, x, y, label, key, font, *, anchor="w", tags=()):
    """A quiet chip of a status at x (its left or right edge by anchor), centred at y; returns its width."""
    px = canvas.px
    fill, ink = STATUS_CHIPS.get(key, STATUS_CHIPS["generisch"])
    width = measure(canvas, font, label) + px(18)
    height = linespace(canvas, font) + px(6)
    left = x - width if anchor == "e" else x
    canvas.paint.box(left, y - height / 2, left + width, y + height / 2, height // 2, fill, tags=tags)
    canvas.create_text(left + width / 2, y, text=label, fill=ink, font=font, tags=tags)
    return width


def glow(paint, x, y, size, ground, color, reach, *, tags=()):
    """The glow of a chosen master choice around a square icon at x, y: rounded steps of the colour, stronger
    towards the icon, as the game lights an active choice."""
    steps = 4
    for step in range(steps):
        grow = reach * (steps - step) / steps
        paint.box(x - grow, y - grow, x + size + grow, y + size + grow, grow + paint.canvas.px(4),
                  mix_color(ground, color, .1 + .12 * step), tags=tags)


def flow_items(canvas, items, left, right, top, *, text_color, muted, ground):
    """Draws a row's items from left to right, breaking into lines; returns the bottom."""
    px, paint = canvas.px, canvas.paint
    chip_font, big_font = canvas.font(10), canvas.font(12, "bold")
    strike_font = (*canvas.font(10)[:2], "overstrike")
    chip_height = linespace(canvas, chip_font) + px(10)
    big_icon, icon = px(34), px(34)
    x, y, line = left, top, 0

    def place(width, height):
        nonlocal x, y, line
        if x > left and x + width > right:
            x, y, line = left, y + line + px(7), 0
        line = max(line, height)
        start = x
        x += width + px(7)
        return start

    for item in items:
        if item.kind == "big":
            shown = fit(canvas, big_font, item.text, right - left - big_icon - px(10))
            width = big_icon + px(10) + measure(canvas, big_font, shown)
            start = place(width + px(6), big_icon)
            if item.art:
                paint.image(build_icon(canvas, item.art, big_icon, circle=item.art.endswith("-face.png")),
                            start + big_icon / 2, y + big_icon / 2)
            canvas.create_text(start + big_icon + px(10), y + big_icon / 2, text=shown, anchor="w", fill=TEXT_LIGHT,
                               font=big_font)
        elif item.kind in ("icon", "glow"):
            start = place(icon, icon)
            if item.kind == "glow":
                glow(paint, start, y, icon, ground, item.color, px(4))
            paint.image(build_icon(canvas, item.art, icon, limit=124), start + icon / 2, y + icon / 2)
        elif item.kind == "muted":
            shown = fit(canvas, chip_font, item.text, right - left)
            start = place(measure(canvas, chip_font, shown), chip_height)
            canvas.create_text(start, y + chip_height / 2, text=shown, anchor="w", fill=muted, font=chip_font)
        else:
            font = strike_font if item.kind == "strike" else chip_font
            small = chip_height - px(6) if item.art else 0
            shown = fit(canvas, font, item.text, right - left - px(22) - small)
            width = measure(canvas, font, shown) + px(22) + (small + px(3) if small else 0)
            start = place(width, chip_height)
            if item.mechanic:
                # A mechanic's chip: its colour at 17 % on the card, the writing in the colour.
                fill, ink = mechanic_chip(item.mechanic, ground)
            else:
                fill = mix_color(ground, "#ffffff", .07 if item.kind == "chip" else .04)
                ink = text_color if item.kind == "chip" else muted
            paint.box(start, y, start + width, y + chip_height, chip_height // 2, fill)
            if small:
                paint.image(build_icon(canvas, item.art, small, circle=item.art.startswith("atlas/tree"), limit=124),
                            start + px(3) + small / 2, y + chip_height / 2)
            canvas.create_text(start + (width + small + (px(3) if small else 0)) / 2, y + chip_height / 2,
                               text=shown, font=font, fill=ink)
    return y + line


class SetupCard(LookCanvas):
    """C: a strategy's setup at a glance, a row per pillar with its chips and a quiet status chip; a click on a row
    goes to that pillar (on_pillar). Below a narrow width the label stands above the chips."""

    def __init__(self, parent, *, ground, card, text, muted, px, font, on_pillar=None):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(200))
        self.card, self.text_color, self.muted, self.on_pillar = card, text, muted, on_pillar
        self.view = None

    def show(self, view):
        """view: title, tag (budget), goal, rows [Row], statuses {key: label}, actions [(label, command, primary)]."""
        self.view = view
        self.draw()

    def render(self, width):
        view, px, paint = self.view, self.px, self.paint
        if view is None:
            return 1
        pad = px(16)
        compact = width < px(470)
        title_font, label_font, small = self.font(13, "bold"), self.font(10), self.font(9, "bold")
        right = width - pad
        if view.get("tag"):
            tag_width = measure(self, self.font(10), view["tag"]) + px(20)
            height = linespace(self, self.font(10)) + px(8)
            paint.box(right - tag_width, pad, right, pad + height, height // 2, mix_color(self.card, "#ffffff", .07))
            self.create_text(right - tag_width / 2, pad + height / 2, text=view["tag"], fill=self.text_color,
                             font=self.font(10))
            right_title = right - tag_width - px(8)
        else:
            right_title = right
        title = self.create_text(pad, pad, text=view["title"], anchor="nw", fill=TEXT_LIGHT, font=title_font,
                                 width=right_title - pad)
        y = self.bbox(title)[3] + px(2)
        if view.get("goal"):
            goal = self.create_text(pad, y, text=view["goal"], anchor="nw", fill=self.muted, font=self.font(10),
                                    width=width - 2 * pad)
            y = self.bbox(goal)[3]
        y += px(12)
        label_width = max(measure(self, label_font, row.label) for row in view["rows"]) + px(18)
        for row in view["rows"]:
            tag = f"row:{row.pillar}"
            top = y
            status_label = view["statuses"][row.status]
            chip_width = measure(self, small, status_label) + px(18)
            first = linespace(self, self.font(10)) + px(10)
            if compact:
                self.create_text(pad, y + first / 2, text=row.label, anchor="w", fill=self.muted, font=label_font,
                                 tags=(tag,))
                status_chip(self, right, y + first / 2, status_label, row.status, small, anchor="e", tags=(tag,))
                bottom = flow_items(self, row.items, pad, right, y + first + px(4), text_color=self.text_color,
                                    muted=self.muted, ground=self.card)
            else:
                self.create_text(pad, y + first / 2, text=row.label, anchor="w", fill=self.muted, font=label_font,
                                 tags=(tag,))
                status_chip(self, right, y + first / 2, status_label, row.status, small, anchor="e", tags=(tag,))
                bottom = flow_items(self, row.items, pad + label_width, right - chip_width - px(10), y,
                                    text_color=self.text_color, muted=self.muted, ground=self.card)
                bottom = max(bottom, y + first)
            # The whole row answers a click, under its pieces.
            hit = self.create_rectangle(0, top - px(4), width, bottom + px(4), fill=self.card, width=0, tags=(tag,))
            self.tag_lower(hit)
            if self.on_pillar:
                self.click(tag, lambda pillar=row.pillar: self.on_pillar(pillar))
            y = bottom + px(12)
        x = pad
        for index, (label, command, primary) in enumerate(view.get("actions", ())):
            tag = f"action:{index}"
            font = self.font(10, "bold")
            height = linespace(self, font) + px(14)
            button = measure(self, font, label) + px(30)
            if x > pad and x + button > right:
                x, y = pad, y + height + px(8)
            fill = SAND if primary else mix_color(self.card, "#ffffff", .08)
            paint.box(x, y, x + button, y + height, height // 2, fill, tags=(tag,))
            self.create_text(x + button / 2, y + height / 2, text=label, font=font, tags=(tag,),
                             fill=SAND_TEXT if primary else self.text_color)
            self.click(tag, command)
            x += button + px(8)
            if index == len(view["actions"]) - 1:
                y += height + px(12)
        bottom = y - px(12) + pad
        paint.box(0, 0, width, bottom, px(12), self.card, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom


def setup_view(book, entry, language, actions=()):
    """What SetupCard shows of a strategy."""
    return {"title": book.title(entry, language), "tag": text(entry["budget"], language),
            "goal": f"{text('goal', language)}: {goal_line(entry, language)}",
            "rows": setup_rows(book, entry, language),
            "statuses": {key: book.status_label(key, language) for key in book.data["status"]},
            "actions": list(actions)}


# Chips and panels of a card ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Chip:
    """A chip of a strategy's views: plain, in a mechanic's colour (mechanic_chip) or a colour of its own (a
    verdict, the first of the wanted values), with art from the client, struck through (a stat to avoid), quiet
    (muted) or a quiet hint with an i (info). A key makes it answer a click (Panel.on_action). A price's unit in its
    label is drawn as the currency's picture (poe2_atlas_looks.draw_money). Never loose words (Fabi, 22.12.2026):
    a muted chip is a quiet chip, not a bare word."""
    label: str
    mechanic: str = ""
    art: str = ""
    circle: bool = False
    strike: bool = False
    bold: bool = False
    muted: bool = False
    key: str = ""
    color: str = ""
    info: bool = False


NEWLINE = Chip("\n")  # a new row of chips starts here


def _chip_font(canvas, chip, points):
    if chip.strike:
        return (canvas.font(points)[0], points, "overstrike")
    return canvas.font(points, "bold" if chip.bold else "normal")


def _info_mark(canvas, height):
    """The size of the i's disc in an info chip of the height."""
    return max(canvas.px(12), height - canvas.px(10))


def chip_size(canvas, chip, points=10, height=None):
    px = canvas.px
    font = _chip_font(canvas, chip, points)
    height = height or linespace(canvas, font) + px(12)
    icon = height - px(6) if chip.art else 0
    mark = _info_mark(canvas, height) if chip.info and not chip.art else 0
    return measure_money(canvas, font, chip.label) + px(24) + (icon + px(3) if chip.art else 0) + mark, height


def info_mark(canvas, x, middle, size, ground, *, tags=()):
    """The i of a hint in a light disc from x, centred on middle; returns its right edge."""
    canvas.paint.disc(x + size / 2, middle, size, mix_color(ground, "#ffffff", .16), over=ground, tags=tags)
    canvas.create_text(x + size / 2, middle, text="i", fill=canvas.text_color, tags=tags,
                       font=canvas.font(max(7, round(size / canvas.px(2)) - 1), "bold"))
    return x + size


def info_tile(canvas, left, right, y, ground, *, title="", body="", aside="", points=9):
    """A quiet info tile from y between left and right (Fabi, 22.12.2026: "eine Formatierung haben wie eine i Info
    Kachel oder Chiplet oder so statt nur den losen Text immer"): an i in a disc, a bold title, the text wrapped
    below it and a quiet word on the right of the first line (aside: the market's day). Prices in it show their
    currency's picture. Returns the bottom."""
    px, paint = canvas.px, canvas.paint
    fill = mix_color(ground, "#ffffff", .05)
    inner, mark = px(10), px(18)
    bold, font = canvas.font(points, "bold"), canvas.font(points)
    text_left = left + inner + mark + px(9)
    room = max(px(40), right - inner - text_left)
    aside_width = measure_money(canvas, font, aside) + px(10) if aside else 0
    if aside and title and measure(canvas, bold, title) + aside_width > room:
        # Too narrow for both in one line: the word on the right goes below the title.
        body, aside, aside_width = (f"{body} · {aside}" if body else aside), "", 0
    heads = wrap_money(canvas, bold, title, max(px(40), room - aside_width)) if title else []
    lines = wrap_money(canvas, font, body, room) if body else []
    first = linespace(canvas, bold if heads else font)
    height = len(heads) * linespace(canvas, bold) + len(lines) * linespace(canvas, font) + (px(2) if heads and
                                                                                           lines else 0)
    bottom = y + px(8) + max(height, mark) + px(8)
    paint.box(left, y, right, bottom, px(10), fill, over=ground)
    top = y + px(8) + max(0, (mark - height) / 2)
    info_mark(canvas, left + inner, top + first / 2, mark, fill)
    if aside:
        draw_money(canvas, right - inner, top + first / 2, aside, font, canvas.muted, anchor="e")
    for line in heads:
        draw_money(canvas, text_left, top, line, bold, TEXT_LIGHT, anchor="nw")
        top += linespace(canvas, bold)
    top += px(2) if heads and lines else 0
    for line in lines:
        draw_money(canvas, text_left, top, line, font, canvas.text_color, anchor="nw")
        top += linespace(canvas, font)
    return bottom


def button(canvas, x, y, label, ground, *, key="", primary=False, points=10, anchor="w"):
    """A button as in the planner: sand only for the main one, else light on the card; returns (width, height)."""
    px, paint = canvas.px, canvas.paint
    font = canvas.font(points, "bold")
    height = linespace(canvas, font) + px(14)
    width = measure(canvas, font, label) + px(30)
    if anchor == "e":
        x -= width
    tags = (f"act:{key}",) if key else ()
    paint.box(x, y, x + width, y + height, height // 2, SAND if primary else mix_color(ground, "#ffffff", .09),
              tags=tags)
    canvas.create_text(x + width / 2, y + height / 2, text=label, font=font, tags=tags,
                       fill=SAND_TEXT if primary else canvas.text_color if key else canvas.muted)
    if key:
        canvas.act(tags[0], key)
    return width, height


class Panel(LookCanvas):
    """A part of a card: draws its view at its width; on_action(key) answers a click on a chip or a
    button with a key (tag "act:<key>")."""

    def __init__(self, parent, *, ground, card, text, muted, px, font, on_action=None, height=40):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(height))
        self.card, self.text_color, self.muted, self.on_action = card, text, muted, on_action
        self.view = None

    def show(self, view):
        self.view = view
        self.draw()

    def act(self, tag, key):
        if self.on_action is not None:
            self.click(tag, lambda key=key: self.on_action(key))

    def render(self, width):
        return self.paint_view(width) if self.view else 1

    def paint_view(self, width):  # pragma: no cover - every panel has its own
        return 1

    def backdrop(self, width, bottom):
        self.paint.box(0, 0, width, bottom, self.px(12), self.card, tags=("backdrop",))
        self.tag_lower("backdrop")

    def status(self, right, y, view):
        """The pillar's quiet status chip with its right edge at right, centred at y; returns its width."""
        if not view.get("status"):
            return 0
        return status_chip(self, right, y, view["statuses"][view["status"]], view["status"], self.font(9, "bold"),
                           anchor="e")


# What the panels show of a strategy ---------------------------------------------------------------------------------
def target_art(entry):
    """The targets' pictures; the league's art where a target has none."""
    return [target.get("art") or TREE_ART.get(entry.get("league"), TREE_ART[MAIN_TREE])
            for target in entry.get("goal", {}).get("targets", ())]


def strip_card(book, entry, language):
    """A strategy as a card: its targets, name, budget and status."""
    chips = [Chip(text(entry["budget"], language))]
    if entry.get("beginner"):
        chips.append(Chip(text("beginner", language)))
    return {"id": entry["id"], "title": book.title(entry, language), "targets": target_art(entry), "chips": chips,
            "status": entry["status"], "status_label": book.status_label(entry["status"], language),
            "pillars": [status(entry, pillar) for pillar in PILLARS]}


def targets_view(book, entry, language):
    """What the strategy farms: its targets, its headline as the info tile's title and its summary as the tile's
    text (the summary repeats the headline before its colon: the rest of it)."""
    names = [data_text(target, game_language(language)) for target in entry.get("goal", {}).get("targets", ())]
    chips = [Chip(name, art=art) for name, art in zip(names, target_art(entry))]
    headline = data_text(entry["headline"], language) if entry.get("headline") else ""
    summary = data_text(entry.get("summary"), language) if entry.get("summary") else ""
    if headline and summary.startswith(headline):
        summary = summary[len(headline):].lstrip(" :·–-")
        summary = summary[:1].upper() + summary[1:]
    return {"chips": chips, "headline": headline, "text": summary}


def waystone_view(book, entry, language):
    """The Waystone of a strategy: the values wanted on top of the Waystone as plain chips (no icons, Fabi,
    22.12.2026), the one to avoid struck through. A strategy with a title of its own wants no values: its own note then
    stands in place of the sentence on them."""
    part = entry["pillars"]["waystone"]
    own = data_text(part.get("note"), language) if part.get("title") else ""
    kinds = book.rules.get("stat_kinds", {})
    heat = part.get("irradiated", "no")
    head = []
    if part.get("tier_min") and part["tier_min"] != part["tier"]:
        head.append(Chip(text("tier_min", language, tier=part["tier_min"])))
    if heat in ("preferred", "required"):
        head.append(Chip(text("irradiated_chip", language), mechanic="irradiated", art=IRRADIATED_ART, circle=True))
        choice = part.get("irradiated_by")
        if choice in book.options:
            # The master by its short name as the strategies name it ("Doryani"), the choice as the game does.
            head.append(Chip(text("or_master", language, master=book.options[choice][0],
                                  choice=book.option_name(choice, language)), art=option_art(choice, True)))
    elif heat == "tablet":
        head.append(Chip(text("irradiated_tablet_chip", language), mechanic="irradiated", art=IRRADIATED_ART,
                         circle=True))
    # The value that counts most (mods → first) leads, in sand and bold (Fabi, 22.12.2026: "Monster Effectivness ist
    # priorisiert und sollte entsprechend hervorgehoben werden").
    first = part.get("mods", {}).get("first")
    wanted = sorted((kind for kind in part.get("mods", {}).get("want", ()) if kind in kinds),
                    key=lambda kind: kind != first)
    mods = [Chip(data_text(kinds[kind], language), color=SAND if kind == first else "", bold=kind == first)
            for kind in wanted]
    mods += [Chip(data_text(kinds[kind], language), strike=True) for kind in part.get("mods", {}).get("avoid", ())
             if kind in kinds]
    return {"tier": part["tier"], "name": text("waystone_name", language, tier=part["tier"]), "head": head,
            "label": text("wanted", language), "note": own or text("wanted_note", language), "mods": mods,
            "buttons": [(text("trade", language), "waystone:trade", False),
                        (text("copy", language), "waystone:copy", False)],
            "hint": data_text(part.get("hint"), language), "status": None}


def _kind_of(kinds, mod):
    return next((key for key, value in kinds.items() if mod in value.get("tablet_mods", ())), None)


def mod_facts(book, part, mod, language):
    """(short name, its range such as "10–20 %", the whole line) of a tablet modifier of a Tablets pillar."""
    line = mod_lines(mod, language, book.tablets)[0]
    kinds = book.rules.get("stat_kinds", {})
    kind = _kind_of(kinds, mod)
    name = _labels(part, language).get(mod) or (data_text(kinds[kind], language) if kind
                                                else short_name(mod, language, book.tablets))
    found = re.search(r"\(([\d.,]+)[-–—]([\d.,]+)\)\s*(%?)", line)
    value = f"{found[1]}–{found[2]}{' %' if found[3] and language != 'en' else found[3]}" if found else ""
    return name, value, line


def level_trade(part, index, level, tablets=None):
    """GGG's trade query for a slot's tablets at the price level: the tier's (budget_trade: the required modifier,
    the tier's bonus modifiers besides, level_bonus), else the slot's own query (tablet_trade)."""
    tablets = tablets or load_tablets()
    budgets = tablet_budgets(part, tablets)
    own = budgets[index] if index < len(budgets) else {}
    if own:
        body = budget_trade(part, index, level_bonus(part, index, level, tablets), tablets)
        if body is not None:
            return body
    return tablet_trade(part, index, tablets)


def mechanic_art(mechanic):
    """The picture of a mechanic for its chip: the league's, the Irradiated node's; "" without one."""
    return IRRADIATED_ART if mechanic == "irradiated" else TREE_ART.get(mechanic, "") if mechanic else ""


def bonus_title(count, language, tablets=None):
    """The heading above the bonus modifiers: how many of them the level's search asks for (bonus_count)."""
    if (tablets or {}).get("unpriced"):
        return text("bonus_room", language, count=count)
    return text("bonus_some", language, count=count) if count else text("bonus_none", language)


BONUS_ROOM = 2  # bonus modifiers a tablet has room for beside the required one (the "high" level's)


def bonus_count(part, prices, level, tablets=None):
    """How many bonus modifiers the level's searches ask for as the texts write it: "1", or "1–2" where the farm's
    tablets differ (each kind has tiers of its own); "" for none. Without trade there are no levels: as many as a
    tablet has room for beside the required one."""
    if (tablets or {}).get("unpriced"):
        most = max((len(more) for _base, _count, _mods, more in tablet_mods(part)), default=0)
        return str(min(BONUS_ROOM, most)) if most else ""
    found = sorted({level_bonus(part, index, level, tablets) for index, slot in enumerate(prices["slots"])
                    if slot["budgets"]})
    if not found or not found[-1]:
        return ""
    return str(found[0]) if found[0] == found[-1] else f"{found[0]}–{found[-1]}"


def need_text(bonus, language):
    """What a tier asks of a tablet: "nur Pflicht-Mod", "Pflicht + 2 Bonus", "Pflicht + 1–2 Bonus"."""
    return text("need_some", language, count=bonus) if bonus else text("need_none", language)


def price_chip_labels(each, count, uses, language, tablets=None):
    """[(label, muted)] of a kind's price: one tablet, all of the kind, and what that makes per map (a tablet lasts
    `uses` maps), the same in the planner and on the Farm card."""
    if each is None:
        return []
    out = [(text("market_each", language, value=price_label(each, tablets, language)), False)]
    if count > 1:
        out.append((text("map_sum", language, count=count, each=price_label(each, tablets, language),
                         total=price_label(each * count, tablets, language)), True))
    out.append((text("per_use", language, value=price_label(each * count / max(1, uses), tablets, language)), True))
    return out


def level_rows(part, levels, level, language, prices, tablets=None):
    """[(level, name, price of all the tablets, chosen, what it asks of a tablet)] of the price levels the tablets
    have: the planner's level fields and the Farm card's budgets show the same."""
    priced = any(slot["budgets"] for slot in prices["slots"])
    rows = []
    for step in levels:
        total = prices["total"].get(step)
        need = need_text(bonus_count(part, prices, step, tablets), language) if priced else ""
        rows.append((step, text(f"level_{step}", language), price_label(total, tablets, language) if total else "",
                     step == level, need))
    return rows


def tablet_view(book, entry, language, level=None, craftable=False):
    """The Tablets of a strategy at a price level (price_levels; None: the strategy's own): a group per slot of
    the pillar with its tiles, the modifiers (must: required; on: the bonus ones the level's Trade search asks for;
    off: the others), the price of one tablet at the level, of all of its kind and per map, and Trade; on Low, where
    crafting may come cheaper (craft_offer), a plain tablet's price and "Selbst craften" (craftable: the planner can
    open the Farm tab's crafting); the levels with what all the tablets cost, what each asks of a tablet and the
    market's day; the footer with what every normal tablet adds where there are several kinds; the facts with the
    league node behind them."""
    part = entry["pillars"]["tablets"]
    tablets, kinds = book.tablets, book.rules.get("stat_kinds", {})
    mechanic = pillar_mechanic(entry, "tablets")
    labels = _labels(part, language)
    slots = part.get("slots", ())
    single = len(slots) == 1
    levels, _start = price_levels(entry, tablets)
    level = chosen_level(entry, level, tablets)
    prices = tablet_prices(part, level, tablets)
    groups = []
    for index, (slot, (base, count, mods, extra), price) in enumerate(zip(slots, tablet_mods(part), prices["slots"])):
        unique = base.startswith(UNIQUE_PREFIX)
        own = price["budgets"]
        searched = level_bonus(part, index, level, tablets) if own else 0
        real = slot.get("tablet") or base
        art = UNIQUE_TABLETS if unique else tablet_art(real, tablets) if real in tablets["bases"] else TABLET_GENERIC
        name = text("any_tablet", language) if base == ANY_TABLET else slot_name(slot, language, tablets)
        lines = [(line, "must") for line in (slot.get("lines") or {}).get(game_language(language), ())]
        lines += [(mod_lines(mod, language, tablets)[0], "must") for mod in mods]
        bonus = [mod for mod in extra if mod in tablets["mods"] and mod not in mods]
        if single:
            lines += [(mod_lines(mod, language, tablets)[0], "on" if searched else "off") for mod in bonus]
        chips = [Chip(label, muted=muted)
                 for label, muted in price_chip_labels(price["each"], count, prices["uses"], language, tablets)]
        plain = craft_offer(part, index, tablets) if own and slot_level(own, level) == "low" else None
        if plain is not None:
            chips.append(Chip(text("craft_base", language, value=price_label(plain, tablets, language)), muted=True))
        actions = []
        if level_trade(part, index, level, tablets) is not None:
            actions.append((text("trade", language), f"tablet:trade:{index}", False))
        if not unique and tablet_search(part, index, language, tablets) is not None and (single or count > 1):
            actions.append((text("copy", language), f"tablet:copy:{index}", False))
        if plain is not None and craftable:
            actions.append((text("craft", language), f"tablet:craft:{index}", False))
        note = bonus_title(searched, language, tablets)
        kind_mechanic = real if real in MECHANIC_COLORS else "" if base == ANY_TABLET else mechanic
        groups.append({"count": count, "art": art, "name": (f"{count}× " if count > 1 else "") + name,
                       "mechanic": kind_mechanic, "mechanic_art": mechanic_art(kind_mechanic),
                       "mods": lines, "chips": chips, "buttons": actions,
                       "bonus_note": note if own and bonus and single else ""})
    footer = []
    extra = list(dict.fromkeys(mod for _base, _count, _mods, more in tablet_mods(part) for mod in more))
    if extra and not single:
        footer.append(Chip(text("extra_each", language), muted=True))
        for mod in extra:
            kind = _kind_of(kinds, mod)
            footer.append(Chip(labels.get(mod) or (data_text(kinds[kind], language) if kind else
                                                   short_name(mod, language, tablets))))
        if levels:
            searched = bonus_count(part, prices, level, tablets)
            footer.append(Chip(bonus_title(searched, language, tablets), muted=True))
    day = day_label(checked_day(tablets, part), language)
    if footer and not levels and day:
        footer.append(NEWLINE)
    if not levels and day:
        footer.append(Chip(text("market_day", language, date=day), muted=True))
    shown = level_rows(part, levels, level, language, prices, tablets)
    return {"groups": groups, "footer": footer, "mechanic": mechanic, "level": level, "levels": shown,
            "level_head": " · ".join(filter(None, (
                text("level", language, count=prices["count"], uses=prices["uses"]),
                text("unique_besides", language, count=prices["uniques"]) if prices["uniques"] else ""))),
            "day": text("market_day", language, date=day) if day else "",
            "facts": _facts_view(book, part, language), "status": None}


def _facts_view(book, part, language):
    """The facts behind the Tablets: the league node behind them (its picture, name and tree), the lead
    and the values as chips; None without facts."""
    facts = part.get("facts")
    if not facts:
        return None
    head = None
    node = str(facts.get("node", ""))
    if node in book.tree.nodes:
        data = book.tree.nodes[node]
        tree = book.tree.tree_of(node)
        head = {"art": f"atlas/tree/{data['icon']}" if "icon" in data else "", "name": book.tree.name(node, language),
                "where": text("atlas_tree", language) if tree == MAIN_TREE else
                text("league_tree", language, tree=book.tree.tree_name(tree, language))}
    chips = [Chip(data_text(fact, language), mechanic=fact.get("mechanic", "")) for fact in facts.get("chips", ())]
    return {"head": head, "lead": data_text(facts["lead"], language) if facts.get("lead") else "", "chips": chips}


def _region_short(region, language):
    from poe2_map_advice import region_label
    name = region_label(region, language)
    for tail in ("-Stadt", " City"):
        if name.endswith(tail):
            return name[:-len(tail)]
    return name


LAYOUT_SHORT = {"narrow": ("eng", "eng", "narrow"), "some-narrow": ("teils eng", "teils eng", "partly narrow"),
                "very-narrow": ("sehr eng", "sehr eng", "very narrow"), "narrow-long": ("lang, schmal", "lang, schmal",
                                                                                       "long, narrow"),
                "cramped": ("eng", "eng", "cramped"), "awkward": ("verwinkelt", "verwinkelt", "awkward"),
                "long": ("lang", "lang", "long"), "ledges": ("Kanten", "Kanten", "ledges"),
                "hallways": ("Gänge", "Gänge", "hallways"), "chokepoints": ("Engstellen", "Engstellen", "chokepoints")}
LAYOUT_WARN = {"some-narrow", "narrow-long", "long", "ledges", "awkward"}
RATING_MOOD = {"outstanding": "top", "very-good": "good", "good": "good", "mid": "warn", "bad": "bad"}
RATING_SHORT = {"very-good": ("sehr gut", "sehr gut", "very good"), "good": ("gut", "gut", "good"),
                "mid": ("mittel", "mittel", "middling"), "bad": ("schlecht", "schlecht", "bad")}


def region_of(entry, language):
    """The one region of the Atlas a strategy is played in ("Vaal-Stadt"), "" without one."""
    from poe2_map_advice import region_label
    part = entry["pillars"]["location"]
    return region_label(part["value"], language) if part.get("kind") == "biome" and \
        isinstance(part.get("value"), str) else ""


def location_view(book, entry, language, limit=8, clickable=False):
    """The maps of a strategy: the maps of poe2_farming_strategies.location_maps with their pits and a chip."""
    part = entry["pillars"]["location"]
    kind = part.get("kind", "any")
    league = entry.get("league", "")
    name = book.tree.tree_name(league, language) if league in book.tree.trees else ""
    rows, source = location_maps(entry, limit=limit)
    patch = source.get("patch", "")
    info = ""
    if kind == "city":
        chips = [Chip(text("city", language), mechanic="city", art=FORTRESS_ART, circle=True),
                 Chip(text("fourth_slot", language))]
        note = text("source_city", language, mechanic=name, patch=patch) if patch else text("source_maps", language)
    else:
        region = region_of(entry, language)
        label = data_text(part.get("value"), language) if isinstance(part.get("value"), dict) else region or text(
            kind if kind in TEXT else "any", language)
        chips = [Chip(label, mechanic="city" if region else "", art=WAYSTONE_ART)]
        if any(row["value"] for row in rows):
            info = text("most_pits", language, mechanic=name)
        note = text("source_pits", language, patch=patch) if patch else text("source_maps", language)
    shown = []
    for row in rows:
        # How good the map is for the farm, as the chip's colour: top, good, tight in places, tight.
        mood = ("" if row["region"] else ("warn" if row["layout"] in LAYOUT_WARN else "bad")
                if row["layout"] in LAYOUT_SHORT else RATING_MOOD.get(row["rating"], ""))
        if row["region"] and kind != "city":
            tag = None  # one region for all of them: the chip above says it
        elif row["region"]:
            tag = Chip(_region_short(row["region"], language), mechanic="city")
        elif row["layout"] in LAYOUT_SHORT:
            tag = Chip(display_label(LAYOUT_SHORT[row["layout"]], language))
        elif row["rating"] == "outstanding":
            tag = Chip(text("top", language), mechanic=league)
        elif row["rating"] in RATING_SHORT:
            tag = Chip(display_label(RATING_SHORT[row["rating"]], language))
        else:
            tag = None
        shown.append({"key": row["map"], "name": map_title(row["map"], language) or row["map"],
                      "value": row["value"], "value_label": text("pits", language, count=row["value"])
                      if row["value"] else "–", "tag": tag, "mood": mood if tag else ""})
    return {"chips": chips, "info": info, "note": note, "rows": shown, "mechanic": league, "clickable": clickable,
            "buttons": [(text("map_tips", language), "maps:tips", False)] if clickable else [], "status": None}
