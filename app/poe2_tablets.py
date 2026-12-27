"""The tablets of the Map Device in 1.0: what fits an Atlas goal, what a copied tablet is good for and worth.

The bases and rollable modifiers come from the game client 1.0.0.5.2 (poe2_tablets.json); their market values from
GGG's Trade API (tools/tafel_marktwerte.py). Which modifiers serve a goal is the Runbook's reading of their texts: a
star marks them. Fabi's decisions of 18.12.2026: three tablets by default, the fourth only on City maps through the
Atlas choice that weakens every tablet; own tablets come in by the game's copied text, prefab ones have a trade link.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from poe2_language import display_label

DATA_PATH = Path(__file__).with_name("poe2_tablets.json")
REGULAR_SLOTS = 3
# What one tablet carries (PoE2DB's modifier pool for 1.0, "Tablet · Rare: Prefixes (2) · Suffixes (2)"; a magic item
# one of each): the plan's stars beyond that go on the next tablet of the same base or stay an alternative (Fabi,
# 18.12.2026: "4 Suffixe und 2 Präfixe" on one Ritual tablet cannot be).
SIDE_LIMIT = {"magic": 1, "rare": 2}
# "History of the Precursors" (City maps): the choice "An additional Tablet may be used, 25% reduced effect of
# Explicit Modifiers on Tablets" (PoE2DB 1.0.0c). It is one of three choices there, so the fourth slot is an option.
CITY_NODE, CITY_CHOICE = "45829", "22776"
CITY_PENALTY = 25
# Atlas nodes whose lines name tablets: rare tablets with one more modifier, more effect per tablet, rarity from
# tablets, Waystone effect per tablet, where Irradiated and Overseer tablets come from and more tablets found.
RARE_NODES = ("23554", "58273")
EFFECT_NODES = ("56668", "46509", "29194")
TABLET_NODES = (*RARE_NODES, *EFFECT_NODES)
STASH_LIMIT = 250
ART_ROOT = "market/modules/site/images/topics"

TEXT = {
    "device": ("Kartenapparat", "Map Device", "Map Device"),
    "suggestion": ("Vorschlag", "Vorschlag", "Suggestion"),
    "fourth": ("Platz 4 nur auf Stadt-Maps · −{penalty} % Wirkung",
               "Slot 4 nur auf City Maps · −{penalty} % Wirkung",
               "Slot 4 on City maps only · −{penalty}% effect"),
    "fourth_on": ("4. Tafel auf Stadt-Maps", "4. Tablet auf City Maps", "4th Tablet on City maps"),
    "slot": ("Platz {number}", "Slot {number}", "Slot {number}"),
    "uses": ("{uses} Nutzungen", "{uses} Uses", "{uses} uses"),
    "one_use": ("1 Nutzung", "1 Use", "1 use"),
    "rare": ("Mehrere ★ auf derselben Seite gehen nur auf einer seltenen Tafel.",
             "Mehrere ★ auf derselben Seite gehen nur auf einem Rare Tablet.",
             "Several ★ on the same side need a rare Tablet."),
    "rare_ok": ("Dein Baum erlaubt seltene Tafeln ({node} ✓).", "Dein Tree erlaubt Rare Tablets ({node} ✓).",
                "Your tree allows rare Tablets ({node} ✓)."),
    "rare_missing": ("Seltene Tafeln brauchen {node} im Atlasbaum.", "Rare Tablets brauchen {node} im Atlas Tree.",
                     "Rare Tablets need {node} in the Atlas tree."),
    "nodes": ("Tafel-Knoten {count}", "Tablet-Nodes {count}", "Tablet nodes {count}"),
    "fits": ("Passt zu {goal}", "Passt zu {goal}", "Fits {goal}"),
    "fits_none": ("Kein ★ für ein Atlas-Ziel", "Kein ★ für ein Atlas-Ziel", "No ★ for an Atlas goal"),
    "valuable": ("Wertvoll", "Wertvoll", "Valuable"),
    "normal": ("Normal", "Normal", "Normal"),
    "from": ("ab ≈ {value}", "ab ≈ {value}", "from ≈ {value}"),
    # The price check's chip of a copied tablet (tablet_chip).
    "chip_good": ("Gute Tafel", "Gutes Tablet", "Good Tablet"),
    "chip_great": ("Sehr gute Tafel", "Sehr gutes Tablet", "Great Tablet"),
    "chip_sell": ("Lieber verkaufen", "Lieber verkaufen", "Better to sell"),
    "sell_tip": ("Wahllos eingesetzt lohnt es sich meist nicht. Verkaufen oder gezielt nutzen{goal}.",
                 "Wahllos eingesetzt lohnt es sich meist nicht. Verkaufen oder gezielt nutzen{goal}.",
                 "Slotted in at random, it is rarely worth it. Sell it or use it on purpose{goal}."),
    "sell_goal": (", etwa für {goal}", ", etwa für {goal}", ", such as for {goal}"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


@lru_cache(maxsize=2)
def load_tablets(path=DATA_PATH):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data.get("bases"), dict) or not isinstance(data.get("mods"), dict):
        raise ValueError("invalid_tablets")
    return data


@lru_cache(maxsize=1)
def without_prices():
    """The tablets' data for SSF mode (poe2_ssf): nothing about what they fetch, and "unpriced", so that a farm's
    tablets have no price levels but simply every modifier it wants."""
    return {**load_tablets(), "market": {}, "unpriced": True}


def english(language):
    return language != "de"


def base_name(base, language, data=None):
    entry = (data or load_tablets())["bases"][base]
    return entry["en" if english(language) else "de"]


def tablet_art(base, data=None):
    """The tablet's picture in the Runbook's art packs."""
    return f"{ART_ROOT}/tablet-{(data or load_tablets())['bases'][base]['art']}.webp"


def mod_lines(mod, language, data=None):
    entry = (data or load_tablets())["mods"][mod]
    return tuple(entry["en" if english(language) else "de"])


def mods_of(base, data=None):
    """The modifiers a base can roll, prefixes first, in the client's order."""
    data = data or load_tablets()
    found = [ident for ident, mod in data["mods"].items() if mod["pool"] in ("all", base)]
    return tuple(sorted(found, key=lambda ident: data["mods"][ident]["side"] != "prefix"))


# ---------------------------------------------------------------------------------------------------- suggestions

@dataclass(frozen=True)
class Plan:
    """Tablets for a goal: the bases of the three regular slots, the base of the City slot and the starred mods."""
    slots: tuple
    city: str
    stars: tuple
    note: tuple = ()  # why, short, (de, hybrid, en)


LEAGUE_SECOND = "irradiated"  # Fabi (18.12.): "2x Abyss 1x irradiated ist gängig"
# Quantity and value of what monsters drop. Effectiveness instead of Pack Size since 23.12.2026: in 1.0 the community
# puts it first and Pack Size last, for the farms of poe2_farming_strategies.json as well as in Maxroll's 1.0 guide.
GENERAL = ("TowerMonsterEffectiveness1", "TowerDroppedItemRarityIncrease1")


def _league(base, *stars, third=LEAGUE_SECOND, extra=GENERAL):
    return Plan((base, base, third), base, (*stars, *extra))


PLANS = {
    # The Atlas goals: the Overseer tablet where the goal is the Map Boss's loot, Irradiated tablets for +1 area level
    # and the general modifiers of the goal.
    "currency": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                     ("TowerMapBossRarity", "TowerMapBossQuantity", "TowerDroppedItemRarityIncrease1",
                      "TowerMonsterRarityIncrease1", "TowerRarePackIncrease1")),
    "runes": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                  ("TowerMapBossAdditionalStrongbox", "TowerAdditionalStrongbox1", "TowerAdditionalStrongboxChance")),
    "bases": Plan(("irradiated", "irradiated", "irradiated"), "irradiated",
                  ("TowerAdditionalExile1", "TowerAdditionalExileChance", "TowerAdditionalStrongbox1",
                   "TowerAdditionalStrongboxChance")),
    "levelling": Plan(("irradiated", "irradiated", "overseer"), "irradiated",
                      ("TowerExperienceGainIncrease1", "TowerPackSizeIncrease1", "TowerMagicPackIncrease1",
                       "TowerRarePackIncrease1", "TowerMapBossExperience")),
    "waystones": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                      ("TowerMapBossWaystoneChance", "TowerMapDroppedMapsIncrease")),
    # Tablets count as Waystones for the quantity of Waystones found (Maxroll, tablet farming, 1.0, 22.12.2026).
    "tablets": Plan(("irradiated", "irradiated", "irradiated"), "irradiated",
                    ("TowerMapDroppedMapsIncrease", "TowerMonsterEffectiveness1", "TowerMapAdditionalModifier",
                     "TowerRarePackIncrease1")),
    "essences": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                     ("TowerMapBossAdditionalEssence", "TowerAdditionalEssence1", "TowerAdditionalEssenceChance")),
    "bosses": Plan(("overseer", "overseer", "irradiated"), "overseer",
                   ("TowerMapBossRarity", "TowerMapBossQuantity", "TowerDroppedItemRarityIncrease1")),
    "spirits": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                    ("TowerMapBossAdditionalSpirit", "TowerAdditionalAzmeriWisp1", "TowerAdditionalSpiritChance")),
    # The league goals: two tablets of the league for its suffixes, one Irradiated tablet.
    "breach-wombgifts": _league("breach", "TowerBreachWombgiftQuantity", "TowerBreachWombgiftLevelChance",
                                "TowerBreachMonsterQuantity"),
    "breach-hiveblood": _league("breach", "TowerBreachHivebloodQuantity", "TowerBreachMonsterQuantity"),
    "breach-genesis": _league("breach", "TowerBreachWombgiftQuantity", "TowerBreachHivebloodQuantity"),
    "breach-vruun": _league("breach", "TowerBreachBossChance", "TowerBreachAdditionalRares"),
    "delirium-emotions": _league("delirium", "TowerDeliriumPackSizeIncrease", "TowerDeliriumBossChance",
                                 "TowerDeliriumFogDissipationDelayNew"),
    "delirium-simulacrum": _league("delirium", "TowerDeliriumMonsterSplinterIncrease",
                                   "TowerDeliriumFogDissipationDelayNew", "TowerDeliriumFogPersistence"),
    "delirium-fog": _league("delirium", "TowerDeliriumDoodadsIncrease", "TowerDeliriumFogDissipationDelayNew",
                            "TowerDeliriumFogPersistence", "TowerDeliriumRareMonsterPause"),
    "delirium-bosses": _league("delirium", "TowerDeliriumBossChance", "TowerDeliriumAdditionalShardsChance",
                               third="overseer", extra=("TowerMapBossRarity", "TowerMapBossQuantity")),
    "ritual-omens": _league("ritual", "TowerRitualOmenChance", "TowerRitualDeferCostIncrease",
                            "TowerRitualAdditionalReroll", "TowerRitualRerollCostIncrease"),
    "ritual-uniques": _league("ritual", "TowerRitualTributeIncrease", "TowerRitualAdditionalReroll",
                              "TowerRitualChanceForNoCost"),
    "ritual-tribute": _league("ritual", "TowerRitualTributeIncrease", "TowerRitualRareMonsters",
                              "TowerRitualMagicMonsters"),
    "expedition-logbooks": _league("expedition", "TowerExpeditionLogbookIncrease", "TowerExpeditionRunicMonsters",
                                   "TowerExpeditionChanceForTwinnedElites"),
    "expedition-grand": _league("expedition", "TowerExpeditionFrozenBosses",
                                "TowerExpeditionChanceForVerisiumRemnant", "TowerExpeditionExplosionRadius"),
    "expedition-loot": _league("expedition", "TowerExpeditionIncreasedMonsterRarity",
                               "TowerExpedition2RunicModPassoverChance", "TowerExpeditionChanceForVerisiumRemnant",
                               "TowerExpeditionIncreasedVerisium"),
    "abyss-omens": _league("abyss", "TowerAbyssAdditionalChance", "TowerAbyss4AdditionalChance",
                           "TowerAbyssIncreasedRewards"),
    "abyss-chests": _league("abyss", "TowerAbyssIncreasedRewards", "TowerAbyssAdditionalChance",
                            "TowerAbyss4AdditionalChance"),
    "abyss-desecrated": _league("abyss", "TowerAbyssExtraTickets", "TowerAbyssExtraModifiers",
                                "TowerAbyssRareMonsterIncrease"),
    "abyss-depths": _league("abyss", "TowerAbyssDepthsChance", "TowerAbyssAdditionalChance",
                            "TowerAbyss4AdditionalChance"),
    # Both ways through the temple only need its Crystals: three Temple tablets, their modifiers matter little
    # (RsFearless and Master T, December 2026).
    "temple-rush": Plan(("temple",) * 3, "temple", ("TowerIncursionTokenChance",)),
    "temple-snake": Plan(("temple",) * 3, "temple", ("TowerIncursionTokenChance",)),
}
# Without a goal of its own a league tree uses its first goal's tablets.
TREE_PLANS = {"breach": "breach-wombgifts", "delirium": "delirium-emotions", "ritual": "ritual-omens",
              "expedition": "expedition-logbooks", "abyss": "abyss-omens", "temple": "temple-rush"}


def plan_for(goal=None, subtree=None):
    """The goal's plan; the shown league's first plan without a goal; None for the bare Atlas tree."""
    key = goal if goal in PLANS else TREE_PLANS.get(subtree)
    return PLANS.get(key)


@dataclass(frozen=True)
class Slot:
    number: int
    base: str
    stars: tuple  # the plan's starred modifiers this tablet carries, its own (league) ones first
    city: bool = False
    spare: tuple = ()  # stars the base could roll that no tablet of the device has room for: alternatives


def _turn(mods, count, start):
    """count of the mods from start on, round again at the end, each at most once."""
    count = min(count, len(mods))
    return tuple(mods[(start + offset) % len(mods)] for offset in range(count)) if mods else ()


def slots(plan, city=False, data=None):
    """The plan's slots: three, and the City map's fourth when it is switched on. Each tablet carries what its rarity
    allows (SIDE_LIMIT): rare when its own stars hold two of a side (needs_rare), else magic. The own stars of a base
    go round its tablets, so two Ritual tablets carry four Ritual suffixes between them; the general ones fill what is
    left on each."""
    if plan is None:
        return ()
    data = data or load_tablets()
    bases = (*plan.slots, plan.city) if city else plan.slots
    result, seen = [], {}
    for number, base in enumerate(bases, 1):
        pool = set(mods_of(base, data))
        # The base's own (league) modifiers first, they are why it is in the slot; then the general ones.
        wanted = sorted((mod for mod in plan.stars if mod in pool),
                        key=lambda mod: (data["mods"][mod]["pool"] != base, plan.stars.index(mod)))
        own = [mod for mod in wanted if data["mods"][mod]["pool"] == base] or wanted
        rest = [mod for mod in wanted if mod not in own]
        sides = [data["mods"][mod]["side"] for mod in own]
        limit = SIDE_LIMIT["rare" if sides.count("prefix") > 1 or sides.count("suffix") > 1 else "magic"]
        turn = seen.get(base, 0)
        seen[base] = turn + 1
        chosen = []
        for side in ("prefix", "suffix"):
            first = _turn([mod for mod in own if data["mods"][mod]["side"] == side], limit, turn * limit)
            chosen += [*first, *_turn([mod for mod in rest if data["mods"][mod]["side"] == side],
                                      limit - len(first), 0)]
        stars = tuple(mod for mod in wanted if mod in chosen)
        result.append(Slot(number, base, stars, number > REGULAR_SLOTS, tuple(wanted)))
    placed = {mod for slot in result for mod in slot.stars}
    return tuple(Slot(slot.number, slot.base, slot.stars, slot.city,
                      tuple(mod for mod in slot.spare if mod not in placed)) for slot in result)


def own_stars(slot, data=None):
    """The starred modifiers that belong to the slot's base itself (its league suffixes), else all of them."""
    data = data or load_tablets()
    own = tuple(mod for mod in slot.stars if data["mods"][mod]["pool"] == slot.base)
    return own or slot.stars


def summary(found, language, data=None):
    """'2× Ritual-Tafel · 1× Bestrahlte Tafel' for the regular slots."""
    data = data or load_tablets()
    counts = {}
    for slot in found:
        if not slot.city:
            counts[slot.base] = counts.get(slot.base, 0) + 1
    return " · ".join(f"{count}× {base_name(base, language, data)}" for base, count in counts.items())


def needs_rare(slot, data=None):
    """True when the slot's own stars hold two prefixes or two suffixes: a magic tablet has one of each."""
    data = data or load_tablets()
    sides = [data["mods"][mod]["side"] for mod in own_stars(slot, data)]
    return sides.count("prefix") > 1 or sides.count("suffix") > 1


def tree_nodes(allocation, city=False):
    """(taken, wanted): the tablet nodes of the main tree one has, of those the plan wants (with the City choice)."""
    wanted = list(TABLET_NODES)
    nodes = allocation.nodes if allocation is not None else set()
    taken = [node for node in TABLET_NODES if node in nodes]
    if city:
        wanted.append(CITY_NODE)
        if CITY_NODE in nodes and allocation.choices.get(CITY_NODE) == CITY_CHOICE:
            taken.append(CITY_NODE)
    return tuple(taken), tuple(wanted)


# ---------------------------------------------------------------------------------------------- stash and trade

NUMBERS = r"[+−-]?\(?\d+(?:[.,]\d+)?(?:-\d+(?:[.,]\d+)?)?\)?%?"


def _words(line):
    plain = re.sub(NUMBERS, " ", line.lower())
    return [word for word in re.split(r"\s+", plain) if word]


def fragment(mod, language, data=None, base=""):
    """The shortest run of words of a modifier no other tablet modifier contains: what the stash search looks for. Beside
    a base's name in the search that base's modifiers will do. Where no run will, the line's first and last words:
    "Effectiveness" stands in an Abyss modifier too, so "^monsters .*effectiveness$" (25.12.2026: the search left such
    a star out)."""
    data = data or load_tablets()
    key = "en" if english(language) else "de"
    # lower(), not casefold(): the stash search reads "Gruppengröße", not "gruppengrösse".
    own = " ".join(data["mods"][mod][key]).lower()
    others = [[" ".join(data["mods"][ident][key]).lower() for ident in pool if ident != mod]
              for pool in (data["mods"], *([mods_of(base, data)] if base else []))]
    words = _words(own)
    # Shortest first, then the earlier words: the same search on every run.
    candidates = sorted(dict.fromkeys(" ".join(words[start:start + size]) for size in range(1, 5)
                                      for start in range(len(words) - size + 1)), key=len)
    for lines in others:
        for part in candidates:
            if len(part) >= 5 and part in own and not any(part in other for other in lines):
                return part
    first, last = re.split(NUMBERS, own)[0].split(), re.split(NUMBERS, own)[-1].split()
    ends = sorted((("^" + " ".join(first[:size]) + " " if size else "") + ".*" * bool(size)
                   + " ".join(last[len(last) - count:]) + "$"
                   for size in range(len(first) + 1) for count in range(1, len(last) + 1)), key=len)
    if not first:                                  # "1 extra Gruppe ..." beside "33% Chance auf eine extra Gruppe ..."
        ends += [r"^\d+ " + " ".join(last[:count]) for count in range(1, len(last) + 1)]
    return next((part for part in ends if re.search(part, own)
                 and not any(re.search(part, other) for other in others[-1])), None)


def stash_search(slot, language, data=None):
    """The search for the slot's tablets in the stash: its base and any of its stars."""
    data = data or load_tablets()
    parts = [part for mod in own_stars(slot, data) if (part := fragment(mod, language, data, slot.base))]
    name = f'"{base_name(slot.base, language, data).lower()}"'
    while parts and len(query := f'{name} "{"|".join(parts)}"') > STASH_LIMIT:
        parts.pop()
    return f'{name} "{"|".join(parts)}"' if parts else name


def trade_payload(slot, data=None):
    """GGG's trade query for the slot's tablet with at least one of its own stars, cheapest first."""
    data = data or load_tablets()
    query = {"status": {"option": "securable"}, "type": data["bases"][slot.base]["en"]}
    stars = own_stars(slot, data)
    if stars:
        ids = list(dict.fromkeys(ident for mod in stars
                                 for ident in (data["mods"][mod]["trade"], *data["mods"][mod].get("alt", ()))))
        query["stats"] = [{"type": "count", "value": {"min": 1}, "filters": [{"id": ident} for ident in ids]}]
    return {"query": query, "sort": {"price": "asc"}}


# ------------------------------------------------------------------------------------------------- market values

def market_value(mod, data=None):
    """Median of the cheapest buyable tablets with the modifier, in Exalted Orbs; None while unknown."""
    entry = (data or load_tablets()).get("market", {}).get("mods", {}).get(mod, {})
    value = entry.get("median")
    return value if isinstance(value, (int, float)) else None


def base_value(base, data=None):
    entry = (data or load_tablets()).get("market", {}).get("base", {}).get(base, {})
    value = entry.get("median")
    return value if isinstance(value, (int, float)) else None


def chaos_rate(data=None):
    """Exalted Orbs per Chaos Orb when the market values were read (market → "chaos"), None while unknown."""
    rate = (data or load_tablets()).get("market", {}).get("chaos")
    return rate if isinstance(rate, (int, float)) and rate > 0 else None


# Prices are stored in Exalted Orbs with two decimals, so "1 Chaos" or "3 and 4 Chaos" land a hair above or below at
# another day's rate; half a percent keeps the unit and the tiers (poe2_farming_strategies) the same every day.
ROUNDING = .995


def amount(value, language="en"):
    """A price's number as the strip writes it: whole from 10 on, one decimal below, with the decimal comma in German
    and Hybrid as the market and the price check write theirs."""
    text = f"{value:.0f}" if value >= 10 else f"{value:.1f}".rstrip("0").rstrip(".")
    return text if language == "en" else text.replace(".", ",")


def price_parts(value, data=None, language="en"):
    """(number, unit) of a tablet price given in Exalted Orbs, as players price (poe2_market.readable_unit): from
    one Chaos Orb on in Chaos Orbs, below that in Exalted Orbs (Fabi, 21.12.2026: "die Ex bitte in Chaos umrechnen
    Exalt ist zu inflationär inzwischen"; 19.12.2026: never "0,36 Chaos"). Without the rate in Exalted Orbs."""
    rate = chaos_rate(data)
    if rate and value >= rate * ROUNDING:
        return amount(value / rate, language), "Chaos"
    return amount(value, language), "Ex"


def price_label(value, data=None, language="en"):
    """"5.5 Chaos" ("5,5 Chaos" in German and Hybrid) or "5 Ex" (price_parts)."""
    return " ".join(price_parts(value, data, language))


def price_span(low, high, data=None, language="en"):
    """"17–35 Chaos", "5 Ex–2 Chaos", or one price where both read the same."""
    (first, unit), (last, top) = price_parts(low, data, language), price_parts(high, data, language)
    if (first, unit) == (last, top):
        return f"{first} {unit}"
    return f"{first}–{last} {top}" if unit == top else f"{first} {unit}–{last} {top}"


SOUGHT = 2.0  # a modifier is sought after when its tablets cost at least this many times the plain base


def sought_after(mod, data=None):
    """True when the cheapest tablets with the modifier cost clearly more than the cheapest of its base(s)."""
    data = data or load_tablets()
    value = market_value(mod, data)
    pool = data["mods"][mod]["pool"]
    bases = [base_value(base, data) for base in (data["bases"] if pool == "all" else (pool,))]
    floor = min((value for value in bases if value), default=None)
    return value is not None and floor is not None and value >= SOUGHT * floor


def sought_mods(data=None):
    data = data or load_tablets()
    return frozenset(mod for mod in data["mods"] if sought_after(mod, data))


# --------------------------------------------------------------------------------------------- copied tablets

USES = re.compile(r"(\d+)\s+(?:uses? remaining|Nutzung(?:en)? übrig)", re.I)


@dataclass(frozen=True)
class OwnTablet:
    base: str
    rarity: str
    uses: int | None
    mods: tuple  # modifier ids in the item's order
    name: str = ""
    raw: str = field(default="", compare=False, repr=False)
    lines: tuple = field(default=(), compare=False, repr=False)  # the item's own line of each mod, as copied


def _trade_rows(raw):
    from poe2_build_interchange import _pob_item
    from poe2_item_actions import market_trade_filters, trade_item
    item = trade_item(_pob_item(SimpleNamespace(text=raw)))
    return item, market_trade_filters(item)


@lru_cache(maxsize=64)
def parse_tablet(raw):
    """A tablet from the text the game copies (Ctrl+C, English or German); None for anything else."""
    if not isinstance(raw, str) or len(raw) > 8000:
        return None
    data = load_tablets()
    try:
        item, rows = _trade_rows(raw)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if item.category != "map.tablet":
        return None
    base = next((key for key, entry in data["bases"].items() if entry["en"] == item.base), None)
    if base is None:
        return None
    by_trade = {}
    for ident, mod in data["mods"].items():
        for trade in (mod["trade"], *mod.get("alt", ())):
            by_trade.setdefault(trade, []).append(ident)
    mods, lines, uses = [], [], None
    for row in rows:
        if row.id.startswith("implicit."):
            found = USES.search(row.text)
            uses = int(found.group(1)) if found else uses
            continue
        options = by_trade.get(row.id, [])
        # The modifier whose own id the row names, of the base's own pool before the general one.
        options = sorted((mod for mod in options if data["mods"][mod]["pool"] in ("all", base)),
                         key=lambda mod: (data["mods"][mod]["trade"] != row.id, data["mods"][mod]["pool"] != base))
        if options and options[0] not in mods:
            mods.append(options[0])
            lines.append(row.text.splitlines()[0])
    if uses is None:
        found = USES.search(raw)
        uses = int(found.group(1)) if found else None
    return OwnTablet(base, item.rarity or "normal", uses, tuple(mods), item.title or "", raw, tuple(lines))


def fits(tablet, goals=None):
    """[(goal, stars)] for the goals whose plan uses the tablet's base, best first: by its starred modifiers, then
    the goals whose plan is built on that base (a plain league tablet still serves its league)."""
    result = []
    for order, (goal, plan) in enumerate(PLANS.items()):
        if goals is not None and goal not in goals or tablet.base not in (*plan.slots, plan.city):
            continue
        stars = sum(1 for mod in tablet.mods if mod in plan.stars)
        if stars or plan.slots[0] == tablet.base:
            result.append((goal, stars, plan.slots[0] == tablet.base, order))
    result.sort(key=lambda item: (-item[1], not item[2], item[3]))
    return [(goal, stars) for goal, stars, _, _ in result]


def estimate(tablet, data=None):
    """(value in Exalted Orbs or None, sought-after mods): the dearest known modifier sets what it is worth."""
    data = data or load_tablets()
    values = [value for mod in tablet.mods if (value := market_value(mod, data)) is not None]
    sought = tuple(mod for mod in tablet.mods if sought_after(mod, data))
    return (max(values) if values else base_value(tablet.base, data)), sought


# --------------------------------------------------------------------------------------- the price check's chip

# Fabi's choice of 20.12.2026 (Doku/Entwurf-Tablet-Chip, design A, the reason in the chip instead of free text): a
# copied tablet the price check prices at about 10 Chaos Orbs (about half a Divine Orb) or more is a good tablet, from
# 1 Divine Orb a great one. The bounds go by the live exchange rates the price check reads, never by fixed ones; the
# stored market values are no bound either (their base values count nearly used tablets, too, and lie too low).
GOOD_CHAOS = 10
GREAT_DIVINE = 1
CHAOS, DIVINE = "Chaos Orb", "Divine Orb"
# Fabi (20.12.2026): a Delirium tablet is worth about 10 Chaos Orbs as a base alone. Without a reliable price of its
# own a Delirium tablet with every use left is a good tablet by its base; a price below the bound says otherwise.
VALUABLE_BASES = ("delirium",)
# The chip names a sought-after modifier (sought_after) by a short name of at most this many characters: German in the
# German client's words, Hybrid and English in the English client's (Regelwerk §3, "Spielbegriffe in drei Sprachen").
SHORT_LIMIT = 18
SHORT_NAMES = {
    "TowerAbyss4AdditionalChance": ("Chance: 4 Abgründe", "Chance: 4 Abysses", "Chance: 4 Abysses"),
    "TowerAbyssAdditionalChance": ("+1 Abgrund", "+1 Abyss", "+1 Abyss"),
    "TowerAbyssDepthsChance": ("Tiefen-Chance", "Depths chance", "Depths chance"),
    "TowerAbyssEffectivenessPerChasm": ("Mehr je Grube", "More per Pit", "More per Pit"),
    "TowerAbyssExtraModifiers": ("Abgrund-Mods", "Abyssal Mods", "Abyssal Mods"),
    "TowerAbyssExtraTickets": ("Entweihte Währung", "Desecr. Currency", "Desecr. Currency"),
    "TowerAbyssIncreasedRewards": ("Mehr Belohnungen", "More Pit Rewards", "More Pit Rewards"),
    "TowerAbyssMonsterIncrease": ("Mehr Monster", "More Monsters", "More Monsters"),
    "TowerAbyssRareMonsterIncrease": ("+2–3 Seltene", "+2–3 Rares", "+2–3 Rares"),
    "TowerAdditionalAzmeriWisp1": ("+1 Azmeri-Geist", "+1 Azmeri Spirit", "+1 Azmeri Spirit"),
    "TowerAdditionalEssence1": ("+1 Essenz", "+1 Essence", "+1 Essence"),
    "TowerAdditionalEssenceChance": ("Essenz-Chance", "Essence chance", "Essence chance"),
    "TowerAdditionalExileChance": ("Verbannten-Chance", "Rogue Exile chance", "Rogue Exile chance"),
    "TowerAdditionalShrine1": ("+1 Schrein", "+1 Shrine", "+1 Shrine"),
    "TowerAdditionalShrineChance": ("Schrein-Chance", "Shrine chance", "Shrine chance"),
    "TowerAdditionalSpiritChance": ("Azmeri-Chance", "Azmeri chance", "Azmeri chance"),
    "TowerAdditionalStoneCircle": ("+1 Beschwörkreis", "+1 Summon. Circle", "+1 Summon. Circle"),
    "TowerAdditionalStrongbox1": ("+1 Tresor", "+1 Strongbox", "+1 Strongbox"),
    "TowerAdditionalStrongboxChance": ("Tresor-Chance", "Strongbox chance", "Strongbox chance"),
    "TowerAdditionalExile1": ("+1 Abtrünniger", "+1 Rogue Exile", "+1 Rogue Exile"),
    "TowerBreachAdditionalRares": ("Seltene in Rissen", "Rares in Breaches", "Rares in Breaches"),
    "TowerBreachBossChance": ("Vruun-Chance", "Vruun chance", "Vruun chance"),
    "TowerBreachHivebloodQuantity": ("Mehr Schwarmblut", "More Hiveblood", "More Hiveblood"),
    "TowerBreachMonsterQuantity": ("Riss-Gruppen", "Breach Pack Size", "Breach Pack Size"),
    "TowerBreachRareMonsterPotency": ("Riss-Schlagkraft", "Rare Effectiveness", "Rare Effectiveness"),
    "TowerBreachWombgiftLevelChance": ("Fruchtkeim-Stufe", "Wombgift level", "Wombgift level"),
    "TowerBreachWombgiftQuantity": ("Mehr Fruchtkeime", "More Wombgifts", "More Wombgifts"),
    "TowerDeliriumAdditionalShardsChance": ("Spiegel-Splitter", "More Mirror Shards", "More Mirror Shards"),
    "TowerDeliriumBossChance": ("Einzigartige Bosse", "Unique Bosses", "Unique Bosses"),
    "TowerDeliriumDoodadsIncrease": ("Mehr Spiegel", "Fracturing Mirrors", "Fracturing Mirrors"),
    "TowerDeliriumFogDissipationDelayNew": ("Nebel hält länger", "Fog lasts longer", "Fog lasts longer"),
    "TowerDeliriumFogPersistence": ("Langsamer Nebel", "Fog fades slower", "Fog fades slower"),
    "TowerDeliriumMonsterSplinterIncrease": ("Splitter-Stapel", "Splinter stacks", "Splinter stacks"),
    "TowerDeliriumPackSizeIncrease": ("Delirium-Gruppen", "Delirium Pack Size", "Delirium Pack Size"),
    "TowerDeliriumRareMonsterPause": ("Spiegeltimer-Pause", "Mirror Timer pause", "Mirror Timer pause"),
    "TowerDroppedGoldIncrease1": ("Mehr Gold", "More Gold", "More Gold"),
    "TowerDroppedItemRarityIncrease1": ("Item-Seltenheit", "Item Rarity", "Item Rarity"),
    "TowerExperienceGainIncrease1": ("Mehr Erfahrung", "More Experience", "More Experience"),
    "TowerExpedition2RunicModPassoverChance": ("+1 Runen-Mod", "+1 Runic Modifier", "+1 Runic Modifier"),
    "TowerExpeditionAdditionalSentinels": ("Verisium-Wächter", "Verisium Sentries", "Verisium Sentries"),
    "TowerExpeditionBuriedStrongboxes": ("Vergrabene Tresore", "Buried Strongboxes", "Buried Strongboxes"),
    "TowerExpeditionChanceForTwinnedElites": ("Runenmonster ×2", "Runic Monsters ×2", "Runic Monsters ×2"),
    "TowerExpeditionChanceForVerisiumRemnant": ("Verisium-Relikt", "Verisium Remnant", "Verisium Remnant"),
    "TowerExpeditionExplosionRadius": ("Größere Sprengung", "Larger Explosions", "Larger Explosions"),
    "TowerExpeditionFrozenBosses": ("+1 Boss im Eis", "+1 Boss in Ice", "+1 Boss in Ice"),
    "TowerExpeditionIncreasedMonsterRarity": ("Seltenere Monster", "Expedition Rarity", "Expedition Rarity"),
    "TowerExpeditionIncreasedVerisium": ("Mehr Verisium", "More Verisium", "More Verisium"),
    "TowerExpeditionLogbookIncrease": ("Mehr Logbücher", "More Logbooks", "More Logbooks"),
    "TowerExpeditionRunicMonsters": ("Mehr Runenmonster", "Runic Monsters", "Runic Monsters"),
    "TowerExpeditionUnearthedRares": ("Seltene zuerst", "Rares first", "Rares first"),
    "TowerExpeditionVaalRemnants": ("Vaal-Relikte", "Vaal Relics", "Vaal Relics"),
    "TowerIncursionBossChance": ("Einzigartiger Vaal", "Unique Vaal", "Unique Vaal"),
    "TowerIncursionExtraPacks": ("+1 Monstergruppe", "+1 Monster Pack", "+1 Monster Pack"),
    "TowerIncursionExtraPacksChance": ("Extra-Gruppen", "Extra Packs", "Extra Packs"),
    "TowerIncursionPackSize": ("Leuchtfeuer-Gruppe", "Beacon Pack Size", "Beacon Pack Size"),
    "TowerIncursionRareChestChance": ("Seltene Truhen", "Rare Chests", "Rare Chests"),
    "TowerIncursionSecondaryEncounters": ("Extra-Monster", "Extra Monsters", "Extra Monsters"),
    "TowerIncursionTokenChance": ("Extra-Kristall", "Extra Crystal", "Extra Crystal"),
    "TowerMagicPackIncrease1": ("Magische Monster", "Magic Monsters", "Magic Monsters"),
    "TowerMapAdditionalModifier": ("+1 Modifikator", "+1 Map Modifier", "+1 Map Modifier"),
    "TowerMapAdditionalUniqueMonsterModifier": ("Einzigartige +Mod", "Unique Monster Mod", "Unique Monster Mod"),
    "TowerMapBossAdditionalEssence": ("+1–2 Essenzen", "+1–2 Essences", "+1–2 Essences"),
    "TowerMapBossAdditionalShrine": ("+1–2 Schreine", "+1–2 Shrines", "+1–2 Shrines"),
    "TowerMapBossAdditionalSpirit": ("+1–2 Azmeri", "+1–2 Azmeri", "+1–2 Azmeri"),
    "TowerMapBossAdditionalStrongbox": ("+1–2 Tresore", "+1–2 Strongboxes", "+1–2 Strongboxes"),
    "TowerMapBossExperience": ("Boss-Erfahrung", "Boss Experience", "Boss Experience"),
    "TowerMapBossQuantity": ("Boss-Itemmenge", "Boss Item Quantity", "Boss Item Quantity"),
    "TowerMapBossRarity": ("Boss-Seltenheit", "Boss Item Rarity", "Boss Item Rarity"),
    "TowerMapBossWaystoneChance": ("Boss-Wegsteine", "Boss Waystones", "Boss Waystones"),
    "TowerMapDroppedMapsIncrease": ("Mehr Wegsteine", "More Waystones", "More Waystones"),
    "TowerMonsterEffectiveness1": ("Schlagkraft", "Effectiveness", "Effectiveness"),
    "TowerMonsterRarityIncrease1": ("Monsterseltenheit", "Monster Rarity", "Monster Rarity"),
    "TowerPackSizeIncrease1": ("Gruppengröße", "Pack Size", "Pack Size"),
    "TowerRareChestCount1": ("+2–3 Truhen", "+2–3 Rare Chests", "+2–3 Rare Chests"),
    "TowerRarePackIncrease1": ("Seltene Monster", "Rare Monsters", "Rare Monsters"),
    "TowerRitualAdditionalReroll": ("Gaben neu würfeln", "Rerolling Favours", "Rerolling Favours"),
    "TowerRitualChanceForNoCost": ("Gratis-Gaben", "Free Favours", "Free Favours"),
    "TowerRitualDeferCostIncrease": ("Billig aufbewahren", "Cheaper Deferring", "Cheaper Deferring"),
    "TowerRitualDeferSpeed": ("Gaben früher", "Favours sooner", "Favours sooner"),
    # The two names of the client are swapped against what their lines say (1.0.0.5.2).
    "TowerRitualMagicMonsters": ("Seltene im Ritual", "Rares in Rituals", "Rares in Rituals"),
    "TowerRitualOmenChance": ("Omen-Chance", "Omen chance", "Omen chance"),
    "TowerRitualRareMonsters": ("Magische im Ritual", "Magic in Rituals", "Magic in Rituals"),
    "TowerRitualRerollCostIncrease": ("Billig würfeln", "Cheaper Rerolls", "Cheaper Rerolls"),
    "TowerRitualTributeIncrease": ("Mehr Tribut", "More Tribute", "More Tribute"),
    "TowerStoneCircleChance": ("Kreis-Chance", "Circle chance", "Circle chance"),
    "TowerDeliriumDifficultyIncrease": ("Mehr Deliriösität", "More Deliriousness", "More Deliriousness"),
}


def short_name(mod, language, data=None):
    """The modifier's short name for the chip; one without its own its line without numbers, cut to SHORT_LIMIT."""
    if mod in SHORT_NAMES:
        return display_label(SHORT_NAMES[mod], language)
    line = re.sub(NUMBERS, " ", " ".join(mod_lines(mod, language, data)))
    line = re.sub(r"\s+", " ", line).strip()
    return line if len(line) <= SHORT_LIMIT else line[:SHORT_LIMIT - 1].rstrip() + "…"


def base_league(base, language, data=None):
    """The base's league as the chip names it: "Delirium" for a Delirium-Tafel or Delirium Tablet."""
    name = base_name(base, language, data)
    return name.removesuffix("-Tafel").removesuffix(" Tablet")


def price_in(amount, currency, unit, rates):
    """A price in another currency by the price check's exchange rates (each currency's value in one unit, as
    market_exchange_rates gives them); None where they do not tell."""
    if currency == unit:
        return float(amount)
    have, want = (rates or {}).get(currency), (rates or {}).get(unit)
    if not all(type(value) in (int, float) and value > 0 for value in (have, want)):
        return None
    return float(amount) * have / want


def price_tier(amount, currency, rates):
    """"great" from GREAT_DIVINE Divine Orbs, "good" from GOOD_CHAOS Chaos Orbs, by the live exchange rates; None
    below, and where the rates do not tell (a price in Exalted Orbs without them)."""
    divines = price_in(amount, currency, DIVINE, rates)
    if divines is not None and divines >= GREAT_DIVINE * (1 - 1e-9):
        return "great"
    chaos = price_in(amount, currency, CHAOS, rates)
    return "good" if chaos is not None and chaos >= GOOD_CHAOS * (1 - 1e-9) else None


@dataclass(frozen=True)
class Chip:
    """The price check's word on a copied tablet: its tier ("good" or "great"), why as (German, Hybrid, English) or
    empty, and for a great one the Atlas goal it fits best (fits), None without one."""
    tier: str
    reason: tuple = ()
    goal: str | None = None

    @property
    def sell(self):
        """A great tablet carries the second chip: better sold or used on purpose than slotted in at random."""
        return self.tier == "great"


def tablet_chip(tablet, price=None, rates=None, *, reliable=False, searching=False, data=None):
    """The chip of a copied tablet in the price check; None for none.

    `price` (amount, currency) is the low end of what the price check found for this very item, `reliable` whether it
    found enough comparable listings to say so (its badge "Sicher" or "Mittel"). A reliable price alone decides. Without
    one only the Delirium base counts (VALUABLE_BASES): a Delirium tablet with every use left is a good one, as long as
    the price check is not still searching (`searching`) and no listing it found lies below the bound."""
    if tablet is None:
        return None
    data = data or load_tablets()
    by_base = tablet.base in VALUABLE_BASES
    if price is not None and reliable:
        tier = price_tier(*price, rates)
    elif (searching or not by_base or tablet.uses is None or tablet.uses < data.get("uses", 10)
          or price is not None and price_tier(*price, rates) is None):
        return None
    else:
        tier = "good"
    if tier is None:
        return None
    sought = [mod for mod in tablet.mods if sought_after(mod, data)]
    if sought and (price is not None and reliable):
        # The dearest sought-after modifier on it, the first one of equal value.
        top = max(sought, key=lambda mod: market_value(mod, data) or 0)
        reason = tuple(short_name(top, language, data) for language in ("de", "hybrid", "en"))
    elif by_base:
        reason = tuple(base_league(tablet.base, language, data) for language in ("de", "hybrid", "en"))
    else:
        reason = ()
    found = fits(tablet) if tier == "great" else []
    return Chip(tier, reason, found[0][0] if found else None)


def chip_text(chip, language):
    """(the chip's tier, its reason or "") in the language."""
    return text(f"chip_{chip.tier}", language), display_label(chip.reason, language) if chip.reason else ""


def sell_tip(chip, language):
    """The tooltip of the second chip: rarely worth slotting in at random, better sold or used for its goal."""
    goal = ""
    if chip.goal:
        from poe2_map_advice import goal_label  # poe2_map_advice reads this module

        goal = text("sell_goal", language, goal=goal_label(chip.goal, language))
    return text("sell_tip", language, goal=goal)
