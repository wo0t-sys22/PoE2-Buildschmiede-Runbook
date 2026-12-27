"""Build values of a Blueprint setup: the website's Rechenkern in Python.

Follows modules/editor/blueprint-calculator.js, blueprint-skills.js, blueprint-grants.js, blueprint-defence.js and
resolveStats() in modules/editor/blueprint.js (plugin 1.0.0-rc.1.18 of 13.12., ruleset
buildschmiede-poe2-0.5-v1) step by step, so a Blueprint shows the same numbers in Runbook and website. Rounding
follows JavaScript's Math.round. tests/blueprint_reference.json holds the website's results for the tests.

Sources of the data: the passive tree of the Runbook (with attribute choices and class variants) and its 1.0
preview tree, the item bases of the Build Import Interface, the affix families of the craft catalogue (tiers and
tags), and the gem level data of the Build Editor (app/poe2_gem_facts.json.gz from tools/import_gem_facts.py).
Items are read by the Runbook's own item parser; imported item text carries final local values, catalogue items
get their local modifiers applied here, as the website's item view does.

A value is "computed" only for the supported case. Every source the rules cannot read appears in result["open"]
and, through its "stats", turns the affected numbers into "partial". Patch 0.5 and patch 1.0 (with the 1.0 tree)
take the full calculation on the same gem and item data, which come from the 1.0 client. Other patches only collect
flat item bonuses.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import re
import unicodedata

GEM_FACTS = Path(__file__).with_name("poe2_gem_facts.json.gz")
RULESET = "buildschmiede-poe2-0.5-v1"
RELEASE = re.compile(r"1\.0(?:$|[.-])")
ATTRIBUTES = ("strength", "dexterity", "intelligence")
RESISTANCES = ("fire", "cold", "lightning", "chaos")
ELEMENTS = RESISTANCES[:3]
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
# The reference game spends a mixed hit on the pools in this damage-type order.
POOL_ORDER = ("physical", "lightning", "cold", "fire", "chaos")
HIT_KEYS = ("ehp", "physicalReduction", *(f"{prefix}-{kind}" for kind in TYPES for prefix in ("taken", "max")),
            "taken-mixed", "max-mixed")
CLASSES = {"Witch": (7, 7, 15), "Sorceress": (7, 7, 15), "Warrior": (15, 7, 7), "Ranger": (7, 15, 7),
           "Huntress": (7, 15, 7), "Mercenary": (11, 11, 7), "Druid": (11, 7, 11), "Monk": (7, 11, 11)}
# The release preview uses attributable inputs and marks inherited rules as reference values.
RELEASE_CLASSES = {"Shadow": (7, 11, 11), "Duelist": (11, 11, 7)}
# Quest rewards: label, stat, amount, act of the quest, operator.
REWARDS = {
    "beira": ("Beira", "cold", 10, 1, "flat"), "freythorn": ("King in the Mists", "spiritTotal", 30, 1, "flat"),
    "candlemass": ("Candlemass", "life", 20, 1, "flat"), "garukhan": ("Sisters of Garukhan", "lightning", 10, 2, "flat"),
    "ignagduk": ("Ignagduk", "spiritTotal", 30, 3, "flat"), "blackjaw": ("Blackjaw", "fire", 10, 3, "flat"),
    "navali": ("Navali", "mana", 5, 4, "inc"),
}
# Quests with a choice: label, act, and per choice the (stat, operator, value) rows.
REWARD_CHOICES = {
    "venom": ("Venom Draught", 3, ((("stunThreshold", "inc", 25),), (("ailmentThreshold", "inc", 30),),
                                   (("manaRegen", "inc", 25),))),
    "shark": ("Tribal Medicine", 4, ((("armour", "inc", 30), ("evasion", "inc", 30), ("energyShield", "inc", 30)),
                                     (("armourShare-fire", "flat", 15), ("armourShare-cold", "flat", 15),
                                      ("armourShare-lightning", "flat", 15), ("evasionAsDeflection", "flat", 12),
                                      ("esStart", "inc", 12)))),
    "tasalio": ("Tasalio", 4, ((("cold", "flat", 5),), (("intelligence", "flat", 5),))),
    "ngamahu": ("Ngamahu", 4, ((("fire", "flat", 5),), (("strength", "flat", 5),))),
    "tawhoa": ("Tawhoa", 4, ((("lightning", "flat", 5),), (("dexterity", "flat", 5),))),
}
NAMES = {
    "maximum life": "life", "maximum mana": "mana", "spirit": "spiritTotal", "strength": "strength",
    "dexterity": "dexterity", "intelligence": "intelligence", "armour": "armour", "evasion rating": "evasion",
    "maximum energy shield": "energyShield", "life regeneration rate": "lifeRegen",
    "mana regeneration rate": "manaRegen", "mana recovery rate": "manaRecovery",
    "energy shield recharge rate": "esRecharge", "energy shield": "energyShield", "cast speed": "castSpeed",
    "spell damage": "spellDamage", "elemental damage": "elementalDamage", "damage": "damage",
    "fire damage": "fireDamage", "chaos damage": "chaosDamage", "maximum runic ward": "ward", "runic ward": "ward",
    "stun threshold": "stunThreshold", "elemental ailment threshold": "ailmentThreshold",
    "movement speed": "movement", "rarity of items found": "rarity", "chance to block": "block",
    "block chance": "block", "deflection rating": "deflection", "maximum block chance": "blockCap",
    "rüstung": "armour", "ausweichwert": "evasion", "energieschild": "energyShield", "runenschutz": "ward",
    "willenskraft": "spiritTotal",
}
LOCAL_STATS = frozenset(("armour", "evasion", "energyShield", "block", "deflection", "ward"))
PROPERTY_NAMES = {
    "runic ward": "ward", "ward": "ward", "runenschutz": "ward", "evasion": "evasion", "armour": "armour",
    "rüstung": "armour",
    "evasion rating": "evasion", "ausweichwert": "evasion", "energy shield": "energyShield",
    "energieschild": "energyShield", "spirit": "spiritTotal", "wille": "spiritTotal", "block chance": "block",
    "blockchance": "block", "deflection rating": "deflection",
}
WORDS = {"feuer": "fire", "kälte": "cold", "blitz": "lightning", "chaos": "chaos", "physisch": "physical",
         "physischer": "physical", "physischen": "physical", "elemental": "elemental", "elementar": "elemental",
         "stärke": "strength", "geschick": "dexterity", "intelligenz": "intelligence"}
CONDITIONS = {"while on full life": "fullLife", "bei vollem leben": "fullLife", "while stationary": "stationary",
              "while on full energy shield": "fullES", "bei vollem energieschild": "fullES",
              "while shapeshifted": "shapeshifted", "während der gestaltwandlung": "shapeshifted",
              "against ignited enemies": "ignited", "against chilled enemies": "chilled",
              "against shocked enemies": "shocked"}
CONDITIONAL = re.compile(r"(.*?) (while (?:on full life|stationary|on full energy shield|shapeshifted)|"
                         r"against (?:ignited|chilled|shocked) enemies|bei vollem (?:leben|energieschild)|"
                         r"während der gestaltwandlung)", re.I)
ENEMY_CONDITIONS = ("ignited", "chilled", "shocked")
DAMAGE_KEYS = ("damage", "spellDamage", "fireDamage", "elementalDamage")
DEFENCE_LINE = re.compile(r"armou?r|rüstung|treffer|damage taken|schaden erlitten|bypass|ward|runic|runenschutz", re.I)
EQUIPPED = re.compile(r"helm|body|gloves|boots|amulet|ring[123]|belt|jewel\d+")
JEWEL = re.compile(r"jewel\d+")
PROPERTY = re.compile(r"([^:]+):\s*(\d+)%?(?: \(augmented\)| \(erhöht\))?", re.I)
# plannerProperties(): the defences a catalogue item computes from its rolls, and rolls still showing a range.
DEFENCE_PROPERTIES = (("energyShield", "Energy Shield"), ("armour", "Armour"), ("evasion", "Evasion(?: Rating)?"))
DEFENCE_INCREASE = re.compile(r"(\d+)% increased ((?:Armour|Evasion(?: Rating)?|Energy Shield|Defences)"
                              r"(?:(?:, |,? and )(?:Armour|Evasion(?: Rating)?|Energy Shield))*)", re.I)
PENDING_ROLL = re.compile(r"\(\d+(?:\.\d+)?[–—-]\d| · [-+\d]")
OPEN_RANGE = re.compile(r"\(\s*[+−-]?\d+(?:[.,]\d+)?\s*[–—-]\s*[+−-]?\d+(?:[.,]\d+)?\s*\)")
EQUIP_LEVEL = re.compile(r"(?:(?:Benötigt|Erfordert|Requires)\s*:?\s*)?(?:Character level|Charakterstufe|LevelReq|"
                         r"Stufe|Level)\s*:?\s*(\d+)", re.I)
ITEM_KINDS = ("implicit", "explicit", "unique", "crafted", "fractured", "desecrated", "enchant")
FLAT_KINDS = ("implicit", "explicit", "fractured", "crafted", "desecrated", "unique")
EXPLICIT_KINDS = ("explicit", "crafted", "fractured", "desecrated")
TEMPORARY = ("lifeFlask", "manaFlask", "charm1", "charm2", "charm3")
DEFENCES = ("armour", "evasion", "energyShield")
# blueprint-skills.js: spells with a damage rule and their cast time and critical strike chance.
SUPPORT_AREA = ("SupportMagnifiedAreaPlayer", "SupportMagnifiedAreaPlayerTwo")
KNOWN_SPELLS = {"FireballPlayer": ("fire", 1.2, 7), "EssenceDrainPlayer": ("chaos", 0.8, 7)}
SKILL_MOD_TAGS = ("caster", "damage", "critical", "gem")
SKILL_MOD_REASON = re.compile(r"damage|schaden|cast speed|zaubertempo|critical|krit|gem level|infusion", re.I)

# resolveStats(): display names, groups, statuses and reasons as the website shows them.
STAT_NAMES = {
    "strength": ("Stärke", "Strength", ""), "dexterity": ("Geschick", "Dexterity", ""),
    "intelligence": ("Intelligenz", "Intelligence", ""), "movement": ("Bewegungstempo", "Movement speed", "%"),
    "rarity": ("Gegenstandsseltenheit", "Item rarity", "%"), "power": ("Energie-Ladungen", "Power charges", ""),
    "frenzy": ("Raserei-Ladungen", "Frenzy charges", ""), "endurance": ("Widerstands-Ladungen", "Endurance charges", ""),
    "life": ("Leben", "Life", ""), "mana": ("Mana", "Mana", ""), "spiritTotal": ("Wille gesamt", "Total Spirit", ""),
    "spiritReserved": ("Wille reserviert", "Reserved Spirit", ""), "spirit": ("Wille frei", "Free Spirit", ""),
    "energyShield": ("Energieschild", "Energy Shield", ""),
    "lifeRegen": ("Lebensregeneration", "Life regeneration", "/s"),
    "manaRegen": ("Manaregeneration", "Mana regeneration", "/s"),
    "esRegen": ("Energieschild-Regeneration", "Energy shield regeneration", "/s"),
    "armour": ("Rüstung", "Armour", ""), "evasion": ("Ausweichwertung", "Evasion rating", ""),
    "evade": ("Ausweichchance", "Evade chance", "%"), "deflection": ("Abwendungswertung", "Deflection rating", ""),
    "deflect": ("Abwendungschance", "Deflection chance", "%"), "block": ("Blockchance", "Block chance", "%"),
    "fire": ("Feuerwiderstand", "Fire Resistance", "%"), "cold": ("Kältewiderstand", "Cold Resistance", "%"),
    "lightning": ("Blitzwiderstand", "Lightning Resistance", "%"),
    "chaos": ("Chaoswiderstand", "Chaos resistance", "%"),
    "powerMax": ("Max. Energie-Ladungen", "Maximum power charges", ""),
    "frenzyMax": ("Max. Raserei-Ladungen", "Maximum frenzy charges", ""),
    "enduranceMax": ("Max. Widerstands-Ladungen", "Maximum endurance charges", ""),
    "esRecharge": ("ES-Aufladung", "ES recharge", "/s"), "esDelay": ("Aufladeverzögerung", "Recharge delay", " s"),
    "ward": ("Runenschutz", "Runic ward", ""),
    "wardRegen": ("Runenschutz-Regeneration", "Runic ward regeneration", "/s"),
    "blockCap": ("Maximale Blockchance", "Maximum block chance", "%"),
    "stunThreshold": ("Betäubungsschwelle", "Stun threshold", ""),
    "ailmentThreshold": ("Beeinträchtigungsschwelle", "Ailment threshold", ""),
    "lifeRecoup": ("Leben durch Recoup", "Life recoup", "%"), "manaRecoup": ("Mana durch Recoup", "Mana recoup", "%"),
    "esRecoup": ("ES durch Recoup", "ES recoup", "%"), "ehp": ("Effektive HP", "Effective HP", ""),
    "physicalReduction": ("Physische Reduktion", "Physical reduction", "%"),
    "dotTaken": ("Erlittener Schaden über Zeit", "Damage over time taken", "/s"),
}
DAMAGE_TYPES = (("physical", "Physisch", "Physical"), ("fire", "Feuer", "Fire"), ("cold", "Kälte", "Cold"),
                ("lightning", "Blitz", "Lightning"), ("chaos", "Chaos", "Chaos"), ("mixed", "Gemischt", "Mixed"))
for _ident, _de, _en in DAMAGE_TYPES:
    STAT_NAMES["taken-" + _ident] = ("Erlittener Schaden · " + _de, "Damage taken · " + _en, "")
    STAT_NAMES["max-" + _ident] = ("Maximaler Treffer · " + _de, "Max hit · " + _en, "")
STAT_GROUPS = (
    ("Ressourcen", "Resources", ("life", "mana", "spiritTotal", "spiritReserved", "spirit", "energyShield")),
    ("Erholung", "Recovery", ("lifeRegen", "manaRegen", "esRegen", "esRecharge", "esDelay", "wardRegen",
                              "lifeRecoup", "manaRecoup", "esRecoup")),
    ("Verteidigung", "Defences", ("armour", "evasion", "evade", "deflection", "deflect", "block", "blockCap",
                                  "ward", "stunThreshold", "ailmentThreshold")),
    ("Widerstände", "Resistances", RESISTANCES),
    ("Attribute & Ladungen", "Attributes & charges", ("strength", "dexterity", "intelligence", "movement", "rarity",
                                                      "power", "frenzy", "endurance", "powerMax", "frenzyMax",
                                                      "enduranceMax")),
    ("Schadensaufnahme", "Damage taken", ("ehp", "physicalReduction", "dotTaken",
                                          *(f"{prefix}-{ident}" for ident, _de, _en in DAMAGE_TYPES
                                            for prefix in ("taken", "max")))),
)
STATUS_LABELS = {"computed": ("Berechnet", "Calculated"), "partial": ("Unvollständig", "Incomplete"),
                 "manual": ("Selbst eingetragen", "Entered by you"), "pending": ("Fehlt noch", "Missing")}
# Why a value is still incomplete, in the player's words: (German, English, Hybrid). What the calculator cannot do and
# IDs stay out (Fabi, 22.12.2026); a source the player can complete says what to enter.
_MISSING = ("Hier fehlen noch Werte.", "Some values are still missing here.", "Hier fehlen noch Werte.")
_DAMAGE = ("Schaden pro Sekunde fehlt noch.", "Damage per second is still missing.", "Damage per Second fehlt noch.")
_NOT_COUNTED = ("Diese Wirkung zählt noch nicht mit.", "This effect is not counted yet.",
                "Diese Wirkung zählt noch nicht mit.")
REASONS = {
    "patch": ("Für diesen Patch fehlen die Werte.", "The values for this patch are missing.",
              "Für diesen Patch fehlen die Werte."),
    "level": ("Trag deine Charakterstufe ein. Bis dahin gilt Stufe 1.",
              "Enter your character level. Until then level 1 counts.",
              "Trag dein Character-Level ein. Bis dahin gilt Level 1."),
    "penalty": ("Der Abzug aus der Kampagne ist noch nicht dabei.", "The campaign penalty is not included yet.",
                "Der Abzug aus der Kampagne ist noch nicht dabei."),
    "local": _MISSING,
    "class": ("Wähl zuerst eine Klasse.", "Choose a class first.", "Wähl zuerst eine Klasse."),
    "unidentified": ("Dieser Gegenstand ist nicht bekannt.", "This item is not known.", "Dieses Item ist nicht bekannt."),
    "planned": ("Ein Wunschmod zählt noch nicht mit.", "A wished modifier does not count yet.",
                "Ein Wunschmod zählt noch nicht mit."),
    "node": ("Dieser Punkt passt nicht zu deiner Klasse.", "This point does not fit your class.",
             "Dieser Punkt passt nicht zu deiner Klasse."),
    "choice": ("Wähl hier noch ein Attribut.", "Choose an attribute here.", "Wähl hier noch ein Attribut."),
    "rune": ("Die Wirkung dieser Rune fehlt noch.", "The effect of this rune is still missing.",
             "Die Wirkung dieser Rune fehlt noch."),
    "gemLevel": ("Für diese Gemmenstufe fehlen noch Werte.", "Values for this gem level are still missing.",
                 "Für dieses Gem-Level fehlen noch Werte."),
    "reservation": ("Wie viel Wille sie reserviert, steht noch nicht fest.", "Its Spirit reservation is not known yet.",
                    "Wie viel Spirit sie reserviert, steht noch nicht fest."),
    "baseItem": ("Diese Basis ist nicht bekannt.", "This item base is not known.", "Diese Base ist nicht bekannt."),
    "temporary": ("Ein Teil der Werte von Fläschchen und Phiolen fehlt noch.",
                  "Some flask and charm values are still missing.", "Ein Teil der Werte von Flasks und Charms fehlt noch."),
    "ring": ("Der dritte Ringplatz ist nicht freigeschaltet.", "The third ring slot is not unlocked.",
             "Der dritte Ring-Slot ist nicht freigeschaltet."),
    "wardPool": ("Runenschutz ist hier noch nicht eingerechnet.", "Runic Ward is not included here yet.",
                 "Runic Ward ist hier noch nicht eingerechnet."),
    "mixedTree": ("Der Baum stammt aus einem anderen Patch und zählt nicht mit.",
                  "The tree is from another patch and does not count.",
                  "Der Tree stammt aus einem anderen Patch und zählt nicht mit."),
    "jewelConflict": ("In dieser Fassung stecken zwei Juwelen. Nur das erste zählt.",
                      "Two jewels sit in this socket. Only the first counts.",
                      "In diesem Socket stecken zwei Jewels. Nur das erste zählt."),
    "jewelSocket": ("Diese Juwelenfassung ist noch nicht freigeschaltet.", "This jewel socket is not allocated yet.",
                    "Dieser Jewel Socket ist noch nicht freigeschaltet."),
    "questEffect": ("Diese Belohnung zählt noch nicht mit.", "This reward is not counted yet.",
                    "Diese Belohnung zählt noch nicht mit."),
    "skillPatch": _DAMAGE,
    "treeCatalogue": ("Der Passivbaum konnte nicht geladen werden.", "The passive tree could not be loaded.",
                      "Der Passive Tree konnte nicht geladen werden."),
    "nodePending": _MISSING,
    "skillGrant": ("Der Gegenstand oder Punkt, der sie gibt, fehlt.", "The item or passive that grants it is missing.",
                   "Das Item oder der Node, der sie gibt, fehlt."),
    "skillGemDeleted": ("Diese Unterstützung gibt es in 1.0 nicht mehr.", "This support no longer exists in 1.0.",
                        "Diesen Support gibt es in 1.0 nicht mehr."),
    "skillUnavailable": ("Diese Fertigkeit gibt es in 1.0 nicht mehr.", "This skill no longer exists in 1.0.",
                         "Diesen Skill gibt es in 1.0 nicht mehr."),
    "artilleryGrant": ("Der passende Punkt der Aszendenz Taktiker fehlt.", "The matching Tactician passive is missing.",
                       "Der passende Node der Ascendancy Tactician fehlt."),
    "artilleryDps": _DAMAGE,
    "snapshotRolls": ("Nur die Basis ist sicher, die Werte können abweichen.",
                      "Only the base is certain, the values may differ.",
                      "Nur die Base ist sicher, die Werte können abweichen."),
    "skillLevel": ("Deine Charakterstufe reicht dafür noch nicht.", "Your character level is too low for it.",
                   "Dein Character-Level reicht dafür noch nicht."),
    "skillLevelUnknown": ("Trag deine Charakterstufe ein.", "Enter your character level.",
                          "Trag dein Character-Level ein."),
    "skillWeapon": ("In diesem Waffenset fehlt die passende Waffe.", "This weapon set lacks the right weapon.",
                    "In diesem Weapon Set fehlt die passende Waffe."),
    "skillQuality": ("Die Qualität zählt noch nicht mit.", "Its quality is not counted yet.",
                     "Die Quality zählt noch nicht mit."),
    "skillSupports": ("Eine Unterstützung zählt noch nicht mit.", "One support is not counted yet.",
                      "Ein Support zählt noch nicht mit."),
    "skillMods": ("Ein Teil der Schadensmods zählt noch nicht mit.", "Some damage modifiers are not counted yet.",
                  "Ein Teil der Damage-Mods zählt noch nicht mit."),
    "enemyResist": ("Trag den Widerstand des Gegners ein.", "Enter the enemy's resistance.",
                    "Trag die Resistance des Gegners ein."),
    "projectileAssumption": _DAMAGE,
    "fireballParts": ("Nur das Projektil zählt, nicht die Explosion.", "Only the projectile counts, not the explosion.",
                      "Nur das Projectile zählt, nicht die Explosion."),
    "curseInRange": _NOT_COUNTED,
    "triggerRule": _DAMAGE,
    "minionDamage": ("Der Schaden der Kreaturen fehlt noch.", "The minions' damage is still missing.",
                     "Der Damage der Minions fehlt noch."),
    "spiritEffect": _NOT_COUNTED,
    "grantedEffect": _NOT_COUNTED,
    "reservationSubtotal": ("Es kann noch mehr Wille reserviert sein.", "More Spirit may be reserved.",
                            "Es kann noch mehr Spirit reserviert sein."),
    "resistForHit": ("Ein Widerstand fehlt noch.", "A resistance is still missing.", "Eine Resistance fehlt noch."),
    "hitConversion": _MISSING,
    "dotShift": ("Umgewandelter Schaden ist hier nicht dabei.", "Converted damage is not included here.",
                 "Umgewandelter Damage ist hier nicht dabei."),
    "wardNotAssumed": ("Dein Runenschutz ist nicht eingerechnet. Du kannst ihn beim Treffer einschalten.",
                       "Your Runic Ward is not included. You can switch it on for the hit.",
                       "Dein Runic Ward ist nicht eingerechnet. Du kannst ihn beim Treffer einschalten."),
    "guardInputs": ("Trag ein, wie viel Wache abfängt.", "Enter how much Guard absorbs.",
                    "Trag ein, wie viel Guard abfängt."),
}


def js_round(value):
    """Math.round: halves go up, also below zero."""
    return math.floor(value + 0.5)


def _tenth(value):
    return js_round(value * 10) / 10


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _integer(value):
    return _number(value) and float(value).is_integer()


def _value(text):
    number = float(text)
    return int(number) if number.is_integer() else number


def _text(value):
    """A number as JavaScript prints it in the trace."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return "undefined" if value is None else str(value)


def _list(value):
    return value if isinstance(value, list) else []


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _clamp(value, low, high):
    return min(high, max(low, value))


def _first_number(lines, pattern):
    """Number(lines.map(line => pattern.exec(line)?.[1]).find(Boolean)): NaN without a match."""
    for line in lines:
        match = re.fullmatch(pattern, str(line), re.I)
        if match and match[1]:
            return float(match[1])
    return math.nan


def _damage_types(word):
    if word in ("elemental", "elementar"):
        return list(ELEMENTS)
    kind = WORDS.get(word, word)
    return [kind] if kind in TYPES else []


def _signed(amount, direction, negative=("reduced", "less")):
    return _value(amount) * (-1 if direction in negative else 1)


def modifiers(text):
    """The calculator stats of one item, node or rune line, as (key, operator, value[, target]) tuples."""
    line = re.sub(r"\s+\((?:implicit|explicit|crafted|fractured|implizit)\)$", "", str(text).strip(),
                  flags=re.I).lower().replace("−", "-")
    rule = re.fullmatch(r"\+?(\d+)% of armour also applies to (elemental|fire|cold|lightning|chaos) damage"
                        r"(?: taken from hits)?", line) or \
        re.fullmatch(r"\+?(\d+)% der rüstung (?:gelten|wirken|werden)(?: auch)? (?:für|auf|gegen) "
                     r"(elementar|feuer|kälte|blitz|chaos)schaden(?: durch treffer)?(?: angewendet)?", line)
    if rule:
        return [("armourShare-" + kind, "flat", _value(rule[1])) for kind in _damage_types(rule[2])]
    if rule := re.fullmatch(r"defend with (\d+)% of armour", line):
        return [("defendArmour", "highest", _value(rule[1]))]
    if rule := re.fullmatch(r"maximum (physical damage reduction|chance to evade) is (\d+)%", line):
        return [("evadeCap" if rule[1] == "chance to evade" else "physicalReductionCap", "override", _value(rule[2]))]
    if rule := re.fullmatch(r"hits against you have (\d+)% reduced critical damage bonus", line):
        return [("critProtection", "flat", _value(rule[1]))]
    if rule := re.fullmatch(r"(\d+)% increased attributes", line):
        return [(key, "inc", _value(rule[1])) for key in ATTRIBUTES]
    if line == "converts all evasion rating to armour":
        return [("evasion", "convert", 100, "armour")]
    # Eldritch Battery converts base and flat Energy Shield before the increases of Energy Shield and Mana.
    if re.fullmatch(r"converts? 100% of maximum energy shield to maximum mana", line) or \
            line == "wandelt 100% des maximalen energieschilds in maximales mana um":
        return [("energyShield", "convert", 100, "mana")]
    if rule := re.fullmatch(r"(\d+)% of maximum life converted to energy shield", line):
        return [("life", "convert", _value(rule[1]), "energyShield")]
    if rule := re.fullmatch(r"(\d+)% increased (armour|energy shield) from equipped body armour", line):
        return [(NAMES[rule[2]], "bodyIncrease", _value(rule[1]))]
    if line == "+1 to maximum energy shield per 8 item armour on equipped helmet":
        return [("energyShield", "helmArmour", 8)]
    if rule := re.fullmatch(r"gain deflection rating equal to (\d+)% of (armour|evasion rating)", line):
        return [("armourAsDeflection" if rule[2] == "armour" else "evasionAsDeflection", "flat", _value(rule[1]))]
    if rule := re.fullmatch(r"gain (\d+)% of evasion rating as extra ailment threshold", line):
        return [("evasionAsThreshold", "flat", _value(rule[1]))]
    rule = re.fullmatch(r"(\d+)% of (physical|elemental|fire|cold|lightning|chaos) damage (?:from hits )?taken as "
                        r"(physical|fire|cold|lightning|chaos) damage", line) or \
        re.fullmatch(r"(\d+)% des (physischen|elementar|feuer|kälte|blitz|chaos)(?:\s*schadens| schadens)"
                     r"(?: durch treffer)? werden als (physischer|feuer|kälte|blitz|chaos)schaden erlitten", line)
    if rule:
        target = _damage_types(rule[3])[0]
        return [(f"takenAs-{kind}-{target}", "flat", _value(rule[1])) for kind in _damage_types(rule[2])]
    rule = re.fullmatch(r"(?:(\d+)% of (?:damage |(elemental|physical|fire|cold|lightning|chaos) damage )|"
                        r"all damage )(?:is )?taken from mana before life", line)
    if rule:
        keys = ["manaBeforeLife-" + kind for kind in _damage_types(rule[2])] if rule[2] else ["manaBeforeLife"]
        return [(key, "flat", _value(rule[1]) if rule[1] else 100) for key in keys]
    rule = re.fullmatch(r"(?:(\d+)% of )?(physical|fire|cold|lightning|chaos) damage(?: taken)? bypass(?:es)? "
                        r"energy shield", line)
    if rule:
        return [("esBypass-" + rule[2], "flat", _value(rule[1] or "100"))]
    if line == "unblocked damage bypasses energy shield":
        return [("esBypass-" + kind, "flat", 100) for kind in TYPES]
    rule = re.fullmatch(r"(?:you )?take (\d+)% (reduced|increased) extra damage from critical hits", line)
    if rule:
        return [("critProtection", "flat", _signed(rule[1], rule[2], ("increased",)))]
    if re.fullmatch(r"(?:you )?take no extra damage from critical hits", line):
        return [("critProtection", "flat", 100)]
    rule = re.fullmatch(r"\+?(\d+)% (?:additional )?physical damage reduction", line)
    if rule:
        return [("physicalFlatReduction", "flat", _value(rule[1]))]
    rule = re.fullmatch(r"(\d+)% (increased|reduced|more|less) (?:(elemental|physical|fire|cold|lightning|chaos) )?"
                        r"damage taken", line)
    if rule:
        op = "more" if rule[2] in ("more", "less") else "inc"
        return [("damageTaken-" + kind, op, _signed(rule[1], rule[2]))
                for kind in (_damage_types(rule[3]) if rule[3] else TYPES)]
    rule = re.fullmatch(r"(\d+)% (faster|slower) start of energy shield recharge", line)
    if rule:
        return [("esStart", "inc", _signed(rule[1], rule[2], ("slower",)))]
    rule = re.fullmatch(r"(\d+)% (increased|reduced|more|less) (?:global )?(armour|evasion(?: rating)?|energy shield|"
                        r"defences)(?:, (evasion(?: rating)?)(?:,? and (energy shield))?| and "
                        r"(evasion(?: rating)?|energy shield))", line)
    if rule:
        op = "more" if rule[2] in ("more", "less") else "inc"
        keys = ["evasion" if part == "evasion" else NAMES.get(part) for part in rule.groups()[2:] if part]
        return [(key, op, _signed(rule[1], rule[2])) for key in keys if key]
    rule = re.fullmatch(r"(\d+)% (increased|reduced|more|less) (?:global )?(defences|defences from equipped shield)",
                        line)
    if rule and rule[3] == "defences":
        op = "more" if rule[2] in ("more", "less") else "inc"
        return [(key, op, _signed(rule[1], rule[2])) for key in DEFENCES]
    m = re.fullmatch(r"(\d+)% of (armour|evasion rating|energy shield) converted to "
                     r"(armour|evasion rating|energy shield)", line)
    if m and m[2] != m[3]:
        return [(NAMES[m[2]], "convert", _value(m[1]), NAMES[m[3]])]
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)%? (?:to |zu |auf )?(?:maximum |maximal(?:em|en|es) )?"
                     r"(feuer|kälte|blitz|chaos)widerstand", line)
    if m:
        return [(WORDS[m[2]] + ("Cap" if "maxim" in line else ""), "flat", _value(m[1]))]
    if m := re.fullmatch(r"([+-]?\d+)% (?:to )?(maximum )?(all elemental|fire|cold|lightning|chaos)"
                         r"(?: and (fire|cold|lightning|chaos))? resistances?", line):
        keys = ELEMENTS if m[3] == "all elemental" else [key for key in (m[3], m[4]) if key]
        return [(key + ("Cap" if m[2] else ""), "flat", _value(m[1])) for key in keys]
    # The Biostatic Ring's implicit; the client writes "to all maximum Resistances".
    if m := re.fullmatch(r"([+-]?\d+)% (?:to all maximum (elemental )?resistances|zu allen maximalen "
                         r"(elementar)?widerständen)", line):
        return [(key + "Cap", "flat", _value(m[1])) for key in (ELEMENTS if m[2] or m[3] else RESISTANCES)]
    if m := re.fullmatch(r"([+-]?\d+)% (?:zu |auf )?alle elementarwiderstände", line):
        return [(key, "flat", _value(m[1])) for key in ELEMENTS]
    if m := re.fullmatch(r"([+-]?\d+) (?:zu )?(?:maximal(?:em|en|es) (leben|mana)|(stärke|geschick|intelligenz|wille))",
                         line):
        key = "life" if m[2] == "leben" else m[2] or WORDS.get(m[3]) or "spiritTotal"
        return [(key, "flat", _value(m[1]))]
    if m := re.fullmatch(r"([+-]?\d+) to (all attributes|strength|dexterity|intelligence)"
                         r"(?: and (strength|dexterity|intelligence))?", line):
        keys = ATTRIBUTES if m[2] == "all attributes" else [key for key in (m[2], m[3]) if key]
        return [(key, "flat", _value(m[1])) for key in keys]
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)%? to (.+)", line)
    if m and m[2] in NAMES:
        return [(NAMES[m[2]], "flat", _value(m[1]))]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)% (increased|reduced|more|less) (?:global )?(.+)", line)
    if m and m[3] in NAMES:
        return [(NAMES[m[3]], "more" if m[2] in ("more", "less") else "inc", _signed(m[1], m[2]))]
    if m := re.fullmatch(r"([+-]?\d+) to maximum (power|frenzy|endurance) charges", line):
        return [(m[2] + "Max", "flat", _value(m[1]))]
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)% of damage taken recouped as (life|mana|energy shield)", line):
        key = {"life": "lifeRecoup", "mana": "manaRecoup", "energy shield": "esRecoup"}[m[2]]
        return [(key, "flat", _value(m[1]))]
    if m := re.fullmatch(r"(?:regenerate )?(\d+(?:\.\d+)?) (life|mana)(?: regeneration)? per second", line):
        return [(m[2] + "Regen", "flat", _value(m[1]))]
    return []


def equipped(slot, weapon_set):
    return bool(EQUIPPED.fullmatch(slot)) or slot in (f"main{weapon_set}", f"off{weapon_set}")


# Data ------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def gem_facts():
    """Gem level data of the Build Editor, or empty tables when the file is missing."""
    try:
        with gzip.open(GEM_FACTS, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return {"skills": {}, "supports": {}, "factLines": [], "supportRules": {"skills": {}}}


def _tree_nodes():
    from poe2_tree_versions import planner_tree, tree_catalogue

    texts = tree_catalogue()["nodes"]
    layout = planner_tree()["nodes"]
    return {str(ident): {**texts.get(ident, {}), **layout.get(ident, {})} for ident in {*texts, *layout}}


@lru_cache(maxsize=1)
def calc_data():
    """The tables of the Rechenkern in the shape of the website's editor data."""
    from poe2_build_items import _gear_data
    from poe2_item_craft import _catalog
    from poe2_tree_versions import planner_tree

    # One tree, the game's: a build that targets 1.0 reads it as well (the website's releaseTree). Class roots and
    # ascendancy roots count as allocated for granted skills.
    planner = planner_tree()
    tree = {"nodes": _tree_nodes(), "classes": planner.get("classes") or {}, "ascRoots": planner.get("ascRoots") or {}}
    gear = _gear_data()
    # The Blueprint planner places granted skills itself (data.blueprintGrants of the website).
    return {"gear": {"bases": gear["bases"], "families": _catalog()["families"], "uniques": gear.get("uniques") or {}},
            "tree": tree, "releaseTree": tree, "gems": gem_facts(), "blueprintGrants": True}


def _template(line):
    """A modifier line without its numbers, so an item line finds the affix tier it rolled from."""
    text = re.sub(r"\(\s*[+-]?\d+(?:\.\d+)?\s*[^\d\s()]+\s*[+-]?\d+(?:\.\d+)?\s*\)", "#", str(line).lower())
    return re.sub(r"[+-]?#", "#", re.sub(r"\d+(?:\.\d+)?", "#", text.replace("−", "-"))).strip()


@lru_cache(maxsize=1)
def _affix_lines():
    """Template → (tier IDs, affix tags) of every family of the gear data."""
    from poe2_build_items import _gear_data
    from poe2_item_craft import _catalog

    families = _catalog()["families"]
    index = {}
    for family, tiers in _gear_data()["tiers"].items():
        tags = _list(families.get(family, {}).get("tags"))
        for tier, lines in tiers.items():
            for line in lines:
                ids, known = index.setdefault(_template(line), (set(), []))
                ids.add(tier)
                known.extend(tag for tag in tags if tag not in known)
    return index


def _affix(group, line, families):
    """Tier and tags of a modifier group. Text without a tier resolves the way the website groups an import."""
    tier = group.get("tier") or group.get("group")
    if tier:
        return str(tier), _list(_mapping(families.get(group.get("group"))).get("tags"))
    if group.get("kind") not in EXPLICIT_KINDS:
        return "", []
    ids, tags = _affix_lines().get(_template(line), ((), []))
    # An armour piece only rolls the local variant of a defence modifier.
    local = sorted(ident for ident in ids if ident.lower().startswith("local"))
    return (local[0] if local else ""), list(tags)


def item_view(item):
    """Properties and modifier groups of a gear record, read like the website's item view.

    Imported item text carries final properties ("final"), so its local modifiers are already applied; a defence the
    text does not name comes from the base (missing_defences()). Catalogue items list the base values;
    planned_defences() adds their local defence modifiers as the website does.
    """
    def quality(properties):
        given = next((value for value in (item.get("armourQuality"), item.get("quality")) if _number(value)), None)
        if given is not None:
            return given
        line = next((line for line in properties if re.match(r"(?:Quality|Qualität):", line, re.I)), "")
        match = re.search(r"\d+", line)
        return int(match[0]) if match else 0

    clipboard = item.get("clipboard")
    if isinstance(clipboard, Mapping):
        groups = [{**group, "lines": [line for line in _list(group.get("lines")) if isinstance(line, str)]}
                  for group in _list(clipboard.get("groups")) if isinstance(group, Mapping)]
        properties = [line for line in _list(clipboard.get("properties")) if isinstance(line, str)]
        return {"properties": properties, "groups": groups, "final": True, "quality": quality(properties),
                "statuses": _list(clipboard.get("statuses"))}
    from poe2_build_items import canonical_base, item_card
    from poe2_item_actions import _english_sections

    raw = isinstance(item.get("sourceText"), str) and item["sourceText"].strip()
    mods = [mod for mod in _list(item.get("mods")) if isinstance(mod, Mapping)]
    written = [mod for mod in mods if any(isinstance(line, str) and line for line in _list(mod.get("lines")))]
    gear = item if raw else {**item, "mods": [mod for mod in mods if mod not in written]}
    card = item_card(gear, "en")
    sections = _english_sections(gear, card, canonical_base(card.base or card.title))
    groups = []
    for kind in ("implicit", "explicit", "crafted", "fractured", "desecrated", "enchant", "mutated", "rune"):
        # "Rune: <name>" only names the socket; its effect lines follow.
        lines = [line for line in sections.get(kind, ()) if not (kind == "rune" and line.startswith("Rune: "))]
        if lines:
            groups.append({"kind": kind, "lines": lines})
    if not raw:
        for mod in written:
            kind = mod.get("kind") if mod.get("kind") in ITEM_KINDS else "explicit"
            groups.append({"kind": kind, "lines": [line for line in mod["lines"] if isinstance(line, str) and line],
                           "tier": mod.get("tier"), "group": mod.get("group"), "tierRank": mod.get("tierRank")})
        # Website setups may name a rune without its effect lines. The rune table of the item's class resolves it.
        choices = None
        for index, entry in enumerate(_list(item.get("socketed"))):
            if not isinstance(entry, str) or entry in ("", "None"):
                continue
            if choices is None:
                from poe2_item_craft import augment_choices

                choices = augment_choices(item)
            effects = [line for line in choices.get(entry) or () if isinstance(line, str)]
            groups.append({"kind": "rune", "lines": effects, "socketIndex": index, "missing": not effects})
    if sections.get("mod"):
        groups.append({"kind": "explicit", "lines": list(sections["mod"]), "planned": True})
    statuses = ["unidentified" for line in sections.get("status", ()) if line.casefold() == "unidentified"]
    properties = list(sections.get("properties", ()))
    return {"properties": properties, "groups": groups, "final": bool(raw), "statuses": statuses,
            "quality": quality(properties)}


def _defence_roll(line, key, term):
    """(flat, increase) a line of the item gives its own armour, evasion or energy shield, else None."""
    if added := re.fullmatch(rf"\+(\d+) to (?:maximum )?{term}" if key == "energyShield" else
                             rf"\+(\d+) to {term}", line, re.I):
        return int(added[1]), 0
    increased = DEFENCE_INCREASE.fullmatch(line)
    if increased and (increased[2].lower() == "defences" or re.search(term, increased[2], re.I)):
        return 0, int(increased[1])
    return None


def _base_defence(base_stats, key, term):
    """The base's line of this defence ("Evasion: 451"), or None."""
    return next((line for line in base_stats if isinstance(line, str) and
                 re.match(r"Evasion(?: Rating)?:" if key == "evasion" else term + ":", line)), None)


def open_defences(base_stats, lines):
    """BSItemImport defensiveProperties() uncertain: the defences of the item a roll without its value counts for.

    Such a roll still shows its range or stands in one line with another. Any other open roll, a base implicit like
    "(30-40)% increased Elemental Ailment Threshold" or life, leaves the item's defences alone.
    """
    pending = [part.strip() for line in lines if PENDING_ROLL.search(line)
               for part in OPEN_RANGE.sub("0", line).split(" · ")]
    return {key for key, term in DEFENCE_PROPERTIES if _base_defence(base_stats, key, term) and
            any(_defence_roll(part, key, term) for part in pending)}


def planned_defences(properties, base_stats, lines, quality):
    """BSItemImport plannerProperties(): armour, evasion and energy shield of a catalogue item with its rolls.

    The website counts flat additions and increases of any tier here, together with quality. Every property of
    the item view is final for the calculation afterwards, so a local increase of another property (block chance
    on a shield, for example) does not change it. A defence with an open roll of its own keeps the base value.
    """
    properties = list(properties)
    pending = open_defences(base_stats, lines)
    for key, term in DEFENCE_PROPERTIES:
        stat = _base_defence(base_stats, key, term)
        raw = re.findall(r"\d+(?:[.,]\d+)?", stat.split(":", 1)[1]) if stat else []
        if len(raw) != 1 or key in pending:
            continue
        flat = percent = 0
        for line in lines:
            added, increased = _defence_roll(line, key, term) or (0, 0)
            flat += added
            percent += increased
        if flat or percent or quality:
            effective = js_round((float(raw[0].replace(",", ".")) + flat) * (1 + percent / 100) * (1 + quality / 100))
            entry = f"{stat.split(':')[0]}: {effective} (augmented)"
            index = next((i for i, line in enumerate(properties) if (match := PROPERTY.fullmatch(line)) and
                          PROPERTY_NAMES.get(match[1].lower()) == key), None)
            if index is None:
                properties.append(entry)
            else:
                properties[index] = entry
    return properties


def missing_defences(properties, base_stats, lines, quality):
    """BSItemImport plannerProperties() needs() and uncertain: (properties, whether they stay open) of an imported item.

    The game names every defence of an item. A text without the line, one a guide wrote by hand for example, gets the
    base's value with the item's local rolls and quality. The defences stay open while one of them stands without such
    a reckoning, at the base's bare value or as the text's only one.
    """
    named = {PROPERTY_NAMES.get(line.split(":")[0].strip().lower()) for line in properties if ":" in line}
    absent = {key: stat for key, term in DEFENCE_PROPERTIES if key not in named and
              (stat := _base_defence(base_stats, key, term))}
    pending = open_defences(list(absent.values()), lines)
    known = [stat for key, stat in absent.items() if key not in pending and len(re.findall(r"\d+", stat)) == 1]
    planned = planned_defences(known, known, lines, quality)
    stated = named & {key for key, _term in DEFENCE_PROPERTIES}
    return [*properties, *planned], bool(absent) and bool(stated or set(planned) & set(known))


def planned_block(properties, base_stats, lines, imported):
    """plannerProperties(): block chance of a shield with its local increases, unless the item text states it."""
    def block(line):
        match = isinstance(line, str) and re.match(r"([^:]+):", line)
        return bool(match) and PROPERTY_NAMES.get(match[1].strip().lower()) == "block"

    stat = next((line for line in base_stats if block(line)), None)
    if not stat or any(block(line) for line in imported):
        return properties
    percent = 0
    for line in lines:
        match = re.fullmatch(r"(\d+)% (increased|reduced) Block Chance", line, re.I)
        if match:
            percent += int(match[1]) * (-1 if match[2].lower() == "reduced" else 1)
    bounds = re.findall(r"\d+(?:[.,]\d+)?", stat.split(":", 1)[1])
    if not percent or not bounds:
        return properties
    entry = f"Block Chance: {js_round(float(bounds[0].replace(',', '.')) * (1 + percent / 100))}% (augmented)"
    properties = list(properties)
    index = next((i for i, line in enumerate(properties) if block(line)), None)
    if index is None:
        properties.append(entry)
    else:
        properties[index] = entry
    return properties


def consumed_lines(base_stats, lines):
    """BSItemImport plannerProperties() localLines: local rolls that already count in a defence property of the item.

    A roll without a local tier still belongs to the item when the item view used it for its armour, evasion or
    energy shield, so the calculation never counts it a second time as a global modifier.
    """
    consumed = {}
    for key, term in DEFENCE_PROPERTIES:
        if not _base_defence(base_stats, key, term):
            continue
        for line in lines:
            if _defence_roll(line, key, term):
                consumed.setdefault(line, set()).add(key)
    return consumed


def equip_level(item, gear, sockets=None):
    """BSItemImport.equipLevel(): the character level an item needs, from base, requirements, affixes and runes."""
    base = _mapping(_mapping(gear.get("bases")).get(item.get("base")))
    families = _mapping(gear.get("families"))
    clipboard = _mapping(item.get("clipboard"))
    lines = _list(clipboard.get("requirements")) if clipboard else \
        [line for line in str(item.get("sourceText") or "").splitlines()]
    imported = [int(match[1]) for line in lines if isinstance(line, str) and (match := EQUIP_LEVEL.match(line.strip()))]
    affixes = []
    for group in _list(clipboard.get("groups")) if clipboard else _list(item.get("mods")):
        if not isinstance(group, Mapping) or group.get("ambiguousLength") or \
                (group.get("kind") or "explicit") not in EXPLICIT_KINDS:
            continue
        tier = _mapping(_mapping(families.get(group.get("group"))).get("tiers")).get(str(group.get("tier")))
        rank = group.get("tierRank")
        if isinstance(tier, list) and len(tier) > 1 and (rank is None or tier[0] == rank) and _number(tier[1]):
            affixes.append(math.floor(tier[1] * 0.8))
    socket_levels = [socket.get("requiredLevel") for socket in (sockets if sockets is not None
                                                                 else _list(item.get("socketed")))
                     if isinstance(socket, Mapping) and _number(socket.get("requiredLevel"))]
    required = base.get("reqLevel")
    return max(0, required if _number(required) else 0, *imported, *affixes, *socket_levels)


# Granted skills ---------------------------------------------------------------------------------------
# blueprint-grants.js: PoE2DB's character progression and the published item-level thresholds.
CHARACTER_THRESHOLDS = (1, 3, 6, 10, 14, 18, 22, 26, 31, 36, 41, 46, 52, 58, 64, 66, 72, 78, 84, 90)
ITEM_THRESHOLDS = (1, 3, 6, 10, 14, 18, 22, 26, 31, 36, 41, 46, 52, 58, 62, 66, 70, 74, 78, 80)
# Client table GrantedSkillSocketNumbers (1.0): support sockets of item and ascendancy skills by skill level.
GRANTED_SOCKETS = ((1, 2), (10, 3), (15, 4), (20, 5))
GRANT_LINE = re.compile(r"(?:Grants Skills?|Gewährt Fertigkeit(?:en)?)\s*:\s*(?:(?:Level|Stufe)\s+"
                        r"(?:(\d+)|\((\d+)\s*[-–—]\s*(\d+)\))\s+)?(.+)", re.I)
STAT_RANGES = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\s*[-—–]\s*([+-]?\d+(?:\.\d+)?)\)")
PARRY = "ParryPlayer"
_skill_names = [None, None]


def _truthy(value):
    """JavaScript truthiness for JSON values: every object and list counts."""
    if isinstance(value, (Mapping, list)):
        return True
    return bool(value) and not (isinstance(value, float) and math.isnan(value))


def _positive(value):
    """Number(value) || null of JavaScript for a level field."""
    if isinstance(value, str):
        try:
            value = float(value.strip() or 0)
        except ValueError:
            return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) and not value:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if value == value and value else None


def _grant_name(name):
    text = unicodedata.normalize("NFKD", str(name or ""))
    return re.sub(r"[^a-z0-9]", "", "".join(char for char in text if not unicodedata.category(char).startswith("M"))
                  .lower())


def _level_at(value, thresholds):
    return sum(1 for required in thresholds if _number(value) and required <= value) or None


def _sockets_at(level):
    """blueprint-grants.js socketsAt(): the support sockets a granted skill has at this level."""
    reach = level if _number(level) and level else 1
    return [2, *(count for start, count in GRANTED_SOCKETS if start <= reach)][-1]


def _socket_levels(thresholds):
    """The character or item level that opens each socket, None for the two sockets every grant has."""
    return [None if index < 2 else thresholds[GRANTED_SOCKETS[index - 1][0] - 1] for index in range(5)]


def _skill_index(skills):
    """Normalised skill names and the default attack of each weapon type, per skill table."""
    if _skill_names[0] is not skills:
        names, weapon = {}, {}
        for ident, skill in skills.items():
            skill = _mapping(skill)
            for name in (skill.get("name"), skill.get("de"), skill.get("legacyName"), skill.get("legacyDe")):
                if name:
                    names[_grant_name(name)] = ident
            if skill.get("weaponGrant"):
                weapon[skill["weaponGrant"]] = ident
        _skill_names[:] = [skills, (names, weapon)]
    return _skill_names[1]


def is_targe(item, gear):
    """A Targe shield grants Parry in 1.0 instead of Raise Shield."""
    base = _mapping(item).get("base")
    return _mapping(_mapping(_mapping(gear).get("bases")).get(base)).get("type") == "Shield" and \
        isinstance(base, str) and bool(re.search(r"\bTarge$", base, re.I))


def _legacy_lines(item):
    """BSItemImport.legacyFields(): the property and modifier lines of item text without a clipboard."""
    raw = [line.strip() for line in re.split(r"\r+\n|[\r\n]", str(item.get("sourceText") or "")) if line.strip()]
    variant = next((line.split(":")[1] for line in raw if re.match(r"Selected Variant:", line, re.I)), "")
    variant = variant.strip() or "1"
    lines = []
    for line in raw:
        if re.match(r"Grants Skill:", line, re.I):
            lines.append(line)
            continue
        tags = re.findall(r"\{([^}]+)\}", line)
        if any(tag.startswith("variant:") and variant not in tag[8:].split(",") for tag in tags):
            continue
        visible = re.sub(r"\{[^}]+\}", "", line).strip()
        fraction = next((tag for tag in tags if re.fullmatch(r"range:(?:0(?:\.\d+)?|1(?:\.0+)?)", tag)), None)
        if fraction:
            share = float(fraction[6:])

            def rolled(match, share=share):
                low, high = match[1], match[2]
                digits = max(len(low.partition(".")[2]), len(high.partition(".")[2]))
                value = js_round((float(low) + (float(high) - float(low)) * share) * 10 ** digits) / 10 ** digits
                return _text(value)

            visible = STAT_RANGES.sub(rolled, visible)
        if visible:
            lines.append(visible)
    return lines


def equipment_lines(item, gear):
    """blueprint-grants.js equipmentLines(): printed item lines, then base implicits and unique stats it omits."""
    base = _mapping(_mapping(gear.get("bases")).get(item.get("base")))
    unique = _mapping(_mapping(gear.get("uniques")).get(item.get("unique")))
    clipboard = item.get("clipboard")
    if _truthy(clipboard):
        clipboard = _mapping(clipboard)
        printed = [*_list(clipboard.get("properties")),
                   *(line for row in _list(clipboard.get("groups")) for line in _list(_mapping(row).get("lines")))]
    else:
        printed = _legacy_lines(item)
    printed = [line for line in printed if isinstance(line, str)]

    def granted(line):
        match = GRANT_LINE.fullmatch(line)
        return _grant_name(match[4]) if match else ""

    displayed = {name for name in map(granted, printed) if name}
    catalogue = [line for line in (*_list(base.get("implicit")), *_list(unique.get("stats")))
                 if isinstance(line, str) and not line.startswith("{") and granted(line) not in displayed]
    return [*printed, *catalogue]


def resolve_grants(build, data, classic=False):
    """blueprint-grants.js resolve(): the skills that the class, allocated nodes and equipped items grant."""
    skills = _mapping(_mapping(data.get("gems")).get("skills"))
    gear = _mapping(data.get("gear"))
    names, weapon = _skill_index(skills)
    char_level = _positive(_mapping(_mapping(build.get("blueprintPlan")).get("calculation")).get("level") or
                           build.get("level"))
    character_level = _level_at(char_level, CHARACTER_THRESHOLDS)
    release = bool(RELEASE.match(_text(build.get("targetPatch") or build.get("treeVersion"))))
    if classic and not release:
        return []
    tree_data = _mapping((data.get("releaseTree") if release else None) or data.get("tree"))
    nodes = _mapping(tree_data.get("nodes"))
    groups = {}
    unset = object()

    def add(ident, grant_name, source, source_key, weapon_set, level, preview, socket_level=unset, reward=None,
            socket_source=None):
        # socket_source: "character" or "item" when the socket count follows that level, None for a fixed level.
        socket_level = level if socket_level is unset else socket_level
        ident = ident or "granted-" + _grant_name(grant_name)
        skill = _mapping(skills.get(ident))
        if release and skill.get("releaseAvailability"):
            return
        top = 20 if release and ident == PARRY else skill.get("maxLevel") or 20
        gem_level = min(level, top) if level else None
        limit = 5 if skill.get("maxSockets") is None else skill["maxSockets"]
        count = min(limit, _sockets_at(socket_level))
        # Without a character or item level the sockets stay open to choose, between two and the skill's maximum.
        unlock = {"source": socket_source, "levels": _socket_levels(
            ITEM_THRESHOLDS if socket_source == "item" else CHARACTER_THRESHOLDS)} if socket_source else None
        key = f"{ident}:{weapon_set}"
        previous = groups.get(key)
        if previous and (previous["grantLevel"] or 0) >= (gem_level or 0):
            return
        groups[key] = {"id": ident, "grantName": grant_name, "source": source, "grantKey": f"{source_key}:{ident}",
                       "grantLevel": gem_level, "level": gem_level or 1, "quality": 0, "enabled": True,
                       "weaponSet": weapon_set, "socketCount": count, "socketLevelOpen": socket_level is None,
                       "socketUnlock": unlock, "preview": preview, "rewardItem": reward}

    def read(lines, source, source_key, weapon_set, item=None):
        for line in lines:
            grant = GRANT_LINE.fullmatch(line) if isinstance(line, str) else None
            if not grant:
                continue
            fixed, low, high, name = grant.groups()
            skill_id = names.get(_grant_name(name)) or \
                names.get(_grant_name(re.sub(r"\s+Minion$", "", name, count=1, flags=re.I)))
            targe = release and skill_id == "ShieldBlockPlayer" and is_targe(item, gear)
            ident = PARRY if targe else skill_id
            if classic and ident != PARRY:
                continue
            item_level = _positive(item.get("level")) if item and item.get("levelConfirmed") is not False else None
            source_level = _level_at(item_level, ITEM_THRESHOLDS) if item else character_level
            limit = _positive(fixed or high)
            level = limit if fixed else source_level
            if high and level:
                level = max(int(low), min(level, limit))
            if item and item.get("unique") and char_level and level:
                level = min(level, character_level or 0)
            preview = bool(_mapping(skills.get(ident)).get("releasePending") or release and ident == PARRY)
            add(ident, (_mapping(skills.get(ident)).get("name") or "Parry") if targe else name, source, source_key,
                weapon_set, level, preview, (source_level or level) if item else source_level, None,
                "item" if item else "character")

    class_name, ascendancy = build.get("className"), build.get("ascendancy")
    class_info = _mapping(_mapping(tree_data.get("classes")).get(class_name))
    asc_root = _mapping(tree_data.get("ascRoots")).get(ascendancy)
    valid_ascendancy = ascendancy in _list(class_info.get("ascendancies"))
    if not classic:
        read(_list(class_info.get("stats")), class_name, f"class:{_text(class_name)}", "both")
    allocated = set()
    tree, options = _mapping(build.get("tree")), _mapping(build.get("treeOptions"))
    for tree_set in ("asc",) if classic else ("main", "asc", "I", "II"):
        idents = list(_list(tree.get(tree_set)))
        if tree_set == "main" and class_info.get("root"):
            idents.insert(0, class_info["root"])
        if tree_set == "asc" and asc_root:
            idents.insert(0, asc_root)
        for ident in idents:
            ident = _text(ident)
            node = nodes.get(ident)
            if not isinstance(node, Mapping) or node.get("asc") and node["asc"] != ascendancy:
                continue
            allocated.add(ident)
            variant = _mapping(node.get("variants")).get(class_name)
            detail = variant if isinstance(variant, Mapping) else node
            choices = _list(node.get("choices"))
            option = next((row for row in choices if isinstance(row, Mapping) and
                           _text(row.get("id")) == _text(options.get(ident))), None)
            grant = _mapping(option if choices else detail).get("skillGrant")
            if release and valid_ascendancy and tree_set == "asc" and node.get("asc") == ascendancy and \
                    _truthy(grant) and isinstance(_mapping(grant).get("id"), str) and skills.get(grant["id"]):
                socket_level = grant.get("level") if grant.get("item") else character_level
                add(grant["id"], _mapping(skills[grant["id"]]).get("name"), grant.get("item") or detail.get("name"),
                    "node:" + ident, "both", grant.get("level"), True, socket_level, grant.get("item"),
                    None if grant.get("item") else "character")
            if not classic:
                read([*_list(detail.get("stats")), *_list(_mapping(option).get("stats"))],
                     _mapping(option).get("name") or detail.get("name"), "node:" + ident,
                     tree_set if tree_set in ("I", "II") else "both")

    for slot, item in _mapping(build.get("gear")).items():
        if not isinstance(item, Mapping) or not item or \
                re.fullmatch(r"jewel\d*", slot, re.I) and _text(item.get("node")) not in allocated:
            continue
        match = re.fullmatch(r"(?:main|off)([12])", slot)
        weapon_set = ("II" if match[1] == "2" else "I") if match else "both"
        source = item.get("unique") or item.get("sourceName") or item.get("base")
        key = f"item:{slot}:{_text(item.get('base'))}:{item.get('unique') or ''}"
        read(equipment_lines(item, gear), source, key, weapon_set, item)
        kind = _mapping(_mapping(gear.get("bases")).get(item.get("base"))).get("type")
        ident = not classic and release and match and isinstance(kind, str) and weapon.get(kind)
        if ident and f"{ident}:{weapon_set}" not in groups:
            level = _level_at(None if item.get("levelConfirmed") is False else _positive(item.get("level")),
                              ITEM_THRESHOLDS)
            add(ident, _mapping(skills.get(ident)).get("name"), source, key, weapon_set, level, True, level, None,
                "item")
    return [row for row in groups.values() if row["weaponSet"] == "both" or f"{row['id']}:both" not in groups]


def manages_skill(ident, skill, classic=False, release=False):
    """blueprint-grants.js managesSkill(): the planner places this skill itself instead of keeping a saved row."""
    skill = _mapping(skill)
    if release and skill.get("releaseAvailability"):
        return False
    if classic:
        return ident == PARRY or bool(skill.get("ascendancyGrant"))
    return bool(skill.get("weaponGrant") or skill.get("cuttable") is False)


def grant_groups(build, data, classic=False):
    """blueprint-grants.js groups(): the saved gem groups with every granted skill in its current form.

    A granted skill keeps its settings (on/off and supports) in blueprintPlan.grantedGems under its grant key. Its
    level always comes from the source. Without a character or item level its saved sockets stay, up to the skill's
    maximum.
    """
    definitions = _mapping(_mapping(data.get("gems")).get("skills"))
    saved = _list(build.get("gems"))
    release = bool(RELEASE.match(str(build.get("targetPatch") or build.get("treeVersion") or "")))
    configs = _mapping(_mapping(build.get("blueprintPlan")).get("grantedGems"))

    def managed(row):
        ident = row.get("id") if isinstance(row, Mapping) else None
        return isinstance(row, Mapping) and manages_skill(
            ident, definitions.get(ident) if isinstance(ident, str) else None, classic, release)

    automatic = []
    for grant in resolve_grants(build, data, classic):
        legacy = next((row for row in saved if managed(row) and row.get("id") == grant["id"] and (
            row.get("weaponSet") == grant["weaponSet"] or row.get("weaponSet") not in ("I", "II"))), None)
        config = configs.get(grant["grantKey"])
        config = _mapping(config if _truthy(config) else legacy)
        stored = _list(config.get("sockets"))
        count = grant["socketCount"]
        if grant.get("socketLevelOpen"):
            top = _mapping(definitions.get(grant["id"])).get("maxSockets")
            count = min(5 if top is None else top, max(count, len(stored)))
        automatic.append({**grant, "groupId": grant["grantKey"], "enabled": config.get("enabled") is not False,
                          "sockets": [stored[index] if index < len(stored) and _truthy(stored[index]) else None
                                      for index in range(count)],
                          "lockedSockets": stored[count:]})
    return [*(row for row in saved if not managed(row)), *automatic]


# Skills ---------------------------------------------------------------------------------------------

def _fact_lines(record, level, lines):
    return [lines[i] for i in _list(_mapping(_mapping(record).get("levelFacts")).get(_text(level)))
            if isinstance(i, int) and 0 <= i < len(lines) and lines[i]]


def read_skills(build, weapon_set, data, result, issue, add):
    """blueprint-skills.js readSkills(): skill info, reservations and their open rules. True if Spirit is known."""
    gems = data.get("gems") or {}
    skills, lines = gems.get("skills") or {}, gems.get("factLines") or []
    support_types = _mapping(_mapping(gems.get("supportRules")).get("skills"))
    weapon = "II" if weapon_set == 2 else "I"
    level, level_known, scenario, patch = result["level"], result["levelKnown"], result["scenario"], result["patch"]
    gear = _mapping(build.get("gear"))
    bases = _mapping(_mapping(data.get("gear")).get("bases"))
    reservations_known = True
    supports_table = _mapping(gems.get("supports"))
    # The Blueprint planner places the skills that items, nodes and the class grant (blueprint-grants.js).
    groups = grant_groups(build, data) if data.get("blueprintGrants") else _list(build.get("gems"))
    for index, group in enumerate(groups):
        if not isinstance(group, Mapping) or group.get("enabled") is False or \
                group.get("weaponSet") in ("I", "II") and group["weaponSet"] != weapon:
            continue
        ident = group.get("id")
        gem = skills.get(ident) if isinstance(ident, str) else None
        # A Bind Spectre gem with a bound monster is that monster's Spectre: it reserves Spirit like the Spectre.
        bound = _mapping(gem).get("spectreSkill")
        spectre = bound if _truthy(group.get("monster")) and isinstance(bound, str) and _truthy(skills.get(bound)) \
            else None
        kind_of = spectre or ident
        types = _list(support_types.get(kind_of)) if isinstance(kind_of, str) else []
        gem_level = group.get("level")
        bonus = group.get("globalLevelBonus")
        effect_level = gem_level + (bonus if _integer(bonus) else 0) if _number(gem_level) else None
        costs = _mapping(_mapping(gem).get("requirementsByLevel")).get(_text(gem_level)) if _number(gem_level) else None
        costs = costs if isinstance(costs, list) else None
        availability = patch == "1.0" and _mapping(gem).get("releaseAvailability")
        facts = _fact_lines(gem, effect_level, lines) if effect_level is not None and not availability else []
        sockets = [socket for socket in _list(group.get("sockets"))
                   if _truthy(socket) and not (isinstance(socket, Mapping) and socket.get("enabled") is False)]

        def removed(socket):
            # Supports deleted in 1.0 drop out of the group.
            name = socket.get("id") if isinstance(socket, Mapping) else None
            name = name if _truthy(name) else socket
            if patch != "1.0" or not isinstance(name, str):
                return False
            record = supports_table.get(name) if _truthy(supports_table.get(name)) else skills.get(name)
            return _mapping(_mapping(record).get("releaseAvailability")).get("state") == "deleted"

        supports = [socket for socket in sockets if not removed(socket)]
        where = f"gem:{index}"
        info = {"id": ident, "groupId": group.get("groupId"), "index": index,
                "name": _mapping(gem).get("name") or group.get("grantName") or ident,
                "level": group.get("grantLevel") if group.get("grantKey") else gem_level,
                "quality": group.get("quality") or 0, "effectLevel": effect_level,
                "requiredLevel": costs[0] if costs else None, "facts": facts, "kind": _mapping(gem).get("kind"),
                "weapon": _mapping(gem).get("weapon"), "supports": supports,
                "minion": "CreatesMinion" in types or "Minion" in _list(_mapping(gem).get("tags")), "notes": []}
        result["skills"].append(info)

        def note(reason, stats=(), info=info, where=where):
            info["notes"].append(reason)
            issue(where, reason, list(stats))

        if len(supports) != len(sockets):
            note("skillGemDeleted")
        if availability:
            info["inactive"] = True
            note("skillUnavailable")
            continue
        reserving = bool(_mapping(gem).get("isSpirit")) or "HasReservation" in types or \
            bool(costs and _number(costs[1]) and costs[1] > 0)
        if group.get("grantKey") and group.get("grantLevel") is None:
            info["inactive"] = True
            if reserving:
                reservations_known = False
            note("gemLevel")
            continue
        if patch in ("0.5", "1.0") and ident == "SupportingFirePlayer":
            if build.get("ascendancy") != "Tactician" or \
                    not any(_text(node) == "1988" for node in _list(_mapping(build.get("tree")).get("asc"))):
                info["inactive"] = True
                note("artilleryGrant")
                continue
            info["minion"] = True
            # PoB-PoE2 0.24.0, Data/Skills/minion.lua: DeathFromAboveDaemonMinion.
            info["artillery"] = {"grantId": "1988", "minionId": "TacticianMinion",
                                 "attackId": "DeathFromAboveDaemonMinion", "volleys": 6, "volleyInterval": 0.75}
            note("artilleryDps")
        if patch == "1.0" and ident == "AlignFatePlayer" and build.get("ascendancy") != "Oracle":
            info["inactive"] = True
            note("skillGrant")
            continue
        if patch not in ("0.5", "1.0"):
            note("skillPatch")
            continue
        if not gem or not facts:
            if reserving or not gem:
                reservations_known = False
                note("gemLevel", ("spiritReserved", "spirit"))
            else:
                note("gemLevel")
            continue
        if level_known and _number(info["requiredLevel"]) and info["requiredLevel"] > level:
            info["inactive"] = True
            note("skillLevel")
            continue
        if gem.get("weapon"):
            held = [str(_mapping(bases.get(_mapping(gear.get(slot)).get("base"))).get("type") or "")
                    for slot in (f"main{weapon_set}", f"off{weapon_set}")]
            names = [name.strip() for name in re.split(r"[,/]|\bor\b", str(gem["weapon"]).lower()) if name.strip()]
            if not any(value.lower() == name or name == "trap" and value == "TrapTool" for name in names for value in held):
                info["inactive"] = True
                note("skillWeapon")
                continue
        quality = info["quality"]
        if _number(quality) and quality > 0 and ident not in ("BlasphemyPlayer", "EssenceDrainPlayer"):
            note("skillQuality")
        if ident == "BlasphemyPlayer":
            info["utility"] = "curseAura"
            rate = _first_number(facts, r"Reserves (\d+) Spirit per socketed Curse")
            curses = [row for row in supports if "Curse" in _list(_mapping(skills.get(
                row.get("id") if isinstance(row, Mapping) else row)).get("tags"))]
            if math.isfinite(rate) and len(curses) == len(supports):
                efficiency = math.floor(_clamp(quality if _number(quality) else 0, 0, 20) / 2)
                info["reservation"] = js_round(rate / (1 + efficiency / 100)) * len(curses)
                if curses:
                    note("curseInRange")
        elif costs and _number(costs[1]) and costs[1] > 0 and not supports and "MultipleReservation" not in types \
                and not group.get("quality"):
            info["reservation"] = costs[1]
        if info["minion"] and costs and _number(costs[1]) and costs[1] > 0:
            info["unitReservation"] = costs[1]
            count = scenario.get("minionCount") if scenario.get("skillGroup") == group.get("groupId") else 0
            if _integer(count) and 0 < count <= 20 and not supports and ident == "SummonSkeletalStormMagesPlayer":
                info["reservation"] = info["unitReservation"] * count
        if reserving:
            if _number(info.get("reservation")):
                add("spiritReserved", "flat", info["reservation"], where, info["name"], ident)
            else:
                reservations_known = False
                note("reservation", ("spiritReserved", "spirit"))
        if info["minion"]:
            chosen = group.get("groupId") == scenario.get("skillGroup") or \
                not scenario.get("skillGroup") and ident == scenario.get("skill")
            info["minionVariant"] = scenario.get("variant") if chosen else ""
            if not info.get("artillery"):
                note("minionDamage")
        elif gem.get("kind") == "meta" and ident != "BlasphemyPlayer":
            note("triggerRule")
        elif gem.get("isSpirit") and ident != "BlasphemyPlayer":
            note("spiritEffect")
        elif ident not in KNOWN_SPELLS and gem.get("cuttable") is False:
            note("grantedEffect")
    return reservations_known


def calculate_damage(result, gems, issue):
    """blueprint-skills.js calculateDamage(): one projectile of a known spell, with its cost, rate and DPS."""
    steps, scenario = result["steps"], result["scenario"]
    lines = gems.get("factLines") or []
    for info in result["skills"]:
        artillery = info.get("artillery")
        if artillery and not info.get("inactive"):
            facts = re.sub(r"\s+", " ", " ".join(info["facts"]))
            strength, dexterity = result["values"].get("strength"), result["values"].get("dexterity")
            if "1% increased Damage per 1 of your Strength" in facts and _number(strength):
                artillery["increasedDamage"] = strength
            if "1% increased Area of Effect per 3 of your Dexterity" in facts and _number(dexterity):
                artillery["increasedArea"] = math.floor(dexterity / 3)
        spell = KNOWN_SPELLS.get(info["id"])
        if not spell or info.get("inactive") or not info["facts"]:
            continue
        where = f"gem:{info['index']}"

        def note(reason, info=info, where=where):
            if reason not in info["notes"]:
                info["notes"].append(reason)
                issue(where, reason, [])

        kind, cast, crit = spell
        facts = info["facts"]
        part = facts.index("Projectile") if "Projectile" in facts else -1
        damage = part >= 0 and part + 1 < len(facts) and \
            re.fullmatch(rf"Deals (\d+) to (\d+) {kind} Damage", facts[part + 1], re.I)
        if not damage:
            note("gemLevel")
            continue
        supports = [socket.get("id") if isinstance(socket, Mapping) else socket for socket in info["supports"]]
        area = len(supports) == 1 and supports[0] in SUPPORT_AREA and \
            "AoE" in _list(_mapping((gems.get("skills") or {}).get(info["id"])).get("tags"))
        supports_known = not supports or area
        if not supports_known:
            note("skillSupports")
        support_facts = _fact_lines((gems.get("supports") or {}).get(supports[0]) if supports else None, 1, lines)
        cost_scale = _first_number(support_facts, r"Cost multiplier: (\d+)%") / 100 if area else 1
        mana = _first_number(facts, r"Mana: (\d+)")
        low, high = int(damage[1]), int(damage[2])
        cost = mana * cost_scale
        projectile = {"type": kind, "low": low, "high": high, "crit": crit, "critMultiplier": 2,
                      "cost": math.floor(cost) if supports_known and math.isfinite(cost) else None}
        info["projectile"] = projectile
        spell_keys = ("damage", "spellDamage", kind + "Damage", *(("elementalDamage",) if kind == "fire" else ()))

        def multiplier(keys):
            rows = [row for key in keys for row in steps.get(key, ())]
            more = 1
            for row in rows:
                if row["op"] == "more":
                    more *= 1 + row["value"] / 100
            return (1 + sum(row["value"] for row in rows if row["op"] == "inc") / 100) * more

        related = any(any(tag in SKILL_MOD_TAGS for tag in _list(entry.get("tags"))) or
                      entry.get("stats") is None and SKILL_MOD_REASON.search(str(entry["reason"]))
                      for entry in result["open"])
        resistance = scenario.get(kind + "Resistance")
        known = _number(resistance)
        enemy = 1 - _clamp(resistance, -200, 90) / 100 if known else 1
        before = (projectile["low"] + projectile["high"]) / 2
        scale = max(0, multiplier(spell_keys))
        rate = max(0, multiplier(("castSpeed",))) / cast
        projectile["rate"] = rate
        projectile["hit"] = before * scale * (1 + crit / 100 * (projectile["critMultiplier"] - 1))
        if known:
            projectile["effectiveHit"] = projectile["hit"] * enemy
        if not result["levelKnown"]:
            note("skillLevelUnknown")
        if not known:
            note("enemyResist")
        if related:
            note("skillMods")
        if not scenario.get("projectileOnce"):
            note("projectileAssumption")
        quality = info["quality"]
        if known and supports_known and not related and \
                (not quality or info["id"] == "EssenceDrainPlayer") and result["levelKnown"] and \
                scenario.get("projectileOnce") is True:
            uptime = scenario.get("uptime")
            share = _clamp(uptime, 0, 100) / 100 if _number(uptime) else 1
            projectile["dps"] = projectile["effectiveHit"] * rate * share
        if info["id"] == "FireballPlayer":
            note("fireballParts")
        dot = _first_number(facts, r"Deals ([\d.]+) Chaos damage per second")
        duration = _first_number(facts, r"Debuff duration is ([\d.]+) seconds")
        if math.isfinite(dot) and math.isfinite(duration):
            info["dot"] = {"base": dot, "duration": duration + _clamp(quality if _number(quality) else 0, 0, 20) * 0.05,
                           "rate": dot * scale * enemy, "afterResistance": known}


# Defence --------------------------------------------------------------------------------------------

def _largest_survivable(survives):
    low, high = 0, 1
    while high < 1e10 and survives(high):
        high *= 2
    if survives(high):
        return None
    while high - low > 1:
        middle = (high + low) // 2
        if survives(middle):
            low = middle
        else:
            high = middle
    return low


def calculate_defence(result, issue):
    """blueprint-defence.js calculate(): damage taken, maximum hits and eHP for each damage type of the scenario."""
    values, steps, scenario, resists = result["values"], result["steps"], result["scenario"], result["resists"]
    armour = values.get("armour") or 0
    shares = {kind: 100 if kind == "physical" else values.get("armourShare-" + kind) or 0 for kind in TYPES}
    shifts = {source: [(target, values.get(f"takenAs-{source}-{target}") or 0) for target in TYPES
                       if target != source and (values.get(f"takenAs-{source}-{target}") or 0) > 0]
              for source in TYPES}

    def total_shift(source):
        return sum(share for _target, share in shifts[source])

    defend = values.get("defendArmour")
    defend = 100 if defend is None else defend
    applied_armour = {kind: armour * shares[kind] / 100 * defend / 100 for kind in TYPES}
    defence = result["defence"] = {"armour": armour, "armourShares": shares, "defendPercent": defend,
                                   "appliedArmour": applied_armour, "profiles": {}, "effects": []}
    for key in ("critProtection", "defendArmour", "physicalReductionCap", "physicalFlatReduction", "manaBeforeLife"):
        defence["effects"].extend(row for row in steps.get(key, ()) if row["op"] != "base")
    for kind in TYPES:
        keys = ["armourShare-" + kind, "damageTaken-" + kind, "manaBeforeLife-" + kind, "esBypass-" + kind,
                *(f"takenAs-{kind}-{target}" for target in TYPES)]
        defence["effects"].extend(row for key in keys for row in steps.get(key, ()) if row["op"] != "base")

    def resists_known(kind):
        entry = resists.get(kind) or {}
        return kind == "physical" or kind == "chaos" and result.get("chaosInoculation") or \
            _number(entry.get("effective")) and not entry.get("beforePenalty")

    extra = scenario.get("incomingCritExtra")
    extra = extra if _number(extra) else 0
    crit_scale = 1 + max(0, extra) / 100 * max(0, 1 - (values.get("critProtection") or 0) / 100)
    defence["crit"] = {"extra": extra, "protection": values.get("critProtection"), "multiplier": crit_scale}

    def parts_for(profile, hit):
        portions = {}
        for source, share in profile:
            incoming = hit * share / 100 * crit_scale
            for target, percent in ((source, 100 - total_shift(source)), *shifts[source]):
                if percent > 0:
                    portions[target] = portions.get(target, 0) + incoming * percent / 100
        parts = []
        for kind in POOL_ORDER:
            raw = portions.get(kind, 0)
            if raw <= 0:
                continue
            resisted = 0 if kind == "physical" else (resists.get(kind) or {}).get("effective") or 0
            applied = applied_armour[kind]
            armour_reduction = 100 * applied / (applied + 10 * raw) if applied > 0 else 0
            flat_reduction = values.get("physicalFlatReduction") or 0 if kind == "physical" else 0
            cap = values.get("physicalReductionCap") if kind == "physical" else 90
            cap = 90 if cap is None else cap
            reduction = _clamp(armour_reduction + flat_reduction, 0, cap)
            immune = kind == "chaos" and result.get("chaosInoculation") is True
            taken_scale = values.get("damageTaken-" + kind)
            multiplier = max(0, 1 if taken_scale is None else taken_scale)
            base = raw * (1 - reduction / 100) * (1 - resisted / 100)
            parts.append({"type": kind, "raw": raw, "armour": applied, "share": shares[kind],
                          "armourReduction": armour_reduction, "flatReduction": flat_reduction,
                          "reductionCap": cap, "reduction": reduction, "resisted": resisted,
                          "takenMultiplier": multiplier, "taken": 0 if immune else base * multiplier,
                          "immune": immune})
        return parts

    guard_percent = scenario.get("guardPercent")
    guard_pool = scenario.get("guardPool")

    def spend(parts):
        # Apply each damage type to the shared pools in the reference game's damage-type order.
        life, mana, shield = values["life"], values["mana"], values["energyShield"]
        ward = values["ward"] if scenario.get("wardFull") is True else 0
        guard = guard_pool if scenario.get("guardActive") is True and _number(guard_pool) and guard_pool > 0 and \
            _number(guard_percent) and guard_percent > 0 else 0
        losses = {"life": 0, "mana": 0, "es": 0, "ward": 0, "guard": 0}
        for part in reversed(parts):
            kind = part["type"]
            guard_spent = min(guard, part["taken"] * _clamp(guard_percent if _number(guard_percent) else 0, 0, 100) / 100)
            guard -= guard_spent
            losses["guard"] += guard_spent
            remaining = part["taken"] - guard_spent
            shield_rate = 2 if kind == "chaos" else 1
            bypass = _clamp(values.get("esBypass-" + kind) or 0, 0, 100) / 100
            shield_spent = min(shield, remaining * (1 - bypass) * shield_rate)
            shield -= shield_spent
            losses["es"] += shield_spent
            remaining -= shield_spent / shield_rate
            mana_share = _clamp((values.get("manaBeforeLife") or 0) + (values.get("manaBeforeLife-" + kind) or 0),
                                0, 100) / 100
            mana_spent = min(mana, remaining * mana_share)
            mana -= mana_spent
            losses["mana"] += mana_spent
            remaining -= mana_spent
            ward_spent = min(ward, max(0, remaining - max(0, life - 1)))
            ward -= ward_spent
            losses["ward"] += ward_spent
            life -= remaining - ward_spent
            losses["life"] += remaining - ward_spent
        return life, losses

    hit = scenario.get("hit") if _number(scenario.get("hit")) and scenario["hit"] > 0 else 0
    profiles = [(kind, ((kind, 100),)) for kind in TYPES]
    first, second, share = scenario.get("damageType"), scenario.get("secondaryType"), scenario.get("secondaryShare")
    if first in TYPES and second in TYPES and second != first and _number(share) and 0 < share < 100:
        profiles.append(("mixed", ((first, 100 - share), (second, share))))
    selected = "mixed" if any(key == "mixed" for key, _profile in profiles) else first
    defence["selected"] = selected
    snapshot_incomplete = any(entry["reason"] == "snapshotRolls" for entry in result["open"])
    pools_known = not snapshot_incomplete and (
        result["levelKnown"] or result.get("chaosInoculation") and not values.get("manaBeforeLife") and
        all(not values.get("manaBeforeLife-" + kind) for kind in TYPES))
    if values.get("ward", 0) > 0 and scenario.get("wardFull") is not True:
        issue("ward", "wardNotAssumed", [])
    if scenario.get("guardActive") and not (_number(guard_pool) and guard_pool > 0 and _number(guard_percent) and
                                            guard_percent > 0):
        issue("scenario", "guardInputs", list(HIT_KEYS))
    for key, profile in profiles:
        received = list(dict.fromkeys(target for kind, _share in profile for target in (
            *((kind,) if total_shift(kind) < 100 else ()), *(target for target, _share in shifts[kind]))))
        missing = [kind for kind in received if not resists_known(kind)]
        entry = defence["profiles"][key] = {"profile": [list(row) for row in profile], "received": received,
                                            "missingResists": missing, "parts": [], "hit": hit}
        over = any(total_shift(kind) > 100 for kind, _share in profile)
        if over or missing:
            reason = "hitConversion" if over else "penalty" if any(
                (resists.get(kind) or {}).get("beforePenalty") for kind in missing) else "resistForHit"
            issue("defence:" + key, reason, ["taken-" + key, "max-" + key, *(("ehp",) if key == selected else ())])
            continue
        sample = parts_for(profile, hit or 1)
        immune = bool(sample) and all(part["immune"] for part in sample)
        parts = sample if hit else []
        entry.update(parts=parts, immune=immune)
        if immune and key == "chaos":
            result["immuneType"] = "chaos"
        if hit:
            damage = entry["taken"] = sum(part["taken"] for part in parts)
            values["taken-" + key] = js_round(damage * 100) / 100
            if key == "physical":
                physical = next((part for part in parts if part["type"] == "physical"), None)
                if physical:
                    values["physicalReduction"] = js_round(physical["reduction"] * 100) / 100
            if pools_known:
                entry["pools"] = spend(parts)[1]
            if key == selected:
                for resource in ("lifeRecoup", "manaRecoup", "esRecoup"):
                    if values.get(resource, 0) > 0:
                        result.setdefault("recoup", {})[resource] = {"amount": damage * values[resource] / 100,
                                                                     "seconds": 8}
        if not pools_known or immune:
            continue
        largest = _largest_survivable(lambda raw, profile=profile: spend(parts_for(profile, raw))[0] > 0)
        if largest is not None:
            values["max-" + key] = largest
            boundary = parts_for(profile, largest)
            life, losses = spend(boundary)
            entry["boundary"] = {"hit": largest, "parts": boundary, "life": life, "losses": losses,
                                 "nextLife": spend(parts_for(profile, largest + 1))[0]}
        if key == selected and entry.get("taken", 0) > 0:
            equivalent = _largest_survivable(lambda raw, parts=parts: spend(
                [{**part, "taken": part["taken"] * raw / hit} for part in parts])[0] > 0)
            if equivalent is not None:
                values["ehp"] = equivalent
    dot, dot_type = scenario.get("dot"), scenario.get("dotType")
    if _number(dot) and dot > 0 and dot_type in TYPES and resists_known(dot_type):
        # Generic damage-taken multipliers apply to both hits and damage over time.
        immune = bool(result.get("chaosInoculation")) and dot_type == "chaos"
        taken_scale = values.get("damageTaken-" + dot_type)
        rate = 0 if immune else dot * (1 - ((resists.get(dot_type) or {}).get("effective") or 0) / 100) * \
            max(0, 1 if taken_scale is None else taken_scale)
        defence["dot"] = {"type": dot_type, "raw": dot, "rate": rate, "immune": immune}
        values["dotTaken"] = js_round(rate * 100) / 100
        if shifts[dot_type]:
            issue("defence:dot", "dotShift", ["dotTaken"])


# Calculation ------------------------------------------------------------------------------------------

def calculate(build, weapon_set=1, data=None, augment_slots=None):
    """blueprint-calculator.js calculate(): values, steps and open sources of one setup and weapon set."""
    data = calc_data() if data is None else data
    gear_data = data.get("gear") or {}
    bases = gear_data.get("bases") or {}
    families = gear_data.get("families") or {}
    gems = data.get("gems") or {}
    requested = build.get("targetPatch") or build.get("treeVersion") or "0.5"
    release = bool(RELEASE.match(str(requested)))
    patch = "1.0" if release else requested
    tree_data = data.get("releaseTree") if release else data.get("tree")
    nodes = _mapping(_mapping(tree_data).get("nodes"))
    plan = _mapping(build.get("blueprintPlan"))
    calc = _mapping(plan.get("calculation"))
    scenario = (calc.get("scenario") or {}) if calc.get("combat") is True else {}
    level = calc.get("level")
    level_known = _integer(level) and 1 <= level <= 100
    weapon = "II" if weapon_set == 2 else "I"
    tree = _mapping(build.get("tree"))
    gear = _mapping(build.get("gear"))
    result = {"patch": patch, "set": weapon_set, "level": level, "levelKnown": level_known, "values": {}, "steps": {},
              "resists": {}, "skills": [], "conversions": [], "inactive": [], "temporary": [], "open": [],
              "bonuses": {"totals": {}, "sources": [], "omitted": 0}, "scenario": scenario}
    values, steps, open_, bonuses = result["values"], result["steps"], result["open"], result["bonuses"]

    def issue(where, reason, stats=None, tags=None):
        entry = {"where": where, "reason": reason}
        if stats is not None:
            entry["stats"] = list(stats)
        if tags is not None:
            entry["tags"] = list(tags)
        open_.append(entry)

    asc_nodes = [str(ident) for ident in _list(tree.get("asc"))]
    active = dict.fromkeys(
        str(ident) for ident in (*_list(tree.get("main")), *_list(tree.get(weapon)), *asc_nodes))
    sockets_in_use, level_blocked = set(), set()

    def label_of(item):
        return item.get("sourceName") or item.get("unique") or item.get("base")

    def equipped_item(slot, item):
        if not item or not equipped(slot, weapon_set):
            return False
        if not isinstance(item, Mapping):
            return not JEWEL.fullmatch(slot)
        if level_known and gear_data and calc.get("previewEquipment") is not True:
            requirement = equip_level(item, gear_data, augment_slots(item) if augment_slots else None)
            if level < requirement:
                level_blocked.add(slot)
                result["inactive"].append({"where": "item:" + slot, "label": label_of(item), "reason": "equipLevel",
                                           "requirement": requirement})
                return False
        if not JEWEL.fullmatch(slot):
            return True
        ident = "" if item.get("node") is None else str(item["node"])
        if not ident or ident not in active or _mapping(nodes.get(ident)).get("kind") != "jewel":
            result["inactive"].append({"where": "item:" + slot, "label": label_of(item), "reason": "jewelSocket"})
            return False
        if ident in sockets_in_use:
            issue("item:" + slot, "jewelConflict")
            return False
        sockets_in_use.add(ident)
        return True

    def skill_build():
        if not level_blocked:
            return build
        return {**build, "gear": {slot: item for slot, item in gear.items() if slot not in level_blocked}}

    if patch != "0.5" and not release:
        issue(patch, "patch")
        # Flat item bonuses stay visible although the patch has no complete character baseline.
        for slot, item in gear.items():
            if not equipped_item(slot, item) or not gear_data or not isinstance(item, Mapping):
                continue
            view = item_view(item)
            if "unidentified" in view["statuses"]:
                continue
            for group in view["groups"]:
                if group.get("ambiguousLength") or group["kind"] not in FLAT_KINDS:
                    continue
                for line in group["lines"]:
                    for key, op, value, *_ in modifiers(line):
                        if op != "flat" or key not in ("life", "fire", "cold", "lightning", "chaos"):
                            continue
                        bonuses["totals"][key] = bonuses["totals"].get(key, 0) + value
                        bonuses["sources"].append({"slot": slot, "item": item.get("sourceName") or item.get("base"),
                                                   "line": line})
        read_skills(skill_build(), weapon_set, data, result, issue, lambda *_args: None)
        return result

    base_stats = (RELEASE_CLASSES.get(build.get("className")) if release else None) or \
        CLASSES.get(build.get("className"))
    if not base_stats:
        issue(build.get("className"), "class")
        return result
    if release and not tree_data:
        issue("tree", "treeCatalogue")

    def add(stat, op, value, where, label=None, mod_id=None, condition=None):
        steps.setdefault(stat, []).append({"stat": stat, "op": op, "value": value, "where": where,
                                           "label": where if label is None else label,
                                           "modId": mod_id or f"{stat}.{op}", "condition": condition})

    def base(key, value, where="base"):
        add(key, "base", value, where)

    for key, amount in zip(ATTRIBUTES, base_stats):
        base(key, amount, build["className"])
    baseline = level if level_known else 1
    base("life", 16 + 12 * baseline, f"16 + 12 × {_text(baseline)}")
    base("mana", 30 + 4 * baseline, f"30 + 4 × {_text(baseline)}")
    if not level_known:
        issue("life / mana", "level", ["life", "mana", "manaRegen", "stunThreshold", "ailmentThreshold",
                                       *(key for key in HIT_KEYS if key == "ehp" or key.startswith("max-"))])
    penalty = calc.get("penalty")
    penalty_known = _integer(penalty) and -60 <= penalty <= 0 and penalty % 10 == 0
    for key in RESISTANCES:
        flat = key == "chaos" or not penalty_known
        base(key, 0 if flat else penalty, "base" if flat else "campaign")
        base(key + "Cap", 75)
    if not penalty_known:
        issue("fire / cold / lightning", "penalty", list(ELEMENTS))
    for key, amount in {"spiritTotal": 0, "spiritReserved": 0, "energyShield": 0, "armour": 0, "evasion": 7,
                        "castSpeed": 0, "spellDamage": 0, "fireDamage": 0, "elementalDamage": 0, "damage": 0,
                        "ward": 0, "lifeRecoup": 0, "manaRecoup": 0, "esRecoup": 0, "deflection": 0, "block": 0,
                        "blockCap": 50, "lifeRegen": 0, "esRegen": 0, "movement": 0, "rarity": 0, "powerMax": 3,
                        "frenzyMax": 3, "enduranceMax": 3, "physicalFlatReduction": 0, "manaBeforeLife": 0,
                        "esStart": 0, "evasionAsDeflection": 0, "critProtection": 0, "defendArmour": 100,
                        "physicalReductionCap": 90, "evadeCap": 95, "armourAsDeflection": 0,
                        "evasionAsThreshold": 0}.items():
        base(key, amount)
    for source in TYPES:
        base("armourShare-" + source, 0)
        base("manaBeforeLife-" + source, 0)
        base("esBypass-" + source, 0)
        base("damageTaken-" + source, 1)
        for target in TYPES:
            if target != source:
                base(f"takenAs-{source}-{target}", 0)
    act = re.fullmatch(r"act(\d+)", str(build.get("phaseSection") or ""))
    phase_act = int(act[1]) if act else 0

    def quest_available(ident, label, quest_act):
        if not phase_act or phase_act >= quest_act:
            return True
        result["inactive"].append({"where": "quest:" + ident, "label": label, "reason": "questAct", "act": quest_act})
        return False

    rewards = calc.get("rewards")
    for ident, (label, key, amount, quest_act, op) in REWARDS.items():
        if isinstance(rewards, list) and ident in rewards and quest_available(ident, label, quest_act):
            add(key, op, amount, "quest:" + ident, label)
    for ident, index in _mapping(calc.get("rewardChoices")).items():
        label, quest_act, choices = REWARD_CHOICES.get(ident, (None, None, ()))
        position = int(index) if _integer(index) or isinstance(index, str) and index.isdigit() else -1
        if not 0 <= position < len(choices):
            issue("quest:" + ident, "questEffect", [])
        elif quest_available(ident, label, quest_act):
            for key, op, value in choices[position]:
                add(key, op, value, "quest:" + ident, label, f"quest.{ident}.{_text(index)}")

    def add_local(table, key, op, value, label):
        table.setdefault(key, []).append({"op": op, "value": value, "label": label})

    def line_mods(line, where, label, tier=None, slot=None, local=None, final=frozenset(), rune=False, tags=(),
                  local_lines=None):
        # Narrow conditions name the beneficiary and never apply an enemy or minion bonus to the player.
        conditional = CONDITIONAL.fullmatch(line)
        condition = conditional and CONDITIONS[conditional[2].lower()]
        text = conditional[1] if conditional else line
        if release and text == "Grants Skill: Raise Shield":
            return
        mods = modifiers(re.sub(r"\bSkill Speed\b", "Cast Speed", text, count=1, flags=re.I) if release else text)
        if not mods:
            scopes = []
            for tag, keys in (("life", ("life", "lifeRegen", "stunThreshold", "ailmentThreshold", *HIT_KEYS)),
                              ("mana", ("mana", "manaRegen", *HIT_KEYS)),
                              ("resistance", (*RESISTANCES, "dotTaken", *HIT_KEYS)),
                              ("energy_shield", ("energyShield", "esRecharge", "esDelay", *HIT_KEYS)),
                              ("evasion", ("evasion", "evade", "deflection", "deflect")),
                              ("armour", ("armour", *HIT_KEYS)),
                              ("attribute", (*ATTRIBUTES, "life", "mana", *HIT_KEYS))):
                if tag in tags:
                    scopes.extend(keys)
            if DEFENCE_LINE.search(line):
                stats = ["armour", "block", "energyShield", "evasion", "ward", "deflection", "dotTaken", *HIT_KEYS]
            else:
                stats = list(dict.fromkeys(scopes)) or None
            issue(where, line, stats, tags)
            return
        if condition and scenario.get(condition) is not True:
            result["inactive"].append({"where": where, "label": f"{label} · {line}", "condition": condition})
            return
        for key, op, value, *target in mods:
            if condition in ENEMY_CONDITIONS and key not in DAMAGE_KEYS:
                issue(where, line, [])
                continue
            if op == "convert":
                result["conversions"].append({"key": key, "target": target[0], "value": value, "where": where,
                                              "label": f"{label} · {line}", "modId": tier or key + ".convert"})
                continue
            item_type = str(_mapping(bases.get(_mapping(gear.get(slot)).get("base"))).get("type") or "") if slot else ""
            local_line = local is not None and key in LOCAL_STATS and not condition and \
                not re.search(r"\bglobal\b", line, re.I) and \
                ("local" in str(tier or "").lower() or key in (local_lines or {}).get(line, ()) or rune or
                 key == "block" and "shield" in item_type.lower())
            if local_line:
                if key not in final:
                    add_local(local, key, op, value, f"{label} · {line}")
                continue
            # Movement and rarity show as bonuses in percentage points.
            operation = "flat" if op == "inc" and key in ("movement", "rarity") else op
            add(key, operation, value, where, f"{label} · {line}", tier or f"{key}.{op}", condition)
            if slot and op == "flat" and not key.endswith("Cap") and key not in ("castSpeed", "spellDamage",
                                                                                  "fireDamage"):
                bonuses["totals"][key] = bonuses["totals"].get(key, 0) + value
        if slot:
            bonuses["sources"].append({"slot": slot, "item": label, "line": line})

    def total(rows, op):
        return sum(row["value"] for row in rows or () if row["op"] == op)

    def combine(rows):
        overrides = [row["value"] for row in rows if row["op"] == "override"]
        if overrides:
            return min(overrides)
        highest = [row["value"] for row in rows if row["op"] == "highest"]
        if highest:
            return max(highest)
        more = 1
        for row in rows:
            if row["op"] == "more":
                more *= 1 + row["value"] / 100
        return ((total(rows, "base") + total(rows, "flat")) * (1 + total(rows, "inc") / 100) +
                total(rows, "slotGain")) * more

    body_base, helmet_armour = {}, 0

    for slot in TEMPORARY:
        item = gear.get(slot)
        if not isinstance(item, Mapping) or not item:
            continue
        record = bases.get(item.get("base"))
        on, where = scenario.get(slot) is True, "item:" + slot
        name = item.get("unique") or item.get("base")
        effect = {"slot": slot, "name": name, "active": on,
                  "lines": [*_list((record or {}).get("stats")), *_list((record or {}).get("implicit"))]}
        result["temporary"].append(effect)
        if not on:
            continue
        if release or not record or item.get("unique") or item.get("mods") or item.get("clipboard") or \
                item.get("sourceText"):
            issue(where, "temporary")
            continue
        for line in _list(record.get("stats")):
            # Duration, charges and named protections describe only the active item, never the permanent pools.
            if modifiers(line):
                line_mods(line, where, name)

    for slot, item in gear.items():
        if not equipped_item(slot, item):
            continue
        where = "item:" + slot
        if slot == "ring3" and not (build.get("ascendancy") == "Ritualist" and "34785" in asc_nodes):
            issue(where, "ring")
            continue
        if not isinstance(item, Mapping):
            issue(where, "unidentified")
            continue
        if item.get("base") not in bases:
            issue(where, "baseItem")
        label = item.get("sourceName") or item.get("unique") or item.get("base") or slot
        if item.get("snapshotRollsOpen") is True:
            issue(where, "snapshotRolls", ["strength", "dexterity", "intelligence", "life", "mana", "armour", "evasion",
                                           "deflection", "deflect", "energyShield", *RESISTANCES, *HIT_KEYS])
        view = item_view(item)
        if "unidentified" in view["statuses"]:
            issue(where, "unidentified")
            continue
        rune_groups = [group for group in view["groups"] if group["kind"] == "rune"]
        sockets = list(augment_slots(item)) if augment_slots else []
        properties = view["properties"]
        base_stats = _list(_mapping(bases.get(item.get("base"))).get("stats"))
        # plannerProperties() reads the local rolls: modifiers without a tier, local tiers and runes.
        rolls = [line for group in view["groups"] if not group.get("planned") and
                 (not group.get("tier") or "local" in str(group["tier"]).lower() or group["kind"] == "rune")
                 for line in group["lines"]]
        if not view["final"]:
            rolls += [line for index, socket in enumerate(sockets) if not socket.get("empty") and
                      not any(group.get("socketIndex") in (index, None) for group in rune_groups)
                      for line in _list(socket.get("effects"))]
        local_lines = consumed_lines(base_stats, rolls)
        properties = planned_block(properties, base_stats, rolls, properties if view["final"] else ())
        if not view["final"]:
            # The item view of a catalogue item counts its rolls, the socketed runes and its quality.
            if open_defences(base_stats, rolls):
                issue(where, "local")
            properties = planned_defences(properties, base_stats, rolls, view["quality"])
        else:
            properties, unsure = missing_defences(properties, base_stats, rolls, view["quality"])
            if unsure and not item.get("unique"):
                issue(where, "local")
        # The item view already resolves local affixes, quality and imported final properties.
        property_keys, local = set(), {}
        armour_slot = not re.match(r"jewel|ring|belt|amulet", slot)
        for line in properties:
            match = PROPERTY.fullmatch(line)
            key = match and PROPERTY_NAMES.get(match[1].lower())
            if key:
                property_keys.add(key)
                add_local(local, key, "base", int(match[2]), line)
            elif any(line.lower().startswith(name + ":") for name in PROPERTY_NAMES):
                issue(where, line)
        for group in view["groups"]:
            if group.get("planned"):
                issue(where, "planned")
                continue
            if group["kind"] == "rune":
                continue
            if group.get("ambiguousLength") or group["kind"] not in ITEM_KINDS:
                issue(where, " · ".join(group["lines"]) or group["kind"])
                continue
            for line in group["lines"]:
                tier, tags = _affix(group, line, families)
                line_mods(line, where, label, tier, slot, local if armour_slot else None, property_keys, False, tags,
                          local_lines)
        # Rune lines of the item text win. A named socket is otherwise resolved by the inventory.
        for index, socket in enumerate(sockets):
            if socket.get("empty") or any(group.get("socketIndex") in (index, None) for group in rune_groups):
                continue
            if not socket.get("effects"):
                issue(where, "rune")
            for line in socket.get("effects") or ():
                line_mods(line, f"rune:{slot}:{index}", socket.get("name") or slot, None, slot, local, property_keys,
                          True)
        for index, group in enumerate(rune_groups):
            socket = group.get("socketIndex")
            if group.get("missing"):
                issue(f"rune:{slot}:{index if socket is None else socket}", "rune")
            for line in group["lines"]:
                line_mods(line, f"rune:{slot}:{index if socket is None else socket}", label, None, slot, local,
                          property_keys, True)
        for key, rows in local.items():
            amount = js_round(combine(rows))
            if slot == "body":
                body_base[key] = amount
            if slot == "helm" and key == "armour":
                helmet_armour = amount
            add(key, "flat", amount, where, f"{label} · {' · '.join(row['label'] for row in rows)} → {amount}",
                f"{where} / {item.get('unique') or item.get('base')} / {key}")

    options = _mapping(build.get("treeOptions"))
    for ident in active:
        node = nodes.get(ident)
        if not node or node.get("asc") and node["asc"] != build.get("ascendancy"):
            issue("node:" + ident, "node")
            continue
        if node.get("kind") in ("root", "class"):
            continue
        status = node.get("previewStatus")
        if release and (status == "placeholder" or status == "published" and not node.get("stats") and
                        not node.get("choices")):
            issue("node:" + ident, "nodePending")
            continue
        choices = _list(node.get("choices"))
        choice = next((row for row in choices if str(row.get("id")) == str(options.get(ident))), None)
        if choices and not choice:
            issue("node:" + ident, "choice")
            continue
        if not release and ident == "56349" and node.get("name") == "Chaos Inoculation" and \
                "Immune to Chaos Damage and Bleeding" in _list(node.get("stats")):
            result["chaosInoculation"] = True
            continue
        record = choice or _mapping(node.get("variants")).get(build.get("className")) or node
        reference = release and status in ("historical", "visual")
        label = str(record.get("name") or ident) + (" · [0.5]" if reference else "")
        source = f"{ident}:{choice.get('id')}" if choice else ident
        for line in _list(record.get("stats")):
            line_mods(line, "node:" + ident, label, source, None, None, frozenset(), False,
                      _list(record.get("tags")))

    reservations_known = read_skills(skill_build(), weapon_set, data, result, issue, add)

    def finish(key, rounding=js_round):
        rows = steps.get(key)
        if rows and any(row["op"] == "base" for row in rows):
            values[key] = rounding(combine(rows))

    for key in ATTRIBUTES:
        finish(key)
    add("life", "flat", 2 * values["strength"], "strength", f"2 × {_text(values['strength'])}")
    add("mana", "flat", 2 * values["intelligence"], "intelligence", f"2 × {_text(values['intelligence'])}")
    for entry in [row for row in steps.get("energyShield", ()) if row["op"] == "helmArmour"]:
        add("energyShield", "flat", math.floor(helmet_armour / entry["value"]), entry["where"],
            f"{entry['label']} · {_text(helmet_armour)} / {_text(entry['value'])}", entry["modId"])
    # A conversion takes the original base of its resource. Converted amounts never chain.
    conversions = result["conversions"]
    source_bases = {entry["key"]: total(steps.get(entry["key"], ()), "base") + total(steps.get(entry["key"], ()), "flat")
                    for entry in conversions}
    converted_body = dict(body_base)
    for entry in conversions:
        key, target = entry["key"], entry["target"]
        if sum(row["value"] for row in conversions if row["key"] == key) > 100:
            issue(entry["where"], entry["label"])
            continue
        amount = source_bases[key] * entry["value"] / 100
        add(key, "flat", -amount, entry["where"], entry["label"], entry["modId"])
        add(target, "flat", amount, entry["where"], entry["label"], entry["modId"])
        body_amount = body_base.get(key, 0) * entry["value"] / 100
        converted_body[key] = converted_body.get(key, 0) - body_amount
        converted_body[target] = converted_body.get(target, 0) + body_amount
    for key in ("armour", "energyShield"):
        for entry in [row for row in steps[key] if row["op"] == "bodyIncrease"]:
            amount = converted_body.get(key, 0)
            add(key, "slotGain", amount * entry["value"] / 100, entry["where"],
                f"{entry['label']} · {_text(amount)} × {_text(entry['value'])}%", entry["modId"])
    for key in list(steps):
        finish(key, (lambda number: number) if key.startswith("damageTaken-") else
               _tenth if key in ("lifeRegen", "esRegen") else js_round)
    for key in ("life", "mana"):
        if _number(values.get(key)):
            values[key] = max(1, values[key])
    calculate_damage(result, gems, issue)

    if _number(values.get("life")):
        stun_base = (total(steps["life"], "base") + total(steps["life"], "flat")) if result.get("chaosInoculation") \
            else values["life"]
        if result.get("chaosInoculation"):
            values["life"] = 1
            add("life", "override", 1, "node:56349", "Chaos Inoculation")
        base("stunThreshold", stun_base, "Life")
        base("ailmentThreshold", math.ceil(values["life"] * 0.5), "ceil(Life × 0.5)")
        for entry in [row for row in steps["evasionAsThreshold"] if row["op"] == "flat"]:
            add("ailmentThreshold", "flat", values["evasion"] * entry["value"] / 100, entry["where"],
                f"{entry['label']} · {_text(values['evasion'])} × {_text(entry['value'])}%", entry["modId"])
        finish("stunThreshold")
        finish("ailmentThreshold")
    for key in RESISTANCES:
        if values.get(key) is None:
            continue
        raw, cap = values[key], min(90, values[key + "Cap"])
        effective = min(cap, max(-200, raw))
        result["resists"][key] = {"raw": raw, "cap": cap, "effective": effective, "excess": max(0, raw - cap),
                                  "beforePenalty": key != "chaos" and not penalty_known}
        values[key] = effective
    result["blockRaw"] = values["block"]
    values["blockCap"] = _clamp(values["blockCap"], 0, 90)
    values["block"] = min(values["blockCap"], max(0, values["block"]))
    for key in ("power", "frenzy", "endurance"):
        count = scenario.get(key)
        count = 0 if count is None else count
        if _integer(count):
            values[key] = min(values[key + "Max"], max(0, count))
    result["reservedSubtotal"] = values["spiritReserved"]
    result["reservationsKnown"] = reservations_known
    result["deficit"] = max(0, values["spiritReserved"] - values["spiritTotal"])
    if reservations_known:
        values["spirit"] = max(0, values["spiritTotal"] - values["spiritReserved"])
    else:
        issue("skills", "reservationSubtotal", ["spiritReserved", "spirit"])
    if _number(values.get("mana")):
        base("manaRegen", values["mana"] * 0.04, "Mana × 0.04")
        finish("manaRegen", _tenth)
    base("esRecharge", values["energyShield"] * 0.125, "ES × 0.125")
    finish("esRecharge", _tenth)
    if values["energyShield"] > 0 and values["esStart"] > -100:
        values["esDelay"] = js_round(400 / (100 + values["esStart"]) * 100) / 100
    if values["ward"] > 0:
        values["wardRegen"] = js_round(values["ward"] * 5) / 100
    # PoB2 scales the rating gained from final character armour and evasion once. Direct deflection and the share of
    # armour that defends a hit stay apart.
    for stat, source in (("armourAsDeflection", "armour"), ("evasionAsDeflection", "evasion")):
        for entry in [row for row in steps[stat] if row["op"] == "flat"]:
            add("deflection", "gain", values[source] * entry["value"] / 100, entry["where"],
                f"{entry['label']} · {_text(values[source])} × {_text(entry['value'])}%", entry["modId"])
    deflection_rows = steps["deflection"]
    deflection_scale = combine([{"op": "base", "value": 1},
                                *(row for row in deflection_rows if row["op"] in ("inc", "more"))])
    deflection_direct = total(deflection_rows, "base") + total(deflection_rows, "flat")
    values["deflection"] = deflection_direct + total(deflection_rows, "gain") * deflection_scale
    if _number(values.get("manaRegen")) and steps.get("manaRecovery"):
        multipliers = [{"op": "base", "value": 1}, *steps["manaRecovery"]]
        values["manaRegen"] = js_round(values["manaRegen"] * max(0, combine(multipliers)) * 10) / 10
        steps["manaRegen"].extend(steps["manaRecovery"])
    accuracy = scenario.get("accuracy")
    if _number(accuracy) and accuracy > 0:
        evasion, deflection = values["evasion"], values["deflection"]
        values["evade"] = min(values["evadeCap"],
                              100 - max(5, js_round(100 * (1 - 0.95 * evasion / (evasion + 4 * accuracy)))))
        values["deflect"] = 0 if deflection == 0 else max(0, min(95, 100 - js_round(
            150 * accuracy / (accuracy + 0.12 * deflection) - 50)))
    calculate_defence(result, issue)

    formulas = {}

    def trace(key, formula):
        if _number(values.get(key)):
            formulas[key] = formula

    trace("spirit", f"max(0, {_text(values['spiritTotal'])} − {_text(values.get('spiritReserved'))})")
    for key in ("power", "frenzy", "endurance"):
        trace(key, f"min({_text(values[key + 'Max'])}, {_text(scenario.get(key) or 0)})")
    trace("esDelay", f"4 s / (1 + {_text(values['esStart'])} / 100)")
    trace("wardRegen", f"{_text(values['ward'])} × 0.05")
    trace("block", f"min({_text(result['blockRaw'])}, {_text(values['blockCap'])}) %")
    trace("evade", f"100 − max(5, round(100 × (1 − 0.95 × {_text(values['evasion'])} / "
                   f"({_text(values['evasion'])} + 4 × {_text(accuracy)}))))")
    trace("deflect", f"0–95% · {_text(values['deflection'])} / {_text(accuracy)} (rating / accuracy)")
    trace("deflection", f"{_text(deflection_direct)} + {_text(total(deflection_rows, 'gain'))} × "
                        f"{_text(deflection_scale)}")
    if formulas:
        result["formulas"] = formulas
    bonuses["omitted"] = sum(1 for entry in open_ if re.match(r"(item|rune):", str(entry["where"])))
    return result


def manual_stats(build, weapon_set):
    """Manual comparison values for this patch and weapon set (blueprintPlan.statsBySet, older stats)."""
    plan = _mapping(build.get("blueprintPlan"))
    patch = build.get("targetPatch") or build.get("treeVersion") or "0.5"
    record = (plan.get("statsBySet") or {}).get(str(weapon_set)) or (plan.get("statsBySet") or {}).get(weapon_set)
    prior = plan.get("stats") if (plan.get("statsWeaponSet") or plan.get("weaponSet") or 1) == weapon_set and \
        plan.get("statsPatch") == patch else None
    values = record.get("values") if isinstance(record, Mapping) and record.get("patch") == patch else prior
    values = values if isinstance(values, Mapping) else {}
    return {key: values[key] for key in STAT_NAMES if _number(values.get(key))}


def resolve_stats(build, weapon_set=1, data=None, augment_slots=None):
    """blueprint.js resolveStats(): the calculation with manual values, display values and a status per stat."""
    result = calculate(build, weapon_set, data, augment_slots)
    result["manual"] = manual = manual_stats(build, weapon_set)
    values = result["values"]
    result["display"] = display = {**manual, **values}
    result["status"] = status = {}
    profiles = _mapping(result.get("defence")).get("profiles") or {}
    for key in STAT_NAMES:
        immunity = key.startswith("taken-") and bool(_mapping(profiles.get(key[6:])).get("immune"))
        # A source names the stats it may change. One without names keeps every value uncertain.
        unresolved = any(entry.get("stats") is None or key in entry["stats"] for entry in result["open"])
        value = values.get(key)
        # A value that a complete conversion took to 0 is known.
        converted = value == 0 and any(
            entry["key"] == key and entry["value"] == 100 and any(
                step["where"] == entry["where"] and step["modId"] == entry["modId"] and step["op"] == "flat" and
                step["value"] <= 0 for step in result["steps"].get(key, ()))
            for entry in result["conversions"])
        if _number(value) and (not unresolved or value != 0 or immunity or converted):
            status[key] = "partial" if unresolved and not immunity else "computed"
        elif _number(manual.get(key)):
            display[key] = manual[key]
            status[key] = "manual"
        else:
            display.pop(key, None)
            status[key] = "pending"
    if result.get("reservationsKnown") is not False and display.get("spirit") is None and \
            _number(manual.get("spiritTotal")) and _number(manual.get("spiritReserved")):
        display["spirit"] = max(0, manual["spiritTotal"] - manual["spiritReserved"])
        status["spirit"] = "partial"
    return result


def reason_text(entry, language="de"):
    """Why one source keeps a value open."""
    texts = REASONS.get(entry.get("reason"))
    if texts:
        return texts[{"de": 0, "en": 1}.get(language, 2)]
    return str(entry.get("reason") or "")
