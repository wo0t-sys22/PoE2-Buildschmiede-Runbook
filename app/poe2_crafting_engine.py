"""Crafting engine of the website's workbench, rebuilt in Python for the Runbook's crafting helper.

The rules follow the website plugin's modules/site/modules/crafting (roll.js, materials.js, rules.js, route-info.js,
compare.js, plan.js) and shared-ui/craft-item.js, item-import.js. The data comes from poe2_crafting_bench.json.gz
(tools/import_crafting_bench.py): the Build Editor's gear catalogue with weights, tier IDs and texts, the guaranteed
modifiers of essences, alloys and liquids, and the workbench's currency list.

Items are plain dicts, copied on every change, so a step never alters the item it started from:
    {"base", "level", "rarity", "mods": [row], "omens": [names], "pending": reveal or None, "quality"}
A row is {"group", "tier", "t", "side", "kind", "rolls", "ignoresLevel"?, "pendingReveal"?, "currency"?, "forge"?,
"crafted"?, "values"?}. Optional fields, absent on the items of older versions and of the website:
    item "state": [names of STATES] what happened to the item for good; any of them locks it for the normal crafts
    item "enchants": [{"tier", "rolls"}] the enchantments of corruption (Bench.corruption), "siphoned": True once a Vaal
        Siphoner did its work, "sockets": how many augment sockets, "augments": [name or ""] in them
    item "catalystQuality": the quality of "catalyst" when it is not CATALYST_QUALITY
    item "source": the copied text it came from (poe2_crafting_recheck), "seen": the text read where that is another
    item "lock": the seed of Hinekora's Lock, foresee() shows what a currency item will do
    item "implicit": [rolls] of the base's implicit ranges, in the order of its text (implicit_fields)
    row "crafted": True on a fractured modifier that also counts as the item's one crafted modifier
    row "values": [numbers] shown instead of the tier's, where they lie outside it ("rolls" keep the nearest in it),
        "factor": what sanctification multiplied them with
Randomness comes from an injected random.Random, so tests replay a fixed seed.
"""

from collections import namedtuple
from copy import copy, deepcopy
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import random
import re

from poe2_shared_game_data import correct_currency

DATA = Path(__file__).with_name("poe2_crafting_bench.json.gz")
# "forged" carries a mark of the Conquerors league: the Reforging Bench turns it into a fractured modifier (forge_choices).
EXPLICIT = ("explicit", "crafted", "fractured", "desecrated", "forged", "unknown")
SIDES = ("prefix", "suffix")
# What locks an item, in the order the game shows it, with the client's words (ClientStrings ItemPopup…).
STATES = {"corrupted": ("Verderbt", "Corrupted"), "twice": ("Doppelt verderbt", "Twice Corrupted"),
          "sanctified": ("Geheiligt", "Sanctified"), "mirrored": ("Gespiegelt", "Mirrored"),
          "destroyed": ("Zerstört", "Destroyed")}
# The client's item class names (ItemClasses, 1.0.0.5.2) in German and English; a base's class is its "type"
# (the crafting window's classes, the Well of Souls helper's guesses).
TYPE_LABELS = {
    "Amulet": ("Amulette", "Amulets"), "Ring": ("Ringe", "Rings"), "Belt": ("Gürtel", "Belts"),
    "Body Armour": ("Körperrüstungen", "Body Armours"), "Helmet": ("Helme", "Helmets"),
    "Gloves": ("Handschuhe", "Gloves"), "Boots": ("Stiefel", "Boots"), "Shield": ("Schilde", "Shields"),
    "Buckler": ("Faustschilde", "Bucklers"), "Focus": ("Fokusse", "Foci"), "Quiver": ("Köcher", "Quivers"),
    "Bow": ("Bögen", "Bows"), "Crossbow": ("Armbrüste", "Crossbows"), "Claw": ("Klauen", "Claws"),
    "Dagger": ("Dolche", "Daggers"), "Flail": ("Flegel", "Flails"), "Spear": ("Speere", "Spears"),
    "One Hand Axe": ("Einhandäxte", "One Hand Axes"), "One Hand Mace": ("Einhandstreitkolben", "One Hand Maces"),
    "One Hand Sword": ("Einhandschwerter", "One Hand Swords"), "Two Hand Axe": ("Zweihandäxte", "Two Hand Axes"),
    "Two Hand Mace": ("Zweihandstreitkolben", "Two Hand Maces"),
    "Two Hand Sword": ("Zweihandschwerter", "Two Hand Swords"), "Quarterstaff": ("Kampfstäbe", "Quarterstaves"),
    "Staff": ("Stäbe", "Staves"), "Wand": ("Zauberstäbe", "Wands"), "Sceptre": ("Zepter", "Sceptres"),
    "Talisman": ("Talismane", "Talismans"), "TrapTool": ("Fallen", "Traps"), "Jewel": ("Juwelen", "Jewels"),
    "Charm": ("Phiolen", "Charms"), "Life Flask": ("Lebensfläschchen", "Life Flasks"),
    "Mana Flask": ("Manafläschchen", "Mana Flasks"),
}
RARITY_ORDER = ("normal", "magic", "rare")
FLOORS = {"alchemy": (0,), "transmute": (0, 44, 70), "augment": (0, 44, 70), "regal": (0, 35, 50),
          "exalt": (0, 35, 50), "annul": (0,), "chaos": (0, 35, 50)}
ALLOWED_RARITY = {"transmute": ("normal",), "augment": ("magic",), "regal": ("magic",), "alchemy": ("normal", "magic"),
                  "exalt": ("rare",), "chaos": ("rare",), "annul": ("magic", "rare")}
BASIC = {"transmute": "Orb of Transmutation", "augment": "Orb of Augmentation", "alchemy": "Orb of Alchemy",
         "regal": "Regal Orb", "exalt": "Exalted Orb", "annul": "Orb of Annulment", "chaos": "Chaos Orb"}
GRADES = ("", "Greater ", "Perfect ")
MOD_SOURCES = ("Essence", "Perfect Essence / Alloy", "Liquid Emotions")
RITUAL = {"Annulment": "annul", "Coronation": "regal", "Erasure": "chaos", "Exaltation": "exalt",
          "Alchemy": "alchemy", "Crystallisation": "essence", "Necromancy": "bone"}
SPECIAL_OMENS = {
    "Omen of Light": {"step": "annul", "removeKind": "desecrated"},
    "Omen of Whittling": {"step": "chaos", "lowest": True},
    "Omen of Greater Annulment": {"step": "annul", "count": 2},
    "Omen of Greater Exaltation": {"step": "exalt", "count": 2},
    "Omen of Homogenising Coronation": {"step": "regal", "homogeneous": True},
    "Omen of Homogenising Exaltation": {"step": "exalt", "homogeneous": True},
    "Omen of the Liege": {"step": "bone", "abyssTag": "amanamu_mod"},
    "Omen of the Sovereign": {"step": "bone", "abyssTag": "ulaman_mod"},
    "Omen of the Blackblooded": {"step": "bone", "abyssTag": "kurgal_mod"},
    # CurrencyItems: "your next Divine Orb will only reroll Implicit Modifiers".
    "Omen of the Blessed": {"step": "divine", "only": "implicit"},
    # "your next Vaal Orb will always result in change".
    "Omen of Corruption": {"step": "vaal", "change": True},
    # "your next Divine Orb used on a Rare item will Sanctify it".
    "Omen of Sanctification": {"step": "divine", "sanctify": True},
    # "your next Exalted Orb will consume all Catalyst Quality to increase the chance of the corresponding type".
    "Omen of Catalysing Exaltation": {"step": "exalt", "catalyst": True},
    # "your next Desecration attempt will replace all modifiers on the item …, up to 6 Unrevealed …, Corrupting".
    "Omen of Putrefaction": {"step": "bone", "all": True},
}
# The helper never proposes these by itself: the chance is a guess, and the item is locked afterwards.
UNSUGGESTED = ("Omen of Catalysing Exaltation", "Omen of Putrefaction")
ECHO = "Omen of Abyssal Echoes"
LICH_TAGS = ("amanamu_mod", "kurgal_mod", "ulaman_mod")
LEGACY_OMENS = {"Omen of Sinistral Alchemy", "Omen of Dextral Alchemy", "Omen of Sinistral Coronation",
                "Omen of Dextral Coronation", "Omen of Greater Annulment"}
ORB_STEPS = {"transmute", "augment", "regal", "exalt", "chaos", "alchemy"}
SUPPORTED_OMEN_STEPS = {"regal", "exalt", "annul", "chaos", "alchemy", "essence", "bone"}
STATUS_ORDER = {"reveal": 0, "guaranteed": 0, "revealRoll": 1, "random": 2, "divine": 2, "echo": 3, "desecrate": 3,
                "setup": 4, "retryReveal": 5}
# plan.js: the material groups the helper may suggest; "premium" covers rare and expensive materials.
CATEGORIES = ("Currency", "Essences", "Abyss", "Ritual", "Expedition", "premium")
# The name of the action that turns the marks into modifiers; it needs no material.
REFORGE = "Reforging Bench"
# Which modifiers a Breach catalyst enhances, by the word of its text ("quality that enhances Life modifiers"): their tag.
CATALYST_TAGS = {"Attribute": "attribute", "Armour, Evasion and Energy Shield": "defences", "Chaos": "chaos",
                 "Lightning": "lightning", "Life": "life", "Minion": "minion", "Mana": "mana", "Attack": "attack",
                 "Caster": "caster", "Speed": "speed", "Cold": "cold", "Physical": "physical", "Fire": "fire"}
CATALYST = re.compile(r"^Adds quality that enhances (.+) modifiers on a (ring or amulet|jewel)")
CATALYST_QUALITY = 20
PREMIUM = re.compile(r"^(Greater |Perfect |Ancient |Altered )")
NUMBER = re.compile(r"[+−-]?\d+(?:\.\d+)?")
# An amulet whose skill differs from item to item lists all it can have, each behind a mark: "{variant:3}Grants Skill: …".
SKILL_LINE = re.compile(r"^(?:\{variant:\d+\})?Grants Skill:")
RANGE = re.compile(r"\(([+−-]?\d+(?:\.\d+)?)\s*(?:—|–|to|-)\s*([+−-]?\d+(?:\.\d+)?)\)", re.I)
# What the item writes before the modifiers of a Time-Lost Jewel; the tiers leave it out.
RADIUS = re.compile(r"^(?:(?:Small|Notable) Passive Skills in Radius also grant|"
                    r"(?:Kleine|Bedeutende) Passive Fertigkeiten im Radius gewähren auch) (?=\S)", re.I)
# "Legacy of (1—14)": the value is no number to the player, it picks one of the Mage's Legacies (Bench.legacies).
LEGACY = re.compile(r"^(?P<text>Legacy of|Vermächtnis von) (?:(?P<value>\d+)|(?P<name>\w+))$", re.I)
LIQUID_JEWEL = re.compile(r"^(?:Time-Lost )?(?:Ruby|Emerald|Sapphire|Diamond)$")
ARMOUR = {"Body Armour", "Helmet", "Gloves", "Boots", "Shield", "Buckler", "Focus"}
MARTIAL = {"Bow", "Crossbow", "Claw", "Dagger", "Flail", "Quarterstaff", "Spear", "Talisman", "One Hand Axe",
           "One Hand Mace", "One Hand Sword", "Two Hand Axe", "Two Hand Mace", "Two Hand Sword"}


class CraftError(Exception):
    """A craft the item's state does not allow; the reason is a short code as on the website."""


@lru_cache(maxsize=1)
def bench():
    with gzip.open(DATA, "rt", encoding="utf-8") as source:
        return Bench(json.load(source))


class Bench:
    def __init__(self, data):
        self.data = data
        # {"en"/"de": the names of the Mage's Legacies in the order of the value} (tools/import_client_forgemarks.py).
        self.legacies = data.get("mageLegacies") or {"en": (), "de": ()}
        self.bases = data["bases"]
        self.profiles = {name: tuple(ids) for name, ids in data["profiles"].items()}
        self.families = data["families"]
        # Per profile: the families a Breach desecration adds to the Well of Souls (tools/import_breach_desecration.py).
        self.breach = {name: tuple(ids) for name, ids in data.get("breach", {}).items()}
        # Per profile: the Essence families of 0.5 that no material gives any more. Items of that time still carry them,
        # nothing offers them (tools/import_client_essences.py).
        self.legacy = {name: tuple(ids) for name, ids in data.get("legacy", {}).items()}
        # The client's German text of a tier by its English one, numbers as "#" (poe2_crafting_import.tier_shape).
        self.german = data.get("german", {})
        # What a family excludes: every other one that shares an exclusion family of the client with it. Most have one;
        # the attack speed of the Swift Alloy also belongs to cast speed.
        self.exclusive = {ident: frozenset({family["group"], *family.get("excludes", ())} - {None, ""})
                          for ident, family in self.families.items()}
        self.guaranteed = data["guaranteed"]
        self.currencies = data["currencies"]
        for record in self.currencies.values():
            # The Runbook's corrections of the game texts, as the lexicon shows them (poe2_currency_corrections.json).
            record["description"] = correct_currency({"currencyId": record["id"],
                                                      "description": record["description"]})["description"]
        self.version = data.get("catalogue", {}).get("version", "")
        # Per profile: "estimated" (every tier has the community's estimate as PoE2DB shows it for 1.0), "partial" or
        # "unknown" (tiers without an estimate roll with the placeholder 1; tools/import_poe2db_weights.py).
        self.weights = data.get("profileWeights", {})
        # tools/import_client_corruption.py: the enchantments of corruption and their pools, what a flux turns a
        # resistance into, the community's chances of what the client calls unpredictable, augments with special rules.
        self.corruption = data.get("corruption") or {"mods": {}, "pools": {}}
        self.conversions = data.get("conversions", {})
        self.chances = data.get("chances", {})
        self.augments = data.get("augments", {})
        self.crafts = {name: record for name, record in self.currencies.items() if record.get("craft")}
        self.tiers = {}  # profile_tiers by profile
        # Where the pools and weights come from: client version, weight source and when its pages were fetched.
        self.client = data.get("client", {})
        self.implicits = {}  # implicit_fields by base
        self.listed = {}  # what family_list found: a way asks for the same few states thousands of times

    def family(self, ident):
        return self.families.get(ident)

    def profile_tiers(self, profile):
        """{tier ID: [(family ID, tier)]} of a profile."""
        found = self.tiers.get(profile)
        if found is None:
            found = self.tiers[profile] = {}
            for ident in self.profiles.get(profile, ()):
                for tier in (self.families.get(ident) or {}).get("tiers", ()):
                    found.setdefault(tier["id"], []).append((ident, tier))
        return found

    def tier(self, group, tier_id, rank=None):
        family = self.families.get(group)
        if not family:
            return None
        choices = [tier for tier in family["tiers"] if str(tier["id"]) == str(tier_id) and (rank is None or tier["t"] == rank)]
        return choices[0] if len(choices) == 1 else None


# ---------------------------------------------------------------- values

def _number(text):
    return float(text.replace("−", "-").replace(",", "."))


def _decimals(text):
    return len(text.partition(".")[2])


def roll_fields(tier):
    fields = []
    for line in tier["lines"]:
        for match in RANGE.finditer(line):
            a, b = match.group(1), match.group(2)
            low, high = sorted((_number(a), _number(b)))
            places = max(_decimals(a), _decimals(b))
            step = 10 ** -places
            value = round(round((low + high) / (2 * step)) * step, places)
            fields.append({"min": low, "max": high, "step": step, "places": places, "value": value})
    return fields


def worded(line):
    """A tier's line with its values as the item says it: "Legacy of 9" is "Legacy of Ruby", "-20% increased" of the one
    range that goes below zero "20% reduced", "1 times" is "1 time". Other lines stay, also "Consumed +1 times": there the
    client knows no other form (freeze_consumptions_+)."""
    line = re.sub(r"(?<![+.,\d])1 times\b", "1 time", line)
    for said, meant in TURNED:
        line = re.sub(rf"(?<!\S)-([\d.]+)% {meant}\b", rf"\1% {said}", line)
    match = LEGACY.match(line)
    if match and match["value"]:
        names = bench().legacies["de" if match["text"][0] in "Vv" else "en"]
        if 0 < int(match["value"]) <= len(names):
            return f"{match['text']} {names[int(match['value']) - 1]}"
    return line


def numbered(line):
    """The other way round, for a line read from an item: "Legacy of Ruby" as "Legacy of 9"."""
    match = LEGACY.match(line)
    if match and match["name"]:
        names = [name.casefold() for name in bench().legacies["de" if match["text"][0] in "Vv" else "en"]]
        if match["name"].casefold() in names:
            return f"{match['text']} {names.index(match['name'].casefold()) + 1}"
    return line


# (what the item writes, the tier's word for it) where a value turns the tier's words around.
TURNED = (("reduced", "increased"), ("verringerte", "verlängerte"), ("verringerte", "erhöhte"))


def tier_wordings(line):
    """How a tier's text may put a line of an item that no tier words like that: "20% reduced" as "-20% increased",
    "1 time" as "1 times"."""
    if re.search(r"\b1 time\b", line):
        yield re.sub(r"\b1 time\b", "1 times", line)
    for said, meant in TURNED:
        if re.search(rf"\d% {said}\b", line):
            yield re.sub(rf"([\d.,]+)% {said}\b", rf"-\1% {meant}", line)


def _plain(value):
    return str(int(value)) if float(value).is_integer() else str(value)


def rolled(lines, values):
    index = 0

    def replace(match):
        nonlocal index
        value = values[index] if values and index < len(values) else None
        index += 1
        return _plain(value) if value is not None else match.group(0)

    return [worded(RANGE.sub(replace, line)) for line in lines]


def roll_field(field, rng):
    count = 1 + round((field["max"] - field["min"]) / field["step"])
    return round(field["min"] + math.floor(rng.random() * count) * field["step"], field["places"])


def valid_rolls(rolls, fields):
    if not isinstance(rolls, (list, tuple)) or len(rolls) != len(fields):
        return False
    for value, field in zip(rolls, fields):
        if not (field["min"] - 1e-9 <= value <= field["max"] + 1e-9):
            return False
        index = (value - field["min"]) / field["step"]
        if abs(index - round(index)) > 1e-7:
            return False
    return True


def target_range(tier):
    """craft-item.js targetRange: the bounds of a single-line tier with one fixed value or one range."""
    if not tier or len(tier["lines"]) != 1:
        return None
    line = tier["lines"][0]
    if re.search(r"(?:^|\s)[−-]\d|\([−-]", line):
        return None
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
    if len(numbers) == 1:
        return numbers[0], numbers[0]
    if len(numbers) == 2 and re.search(r"\([\d.]+\s*[-–—]\s*[\d.]+\)", line):
        return numbers[0], numbers[1]
    return None


def row_lines(row, db=None):
    """The modifier text of a row with its rolled values."""
    if row.get("pendingReveal"):
        return ["Unrevealed modifier"]
    if row["kind"] == "forged" and not row["group"]:
        return [mark_name(row)]
    tier = (db or bench()).tier(row["group"], row["tier"], row.get("t"))
    lines = rolled(tier["lines"], row.get("rolls")) if tier else []
    return with_values(lines, row["values"]) if row.get("values") and lines else lines


def line_values(lines):
    return [_number(text) for line in lines for text in NUMBER.findall(line)]


def with_values(lines, values):
    """The lines with these numbers in place of their own; as they are when the count differs."""
    if len(line_values(lines)) != len(values):
        return lines
    numbers = iter(values)

    def shown(match):
        value = next(numbers)
        return ("+" if match.group(0).startswith("+") and value >= 0 else "") + _plain(value)

    return [NUMBER.sub(shown, line) for line in lines]


def implicit_fields(item, db):
    """The ranges of the base's implicit modifiers; the level of a granted skill is none, no Divine Orb rolls it."""
    found = db.implicits.get(item["base"])
    if found is None:
        lines = [line for line in (_base(item, db) or {}).get("implicit") or () if not SKILL_LINE.match(line)]
        found = db.implicits[item["base"]] = tuple(roll_fields({"lines": lines}))
    return found


def implicit_lines(item, db):
    """The base's implicit text, with the values the item has once they are known (else its ranges)."""
    lines, values = [], list(item.get("implicit") or ())
    known = valid_rolls(values, implicit_fields(item, db))
    for line in (_base(item, db) or {}).get("implicit") or ():
        if known and not SKILL_LINE.match(line):
            count = len(RANGE.findall(line))
            line, values = rolled([line], values[:count])[0], values[count:]
        lines.append(line)
    return lines


# ---------------------------------------------------------------- item model (craft-item.js)

def new_item(base, level, db=None):
    db = db or bench()
    if base not in db.bases:
        raise CraftError("base")
    return {"base": base, "level": int(level), "rarity": "normal", "mods": [], "omens": [], "pending": None, "quality": 0}


def _base(item, db):
    return db.bases.get(item["base"])


def sealed(item):
    """Whether the item is corrupted, sanctified, mirrored or destroyed: the normal crafts no longer work on it. The
    client: "Corrupted items cannot be modified again", "Mirrored copies cannot be modified", "Most methods of item
    crafting and modification cannot be used on Sanctified items"."""
    return bool(item.get("state"))


def _copy(item):
    """The item to change: "Modifying the item in any way removes the ability to foresee" (Hinekora's Lock)."""
    result = deepcopy(item)
    result.pop("lock", None)
    return result


def with_state(item, *names):
    """The item with these of STATES; none makes it an open one again."""
    result = {key: value for key, value in deepcopy(item).items() if key != "state"}
    if names:
        result["state"] = [name for name in STATES if name in names]
    return result


def state_labels(item, language="de"):
    return [STATES[name][language == "en"] for name in STATES if name in (item.get("state") or ())]


def locked(item, db):
    base = _base(item, db)
    return (not base or base.get("craftable") is False or sealed(item)
            or item["rarity"] not in ("normal", "magic", "rare"))


def changeable(row, item, db):
    return bool(row) and not locked(item, db) and row["kind"] in EXPLICIT and row["kind"] != "fractured"


def limits(item, db, rarity=None):
    rarity = rarity or item["rarity"]
    base = _base(item, db)
    if not base:
        return None
    if rarity == "normal":
        return [0, 0]
    caps = base.get("caps")
    cap = None
    if rarity == "rare" and base.get("rarity") != "magic":
        cap = list(caps) if caps else None
    if rarity == "magic" and base.get("rarity") == "magic":
        cap = [1, 1]
    elif rarity == "magic" and caps:
        # The client (KeywordPopups AllowedModCountChange): "+1 Suffix Modifier allowed" and its like change the limit of
        # the rarity, two fewer a side than on a rare item. A jewel has one a side at magic and two at rare.
        cap = [1, 1] if base.get("slot") == "jewel" else [max(0, n - 2) for n in caps]
    if not cap or rarity != "rare" or not LIQUID_JEWEL.match(item["base"]):
        return cap
    profile = db.profiles.get(base.get("profile"), ())
    for row in item["mods"]:
        family = db.family(row["group"])
        if not family or family["group"] != "PrefixSuffixAllowed" or row["group"] not in profile:
            continue
        if row["tier"] == "CraftedJewelAdditionalSuffixAllowed":
            return [cap[0], cap[1] + 1]
        if row["tier"] == "CraftedJewelAdditionalPrefixAllowed":
            return [cap[0] + 1, cap[1]]
    return cap


def _free_slots(item, rarity, cap, prefixes, suffixes):
    if not cap:
        return None
    free = [cap[0] - prefixes, cap[1] - suffixes]
    if all(n >= 0 for n in free):
        return free
    if (rarity == "rare" and LIQUID_JEWEL.match(item["base"]) and cap == [2, 2] and prefixes <= 3 and suffixes <= 3
            and prefixes + suffixes <= 5):
        return [max(0, n) for n in free]
    return None


def inspect(item, db):
    mods = [row for row in item["mods"] if row["kind"] in EXPLICIT]
    prefixes = sum(1 for row in mods if row["side"] == "prefix")
    suffixes = sum(1 for row in mods if row["side"] == "suffix")
    free = _free_slots(item, item["rarity"], limits(item, db), prefixes, suffixes)
    return {"rarity": item["rarity"], "prefixes": prefixes, "suffixes": suffixes,
            "freePrefixes": free[0] if free else None, "freeSuffixes": free[1] if free else None}


def _space(item, db, side, index=-1, rarity=None):
    rarity = rarity or item["rarity"]
    retained = [row for i, row in enumerate(item["mods"]) if i != index]
    remaining = {**item, "mods": retained}
    cap = limits(remaining, db, rarity)
    if not cap:
        return "capacity"
    rows = [row for row in retained if row["kind"] in EXPLICIT]
    if any(not row["side"] for row in rows):
        return "unresolved"
    free = _free_slots(item, rarity, cap, sum(1 for r in rows if r["side"] == "prefix"),
                       sum(1 for r in rows if r["side"] == "suffix"))
    if not free:
        return "capacity"
    if not side or (0 <= index < len(item["mods"]) and item["mods"][index]["side"] == side):
        return ""
    return "" if free[SIDES.index(side)] > 0 else "capacity"


def _group_conflict(item, db, ident, index=-1):
    keys = db.exclusive.get(ident, frozenset())
    for i, row in enumerate(item["mods"]):
        if i == index or row["kind"] not in EXPLICIT or not row["group"]:
            continue
        if row["group"] == ident or keys & db.exclusive.get(row["group"], frozenset()):
            return True
    return False


def family_list(item, db, side, index=-1, manual=False):
    """craft-item.js list: the families of a side the item can take, with their tiers up to its level ("pools" is
    addition_pool's, by floor). The rows are shared: not to be changed."""
    if locked(item, db) or not item.get("level") or side not in SIDES or _space(item, db, side, index):
        return []
    if index != -1 and not changeable(item["mods"][index], item, db):
        return []
    # As _group_conflict, once for all families.
    taken = frozenset(row["group"] for i, row in enumerate(item["mods"])
                      if i != index and row["kind"] in EXPLICIT and row["group"])
    profile = _base(item, db).get("profile")
    key = profile, side, item["level"], bool(manual), taken
    result = db.listed.get(key)
    if result is None:
        groups = frozenset().union(*(db.exclusive.get(ident, ()) for ident in taken))
        result = []
        for ident in db.profiles.get(profile, ()):
            family = db.family(ident)
            if not family or family["side"] != side or ident in taken or groups & db.exclusive[ident]:
                continue
            tiers = [tier for tier in family["tiers"] if tier["ilvl"] <= item["level"] or manual]
            if tiers:
                result.append({"id": ident, "family": family, "tiers": tiers, "pools": {}})
        if len(db.listed) >= 400:
            db.listed.clear()
        db.listed[key] = result
    return list(result)


def level_requirement(item, db):
    base = _base(item, db) or {}
    affix = 0
    for row in item["mods"]:
        if row["kind"] not in EXPLICIT or not row["group"] or row.get("ignoresLevel"):
            continue
        tier = db.tier(row["group"], row["tier"], row.get("t"))
        if tier:
            affix = max(affix, tier["ilvl"])
    return max(1, base.get("dropLevel") or 1, affix)


def set_level(item, db, level):
    if not isinstance(level, int) or not 1 <= level <= 100:
        raise CraftError("level")
    for row in item["mods"]:
        tier = db.tier(row["group"], row["tier"], row.get("t")) if row["group"] else None
        if tier and not row.get("ignoresLevel") and tier["ilvl"] > level:
            raise CraftError("tier-level")
    # No item is found below the level its base drops from.
    return {**deepcopy(item), "level": max(level, (_base(item, db) or {}).get("dropLevel") or 1)}


def _check_rarity(item, db, value):
    if locked(item, db):
        raise CraftError("locked")
    if value not in ("normal", "magic", "rare") or (value == "rare" and _base(item, db).get("rarity") == "magic"):
        raise CraftError("rarity")
    if error := _space(item, db, "", -1, value):
        raise CraftError(error)


def set_rarity(item, db, value):
    if value != item["rarity"]:
        _check_rarity(item, db, value)
    result = _copy(item)
    result["rarity"] = value
    return result


def set_mod(item, db, group, tier_id, rank=None, rolls=None, index=-1, guaranteed=False, kind=None):
    if locked(item, db):
        raise CraftError("locked")
    if not item.get("level"):
        raise CraftError("level")
    previous = item["mods"][index] if 0 <= index < len(item["mods"]) else None
    if previous and not changeable(previous, item, db):
        raise CraftError("locked")
    family = db.family(group)
    profile = _base(item, db).get("profile")
    if (not family or group not in db.profiles.get(profile, ()) and group not in db.legacy.get(profile, ())
            or _group_conflict(item, db, group, index)):
        raise CraftError("group")
    tier = db.tier(group, tier_id, rank)
    if not tier:
        raise CraftError("tier")
    if not guaranteed and tier["ilvl"] > item["level"]:
        raise CraftError("tier-level")
    if error := _space(item, db, family["side"], index):
        raise CraftError(error)
    fields = roll_fields(tier)
    rolls = list(rolls) if rolls is not None else [field["value"] for field in fields]
    if not valid_rolls(rolls, fields):
        raise CraftError("roll")
    if guaranteed:
        kind = "desecrated" if kind == "desecrated" else "crafted"
    elif not kind:
        kind = (previous["kind"] if previous and previous["group"] == group
                else "desecrated" if family["source"] == "Desecrated Modifiers" else "explicit")
    row = {"group": group, "tier": tier["id"], "t": tier["t"], "side": family["side"], "kind": kind, "rolls": rolls}
    if guaranteed:
        row["ignoresLevel"] = True
    result = _copy(item)
    if previous:
        result["mods"][index] = row
    else:
        result["mods"].append(row)
    return result


def remove(item, db, index):
    if not 0 <= index < len(item["mods"]):
        raise CraftError("index")
    row = item["mods"][index]
    if not changeable(row, item, db):
        raise CraftError("locked")
    result = _copy(item)
    del result["mods"][index]
    if row.get("pendingReveal"):
        result["pending"] = None
    return result


def manual_rarity(item, side_to_add=""):
    counts = {"prefix": 0, "suffix": 0}
    for row in item["mods"]:
        if row["kind"] in EXPLICIT:
            if row["side"] not in counts:
                return None
            counts[row["side"]] += 1
    if side_to_add:
        counts[side_to_add] += 1
    if counts["prefix"] > 1 or counts["suffix"] > 1:
        return "rare"
    return "magic" if counts["prefix"] + counts["suffix"] else "normal"


def _manual_target(item, db, side):
    """The rarity an item needs to take one more modifier of this side by hand: it only rises, so a rarity set by hand
    stays while it holds the modifiers ("unresolved" or "capacity" when no rarity fits)."""
    needed = manual_rarity(item, side)
    if needed is None:
        raise CraftError("unresolved")
    # Magic Gloam Rings take no prefix at all, magic Dusk Rings two: the base's own limits count.
    info, room = inspect(item, db), limits(item, db, "magic")
    if room and needed != "normal":
        held = info["prefixes"] + (side == "prefix"), info["suffixes"] + (side == "suffix")
        needed = "magic" if all(count <= most for count, most in zip(held, room)) else "rare"
    current = item["rarity"] if item["rarity"] in RARITY_ORDER else needed
    rarity = max(needed, current, key=RARITY_ORDER.index)
    if rarity == "rare" and _base(item, db).get("rarity") == "magic":
        raise CraftError("capacity")
    return rarity


def manual_add(item, db, group, tier_id, rank=None, rolls=None):
    """Manual crafting: the item rises to the rarity its affix count needs, as on the website's "+ Prefix"."""
    family = db.family(group)
    if not family:
        raise CraftError("group")
    draft = set_rarity(item, db, _manual_target(item, db, family["side"]))
    return set_mod(draft, db, group, tier_id, rank, rolls)


def manual_families(item, db, side):
    """The families "+ Prefix" and "+ Suffix" offer: those the item could take at the rarity the new modifier needs.
    A normal item thus offers both sides, though it has no free slot yet."""
    if locked(item, db) or side not in SIDES:
        return []
    try:
        draft = set_rarity(item, db, _manual_target(item, db, side))
    except CraftError:
        return []
    return family_list(draft, db, side)


def manual_remove(item, db, index):
    """Removing a modifier by hand keeps the rarity: a rare item with one modifier left stays rare, as after an
    Orb of Annulment."""
    return remove(item, db, index)


def manual_set_rarity(item, db, value):
    """The rarity chosen by hand, to start from an item one already has. Normal takes the explicit modifiers off; magic
    and rare keep them while they fit (else "capacity")."""
    if value == "normal" and item["rarity"] != "normal":
        if locked(item, db):
            raise CraftError("locked")
        result = _copy(item)
        result["mods"] = [row for row in result["mods"] if row["kind"] not in EXPLICIT]
        result["pending"] = None
        result["rarity"] = "normal"
        return result
    return set_rarity(item, db, value)


def rows(item, db):
    return [{**row, "index": index, "editable": changeable(row, item, db)} for index, row in enumerate(item["mods"])]


# ---------------------------------------------------------------- rolling (roll.js)

def eligible_tiers(tiers, floor):
    allowed = [tier for tier in tiers if (tier.get("weight") or 0) > 0]
    if not allowed:
        return []
    effective = min(floor, max(tier["ilvl"] for tier in allowed))
    return [tier for tier in allowed if tier["ilvl"] >= effective]


def addition_pool(item, db, floor, side="", tags=()):
    pool = []
    for key in (side,) if side else SIDES:
        for entry in family_list(item, db, key):
            family = entry["family"]
            if family["source"] != "Base" or (tags and not any(tag in tags for tag in family["tags"])):
                continue
            pools = entry["pools"]
            if floor not in pools:
                pools[floor] = [{"group": entry["id"], "tier": tier} for tier in eligible_tiers(entry["tiers"], floor)]
            pool += pools[floor]
    return pool


def choose_weighted(pool, rng):
    total = sum(row["tier"].get("weight") or 0 for row in pool)
    if not total > 0:
        return None
    value = rng.random() * total
    for row in pool:
        value -= row["tier"].get("weight") or 0
        if value < 0:
            return row
    return pool[-1]


def insert(item, db, row, rng, kind="", guaranteed=False):
    if not row:
        raise CraftError("pool")
    tier = row["tier"]
    rolls = [roll_field(field, rng) for field in roll_fields(tier)]
    result = set_mod(item, db, row["group"], tier["id"], tier["t"], rolls, guaranteed=guaranteed,
                     kind=kind if guaranteed else None)
    if kind and not guaranteed:
        result["mods"][-1]["kind"] = kind
    return result


def removal_level(row, db):
    """The modifier level by which "remove the lowest level modifier" picks: the one its tier needs, 1 while it is
    unrevealed (poe2wiki, Omen of Whittling: "it will always count as an ilvl 1 modifier"), None if unknown."""
    if row.get("pendingReveal"):
        return 1
    tier = db.tier(row["group"], row["tier"], row.get("t"))
    return tier["ilvl"] if tier else None


def eligible_removals(item, db, rule=None):
    rule = rule or {}
    found = [row for row in rows(item, db) if row["editable"]
             and (not rule.get("removeSide") or row["side"] == rule["removeSide"])
             and (not rule.get("removeKind") or row["kind"] == rule["removeKind"])]
    if rule.get("lowest"):
        levels = [removal_level(row, db) for row in found]
        if any(level is None for level in levels):
            return []
        lowest = min(levels) if levels else 0
        found = [row for row, level in zip(found, levels) if level == lowest]
    return found


# What a Chaos Orb takes under an Omen of Whittling: the places of the modifiers with the lowest level (the orb takes
# one of them), that level, {side: (places, level)} for the orb held to one side as well (an Omen of Sinistral or Dextral
# Erasure beside it; no entry for a side with nothing to take), and whether a fractured modifier has a lower level still.
Whittled = namedtuple("Whittled", "taken level sides fractured")
ERASURE = {"prefix": "Omen of Sinistral Erasure", "suffix": "Omen of Dextral Erasure"}


def whittled(item, db):
    """Whittled, None where the orb does not work on the item or one of its modifiers' levels is unknown."""
    rule = SPECIAL_OMENS["Omen of Whittling"]
    if not can_apply(item, db, "chaos", 0, rule):
        return None

    def lowest(rule):
        found = eligible_removals(item, db, rule)
        return (tuple(row["index"] for row in found), removal_level(found[0], db)) if found else None

    taken, level = lowest(rule)
    sides = {side: found for side, omen in ERASURE.items()
             if (found := lowest(combined_rule(["Omen of Whittling", omen])))}
    fractured = any((removal_level(row, db) or level) < sides.get(row["side"], (taken, level))[1]
                    for row in item["mods"] if row["kind"] == "fractured")
    return Whittled(taken, level, sides, fractured)


def prepare(item, db, step, grade=0, rule=None):
    rule = rule or {}
    if step not in FLOORS or grade >= len(FLOORS[step]):
        raise CraftError("unavailable")
    base = _base(item, db)
    info = inspect(item, db)
    if (not base or base.get("craftable") is False or unidentified(item, db) or info["freePrefixes"] is None
            or not item.get("level")):
        raise CraftError("unavailable")
    floor = FLOORS[step][grade]
    if item["level"] < floor:
        raise CraftError("level")
    if item["rarity"] not in ALLOWED_RARITY[step]:
        raise CraftError("rarity")
    count = rule.get("count") or 1
    draft = item
    if step in ("annul", "chaos"):
        removable = eligible_removals(draft, db, rule)
        if len(removable) < count:
            raise CraftError("capacity")
        if step == "annul":
            return {"draft": draft, "removable": removable, "count": count}
        branches = []
        for row in removable:
            removed = remove(draft, db, row["index"])
            pool = addition_pool(removed, db, floor)
            branches.append({"draft": removed, "pool": pool, "count": 1} if pool else None)
        if not any(branches):
            raise CraftError("pool")
        return {"branches": branches}
    if step == "alchemy":
        for row in reversed(eligible_removals(draft, db)):
            draft = remove(draft, db, row["index"])
        count = 4 - sum(1 for row in draft["mods"] if row["kind"] == "fractured")
    if step in ("transmute", "regal", "alchemy"):
        draft = set_rarity(draft, db, "magic" if step == "transmute" else "rare")
    after = inspect(draft, db)
    if (after["freePrefixes"] or 0) + (after["freeSuffixes"] or 0) < count:
        raise CraftError("capacity")
    side = rule.get("addSide") or ""
    free_side = lambda key: after["freePrefixes"] if key == "prefix" else after["freeSuffixes"]
    if step == "exalt" and side and free_side(side) < count:
        raise CraftError("capacity")
    if step == "alchemy" and side and not free_side(side):
        side = ""
    tags = ()
    if rule.get("homogeneous"):
        tags = tuple(dict.fromkeys(tag for row in draft["mods"] if row["side"] and row["group"]
                                   for tag in (db.family(row["group"]) or {}).get("tags", ())))
        if not tags:
            raise CraftError("pool")
    pool = addition_pool(draft, db, floor, side, tags)
    if step == "exalt" and side and count > 1 and len({db.family(r["group"])["group"] for r in pool}) < count:
        raise CraftError("pool")
    if not pool:
        raise CraftError("pool")
    if rule.get("catalyst"):
        pool = favoured(pool, item, db)
    return {"draft": draft, "pool": pool, "count": count}


def can_apply(item, db, step, grade=0, rule=None):
    try:
        prepare(item, db, step, grade, rule)
    except CraftError:
        return False
    return True


def apply_step(item, db, step, rng, grade=0, rule=None):
    rule = rule or {}
    plan = prepare(item, db, step, grade, rule)
    if "branches" in plan:
        plan = rng.choice(plan["branches"])
        if not plan:
            raise CraftError("pool")
    draft = plan["draft"]
    if "removable" in plan:
        for _ in range(plan["count"]):
            choices = eligible_removals(draft, db, rule)
            if not choices:
                raise CraftError("capacity")
            draft = remove(draft, db, rng.choice(choices)["index"])
        return draft
    pool = plan["pool"]
    floor = FLOORS[step][grade]
    for index in range(plan["count"]):
        if index:
            remaining = inspect(draft, db)
            side = rule.get("addSide")
            force = side and (remaining["freePrefixes"] if side == "prefix" else remaining["freeSuffixes"]) > 0
            pool = addition_pool(draft, db, floor, side if force else "")
        draft = insert(draft, db, choose_weighted(pool, rng), rng)
    if rule.get("catalyst"):
        for key in ("catalyst", "catalystQuality"):
            draft.pop(key, None)
    return draft


def can_roll_target(item, db, action, accepts):
    try:
        plan = prepare(item, db, action.step, action.grade, action.rule)
    except CraftError:
        return False
    branches = plan.get("branches") or [plan]
    if any(branch and any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) for row in branch.get("pool", ()))
           for branch in branches):
        return True
    side = action.rule.get("addSide")
    if action.step != "alchemy" or not side or "pool" not in plan:
        return False
    info = inspect(plan["draft"], db)
    forced = info["freePrefixes"] if side == "prefix" else info["freeSuffixes"]
    distinct = {db.family(row["group"])["group"] for row in plan["pool"]}
    if plan["count"] <= forced or len(distinct) < forced:
        return False
    other = "suffix" if side == "prefix" else "prefix"
    return any(len(distinct) - (db.family(row["group"])["group"] in distinct) >= forced
               and accepts(row["group"], row["tier"]["t"], row["tier"]["id"])
               for row in addition_pool(plan["draft"], db, FLOORS["alchemy"][action.grade], other))


def unidentified(item, db):
    for row in item["mods"]:
        if row["kind"] not in EXPLICIT or (row["side"] in SIDES and (
                row["kind"] == "desecrated" and row.get("pendingReveal") or row["kind"] == "forged" and not row["group"])):
            continue
        family = db.family(row["group"])
        if row["kind"] == "unknown" or not family or family["side"] != row["side"] or not family["group"]:
            return True
    return False


# ---------------------------------------------------------------- materials (materials.js)

class Action:
    """A craft the item allows now. apply(rng) returns the new item or raises CraftError."""

    def __init__(self, category, name, step="", detail="", apply=None, **params):
        self.category, self.name, self.step, self.detail = category, name, step, detail
        self._apply = apply
        self.grade = params.pop("grade", 0)
        self.rule = params.pop("rule", None) or {}
        self.min_level = params.pop("minLevel", 0)
        self.outcomes = params.pop("outcomes", None)
        self.removals = params.pop("removals", ())
        self.sides = params.pop("sides", ())
        self.candidates = params.pop("candidates", ())
        self.can_reveal_target = params.pop("canRevealTarget", None)
        self.removes_existing = params.pop("removesExisting", False)
        self.skip_omen = params.pop("skipOmen", False)
        self.disabled = params.pop("disabled", False)
        self.omens = params.pop("omens", ())
        self.ident = params.pop("ident", "")
        self.next_category = params.pop("nextCategory", "")
        self.targets = params.pop("targets", ())  # the modifiers a material asks to choose from: at()
        self.odds = params.pop("odds", ())  # ((outcome, its text, percent), …) of what the client calls unpredictable
        self.estimate = params.pop("estimate", False)  # a number of it is no word of GGG's but `source`'s
        self.source = params.pop("source", "")
        if params:
            raise TypeError("Unknown action fields: " + ", ".join(params))

    def apply(self, rng=None):
        return self._apply(rng or random.Random())

    def at(self, index):
        """The craft on the chosen one of its targets."""
        chosen = copy(self)
        chosen.targets = ()
        chosen._apply = lambda rng, *_: self._apply(rng, index)
        return chosen

    def __repr__(self):
        return f"Action({self.name!r}, {self.step!r})"


def omen_rule(name):
    if not name.startswith("Omen of "):  # choices asks for every material
        return None
    match = re.match(r"^Omen of (Dextral|Sinistral) (\w+)$", name)
    if match and match.group(2) in RITUAL:
        step, side = RITUAL[match.group(2)], "suffix" if match.group(1) == "Dextral" else "prefix"
        return {"step": step, **({"removeSide": side} if step in ("annul", "chaos", "essence") else {"addSide": side})}
    rule = SPECIAL_OMENS.get(name)
    return dict(rule) if rule else None


def combined_rule(names):
    if not names:
        return {}
    if len(names) == 1:
        return omen_rule(names[0])
    if len(names) != 2:
        return None
    first, second = omen_rule(names[0]), omen_rule(names[1])
    if not first or not second or first["step"] != second["step"]:
        return None
    side = first if first.get("removeSide") or first.get("addSide") else second
    other = second if side is first else first
    valid = ((side["step"] == "annul" and side.get("removeSide") and other.get("count") == 2)
             or (side["step"] == "exalt" and side.get("addSide") and other.get("count") == 2)
             or (side["step"] == "chaos" and side.get("removeSide") and other.get("lowest")))
    return {**side, **other} if valid else None


def _explicit_rows(item):
    return [row for row in item["mods"] if row["side"]]


def _upgrades_magic(record):
    return record["family"] == "Essences" and re.match(r"^Upgrades a Magic item", record.get("effect") or "", re.I)


def _guaranteed_plan(item, db, record, entries, rule):
    natural = _upgrades_magic(record)
    if item["rarity"] != ("magic" if natural else "rare"):
        return None
    if record["name"] == "Essence of the Abyss" and any(r["kind"] == "desecrated" for r in _explicit_rows(item)):
        return None
    crafted = sum(1 for r in _explicit_rows(item) if r["kind"] == "crafted" or r.get("crafted")
                  or (db.family(r["group"]) or {}).get("source") in MOD_SOURCES)
    if crafted >= 1:
        return None
    profile = db.profiles.get(_base(item, db).get("profile"), ())
    candidates = []
    for ref in entries:
        family = db.family(ref["group"])
        tier = next((t for t in family["tiers"] if t["id"] == ref["tier"]), None) if family else None
        if family and tier and ref["group"] in profile:
            candidates.append({"group": ref["group"], "tier": tier, "side": family["side"]})
    if not candidates:
        return None
    draft = item
    if natural:
        try:
            _check_rarity(item, db, "rare")
        except CraftError:
            return None
        draft = {**item, "rarity": "rare"}  # only read; insert copies it
    removable = [] if natural else eligible_removals(item, db, rule)
    caps = limits(draft, db)
    if not caps:
        return None
    pathways = []
    for candidate in candidates:
        if _group_conflict(draft, db, candidate["group"]):
            continue
        count = sum(1 for r in _explicit_rows(draft) if r["side"] == candidate["side"])
        limit = caps[SIDES.index(candidate["side"])]
        eligible = [row for row in removable if count - (row["side"] == candidate["side"]) < limit]
        if (count < limit) if natural else eligible:
            pathways.append((candidate, eligible))
    if not pathways:
        return None
    outcomes = [{"group": c["group"], "rank": c["tier"]["t"], "tier": c["tier"]["id"]} for c, _ in pathways]
    effects = list(dict.fromkeys(" / ".join(c["tier"]["lines"]) for c, _ in pathways))
    removals = sorted({row["index"] for _, eligible in pathways for row in eligible})

    def apply(rng):
        candidate, eligible = rng.choice(pathways)
        before = draft if natural else remove(draft, db, rng.choice(eligible)["index"])
        result = insert(before, db, candidate, rng, "crafted", guaranteed=True)
        if record.get("fractured"):  # "a new guaranteed Fractured Crafted modifier"
            result["mods"][-1].update(kind="fractured", crafted=True)
        return result

    return {"outcomes": outcomes, "effects": effects, "removals": removals, "apply": apply}


def bone_kind(base, name):
    if name.endswith("Collarbone"):
        return base.get("slot") in ("ring", "amulet", "belt")
    if name.endswith("Jawbone"):
        return base.get("slot") == "main" or base.get("type") == "Quiver"
    if name.endswith("Rib"):
        return base.get("slot") in ("helm", "gloves", "body", "boots") or base.get("type") in ("Shield", "Buckler", "Focus")
    return name == "Preserved Cranium" and base.get("type") == "Jewel"


def _reveal_pool(item, db, side, floor, altered, breach=False):
    """The rows the Well of Souls draws from for a hidden side; `breach` adds the Breach desecration's own modifiers
    (bench["breach"]), which only the Well of Souls helper asks for."""
    pool = []
    sources = ("Base", "Desecrated Modifiers", *(("Otherworldly",) if altered else ()))
    for entry in family_list(item, db, side):
        family = entry["family"]
        if family["source"] not in sources:
            continue
        for tier in eligible_tiers(entry["tiers"], floor):
            tags = list(family["tags"])
            lich = [tag for tag in tags if tag in LICH_TAGS]
            if len(lich) > 1:
                match = re.search(r"Amanamu|Kurgal|Ulaman", str(tier["id"]), re.I)
                own = (match.group(0).lower() + "_mod") if match else ""
                tags = [tag for tag in tags if tag not in lich or tag == own]
            pool.append({"group": entry["id"], "tier": tier, "source": family["source"], "tags": tags})
    if breach and not locked(item, db) and item.get("level") and side in SIDES and not _space(item, db, side):
        for ident in db.breach.get((_base(item, db) or {}).get("profile"), ()):
            family = db.family(ident)
            if not family or family["side"] != side or _group_conflict(item, db, ident):
                continue
            tiers = [tier for tier in family["tiers"] if tier["ilvl"] <= item["level"]]
            for tier in eligible_tiers(tiers, floor):
                pool.append({"group": ident, "tier": tier, "source": family["source"], "tags": list(family["tags"])})
    return pool


ABYSS = ("Desecrated Modifiers", "Otherworldly")


def reveal_weights(pool):
    """The rows of _reveal_pool with the weights they are drawn by. The data has only a 1 for a modifier of the Abyss,
    so none ever came (a viewer, 29.12.2026). How often one does is not known: here it counts as much as an ordinary
    modifier on average, split among its tiers. That fits Fabi's reveals best (18.–28.12.2026, 9 of 23 offers)."""
    usual, tiers = {}, {}
    for row in pool:
        if row["source"] in ABYSS:
            tiers[row["group"]] = tiers.get(row["group"], 0) + 1
        elif row["source"] == "Base":
            weight, known = usual.get(row["group"], (0, False))
            usual[row["group"]] = weight + row["tier"]["weight"], known or bool(row["tier"].get("rollWeight"))
    weights = [weight for weight, known in usual.values() if known] or [weight for weight, _known in usual.values()]
    if not tiers or not weights:
        return pool
    average = sum(weights) / len(weights)
    return [{**row, "tier": {**row["tier"], "weight": average / tiers[row["group"]]}} if row["source"] in ABYSS else row
            for row in pool]


def _generate_reveal(item, db, side, floor, special, altered, rng):
    pool = reveal_weights(_reveal_pool(item, db, side, floor, altered))
    result = []
    for index in range(3):
        if not pool:
            break
        allowed = [row for row in pool if special in row["tags"]] if special and index == 0 else pool
        selected = choose_weighted(allowed, rng)
        if not selected:
            return []
        result.append({"group": selected["group"], "tier": selected["tier"]["id"], "t": selected["tier"]["t"]})
        group = db.family(selected["group"])["group"]
        pool = [row for row in pool if db.family(row["group"])["group"] != group]
    return result


def _putrefy_plan(item, db, name, floor):
    """The Omen of Putrefaction: every modifier goes, unrevealed ones fill the item, it is corrupted. "Up to 6" is all
    the text says of their number; the item is filled here, as Craft of Exile does. A fractured one stays."""
    stripped = {**item, "mods": [row for row in item["mods"] if row["kind"] == "fractured"]}
    info = inspect(stripped, db)
    sides = ["prefix"] * (info["freePrefixes"] or 0) + ["suffix"] * (info["freeSuffixes"] or 0)
    if not sides:
        return None
    altered = name.startswith("Altered ")

    def apply(rng):
        if item["level"] < floor:
            raise CraftError("unavailable")
        draft = _copy(stripped)
        draft["mods"] += [{"group": "", "tier": "", "t": None, "side": side, "kind": "desecrated", "rolls": [],
                           "pendingReveal": True, "currency": name} for side in sides]
        if not _next_reveal(draft, db, {"currency": name, "floor": floor, "altered": altered, "special": ""}, rng):
            raise CraftError("unavailable")
        return with_state(draft, "corrupted")

    return {"minLevel": floor, "sides": sorted(set(sides)), "skipOmen": False, "removesExisting": True, "apply": apply,
            "source": db.chances["vaal"]["source"],
            "removals": [index for index, row in enumerate(item["mods"]) if row["kind"] != "fractured"],
            "canRevealTarget": lambda accepts: item["level"] >= floor and any(
                accepts(row["group"], row["tier"]["t"], row["tier"]["id"])
                for side in set(sides) for row in _reveal_pool(stripped, db, side, floor, altered))}


def _next_reveal(item, db, source, rng):
    """Draws the options of the next hidden modifier of an open item, False when it has none left to reveal. One the
    item has no modifier left for (a low item level) goes: it could never be revealed."""
    item["pending"], index = None, 0
    while index < len(item["mods"]):
        row = item["mods"][index]
        if row.get("pendingReveal"):
            without = {**item, "mods": [other for place, other in enumerate(item["mods"]) if place != index]}
            options = _generate_reveal(without, db, row["side"], source.get("floor") or 0, source.get("special") or "",
                                       source.get("altered"), rng)
            if options:
                item["pending"] = {**{key: source.get(key) for key in ("currency", "floor", "altered", "special")},
                                   "options": options, "side": row["side"], "row": index, "echoUsed": False}
                return True
            del item["mods"][index]
        else:
            index += 1
    return False


def _bone_plan(item, db, base, name, rule):
    if not bone_kind(base, name) or item["rarity"] != "rare" or any(r["kind"] == "desecrated" for r in _explicit_rows(item)):
        return None
    if rule.get("abyssTag") and not re.search(r"Jawbone|Collarbone", name):
        return None
    if name.startswith("Gnawed ") and item["level"] > 64:
        return None
    floor = 40 if name.startswith("Ancient ") else 0
    if rule.get("all"):
        return _putrefy_plan(item, db, name, floor)
    mark = next((row for row in rows(item, db) if (db.family(row["group"]) or {}).get("group") == "AbyssTargetMod"), None)
    if mark and not mark["editable"]:
        return None
    origin = remove(item, db, mark["index"]) if mark else item
    info = inspect(origin, db)
    available = [side for side in SIDES if (info["freePrefixes"] if side == "prefix" else info["freeSuffixes"]) > 0]
    target_side = (mark or {}).get("side") or rule.get("addSide")
    new_sides = [side for side in available if not target_side or side == target_side]
    removals = [] if available else eligible_removals(origin, db, {"removeSide": rule.get("addSide")})
    if not new_sides and not removals:
        return None
    reveal_floor = max(floor, math.ceil(item["level"] * 0.4)) if mark else floor
    altered = name.startswith("Altered ")

    def branches():
        if new_sides:
            return [(side, origin) for side in new_sides]
        return [(row["side"], remove(origin, db, row["index"])) for row in removals]

    def can_reveal_target(accepts):
        if item["level"] < floor:
            return False
        for side, branch in branches():
            pool = _reveal_pool(branch, db, side, reveal_floor, altered)
            if not rule.get("abyssTag"):
                if any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) for row in pool):
                    return True
                continue
            first = [row for row in pool if rule["abyssTag"] in row["tags"]]
            if any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"])
                   and (rule["abyssTag"] in row["tags"]
                        or any(db.family(o["group"])["group"] != db.family(row["group"])["group"] for o in first))
                   for row in pool):
                return True
        return False

    def apply(rng):
        if item["level"] < floor:
            raise CraftError("unavailable")
        if new_sides:
            side, draft = rng.choice(new_sides), deepcopy(origin)
        else:
            row = rng.choice(removals)
            side, draft = row["side"], remove(origin, db, row["index"])
        options = _generate_reveal(draft, db, side, reveal_floor, rule.get("abyssTag") or "", altered, rng)
        if not options:
            raise CraftError("unavailable")
        draft["pending"] = {"options": options, "currency": name, "side": side, "floor": reveal_floor,
                            "altered": altered, "special": rule.get("abyssTag") or "", "echoUsed": False}
        draft["mods"].append({"group": "", "tier": "", "t": None, "side": side, "kind": "desecrated", "rolls": [],
                              "pendingReveal": True, "currency": name})
        return draft

    # An omen that calls for a lich's modifier needs one that fits: below item level 65 none does.
    if rule.get("abyssTag") and item["level"] >= floor and not can_reveal_target(lambda *_: True):
        return None
    return {"minLevel": floor, "sides": new_sides or sorted({row["side"] for row in removals}),
            "removals": [mark["index"]] if mark else [] if new_sides else [row["index"] for row in removals],
            "skipOmen": bool(mark and rule.get("addSide")), "removesExisting": bool(mark or not new_sides),
            "canRevealTarget": can_reveal_target, "apply": apply, "branches": branches, "floor": reveal_floor}


def _reserved(item):
    """The place of the hidden modifier the item's reveal is about, -1 without one. Only the Omen of Putrefaction
    leaves several, then the reveal names its "row"."""
    pending = item.get("pending")
    places = [index for index, row in enumerate(item["mods"]) if row.get("pendingReveal")]
    if not pending or not places or len(places) > 1 and pending.get("row") not in places:
        return -1
    row = item["mods"][index := pending["row"] if len(places) > 1 else places[0]]
    return index if row["kind"] == "desecrated" and row["side"] == pending["side"] and row["side"] in SIDES else -1


def _released(item):
    """The open item without the hidden modifier that is being revealed."""
    released = with_state(_copy(item))
    released["pending"] = None
    del released["mods"][_reserved(item)]
    return released


def _reveal_choices(item, db, display):
    pending = item.get("pending")
    if _reserved(item) < 0:
        return []
    reserved, released = item["mods"][_reserved(item)], _released(item)
    legal = _reveal_pool(released, db, pending["side"], pending.get("floor") or 0, pending.get("altered"))
    result = []
    for index, option in enumerate(pending["options"]):
        variants = [row for row in legal if row["group"] == option["group"] and row["tier"]["id"] == option["tier"]
                    and (option.get("t") is None or row["tier"]["t"] == option["t"])]
        if len(variants) != 1:
            continue
        tier = variants[0]["tier"]

        def apply(rng, option=option, tier=tier):
            result_item = insert(released, db, {"group": option["group"], "tier": tier}, rng, "desecrated")
            result_item["mods"][-1]["currency"] = reserved.get("currency", "")
            _next_reveal(result_item, db, pending, rng)
            return with_state(result_item, *(item.get("state") or ()))

        result.append(Action("Abyss", " / ".join(display(line) for line in tier["lines"]), "reveal",
                             apply=apply, outcomes=[{"group": option["group"], "rank": tier["t"], "tier": tier["id"]}],
                             ident=f"reveal-{index}"))
    return result


def fracture_uncertain(item):
    return any(not row["group"] and not row.get("pendingReveal") for row in _explicit_rows(item))


def fracture_candidates(item, db):
    """The modifiers a Fracturing Orb can lock. The client: "at least 4 Fracturable modifiers", desecrated ones never
    are (KeywordPopups "Fracture"), so they do not count towards the four either. Crafted ones, by an essence or an
    alloy, "otherwise behave identically to other Modifiers" (KeywordPopups "Crafted") and count."""
    return [row for row in eligible_removals(item, db) if row["side"] and row["group"] and row["kind"] in ("explicit", "crafted")]


# ---------------------------------------------------------------- the marks of the Conquerors league

def mark_name(row):
    forge = row.get("forge") or {}
    return {"blood": "Bloodmark", "upgrade": "Upgrading Forgemark"}.get(
        forge.get("kind"), {35: "Greater ", 50: "Perfect "}.get(forge.get("floor"), "") + "Forgemark")


def forge_choices(item, db):
    """The marks the item can take and, once it has some, the Reforging Bench. The client (KeywordPopups "Forgemark",
    "Bloodmark", "UpgradingForgemark"): a mark takes the place of a modifier of one's choice, any number of them, never
    beside a fractured modifier; reforging turns each into a new fractured modifier the item can normally have, from
    modifier level 35 (Greater) or 50 (Perfect) on; a Bloodmark, one per item and only for a suffix, into a Bloodforged
    one; an upgrading one, only up to item level 35, raises the modifier's own tier by one."""
    base, rows_ = _base(item, db), _explicit_rows(item)
    if item["rarity"] not in ("magic", "rare") or any(row["kind"] == "fractured" or row.get("pendingReveal") for row in rows_):
        return []
    result = []
    for name, record in db.currencies.items():
        forge = record.get("forge")
        if not forge or base.get("type") not in forge["classes"]:
            continue
        kind = forge["kind"]
        targets = [index for index, row in enumerate(item["mods"])
                   if row["side"] in SIDES and row["group"] and row["kind"] in ("explicit", "crafted", "desecrated")
                   and (kind != "blood" or row["side"] == "suffix")
                   and (kind != "upgrade" or _better_tier(db, row))]
        if (kind == "blood" and (not blood_pool(item, db, forge["tag"]) or any((row.get("forge") or {}).get("kind") == "blood" for row in rows_))
                or kind == "upgrade" and item["level"] > 35):
            targets = []
        if not targets:
            continue

        def mark(rng, index=None, name=name, forge=forge, targets=tuple(targets)):
            index = rng.choice(targets) if index is None else index
            if index not in targets:
                raise CraftError("index")
            draft = deepcopy(item)
            old = draft["mods"][index]
            row = {"group": "", "tier": "", "t": None, "rolls": []} if forge["kind"] != "upgrade" else old
            draft["mods"][index] = {**row, "side": old["side"], "kind": "forged", "currency": name,
                                    "forge": {key: forge[key] for key in ("kind", "floor", "tag") if key in forge}}
            return draft

        result.append(Action("Conquerors", name, "forge", "", mark, targets=tuple(targets),
                             sides=sorted({item["mods"][index]["side"] for index in targets})))
    if any(row["kind"] == "forged" for row in rows_):
        result.append(Action("Conquerors", REFORGE, "reforge", "", lambda rng: reforge(item, db, rng)))
    return result


def _better_tier(db, row):
    family = db.family(row["group"])
    better = [tier for tier in (family or {}).get("tiers", ()) if row.get("t") and tier["t"] == row["t"] - 1]
    return better[0] if len(better) == 1 else None


def blood_pool(item, db, tag=""):
    """The Bloodforged modifiers a Bloodmark on the item can become; `tag` marks those of one vial. The client gives them
    no weights of their own."""
    return [{"group": ident, "tier": tier} for ident in db.profiles.get((_base(item, db) or {}).get("profile"), ())
            if db.family(ident)["source"] == "Conquerors" and (not tag or tag in db.family(ident)["tags"]) and not _group_conflict(item, db, ident) for tier in db.family(ident)["tiers"] if tier["ilvl"] <= item["level"]]


def forge_pool(item, db, index):
    """The modifiers the mark at this place of the item can become, the other marks still standing."""
    row = item["mods"][index]
    forge = row["forge"]
    if forge["kind"] == "upgrade":
        tier = _better_tier(db, row)
        return [{"group": row["group"], "tier": tier}] if tier else []
    without = {**item, "mods": [other for place, other in enumerate(item["mods"]) if place != index]}
    return blood_pool(without, db, forge.get("tag", "")) if forge["kind"] == "blood" else addition_pool(without, db, forge["floor"], row["side"])


def reforge(item, db, rng):
    """The Reforging Bench: every mark becomes a fractured modifier."""
    draft = deepcopy(item)
    for index in [index for index, row in enumerate(item["mods"]) if row["kind"] == "forged"]:
        side = draft["mods"][index]["side"]
        chosen = choose_weighted(forge_pool(draft, db, index), rng)
        if not chosen:
            raise CraftError("pool")
        tier = chosen["tier"]
        draft["mods"][index] = {"group": chosen["group"], "tier": tier["id"], "t": tier["t"], "side": side,
                                "kind": "fractured", "rolls": [roll_field(field, rng) for field in roll_fields(tier)]}
    return draft


# ---------------------------------------------------------------- quality

def catalyst(record):
    """(tag, "jewellery" or "jewel") of a Breach catalyst, None for anything else."""
    match = CATALYST.match(record.get("effect") or "") if record else None
    return (CATALYST_TAGS.get(match.group(1), ""), "jewel" if match.group(2) == "jewel" else "jewellery") if match else None


def enhanced(row, item, db):
    """Whether the item's catalyst raises the modifier's values."""
    found = catalyst(db.currencies.get(item.get("catalyst") or ""))
    tags = (db.family(row["group"]) or {}).get("tags", ())
    return bool(found) and (found[0] in tags or found[0] == "defences" and not {"armour", "evasion", "energy_shield"}.isdisjoint(tags))


def enhance(lines, quality=CATALYST_QUALITY):
    """Lines of a modifier with the catalyst's quality on their values, rounded down as the game shows them."""
    def raised(match):
        text = match.group(0)
        places = _decimals(text)
        value = _number(text) * (100 + quality) / 100
        value = math.trunc(round(value * 10 ** places, 6)) / 10 ** places
        return ("+" if text.startswith("+") else "") + _plain(value)

    return [re.sub(r"[+−-]?\d+(?:\.\d+)?", raised, line) for line in lines]


def quality_currency(base):
    kind = base.get("type")
    if kind in ARMOUR:
        return "Armourer's Scrap"
    if kind in MARTIAL:
        return "Blacksmith's Whetstone"
    if kind in ("Wand", "Staff", "Sceptre"):
        return "Arcanist's Etcher"
    if kind in ("Life Flask", "Mana Flask"):
        return "Glassblower's Bauble"
    return None


def _pending_choices(item, db, language):
    """What to do with a hidden modifier: reveal one of its options, or draw them again with an omen."""
    t = lambda de, en: en if language == "en" else de
    result = _reveal_choices(item, db, lambda line: line)
    reveal = item.get("pending")
    if reveal and ECHO in db.currencies and reveal.get("echoUsed") is False and _reserved(item) >= 0:
        released = _released(item)
        pool = _reveal_pool(released, db, reveal["side"], reveal["floor"], reveal.get("altered"))
        special_rows = [row for row in pool if reveal.get("special") in row["tags"]]

        def can_reveal(accepts):
            return any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) and (
                not reveal.get("special") or reveal["special"] in row["tags"]
                or any(db.family(o["group"])["group"] != db.family(row["group"])["group"] for o in special_rows))
                for row in pool)

        def echo(rng):
            options = _generate_reveal(released, db, reveal["side"], reveal["floor"], reveal.get("special"),
                                       reveal.get("altered"), rng)
            if not options:
                raise CraftError("unavailable")
            refreshed = deepcopy(item)
            refreshed["pending"] = {**reveal, "options": options, "echoUsed": True}
            return refreshed

        result.append(Action("Abyss", ECHO, "echo", t("Die aktuelle Enthüllung einmal neu würfeln.",
                                                      "Reroll the current reveal options once."),
                             echo, canRevealTarget=can_reveal))
    return result


# ---------------------------------------------------------------- corruption and what else changes an item for good

OUTCOMES = {
    "nothing": ("Keine Änderung", "No change"), "reroll": ("1 bis 3 Mods werden ersetzt", "Replaces 1 to 3 modifiers"),
    "enchant": ("Verderbte Verzauberung dazu", "Adds a corruption enchantment"),
    "socket": ("Eine Fassung mehr", "One more socket"),
    "values": ("Alle Werte × 0,78 bis 1,22", "All values × 0.78 to 1.22"),
    "quality": ("Qualität −10 bis +10", "Quality −10 to +10"),
    "destroy": ("Item wird zerstört", "The item is destroyed"), "corrupt": ("Item wird verderbt", "The item is corrupted"),
    "safe": ("Item bleibt unverderbt", "The item stays uncorrupted"),
}
FLASKS = {"Life Flask", "Mana Flask", "Charm"}
VALUE_SLOTS = re.compile(RANGE.pattern + r"|" + NUMBER.pattern, re.I)
SOCKETS_LINE = re.compile(r"^Has (\d+) Sockets$")


def max_quality(item, db):
    """KeywordPopups "MaximumQuality": the default is 20%; a few bases say "+20% to Maximum Quality"."""
    for line in (_base(item, db) or {}).get("implicit") or ():
        if match := re.match(r"^\+(\d+)% to Maximum Quality$", line):
            return CATALYST_QUALITY + int(match.group(1))
    return CATALYST_QUALITY


def catalyst_quality(item):
    """How much quality the item's catalyst gave it, 0 without one."""
    return item.get("catalystQuality", CATALYST_QUALITY) if item.get("catalyst") else 0


def favoured(pool, item, db):
    """The pool with the catalyst's kind of modifiers made likelier. That they are is the client's word, how much is an
    estimate (Bench.chances "catalysing")."""
    quality, chances = catalyst_quality(item), db.chances.get("catalysing")
    if not quality or not chances:
        raise CraftError("quality")
    factor = 1 + min(quality, 20) * chances["perPoint"] + max(0, quality - 20) * chances["perPointAbove"]
    return [{**row, "tier": {**row["tier"], **{key: row["tier"][key] * factor for key in ("weight", "rollWeight")
                                               if row["tier"].get(key)}}} if enhanced(row, item, db) else row for row in pool]


def _shifted(row, db, change, half=.5):
    """The row's numbers after change(value, highest value of the tier), rounded to the places the text shows (down with
    half=0). A number beside a range is part of the sentence ("for 4 seconds"), unless it is the low end of added damage."""
    tier = db.tier(row["group"], row["tier"], row.get("t"))
    values = iter(line_values(row_lines(row, db)))
    result = []
    for line in tier["lines"] if tier else ():
        ranged = bool(RANGE.search(line))
        for slot in VALUE_SLOTS.finditer(line):
            value = next(values, None)
            if value is None:
                return None
            fixed = slot.group(1) is None
            if fixed and ranged and not line[:slot.start()].endswith("Adds "):
                result.append(value)
                continue
            bounds = [slot.group(0)] if fixed else [slot.group(1), slot.group(2)]
            places = max(map(_decimals, bounds))
            raised = change(value, max(map(_number, bounds), key=abs))
            result.append(math.floor(round(raised * 10 ** places, 6) + half) / 10 ** places)
    return result


def _scale_values(item, db, rng, low, high):
    """Every modifier but fractured ones times a random value of its own, in percent."""
    for row in item["mods"]:
        if row["kind"] == "fractured" or not row["group"]:
            continue
        percent = rng.randint(low, high)
        if values := _shifted(row, db, lambda value, _highest, percent=percent: value * percent / 100):
            row.update(values=values, factor=percent / 100)


def enchant_lines(item, db):
    """Per enchantment of corruption on the item its lines."""
    return [rolled(db.corruption["mods"][row["tier"]]["lines"], row.get("rolls")) for row in item.get("enchants") or ()
            if row["tier"] in db.corruption["mods"]]


def enchant_pool(item, db):
    """The enchantments a corruption can still put on the item. The client has no weights for them."""
    held = {row["tier"] for row in item.get("enchants") or ()}
    mods = db.corruption["mods"]
    return [ident for ident in db.corruption["pools"].get((_base(item, db) or {}).get("profile"), ())
            if ident not in held and mods[ident].get("upgrade") not in held and mods[ident]["ilvl"] <= item["level"]]


def _enchantment(ident, db, rng):
    return {"tier": ident, "rolls": [roll_field(field, rng) for field in roll_fields(db.corruption["mods"][ident])]}


def _odds(weights, language):
    total = sum(weights.values())
    return tuple((name, OUTCOMES[name][language == "en"], round(100 * weight / total, 2))
                 for name, weight in weights.items() if weight)


def _drawn(weights, rng):
    value = rng.random() * sum(weights.values())
    for name, weight in weights.items():
        value -= weight
        if value < 0:
            break
    return name


def _vaal(item, db, craft, rule, language):
    """Vaal Orb: "Modifies an item unpredictably and Corrupts it". What can happen and how often is Craft of Exile's
    model. An outcome the item has no place for changes nothing. The implicit modifiers stay: the client calls the new
    line an enchantment, and corrupted items of the game carry it beside them."""
    if any(row["kind"] == "forged" or row.get("pendingReveal") for row in item["mods"]):
        return None
    base, chances = _base(item, db), db.chances["vaal"]
    kind = base.get("type")
    weights = chances["jewel" if kind == "Jewel" else "flask" if kind in FLASKS else "equipment"]
    possible = {"reroll": bool(eligible_removals(item, db)), "enchant": bool(enchant_pool(item, db)), "quality": True,
                "socket": socket_count(item, db) < (base.get("socketLimit") or 0),
                "values": any(row["kind"] != "fractured" and row["group"] for row in item["mods"])}
    fitting = {name: weights[name] for name in OUTCOMES if name in weights and possible.get(name)}
    nothing = sum(weights.values()) - sum(fitting.values())
    # Atziri's Soul Cores in the item say the same as the Omen of Corruption.
    change = rule.get("change") or any("Corrupting will always result in change" in lines for lines in augment_lines(item, db))
    if nothing and not (change and fitting):
        fitting = {"nothing": nothing, **fitting}

    def vaal(rng):
        outcome, draft = _drawn(fitting, rng), _copy(item)
        if outcome == "reroll":
            count = 0
            for _ in range(rng.randint(*chances["rerolls"])):
                if removable := eligible_removals(draft, db):
                    draft, count = remove(draft, db, rng.choice(removable)["index"]), count + 1
            for _ in range(count):
                if pool := addition_pool(draft, db, 0):
                    draft = insert(draft, db, choose_weighted(pool, rng), rng)
        elif outcome == "enchant":
            draft["enchants"] = [*(draft.get("enchants") or ()), _enchantment(rng.choice(enchant_pool(item, db)), db, rng)]
        elif outcome == "socket":
            draft["sockets"] = socket_count(item, db) + 1
        elif outcome == "values":
            _scale_values(draft, db, rng, *chances["values"])
        elif outcome == "quality":
            low, high = chances["qualityBounds"]
            draft["quality"] = min(high, max(low, (item.get("quality") or 0) + rng.randint(*chances["quality"])))
        return with_state(draft, "corrupted")

    return {"apply": vaal, "odds": _odds(fitting, language), "removesExisting": True, "estimate": True,
            "source": chances["source"]}


def _architect(item, db, craft, rule, language):
    """Architect's Orb: "Modifies a Corrupted Equipment or Jewel item unpredictably or destroys it", once per item
    (ItemErrorAlreadyIncursionCorrupted). That it adds a second enchantment is Craft of Exile's reading."""
    if "corrupted" not in item["state"] or "twice" in item["state"]:
        return None
    chances, pool = db.chances["architect"], enchant_pool(item, db)
    weights = {"destroy": chances["destroy"], "enchant" if pool else "nothing": chances["enchant"]}

    def architect(rng):
        outcome, draft = _drawn(weights, rng), _copy(item)
        if outcome == "destroy":
            return with_state(draft, *item["state"], "destroyed")
        if outcome == "enchant":
            draft["enchants"] = [*(draft.get("enchants") or ()), _enchantment(rng.choice(pool), db, rng)]
        return with_state(draft, *item["state"], "twice")

    return {"apply": architect, "odds": _odds(weights, language), "removesExisting": True, "estimate": True,
            "source": chances["source"]}


def _sacrifice(item, db, craft, rule, language):
    """The four Orbs of Sacrifice: "Upgrades a Corruption Enchantment on a Rare … and removes a random Modifier"."""
    upgrades = [index for index, row in enumerate(item.get("enchants") or ())
                if (db.corruption["mods"].get(row["tier"]) or {}).get("upgrade")]
    if "corrupted" not in item["state"] or item["rarity"] != "rare" or not upgrades:
        return None
    removable = [row["index"] for row in eligible_removals(with_state(item), db)]
    if not removable:
        return None

    def sacrifice(rng):
        draft, index = with_state(_copy(item)), rng.choice(upgrades)
        draft["enchants"][index] = _enchantment(db.corruption["mods"][draft["enchants"][index]["tier"]]["upgrade"], db, rng)
        return with_state(remove(draft, db, rng.choice(removable)), *item["state"])

    return {"apply": sacrifice, "removals": removable, "removesExisting": True}


def _worse_tier(db, row):
    family = db.family(row["group"])
    worse = [tier for tier in (family or {}).get("tiers", ()) if row.get("t") and tier["t"] == row["t"] + 1]
    return worse[0] if len(worse) == 1 else None


def _siphoner(item, db, craft, rule, language):
    """Vaal Siphoner, after the kills it asks for (KeywordPopups "VaalSiphoner"): "the tier of a random modifier on the
    item will be downgraded", the others get values "between their current value and 10% above their maximum value".
    How many kills, and whether it works again, is not in the client: offered once here."""
    if "corrupted" not in item["state"] or item["rarity"] != "rare" or item.get("siphoned"):
        return None
    lower = [index for index, row in enumerate(item["mods"]) if row["kind"] != "fractured" and _worse_tier(db, row)]
    if not lower:
        return None

    def siphon(rng):
        def raised(value, highest):
            limit = highest * 1.1
            return value + rng.random() * (limit - value) if abs(limit) > abs(value) else value

        draft, chosen = _copy(item), rng.choice(lower)
        for index, row in enumerate(draft["mods"]):
            if index == chosen:
                tier = _worse_tier(db, row)
                for key in ("values", "factor"):
                    row.pop(key, None)
                row.update(tier=tier["id"], t=tier["t"], rolls=[roll_field(field, rng) for field in roll_fields(tier)])
            elif row["kind"] != "fractured" and row["group"]:
                if values := _shifted(row, db, raised, half=0):  # never above the 10%
                    row["values"] = values
        return {**draft, "siphoned": True}

    return {"apply": siphon, "removals": lower, "removesExisting": True}


def flux_targets(item, db, craft):
    """[(index, family ID, tier, whether the pair is an estimate)] a flux can turn, one entry per modifier."""
    result = []
    for index, row in enumerate(item["mods"]):
        pair = db.conversions.get(row["tier"])
        if not pair or pair["element"] not in craft["from"] or not changeable(row, item, db):
            continue
        to = pair["to"].get(craft["to"]) or {}
        source = (db.family(row["group"]) or {}).get("source")
        found = sorted(db.profile_tiers(_base(item, db).get("profile")).get(to.get("tier"), ()),
                       key=lambda entry: db.family(entry[0])["source"] != source)
        if found and db.family(found[0][0])["side"] == row["side"] and not _group_conflict(item, db, found[0][0], index):
            result.append((index, *found[0], bool(to.get("estimate"))))
    return result


def _flux(item, db, craft, rule, language):
    """The four fluxes: one random resistance becomes the "equivalent" one of another element. Its value is rolled
    anew within the new tier, as Craft of Exile does; the client only says equivalent."""
    targets = flux_targets(item, db, craft) if item["rarity"] in ("magic", "rare") else ()
    if not targets:
        return None

    def flux(rng):
        index, group, tier, _estimate = rng.choice(targets)
        draft = _copy(item)
        row = draft["mods"][index]
        row.update(group=group, tier=tier["id"], t=tier["t"], rolls=[roll_field(field, rng) for field in roll_fields(tier)])
        if tier["ilvl"] > item["level"]:
            row["ignoresLevel"] = True
        return draft

    guess = any(entry[3] for entry in targets)
    return {"apply": flux, "candidates": [entry[0] for entry in targets], "estimate": guess,
            "source": db.chances["vaal"]["source"] if guess else ""}


def _infuser(item, db, craft, rule, language):
    """The Vaal Infusers: "Improves the quality …, exceeding maximum quality by up to 10% with a chance of Corrupting
    it", "only on items at or above maximum quality". The steps and the chance are Craft of Exile's."""
    chances, jewellery = db.chances["infuser"], _base(item, db).get("type") in ("Ring", "Amulet")
    quality = catalyst_quality(item) if jewellery else item.get("quality") or 0
    above = quality - max_quality(item, db)
    if not 0 <= above < chances["limit"]:
        return None
    risk, step = chances["corruptPerPoint"] * above, chances["step"]

    def infuse(rng):
        amount = math.floor(max(1, min(step["highest"], step["scale"] * math.exp(-item["level"] / step["decay"]) - step["offset"])))
        if amount == 1 and rng.random() < step["double"]:
            amount = 2
        draft = _copy(item)
        draft["catalystQuality" if jewellery else "quality"] = quality + min(amount, chances["limit"] - above)
        return with_state(draft, "corrupted") if 100 * rng.random() < risk else draft

    return {"apply": infuse, "odds": _odds({"safe": 100 - risk, "corrupt": risk}, language), "estimate": True,
            "source": chances["source"]}


def socket_count(item, db):
    """How many augment sockets the item has; one that names none has those its base always has."""
    if item.get("sockets") is not None:
        return item["sockets"]
    return next((int(match.group(1)) for line in (_base(item, db) or {}).get("implicit") or ()
                 if (match := SOCKETS_LINE.match(line))), 0)


def _sockets(item, db, craft, rule, language):
    """Artificer's Orb, up to the sockets the client's item templates give the class (one, on two-handed weapons and
    body armours two); more come from a Vaal Orb or with the item."""
    count = socket_count(item, db)
    if count >= (_base(item, db).get("sockets") or 0):
        return None
    return {"apply": lambda rng: {**_copy(item), "sockets": count + 1}}


def _lock(item, db, craft, rule, language):
    return None if item.get("lock") else {"apply": lambda rng: {**deepcopy(item), "lock": rng.getrandbits(48)}}


def _mirror(item, db, craft, rule, language):
    """The copy; the original stays with its owner. An item with a modifier still to come is not offered one."""
    if any(row["kind"] == "forged" or row.get("pendingReveal") for row in item["mods"]):
        return None
    return {"apply": lambda rng: with_state(_copy(item), "mirrored")}


OPEN_CRAFTS = {"vaal": _vaal, "flux": _flux, "infuser": _infuser, "sockets": _sockets, "lock": _lock, "mirror": _mirror}
SEALED_CRAFTS = {"architect": _architect, "sacrifice": _sacrifice, "siphoner": _siphoner}


def _craft_choices(item, db, language, makers, rule_for=lambda step: {}):
    result, kind = [], _base(item, db).get("type")
    for name, record in db.crafts.items():
        craft = record["craft"]
        maker = makers.get(craft["kind"])
        if not maker or "classes" in craft and kind not in craft["classes"]:
            continue
        rule = rule_for(craft["kind"])
        if plan := maker(item, db, craft, rule, language):
            result.append(Action(record["family"], name, craft["kind"], _record_text(record, language), rule=rule, **plan))
    return result


def _sealed_choices(item, db, language):
    """What still works on a corrupted item; nothing does on a sanctified, a mirrored or a destroyed one."""
    if not _base(item, db) or not item.get("level") or set(item["state"]) - {"corrupted", "twice"}:
        return []
    if any(row.get("pendingReveal") for row in item["mods"]):
        return _pending_choices(item, db, language)
    return _craft_choices(item, db, language, SEALED_CRAFTS)


# ---------------------------------------------------------------- Hinekora's Lock

# Steps that use no currency item; an omen being activated has no step.
UNFORESEEN = ("", "reveal", "reforge", "lock")


def foresee(item, db, action):
    """The item the currency would make of one under Hinekora's Lock, None without the lock or for a step that is no
    currency. Using the currency then gives this very item; every change removes the lock. The client does not say
    whether the preview stays the same when one looks at another currency in between: it does here."""
    if not item.get("lock") or action.disabled or action.step in UNFORESEEN:
        return None
    try:
        return action.apply()
    except CraftError:
        return None


def _under_lock(item, action):
    """The action on an item with Hinekora's Lock: the seed decides, and the lock is gone afterwards."""
    if action.step in ("", "lock"):
        return
    apply, seeded = action._apply, action.step not in UNFORESEEN
    key = f"{item['lock']}|{action.name}|{'|'.join(sorted(action.omens))}"

    def locked_apply(rng, *place):
        result = dict(apply(random.Random(key) if seeded else rng, *place))
        result.pop("lock", None)
        return result

    action._apply = locked_apply


# ---------------------------------------------------------------- augments in sockets (poe2_item_craft.py)

def _gear(item):
    """The item as the Build Editor's socket rules read it."""
    from poe2_item_craft import augment_choices as effects_of

    gear = {"base": item["base"]}
    effects = effects_of(gear) if item.get("augments") else {}
    gear["socketed"] = [{"name": name, "effects": effects.get(name, [])} if name else None
                        for name in item.get("augments") or ()]
    return gear


def augments(item, db):
    """The name in each socket, "" for an empty one."""
    names = list(item.get("augments") or ())
    return names + [""] * (socket_count(item, db) - len(names))


def augment_choices(item, db, index=None):
    """{name: effects} of the augments the item's sockets take now, by the rules of the Build Editor; `index` is the
    socket to fill. The client: no more than one Ancient Augment and one of Aldur's Legacies at a time (KeywordPopups),
    most others have a limit of one of their own; the runes that transform modifiers go into rare items only."""
    from poe2_item_craft import augment_choices as effects_of

    if not socket_count(item, db) or set(item.get("state") or ()) - {"corrupted", "twice"}:
        return {}
    limits_, held = db.augments.get("limits", {}), augments(item, db)
    # Without a socket named any one may be meant: what one of them takes.
    places = range(len(held)) if index is None else (index,)
    taken = [{limits_.get(name) for other, name in enumerate(held) if other != place} - {None} for place in places]
    refused = {*(db.augments.get("notCorrupted", ()) if sealed(item) else ()),
               *(db.augments.get("rareOnly", ()) if item["rarity"] != "rare" else ()),
               *(name for name, limit in limits_.items() if all(limit in each for each in taken))}
    return {name: effects for name, effects in effects_of(_gear(item)).items() if name not in refused}


def set_augment(item, db, index, name):
    """An augment into a socket. The client: "can be replaced by other Augments, but cannot be removed by normal means",
    and a socket-bound one not even that."""
    from poe2_item_craft import set_augment as place

    held = augments(item, db)
    if not 0 <= index < len(held):
        raise CraftError("index")
    if not name or held[index] in db.augments.get("bound", ()):
        raise CraftError("locked")
    if name not in augment_choices(item, db, index):
        raise CraftError("augment")
    gear = _gear(item)
    try:
        place(gear, index, name)
    except ValueError as error:
        raise CraftError("augment") from error
    result = _copy(item)
    result["augments"] = [entry["name"] if entry else "" for entry in gear.get("socketed") or ()]
    return result


def augment_lines(item, db):
    """Per socket the effects of its augment."""
    return [list(entry["effects"]) if entry else [] for entry in _gear(item)["socketed"]]


def choices(item, db, language="de"):
    """materials.js choices: every craft the item's state allows, with the active omens applied."""
    if sealed(item):
        return _sealed_choices(item, db, language)
    t = lambda de, en, hybrid="": en if language == "en" else hybrid if hybrid and language == "hybrid" else de
    base = _base(item, db)
    records = db.currencies
    if not base:
        return []
    info = inspect(item, db)
    if (base.get("craftable") is False or unidentified(item, db) or info["freePrefixes"] is None or not item.get("level")):
        return []
    pending = any(row.get("pendingReveal") for row in item["mods"])
    result = _pending_choices(item, db, language) if pending else []
    recipes = db.guaranteed.get(base.get("profile"), {})
    active_names = list(item.get("omens") or ())
    active = combined_rule(active_names)
    if active is None:
        return []
    rule_for = lambda step: active if active.get("step") == step else {}

    def clears_pending(rule):
        if not pending or not rule or not rule.get("lowest"):
            return False
        pool = eligible_removals(item, db, rule)
        return bool(pool) and all(row.get("pendingReveal") for row in pool)

    effects = {
        "transmute": t("Wird magisch · +1 Mod", "Magic · +1 modifier", "Wird Magic · +1 Mod"),
        "augment": t("Fügt einen Mod hinzu.", "Adds one modifier."),
        "regal": t("Wird selten · +1 Mod", "Rare · +1 modifier", "Wird Rare · +1 Mod"),
        "exalt": t("Fügt einen Mod hinzu.", "Adds one modifier."),
        "alchemy": t("Wird selten · 4 Mods neu würfeln", "Rare · reroll 4 modifiers",
                      "Wird Rare · 4 Mods neu würfeln"),
        "annul": t("Verlustrisiko · Entfernt einen zufälligen Mod.", "Risk of loss · removes a random modifier."),
        "chaos": t("Alternative mit Verlustrisiko · Ersetzt einen zufälligen entfernbaren Mod.",
                   "Risk of loss · replaces a random removable modifier."),
    }
    for step, key in BASIC.items():
        rule = rule_for(step)
        if pending and step != "annul" and not (step == "chaos" and clears_pending(rule)):
            continue
        if not can_apply(item, db, step, 0, rule):
            continue
        for grade, floor in enumerate(FLOORS[step]):
            name = GRADES[grade] + key
            if name not in records:
                continue
            effect = effects[step]
            if rule.get("count") == 2:
                effect = (t("Entfernt zwei zufällige Mods.", "Removes two random modifiers.") if step == "annul"
                          else t("Fügt zwei zufällige Mods hinzu.", "Adds two random modifiers."))
            guess = {"estimate": True, "source": db.chances["catalysing"]["source"]} if rule.get("catalyst") else {}
            result.append(Action("Currency", name, step, effect,
                                  lambda rng, step=step, grade=grade, rule=rule: apply_step(item, db, step, rng, grade, rule),
                                  grade=grade, minLevel=floor, rule=rule, **guess))
    for name, record in ({} if pending else records).items():
        if name in recipes:
            step = "essence" if record["family"] == "Essences" and not _upgrades_magic(record) else "guaranteed"
            rule = rule_for(step)
            plan = _guaranteed_plan(item, db, record, recipes[name], rule)
            if plan:
                lines = plan["effects"]
                effect = (t("Einer dieser Mods: ", "One of these modifiers: ") + " · ".join(lines)) if len(lines) > 1 else lines[0]
                detail = effect + " · " + (t("Wird selten. Vorhandene Mods bleiben erhalten.",
                                             "Becomes rare. Existing modifiers are kept.",
                                             "Wird Rare. Vorhandene Mods bleiben erhalten.") if _upgrades_magic(record)
                                           else t("Ersetzt einen zufälligen entfernbaren Mod.",
                                                  "Replaces one random removable modifier."))
                result.append(Action(record["family"], name, step, detail, plan["apply"], outcomes=plan["outcomes"],
                                     removals=plan["removals"], rule=rule))
        elif record["family"] == "Abyss":
            plan = _bone_plan(item, db, base, name, rule_for("bone"))
            if plan:
                result.append(Action("Abyss", name, "bone", _record_text(record, language), plan["apply"],
                                     minLevel=plan["minLevel"], sides=plan["sides"], removals=plan["removals"],
                                     skipOmen=plan["skipOmen"], rule=rule_for("bone"),
                                     canRevealTarget=plan["canRevealTarget"], removesExisting=plan["removesExisting"],
                                     estimate=bool(plan.get("source")), source=plan.get("source", "")))
    explicit = _explicit_rows(item)
    if ("Fracturing Orb" in records and not fracture_uncertain(item) and info["rarity"] == "rare"
            and not any(row["kind"] == "fractured" for row in explicit)):
        eligible = fracture_candidates(item, db)
        if len(eligible) >= 4:
            def fracture(rng, eligible=eligible):
                draft = deepcopy(item)
                row = draft["mods"][rng.choice(eligible)["index"]]
                if row["kind"] == "crafted":
                    row["crafted"] = True
                row["kind"] = "fractured"
                return draft

            result.append(Action("Currency", "Fracturing Orb", "fracture",
                                 t("Fixiert einen zufälligen geeigneten Mod dauerhaft.",
                                   "Permanently locks one random eligible modifier."), fracture,
                                 sides=sorted({row["side"] for row in eligible}), candidates=[row["index"] for row in eligible]))
    if not pending:
        result.extend(forge_choices(item, db))
        result.extend(_extra_choices(item, db, records, language, rule_for("divine")))
        result.extend(_craft_choices(item, db, language, OPEN_CRAFTS, rule_for))
    for name, record in records.items():
        spec = omen_rule(name)
        if not spec or name in active_names:
            continue
        matching = [a for a in result if a.step == spec["step"] and (not a.min_level or a.min_level <= item["level"])]
        combined = combined_rule([*active_names, name])
        if spec["step"] == "divine":
            if pending or not _divine_plan(item, db, spec):
                continue
        elif not matching and not (spec["step"] == "chaos" and clears_pending(combined)):
            continue
        if not combined:
            result.append(Action("Ritual", name, "", t("Für diese Kombination fehlt eine bestätigte Wirkung. Aktives Omen "
                                                       "zuerst deaktivieren.", "This combination has no confirmed effect "
                                                       "here. Deactivate the current omen first."),
                                 _unavailable, disabled=True))
            continue
        if spec["step"] in BASIC:
            valid = can_apply(item, db, spec["step"], 0, combined)
        elif spec["step"] == "essence":
            valid = any(_guaranteed_plan(item, db, records[a.name], recipes.get(a.name, ()), spec) for a in matching)
        elif spec["step"] == "bone":
            valid = any((plan := _bone_plan(item, db, base, a.name, spec)) and not plan["skipOmen"] for a in matching)
        else:
            valid = spec["step"] in ("divine", "vaal")
        detail = (t("Legacy-Omen aus Altbeständen. ", "Legacy omen from existing stock. ")
                  if name == "Omen of Greater Annulment" else "") + _record_text(record, language)
        if valid:
            def activate(rng, name=name):
                draft = deepcopy(item)
                draft["omens"] = [*active_names, name]
                return draft

            result.append(Action("Ritual", name, "", detail, activate,
                                 nextCategory={"essence": "Essences", "bone": "Abyss"}.get(spec["step"], "Currency")))
        elif active_names:
            result.append(Action("Ritual", name, "", t("Für diese Kombination fehlen passende Mods oder freie Plätze auf "
                                                       "der Zielseite.", "This combination needs eligible modifiers or "
                                                       "open slots on the selected side."), _unavailable, disabled=True))
    if active.get("step"):
        for action in result:
            if action.step != active["step"] or action.skip_omen:
                continue
            action.omens = tuple(active_names)
            action._apply = _consuming(action._apply, active_names, active["step"])
    if item.get("lock"):
        for action in result:
            _under_lock(item, action)
    return result


def _consuming(apply, names, step):
    def wrapped(rng, *place):
        out = apply(rng, *place)
        out["omens"] = [name for name in names if (omen_rule(name) or {}).get("step") != step]
        return out
    return wrapped


def _unavailable(rng):
    raise CraftError("unavailable")


def _record_text(record, language):
    description = record.get("description") or {}
    return description.get(language) or description.get("en") or record.get("effect") or ""


def _sanctify_plan(item, db):
    """KeywordPopups "Sanctified": "multiply the values of an items modifiers by a random value ranging from 78% to 122%
    for each modifier. The resulting item will now be Sanctified". How the game rounds is not known; fractured modifiers
    ("cannot be altered") and implicit ones stay as they are here."""
    open_rows = [row for row in item["mods"] if row["kind"] != "fractured"]
    if item["rarity"] != "rare" or not open_rows or not all(db.tier(row["group"], row["tier"], row.get("t")) for row in open_rows):
        return None

    def sanctify(rng):
        draft = _copy(item)
        _scale_values(draft, db, rng, 78, 122)
        return with_state(draft, "sanctified")

    return sanctify


def _divine_plan(item, db, rule=None):
    """What a Divine Orb does to the item, None when it has nothing to roll. The client: "Randomises the numeric values
    of modifiers on an item", so the implicit ones too; fractured ones stay as they are."""
    rule = rule or {}
    if item["rarity"] not in RARITY_ORDER or item.get("pending"):
        return None
    if rule.get("sanctify"):
        return _sanctify_plan(item, db)
    changes = []
    for row in rows(item, db) if not rule.get("only") else ():
        if row["kind"] == "fractured":
            continue
        tier = db.tier(row["group"], row["tier"], row.get("t"))
        if not row["editable"] or row["kind"] not in ("explicit", "crafted", "desecrated") or not tier:
            return None
        if fields := roll_fields(tier):
            changes.append((row["index"], fields))
    implicit = implicit_fields(item, db)
    if not changes and not implicit:
        return None

    def divine(rng):
        draft = deepcopy(item)
        for index, fields in changes:
            draft["mods"][index]["rolls"] = [roll_field(field, rng) for field in fields]
        if implicit:
            draft["implicit"] = [roll_field(field, rng) for field in implicit]
        return draft

    return divine


def _extra_choices(item, db, records, language, divine_rule=None):
    """extra.js: quality to the cap and a Divine Orb over every roll."""
    t = lambda de, en: en if language == "en" else de
    base = _base(item, db)
    result = []
    name, highest = quality_currency(base), max_quality(item, db)
    if name and name in records and (item.get("quality") or 0) < highest:
        def quality(rng):
            draft = _copy(item)
            draft["quality"] = highest
            return draft

        result.append(Action("Currency", name, "quality", t(f"Wiederholte Anwendung bis {highest} % Ausrüstungsqualität simulieren.",
                                                             f"Simulate repeated use up to {highest}% equipment quality."), quality))
    kind = "jewel" if base.get("type") == "Jewel" else "jewellery" if base.get("type") in ("Ring", "Amulet") else ""
    for name, record in records.items() if kind else ():
        found = catalyst(record)
        if found and found[1] == kind and (name != item.get("catalyst") or catalyst_quality(item) < highest):
            def coat(rng, name=name):
                draft = {**_copy(item), "catalyst": name}
                draft.pop("catalystQuality", None)
                if highest != CATALYST_QUALITY:
                    draft["catalystQuality"] = highest
                return draft

            result.append(Action("Breach", name, "catalyst", _record_text(record, language), coat))
    if "Divine Orb" in records and (divine := _divine_plan(item, db, divine_rule)):
        detail = (t("Heiligt das Item: Jeder Mod wird mit 78 bis 122 % malgenommen. Danach ist kaum noch ein Craft möglich.",
                    "Sanctifies the item: each modifier is multiplied by 78% to 122%. Hardly any craft works afterwards.")
                  if (divine_rule or {}).get("sanctify") else
                  t("Würfelt nur die Werte der impliziten Mods neu.", "Rerolls only the values of implicit modifiers.")
                  if (divine_rule or {}).get("only") else
                  t("Würfelt Werte innerhalb ihrer Stufe neu. Werte können sinken. Brüchige Mods bleiben erhalten.",
                    "Rerolls values within their current tiers. Values can decrease. Fractured modifiers stay fixed."))
        result.append(Action("Currency", "Divine Orb", "divine", detail, divine, rule=divine_rule))
    return result


# ---------------------------------------------------------------- targets and routes (rules.js, route-info.js, compare.js)

def matches_target(row, wish_id, db, kind=None):
    kind = kind or row.get("kind")
    if not wish_id or row.get("group") != wish_id:
        return False
    source = (db.family(wish_id) or {}).get("source")
    if source in ("Desecrated Modifiers", "Otherworldly"):
        return kind == "desecrated"
    if kind == "desecrated":
        return False
    if source in MOD_SOURCES:
        return kind in ("crafted", "fractured")
    if kind == "crafted" and source == "Base":
        return False
    return bool(source)


def tier_eligible(tier, wish):
    if not tier:
        return False
    rank = wish.get("rank")
    if rank and not (tier["t"] <= rank if wish.get("minimum") else tier["t"] == rank):
        return False
    if wish.get("value") is not None:
        bounds = target_range(tier)
        return bool(bounds) and bounds[1] >= wish["value"]
    return True


def wish_reached(item, db, wish):
    """The wish's family (or one of its `ids`, mods that say the same) is on the item at an accepted tier and, with a
    minimum, at that value. A modifier the base rolls counts whatever put it there: the game's text names it crafted or
    desecrated, the line on the item is the one wished for (unlike rules.js, which compares ways to it)."""
    ids = wish.get("ids") or [wish["id"]]
    for row in item["mods"]:
        if not any(matches_target(row, ident, db) or row.get("group") == ident and
                   (db.family(ident) or {}).get("source") == "Base" for ident in ids):
            continue
        tier = db.tier(row["group"], row["tier"], row.get("t"))
        rank = wish.get("rank")
        if rank and not (row.get("t") is not None and (row["t"] <= rank if wish.get("minimum") else row["t"] == rank)):
            continue
        if wish.get("value") is not None:
            values = line_values(row_lines(row, db)[:1]) if tier else []
            if len(values) != 1 or values[0] < wish["value"]:
                continue
        return row
    return None


def _fraction(tier, wish):
    """The share of the tier's rolls that reach the wish's smallest value, wherever the number stands in the line ("Leech
    (7—7.9)% of …"); None for a tier that has no such value (target_range)."""
    if wish.get("value") is None:
        return 1
    bounds = target_range(tier)
    if not bounds:
        return None
    fields = roll_fields(tier)
    if not fields:
        return float(bounds[0] >= wish["value"])
    field = fields[0]
    n = round((field["max"] - field["min"]) / field["step"]) + 1
    return max(0, min(n, n - math.ceil((wish["value"] - field["min"]) / field["step"] - 1e-8))) / n


def lands(ident, db):
    """Whether a family can come as a desecrated modifier: its own ones and all the base rolls (_reveal_pool)."""
    return (db.family(ident) or {}).get("source") in ("Base", "Desecrated Modifiers", "Otherworldly")


def _in_the_way(item, db, ident, wish, enabled):
    """What has to go before a craft can put the family on the item: (the modifiers it excludes and the one desecrated or
    crafted modifier an item may have where the family needs that place, whether one more of its side as that is full).
    None where no craft of the `enabled` material groups brings it at all."""
    family, base = db.family(ident), _base(item, db)
    if not family or not base or ident not in db.profiles.get(base.get("profile"), ()):
        return None
    keys, mods = db.exclusive.get(ident, frozenset()), [row for row in item["mods"] if row["kind"] in EXPLICIT]
    going = [row for row in mods if row["group"] and (row["group"] == ident or keys & db.exclusive.get(row["group"], frozenset()))]
    source, swaps = family["source"], False
    if source in MOD_SOURCES:
        # What puts it on a rare item takes a modifier in return, so a full side does not stand in its way.
        natural = [bool(_upgrades_magic(db.currencies[name])) for name, entries in db.guaranteed.get(base["profile"], {}).items()
                   if name in db.currencies and db.currencies[name]["family"] in enabled
                   and any(entry["group"] == ident and tier_eligible(db.tier(ident, entry["tier"]), wish) for entry in entries)]
        if not natural or item["rarity"] == "rare" and all(natural):
            return None  # a normal essence only goes on a magic item
        swaps = True
        going += [row for row in mods if row not in going and row["side"] and (
            row["kind"] == "crafted" or row.get("crafted") or (db.family(row["group"]) or {}).get("source") in MOD_SOURCES)]
    elif not any((tier.get("weight") or 0) > 0 and tier["ilvl"] <= item["level"] and tier_eligible(tier, wish)
                 for tier in family["tiers"]):
        return None
    elif source in ("Desecrated Modifiers", "Otherworldly"):
        if "Abyss" not in enabled:
            return None
        going += [row for row in mods if row not in going and row["kind"] == "desecrated"]
    elif source != "Base":
        return None
    if any(not changeable(row, item, db) for row in going):
        return None
    if swaps or item["rarity"] == "normal":
        return going, False
    left = [row for row in mods if not any(row is other for other in going)]
    if not _space({**item, "mods": left}, db, family["side"]):
        return going, False
    if not any(row["side"] == family["side"] and changeable(row, item, db) for row in left):
        return None
    return going, True


def obstacle(item, db, wish, enabled=CATEGORIES):
    """_in_the_way of the wish, for the one of its families that needs the fewest to go."""
    found = [each for ident in wish.get("ids") or [wish["id"]] if (each := _in_the_way(item, db, ident, wish, enabled))]
    return min(found, key=lambda each: len(each[0]) + each[1], default=None)


def in_the_way(item, db, wish, enabled=CATEGORIES):
    """How many modifiers have to go before a craft can put the wish on the item: 0 when nothing is in its way, None when
    it can never come on this item (a fractured modifier blocks it, or its tiers need a higher item level)."""
    found = obstacle(item, db, wish, enabled)
    return found and len(found[0]) + found[1]


def never(item, db, wish):
    """Why a wish can never come on the item: ("fractured", the modifier in its way), ("level", the item level it needs)
    or ("", None)."""
    ids = [ident for ident in wish.get("ids") or [wish["id"]] if db.family(ident)]
    levels = [tier["ilvl"] for family in map(db.family, ids) for tier in family["tiers"]
              if family["source"] == "Base" and (tier.get("weight") or 0) > 0 and tier_eligible(tier, wish)]
    if levels and min(levels) > item["level"]:
        return "level", min(levels)
    keys = [db.exclusive.get(ident, frozenset()) for ident in ids]
    for row in item["mods"]:
        if row["group"] and row["kind"] == "fractured" and keys and all(
                each & db.exclusive.get(row["group"], frozenset()) for each in keys):
            return "fractured", row
    return "", None


def makes_room(item, db, wish, enabled=CATEGORIES):
    """The places of the modifiers that bring the wish closer when they go; () where nothing is in its way."""
    count = in_the_way(item, db, wish, enabled) if not locked(item, db) else None
    if not count:
        return ()
    result = []
    for index, row in enumerate(item["mods"]):
        if changeable(row, item, db):
            left = in_the_way({**item, "mods": [other for place, other in enumerate(item["mods"]) if place != index]}, db,
                              wish, enabled)
            if left is not None and left < count:
                result.append(index)
    return tuple(result)


def route_info(item, db, action, wish, language="de"):
    """route-info.js: affected sides, threatened rows, the model chance and the signature that merges equal routes."""
    t = lambda de, en: en if language == "en" else de
    step, rule = action.step, action.rule
    item_rows = rows(item, db)
    ids = wish.get("ids") or [wish["id"]]
    eligible = lambda group, tier: group in ids and tier_eligible(tier, {**wish, "value": None})
    sides = list(action.sides)
    removed = [item_rows[i] for i in action.removals if i < len(item_rows)]
    plan = None
    if step in FLOORS:
        try:
            plan = prepare(item, db, step, action.grade, rule)
        except CraftError:
            plan = None
    if step in ("annul", "chaos", "alchemy"):
        removed = eligible_removals(item, db, rule)
    distinct = lambda values: sorted({v for v in values if v})
    if plan and plan.get("pool"):
        sides = distinct(db.family(row["group"])["side"] for row in plan["pool"])
    if action.outcomes:
        sides = distinct((db.family(out["group"]) or {}).get("side") for out in action.outcomes)
    if step in ("reveal", "echo"):
        sides = distinct([(item.get("pending") or {}).get("side")])
    if step in ("annul", "chaos"):
        sides = distinct(row["side"] for row in removed)
    valid = [branch for branch in ((plan or {}).get("branches") or [plan]) if branch and branch.get("pool")]
    pool_key = ""
    if valid:
        parts = []
        for branch in valid:
            total = sum(row["tier"]["weight"] for row in branch["pool"])
            if (branch.get("count") or 1) > 1:
                parts.append(",".join(f"{row['group']}@{row['tier']['id']}" for row in branch["pool"]))
                continue
            hits = [row for row in branch["pool"] if eligible(row["group"], row["tier"])]
            parts.append(",".join(sorted(f"{row['group']}@{row['tier']['id']}@{row['tier']['weight'] / total}" for row in hits)))
        pool_key = "/".join(parts)
    unscaled = not item.get("quality")
    chance = None

    def probability(branch):
        if not branch or not branch.get("pool") or branch.get("count") != 1:
            return None
        if not any(eligible(row["group"], row["tier"]) for row in branch["pool"]):
            return 0
        if len({db.family(row["group"])["side"] for row in branch["pool"]}) != 1:
            return None
        hits = total = 0
        for row in branch["pool"]:
            weight = row["tier"].get("rollWeight")
            if not isinstance(weight, (int, float)) or weight <= 0:
                return None
            total += weight
            if not eligible(row["group"], row["tier"]):
                continue
            value = _fraction(row["tier"], wish)
            if value is None:
                return None
            hits += weight * value
        return hits / total if total else None

    if unscaled and not rule.get("homogeneous") and step in ("exalt", "augment", "regal", "transmute", "chaos") and plan:
        odds = [probability(branch) for branch in (plan.get("branches") or [plan])]
        if odds and all(v is not None for v in odds):
            chance = 100 * sum(odds) / len(odds)
    if unscaled and action.outcomes and len(action.outcomes) == 1:
        outcome = action.outcomes[0]
        tier = db.tier(outcome["group"], outcome["tier"], outcome["rank"])
        if tier and eligible(outcome["group"], tier):
            value = _fraction(tier, wish)
            if value is not None:
                chance = 100 * value
    if action.name == "Divine Orb" and not rule and wish.get("value") is not None and unscaled:
        targets = [row for row in item_rows if row["editable"] and row["group"] in ids and len(row["rolls"]) == 1]
        if len(targets) == 1:
            row = targets[0]
            tier = db.tier(row["group"], row["tier"], row.get("t"))
            if tier and eligible(row["group"], tier) and matches_target(row, row["group"], db):
                value = _fraction(tier, wish)
                if value is not None:
                    chance = 100 * value
    count = rule.get("count") or 1
    per_removal = (100 * count / len(removed) if plan and removed and step in ("annul", "chaos")
                   and (not rule.get("lowest") or count == 1) and len(removed) >= count else None)
    if action.name == "Divine Orb" and not rule.get("only"):
        removed = [row for row in item_rows if row["side"] and row["editable"] and row["rolls"]]
    threatened = [row["index"] for row in removed]
    added = distinct(db.family(row["group"])["side"] for branch in valid for row in branch["pool"]) if step == "chaos" else []
    affected = distinct([*sides, *added, *(row["side"] for row in removed)])
    signature = "|".join(map(str, [step or action.name, count, pool_key, ",".join(affected),
                                   ",".join(map(str, threatened)), json.dumps(action.outcomes or [], sort_keys=True),
                                   "/".join(map(str, [action.min_level, action.name.startswith("Altered "),
                                                      rule.get("abyssTag", "")])) if step == "bone" else None]))
    return {"sides": affected, "threatened": threatened, "chance": chance, "perRemoval": per_removal,
            "signature": signature}


class Plan:
    """plan.js: what the helper may suggest. Kept per base like on the website, not saved."""

    def __init__(self):
        self.strategy = "auto"
        self.target = ""
        self.enabled = list(CATEGORIES)

    def accepts(self, action):
        enabled = self.enabled
        if action.step == "reveal":
            return True
        if (action.omens or action.step == "echo") and "Ritual" not in enabled:
            return False
        if action.category not in enabled:
            return False
        return "premium" in enabled or not (PREMIUM.match(action.name) or action.step in ("fracture", "divine")
                                            or action.name == "Divine Orb")


def _actions_for_omens(item, db, current, plan, language):
    states = [(item.get("omens") or [], current)]
    if "Ritual" not in plan.enabled or item.get("pending"):
        return states
    seen = {"|".join(sorted(states[0][0]))}

    def activation(actions):
        return [a for a in actions if a.category == "Ritual" and not a.disabled and a.name not in UNSUGGESTED
                and (omen_rule(a.name) or {}).get("step") in SUPPORTED_OMEN_STEPS]

    def add(omens):
        key = "|".join(sorted(omens))
        if key in seen:
            return None
        seen.add(key)
        draft = {**item, "omens": list(omens)}
        actions = choices(draft, db, language)
        states.append((list(omens), actions))
        return actions

    original = list(item.get("omens") or ())
    for action in ([] if original else activation(current)):
        actions = add([action.name])
        if actions is None:
            continue
        for second in activation(actions):
            add([action.name, second.name])
    if len(original) == 1:
        for action in activation(current):
            add([*original, action.name])
    return states


def compare(item, db, wish, current, plan, language="de", states=None):
    """compare.js: every allowed action that can bring the wish closer, with its status and risk. `states` hands in
    _actions_for_omens of this item, when several wishes are compared on it."""
    family = db.family(wish["id"])
    if not family:
        return []
    ids = wish.get("ids") or [wish["id"]]

    def matches(row, kind=None):
        if kind == "desecrated":
            # The Well of Souls offers what the base rolls as well (wish_reached counts it): the way over a bone was never
            # thought of for a plain modifier such as Life (Fabi, 27.12.2026).
            return row.get("group") in ids and lands(row["group"], db)
        return row.get("group") in ids and matches_target(row, row["group"], db, kind)

    def tier_at(group, rank, tier_id=None):
        found = [tier for tier in (db.family(group) or {}).get("tiers", ())
                 if tier["t"] == rank and (not tier_id or tier["id"] == tier_id)]
        return found[0] if len(found) == 1 else None

    def can_hit(group, rank, tier_id=None):
        return group in ids and tier_eligible(tier_at(group, rank, tier_id), wish)

    info = inspect(item, db)
    matched = next((row for row in item["mods"] if matches(row)), None)
    current_tier = db.tier(matched["group"], matched["tier"], matched.get("t")) if matched else None
    room = None  # makes_room, worked out once an Orb of Annulment asks for it
    routes = {}
    for omens, actions in states or _actions_for_omens(item, db, current, plan, language):
        state_item = {**item, "omens": omens}
        for action in actions:
            if omens and actions is not current and not action.omens:
                continue
            if not plan.accepts(action) or action.disabled or action.min_level > item["level"]:
                continue
            effect = (db.currencies.get(action.name) or {}).get("effect") or ""
            if action.outcomes:
                kind = "desecrated" if action.step == "reveal" else "crafted"
                hits = [out for out in action.outcomes if matches(out, kind) and can_hit(out["group"], out["rank"], out["tier"])]
                if not hits:
                    continue
                guaranteed = len(hits) == len(action.outcomes) and all(
                    wish.get("value") is None or (target_range(tier_at(out["group"], out["rank"], out["tier"])) or (0,))[0]
                    >= wish["value"] for out in hits)
                status = (("reveal" if guaranteed else "revealRoll") if action.step == "reveal"
                          else "guaranteed" if guaranteed else "random")
                risk = action.step != "reveal" and not re.match(r"^Upgrades a Magic item", effect, re.I)
            elif action.can_reveal_target and action.can_reveal_target(
                    lambda group, rank, tier_id: matches({"group": group}, "desecrated") and can_hit(group, rank, tier_id)):
                if action.rule.get("abyssTag") and not any(action.rule["abyssTag"] in db.family(ident)["tags"]
                                                           for ident in ids if db.family(ident)):
                    continue  # one of the three offers goes to a lich's modifier for nothing
                status, risk = ("echo" if action.step == "echo" else "desecrate"), action.removes_existing
            elif action.step in ORB_STEPS and can_roll_target(
                    state_item, db, action,
                    lambda group, rank, tier_id: matches({"group": group}, "explicit") and can_hit(group, rank, tier_id)):
                status = "random"
                risk = action.step == "chaos" or (action.step == "alchemy" and info["rarity"] != "normal")
            elif (action.name == "Divine Orb" and not action.rule and wish.get("value") is not None and matched
                  and matched["kind"] != "fractured" and tier_eligible(current_tier, wish)
                  and (target_range(current_tier) or (0, 0))[0] < (target_range(current_tier) or (0, 0))[1]):
                status, risk = "divine", True
            elif action.step == "annul" and action.rule.get("count") != 2:
                room = makes_room(item, db, wish, plan.enabled) if room is None else room
                if not (frees := tuple(row["index"] for row in eligible_removals(state_item, db, action.rule)
                                       if row["index"] in room)):
                    continue
                status, risk = "setup", True
            else:
                continue
            names = [*action.omens, *([] if action.step == "reveal" else [action.name])]
            key = "|".join([action.ident or action.name, *sorted(action.omens)])
            routes.setdefault(key, {"action": action, "names": names, "status": status, "risk": bool(risk),
                                    **({"room": frees} if status == "setup" else {})})
    return list(routes.values())


def recommend(item, db, wish, plan=None, language="de", keep=(), limit=3):
    """compare.js ranked + recommend: the best routes for the wish, at most three, without market prices."""
    plan = plan or Plan()
    current = choices(item, db, language)
    routes = compare(item, db, wish, current, plan, language)
    for route in routes:
        route["info"] = route_info(item, db, route["action"], wish, language)
    side = db.family(wish["id"])["side"]
    info = inspect(item, db)
    full = (info["freeSuffixes"] == 0) if side == "suffix" else (info["freePrefixes"] == 0)
    directed = "Omen of Dextral Annulment" if side == "suffix" else "Omen of Sinistral Annulment"

    def danger(route):
        return int(route["risk"]) + 3 * int(any(i in keep for i in route["info"]["threatened"]))

    def rank(route):
        action = route["action"]
        if item["rarity"] == "magic" and action.step == "augment" and not action.grade and not action.omens \
                and route["status"] in ("random", "fill"):
            return -2
        if (not full and item["rarity"] == "rare" and action.step == "exalt" and route["status"] == "random"
                and route["info"]["sides"] == [side]):
            return -1
        if full and item["rarity"] == "rare" and route["status"] == "setup" and action.step == "annul" and directed in route["names"]:
            return -1
        return STATUS_ORDER.get(route["status"], 2)

    groups = {}
    for route in routes:
        key = route["status"] + "|" + route["info"]["signature"]
        old = groups.get(key)
        subset = lambda a, b: len(a["names"]) < len(b["names"]) and all(n in b["names"] for n in a["names"])
        if not old or subset(route, old) or (not subset(old, route) and len(route["names"]) < len(old["names"])):
            groups[key] = route
    ordered = sorted(groups.values(), key=lambda r: (danger(r) >= 3, rank(r), danger(r), -(r["info"]["chance"] or 0),
                                                     len(r["names"])))
    basic = [r for r in ordered if r["action"].step in ("augment", "transmute", "regal", "exalt")
             and not r["action"].grade and not r["action"].omens]
    selected, seen = [], set()
    for route in ([ordered[0], basic[0] if basic else None, *ordered[1:]] if ordered else []):
        if not route:
            continue
        kind = route["action"].step + "|" + route["action"].category
        if route in selected or kind in seen:
            continue
        seen.add(kind)
        selected.append(route)
        if len(selected) == limit:
            break
    return selected


def pick_wish(item, db, wishes, plan=None):
    """editor.js renderRecommendation: which open wish the helper works on now."""
    plan = plan or Plan()
    unfinished = [wish for wish in wishes if not wish_reached(item, db, wish)]
    if not unfinished:
        return None
    side = lambda wish: db.family(wish["id"])["side"]
    target_side = plan.strategy if plan.strategy in SIDES else ""
    chosen = next((wish for wish in unfinished if wish["id"] == plan.target), None)
    priority = next((wish for wish in unfinished if side(wish) == target_side), None)
    ongoing = next((wish for wish in unfinished
                    if any(wish_reached(item, db, other) and side(other) == side(wish) for other in wishes)), None)
    exclusive = next((wish for wish in unfinished
                      if not any((db.family(i) or {}).get("source") == "Base" for i in (wish.get("ids") or [wish["id"]]))), None)
    return priority or chosen or exclusive or ongoing or unfinished[0]


def wish_families(item, db, side=""):
    """The families a wish can name on this base: every family of its profile with a tier."""
    base = _base(item, db)
    result = []
    for ident in db.profiles.get(base.get("profile"), ()) if base else ():
        family = db.family(ident)
        if family and family["tiers"] and (not side or family["side"] == side) and family["group"] not in (
                "AbyssTargetMod", "PrefixSuffixAllowed"):
            result.append((ident, family))
    return result


def wish_label(family, rank=None):
    tier = next((tier for tier in family["tiers"] if tier["t"] == rank), None) if rank else None
    if tier:
        return tier["lines"][0]
    first = family["tiers"][0]["lines"][0]
    return RANGE.sub("#", first)

# A build guide's stat priority in English ("Movement Speed", "+ Levels to all Minion Skills") against a modifier's line.
GUIDE_STEMS = {"levels": "level", "resistances": "resistance", "skills": "skill", "allies": "ally", "charges": "charge",
               "attributes": "attribute"}
GUIDE_FILLERS = {"to", "of", "the", "your", "in", "a", "an"}


def _guide_words(text):
    return {GUIDE_STEMS.get(word, word) for word in re.findall(r"[a-z]+", text.lower())} - GUIDE_FILLERS


def guide_wish(item, db, text):
    """The desired affix a build guide's stat priority names, for the build guide's way into the workbench: the regular
    modifier of the base whose line holds every word of the priority with the fewest others (its name decides between
    equal lines). None when none does or two different lines fit equally well ("Missing Resistances")."""
    want = _guide_words(text or "")
    if not want:
        return None
    found = []
    for ident, family in wish_families(item, db):
        if family["source"] != "Base" or not any((tier.get("weight") or 0) > 0 and tier["ilvl"] <= item["level"]
                                                 for tier in family["tiers"]):
            continue
        label = wish_label(family)
        have = _guide_words(label)
        if want <= have:
            found.append((len(have - want), len(_guide_words(family.get("name", "")) - want), label, ident))
    found.sort()
    if not found or (len(found) > 1 and found[0][:2] == found[1][:2] and found[0][2] != found[1][2]):
        return None
    return found[0][3]


def transmute_chance(item, db, ident):
    """How often an Orb of Transmutation on the item's normal base rolls the family, from the roll weights of its pool;
    None where a modifier of the pool has no estimate (the profile's weights are partial or unknown)."""
    try:
        plan = prepare({**item, "rarity": "normal", "mods": [], "omens": [], "pending": None}, db, "transmute")
    except CraftError:
        return None
    total = hits = 0
    for row in plan.get("pool") or ():
        weight = row["tier"].get("rollWeight")
        if not isinstance(weight, (int, float)) or weight <= 0:
            return None
        total += weight
        hits += weight if row["group"] == ident else 0
    return hits / total if total else None
