"""Item filters of Path of Exile 2, as FilterBlade exports them: read, understand and explain (Fabi, 19.12.2026).

FilterBlade (NeverSink's filter) writes the best filters, and the Runbook does not replace them. It reads the filter
the player uses, says which rule shows an item and why, and keeps the player's own changes as a layer of its own
(poe2_item_filter_rules), which it lays over every new export again.

A filter is a list of blocks. Each block starts with Show, Hide or Minimal (``#Show`` when FilterBlade switched it
off), followed by conditions and actions, one per line; the first block whose conditions all hold decides, unless it
ends in Continue. FilterBlade tags each block in the comment of its first line:

    Show # %D7 $type->ut->rare $tier->gear5a !exotics_btier

``$type->`` names what the block is about (here: rare items of a high Unidentified Item Tier), ``$tier->`` its step,
``!`` the style that gives its colours, sounds and icons (one palette of FilterBlade, e.g. SUNPRISM, maps each style
to its look), and ``%D7``/``%H3`` the size class FilterBlade's strictness levels use. Sections start with
``# [[0800]] Title`` lines.

The parser keeps every line as it was: a filter written back from a document without changes is the same file.
Reading the 280 KB filter takes a few hundredths of a second (Phase 2, see tests/test_item_filter.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import sys

BASES_FILE = Path(__file__).with_name("poe2_item_filter_bases.json.gz")
STEAM_APP_ID = "2694490"

BLOCK_START = re.compile(r"^(#?)(Show|Hide|Minimal)(?=\s|#|$)(.*)$")
SECTION = re.compile(r"^#\s*\[\[(\d{4})\]\]\s*(.+?)\s*$")
SUBSECTION = re.compile(r"^#\s*\[(\d{4})\]\s*(.+?)\s*$")
TOKENS = re.compile(r'"([^"]*)"|(\S+)')
OPERATORS = ("==", "!=", "<=", ">=", "<", ">", "=", "!")
ACTIONS = frozenset({
    "SetTextColor", "SetBorderColor", "SetBackgroundColor", "SetFontSize", "PlayAlertSound",
    "PlayAlertSoundPositional", "CustomAlertSound", "CustomAlertSoundOptional", "DisableDropSound",
    "EnableDropSound", "DisableDropSoundIfAlertSound", "EnableDropSoundIfAlertSound", "MinimapIcon", "PlayEffect",
    "Continue",
})
COLOR_ACTIONS = ("SetTextColor", "SetBorderColor", "SetBackgroundColor")
RARITIES = ("Normal", "Magic", "Rare", "Unique")
NUMERIC = frozenset({
    "ItemLevel", "DropLevel", "AreaLevel", "Quality", "Sockets", "StackSize", "Width", "Height",
    "UnidentifiedItemTier", "WaystoneTier", "BaseArmour", "BaseEvasion", "BaseEnergyShield", "BaseWard",
    "GemLevel", "MapTier", "LinkedSockets", "CorruptedMods", "EnchantmentPassiveNum",
})
BOOLEAN = frozenset({"Corrupted", "Identified", "Mirrored", "Fractured", "Synthesised", "AnyEnchantment",
                     "TwiceCorrupted", "Sanctified", "HasImplicitMod", "Replica", "Scourged", "BlightedMap",
                     "UberBlightedMap", "ElderMap", "ShaperItem", "ElderItem", "FracturedItem"})
# What the item text tells and the filter asks under another name.
FACT_NAMES = {"ItemLevel": "item_level", "DropLevel": "drop_level", "AreaLevel": "area_level",
              "Quality": "quality", "Sockets": "sockets", "StackSize": "stack_size", "Width": "width",
              "Height": "height", "UnidentifiedItemTier": "unid_tier", "WaystoneTier": "waystone_tier",
              "MapTier": "waystone_tier", "BaseArmour": "armour", "BaseEvasion": "evasion",
              "BaseEnergyShield": "energy_shield", "Corrupted": "corrupted", "Identified": "identified",
              "Mirrored": "mirrored", "TwiceCorrupted": "twice_corrupted", "Sanctified": "sanctified",
              "Fractured": "fractured", "FracturedItem": "fractured", "AnyEnchantment": "enchanted",
              "GemLevel": "gem_level"}


@dataclass
class Statement:
    """One condition or action line of a block: keyword, operator ("" for none) and values as written."""
    keyword: str
    operator: str
    values: tuple[str, ...]
    line: int  # index into FilterDocument.lines


@dataclass
class FilterBlock:
    kind: str  # Show, Hide or Minimal
    enabled: bool
    start: int  # first line (the Show/Hide line)
    end: int  # one past the last line of the block
    conditions: list[Statement] = field(default_factory=list)
    actions: list[Statement] = field(default_factory=list)
    comment: str = ""
    type_path: str = ""
    tier: str = ""
    style: str = ""
    size_class: str = ""
    section: str = ""
    section_title: str = ""
    subsection: str = ""
    runbook: bool = False

    @property
    def continues(self):
        return any(action.keyword == "Continue" for action in self.actions)

    def action(self, keyword):
        return next((action for action in self.actions if action.keyword == keyword), None)

    def colors(self):
        """{"SetTextColor": (r, g, b, a), ...} of the colour actions the block sets."""
        found = {}
        for action in self.actions:
            if action.keyword in COLOR_ACTIONS:
                found[action.keyword] = parse_color(action.values)
        return found

    def condition(self, keyword):
        return next((statement for statement in self.conditions if statement.keyword == keyword), None)

    def names(self, keyword):
        statement = self.condition(keyword)
        return tuple(statement.values) if statement else ()


@dataclass
class FilterDocument:
    lines: list[str]
    newline: str
    blocks: list[FilterBlock]
    sections: list[tuple[str, str, int]]  # (number, title, line)
    meta: dict
    path: Path | None = None
    final_newline: bool = True
    bom: bool = False

    def text(self):
        return ("\ufeff" if self.bom else "") + self.newline.join(self.lines) + (self.newline if self.final_newline else "")

    def enabled(self):
        return [block for block in self.blocks if block.enabled]

    def styles(self):
        """{style: [blocks]} of the enabled blocks, in the order of their first block."""
        found = {}
        for block in self.blocks:
            if block.enabled and block.style:
                found.setdefault(block.style, []).append(block)
        return found

    def section_line(self, number):
        return next((line for found, _, line in self.sections if found == number), None)


def parse_color(values):
    numbers = [int(value) for value in values if value.lstrip("-").isdigit()]
    if len(numbers) < 3:
        return None
    return tuple(max(0, min(255, value)) for value in (numbers + [255])[:4])


def _statement(text, line):
    """Keyword, operator and values of one statement line (without its leading tab or #)."""
    # A comment starts at the first # outside quotes.
    body, quoted = [], False
    for char in text:
        if char == '"':
            quoted = not quoted
        elif char == "#" and not quoted:
            break
        body.append(char)
    body = "".join(body).strip()
    if not body:
        return None
    keyword, _, rest = body.partition(" ")
    rest = rest.strip()
    operator = ""
    for candidate in OPERATORS:
        if rest.startswith(candidate) and (len(rest) == len(candidate) or rest[len(candidate)] not in "=<>"):
            operator, rest = candidate, rest[len(candidate):].strip()
            break
    values = tuple(match.group(1) if match.group(1) is not None else match.group(2) for match in TOKENS.finditer(rest))
    return Statement(keyword, operator, values, line)


def _tags(comment, block):
    for token in comment.split():
        if token.startswith("$type->"):
            block.type_path = token[len("$type->"):]
        elif token.startswith("$tier->"):
            block.tier = token[len("$tier->"):]
        elif token.startswith("!") and len(token) > 1:
            block.style = token[1:]
        elif token.startswith("%") and len(token) > 1:
            block.size_class = token[1:]
    block.runbook = block.type_path.startswith("runbook")


def parse_filter(text, path=None):
    """The blocks, sections and header of a filter text; every line stays as it was."""
    bom = text.startswith("\ufeff")
    text = text[1:] if bom else text
    newline = "\r\n" if "\r\n" in text[:4096] else "\n"
    lines = text.split(newline)
    final_newline = len(lines) > 1 and lines[-1] == ""
    if final_newline:
        lines.pop()
    if newline == "\r\n":
        lines = [line.rstrip("\r") for line in lines]
    blocks, sections, meta = [], [], {}
    section = title = sub = ""
    index, count = 0, len(lines)
    while index < count:
        line = lines[index]
        start = BLOCK_START.match(line)
        if not start:
            if line.startswith("#"):
                if found := SECTION.match(line):
                    # The table of contents repeats every heading before the first rule; the last one counts.
                    section, title, sub = found.group(1), found.group(2), ""
                    sections.append((section, title, index))
                elif found := SUBSECTION.match(line):
                    sub = found.group(1)
                elif not blocks and ":" in line:
                    key, _, value = line.lstrip("#").partition(":")
                    key = key.strip().lower()
                    if key in ("version", "type", "style", "name", "filterversion", "lastupdate", "hash"):
                        meta.setdefault(key, value.strip())
            index += 1
            continue
        disabled = start.group(1) == "#"
        block = FilterBlock(start.group(2), not disabled, index, index + 1, section=section, section_title=title,
                            subsection=sub)
        rest = start.group(3)
        if "#" in rest:
            block.comment = rest.split("#", 1)[1].strip()
            _tags(block.comment, block)
        index += 1
        while index < count:
            body = lines[index]
            stripped = body.strip()
            if not stripped or BLOCK_START.match(body) or SECTION.match(body) or stripped.startswith("#==="):
                break
            if disabled:
                if not body.startswith("#"):
                    break
                statement_text = body[1:].strip()
                if statement_text.startswith("#"):
                    index += 1
                    continue
            else:
                if stripped.startswith("#"):
                    # A switched-off line inside a block ("#	SetTextColor ...") or a remark.
                    index += 1
                    block.end = index
                    continue
                statement_text = stripped
            statement = _statement(statement_text, index)
            if statement is None or not statement.keyword[:1].isalpha():
                if disabled:
                    break
            elif statement.keyword in ACTIONS:
                block.actions.append(statement)
            else:
                block.conditions.append(statement)
            index += 1
            block.end = index
        blocks.append(block)
    # The table of contents names each section once before the rules; keep the later, real heading.
    real = {}
    for number, name, line in sections:
        real[number] = (number, name, line)
    return FilterDocument(lines, newline, blocks, sorted(real.values(), key=lambda item: item[2]), meta,
                          Path(path) if path else None, final_newline, bom)


def decode_filter(raw):
    """The text of a filter file; a byte order mark stays, `parse_filter` keeps it."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_filter(path):
    return parse_filter(decode_filter(Path(path).read_bytes()), path)


# ---------------------------------------------------------------------------------------------- base data


@lru_cache(maxsize=1)
def base_data():
    with gzip.open(BASES_FILE, "rt", encoding="utf-8") as stream:
        data = json.load(stream)
    by_german = {}  # German name -> every English base of that name (a few share one: Verziertes Langschwert)
    for name, row in data["bases"].items():
        by_german.setdefault(row[0].casefold(), []).append(name)
    classes = data["classes"]
    class_names = {}
    for ident, (english, german) in classes.items():
        class_names.setdefault(english.casefold(), english)
        class_names.setdefault(german.casefold(), english)
    return data, by_german, class_names


def base_info(name):
    """(German name, client class id, drop level, armour, evasion, energy shield, width, height) of a base."""
    data = base_data()[0]
    return data["bases"].get(name)


def class_name(ident):
    """English filter class ("Body Armours") of a client class id ("Body Armour")."""
    row = base_data()[0]["classes"].get(ident)
    return row[0] if row else ""


def german_class(english):
    for ident, (name, german) in base_data()[0]["classes"].items():
        if name == english:
            return german
    return english


def bases_of_class(english_class):
    """Every base of an item class, by the class's English filter name."""
    data = base_data()[0]
    idents = {ident for ident, (name, _) in data["classes"].items() if name == english_class}
    return [name for name, row in data["bases"].items() if row[1] in idents]


def defence_kind(name):
    """"ar", "ev", "es", "ar_ev", "ar_es", "ev_es", "ar_ev_es" or "" for a base without armour values."""
    info = base_info(name)
    if not info:
        return ""
    parts = [key for key, value in zip(("ar", "ev", "es"), info[3:6]) if value > 0]
    return "_".join(parts)


# ---------------------------------------------------------------------------------------------- item text


@dataclass
class ItemFacts:
    """What the filter can ask of an item, read from the game's item copy (Ctrl+C), in English filter names."""
    item_class: str = ""
    base: str = ""
    name: str = ""
    rarity: str = ""
    item_level: int | None = None
    quality: int = 0
    sockets: int = 0
    stack_size: int = 1
    corrupted: bool = False
    identified: bool = True
    mirrored: bool = False
    twice_corrupted: bool = False
    sanctified: bool = False
    fractured: bool = False
    enchanted: bool = False
    unid_tier: int | None = None
    waystone_tier: int | None = None
    exceptional: bool = False
    area_level: int | None = None
    gem_level: int | None = None
    mods: tuple[str, ...] = ()  # mod names of an advanced copy
    resolved: bool = False  # the base is one of the client's
    alternatives: tuple[str, ...] = ()  # other bases of the same German name and class
    raw: str = ""

    @property
    def drop_level(self):
        info = base_info(self.base)
        return info[2] if info else None

    @property
    def armour(self):
        info = base_info(self.base)
        return info[3] if info else None

    @property
    def evasion(self):
        info = base_info(self.base)
        return info[4] if info else None

    @property
    def energy_shield(self):
        info = base_info(self.base)
        return info[5] if info else None

    @property
    def width(self):
        info = base_info(self.base)
        return info[6] if info else None

    @property
    def height(self):
        info = base_info(self.base)
        return info[7] if info else None

    @property
    def defence(self):
        return defence_kind(self.base)


RARITY_WORDS = {"normal": "Normal", "magic": "Magic", "magisch": "Magic", "rare": "Rare", "selten": "Rare",
                "unique": "Unique", "einzigartig": "Unique", "currency": "Currency", "währung": "Currency",
                "gem": "Gem", "gemme": "Gem", "quest": "Quest"}
HEADER = re.compile(r"^(Item Class|Gegenstandsklasse|Rarity|Seltenheit):\s*(.+?)\s*$", re.I)
ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I)
QUALITY = re.compile(r"^(?:Quality|Qualität):\s*\+?(\d+)%", re.I)
STACK = re.compile(r"^(?:Stack Size|Stapelgröße):\s*([\d.,]+)", re.I)
SOCKETS = re.compile(r"^(?:Sockets|Fassungen):\s*(.+)$", re.I)
# The name line's suffix. The client writes an item's tier " (Tier 4)", in German " (Level 4)" (ClientStrings
# ItemTierDisplay); a gem's level " (Level 20)", in German " (Stufe 20)" (GemOnGroundLevel).
TIER = re.compile(r"\s*\((?:Unidentified\s+)?(Tier|Level|Stufe)\s+(\d+)\)\s*$", re.I)
ITEM_TIER = re.compile(r"^(?:Item Tier|Gegenstandsrang|Gegenstandslevel|Unidentified Item Tier):\s*(\d+)", re.I)
GEM_LEVEL = re.compile(r"^(?:Level|Stufe):\s*(\d+)", re.I)
# The advanced copy (Ctrl+Alt+C) heads every mod with its name: { Prefix Modifier "Hellion's" (Tier: 1) ... }.
MOD_HEADER = re.compile(r'^\{[^"}]*"([^"]+)"')
WAYSTONE_TIER = re.compile(r"^(?:Waystone Tier|Wegsteinlevel):\s*(\d+)", re.I)
DECORATIONS = (re.compile(r"^(?:Exceptional|Außergewöhnlich(?:e|er|es|en|em)?)\s+", re.I),
               re.compile(r"^(?:Superior|Hochwertig(?:e|en|er|es|em)?)\s+", re.I),
               re.compile(r"\s+\(hochwertig\)$", re.I))


def _plain_base(name):
    plain, exceptional = name.strip(), False
    before = None
    while plain != before:
        before = plain
        for index, pattern in enumerate(DECORATIONS):
            changed = pattern.sub("", plain, count=1)
            if changed != plain and index == 0:
                exceptional = True
            plain = changed
    return plain, exceptional


def same_named(base):
    """Every English base with the German name of this one and its class: the German client shows them alike."""
    info = base_info(base)
    if not info:
        return (base,) if base else ()
    found = [name for name in base_data()[1].get(info[0].casefold(), ()) if base_info(name)[1] == info[1]]
    return tuple(found) or (base,)


def resolve_base(name, item_class="", item_level=None):
    """The English base name of a base or magic item name in English or German, "" if none is known. A German name
    several bases share picks one of the item's class, the highest that can drop at the item's level."""
    data, by_german, _ = base_data()
    bases = data["bases"]
    plain, _ = _plain_base(name)
    idents = {ident for ident, (english, _) in data["classes"].items() if english == item_class} if item_class else ()
    for candidate in (name.strip(), plain):
        if candidate in bases:
            return candidate
        if (found := by_german.get(candidate.casefold())):
            fitting = [english for english in found if not idents or bases[english][1] in idents] or found
            level = item_level or 100
            dropping = [english for english in fitting if (bases[english][2] or 0) <= level] or fitting
            return max(dropping, key=lambda english: bases[english][2] or 0)
    # A magic item carries its base inside its name ("Azure Rattling Sceptre of Learning"): the longest known base
    # of the item's class within the name.
    folded = plain.casefold()
    best, best_length = "", 0
    for english, row in bases.items():
        if idents and row[1] not in idents:
            continue
        for candidate in (english, row[0]):
            if len(candidate) > best_length and candidate.casefold() in folded \
                    and re.search(r"(?<!\w)" + re.escape(candidate.casefold()) + r"(?!\w)", folded):
                best, best_length = english, len(candidate)
    return best


def read_item(text):
    """ItemFacts of the game's item copy, or None when the text is no item."""
    if not text:
        return None
    lines = [line.strip() for line in text.replace("\r\n", "\n").strip().lstrip("\ufeff").split("\n")]
    facts = ItemFacts(raw=text)
    names = []
    head = True
    german = False  # a German copy writes the tier "(Level 4)", an English one "(Tier 4)"
    _, _, class_names = base_data()
    for line in lines:
        if line.startswith("--------"):
            head = False
            continue
        if found := HEADER.match(line):
            key, value = found.group(1).casefold(), found.group(2)
            german = german or key in ("gegenstandsklasse", "seltenheit")
            if key in ("item class", "gegenstandsklasse"):
                facts.item_class = class_names.get(value.casefold(), value)
            else:
                facts.rarity = RARITY_WORDS.get(value.casefold(), value)
            continue
        if (found := MOD_HEADER.match(line)) and not head:
            facts.mods += (found.group(1),)
            continue
        if head:
            if line and not line.startswith("{"):
                names.append(line)
            continue
        if found := ITEM_LEVEL.match(line):
            facts.item_level = int(found.group(1))
        elif found := QUALITY.match(line):
            facts.quality = int(found.group(1))
        elif found := STACK.match(line):
            facts.stack_size = int(re.sub(r"[.,]", "", found.group(1)) or 1)
        elif found := SOCKETS.match(line):
            facts.sockets = len(re.findall(r"\S", found.group(1).replace("-", "")))
        elif found := ITEM_TIER.match(line):
            facts.unid_tier = int(found.group(1))
        elif found := WAYSTONE_TIER.match(line):
            facts.waystone_tier = int(found.group(1))
        elif found := GEM_LEVEL.match(line):
            facts.gem_level = int(found.group(1))
        elif line.casefold() in ("unidentified", "nicht identifiziert"):
            facts.identified = False
        elif line.casefold() in ("corrupted", "verderbt"):
            facts.corrupted = True
        elif line.casefold() in ("twice corrupted", "doppelt verderbt"):
            facts.corrupted = facts.twice_corrupted = True
        elif line.casefold() in ("mirrored", "gespiegelt"):
            facts.mirrored = True
        elif line.casefold() in ("sanctified", "geheiligt"):
            facts.sanctified = True
        elif line.casefold() in ("fractured item", "gebrochener gegenstand"):
            facts.fractured = True
        elif line.endswith("(enchant)"):
            facts.enchanted = True
    if not facts.rarity and not facts.item_class:
        return None
    if not names:
        return facts
    # The name line(s): rare and unique items have a name above their base; the base line may carry a tier.
    base_line = names[-1]
    if found := TIER.search(base_line):
        word, tier = found.group(1).casefold(), int(found.group(2))
        gem = "gem" in (facts.item_class or "").casefold() or "gemme" in (facts.item_class or "").casefold()
        if word == "stufe" or (word == "level" and (gem or not german)):
            facts.gem_level = facts.gem_level or tier  # "Uncut Skill Gem (Level 20)", "… (Stufe 20)"
        elif facts.item_class == "Waystones":
            facts.waystone_tier = facts.waystone_tier or tier
        elif not facts.identified or facts.unid_tier is None:
            facts.unid_tier = facts.unid_tier or tier
        if facts.item_class != "Waystones":
            base_line = base_line[:found.start()]
    facts.name = names[0] if len(names) > 1 else ""
    _, facts.exceptional = _plain_base(base_line)
    facts.base = resolve_base(base_line, facts.item_class, facts.item_level) or base_line
    facts.resolved = base_info(facts.base) is not None
    facts.alternatives = tuple(name for name in same_named(facts.base) if name != facts.base)
    if facts.base and not facts.item_class and (info := base_info(facts.base)):
        facts.item_class = class_name(info[1])
    return facts


# ---------------------------------------------------------------------------------------------- evaluation


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _compare(actual, operator, wanted):
    if operator in ("", "=", "=="):
        return actual == wanted
    if operator in ("!=", "!"):
        return actual != wanted
    if operator == "<=":
        return actual <= wanted
    if operator == ">=":
        return actual >= wanted
    if operator == "<":
        return actual < wanted
    if operator == ">":
        return actual > wanted
    return False


def condition_holds(statement, item, area_level=None):
    """True, False or None (the item text cannot tell) for one condition."""
    keyword, operator, values = statement.keyword, statement.operator, statement.values
    if keyword in ("Class", "BaseType"):
        actual = item.item_class if keyword == "Class" else item.base
        if not actual:
            return None
        if operator == "==":
            hit = actual in values
        elif operator in ("!=", "!"):
            return actual not in values
        else:
            hit = any(value.casefold() in actual.casefold() for value in values)
        return hit
    if keyword == "Rarity":
        if item.rarity not in RARITIES:
            return False
        rank = RARITIES.index(item.rarity)
        if operator in ("", "=", "==") and all(value in RARITIES for value in values):
            return item.rarity in values
        wanted = values[0] if values else ""
        if wanted not in RARITIES:
            return None
        return _compare(rank, operator, RARITIES.index(wanted))
    if keyword == "HasExplicitMod":
        if not item.mods:
            return None  # the plain copy does not name mods; the advanced one (Ctrl+Alt+C) does
        names = values
        wanted, compare = 1, ">="
        if values and values[0].isdigit():
            wanted, names = int(values[0]), values[1:]
            compare = operator or "=="
        elif operator == "==":
            compare = ">="
        exact = operator == "==" and not (values and values[0].isdigit())
        count = sum(1 for mod in item.mods
                    if any((mod == name) if exact else (name.casefold() in mod.casefold()) for name in names))
        return _compare(count, compare, wanted)
    if keyword in BOOLEAN:
        attribute = FACT_NAMES.get(keyword)
        if attribute is None:
            return None
        wanted = (values[0].casefold() == "true") if values else True
        return bool(getattr(item, attribute)) == wanted
    if keyword in NUMERIC:
        if keyword == "AreaLevel":
            actual = area_level
        else:
            attribute = FACT_NAMES.get(keyword)
            actual = getattr(item, attribute) if attribute else None
        if keyword == "UnidentifiedItemTier" and actual is None and item.identified:
            return False
        if actual is None:
            return None
        numbers = [_number(value) for value in values]
        numbers = [number for number in numbers if number is not None]
        if not numbers:
            return None
        if operator in ("", "=", "==") and len(numbers) > 1:
            return actual in numbers
        if operator in ("!=", "!") and len(numbers) > 1:
            return actual not in numbers
        return _compare(actual, operator, numbers[0])
    return None


@dataclass
class Verdict:
    shown: bool | None  # None: no block decides
    block: FilterBlock | None
    decorators: list[FilterBlock]
    unsure: list[str]  # conditions the item text could not settle, of the deciding block
    maybe: list[FilterBlock] = field(default_factory=list)  # earlier blocks only an unknown condition kept out


def evaluate(document, item, area_level=None):
    """Which block decides the item, the Continue blocks before it, and what stayed unsure."""
    decorators, maybe = [], []
    for block in document.blocks:
        if not block.enabled:
            continue
        unsure = []
        matched, unknown = True, False
        for statement in block.conditions:
            holds = condition_holds(statement, item, area_level)
            if holds is None:
                unsure.append(statement.keyword)
                # An unknown level of the area counts as reached; any other unknown condition fails.
                if statement.keyword != "AreaLevel":
                    matched, unknown = False, True
            elif not holds:
                matched, unknown = False, False
                break
        if not matched:
            if unknown:
                maybe.append(block)
            continue
        if block.continues:
            decorators.append(block)
            continue
        return Verdict(block.kind != "Hide", block, decorators, unsure, maybe)
    if decorators:
        # Only Continue blocks matched: the last of them says whether the game shows the item.
        return Verdict(decorators[-1].kind != "Hide", decorators[-1], decorators[:-1], [], maybe)
    return Verdict(None, None, decorators, [], maybe)


# ---------------------------------------------------------------------------------------------- game folder


def game_folders():
    """Candidates for the game's documents folder (where local filters and OnlineFilters live), likeliest first."""
    home = Path.home()
    found = []
    if sys.platform == "win32":
        documents = []
        try:
            import ctypes
            from ctypes import wintypes

            buffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:  # CSIDL_PERSONAL
                documents.append(Path(buffer.value))
        except (AttributeError, OSError):
            pass
        documents += [home / "Documents", home / "OneDrive" / "Documents", home / "OneDrive" / "Dokumente"]
        found = [folder / "My Games" / "Path of Exile 2" for folder in documents]
    else:
        for steam in (home / ".steam" / "steam", home / ".local" / "share" / "Steam",
                      home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"):
            found.append(steam / "steamapps" / "compatdata" / STEAM_APP_ID / "pfx" / "drive_c" / "users" /
                         "steamuser" / "Documents" / "My Games" / "Path of Exile 2")
        found.append(home / "Documents" / "My Games" / "Path of Exile 2")
    unique = []
    for folder in found:
        if folder not in unique:
            unique.append(folder)
    return unique


def game_folder(preferred=None):
    if preferred and Path(preferred).is_dir():
        return Path(preferred)
    for folder in game_folders():
        if folder.is_dir():
            return folder
    return None


@dataclass
class FilterSource:
    """A filter the game knows: a local .filter file or an online filter (FilterBlade sync)."""
    path: Path
    name: str
    online: bool
    updated: str = ""
    version: str = ""
    active: bool = False
    runbook: bool = False

    @property
    def key(self):
        return ("online:" if self.online else "local:") + (self.path.name if self.online else self.path.stem)


def copy_source(path):
    """What a filter the Runbook wrote beside another one says it was made from: its path as written there, "" for one
    that stands on its own (a plan's) and for any other file."""
    head = _head(path, 4096)
    if not head.startswith(RUNBOOK_MARK) or head.startswith(RUNBOOK_MARK + " ["):
        return ""
    found = re.search(r"^# Quelle: (.+?)\r?$", head, re.M)
    return found[1].strip() if found else ""


def is_runbook_file(path):
    """Whether the Runbook wrote this filter, as a file of its own."""
    return RUNBOOK_MARK in _head(path, 400)


def is_plan_file(path):
    """Whether a filter is one the player built in the Runbook ("Selber bauen"), not a copy of another."""
    return _head(path, 200).startswith(RUNBOOK_MARK + " [")


ONLINE_HEADER = re.compile(r"^#(name|version|lastUpdate|filterVersion):(.*)$", re.M)
RUNBOOK_MARK = "# Buildschmiede Runbook:"


def _head(path, size=2048):
    try:
        with open(path, "rb") as stream:
            return stream.read(size).decode("utf-8", errors="replace")
    except OSError:
        return ""


def active_filter(folder):
    """The filter the game uses (item_filter= of the game's config): an online id or a local file's name."""
    if folder is None:
        return ""
    for config in sorted(Path(folder).glob("*_Config.ini")) + [Path(folder) / "production_Config.ini"]:
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if found := re.search(r"^item_filter=(.*)$", text, re.M):
            return found.group(1).strip()
    return ""


def filter_sources(folder):
    """Every local and online filter in the game folder, the active one first."""
    if folder is None:
        return []
    folder = Path(folder)
    active = active_filter(folder)
    sources = []
    for path in sorted(folder.glob("*.filter")):
        head = _head(path)
        sources.append(FilterSource(path, path.stem, False, active=active in (path.stem, path.name),
                                    runbook=RUNBOOK_MARK in head))
    online = folder / "OnlineFilters"
    if online.is_dir():
        for path in sorted(online.iterdir()):
            if not path.is_file():
                continue
            meta = dict((key, value.strip()) for key, value in ONLINE_HEADER.findall(_head(path, 600)))
            if "name" not in meta:
                continue
            sources.append(FilterSource(path, meta["name"], True, meta.get("lastUpdate", ""),
                                        meta.get("filterVersion", meta.get("version", "")),
                                        active=active == path.name))
    for source in sources:
        if not source.updated:
            try:
                source.updated = str(int(source.path.stat().st_mtime))
            except OSError:
                pass
    sources.sort(key=lambda source: (not source.active, source.runbook, source.online, source.name.casefold()))
    return sources
