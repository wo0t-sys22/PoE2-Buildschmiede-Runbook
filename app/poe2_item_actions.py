"""Item clipboard interoperability and official Path of Exile 2 trade searches."""

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from functools import lru_cache
import base64
import gzip
from http.client import HTTPSConnection, HTTPException
import json
from math import ceil, isfinite
from pathlib import Path
import re
from threading import Lock, Thread
from time import monotonic, sleep
from urllib.parse import quote, urlencode

from poe2_affix_catalog import AffixFilters, profile_keys
from poe2_build_items import (NUMBERS, RANGE, RARITY_HEADER, RUNE_LINE, SECTIONS, SOCKET_LINE,
                              _gear_data, _items, _parsed_source, _socketed_lines, canonical_base, game_base, imported_runes,
                              item_card)
from poe2_item_craft import english_imported_stats
from poe2_lexicon import catalogue, german_stat_translations
from poe2_overlay_version import BUILD_LABEL


TRADE_HOST = "www.pathofexile.com"
TRADE_SITE = f"https://{TRADE_HOST}/trade2/search/poe2"
TRADE_LEAGUE_PATH = "/api/trade2/data/leagues"
TRADE_SEARCH_PATH = "/api/trade2/search/poe2"
TRADE_FETCH_PATH = "/api/trade2/fetch"
MARKET_PRICE_UNITS = ("exalted", "divine", "chaos", "annul")
# Official Trade options: seller status, listing age and rarity.
MARKET_STATUSES = ("securable", "available", "onlineleague", "online", "any")
MARKET_LISTED = ("1hour", "3hours", "12hours", "1day", "3days", "1week", "2weeks", "1month", "2months")
MARKET_RARITIES = ("normal", "magic", "rare", "nonunique")
# Prefixes and suffixes each rarity can hold.
AFFIX_LIMITS = {"normal": 0, "magic": 1, "rare": 3}
# Item states the game prints on their own line; each is also a Trade filter (misc_filters).
MARKET_STATES = {"corrupted": ("Corrupted", "Verderbt"), "twice_corrupted": ("Twice Corrupted", "Doppelt verderbt"),
                 "sanctified": ("Sanctified", "Geheiligt")}
STATE_LINES = {name.casefold(): key for key, names in MARKET_STATES.items() for name in names}
# Modifier headers of advanced item text (Ctrl+Alt+C), e.g. { Präfix-Modifikator "Blauer" (Level: 4) — Mana }.
ADVANCED_HEADER = re.compile(r'^\{\s*(?P<kind>[^"{}()—]+?)\s*(?:"(?P<name>[^"{}]*)"\s*)?'
                             r'(?:\((?:Level|Tier|Stufe):\s*\d+\)\s*)?(?:\((?:Rang|Rank):\s*\d+\)\s*)?(?:—[^{}]*)?\}$')
ROLL = re.compile(r"(?P<value>[+-]?\d+(?:\.\d+)?)(?:\((?P<low>[+-]?\d+(?:\.\d+)?)\s*[-–—]\s*(?P<high>[+-]?\d+(?:\.\d+)?)\))?")
MAX_OFFER_BYTES = 2_000_000
# GGG's search returns up to 100 listing IDs; one fetch reads ten of them.
OFFER_PAGE_SIZE = 10
MAX_OFFER_IDS = 100
# Search IDs are base64 text since 1.0 (H4sI…), listing IDs 64 hex digits.
TRADE_SEARCH_ID = re.compile(r"[A-Za-z0-9+/=_-]{1,2048}")
TRADE_LISTING_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
# Longest pause before a request that GGG's limits still allow; a longer one answers "busy".
TRADE_WAIT = 2.0
# Share of each GGG limit the Runbook uses. Half leaves room for the trade site or another tool on the same IP
# and keeps GGG's penalties (30 minutes for 30 searches in 5 minutes) far away. Raise it only after live experience.
TRADE_BUDGET = 0.5
# Added to every window: GGG counts a request when it arrives, a little after it left here.
TRADE_LATENCY = 1.0
# Pause after a failed answer without Retry-After: 401/403 can mean a block, 5xx maintenance or overload.
TRADE_BACKOFF = {401: 300, 403: 300}
TRADE_SERVER_BACKOFF = 60
# Price IDs of the Trade API and the names the market art knows them by.
TRADE_CURRENCIES = {
    "exalted": "Exalted Orb", "divine": "Divine Orb", "chaos": "Chaos Orb", "annul": "Orb of Annulment",
    "alch": "Orb of Alchemy", "regal": "Regal Orb", "vaal": "Vaal Orb", "mirror": "Mirror of Kalandra",
    "chance": "Orb of Chance", "artificers": "Artificer's Orb", "transmute": "Orb of Transmutation",
    "aug": "Orb of Augmentation",
}
# Keyword markup of the Trade API: [Resistances|Cold Resistance] reads "Cold Resistance", [Quality] "Quality".
TRADE_MARKUP = re.compile(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]|<<[^<>]*>>")
TRADE_FRAMES = {0: "Normal", 1: "Magic", 2: "Rare", 3: "Unique", 9: "Relic"}
# Without GGG's live list: the 1.0 launch league from 11 December 2026. The live list replaces it once it loads.
OFFLINE_TRADE_LEAGUES = ("Conquerors of Wraeclast", "HC Conquerors of Wraeclast", "Standard", "Hardcore")
TRADE_STATS = Path(__file__).with_name("poe2_trade_stats.json.gz")
RARITIES = {"normal": "Normal", "magic": "Magic", "rare": "Rare", "unique": "Unique", "relic": "Relic"}
GAME_TAG = re.compile(r" (?P<tag>\((?:implicit|enchant|rune|fractured|crafted|desecrated|mutated)\))$")
NUMERIC = re.compile(r"[+-]?\d+(?:\.\d+)?")
LOCAL_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
ADVANCED_ROLL = re.compile(r"(?<=\d)" + RANGE.pattern)
TRADE_CATEGORY = {
    "Amulet": "accessory.amulet", "Belt": "accessory.belt", "Ring": "accessory.ring",
    "Body Armour": "armour.chest", "Helmet": "armour.helmet", "Gloves": "armour.gloves",
    "Boots": "armour.boots", "Shield": "armour.shield", "Focus": "armour.focus",
    "Buckler": "armour.buckler", "Quiver": "armour.quiver",
    "Bow": "weapon.bow", "Crossbow": "weapon.crossbow", "Claw": "weapon.claw",
    "Dagger": "weapon.dagger", "Spear": "weapon.spear", "Flail": "weapon.flail",
    "Talisman": "weapon.talisman", "Staff": "weapon.staff", "Quarterstaff": "weapon.warstaff",
    "Warstaff": "weapon.warstaff", "Wand": "weapon.wand", "Sceptre": "weapon.sceptre",
    "One Hand Sword": "weapon.onesword", "One Hand Axe": "weapon.oneaxe", "One Hand Mace": "weapon.onemace",
    "Two Hand Sword": "weapon.twosword", "Two Hand Axe": "weapon.twoaxe", "Two Hand Mace": "weapon.twomace",
    "Charm": "flask.charm", "Life Flask": "flask.life", "Mana Flask": "flask.mana", "Jewel": "jewel",
}
MARKET_CLASS_NAMES = {
    "accessory.amulet": ("Amulette", "amulets"), "accessory.belt": ("Gürtel", "belts"),
    "accessory.ring": ("Ringe", "rings"), "armour.chest": ("Körperrüstungen", "body armours"),
    "armour.helmet": ("Helme", "helmets"), "armour.gloves": ("Handschuhe", "gloves"),
    "armour.boots": ("Stiefel", "boots"), "armour.shield": ("Schilde", "shields"),
    "armour.focus": ("Fokusse", "foci"), "armour.buckler": ("Faustschilde", "bucklers"),
    "armour.quiver": ("Köcher", "quivers"), "weapon.bow": ("Bögen", "bows"),
    "weapon.crossbow": ("Armbrüste", "crossbows"), "weapon.claw": ("Klauen", "claws"),
    "weapon.dagger": ("Dolche", "daggers"), "weapon.spear": ("Speere", "spears"),
    "weapon.flail": ("Flegel", "flails"), "weapon.talisman": ("Talismane", "talismans"),
    "weapon.staff": ("Stäbe", "staves"), "weapon.warstaff": ("Kampfstäbe", "quarterstaves"),
    "weapon.wand": ("Zauberstäbe", "wands"), "weapon.sceptre": ("Zepter", "sceptres"),
    "weapon.onesword": ("Einhandschwerter", "one hand swords"), "weapon.oneaxe": ("Einhandäxte", "one hand axes"),
    "weapon.onemace": ("Einhandstreitkolben", "one hand maces"),
    "weapon.twosword": ("Zweihandschwerter", "two hand swords"), "weapon.twoaxe": ("Zweihandäxte", "two hand axes"),
    "weapon.twomace": ("Zweihandstreitkolben", "two hand maces"), "flask.charm": ("Phiolen", "charms"),
    "flask.life": ("Lebensfläschchen", "life flasks"), "flask.mana": ("Manafläschchen", "mana flasks"),
    "jewel": ("Juwelen", "jewels"),
}
EQUIPMENT_FILTERS = {"Armour": "ar", "Evasion Rating": "ev", "Evasion": "ev", "Energy Shield": "es",
                     "Spirit": "spirit", "Block Chance": "block"}
PSEUDO_PATTERNS = {
    "# to maximum life": "+# total maximum Life",
    "# to maximum mana": "+# total maximum Mana",
    "# to strength": "+# total Strength",
    "# to dexterity": "+# total Dexterity",
    "# to intelligence": "+# total Intelligence",
    "#% to fire resistance": "+#% total Elemental Resistance",
    "#% to cold resistance": "+#% total Elemental Resistance",
    "#% to lightning resistance": "+#% total Elemental Resistance",
    "#% to all elemental resistances": "+#% total Elemental Resistance",
}


def trade_league_name(value):
    name = value.strip() if isinstance(value, str) else ""
    return name if len(name) <= 100 and name.isprintable() else ""


def _download_trade_leagues():
    """Read public trade league IDs in the order shown by the PoE2 trade site."""
    limit = 64 * 1024
    try:
        with closing(HTTPSConnection(TRADE_HOST, timeout=4)) as connection:
            connection.request("GET", TRADE_LEAGUE_PATH, headers={
                "Accept": "application/json", "User-Agent": f"Buildschmiede Runbook/{BUILD_LABEL}",
            })
            response = connection.getresponse()
            if response.status != 200:
                return ()
            body = response.read(limit + 1)
        if len(body) > limit:
            return ()
        data = json.loads(body)
    except (OSError, HTTPException, ValueError, RecursionError):
        return ()
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return ()
    return tuple(dict.fromkeys(name for row in data["result"]
                               if isinstance(row, dict) and row.get("realm") == "poe2"
                               and (name := trade_league_name(row.get("id")))))


class TradeLeagues:
    """Refresh once in the background and reuse the last list for every dialog."""

    def __init__(self):
        self._leagues = OFFLINE_TRADE_LEAGUES
        self.live = False  # True once GGG's list arrived: then a missing league has really ended
        self._refresh_at = 0
        self._pending = False
        self._lock = Lock()

    def snapshot(self, *, refresh=False):
        with self._lock:
            start = refresh and not self._pending and monotonic() >= self._refresh_at
            self._pending = self._pending or start
            result = self._leagues, self._pending
        if start:
            Thread(target=self._refresh, daemon=True).start()
        return result

    def _refresh(self):
        leagues = _download_trade_leagues()
        with self._lock:
            if leagues:
                self._leagues = leagues
                self.live = True
            self._refresh_at = monotonic() + (3600 if leagues else 900)
            self._pending = False


trade_leagues = TradeLeagues()


def _raw_item(gear):
    raw = gear.get("sourceText")
    return raw.strip().replace("\r\n", "\n") if isinstance(raw, str) else ""


@lru_cache(maxsize=1)
def _english_stat_patterns():
    reverse = defaultdict(dict)
    general = catalogue()["germanRollPatterns"]
    for english, german in general.items():
        if english.count("#") == german.count("#"):
            reverse[_comparison_text(german)][_comparison_text(english)] = english
    for english, german in german_stat_translations().items():
        if RANGE.search(english) and RANGE.search(german):
            if len(RANGE.findall(english)) != len(RANGE.findall(german)):
                continue
            english, german = RANGE.sub("#", english), RANGE.sub("#", german)
        if english.count("#") == german.count("#"):
            reverse[_comparison_text(german)][_comparison_text(english)] = english
    return {german: next(iter(options.values())) for german, options in reverse.items() if len(options) == 1}


def _known_english_stat(line, patterns):
    if RANGE.search(line):
        return line
    if known := patterns.get(_comparison_text(line)):
        return known
    template = patterns.get(_comparison_text(LOCAL_NUMBER.sub("#", line)))
    rolls = LOCAL_NUMBER.findall(line)
    if not template or template.count("#") != len(rolls):
        return line
    values = iter(rolls)

    def substitute(match):
        value = next(values).replace(",", ".")
        return "+" + value if match[0].startswith("+") and value[0] not in "+-" else value

    return re.sub(r"\+?#", substitute, template)


def _english_sections(gear, card, base):
    raw = _raw_item(gear)
    if not raw:
        sections = dict(card.sections)
        return {key: list(sections.get(labels[1], ())) for key, labels in SECTIONS.items()}
    lines = []
    header_group = ""
    for line in raw.splitlines():
        plain = line.strip()
        if header := ADVANCED_HEADER.match(plain):
            header_group = _header_traits(header["kind"])[1]
        elif not plain or plain.startswith(("--", "{")):
            header_group = ""
        state = STATE_LINES.get(plain.casefold())
        if re.fullmatch(r"[^{}:]+:", plain) or state == "sanctified":
            # Section captions such as "Anforderungen:" and states the item card does not list are no modifiers.
            continue
        if state == "twice_corrupted":
            line = "Corrupted"
        elif match := GAME_TAG.search(line):
            # The older PoB exporter uses braces; character clipboard text uses suffixes.
            line = "{" + match["tag"][1:-1] + "}" + line[:match.start()]
        elif header_group in ("implicit", "enchant", "rune") and not header:
            # Advanced item text names the kind in the header above the line.
            line = "{" + header_group + "}" + line
        lines.append(line)
    normalized = {**gear, "sourceText": "\n".join(lines)}
    affixes = []
    groups = _parsed_source(normalized, card.title, base, affix_rows=affixes)
    german = re.search(r"^Seltenheit:", raw, re.M | re.I)
    verified = english_imported_stats(normalized, affixes) if german else {}
    if german:
        patterns = _english_stat_patterns()
        for key in ("explicit", "desecrated", "implicit", "rune", "enchant"):
            for line in groups[key]:
                verified.setdefault((key, line), _known_english_stat(line, patterns))
            groups[key] = [verified.get((key, line), line) for line in groups[key]]
    for _, group, line, tags in affixes:
        flag = next((tag for tag in tags if tag in ("crafted", "fractured", "mutated")), None)
        canonical = verified.get((group, line), line)
        if flag and group == "explicit" and canonical in groups[group]:
            groups[group].remove(canonical)
            groups[flag].append(canonical)
    groups["rune"].extend(_socketed_lines(gear, imported_runes(gear)))
    return groups


def item_clipboard_text(gear):
    """Keep original English item text when available, or emit a PoB clipboard item."""
    raw = _raw_item(gear)
    header = RARITY_HEADER.search(raw)
    if header and header[0].startswith("Rarity:") and header[1].casefold() in RARITIES and (
            not gear.get("editedImport") and not gear.get("socketed")):
        prefix = raw[:header.start()].strip()
        if not prefix or (prefix.startswith("Item Class:") and "\n" not in prefix):
            return raw

    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    base_record = _gear_data()["bases"].get(base, {})
    if not base or (not base_record and base not in _items()):
        return ""

    groups = _english_sections(gear, card, base)
    modifier_groups = ("explicit", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured", "mutated")
    lines = [line for group in modifier_groups for line in groups.get(group, ()) if not RUNE_LINE.match(line)]
    if any(RANGE.search(line) or "#" in line for line in lines):
        return ""  # A catalogue roll range is insufficient to export a concrete item.
    rarity = card.rarity
    if rarity == "unknown" and raw and not header and not gear.get("rarity"):
        first_line = raw.split("\n", 1)[0].strip()
        if canonical_base(first_line) == base and lines and all(_known_guide_stat(line) for line in lines):
            # Game build exports give the base and exact mod values but omit the original rarity.
            rarity = base_record.get("rarity")
    if rarity not in RARITIES:
        return ""
    result = [f"Rarity: {RARITIES[rarity]}"]
    if rarity in ("rare", "unique", "relic"):
        result.extend([card.title, base])
    else:
        result.append(base)

    properties = []
    for line in groups.get("properties", ()):
        if not line.startswith(("Item Level:", "Rune:")) and (
                not gear.get("editedImport") or line.startswith("Quality:")):
            properties.append(line)
    if properties:
        result.extend(["--------", *properties])
    requirements = []
    attributes = []
    for line in groups.get("requirements", ()):
        for word, internal, short in (("Level", "LevelReq", "Level"), ("Strength", "StrReq", "Str"),
                                      ("Dexterity", "DexReq", "Dex"), ("Intelligence", "IntReq", "Int")):
            if re.fullmatch(rf"(?:{word} |{internal}: )\d+", line):
                amount = line.rsplit(" ", 1)[1]
                attributes.append(f"Level {amount}" if short == "Level" else f"{amount} {short}")
                break
        else:
            if line.startswith(("Requires ", "Requires:")):
                requirements.append(line.replace("Requires ", "Requires: ", 1))
    if attributes and not requirements:
        requirements.append("Requires: " + ", ".join(attributes))
    if requirements:
        result.extend(["--------", *requirements])

    runes = imported_runes(gear)
    socketed = gear.get("socketed")
    socketed = socketed if isinstance(socketed, (list, tuple)) else ()
    sockets = SOCKET_LINE.search(raw)
    socket_values = sockets[1] if sockets else ""
    socket_count = max(socket_values.count("S"), len(runes), len(socketed))
    if socket_count > socket_values.count("S"):
        socket_values = " ".join("S" for _ in range(socket_count))
    if socket_values:
        result.extend(["--------", f"Sockets: {socket_values}"])
        for index in range(socket_values.count("S")):
            name = runes[index] if index < len(runes) else ""
            selected = socketed[index] if index < len(socketed) and isinstance(socketed[index], dict) else {}
            if name != "?":
                result.append(f"Rune: {name or selected.get('name') or 'None'}")
    level = next((line for line in groups.get("properties", ()) if line.startswith("Item Level: ")), "")
    if not level and type(gear.get("level")) is int:
        level = f"Item Level: {gear['level']}"
    if level:
        result.extend(["--------", level])
    for group, suffix in (("enchant", " (enchant)"), ("rune", " (rune)"), ("implicit", " (implicit)")):
        modifiers = [line + suffix for line in groups.get(group, ()) if not RUNE_LINE.match(line)]
        if modifiers:
            result.extend(["--------", *modifiers])
    modifiers = [line + (f" ({group})" if group != "explicit" else "")
                 for group in ("explicit", "desecrated", "crafted", "fractured", "mutated")
                 for line in groups.get(group, ())]
    if modifiers:
        result.extend(["--------", *modifiers])
    if groups.get("status"):
        result.extend(["--------", *groups["status"]])
    return "\n".join(result)


def _stat_template(value):
    return " ".join(NUMBERS.sub("#", value).casefold().replace("+#", "#").split())


@lru_cache(maxsize=1)
def _gear_stat_templates():
    return {_stat_template(line) for family in _gear_data()["tiers"].values()
            for tier in family.values() for line in tier}


def _known_guide_stat(line):
    template = _stat_template(line)
    return template in _gear_stat_templates() or template in _trade_stats()


def _comparison_text(value):
    return re.sub(r"\+(?=[#\d])", "", " ".join(value.casefold().split()))


@lru_cache(maxsize=2048)
def _trade_matcher(template):
    return re.compile(re.escape(_comparison_text(template)).replace(r"\#", NUMERIC.pattern))


@lru_cache(maxsize=1)
def _trade_stats():
    index = defaultdict(dict)
    try:
        with gzip.open(TRADE_STATS, "rt", encoding="utf-8") as file:
            stats = json.load(file)["stats"]
    except (OSError, ValueError, KeyError):
        return index
    for ident, name in stats:
        entries = index[_stat_template(name)]
        group = ident.split(".", 1)[0]
        entries[group] = (*entries.get(group, ()), (ident, name))
    return index


@dataclass(frozen=True)
class TradeFilter:
    id: str
    text: str
    value: str = ""
    group: str = "stat"
    selected: bool = False
    alternatives: tuple[str, ...] = ()
    inverted: bool = False


@dataclass(frozen=True)
class TradeItem:
    title: str
    base: str
    category: str
    unique: str
    filters: tuple[TradeFilter, ...]
    unmatched: int
    league: str
    market_modifiers: tuple[tuple[str, str], ...] | None = None
    item_level: int | None = None
    required_level: int | None = None
    rarity: str = ""
    # "corrupted", "twice_corrupted" and "sanctified" as the item text states them.
    states: tuple[str, ...] = ()
    # (group, side, affix name, corrupted, line) for each modifier line below an advanced header.
    headers: tuple[tuple[str, str, str, bool, str], ...] = ()


def _header_traits(kind):
    """Side, modifier group and corruption named by an advanced modifier header."""
    text = kind.casefold()
    side = "Prefix" if "präfix" in text or "prefix" in text else "Suffix" if "suffix" in text else ""
    group = ("implicit" if "implizit" in text or "implicit" in text else
             "enchant" if any(word in text for word in ("verstärkung", "enhancement", "verzauber", "enchant")) else
             "rune" if "rune" in text else "explicit")
    return side, group, "verderb" in text or "corrupt" in text


def market_item_states(text):
    """Trade states of an item text: twice corrupted stands in for corrupted."""
    found = {STATE_LINES[line.strip().casefold()] for line in text.splitlines() if line.strip().casefold() in STATE_LINES}
    if "twice_corrupted" in found:
        found.discard("corrupted")
    return tuple(state for state in MARKET_STATES if state in found)


def _advanced_headers(raw):
    """(group, side, affix name, corrupted, line) for the modifier lines of advanced item text."""
    rows, current = [], None
    for line in raw.splitlines():
        line = line.strip()
        if header := ADVANCED_HEADER.match(line):
            current = (*_header_traits(header["kind"]), (header["name"] or "").strip())
        elif not line or line.startswith(("--", "{")):
            current = None
        elif current:
            side, group, corrupted, name = current
            rows.append((group, side, name, corrupted, GAME_TAG.sub("", line)))
    return tuple(rows)


def _trade_category(base):
    base_record = _items().get(base, {}).get("item", {})
    kind = base_record.get("type") or _gear_data()["bases"].get(base, {}).get("type")
    if kind == "Staff" and base_record.get("subType") == "Warstaff":
        kind = "Warstaff"
    return TRADE_CATEGORY.get(kind, "")


def _item_levels(gear, groups):
    """Item level and level requirement from game, website or Path of Building item text."""
    item_level = next((int(match[1]) for line in groups.get("properties", ())
                       if (match := re.fullmatch(r"Item Level: (\d+)", line))), None)
    if item_level is None and type(gear.get("level")) is int:
        item_level = gear["level"]
    required = None
    for line in groups.get("requirements", ()):
        if match := re.fullmatch(r"(?:LevelReq: |Level:? )(\d+)", line) or re.match(
                r"Requir(?:es|ements):? (?:Level|Stufe):? (\d+)\b", line):
            required = int(match[1])
            break
    return item_level, required


def item_levels(gear):
    """Levels of a listed item; unknown values are None."""
    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    return _item_levels(gear, _english_sections(gear, card, base)) if base else (None, None)


def trade_item(gear):
    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    if not base or (base not in _gear_data()["bases"] and base not in _items()):
        return None
    category = _trade_category(base)
    unique = card.title if card.rarity in ("unique", "relic") else ""
    if unique and card.title not in _gear_data()["uniques"] and _items().get(card.title, {}).get("kind") != "unique":
        unique = ""
    groups = _english_sections(gear, card, base)
    filters = []
    seen = set()
    if _raw_item(gear) and not gear.get("editedImport"):
        for line in groups.get("properties", ()):
            prop, sep, value = line.partition(": ")
            filter_id = EQUIPMENT_FILTERS.get(prop)
            match = NUMERIC.match(value)
            if sep and filter_id and match and filter_id not in seen:
                filters.append(TradeFilter(filter_id, line, match[0], "equipment", True))
                seen.add(filter_id)

    defined = _trade_stats()
    unmatched = 0
    pseudo_totals = defaultdict(Decimal)
    matched = []
    market_modifiers = []
    for group in ("explicit", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured", "mutated"):
        for line in groups.get(group, ()):
            if RUNE_LINE.match(line):
                continue
            market_modifiers.append((group, line))
            if RANGE.search(line):
                unmatched += 1
                continue
            key = _stat_template(line)
            candidates = defined.get(key, {})
            text = _comparison_text(line)
            ids = {ident for ident, name in candidates.get("explicit" if group == "mutated" else group, ())
                   if _trade_matcher(name).fullmatch(text)}
            values = NUMERIC.findall(line)
            value = values[0] if len(values) == 1 and Decimal(values[0]) > 0 else ""
            pseudo = PSEUDO_PATTERNS.get(key)
            if pseudo and value and group in ("explicit", "implicit", "desecrated", "crafted", "fractured", "mutated"):
                pseudo_totals[pseudo] += Decimal(value) * (3 if key == "#% to all elemental resistances" else 1)
            if len(ids) != 1:
                unmatched += 1
                continue
            ident = ids.pop()
            if ident not in seen:
                matched.append((TradeFilter(ident, line, value), pseudo))
                seen.add(ident)

    pseudo_enabled = set()
    for name, value in pseudo_totals.items():
        ids = [ident for ident, template in defined.get(_stat_template(name), {}).get("pseudo", ())
               if _comparison_text(template) == _comparison_text(name)]
        if len(ids) == 1:
            sign = "%" if "%" in name else ""
            display = name.replace("#" + sign, f"{value:f}{sign}")
            filters.append(TradeFilter(ids[0], display, str(value), selected=True))
            pseudo_enabled.add(name)
    for row, pseudo in matched:
        # Prefer aggregate targets where available, with a few distinct modifiers as defaults.
        selected = not unique and pseudo not in pseudo_enabled and sum(f.selected for f in filters) < 8
        filters.append(TradeFilter(row.id, row.text, row.value, selected=selected))

    raw = _raw_item(gear)
    league = re.search(r"^League: ([^\r\n]+)", raw, re.M)
    return TradeItem(card.title, base, category, unique, tuple(filters), unmatched,
                     league[1].strip() if league else "", tuple(market_modifiers), *_item_levels(gear, groups),
                     rarity=card.rarity if card.rarity in RARITIES else "", states=market_item_states(raw),
                     headers=_advanced_headers(raw))


def minimum_roll(value, percentage):
    """Return the minimum sent to Trade, or None if the filter has no minimum."""
    if not value or not percentage:
        return None
    precision = Decimal("0.01") if "." in value else Decimal("1")
    roll = Decimal(value)
    minimum = (roll * percentage / 100).quantize(precision, rounding=ROUND_FLOOR)
    if not minimum and roll > 0:
        minimum = min(roll, precision)
    return int(minimum) if precision == 1 else float(minimum)


def trade_url(item, league, selected, percentage=80, *, exact_base=True):
    """Build the percent-encoded search URL used by the official website."""
    league = trade_league_name(league)
    if not league:
        raise ValueError("invalid_league")
    if not 0 <= percentage <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}], "filters": {}}
    if exact_base or not item.category or item.unique:
        query["type"] = item.base
    else:
        query["filters"]["type_filters"] = {"filters": {"category": {"option": item.category}}}
    if item.unique:
        query["name"] = item.unique
    equipment = {}
    for row in item.filters:
        if row.id not in selected:
            continue
        minimum = minimum_roll(row.value, percentage)
        limit = {"min": minimum} if minimum is not None else {}
        if row.group == "equipment":
            if limit:
                equipment[row.id] = limit
        else:
            ident, separator, option = row.id.partition("|")
            if separator:
                limit = {"option": int(option) if option.isdecimal() else option}
            query["stats"][0]["filters"].append({"id": ident, **({"value": limit} if limit else {})})
    if equipment:
        query["filters"]["equipment_filters"] = {"filters": equipment}
    payload = {"query": query, "sort": {"price": "asc"}}
    return f"{TRADE_SITE}/{quote(league, safe='')}?{urlencode({'q': json.dumps(payload, separators=(',', ':'))})}"


def _market_base_name(name):
    plain = re.sub(r" \([^()]+\)$", "", name)
    if plain != name and plain in _gear_data()["bases"] and _trade_category(plain) == _trade_category(name):
        return plain
    return name


@lru_cache(maxsize=128)
def market_trade_bases(item, language):
    """Return selectable Trade bases and their display labels for the item's class."""
    names = _gear_data()["deNames"] if language == "de" else {}
    def label(base):
        return names.get(base) or (_items().get(base, {}).get("de") if language == "de" else "") or base

    if not item.category or item.unique:
        return ((item.base, label(item.base)),)
    bases = {_market_base_name(base) for base, record in _gear_data()["bases"].items()
             if record.get("release") != "unreleased" and _trade_category(base) == item.category}
    bases.add(_market_base_name(item.base))
    labels = sorted(((base, label(base)) for base in bases), key=lambda option: (option[1].casefold(), option[0]))
    german, english = MARKET_CLASS_NAMES[item.category]
    return (("", f"Alle {german}" if language != "en" else f"All {english}"), *labels)


@lru_cache(maxsize=1)
def _market_stat_patterns():
    index = defaultdict(list)
    for row in _gear_data().get("marketStatPatterns", ()):
        english, german, references, option, inverted = row
        for spelling in dict.fromkeys((english, german)):
            if spelling:
                index[_stat_template(spelling)].append((spelling, references, option, bool(inverted)))
    return index


def _market_roll_text(line):
    return ADVANCED_ROLL.sub("", line.replace("−", "-"))


def _market_modifier(group, printed, category):
    line = RANGE.sub("1", _market_roll_text(printed))
    key = _stat_template(line)
    group = "explicit" if group == "mutated" else group
    text = _comparison_text(line)
    direct = {ident for ident, pattern in _trade_stats().get(key, {}).get(group, ())
              if _trade_matcher(pattern).fullmatch(text)}
    curated = {(refs[group], option, inverted) for pattern, refs, option, inverted in _market_stat_patterns().get(key, ())
               if group in refs and _trade_matcher(pattern).fullmatch(text)}
    if category == "weapon.sceptre" and key in ("#% increased spirit", "#% erhöhter wille"):
        candidates = direct | {ident for ident, _, _ in curated}
        if len(candidates) > 1:
            ids = tuple(sorted(candidates))
            return TradeFilter(ids[0], printed, selected=True, alternatives=ids)
    if len(direct) == 1:
        ident = next(iter(direct))
        curated = {row for row in curated if row[0] == ident}
        if not curated:
            return TradeFilter(ident, printed, selected=True)
    if len(curated) != 1:
        return None
    ident, option, inverted = next(iter(curated))
    key = f"{ident}|{option}" if option is not None else ident
    return TradeFilter(key, printed, selected=True, inverted=inverted)


@lru_cache(maxsize=128)
def market_trade_filters(item):
    """Expose the actual item modifiers supported by the marketplace proxy."""
    if item.market_modifiers is None:
        return tuple(TradeFilter(row.id, row.text, row.value, row.group, not item.unique)
                     for row in item.filters if row.group == "stat" and not row.id.startswith("pseudo."))
    filters = {}
    for group, line in item.market_modifiers:
        if row := _market_modifier(group, line, item.category):
            filters.setdefault(row.id, replace(row, selected=False) if item.unique else row)
    return tuple(filters.values())


@lru_cache(maxsize=64)
def _affix_lines(base):
    """(side, base section, English line, German line) for each prefix and suffix the affix database lists."""
    profiles = catalogue().get("profiles", {})
    rows = []
    for key in profile_keys(AffixFilters(base=base), profiles):
        for _, section, families in profiles[key][4]:
            side = next((side for side in ("Prefix", "Suffix") if section.endswith(side)), "")
            if not side:
                continue
            for _, variants in families:
                for variant in variants:
                    english, german = variant[4], variant[5] or variant[4]
                    rows.extend((side, section.startswith("Base "), line, german[index] if index < len(german) else line)
                                for index, line in enumerate(english))
    return tuple(rows)


def _roll_bounds(line):
    """(low, high) for each number of a database line; a fixed number is its own range."""
    bounds = []
    for match in NUMBERS.finditer(line):
        if match[1] is not None:
            bounds.append(tuple(sorted((Decimal(match[1]), Decimal(match[2])))))
        else:
            bounds.append((Decimal(match[0]),) * 2)
    return tuple(bounds)


@lru_cache(maxsize=64)
def _affix_index(base):
    """{English or German stat template: [(side, ordinary pool, tier, affix names, roll bounds)]} for the base."""
    profiles = catalogue().get("profiles", {})
    index = defaultdict(list)
    for key in profile_keys(AffixFilters(base=base), profiles):
        for _, section, families in profiles[key][4]:
            side = next((side for side in ("Prefix", "Suffix") if section.endswith(side)), "")
            if not side:
                continue
            for _, variants in families:
                for variant in variants:
                    names = frozenset(name.casefold() for name in (*variant[2], *variant[3]))
                    english, german = variant[4], variant[5] or variant[4]
                    for position, line in enumerate(english):
                        entry = (side, section.startswith("Base "), variant[0], names, _roll_bounds(line))
                        spellings = {line, german[position] if position < len(german) else line}
                        for template in {_stat_template(spelling) for spelling in spellings}:
                            index[template].append(entry)
    return index


def _affix_template(line):
    return _stat_template(re.sub(r"(?<=\d),(?=\d)", ".", _market_roll_text(line)))


@lru_cache(maxsize=64)
def _affix_sides(base):
    sides = {}
    for template, entries in _affix_index(base).items():
        options = {entry[0] for entry in entries}
        if len(options) > 1:
            # The same text as prefix and suffix: the ordinary affix pool decides.
            options = {entry[0] for entry in entries if entry[1]} or options
        sides[template] = next(iter(options)) if len(options) == 1 else ""
    return sides


def market_affix_side(item, line):
    """"Prefix" or "Suffix" for an explicit modifier line of the item's base, or "" if the database cannot tell."""
    return _affix_sides(item.base).get(_affix_template(line), "")


def _affix_tier(base, line, side="", name=""):
    """The database tier (1 is best) of a rolled modifier line, or None if the roll fits no single tier."""
    entries = [entry for entry in _affix_index(base).get(_affix_template(line), ()) if not side or entry[0] == side]
    if name:
        named = {entry[2] for entry in entries if name.casefold() in entry[3]}
        if len(named) == 1:
            return named.pop()
    rolls = [(Decimal(match["value"]), (Decimal(match["low"]), Decimal(match["high"])) if match["low"] else None)
             for match in ROLL.finditer(re.sub(r"(?<=\d),(?=\d)", ".", line.replace("−", "-")))]
    fitting = [entry for entry in entries if len(entry[4]) == len(rolls) and all(
        tuple(sorted(bounds)) == limits if bounds else limits[0] <= value <= limits[1]
        for (value, bounds), limits in zip(rolls, entry[4]))]
    # The ordinary affix pool first; essences and other sources have tiers of their own.
    tiers = {entry[2] for entry in fitting if entry[1]} or {entry[2] for entry in fitting}
    return tiers.pop() if len(tiers) == 1 else None


@lru_cache(maxsize=128)
def market_affix_details(item):
    """{filter id: (section, tier)} for the item's trade filters.

    Section is "implicit", "Prefix", "Suffix" or "other". Tier is the database tier (1 is best), "implicit",
    "corrupted" or "sanctified" for rows the database does not rank, None if it cannot tell, or "" for runes.
    """
    headers = {}
    for group, side, name, corrupted, line in item.headers:
        if row := _market_modifier(group, line, item.category):
            headers.setdefault(row.id, (side, name, corrupted, line))
    details = {}
    for row in market_trade_filters(item):
        group = row.id.partition(".")[0]
        side, name, corrupted, line = headers.get(row.id, ("", "", False, row.text))
        if group == "implicit":
            details[row.id] = ("implicit", "corrupted" if corrupted else "implicit")
        elif group in ("explicit", "desecrated", "crafted", "fractured", "mutated"):
            side = side or market_affix_side(item, line)
            tier = _affix_tier(item.base, line, side, name) if side else None
            if tier is None:
                # A sanctified roll can leave every tier range.
                tier = "corrupted" if corrupted else "sanctified" if "sanctified" in item.states else None
            details[row.id] = (side or "other", tier)
        else:
            details[row.id] = ("other", "corrupted" if corrupted or group == "enchant" and any(
                state in item.states for state in ("corrupted", "twice_corrupted")) else "")
    return details


@lru_cache(maxsize=64)
def market_affix_choices(item, side, language):
    """Trade filters for the modifiers the affix database lists for the item's base on one side."""
    lines = {}
    for row_side, _, english, german in _affix_lines(item.base):
        if row_side == side:
            lines.setdefault(_stat_template(english), (english, german))
    choices = {}
    for english, german in lines.values():
        row = _market_modifier("explicit", english, item.category)
        if row is None or "|" in row.id or row.alternatives or row.id in choices:
            continue
        label = " ".join(RANGE.sub("#", english if language == "en" else german).split())
        choices[row.id] = TradeFilter(row.id, label, selected=True)
    # Sorted by their words, so "+# to maximum Life" stands among the other "maximum" lines.
    return tuple(sorted(choices.values(), key=lambda row: re.sub(r"^[^a-zäöü]+", "", row.text.casefold())))


def market_trade_unmatched(item):
    return (len(item.market_modifiers) - len(market_trade_filters(item))
            if item.market_modifiers is not None else item.unmatched)


def _market_number(value):
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).replace(",", "."))
        if not number.is_finite() or not isfinite(float(number)):
            raise ValueError("invalid_value")
    except (InvalidOperation, OverflowError) as error:
        raise ValueError("invalid_value") from error
    return number


def _market_json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def market_trade_bounds(row, tolerance=10):
    """Apply the website's symmetric tolerance, rounded inward to the displayed precision."""
    if "|" in row.id:
        return None, None
    percent = _market_number(tolerance)
    if percent is None or not 0 <= percent <= 100:
        raise ValueError("invalid_percentage")
    # Advanced clipboard text can attach the tier bounds to an already rolled value.
    printed = _market_roll_text(row.text)
    ranges = RANGE.findall(printed)
    if len(ranges) == 1:
        lower, upper = map(Decimal, ranges[0])
        if row.inverted:
            lower, upper = -upper, -lower
        return _market_json_number(lower), _market_json_number(upper)
    numbers = NUMERIC.findall(printed)
    if ranges or not numbers:
        return None, None
    roll = sum(map(Decimal, numbers)) / len(numbers)
    if row.inverted:
        roll = -roll
    places = 2 if len(numbers) > 1 else len(numbers[0].partition(".")[2])
    precision = Decimal(1).scaleb(-places)
    delta = abs(roll) * percent / 100
    minimum = (roll - delta).quantize(precision, rounding=ROUND_CEILING)
    maximum = (roll + delta).quantize(precision, rounding=ROUND_FLOOR)
    return _market_json_number(minimum), _market_json_number(maximum)


def _market_bounds(minimum, maximum):
    lower, upper = _market_number(minimum), _market_number(maximum)
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("invalid_bounds")
    return {key: _market_json_number(value) for key, value in (("min", lower), ("max", upper)) if value is not None}


def market_level_bounds(levels):
    """Trade bounds for an optional (minimum, maximum) character or item level range."""
    lower, upper = levels or (None, None)
    bounds = _market_bounds(lower, upper)
    if any(value != int(value) or not 1 <= value <= 100 for value in bounds.values()):
        raise ValueError("invalid_level")
    return bounds


def market_search_payload(item, selected, tolerance=10, *, base=None, status="any", bounds=None,
                          currency="", minimum=None, maximum=None, sort="asc", item_level=None,
                          required_level=None, rarity="", listed="", extra=(), states=()):
    """Build the same trade query for marketplace results and the official Trade link.

    `extra` holds filters the player added from the affix database; they are always selected.
    `states` asks for listings that are corrupted, twice corrupted or sanctified like the item.
    """
    if (status not in MARKET_STATUSES or sort not in ("asc", "desc") or rarity and rarity not in MARKET_RARITIES
            or listed and listed not in MARKET_LISTED or any(state not in MARKET_STATES for state in states)):
        raise ValueError("invalid_search")
    percent = _market_number(tolerance)
    if percent is None or not 0 <= percent <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": status}, "stats": [{"type": "and", "filters": []}]}
    names = dict(market_trade_bases(item, "en"))
    exact = next(iter(names)) if base is None else base
    if exact not in names:
        raise ValueError("invalid_base")
    if exact:
        query["type"] = _market_base_name(exact)
    if item.unique:
        query["name"] = item.unique
    filters = {}
    type_filters = {}
    if item.category and not item.unique:
        type_filters["category"] = {"option": item.category}
    if rarity and not item.unique:
        type_filters["rarity"] = {"option": rarity}
    if item_level := market_level_bounds(item_level):
        type_filters["ilvl"] = item_level
    if type_filters:
        filters["type_filters"] = {"filters": type_filters}
    if required_level := market_level_bounds(required_level):
        filters["req_filters"] = {"filters": {"lvl": required_level}}
    trade_filters = {}
    if currency:
        if currency not in MARKET_PRICE_UNITS:
            raise ValueError("invalid_currency")
        price = _market_bounds(minimum, maximum)
        if any(value < 0 for value in price.values()):
            raise ValueError("invalid_price")
        trade_filters["price"] = {"option": currency, **price}
    if listed:
        trade_filters["indexed"] = {"option": listed}
    if trade_filters:
        filters["trade_filters"] = {"filters": trade_filters}
    if states:
        filters["misc_filters"] = {"filters": {state: {"option": "true"} for state in states}}
    if filters:
        query["filters"] = filters
    added = {row.id for row in extra}
    for row in (*(row for row in market_trade_filters(item) if row.id not in added), *extra):
        if row.id not in selected and row.id not in added:
            continue
        ident, separator, option = row.id.partition("|")
        if separator:
            value = {"option": int(option) if option.isdecimal() else option}
        else:
            override = bounds.get(row.id) if bounds else None
            limits = override if override is not None else market_trade_bounds(row, percent)
            value = _market_bounds(*limits)
        if row.alternatives:
            query["stats"].append({"type": "count", "value": {"min": 1}, "filters": [
                {"id": alternative, **({"value": value} if value else {})} for alternative in row.alternatives
            ]})
        else:
            query["stats"][0]["filters"].append({"id": ident, **({"value": value} if value else {})})
    return {"query": query, "sort": {"price": sort}}


def _market_league(value):
    name = trade_league_name(value)
    if not name or len(name.encode("utf-8")) > 90 or "/" in name or "\\" in name:
        raise ValueError("invalid_league")
    return name


# The website's crafting workbench takes the copied item from the fragment (modules/crafting/editor.js, openRunbookItem).
CRAFTER_PAGE = "https://buildschmiede.de/grundlagen/crafting-basis-itemlevel-affixe/"
CRAFTER_ITEM = "BSIT1."
CRAFTER_LIMIT = 8000


def crafter_language(language):
    return language if language in ("en", "hybrid") else "de"


def crafter_page(language="de"):
    """The website's crafting workbench without an item."""
    return f"{CRAFTER_PAGE}?{urlencode({'sprache': crafter_language(language)})}#crafting-helfer"


def crafter_url(gear, language="de"):
    """The website's crafting workbench with this item, or "" without a known base or item text.

    The item text travels gzip-packed in the fragment, so it stays in the browser and the cached page serves.
    bs_item, basis and ilvl start a workbench without that import at least on the base and item level."""
    raw = _raw_item(gear)
    text = raw if RARITY_HEADER.search(raw) and not gear.get("editedImport") and not gear.get("socketed") else (
        item_clipboard_text(gear))
    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    if not text or not base:
        return ""
    query = {"sprache": crafter_language(language), "bs_item": "1", "basis": base}
    if level := item_levels(gear)[0]:
        query["ilvl"] = str(level)
    packed = base64.urlsafe_b64encode(gzip.compress(text.encode("utf-8"), mtime=0)).decode("ascii").rstrip("=")
    fragment = f"crafting-helfer&item={CRAFTER_ITEM}{packed}" if len(packed) <= CRAFTER_LIMIT else "crafting-helfer"
    return f"{CRAFTER_PAGE}?{urlencode(query)}#{fragment}"


def market_trade_url(league, payload):
    query = urlencode({"q": json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))})
    return f"{TRADE_SITE}/{quote(_market_league(league), safe='')}?{query}"


@dataclass(frozen=True)
class TradeOffer:
    id: str
    text: str
    sockets: tuple[str | None, ...]
    amount: float
    currency: str
    online: bool
    trade_url: str


@dataclass(frozen=True)
class TradeOfferCursor:
    """The next page of a GGG search: its ID and the listing IDs it found, read ten at a time."""
    league: str
    search_id: str
    ids: tuple[str, ...]
    offset: int


@dataclass(frozen=True)
class TradeOfferPage:
    offers: tuple[TradeOffer, ...]
    next_cursor: TradeOfferCursor | None


class TradeOfferError(ValueError):
    """Service error suitable for a localized message at the existing Trade button."""

    def __init__(self, code, retry_after=None):
        self.code = code
        # Whole seconds until GGG accepts the next request, where known.
        self.retry_after = retry_after
        super().__init__(code)


def _rate_triples(value):
    """Read "5:10:60,15:60:300" from an X-Rate-Limit header as (hits, seconds, penalty) triples."""
    triples = []
    for part in value.split(",") if isinstance(value, str) else ():
        numbers = part.strip().split(":")
        if len(numbers) == 3 and all(number.isdecimal() for number in numbers):
            triples.append(tuple(int(number) for number in numbers))
    return triples


class TradeRateLimit:
    """Keep one of GGG's request policies well below its published limits and honour its penalties.

    Every request is counted here before it leaves. The answer's X-Rate-Limit headers then replace the
    limits and report the hits GGG counted for this IP, including those of other tools and the browser.
    The Runbook uses only TRADE_BUDGET of each limit and pads each window by TRADE_LATENCY.
    """

    def __init__(self, rules):
        self.rules = tuple(rules)
        self._sent = []
        self._blocked_until = 0.0
        self._lock = Lock()

    @staticmethod
    def _allowed(hits):
        return max(1, int(hits * TRADE_BUDGET))

    def reserve(self):
        """Count a request and return 0 when it may go now, else the seconds until it may."""
        with self._lock:
            now = monotonic()
            if now < self._blocked_until:
                return self._blocked_until - now
            longest = max((seconds for _, seconds in self.rules), default=0) + TRADE_LATENCY
            self._sent = [moment for moment in self._sent if moment > now - longest]
            wait = 0.0
            for hits, seconds in self.rules:
                allowed, window = self._allowed(hits), seconds + TRADE_LATENCY
                recent = [moment for moment in self._sent if moment > now - window]
                if len(recent) >= allowed:
                    wait = max(wait, recent[-allowed] + window - now)
            if not wait:
                self._sent.append(now)
            return wait

    def update(self, header):
        """Read the answer's limits, GGG's own count and any restriction or Retry-After."""
        names = header("X-Rate-Limit-Rules")
        rules, wait = [], 0
        for name in names.split(",") if isinstance(names, str) else ():
            name = name.strip()
            if not name.isalnum():
                continue
            limits = _rate_triples(header(f"X-Rate-Limit-{name}"))
            rules += [(hits, seconds) for hits, seconds, _ in limits if hits and seconds]
            allowed = {seconds: self._allowed(hits) for hits, seconds, _ in limits if hits}
            for hits, seconds, restricted in _rate_triples(header(f"X-Rate-Limit-{name}-State")):
                wait = max(wait, restricted)
                # GGG counted this window full: wait it out rather than guess when its hits expire.
                if seconds in allowed and hits >= allowed[seconds]:
                    wait = max(wait, seconds + TRADE_LATENCY)
        retry = header("Retry-After")
        if isinstance(retry, str) and retry.strip().isdecimal():
            wait = max(wait, int(retry.strip()))
        with self._lock:
            if rules:
                self.rules = tuple(rules)
        if wait:
            self.hold(wait)

    def hold(self, seconds):
        """Send nothing for the given seconds."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, monotonic() + seconds)

    def blocked(self):
        """Seconds until GGG accepts requests again after a restriction."""
        with self._lock:
            return max(0.0, self._blocked_until - monotonic())


# Starting limits as GGG published them for the 1.0 launch; every answer brings the current ones.
TRADE_SEARCH_LIMIT = TradeRateLimit(((5, 10), (15, 60), (30, 300), (600, 21600)))
TRADE_FETCH_LIMIT = TradeRateLimit(((12, 4), (16, 12), (50, 300), (1000, 21600)))


def _trade_request(limit, method, path, body=None, errors=None):
    """Send one request to the Trade API from this computer and return its JSON object."""
    wait = limit.reserve()
    if 0 < wait <= TRADE_WAIT:
        sleep(wait)
        wait = limit.reserve()
    if wait:
        raise TradeOfferError("busy", ceil(wait))
    headers = {"Accept": "application/json", "User-Agent": f"Buildschmiede Runbook/{BUILD_LABEL}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        with closing(HTTPSConnection(TRADE_HOST, timeout=15)) as connection:
            connection.request(method, path, body=None if body is None else body.encode("utf-8"), headers=headers)
            response = connection.getresponse()
            status = response.status
            limit.update(response.getheader)
            raw = response.read(MAX_OFFER_BYTES + 1)
        if status == 429:
            raise TradeOfferError("busy", ceil(limit.blocked()) or None)
        if status in TRADE_BACKOFF or status >= 500:
            limit.hold(TRADE_BACKOFF.get(status, TRADE_SERVER_BACKOFF))
        if status != 200:
            raise TradeOfferError((errors or {}).get(status, "source_unavailable"))
        if len(raw) > MAX_OFFER_BYTES:
            raise TradeOfferError("source_unavailable")
        data = json.loads(raw)
    except TradeOfferError:
        raise
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        raise TradeOfferError("source_unavailable") from error
    if not isinstance(data, dict) or "error" in data or not isinstance(data.get("result"), list):
        raise TradeOfferError("source_unavailable")
    return data


def _offer_label(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _trade_plain(value):
    """Text of a Trade API string without its keyword markup."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return TRADE_MARKUP.sub(lambda match: match.group(1) or "", str(value)).strip()


def _trade_list(record, field):
    value = record.get(field) if isinstance(record, dict) else None
    return value if isinstance(value, list) else []


def _trade_values(row):
    return [(_trade_plain(value[0]), value[1] if len(value) > 1 else 0)
            for value in _trade_list(row, "values") if isinstance(value, list) and value and _trade_plain(value[0])]


def _trade_property(row):
    """One property line as the game copies it, e.g. "Quality: +20% (augmented)"."""
    if not isinstance(row, dict):
        return ""
    name, values = _trade_plain(row.get("name")), _trade_values(row)
    if re.search(r"\{\d+\}|%\d+", name):
        return re.sub(r"\{(\d+)\}|%(\d+)",
                      lambda match: (values[int(match.group(1) or match.group(2))][0]
                                     if int(match.group(1) or match.group(2)) < len(values) else ""), name)
    shown = ", ".join(text + (" (augmented)" if kind == 1 else "") for text, kind in values)
    return f"{name}: {shown}" if name and shown else name or shown


def _trade_requirement(row):
    """One requirement as the game copies it: "Level 65" or, for attributes, "107 Int"."""
    if not isinstance(row, dict):
        return ""
    name, values = _trade_plain(row.get("name")), _trade_values(row)
    if not name or not values:
        return name
    return f"{values[0][0]} {name}" if row.get("displayMode") == 1 else f"{name} {values[0][0]}"


def _trade_mods(item, field, tag=""):
    lines = []
    for mod in _trade_list(item, field):
        for line in _trade_plain(mod).splitlines() if isinstance(mod, str) else ():
            if line.strip():
                lines.append(f"{line.strip()} ({tag})" if tag else line.strip())
    return lines


def _offer_text(item):
    """The listed item as Ctrl+C text: GGG's own copy where it sends one, else built from its fields."""
    extended = item.get("extended")
    encoded = extended.get("text") if isinstance(extended, dict) else None
    if isinstance(encoded, str) and len(encoded) <= 48_000:
        try:
            text = base64.b64decode(encoded, validate=True).decode("utf-8").replace("\r\n", "\n")
        except ValueError:
            text = ""
        if RARITY_HEADER.search(text):
            return text
    base = _trade_plain(item.get("typeLine")) or _trade_plain(item.get("baseType"))
    if not base:
        return ""
    rarity = _trade_plain(item.get("rarity")) or TRADE_FRAMES.get(item.get("frameType"), "Normal")
    name = _trade_plain(item.get("name"))
    blocks = [[f"Rarity: {rarity}", *([name] if name and name != base else []), base]]
    properties = [_trade_property(row) for field in ("properties", "additionalProperties")
                  for row in _trade_list(item, field)]
    for row in _trade_list(item, "grantedSkills"):
        if line := _trade_property(row):
            properties.append(line if line.startswith("Grants Skill:") else f"Grants Skill: {line}")
    blocks.append([line for line in properties if line])
    if requirements := [line for row in _trade_list(item, "requirements") if (line := _trade_requirement(row))]:
        blocks.append([f"Requires: {', '.join(requirements)}"])
    if sockets := _trade_list(item, "sockets"):
        blocks.append([f"Sockets: {' '.join('S' for _ in sockets[:6])}"])
    if type(item.get("ilvl")) is int and item["ilvl"] > 0:
        blocks.append([f"Item Level: {item['ilvl']}"])
    blocks += [_trade_mods(item, "enchantMods", "enchant"), _trade_mods(item, "runeMods", "rune"),
               _trade_mods(item, "implicitMods", "implicit")]
    # Fractured, desecrated and crafted lines stand among the explicit mods, as the game copies them.
    blocks.append([*_trade_mods(item, "fracturedMods", "fractured"), *_trade_mods(item, "explicitMods"),
                   *_trade_mods(item, "desecratedMods", "desecrated"), *_trade_mods(item, "craftedMods", "crafted"),
                   *_trade_mods(item, "mutatedMods", "mutated")])
    if item.get("identified") is False:
        blocks.append(["Unidentified"])
    for flag, line in (("corrupted", "Corrupted"), ("sanctified", "Sanctified"), ("mirrored", "Mirrored")):
        if item.get(flag) is True:
            blocks.append([line])
    return "\n--------\n".join("\n".join(lines) for lines in blocks if lines)


def _offer_sockets(item):
    """Rune names by socket; an empty socket stays None."""
    names = [None] * min(len(_trade_list(item, "sockets")), 6)
    for rune in _trade_list(item, "socketedItems"):
        if not isinstance(rune, dict):
            continue
        index, name = rune.get("socket"), _trade_plain(rune.get("typeLine")) or _trade_plain(rune.get("baseType"))
        if type(index) is int and 0 <= index < len(names) and _offer_label(name, 180):
            names[index] = name
    return tuple(names)


def _offer_record(record, trade_url):
    """Map one result of GGG's fetch to a TradeOffer; listings without a price or readable item drop out."""
    if not isinstance(record, dict) or not isinstance(record.get("item"), dict):
        return None
    ident, item = record.get("id"), record["item"]
    listing = record.get("listing") if isinstance(record.get("listing"), dict) else {}
    price = listing.get("price") if isinstance(listing.get("price"), dict) else {}
    amount, currency = price.get("amount"), price.get("currency")
    if (not isinstance(ident, str) or not TRADE_LISTING_ID.fullmatch(ident)
            or type(amount) not in (int, float) or not 0 < amount < float("inf") or not _offer_label(currency, 128)):
        return None
    text = _offer_text(item)
    if not (0 < len(text) <= 32_000 and RARITY_HEADER.search(text)):
        return None
    account = listing.get("account") if isinstance(listing.get("account"), dict) else {}
    online = account.get("online") not in (None, False)
    return TradeOffer(ident, text, _offer_sockets(item), amount, TRADE_CURRENCIES.get(currency, currency), online,
                      trade_url)


def _trade_search(league, payload):
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(body.encode("utf-8")) > 16_000:
        raise TradeOfferError("query")
    data = _trade_request(TRADE_SEARCH_LIMIT, "POST", f"{TRADE_SEARCH_PATH}/{quote(league, safe='')}", body,
                          {400: "query"})
    search_id, found = data.get("id"), data["result"]
    if not isinstance(search_id, str) or not TRADE_SEARCH_ID.fullmatch(search_id):
        raise TradeOfferError("source_unavailable")
    ids = tuple(dict.fromkeys(ident for ident in found[:MAX_OFFER_IDS]
                              if isinstance(ident, str) and TRADE_LISTING_ID.fullmatch(ident)))
    if found and not ids:
        raise TradeOfferError("source_unavailable")
    return TradeOfferCursor(league, search_id, ids, 0)


def fetch_trade_offers(league, payload, cursor=None):
    """Search GGG's official Trade API from this computer and read one page of up to ten listings.

    Without a cursor this runs the search; the page's next_cursor reads the next ten of its listing IDs.
    """
    league = _market_league(league)
    first = cursor is None
    if first:
        cursor = _trade_search(league, payload)
    elif (not isinstance(cursor, TradeOfferCursor) or cursor.league != league
          or not 0 <= cursor.offset < len(cursor.ids)):
        raise TradeOfferError("query")
    page = cursor.ids[cursor.offset:cursor.offset + OFFER_PAGE_SIZE]
    offers = ()
    if page:
        # A later page can outlive its search on GGG's side; then a new search helps.
        errors = {400: "query"} if first else {400: "expired", 404: "expired"}
        path = f"{TRADE_FETCH_PATH}/{','.join(page)}?{urlencode({'query': cursor.search_id})}"
        records = _trade_request(TRADE_FETCH_LIMIT, "GET", path, errors=errors)["result"]
        if len(records) > OFFER_PAGE_SIZE:
            raise TradeOfferError("source_unavailable")
        trade_url = f"{TRADE_SITE}/{quote(league, safe='')}/{quote(cursor.search_id, safe='')}"
        found = {}
        for record in records:
            if (offer := _offer_record(record, trade_url)) and offer.id in page:
                found.setdefault(offer.id, offer)
        # Sold listings come back as null; listings GGG sends but nobody can read point to a changed format.
        if not found and any(isinstance(record, dict) for record in records):
            raise TradeOfferError("source_unavailable")
        offers = tuple(found[ident] for ident in page if ident in found)
    following = cursor.offset + OFFER_PAGE_SIZE
    return TradeOfferPage(offers, replace(cursor, offset=following) if following < len(cursor.ids) else None)
