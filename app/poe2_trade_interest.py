"""Which modifiers a buyer most likely compares when pricing an item.

A matrix of modifier themes by item class rates each theme: 3 the class is bought for it, 2 it adds value,
1 filler, 0 no trade value. A rolled modifier scores the square of its weight times the quality of its tier, so
the theme counts more than the tier. The item check starts with the few best scoring modifiers checked; the
others stay listed for the user to add.
"""

import re
from functools import lru_cache

# Theme of an English trade text; the first pattern that matches decides.
THEMES = (
    ("light", r"light radius"),
    ("requirements", r"attribute requirements"),
    ("leech", r"\bleech"),
    ("on_kill", r"per enemy killed|on kill|when you kill"),
    ("skill_levels", r"level of all\b.*\bskills"),
    ("spirit", r"\bspirit\b"),
    ("movement", r"movement speed"),
    ("elemental", r"penetrat|as extra (?:fire|cold|lightning)"),
    ("resistance", r"\bresistances?\b"),
    ("life", r"maximum life\b"),
    ("mana", r"maximum mana\b"),
    ("regen", r"regenerat|recharge|recovery|recoup"),
    ("energy_shield", r"energy shield"),
    ("defence", r"\barmour\b|\bevasion\b|deflect"),
    ("block", r"\bblock\b"),
    ("attack_speed", r"attack speed"),
    ("cast_speed", r"cast speed"),
    ("crit", r"critical"),
    ("minion", r"\bminions?\b|\ballies\b|companion"),
    ("spell", r"\bspells?\b"),
    ("physical", r"physical damage"),
    ("elemental", r"\b(?:fire|cold|lightning|elemental) damage"),
    ("chaos", r"chaos damage"),
    ("projectile", r"projectile|\barrows?\b|\bbolts?\b"),
    ("accuracy", r"accuracy"),
    ("attributes", r"\b(?:strength|dexterity|intelligence|all attributes)\b"),
    ("rarity", r"rarity of items"),
    ("flask", r"\bflasks?\b|\bcharms?\b"),
    ("ailment", r"stun|freeze|chill|ignite|shock|bleed|poison|ailment"),
    ("thorns", r"\bthorns\b"),
)
_THEMES = tuple((key, re.compile(pattern, re.I)) for key, pattern in THEMES)

# Item classes by Trade category.
CLASSES = {
    **{f"weapon.{kind}": "weapon" for kind in ("bow", "crossbow", "claw", "dagger", "spear", "flail", "talisman",
                                                "warstaff", "onesword", "oneaxe", "onemace", "twosword", "twoaxe",
                                                "twomace", "trap")},
    "weapon.wand": "caster", "weapon.staff": "caster", "weapon.sceptre": "sceptre", "armour.focus": "focus",
    "armour.chest": "chest", "armour.helmet": "helmet", "armour.gloves": "gloves", "armour.boots": "boots",
    "armour.shield": "shield", "armour.buckler": "shield", "armour.quiver": "quiver",
    "accessory.ring": "ring", "accessory.amulet": "amulet", "accessory.belt": "belt", "jewel": "jewel",
    "flask.life": "flask", "flask.mana": "flask", "flask.charm": "flask",
    "map.tablet": "tablet", "map.waystone": "waystone", "sanctum.relic": "relic", "map.barya": "barya",
}
# Relics are bought for every rolled line, waystones and Barya for none: a waystone sells by tier and its properties
# (Waystone Drop Chance), which the item check offers as filters of their own, a Barya by its kind. Tablets see
# preselected(). Jewels check every line as well (Fabi, 21.12.2026: players rely on the price, and a jewel sells by
# all its lines together); a search without listings offers to leave out the weakest (VerdictView._draw_notice). So do
# flasks and charms: they roll one prefix and one suffix at most, and no single line stands for the other.
ALL_LINES = frozenset({"relic", "jewel", "flask"})
NO_LINES = frozenset({"waystone", "barya"})
_DEFENCES = {"life": 3, "energy_shield": 3, "defence": 3, "resistance": 3, "attributes": 2, "mana": 1, "regen": 1,
             "rarity": 1, "ailment": 1, "thorns": 1}
MATRIX = {
    "weapon": {"physical": 3, "elemental": 3, "chaos": 2, "attack_speed": 3, "crit": 3, "skill_levels": 3,
               "projectile": 2, "accuracy": 1, "attributes": 1, "leech": 1, "on_kill": 1, "ailment": 1},
    "caster": {"skill_levels": 3, "spell": 3, "elemental": 3, "chaos": 3, "cast_speed": 3, "crit": 2, "mana": 2,
               "minion": 2, "energy_shield": 1, "regen": 1, "attributes": 1, "on_kill": 1},
    "sceptre": {"spirit": 3, "minion": 3, "skill_levels": 3, "spell": 2, "elemental": 2, "chaos": 2, "mana": 1,
                "attributes": 1, "regen": 1},
    "focus": {"energy_shield": 3, "skill_levels": 3, "spell": 3, "cast_speed": 3, "crit": 2, "mana": 2,
              "resistance": 2, "elemental": 2, "chaos": 2, "regen": 1, "attributes": 1},
    "chest": {**_DEFENCES, "spirit": 3},
    "helmet": {**_DEFENCES, "skill_levels": 3, "crit": 2, "mana": 2, "rarity": 2, "accuracy": 1},
    "gloves": {**_DEFENCES, "attack_speed": 3, "skill_levels": 3, "crit": 2, "physical": 2, "elemental": 2,
               "rarity": 2, "accuracy": 1, "leech": 1, "on_kill": 1},
    "boots": {**_DEFENCES, "movement": 3, "rarity": 2},
    "shield": {**_DEFENCES, "block": 3, "skill_levels": 2},
    "quiver": {"projectile": 3, "physical": 3, "elemental": 3, "attack_speed": 3, "crit": 3, "skill_levels": 3,
               "accuracy": 2, "life": 2, "attributes": 1},
    "ring": {"life": 3, "resistance": 3, "attributes": 2, "elemental": 2, "physical": 2, "chaos": 2,
             "attack_speed": 2, "cast_speed": 2, "crit": 2, "mana": 2, "energy_shield": 2, "rarity": 2,
             "accuracy": 1, "regen": 1, "leech": 1, "on_kill": 1},
    "amulet": {"skill_levels": 3, "spirit": 3, "life": 3, "resistance": 3, "energy_shield": 2, "crit": 2,
               "cast_speed": 2, "attributes": 2, "mana": 2, "rarity": 2, "regen": 1, "defence": 2},
    "belt": {"life": 3, "resistance": 3, "defence": 2, "flask": 2, "attributes": 2, "mana": 1, "regen": 1,
             "rarity": 1, "ailment": 1},
    "jewel": {"life": 2, "energy_shield": 2, "crit": 2, "attack_speed": 2, "cast_speed": 2, "physical": 2,
              "elemental": 2, "chaos": 2, "spell": 2, "minion": 2, "skill_levels": 2},
}
# No class trades on these.
WORTHLESS = frozenset({"light", "requirements"})
# Tier 1 is the best roll of a family; lower tiers are worth less to compare.
TIER_QUALITY = {1: 1.0, 2: .9, 3: .8, 4: .7, 5: .55, 6: .45, 7: .35}
UNRANKED_QUALITY = .6
# A modifier is checked from this score on; weight 3 needs tier 6 or better, weight 2 tier 3 or better.
CHECK_SCORE = 3.2
CHECK_LIMIT = 4
EXPLICIT_GROUPS = frozenset({"explicit", "desecrated", "fractured", "crafted", "mutated"})
# Increased Rarity of Items found is always in the search, implicit and explicit, on every class it rolls on (Fabi,
# 19.12.2026: a Gold Ring with double rarity and its implicit came to 1 Exalted Orb without it, 10-15 Chaos with it).
RARITY_STAT = "stat_3917489142"


def rarity_row(ident):
    """True for a filter of Increased Rarity of Items found the item rolled or has as its implicit."""
    group, _, stat = ident.partition(".")
    return stat == RARITY_STAT and (group in EXPLICIT_GROUPS or group == "implicit")


# Key modifiers: buyers pay extra for them whatever else the item rolled, so the item check marks them with a star.
# (pattern on the English Trade text, item classes or None for every class, lowest roll or None for any roll).
# Kept short on purpose: a star on every good line would say nothing, and the tier column already shows the best rolls.
KEY_MODIFIERS = (
    (r"\blevel of all\b.*\bskill", None, None),           # "+# to Level of all Melee Skills" and the like
    (r"^#% increased movement speed$", ("boots",), 25),    # boots from 25% on, tier 3 of 6 and better
    (r"^\+?# to spirit$", None, None),                     # flat Spirit: every build reserves it
)
_KEY_MODIFIERS = tuple((re.compile(pattern, re.I), classes, lowest) for pattern, classes, lowest in KEY_MODIFIERS)
# Tablet modifiers of the endgame atlas pool (poe2_endgame_atlas.json, tablets.types[].affixes[]) by pool id, as
# patterns on GGG's English Trade text; the item check selects them. The TOP tag on a tablet follows the market
# instead (poe2_tablets.sought_mods, Fabi 18.12.2026: market prices replace the pool's ranks).
TABLET_POOL_PATTERNS = {
    "waystone-quantity": r"increased quantity of waystones found in map",
    "effectiveness": r"^monsters have #% increased effectiveness$",
    "random-mods": r"^map has (?:#|an) additional random modifiers?$",
    "rare-monsters": r"^map has #% increased number of rare monsters$",
    "magic-monsters": r"^map has #% increased magic monsters$",
    "pack-size": r"^#% increased pack size in map$",
    "experience": r"^#% increased experience gain in map$",
    "ritual-rerolls": r"^ritual altars in map allow rerolling favours",
    "ritual-omens": r"^ritual favours in map have #% increased chance to be omens$",
    "ritual-tribute": r"^rerolling favours at ritual altars in map costs",
    "ritual-deferrals": r"^deferring favours at ritual altars in map costs",
    "ritual-more-tribute": r"sacrificed at ritual altars in map grant #% increased tribute",
    "delirium-mirrors": r"fracturing mirrors",
    "delirium-splinters": r"simulacrum splinters found in map$",
    "delirium-bosses": r"more likely to spawn unique bosses$",
    "breach-rares": r"^unstable breaches in map spawn .*rare monsters? when stabilised$",
    "breach-vruun": r"chance to contain vruun",
    "breach-packs": r"^breaches in map have #% increased pack size$",
    "abyss-extra": r"^map contains (?:#|an) additional abyss(?:es)?$",
    "abyss-rares": r"additional rare monsters? (?:are|is) spawned from abysses",
    "abyss-currency": r"desecrated currency from abysses",
    "abyss-pit-rewards": r"^abyss pits in map are twice as likely to have rewards$",
    "overseer-spirits": r"additional azmeri spirits?$",
    "overseer-xp": r"^map bosses grant #% increased experience$",
    "overseer-loot": r"^#% increased quantity of items dropped by map bosses$",
    "expedition-logbooks": r"quantity of expedition logbooks dropped by runic monsters",
    "expedition-markers": r"runic monster markers",
    "expedition-verisium": r"verisium remnant",
    "temple-crystal": r"additional crystal from vaal beacons",
    "temple-chests": r"vaal beacon chests are rare",
}


@lru_cache(maxsize=1)
def _tablet_pool_patterns():
    return tuple(re.compile(pattern, re.I) for pattern in TABLET_POOL_PATTERNS.values())


@lru_cache(maxsize=1)
@lru_cache(maxsize=1)
def _sought_tablet_ids():
    """Trade ids of the tablet modifiers whose tablets the market prices clearly above their plain base."""
    from poe2_tablets import load_tablets, sought_mods
    data = load_tablets()
    return frozenset(ident for mod in sought_mods(data)
                     for ident in (data["mods"][mod]["trade"], *data["mods"][mod].get("alt", ())))


@lru_cache(maxsize=1)
def _farm_tablet_ids():
    """Trade ids of the modifiers the farming strategies ask of a tablet (tablet_mods): buyers search for exactly
    these. Without the Abyssal Depths chance an Abyss tablet read 51 Exalted Orbs instead of 312 (25.12.2026)."""
    from poe2_farming_strategies import load_strategies, tablet_mods
    from poe2_tablets import load_tablets
    data = load_tablets()
    wanted = {mod for entry in load_strategies()["strategies"]
              for _base, _count, mods, _extra in tablet_mods(entry["pillars"].get("tablets", {})) for mod in mods}
    return frozenset(ident for mod in wanted if mod in data["mods"]
                     for ident in (data["mods"][mod]["trade"], *data["mods"][mod].get("alt", ())))


@lru_cache(maxsize=4096)
def theme(english):
    """Theme key of an English modifier or trade text, "other" if no theme fits."""
    return next((key for key, pattern in _THEMES if pattern.search(english or "")), "other")


def interest(category, english):
    """Weight 0 to 3 of a modifier for buyers of the Trade category; 0 without a text, as
    poe2_item_actions.market_row_name gives for a line that lowers what buyers want raised."""
    key = theme(english)
    if not english or key in WORTHLESS:
        return 0
    return MATRIX.get(CLASSES.get(category, ""), {}).get(key, 1)


def key_modifier(category, english, roll=None, ident=None):
    """True for a modifier buyers pay extra for on the Trade category (KEY_MODIFIERS); roll is its first number.

    A tablet's modifier counts by its Trade id when the market prices its tablets as sought after."""
    kind = CLASSES.get(category, "")
    if kind == "tablet":
        return ident in _sought_tablet_ids()
    for pattern, classes, lowest in _KEY_MODIFIERS:
        if pattern.search(english or "") and (classes is None or kind in classes):
            return lowest is None or roll is not None and roll >= lowest
    return False


def desirable(category, english):
    return interest(category, english) >= 3


def tier_quality(tier):
    if type(tier) is int:
        return TIER_QUALITY.get(tier, .25) if tier > 0 else UNRANKED_QUALITY
    return UNRANKED_QUALITY


def every_line(category):
    """True for an item class whose check searches every rolled line (ALL_LINES)."""
    return CLASSES.get(category, "") in ALL_LINES


def preselected(category, rows):
    """Filter ids to check first. rows: (filter id, English text, Trade group, section, tier) of the item.

    Base implicits, enchantments and runes stay unchecked: every item of the base or any socket can have them.
    The best modifier of each main theme goes first, so a second energy shield line does not crowd out life.
    At least one modifier is checked when the item has any explicit one worth something.
    A tablet checks its uses left (implicit), its TOP lines (key_modifier), the ones a farming strategy requires and
    its lines from the atlas pool (TABLET_POOL_PATTERNS), with none of them every rolled line. Prospero's Coin (kind
    "coin", GGG has no category for it) checks its suffix, the notable that makes its price: "6% increased maximum
    Life" beside "+1 to Shade Limit" read 1 Exalted Orb instead of 312 (25.12.2026). Relics, jewels, flasks and charms check every
    line (with a corrupted implicit), waystones none (ALL_LINES, NO_LINES).
    """
    kind = CLASSES.get(category, "")
    rows = tuple(rows)
    if category == "coin":
        rolled = [(ident, section) for ident, _, group, section, _ in rows if group in EXPLICIT_GROUPS]
        return frozenset(ident for ident, section in rolled if section == "Suffix") or frozenset(
            ident for ident, _ in rolled)
    if kind in NO_LINES:
        return frozenset()
    if kind in ALL_LINES:
        return frozenset(ident for ident, _, group, _, tier in rows
                         if group in EXPLICIT_GROUPS or group == "sanctum" or group == "implicit" and tier == "corrupted")
    if kind == "tablet":
        rolled = {ident: english for ident, english, group, _, _ in rows if group in EXPLICIT_GROUPS}
        pooled = {ident for ident, english in rolled.items() if any(pattern.search(english or "")
                                                                      for pattern in _tablet_pool_patterns())}
        # A line marked TOP is always checked, also outside the atlas pool (a player found TOP lines unchecked,
        # 21.12.2026).
        top = {ident for ident in rolled if ident in _sought_tablet_ids() or ident in _farm_tablet_ids()}
        return frozenset((top | pooled or set(rolled)) | {ident for ident, _, group, _, _ in rows if group == "implicit"})
    scored = []
    for ident, english, group, section, tier in rows:
        if not (group in EXPLICIT_GROUPS or group == "implicit" and tier == "corrupted"):
            continue
        weight = interest(category, english)
        if weight:
            scored.append((round(weight * weight * tier_quality(tier), 3), weight, theme(english), ident))
    scored.sort(key=lambda row: (-row[0], -row[1]))
    worth = [row for row in scored if row[0] >= CHECK_SCORE]
    themes, chosen = set(), []
    for row in worth:
        if row[1] == 3 and row[2] not in themes:
            themes.add(row[2])
            chosen.append(row[3])
    chosen += [row[3] for row in worth if row[3] not in chosen]
    if not chosen and scored:
        chosen = [scored[0][3]]
    # Rarity on top of the limit: it is never what another line crowds out (rarity_row).
    return frozenset(chosen[:CHECK_LIMIT]) | {ident for ident, *_ in rows if rarity_row(ident)}
