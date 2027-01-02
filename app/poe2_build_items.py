"""Player-facing item cards shared by the native planner and the small HUD."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import tkinter as tk
from tkinter import font as tkfont

from poe2_build_art import build_icon, endgame_art_ref, item_art_ref
from poe2_game_de import inverted_stat, translate_rolls
from poe2_lexicon import catalogue, german_stat_translations, public_stats, website_bases
from poe2_lexicon_explain import currency_copy
from poe2_website_content import localized_text


RARITIES = {
    "normal": ("Normal", "Normal", "#a9b2bd"), "magic": ("Magisch", "Magic", "#9797ff"),
    "rare": ("Selten", "Rare", "#ffff77"), "unique": ("Einzigartig", "Unique", "#e5a16c"),
    "unknown": ("", "", "#a9b2bd"),
}
SECTIONS = {
    "properties": ("Eigenschaften", "Properties"), "explicit": ("Modifikatoren", "Modifiers"),
    "desecrated": ("Entweiht", "Desecrated"), "implicit": ("Implizit", "Implicit"),
    "enchant": ("Verzauberung", "Enchantment"), "rune": ("Runen", "Runes"),
    "requirements": ("Voraussetzungen", "Requirements"), "status": ("Zustand", "Status"),
    "description": ("Beschreibung", "Description"), "goal": ("Darauf achten", "What to look for"),
    "mod": ("Gewünschter Modifikator", "Target modifier"),
}
PROPERTIES = {
    # "Runic Ward" as the game and Path of Building 2 write it, "Ward" as the catalogue's bases do.
    "Ward": "Runenschutz", "Runic Ward": "Runenschutz",
    "Energy Shield": "Energieschild", "Spirit": "Wille", "Armour": "Rüstung", "Evasion": "Ausweichen",
    "Evasion Rating": "Ausweichwert", "Quality": "Qualität", "Item Level": "Gegenstandsstufe",
    "Charm Slots": "Phiolen-Plätze", "Physical Damage": "Physischer Schaden", "Elemental Damage": "Elementarschaden",
    "Critical Hit Chance": "Kritische Trefferchance", "Attacks per Second": "Angriffe pro Sekunde",
    "Block Chance": "Blockchance", "Fire Damage": "Feuerschaden", "Cold Damage": "Kälteschaden",
    "Lightning Damage": "Blitzschaden", "Chaos Damage": "Chaosschaden", "Duration": "Dauer",
    "Charges Used": "Verbrauchte Füllungen", "Maximum Charges": "Maximale Füllungen", "Rune": "Rune",
    "Movement Speed Penalty": "Abzug auf Bewegungsgeschwindigkeit",
    "Life Recovered": "Wiederhergestelltes Leben", "Mana Recovered": "Wiederhergestelltes Mana",
    # Waystones and the keys of the Trials (client 1.0.0.3, ClientStrings ItemDisplayMap…, ItemDisplaySanctum…).
    "Monster Level": "Monsterstufe", "Area Level": "Gebietsstufe", "Number of Trials": "Anzahl der Prüfungen",
    "Revives Available": "Wiederbelebungen verfügbar", "Waystone Drop Chance": "Chance auf fallen gelassene Wegsteine",
    "Item Rarity": "Gegenstandsseltenheit", "Pack Size": "Monstergruppengröße", "Monster Rarity": "Monsterseltenheit",
    "Monster Effectiveness": "Monster-Schlagkraft", "Magic Monsters": "Magische Monster",
    "Rare Monsters": "Seltene Monster", "Stack Size": "Stapelgröße", "Sacred Water": "Heiliges Wasser",
    "Minor Boons": "Kleine Segen", "Major Boons": "Große Segen", "Minor Afflictions": "Kleine Bürden",
    "Major Afflictions": "Große Bürden", "Pacts": "Pakte",
}
REQUIREMENTS = {
    "LevelReq": ("Stufe", "Level"), "StrReq": ("Stärke", "Strength"),
    "IntReq": ("Intelligenz", "Intelligence"), "DexReq": ("Geschick", "Dexterity"),
    "Requires": ("Erfordert", "Requires"), "Requirement": ("Erfordert", "Requires"),
    "Requirements": ("Erfordert", "Requires"),
}
STATUS = {"Corrupted": "Verderbt", "Mirrored": "Gespiegelt", "Unidentified": "Nicht identifiziert"}
META = {"rarity", "seltenheit", "unique id", "item id", "item class", "league", "source", "prefix", "suffix",
        "crafted", "has alt variant", "variant", "selected variant", "quality catalyst", "catalyst",
        "catalystquality", "quality (attribute modifiers)", "sockets", "socket", "gegenstandsklasse", "sockel", "fassungen",
        "katalysator"}
TAGS = re.compile(r"\{([^{}]*)\}")
RANGE = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\s*[-–—]\s*([+-]?\d+(?:\.\d+)?)\)")
NUMBERS = re.compile(r"[+-]?(?:" + RANGE.pattern + r"|\d+(?:\.\d+)?)")
# The game's detailed copy puts the range behind the roll: "42(27-42)% increased Evasion Rating".
DETAILED_ROLL = re.compile(rf"(\d+(?:\.\d+)?)({RANGE.pattern})")
RARITY_HEADER = re.compile(r"^(?:Rarity|Seltenheit):[ \t]*(\w+)", re.I | re.M)
# When the character cannot use an item, the game puts this note under the rarity and a separator before the name
# (client 1.0, ClientStrings ItemPopupCannotUseItem; Belmund's Bane, 20.12.2026). It is no part of the item.
CANNOT_USE_NOTE = re.compile(r"^[ \t]*(?:You cannot use this item\. Its stats will be ignored|"
                             r"Du kannst diesen Gegenstand nicht benutzen\. Seine Eigenschaften werden ignoriert)"
                             r"\.?[ \t]*(?:\r?\n|\Z)(?:[ \t]*-{4,}[ \t]*(?:\r?\n|\Z))?", re.I | re.M)


def without_item_notes(raw):
    """Copied item text without the game's note that the character cannot use the item."""
    return CANNOT_USE_NOTE.sub("", raw) if raw else raw
RUNE_LINE = re.compile(r"^[ \t]*Rune:[ \t]*([^\r\n]*)", re.I | re.M)
# The German client writes "Fassungen: S S" (client 1.0.1.1, ClientStrings ItemDisplayStringSockets).
SOCKET_LINE = re.compile(r"^[ \t]*(?:Sockets?|Sockel|Fassungen):[ \t]*([^\r\n]*)", re.I | re.M)
# Endgame bases the catalogue does not list (client 1.0.0.3, BaseItemTypes, English and German name): the relics and
# coins of the Trial of the Sekhemas, the Inscribed Ultimatum and a few keys. GGG's Trade lists them all.
ENDGAME_BASES = {
    "Urn Relic": ("Urnen-Relikt", "relic"), "Amphora Relic": ("Amphoren-Relikt", "relic"),
    "Vase Relic": ("Vasen-Relikt", "relic"), "Seal Relic": ("Siegel-Relikt", "relic"),
    "Coffer Relic": ("Truhen-Relikt", "relic"), "Tapestry Relic": ("Tapisserie-Relikt", "relic"),
    "Incense Relic": ("Weihrauch-Relikt", "relic"),
    "Djinn Barya": ("Djinn-Barya", "barya"), "Test of Strength Barya": ("Barya der Prüfung der Stärke", "barya"),
    "Test of Will Barya": ("Barya der Prüfung des Willens", "barya"),
    "Test of Cunning Barya": ("Barya der Prüfung der List", "barya"),
    "Test of Time Barya": ("Barya der Prüfung der Zeit", "barya"),
    "Inscribed Ultimatum": ("Inschrift des Ultimatums", "endgame"),
    # What an Assassin with Prospero's Blade equips (client 1.0.1.1); GGG's Trade lists it among the accessories.
    "Prospero's Coin": ("Prosperos Münze", "coin"),
    "Idol of Estazunti": ("Bildnis des Estazunti", "endgame"),
    "Primary Calamity Fragment": ("Primäres Katastrophenfragment", "endgame"),
    "Secondary Calamity Fragment": ("Sekundäres Katastrophenfragment", "endgame"),
    "Tertiary Calamity Fragment": ("Tertiäres Katastrophenfragment", "endgame"),
    "Ancient Rune of Extraction": ("Uralte Rune der Extraktion", "currency"),
    "Ancient Rune of Blades": ("Uralte Rune der Klingen", "currency"),
    "Ancient Rune of Mechanism": ("Uralte Rune der Mechanismen", "currency"),
}
# The catalogue's names of the client's equipment classes where the two differ.
CLASS_TYPES = {"TowerShield": "Shield", "Targe": "Shield", "CrestShield": "Shield", "Warstaff": "Quarterstaff",
               "UtilityFlask": "Charm", "LifeFlask": "Life Flask", "ManaFlask": "Mana Flask"}
# Equipment bases of the client table GGG's Trade does not list (its item list of 24.12.2026): a search for one fails.
UNTRADED_BASES = frozenset({"Energy Blade", "Golden Bracers", "Golden Greaves", "Golden Plate", "Golden Shield",
                            "Primordial Blade", "Temporal Blade"})
# The variants rune crafting makes of a base; the client names them after it.
RUNE_BASE = re.compile(r"^(?:Runeforged|Runemastered) ")
# Uniques the catalogue does not list yet (client 1.0.1.1, Words): English and German name.
NEW_UNIQUES = {
    "Belmund's Bandolier": "Belmunds Patronengurt", "Reins of the Lord": "Zügel des Fürsten",
    "Seven-League Step": "Sieben-Meilen-Schritt", "Cradle of Blood": "Wiege des Blutes", "Belmund's Bane": "Belmunds Fluch",
    "Makoto": "Makoto", "Penance": "Buße", "The Watcher in the Dark": "Der Wächter in der Dunkelheit",
    "Anoint in Blood": "Mit Blut gesalbt",
}
# Kinds of non-equipment bases a copied item names in English or German; of these, the kinds rolling magic modifiers
# carry the base between prefix and suffix of a magic name ("Abounding Delirium Tablet of Shrines").
ENDGAME_KINDS = frozenset({"tablet", "waystone", "relic", "barya", "coin", "endgame", "currency", "unique base"})
MAGIC_ENDGAME_KINDS = frozenset({"tablet", "waystone", "relic", "coin", "unique base"})


@dataclass(frozen=True)
class ItemCard:
    title: str
    base: str
    rarity: str
    icon: str
    sections: tuple
    rarity_label: str


def rarity_color(rarity):
    return RARITIES.get(rarity, RARITIES["normal"])[2]


@lru_cache(maxsize=1)
def _gear_data():
    with gzip.open(Path(__file__).with_name("poe2_build_import_gear.json.gz"), "rt", encoding="utf-8") as stream:
        return json.load(stream)


def _client_bases():
    """{base: (German name, type)} of all equipment in the client's base table (tools/import_item_filter_bases.py). The
    catalogue may lack some of it, such as the bases of a new patch (tools/import_client_items.py adds them)."""
    from poe2_item_filter import base_data

    types = {row["type"] for row in _gear_data()["bases"].values()}
    return {name: (row[0], kind) for name, row in base_data()[0]["bases"].items()
            if (kind := CLASS_TYPES.get(row[1], row[1])) in types and name not in UNTRADED_BASES}


@lru_cache(maxsize=1)
def _items():
    # Gear data names bases by the website's keys; where 1.0 gave a key's name to another base, the key wins.
    # name10: the 1.0 name of a unique the website keys by its older name (tools/import_poe2db_uniques.py).
    return {**{name: {"name": name, "de": de, "kind": kind} for name, (de, kind) in ENDGAME_BASES.items()},
            **{name: {"name": name, "de": de, "kind": "unique base", "item": {"type": kind}}
               for name, (de, kind) in _client_bases().items()},
            **{name: {"name": name, "de": de, "kind": "unique"} for name, de in NEW_UNIQUES.items()},
            **{key: row for row in catalogue()["items"]
               for key in (row.get("name10"), row["name"], row.get("gameId"), row.get("currencyId")) if key},
            **website_bases()}


@lru_cache(maxsize=1)
def _endgame_names():
    """({casefolded English or German name: base} of tablets, waystones, relics, keys and currency,
    {the same for the bases that roll magic modifiers}); a name two bases share is left out."""
    names, magic = defaultdict(set), defaultdict(set)
    for key, row in _items().items():
        if key != row.get("name") or row.get("kind") not in ENDGAME_KINDS:
            continue
        for label in (row["name"], row.get("de")):
            if label:
                names[label.casefold()].add(key)
                if row["kind"] in MAGIC_ENDGAME_KINDS:
                    magic[label.casefold()].add(key)
    return tuple({label: next(iter(keys)) for label, keys in index.items() if len(keys) == 1}
                 for index in (names, magic))


@lru_cache(maxsize=1)
def _magic_aliases():
    return {**_endgame_names()[1], **_base_aliases()}


def _gear_aliases(names):
    localized = _gear_data()["deNames"]
    matches = defaultdict(set)
    for name in names:
        # name10: the 1.0 name of a base the website still keys by its 0.5 name (tools/import_client_items.py)
        for label in (name, _items().get(name, {}).get("de"), localized.get(name),
                      _gear_data()["bases"].get(name, {}).get("name10"), _items().get(name, {}).get("name10")):
            if label:
                matches[label.casefold()].add(name)
    return matches


@lru_cache(maxsize=1)
def _base_aliases():
    aliases = {label: next(iter(bases)) for label, bases in _gear_aliases(_gear_data()["bases"]).items()
               if len(bases) == 1}
    # The name a card shows leads back to its base as well: "Shrine Sceptre (Purity of Ice)" (_shown_name).
    for key in _granting_bases():
        aliases.setdefault(_shown_name(key, key).casefold(), key)
    return aliases


@lru_cache(maxsize=1)
def _unique_aliases():
    return _gear_aliases(_gear_data()["uniques"].keys() |
                         {row["name"] for row in _items().values() if row.get("kind") == "unique"})


def canonical_base(name):
    """Resolve an unambiguous catalogue name without guessing at custom item names."""
    if not isinstance(name, str):
        return ""
    if name in _gear_data()["bases"]:
        return name
    return _base_aliases().get(name.strip().casefold(), name)


@lru_cache(maxsize=1)
def _game_names():
    bases, names = _gear_data()["bases"], defaultdict(list)
    for key, row in bases.items():
        if row.get("name10"):
            names[row["name10"]].append(key)
    # Where several share the name of another base (Shrine Sceptre), it stays that one's: granted_base tells them apart.
    return {name.casefold(): keys[-1] for name, keys in names.items() if len(keys) == 1 or name not in bases}


GRANTED_SKILL = re.compile(r"^(?:Grants Skills?|Gewährt (?:die )?Fertigkeit(?:en)?):\s*(?:(?:Level|Stufe)\s+[\d(–-]+\)?\s+)?"
                           r"(.+?)(?:\s+\([a-z]+\))?$", re.I)


@lru_cache(maxsize=1)
def _granting_bases():
    """{base: {skill it grants, English and German: base of the same name that grants it}} of the bases the game gives
    one name and different skills, the three Shrine Sceptres."""
    families = defaultdict(list)
    for key, row in _gear_data()["bases"].items():
        for line in row.get("implicit") or ():
            if match := GRANTED_SKILL.match(line):
                families[re.sub(r" \(.*\)$", "", row.get("name10") or key)].append((key, match[1].casefold()))
    german = {row["name"].casefold(): row["de"].casefold() for row in catalogue()["skills"].values() if row.get("de")}
    found = {}
    for rows in families.values():
        if len({skill for _key, skill in rows}) > 1:
            skills = {}
            for key, skill in rows:
                for label in filter(None, (skill, german.get(skill))):
                    skills.setdefault(label, key)
            found.update(dict.fromkeys((key for key, _skill in rows), skills))
    return found


def _shown_name(name, base):
    """The website keys the sceptre with Purity of Ice as "Shrine Sceptre (Purity of Cold)": the skill as the game
    calls it."""
    line = next(iter(_gear_data()["bases"].get(base, {}).get("implicit") or ()), "")
    if " (" in name and base in _granting_bases() and (match := GRANTED_SKILL.match(line)):
        return re.sub(r" \(.*\)$", f" ({match[1]})", name)
    return name


def granted_base(base, lines):
    """The base of the copied item among those of its name, by the skill its text says it grants (Fabi, 26.12.2026: a
    Purity of Fire sceptre was shown as the one with Purity of Ice)."""
    if skills := _granting_bases().get(base):
        for line in lines:
            if (match := GRANTED_SKILL.match(line.strip())) and match[1].casefold() in skills:
                return skills[match[1].casefold()]
    return base


# Words the game puts around a base name (ClientStrings ExceptionalItem and QualityItem, 1.0): "Exceptional
# Warmonger Bow", German "Außergewöhnlicher/-e/-es …" by the base's gender; "Superior …", German "… (hochwertig)".
BASE_DECORATIONS = (re.compile(r"^(?:Exceptional|Außergewöhnlich(?:e|er|es|en|em)?)\s+", re.I),
                    re.compile(r"^(?:Superior|Hochwertig(?:e|en|er|es|em)?)\s+", re.I),
                    re.compile(r"\s+\(hochwertig\)$", re.I))


def game_base(name):
    """Resolve a base name as the 1.0 game writes it (item copied in game).

    A few bases swapped names in 1.0 (Clay Trap and Clamping Trap, Greatbow and Double Limb Bow, ...); the website
    keys still carry the 0.5 meaning, so a game name looks up the 1.0 name first. Exceptional and Superior items carry
    a word around the base (Fabi, 17.12.2026: "Exceptional Warmonger Bow" was not recognised); it falls away when the
    rest is a known base."""
    if isinstance(name, str) and (key := _game_names().get(name.strip().casefold())):
        return key
    base = canonical_base(name)
    if not isinstance(name, str) or base in _gear_data()["bases"]:
        return base
    plain, before = name.strip(), None
    while plain != before:
        before = plain
        for pattern in BASE_DECORATIONS:
            plain = pattern.sub("", plain, count=1)
    if plain != name.strip():
        if (key := _game_names().get(plain.casefold())) or (key := canonical_base(plain)) in _gear_data()["bases"]:
            return key
        if (key := _endgame_names()[0].get(plain.casefold())) and _items()[key]["kind"] == "unique base":
            return key
    return base


def _canonical_unique(name, base):
    uniques = _gear_data()["uniques"]
    if not name or name in uniques or _items().get(name, {}).get("kind") == "unique":
        return name
    candidates = _unique_aliases().get(name.strip().casefold(), ())
    if not candidates:
        return name
    if len(candidates) == 1:
        return next(iter(candidates))
    base = canonical_base(base)
    # A runeforged or runemastered unique goes by its plain base there.
    bases = (base, RUNE_BASE.sub("", base))
    matching = [candidate for candidate in candidates
                if (uniques.get(candidate, {}).get("base") or _items().get(candidate, {}).get("base")) in bases]
    return matching[0] if len(matching) == 1 else name


@lru_cache(maxsize=1)
def _shared_names():
    return {label: bases for label, bases in _gear_aliases(_gear_data()["bases"]).items() if len(bases) > 1}


ITEM_CLASS_LINE = re.compile(r"^(?:Item Class|Gegenstandsklasse):\s*(.+)$", re.I)
# The client's word is "Erfordert: " (ClientStrings ItemRequirementsLabel).
NEEDED_LEVEL = re.compile(r"^(?:(?:Requires|Erfordert|Benötigt):?\s+)?(?:Level|Stufe):?\s+(\d+)", re.I)
OWN_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I)


def _found(pattern, lines):
    return next((match[1].strip() for line in lines if (match := pattern.match(line.strip()))), "")


def _of_class(bases, lines):
    """Those of the bases that belong to the copied item's class, all of them where none does."""
    from poe2_item_filter import base_info, class_name, german_class

    kind, rows = _found(ITEM_CLASS_LINE, lines).casefold(), _gear_data()["bases"]
    classes = {base: class_name(info[1]) for base in bases
               if (info := base_info(rows.get(base, {}).get("name10") or base))}
    return [base for base in bases if kind and base in classes
            and kind in (classes[base].casefold(), german_class(classes[base]).casefold())] or list(bases)


# The damage and defences a base prints on the item, by their names in the catalogue.
PRINTED_VALUES = {"Physical Damage": "Physischer Schaden", "Armour": "Rüstung", "Evasion": "Ausweichwert",
                  "Energy Shield": "Energieschild"}
PRINTED_VALUE = re.compile(r"^([^:]+?)(?: Rating)?:\s*(\d+(?:\.\d+)?)(?:\s*[-–]\s*(\d+(?:\.\d+)?))?\s*(\(augmented\))?$", re.I)


def _printed_values(lines):
    """{(name, place): (number, raised)} of the values a card or a catalogue entry prints."""
    found, names = {}, {word.casefold(): key for key, german in PRINTED_VALUES.items() for word in (key, german)}
    for match in filter(None, (PRINTED_VALUE.match(line.strip()) for line in lines)):
        if key := names.get(match[1].casefold()):
            for place, number in enumerate(filter(None, match.group(2, 3))):
                found.setdefault((key, place), (float(number), bool(match[4])))
    return found


def _of_values(bases, lines):
    """Those of the bases that can have the values the item prints, all of them where none can: a value no modifier
    raised is the base's own, a raised one is not below it."""
    printed, rows = _printed_values(lines), _gear_data()["bases"]

    def fits(base):
        own = _printed_values(rows[base].get("stats") or ())
        pairs = [(number, *printed[key]) for key, (number, _raised) in own.items() if key in printed]
        return bool(pairs) and all(abs(number - shown) < 1 or raised and shown > number for number, shown, raised in pairs)

    return [base for base in bases if fits(base)] or list(bases)


def shared_base(name, lines):
    """The base behind a name several bases share, "" for any other name: the German client calls both the Twin and the
    Gemini Crossbow "Zwillingsarmbrust". Of those of the copied item's class whose damage and defences it prints it is
    the highest one the level it asks for allows, without that line its item level. A modifier may ask for more than
    the base; where the values are raised as well, the price then is that of the higher base."""
    plain = name.strip()
    for pattern in BASE_DECORATIONS:
        plain = pattern.sub("", plain, count=1)
    bases = _shared_names().get(plain.casefold())
    if not bases:
        return ""
    bases, rows = _of_values(_of_class(bases, lines), lines), _gear_data()["bases"]
    level = int(_found(NEEDED_LEVEL, lines) or _found(OWN_LEVEL, lines) or 100)
    needed = {base: rows[base].get("reqLevel") or 0 for base in bases}
    fitting = [base for base in bases if needed[base] <= level] or [min(bases, key=needed.get)]
    return max(fitting, key=lambda base: (needed[base], "(" not in base, base))


def copied_item_base(name, rarity, lines=()):
    """The base of an item copied in the game, by its name and, where bases share it, by the item's lines."""
    base = _named_base(name, rarity, lines)
    return base if rarity in ("unique", "relic") else granted_base(base, lines)


def _named_base(name, rarity, lines):
    """Resolve base names from the decorated titles used by the game clipboard. lines: the item's, which tell the bases
    of one name apart (shared_base).

    The game and Path of Building write 1.0 names; where 1.0 gave a base the name another base had in 0.5 (Arcane
    Raiment and Enlightened Robe swapped), the 1.0 name wins."""
    base = game_base(name)
    if base in _gear_data()["bases"] or base in _items():
        return base
    if lines and isinstance(name, str) and (key := shared_base(name, lines)):
        return key
    if isinstance(name, str) and (key := _endgame_names()[0].get(name.strip().casefold())):
        # A tablet, waystone, relic, key or currency named in German ("Delirium-Tafel", "Riss-Stein").
        return key
    if rarity == "normal":
        plain = re.sub(r"^(?:Superior|Hochwertig(?:e|en|er|es|em)?)\s+", "", name, flags=re.I)
        return canonical_base(plain)
    if rarity != "magic":
        return base
    words = name.casefold().split()
    aliases = {**_magic_aliases(), **_game_names()}  # a name 1.0 gave to another base is that one's
    longest = max((label.count(" ") + 1 for label in aliases), default=0)
    for size in range(min(len(words) - 1, longest), 0, -1):
        labels = [" ".join(words[start:start + size]) for start in range(len(words) - size + 1)]
        matches = {aliases[label] for label in labels if label in aliases} or \
            {key for label in labels if lines and (key := shared_base(label, lines))}
        if len(matches) > 1:  # "Sapphire Kopis": the affix word is a jewel's name as well
            matches = set(_of_class(matches, lines))
        if matches:
            return matches.pop() if len(matches) == 1 else base
    return base


def _str(value):
    return value if isinstance(value, str) else ""


def _array(value):
    return value if isinstance(value, (tuple, list)) else ()


def imported_runes(gear):
    """Reserve positions represented by original item text, including unidentified runes."""
    raw = _str(gear.get("sourceText"))
    names = [name.strip() for name in RUNE_LINE.findall(raw)]
    if not names and ("{rune}" in raw or re.search(r" \(rune\)[ \t]*\r?$", raw, re.M | re.I)):
        sockets = SOCKET_LINE.search(raw)
        return ("?",) * max(1, len(re.findall(r"[A-Za-z]", sockets[1])) if sockets else 0)
    return tuple(name if name.casefold() != "none" else "" for name in names)


def _socketed_lines(gear, imported=()):
    for index, rune in enumerate(_array(gear.get("socketed"))):
        if index < len(imported) and imported[index]:
            continue
        if isinstance(rune, Mapping) and (name := _str(rune.get("name"))) and name != "None":
            yield f"Rune: {name}"
            # The planner indents the second line of a sentence.
            yield from (effect.strip() for effect in _array(rune.get("effects")) if isinstance(effect, str))


def item_rarity(gear, record=None):
    raw = _str(gear.get("sourceText"))
    header = RARITY_HEADER.search(raw)
    declared = header[1] if header else _str(gear.get("rarity"))
    for key, (de, en, _) in RARITIES.items():
        if declared and declared.casefold() in (de.casefold(), en.casefold()):
            return key
    if gear.get("unique") or (record or {}).get("kind") == "unique":
        return "unique"
    if gear.get("mods"):
        base = _gear_data()["bases"].get(canonical_base(gear.get("base")), {})
        return "magic" if base.get("rarity") == "magic" else "rare"
    return "unknown" if raw else "normal"


# What stands before the modifiers of a Time-Lost Jewel.
RADIUS_GRANTS = {"Small Passive Skills in Radius also grant ": "Kleine Passive Fertigkeiten im Radius gewähren auch ",
                 "Notable Passive Skills in Radius also grant ": "Bedeutende Passive Fertigkeiten im Radius gewähren auch "}


def _rolled(lines, rolls):
    values = iter(_array(rolls))

    def replace(match):
        value = next(values, None)
        return str(value) if type(value) in (int, float) else match[0]

    return [_worded(RANGE.sub(replace, line)) for line in lines if isinstance(line, str)]


def _worded(line):
    if not re.search(r"^Legacy of |^Vermächtnis von |(?<!\S)-[\d.]+% |\b1 times\b", line):
        return line
    from poe2_crafting_engine import worded

    return worded(line)


def _interpolate(line, tags):
    fraction = next((tag[6:] for tag in tags if re.fullmatch(r"range:(?:0(?:\.\d+)?|1(?:\.0+)?)", tag)), "")
    if not fraction:
        return line

    def replace(match):
        if max(len(fraction), len(match[1]), len(match[2])) > 12:
            return match[0]
        low, high = Decimal(match[1]), Decimal(match[2])
        precision = min(low.as_tuple().exponent, high.as_tuple().exponent)
        value = low + (high - low) * Decimal(fraction)
        return format(value.quantize(Decimal(1).scaleb(precision), rounding=ROUND_HALF_UP), "f")

    return RANGE.sub(replace, line)


def _parsed_source(gear, title, base, *, affix_rows=None):
    groups = defaultdict(list)
    canonical = canonical_base(base)
    base_record = _items().get(canonical, {})
    # name10: the copied item names its base as 1.0 does (Belted Coat), the catalogue keys it by 0.5 (Mail Coat)
    headings = {title, gear.get("sourceName"), base, gear.get("base"), canonical, base_record.get("de"),
                _gear_data()["deNames"].get(canonical), _gear_data()["bases"].get(canonical, {}).get("name10")}
    lines = [line.strip() for line in gear["sourceText"].splitlines()]
    variant = next((line.partition(":")[2].strip() for line in lines if line.lower().startswith("selected variant:")), "1")
    implicit = 0
    properties = {key.casefold(): key for key in PROPERTIES}
    properties.update({name.casefold(): key for key, name in PROPERTIES.items()})
    requirements = {key.casefold(): key for key in REQUIREMENTS}
    requirements.update({name.casefold(): key for key, names in REQUIREMENTS.items() for name in names})
    for index, raw in enumerate(lines):
        if not raw or raw in headings or raw.strip("-= ") == "":
            continue
        label, separator, value = raw.partition(":")
        key, value = label.casefold(), value.strip()
        if separator and key.startswith(("quality (", "qualität (")) and key.endswith(")"):
            key = "quality"
        if separator and key == "implicits":
            implicit = int(value) if value.isascii() and value.isdigit() and len(value) <= 3 else 0
            continue
        if separator and key in META:
            continue
        if separator and key in properties:
            if key == "quality":
                if value.strip("+%") == "0":
                    continue
                if value.isdigit():
                    value = f"+{value}%"
            if key == "rune" and value.casefold() == "none":
                continue
            group = "rune" if key == "rune" else "properties"
            groups[group].append(f"{properties[key]}: {value}")
            continue
        if separator and key in requirements:
            if value and value != "0":
                groups["requirements"].append(f"{requirements[key]}: {value}")
            continue
        if raw in STATUS or raw in STATUS.values():
            groups["status"].append(next((en for en, de in STATUS.items() if de == raw), raw))
            continue
        tags = TAGS.findall(raw)
        group = next((key for key in ("rune", "desecrated", "enchant", "implicit") if key in tags),
                     "implicit" if implicit else "explicit")
        implicit = max(0, implicit - 1)
        if any(tag.startswith("variant:") and variant not in tag[8:].split(",") for tag in tags):
            continue
        clean = _interpolate(TAGS.sub("", raw).strip(), tags)
        visible = public_stats((clean,))
        groups[group].extend(visible)
        if affix_rows is not None and visible and group in ("explicit", "desecrated"):
            affix_rows.append((index, group, clean, tuple(tags)))
    return groups


def _catalogue_sections(gear, base, stats, *, unique=False):
    groups = defaultdict(list)
    groups["properties"].extend(base.get("stats", ()))
    if gear.get("level"):
        groups["properties"].append(f"Item Level: {gear['level']}")
    if type(gear.get("quality")) is int and gear["quality"] > 0:
        groups["properties"].append(f"Quality: +{gear['quality']}%")
    if base.get("reqLevel"):
        groups["requirements"].append(f"LevelReq: {base['reqLevel']}")
    for stat, value in base.get("requires", {}).items():
        if stat in ("str", "int", "dex") and value:
            groups["requirements"].append(f"{stat.capitalize()}Req: {value}")
    base_lines = base.get("implicit", ())
    implicit = _rolled(base_lines, gear.get("implicitRolls"))
    explicit = _rolled(stats, gear.get("uniqueRolls"))
    shared = 0
    if unique:
        # The source can include the base implicit at the start of its flat unique stats.
        for base_line, stat, inherited, rolled in zip(base_lines, stats, implicit, explicit):
            if base_line != stat or inherited != rolled:
                break
            shared += 1
    groups["implicit"].extend(implicit)
    groups["explicit"].extend(explicit[shared:])
    for mod in _array(gear.get("mods")):
        if isinstance(mod, Mapping):
            family = _gear_data()["tiers"].get(_str(mod.get("group")), {})
            groups["explicit"].extend(_rolled(family.get(str(mod.get("tier")), ()), mod.get("rolls")))
    return groups


def _keep_ranges(translated, line):
    """The ranges of a detailed line behind the same rolls of its translation."""
    rolls = [(roll[1], roll[2]) for roll in DETAILED_ROLL.finditer(line)]

    def add(number):
        value = number[0].replace(",", ".")
        found = next((roll for roll in rolls if roll[0] == value), None)
        if found is None:
            return number[0]
        rolls.remove(found)
        return number[0] + found[1]
    return re.sub(r"\d+(?:[.,]\d+)?", add, translated)


def _display_line(line, language):
    if language == "de" and DETAILED_ROLL.search(line):
        plain = DETAILED_ROLL.sub(r"\1", line)
        shown = _display_line(plain, language)
        return line if shown == plain else _keep_ranges(shown, line)
    if language == "de" and (kind := LINE_KIND.search(line)):
        # "+12% to Cold Resistance (desecrated)": the line is translated, its kind stays for the card's colour.
        return _display_line(line[:kind.start()], language) + kind.group(0)
    key, sep, tail = line.partition(": ")
    if sep and key in REQUIREMENTS:
        return f"{REQUIREMENTS[key][language != 'de']} {tail}"
    if language != "de":
        return line
    data = _gear_data()
    if sep and key in PROPERTIES:
        label = _items().get(tail, {}).get("de") or data["deNames"].get(tail, tail)
        return f"{PROPERTIES[key]}: {label}"
    if sep and key == "Bonded":
        return "Verbunden: " + _display_line(tail, language)  # the client's word
    if exact := data["deNames"].get(line) or STATUS.get(line):
        return exact
    values = [match[0] for match in NUMBERS.finditer(line)]
    key = NUMBERS.sub("#", line).casefold().replace("+#", "#")
    template = data["patterns"].get(key)
    # The planner's own list leaves some keystones in English ("Avatar of Fire"); the client's German follows below.
    if template and template.casefold() != key and template.count("#") == len(values):
        parts = iter(values)

        def substitute(match):
            value = next(parts)
            return "+" + value if match[0] == "+#" and not value.startswith(("+", "-")) else value

        localized = re.sub(r"\+?#", substitute, template)
        if not inverted_stat(line, localized):
            return localized
    for english, german in RADIUS_GRANTS.items():
        if line.startswith(english):
            return german + _display_line(line[len(english):], language)
    return (german_stat_translations().get(line) or translate_rolls(line, catalogue()["germanRollPatterns"])
            or _turned_line(line) or line)


def display_lines(lines, language):
    """The lines of one or more modifiers. The client leaves "Empowered Spells inflict Corrupted Blood on" in English; what
    follows belongs to that sentence and stays English with it."""
    lines = tuple(lines)
    shown = [_display_line(line, language) for line in lines]
    for index, line in enumerate(lines[:-1]):
        if LINE_KIND.sub("", line).endswith(" on") and shown[index] == line:
            shown[index + 1] = lines[index + 1]
    return tuple(shown)


def _turned_line(line):
    """The German of a line the client words only the other way round ("20% reduced Skill Effect Duration" of a modifier
    of -30 to 50 % increased, "Impales 1 time"), or ""."""
    if not re.search(r"\b1 time\b|\d% reduced\b", line):
        return ""
    from poe2_crafting_engine import tier_wordings

    for other in tier_wordings(line):
        german = _worded(_display_line(other, "de"))
        if german != _worded(other) and not re.search(r"(?<!\S)-\d", german):
            return german
    return ""


def item_card(gear, language, *, show_targets=False):
    """Format an editor gear record (including published overlayRef records) for both displays."""
    ref = gear["overlayRef"] if isinstance(gear.get("overlayRef"), Mapping) else {}
    name = next((_str(gear.get(key)) for key in ("sourceName", "unique", "item") if _str(gear.get(key))),
                _str(ref.get("name")) or _str(ref.get("id")) or _str(gear.get("base")))
    original_unique = _str(gear.get("unique"))
    declared_base = _str(gear.get("base"))
    unique_name = _canonical_unique(original_unique, declared_base)
    german_copy = False
    if name == original_unique:
        name = unique_name
    elif declared_base and name != declared_base and name in (_items().get(declared_base, {}).get("de"),
                                                               _gear_data()["deNames"].get(declared_base)):
        # A German copy names the item in German ("Göttliche Sphäre"); its record goes by the English name the
        # import resolved as its base. Without it Alt+E showed "Divine Orb" without its picture (L113, 19.12.2026).
        name, german_copy = declared_base, True
    record = _items().get(unique_name or name) or _items().get(_str(ref.get("id"))) or {}
    source = _gear_data()
    # A unique the game renamed in 1.0 (Molten Tenet) is keyed by its older name (record name, see _items).
    unique = (source["uniques"].get(unique_name or record.get("name") or name)
              or (source["uniques"].get(record["name"], {}) if record.get("kind") == "unique" else {}))
    base_name = canonical_base(declared_base or unique.get("base") or _str(record.get("base"))
                               or _str(record.get("name")))
    base = source["bases"].get(base_name, {})
    raw = _str(gear.get("sourceText"))
    stats = unique.get("stats", ()) if unique else record.get("stats", ())
    german_rows = [] if language == "en" and not unique and re.search(r"^Seltenheit:", raw, re.I | re.M) else None
    if raw:
        groups = _parsed_source(gear, name, base_name, affix_rows=german_rows)
    else:
        groups = _catalogue_sections(gear, base, stats, unique=bool(unique))
    if raw and type(gear.get("level")) is int and not any(line.startswith("Item Level: ") for line in groups["properties"]):
        groups["properties"].append(f"Item Level: {gear['level']}")
    groups["rune"].extend(_socketed_lines(gear, imported_runes(gear) if raw else ()))
    if german_rows:
        from poe2_item_craft import english_imported_stats

        english = english_imported_stats(gear, german_rows)
        for section in ("explicit", "desecrated"):
            groups[section] = [english.get((section, line), line) for line in groups[section]]
    if not raw and unique.get("partialVariant"):
        groups["description"].append("Common modifiers across variants." if language == "en" else
                                     "Aufgeführt sind die gemeinsamen Modifikatoren der Varianten.")
    desc = (currency_copy(record, language)[0] if record.get("kind") == "currency"
            else localized_text(record.get("description"), language))
    if desc:
        groups["description"].append(desc)
    if note := _str(ref.get("note")):
        groups["description"].append(note)
    if show_targets:
        for key in ("goal", "mod"):
            if value := _str(gear.get(key)):
                groups[key].append(value)
    section_names = SECTIONS
    if raw and gear.get("editedImport"):
        section_names = {**SECTIONS, "properties": ("Eigenschaften beim Import", "Imported properties")}
    sections = tuple((labels[language == "en"], display_lines(lines, language))
                     for key, labels in section_names.items() if (lines := groups.get(key)))
    rarity = "unique" if unique and not raw else item_rarity(gear, record)
    explicit_name = _str(gear.get("sourceName"))
    title_record = _items().get(name, {}) if explicit_name else record
    # The game's text names a base as 1.0 does, where the catalogue may key another one by that name (Greatbow).
    if raw and explicit_name and _game_names().get(explicit_name.casefold()) == base_name:
        title_record = {**_items().get(base_name, {}), "name": base["name10"]}
    elif explicit_name and canonical_base(explicit_name) == base_name:
        title_record = _items().get(base_name, {})
    title = title_record.get("name") or name
    if language == "de":
        title = title_record.get("de") or _gear_data()["deNames"].get(title, title)
        base_title = _items().get(base_name, {}).get("de") or source["deNames"].get(base_name, base_name)
    else:
        base_title = _items().get(base_name, {}).get("name") or base_name
        name10 = base.get("name10")
        if name10 in source["bases"] and _game_names().get(name10.casefold()) == base_name:
            # The Studded Boots: another base of the catalogue still has their name, so the record keeps the older one.
            title, base_title = name10 if title == base_title else title, name10
        title, base_title = _shown_name(title, base_name), _shown_name(base_title, base_name)
    icon = record.get("imageLocal") if record.get("kind") == "currency" else None
    # The pictures go by the bases' keys, as a rare item's does: the record's 1.0 name of six bases is the older name of
    # another one ("Greatbow", Review 22.12.2026), and what the game calls "Dark Blade" has the record of the Falchion.
    plain = base and not unique and (record.get("kind") or "base") in ("base", "unique base")
    icon = (icon or item_art_ref(base_name if plain else name if german_copy else record.get("name") or name, base_name)
            or endgame_art_ref(base_name, rarity == "unique"))
    return ItemCard(title, base_title if base_title != title else "", rarity, icon, sections,
                    RARITIES[rarity][language == "en"] if title else "")


def _section_key(heading):
    return next((key for key, labels in SECTIONS.items() if heading in labels), "")


def _card_font(widget, family, pixels, weight="normal", slant="roman"):
    root = widget._root()
    cache = getattr(root, "_poe2_card_fonts", None)
    if cache is None:
        root._poe2_card_fonts = cache = {}
    key = family, pixels, weight, slant
    if key not in cache:
        cache[key] = tkfont.Font(root=root, family=family, size=-max(8, pixels), weight=weight, slant=slant)
    return cache[key]


ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I)
# The game's text marks the kind of a line in brackets; the card shows it as colour instead, as the website does.
LINE_KIND = re.compile(r"\s*\((implicit|enchant|rune|desecrated|crafted|fractured|augmented)\)\s*$", re.I)
MOD_BLOCKS = ("enchant", "implicit", "rune", "explicit")


def render_item_card(parent, card, theme, *, px=lambda n: n, font=None, gear=None, language="en", app=None,
                     notes=None, icon_size=40, marks=None):
    """A read-only item card in the look of the website's tooltip: framed header in the rarity's art, centred
    properties and requirements, mod blocks under thin gold rules, the item's actions as a footer.

    notes maps a shown modifier line to a small caption above it, as the game's advanced view names tier and roll.
    icon_size is the picture's edge before scaling: 40 in tooltips, larger where the card stands alone.
    marks maps a shown modifier line to (ink, ground), as the regex tool marks what a search looks for.
    """
    from poe2_item_frame import CARD, ItemHeader, fontin_installed, game_family, separator

    frame = tk.Frame(parent, bg=CARD["window"], highlightthickness=px(1), highlightbackground=CARD["border"])
    frame.columnconfigure(0, weight=1)
    labels = []
    family = game_family(frame)
    fontin = fontin_installed(frame)

    def body_font(size, weight="normal", slant="roman"):
        if fontin:
            return _card_font(frame, family, px(size + 5), weight, slant)
        face = font(size, weight) if font else ("TkDefaultFont", size, weight)
        if slant == "roman":
            return face
        actual = tkfont.Font(font=face).actual()
        return _card_font(frame, actual["family"], abs(actual["size"]) if actual["size"] < 0 else px(size + 3),
                          weight, slant)

    def label(parent, text, fg, size=10, weight="normal", slant="roman", **kwargs):
        widget = tk.Label(parent, text=text, fg=fg, bg=parent.cget("bg"), font=body_font(size, weight, slant), bd=0,
                          justify="center", anchor="center", wraplength=px(170), **kwargs)
        labels.append(widget)
        return widget

    if family:
        title_font, base_font = _card_font(frame, family, px(17)), _card_font(frame, family, px(13))
    else:
        title_font, base_font = body_font(12, "bold"), body_font(9)
    kind = card.rarity if card.rarity in ("normal", "magic", "rare", "unique") else "normal"
    row = 0
    if card.title or card.base:
        header = ItemHeader(frame, kind, card.title, card.base, px=px, title_font=title_font, base_font=base_font)
        header.grid(row=row, column=0, sticky="ew")
        tk.Frame(frame, bg=rarity_color(card.rarity), height=px(1)).grid(row=row + 1, column=0, sticky="ew")
        row += 2
    body = tk.Frame(frame, bg=CARD["window"], padx=px(10), pady=px(4))
    body.grid(row=row, column=0, sticky="ew")
    row += 1
    icon = build_icon(body, card.icon, size=px(icon_size)) if card.icon else None
    if icon:
        art = tk.Label(body, bg=CARD["window"], image=icon, bd=0)
        art.image = icon
        art.pack(pady=(px(2), px(2)))

    sections = {}
    for heading, lines in card.sections:
        sections.setdefault(_section_key(heading), []).extend(lines)
    item_level, pairs = "", []
    for line in sections.get("properties", ()):
        if match := ITEM_LEVEL.match(line):
            item_level = match.group(1)
            continue
        name, colon, value = LINE_KIND.sub("", line).partition(": ")
        if colon:
            holder = tk.Frame(body, bg=CARD["window"])
            holder.pack()
            pair = label(holder, name + ":", CARD["label"]), label(holder, value, CARD["value"])
            pair[0].pack(side="left")
            pair[1].pack(side="left", padx=(px(3), 0), anchor="s")
            pairs.append(pair)
        else:
            label(body, line, CARD["value"]).pack(fill="x")
    requirements = list(sections.get("requirements", ()))
    if item_level:
        requirements.append(f"iLvl {item_level}")
    if requirements:
        label(body, "   ".join(requirements), CARD["requires"], 9).pack(fill="x", pady=(px(1), 0))
    blocks = {key: [] for key in MOD_BLOCKS}
    for key in ("enchant", "implicit", "rune", "explicit", "desecrated"):
        for line in sections.get(key, ()):
            match = LINE_KIND.search(line)
            kind = match.group(1).casefold() if match else key
            text = LINE_KIND.sub("", line)
            block = kind if kind in ("enchant", "implicit", "rune") else "explicit"
            blocks[block].append((kind, text))
    colors = {"rune": CARD["crafted"], "crafted": CARD["crafted"], "fractured": CARD["fractured"]}
    for key in MOD_BLOCKS:
        if lines := blocks[key]:
            separator(body, px).pack(fill="x", pady=(px(3), px(1)))
            for kind, text in lines:
                if note := (notes or {}).get(text):
                    label(body, note, CARD["label"], 8).pack(fill="x", pady=(px(2), 0))
                line = label(body, text, colors.get(kind, CARD["mod"]))
                line.pack(fill="x")
                if mark := (marks or {}).get(text):
                    line.configure(fg=mark[0], bg=mark[1])
                    line.pack(fill="none", ipadx=px(8))
    if lines := sections.get("status"):
        separator(body, px, share=.58).pack(fill="x", pady=(px(3), px(1)))
        for line in lines:
            corrupted = line.casefold() in ("corrupted", "verderbt", "double corrupted")
            label(body, line, CARD["corrupted"] if corrupted else CARD["text"], 9).pack(fill="x")
    if lines := sections.get("description"):
        tk.Frame(body, bg=CARD["rule"], height=px(1)).pack(fill="x", pady=(px(5), px(3)))
        label(body, "\n".join(lines), CARD["text"], 9, slant="italic").pack(fill="x")
    for key in ("goal", "mod"):
        if lines := sections.get(key):
            tk.Frame(body, bg=CARD["rule"], height=px(1)).pack(fill="x", pady=(px(5), px(2)))
            label(body, SECTIONS[key][language == "en"], theme.accent, 9, "bold").pack(fill="x")
            label(body, "\n".join(lines), CARD["text"], 9).pack(fill="x")
    if gear is not None:
        from poe2_item_actions_ui import render_item_actions

        actions = render_item_actions(frame, gear, theme, language, px, app, card=card, footer=True)
        if actions is not None:
            tk.Frame(frame, bg=CARD["footer_line"], height=px(1)).grid(row=row, column=0, sticky="ew")
            actions.grid(row=row + 1, column=0, sticky="ew")

    def wrap(event):
        width = max(px(40), event.width - px(26))
        rooms = dict.fromkeys(labels, width)
        for pair in pairs:
            # Side by side, the longer of the two wraps beside the shorter one (23.12.2026: the "3%" behind "Abzug auf
            # Bewegungsgeschwindigkeit" was cut in a narrow window).
            asks = [int(child.tk.call("font", "measure", child.cget("font"), child.cget("text"))) for child in pair]
            if sum(asks) + px(3) > width:
                short, longer = min(*asks, width // 2) + 1, pair[asks[1] > asks[0]]
                rooms.update(dict.fromkeys(pair, short))
                rooms[longer] = width - px(3) - short
        for child, room in rooms.items():
            if child.winfo_pixels(child.cget("wraplength")) != room:
                child.configure(wraplength=room)

    frame.bind("<Configure>", wrap)
    return frame
