"""„Selber bauen“: an item filter from three questions, single rules and prices. No Tk; the windows build on it
(Fabi, 22.12.2026: "Reiter: A, C, D · Start: C · Farben: Wie FilterBlade").

What the player decides is a `Plan`; `build` turns it into the text of a complete filter; `roll_loot` shows sample
drops, judged by that very text. Who decides about an item, first to last:

    1. the Divine Orb: always the look of the filter below, nothing can change or hide it
    2. single rules (tab A), bases before classes before rarities, the newest first
    3. the price limit (tab D)
    4. the three questions (tab C) and the switches (tab D)

Uniques, Waystones and Uncut Gems are never hidden by the questions, only by their switch or a rule; quest items never
at all. A missing price means "show", unless the FilterBlade filter below knows the item by name and hides it.

    from poe2_item_filter_build import Plan, build, load_prices, pick_base, roll_loot, rule_for, write_plan

    plan = Plan.load(userdata / PLAN_FILE)             # a missing or broken file gives the default plan
    prices = load_prices(userdata)                     # the market prices on this PC, never the network
    source = pick_base(plan, filter_sources(folder))   # the player's FilterBlade filter, None without one
    document = read_filter(source.path) if source else None

    plan.place, plan.amount = "late", "little"         # PLACES, AMOUNTS
    plan.weapons, plan.defences = ("Daggers",), ("ev",)  # filter classes; kinds of poe2_item_filter_rules.DEFENCES
    plan.jewellery = JEWELLERY_CLASSES                 # nothing chosen in all three: every item counts as "mine"

    built = build(plan, document, prices, source_name=source.name if source else "")
    for drop in roll_loot(built, seed=3):              # drops[0] is the Divine Orb
        drop.name("hybrid"), drop.shown, drop.look.text, drop.look.size, drop.level, drop.why, drop.price
    write_plan(plan, built, folder, backups)           # "<plan.name>.filter"; then plan.save(...)

Over a FilterBlade filter the first `build` takes about 1.5 s, the next ones 0.1 s as long as they get the same
`document` object: keep it, and build away from the Tk thread. `same_filter(old, new)` tells whether writing is worth it.

Tab A: `rule_for(drop.item, "class", "hide")` makes the rule of a tile ("base", "class", "rarity"), `plan.put(rule)`
replaces the older rule of the same items, `plan.drop(rule.id)` takes it back; `rule.sound`, `.beam` and `.minimap`
are None (as the level has them), True or False. `built.level_of(item)` is the level an item has now. `is_divine(item)`
tells the window to lock its tiles.

Tab D: `built.settings` has every value the plan leaves open (None) worked out: `settings.min_price` in Exalted Orbs
and `settings.switches[key]` with `.on` and `.limit`. `step_limit(key, limit, +1)` is the next stop of a "+" button;
`plan.switches[key] = Switch(True, 82)` sets a value, `Switch()` gives it back to the questions. `price_count(built)`
gives (shown, priced) for the chip.

The look: with a FilterBlade filter in the game folder, looks and order come from it and the plan lies over it as in
poe2_item_filter_rules (own rules on top, prices and questions right before "[[0600]]"). Without one the Runbook writes
a filter of its own: its blocks are self-written, their look is Duo unless the plan names another colour set; sounds
and the top follow NeverSink's default style (MIT, see DRITTANBIETER.md). Unknown items are always shown at the end.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime
from functools import lru_cache
import gzip
import json
import logging
from operator import attrgetter
import os
from pathlib import Path
import random
import re
import threading
import time
from uuid import uuid4

from poe2_item_filter import (ACTIONS, COLOR_ACTIONS, RARITIES, RUNBOOK_MARK, FilterDocument,
                              ItemFacts, base_info, bases_of_class, class_name, condition_holds,
                              defence_kind, evaluate, parse_color, parse_filter, read_filter)
from poe2_item_filter_rules import (DEFENCE_CONDITIONS, DEFENCES, DIVINE, DIVINE_STYLE, GEAR_CLASSES, GEAR_RARITIES,
                                    JEWELLERY_CLASSES, PALETTES, RARITY_CLASSES, WEAPON_CLASSES, _insert_at,
                                    divine_block, divine_item, divine_lock_lines, divine_look, known_classes,
                                    load_saved, source_stamp, top_bases, write_filter)
from poe2_item_filter_rules import bases_line as _bases, classes_line as _classes
from poe2_item_filter_styles import DEFAULT_STYLE, saved_style, style_edits, styled_actions

PLAN_FILE = "poe2_item_filter_plan.json"
PLACES = ("campaign", "early", "late", "currency")
AMOUNTS = ("all", "much", "medium", "little", "expensive")
LEVELS = ("loud", "normal", "quiet", "hide")
SCOPES = ("base", "class", "rarity")
SWITCHES = ("gear", "uniques", "waystones", "gold", "gems", "bases", "jewels", "flasks")
AREA_LEVELS = {"campaign": 30, "early": 70, "late": 82, "currency": 82}  # the area a place is judged in
MAPS = 65  # AreaLevel of the first maps
NEVER = 6  # an Unidentified Item Tier no item has
NO_LEVEL = 101  # an item level no item has
CRAFT_DROP = 50  # normal gear below this drop level is not worth crafting on in maps; jewellery is, at any
CRAFT_LEVEL = 82  # the item level CRAFT_BASES are worth something from

WORN_ARMOUR = ("Body Armours", "Helmets", "Gloves", "Boots")  # judged by armour, evasion and energy shield
OFFHAND_CLASSES = ("Bucklers", "Targes", "Crest Shields", "Tower Shields", "Foci")
HAND_CLASSES = WEAPON_CLASSES + OFFHAND_CLASSES  # what Plan.weapons may hold
QUEST_CLASSES = ("Quest Items", "Instance Local Items")
FLASK_CLASSES = ("Life Flasks", "Mana Flasks", "Charms")
RELICS = ("Amphora Relic", "Coffer Relic", "Incense Relic", "Seal Relic", "Tapestry Relic", "Urn Relic",
          "Vase Relic")
FRAGMENT_CLASSES = ("Map Fragments", "Pinnacle Keys", "Vault Keys", "Expedition Logbook", "Tablet", "Wombgifts")
CURRENCY_CLASSES = ("Stackable Currency", "Augment", "Omen")
STACKING = CURRENCY_CLASSES + ("Map Fragments",)
# Judged by their own answers, never by the price of a base: uniques share theirs.
UNPRICED = GEAR_CLASSES + QUEST_CLASSES + FLASK_CLASSES + ("Jewels", "Relics", "Tablet", "Waystones")
DROPS = CURRENCY_CLASSES + FRAGMENT_CLASSES  # what a patch brings new kinds of
UNCUT = ("Uncut Skill Gem", "Uncut Spirit Gem", "Uncut Support Gem")
GOLD = "Gold"
PLAIN_JEWELS = ("Emerald", "Ruby", "Sapphire")  # the only jewels a question may hide; Time-Lost ones sell
TIMELOST = ("Time-Lost Diamond", "Time-Lost Emerald", "Time-Lost Ruby", "Time-Lost Sapphire")
# FilterBlade's exotic bases, for the Runbook's own filter: superexoticbases, kalandrabases and pseudocrafts1, then
# the calmer pseudocrafts2.
EXOTIC_BASES = (
    "Aberrant Sledge", "Absent Amulet", "Abyssal Signet", "Ancient Gauntlets", "Ancient Leggings", "Ancient Mail",
    "Ancient Visor", "Dusk Amulet", "Dusk Ring", "Glacial Fortress", "Gloam Amulet", "Gloam Ring", "Grasping Mail",
    "Heartwood Shortbow", "Loaded Belt", "Ornate Ringmail", "Pearlescent Amulet", "Penumbra Amulet", "Penumbra Ring",
    "Perching Staff", "Primal Markings", "Primordial Blade", "Refined Breach Ring", "Reflecting Staff", "Runic Fork",
    "Sacrificial Regalia", "Scarlet Pendant", "Tenebrous Amulet", "Tenebrous Crown", "Tenebrous Ring", "Twisted Wand",
    "Two-Stone Ring", "Venerable Defender", "Veridical Chain", "Warding Quarterstaff")
RARE_BASES = ("Biostatic Ring", "Corona Amulet", "Distorted Amulet", "Forking Belt", "Grasping Ring", "Invoking Belt",
              "Kinetic Ring", "Lament Amulet", "Mnemonic Ring", "Oneiric Ring", "Portent Amulet", "Sinew Belt",
              "Stalking Belt", "Twisted Amulet", "Vitalic Ring")
# Normal bases crafters pay for, for the Runbook's own filter: what FilterBlade's economy tier 1 named in more than one
# export of December 2026. Over a FilterBlade filter its own blocks count, whatever they name that day.
CRAFT_BASES = (
    "Ancestral Sword", "Ancestral Tiara", "Crescent Dagger", "Daggerfoot Shoes", "Gold Amulet", "Gold Ring",
    "Maji Talisman", "Obliterator Bow", "Ornate Knife", "Prismatic Ring", "Ritual Dagger", "Sekhema Sandals",
    "Sinister Quarterstaff", "Sirenscale Gloves", "Slipstrike Vest", "Solar Amulet", "Spectral Kris", "Storm Dagger",
    "Tawhoan Tower Shield", "Tyrant Blade", "Unset Ring", "Vaal Greaves", "Vile Robe", "Visceral Quiver",
    "Warlord Cuirass")
CRAFT_CHARMS = ("Dousing Charm", "Staunching Charm", "Stone Charm")
CHARM_QUALITY = 18  # charms from this quality sell, FilterBlade's topqualitycharms
ECONOMY = "endgame->normalcraft->economy"  # FilterBlade's blocks for them


# ---------------------------------------------------------------------------------------------- the plan


@dataclass
class Switch:
    """One line of tab D. None leaves the value to the three questions."""
    on: bool | None = None
    limit: float | None = None  # what it counts in: SWITCH_UNITS


# The stops of the - and + buttons; 0 shows all of the kind.
SWITCH_STOPS = {
    "gear": (0, 2, 3, 4, 5),  # Unidentified Item Tier of rare items
    "uniques": (0, 1, 5, 10, 20, 50, 100, 200, 500, 1000),  # price in Exalted Orbs
    "waystones": (0, *range(2, 17)),  # Waystone Tier
    "gold": (0, 25, 50, 100, 250, 500, 1000, 2500),  # pieces of a pile
    "gems": (0, *range(5, 21)),  # gem level
    "bases": (0, 65, 70, 75, 78, 80, 81, 82, 83, 84),  # item level of normal gear
    "jewels": (0, 2),  # 2: rare only
    "flasks": (0,),
}
SWITCH_UNITS = {"gear": "tier", "uniques": "exalted", "waystones": "tier", "gold": "amount", "gems": "level",
                "bases": "item_level", "jewels": "rarity", "flasks": ""}


@dataclass
class ItemRule:
    """One decision of tab A: how the named items lie on the ground."""
    id: str = ""
    scope: str = "base"  # base, class or rarity
    names: tuple[str, ...] = ()  # bases or classes, English; unused by "rarity"
    rarities: tuple[str, ...] = ()  # () is every rarity; gear without one means Normal, Magic and Rare
    level: str = "normal"
    sound: bool | None = None
    beam: bool | None = None
    minimap: bool | None = None
    enabled: bool = True
    created: str = ""
    min_tier: int | None = None  # only from this Unidentified Item Tier, a wish of the search ("ab T4")
    max_tier: int | None = None  # only up to this one ("bis T3")
    keep: tuple[str, ...] = ()  # bases of its classes it leaves alone: the best ones, as the search and the pop-up do
    drop: tuple[str, ...] = ()  # best bases that go all the same: the player clicked on one of them

    def key(self):
        """What the rule is about; a new rule of the same key replaces the old one."""
        return self.scope, tuple(sorted(self.names)), tuple(sorted(self.rarities)), self.min_tier, self.max_tier


@dataclass
class Memory:
    """What the prices decided last time, so an item at a border does not jump with every price update."""
    key: str = ""  # the choices the limit came from
    limit: float = 0
    cuts: dict[str, int] = field(default_factory=dict)  # base -> stack size it is shown from, 0 for never
    steps: dict[str, int] = field(default_factory=dict)  # base -> price step


@dataclass
class Plan:
    """Everything the player decided, kept in userdata/poe2_item_filter_plan.json."""
    name: str = "Mein Filter"
    place: str = "late"
    amount: str = "medium"
    weapons: tuple[str, ...] = ()  # HAND_CLASSES
    defences: tuple[str, ...] = ()  # DEFENCES, for body armours, helmets, gloves and boots
    jewellery: tuple[str, ...] = ()  # JEWELLERY_CLASSES
    from_build: str = ""  # name of the build the gear came from, "" when chosen by hand
    min_price: float | None = None  # Exalted Orbs; None follows the questions, 0 shows every price
    switches: dict[str, Switch] = field(default_factory=dict)
    rules: list[ItemRule] = field(default_factory=list)
    palette: str = ""  # poe2_item_filter_rules.PALETTES, "" is "Wie FilterBlade" (without FilterBlade: Duo)
    source: str = ""  # FilterSource.key of the FilterBlade filter, "" picks one, "own" for the Runbook's own
    written: str = ""  # path of the file written last
    source_stamp: str = ""
    memory: Memory = field(default_factory=Memory)
    used: dict = field(default_factory=dict)  # the answers the file was written with, for the next FilterBlade export
    id: str = ""  # stands in the head of its files, so another plan of the same name leaves them alone
    foreign: list = field(default_factory=list)  # rules this version does not know, saved as they are
    trouble, aside = "", ""  # what load_saved said about the file

    def __post_init__(self):
        self.switches = {key: self.switches.get(key) or Switch() for key in SWITCHES}

    @classmethod
    def from_dict(cls, data):
        """A plan from its JSON; anything unknown or of the wrong kind falls back to the default."""
        plan = cls()
        if not isinstance(data, dict):
            return plan
        for name in ("name", "from_build", "palette", "source", "written", "source_stamp", "id"):
            if isinstance(data.get(name), str):
                setattr(plan, name, data[name])
        plan.name = plan.name.strip() or cls.name
        plan.palette = saved_style(plan.palette)
        plan.place = data.get("place") if data.get("place") in PLACES else plan.place
        plan.amount = data.get("amount") if data.get("amount") in AMOUNTS else plan.amount
        for name, allowed in (("weapons", HAND_CLASSES), ("defences", DEFENCES), ("jewellery", JEWELLERY_CLASSES)):
            setattr(plan, name, _chosen(data.get(name), allowed))
        plan.min_price = _amount(data.get("min_price"))
        switches = data.get("switches") if isinstance(data.get("switches"), dict) else {}
        for key in SWITCHES:
            row = switches.get(key) if isinstance(switches.get(key), dict) else {}
            on = row.get("on")
            plan.switches[key] = Switch(on if isinstance(on, bool) else None, _amount(row.get("limit")))
        for row in data.get("rules") if isinstance(data.get("rules"), list) else ():
            if rule := _load_rule(row):
                plan.put(rule)
            elif _from_later(row):
                plan.foreign.append(row)
        memory = data.get("memory") if isinstance(data.get("memory"), dict) else {}
        plan.memory = Memory(memory.get("key") if isinstance(memory.get("key"), str) else "",
                             _amount(memory.get("limit")) or 0,
                             _numbers(memory.get("cuts")), _numbers(memory.get("steps")))
        plan.used = data["used"] if isinstance(data.get("used"), dict) else {}
        return plan

    @classmethod
    def load(cls, path, aside=False):
        """The plan of a file; without one, or with a broken or locked one, the default plan, which says so (trouble).
        aside: a broken file is moved away before the next save goes over it."""
        data, trouble, kept = load_saved(path, aside)
        plan = cls.from_dict(data)
        plan.trouble, plan.aside = trouble, kept
        return plan

    def dump(self):
        data = asdict(self)
        data["rules"] += data.pop("foreign")
        return json.loads(json.dumps(data, ensure_ascii=False))

    def save(self, path):
        if self.trouble == "locked":
            raise PermissionError(f"{Path(path).name} ist gesperrt.")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(self.dump(), ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        temporary.replace(path)

    def put(self, rule):
        """Add a rule; an older one about the same items goes. Returns the rule with its id."""
        self.rules = [old for old in self.rules if old.key() != rule.key() and old.id != rule.id]
        if not rule.id:
            numbers = [int(old.id[1:]) for old in self.rules if re.fullmatch(r"p\d+", old.id)]
            rule.id = f"p{max(numbers, default=0) + 1}"
        rule.created = rule.created or datetime.now().isoformat(timespec="seconds")
        self.rules.append(rule)
        return rule

    def drop(self, rule_id):
        self.rules = [rule for rule in self.rules if rule.id != rule_id]


def _chosen(values, allowed):
    values = values if isinstance(values, (list, tuple)) else ()
    return tuple(value for value in allowed if value in values)


def _amount(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e9 else None


def _numbers(value):
    return {name: number for name, number in value.items() if isinstance(number, int)} if isinstance(value, dict) \
        else {}


def _from_later(row):
    """A rule of a scope or level only a later version knows."""
    return isinstance(row, dict) and any(isinstance(row.get(key), str) and row[key] not in known
                                         for key, known in (("scope", SCOPES), ("level", LEVELS)))


def _load_rule(row):
    if not isinstance(row, dict) or row.get("scope") not in SCOPES or row.get("level") not in LEVELS:
        return None
    lists = {name: row[name] if isinstance(row.get(name), (list, tuple)) else ()
             for name in ("names", "rarities", "keep", "drop")}
    texts = {name: tuple(value for value in lists[name] if isinstance(value, str) and value)
             for name in ("names", "keep", "drop")}
    texts["rarities"] = _chosen(lists["rarities"], RARITIES)
    if row["scope"] != "rarity" and not texts["names"] or row["scope"] == "rarity" and not texts["rarities"]:
        return None  # a rule without a name would be about everything
    extras = {name: row[name] for name in ("sound", "beam", "minimap") if isinstance(row.get(name), bool)}
    extras.update({name: row[name] for name in ("min_tier", "max_tier") if row.get(name) in (1, 2, 3, 4, 5)
                   and not isinstance(row[name], bool)})
    return ItemRule(id=row.get("id") if isinstance(row.get("id"), str) else "", scope=row["scope"], **texts,
                    level=row["level"], **extras, enabled=row.get("enabled") is not False,
                    created=row.get("created") if isinstance(row.get("created"), str) else "")


def is_divine(item):
    return item.base == DIVINE


def best_to_keep(item, document):
    """(FilterBlade's best bases that stay when the whole class of an item goes, the one in hand if it is one of them),
    as in the pop-up and the search ("Daggers weg", L294)."""
    if document is None or item.item_class not in GEAR_CLASSES or item.rarity == "Unique":
        return (), ()
    best = top_bases(document, item.item_class)
    return tuple(base for base in best if base != item.base), tuple(base for base in best if base == item.base)


def rule_for(item, scope="base", level="normal"):
    """The rule of tab A for an item, or None when no rule may touch it (the Divine Orb, quest items)."""
    if is_divine(item) or item.item_class in QUEST_CLASSES:
        return None
    if scope == "rarity":
        return ItemRule(scope=scope, rarities=(item.rarity,), level=level) if item.rarity in GEAR_RARITIES else None
    if item.rarity == "Unique":
        rarities = ("Unique",)
    elif item.item_class in GEAR_CLASSES or item.item_class in RARITY_CLASSES and item.rarity in GEAR_RARITIES:
        rarities = GEAR_RARITIES  # a jewel, charm or flask that goes leaves the uniques of its base
    else:
        rarities = ()
    name = item.base if scope == "base" else item.item_class
    return ItemRule(scope=scope, names=(name,), rarities=rarities, level=level) if name else None


def rule_hits(rule, item):
    """True when the rule is about this item."""
    if is_divine(item) or item.item_class in QUEST_CLASSES:
        return False
    if (rule.min_tier or rule.max_tier) and not (rule.min_tier or 1) <= (item.unid_tier or 0) <= (rule.max_tier or 5):
        return False
    if rule.scope == "rarity":
        return item.item_class in GEAR_CLASSES and item.rarity in rule.rarities
    if rule.scope == "class":
        hit = item.item_class in rule.names and item.base not in rule.keep
    else:
        hit = item.base in rule.names or any(uncut in rule.names and item.base.startswith(uncut) for uncut in UNCUT)
    rarities = rule.rarities or (GEAR_RARITIES if _rule_gear(rule) else ())
    return hit and (not rarities or item.rarity in rarities)


def _rule_gear(rule):
    classes = rule.names if rule.scope == "class" else [_class_of(name) for name in rule.names]
    return any(klass in GEAR_CLASSES for klass in classes)


def rules_in_order(plan):
    """The order the game reads the rules in: bases, classes, rarities, each with the newest first. A single base goes
    before a wish for many, a rule for some tiers before one for all."""
    rules = [rule for rule in reversed(plan.rules) if rule.enabled]
    return sorted(rules, key=lambda rule: (SCOPES.index(rule.scope), rule.scope == "base" and len(rule.names) > 1,
                                           not (rule.min_tier or rule.max_tier)))


def with_current_best(rule, document):
    """A rule that leaves the best bases of its classes alone leaves those of the FilterBlade filter at hand."""
    if not rule.keep or document is None:
        return rule
    best = tuple(base for base in top_bases(document) if _class_of(base) in rule.names and base not in rule.drop)
    return replace(rule, keep=best) if best else rule


def worn_from_bases(bases):
    """{"weapons", "defences", "jewellery"} of the bases a character wears, for the second question."""
    weapons, defences, jewellery = set(), set(), set()
    for base in bases:
        klass = _class_of(base)
        if klass in HAND_CLASSES:
            weapons.add(klass)
        elif klass in WORN_ARMOUR and defence_kind(base):
            defences.add(defence_kind(base))
        elif klass in JEWELLERY_CLASSES:
            jewellery.add(klass)
    return {"weapons": _chosen(tuple(weapons), HAND_CLASSES), "defences": _chosen(tuple(defences), DEFENCES),
            "jewellery": _chosen(tuple(jewellery), JEWELLERY_CLASSES)}


def worn_from_loadout(loadout):
    """The same from a build stage (poe2_build_loadout.stage_loadout(stage, "en")): the imported gear, else the
    written base, else the base of the named unique."""
    bases = []
    for slot in getattr(loadout, "items", ()) or ():
        gear = slot.imported_gear or {}
        names = (gear.get("base"), slot.base, slot.item.name if slot.item is not None else "")
        for name in names:
            if not isinstance(name, str) or not name.strip():
                continue
            base = name.strip() if base_info(name.strip()) else unique_bases().get(name.strip().casefold(), "")
            if base:
                bases.append(base)
                break
    return worn_from_bases(bases)


def _class_of(base):
    info = base_info(base)
    if info:
        return class_name(info[1])
    return f"{base}s" if base in UNCUT else ""


@lru_cache(maxsize=1)
def unique_bases():
    """{unique's English name, casefolded: base} from the Runbook's gear data."""
    path = Path(__file__).with_name("poe2_build_import_gear.json.gz")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            rows = json.load(stream)["uniques"]
    except (OSError, ValueError, KeyError):
        return {}
    return {name.casefold(): row.get("base", "") for name, row in rows.items() if base_info(row.get("base", ""))}


# ---------------------------------------------------------------------------------------------- prices


SHARDS = {"Transmutation Shard": "Orb of Transmutation", "Chance Shard": "Orb of Chance",
          "Artificer's Shard": "Artificer's Orb", "Regal Shard": "Regal Orb"}  # ten make one


@dataclass
class Prices:
    """Market prices in Exalted Orbs by English base name."""
    base: dict[str, float] = field(default_factory=dict)
    uniques: dict[str, float] = field(default_factory=dict)  # base -> its dearest unique, once all of them have a price
    divine: float = 0  # Exalted Orbs for a Divine Orb
    league: str = ""
    timestamp: int = 0
    partly: dict[str, float] = field(default_factory=dict)  # base -> its dearest known unique, while others lack one
    oldest: int = 0  # the time of the oldest prices in here; each category has its own

    def __bool__(self):
        return bool(self.base) and self.divine > 0

    def of(self, name):
        """The price of one, None without a market price."""
        if name in self.base:
            return self.base[name]
        parent = self.base.get(SHARDS.get(name, ""))
        return parent / 10 if parent else None

    def of_item(self, item):
        if item.rarity == "Unique":
            return self.uniques.get(item.base)
        if item.base in UNCUT:
            return self.of(f"{item.base} (Level {item.gem_level})") if item.gem_level else None
        return self.of(item.base)


PRICES_LAST = 7 * 86400  # seconds; older ones say too little about the market to hide anything for them


def load_prices(directory, league="", now=None):
    """The prices the Runbook has on this PC (the market cache in userdata), without any request. league is the id the
    market shows; "" takes the running league. No cache gives empty Prices: nothing is hidden for its price then. A
    category older than PRICES_LAST is left out, the others count; of an all too old cache only the time is left."""
    try:
        from poe2_market import (MARKET_TYPES, UNIQUE_MARKETS, MarketStore, market_active_league, validate_leagues,
                                 validate_snapshot)

        store = MarketStore(directory)
        wanted = league
        if not wanted:
            leagues = store._read(store.directory / "leagues.json", validate_leagues)[2]
            active = market_active_league(leagues) if leagues else None
            wanted = active.id if active else ""
        found = {}
        for category in dict.fromkeys([*MARKET_TYPES, *(name for _, name in UNIQUE_MARKETS)]):
            for path in store.directory.glob(f"{category}*.json"):
                if not re.fullmatch(re.escape(category) + r"(-[0-9a-f]{64})?\.json", path.name):
                    continue
                snapshot = store._read(path, lambda data: validate_snapshot(data, category=category))[2]
                if snapshot is None or wanted and snapshot.league_id != wanted \
                        or not wanted and snapshot.league_id in ("Standard", "Hardcore"):
                    continue
                if category not in found or snapshot.timestamp > found[category].timestamp:
                    found[category] = snapshot
        now = time.time() if now is None else now
        fresh = {name: snapshot for name, snapshot in found.items() if now - snapshot.timestamp <= PRICES_LAST}
        if found and not fresh:
            newest = max(found.values(), key=lambda snapshot: snapshot.timestamp)
            return Prices(league=newest.league, timestamp=newest.timestamp, oldest=newest.timestamp)
        return _prices_of(fresh, {name for _, name in UNIQUE_MARKETS})
    except Exception:  # noqa: BLE001 - without prices the filter still works, it shows more
        logging.warning("Itemfilter: Marktpreise nicht lesbar.", exc_info=True)
        return Prices()


def trade_prices(directory, app):
    """load_prices in the league the player trades in (the item check's, as in the Atlas planner and the crafting
    window). Of a league the market has never heard of, such as a private one, the running league's prices count."""
    from poe2_device_strip import trade_league

    found = load_prices(directory, trade_league(app))
    return found if found.league else load_prices(directory)


def _prices_of(snapshots, unique_markets):
    """The prices of one snapshot per category. Each was taken at the rates of its own time: what counts is its worth in
    Divine Orbs, told in Exalted Orbs at the newest rate."""
    prices, unique_names, rates = Prices(), {}, {}
    for category, snapshot in snapshots.items():
        divine, exalted = snapshot.rate("Divine Orb"), snapshot.rate("Exalted Orb")
        rates[category] = divine / exalted if divine and exalted else 0
        if rates[category] and snapshot.timestamp > prices.timestamp:
            prices.divine, prices.league, prices.timestamp = rates[category], snapshot.league, snapshot.timestamp
    prices.oldest = min((snapshot.timestamp for snapshot in snapshots.values()), default=0)
    for category, snapshot in snapshots.items():
        since = prices.divine / rates[category] if rates[category] else 1
        for row in snapshot.rows:
            value = snapshot.quote(row, "Exalted Orb")
            if not value or value <= 0:
                continue
            value = value if row.name == "Exalted Orb" else value * since
            if category in unique_markets:
                unique_names[row.name.casefold()] = max(value, unique_names.get(row.name.casefold(), 0))
            elif base_info(row.name):
                prices.base[row.name] = value
    by_base = {}
    for name, base in unique_bases().items():
        by_base.setdefault(base, []).append(unique_names.get(name))
    prices.uniques = {base: max(values) for base, values in by_base.items() if all(values)}
    prices.partly = {base: max(filter(None, values)) for base, values in by_base.items()
                     if any(values) and not all(values)}
    if not prices.divine:
        prices.divine = prices.base.get(DIVINE, 0)
    return prices


# Steps a price stands on, as shares of a Divine Orb; the last step is everything below.
PRICE_STEPS = (1, .25, .08, .025, .008, .002)
STEP_BAND = .85  # a price keeps its step until it is this far over the border
SHOWN_BAND = .8  # a shown item goes only below this share of the limit
LIMIT_BAND = (.85, 2.9)  # worth / rounded limit within which the limit of the questions stays as the rates move
STACKS = (2, 3, 5, 10, 20, 50, 100)
PILES = {"Verisium": (*STACKS, 200, 500, 1000, 2000)}  # what drops in piles beyond any stack
# The least worth the questions ask for, as shares of a Divine Orb.
WORTH = {
    "campaign": {"all": 0, "much": 0, "medium": 0, "little": 0, "expensive": 0},
    "early": {"all": 0, "much": 0, "medium": 1 / 3000, "little": 1 / 1000, "expensive": 1 / 100},
    "late": {"all": 0, "much": 1 / 3000, "medium": 1 / 1000, "little": 1 / 300, "expensive": 1 / 30},
    "currency": {"all": 0, "much": 1 / 3000, "medium": 1 / 1000, "little": 1 / 300, "expensive": 1 / 30},
}


def round_price(value):
    """The nearest of 1, 2, 5, 10 ... below or at the value, so a limit reads well."""
    if value <= 0:
        return 0
    size = 1
    while size > value:
        size /= 10
    while size * 10 <= value:
        size *= 10
    return round(max(step * size for step in (1, 2, 5) if step * size <= value * 1.0001), 6)


def price_step(share, before=None):
    """The step of a price (share of a Divine Orb); before is its last step, kept close to a border."""
    step = next((index for index, border in enumerate(PRICE_STEPS) if share >= border), len(PRICE_STEPS))
    if before is None or before == step or not 0 <= before <= len(PRICE_STEPS):
        return step
    lowest = PRICE_STEPS[before] * STEP_BAND if before < len(PRICE_STEPS) else 0
    highest = PRICE_STEPS[before - 1] / STEP_BAND if before else float("inf")
    return before if lowest <= share < highest else step


def stacks_of(name):
    """The stack sizes a price limit may ask for; () for an item that does not stack."""
    return PILES.get(name, STACKS) if _class_of(name) in STACKING else ()


def stack_cut(price, limit, stacks, before=None, known=False):
    """From which stack size (one of stacks) an item reaches the limit: 1 always, 0 never. before is the cut of the
    last filter, known tells whether the item was judged by the same limit then."""
    if limit <= 0 or price >= limit:
        return 1
    if known and before is None and price >= limit * SHOWN_BAND:
        return 1  # shown so far, and only just below
    if not stacks:
        return 0
    needed = limit / price
    if known and before in stacks:
        index = stacks.index(before)
        lower = stacks[index - 1] if index else 1
        if lower * SHOWN_BAND <= needed <= before / SHOWN_BAND:
            return before
    return next((stack for stack in stacks if stack >= needed), 0)


# ---------------------------------------------------------------------------------------------- the questions


# Maps, by place and amount: the lowest Unidentified Item Tier shown of rare items (worn, others) and magic items
# (worn, others), and the lowest item level of normal ones (worn, others).
GEAR_TIERS = {
    "early": {"all": (1, 1, 1, 1, 0, 0), "much": (1, 2, 2, 4, 65, 75), "medium": (2, 3, 3, 5, 70, NO_LEVEL),
              "little": (3, 4, 4, NEVER, 75, NO_LEVEL), "expensive": (4, 5, NEVER, NEVER, 78, NO_LEVEL)},
    "late": {"all": (1, 1, 1, 1, 0, 0), "much": (1, 3, 3, 5, 75, 82), "medium": (3, 4, 4, NEVER, 80, NO_LEVEL),
             "little": (4, 5, 5, NEVER, 82, NO_LEVEL), "expensive": (5, NEVER, NEVER, NEVER, 82, NO_LEVEL)},
}
# Campaign, by amount: up to which area level each of the same six is shown.
END = MAPS - 1
CAMPAIGN_AREAS = {"all": (END,) * 6, "much": (END, END, END, END, 20, 12), "medium": (END, END, END, 30, 12, 0),
                  "little": (END, END, END, 0, 0, 0), "expensive": (END, 0, 40, 0, 0, 0)}
# Normal and magic gear (no jewellery) that is outdated in the campaign: (from area level, below drop level).
OUTDATED = ((22, 8), (36, 20), (50, 34))
AUTO_GOLD = {"all": 0, "much": 0, "medium": 50, "little": 100, "expensive": 250}


@dataclass
class Settings:
    """A plan with every open value worked out."""
    place: str
    amount: str
    area_level: int
    min_price: float  # Exalted Orbs, 0: no limit
    price_everywhere: bool  # False: the limit starts with the maps
    tiers: tuple  # as in GEAR_TIERS, with the switches applied
    areas: tuple | None  # as in CAMPAIGN_AREAS for the campaign
    switches: dict[str, Switch]
    everything_mine: bool


def resolve(plan, prices=None):
    """The plan's answers as numbers, for the builder and for tab D."""
    prices = prices or Prices()
    place = plan.place if plan.place in PLACES else "late"
    amount = plan.amount if plan.amount in AMOUNTS else "medium"
    maps = place in ("early", "late")
    limit = plan.min_price
    if limit is None:
        worth = WORTH[place][amount] * prices.divine if prices else 0
        limit = round_price(worth)
        if worth and plan.memory.key == _price_key(plan) and plan.memory.limit \
                and LIMIT_BAND[0] <= worth / plan.memory.limit <= LIMIT_BAND[1]:
            limit = plan.memory.limit
    chosen = plan.switches
    few = amount in ("little", "expensive")
    table = GEAR_TIERS["early" if place == "early" else "late"]
    tiers = list(table[amount] if maps else table["all"])
    auto = {"gear": place != "currency", "uniques": True, "waystones": True, "gold": True, "gems": True,
            "bases": place != "currency", "jewels": place != "currency",
            "flasks": place == "campaign" or maps and not few}
    on = {key: auto[key] if chosen[key].on is None else chosen[key].on for key in SWITCHES}
    limits = {"gear": tiers[0] if tiers[0] > 1 else 0, "uniques": 0, "waystones": 0,
              "gold": AUTO_GOLD[amount] if place != "campaign" else 0, "gems": 0, "bases": tiers[4],
              "jewels": 2 if few and place != "campaign" else 0, "flasks": 0}
    limits = {key: limits[key] if chosen[key].limit is None else chosen[key].limit for key in SWITCHES}
    if chosen["gear"].limit is not None and tiers[0] != NEVER:
        tiers[0] = max(1, int(limits["gear"]))
        tiers[2] = max(tiers[2], tiers[0])
    if place == "currency":  # gear and bases only when the player switched them on, and only what he wears
        tiers = [tiers[0], NEVER, tiers[2], NEVER, 82, NO_LEVEL]
        limits["bases"] = 82 if chosen["bases"].limit is None else limits["bases"]
    if chosen["bases"].limit is not None:
        tiers[4] = int(limits["bases"])
    if not on["bases"]:
        tiers[4] = tiers[5] = NO_LEVEL
    if not on["gear"]:
        tiers[:4] = [NEVER] * 4
    areas = None
    if place == "campaign":
        areas = CAMPAIGN_AREAS[amount] if on["gear"] else (0,) * 6
    return Settings(place, amount, AREA_LEVELS[place], float(limit), plan.min_price is not None or place == "currency",
                    tuple(tiers), areas, {key: Switch(on[key], limits[key]) for key in SWITCHES},
                    not (plan.weapons or plan.defences or plan.jewellery))


def step_limit(key, limit, direction):
    """The next stop of a switch's - (-1) or + (+1) button."""
    stops = SWITCH_STOPS[key]
    if direction > 0:
        return next((stop for stop in stops if stop > (limit or 0)), stops[-1])
    return next((stop for stop in reversed(stops) if stop < (limit or 0)), stops[0])


def _price_key(plan):
    return f"{plan.place}|{plan.amount}|{'' if plan.min_price is None else plan.min_price}"


def is_mine(plan, item_class, base):
    """Whether the second question counts an item as worn. Nothing chosen at all: everything is."""
    if not (plan.weapons or plan.defences or plan.jewellery):
        return True
    if item_class in WORN_ARMOUR:
        return defence_kind(base) in plan.defences
    return item_class in plan.jewellery or item_class in plan.weapons


# ---------------------------------------------------------------------------------------------- looks


def _look(size, text=None, border=None, ground=None, sound=None, beam=None, icon=None):
    lines = [f"SetFontSize {size}"]
    for keyword, color in (("SetTextColor", text), ("SetBorderColor", border), ("SetBackgroundColor", ground)):
        if color:
            lines.append(f"{keyword} {' '.join(str(value) for value in (*color, 255)[:4])}")
    if sound:
        lines.append(f"PlayAlertSound {sound} 300")
    if beam:
        lines.append(f"PlayEffect {beam}")
    if icon:
        lines.append(f"MinimapIcon {icon}")
    return tuple(lines)


WHITE, BLACK, NIGHT = (255, 255, 255), (0, 0, 0), (20, 20, 0)
# NeverSink's default style, by his names (MIT, see DRITTANBIETER.md): the signal colours players know. A FilterBlade
# filter at hand replaces each with its own version, a colour set recolours both.
LOOKS = {
    "currency_a": _look(45, WHITE, WHITE, (245, 105, 90), 1, "Red", "0 Red Circle"),
    "currency_b": _look(42, BLACK, BLACK, (245, 105, 90), 2, "Yellow", "1 Yellow Circle"),
    "currency_c": _look(42, BLACK, BLACK, (245, 139, 87), 2, "White", "1 Yellow Circle"),
    "currency_d": _look(40, BLACK, BLACK, (240, 180, 100), 2, "White", "2 White Circle"),
    "currency_e": _look(40, (240, 207, 132), (240, 207, 132), None, None, "White Temp", "2 Grey Circle"),
    "currency_supply2": _look(38, (220, 175, 132), (220, 175, 132)),
    "currency_supply4": _look(35, (170, 158, 130)),
    "uniques_a": _look(45, WHITE, WHITE, (188, 96, 37), 1, "Red", "0 Yellow Star"),
    "uniques_b": _look(42, (188, 96, 37), (188, 96, 37), (53, 13, 13), 3, "Brown", "1 Brown Star"),
    "uniques_c": _look(40, (188, 96, 37), None, None, 3, "Brown", "2 Brown Star"),
    "exotics_btier": _look(42, (0, 240, 190), (0, 240, 190), (0, 75, 30), 3, "Blue", "0 Blue Diamond"),
    "exotics_ctier": _look(40, (0, 240, 190), None, None, 3, "Blue", "1 Blue Diamond"),
    "exotics_dtier": _look(40, (0, 240, 190), None, None, 3, "Blue Temp"),
    "gear_tieredjewellery": _look(42, (255, 255, 0), (220, 220, 0), (75, 75, 0), 2, "Yellow", "1 Yellow Diamond"),
    "gear_highlightdrop2": _look(42, None, None, (30, 0, 70)),
    "gear_highlightedsize": _look(40, None, None, NIGHT),
    "gear_highlight3": _look(40),
    "gear_weakrare1": _look(35, None, None, (35, 35, 35, 240)),
    "gear_vendor": _look(30, None, (0, 0, 0, 0), (20, 20, 0, 180)),
    "gear_jewelrare": _look(42, (220, 220, 0), (220, 220, 0), (75, 75, 0), 2, "Yellow", "1 Yellow Diamond"),
    "gear_jewelmagic": _look(42, (0, 70, 255), (0, 70, 255), (30, 0, 70), 2, "Blue", "1 Blue Diamond"),
    "gear_jewelmagiclow": _look(38, (0, 70, 255), (0, 70, 255), None, None, "Blue Temp", "2 Blue Diamond"),
    "itemproperty_becocraft": _look(40, None, (255, 127, 127), NIGHT, 3, "Yellow", "1 Yellow Diamond"),
    "typebased_gems1": _look(42, (20, 240, 240), (20, 240, 240), (6, 0, 60), 2, "Cyan", "1 Cyan Triangle"),
    "typebased_gems2": _look(42, (20, 240, 240), (20, 240, 240), None, 2, "Cyan", "1 Cyan Triangle"),
    "typebased_gems3": _look(35, (20, 240, 240), (20, 240, 240), None, None, "Cyan Temp"),
    "typebased_quest": _look(42, (74, 230, 58), None, None, 3, "Green", "0 Green Pentagon"),
    "typebased_flaskcharms": _look(40, None, (100, 100, 100), (10, 60, 40)),
    "maps_specialb": _look(45, (145, 30, 220), (145, 30, 220), (235, 220, 245), 5, "Red", "0 Purple Square"),
    "maps_regularhighest": _look(42, BLACK, None, (235, 235, 235), 5, "Yellow", "1 Red Square"),
    "maps_regularhigh": _look(40, BLACK, None, (200, 200, 200), 4, "Yellow Temp", "1 Yellow Square"),
    "maps_regularmid": _look(38, WHITE, None, NIGHT, 4, "White Temp", "1 White Square"),
    "maps_regularlow": _look(38, WHITE, None, NIGHT, 4, "White Temp", "2 White Square"),
    "fragments_a": _look(45, WHITE, WHITE, (220, 0, 255), 1, "Red", "0 Red Hexagon"),
    "fragments_b": _look(42, BLACK, BLACK, (220, 0, 255), 2, "Purple", "1 Yellow Hexagon"),
    "fragments_c": _look(42, BLACK, BLACK, (180, 75, 225), 2, "Purple Temp", "1 White Hexagon"),
    "fragments_d": _look(40, (200, 75, 200), (200, 75, 200), (50, 0, 75), 2, "Purple Temp", "2 White Hexagon"),
    "fragments_e": _look(38, (180, 75, 225), None, None, None, "Purple Temp", "2 Grey Hexagon"),
    "gold_pilehuge": _look(40, WHITE, WHITE, NIGHT, None, "Orange", "1 Yellow Cross"),
    "gold_pilelarge": _look(35, WHITE, WHITE, None, None, "Orange Temp", "1 White Cross"),
    "gold_pilemedium": _look(35, WHITE, WHITE, None, None, "Orange Temp"),
    "gold_pilesmall": _look(32, (180, 180, 180), (0, 0, 0), (20, 20, 0, 180)),
    "utility_unknownitem": _look(45, (0, 255, 255), (0, 255, 255), (255, 0, 255), 3, "Pink", "0 Pink Pentagon"),
}
# The styles of the four levels of tab A by kind of item: loud, normal, quiet.
LEVEL_STYLES = {
    "gear": ("exotics_btier", "gear_tieredjewellery", "gear_weakrare1"),
    "currency": ("currency_a", "currency_d", "currency_supply2"),
    "fragments": ("fragments_a", "fragments_c", "fragments_e"),
    "uniques": ("uniques_a", "uniques_b", "uniques_c"),
    "gems": ("typebased_gems1", "typebased_gems2", "typebased_gems3"),
    "maps": ("maps_specialb", "maps_regularhigh", "maps_regularlow"),
    "jewels": ("gear_jewelrare", "gear_jewelmagic", "gear_jewelmagiclow"),
    "gold": ("gold_pilehuge", "gold_pilelarge", "gold_pilesmall"),
    "flasks": ("exotics_ctier", "typebased_flaskcharms", "gear_weakrare1"),
}
# The styles of the price steps, dearest first.
STEP_STYLES = {
    "currency": (DIVINE_STYLE, "currency_a", "currency_b", "currency_c", "currency_d", "currency_e",
                 "currency_supply2"),
    "fragments": (DIVINE_STYLE, "fragments_a", "fragments_b", "fragments_c", "fragments_d", "fragments_e",
                  "fragments_e"),
    "gems": (DIVINE_STYLE, "typebased_gems1", "typebased_gems1", "typebased_gems2", "typebased_gems2",
             "typebased_gems3", "typebased_gems3"),
    "uniques": (DIVINE_STYLE, "uniques_a", "uniques_a", "uniques_b", "uniques_b", "uniques_c", "uniques_c"),
}
EXTRAS = {"sound": "PlayAlertSound", "beam": "PlayEffect", "minimap": "MinimapIcon"}
LEVEL_SIZES = {"loud": 45, "normal": 40, "quiet": 35}
HIDE_ACTIONS = ("DisableDropSound True",)


def kind_of(item_class, rarity="", base=""):
    """Which row of LEVEL_STYLES an item belongs to."""
    if rarity == "Unique":
        return "uniques"
    if item_class in GEAR_CLASSES:
        return "gear"
    if base == GOLD:
        return "gold"
    if item_class == "Jewels":
        return "jewels"
    if "Gem" in item_class:
        return "gems"
    if item_class == "Waystones":
        return "maps"
    if item_class in FLASK_CLASSES:
        return "flasks"
    if item_class in FRAGMENT_CLASSES or "Splinter" in base:
        return "fragments"
    return "currency"


class Looks:
    """The action lines of each style: from the FilterBlade filter at hand (its switched-off blocks count, too), else
    NeverSink's defaults; in the plan's colour set."""

    def __init__(self, document, palette=""):
        self.document, self.palette, self.cache = document, palette, {}
        self.blocks = {}
        for block in document.blocks if document is not None else ():
            if block.style and block.kind == "Show" and not block.continues and not block.runbook:
                known = self.blocks.get(block.style)
                if known is None or block.enabled and not known.enabled:
                    self.blocks[block.style] = block

    def style(self, name, rarities=()):
        """The action lines of a style, for a block that asks for these rarities."""
        if name == DIVINE_STYLE:
            return self.top()
        key = name, bool(rarities) and "Rare" not in rarities
        if key not in self.cache:
            block, own = self.blocks.get(name), LOOKS.get(name, ())
            lines = (self._block_lines(block) if block is not None else ()) or own
            if own and not any(line.startswith("SetFontSize ") for line in lines):
                lines = (own[0], *lines)  # FilterBlade sizes Waystones in Continue blocks, which come too late here
            self.cache[key] = styled_actions(name, lines, self.palette, rarities)
        return self.cache[key]

    def top(self):
        """The look items worth a Divine Orb or more share with it, as in FilterBlade; no colour set changes it."""
        if DIVINE_STYLE not in self.cache:
            self.cache[DIVINE_STYLE] = divine_look(self.document)
        return self.cache[DIVINE_STYLE]

    def _block_lines(self, block):
        lines = self.document.lines
        return tuple(line for line in (lines[action.line].lstrip("#").strip() for action in block.actions
                                       if action.keyword != "Continue"))

    def level(self, kind, level, sound=None, beam=None, minimap=None, rarities=()):
        """(style, action lines) of a level of tab A, with the sound, beam and minimap icon switched as asked, for a
        block that asks for these rarities."""
        styles = LEVEL_STYLES[kind]
        name = styles[LEVELS.index(level)]
        lines = list(self.style(name, rarities))
        asked = {"sound": sound, "beam": beam, "minimap": minimap}
        for key, keyword in EXTRAS.items():
            wanted = False if asked[key] is None and level == "quiet" else asked[key]
            present = [line for line in lines if line.startswith(keyword + " ")]
            if wanted is False:
                lines = [line for line in lines if line not in present]
            elif wanted and not present:
                lines.append(self._extra(keyword, kind))
        if level == "loud":  # the largest label and icon, whatever the style has
            lines = ["SetFontSize 45" if line.startswith("SetFontSize ") else
                     re.sub(r"^MinimapIcon [12] ", "MinimapIcon 0 ", line) for line in lines]
        if sound is False:
            lines.append("DisableDropSound True")
        if not any(line.startswith("SetFontSize ") for line in lines):
            lines.insert(0, f"SetFontSize {LEVEL_SIZES[level]}")
        return name, tuple(lines)

    def _extra(self, keyword, kind):
        """A sound, beam or icon for a look without one: that of the kind's normal look, else of its loud one."""
        for name in (*LEVEL_STYLES[kind][1::-1], "currency_d"):
            for line in self.style(name):
                if line.startswith(keyword + " "):
                    return line
        return {"PlayAlertSound": "PlayAlertSound 2 300", "PlayEffect": "PlayEffect White",
                "MinimapIcon": "MinimapIcon 2 White Circle"}[keyword]


# ---------------------------------------------------------------------------------------------- writing blocks


BAR = "#" + "=" * 111


def _block(kind, type_path, tier, conditions=(), actions=(), style=""):
    tag = f"{kind} # $type->{type_path} $tier->{tier}" + (f" !{style}" if style and kind == "Show" else "")
    actions = HIDE_ACTIONS if kind == "Hide" else actions
    return [tag, *("\t" + line for line in (*conditions, *actions))]


def _heading(number, title, *notes):
    return [BAR, f"# [[{number}]] {title}", BAR, *(f"# {note}" for note in notes), ""]


def _rarities(conditions):
    """The rarities the condition lines of a block ask for, () when they do not name any."""
    return next((tuple(line.split()[1:]) for line in conditions if line.startswith("Rarity ")), ())


def _range(keyword, low, high, lowest, highest):
    """The conditions for a number from low to high; none at the ends of what there is."""
    if low == high:
        return [f"{keyword} {low}"]
    return ([f"{keyword} >= {low}"] if low > lowest else []) + ([f"{keyword} <= {high}"] if high < highest else [])


def _runs(numbers):
    """[(first, last)] of the runs of a set of whole numbers: {1, 2, 3, 5} -> [(1, 3), (5, 5)]."""
    runs = []
    for number in sorted(numbers):
        if runs and runs[-1][1] == number - 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return [tuple(run) for run in runs]


def _defence_lines(kind):
    parts = kind.split("_") if kind else ()
    return tuple(f"{keyword} {'> 0' if key in parts else '0'}" for key, keyword in DEFENCE_CONDITIONS.items())


def gear_groups(plan):
    """(worn, others): the gear classes as lists of condition lines, one list per block. "Others" has jewellery in a
    group of its own, as its best tier stays worth a look for everyone."""
    if not (plan.weapons or plan.defences or plan.jewellery):
        return [[_classes(GEAR_CLASSES)]], []
    mine, other = [], []
    if worn := plan.weapons + plan.jewellery:
        mine.append([_classes(worn)])
    if set(plan.defences) == set(DEFENCES):
        mine.append([_classes(WORN_ARMOUR)])
        kinds = ("",)
    else:
        mine += [[_classes(WORN_ARMOUR), *_defence_lines(kind)] for kind in plan.defences]
        kinds = tuple(kind for kind in (*DEFENCES, "") if kind not in plan.defences)
    if hands := tuple(klass for klass in HAND_CLASSES if klass not in plan.weapons):
        other.append([_classes(hands)])
    if len(kinds) == len(DEFENCES) + 1:
        other.append([_classes(WORN_ARMOUR)])
    else:
        other += [[_classes(WORN_ARMOUR), *_defence_lines(kind)] for kind in kinds]
    if jewels := tuple(klass for klass in JEWELLERY_CLASSES if klass not in plan.jewellery):
        other.append([_classes(jewels)])
    return mine, other


# ---------------------------------------------------------------------------------------------- the source, quickly


BASE_KEYWORDS = ("BaseType", "DropLevel", "Width", "Height", "BaseArmour", "BaseEvasion",
                 "BaseEnergyShield")
# Whatever else a condition may ask of an item; SourceView.signature answers for its base.
_facts = attrgetter(*(each.name for each in fields(ItemFacts) if each.name not in ("base", "name", "alternatives",
                                                                                   "raw")))


class SourceView:
    """What a filter does with many items, fast: only the blocks an item class can meet, and one judgement for all
    bases that no condition of the filter tells apart."""

    def __init__(self, document):
        self.document, self.classes, self.signatures, self.parts, self.verdicts = document, {}, {}, {}, {}
        self.levels = {}

    @classmethod
    def of(cls, document):
        view = getattr(document, "_view", None)
        if view is None:
            view = document._view = cls(document)
        return view

    def _class(self, item_class):
        """(blocks the class can meet, each with the numbers of its base conditions; those conditions)."""
        if item_class not in self.classes:
            probe, numbers, tests, rows = ItemFacts(item_class=item_class), {}, [], []
            for block in self.document.blocks:
                if not block.enabled or any(condition_holds(statement, probe) is False
                                            for statement in block.conditions if statement.keyword == "Class"):
                    continue
                own = []
                for statement in block.conditions:
                    if statement.keyword not in BASE_KEYWORDS:
                        continue
                    key = statement.keyword, statement.operator, statement.values
                    if key not in numbers:
                        numbers[key] = len(tests)
                        tests.append(frozenset(statement.values) if key[:2] == ("BaseType", "==") else statement)
                    own.append(numbers[key])
                rows.append((block, own))
            self.classes[item_class] = rows, tests
        return self.classes[item_class]

    def signature(self, item):
        """What every condition on the base says about it; bases of one signature share their fate."""
        key = item.item_class, item.base
        if key not in self.signatures:
            self.signatures[key] = tuple(item.base in test if isinstance(test, frozenset)
                                         else condition_holds(test, item) for test in self._class(item.item_class)[1])
        return self.signatures[key]

    def _part(self, item):
        """The filter without the blocks no item of this base can meet."""
        signature = self.signature(item)
        key = item.item_class, signature
        if key not in self.parts:
            rows = self._class(item.item_class)[0]
            self.parts[key] = replace(self.document, blocks=[
                block for block, own in rows if all(signature[number] is not False for number in own)])
        return self.parts[key]

    def kinds(self):
        """(class, base) of gear, jewels, flasks and charms: one base for all the filter and the plan treat alike."""
        if not hasattr(self, "_kinds"):
            found = {}
            for klass in (*GEAR_CLASSES, "Jewels", *FLASK_CLASSES):
                for base in bases_of_class(klass):
                    low = klass in GEAR_CLASSES and klass not in JEWELLERY_CLASSES \
                        and (base_info(base)[2] or 0) < CRAFT_DROP
                    probe = ItemFacts(item_class=klass, base=base)
                    found.setdefault((klass, defence_kind(base), low, base in TIMELOST, self.signature(probe)), base)
            self._kinds = [(key[0], base) for key, base in found.items()]
        return self._kinds

    def item_levels(self, item_class, base):
        """Item levels on both sides of each border the filter draws for a base; None (unknown) without any."""
        signature = self.signature(ItemFacts(item_class=item_class, base=base))
        if (item_class, signature) not in self.levels:
            borders = {int(statement.values[0]) for block, own in self._class(item_class)[0]
                       if all(signature[number] is not False for number in own) for statement in block.conditions
                       if statement.keyword == "ItemLevel" and statement.values[0].isdigit()}
            self.levels[item_class, signature] = sorted(
                {level for border in borders for level in (border - 1, border, border + 1)}) or (None,)
        return self.levels[item_class, signature]

    def verdict(self, item, area_level):
        facts = self.signature(item), area_level, _facts(item)
        if facts not in self.verdicts:
            self.verdicts[facts] = evaluate(self._part(item), item, area_level)
        return self.verdicts[facts]

    def shows(self, item, area_level):
        return self.verdict(item, area_level).shown is not False

    def names(self):
        """Every base name the filter writes out: the game knows them, so "==" is safe."""
        if not hasattr(self, "_names"):
            self._names = {value for block in self.document.blocks for value in block.names("BaseType")}
        return self._names


class _Narrowed:
    """The conditions of a hiding block, to repeat in a block that takes some of its items out again."""

    def __init__(self, document, block):
        self.own = [(statement.keyword, document.lines[statement.line].strip()) for statement in block.conditions]

    def lines(self, *extra):
        """The block's conditions with the extra ones: a line of the same keyword gives way, except a number's other
        end, and nothing stands there twice."""
        spans = ("AreaLevel", "ItemLevel", "DropLevel", "Quality", "Sockets")
        given = {line.split()[0] for line in extra}
        kept = [line for keyword, line in self.own if keyword in spans or keyword not in given]
        return tuple(dict.fromkeys([*kept, *extra]))


# ---------------------------------------------------------------------------------------------- the builder


class Builder:
    """One run of `build`: the plan's answers as filter blocks."""

    def __init__(self, plan, document=None, prices=None):
        self.plan, self.prices = plan, prices or Prices()
        self.source = document
        self.settings = resolve(plan, self.prices)
        # "Wie FilterBlade" needs a FilterBlade filter; the Runbook's own has Duo for it (Fabi, 22.12.2026).
        self.palette = plan.palette or ("" if document is not None else DEFAULT_STYLE)
        self.looks = Looks(document, self.palette)
        self.mine, self.other = gear_groups(plan)
        self.memory = Memory(_price_key(plan), self.settings.min_price)
        self.rules = [with_current_best(rule, document) for rule in rules_in_order(plan)]
        self.economy = [block for block in document.enabled() if block.type_path == ECONOMY and block.kind == "Show"] \
            if document is not None else []
        self._judge_prices()

    # -- prices

    def _judge_prices(self):
        """The cut and the step of every priced base, both held close to a border (Memory)."""
        before, limit = self.plan.memory, self.settings.min_price
        known = bool(before.steps) and before.limit == limit
        self.cuts, self.steps = {}, {}
        if not self.prices:
            self.memory.steps, self.memory.cuts = dict(before.steps), dict(before.cuts)
            return
        for name in sorted({*self.prices.base, *(shard for shard in SHARDS if self.prices.of(shard))}):
            klass = _class_of(name)
            price = self.prices.of(name)
            if name == DIVINE or klass in UNPRICED:
                continue
            self.steps[name] = price_step(price / self.prices.divine, before.steps.get(name))
            if klass.startswith("Uncut") or name == GOLD:
                continue  # their switch decides
            cut = stack_cut(price, limit, stacks_of(name), before.cuts.get(name), known and name in before.steps)
            if cut != 1:
                self.cuts[name] = cut
        self.memory.steps, self.memory.cuts = dict(self.steps), dict(self.cuts)
        # A base with a dear unique looks like it, even while another unique of it has no price.
        rich = {base: price for base, price in self.prices.partly.items()
                if price >= PRICE_STEPS[4] * self.prices.divine}
        for base, price in {**self.prices.uniques, **rich}.items():
            self.steps["unique:" + base] = price_step(price / self.prices.divine, before.steps.get("unique:" + base))
            self.memory.steps["unique:" + base] = self.steps["unique:" + base]

    # -- what the plan wants, item by item

    def wish(self, item, area_level):
        """(shown, why) the plan wants for an item; shown None leaves it to the look below (FilterBlade's filter or
        the Runbook's own, which shows everything). The blocks below say the same in the game's words."""
        if is_divine(item):
            return True, "divine"
        for rule in self.rules:
            if rule_hits(rule, item):
                return rule.level != "hide", "rule"
        return self._open_wish(item, area_level)

    def _open_wish(self, item, area_level):
        """The same without the single rules, which stand above everything."""
        if item.item_class in QUEST_CLASSES:
            return True, "quest"
        settings, switches = self.settings, self.settings.switches
        klass = item.item_class
        if item.base in self.steps and not klass.startswith("Uncut") and item.rarity != "Unique":
            cut = self.cuts.get(item.base, 1)
            if (cut == 0 or item.stack_size < cut) and (settings.price_everywhere or area_level >= MAPS):
                return False, "price"
            return True, "price"
        if item.base == GOLD:
            hidden = not switches["gold"].on or item.stack_size < switches["gold"].limit
            return not (hidden and self._reaches("gold", area_level)), "plan"
        if item.rarity == "Unique":
            return self._unique_wish(item), "plan"
        if self._special(item) or self._valued(item, area_level):
            return True, "plan"
        if klass == "Waystones":
            limit = switches["waystones"].limit if switches["waystones"].on else 17
            return (item.waystone_tier or 0) >= limit, "plan"
        if klass.startswith("Uncut"):
            return self._gem_wish(item), "plan"
        if klass == "Jewels":
            hidden = item.base in PLAIN_JEWELS and (
                not switches["jewels"].on or switches["jewels"].limit == 2 and item.rarity != "Rare")
            return self._soft_wish("jewels", hidden, area_level), "plan"
        if klass in FLASK_CLASSES:
            hidden = not switches["flasks"].on and not (
                klass == "Charms" and self._open("flasks") and (item.quality or 0) >= CHARM_QUALITY)
            return self._soft_wish("flasks", hidden, area_level), "plan"
        if klass in GEAR_CLASSES and item.rarity in GEAR_RARITIES:
            return self._gear_wish(item, area_level), "plan"
        if settings.amount == "all" or klass in DROPS and self._nobody_knows(item, area_level):
            return True, "plan"
        return None, "plan"

    def _special(self, item):
        """What sells whatever the player wears: Time-Lost jewels, and in the Runbook's own filter what FilterBlade shows
        before any hiding rule, its exotic bases and what Vaal Orbs or a Mirror made of an item."""
        if item.rarity not in GEAR_RARITIES:
            return False
        if item.base in TIMELOST:
            return True
        if self.source is not None or self.settings.place == "currency":
            return False
        return item.base in EXOTIC_BASES or item.base in RARE_BASES or item.twice_corrupted \
            or item.mirrored and item.rarity == "Rare"

    def _open(self, key):
        """Whether the questions decide about normal bases or flasks, not the player's own switch: only then do the
        dear ones among them stay."""
        chosen = self.plan.switches[key]
        if key == "bases":
            return chosen.on is not False and chosen.limit is None and self.settings.place != "currency"
        return chosen.on is None

    def _valued(self, item, area_level):
        """A normal base crafters pay for: the FilterBlade filter at hand names them, else CRAFT_BASES does."""
        if item.rarity != "Normal" or not self._open("flasks" if item.item_class in FLASK_CLASSES else "bases"):
            return False
        if self.source is None:
            return item.base in CRAFT_BASES + CRAFT_CHARMS and (item.item_level or 0) >= CRAFT_LEVEL \
                and not item.corrupted and not item.mirrored
        return any(all(condition_holds(statement, item, area_level) for statement in block.conditions)
                   for block in self.economy)

    def _nobody_knows(self, item, area_level):
        """No market price, and the source hides it with a whole class instead of by its name: better shown."""
        if self.source is None:
            return False
        verdict = SourceView.of(self.source).verdict(item, area_level)
        return verdict.shown is False and verdict.block.condition("BaseType") is None

    def _reaches(self, key, area_level):
        """An open switch follows the place the player named: maps only, unless he plays the campaign or wants
        currency only. One he set himself holds everywhere."""
        chosen = self.plan.switches[key]
        return chosen.on is not None or chosen.limit is not None or self.settings.place == "currency" \
            or (area_level >= MAPS) == (self.settings.place != "campaign")

    def _soft_wish(self, key, hidden, area_level):
        if hidden:
            return False if self._reaches(key, area_level) else None
        return True if self.settings.amount == "all" or self.plan.switches[key].on else None

    def _unique_wish(self, item):
        """Only a base whose uniques all have a price below the limit may go: Headhunter has none on some days."""
        price = self.prices.uniques.get(item.base)
        return price is None or price >= self._unique_limit()

    def _unique_limit(self):
        """Exalted Orbs a unique has to be worth; switched off, a Divine Orb."""
        switch = self.settings.switches["uniques"]
        return switch.limit if switch.on else self.prices.divine

    def _gem_wish(self, item):
        switch = self.settings.switches["gems"]
        if switch.on:  # support gems end at level 5: the limit is about the other two
            return item.base.startswith(UNCUT[2]) or (item.gem_level or 0) >= switch.limit
        return self._gem_worth(item.base.split(" (")[0], item.gem_level)

    def _gem_worth(self, base, level):
        price = self.prices.of(f"{base} (Level {level})")
        return bool(price and self.prices and price >= self.prices.divine)

    def _gear_wish(self, item, area_level):
        settings = self.settings
        mine = is_mine(self.plan, item.item_class, item.base)
        in_maps, everywhere = area_level >= MAPS, settings.place == "currency"
        if settings.place == "campaign":
            if in_maps:
                return None
            index = GEAR_RARITIES[::-1].index(item.rarity) * 2 + (not mine)
            if area_level > self._campaign_area(index, item.item_class) or self._outdated(item, area_level):
                return False
            return True if item.rarity == "Rare" or settings.amount == "all" else None
        if not in_maps and not everywhere:
            return None
        if item.rarity == "Normal":
            limit = settings.tiers[4 if mine else 5]
            if (item.item_level or 0) < limit or limit and item.item_class not in JEWELLERY_CLASSES \
                    and (item.drop_level or 0) < CRAFT_DROP:
                return False
            return True if settings.amount == "all" or self.plan.switches["bases"].on else None
        limit = self._tier(item.rarity, mine, item.item_class)
        if limit == NEVER:
            return None if item.identified and not everywhere else False
        if item.identified or item.unid_tier is None:
            return True if limit <= 1 else None
        return item.unid_tier >= limit

    def _outdated(self, item, area_level):
        return self.settings.amount not in ("all", "much") and item.rarity in ("Normal", "Magic") \
            and item.item_class not in JEWELLERY_CLASSES \
            and any(area_level >= area and (item.drop_level or 0) < drop for area, drop in OUTDATED)

    def _tier(self, rarity, mine, item_class):
        limit = self.settings.tiers[(0 if rarity == "Rare" else 2) + (not mine)]
        if limit == NEVER and rarity == "Rare" and item_class in JEWELLERY_CLASSES \
                and self.settings.switches["gear"].on and self.settings.place != "currency":
            return 5  # a rare ring of the best tier sells, whatever the player wears
        return limit

    def _campaign_area(self, index, item_class):
        if index == 1 and item_class in JEWELLERY_CLASSES and self.settings.switches["gear"].on:
            return END
        return self.settings.areas[index]

    # -- rules (tab A)

    def rule_blocks(self):
        blocks = []
        for rule in self.rules:
            conditions, kind = self._rule_conditions(rule)
            if conditions is None:
                continue
            style, actions = ("", ()) if rule.level == "hide" else self.looks.level(
                kind, rule.level, rule.sound, rule.beam, rule.minimap, _rarities(conditions))
            blocks.append(_block("Hide" if rule.level == "hide" else "Show", "runbook->rule", rule.id, conditions,
                                 actions, style))
        return blocks

    def _rule_conditions(self, rule):
        known = known_classes() if rule.scope == "class" else ()  # the game rejects a filter with a wrong name
        names = tuple(name for name in rule.names if name != DIVINE and (
            name in known and name not in QUEST_CLASSES if known else _class_of(name) not in ("", *QUEST_CLASSES)))
        rarities = rule.rarities or (GEAR_RARITIES if _rule_gear(rule) else ())
        rarities = tuple(rarity for rarity in RARITIES if rarity in rarities)
        lines = ["Rarity " + " ".join(rarities)] if rarities and len(rarities) < len(RARITIES) else []
        # "Up to T3" says "from T1", too: what has no tier may count as 0 in the game.
        lines += [f"UnidentifiedItemTier {operator} {tier}" for operator, tier in (
            (">=", rule.min_tier or (1 if rule.max_tier else None)), ("<=", rule.max_tier)) if tier]
        if rule.scope == "rarity":
            return [*lines, _classes(GEAR_CLASSES)], "gear"
        if not names:
            return None, ""
        klass = names[0] if rule.scope == "class" else _class_of(names[0])
        lines.append(_classes(names) if rule.scope == "class" else _bases(names))
        if rule.scope == "class" and rule.keep:
            others = sorted({base for name in names for base in bases_of_class(name)} - set(rule.keep))
            if not others:
                return None, ""
            lines.append(_bases(others, rule.keep))
        return lines, kind_of(klass, rarities[0] if len(rarities) == 1 else "", names[0])

    # -- hiding: prices, switches, questions

    def _price_hides(self, view):
        by_cut = {}
        area = ("AreaLevel >= 65",) if not self.settings.price_everywhere else ()
        for name, cut in self.cuts.items():
            if view is not None and not self._source_shows_below(view, name, cut):
                continue
            by_cut.setdefault(cut, []).append(name)
        blocks = []
        for cut, names in sorted(by_cut.items()):
            stack = (f"StackSize < {cut}",) if cut else ()
            blocks.append(_block("Hide", "runbook->price", f"below{cut or ''}", (*stack, _bases(names), *area)))
        return blocks

    def _source_shows_below(self, view, name, cut):
        areas = (self.settings.area_level, 30) if self.settings.price_everywhere else (self.settings.area_level,)
        stacks = [1, *(stack for stack in stacks_of(name) if stack < cut or not cut)]
        return any(view.shows(self._currency(name, stack), area) for area in areas for stack in stacks)

    @staticmethod
    def _currency(name, stack=1):
        klass = _class_of(name)
        return ItemFacts(item_class=klass, base=name, rarity="Gem" if "Gem" in klass else "Currency" if klass in
                         CURRENCY_CLASSES else "Normal", stack_size=stack, resolved=True)

    def _switch_area(self, key):
        """The AreaLevel line of a switch, as `_reaches` judges it."""
        if self._reaches(key, 1) and self._reaches(key, MAPS):
            return ()
        return ("AreaLevel >= 65",) if self._reaches(key, MAPS) else ("AreaLevel < 65",)

    def _switch_hides(self):
        switches, blocks = self.settings.switches, []

        def hide(tier, *conditions):
            blocks.append(_block("Hide", "runbook->plan", tier, conditions))

        gold = switches["gold"]
        if not gold.on or gold.limit > 1:
            hide("gold", *((f"StackSize < {int(gold.limit)}",) if gold.on else ()), _bases((GOLD,)),
                 *self._switch_area("gold"))
        if cheap := [base for base, price in self.prices.uniques.items() if price < self._unique_limit()]:
            hide("uniques", "Rarity Unique", _bases(sorted(cheap)))
        waystones = switches["waystones"]
        if not waystones.on or waystones.limit > 1:
            hide("waystones", _classes(("Waystones",)),
                 *((f"WaystoneTier < {int(waystones.limit)}",) if waystones.on else ()))
        gems = switches["gems"]
        if gems.on and gems.limit > 1:
            hide("gems", f"GemLevel < {int(gems.limit)}", _bases(UNCUT[:2]))
        elif not gems.on:
            for gem in UNCUT:
                cheap = [level for level in range(1, 21) if not self._gem_worth(gem, level)]
                for low, high in _runs(cheap):
                    hide(f"gems{UNCUT.index(gem) + 1}", *_range("GemLevel", low, high, 1, 20), _bases((gem,)))
        jewels = switches["jewels"]
        if not jewels.on or jewels.limit == 2:
            hide("jewels", "Rarity " + " ".join(GEAR_RARITIES if not jewels.on else GEAR_RARITIES[:2]),
                 _classes(("Jewels",)), _bases(PLAIN_JEWELS), *self._switch_area("jewels"))
        if not switches["flasks"].on:
            charms = self._open("flasks")  # those of high quality stay then
            if charms:
                hide("charms", f"Quality < {CHARM_QUALITY}", "Rarity Normal Magic Rare", _classes(("Charms",)),
                     *self._switch_area("flasks"))
            hide("flasks", "Rarity Normal Magic Rare", _classes(FLASK_CLASSES[:2] if charms else FLASK_CLASSES),
                 *self._switch_area("flasks"))
        return blocks

    def _gear_hides(self):
        settings, blocks = self.settings, []

        def hide(tier, *conditions):
            blocks.append(_block("Hide", "runbook->plan", tier, conditions))

        if settings.place == "campaign":
            for mine, groups in ((True, self.mine), (False, self.other)):
                for number, group in enumerate(groups):
                    jewellery = not mine and group == [_classes(tuple(
                        klass for klass in JEWELLERY_CLASSES if klass not in self.plan.jewellery))]
                    by_area = {}
                    for index, rarity in enumerate(GEAR_RARITIES[::-1]):
                        area = self._campaign_area(index * 2 + (not mine), JEWELLERY_CLASSES[0] if jewellery else "")
                        by_area.setdefault(area, []).append(rarity)
                    for area, rarities in by_area.items():
                        if area < END:
                            hide(f"campaign{'' if mine else 'other'}{number}a{area}", "Rarity " + " ".join(rarities),
                                 *group, *((f"AreaLevel > {area}",) if area else ()), "AreaLevel < 65")
            shown = [rarity for rarity, index in (("Normal", 4), ("Magic", 2)) if max(settings.areas[index:index + 2])
                     >= OUTDATED[0][0]]
            if settings.amount not in ("all", "much") and shown:
                for area, drop in OUTDATED:
                    if area <= max(settings.areas[2:]):
                        hide(f"outdated{area}", "Rarity " + " ".join(shown), f"DropLevel < {drop}", _classes(tuple(
                            klass for klass in GEAR_CLASSES if klass not in JEWELLERY_CLASSES)),
                             f"AreaLevel >= {area}", "AreaLevel < 65")
            return blocks
        everywhere = settings.place == "currency"
        area = () if everywhere else ("AreaLevel >= 65",)
        rest = tuple(klass for klass in JEWELLERY_CLASSES if klass not in self.plan.jewellery)
        rows = [(f"worn{number}", group, True, "") for number, group in enumerate(self.mine)]
        rows += [(f"other{number}", group, False, rest[0] if rest and group == [_classes(rest)] else "")
                 for number, group in enumerate(self.other)]
        cuts = [(name, group, {rarity: self._tier(rarity, mine, klass) for rarity in ("Magic", "Rare")})
                for name, group, mine, klass in rows]
        if all(found == cuts[0][2] for _, _, found in cuts):
            cuts = [("all", [_classes(GEAR_CLASSES)], cuts[0][2])]
        for name, group, found in cuts:
            for tier in dict.fromkeys(found.values()):
                if tier > 1:  # from 1: what is identified may count as 0 in the game, and stays
                    line = ["UnidentifiedItemTier >= 1", f"UnidentifiedItemTier < {tier}"] if tier != NEVER else \
                        [] if everywhere else ["Identified False"]
                    hide(f"{name}{'never' if tier == NEVER else 't' + str(tier)}",
                         "Rarity " + " ".join(rarity for rarity in found if found[rarity] == tier), *line, *group,
                         *area)
        worn, other = settings.tiers[4:]
        if worn == other or not self.other:
            rows = [("all", [_classes(GEAR_CLASSES)], True, "")]
        for name, group, mine, _ in rows:
            if limit := worn if mine else other:
                hide(f"normal{name}", "Rarity Normal", *([f"ItemLevel < {int(limit)}"] if limit < NO_LEVEL else []),
                     *group, *area)
        if any(0 < limit < NO_LEVEL for limit in (worn, other)):
            hide("normallow", "Rarity Normal", f"DropLevel < {CRAFT_DROP}",
                 _classes(tuple(klass for klass in GEAR_CLASSES if klass not in JEWELLERY_CLASSES)), *area)
        return blocks

    # -- bringing back what the source hides

    def rescue_blocks(self, view):
        """{line of a hiding block of the source: blocks that go right before it} for everything the plan wants and
        the source hides, as strict FilterBlade filters do. Each repeats the conditions of the block it stands before
        and adds the plan's own, so it touches nothing the source shows."""
        found = {}
        for kind, item, area in self._probes(view):
            verdict = view.verdict(item, area)
            if verdict.shown is False:
                wanted = self._open_wish(item, area)[0]
                block = found.setdefault(verdict.block.start, (verdict.block, {}))[1]
                block.setdefault((kind, bool(wanted)), []).append(item)
        writers = {"priced": self._rescue_priced, "unique": self._rescue_uniques, "waystone": self._rescue_waystones,
                   "gem": self._rescue_gems, "gold": self._rescue_gold, "gear": self._rescue_gear}
        inserts = {}
        for line, (block, kinds) in found.items():
            for kind, writer in writers.items():
                if items := kinds.get((kind, True)):
                    others = kinds.get((kind, False), ())
                    inserts.setdefault(line, []).extend(writer(_Narrowed(self.source, block), items, others))
        return inserts

    def _probes(self, view):
        """(kind, item, area) of everything the source may hide although the plan wants it."""
        place, names = self.settings.place, view.names()
        areas = {"campaign": (10, 30, 55), "early": (66, 70, 76), "late": (79, 82), "currency": (30, 82)}[place]
        every = sorted({*(name for name in self.steps if not name.startswith("unique:")), *names})
        every = sorted({*every, *(base for klass in DROPS for base in bases_of_class(klass))})
        priced = {name.partition(":")[2] for name in self.steps if name.startswith("unique:")}
        uniques, kinds = sorted(priced), set()
        for klass in (*GEAR_CLASSES, "Jewels", "Relics", "Tablet", *FLASK_CLASSES):
            for base in bases_of_class(klass):  # one without a price for all the filter treats alike
                key = klass, view.signature(ItemFacts(item_class=klass, base=base))
                if base not in priced and key not in kinds:
                    kinds.add(key)
                    uniques.append(base)
        for area in areas:
            for name in every:
                klass = _class_of(name)
                if klass and klass not in UNPRICED and name not in (DIVINE, GOLD) and not klass.startswith("Uncut"):
                    levels = view.item_levels(klass, name)
                    for stack in (1, *stacks_of(name)):
                        for level in levels:
                            yield "priced", replace(self._currency(name, stack), item_level=level), area
            for name in uniques:
                yield "unique", ItemFacts(item_class=_class_of(name), base=name, rarity="Unique", item_level=area,
                                          identified=False, resolved=True), area
            for tier in range(1, 17):
                for rarity in GEAR_RARITIES:
                    yield "waystone", ItemFacts(item_class="Waystones", base=f"Waystone (Tier {tier})", rarity=rarity,
                                                waystone_tier=tier, item_level=area, resolved=True), area
            for gem in UNCUT:
                for level in range(1, 6 if gem == UNCUT[2] else 21):
                    yield "gem", ItemFacts(item_class=gem + "s", base=gem, rarity="Gem", gem_level=level,
                                           resolved=True), area
            for pile in self._piles():
                yield "gold", replace(self._currency(GOLD), stack_size=pile), area
            for klass, base in view.kinds():
                gear = klass in GEAR_CLASSES
                for rarity in GEAR_RARITIES if gear or klass == "Jewels" else GEAR_RARITIES[:2]:
                    # Without a tier there is no telling whether the game counts 0: both have to show.
                    for tier in (1, 2, 3, 4, 5, None, 0) if gear and rarity != "Normal" else (None, 0):
                        yield "gear", ItemFacts(item_class=klass, base=base, rarity=rarity, item_level=area,
                                                identified=rarity == "Normal" or gear and not tier, unid_tier=tier,
                                                resolved=True), area

    def _piles(self):
        """Pile sizes that tell the source's gold blocks and the plan's limit apart."""
        sizes = {int(statement.values[0]) for block in self.source.enabled() if GOLD in block.names("BaseType")
                 for statement in block.conditions
                 if statement.keyword == "StackSize" and statement.values[0].isdigit()}
        return sorted(sizes | {1, int(self.settings.switches["gold"].limit) or 1})

    def _rescue_priced(self, narrowed, items, _others):
        found = {}
        stacks = {}
        for item in items:
            stacks.setdefault(item.base, set()).add(item.stack_size)
        for name, sizes in stacks.items():
            low, high = min(sizes), next((stack for stack in stacks_of(name) if stack > max(sizes)), None)
            style = STEP_STYLES[kind_of(_class_of(name), "", name)][self.steps.get(name, len(PRICE_STEPS))]
            found.setdefault((style, low, high), []).append(name)
        blocks = []
        for (style, low, high), names in sorted(found.items(), key=lambda row: (row[0][0], row[0][1])):
            stack = [f"StackSize >= {low}"] * (low > 1) + [f"StackSize < {high}"] * (high is not None)
            blocks.append(_block("Show", "runbook->price", f"{style.rsplit('_', 1)[-1]}{low if low > 1 else ''}",
                                 narrowed.lines(*stack, _bases(sorted(names))), self.looks.style(style), style))
        return blocks

    def _rescue_uniques(self, narrowed, items, others):
        """The priced ones by their step; those without a price by the block behind them, whatever their base."""
        priced = sorted({item.base for item in items if "unique:" + item.base in self.steps})
        blocks = [_block("Show", "runbook->plan", f"uniques{style.rsplit('_', 1)[-1]}",
                         narrowed.lines("Rarity Unique", _bases(bases)), self.looks.style(style), style)
                  for style, bases in _grouped(priced, lambda name: STEP_STYLES["uniques"][
                      self.steps["unique:" + name]])]
        if len(priced) < len({item.base for item in items}):
            if cheap := sorted({item.base for item in others}):
                blocks.append(_block("Hide", "runbook->plan", "uniquescheap",
                                     narrowed.lines("Rarity Unique", _bases(cheap))))
            style = STEP_STYLES["uniques"][-1]
            blocks.append(_block("Show", "runbook->plan", "uniquesrest", narrowed.lines("Rarity Unique"),
                                 self.looks.style(style), style))
        return blocks

    def _rescue_waystones(self, narrowed, items, _others):
        tiers, blocks = {}, []
        for rarity in GEAR_RARITIES:
            for run in _runs({item.waystone_tier for item in items if item.rarity == rarity}):
                tiers.setdefault(run, []).append(rarity)
        style, look = self.looks.level("maps", "quiet")
        for (low, high), rarities in sorted(tiers.items()):
            blocks.append(_block("Show", "runbook->plan", f"waystones{low}", narrowed.lines(
                *_range("WaystoneTier", low, high, 1, 16), *(["Rarity " + " ".join(rarities)] if len(rarities) < 3
                                                            else []), _classes(("Waystones",))), look, style))
        return blocks

    def _rescue_gems(self, narrowed, items, _others):
        levels, blocks = {}, []
        for gem in UNCUT:
            for run in _runs({item.gem_level for item in items if item.base == gem}):
                levels.setdefault(run, []).append(gem)
        style, look = self.looks.level("gems", "quiet")
        for (low, high), names in sorted(levels.items()):
            blocks.append(_block("Show", "runbook->plan", f"gems{low}", narrowed.lines(
                *([] if high == 5 and names == [UNCUT[2]] and low == 1 else _range("GemLevel", low, high, 1, 20)),
                _bases(names)), look, style))
        return blocks

    def _rescue_gold(self, narrowed, items, _others):
        sizes = {item.stack_size for item in items}
        high = next((size for size in self._piles() if size > max(sizes)), None)
        stack = [f"StackSize >= {min(sizes)}"] * (min(sizes) > 1) + [f"StackSize < {high}"] * (high is not None)
        return [_block("Show", "runbook->plan", "gold", narrowed.lines(*stack, _bases((GOLD,)), *self._area_lines()),
                       self.looks.style("gold_pilesmall"), "gold_pilesmall")]

    def _rescue_gear(self, narrowed, items, others):
        """Gear, jewels, flasks and charms by class, rarity and tier. The armour kind only comes in where the block
        hides kinds the plan leaves hidden, too; so do the names of Time-Lost jewels."""
        def combo(item):
            return item.item_class, item.rarity, item.unid_tier or None

        unwanted, tiers = {combo(item) for item in others}, {}
        for item in items:
            kind = None
            if combo(item) in unwanted and item.item_class in (*WORN_ARMOUR, "Jewels"):
                kind = TIMELOST if item.base in TIMELOST else defence_kind(item.base)
            tiers.setdefault((item.item_class, item.rarity, kind), set()).add(item.unid_tier or None)
        groups = {}
        for (klass, rarity, kind), found in tiers.items():
            for run in [None] if len(found) == 5 or None in found else _runs(found):
                look = "jewels" if klass == "Jewels" else "flasks" if klass in FLASK_CLASSES else "gear"
                groups.setdefault((look, rarity, kind, run), []).append(klass)
        merged = {}  # rarities of the same classes and tiers in one block
        for (look, rarity, kind, run), classes in groups.items():
            merged.setdefault((look, kind, run, tuple(classes)), []).append(rarity)
        blocks = []
        for (look, kind, run, classes), rarities in merged.items():
            style, actions = self.looks.level(look, "quiet")
            tier = _range("UnidentifiedItemTier", *run, 0, 5) if run else []
            blocks.append(_block("Show", "runbook->plan", f"{look}{len(blocks) + 1}", narrowed.lines(
                "Rarity " + " ".join(rarities), *tier, _classes(classes),
                *([_bases(kind)] if kind is TIMELOST else _defence_lines(kind) if kind is not None else ()),
                *self._area_lines()), actions, style))
        return blocks

    def _area_lines(self):
        place = self.settings.place
        return () if place == "currency" else ("AreaLevel < 65",) if place == "campaign" else ("AreaLevel >= 65",)

    # -- the Runbook's own filter

    def own_filter(self):
        """The lines of a complete filter without a FilterBlade source: every kind of item has its look, nothing is
        hidden here (`hide_blocks` does that), and what no block knows is shown at the end."""
        lines = []

        def show(type_path, tier, style, *conditions, look=None):
            look = look or self.looks.style(style, _rarities(conditions))
            lines.extend([*_block("Show", type_path, tier, conditions, look, style), ""])

        settings = self.settings
        lines += _heading("0010", "Divine Orb")
        show("currency", "s", DIVINE_STYLE, 'Class == "Stackable Currency"', _bases((DIVINE,)), look=divine_look())
        # Rules and gold limits of the plan go in here, right before this heading.
        lines += _heading("0100", "Gold")
        gold = settings.switches["gold"]
        least = 0 if self._switch_area("gold") else gold.limit if gold.on else float("inf")
        above = float("inf")
        for tier, size, style in (("stack3", 5000, "gold_pilehuge"), ("stack2", 1000, "gold_pilelarge"),
                                  ("stack1", 250, "gold_pilemedium"), ("any", 0, "gold_pilesmall")):
            if above > least:
                show("gold", tier, style, *([f"StackSize >= {size}"] if size else []), _bases((GOLD,)))
            above = size
        lines += _heading("0200", "Quest Items")
        show("quest", "any", "typebased_quest", _classes(QUEST_CLASSES))
        lines += _heading("0250", "Special Bases")
        show("jewels", "timelost", "exotics_btier", "Rarity Normal Magic Rare", _bases(TIMELOST))
        if settings.place != "currency":
            show("exoticbases", "super", "exotics_btier", "Rarity Normal Magic Rare", _bases(EXOTIC_BASES))
            show("exoticbases", "pseudo", "exotics_ctier", "Rarity Normal Magic Rare", _bases(RARE_BASES))
            show("exotic->state", "twicecorruptedrare", "exotics_btier", "TwiceCorrupted True", "Rarity Rare")
            show("exotic->state", "twicecorruptedmagic", "exotics_ctier", "TwiceCorrupted True",
                 "Rarity Normal Magic")
            show("exotic->state", "mirroredrare", "exotics_ctier", "Mirrored True", "Rarity Rare")
        gear = settings.switches["gear"].on or settings.switches["bases"].on
        if gear and settings.switches["bases"].on:
            lines += _heading("0300", "Exceptional Items (Quality, Sockets)")
            big = ("Body Armours", "Bows", "Crossbows", "Quarterstaves", "Staves", "Talismans", "Two Hand Axes",
                   "Two Hand Maces", "Two Hand Swords")
            small = tuple(klass for klass in GEAR_CLASSES if klass not in big and klass not in
                          (*JEWELLERY_CLASSES, "Quivers"))
            rarities = "Rarity " + " ".join(GEAR_RARITIES)
            show("exotic->exceptional", "sockets3", "exotics_btier", "Corrupted False", "Sockets >= 3", rarities,
                 _classes(big))
            show("exotic->exceptional", "sockets2", "exotics_btier", "Corrupted False", "Sockets >= 2", rarities,
                 _classes(small))
            show("exotic->exceptional", "quality", "exotics_ctier", "Corrupted False", "Quality >= 21", rarities,
                 _classes(GEAR_CLASSES))
        if dear := (CRAFT_BASES if self._open("bases") else ()) + (CRAFT_CHARMS if self._open("flasks") else ()):
            lines += _heading("0400", "Economy Crafting Bases")
            show(ECONOMY, "own", "itemproperty_becocraft", "Mirrored False", "Corrupted False",
                 f"ItemLevel >= {CRAFT_LEVEL}", "Rarity Normal", _bases(dear))
        # Prices and amount go in here, right before this heading, as with FilterBlade's export.
        lines += _heading("0600", "Gear")
        if gear:
            self._own_gear(show)
        lines += _heading("0700", "Uniques")
        self._own_uniques(show)
        lines += _heading("2000", "Jewels, Relics, Flasks, Charms")
        if settings.switches["jewels"].on or not self._reaches("jewels", 1):
            show("jewels", "rare", "gear_jewelrare", "Rarity Rare", _classes(("Jewels",)))
            if settings.switches["jewels"].limit != 2 or self._switch_area("jewels"):
                show("jewels", "any", "gear_jewelmagic", "Rarity Normal Magic", _classes(("Jewels",)))
        show("relics", "any", "exotics_dtier", _bases(RELICS))
        if settings.switches["flasks"].on or self._switch_area("flasks"):
            show("flasks", "any", "typebased_flaskcharms", _classes(FLASK_CLASSES))
        lines += _heading("2200", "Gems")
        self._own_gems(show)
        lines += _heading("2400", "Waystones")
        for tier, low, style in (("t16", 16, "maps_specialb"), ("t15", 15, "maps_regularhighest"),
                                 ("t12", 12, "maps_regularhigh"), ("t7", 7, "maps_regularmid"),
                                 ("t1", 1, "maps_regularlow")):
            switch = settings.switches["waystones"]
            following = {16: 17, 15: 16, 12: 15, 7: 12, 1: 7}[low]
            if switch.on and following > switch.limit:
                show("waystones", tier, style, *([f"WaystoneTier >= {low}"] if low > 1 else []),
                     _classes(("Waystones",)))
        lines += _heading("2500", "Currency")
        self._own_priced(show)
        lines += _heading("3700", "Everything else", "What no block above knows is shown, always.")
        show("anyremaining", "restex", "utility_unknownitem")
        while lines and not lines[-1]:
            lines.pop()
        return lines

    def _own_gear(self, show):
        settings = self.settings
        maps, campaign = "AreaLevel >= 65", "AreaLevel < 65"
        currency = settings.place == "currency"
        for number, group in enumerate(self.mine):
            for limit, key, tier, style, rarity in (
                    (settings.tiers[0], "ut->rare", 5, "exotics_btier", "Rare"),
                    (settings.tiers[0], "ut->rare", 4, "gear_tieredjewellery", "Rare"),
                    (settings.tiers[2], "ut->magic", 5, "gear_highlightdrop2", "Magic")):
                if limit <= tier:
                    show(key, f"worn{number}t{tier}", style, f"Rarity {rarity}", f"UnidentifiedItemTier >= {tier}",
                         *group, maps)
        if self.other and not currency:
            rest = tuple(klass for klass in JEWELLERY_CLASSES if klass not in self.plan.jewellery)
            classes = GEAR_CLASSES if settings.tiers[1] <= 5 else rest if settings.switches["gear"].on else ()
            if classes:
                show("ut->rare", "othert5", "gear_tieredjewellery", "Rarity Rare", "UnidentifiedItemTier >= 5",
                     _classes(classes), maps)
        if settings.tiers[4] < NO_LEVEL:
            level = f"ItemLevel >= {max(int(settings.tiers[4]), 75) if settings.tiers[4] else 82}"
            rings = tuple(klass for klass in JEWELLERY_CLASSES if is_mine(self.plan, klass, ""))
            for number, group in enumerate([*([[_classes(rings)]] if rings else []), *self.mine]):
                if rings and group == [_classes(rings)] and number:
                    continue
                drop = [f"DropLevel >= {CRAFT_DROP}"] if number or not rings else []
                show("endgame->normalcraft", f"worn{number}", "itemproperty_becocraft", level, *drop,
                     "Rarity Normal", *group, maps)
        if not currency:
            for number, group in enumerate(self.mine):
                show("leveling->rare", f"worn{number}", "gear_tieredjewellery", "Rarity Rare", *group, campaign)
                if not settings.everything_mine:
                    show("leveling->magic", f"worn{number}", "gear_highlightdrop2", "Rarity Magic", *group, campaign)
        if settings.switches["gear"].on or not currency:  # in maps switched off: still there on the way to them
            show("rr", "any", "gear_weakrare1", "Rarity Rare", _classes(GEAR_CLASSES))
            show("anygear", "magic", "gear_weakrare1", "Rarity Magic", _classes(GEAR_CLASSES))
        show("anygear", "normal", "gear_vendor", "Rarity Normal", _classes(GEAR_CLASSES))

    def _own_gems(self, show):
        settings = self.settings
        switch = settings.switches["gems"]
        limit = switch.limit
        for gem in UNCUT:
            name = gem.split()[1].casefold()
            if not switch.on:
                if any(self._gem_worth(gem, level) for level in range(1, 21)):
                    show("gems->uncut", name, "typebased_gems1", _bases((gem,)))
                continue
            if gem == UNCUT[2]:
                show("gems->uncut", name, "typebased_gems2", _bases((gem,)))
                continue
            show("gems->uncut", f"{name}20", DIVINE_STYLE, "GemLevel >= 20", _bases((gem,)))
            if limit <= 19:
                show("gems->uncut", f"{name}19", "typebased_gems1", "GemLevel >= 19", _bases((gem,)))
            if limit <= 18:
                show("gems->uncut", f"{name}campaign", "typebased_gems2", _bases((gem,)), "AreaLevel < 65")
                show("gems->uncut", name, "typebased_gems3" if gem == UNCUT[0] else "typebased_gems2",
                     _bases((gem,)))
        self._own_steps(show, "gems", lambda name: _class_of(name) in ("Skill Gems", "Support Gems"))
        show("gems", "any", "typebased_gems2", _classes(("Skill Gems", "Support Gems")))

    def _own_steps(self, show, kind, belongs):
        """The priced bases of a kind by step, only those that stay visible somewhere."""
        everywhere = self.settings.price_everywhere
        names = [name for name in self.steps if not name.startswith("unique:") and belongs(name)
                 and not (everywhere and self.cuts.get(name) == 0)]
        for style, bases in _grouped(sorted(names), lambda name: STEP_STYLES[kind][self.steps[name]],
                                     STEP_STYLES[kind]):
            show(kind, "s" if style == DIVINE_STYLE else style.split("_", 1)[1], style, _bases(bases))

    def _own_priced(self, show):
        def currency(name):
            klass = _class_of(name)
            return not klass.startswith("Uncut") and "Gem" not in klass and klass not in ("Jewels", "Waystones") \
                and kind_of(klass, "", name) == "currency"

        self._own_steps(show, "currency", currency)
        self._own_steps(show, "fragments", lambda name: kind_of(_class_of(name), "", name) == "fragments")
        for tier, style, classes in (("keys", "fragments_b", FRAGMENT_CLASSES[1:4]),
                                     ("maplike", "fragments_c", (*FRAGMENT_CLASSES[:1], *FRAGMENT_CLASSES[4:]))):
            show("fragments", tier, style, _classes(classes))
        show("currency", "omen", "currency_d", _classes(("Omen",)))
        # No market price: shown, a little calmer than a priced one of worth.
        show("currency", "restex", "currency_e", _classes(("Stackable Currency", "Augment")))

    def _own_uniques(self, show):
        worth = {**self.prices.partly, **self.prices.uniques}
        bases = [base for base, price in worth.items() if "unique:" + base in self.steps
                 and (base in self.prices.partly or price >= self._unique_limit())]
        for style, names in _grouped(sorted(bases), lambda name: STEP_STYLES["uniques"][self.steps["unique:" + name]],
                                     STEP_STYLES["uniques"]):
            show("uniques", "s" if style == DIVINE_STYLE else style.split("_", 1)[1], style, "Rarity Unique",
                 _bases(names))
        show("uniques", "any", "uniques_b", "Rarity Unique")

    # -- put together

    def text(self, source_name=""):
        plan, own = self.plan, self.source is None
        document = parse_filter("\n".join(self.own_filter()) + "\n") if own else self.source
        edits = style_edits(document, "" if own else self.palette)  # the own blocks have their look already
        view = None if own else SourceView.of(document)
        switches, gear = self._switch_hides(), self._gear_hides()
        # Before the filter's first block: the rules, gold (it comes first in every filter) and "Nur Currency", which
        # takes out exceptional bases, too. The rest stands where FilterBlade has its own hiding rules.
        first = [*self.rule_blocks(), *(block for block in switches if _tier(block) == "gold")]
        late = [*self._price_hides(view), *(block for block in switches if _tier(block) != "gold")]
        (first if self.settings.place == "currency" else late).extend(gear)
        behind = _behind_economy(document)
        last = [block for block in late if self._after_economy(block)] if behind is not None else []
        late = [block for block in late if block not in last]
        top = _section("0020", "Buildschmiede Runbook - Einzelregeln", first)
        start = document.section_line("0100") - 1 if own else 0
        if not own:
            top = [*divine_lock_lines(document), *top]
        inserts = {} if own else self.rescue_blocks(view)
        at = _insert_at(document)
        before = [(0, first), (at, late), (behind or at, last)]
        inserts = {line: [text for block in blocks if _condition_key(block) not in {
            _condition_key(own) for place, group in before if line >= place for own in group}
                          for text in (*block, "")] for line, blocks in inserts.items()}
        for line, title, blocks in ((behind, ("0790", "Buildschmiede Runbook - Normale Basen"), last),
                                    (at, ("0590", "Buildschmiede Runbook - Preise und Menge"), late)):
            if blocks:
                inserts[line] = _section(*title, blocks) + inserts.get(line, [])
        lines = [*self._head(source_name), *edits.lines(document, 0, start), *top]
        for index in range(start, len(document.lines) + 1):
            lines += inserts.get(index, ())
            lines += edits.lines(document, index, min(index + 1, len(document.lines)))
        return document.newline.join(lines) + document.newline

    def _after_economy(self, block):
        """Normal bases and charms go only behind FilterBlade's economy bases, which so stay."""
        return _tier(block).startswith("normal") and self._open("bases") \
            or _tier(block) in ("charms", "flasks") and self._open("flasks")

    def _head(self, source_name):
        plan, settings = self.plan, self.settings
        worn = ", ".join((*plan.weapons, *plan.defences, *plan.jewellery)) or "alles"
        head = [f"{RUNBOOK_MARK} {_one_line(plan.name)}, geschrieben {datetime.now().strftime('%d.%m.%Y %H:%M')}",
                f"# Ort: {settings.place}, Menge: {settings.amount}, getragen: {worn}, ab "
                f"{settings.min_price:g} Exalted Orb, {len(self.rules)} Einzelregeln, Farben: "
                f"{PALETTES.get(self.palette, PALETTES['']).names[2]}"]
        if self.source is not None:
            head.append(f"# Quelle: {_one_line(source_name) or 'FilterBlade'}")
        else:
            head += ["# Looks and sounds after NeverSink's filter, Copyright (c) 2026 NeverSink, MIT License:",
                     "# https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2"]
        return [*head, "# Änderungen bitte im Runbook machen, nicht in dieser Datei.", ""]


def _one_line(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _tier(block):
    return block[0].split("$tier->")[1].split()[0]


def _behind_economy(document):
    """The line behind FilterBlade's economy bases, that of the next section's heading; None without such blocks."""
    last = max((block.start for block in document.blocks if block.type_path == ECONOMY), default=None)
    if last is None:
        return None
    line = min((start for _, _, start in document.sections if start > last), default=None)
    if line is None:
        return None
    while document.lines[line - 1].startswith("#="):
        line -= 1
    return line if line > _insert_at(document) else None


def _condition_key(block):
    return frozenset(line.strip() for line in block[1:] if line.split()[0] not in ACTIONS)


def _section(number, title, blocks):
    """A section of blocks, [] without any. A block whose conditions stood there before falls away: the first one
    decides, so a second would be dead."""
    seen, lines = set(), []
    for block in blocks:
        key = _condition_key(block)
        if key not in seen:
            seen.add(key)
            lines += [*block, ""]
    return [*_heading(number, title), *lines] if lines else []


def _grouped(names, key, order=()):
    found = {}
    for name in names:
        found.setdefault(key(name), []).append(name)
    order = list(dict.fromkeys(order)) or list(found)
    return [(group, found[group]) for group in order if group in found]


# ---------------------------------------------------------------------------------------------- the result


@dataclass
class Built:
    """A filter ready to write, and what the windows show of it."""
    text: str
    plan: Plan
    settings: Settings
    prices: Prices
    memory: Memory
    builder: Builder
    source_name: str = ""

    @property
    def document(self) -> FilterDocument:
        if not hasattr(self, "_document"):
            self._document = parse_filter(self.text)
        return self._document

    def verdict(self, item, area_level=None):
        return SourceView.of(self.document).verdict(item, area_level or self.settings.area_level)

    def level_of(self, item, area_level=None):
        """The level of tab A the item has in this filter."""
        return judge(self, item, area_level).level


def build(plan, document=None, prices=None, source_name=""):
    """The filter of a plan: over a FilterBlade filter (document), or the Runbook's own without one."""
    if document is not None and not is_filterblade(document):
        document = None
    builder = Builder(plan, document, prices)
    return Built(builder.text(source_name), plan, builder.settings, builder.prices, builder.memory, builder,
                 source_name if document is not None else "")


def is_filterblade(document):
    """A filter FilterBlade or NeverSink made: tagged blocks, among them one for the Divine Orb."""
    return divine_block(document) is not None and sum(1 for block in document.blocks if block.style) >= 20


def pick_base(plan, sources, read=read_filter):
    """The FilterBlade filter in the game folder the plan goes over: the chosen one, else the active one, else the one
    synced last; None without any (or with plan.source "own"). read(path): a reader that keeps what it has read."""
    if plan.source == "own":
        return None
    usable = [source for source in sources if not source.runbook]
    order = sorted(usable, key=lambda source: source.updated, reverse=True)
    order.sort(key=lambda source: (source.key != plan.source, not source.active, not source.online))
    for source in order:
        try:
            if is_filterblade(read(source.path)):
                return source
        except OSError:
            continue
    return None


DEVICES = re.compile(r"(?i)(con|prn|aux|nul|(com|lpt)[0-9¹²³])(\..*)?")  # names Windows keeps for itself


def plan_path(folder, name, plan=None):
    """Where the plan's filter goes: "<name>.filter", with a number when that file is not this plan's (without a plan:
    not the Runbook's). The file written last comes first: the game has it chosen."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .") or "Mein Filter"
    if DEVICES.fullmatch(stem):
        stem = f"Filter {stem}"
    written, free = Path(plan.written) if plan is not None and plan.written else None, None
    for number in range(1, 20):
        path = Path(folder) / f"{stem}{f' {number}' if number > 1 else ''}.filter"
        try:
            with open(path, "rb") as stream:
                head = stream.read(400).decode("utf-8", "replace")
            if RUNBOOK_MARK not in head or plan is not None and not _is_of(plan, path, head):
                continue
        except FileNotFoundError:
            pass
        except OSError:
            continue
        if written is None or path == written:
            return path
        free = free or path
    if free is not None:
        return free
    raise OSError("Kein freier Dateiname für den Filter.")


def _is_of(plan, path, head):
    """Whether a file of the Runbook was written for this plan: its head names the plan."""
    found = re.search(re.escape(RUNBOOK_MARK) + r" \[(\w+)\]", head)
    return found[1] == plan.id if found else bool(plan.written) and Path(plan.written) == Path(path)


# What writing leaves in a plan; the rest are the answers.
WRITTEN = ("written", "source_stamp", "memory", "used", "id")


def write_plan(plan, built, folder, backups_dir=None, source=None):
    """Write the filter next to the game's filters and keep in the plan what the next one needs; returns the path.
    The caller saves the plan."""
    plan.id = plan.id or uuid4().hex[:8]
    path = plan_path(folder, plan.name, plan)
    write_filter(path, built.text.replace(RUNBOOK_MARK, f"{RUNBOOK_MARK} [{plan.id}]", 1), backups_dir)
    plan.used = {name: value for name, value in plan.dump().items() if name not in WRITTEN}
    plan.used["source"] = source.key if source is not None else "own"
    plan.written, plan.memory = str(path), built.memory
    plan.source_stamp = source_stamp(source) if source is not None else ""
    return path


def renew_plan(plan, sources, prices, folder, backups_dir=None, read=read_filter):
    """The file written last, over the new state of its FilterBlade filter: with the answers it was written with, so
    what the player is just trying out stays his. Returns (a plan with the new WRITTEN values, whether the game has to
    reload); None when nothing is new, the file is gone or stands on its own."""
    if not plan.written or not plan.source_stamp or not plan.used or not Path(plan.written).is_file():
        return None
    source = next((source for source in sources if source.key == plan.used.get("source")), None)
    if source is None or source_stamp(source) == plan.source_stamp:
        return None
    document = read(source.path)
    if document is None or not is_filterblade(document):
        return None
    fresh = Plan.from_dict({**plan.dump(), **plan.used})
    built = build(fresh, document, prices, source_name=source.name)
    changed = not same_filter(Path(plan.written).read_text(encoding="utf-8"), built.text)
    write_plan(fresh, built, folder, backups_dir, source)
    return fresh, changed


def same_filter(first, second):
    """True when two filter texts differ in nothing but the time in their head: the game needs no reload."""
    def core(text):
        return [line for line in text.replace("\r\n", "\n").split("\n") if not line.startswith(RUNBOOK_MARK)]

    return core(first) == core(second)


def price_count(built):
    """(shown, all) of the drops with a market price, for the chip of tab D."""
    names = [name for name in built.builder.steps if not name.startswith("unique:")
             and not _class_of(name).startswith("Uncut")]
    return sum(1 for name in names if name not in built.builder.cuts), len(names)


# ---------------------------------------------------------------------------------------------- the preview


GAME_TEXT = {"Normal": (200, 200, 200), "Magic": (136, 136, 255), "Rare": (255, 255, 119), "Unique": (175, 96, 37),
             "Currency": (170, 158, 130), "Gem": (27, 162, 155), "Quest": (74, 230, 58)}
GAME_SIZE = 32  # the game's label size when a filter sets none


@dataclass(frozen=True)
class Label:
    """An item's label as the game draws it: colours (r, g, b, a), sound (id, volume), beam (colour, short), icon
    (size 0 big to 2 small, colour, shape)."""
    shown: bool = True
    size: int = GAME_SIZE
    text: tuple = (200, 200, 200, 255)
    border: tuple | None = None
    ground: tuple = (0, 0, 0, 240)
    sound: tuple | None = None
    beam: tuple | None = None
    icon: tuple | None = None


def label_of(verdict, item):
    """The label a verdict gives: the Continue blocks in their order, then the deciding one."""
    actions = {}
    for block in [*verdict.decorators, *([verdict.block] if verdict.block is not None else ())]:
        actions.update({action.keyword: action.values for action in block.actions})
    colors = {keyword: parse_color(actions[keyword]) for keyword in COLOR_ACTIONS if keyword in actions}
    size = actions.get("SetFontSize", (str(GAME_SIZE),))[0]
    sound = next((actions[key] for key in ("PlayAlertSound", "PlayAlertSoundPositional") if key in actions), None)
    beam, icon = actions.get("PlayEffect"), actions.get("MinimapIcon")
    return Label(
        shown=verdict.shown is not False, size=int(size) if size.isdigit() else GAME_SIZE,
        text=colors.get("SetTextColor") or (*GAME_TEXT.get(item.rarity, GAME_TEXT["Normal"]), 255),
        border=colors.get("SetBorderColor"), ground=colors.get("SetBackgroundColor") or Label.ground,
        sound=(sound[0], int(sound[1]) if len(sound) > 1 and sound[1].isdigit() else 300) if sound
        and sound[0] != "None" else None,
        beam=(beam[0], "Temp" in beam[1:]) if beam and beam[0] != "None" else None,
        icon=(int(icon[0]), icon[1], icon[2]) if icon and len(icon) > 2 and icon[0].isdigit() else None)


def look_level(label):
    """Which level of tab A a label amounts to."""
    if not label.shown:
        return "hide"
    if label.icon and label.icon[0] == 0 or label.size >= 45:
        return "loud"
    return "normal" if label.sound or label.icon or label.beam else "quiet"


@dataclass(frozen=True)
class Drop:
    """One item of the sample loot."""
    item: ItemFacts
    look: Label
    level: str  # LEVELS
    why: str  # "divine", "rule", "price", "plan" or "source" (the look below: FilterBlade's or the own one)
    rule: str = ""  # id of the ItemRule that decided
    price: float | None = None  # Exalted Orbs for one
    mine: bool = False  # the second question counts it as worn

    @property
    def shown(self):
        return self.look.shown

    def name(self, language="de"):
        """The label's text: the base in German, else in English, with the stack or level the game writes."""
        item, german = self.item, language == "de"
        info = base_info(item.base) or base_info(f"{item.base} (Level {item.gem_level})")
        name = info[0] if german and info else item.base
        if item.gem_level and "(" not in name:
            name += f" ({'Stufe' if german else 'Level'} {item.gem_level})"
        if item.base == GOLD:
            return f"{item.stack_size} {name}"
        return f"{item.stack_size}x {name}" if item.stack_size > 1 else name


def judge(built, item, area_level=None):
    """An item in this filter, as the preview shows it."""
    verdict = built.verdict(item, area_level)
    look = label_of(verdict, item)
    path = verdict.block.type_path if verdict.block is not None else ""
    if is_divine(item):
        why = "divine"
    else:
        why = path.split("->")[1] if path.startswith("runbook->") else "source"
    rule = next((rule for rule in built.builder.rules if why == "rule" and rule.id == verdict.block.tier), None)
    return Drop(item, look, rule.level if rule else look_level(look), why, rule.id if rule else "",
                built.prices.of_item(item), item.item_class in GEAR_CLASSES
                and is_mine(built.plan, item.item_class, item.base))


# Sample currency: a few of each worth, as a map drops them. A name the base table lost is left out.
LOOT_CHEAP = ("Orb of Transmutation", "Orb of Augmentation", "Scroll of Wisdom", "Lesser Jeweller's Orb",
              "Artificer's Orb", "Blacksmith's Whetstone", "Armourer's Scrap")
LOOT_FAIR = ("Exalted Orb", "Regal Orb", "Vaal Orb", "Orb of Alchemy", "Chaos Orb", "Greater Jeweller's Orb")
LOOT_GOOD = ("Orb of Annulment", "Greater Chaos Orb", "Perfect Jeweller's Orb", "Greater Exalted Orb",
             "Orb of Chance")


def roll_loot(built, seed=0, count=16):
    """12 to 16 sample drops of the plan's place, the Divine Orb first; the same seed gives the same loot. Each label
    is what the filter's text really does with the item. Of all the player wears (hand, armour, jewellery) a good piece
    lies there."""
    count = max(12, min(16, count))
    dice = random.Random(f"{seed}|{built.settings.place}")
    area = built.settings.area_level
    items = [divine_item()]
    # Classes a FilterBlade filter never names do not drop yet, or in its loud colour for unknown items.
    named = {value for block in (built.builder.source.enabled() if built.builder.source is not None else ())
             for line in block.conditions if line.keyword == "Class" for value in line.values}

    def add(item_class, base, rarity, **facts):
        items.append(ItemFacts(item_class=item_class, base=base, rarity=rarity, item_level=area, resolved=True,
                               **facts))

    def gear(mine, rarity, tier, group=GEAR_CLASSES):
        classes = [klass for klass in group if _worn_class(built.plan, klass) == mine]
        classes = [klass for klass in classes if klass in named] or classes
        for _ in range(40):
            if not classes:
                return
            klass = dice.choice(classes)
            bases = [base for base in bases_of_class(klass) if _drops(base, area)
                     and is_mine(built.plan, klass, base) == mine]
            if bases:
                add(klass, dice.choice(bases), rarity, identified=rarity == "Normal",
                    unid_tier=None if rarity == "Normal" else tier)
                return

    def currency(names, most):
        names = [name for name in names if base_info(name) and all(item.base != name for item in items)]
        if names:
            add("Stackable Currency", dice.choice(names), "Currency", stack_size=dice.randint(1, most))

    currency(LOOT_FAIR, 3)
    for group in (HAND_CLASSES, WORN_ARMOUR, JEWELLERY_CLASSES):
        gear(True, "Rare", 5, group)
    add("Stackable Currency", GOLD, "Currency", stack_size=dice.choice((18, 64, 120, 240, 342, 610, 1250)))
    gear(False, "Rare", dice.randint(2, 4))
    if built.settings.place == "campaign":
        gear(True, "Magic", 1)
    else:
        tier = dice.randint(11, 16) if area > 78 else dice.randint(1, 9)
        add("Waystones", f"Waystone (Tier {tier})", dice.choice(("Normal", "Magic", "Rare")), waystone_tier=tier)
    uniques = [base for base in sorted(set(unique_bases().values())) if _drops(base, area)] or ["Ruby"]
    unique = dice.choice([base for base in uniques if base in built.prices.uniques] or uniques)  # on the market: drops
    add(_class_of(unique), unique, "Unique", identified=False)
    gem = dice.choice(UNCUT[:2])
    level = {"campaign": dice.randint(5, 9), "early": dice.randint(15, 18)}.get(built.settings.place,
                                                                             dice.randint(17, 20))
    add(gem + "s", gem, "Gem", gem_level=level)
    currency(LOOT_CHEAP, 4)
    gear(True, "Rare", dice.randint(2, 4))
    gear(False, "Normal", None)
    jewel = dice.choice(("Ruby", "Emerald", "Sapphire", "Diamond"))
    add("Jewels", jewel, dice.choice(("Magic", "Rare")), identified=False)
    currency(LOOT_GOOD, 1)
    gear(True, "Normal", None)
    gear(False, "Magic", dice.randint(1, 5))
    charm = dice.choice(bases_of_class("Charms"))
    add("Charms", charm, "Magic", identified=False)
    gear(True, "Magic", dice.randint(2, 5))
    while len(items) < count:  # without other gear (all of it worn) a few more pieces fill up
        gear(True, dice.choice(GEAR_RARITIES[1:]), dice.randint(1, 5))
    return [judge(built, item, area) for item in items[:count]]


def _worn_class(plan, klass):
    """Whether a class can hold gear the second question counts as worn (True), or gear it does not (False)."""
    if not (plan.weapons or plan.defences or plan.jewellery):
        return True
    if klass in WORN_ARMOUR:
        return bool(plan.defences)
    return klass in plan.weapons or klass in plan.jewellery


def _drops(base, area):
    """A base that may drop in the area and is still worth wearing there."""
    level = (base_info(base) or (0, 0, 0))[2] or 0
    klass = _class_of(base)
    lowest = 0 if klass in JEWELLERY_CLASSES or klass not in GEAR_CLASSES else min(area, 65) - 25
    return lowest <= level <= area and not base.startswith(("Runeforged", "Runemastered"))
