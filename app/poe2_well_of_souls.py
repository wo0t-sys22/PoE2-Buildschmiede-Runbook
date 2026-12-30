"""What the Well of Souls can offer for an item whose desecrated modifier is still hidden.

The game copies such an item with a placeholder line ("Desecrated Suffix") and shows the three offers only in
its own window, so they cannot be copied one by one. This module lists the whole pool the offers come from:
the crafting simulator's reveal rules (`_reveal_pool`), minus the modifier groups the item already carries.

A unique that drops with several hidden modifiers (Heart of the Well: two prefixes, two suffixes) reveals them one by
one, each from a pool of its own (app/poe2_well_uniques.json, tools/import_well_uniques.py): `well_steps` says which
of them is next and which the item already shows.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import re

import poe2_crafting_engine as engine
from poe2_build_items import display_lines
from poe2_item_actions import _affix_template, _market_modifier, _stat_template, market_affix_side
from poe2_lexicon import catalogue
from poe2_trade_interest import desirable


VEILED = {"desecrated prefix": "prefix", "desecrated suffix": "suffix",
          "entweihtes präfix": "prefix", "entweihtes suffix": "suffix"}
SHOWN = 3
# A roll range in either language, "(6-6.9)" or "(6—6,9)".
RANGE = re.compile(r"\(([+-]?\d+(?:[.,]\d+)?)\s*[-–—]\s*([+-]?\d+(?:[.,]\d+)?)\)")
# The data has no real spawn weight for the lich-bound desecrated rows, only a placeholder of 1. Their part of the draw
# is a guess (engine.reveal_weights), so they show no chance of their own.
UNKNOWN_WEIGHT = 1


VALUE = re.compile(RANGE.pattern + r"|[+-]?\d+(?:[.,]\d+)?")


def tier_values(lines):
    """The roll values of a tier in short: "16–20", "5–6 / 9–11" or a fixed "3"."""
    values = [f"{match[1]}–{match[2]}" if match[1] else match[0].lstrip("+")
              for line in lines for match in VALUE.finditer(line)]
    return " / ".join(values)


def veiled_side(line):
    """"prefix" or "suffix" for the game's placeholder of a hidden desecrated modifier, else ""."""
    return VEILED.get(" ".join(line.casefold().split()), "")


def veiled_sides(item):
    """Sides of the hidden desecrated modifiers of a parsed item, in item order."""
    return tuple(side for _, line in item.market_modifiers or () if (side := veiled_side(line)))


@lru_cache(maxsize=32)
def _line_groups(profile):
    """{stat template: modifier groups} for the base, from the game's English and German tier texts."""
    db = engine.bench()
    by_tier = {}
    index = defaultdict(set)
    for ident in db.profiles.get(profile, ()):
        family = db.family(ident)
        for tier in family["tiers"]:
            by_tier[str(tier["id"])] = family["group"]
            for line in tier["lines"]:
                index[_stat_template(line)].add(family["group"])
    record = catalogue().get("profiles", {}).get(profile)
    for _, _, families in record[4] if record else ():
        for _, variants in families:
            for variant in variants:
                if group := by_tier.get(str(variant[8])):
                    for line in (*variant[4], *variant[5]):
                        index[_stat_template(line)].add(group)
    return index


@lru_cache(maxsize=32)
def _german_lines(profile):
    """{tier id: German tier lines} from the affix database, for the tiers it lists."""
    record = catalogue().get("profiles", {}).get(profile)
    return {str(variant[8]): tuple(variant[5]) for _, _, families in (record[4] if record else ())
            for _, variants in families for variant in variants if variant[5]}


@lru_cache(maxsize=32)
def _tier_groups(profile):
    """{(side, stat templates of all lines of a tier): modifier groups} for the base, English and German."""
    db = engine.bench()
    german = _german_lines(profile)
    index = defaultdict(set)
    for ident in db.profiles.get(profile, ()):
        family = db.family(ident)
        for tier in family["tiers"]:
            for lines in (tier["lines"], german.get(str(tier["id"]))):
                if lines:
                    index[family["side"], tuple(sorted(map(_stat_template, lines)))].add(family["group"])
    return index


def _headed_groups(item, profile):
    """({group: side}, their lines) of the modifiers the headers of advanced text hold together: "% Evasion Rating" alone
    is another modifier than the same line beside "Life", and only the whole modifier tells them apart (Fabi's gloves,
    26.12.2026)."""
    affixes = defaultdict(list)
    for kind, side, name, corrupted, line in item.headers:
        if kind == "explicit" and side and name and not corrupted and not veiled_side(line):
            affixes[side.casefold(), name].append(line)
    rows, named, open_lines = {}, set(), set()
    for (side, _), lines in affixes.items():
        found = _tier_groups(profile).get((side, tuple(sorted(map(_affix_template, lines)))), ())
        if len(found) == 1:
            rows[next(iter(found))] = side
            named.update(lines)
        else:
            open_lines.update(lines)
    return rows, named - open_lines


def _occupied(item, profile):
    """{group: side} of the item's other explicit modifiers: by their headers where these name one group of the base,
    else each line whose text names exactly one."""
    groups = _line_groups(profile)
    sides = {(side.casefold(), line) for _, side, _, _, line in item.headers if side}
    rows, named = _headed_groups(item, profile)
    for kind, line in item.market_modifiers or ():
        if kind not in ("explicit", "desecrated", "crafted", "fractured") or veiled_side(line) or line in named:
            continue
        found = groups.get(_affix_template(line), set())
        if len(found) != 1:
            continue
        side = next((side for side, text in sides if text == line), "") or market_affix_side(item, line).casefold()
        rows.setdefault(next(iter(found)), side)
    return rows


def shown_chances(weights, draws=SHOWN):
    """Chance that each group is among the offers: three weighted draws without putting a group back (`draws` for
    the part of the offers a pool fills)."""
    total = sum(weights)
    chances = [0.0] * len(weights)

    def draw(chance, rest, taken, left):
        for index, weight in enumerate(weights):
            if index in taken or not weight:
                continue
            share = chance * weight / rest
            chances[index] += share
            if left > 1 and rest - weight > 0:
                draw(share, rest - weight, taken | {index}, left - 1)

    if total > 0:
        draw(1.0, total, frozenset(), min(draws, sum(1 for weight in weights if weight)))
    return chances


BREACH_SOURCE = "Breach Desecration"


def breach_possible(item):
    """Whether a Breach desecration (the pink one) has modifiers of its own for the item's base: rings, amulets and
    belts (tools/import_breach_desecration.py)."""
    db = engine.bench()
    base = db.bases.get(getattr(item, "base", None))
    return bool(base and db.breach.get(base.get("profile")))


# ---- uniques whose hidden modifiers the well reveals from a pool of their own

UNIQUES_FILE = Path(__file__).with_name("poe2_well_uniques.json")
# A note in brackets at the end of a modifier line, without a number: "(desecrated)", "(entweiht)".
NOTE = re.compile(r"\s*\([^\d()]*\)\s*$")


@lru_cache(maxsize=1)
def well_uniques():
    """{English name: record} of the uniques with hidden modifiers of their own (tools/import_well_uniques.py):
    German name, base, hidden modifiers per side and the pool per side; {} without the file."""
    try:
        return json.loads(UNIQUES_FILE.read_bytes()).get("uniques", {})
    except (OSError, ValueError):
        return {}


def well_unique(item):
    """(English name, record) of a unique whose hidden modifiers the well reveals from its own pool; (None, None) for
    any other item. A German copy names it in German ("Herz des Abgrunds")."""
    if item is None or getattr(item, "rarity", "") != "unique":
        return None, None
    names = {getattr(item, "unique", "") or "", getattr(item, "title", "") or ""}
    for name, record in well_uniques().items():
        if name in names or record.get("de") in names:
            return name, record
    return None, None


@lru_cache(maxsize=8)
def _unique_index(name):
    """{stat template: (side, pool entry)} of a unique's pool, its English and German wording."""
    record = well_uniques().get(name, {})
    index = {}
    for side in engine.SIDES:
        for entry in record.get(side, ()):
            for lines in (entry["lines"], entry.get("de") or ()):
                if len(lines) == 1:
                    index.setdefault(_template(lines[0]), (side, entry))
    return index


def unique_revealed(item, name=None):
    """(side, pool entry, line as the item shows it) of each modifier of the unique's own pool the item already shows,
    in item order: what the well revealed before."""
    if name is None:
        name, _ = well_unique(item)
    if not name:
        return ()
    index = _unique_index(name)
    found, seen = [], set()
    for _, line in getattr(item, "market_modifiers", None) or ():
        # A note behind the line, "(desecrated)" or its German, is not part of the wording.
        hit = index.get(_affix_template(NOTE.sub("", line)))
        if hit and hit[1]["id"] not in seen:
            seen.add(hit[1]["id"])
            found.append((hit[0], hit[1], line))
    return tuple(found)


@dataclass(frozen=True)
class WellSteps:
    """Where an item stands at the well: the modifiers it shows that the well revealed (`revealed`, (side, pool entry,
    line) of a unique's own pool; a rare's "(desecrated)" lines as (side "", None, line)) and the sides still hidden,
    in item order. `unique`: the English name of a unique with a pool of its own."""
    revealed: tuple
    hidden: tuple
    unique: str = ""

    @property
    def total(self):
        return len(self.revealed) + len(self.hidden)

    @property
    def number(self):
        """The number of the modifier the well reveals next, counted from 1."""
        return len(self.revealed) + 1

    @property
    def several(self):
        """Whether the item hides or hid more than one modifier: the helper shows its progress."""
        return self.total > 1


def well_steps(item):
    """The WellSteps of a parsed item."""
    if item is None:
        return WellSteps((), ())
    name, _ = well_unique(item)
    hidden = veiled_sides(item)
    if name:
        return WellSteps(unique_revealed(item, name), hidden, name)
    revealed = tuple(("", None, line) for kind, line in item.market_modifiers or () if kind == "desecrated")
    return WellSteps(revealed, hidden)


def _unique_outlook(item, name, record, side, language):
    """reveal_outlook for a unique with a pool of its own: each modifier one entry of one tier (the unique rolls it
    within its range), without the modifiers of weight 0 and the families the item already shows. The client keeps
    no real weights (only 0 or 1): the chance stays unknown."""
    shown = {entry["family"] for _, entry, _ in unique_revealed(item, name)}
    outlook = []
    for entry in record.get(side, ()):
        if not entry.get("weight") or entry["family"] in shown:
            continue
        english = tuple(" ".join(line.split()) for line in entry["lines"])
        lines = (tuple(" ".join(line.split()) for line in entry["de"]) if language == "de" and entry.get("de")
                 else english)
        label = " / ".join(" ".join(RANGE.sub("#", line).split()) for line in lines)
        trade = _market_modifier("explicit", english[0], item.category) if len(english) == 1 else None
        if trade is not None and ("|" in trade.id or trade.alternatives):
            trade = None
        words = " ".join((entry["family"], label, *english, *lines))
        tier = {"t": 1, "ilvl": 1, "weight": 1, "share": 1.0, "lines": lines, "id": entry["id"], "english": english,
                "family": entry["id"]}
        outlook.append({"group": entry["id"], "name": entry["family"], "label": label,
                        "search": " ".join(words.casefold().split()), "desecrated": True, "breach": False,
                        "unique": name, "desirable": False, "weight": 1, "chance": None, "tiers": (tier,),
                        "above": (), "trade": replace(trade, text=label) if trade else None})
    outlook.sort(key=lambda entry: entry["label"].casefold())
    return tuple(outlook)


def reveal_outlook(item, side, language="en", floor=0, breach=False):
    """The groups the Well of Souls can offer for one hidden side, most likely first.

    `breach`: the hidden modifier is a Breach desecration (pink). Its own modifiers join the pool as entries of their
    own ("breach": True); as Fabi's Iron Ring showed (18.12.2026: one of them beside two usual ones), one offer comes
    from them and two from the usual pool. That split is an assumption until more readings confirm it.

    Each entry carries the group's tiers for the item level (best first) with each tier's share of the group,
    the better tiers the item level does not reach yet ("above"), its chance to be among the three offers and a
    trade filter where the market knows the stat. `floor` is the minimum tier level of an Ancient bone (40); the
    ordinary bones use 0.
    """
    name, record = well_unique(item)
    if record is not None:
        return _unique_outlook(item, name, record, side, language) if side in engine.SIDES else ()
    db = engine.bench()
    base = db.bases.get(item.base)
    if not base or not item.item_level or side not in engine.SIDES:
        return ()
    profile = base.get("profile")
    members = defaultdict(list)
    for ident in db.profiles.get(profile, ()):
        members[db.family(ident)["group"]].append(ident)
    mods = [{"group": members[group][0], "tier": "", "t": None, "side": row_side, "kind": "explicit", "rolls": []}
            for group, row_side in _occupied(item, profile).items() if row_side in engine.SIDES and members[group]]
    draft = {"base": item.base, "level": item.item_level, "rarity": "rare", "mods": mods, "omens": [],
             "pending": None, "quality": 0}
    groups = defaultdict(list)
    for row in engine.reveal_weights(engine._reveal_pool(draft, db, side, floor, False, breach=breach)):
        # A Breach modifier stays apart from a usual one of the same exclusion group: it is drawn from its own pool.
        key = db.family(row["group"])["group"]
        groups[f"breach:{key}" if row["source"] == BREACH_SOURCE else key].append(row)
    if not groups:
        return ()
    keys = tuple(groups)
    weights = [sum(row["tier"].get("weight") or 0 for row in groups[key]) for key in keys]
    pink = [key.startswith("breach:") for key in keys]
    if any(pink):
        usual = shown_chances([0 if own else weight for own, weight in zip(pink, weights)], SHOWN - 1)
        own = shown_chances([weight if own else 0 for own, weight in zip(pink, weights)], 1)
        chances = [mine if flag else other for flag, mine, other in zip(pink, own, usual)]
    else:
        chances = shown_chances(weights)
    german = _german_lines(profile) if language == "de" else {}
    outlook = []

    def shown(tier, share):
        lines = (german.get(str(tier["id"])) or (tuple(tier["de"]) if language == "de" and tier.get("de") else None)
                 or display_lines(tier["lines"], language))
        return {"t": tier["t"], "ilvl": tier["ilvl"], "weight": tier.get("weight") or 0, "share": share,
                "lines": tuple(" ".join(line.split()) for line in lines), "id": str(tier["id"]),
                "english": tuple(" ".join(line.split()) for line in tier["lines"])}

    for key, weight, chance in zip(keys, weights, chances):
        rows = sorted(groups[key], key=lambda row: (row["tier"]["t"], -row["tier"]["ilvl"]))
        guessed = [row["source"] in engine.ABYSS or row["tier"].get("weight") == UNKNOWN_WEIGHT for row in rows]
        unknown = all(guessed)
        # Which tier the offer rolls once the modifier is drawn: its weight within the group.
        tiers = [dict(shown(row["tier"], None if unknown or not weight or row["source"] in engine.ABYSS
                            else (row["tier"].get("weight") or 0) / weight), family=row["group"]) for row in rows]
        reached = {(row["group"], str(row["tier"]["id"])) for row in rows}
        above = {(tier["t"], str(tier["id"])): (ident, tier) for ident in dict.fromkeys(row["group"] for row in rows)
                 for tier in db.family(ident)["tiers"]
                 if (ident, str(tier["id"])) not in reached and tier["ilvl"] > item.item_level
                 and (tier.get("weight") or 0) > 0}
        english = rows[0]["tier"]["lines"]
        trade = _market_modifier("explicit", english[0], item.category) if len(english) == 1 else None
        if trade is not None and ("|" in trade.id or trade.alternatives):
            trade = None
        label = " / ".join(" ".join(RANGE.sub("#", line).split()) for line in tiers[0]["lines"])
        name = db.family(rows[0]["group"])["name"]
        words = " ".join((name, label, *english, *(line for tier in tiers for line in tier["lines"])))
        outlook.append({"group": key, "name": name, "label": label, "search": " ".join(words.casefold().split()),
                        "desecrated": all(row["source"] == "Desecrated Modifiers" for row in rows),
                        "breach": all(row["source"] == BREACH_SOURCE for row in rows),
                        # Buyers of this item class look for it first (the item check's interest matrix).
                        "desirable": desirable(item.category, " ".join(english)),
                        "weight": weight, "chance": None if unknown else chance, "tiers": tuple(tiers),
                        "above": tuple(dict(shown(tier, None), family=ident)
                                       for _, (ident, tier) in sorted(above.items(), key=lambda item: item[0][0])),
                        "trade": replace(trade, text=label) if trade else None})
    # The Breach modifiers first: one of the three offers is one of them, their weights are unknown.
    outlook.sort(key=lambda entry: (not entry["breach"], entry["chance"] is None, -(entry["chance"] or 0),
                                    entry["label"].casefold()))
    return tuple(outlook)


# Tier colours of the expanded table: T1 gold down to T5 blue, weaker tiers grey (Fabi's choice A, 17.12.2026).
TIER_COLORS = {1: "#f2c55c", 2: "#d9cf6c", 3: "#a9d17d", 4: "#7fc9a6", 5: "#74b3d6"}
WEAK_TIER_COLOR = "#8a93a0"
# Rows before the weak tiers share one line: at least this many, and every tier up to T5.
SINGLE_TIERS = 3
NUMBER = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def tier_color(tier):
    return TIER_COLORS.get(tier, WEAK_TIER_COLOR)


def _span(values):
    """One range over several tier values, "5–20"; tiers of more than one roll show their ends, "5–8 … 17–20"."""
    numbers = []
    for value in values:
        parts = value.split("–")
        if not all(NUMBER.match(part) for part in parts):
            return f"{values[-1]} … {values[0]}" if len(values) > 1 else values[0]
        numbers.extend(float(part.replace(",", ".")) for part in parts)
    low, high = min(numbers), max(numbers)

    def text(number):
        return f"{number:g}".replace(".", ",") if "," in "".join(values) else f"{number:g}"

    return text(low) if low == high else f"{text(low)}–{text(high)}"


def _tier_row(tiers, *, locked=False):
    values = [tier_values(tier["lines"]) for tier in tiers]
    first, last = tiers[0]["t"], tiers[-1]["t"]
    levels = sorted(tier["ilvl"] for tier in tiers)
    shares = [tier["share"] for tier in tiers]
    return {"label": f"T{first}" if first == last else f"T{first}–T{last}", "t": first,
            "value": values[0] if len(values) == 1 else _span(values),
            "ilvl": str(levels[0]) if len(levels) == 1 or locked else f"{levels[0]}–{levels[-1]}",
            "share": None if locked or any(share is None for share in shares) else sum(shares),
            "locked": locked, "tiers": tuple(tiers)}


def tier_table(entry, *, every=False):
    """The rows of the tier table of one offer, best first: the tiers above the item level (struck, "too high"),
    the reachable ones, and the weak tiers from T6 on in one row unless `every` asks for each."""
    rows = []
    above = entry.get("above", ())
    if above:
        # The next tier up stands alone: it shows the item level that would reach it.
        if len(above) > 1:
            rows.append(_tier_row(above[:-1], locked=True))
        rows.append(_tier_row(above[-1:], locked=True))
    tiers = list(entry["tiers"])
    single = len(tiers) if every else max(SINGLE_TIERS, sum(1 for tier in tiers if tier["t"] <= 5))
    if len(tiers) - single < 2:
        single = len(tiers)
    rows.extend(_tier_row([tier]) for tier in tiers[:single])
    if tiers[single:]:
        rows.append(_tier_row(tiers[single:]))
    return rows


# The sections "show all" lists the pool in (Fabi, 18.12.2026: 27 modifiers in one list were hard to look through):
# (key, German, Hybrid, English), shown in this order unless a likelier one comes first.
POOL_SECTIONS = (
    ("resistances", "Widerstände", "Resistances", "Resistances"),
    ("attributes", "Attribute", "Attributes", "Attributes"),
    ("life", "Leben und Mana", "Life und Mana", "Life and mana"),
    ("defences", "Verteidigung", "Defences", "Defences"),
    ("damage", "Schaden und Fertigkeiten", "Damage und Skills", "Damage and skills"),
    ("ailments", "Zustände und Debuffs", "Ailments und Debuffs", "Ailments and debuffs"),
    ("movement", "Bewegung", "Movement", "Movement"),
    ("other", "Sonstiges", "Sonstiges", "Other"),
)
# (section, words of GGG's English wording): a modifier stands in the section of the first rule whose words its
# wording holds, else in "other". Life and mana come once before damage ("Leech … Damage as Life") and once after
# it ("Attack Damage while on Low Life"), damage before defences ("Spell Damage while on Full Energy Shield").
POOL_RULES = (
    ("resistances", ("resistance",)),
    ("ailments", ("duration on you", "bleeding on you", "freeze", "chill", "shock", "ignite", "poison",
                  "corrupted blood", "debuffs on you", "curse")),
    ("attributes", ("strength", "dexterity", "intelligence", "attribute")),
    ("life", ("leech", "recoup", "regenerat", "maximum life", "maximum mana", "life on kill", "mana on kill",
              "per enemy", "mana cost", "from mana")),
    ("damage", ("damage", "attack speed", "cast speed", "critical", "accuracy", "skill", "projectile", "spirit",
                "area of")),
    ("defences", ("armour", "evasion", "deflection", "energy shield", "block", "stun threshold",
                  "ailment threshold", "thorns")),
    ("life", ("life", "mana")),
    ("movement", ("movement speed", "dodge roll", "sprint")),
)


def pool_section(entry):
    """The key of the POOL_SECTIONS section a pool entry stands in, by the first line of GGG's English wording: a
    hybrid "#% increased Evasion Rating / +# to maximum Life" is a defence."""
    tiers = entry.get("tiers") or ()
    lines = (tiers[0].get("english") or tiers[0]["lines"]) if tiers else ()
    words = (lines[0] if lines else entry.get("label", "")).casefold()
    return next((key for key, needles in POOL_RULES if any(word in words for word in needles)), "other")


def tier_summary(entry):
    """(best tier "T2", its value, number of tiers, the weakest value) for the folded line."""
    tiers = entry["tiers"]
    return (f"T{tiers[0]['t']}", tier_values(tiers[0]["lines"]), len(tiers), tier_values(tiers[-1]["lines"]))


def tier_low(entry):
    """The least a pool entry can roll; of a line with two numbers the middle of their lowest values, as the Trade counts
    them. A group can hold tiers of another stat: only those worded like the best one, which names the filter, count."""
    def lines(tier):
        return tier.get("english") or tier["lines"]

    def wording(tier):
        return [_stat_template(line) for line in lines(tier)]

    lows = [[low for low, _ in _slots(lines(tier))] for tier in entry["tiers"]
            if wording(tier) == wording(entry["tiers"][0])]
    return min((sum(row) / len(row) for row in lows if row), default=0)


# ---- the three offers (the Well of Souls helper)

WELL_AREAS = {"well of souls", "brunnen der seelen"}
NUMBER_TEXT = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
# How close a read wording must come to the pool's (difflib ratio of the letters) when the OCR misread a letter or
# two ("Lightnlng", "darnage"): "Fire" and "Cold Resistance" stay apart (0.82).
LOOSE_MATCH = .9
# A wording the game prints longer than the pool knows it holds the pool's whole wording, at most a letter or two
# missing ("… Spirit Reservation Efficiency of Skills", Fabi's well 18.12.2026): COVERED of its letters are found,
# and the read line is still this much alike.
COVERED, COVERED_MATCH = .95, .8
# A misread changes a letter or two; it never puts a word into the middle of a wording. More letters than this between
# two found pieces of the pool's wording make another modifier: "30% increased Evasion and Energy Shield" is not
# "#% increased Energy Shield" (Fabi's body armour, 19.12.2026).
MOST_INSERTED = 2


def in_well_of_souls(location):
    """True while the game's log puts the player in the Well of Souls (server.get_location_status())."""
    if not location or not location.get("enabled", True):
        return False
    zone = " ".join(str(location.get("zone") or "").casefold().replace("’", "'").split()).removeprefix("the ")
    return zone in WELL_AREAS


def _number(text):
    return float(text.replace(",", "."))


@dataclass(frozen=True)
class WellOffer:
    """One modifier the Well of Souls offers for a hidden side: its group in the pool (the modifier id), its tier
    and the tier's roll ranges (`low`, `high`, one pair per number), with the tier's lines in the shown language and
    in English (the Trade's and the item text's). `rolled`: the numbers a reading of the game's window found, where
    they lie in the tier's ranges (the helper's bar); not part of what makes two offers the same."""
    side: str
    group: str
    tier: int
    tier_id: str
    low: tuple
    high: tuple
    lines: tuple
    english: tuple
    label: str
    rolled: tuple = field(default=(), compare=False)

    @property
    def values(self):
        return tier_values(self.lines)

    def holds(self, numbers):
        """True if the read numbers lie within this tier's ranges, in order; numbers of a line with fixed values
        ("retain 40% of Glory", "+3 to Level of all Minion Skills") count those as well."""
        pairs = tuple(zip(self.low, self.high))
        if len(numbers) != len(pairs):
            pairs = _slots(self.english or self.lines)
        return len(numbers) == len(pairs) and all(low <= number <= high for number, (low, high) in zip(numbers, pairs))


def _ranges(lines):
    pairs = [(_number(match[1]), _number(match[2])) for line in lines for match in RANGE.finditer(line)]
    return tuple(min(pair) for pair in pairs), tuple(max(pair) for pair in pairs)


def _holds(numbers, slots):
    return len(slots) == len(numbers) and all(low <= number <= high for number, (low, high) in zip(numbers, slots))


def _slots(lines):
    """(low, high) of every number of the lines, in order: a range's bounds, a fixed number twice."""
    slots = []
    for line in lines:
        for match in VALUE.finditer(line):
            if match[1] is not None:
                pair = (_number(match[1]), _number(match[2]))
                slots.append((min(pair), max(pair)))
            else:
                slots.append((_number(match[0]),) * 2)
    return tuple(slots)


def _read_text(line):
    """A modifier line as read: one space between words, a German decimal comma as a point."""
    return re.sub(r"(\d),(\d)", r"\1.\2", " ".join(line.split()))


def _template(line):
    return _stat_template(_read_text(RANGE.sub("#", line)))


def _loose(templates):
    """The letters of a modifier's templates, "#" for each number and "|" between its lines: what a misread letter
    changes least."""
    return "|".join("".join(char for char in text if char.isalpha() or char == "#") for text in templates)


def well_pool(item, side, language="en", floor=0, breach=False):
    """reveal_outlook with each modifier as its own entry: a group the well draws once can hold several modifiers
    ("+# to Level of all Melee Skills" and "… Minion Skills"), which the player tells apart by their wording.

    An entry of such a group gets the modifier's own wording, tiers and trade filter, the share of its tiers within
    the modifier and its chance to be offered (the group's chance times the modifier's share of the group);
    `group` is then the id of the modifier in the affix data and `exclusive` the group. Entries of one modifier
    stay as reveal_outlook gives them."""
    outlook = reveal_outlook(item, side, language, floor, breach)
    db = engine.bench()
    pool = []
    for entry in outlook:
        families = {}
        for row in entry["tiers"]:
            families.setdefault(row.get("family"), []).append(row)
        # One modifier: its affix-data family, with the families of the same wording ("Loads an additional bolt"
        # and "Loads 2 additional bolts" are one family's tiers; two families can share a wording).
        mods = {}
        for family, rows in families.items():
            mods.setdefault(tuple(_template(line) for line in rows[0]["english"]), []).extend(rows)
        if len(mods) < 2:
            pool.append(entry)
            continue
        for rows in mods.values():
            rows.sort(key=lambda row: (row["t"], -row["ilvl"]))
            members = {row.get("family") for row in rows}
            shares = [row["share"] for row in rows]
            share = None if None in shares else sum(shares)
            english = rows[0]["english"]
            label = " / ".join(" ".join(RANGE.sub("#", line).split()) for line in rows[0]["lines"])
            family = rows[0].get("family")
            name = db.family(family)["name"] if family else entry["name"]
            words = " ".join((name, label, *english, *(line for row in rows for line in row["lines"])))
            trade = _market_modifier("explicit", english[0], item.category) if len(english) == 1 else None
            if trade is not None and ("|" in trade.id or trade.alternatives):
                trade = None
            pool.append({**entry, "group": family or entry["group"], "exclusive": entry["group"], "name": name,
                         "label": label, "search": " ".join(words.casefold().split()),
                         "desirable": desirable(item.category, " ".join(english)),
                         "weight": entry["weight"] * share if share is not None else entry["weight"],
                         "chance": entry["chance"] * share if entry["chance"] is not None and share else None,
                         "tiers": tuple(dict(row, share=row["share"] / share if share else None) for row in rows),
                         "above": tuple(row for row in entry["above"] if row.get("family") in members),
                         "trade": replace(trade, text=label) if trade else None})
    pool.sort(key=lambda entry: (not entry.get("breach"), entry["chance"] is None, -(entry["chance"] or 0),
                                 entry["label"].casefold()))
    return tuple(pool)


def well_offer(outlook, side, group, tier=None, span=None, tier_id=None):
    """The offer of `group` from the pool at tier T`tier` (the tier `tier_id` where one modifier has two tiers of that
    number); without a tier the tier whose ranges hold `span` (a number, (low, high) or the numbers of a read line).
    None if the pool has no such modifier or tier."""
    entry = next((entry for entry in outlook if entry["group"] == group), None)
    if entry is None:
        return None
    if span is not None and not isinstance(span, (tuple, list)):
        span = (span,)
    for row in entry["tiers"]:
        low, high = _ranges(row["english"] or row["lines"])
        offer = WellOffer(side, group, row["t"], row.get("id", ""), low, high, row["lines"], row["english"],
                          entry["label"])
        if tier_id is not None:
            if row.get("id") == tier_id:
                return offer
        elif tier is not None:
            if row["t"] == tier:
                return offer
        elif span is not None:
            numbers = tuple(float(value) for value in span)
            # A (low, high) range of a one-number tier is that tier's own range.
            if offer.holds(numbers) or len(low) == 1 and len(numbers) == 2 and (low[0], high[0]) == numbers:
                return offer
    return None


def _middle(low, high):
    """The middle of a roll range, as a whole number where both ends are."""
    middle = (low + high) / 2
    if float(low).is_integer() and float(high).is_integer():
        return float(int(middle + .5))
    return round(middle, 1)


def offer_lines(item, offer, language, breach=False):
    """The offer's tier lines in another language (German for a German copy shown in English), None where the pool
    has no such tier."""
    for entry in well_pool(item, offer.side, language, breach=breach):
        if entry.get("group") == offer.group:
            row = next((row for row in entry.get("tiers", ()) if row.get("t") == offer.tier
                        and row.get("id", "") == offer.tier_id), None)
            return tuple(row["lines"]) if row and row.get("lines") else None
    return None


# The kind of an advanced copy's modifier header, '{ Suffix Modifier "of the Veil" }' → 'Suffix Modifier'.
HEADER_KIND = re.compile(r'^\{\s*(?P<kind>[^"{}()—]+?)\s*(?:["(—]|\}$)')


def taken_raw(raw, offer, german=None):
    """The item text once the well placed `offer`: its line in place of the first placeholder of its side, rolled as
    read, else to the middle of its range. A German copy gets the German line (`german`, else the offer's own where
    it is German) with decimal commas; an English line where there is none. In an advanced copy the placeholder's
    header loses the veiled modifier's name but stays, so the line is not read as part of the modifier above."""
    lines = raw.replace("\r\n", "\n").split("\n")
    index = next((index for index, line in enumerate(lines) if veiled_side(line.strip()) == offer.side), None)
    if index is None:
        return raw
    german_copy = lines[index].strip().casefold().startswith("entweiht")
    source = (german or (offer.lines if offer.lines != offer.english else None)) if german_copy else None
    local = source is not None
    source = source if local else offer.english
    values = list(offer.rolled) if len(offer.rolled) == len(offer.low) else [
        _middle(low, high) for low, high in zip(offer.low, offer.high)]

    def number(_):
        value = values.pop(0) if values else 0
        text = f"{value:g}"
        return text.replace(".", ",") if local else text

    placed = [RANGE.sub(number, line.replace("—", "-")) for line in source]
    header = lines[index - 1].strip() if index else ""
    kind = HEADER_KIND.match(header) if header.startswith("{") else None
    if kind:
        lines[index - 1:index + 1] = [f"{{ {kind['kind']} }}", *placed]
    elif header.startswith("{"):
        lines[index - 1:index + 1] = placed
    else:
        lines[index:index + 1] = placed
    return "\n".join(lines)


class WellChoices:
    """The offers the player picked for one hidden side: at most three, as the well shows them, each modifier once.

    The picks are made by hand (the pool, a tier, +) or come from a reading of the game's window (`fill`,
    `read_line`): both go through the same model.
    """

    def __init__(self, side, outlook):
        self.side, self.outlook = side, tuple(outlook)
        self.offers = []
        self._wordings = None

    @property
    def full(self):
        return len(self.offers) >= SHOWN

    def add(self, group, tier=None, span=None, tier_id=None):
        """Takes the offer in; an offer of the same modifier is replaced. None if the pool has no such tier or three
        other modifiers are already chosen."""
        offer = well_offer(self.outlook, self.side, group, tier, span, tier_id)
        if offer is None:
            return None
        numbers = (span,) if isinstance(span, (int, float)) else tuple(span or ())
        if numbers and len(numbers) == len(offer.low) and offer.holds(numbers):
            offer = replace(offer, rolled=tuple(float(number) for number in numbers))
        same = next((index for index, known in enumerate(self.offers) if known.group == group), None)
        if same is not None:
            self.offers[same] = offer
        elif self.full:
            return None
        else:
            self.offers.append(offer)
        return offer

    def remove(self, offer):
        self.offers = [known for known in self.offers if known != offer]

    def clear(self):
        self.offers = []

    def fill(self, readings):
        """Replaces the picks with up to three readings (modifier id, tier, value range[, tier id]); tier or range may
        be None. Returns the offers it could place, in order."""
        self.clear()
        for group, tier, span, *tier_id in list(readings)[:SHOWN]:
            self.add(group, tier, span, *tier_id[:1])
        return tuple(self.offers)

    def read_line(self, line):
        """(modifier id, tier, numbers) of a modifier line as the game prints it, "+72 to Evasion Rating" in either
        language (the lines of a hybrid modifier one below the other): the pool entry of the same wording and the
        tier whose ranges hold the numbers. None if no tier of the pool fits."""
        parts = [_read_text(part) for part in line.split("\n") if part.strip()]
        numbers = tuple(_number(value) for part in parts for value in NUMBER_TEXT.findall(part))
        templates = tuple(_stat_template(part) for part in parts)
        for known, slots, group, tier, _ in self._readable():
            if known == templates and _holds(numbers, slots):
                return group, tier, numbers
        return None

    def read_loosely(self, line):
        """(likeness, reading) of the pool's wording closest to a line the OCR misread a letter or two of, or that
        the game prints a little longer, with the numbers in the tier's ranges as read_line needs them; (0, None) if
        none comes within LOOSE_MATCH (or holds COVERED of a wording within COVERED_MATCH). A wording of other lines
        than the read one, or one the read line holds only with a word put in between (MOST_INSERTED), never fits."""
        parts = [_read_text(part) for part in line.split("\n") if part.strip()]
        numbers = tuple(_number(value) for part in parts for value in NUMBER_TEXT.findall(part))
        key = _loose(tuple(_stat_template(part) for part in parts))
        matcher, likeness, best = SequenceMatcher(None, autojunk=False), {}, (0, None)
        matcher.set_seq2(key)
        for _, slots, group, tier, wording in self._readable():
            if not _holds(numbers, slots) or wording.count("|") != key.count("|"):
                continue
            if wording not in likeness:
                matcher.set_seq1(wording)
                close = matcher.ratio() if matcher.quick_ratio() >= COVERED_MATCH else 0
                blocks = [block for block in matcher.get_matching_blocks() if block.size] if close else ()
                if LOOSE_MATCH > close >= COVERED_MATCH:
                    found = sum(block.size for block in blocks)
                    close = close if found >= COVERED * len(wording) else 0
                if close and any(after.b - before.b - before.size > MOST_INSERTED
                                 for before, after in zip(blocks, blocks[1:])):
                    close = 0
                likeness[wording] = close if close >= COVERED_MATCH else 0
            if likeness[wording] and likeness[wording] > best[0]:
                best = likeness[wording], (group, tier, numbers)
        return best

    def _readable(self):
        """(templates, number slots, modifier id, tier, letters) of every tier's wording in both languages, in pool
        order: built once, as a reading tries many lines."""
        if self._wordings is None:
            self._wordings = []
            for entry in self.outlook:
                for row in entry["tiers"]:
                    for lines in (row["lines"], row["english"]):
                        templates = tuple(_template(text) for text in lines)
                        self._wordings.append((templates, _slots(lines), entry["group"], row["t"], _loose(templates)))
        return self._wordings
