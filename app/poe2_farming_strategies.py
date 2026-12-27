"""Farming strategies for the Atlas planner: a goal and six pillars with a status each (Fabi, 20.12.2026).

A strategy says what one farms (the goal) and what the setup is: Atlas tree, league tree, Atlas master, Waystone,
Tablets and location. Every strategy and every pillar carries a status: "generisch" (derived from the general game
rules), "community" (a player source such as Steve's cheat sheet), "fabi-erklaert" or "fabi-geprueft". A pillar can
mark single fields apart in "field_status", for example a master taken from a source with choices we suggested.

Data, all without code changes to extend (Doku/FARMING_STRATEGIEN.md describes the format):
  app/poe2_farming_strategies.json   the strategies
  app/poe2_farming_rules.json        what the stats do for loot, with sources, and the stat kinds of Waystone mods
  app/poe2_atlas_masters.json        the three masters and their twelve choices from the client
                                     (tools/import_atlas_masters.py)
  app/poe2_atlas_master_grid.json    each master's grid as the game shows it and the colour of a chosen choice, by
                                     hand from Fabi's screenshots (the client names only the row of a choice)
References point at the Atlas tree (node and option ids), the Tablets (base keys and mod ids), the masters (option
ids), the goals of poe2_atlas_tree and the rules. validate() lists every reference that does not resolve.

No Tk here: the planner, the HUD and the tests share these functions.
"""

from __future__ import annotations

import json
from pathlib import Path

APP = Path(__file__).resolve().parent
STRATEGIES_PATH = APP / "poe2_farming_strategies.json"
RULES_PATH = APP / "poe2_farming_rules.json"
MASTERS_PATH = APP / "poe2_atlas_masters.json"
GRID_PATH = APP / "poe2_atlas_master_grid.json"

PILLARS = ("atlas_tree", "league_tree", "master", "waystone", "tablets", "location")
STATUSES = ("generisch", "community", "fabi-erklaert", "fabi-geprueft")
BUDGETS = ("low", "mid", "high")
LOCATION_KINDS = ("any", "city", "biome", "map")
IRRADIATED = ("no", "preferred", "required", "tablet")
WAYSTONE_TIERS = range(1, 17)
# Tablet slot bases besides the keys of poe2_tablets.json: any Tablet, or a unique one by its English name.
ANY_TABLET = "any"
UNIQUE_PREFIX = "unique:"
# A normal tablet's budgets (Fabi, 21.12.2026): low is the cheapest with a required modifier, mid adds at least one
# bonus modifier, high at least two. Their market values stand in poe2_tablets.json ("market", "budgets"), read by
# tools/tafel_marktwerte.py --budgets with the same queries the Farm tab's Trade button opens (budget_trade), and
# every day by the Runbook itself (poe2_tablet_market). BUDGET_BONUS holds while the market says nothing more.
BUDGET_BONUS = (("low", 0), ("mid", 1), ("high", 2))
BUDGET_LEVELS = tuple(level for level, _bonus in BUDGET_BONUS)
# Tiers that differ (Fabi, 22.12.2026: "wegen 3c Unterschied brauch ich kein eigenes Tier … für Mittel sollte dann bei
# so geringen Unterschieden direkt auf 2 Boni hochgestuft werden und bei Hoch dann auf 3+ … aber Low immer so günstig
# wie möglich"): the market reading prices a tablet with at least 0 to 3 bonus modifiers (a tablet carries at most
# four modifiers, both rare-crafting passives allocated: the required one and three bonus ones). Low is always the
# required modifier alone, the broadest and so the cheapest search. A tier's price is what the slot's tablets cost
# bought from the cheapest instant buyouts (tier_value: three tablets, the three cheapest; on 22.12.2026 they were
# 1 Chaos, 3 Chaos and 60 Ex while the median of the ten cheapest stood at 100 Ex): an instant buyout is no bait, its
# price is real. Mid takes the fewest bonus modifiers whose price lies clearly above Low, High the fewest above Mid;
# "clearly" is TIER_STEP and TIER_MIN_CHAOS together. A quarter: the ten cheapest listings of one search spread about
# that much within a day (22.12.2026: one bonus modifier 88 Ex at the floor, 110 at the median; Low and one bonus 66
# and 78 on 21.12., 100 and 110 on 22.12.), so a smaller step buys practically the same tablets. One Chaos Orb per
# tablet at least, so cheap tablets make no tiers of crumbs. Nobody sold an Abyss tablet with three bonus modifiers
# on 22.12.2026 (they are all prefixes): a tier the market does not sell is left out.
BONUS_STEPS = (0, 1, 2, 3)
TIER_STEP = 1.25
TIER_MIN_CHAOS = 1.0
# The uses left, as GGG's trade lists them per kind of tablet. A tablet lasts ten maps and what the Runbook says it
# costs per map counts on them, so its searches ask for tablets still (nearly) fresh: without that the cheapest of a
# kind are used up ones (22.12.2026: a plain Delirium tablet 10 Ex, a fresh one from 140). Never on a unique one: it
# has at most five.
TABLET_USES = 9
USES_STATS = {"breach": "implicit.stat_2219129443", "delirium": "implicit.stat_3879011313",
              "ritual": "implicit.stat_3166002380", "expedition": "implicit.stat_1714888636",
              "abyss": "implicit.stat_2369421690", "temple": "implicit.stat_3035440454",
              "irradiated": "implicit.stat_4041853756", "overseer": "implicit.stat_3376302538"}
# Crafting instead of buying (Fabi, 22.12.2026: "oder z.b. einen Link für Tablets craften anbietet"): offered on Low
# once one tablet with the required modifier costs half a plain one of its kind more or dearer: then a Transmutation
# and an Augmentation on a plain tablet can bring the modifier for less (the Farm tab's "Tafeln craften" has the steps).
CRAFT_FACTOR = 1.5
# The mechanics a chip can be coloured by (poe2_atlas_looks.MECHANIC_COLORS): a pillar's "mechanic", a fact chip's.
MECHANICS = ("atlas", "breach", "delirium", "ritual", "expedition", "abyss", "temple", "irradiated", "exile", "city",
             "doryani", "hilda", "jado")
# The Atlas regions of the city maps in the map lexicon's English names.
CITY_REGIONS = ("Faridun City", "Ezomyte City", "Vaal City")
# A list's rating of a map for a mechanic, best first (shared-data/map-content.v1.json, density).
RATING_ORDER = ("outstanding", "very-good", "good", "mid", "bad")


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_strategies(path=STRATEGIES_PATH):
    data = _read(path)
    if not isinstance(data.get("strategies"), list):
        raise ValueError("invalid_strategies")
    return data


def load_rules(path=RULES_PATH):
    return _read(path)


def load_masters(path=MASTERS_PATH):
    return _read(path)


def load_grid(path=GRID_PATH):
    return _read(path)


def master_entry(masters, master):
    return next((entry for entry in masters["masters"] if entry["id"] == master), None)


def master_grid(masters, grid, master):
    """A master's choices in rows as the game shows them, top row first, each row from the left. Without the master
    in the grid file the client's order: by row, in each row by the keystone's number."""
    entry = master_entry(masters, master)
    if entry is None:
        return []
    options = {option["id"]: option for option in entry["options"]}
    rows = ((grid or {}).get("masters", {}).get(master) or {}).get("rows")
    if not rows or sorted(ident for row in rows for ident in row) != sorted(options):
        by_row = {}
        for option in entry["options"]:
            by_row.setdefault(option["row"], []).append(option["id"])
        rows = [by_row[row] for row in sorted(by_row)]
    return [[options[ident] for ident in row] for row in rows]


def grid_position(masters, grid, option):
    """(row, column) of a choice in its master's grid, both from 1; None for an unknown choice."""
    owner = master_options(masters).get(option)
    if owner is None:
        return None
    for row, entries in enumerate(master_grid(masters, grid, owner[0]), 1):
        for column, entry in enumerate(entries, 1):
            if entry["id"] == option:
                return row, column
    return None


def master_color(grid, master, fallback="#b9a482"):
    """The colour a chosen choice of the master glows in, as in the game."""
    return ((grid or {}).get("masters", {}).get(master) or {}).get("color") or fallback


def validate_grid(grid, masters):
    """Every master of the grid file in readable lines that do not fit the client's masters; [] when it is fine."""
    problems = []
    known = {entry["id"]: entry for entry in masters["masters"]}
    per_row = masters.get("rules", {}).get("per_row", 3)
    for master in known:
        if master not in grid.get("masters", {}):
            problems.append(f"{master}: fehlt im Raster")
    for master, part in grid.get("masters", {}).items():
        entry = known.get(master)
        if entry is None:
            problems.append(f"{master}: Meister unbekannt")
            continue
        color = part.get("color", "")
        if not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
            problems.append(f"{master}: Farbe {color!r} ist kein #rrggbb")
        rows = part.get("rows", [])
        if len(rows) != masters.get("rules", {}).get("rows", 4):
            problems.append(f"{master}: {len(rows)} Reihen")
        options = {option["id"]: option["row"] for option in entry["options"]}
        seen = []
        for number, row in enumerate(rows, 1):
            if len(row) != per_row:
                problems.append(f"{master}: Reihe {number} hat {len(row)} Wahlen")
            for ident in row:
                seen.append(ident)
                if ident not in options:
                    problems.append(f"{master}: Wahl {ident} unbekannt")
                elif options[ident] != number:
                    problems.append(f"{master}: {ident} steht im Client in Reihe {options[ident]}, nicht {number}")
        if sorted(seen) != sorted(options):
            problems.append(f"{master}: nicht jede Wahl genau einmal")
    return problems


def game_language(language):
    """Game names (masters, Tablets, nodes) in the language's client: German for de, English for hybrid and en."""
    return "de" if language == "de" else "en"


def text(entry, language):
    """A {de, hybrid, en} text in the Runbook language; hybrid falls back to German, anything to English."""
    if not isinstance(entry, dict):
        return entry or ""
    if language == "hybrid":
        return entry.get("hybrid") or entry.get("de") or entry.get("en", "")
    return entry.get(language) or entry.get("en", "")


def strategy(data, ident):
    return next((entry for entry in data["strategies"] if entry["id"] == ident), None)


def master_options(masters):
    """Choice id -> (master id, choice entry)."""
    return {option["id"]: (master["id"], option) for master in masters["masters"] for option in master["options"]}


def status(entry, pillar=None, field=None):
    """The status of a strategy, one of its pillars or a field of a pillar: the closest one that is set."""
    if pillar is None:
        return entry["status"]
    part = entry["pillars"][pillar]
    if field is not None and field in part.get("field_status", {}):
        return part["field_status"][field]
    return part.get("status") or entry["status"]


def slot_name(slot, language, tablets=None):
    """The name of a Tablet slot of a strategy: a unique one by its own name, any as "?", else the base."""
    base = slot["base"]
    if base.startswith(UNIQUE_PREFIX):
        return text(slot.get("name"), game_language(language)) or base[len(UNIQUE_PREFIX):]
    if base == ANY_TABLET:
        return "?"
    if tablets is None:
        from poe2_tablets import load_tablets
        tablets = load_tablets()
    return tablets["bases"][base][game_language(language)]


def tablet_mods(part):
    """(base, count, mods, extra) per slot; mods and extra of the pillar apply to every normal slot as well."""
    shared, shared_extra = part.get("mods", []), part.get("extra", [])
    out = []
    for slot in part.get("slots", []):
        base = slot["base"]
        normal = not base.startswith(UNIQUE_PREFIX)
        mods = list(slot.get("mods", [])) + (shared if normal else [])
        extra = list(slot.get("extra", [])) + (shared_extra if normal else [])
        out.append((base, slot.get("count", 1), list(dict.fromkeys(mods)), list(dict.fromkeys(extra))))
    return out


def setup(entry, language, masters=None, tree=None, tablets=None, rules=None):
    """What the planner shows per pillar: [(pillar, status, [short lines])], in the order of PILLARS."""
    masters = masters or load_masters()
    options = master_options(masters)
    if tree is None:
        from poe2_atlas_tree import load_tree
        tree = load_tree()
    if tablets is None:
        from poe2_tablets import load_tablets
        tablets = load_tablets()
    rules = rules or load_rules()
    game = game_language(language)
    out = []
    for pillar in PILLARS:
        part = entry["pillars"][pillar]
        lines = []
        if pillar in ("atlas_tree", "league_tree"):
            for ident in part.get("nodes", []):
                lines.append(tree.name(ident, language))
            for ident, option in part.get("choices", {}).items():
                chosen = tree.option_text(ident, option, language) if option else "?"
                lines.append(f"{tree.name(ident, language)}: {chosen}")
        elif pillar == "master":
            master = next(m for m in masters["masters"] if m["id"] == part["master"])
            lines.append(master["name"][game])
            lines.extend(options[ident][1]["name"][game] for ident in part.get("options", []))
        elif pillar == "waystone":
            kinds = rules.get("stat_kinds", {})
            lines.append(f"T{part['tier']}")
            lines.extend(text(kinds[kind], language) for kind in part.get("mods", {}).get("want", []))
        elif pillar == "tablets":
            for slot in part.get("slots", []):
                lines.append(f"{slot.get('count', 1)}× {slot_name(slot, language, tablets)}")
        elif pillar == "location":
            lines.append(part["kind"])
        out.append((pillar, status(entry, pillar), lines))
    return out


# What the planner's columns show beside the pillars (layout B, 20.12.2026) ------------------------------------------

def pillar_mechanic(entry, pillar):
    """The mechanic a pillar's chips take their colour from: its own "mechanic", else the league tree's tree, the
    master's own colour, the city maps for a city location; "" for none."""
    part = entry["pillars"][pillar]
    if part.get("mechanic"):
        return part["mechanic"]
    if pillar == "league_tree":
        return part.get("tree", "")
    if pillar == "master":
        return str(part.get("master", "")).lower()
    if pillar == "location" and part.get("kind") == "city":
        return "city"
    return ""


def node_note(part, ident, language):
    """The pillar's sentence on why a node of its tree counts for the farm ("node_notes"); "" for none."""
    return text(part.get("node_notes", {}).get(ident), language)


def tablet_costs(part, tablets=None):
    """[(base, count, value)] per slot of a Tablets pillar: what one such tablet costs on the market in Exalted Orbs,
    from the same values as the Map Device strip (poe2_tablets): the cheapest tablets with one of its mods, else the
    plain base; None where the market knows nothing (a unique). The pillar's own "price" is only its upper limit."""
    from poe2_tablets import base_value, load_tablets, market_value
    tablets = tablets or load_tablets()
    out = []
    for base, count, mods, _extra in tablet_mods(part):
        if base.startswith(UNIQUE_PREFIX):
            out.append((base, count, None))
            continue
        values = [value for mod in mods if (value := market_value(mod, tablets)) is not None]
        value = min(values) if values else (base_value(base, tablets) if base in tablets["bases"] else None)
        out.append((base, count, value))
    return out


def market_checked(tablets=None):
    """The day the tablets' market values were read (YYYY-MM-DD), or ""."""
    from poe2_tablets import load_tablets
    return str((tablets or load_tablets()).get("market", {}).get("checked", ""))


def location_maps(entry, content=None, limit=None):
    """(rows, source) of the Location pillar: the maps that suit the strategy, best first. Any map: the league's list
    of the map data (for Abyss the pits per map); city maps: the maps of the three city regions of the map lexicon,
    those with the most of the league's content first; a biome: the maps of that region; a map: that one. Rows are
    {"map", "value", "rating", "layout", "region"}; source is the list's {"patch", "date"} or {}. Maps that only play
    as another one (playsAs) are left out."""
    from poe2_map_advice import _lexicon, load_content, map_regions
    content = content if content is not None else load_content()
    part = entry["pillars"]["location"]
    found = content.get("density", {}).get(entry.get("league"), {}) or {}
    listed = found.get("maps", {})
    lexicon = _lexicon()

    def playable(map_id):
        record = lexicon.get(map_id)
        return record is not None and record.get("kind", "map") == "map" and not record.get("playsAs")

    def row(map_id, region=""):
        known = listed.get(map_id, {})
        return {"map": map_id, "value": known.get("pits"), "rating": known.get("rating", ""),
                "layout": known.get("layout", ""), "region": region}

    kind, value = part.get("kind", "any"), part.get("value")
    if kind == "map" and isinstance(value, str):
        rows = [row(value)] if playable(value) else []
    elif kind in ("city", "biome"):
        regions = CITY_REGIONS if kind == "city" else ((value,) if isinstance(value, str) else ())
        rows = []
        for map_id in lexicon:
            hit = next((region for region in map_regions(map_id) if region in regions), None)
            if hit and playable(map_id):
                rows.append(row(map_id, hit))
        rows.sort(key=lambda item: (-(item["value"] or 0), item["map"]))
    else:
        rows = [row(map_id) for map_id in listed if playable(map_id)]
        order = {rating: index for index, rating in enumerate(RATING_ORDER)}
        rows.sort(key=lambda item: (order.get(item["rating"], len(order)), -(item["value"] or 0)))
    return (rows[:limit] if limit else rows), dict(found.get("source", {}))


def waystone_trade(part, rules=None):
    """GGG's trade query for the Waystone pillar, cheapest first: waystones of its tier with each wanted value on top
    of the Waystone (the stat kinds' "trade", GGG's map filters), at least one prefix or suffix of each.

    In 1.0 these values are no modifiers of their own: every prefix and suffix of a Waystone grants Waystone drop
    chance and one of Monster Effectiveness, Item Rarity, Monster Rarity or Pack Size (client 1.0.0.5.2, the mods'
    "..._from_map" stats); the Waystone sums them up on top (Fabi, 22.12.2026). The stash search (waystone_search)
    still takes the lower tier_min, the Waystones one has already."""
    kinds = (rules or load_rules()).get("stat_kinds", {})
    values = {"map_tier": {"min": part["tier"]}}
    for kind in part.get("mods", {}).get("want", ()):
        if kinds.get(kind, {}).get("trade"):
            values[kinds[kind]["trade"]] = {"min": 1}
    filters = {"type_filters": {"filters": {"category": {"option": "map.waystone"}}},
               "map_filters": {"filters": values}}
    return {"query": {"status": {"option": "securable"}, "filters": filters}, "sort": {"price": "asc"}}


def waystone_search(part, language, rules=None):
    """The stash search for the Waystone pillar in the client's language, the same for the planner's "Suche kopieren"
    and the HUD's Farm card: its tiers from tier_min on and every wanted stat that the stash search knows (the stat
    kinds' "stash" bound of poe2_regex). The game's search: terms apart by a space must all match; wanted stats each a
    term of their own, as the search generator's "all" mode. Within poe2_regex.LIMIT: the last wanted stats give way
    first.

    What the farm avoids stays advice, as in waystone_trade: a third of a Waystone's modifiers give Pack Size, so
    "!pack size:" left one in twenty of the Waystones with six modifiers (25.12.2026)."""
    from poe2_regex import BOUNDS, LIMIT, fresh, query_length, search_query
    rules = rules or load_rules()
    client = game_language(language)
    profile = fresh("Waystones")
    least = part.get("tier_min", part["tier"])  # None: any tier (poe2_goal_tips)
    if least:
        profile["bounds"] = {"tier": (str(least), "")}
    query = search_query(profile, client)
    bounds = {bound.key: bound for bound in BOUNDS["Waystones"]}
    kinds = rules.get("stat_kinds", {})

    wanted = []
    for kind in part.get("mods", {}).get("want", ()):
        bound = bounds.get(kinds.get(kind, {}).get("stash"))
        if bound is not None:
            pattern = bound.pattern_de if client == "de" else bound.pattern_en
            # Up to the colon of the Waystone's line: German "Wegsteine" alone is every Waystone's item class,
            # "Wegsteine:" its drop chance (Fabi's night run, 21.12.2026).
            wanted.append(f'"{pattern.rsplit(" ", 1)[0]}"')
    wanted = list(dict.fromkeys(wanted))
    while wanted and query_length(" ".join((query, *wanted))) > LIMIT:
        wanted.pop()
    return " ".join((query, *wanted))


def tablet_trade(part, index, tablets=None):
    """GGG's trade query for a slot of a Tablets pillar: a unique one by its name, a base with at least one of the
    slot's mods (the pillar's own included); None for any tablet."""
    from poe2_tablets import Slot, load_tablets, trade_payload
    tablets = tablets or load_tablets()
    slot = part["slots"][index]
    base, _count, mods, _extra = tablet_mods(part)[index]
    if base.startswith(UNIQUE_PREFIX):
        query = {"status": {"option": "securable"}, "name": base[len(UNIQUE_PREFIX):]}
        if slot.get("tablet") in tablets["bases"]:
            query["type"] = tablets["bases"][slot["tablet"]]["en"]
        return {"query": query, "sort": {"price": "asc"}}
    if base not in tablets["bases"]:
        return None
    return trade_payload(Slot(index + 1, base, tuple(mods)), tablets)


def _stat_ids(mods, tablets):
    """The trade stat ids of the modifiers, their alternative ids included."""
    return list(dict.fromkeys(ident for mod in mods if mod in tablets["mods"]
                              for ident in (tablets["mods"][mod]["trade"], *tablets["mods"][mod].get("alt", ()))))


def uses_group(base):
    """The stat group of a trade query that asks for a tablet still fresh (TABLET_USES): the base's own count of uses,
    for any tablet that of one of the bases."""
    filters = [{"id": ident, "value": {"min": TABLET_USES}} for kind, ident in USES_STATS.items()
               if base in (kind, ANY_TABLET)]
    return {"type": "count", "value": {"min": 1}, "filters": filters} if len(filters) > 1 else \
        {"type": "and", "filters": filters}


def budget_trade(part, index, bonus=0, tablets=None):
    """GGG's trade query for a slot of a Tablets pillar in a budget: the slot's query (tablet_trade; any tablet by one
    of its required modifiers) with at least `bonus` of its bonus modifiers besides, still fresh (uses_group),
    cheapest first. None for any tablet without modifiers; a unique has no budgets, its query is its name."""
    import copy
    from poe2_tablets import load_tablets
    tablets = tablets or load_tablets()
    base, _count, mods, extra = tablet_mods(part)[index]
    payload = tablet_trade(part, index, tablets)
    if payload is None:
        ids = _stat_ids(mods, tablets)
        if not ids:
            return None
        payload = {"query": {"status": {"option": "securable"}, "stats": [
            {"type": "count", "value": {"min": 1}, "filters": [{"id": ident} for ident in ids]}]},
            "sort": {"price": "asc"}}
    if base.startswith(UNIQUE_PREFIX):
        return payload
    payload = copy.deepcopy(payload)
    groups = payload["query"].setdefault("stats", [])
    if bonus:
        ids = _stat_ids([mod for mod in extra if mod not in mods], tablets)
        if len(ids) < bonus:
            return None
        groups.append({"type": "count", "value": {"min": bonus}, "filters": [{"id": ident} for ident in ids]})
    groups.append(uses_group(base))
    return payload


def bonus_fits(part, index, bonus, tablets=None):
    """Whether a Tablet can have one of the slot's required modifiers and `bonus` of the others: it has two prefixes and
    two suffixes. A search for more found nothing, day after day (25.12.2026)."""
    from poe2_tablets import load_tablets
    known = (tablets or load_tablets())["mods"]
    _base, _count, mods, extra = tablet_mods(part)[index]
    others = [known[mod]["side"] for mod in extra if mod in known and mod not in mods]
    return any(sum(min(others.count(side), 2 - (side == own)) for side in ("prefix", "suffix")) >= bonus
               for own in {known[mod]["side"] for mod in mods if mod in known} or {""})


def _worn_key(part, index, bonus):
    """The key of a slot's budget value read before the searches asked for fresh tablets."""
    base, _count, mods, extra = tablet_mods(part)[index]
    return "|".join((base, "+".join(sorted(mods)), "+".join(sorted(extra)), str(bonus)))


def budget_key(part, index, bonus):
    """The key of a slot's budget value in poe2_tablets.json: base, required and bonus modifiers, bonus count and the
    uses the search asks for."""
    return f"{_worn_key(part, index, bonus)}|u{TABLET_USES}"


def budget_values(part, index, tablets):
    """{bonus: summary} of a slot's searches (BONUS_STEPS): those for fresh tablets once every step the shipped file
    holds from before was read, until then those (a little too cheap: used tablets among them). Never both, as a step
    of used tablets would lie below one of fresh ones, and never half a slot: the day's reading takes minutes."""
    stored = tablets.get("market", {}).get("budgets", {}).get("values", {})
    fresh, worn = ({bonus: stored[ident] for bonus in BONUS_STEPS if (ident := key(part, index, bonus)) in stored}
                   for key in (budget_key, _worn_key))
    return fresh if set(worn) <= set(fresh) else worn


def base_key(base):
    """The key of a plain fresh tablet's value among the budgets' values (the day's reading prices it beside them)."""
    return f"base|{base}|normal|u{TABLET_USES}"


def base_trade(base, tablets=None):
    """GGG's trade query for a plain tablet to craft on, cheapest first: normal, as a Transmutation needs it, and
    still fresh (uses_group)."""
    from poe2_tablets import load_tablets
    tablets = tablets or load_tablets()
    if base not in tablets["bases"]:
        return None
    return {"query": {"status": {"option": "securable"}, "type": tablets["bases"][base]["en"],
                      "stats": [uses_group(base)],
                      "filters": {"type_filters": {"filters": {"category": {"option": "map.tablet"},
                                                               "rarity": {"option": "normal"}}}}},
            "sort": {"price": "asc"}}


def tier_value(found, count=1):
    """One tablet's value in Exalted Orbs from a search's summary: the mean of the `count` cheapest listings where the
    summary keeps them (buying that many costs that), else its median; None without either."""
    if not isinstance(found, dict):
        return None
    cheapest = found.get("cheapest")
    cheapest = [value for value in cheapest if isinstance(value, (int, float))] if isinstance(cheapest, list) else ()
    if cheapest and len(cheapest) >= count:
        return round(sum(cheapest[:count]) / count, 2)
    value = found.get("median")
    return value if isinstance(value, (int, float)) else None


def base_price(base, tablets=None, count=1):
    """What a plain fresh tablet of the base costs in Exalted Orbs (tier_value of `count` of them), None while no
    search for one was read: the market value of the base (poe2_tablets.base_value) is that of any tablet of it, used
    up and rare ones too."""
    from poe2_tablets import load_tablets
    tablets = tablets or load_tablets()
    return tier_value(tablets.get("market", {}).get("budgets", {}).get("values", {}).get(base_key(base)), count)


def _distinct(lower, upper, rate):
    """Whether a price lies clearly above another (TIER_STEP, TIER_MIN_CHAOS; rate: Exalted Orbs per Chaos Orb), the
    rounding of Exalted Orbs aside (poe2_tablets.ROUNDING)."""
    from poe2_tablets import ROUNDING
    if lower is None:
        return True
    return (upper >= lower * TIER_STEP * ROUNDING and
            upper - lower >= TIER_MIN_CHAOS * (rate or 0) * ROUNDING)


def tablet_tiers(part, tablets=None):
    """[{level: (bonus modifiers searched, value in Exalted Orbs or None)}] per slot of a Tablets pillar: what one of
    the slot's tablets costs in each tier, bought from the cheapest instant buyouts (tier_value). Low is the required
    modifier alone and falls back on the
    market value (tablet_costs); Mid and High take the fewest bonus modifiers whose price lies clearly above the tier
    below (_distinct), else the most the market priced; a tier with no more bonus modifiers to add is left out. While
    the market priced no bonus modifier at all, BUDGET_BONUS without values. A unique slot has none, and without
    trade (poe2_tablets.without_prices) nothing has."""
    from poe2_tablets import chaos_rate, load_tablets
    tablets = tablets or load_tablets()
    if tablets.get("unpriced"):
        return [{} for _slot in tablet_mods(part)]
    rate = chaos_rate(tablets)
    out = []
    for index, ((base, count, _mods, extra), (_base, _number, value)) in enumerate(
            zip(tablet_mods(part), tablet_costs(part, tablets))):
        if base.startswith(UNIQUE_PREFIX):
            out.append({})
            continue
        steps = [bonus for bonus in BONUS_STEPS if bonus <= len([mod for mod in extra if mod in tablets["mods"]])]
        read = {bonus: price for bonus, found in budget_values(part, index, tablets).items()
                if bonus in steps and (price := tier_value(found, max(1, int(count)))) is not None}
        tiers = {"low": (0, read.get(0, value))}
        if not any(read.get(bonus) is not None for bonus in steps if bonus):
            tiers.update({level: (bonus, None) for level, bonus in BUDGET_BONUS
                          if bonus and bonus_fits(part, index, bonus, tablets)})
            out.append(tiers)
            continue
        below = tiers["low"]
        for level in ("mid", "high"):
            options = [bonus for bonus in steps if bonus > below[0] and bonus in read]
            if not options:
                break
            pick = next((bonus for bonus in options if _distinct(below[1], read[bonus], rate)), options[-1])
            tiers[level] = below = (pick, read[pick])
        out.append(tiers)
    return out


def tablet_budgets(part, tablets=None):
    """[{level: value in Exalted Orbs or None}] per slot of a Tablets pillar: the values of its tiers
    (tablet_tiers)."""
    return [{level: value for level, (_bonus, value) in tiers.items()} for tiers in tablet_tiers(part, tablets)]


def level_bonus(part, index, level, tablets=None):
    """How many bonus modifiers the slot's search asks for at the level (tablet_tiers, slot_level); 0 for a slot
    without tiers."""
    tiers = tablet_tiers(part, tablets)
    own = tiers[index] if index < len(tiers) else {}
    return own[slot_level(own, level)][0] if own else 0


def craft_offer(part, index, tablets=None):
    """What a plain tablet of the slot's base costs where crafting the required modifier may come cheaper than buying
    it (CRAFT_FACTOR on Low), else None; nothing while the two searches for fresh tablets were not both read."""
    tablets = tablets_or_load(tablets)
    base, count, _mods, _extra = tablet_mods(part)[index]
    if base.startswith(UNIQUE_PREFIX) or base not in tablets["bases"]:
        return None
    low = tier_value(tablets.get("market", {}).get("budgets", {}).get("values", {}).get(budget_key(part, index, 0)),
                     max(1, int(count)))
    plain = base_price(base, tablets, max(1, int(count)))
    if low is None or plain is None or low < plain * CRAFT_FACTOR:
        return None
    return plain


def tablets_or_load(tablets):
    from poe2_tablets import load_tablets
    return tablets or load_tablets()


# Prices of a strategy's tablets: one source and one way to count for the planner's Tablets, the HUD's Farm card and
# the Map Device (Fabi, 22.12.2026: "die Preise müssen bitte unbedingt gesynct sein zwischen beiden Ansichten"). The
# data is the day's (poe2_tablet_market.tablets_today), the price level the player's (AtlasTreeState.price_levels).
def price_levels(entry, tablets=None):
    """The price levels the strategy's tablets have (BUDGET_LEVELS order) and the one it starts on: its budget where
    the tablets have it, else the lowest."""
    budgets = tablet_budgets(entry["pillars"].get("tablets", {}), tablets)
    levels = [level for level in BUDGET_LEVELS if any(level in own for own in budgets)]
    start = entry.get("budget") if entry.get("budget") in levels else (levels[0] if levels else "low")
    return levels, start


def chosen_level(entry, chosen, tablets=None):
    """The level shown: the player's where the tablets have it, else the strategy's start (price_levels)."""
    levels, start = price_levels(entry, tablets)
    return chosen if chosen in levels else start


def slot_level(own, level):
    """The level a slot's tablet takes: the chosen one where it has it, else the nearest below."""
    chosen = BUDGET_LEVELS[:BUDGET_LEVELS.index(level) + 1] if level in BUDGET_LEVELS else BUDGET_LEVELS[:1]
    return next((step for step in reversed(chosen) if step in own), "low")


def level_value(own, level, market=None):
    """One tablet's value in Exalted Orbs at the level: its budget (slot_level), a budget nobody sells takes the
    nearest one below with a value; without budgets (a unique, an unknown base) the market value."""
    if not own:
        return market
    step = slot_level(own, level)
    for lower in reversed(BUDGET_LEVELS[:BUDGET_LEVELS.index(step) + 1]):
        if own.get(lower) is not None:
            return own[lower]
    return market


def tablet_prices(part, level, tablets=None):
    """Every price of a Tablets pillar at a level: {"slots": [{"count", "budgets", "tiers", "market", "each"}] per
    slot (each: one tablet at the level, level_value; tiers: tablet_tiers), "total": {level: what all the tablets with
    budgets cost together, None while unknown} for every level they have, "count": how many tablets those are, "uses":
    how many maps a tablet lasts (Fabi, 22.12.2026: "über 1 Div oder sind damit alle 3 Tablets gemeint?": all of them,
    and they last ten maps), "uniques": how many unique tablets the farm takes besides, in no price here. The one a
    strategy has (Unforeseen Consequences) lasts a single map: a new one for every map, "priced": False in SSF
    mode}."""
    tablets = tablets_or_load(tablets)
    tiers = tablet_tiers(part, tablets)
    slots = []
    for index, (_base, count, value) in enumerate(tablet_costs(part, tablets)):
        own_tiers = tiers[index] if index < len(tiers) else {}
        own = {step: price for step, (_bonus, price) in own_tiers.items()}
        slots.append({"count": max(1, int(count)), "budgets": own, "tiers": own_tiers, "market": value,
                      "each": level_value(own, level, value)})
    total = {}
    for step in BUDGET_LEVELS:
        if any(step in slot["budgets"] for slot in slots):
            known = [each * slot["count"] for slot in slots
                     if slot["budgets"] and (each := level_value(slot["budgets"], step, slot["market"])) is not None]
            total[step] = sum(known) if known else None
    uniques = sum(max(1, int(count)) for base, count, _mods, _extra in tablet_mods(part)
                  if base.startswith(UNIQUE_PREFIX))
    return {"slots": slots, "total": total, "count": sum(slot["count"] for slot in slots) - uniques,
            "uses": int(tablets.get("uses", 10)) or 10, "uniques": uniques, "priced": not tablets.get("unpriced")}


def tablet_search(part, index, language, tablets=None):
    """The stash search for a slot of a Tablets pillar (poe2_tablets.stash_search); None for a unique or any tablet."""
    from poe2_tablets import Slot, load_tablets, stash_search
    tablets = tablets or load_tablets()
    base, _count, mods, _extra = tablet_mods(part)[index]
    if base not in tablets["bases"]:
        return None
    return stash_search(Slot(index + 1, base, tuple(mods)), language, tablets)


def validate(data, rules=None, masters=None, tree=None, tablets=None, goals=None):
    """Every reference and value that does not fit, as readable lines; [] when the file is fine."""
    rules = rules if rules is not None else load_rules()
    masters = masters if masters is not None else load_masters()
    if tree is None:
        from poe2_atlas_tree import load_tree
        tree = load_tree()
    if tablets is None:
        from poe2_tablets import load_tablets
        tablets = load_tablets()
    if goals is None:
        from poe2_atlas_tree import GOAL_BY_KEY
        goals = set(GOAL_BY_KEY)
    rule_ids = {rule["id"] for rule in rules["rules"]}
    kinds = set(rules.get("stat_kinds", {}))
    options = master_options(masters)
    master_ids = {master["id"] for master in masters["masters"]}
    problems = []
    seen = set()

    def bad(where, message):
        problems.append(f"{where}: {message}")

    from poe2_item_actions import MAP_FILTERS
    from poe2_regex import BOUNDS
    from poe2_temple_play import validate_play
    stash_bounds = {bound.key for bound in BOUNDS["Waystones"]}
    waystone_values = {key for key, _english, _german in MAP_FILTERS}
    for kind, entry in rules.get("stat_kinds", {}).items():
        if entry.get("rule") is not None and entry["rule"] not in rule_ids:
            bad(f"stat_kinds.{kind}", f"Regel {entry['rule']} fehlt")
        if not isinstance(entry.get("art"), str) or not entry["art"]:
            bad(f"stat_kinds.{kind}", "Bild (art) fehlt")
        if entry.get("stash") is not None and entry["stash"] not in stash_bounds:
            bad(f"stat_kinds.{kind}", f"Lagersuche {entry['stash']} unbekannt")
        if entry.get("trade") is not None and entry["trade"] not in waystone_values:
            bad(f"stat_kinds.{kind}", f"Wegstein-Wert {entry['trade']} kennt die Trade-Suche nicht")
        for mod in entry.get("tablet_mods", []):
            if mod not in tablets["mods"]:
                bad(f"stat_kinds.{kind}", f"Tafel-Mod {mod} fehlt")
    for rule in rules["rules"]:
        if rule.get("confidence") not in rules.get("confidence", {}):
            bad(f"rules.{rule['id']}", f"Sicherheit {rule.get('confidence')} unbekannt")
        if not rule.get("sources"):
            bad(f"rules.{rule['id']}", "keine Quelle")
    for entry in data["strategies"]:
        sid = entry.get("id", "?")
        if sid in seen:
            bad(sid, "doppelte id")
        seen.add(sid)
        if entry.get("status") not in STATUSES:
            bad(sid, f"Status {entry.get('status')} unbekannt")
        if entry.get("budget") not in BUDGETS:
            bad(sid, f"Budget {entry.get('budget')} unbekannt")
        if not entry.get("sources"):
            bad(sid, "keine Quelle")
        for key in ("de", "en"):
            if not entry.get("title", {}).get(key):
                bad(sid, f"Titel {key} fehlt")
        goal = entry.get("goal", {})
        if goal.get("atlas_goal") is not None and goal["atlas_goal"] not in goals:
            bad(sid, f"Ziel {goal['atlas_goal']} unbekannt")
        for rule in entry.get("rules", []):
            if rule not in rule_ids:
                bad(sid, f"Regel {rule} fehlt")
        for problem in validate_play(entry):
            bad(sid, problem)
        pillars = entry.get("pillars", {})
        for pillar in PILLARS:
            if pillar not in pillars:
                bad(sid, f"Säule {pillar} fehlt")
        for target in goal.get("targets", ()):
            if target.get("art") is not None and not isinstance(target["art"], str):
                bad(sid, f"Bild des Ziels {target.get('en')} ist kein Verweis")
        for pillar, part in pillars.items():
            where = f"{sid}.{pillar}"
            if pillar not in PILLARS:
                bad(where, "unbekannte Säule")
                continue
            if part.get("mechanic") is not None and part["mechanic"] not in MECHANICS:
                bad(where, f"Mechanik {part['mechanic']} unbekannt")
            node = part.get("facts", {}).get("node")
            if node is not None and node not in tree.nodes:
                bad(where, f"Fakten-Knoten {node} fehlt im Atlasbaum")
            for chip in part.get("facts", {}).get("chips", ()):
                if chip.get("mechanic") is not None and chip["mechanic"] not in MECHANICS:
                    bad(where, f"Mechanik {chip['mechanic']} unbekannt")
                if not chip.get("de") or not chip.get("en"):
                    bad(where, "Fakt ohne Text")
            for field, value in [(None, part.get("status"))] + list(part.get("field_status", {}).items()):
                if value is not None and value not in STATUSES:
                    bad(where, f"Status {value} unbekannt")
                if field is not None and field not in part:
                    bad(where, f"field_status nennt {field}, das Feld fehlt")
            named = set(part.get("nodes", [])) | set(part.get("choices", {})) | \
                {option for option in part.get("choices", {}).values() if option} | set(part.get("mods", [])) | \
                set(part.get("extra", [])) | {mod for slot in part.get("slots", []) for mod in slot.get("mods", [])}
            for key in part.get("labels", {}):
                if key not in named:
                    bad(where, f"Kurzname für {key}, das die Säule nicht nennt")
            # One sentence per node of a tree pillar: why it counts for the farm (node_note).
            notes = part.get("node_notes", {})
            if not isinstance(notes, dict):
                bad(where, "Knoten-Erklärungen (node_notes) sind keine Zuordnung")
                notes = {}
            for key, note in notes.items():
                if pillar not in ("atlas_tree", "league_tree"):
                    bad(where, "Knoten-Erklärungen nur in Baum-Säulen")
                    break
                if key not in set(part.get("nodes", [])) | set(part.get("choices", {})):
                    bad(where, f"Erklärung für Knoten {key}, den die Säule nicht nennt")
                if not (isinstance(note, dict) and all(isinstance(note.get(lang), str) and note[lang]
                                                       for lang in ("de", "en"))):
                    bad(where, f"Erklärung für Knoten {key} braucht de und en")
            if pillar in ("atlas_tree", "league_tree"):
                _check_tree(bad, where, part, tree, goals, league=pillar == "league_tree")
            elif pillar == "master":
                if part.get("master") not in master_ids:
                    bad(where, f"Meister {part.get('master')} unbekannt")
                chosen = part.get("options", [])
                if len(chosen) > masters.get("rules", {}).get("active", 4):
                    bad(where, f"{len(chosen)} Wahlen, erlaubt sind {masters['rules']['active']}")
                for ident in chosen:
                    if ident not in options:
                        bad(where, f"Wahl {ident} unbekannt")
                    elif options[ident][0] != part.get("master"):
                        bad(where, f"Wahl {ident} gehört zu {options[ident][0]}")
            elif pillar == "waystone":
                if part.get("tier") not in WAYSTONE_TIERS:
                    bad(where, f"Stufe {part.get('tier')} ungültig")
                if part.get("tier_min") is not None and part["tier_min"] not in WAYSTONE_TIERS:
                    bad(where, f"Mindeststufe {part['tier_min']} ungültig")
                if part.get("irradiated", "no") not in IRRADIATED:
                    bad(where, f"bestrahlt = {part.get('irradiated')} unbekannt")
                for side in ("want", "avoid"):
                    for kind in part.get("mods", {}).get(side, []):
                        if kind not in kinds:
                            bad(where, f"Wert {kind} unbekannt")
                        elif not rules["stat_kinds"][kind].get("trade"):
                            # Rare Monsters and the like are Tablet modifiers, no value on top of a Waystone.
                            bad(where, f"Wert {kind} steht nicht auf dem Wegstein")
                # The value that counts most (Fabi, 22.12.2026: Monster Effectiveness first) is one of the wanted.
                first = part.get("mods", {}).get("first")
                if first is not None and first not in part.get("mods", {}).get("want", []):
                    bad(where, f"wichtigster Wert {first} steht nicht unter want")
                # The master's choice that irradiates the map instead (Doryani's Disengaged Safeties).
                if part.get("irradiated_by") is not None and \
                        options.get(part["irradiated_by"], ("",))[0] != pillars.get("master", {}).get("master"):
                    bad(where, f"bestrahlt durch {part['irradiated_by']}: keine Wahl des Meisters der Strategie")
            elif pillar == "tablets":
                # The limit's texts say Chaos (planner and Farm card), the market's values are Exalted Orbs.
                if part.get("price", {}).get("currency", "chaos") != "chaos":
                    bad(where, f"Obergrenze in {part['price']['currency']}, erlaubt ist chaos")
                for slot in part.get("slots", []):
                    if slot.get("status") is not None and slot["status"] not in STATUSES:
                        bad(where, f"Status {slot['status']} unbekannt")
                    if slot.get("tablet") is not None and slot["tablet"] not in tablets["bases"]:
                        bad(where, f"Tafel {slot['tablet']} unbekannt")
                    if slot["base"].startswith(UNIQUE_PREFIX) and not slot.get("tablet"):
                        bad(where, f"{slot['base']}: Basis (tablet) fehlt")
                    lines = slot.get("lines")
                    if lines is not None and not (isinstance(lines, dict) and all(
                            isinstance(lines.get(key), list) and lines[key] for key in ("de", "en"))):
                        bad(where, f"{slot['base']}: Zeilen (lines) brauchen de und en")
                for base, _count, mods, extra in tablet_mods(part):
                    normal = base != ANY_TABLET and not base.startswith(UNIQUE_PREFIX)
                    if normal and base not in tablets["bases"]:
                        bad(where, f"Tafel {base} unbekannt")
                        continue
                    for mod in mods + extra:
                        info = tablets["mods"].get(mod)
                        if info is None:
                            bad(where, f"Tafel-Mod {mod} unbekannt")
                        elif normal and info["pool"] not in ("all", base):
                            bad(where, f"Tafel-Mod {mod} rollt nicht auf {base}")
            elif pillar == "location":
                if part.get("kind") not in LOCATION_KINDS:
                    bad(where, f"Ort {part.get('kind')} unbekannt")
                if part.get("kind") == "biome" and isinstance(part.get("value"), str) and \
                        not location_maps(entry)[0]:
                    bad(where, f"Region {part['value']} hat keine Karten")
    return problems


def _check_tree(bad, where, part, tree, goals, league):
    wanted = part.get("tree") if league else "atlas"
    if league and wanted not in tree.trees:
        bad(where, f"Liga-Baum {wanted} unbekannt")
    if part.get("goal") is not None and part["goal"] not in goals:
        bad(where, f"Ziel {part['goal']} unbekannt")
    for ident in list(part.get("nodes", [])) + list(part.get("choices", {})):
        node = tree.nodes.get(ident)
        if node is None:
            bad(where, f"Knoten {ident} fehlt im Atlasbaum")
        elif node["tree"] != wanted:
            bad(where, f"Knoten {ident} liegt im Baum {node['tree']}, nicht {wanted}")
    for ident, option in part.get("choices", {}).items():
        node = tree.nodes.get(ident)
        if node is None:
            continue
        if not node.get("choices"):
            bad(where, f"Knoten {ident} hat keine Wahl")
        elif option is not None and tree.choice(ident, option) is None:
            bad(where, f"Knoten {ident} hat keine Wahl {option}")
