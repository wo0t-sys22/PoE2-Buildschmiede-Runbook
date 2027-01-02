"""Item clipboard interoperability and official Path of Exile 2 trade searches."""

from collections import Counter, defaultdict
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP
from functools import lru_cache
import base64
import gzip
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import logging
from math import ceil, isfinite
import os
from pathlib import Path
import re
import tempfile
from threading import Lock, Thread
import time
from time import monotonic, sleep
from urllib.parse import quote, urlencode

from poe2_affix_catalog import AffixFilters, profile_keys
from poe2_affinities import affinity_of_line, is_affinity_stat
from poe2_build_items import (BASE_DECORATIONS, NUMBERS, RANGE, RARITY_HEADER, RUNE_LINE, SECTIONS, SOCKET_LINE,
                              _gear_data, _items, _parsed_source, _socketed_lines, canonical_base, game_base, imported_runes,
                              item_card)
from poe2_crafting_engine import RADIUS, tier_wordings
from poe2_item_craft import english_imported_stats
from poe2_lexicon import catalogue, german_stat_translations
from poe2_overlay_version import BUILD_LABEL
from poe2_trade_interest import interest, key_modifier, preselected
from poe2_trade_site import TRADE_HOST


# Links are built on www; the browser opens them on the site in the client's language (poe2_trade_site).
TRADE_SITE = f"https://{TRADE_HOST}/trade2/search/poe2"
TRADE_LEAGUE_PATH = "/api/trade2/data/leagues"
TRADE_SEARCH_PATH = "/api/trade2/search/poe2"
TRADE_FETCH_PATH = "/api/trade2/fetch"
MARKET_PRICE_UNITS = ("exalted", "divine", "chaos", "annul")
# Official Trade options: seller status, listing age and rarity.
MARKET_STATUSES = ("securable", "available", "onlineleague", "online", "any")
MARKET_LISTED = ("1hour", "3hours", "12hours", "1day", "3days", "1week", "2weeks", "1month", "2months")
MARKET_RARITIES = ("normal", "magic", "rare", "unique", "nonunique")
# Prefixes and suffixes each rarity can hold.
AFFIX_LIMITS = {"normal": 0, "magic": 1, "rare": 3}
# Item states the game prints on their own line; each is also a Trade filter (misc_filters).
# "Fractured Item" closes an item with fractured modifiers (ClientStrings ItemPopupFracturedItem).
MARKET_STATES = {"corrupted": ("Corrupted", "Verderbt"), "twice_corrupted": ("Twice Corrupted", "Doppelt verderbt"),
                 "sanctified": ("Sanctified", "Geheiligt"),
                 "fractured_item": ("Fractured Item", "Brüchiger Gegenstand")}
STATE_LINES = {name.casefold(): key for key, names in MARKET_STATES.items() for name in names}
# A corrupted item is searched among corrupted listings, any other among uncorrupted ones: a corrupted listing has
# had its gamble and sells for less (or more) than an item that still has it ahead.
CORRUPTION_STATES = ("corrupted", "twice_corrupted")
# Modifier headers of advanced item text (Ctrl+Alt+C), e.g. { Präfix-Modifikator "Blauer" (Level: 4) — Mana }. The client
# may add the modifier's own level, "(Tier: 6, Lvl: 33)", German "(Level: 6, Stufe: 33)" (ModDescriptionLineTierLevel).
ADVANCED_HEADER = re.compile(r'^\{\s*(?P<kind>[^"{}()—]+?)\s*(?:"(?P<name>[^"{}]*)"\s*)?'
                             r'(?:\((?:Level|Tier|Stufe|Lvl|Rang|Rank):\s*\d+(?:,\s*(?:Lvl|Stufe):\s*\d+)?\)\s*){0,2}'
                             r'(?:—[^{}]*)?\}$')
ROLL = re.compile(r"(?P<value>[+-]?\d+(?:\.\d+)?)(?:\((?P<low>[+-]?\d+(?:\.\d+)?)\s*[-–—]\s*(?P<high>[+-]?\d+(?:\.\d+)?)\))?")
MAX_OFFER_BYTES = 2_000_000
# GGG's search returns up to 100 listing IDs; one fetch reads ten of them.
OFFER_PAGE_SIZE = 10
MAX_OFFER_IDS = 100
# With exchange rates, "all currencies" lists by value. GGG's own Exalted equivalent ranked 1 Chaos before every
# Exalted listing on 13.12.2026 while 1 Chaos was worth about four Exalted Orbs, so a second search for Exalted and
# Divine prices brings the listings GGG ranks too far back. A search that returns at most two pages is read whole.
RANKED_EXTRA = "exalted_divine"
RANKED_CURRENCIES = ("Exalted Orb", "Divine Orb")
RANKED_WHOLE = 2 * OFFER_PAGE_SIZE
# The second search runs only with "Genauere Suchen" in the options (EXACT_SEARCHES_PREF). Players hit GGG's trade
# lock: a third of all checks spent two searches (Fabi, 21.12.2026). Without it a check reads its second page
# instead, one fetch.
EXACT_SEARCHES_PREF = "item_check_exact_searches"
# "Alle Mods auswählen" (Fabi, 24.12.2026): the hotkey's check takes every modifier of the item. It searches only once
# the mouse rests on the search button or clicks it: so many searches by themselves ran into GGG's trade limit.
ALL_MODIFIERS_PREF = "item_check_all_mods"


def takes_every_modifier(prefs):
    return (prefs or {}).get(ALL_MODIFIERS_PREF, False) is True
# Search IDs are base64 text since 1.0 (H4sI…), listing IDs 64 hex digits.
TRADE_SEARCH_ID = re.compile(r"[A-Za-z0-9+/=_-]{1,2048}")
TRADE_LISTED = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z")
TRADE_LISTING_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
# Longest pause before a request that GGG's limits still allow; a longer one answers "busy".
TRADE_WAIT = 2.0
# Share of each GGG limit the Runbook uses: all of it, as Exiled Exchange 2 does, so players run into the limit less
# often (Fabi, 19.12.2026; four fifths since 13.12.2026 before). A check costs one search, two only where GGG's order
# over all currencies hid every Exalted and Divine listing (RANKED_EXTRA). GGG's answers count the browser's searches
# too, and a window GGG counted full is waited out, which keeps its penalties (30 minutes for 30 searches in 5
# minutes) away.
TRADE_BUDGET = 1.0
# While a research script of tools/trade_recherche.py asks GGG on this computer (its lock file is fresh), the Runbook
# keeps to four fifths again and the script to the fifth left, so both together stay within every rule.
TRADE_SHARED_BUDGET = 0.8
TRADE_RESEARCH_LOCK = Path(tempfile.gettempdir()) / "buildschmiede-trade-recherche.lock"
# A research lock nobody touched for this long belongs to a script that is gone.
TRADE_RESEARCH_STALE = 15 * 60
# Added to every window: GGG counts a request when it arrives, a little after it left here.
TRADE_LATENCY = 1.0
# One line per Trade request in the Runbook's log: what it was for and what GGG counted (18.12.2026).
TRADE_LOG = logging.getLogger("poe2.trade")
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
# GGG's German Trade texts under the same ids (tools/import_trade_stats.py --language de).
TRADE_STATS_DE = Path(__file__).with_name("poe2_trade_stats_de.json.gz")
# Every wording the client has for these stats, English and German (tools/import_trade_stat_texts.py).
TRADE_STAT_TEXTS = Path(__file__).with_name("poe2_trade_stat_texts.json.gz")
RARITIES = {"normal": "Normal", "magic": "Magic", "rare": "Rare", "unique": "Unique", "relic": "Relic"}
# Advanced item text marks a modifier the game does not scale (ClientStrings DescriptionLabelFixedValueStat): "86(50-100)%
# increased effect of Socketed Augment Items — Unscalable Value" on Darkness Enthroned (Fabi, 18.12.2026). GGG's
# Trade lists the stat without it.
FIXED_VALUE = re.compile(r"\s*[—–-]\s*(?:Unscalable Value|Nicht skalierbarer Wert)\s*$")
GAME_TAG = re.compile(r" (?P<tag>\((?:implicit|enchant|rune|fractured|crafted|desecrated|mutated)\))$")
NUMERIC = re.compile(r"[+-]?\d+(?:\.\d+)?")
LOCAL_NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
DECIMAL_COMMA = re.compile(r"\d,\d")
# The range behind a roll, "+3.05(2.11-3.7)%"; a German copy writes both with a comma.
ADVANCED_ROLL = re.compile(r"(?<=\d)" + RANGE.pattern.replace(r"\.\d", r"[.,]\d"))
ROLLED = re.compile(r"\d+(?:[.,]\d+)?" + ADVANCED_ROLL.pattern.removeprefix(r"(?<=\d)"))
BETWEEN_DIGITS = re.compile(r"(?<=\d),(?=\d)")
# A modifier raised by catalyst quality may carry "(augmented)" in the plain copy and in GGG's listings, as a property
# does: there the value is the raised one (night runs of 19./20.12.2026: "Quality (Fire Modifiers)" rings with their
# implicit above its range); the mark itself is no part of the stat (Fabi, 20.12.2026: catalysts). An advanced copy
# shows the roll without the quality and names the raise in the header instead (RAISED_HEADER).
AUGMENTED_MARK = re.compile(r"\s*\(augmented\)\s*$", re.I)
# { Suffix Modifier "of the Rainbow" (Tier: 1) — Elemental, Resistance — 20% Increased } over "+16(15-16)% to all
# Elemental Resistances": the item gives 19 %, which GGG's Trade counts (Fabi's Gold Ring, 27.12.2026).
RAISED_HEADER = re.compile(r"[—–-]\s*(\d+)\s*% (?:increased|erhöht)\s*\}$", re.I)
UNSIGNED = re.compile(r"\d+(?:[.,]\d+)?")
DECIMAL = re.compile(r"\d[.,]\d")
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
    "TrapTool": "weapon.trap", "Charm": "flask.charm", "Life Flask": "flask.life", "Mana Flask": "flask.mana", "Jewel": "jewel",
}
# Endgame items by the kind of their base record (poe2_build_items.ENDGAME_BASES and the catalogue). Keys, coins and
# fragments keep no category: their Trade search goes by the exact base.
ENDGAME_CATEGORY = {"tablet": "map.tablet", "waystone": "map.waystone", "relic": "sanctum.relic", "barya": "map.barya"}
COIN_BASE = "Prospero's Coin"
# Categories whose search starts on the item's own base rather than on every base of its class.
OWN_BASE_FIRST = frozenset({"map.tablet", "map.waystone", "map.barya"})
# Normal and magic items sell by their base and item level (Fabi, 17.12.2026: a normal Greatsword read 1 Regal Orb
# among all Two Hand Swords and 8 Exalted Orbs among Greatswords): their search starts on their own base, as a
# unique's does, and gear compares with listings of at least its own item level.
BASE_RARITIES = frozenset({"normal", "magic"})
BASE_LEVEL_CLASSES = ("armour.", "weapon.", "accessory.")
# No modifier of gear needs a higher item level (data of client 1.0.1.1; 83 only flasks and charms), so one of 84 compares
# with those from 82 on (Fabi, 31.12.2026: "Ja, ab 82").
TOP_BASE_LEVEL = 82
# Classes whose base sets what a normal or magic item can become: gear, jewels, flasks and charms. A relic sells by
# its Sanctum stats whatever its shape.
BASE_FIRST_CLASSES = (*BASE_LEVEL_CLASSES, "jewel", "flask.")
# Magic and rare armour and weapons search every base of their archetype first (Fabi, 20.12.2026: Dom's gloves with +2
# to melee skills and Energy Shield found few listings among their own base; "wenn die Werte gut sind, ist es ja egal,
# was die Base am Ende ist"): armour by its attribute type (all Intelligence gloves), a weapon by its class (all
# quarterstaves). The value that tells the bases apart stays in the search: the defence total, the weapon's DPS. Normal
# items have no values and sell by their base (Fabi, 17.12.2026); jewellery, jewels and flasks keep their base, too: it
# gives their implicit or effect. Caster weapons have no DPS and grant their base's skill: they keep theirs as well.
ARCHETYPE_CLASSES = ("armour.", "weapon.")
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
    "weapon.twomace": ("Zweihandstreitkolben", "two hand maces"), "weapon.trap": ("Fallen", "traps"), "flask.charm": ("Phiolen", "charms"),
    "flask.life": ("Lebensfläschchen", "life flasks"), "flask.mana": ("Manafläschchen", "mana flasks"),
    "jewel": ("Juwelen", "jewels"), "map.tablet": ("Tafeln", "tablets"), "map.waystone": ("Wegsteine", "waystones"),
    "sanctum.relic": ("Relikte", "relics"), "map.barya": ("Barya", "barya"),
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


# SSF mode (poe2_ssf.apply_ssf): while closed, no search, fetch or league list goes to GGG's Trade, whoever asks.
_trade_closed = False


def set_trade_closed(closed):
    global _trade_closed
    _trade_closed = bool(closed)


def trade_closed():
    return _trade_closed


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
            start = refresh and not _trade_closed and not self._pending and monotonic() >= self._refresh_at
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


def raised_text(raw):
    """An advanced copy with the quality of its catalyst in the values and ranges, as the item and GGG's Trade have
    them: under a header that ends in "— 20% Increased" 16(15-16) reads 19(18-19), rounded towards zero as in Exiled
    Exchange 2, which keeps the decimals where one of the three has some. A line of an "Unscalable Value" stays, the
    game's explanation in brackets ("over 8 seconds") and, beside a roll, a number without a range as well."""
    if "%" not in raw or "{" not in raw:
        return raw
    percent, note, lines = 0, False, []
    for line in raw.splitlines():
        plain = line.strip()
        if plain.startswith("{"):
            percent, note = int(found[1]) if (found := RAISED_HEADER.search(plain)) else 0, False
        elif not plain or plain.startswith("--"):
            percent, note = 0, False
        elif note or plain.startswith("("):
            note = not plain.endswith(")")
        elif percent and not FIXED_VALUE.search(line):
            line = (ROLLED if ROLLED.search(line) else UNSIGNED).sub(
                lambda part: UNSIGNED.sub(lambda number: _raised_number(
                    number[0], percent, whole=not DECIMAL.search(part[0])), part[0]), line)
        lines.append(line)
    return "\n".join(lines)


def _raised_number(number, percent, *, whole):
    value = Decimal(number.replace(",", ".")) * (100 + percent) / 100
    value = value.quantize(Decimal(1) if whole else CENT, ROUND_DOWN)
    text = f"{value.normalize():f}"
    return text.replace(".", ",") if "," in number else text


def _raised_gear(gear):
    raw = _raw_item(gear)
    return {**gear, "sourceText": text} if raw and (text := raised_text(raw)) != raw else gear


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


# What the German client writes before the modifiers of a Time-Lost Jewel; seven of them have a wording of their own.
RADIUS_LEADS = re.compile(r"^(Kleine|Bedeutende) Passive (?:Fertigkeiten im Radius gewähren auch|im Radius gewähren auch:) (?=\S)")

ROLL_RANGE = re.compile(r"(?<=\d)\([^()]*\d\)")


def _known_english_stat(line, patterns):
    if lead := RADIUS_LEADS.match(line):
        german = line[lead.end():]
        ranges, plain = ROLL_RANGE.findall(german), ROLL_RANGE.sub("", german)
        english = _known_english_stat(plain, patterns)
        if english == plain or ranges and len(LOCAL_NUMBER.findall(english)) != 1:
            return line
        if ranges:  # advanced item text: "8(5-10)% erhöhter Feuerschaden"
            english = LOCAL_NUMBER.sub(lambda number: number[0] + ranges[0].replace(",", "."), english)
        return f"{'Small' if lead[1] == 'Kleine' else 'Notable'} Passive Skills in Radius also grant {english}"
    if RANGE.search(line):
        return line
    if known := patterns.get(_comparison_text(line)):
        return known
    template = patterns.get(_comparison_text(LOCAL_NUMBER.sub("#", line)))
    rolls = LOCAL_NUMBER.findall(line)
    if not template or template.count("#") != len(rolls):
        # The patterns take no decimal comma beside a "+": "+0,35 Meter zur Ausweichrollen-Distanz".
        dotted = BETWEEN_DIGITS.sub(".", line)
        return known if dotted != line and (known := _known_english_stat(dotted, patterns)) != dotted else line
    values = iter(rolls)

    def substitute(match):
        value = next(values).replace(",", ".")
        return "+" + value if match[0].startswith("+") and value[0] not in "+-" else value

    return re.sub(r"\+?#", substitute, template)


def _halved_stats(lines, patterns):
    """The lines of a stat of two lines of which only one reads alone. "10 Nutzungen übrig" is also the line of a
    unique tablet; translated alone, it left "Fügt einer Karte … hinzu" above it without its other half."""
    found = set()
    for pair in zip(lines, lines[1:]):
        whole = "\n".join(pair)
        if _known_english_stat(whole, patterns) != whole and any(
                _known_english_stat(line, patterns) == line for line in pair):
            found.update(pair)
    return found


def _flavour_lines(raw, card):
    """Numbers of the lines of a unique's flavour text in advanced item text. There every modifier stands under its
    "{ … Modifier }" header; a later block without one, without captions, tags or states is the quote ("Kulemak sat
    triumphant, raising the crown." on Darkness Enthroned, Fabi 18.12.2026) and no modifier to search for."""
    if card.rarity not in ("unique", "relic"):
        return set()
    blocks, block = [], []
    for number, line in enumerate(raw.splitlines()):
        if line.strip().startswith("--"):
            blocks.append(block)
            block = []
        else:
            block.append((number, line.strip()))
    blocks.append(block)
    headed = [any(ADVANCED_HEADER.match(line) for _, line in rows) for rows in blocks]
    if True not in headed:
        return set()
    found = set()
    for index in range(headed.index(True) + 1, len(blocks)):
        rows = [(number, line) for number, line in blocks[index] if line]
        if headed[index] or not rows or any(
                ":" in line or line.startswith("{") or GAME_TAG.search(line) or line.casefold() in STATE_LINES
                for _, line in rows):
            continue
        found.update(number for number, _ in rows)
    return found


def _english_sections(gear, card, base):
    raw = _raw_item(gear)
    if not raw:
        sections = dict(card.sections)
        return {key: list(sections.get(labels[1], ())) for key, labels in SECTIONS.items()}
    lines = []
    header_group = ""
    flavour = _flavour_lines(raw, card)
    for number, line in enumerate(raw.splitlines()):
        if number in flavour:
            continue
        line = FIXED_VALUE.sub("", line)
        plain = line.strip()
        if header := ADVANCED_HEADER.match(plain):
            header_group = _header_traits(header["kind"])[1]
        elif not plain or plain.startswith(("--", "{")):
            header_group = ""
        state = STATE_LINES.get(plain.casefold())
        if re.fullmatch(r"[^{}:]+:", plain) or state in ("sanctified", "fractured_item"):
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
            halved = _halved_stats(groups[key], patterns)
            for line in groups[key]:
                if line in halved:
                    verified[(key, line)] = line
                    continue
                # Lines the affix import did not see go through the roll patterns. A recognised affix can come
                # back in German with a decimal comma ("+3,05% zu kritischer Trefferchance"); the patterns
                # translate it too, as they do what a Time-Lost Jewel grants in its radius. Other recognised German lines, such as tablet mods, keep their text and find
                # GGG's German stat later.
                known = verified.get((key, line))
                if known is None or known == line and (DECIMAL_COMMA.search(line) or RADIUS_LEADS.match(line)):
                    verified[(key, line)] = _known_english_stat(line, patterns)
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
        result.append(card.title)
    result.append(market_trade_type(base))  # as the game and Path of Building name it, not the catalogue's key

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


def _unsigned_template(text):
    """The template of a stat text that prints its minus itself, "-# seconds to base Energy Shield Recharge delay", as
    an item's line gives it: there the minus belongs to the number."""
    template = _stat_template(text)
    return template[1:] if template.startswith("-#") else template


@lru_cache(maxsize=1)
def _trade_stats():
    index = defaultdict(dict)
    try:
        with gzip.open(TRADE_STATS, "rt", encoding="utf-8") as file:
            stats = json.load(file)["stats"]
    except (OSError, ValueError, KeyError):
        return index
    for ident, name in stats:
        entries = index[_unsigned_template(name)]
        group = ident.split(".", 1)[0]
        entries[group] = (*entries.get(group, ()), (ident, name))
    return index


@lru_cache(maxsize=1)
def _trade_stat_names():
    try:
        with gzip.open(TRADE_STATS, "rt", encoding="utf-8") as file:
            return {ident: name for ident, name in json.load(file)["stats"]}
    except (OSError, ValueError, KeyError):
        return {}


def trade_stat_name(ident):
    """English Trade text of a filter id such as explicit.stat_3372524247, or "" if unknown."""
    return _trade_stat_names().get(ident.partition("|")[0], "")


# Behind the filter id of a Well of Souls offer whose stat the item shows already: the item's own line and the offer are
# two filters of one stat (market_search_payload takes the mark off again).
WELL_MARK = "#well"


def summed_stat(ident):
    """The stat of an explicit, fractured, desecrated or crafted filter id, else "". "explicit." searches the sum of these
    lines: gloves with 129 and a desecrated 33 Life come up from 161 Life on, fractured ones alike (GGG's Trade,
    26.12.2026). Crafted ones too: 1,511 listings either way on 22.12., and a search for "crafted." Rarity with at least
    26 % as "explicit." finds items whose two lines only reach it together (30 of 30 read, 28.12.2026)."""
    group, _, stat = ident.removesuffix(WELL_MARK).partition(".")
    return stat if group in ("explicit", "fractured", "desecrated", "crafted") else ""


@dataclass(frozen=True)
class TradeFilter:
    id: str
    text: str
    value: str = ""
    group: str = "stat"
    selected: bool = False
    alternatives: tuple[str, ...] = ()
    inverted: bool = False
    # The printed lines a row sums when several modifiers give the same stat (rarity as prefix and suffix).
    sources: tuple[str, ...] = ()
    # Printed lines that turn the same stat the other way, "15% reduced Attack Speed" beside "23% increased": the row
    # shows them and searches without them.
    against: tuple[str, ...] = ()
    # Search only a minimum: on tablets, waystones and relics more is always better (AT_LEAST_CATEGORIES).
    at_least: bool = False
    # An offer of the Well of Souls: the side of the hidden modifier it would turn into ("prefix"). Only one of a
    # side's offers can come true (market_search_payload).
    well: str = ""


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
    # "corrupted", "twice_corrupted", "sanctified" and "fractured_item" as the item text states them.
    states: tuple[str, ...] = ()
    # (group, side, affix name, corrupted, line) for each modifier line below an advanced header.
    headers: tuple[tuple[str, str, str, bool, str], ...] = ()
    # "Prefix" or "Suffix" once per affix header of advanced text: a hybrid affix of two lines is one affix.
    affixes: tuple[str, ...] = ()
    # Rune sockets, quality in percent (None without a quality line) and rune names an imported item states.
    sockets: int = 0
    quality: int | None = None
    rune_names: tuple[str, ...] = ()
    # Weapon DPS as GGG's Trade API indexes it, ((filter, value), ...) for "dps", "pdps" and "edps"; see _weapon_dps.
    dps: tuple[tuple[str, str], ...] = ()
    # A waystone's properties as GGG's map filters, ((filter, value), ...); see MAP_FILTERS.
    map_values: tuple[tuple[str, str], ...] = ()
    # A skill gem's level: the Trade search asks for at least this level (misc filter "gem_level").
    gem_level: int | None = None
    # Corrupted, sanctified or mirrored: it takes no more modifiers.
    fixed: bool = False


@dataclass(frozen=True)
class SocketedRune:
    """A rune, soul core or idol in the item's sockets and the rune lines it gives; ident "" if no single one fits."""
    ident: str
    name: str
    german: str
    icon: str
    lines: tuple[str, ...]
    count: int = 1


def _header_traits(kind):
    """Side, modifier group and corruption named by an advanced modifier header. A "Vaal Unique Modifier" is a
    corruption's work as well: it stands in place of one of the unique's own."""
    text = kind.casefold()
    side = "Prefix" if "präfix" in text or "prefix" in text else "Suffix" if "suffix" in text else ""
    group = ("implicit" if "implizit" in text or "implicit" in text else
             "enchant" if any(word in text for word in ("verstärkung", "enhancement", "verzauber", "enchant")) else
             "rune" if "rune" in text else "explicit")
    return side, group, any(word in text for word in ("verderb", "corrupt", "vaal"))


def market_item_states(text):
    """Trade states of an item text: twice corrupted stands in for corrupted."""
    found = {STATE_LINES[line.strip().casefold()] for line in text.splitlines() if line.strip().casefold() in STATE_LINES}
    if "twice_corrupted" in found:
        found.discard("corrupted")
    return tuple(state for state in MARKET_STATES if state in found)


def market_corruption_scope(item, both=False):
    """(states, uncorrupted) for market_search_payload: a corrupted item's state, or uncorrupted listings only.

    `both` widens the search to corrupted and uncorrupted listings alike."""
    if both:
        return (), False
    states = tuple(state for state in item.states if state in CORRUPTION_STATES)
    return states, not states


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


def _advanced_affixes(raw):
    """The side of each prefix and suffix header of advanced item text, in order."""
    return tuple(side for line in raw.splitlines() if (header := ADVANCED_HEADER.match(line.strip()))
                 and (side := _header_traits(header["kind"])[0]))


def _trade_category(base):
    record = _items().get(base, {})
    base_record = record.get("item", {})
    kind = base_record.get("type") or _gear_data()["bases"].get(base, {}).get("type")
    if kind == "Staff" and base_record.get("subType") == "Warstaff":
        kind = "Warstaff"
    elif kind == "Shield" and _gear_data()["bases"].get(base, {}).get("type") == "Buckler":
        kind = "Buckler"  # the item record files bucklers under shields, Trade does not
    elif kind == "Flask":
        kind = f"{base_record.get('subType')} Flask"  # the item record files both kinds as "Flask", Trade does not
    return TRADE_CATEGORY.get(kind, "") or ENDGAME_CATEGORY.get(record.get("kind"), "")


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


# Stack and gem level of a copied currency item, in both client languages: "Stack Size: 3/20", "Stapelgröße: 3/20".
STACK_SIZE = re.compile(r"^(?:Stack Size|Stapelgröße): ([\d.,]+)\s*/", re.M)
GEM_LEVEL = re.compile(r"^(?:Level|Stufe): (\d+)\s*$", re.M)


def market_price_lookup(item, raw):
    """What the market prices may know a copied item by: (English name, gem level or None, stack size). None for
    equipment, waystones, tablets and uniques, which the Trade search prices by their own lines; a unique's market
    price goes by market_unique_key."""
    if item is None or item.category or item.unique:
        return None
    raw = raw or ""
    level, stack = GEM_LEVEL.search(raw), STACK_SIZE.search(raw)
    count = int(re.sub(r"[.,]", "", stack[1]) or 1) if stack else 1
    return item.base, int(level[1]) if level else None, max(1, count)


def item_levels(gear):
    """Levels of a listed item; unknown values are None."""
    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    return _item_levels(gear, _english_sections(gear, card, base)) if base else (None, None)


@lru_cache(maxsize=1)
def _gem_names():
    """search key of each skill and support gem name, English and German -> English name."""
    from poe2_overlay_lookup import search_text

    data = catalogue()
    names = {}
    for rows in (data["skills"], data["supports"]):
        for row in rows.values():
            if english := row.get("name"):
                for label in (english, row.get("de")):
                    if label:
                        names.setdefault(search_text(label), english)
    return names


# A copied gem in either client language, and its level ("Level: 20 (Max)").
GEM_RARITY = re.compile(r"^(?:Rarity|Seltenheit): (?:Gem|Gemme)\s*$", re.M)
GEM_ITEM_LEVEL = re.compile(r"^(?:Level|Stufe): (\d+)", re.M)


def _gem_item(gear, card):
    """A copied skill or support gem (also a Kalguuran gem from the Runeshape book): GGG's Trade lists it by its name
    and gem level. None for anything else."""
    from poe2_overlay_lookup import search_text

    raw = _raw_item(gear)
    if not GEM_RARITY.search(raw):
        return None
    names = _gem_names()
    name = next((names[key] for label in (gear.get("sourceName"), card.title)
                 if label and (key := search_text(label)) in names), None)
    if name is None:
        return None
    level = GEM_ITEM_LEVEL.search(raw)
    return TradeItem(name, name, "", "", (), 0, "", states=market_item_states(raw),
                     gem_level=int(level[1]) if level else None)


# The game's copy of a flask or charm writes what it does as bare sentences above the item level ("Consumes 10 of 75
# Charges on use", a charm's "Cannot be Stunned") and closes with a description; neither is a modifier.
FLASK_ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe): \d+", re.I | re.M)


def _without_flask_properties(gear):
    """The gear of a copied flask or charm with only its header, labelled properties and modifiers in the text."""
    raw = _raw_item(gear)
    if not raw or not (level := FLASK_ITEM_LEVEL.search(raw)):
        return gear
    head, separator, properties = raw[:level.start()].partition("--------")
    kept = [line for line in properties.splitlines() if not line.strip() or ":" in line or line.startswith("--")]
    return {**gear, "sourceText": head + separator + "\n".join(kept) + "\n" + raw[level.start():]}


def trade_item(gear):
    gear = _raised_gear(gear)
    card = item_card(gear, "en")
    base = game_base(card.base or card.title)
    if not base or (base not in _gear_data()["bases"] and base not in _items()):
        return _gem_item(gear, card)
    category = _trade_category(base)
    unique = card.title if card.rarity in ("unique", "relic") else ""
    if unique and card.title not in _gear_data()["uniques"] and _items().get(card.title, {}).get("kind") != "unique":
        unique = ""
    groups = _english_sections(_without_flask_properties(gear) if category.startswith("flask.") else gear, card, base)
    filters = []
    seen = set()
    # Armour, evasion and the like of equipment; a rune's "Armour: 20% increased Armour …" is no such property.
    if category and _raw_item(gear) and not gear.get("editedImport"):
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
            if RUNE_LINE.match(line) or _comparison_text(line) in ITEM_DESCRIPTIONS:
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
            if affinity := affinity_of_line(line):
                ids = {affinity["trade"]}
            values = NUMERIC.findall(line)
            value = values[0] if len(values) == 1 and Decimal(values[0]) > 0 else ""
            pseudo = PSEUDO_PATTERNS.get(key)
            if pseudo and value and group in ("explicit", "implicit", "desecrated", "crafted", "fractured", "mutated"):
                pseudo_totals[pseudo] += Decimal(value) * (3 if key == "#% to all elemental resistances" else 1)
            both = ()
            if len(ids) > 1 and (stat := LISTED_STATS.get(key)):
                if category == "weapon.sceptre" and key.startswith("#%"):
                    both = tuple(sorted(ids))  # sceptres are listed under either
                ids = set(both[:1]) or {ident for ident in ids if ident.partition(".")[2] == stat}
            if len(ids) != 1:
                unmatched += 1
                continue
            ident = ids.pop()
            if ident not in seen:
                matched.append((TradeFilter(ident, line, value, alternatives=both), pseudo))
                seen.add(ident)

    if card.rarity == "magic":
        pseudo_totals.clear()  # searched by its own modifiers (market_offered_totals)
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
        filters.append(replace(row, selected=selected))

    raw = _raw_item(gear)
    league = re.search(r"^League: ([^\r\n]+)", raw, re.M)
    # Catalogue and PoB items carry their state among the status lines of the card.
    states = market_item_states(raw or "\n".join(groups.get("status", ())))
    sockets = _item_sockets(gear, groups, base, unique)
    # Only the game's own copy states the weapon's damage with its modifiers; catalogue and PoB items name the base's.
    # A fractured item still takes quality; corrupted, sanctified and mirrored ones no longer change.
    fixed = any(state != "fractured_item" for state in states) or "Mirrored" in groups.get("status", ())
    dps = (_weapon_dps(groups, sockets["quality"], fixed, base)
           if raw and not gear.get("editedImport") and category.startswith("weapon.") else ())
    return TradeItem(card.title, base, category, unique, tuple(filters), unmatched,
                     league[1].strip() if league else "", tuple(market_modifiers), *_item_levels(gear, groups),
                     rarity=card.rarity if card.rarity in RARITIES else "", states=states,
                     headers=_advanced_headers(raw), affixes=_advanced_affixes(raw), **sockets, dps=dps,
                     map_values=_map_values(groups) if category == "map.waystone" else (), fixed=fixed)


def _map_values(groups):
    """((filter, value), ...) of a waystone's properties ("Waystone Drop Chance: +75% (augmented)")."""
    labels = {english.casefold(): key for key, english, _ in MAP_FILTERS}
    values = {}
    for line in groups.get("properties", ()):
        label, _, value = line.partition(": ")
        if (key := labels.get(label.casefold())) and key not in values and (match := NUMERIC.search(value)):
            values[key] = match[0].lstrip("+")
    return tuple((key, values[key]) for key, _, _ in MAP_FILTERS if key in values)


# Weapon damage lines of the item text; elemental damage reads "27-36 (fire), 9-13 (cold)", large rolls "414-1,043".
WEAPON_ELEMENTS = ("Elemental Damage", "Fire Damage", "Cold Damage", "Lightning Damage")
DAMAGE_RANGE = re.compile(r"(\d[\d,.]*)\s*[-–—]\s*(\d[\d,.]*)")
CENT = Decimal("0.01")


def _damage_ranges(value):
    """(low, high) of each damage range in a property value; thousands separators of either language drop out."""
    ranges = []
    for part in re.split(r",\s+", value):
        if match := DAMAGE_RANGE.search(part):
            ranges.append(tuple(Decimal(re.sub(r"[,.]", "", number)) for number in match.groups()))
    return ranges


@lru_cache(maxsize=256)
def _base_values(base):
    """What the base has before any modifier, whole numbers: {"phys": (low, high), "ar": …, "ev": …, "es": …}."""
    own = (_items().get(base) or {}).get("item") or {}
    weapon, armour = own.get("weapon") or {}, own.get("armour") or {}
    values = {key: Decimal(armour[name]) for key, name in (("ar", "Armour"), ("ev", "Evasion"), ("es", "EnergyShield"))
              if type(armour.get(name)) is int}
    if all(type(weapon.get(name)) is int for name in ("PhysicalMin", "PhysicalMax")):
        values["phys"] = Decimal(weapon["PhysicalMin"]), Decimal(weapon["PhysicalMax"])
    return values


def value_at_quality(shown, quality, target, own=None, increased=0):
    """A printed damage or defence value at the quality GGG counts it with. GGG works it out from the base's `own` value
    and rounds once: own x increased x quality (every magic listing of 31.12.2026). Scaling the printed, already rounded
    number up went over it, and the search left the item itself out. Where `own` is unknown (None, as with added damage)
    or does not give the printed number, it is the least value that number can stand for."""
    def whole(value):
        return value.quantize(Decimal(1), ROUND_HALF_UP)

    if own is not None:
        grown = own * (100 + increased) / 100
        if whole(grown * (100 + quality) / 100) == shown:
            return whole(grown * (100 + target) / 100)
    return whole((shown - Decimal("0.5")) * (100 + target) / (100 + quality)) if target != quality else shown


# The lines that change a weapon's own physical damage. German as well: a line with its range, "163(155-169)% erhöhter
# physischer Schaden", stays untranslated (_known_english_stat).
OWN_PHYSICAL = re.compile(r"(\d+(?:\.\d+)?)% (?:(increased|erhöhter)|reduced|verringerter) (?:Physical Damage|physischer Schaden)"
                          r"|Adds .+ Physical Damage|Fügt .+ physischen Schaden hinzu", re.I)


def _increased_physical(groups):
    """How much the weapon's modifiers increase its own physical damage, in percent; None where one adds damage."""
    increased = Decimal(0)
    for group in ("explicit", "implicit", "enchant", "rune", "desecrated", "crafted", "fractured", "mutated"):
        for line in groups.get(group, ()):
            if match := OWN_PHYSICAL.fullmatch(_market_roll_text(line).strip()):
                if not match[1]:
                    return None
                increased += Decimal(match[1]) * (1 if match[2] else -1)
    return increased


def _weapon_dps(groups, quality, fixed, base=""):
    """((filter, value), ...) of total, physical and elemental DPS as GGG's Trade API indexes them.

    Checked against ten listings on 13.12.2026: GGG counts physical damage at 20% quality unless the item has more or
    can no longer change (corrupted, sanctified, mirrored), uniques included. Quality multiplies the damage on its own;
    GGG rounds low and high damage to whole numbers first (value_at_quality). Elemental damage takes no quality. Chaos
    damage is left out: whether GGG's total counts it is unchecked, and leaving it out keeps the item's own peers in the
    search."""
    properties = {}
    for line in groups.get("properties", ()):
        key, separator, value = line.partition(": ")
        if separator:
            properties.setdefault(key, value)
    speed = LOCAL_NUMBER.search(properties.get("Attacks per Second", ""))
    if not speed:
        return ()
    speed = Decimal(speed[0].replace(",", "."))
    physical = _damage_ranges(properties.get("Physical Damage", ""))
    current = Decimal(quality or 0)
    target = current if fixed else max(Decimal(20), current)
    if target != current:
        increased = _increased_physical(groups)
        own = _base_values(base).get("phys", (None, None)) if increased is not None else (None, None)
        physical = [tuple(value_at_quality(value, current, target, *rest, increased)
                          for value, *rest in zip(pair, own)) for pair in physical]
    elemental = [pair for key in WEAPON_ELEMENTS for pair in _damage_ranges(properties.get(key, ""))]
    pdps, edps = (sum(((low + high) / 2 for low, high in pairs), Decimal(0)) for pairs in (physical, elemental))
    rows = (("dps", pdps + edps if pdps and edps else 0), ("pdps", pdps), ("edps", edps))
    # GGG multiplies binary fractions: 172.5 x 1.15 is 198.37 there, 180.5 x 1.15 is 207.58 (listings of 31.12.2026).
    return tuple((key, format(Decimal(str(float(value) * float(speed))).quantize(CENT, ROUND_HALF_UP).normalize(), "f"))
                 for key, value in rows if value > 0)


# What gives an item jewel sockets in place of its rune sockets, English and German: the implicit "Bejewelled" (client
# 1.0.1.1, KeywordPopups: "Bejewelled items have one or more Jewel Sockets and cannot gain Augment Sockets"), Cadigan's
# Epiphany and a few uniques ("Has 6 Jewel Sockets (Hidden)").
JEWEL_SOCKETS = re.compile(r"(?:Bejewelled|Mit Juwelen geschmückt)$|Destroys all Augment Sockets on the item\b"
                           r"|Zerstört alle Augmentationsfassungen\b|Has \d+ Jewel Sockets?\b", re.I)


@lru_cache(maxsize=256)
def _bejewelled(base, unique):
    """Whether the base or the unique has jewel sockets by itself."""
    records = [_items().get(base) or {}] + ([_items().get(unique) or {}] if unique else [])
    lines = [line for record in records for line in (*(record.get("stats") or ()),
                                                     *str((record.get("item") or {}).get("implicit") or "").split("\n"))]
    return any(JEWEL_SOCKETS.match(line.strip()) for line in lines if isinstance(line, str))


def _item_sockets(gear, groups, base="", unique=""):
    """Rune sockets, quality and stated rune names of game, website or Path of Building item text. A jewel socket stands
    in the socket line as well, whatever its letter; GGG's "rune_sockets" does not count it (listings of 31.12.2026)."""
    raw = _raw_item(gear)
    socket_line = SOCKET_LINE.search(raw)
    socketed = gear.get("socketed") if isinstance(gear.get("socketed"), (list, tuple)) else ()
    names = [name for name in imported_runes(gear) if name and name != "?"]
    names += [rune["name"] for rune in socketed if isinstance(rune, dict) and isinstance(rune.get("name"), str)
              and rune["name"] not in ("", "None")][len(names):]
    sockets = max(len(re.findall(r"[A-Za-z]", socket_line[1])) if socket_line else 0, len(imported_runes(gear)),
                  len(socketed))
    if _bejewelled(base, unique) or any(JEWEL_SOCKETS.match(line.strip()) for group in ("implicit", "rune")
                                        for line in groups.get(group, ())):
        sockets = 0
    quality = next((int(match[1]) for line in groups.get("properties", ())
                    if (match := re.match(r"Quality(?: \([^)]*\))?: \+?(\d+)%", line))), None)
    if quality is None and type(gear.get("quality")) is int and gear["quality"] > 0:
        quality = gear["quality"]
    return {"sockets": min(sockets, 6), "quality": quality, "rune_names": tuple(names)}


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


def trade_url(item, league, selected, percentage=80, *, exact_base=None, minimums=None):
    """Build the percent-encoded search URL used by the official website. `exact_base` None searches the bases the
    price check starts on (market_trade_bases), True the item's own base, False every base of its archetype.
    `minimums` names the lowest value of single filters by their id instead of the percentage."""
    league = trade_league_name(league)
    if not league:
        raise ValueError("invalid_league")
    if not 0 <= percentage <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": "securable"}, "stats": [{"type": "and", "filters": []}], "filters": {}}
    if exact_base is None:
        choice = market_trade_bases(item, "en")[0][0]
    else:
        # Without an archetype (endgame items), the whole class.
        choice = _market_base_name(item.base) if exact_base else market_archetype(item) or ""
    if not item.category or item.unique or choice and not choice.startswith(ATTRIBUTE_BASES):
        query["type"] = market_trade_type(_market_base_name(choice or item.base))
    else:
        query["filters"]["type_filters"] = {"filters": {"category": {"option": item.category}}}
    if item.unique:
        query["name"] = market_trade_name(item.unique)
    # Every base of one attribute type: at least 1 of its defences, none of the others.
    equipment = market_attribute_defences(choice)
    for row in item.filters:
        if row.id not in selected:
            continue
        minimum = (minimums or {}).get(row.id, minimum_roll(row.value, percentage))
        limit = {"min": minimum} if minimum is not None else {}
        if row.alternatives:
            query["stats"].append({"type": "count", "value": {"min": 1}, "filters": [
                _alternative_filter(alternative, limit) for alternative in row.alternatives]})
        elif row.group == "equipment":
            if limit:
                equipment[row.id] = limit
        else:
            ident, separator, option = row.id.partition("|")
            if is_affinity_stat(row.id):
                ident, limit = row.id, {}
            elif separator:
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


def market_own_base(item):
    """The key of the item's own base among the choices of market_trade_bases."""
    return _market_base_name(item.base)


def market_trade_type(base):
    """The name GGG's Trade knows a base by. The catalogue keys some bases by their 0.5 name and keeps the 1.0 name
    in name10 (Regalia Longsword → Twilight Longsword); Trade only finds listings under the 1.0 name."""
    return _gear_data()["bases"].get(base, {}).get("name10") or base


def market_trade_name(unique):
    """The name GGG's Trade knows a unique by. The catalogue keys a unique renamed in 1.0 by its 0.5 name and keeps
    the 1.0 name in name10 (Infernoclasp -> Molten Tenet, Horns of Bynden -> Horns of Brynden); Trade only finds
    listings under the 1.0 name (20.12.2026)."""
    return ((_items().get(unique) or {}).get("name10") or (_gear_data()["uniques"].get(unique) or {}).get("name10")
            or unique)


# Armour bases by attribute: their defences follow it, Armour Strength, Evasion Dexterity, Energy Shield Intelligence.
# (attribute, defence filter, German, short form for English and Hybrid)
BASE_ATTRIBUTES = (("str", "ar", "Stärke", "Str"), ("dex", "ev", "Geschick", "Dex"), ("int", "es", "Intelligenz", "Int"))
# A base choice of every base of one attribute type, "attributes:dex" or "attributes:str+int".
ATTRIBUTE_BASES = "attributes:"


BASE_DEFENCE_LINES = {"ar": "Armour:", "ev": "Evasion:", "es": "Energy Shield:"}


def _base_defences(base):
    """The defence filters a base has, ("ev",) for a Dexterity helmet."""
    stats = _gear_data()["bases"].get(base, {}).get("stats") or ()
    return tuple(defence for _, defence, *_ in BASE_ATTRIBUTES
                 if any(str(line).startswith(BASE_DEFENCE_LINES[defence]) for line in stats))


def market_attribute_defences(choice):
    """GGG's equipment filters for a base choice of one attribute type: at least 1 of its defences, none of the
    others. Listings without a defence count as 0 there, so a Dexterity search leaves out Strength/Dexterity."""
    if not choice.startswith(ATTRIBUTE_BASES):
        return {}
    wanted = set(choice.removeprefix(ATTRIBUTE_BASES).split("+"))
    return {defence: {"min": 1} if attribute in wanted else {"max": 0} for attribute, defence, *_ in BASE_ATTRIBUTES}


def _attribute_choices(bases, everything, language):
    """Base choices by attribute type, ("attributes:dex", "Alle Helme (Geschick)"), for the types the class has in
    more than one kind: one, then two attributes, in the order Strength, Dexterity, Intelligence."""
    order = {defence: index for index, (_, defence, *_) in enumerate(BASE_ATTRIBUTES)}
    kinds = {kind for base in bases if 0 < len(kind := _base_defences(base)) < 3}
    if len(kinds) < 2:
        return ()
    words = {defence: (german if language == "de" else short, attribute)
             for attribute, defence, german, short in BASE_ATTRIBUTES}
    choices = []
    for kind in sorted(kinds, key=lambda kind: (len(kind), [order[defence] for defence in kind])):
        label = "/".join(words[defence][0] for defence in kind)
        choices.append((ATTRIBUTE_BASES + "+".join(words[defence][1] for defence in kind), f"{everything} ({label})"))
    return tuple(choices)


@lru_cache(maxsize=64)
def _class_defence_kinds(category):
    """The kinds of defence of an armour class's released bases, ("ev",) or ("ar", "es"); bases of all three aside."""
    return frozenset(kind for base, record in _gear_data()["bases"].items()
                     if record.get("release") != "unreleased" and _trade_category(base) == category
                     and 0 < len(kind := _base_defences(base)) < 3)


def market_archetype(item):
    """The base choice of market_trade_bases that holds every base of the item's archetype: "attributes:int" for
    Energy Shield gloves, "attributes:str+int" for Armour/Energy Shield ones, "" (the whole class) for weapons,
    jewellery, jewels, flasks, quivers, foci and bases of all three defences. None for uniques and endgame items."""
    if item.unique or item.rarity in ("unique", "relic") or not item.category.startswith(BASE_FIRST_CLASSES):
        return None
    kind = _base_defences(_market_base_name(item.base))
    kinds = _class_defence_kinds(item.category) if item.category.startswith("armour.") else frozenset()
    if len(kinds) < 2 or kind not in kinds:
        return ""
    return ATTRIBUTE_BASES + "+".join(attribute for attribute, defence, *_ in BASE_ATTRIBUTES if defence in kind)


def market_base_level(item):
    """The least item level a normal or magic piece of gear compares with: its own, TOP_BASE_LEVEL at most; None for any
    other item."""
    if item.rarity in BASE_RARITIES and item.item_level and (item.category or "").startswith(BASE_LEVEL_CLASSES):
        return min(item.item_level, TOP_BASE_LEVEL)
    return None


def market_exact(item):
    """True for magic gear and jewels, searched as the crafting bases they are: without a tolerance, by their implicit,
    DPS and defences beside their modifiers (Fabi, 31.12.2026; poe2_price_exact). A flask, a charm, a tablet or a
    waystone is used as it is."""
    return bool(item and item.rarity == "magic" and item.market_modifiers is not None
                and (item.category or "").startswith((*BASE_LEVEL_CLASSES, "jewel")))


# GGG's pseudo stats for an open prefix or suffix. "Dictator's Greatsword" is found by an open suffix, the same sword with
# a suffix is not (live listings, 31.12.2026).
OPEN_AFFIXES = {"Prefix": "pseudo.pseudo_number_of_empty_prefix_mods", "Suffix": "pseudo.pseudo_number_of_empty_suffix_mods"}


def market_open_sides(item):
    """The sides of magic or rare gear with room for a modifier, ("Suffix",). What can still be put there is part of the
    price (chat, 31.12.2026). Empty for an item that takes no more, such as a corrupted or mirrored one, and where the
    text names no sides."""
    if (not item or item.unique or item.rarity not in ("magic", "rare")
            or item.fixed or not (item.category or "").startswith((*BASE_LEVEL_CLASSES, "jewel"))):
        return ()
    if not item.affixes:
        # A plain copy: the affix database knows the side of a magic item's one or two modifiers.
        details = market_affix_details(item) if market_exact(item) and not market_trade_unmatched(item) else {}
        taken = {details[row.id][0] for row in market_trade_filters(item)
                 if row.id in details and row.id.partition(".")[0] in EXPLICIT_GROUPS}
        return tuple(side for side in OPEN_AFFIXES if side not in taken) if taken and taken <= set(OPEN_AFFIXES) else ()
    limits = market_affix_limits(item, item.rarity)
    return tuple(side for side in OPEN_AFFIXES if market_affix_slots(item, side) < limits.get(side, 0))


def market_implicits(item):
    """Filter ids of the base's own implicit lines."""
    return tuple(row.id for row in market_trade_filters(item) if row.id.startswith("implicit."))


def market_archetype_first(item):
    """True where the search starts on every base of the archetype (ARCHETYPE_CLASSES): magic and rare armour with a
    defence total, magic and rare weapons with DPS. Elsewhere the defaults stay: a normal item, magic jewellery, a
    jewel or a flask on its own base, rare jewellery and caster weapons on their class. A magic item without an implicit
    always starts on its own base: nothing else in the search tells the base (Fabi, 31.12.2026)."""
    if (item.rarity not in ("magic", "rare") or not item.category.startswith(ARCHETYPE_CLASSES)
            or market_archetype(item) is None or market_exact(item) and not market_implicits(item)):
        return False
    if item.category.startswith("weapon."):
        return market_dps_choice(item) is not None
    return bool(market_defence_filters(item))


# The client's ids of bases no normal, magic or rare item has: those of single uniques ("FourBelt9VerisiumUnique1", the
# Runemastered Heavy Belt), the Timeless Jewel and the fists of an Ascendancy. The workbench hides ten Runemastered ones
# more ("FourCrossbowVerisium5b", the Runemastered Dyad Crossbow): players make those, so they are bases like any other.
UNIQUE_BASE = re.compile(r"/(?:[^/]*(?:Unique|Ascendancy)[^/]*|JewelTimeless)$")


@lru_cache(maxsize=128)
def market_trade_bases(item, language):
    """Return selectable Trade bases and their display labels for the item's class; the first is the one the search
    starts on. Bases nobody can wear but as a unique stay out, unless it is the item's own (UNIQUE_BASE)."""
    names = _gear_data()["deNames"] if language == "de" else {}
    def label(base):
        return names.get(base) or (_items().get(base, {}).get("de") if language == "de" else "") or market_trade_type(base)

    if not item.category or item.unique:
        return ((item.base, label(item.base)),)
    bases = {_market_base_name(base) for base, record in _gear_data()["bases"].items()
             if record.get("release") != "unreleased" and _trade_category(base) == item.category
             and not UNIQUE_BASE.search(_items().get(base, {}).get("gameId") or "")}
    # Tablets, waystones and relics are no gear bases; their records name them.
    bases.update(key for key, record in _items().items() if key == record.get("name")
                 and record.get("kind") in ENDGAME_CATEGORY and _trade_category(key) == item.category)
    bases.add(_market_base_name(item.base))
    # Waystones by tier, the rest by name.
    labels = sorted(((base, label(base)) for base in bases),
                    key=lambda option: (_items().get(option[0], {}).get("mapTier", 0), option[1].casefold(), option[0]))
    german, english = MARKET_CLASS_NAMES[item.category]
    everything = ("", f"Alle {german}" if language != "en" else f"All {english}")
    # "Only Dexterity helmets": every base of one attribute type, whichever base exactly.
    types = _attribute_choices(bases, everything[1], language)
    own = next(option for option in labels if option[0] == _market_base_name(item.base))
    archetype = market_archetype(item)
    wide = next((option for option in (everything, *types) if option[0] == archetype), everything)
    rest = (option for option in (everything, *types, *labels) if option is not wide and option is not own)
    if market_archetype_first(item):
        # Every Intelligence glove, every quarterstaff; the own base is one click away (Fabi, 20.12.2026).
        return (wide, own, *rest)
    if item.category in OWN_BASE_FIRST or item.rarity in ("unique", "relic") or (
            item.rarity in BASE_RARITIES and item.category.startswith(BASE_FIRST_CLASSES)):
        # A Delirium Tablet sells unlike a Ritual Tablet and a waystone by its tier: the search starts on the base.
        # So does a unique whose name is unknown (unidentified): its base tells which uniques it can be. And so do
        # normal items, whose base is what they sell for, and magic jewellery, jewels and flasks, whose base gives
        # their implicit or effect. The archetype comes next.
        return (own, wide, *rest)
    return (everything, *types, *labels)


def market_base_pair(item, language):
    """The two base choices a price check flips between, in the order the search offers them: every base of the
    item's archetype and its own base, each (key, label) of market_trade_bases. None where there is no such pair
    (uniques, endgame items) or where the class leads and the base waits in the further filters (rare jewellery,
    jewels, caster weapons)."""
    archetype = market_archetype(item)
    if archetype is None:
        return None
    choices = market_trade_bases(item, language)
    own = market_own_base(item)
    if not market_archetype_first(item) and choices[0][0] != own:
        return None
    pair = tuple(option for option in choices[:2] if option[0] in (archetype, own))
    if len(pair) != 2 or pair[0][0] == pair[1][0]:
        return None
    return pair


@lru_cache(maxsize=1)
def _market_stat_patterns():
    index, (client, lowered) = defaultdict(list), _client_stat_texts()
    for row in _gear_data().get("marketStatPatterns", ()):
        english, german, references, option, inverted = row
        stats = lowered.intersection(ident.partition(".")[2] for ident in references.values())
        for spelling in dict.fromkeys((english, german)):
            if spelling:
                # The catalogue turns every "reduced", also of a stat GGG lists as "reduced".
                known = {turned for _, stat, turned in client.get(_stat_template(spelling), ()) if stat in stats}
                index[_stat_template(spelling)].append(
                    (spelling, references, option, known.pop() if len(known) == 1 else bool(inverted)))
    return index


# GGG lists these texts under two stats each; only one of them is on listings outside sceptres (checked
# against live listings on 13.12.2026). Sceptres keep either "% increased Spirit" stat, see _market_modifier.
LISTED_STATS = {"# to spirit": "stat_3981240776", "# zu wille": "stat_3981240776",
                "#% increased spirit": "stat_1416406066", "#% erhöhter wille": "stat_1416406066"}


def _market_roll_text(line):
    return BETWEEN_DIGITS.sub(".", ADVANCED_ROLL.sub("", AUGMENTED_MARK.sub("", line.replace("−", "-"))))


# GGG lists many endgame lines in their form for one: "Map contains an additional Rare Chest" for a tablet's "Map
# contains 3 additional Rare Chests", "Adds Abysses to a Map # use remaining" for "10 uses remaining" (listings of
# 13.12.2026). Lines of these categories also compare without numbers, articles and plurals.
LOOSE_CATEGORIES = frozenset({"map.tablet", "map.waystone", "sanctum.relic", "map.barya", ""})
# Categories whose modifiers GGG keeps apart as "sanctum.stat_…": relics and a Barya with Trials in progress.
SANCTUM_CATEGORIES = frozenset({"sanctum.relic", "map.barya"})
# More rerolls, uses, chests or honour is always better: these rows search from the rolled value down, without a
# maximum. Small counts would else search exactly ("2 additional times" ±10% is 2 to 2) and miss better listings: a
# Ritual Tablet with 2 rerolls and 7 uses found 0 of 172 listings (13.12.2026). Barya keep both ends; their trial
# modifiers include drawbacks.
AT_LEAST_CATEGORIES = frozenset({"map.tablet", "map.waystone", "sanctum.relic"})
# Closing descriptions of items, no modifiers (descrText of GGG's listings, 13.12.2026; English and German).
ITEM_DESCRIPTIONS = frozenset(_comparison_text(text) for text in (
    "Can be used in a personal Map Device to add modifiers to a Map.",
    "Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once.",
    "Place this item on the Relic Altar at the start of the Trial of the Sekhemas",
    "Take this item to the Relic Altar at the Trial of the Sekhemas.",
    "Take this item to The Temple of Chaos to participate in a Trial of Chaos.",
    # German: GGG's listings and the client's ClientStrings 1.0.0.3 (two wordings for the Trial of Chaos).
    "Kann in einem persönlichen Kartenapparat verwendet werden, um einer Karte Modifikatoren hinzuzufügen.",
    "Kann in einem Kartenapparat verwendet werden und gewährt dir Zutritt zu einer Karte. Wegsteine können nur einmal "
    "verwendet werden.",
    "Platziere diesen Gegenstand beim Start jeder Prüfung der Sekhemas auf dem Reliktaltar",
    "Bringe diesen Gegenstand zum Reliktaltar in der Prüfung der Sekhemas.",
    "Bringe diesen Gegenstand zum Tempel des Chaos, um an der Prüfung des Chaos teilzunehmen.",
    "Bringt diesen Gegenstand zum Tempel des Chaos, um an einer Prüfung des Chaos teilzunehmen.",
    # Fragments and logbooks (CurrencyItems 1.0.0.3, Directions; German in two wordings).
    "Can be placed in the door at the end of the Trial of Chaos to challenge the Trialmaster.",
    "Kann in die Tür am Ende der Prüfung des Chaos platziert werden, um den Prüfungsmeister herauszufordern.",
    "Travel to the Ruins of Kingsmarch and speak to Makoru to reach the Fallen Star where this item can be used.",
    'Reist zu den Ruinen von Königsmark und sprecht mit Makoru, um zum "Gefallenen Stern" zu gelangen, wo ihr diesen '
    "Gegenstand einsetzen könnt.",
    'Reise zu den Ruinen von Königsmark und sprich mit Makoru, um zum "Gefallenen Stern" zu gelangen, wo du diesen '
    "Gegenstand einsetzen kannst.",
    "Required to reveal the Crux of Nothingness on the Atlas.",
    "Erforderlich, um den Kern des Nichts im Atlas zu enthüllen.",
    "Erforderlich zur Enthüllung des Kerns des Nichts auf dem Atlas.",
    "Consumed via the Atlas at a Logbook Expedition node.",
    "Wird über den Atlas bei einem Knotenpunkt einer Logbuch-Expedition verbraucht.",
    # Jewels (ItemDescriptionPassiveJewel).
    "Place into an allocated Jewel Socket on the Passive Skill Tree. Right click to remove from the Socket.",
    "Platziere das Juwel in einer zugewiesenen Fassung im Fertigkeitenbaum. Mit Rechtsklick kannst du es aus seiner "
    "Fassung entfernen.",
    # Flasks and charms (ClientStrings 1.0.1.1, ItemDescriptionFlask and ItemDescriptionFlaskUtility1).
    "Right click to drink. Can only hold charges while in belt. Refill at Wells or by killing monsters.",
    "Used automatically when condition is met. Can only hold charges while in belt. Refill at Wells or by killing "
    "monsters.",
    "Trinke mit Rechtsklick. Kann nur Füllungen haben, während es sich im Gürtel befindet. Füllt sich auf, wenn du "
    "Monster tötest oder Brunnen benutzt.",
    "Wird automatisch benutzt, wenn die Bedingung erfüllt ist. Kann nur Füllungen haben, während es sich im Gürtel "
    "befindet. Füllt sich auf, wenn du Monster tötest oder Brunnen benutzt.",
))
# Endgame lines GGG words otherwise, by the line's template: {template: stat}, checked against live listings.
ENDGAME_STAT_ALIASES = {
    "#% increased gold found in map": "stat_1276056105",  # Trade: "#% increased Gold found in this Area (Gold Piles)"
    "#% erhöhtes gefundenes gold in der karte": "stat_1276056105",  # "… in der Karte (Goldhaufen)"
    # Trade has only the form for one: "Das erste freigelegte Runenmonster in der Karte wird ein seltenes Monster sein".
    "die ersten # freigelegten runenmonster in der karte werden seltene monster sein": "stat_3963944561",
}


def _plain_word(word):
    """A word without its plural ending: "abysses", "chests" and "uses" read as "abyss", "chest" and "use"."""
    if len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _loose_template(value):
    return " ".join(_plain_word(word) for word in _stat_template(value).split() if word not in ("#", "a", "an"))


@lru_cache(maxsize=1)
def _loose_trade_stats():
    index = defaultdict(lambda: defaultdict(set))
    for entries in _trade_stats().values():
        for group, rows in entries.items():
            for ident, name in rows:
                index[_loose_template(name)][group].add(ident)
    return index


GERMAN_FILLERS = frozenset({"#", "ein", "eine", "einen", "einem", "einer", "eines"})
GERMAN_ENDINGS = ("en", "er", "es", "em", "e", "n", "s")


def _plain_german(word):
    """A German word without its inflection: "zusätzlichen" and "zusätzliche", "Schreine" and "Schrein" agree."""
    while ending := next((ending for ending in GERMAN_ENDINGS
                          if word.endswith(ending) and len(word) - len(ending) >= 4), None):
        word = word[:-len(ending)]
    return word


def _german_template(value):
    return " ".join(_plain_german(word) for word in _stat_template(value).split() if word not in GERMAN_FILLERS)


@lru_cache(maxsize=1)
def _german_trade_stats():
    """({template: {group: ((id, German text), ...)}}, {template without inflection: {group: ids}})."""
    exact, loose = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(set))
    try:
        with gzip.open(TRADE_STATS_DE, "rt", encoding="utf-8") as file:
            stats = json.load(file)["stats"]
    except (OSError, ValueError, KeyError):
        return exact, loose
    for ident, name in stats:
        group = ident.split(".", 1)[0]
        exact[_stat_template(name)][group].append((ident, name))
        loose[_german_template(name)][group].add(ident)
    return exact, loose


def warm_trade_tables():
    """The trade tables only some items read (waystones and tablets go by loose and by GGG's German texts, lines the
    catalogue lacks by the client's), loaded ahead of the first such item. Touches no widget."""
    _trade_stat_texts()
    _german_trade_stats()
    _loose_trade_stats()


def _german_stat_ids(line, group):
    """Trade ids of a German endgame line by GGG's German texts: the exact text and the text without numbers,
    articles and inflection ("Karte enthält 2 zusätzliche Schreine", "Karte enthält einen zusätzlichen Schrein")."""
    exact, loose = _german_trade_stats()
    text = _comparison_text(line)
    entries = exact.get(_stat_template(line))
    found = ({ident for ident, name in entries.get(group, ()) if _trade_matcher(name).fullmatch(text)}
             if entries else set())
    near = loose.get(_german_template(line))
    return found | (set(near.get(group, ())) if near else set())


def _loose_stat_ids(line, group):
    """Trade ids of an endgame line GGG lists in another number form or wording (LOOSE_CATEGORIES)."""
    if stat := ENDGAME_STAT_ALIASES.get(_stat_template(line)):
        ident = f"{group}.{stat}"
        return {ident} if ident in _trade_stat_names() else set()
    loose = _loose_trade_stats().get(_loose_template(line))
    return set(loose.get(group, ())) if loose else set()


# A weapon's own attack lines and an armour piece's own defence lines are local. GGG keeps them under stats of their
# own, "(Local)" or under the same text as for critical hit chance; listings of one-handed swords and body armours
# carried only these on 13.12.2026. The item text does not tell them apart, the item class does.
# {global stat: (local stat, item class)}
LOCAL_STATS = {
    "stat_587431675": ("stat_2375316951", "weapon"),  # #% increased Critical Hit Chance
    "stat_803737631": ("stat_691932474", "weapon"),  # +# to Accuracy Rating
    "stat_681332047": ("stat_210067635", "weapon"),  # #% increased Attack Speed
    "stat_809229260": ("stat_3484657501", "armour"),  # +# to Armour
    "stat_2144192055": ("stat_53045048", "armour"),  # +# to Evasion Rating
    "stat_3489782002": ("stat_4052037485", "armour"),  # +# to maximum Energy Shield
    "stat_2866361420": ("stat_1062208444", "armour"),  # #% increased Armour
    "stat_2106365538": ("stat_124859000", "armour"),  # #% increased Evasion Rating
    "stat_4147897060": ("stat_2481353198", "shield"),  # #% increased Block chance
}


def _item_classes(category):
    """The classes whose own lines are local: "weapon", "armour" (no quiver) and "shield"."""
    classes = {"weapon"} if category.startswith("weapon.") else set()
    if category.startswith("armour.") and category != "armour.quiver":
        classes.add("armour")
    if category in ("armour.shield", "armour.buckler"):
        classes.add("shield")
    return classes


def _local_id(ident, category):
    """The local twin of a global filter id on items whose own property it changes, else the id itself."""
    group, _, stat = ident.partition(".")
    stat, bar, option = stat.partition("|")
    local, kind = LOCAL_STATS.get(stat, (None, None))
    if not local or kind not in _item_classes(category) or f"{group}.{local}" not in _trade_stat_names():
        return ident
    return f"{group}.{local}{bar}{option}"


@lru_cache(maxsize=1)
def _client_stat_texts():
    """({line's template: [(client text, stat, whether it prints the roll the other way round than Trade), ...]},
    stats GGG itself lists by their lowered wording)."""
    index = defaultdict(list)
    try:
        with gzip.open(TRADE_STAT_TEXTS, "rt", encoding="utf-8") as file:
            texts = json.load(file)["texts"]
    except (OSError, ValueError, KeyError):
        return index, frozenset()
    minus = _minus_stats()
    for text, stat, turned in texts:
        if stat in minus:
            index[_unsigned_template(text)].append((text, stat, True))
        else:
            index[_stat_template(text)].append((text, stat, bool(turned)))
    # "#% reduced Flask Charges used" is counted that way round on Trade, unlike in the client: belts with 10 to 30
    # were 10000 listings of "reduced", with -30 to -10 none (23.12.2026).
    names = defaultdict(set)
    for ident, name in _trade_stat_names().items():
        names[ident.partition(".")[2]].add(_stat_template(name))
    lowered = frozenset(stat for template, rows in index.items() for _, stat, turned in rows
                        if turned and template in names[stat])
    return defaultdict(list, {template: [(text, stat, turned != (stat in lowered)) for text, stat, turned in rows]
                              for template, rows in index.items()}), lowered


@lru_cache(maxsize=1)
def _minus_stats():
    """Stats GGG lists with the minus in their text ("-# second to base Energy Shield Recharge delay"): the number
    behind it counts, an item's -0.3 is 0.3."""
    return frozenset(ident.partition(".")[2] for ident, name in _trade_stat_names().items() if name.startswith("-#"))


def _trade_stat_texts():
    return _client_stat_texts()[0]


def _client_turned(ident, line):
    """Whether the client prints the line's roll the other way round than Trade counts the stat behind the filter.
    One rule for both languages: the English line searched 90 to 110, the German one -110 to -90 (23.12.2026)."""
    stat, text = ident.partition(".")[2], _comparison_text(line)
    return stat in _minus_stats() or any(turned and own == stat and _trade_matcher(wording).fullmatch(text)
               for wording, own, turned in _trade_stat_texts().get(_stat_template(line), ()))


def _client_modifier(group, printed, line, category):
    """The filter of a line GGG's list and the catalogue word otherwise, by the client's own texts: GGG lists "Dazes on
    Hit", the item says "18% chance to Daze on Hit"; it lists "#% increased Attack Speed (Local)", the item says "15%
    reduced". Such a line searches the negative value, as GGG files it (listings of 23.12.2026). None if the client
    gives the line no stat of the group."""
    text, names = _comparison_text(line), _trade_stat_names()
    found = {stat: turned for wording, stat, turned in _trade_stat_texts().get(_stat_template(line), ())
             if f"{group}.{stat}" in names and _trade_matcher(wording).fullmatch(text)}
    for stat in tuple(found):
        # Of a stat with a local twin the global one, as for GGG's own texts: _local_id chooses by the item.
        found.pop(LOCAL_STATS.get(stat, ("",))[0], None)
    if len(found) > 1 and category.startswith("flask."):
        kind = "(Charm)" if category == "flask.charm" else "(Flask)"
        found = {stat: turned for stat, turned in found.items() if names[f"{group}.{stat}"].endswith(kind)} or found
    if not found or len(set(found.values())) > 1:
        return None
    ids = tuple(sorted(f"{group}.{stat}" for stat in found))
    inverted = next(iter(found.values()))
    key = _stat_template(line)
    if ((listed := f"{group}.{LISTED_STATS.get(key)}") in ids
            and not (category == "weapon.sceptre" and key.startswith("#%"))):
        # "+20 zu Wille" is the text of two stats, only one of them stands on listings.
        ids = (listed,)
    return TradeFilter(ids[0], printed, selected=True, alternatives=ids if len(ids) > 1 else (), inverted=inverted)


def _market_modifier(group, printed, category):
    if not (row := _market_modifier_text(group, printed, category)):
        return None
    ident = _local_id(row.id, category)
    alternatives = tuple(_local_id(alternative, category) for alternative in row.alternatives)
    if ident == row.id and alternatives == row.alternatives:
        return row
    return replace(row, id=ident, alternatives=alternatives)


def _market_modifier_text(group, printed, category):
    """The trade filter of a printed modifier line by its text alone; _market_modifier makes it local."""
    line = RANGE.sub("1", _market_roll_text(printed))
    if affinity := affinity_of_line(line):
        # Pale Sovereign's Demand: each affinity is a stat of its own, also those the saved stats lack (Greater 1, 2,
        # 11 and 12 on 19.12.2026).
        return TradeFilter(affinity["trade"], printed, selected=True)
    key = _stat_template(line)
    group = "explicit" if group == "mutated" else group
    if category in SANCTUM_CATEGORIES and group == "explicit":
        # "+10% to Honour Resistance" on a relic, "21% increased maximum Life" on a Barya in progress.
        group = "sanctum"
    text = _comparison_text(line)
    direct = {ident for ident, pattern in _trade_stats().get(key, {}).get(group, ())
              if _trade_matcher(pattern).fullmatch(text)}
    curated = {(refs[group], option, inverted) for pattern, refs, option, inverted in _market_stat_patterns().get(key, ())
               if group in refs and _trade_matcher(pattern).fullmatch(text)}
    if category in LOOSE_CATEGORIES and not any(option is not None or inverted for _, option, inverted in curated):
        # "Map contains an additional Strongbox" is the text of one stat and the form for one of "Map contains #
        # additional Strongboxes"; tablets roll both. The search counts a listing with either. A German line goes by
        # GGG's German texts, also where the catalogue does not translate it (most tablet modifiers).
        if loose := _loose_stat_ids(line, group) | _german_stat_ids(line, group):
            direct |= loose | {ident for ident, _, _ in curated}
            curated = set()
    if category == "weapon.sceptre" and key in ("#% increased spirit", "#% erhöhter wille"):
        candidates = direct | {ident for ident, _, _ in curated}
        if len(candidates) > 1:
            ids = tuple(sorted(candidates))
            return TradeFilter(ids[0], printed, selected=True, alternatives=ids)
    if len(direct) > 1 and (stat := LISTED_STATS.get(key)):
        direct = {ident for ident in direct if ident.partition(".")[2] == stat} or direct
    if len(direct) > 1 and not curated:
        # GGG keeps more texts under several stats ("+# to all Attributes", "Blood Magic" also as a keystone choice);
        # the search counts a listing that carries any of them.
        ids = tuple(sorted(direct, key=lambda ident: ("|" in ident, ident)))
        return TradeFilter(ids[0], printed, selected=True, alternatives=ids)
    if len(direct) == 1:
        ident = next(iter(direct))
        curated = {row for row in curated if row[0] == ident}
        if not curated:
            return TradeFilter(ident, printed, selected=True, inverted=_client_turned(ident, line))
    if len(curated) > 1 and not any(inverted for _, _, inverted in curated):
        # A keystone stands as its own stat and as an option of "Allocates #" (Zealot's Oath)
        ids = tuple(sorted({f"{ident}|{option}" if option is not None else ident for ident, option, _ in curated},
                           key=lambda ident: ("|" in ident, ident)))
        return TradeFilter(ids[0], printed, selected=True, alternatives=ids)
    if len(curated) != 1:
        return _client_modifier(group, printed, line, category)
    ident, option, inverted = next(iter(curated))
    if (not direct and option is None and (client := _client_modifier(group, printed, line, category))
            and ident not in (client.id, *client.alternatives)):
        # The catalogue names another stat than the client for the wording ("+1 Charm Slot" on a belt as "Has # Charm
        # Slot"; "Chance, bei Treffer Bluten zu verursachen"): the client knows its own lines.
        return client
    key = f"{ident}|{option}" if option is not None else ident
    # A number printed with its sign ("+20% to Fire Resistance while on Low Life") is the stat's own: nothing to turn.
    roll = NUMERIC.search(line)
    turned = (inverted or _client_turned(ident, line)) and not (roll and roll[0][0] in "+-")
    return TradeFilter(key, printed, selected=True, inverted=turned)


# Stats of the item or its wearer that only gain by rising. Others are sought lowered: "25% reduced Duration of Ignite on
# You", "Rerolling Favours … costs 23% reduced Tribute".
RISING = re.compile(r"#% increased (?:(?:Attack|Cast|Skill|Movement) Speed|(?:Physical |Spell |Attack )?Damage|"
                    r"Critical Hit Chance|Armour|Evasion Rating|Spirit|(?:maximum )?(?:Life|Mana|Energy Shield))"
                    r"(?: \(Local\))?", re.I)


def market_row_name(row):
    """GGG's English text of a row's stat, by which poe2_trade_interest weighs it; "" for a line that lowers what
    buyers want raised: "15% reduced Attack Speed" is no Attack Speed they look for."""
    name = trade_stat_name(row.id) or row.text
    return "" if row.inverted and RISING.fullmatch(name) else name


@lru_cache(maxsize=128)
def market_trade_filters(item):
    """Expose the actual item modifiers supported by the marketplace proxy."""
    rows = _market_trade_rows(item)
    return tuple(replace(row, at_least=True) for row in rows) if item.category in AT_LEAST_CATEGORIES else rows


def _market_trade_rows(item):
    if item.market_modifiers is None:
        return tuple(TradeFilter(row.id, row.text, row.value, row.group, not item.unique)
                     for row in item.filters if row.group == "stat" and not row.id.startswith("pseudo."))
    filters, lines = {}, defaultdict(list)
    for row in printed_rows(item.market_modifiers, item.category):
        row = replace(row, selected=False) if item.unique else row
        if row.id not in filters or filters[row.id].inverted and not row.inverted:
            # "15% reduced Attack Speed" beside "20% increased": the line that gives the stat stands for it.
            filters[row.id] = row
        lines[row.id].append((row.text, row.inverted))
    return tuple(_summed_row(row, lines[row.id]) if len(lines[row.id]) > 1 else row for row in filters.values())


def printed_rows(modifiers, category):
    """The rows of printed (group, line) pairs in their order, a stat over several lines as one; without the lines GGG does
    not search."""
    index = 0
    while index < len(modifiers):
        row = _market_modifier(*modifiers[index], category)
        row, taken = (row, 1) if row else _joined_modifier(modifiers, index, category)
        index += taken
        if row:
            yield row


def _joined_modifier(modifiers, index, category):
    """(row, lines taken) for a stat GGG keeps as one text of several lines, such as "#% chance when collecting an
    Elemental Infusion to gain an" and "additional Elemental Infusion of the same type"; (None, 1) if none fits."""
    group = modifiers[index][0]
    for end in range(index + 2, min(index + 5, len(modifiers) + 1)):
        if modifiers[end - 1][0] != group:
            break
        if row := _market_modifier(group, "\n".join(line for _, line in modifiers[index:end]), category):
            return row, end - index
    return None, 1


def _summed_row(row, lines):
    """One row for several lines of one stat, summed as the game and GGG's index sum them: "12% increased Rarity of
    Items found" as prefix and "15%" as suffix search 27% (live listings, 13.12.2026). Lines whose numbers do not pair
    up keep the first line alone. Lines that turn the stat the other way stand beside the row (against)."""
    if against := tuple(line for line, inverted in lines if inverted != row.inverted):
        row = replace(row, against=against)
    lines = [line for line, inverted in lines if inverted == row.inverted]
    rolls = [NUMERIC.findall(_market_roll_text(line)) for line in lines]
    if len(lines) < 2 or not rolls[0] or any(len(numbers) != len(rolls[0]) for numbers in rolls):
        return row
    sums = iter(sum(map(Decimal, column)) for column in zip(*rolls))

    def summed(match):
        value = next(sums)
        return ("+" if match[0].startswith("+") and value >= 0 else "") + format(value, "f")

    text = NUMERIC.sub(summed, _market_roll_text(lines[0]))
    return replace(row, text=text, sources=tuple(lines))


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


def _decimal_points(line):
    """German lines write "13,1"."""
    return re.sub(r"(?<=\d),(?=\d)", ".", line)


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
                        for template in {_stat_template(_decimal_points(spelling)) for spelling in spellings}:
                            index[template].append(entry)
    return index


def _affix_template(line):
    # The tiers leave out what stands before the modifiers of a Time-Lost Jewel.
    return _stat_template(_decimal_points(RADIUS.sub("", _market_roll_text(line))))


def _tier_line(base, line):
    """The line as a tier of the base words it where the value turned the words around: "-20% increased" for "20%
    reduced", "1 times" for "1 time". Only for a tier that holds the value, every other line stays."""
    index = _affix_index(base)
    if _affix_template(line) in index:
        return line
    return next((other for other in tier_wordings(_market_roll_text(line))
                 if _fitting(index.get(_affix_template(other), ()), other)), line)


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
    side = _affix_sides(item.base).get(_affix_template(_tier_line(item.base, line)), "")
    if side or item.category or not item.affixes:
        return side
    # An item without affixes in the database (Prospero's Coin): the headers of the advanced copy name the sides.
    lines = [text for group, text in item.market_modifiers or () if group == "explicit"]
    if line not in lines or len(set(item.affixes)) > 1 and len(lines) != len(item.affixes):
        return ""
    return item.affixes[lines.index(line)] if len(lines) == len(item.affixes) else item.affixes[0]


def _fitting(entries, line):
    """The entries of _affix_index whose ranges hold the values of a rolled line."""
    rolls = [(Decimal(match["value"]), (Decimal(match["low"]), Decimal(match["high"])) if match["low"] else None)
             for match in ROLL.finditer(re.sub(r"(?<=\d),(?=\d)", ".", line.replace("−", "-")))]
    return [entry for entry in entries if len(entry[4]) == len(rolls) and all(
        tuple(sorted(bounds)) == limits if bounds else limits[0] <= value <= limits[1]
        for (value, bounds), limits in zip(rolls, entry[4]))]


def _affix_tier(base, line, side="", name=""):
    """The database tier (1 is best) of a rolled modifier line, or None if the roll fits no single tier."""
    line = _tier_line(base, line)
    entries = [entry for entry in _affix_index(base).get(_affix_template(line), ()) if not side or entry[0] == side]
    if name:
        named = {entry[2] for entry in entries if name.casefold() in entry[3]}
        if len(named) == 1:
            return named.pop()
    fitting = _fitting(entries, line)
    # The ordinary affix pool first; essences and other sources have tiers of their own.
    tiers = {entry[2] for entry in fitting if entry[1]} or {entry[2] for entry in fitting}
    return tiers.pop() if len(tiers) == 1 else None


@dataclass(frozen=True)
class TierStep:
    """One tier of a modifier on a base, as the crafting helper knows it: the tier (1 is best), the item level it
    needs and its roll range."""
    tier: int
    level: int
    low: Decimal
    high: Decimal


@lru_cache(maxsize=64)
def _tier_families(base):
    """{English or German stat template: [(side, family, (TierStep, ...)), ...]} of the base's ordinary affix pool:
    each family whose lines name the stat with one number, with that number's range in every tier."""
    profiles = catalogue().get("profiles", {})
    index = defaultdict(list)
    for key in profile_keys(AffixFilters(base=base), profiles):
        for _, section, families in profiles[key][4]:
            side = next((side for side in ("Prefix", "Suffix") if section.endswith(side)), "")
            if not side or not section.startswith("Base "):
                continue
            for family, variants in families:
                for position, line in enumerate(variants[0][4] if variants else ()):
                    steps = []
                    for variant in variants:
                        bounds = _roll_bounds(variant[4][position]) if position < len(variant[4]) else ()
                        if len(bounds) != 1:
                            break
                        steps.append(TierStep(variant[0], variant[1], *bounds[0]))
                    else:
                        german = variants[0][5][position] if position < len(variants[0][5]) else line
                        for template in {_stat_template(line), _stat_template(_decimal_points(german))}:
                            index[template].append((side, family, tuple(sorted(steps, key=lambda step: step.tier))))
    return index


def market_tier_ladder(item, row):
    """The tiers a modifier row of one number can have on the item's base, best first: (TierStep, ...). Empty where
    the affix database cannot tell: uniques, totals, several numbers, or a stat no single family of the ordinary
    pool fits (Dom, 21.12.2026: the price check shows beginners which values a modifier can reach at all)."""
    group = row.id.partition(".")[0]
    if (item.unique or not item.base or row.sources or "|" in row.id or "\n" in row.text
            or group not in ("explicit", "fractured")):
        return ()
    value = market_own_value(row)
    if value is None:
        return ()
    value = Decimal(str(value))
    side, tier = market_affix_details(item).get(row.id, ("", None))
    roll = ROLL.search(row.text.replace("−", "-"))
    printed = tuple(sorted((Decimal(roll["low"]), Decimal(roll["high"])))) if roll and roll["low"] else None
    fitting = {}
    for family_side, family, steps in _tier_families(item.base).get(
            _affix_template(_tier_line(item.base, row.text)), ()):
        if side in ("Prefix", "Suffix") and family_side != side:
            continue
        if any(step.low <= value <= step.high for step in steps):
            fitting[family] = steps
    # The range the item prints names its family best, then the tier the game gives; the data may be a patch behind
    # the game, so a roll that fits one family alone still counts.
    for keep in (lambda step: printed == (step.low, step.high),
                 lambda step: type(tier) is int and step.tier == tier and step.low <= value <= step.high):
        named = {family: steps for family, steps in fitting.items() if any(map(keep, steps))}
        if named:
            fitting = named
            break
    return next(iter(fitting.values())) if len(fitting) == 1 else ()


def market_tier_of(ladder, value, tier=None):
    """The step of `ladder` the roll `value` falls in, the game's `tier` first where tiers overlap; None outside."""
    value = Decimal(str(value))
    steps = [step for step in ladder if step.low <= value <= step.high]
    return next((step for step in steps if step.tier == tier), steps[0] if steps else None)


EXPLICIT_GROUPS = ("explicit", "desecrated", "crafted", "fractured", "mutated")


@lru_cache(maxsize=128)
def market_summed_parts(item):
    """{filter id: ((section, tier, line), ...)} of the rows that sum several modifier lines, one entry per line.

    Section and tier as market_affix_details gives them for a row of one line, the line without its tier range:
    rarity as prefix and suffix gives (("Prefix", 2, "12% increased …"), ("Suffix", 3, "15% increased …"))."""
    named = defaultdict(list)
    for group, side, name, corrupted, line in item.headers:
        if row := _market_modifier(group, line, item.category):
            named[row.id, row.inverted].append((side, name, corrupted))
    parts = {}
    for row in market_trade_filters(item):
        if not row.sources:
            continue
        group = row.id.partition(".")[0]
        entries, known = [], named[row.id, row.inverted]
        for index, line in enumerate(row.sources):
            side, name, corrupted = known[index] if index < len(known) else ("", "", False)
            if group in EXPLICIT_GROUPS:
                side = side or market_affix_side(item, line)
                tier = _affix_tier(item.base, line, side, name) if side else None
                entries.append((side or "other", "corrupted" if tier is None and corrupted else tier,
                                _market_roll_text(line)))
            else:
                entries.append(("implicit" if group == "implicit" else "rune" if group == "rune" else "other",
                                "", _market_roll_text(line)))
        parts[row.id] = tuple(entries)
    return parts


MORE_AFFIXES = re.compile(r"\+1 (Pr[eä]fix|Suffix)\b", re.IGNORECASE)


def market_affix_limits(item, rarity):
    """{"Prefix": most, "Suffix": most} modifiers the item holds at a rarity. Three a side is only the rule of rare
    gear: a jewel and a Tablet hold two, a flask or charm is never rare, a Dusk Ring holds four and two. The window
    offered free slots on a full jewel or Tablet (feedback 25.12.2026)."""
    import poe2_crafting_engine as engine
    from poe2_tablets import SIDE_LIMIT

    if item.category == "map.tablet":
        return dict.fromkeys(("Prefix", "Suffix"), SIDE_LIMIT.get(rarity, 0 if rarity == "normal" else SIDE_LIMIT["rare"]))
    rarity = rarity if rarity in AFFIX_LIMITS else "rare"
    known, db = {"base": item.base, "rarity": rarity, "mods": []}, engine.bench()
    found = engine.limits(known, db, rarity) or engine.limits(known, db, "magic") or [AFFIX_LIMITS[rarity]] * 2
    limits = dict(zip(("Prefix", "Suffix"), found))
    if item.category == "jewel" and rarity == "rare":
        # The modifier of a liquid emotion: "+1 Suffix Modifier allowed", its slot is worth one on the other side.
        for _, line in item.market_modifiers or ():
            if more := MORE_AFFIXES.match(line):
                limits["Suffix" if more.group(1).casefold() == "suffix" else "Prefix"] += 1
    return limits


def market_affix_slots(item, side):
    """How many prefix or suffix slots the item's own modifiers take, or None if the dialog has to count its rows.

    Advanced text names each affix once above its lines: a hybrid affix of two lines takes one slot, rarity as prefix
    and suffix two, and a hidden desecrated modifier its own."""
    return item.affixes.count(side) if item.affixes else None


def market_summed_slots(item):
    """Affix sides a summed row takes beyond its first line: ("Suffix",) for rarity as prefix and suffix."""
    return tuple(side for parts in market_summed_parts(item).values() for side, _, _ in parts[1:]
                 if side in ("Prefix", "Suffix"))


@lru_cache(maxsize=128)
def market_affix_details(item):
    """{filter id: (section, tier)} for the item's trade filters.

    Section is "implicit", "Prefix", "Suffix", "rune" or "other". Tier is the database tier (1 is best), "implicit",
    "corrupted" or "sanctified" for rows the database does not rank, None if it cannot tell, or "" for runes.
    """
    headers, lines = {}, {}
    for group, side, name, corrupted, line in item.headers:
        lines.setdefault(line, (side, name, corrupted, line))
        row = _market_modifier(group, line, item.category)
        if row and (row.id not in headers or headers[row.id][4] and not row.inverted):
            # The line that gives the stat names the affix, not the "15% reduced Attack Speed" of another one.
            headers[row.id] = (side, name, corrupted, line, row.inverted)
    details = {}
    summed = market_summed_parts(item)
    for row in market_trade_filters(item):
        group = row.id.partition(".")[0]
        # A stat of several lines stands under the header of its first line.
        first = row.text.split("\n")[0]
        side, name, corrupted, line = headers.get(row.id, ())[:4] or lines.get(first) or ("", "", False, first)
        if parts := summed.get(row.id):
            # A summed row stands with its first line and counts as good as its best tier.
            tiers = sorted(tier for _, tier, _ in parts if type(tier) is int)
            details[row.id] = (parts[0][0], tiers[0] if tiers else parts[0][1])
        elif group == "implicit":
            details[row.id] = ("implicit", "corrupted" if corrupted else "implicit")
        elif group in ("explicit", "desecrated", "crafted", "fractured", "mutated"):
            side = side or market_affix_side(item, line)
            tier = _affix_tier(item.base, line, side, name) if side else None
            if tier is None:
                # A sanctified roll can leave every tier range.
                tier = "corrupted" if corrupted else "sanctified" if "sanctified" in item.states else None
            details[row.id] = (side or "other", tier)
        elif group == "rune":
            details[row.id] = ("rune", "")
        else:
            details[row.id] = ("other", "corrupted" if corrupted or group == "enchant" and any(
                state in item.states for state in ("corrupted", "twice_corrupted")) else "")
    return details


BONDED = "Bonded: "
RUNE_ARMOUR = {"helmet": "helmet", "chest": "body armour", "gloves": "gloves", "boots": "boots", "shield": "shield",
               "buckler": "buckler", "focus": "focus"}
RUNE_WEAPONS = {"onemace": "one hand mace", "twomace": "two hand mace", "onesword": "one hand sword",
                "twosword": "two hand sword", "warstaff": "quarterstaff", "bow": "bow", "crossbow": "crossbow",
                "spear": "spear", "dagger": "dagger", "talisman": "talisman"}


def _rune_classes(category):
    """Socket effect classes of the augment data for a trade category, the most specific first; () if unknown."""
    kind, _, name = category.partition(".")
    if kind == "armour" and name in RUNE_ARMOUR:
        return (RUNE_ARMOUR[name], *(("shield",) if name == "buckler" else ()), "armour")
    if kind == "weapon" and name in ("wand", "staff"):
        return (name, "caster", "martial weapon wand or staff", "any weapon")
    if kind == "weapon" and name == "sceptre":
        return ("sceptre", "caster", "any weapon")
    if kind == "weapon":
        return (*((RUNE_WEAPONS[name],) if name in RUNE_WEAPONS else ()),
                *(("sword",) if name in ("onesword", "twosword") else ("trap",) if name == "trap" else ()),
                "weapon", "martial weapon wand or staff",
                "any weapon")
    return ()


@lru_cache(maxsize=32)
def _rune_effects(category):
    """(ident, rank, lines, bonded lines) for each augment and socket class that fits the category."""
    from poe2_lexicon_explain import augments

    classes = _rune_classes(category)
    result = []
    for ident, effects in augments().items():
        for kind, texts in effects.items() if isinstance(effects, dict) else ():
            if classes and kind not in classes or not isinstance(texts, dict):
                continue
            lines = tuple(" ".join(line.split()) for line in texts.get("en", ()) if isinstance(line, str))
            main = tuple(line for line in lines if not line.startswith(BONDED))
            if main:
                result.append((ident, classes.index(kind) if classes else 0, main,
                               tuple(line for line in lines if line.startswith(BONDED))))
    return tuple(result)


def rune_texts(name, category, german=False):
    """(lines, bonded lines) of the augment `name` in an item of the category, as the client writes them; None without
    any for it."""
    from poe2_lexicon_explain import augments

    classes, effects = _rune_classes(category), augments().get(_rune_named(name))
    texts = min(((classes.index(kind), texts) for kind, texts in (effects or {}).items()
                 if kind in classes and isinstance(texts, dict)), key=lambda row: row[0], default=(0, {}))[1]
    lines = [" ".join(line.split()) for line in texts.get("de" if german else "en") or () if isinstance(line, str)]
    if not lines:
        return None
    bonded = ("Verbunden: ", BONDED)
    return (tuple(line for line in lines if not line.startswith(bonded)),
            tuple(line for line in lines if line.startswith(bonded)))


def _rune_record(ident):
    from poe2_lexicon_explain import currencies

    return currencies().get(ident, {})


def _rune_named(name):
    from poe2_lexicon_explain import currencies

    wanted = name.casefold()
    return next((ident for ident, row in currencies().items() if row.get("socketEffects") and wanted in (
        str(row.get("name", "")).casefold(), str(row.get("de", "")).casefold(),
        *(str(alias).casefold() for alias in row.get("aliases", ())))), "")


def _scaled(line, effect, count):
    """Whether a summed rune line is `count` times the effect line, as the game prints identical runes."""
    if _stat_template(line) != _stat_template(effect):
        return False
    values, single = NUMERIC.findall(line), NUMERIC.findall(effect)
    return len(values) == len(single) > 0 and all(Decimal(a) == Decimal(b) * count for a, b in zip(values, single))


@lru_cache(maxsize=128)
def market_runes(item):
    """The runes, soul cores and idols in the item's sockets, matched by their lines in the item text.

    The game copies only the effects, so each rune comes from the augment data: the one whose lines for this
    item class appear in the text. Identical runes print one summed line. Lines no single rune explains
    keep ident "".
    """
    lines = [" ".join(line.split()) for group, line in item.market_modifiers or () if group == "rune"]
    free = list(lines)
    effects = _rune_effects(item.category)
    found = []

    def claim(ident, claimed, count=1):
        for line in claimed:
            free.remove(line)
        found.append([ident, list(claimed), count])

    for name in item.rune_names:
        ident = _rune_named(name)
        options = [entry for entry in effects if entry[0] == ident]
        if ident and options:
            entry = min(options, key=lambda entry: entry[1])
            claimed = [line for line in entry[2] if line in free]
            if claimed:
                claim(ident, claimed)
    for line in lines:
        if line not in free or line.startswith(BONDED):
            continue
        fitting = [entry for entry in effects if line in entry[2] and all(part in free for part in entry[2])]
        count = 1
        if not fitting:
            for count in range(2, max(2, item.sockets) + 1):
                fitting = [entry for entry in effects if len(entry[2]) == 1 and _scaled(line, entry[2][0], count)]
                if fitting:
                    break
        best = min(((-len(entry[2]), entry[1]) for entry in fitting), default=None)
        idents = {entry[0] for entry in fitting if (-len(entry[2]), entry[1]) == best}
        if len(idents) == 1:
            entry = next(entry for entry in fitting if entry[0] in idents)
            claim(entry[0], [line] if count > 1 else list(entry[2]), count)
        else:
            claim("", [line])
    for line in [line for line in free if line.startswith(BONDED)]:
        owner = next((rune for rune in found if rune[0] and any(
            line in entry[3] for entry in effects if entry[0] == rune[0])), None)
        if owner:
            free.remove(line)
            owner[1].append(line)
        else:
            claim("", [line])
    result = []
    for ident, claimed, count in found:
        record = _rune_record(ident) if ident else {}
        result.append(SocketedRune(ident, str(record.get("name", "")), str(record.get("de", "")),
                                   str(record.get("imageLocal") or record.get("icon") or ""), tuple(claimed), count))
    return tuple(result)


def market_sockets(item):
    """Art per rune socket: the rune's art, None for a filled socket of unknown rune, "" for an empty one."""
    runes = market_runes(item)
    filled = [rune.icon for rune in runes if rune.ident for _ in range(rune.count)]
    filled += [None for rune in runes if not rune.ident and not all(line.startswith(BONDED) for line in rune.lines)]
    # The item text's socket count wins over lines that may belong to a rune the data does not know.
    filled = filled[:item.sockets or 6]
    return tuple(filled + [""] * max(0, item.sockets - len(filled)))


# Rune sockets an Artificer's Orb gives at most: two on body armour and two-handed weapons, one on other weapons and
# armour (poe2wiki "Item socket"). An Exceptional base has one more (Fabi's Tasalian Focus with two, 20.12.2026; his
# Trarthan Cannon and Warmonger Bow with three), a corruption may add one as well. The night runs' 570 uncorrupted
# listings of 19./20.12. kept to it: gloves and boots never more than one, daggers and spears two at most, bows and
# quarterstaves three at most.
SOCKET_LIMITS = {**dict.fromkeys(("armour.chest", "weapon.bow", "weapon.crossbow", "weapon.staff", "weapon.talisman",
                                  "weapon.twoaxe", "weapon.twomace", "weapon.twosword", "weapon.warstaff"), 2),
                 **dict.fromkeys(("armour.boots", "armour.buckler", "armour.focus", "armour.gloves", "armour.helmet",
                                  "armour.shield", "weapon.claw", "weapon.dagger", "weapon.flail", "weapon.oneaxe",
                                  "weapon.onemace", "weapon.onesword", "weapon.sceptre", "weapon.spear",
                                  "weapon.wand"), 1)}
# Runeforged (Verisium) and Runemastered bases (GGG's Trade lists uniques on them, 21.12.2026): what sockets they may
# have is not known here, so their sockets say nothing.
RUNEFORGED = re.compile(r"^(?:Runeforged|Runemastered|Runengeschmiedet(?:e|er|es|en|em)?|Runenveredelt(?:e|er|es|en|em)?)\s",
                        re.I)
# A unique's own sockets: "Has 3 Sockets" (Serle's Grit), "Has 4 Augment Sockets (Hidden)" (Greymake).
UNIQUE_SOCKETS = re.compile(r"^Has (\d+) (?:\w+ )?Sockets?\b", re.I)


def _unique_sockets(name):
    """The sockets a unique has by its own modifiers, 0 for none."""
    record = _items().get(name) or (_gear_data()["uniques"].get(name) or {})
    counts = [int(found.group(1)) for line in record.get("stats") or () if isinstance(line, str)
              if (found := UNIQUE_SOCKETS.match(line.strip()))]
    return max(counts, default=0)


def market_socket_limit(item):
    """The rune sockets the item's class can have (SOCKET_LIMITS), a unique's own ones counted; None if unknown."""
    limit = SOCKET_LIMITS.get(item.category)
    if limit is not None and item.unique:
        limit = max(limit, _unique_sockets(item.unique))
    return limit


def _item_head(raw):
    """The name and base lines of a copied item."""
    return [line.strip() for line in (raw or "").split("--------", 1)[0].splitlines()
            if not line.startswith(("Item Class:", "Gegenstandsklasse:", "Rarity:", "Seltenheit:"))]


def _beyond_sockets(item, raw, spare=0):
    """Whether the item has more than `spare` rune sockets beyond what its class can have. Weapons and armour only."""
    limit = market_socket_limit(item)
    return (limit is not None and (item.sockets or 0) > limit + spare
            and not any(RUNEFORGED.match(line) for line in (*_item_head(raw), item.base or "")))


def market_extra_sockets(item, raw=""):
    """Whether the item has a rune socket beyond what its class can have, from an Exceptional base or a corruption:
    either way the socket makes the price. Fabi's corrupted Svalinn with two (30.12.2026): 7 Divine Orbs without the
    sockets in the search, 50 with them."""
    return item is not None and _beyond_sockets(item, raw)


def market_exceptional(item, raw=""):
    """Why the item is an Exceptional base, () for any other: "name" where the copy says so (a normal item:
    "Exceptional <base>", ClientStrings ExceptionalItem; a magic or rare one carries no such word), "sockets" for a
    rune socket beyond what its class can have. Weapons and armour only. A unique counts too (cephblub, 21.12.2026:
    a Constricting Command with two sockets, uncorrupted, sold for about 100 Divine Orbs; poe.ninja's price of the
    usual copy was a few Chaos Orbs), unless its own modifiers give it the sockets. A corrupted item may owe a socket
    to its corruption: only one beyond that counts. Quality says nothing: an Exceptional base drops with more than
    20 % (poe2db "Exceptional Item"), but 1.0's quality currencies exceed the maximum by up to 10 % as well."""
    if item is None or not (item.category or "").startswith(("armour.", "weapon.")):
        return ()
    reasons = []
    if any(BASE_DECORATIONS[0].match(line) for line in _item_head(raw)):
        reasons.append("name")
    corrupted = 2 if "twice_corrupted" in item.states else 1 if "corrupted" in item.states else 0
    if _beyond_sockets(item, raw, corrupted):
        reasons.append("sockets")
    return tuple(reasons)


@dataclass(frozen=True)
class Hybrid:
    """One prefix or suffix that gives several stats: its name in the game's language, its tier (None if unknown), its
    lines as the item prints them and the Trade filters they search."""
    side: str
    name: str
    tier: object
    lines: tuple
    idents: tuple


@lru_cache(maxsize=128)
def market_hybrids(item):
    """The item's hybrid modifiers, in order. The game's copy names each modifier in a header above its lines, so two
    lines below one name are one modifier (Dom, 31.12.2026)."""
    found, current, before = [], None, None
    for group, side, name, _, line in item.headers:
        if not side or group not in EXPLICIT_GROUPS:
            current = before = None
            continue
        if before != (group, side, name) or not name:
            current, before = [], (group, side, name)
            found.append((side, name, current))
        current.append((group, line))
    hybrids = []
    for side, name, lines in found:
        rows = [(row.id, line) for group, line in lines if (row := _market_modifier(group, line, item.category))]
        idents = tuple(dict.fromkeys(ident for ident, _ in rows))
        if len(idents) > 1:
            tier = next((tier for _, line in rows if (tier := _affix_tier(item.base, line, side, name)) is not None), None)
            hybrids.append(Hybrid(side, name, tier, tuple(_market_roll_text(line) for _, line in rows), idents))
    return tuple(hybrids)


@lru_cache(maxsize=128)
def market_default_filters(item):
    """The item's trade filters with the modifiers a buyer most likely compares checked, the others not."""
    rows = market_trade_filters(item)
    if item.unique or item.market_modifiers is None:
        return rows
    details = market_affix_details(item)
    # A coin has no Trade category; its suffix makes the price (poe2_trade_interest.preselected).
    kind = "coin" if item.base == COIN_BASE else item.category
    chosen = preselected(kind, ((row.id, market_row_name(row), row.id.partition(".")[0],
                                          *details.get(row.id, ("other", None))) for row in rows))
    chosen = {*chosen, *market_alone_resistances(item), *market_chaos_beside(item)}
    if market_exact(item):
        # The second modifier makes the price as well, whatever its tier: tier 2 Physical Damage sells for 2 Divine Orbs
        # beside Dexterity, for 30 beside Attack Speed (chat, 31.12.2026). One nobody pays for stays out.
        chosen.update(row.id for row in rows if row.id.partition(".")[0] in EXPLICIT_GROUPS
                      and interest(item.category, market_row_name(row)) > 1)
        # A hybrid is one modifier: half of it would find the single modifier that takes the same place, and that leaves
        # a different item. Not the line that is worth nothing, nor a second hybrid that only shares the first one's
        # other line. The base is known by its implicit.
        worth = {row.id: interest(item.category, market_row_name(row)) for row in rows}
        chosen |= {ident for hybrid in market_hybrids(item) if chosen.intersection(hybrid.idents)
                   for ident in hybrid.idents if worth.get(ident)}
        chosen.update(market_implicits(item))
    return tuple(replace(row, selected=row.id in chosen) for row in rows)


@lru_cache(maxsize=128)
def market_key_rows(item):
    """Filter ids of the item's own key modifiers (poe2_trade_interest.KEY_MODIFIERS), starred in the item check.

    Implicit and enchanted lines count as well: a corrupted "+1 to Level of all Spell Skills" sells like a rolled one.
    Runes, totals and DPS stay out; they are no modifier of the item itself."""
    keys = set()
    for row in market_trade_filters(item):
        if row.id.partition(".")[0] not in (*EXPLICIT_GROUPS, "implicit", "enchant") or "|" in row.id:
            continue
        roll = market_own_value(row)
        if key_modifier(item.category, trade_stat_name(row.id) or row.text, roll, row.id):
            keys.add(row.id)
    return frozenset(keys)


TWIN_CATEGORIES = ("accessory.", "armour.", "weapon.")
# Pseudo totals sum several modifier lines into one Trade stat, as Exiled Exchange 2 offers them. GGG's sums, checked
# with exact totals on ten listings each on 13.12.2026: life counts 2 per Strength and mana 2 per Intelligence,
# "+# to all Attributes" counts as every attribute and "all Elemental Resistances" as every element; implicit and
# rune lines count. Bonded rune lines stay out, they apply only under a condition.
PSEUDO_PARTS = {
    "# to maximum life": ("life",), "# to maximum mana": ("mana",),
    "# to strength": ("str",), "# to dexterity": ("dex",), "# to intelligence": ("int",),
    "# to all attributes": ("str", "dex", "int"), "# to strength and dexterity": ("str", "dex"),
    "# to strength and intelligence": ("str", "int"), "# to dexterity and intelligence": ("dex", "int"),
    "#% to fire resistance": ("fire",), "#% to cold resistance": ("cold",),
    "#% to lightning resistance": ("lightning",), "#% to chaos resistance": ("chaos",),
    "#% to all elemental resistances": ("fire", "cold", "lightning"),
    "#% to fire and cold resistances": ("fire", "cold"), "#% to fire and lightning resistances": ("fire", "lightning"),
    "#% to cold and lightning resistances": ("cold", "lightning"),
    "#% to fire and chaos resistances": ("fire", "chaos"), "#% to cold and chaos resistances": ("cold", "chaos"),
    "#% to lightning and chaos resistances": ("lightning", "chaos"),
}
ELEMENTS = {"fire": 1, "cold": 1, "lightning": 1}
# (key, Trade stat, English, German, weight per part, parts whose lines the total replaces, when it is shown):
# "any" with one counted line (one cold resistance searches every element; chaos and each attribute as in Exiled
# Exchange 2, 27.12.2026), "pair" when elemental and chaos resistance both count, "several" from two lines on (else it
# equals its line), "sum" from two lines or one that counts several times, "own" when the item has a line of its own
# part (life and mana as Exiled Exchange 2).
PSEUDO_TOTALS = (
    ("elemental", "pseudo_total_elemental_resistance", "+#% total Elemental Resistance",
     "+#% gesamter Elementarwiderstand", ELEMENTS, ELEMENTS, "any"),
    ("resistance", "pseudo_total_resistance", "+#% total Resistance", "+#% gesamter Widerstand",
     {**ELEMENTS, "chaos": 1}, {**ELEMENTS, "chaos": 1}, "pair"),
    *((part, f"pseudo_total_{part}_resistance", f"+#% total to {part.capitalize()} Resistance",
       f"+#% gesamter {german}widerstand", {part: 1}, {part: 1},
       "any" if part == "chaos" else "several")
      for part, german in (("fire", "Feuer"), ("cold", "Kälte"), ("lightning", "Blitz"), ("chaos", "Chaos"))),
    ("life", "pseudo_total_life", "+# total maximum Life", "+# gesamtes maximales Leben", {"life": 1, "str": 2},
     {"life": 1}, "own"),
    ("mana", "pseudo_total_mana", "+# total maximum Mana", "+# gesamtes maximales Mana", {"mana": 1, "int": 2},
     {"mana": 1}, "own"),
    ("attributes", "pseudo_total_attributes", "+# total to Attributes", "+# Attribute gesamt",
     {"str": 1, "dex": 1, "int": 1}, {"str": 1, "dex": 1, "int": 1}, "sum"),
    *((part, f"pseudo_total_{name}", f"+# total to {name.capitalize()}", f"+# {german}", {part: 1}, {part: 1},
       "any")
      for part, name, german in (("str", "strength", "gesamte Stärke"), ("dex", "dexterity", "gesamtes Geschick"),
                                 ("int", "intelligence", "gesamte Intelligenz"))),
)
# Weapon DPS filters of GGG's equipment filters, in the order the item check lists them.
WEAPON_FILTERS = (("dps", "Total DPS", "Gesamt-DPS"), ("pdps", "Physical DPS", "Physischer DPS"),
                  ("edps", "Elemental DPS", "Elementarer DPS"))
TOTAL_LABELS = {**{f"pseudo.{stat}": (english, german) for _, stat, english, german, *_ in PSEUDO_TOTALS},
                **{key: (f"{english}: #", f"{german}: #") for key, english, german in WEAPON_FILTERS}}
# Waystone properties as GGG's map filters (trade2/data/filters, 13.12.2026; GGG labels map_magic_monsters "Monster
# Effectiveness" and map_rare_monsters "Monster Rarity"): (filter, English line label, German line label).
MAP_FILTERS = (("map_bonus", "Waystone Drop Chance", "Chance auf fallen gelassene Wegsteine"),
               ("map_iir", "Item Rarity", "Gegenstandsseltenheit"), ("map_packsize", "Pack Size", "Monstergruppengröße"),
               ("map_rare_monsters", "Monster Rarity", "Monsterseltenheit"),
               ("map_magic_monsters", "Monster Effectiveness", "Monster-Schlagkraft"),
               ("map_revives", "Revives Available", "Wiederbelebungen verfügbar"))
TOTAL_LABELS.update({key: tuple(f"{label}: #" + ("" if key == "map_revives" else "%") for label in (english, german))
                     for key, english, german in MAP_FILTERS})
# An armour piece's defences as GGG's equipment filters, the totals of all its lines: (filter, English, German).
DEFENCE_FILTERS = (("ar", "Armour", "Rüstung"), ("ev", "Evasion Rating", "Ausweichwert"),
                   ("es", "Energy Shield", "Energieschild"))
TOTAL_LABELS.update({key: (f"{english}: #", f"{german}: #") for key, english, german in DEFENCE_FILTERS})
# The item's own lines each defence total counts: flat and increased, also the hybrid increases.
DEFENCE_LINES = {
    "ar": re.compile(r"# to Armour \(Local\)|#% increased (?:Armour \(Local\)|Armour and Evasion"
                     r"|Armour and Energy Shield|Armour, Evasion and Energy Shield)"),
    "ev": re.compile(r"# to Evasion Rating \(Local\)|#% increased (?:Evasion Rating \(Local\)|Armour and Evasion"
                     r"|Evasion and Energy Shield|Armour, Evasion and Energy Shield)"),
    "es": re.compile(r"# to maximum Energy Shield \(Local\)|#% increased (?:Energy Shield|Armour and Energy Shield"
                     r"|Evasion and Energy Shield|Armour, Evasion and Energy Shield)"),
}
# Checked from the start, as in Exiled Exchange 2: total elemental resistance, total life and a weapon's DPS (of the
# kind market_dps_choice picks); on a waystone its drop chance for waystones.
PRESELECTED_TOTALS = ("dps", "pseudo.pseudo_total_elemental_resistance", "pseudo.pseudo_total_life", "map_bonus")
WEAPON_DPS_KEYS = frozenset(key for key, _, _ in WEAPON_FILTERS)
# A weapon whose DPS comes to this share from one kind of damage is compared by that kind alone (Fabi, 19.12.2026: a
# dagger of nearly 500 DPS, almost all of it physical, compared by total DPS with daggers of mixed damage, came out
# "reliable" at a fraction of its worth; by physical DPS it came to 10-11 Divine Orbs, as he listed it).
DPS_SHARE = Decimal("0.8")
# From this share on, the total alone is still too cheap: that kind's DPS is searched as well, from its usual lower end
# up (Fabi, 22.12.2026: a dagger of 414 total DPS, 314 of it physical, came to 3-10 Chaos, with its physical DPS to
# 1-2 Divine Orbs). Of the night runs' 101 listings with 70 to 80 % physical damage the total priced 75 % within the
# half, both together 90 %; below 70 % the second filter changed nothing or priced too high. The classic views, which
# search the total within ±10 %, take elemental damage's from 65 % on (night of 23.12.2026, listings with 65 to 70 %,
# priced without those of the same search: 53 % within the half by both, 40 % by the total). The verdict does not: in
# its narrower span both came to 32 % against 38 %, and only 34 instead of 78 of 87 listings got a price.
DPS_BESIDE_SHARE, ELEMENTAL_BESIDE_SHARE = Decimal("0.7"), Decimal("0.65")
# Weapon lines that total DPS counts (added damage, increased physical damage, attack speed); chaos damage it does not.
DPS_LINES = re.compile(r"Adds # to # (?:Physical|Fire|Cold|Lightning) Damage|#% increased (?:Physical Damage|Attack Speed)")


@dataclass(frozen=True)
class PseudoTotal:
    """A pseudo total of the item: its Trade filter, the lines it sums (group, line without tier range, factor), the
    filter ids of the lines it replaces on its own, the parts it stands for ("fire", "chaos") and every line it counts
    with all its parts. "+17% to Cold and Chaos Resistances" is replaced only by the elemental and the chaos total
    together (market_covered)."""
    row: TradeFilter
    sources: tuple[tuple[str, str, int], ...]
    covers: tuple[str, ...]
    parts: frozenset = frozenset()
    counted: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @property
    def rune_only(self):
        """Nothing but runes give it: anyone can put them in."""
        return all(group == "rune" for group, _, _ in self.sources)

    def takes(self, ident):
        """Whether the total stands in for the line `ident`, alone or with another total: total life counts Strength
        and leaves its line alone."""
        return any(line == ident and self.parts.intersection(own) for line, own in self.counted)


def market_covered(totals):
    """Filter ids of the lines the pseudo totals stand in for together: those whose every part one of them counts."""
    totals = tuple(totals)
    parts = {part for total in totals for part in total.parts}
    return {ident for total in totals for ident, own in total.counted if parts.issuperset(own)}


@lru_cache(maxsize=1)
def _german_pseudo_parts():
    """English pattern of each pseudo part by its German pattern, for advanced text of a German client."""
    patterns = _gear_data()["patterns"]
    return {_stat_template(patterns[key]): key for key in PSEUDO_PARTS if key in patterns}


def _pseudo_line(line):
    """(parts, value) of a line a pseudo total counts, or None."""
    text = _market_roll_text(line)
    if RANGE.search(text):
        return None
    key = _stat_template(text)
    parts = PSEUDO_PARTS.get(key) or PSEUDO_PARTS.get(_german_pseudo_parts().get(key, ""))
    values = NUMERIC.findall(text)
    return (parts, Decimal(values[0])) if parts and len(values) == 1 else None


@lru_cache(maxsize=128)
def market_pseudo_totals(item):
    """Pseudo totals of the item's modifiers, each a Trade filter the player can pick instead of its lines."""
    lines = []
    # In the order of the game's item text: enchantment, runes and implicit above the other modifiers.
    order = ("enchant", "rune", "implicit")
    modifiers = sorted(item.market_modifiers or (), key=lambda row: order.index(row[0]) if row[0] in order else 3)
    for group, printed in modifiers:
        if found := _pseudo_line(printed):
            row = _market_modifier(group, printed, item.category)
            lines.append((group, printed, *found, row.id if row else ""))
    totals = []
    for _, stat, english, _, weights, covered, shown in PSEUDO_TOTALS:
        counted = [(group, printed, parts, value, ident, sum(weights.get(part, 0) for part in parts))
                   for group, printed, parts, value, ident in lines if any(part in weights for part in parts)]
        value = sum((value * factor for _, _, _, value, _, factor in counted), Decimal(0))
        found = {part for _, _, parts, *_ in counted for part in parts}
        if (value <= 0 or shown == "pair" and not (found & set(ELEMENTS) and "chaos" in found)
                or shown == "several" and len(counted) < 2 or shown == "own" and not found & set(covered)
                or shown == "sum" and len(counted) < 2 and counted[0][-1] < 2):
            continue
        value = value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()
        row = TradeFilter(f"pseudo.{stat}", english.replace("#", f"{value:f}"), group="pseudo")
        sources = tuple((group, _market_roll_text(printed), factor) for group, printed, _, _, _, factor in counted)
        # Checked, the total stands in for the lines that only add to it; life keeps Strength, mana Intelligence.
        covers = tuple(dict.fromkeys(ident for _, _, parts, _, ident, _ in counted
                                     if ident and all(part in covered for part in parts)))
        holds = tuple(dict.fromkeys((ident, tuple(parts)) for _, _, parts, _, ident, _ in counted if ident))
        totals.append(PseudoTotal(row, sources, covers, frozenset(covered), holds))
    return tuple(totals)


def market_by_modifiers(item):
    """True for a magic item: it is searched by its own modifiers, never by a pseudo total (Fabi, 24.12.2026). It sells
    for the one or two modifiers it has: a ring with 30 % Cold Resistance is no ring with 30 % of anything. Its DPS and
    defences stay beside them as a lower end and stand in for none of its lines."""
    return item.rarity == "magic"


def market_offered_totals(item):
    """The pseudo totals a search for the item offers: none for a magic one (market_by_modifiers)."""
    return () if market_by_modifiers(item) else market_pseudo_totals(item)


def market_weapon_filters(item):
    """The weapon's DPS as Trade filters of GGG's equipment filters."""
    values, beside = dict(item.dps), market_dps_beside(item)
    # The kind beside the total only from below: the total already ends the search upwards. On a magic weapon the
    # modifiers do.
    below = market_by_modifiers(item)
    return tuple(TradeFilter(key, f"{english}: {values[key]}", group="weapon", at_least=below or key == beside)
                 for key, english, _ in WEAPON_FILTERS if key in values)


def market_defence_filters(item):
    """The armour piece's Armour, Evasion and Energy Shield as Trade filters of GGG's equipment filters: the defence
    the item has in total, whichever modifiers give it. Checked from the start on a rare (market_preselected_totals)."""
    values = {row.id: row.value for row in item.filters if row.group == "equipment"}
    return tuple(TradeFilter(key, f"{english}: {values[key]}", group="defence", at_least=True)
                 for key, english, _ in DEFENCE_FILTERS if values.get(key))


def market_defence_covers(item, key):
    """Filter ids of the item's own lines that the defence total `key` already counts; checked, the total stands in
    for them, as total DPS does on a weapon."""
    pattern = DEFENCE_LINES.get(key)
    if pattern is None or market_by_modifiers(item):
        return ()
    return tuple(row.id for row in market_trade_filters(item)
                 if pattern.fullmatch(trade_stat_name(row.id) or "") and row.id.partition(".")[0] != "implicit")


def market_map_filters(item):
    """The waystone's properties as Trade filters of GGG's map filters."""
    values = dict(item.map_values)
    return tuple(TradeFilter(key, f"{english}: {values[key]}" + ("" if key == "map_revives" else "%"), group="map",
                             at_least=True) for key, english, _ in MAP_FILTERS if key in values)


def market_preselected_totals(item):
    """Ids of the DPS, defence and pseudo filters checked from the start. A unique keeps its search by name. Elemental
    resistances are always searched by their total, however many there are (Fabi, 27.12.2026: "Für Resis sollte immer
    pseudo ausgewählt werden default statt den einzelnen resis"). As in Exiled Exchange 2 a rare armour piece starts on
    its Armour, Evasion and Energy Shield, whichever lines give them, and chaos resistance on its total unless only a
    rune gives it (Fabi, 27.12.2026: "schau dir mal die liste an exiled exchange vs. unsere"). Until then only helmets
    and foci started on their Energy Shield (L91): of the night runs' listings the total found a price for them more
    often, for body armour it came less near, for gloves no nearer."""
    if item.unique or item.market_modifiers is None:
        return frozenset()
    chosen = {market_dps_choice(item), market_dps_beside(item)}
    if item.rarity == "rare" or market_exact(item):
        chosen.update(key for key, _, _ in DEFENCE_FILTERS)
    if item.rarity != "normal":
        chosen.update(total.row.id for total in market_offered_totals(item)
                      if total.row.id == CHAOS_TOTAL and not total.rune_only)
    alone = market_alone_resistances(item)
    return frozenset(row.id for row in (*market_total_filters(item), *market_map_filters(item))
                     if row.id in chosen or row.id in alone or row.id in PRESELECTED_TOTALS
                     and row.id not in WEAPON_DPS_KEYS)


# The resistances a line can give, by the GGG stat text of its Trade filter (PSEUDO_PARTS).
RESISTANCES = ("fire", "cold", "lightning", "chaos")


@lru_cache(maxsize=128)
def market_resistance_rows(item):
    """{filter id: resistances} of the item's lines that give resistance, implicit, rune and explicit alike, by the
    stat its Trade filter names: "+16% to Fire and Chaos Resistances" gives fire and chaos. Bonded rune lines name
    another stat and stay out, as they do of GGG's totals."""
    rows = {}
    for row in market_trade_filters(item):
        if "|" in row.id or row.group == "pseudo":
            continue
        parts = PSEUDO_PARTS.get(_stat_template(trade_stat_name(row.id) or ""), ())
        if found := tuple(part for part in parts if part in RESISTANCES):
            rows[row.id] = found
    return rows


def market_chaos_beside(item):
    """Filter ids of the chaos resistance lines of an item with three or more different resistances: they are searched
    whatever else is, as since 20.12.2026. Only the elemental ones went over to their total (Fabi, 27.12.2026)."""
    if item is None or item.unique or item.market_modifiers is None:
        return ()
    rows = market_resistance_rows(item)
    if len({part for parts in rows.values() if len(parts) < 3 for part in parts}) < 3:
        return ()
    return tuple(ident for ident, parts in rows.items() if "chaos" in parts)


# One resistance this high, its sources summed as GGG's pseudo total of it sums them (implicit, explicit, hybrid, rune
# lines, as the copy shows them after catalyst quality), is checked on its own as well (Fabi, 20.12.2026: since 1.0 a
# flux no longer turns a resistance into one the item already has, a single very high one is rare and the elemental
# total undervalues it): from 66 % the check suggests it, above 72 % it urges it, above 75 % it searches it beside the
# elemental total. His examples: a 41 % T1 with a 25 % implicit (66), the best T1 of 45 % with a 30 % implicit (75), a 28 % implicit,
# 42 % and a desecrated 16 % to Fire and Chaos (86).
HIGH_RESISTANCE = (66, 72, 75)
ELEMENTAL_TOTAL = "pseudo.pseudo_total_elemental_resistance"
CHAOS_TOTAL = "pseudo.pseudo_total_chaos_resistance"


@dataclass(frozen=True)
class HighResistance:
    """A resistance of the item high enough to be checked on its own: which, its total, "suggest", "urge" or "alone"
    and the filter that searches it, its pseudo total (pseudo_total_<part>_resistance) or its one line."""
    part: str
    value: Decimal
    level: str
    ident: str


@lru_cache(maxsize=128)
def market_high_resistances(item):
    """The item's resistances of HIGH_RESISTANCE[0] and more, the highest first; () for uniques and magic items."""
    if item is None or item.unique or item.market_modifiers is None or market_by_modifiers(item):
        return ()
    totals = {}
    for _, printed in item.market_modifiers:
        if found := _pseudo_line(printed):
            parts, value = found
            for part in set(parts) & set(RESISTANCES):
                totals[part] = totals.get(part, Decimal(0)) + value
    pseudo = {total.row.id for total in market_pseudo_totals(item)}
    lines = market_resistance_rows(item)
    suggest, urge, alone = HIGH_RESISTANCE
    found = []
    for part in RESISTANCES:
        value = totals.get(part, Decimal(0))
        if value < suggest:
            continue
        ident = f"pseudo.pseudo_total_{part}_resistance"
        if ident not in pseudo:
            # GGG's total of one resistance shows from two lines on; one line giving it all is its own search value.
            own = [line for line, parts in lines.items() if part in parts]
            if len(own) != 1:
                continue
            ident = own[0]
        level = "alone" if value > alone else "urge" if value > urge else "suggest"
        found.append(HighResistance(part, value, level, ident))
    return tuple(sorted(found, key=lambda high: -high.value))


def market_alone_resistances(item):
    """Filter ids of the resistances above HIGH_RESISTANCE[2]: checked from the start, each on its own."""
    return tuple(high.ident for high in market_high_resistances(item) if high.level == "alone")


def market_dps_shares(item):
    """(physical, elemental) share of the weapon's DPS as GGG indexes it, None without DPS."""
    values = {key: Decimal(value) for key, value in item.dps or ()}
    physical, elemental = values.get("pdps", Decimal(0)), values.get("edps", Decimal(0))
    whole = physical + elemental
    return (physical / whole, elemental / whole) if whole > 0 else None


def market_dps_choice(item):
    """The DPS filter a weapon is compared by: physical or elemental DPS where nearly all of its damage is of that kind
    (DPS_SHARE), else the total. A weapon of one kind only has no total (GGG indexes none); then its kind. A normal
    weapon has its base's DPS and trades by its base: none."""
    shares = market_dps_shares(item)
    if shares is None or item.rarity == "normal":
        return None
    physical, elemental = shares
    if physical >= DPS_SHARE:
        return "pdps"
    if elemental >= DPS_SHARE:
        return "edps"
    return "dps"


def market_dps_beside(item, elemental_share=ELEMENTAL_BESIDE_SHARE):
    """The DPS filter searched beside the total: that of the kind most of the damage is of (DPS_BESIDE_SHARE, elemental
    from `elemental_share` on), None where the weapon already compares by one kind or its damage is mixed."""
    if market_dps_choice(item) != "dps":
        return None
    physical, elemental = market_dps_shares(item)
    return "pdps" if physical >= DPS_BESIDE_SHARE else "edps" if elemental >= elemental_share else None


def market_dps_covers(item):
    """Filter ids of the weapon's lines that its total DPS already counts; checked, the DPS stands in for them."""
    if not item.dps or market_by_modifiers(item):
        return ()
    return tuple(row.id for row in market_trade_filters(item)
                 if DPS_LINES.match(trade_stat_name(row.id) or "") and row.id.partition(".")[0] != "implicit")


def market_total_filters(item):
    """Weapon DPS and pseudo totals: filters computed from the item rather than read from one of its lines."""
    return (*market_weapon_filters(item), *market_defence_filters(item),
            *(total.row for total in market_offered_totals(item)))


def market_total_label(row, language):
    """A DPS or pseudo filter as the item check shows it: German for "de", else as GGG writes it."""
    if language != "de" or row.id not in TOTAL_LABELS or not (numbers := NUMERIC.findall(row.text)):
        return row.text
    return TOTAL_LABELS[row.id][1].replace("#", numbers[0].lstrip("+").replace(".", ","))


@lru_cache(maxsize=64)
def market_affix_choices(item, side, language):
    """Trade filters for the modifiers the affix database lists for the item's base on one side."""
    lines = {}
    for row_side, _, english, german in _affix_lines(item.base):
        if row_side == side:
            lines.setdefault(_stat_template(english), (english, german))
    choices = {}
    rows = [(_market_modifier("explicit", english, item.category), english, german)
            for english, german in lines.values()]
    # "15% reduced Attack Speed" is the same stat as "increased": the increase names it.
    for row, english, german in sorted(rows, key=lambda each: bool(each[0] and each[0].inverted)):
        if row is None or "|" in row.id or row.alternatives or row.id in choices:
            continue
        label = " ".join(RANGE.sub("#", german if language == "de" else english).split())
        choices[row.id] = TradeFilter(row.id, label, selected=True)
    # Sorted by their words, so "+# to maximum Life" stands among the other "maximum" lines.
    return tuple(sorted(choices.values(), key=lambda row: re.sub(r"^[^a-zäöü]+", "", row.text.casefold())))


def market_unmatched_lines(item):
    """The item's printed lines without a filter, in its order."""
    matched = Counter(line for row in market_trade_filters(item) for line in market_row_lines(row))
    missing = []
    for _, line in item.market_modifiers or ():
        if matched[line]:
            matched[line] -= 1
        else:
            missing.append(line)
    return tuple(missing)


def market_trade_unmatched(item):
    """How many of the item's lines have no filter."""
    return item.unmatched if item.market_modifiers is None else len(market_unmatched_lines(item))


def market_row_lines(row):
    """The item's printed lines behind a filter row: the summed ones, the lines of a stat of several lines, and those
    that turn the stat the other way."""
    return tuple(part for line in (*(row.sources or (row.text,)), *row.against) for part in line.split("\n"))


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


def _rolled_numbers(ident, numbers):
    """The numbers of a printed line that GGG's text of the stat leaves open, without those it fixes: "5% increased
    Spell Damage per 100 maximum Life" rolls 5. With the 100 in the mean it searched 47 to 58 and found nothing.
    A text without any open number has no roll ("Maximum base Critical Hit Chance for Spells is 15%" searched 14 to
    16 and found none of 2124 listings, 25.12.2026) unless the item prints another number than its single one (a form
    for one) or the text has none at all ("18% chance to Daze on Hit" is GGG's "Dazes on Hit")."""
    name = trade_stat_name(ident)
    if "#" not in name:
        fixed = NUMERIC.findall(name)
        for_one = len(fixed) == len(numbers) == 1 and Decimal(fixed[0]) != Decimal(numbers[0])
        return numbers if not fixed or for_one else []
    rolled = list(numbers)
    for fixed in NUMERIC.findall(name):
        place = next((index for index, number in reversed(tuple(enumerate(rolled))) if Decimal(number) == Decimal(fixed)),
                     None)
        if place is None:
            return numbers
        del rolled[place]
    return rolled if len(rolled) == name.count("#") else numbers


# Which way the tolerance opens a value (Fabi, 26.12.2026: "zeig mir keine besseren oder zeig mir keine schlechteren
# Items an"), and its sign on the button. A check starts with OPEN_END, the tolerance on the worse side and no end on
# the better one, as Exiled Exchange 2 does (Fabi, 29.12.2026, after a report: ±10 % around 30 % Movement Speed hid the
# cheaper boots with 35 %). A better item for less money is a price to know, and it pulls the cheapest listing down,
# not up: of 2893 stored rare listings 75 % found three alike instead of 52 %, as close to what they ask as before.
OPEN_END, BOTH_WAYS, NO_BETTER, NO_WORSE = TOLERANCE_WAYS = "open", "both", "down", "up"
TOLERANCE_SIGNS = {OPEN_END: "≥", BOTH_WAYS: "±", NO_BETTER: "−", NO_WORSE: "+"}
DEFAULT_WAY = OPEN_END
# With these the tolerance reaches to worse items and better ones show as well: the price stands on both sides.
WIDE_WAYS = OPEN_END, BOTH_WAYS

# GGG's texts of the stats that help the player by falling, counted as GGG counts them: "25% reduced Charges per use" is
# -25 of "#% increased Charges per use" and better than -20, "-10 Physical Damage taken" better than -5. Everything else
# is better the higher it counts, "10% reduced Attack Speed" (-10) than "15% reduced" as well.
FALLING = re.compile(
    r"(?:Bonded: |Notable Passive Skills in Radius also grant )?(?:"
    r"# (?:Physical )?Damage taken .+|# (?:Strength|Dexterity|Intelligence) Requirement|"
    r"(?:Equipment and Skill Gems have )?#% increased (?:Attribute|Strength|Dexterity|Intelligence) Requirements?|"
    r"#% increased (?:Charges per use|Damage taken|Cost of Skills .+|Movement Speed Penalty .+)|"
    r"#% increased (?:Duration of (?:Bleeding|Curses|Ailments)|Poison Duration|Slowing Potency of Debuffs|"
    r"Effect of Non-Damaging Ailments|Magnitude of Bleeding) on you|"
    r"Every Rage also grants #% increased Physical Damage taken|Ready Stance has #% more Movement Speed Penalty|"
    r"Hits (?:against you )?have #% increased Critical Hit Chance (?:against you|while you are Chilled)|"
    r"(?:Rerolling |Deferring )?Favours at Ritual Altars in (?:Map|Area) costs #% increased Tribute|"
    r"Delirium Fog in (?:Map|Area) dissipates #% faster|"
    r"Melee Skills have #% increased Detonation Time|Require # additional enemies to be Surrounded|"
    r"(?:Attacks|Non-Channelling Spells) cost an additional #% .+|"
    r"Lose # (?!.* to gain).+|Lose #% (?:of maximum )?Life .+|You lose #% of maximum Energy Shield per second|"
    r"Skills have # seconds to Cooldown|Gain .+, no more than once every # seconds|"
    r"Enemies in your Presence Gain #% of .+|Enemies you Curse have #% to Chaos Resistance|"
    r"Enemies in your (?:Storms|Presence) have #% to .+ Resistances?|Attack Projectiles Return if they Pierced at least # times|"
    r"Take #% of Mana Costs .+|You take #% of damage from Blocked Hits.*|#% of Damage taken bypasses Energy Shield|"
    r"#% less (?:Armour, Evasion and Energy Shield|Damage|Mana Regeneration Rate|Movement (?:and Skill )?Speed.*|Spirit|"
    r"maximum (?:Life|Mana)|minimum Physical Attack Damage)|Your base Energy Shield Recharge Delay is # second)",
    re.I | re.S)
# On relics the enemies, traps and prices of the Trial of the Sekhemas; on waystones and tablets their strength pays.
SANCTUM_FALLING = re.compile(r"(?:(?:Rare )?Monsters|Bosses|Traps) deal #% increased Damage|"
                             r"Zarokh, the Temporal deals #% more Damage|#% increased Merchant Prices|"
                             r"Monsters have #% increased Attack, Cast and Movement Speed", re.I)
# Rolls both ways, and more of either is wanted: "Leech Life 25% faster" and "Leech Life 25% slower".
EITHER_WAY = re.compile(r"Leech Life #% faster", re.I)


@lru_cache(maxsize=512)
def _falls(ident):
    name = trade_stat_name(ident)
    return bool(FALLING.fullmatch(name) or ident.startswith("sanctum.") and SANCTUM_FALLING.fullmatch(name))


def less_is_better(row):
    """Whether an item is better the lower GGG counts the row's stat."""
    ident = row.id.removesuffix(WELL_MARK)
    return _falls(ident) or row.inverted and bool(EITHER_WAY.fullmatch(trade_stat_name(ident)))


def market_lifted(row, bounds, way=BOTH_WAYS):
    """The (minimum, maximum) without the end that better items pass."""
    lower, upper = bounds
    return (None, upper) if way != BOTH_WAYS and less_is_better(row) else (lower, None)


def market_opposed(chosen, others=()):
    """What the unchosen `others` of a chosen line's stat and the lines beside it (against) take back from it: GGG's sum
    of 10 % more Attack Speed and an unchosen 15 % less is -5 %, and a search from 10 % on would leave out the item
    itself."""
    own, *left = (Decimal(str(market_own_value(row) or 0)) for row in (chosen, *others))
    for line in chosen.against:
        if numbers := NUMERIC.findall(_market_roll_text(line)):
            left.append(-abs(sum(map(Decimal, numbers))) / len(numbers) * (1 if own > 0 else -1))
    return sum((value for value in left if value * own < 0), Decimal())


def market_shifted(bounds, by):
    """The bounds moved by what market_opposed found."""
    return tuple(value if value is None else _market_json_number(Decimal(str(value)) + by) for value in bounds) \
        if by else bounds


def market_trade_bounds(row, tolerance=10, way=BOTH_WAYS):
    """Apply the website's symmetric tolerance, rounded inward to the displayed precision. OPEN_END drops the end that
    better items pass. With the other ways the item's own value is the end on one side: NO_BETTER leaves better items
    out, NO_WORSE worse ones. Which side that is depends on the stat (less_is_better). A printed range has no own value:
    only OPEN_END changes it."""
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
        bounds = _market_json_number(lower), _market_json_number(upper)
        if row.at_least:
            bounds = market_lifted(row, bounds, OPEN_END)
        return market_lifted(row, bounds, way) if way == OPEN_END else bounds
    numbers = NUMERIC.findall(printed)
    if not getattr(row, "at_least", False) or "#" in trade_stat_name(row.id):
        numbers = _rolled_numbers(row.id, numbers)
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
    if way == OPEN_END:
        return market_lifted(row, (_market_json_number(minimum), _market_json_number(maximum)), way)
    if way != BOTH_WAYS:
        # The own value itself stays in the search, also a mean of several numbers.
        own_low, own_high = (roll.quantize(precision, rounding=each) for each in (ROUND_FLOOR, ROUND_CEILING))
        falls = less_is_better(row)
        lower, upper = (minimum, own_high) if (way == NO_BETTER) != falls else (own_low, maximum)
        if row.at_least and way == NO_WORSE:
            lower, upper = (None, upper) if falls else (lower, None)
        return tuple(None if value is None else _market_json_number(value) for value in (lower, upper))
    if row.at_least:
        return (None, _market_json_number(maximum)) if less_is_better(row) else (_market_json_number(minimum), None)
    return _market_json_number(minimum), _market_json_number(maximum)


def market_own_value(row):
    """The value GGG counts for the row, None without one. A row searched to one side only has it at either end."""
    low, high = market_trade_bounds(row, 0)
    return high if low is None else low


def _market_bounds(minimum, maximum):
    lower, upper = _market_number(minimum), _market_number(maximum)
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("invalid_bounds")
    return {key: _market_json_number(value) for key, value in (("min", lower), ("max", upper)) if value is not None}


# "1.000" and "12,500" are thousands in a price, "0.125" and "2,5" are not.
THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:[.,]\d{3})+")


def market_price_filter(currency, minimum=None, maximum=None):
    """GGG's price filter in one of MARKET_PRICE_UNITS, {} without a currency."""
    if not currency:
        return {}
    if currency not in MARKET_PRICE_UNITS:
        raise ValueError("invalid_currency")
    price = _market_bounds(*(re.sub("[.,]", "", end) if THOUSANDS.fullmatch(end := str(bound).strip()) else bound
                             for bound in (minimum, maximum)))
    if any(value < 0 for value in price.values()):
        raise ValueError("invalid_price")
    return {"option": currency, **price}


def market_level_bounds(levels, lowest=1, highest=100):
    """Trade bounds for an optional (minimum, maximum) range of whole numbers: levels, sockets or quality."""
    lower, upper = levels or (None, None)
    bounds = _market_bounds(lower, upper)
    if any(value != int(value) or not lowest <= value <= highest for value in bounds.values()):
        raise ValueError("invalid_level")
    return bounds


def market_search_payload(item, selected, tolerance=10, *, way=BOTH_WAYS, base=None, status="any", bounds=None,
                          currency="", minimum=None, maximum=None, sort="asc", item_level=None,
                          required_level=None, rarity="", listed="", extra=(), states=(), sockets=None,
                          quality=None, uncorrupted=False, across=False, open_sides=()):
    """Build the same trade query for marketplace results and the official Trade link.

    `way` is the side the tolerance opens the values to (market_trade_bounds); `bounds` come with it applied.
    `extra` holds filters the player added from the affix database; they are always selected.
    `states` asks for listings that are corrupted, twice corrupted or sanctified like the item.
    `uncorrupted` leaves corrupted listings out (market_corruption_scope).
    `across` compares over all bases: a Gold Amulet's Rarity counts as an implicit or as a modifier (market_twins).
    `sockets` and `quality` are optional (minimum, maximum) ranges of rune sockets and quality in percent.
    `open_sides` ("Prefix", "Suffix") asks for listings with room for a modifier there (market_open_sides).
    Selected weapon DPS (market_weapon_filters) and defence totals (market_defence_filters) go to GGG's equipment
    filters, selected pseudo totals
    (market_pseudo_totals) to the stats like modifiers.
    Several offers of the Well of Souls for one side (TradeFilter.well) ask for any one of them: the hidden modifier
    becomes one of the three, and an item with all of them hardly exists (feedback 25.12.2026).
    Lines of one stat that stand as rows of their own (82 % Evasion Rating beside a fractured 34 %) are one filter: the
    Trade counts their sum (summed_stat). With only some of them selected the others still count, so the filter has no
    upper end; `bounds` come as the player set them.
    """
    if (status not in MARKET_STATUSES or sort not in ("asc", "desc") or rarity and rarity not in MARKET_RARITIES
            or listed and listed not in MARKET_LISTED or any(state not in MARKET_STATES for state in states)
            or uncorrupted and any(state in CORRUPTION_STATES for state in states)):
        raise ValueError("invalid_search")
    percent = _market_number(tolerance)
    if percent is None or not 0 <= percent <= 100:
        raise ValueError("invalid_percentage")
    query = {"status": {"option": status}, "stats": [{"type": "and", "filters": []}]}
    names = dict(market_trade_bases(item, "en"))
    exact = next(iter(names)) if base is None else base
    if exact not in names:
        raise ValueError("invalid_base")
    if exact and not exact.startswith(ATTRIBUTE_BASES):
        query["type"] = market_trade_type(_market_base_name(exact))
    if item.unique:
        query["name"] = market_trade_name(item.unique)
    filters = {}
    type_filters = {}
    if item.category and not item.unique:
        type_filters["category"] = {"option": item.category}
    if rarity and not item.unique:
        type_filters["rarity"] = {"option": rarity}
    if item_level := market_level_bounds(item_level):
        type_filters["ilvl"] = item_level
    if quality := market_level_bounds(quality, 0, 100):
        type_filters["quality"] = quality
    if type_filters:
        filters["type_filters"] = {"filters": type_filters}
    # A base choice of one attribute type: its defences. A checked defence total below takes its place.
    equipment = market_attribute_defences(exact)
    if sockets := market_level_bounds(sockets, 0, 6):
        # Rune sockets count filled and empty sockets alike.
        equipment["rune_sockets"] = sockets
    for row in (*market_weapon_filters(item), *market_defence_filters(item)):
        if row.id in selected:
            override = bounds.get(row.id) if bounds else None
            if value := _market_bounds(*(override if override is not None else market_trade_bounds(row, percent, way))):
                equipment[row.id] = value
    if equipment:
        filters["equipment_filters"] = {"filters": equipment}
    waystone = {}
    for row in market_map_filters(item):
        if row.id in selected:
            override = bounds.get(row.id) if bounds else None
            if value := _market_bounds(*(override if override is not None else market_trade_bounds(row, percent, way))):
                waystone[row.id] = value
    if waystone:
        filters["map_filters"] = {"filters": waystone}
    if required_level := market_level_bounds(required_level):
        filters["req_filters"] = {"filters": {"lvl": required_level}}
    trade_filters = {}
    if price := market_price_filter(currency, minimum, maximum):
        trade_filters["price"] = price
    if listed:
        trade_filters["indexed"] = {"option": listed}
    if trade_filters:
        filters["trade_filters"] = {"filters": trade_filters}
    misc = {state: {"option": "true"} for state in states}
    if gem_level := getattr(item, "gem_level", None):
        misc["gem_level"] = {"min": gem_level}
    if uncorrupted:
        misc["corrupted"] = {"option": "false"}
    if misc:
        filters["misc_filters"] = {"filters": misc}
    if filters:
        query["filters"] = filters
    added = {row.id for row in extra}
    offers = Counter(row.well for row in extra if row.well)
    one_of = {side: {"type": "count", "value": {"min": 1}, "filters": []} for side, count in offers.items() if count > 1}
    pseudo = (total.row for total in market_pseudo_totals(item))

    def limits(row):
        override = bounds.get(row.id) if bounds else None
        return override if override is not None else market_trade_bounds(row, percent, way)

    own = market_trade_filters(item)
    partial = {key for row in own if row.id not in selected and row.id not in added and (key := market_summed_filter(row))}
    together, chosen = defaultdict(list), (*(row for row in own if row.id in selected and row.id not in added), *extra)
    counts = Counter(map(market_summed_filter, chosen))
    for row in chosen:
        if key := market_summed_filter(row):
            ends = limits(row)
            if (key in partial or row.against) and not (bounds and row.id in bounds):
                ends = market_lifted(row, ends, way)
                if counts[key] == 1:
                    ends = market_shifted(ends, market_opposed(row, [other for other in own if other.id not in selected
                                                                     and market_summed_filter(other) == key]))
            together[key].append(ends)
    for row in (*(row for row in own if row.id not in added), *extra, *pseudo):
        if row.id not in selected and row.id not in added:
            continue
        if key := market_summed_filter(row):
            # The first line of the stat brings the filter of all of them.
            if lines := together.pop(key, None):
                value = _summed_bounds(lines)
                query["stats"][0]["filters"].append({"id": key, **({"value": value} if value else {})})
            continue
        ident, separator, option = row.id.removesuffix(WELL_MARK).partition("|")
        if is_affinity_stat(row.id):
            ident, value = row.id, {}
        elif separator:
            value = {"option": int(option) if option.isdecimal() else option}
        else:
            value = _market_bounds(*limits(row))
        either = one_of.get(row.well)
        if row.alternatives:
            found = [_alternative_filter(alternative, value) for alternative in row.alternatives]
            if either:
                either["filters"].extend(found)
            else:
                query["stats"].append({"type": "count", "value": {"min": 1}, "filters": found})
        else:
            (either or query["stats"][0])["filters"].append({"id": ident, **({"value": value} if value else {})})
    query["stats"][0]["filters"].extend({"id": OPEN_AFFIXES[side], "value": {"min": 1}} for side in open_sides)
    query["stats"].extend(one_of.values())
    if across:
        _search_twins(query, item, market_twins(item, extra))
    return {"query": query, "sort": {"price": sort}}


def _listed_as(ident):
    """The stat a desecrated, fractured or crafted line is searched by: "explicit." finds these listings and all others
    with the modifier (10000 two-hand maces with 10 to 16 % Attack Speed instead of 309 desecrated ones, 23.12.2026)."""
    group, _, stat = ident.partition(".")
    wide = f"explicit.{stat}"
    return wide if group in ("desecrated", "fractured", "crafted") and wide in _trade_stat_names() else ident


def market_summed_filter(row):
    """The filter id a line of an item is searched by together with its other lines of the stat: "explicit.stat_1" for a
    fractured, a desecrated and an ordinary one. "" for a row that is searched on its own, such as an offer of the Well
    of Souls."""
    if row.well or row.alternatives or "|" in row.id or is_affinity_stat(row.id) or not summed_stat(row.id):
        return ""
    return _listed_as(row.id)


@lru_cache(maxsize=None)
def _base_implicit_stats(category):
    """{stat: its highest roll} of the implicits the bases of the class have."""
    best = {}
    for name, base in _gear_data()["bases"].items():
        for line in base.get("implicit", ()) if _trade_category(name) == category else ():
            row, highs = _market_modifier("implicit", line, category), [high for _, high in _roll_bounds(line)]
            if row and highs and not row.alternatives and "|" not in row.id:
                stat = row.id.partition(".")[2]
                best[stat] = max(best.get(stat, 0), sum(highs) / len(highs))
    return best


def market_twins(item, extra=()):
    """{filter id of a line: the same stat as the other kind} for a comparison over all bases: Rarity is the implicit of
    a Gold Amulet and a modifier on every other one, and GGG has no total for it (feedback 30.12.2026). Only on rare gear.
    An item with both kinds keeps them: only a weighted sum could add them up."""
    if item.unique or item.rarity != "rare" or not item.category.startswith(TWIN_CATEGORIES):
        return {}
    names, kinds, texts = _trade_stat_names(), defaultdict(set), {}
    for row in (*market_trade_filters(item), *extra):
        for ident in row.alternatives or (row.id.removesuffix(WELL_MARK),):
            group, _, stat = _listed_as(ident).partition(".")
            if group in ("implicit", "explicit"):
                kinds[stat].add(group if not row.alternatives and not row.well and "|" not in stat else "other")
                texts[stat] = _affix_template(row.text)
    twins, affixes = {}, _affix_index(item.base) if item.base else {}
    for stat, found in kinds.items():
        if found == {"implicit"} and texts[stat] in affixes:  # "Has 2 Charm Slots" is no modifier of a belt
            twins[f"implicit.{stat}"] = f"explicit.{stat}"
        elif found == {"explicit"} and stat in _base_implicit_stats(item.category):
            twins[f"explicit.{stat}"] = f"implicit.{stat}"
    return {ident: twin for ident, twin in twins.items() if twin in names}


def market_twin(item, twins, ident, least=None):
    """The twin of a line searched from `least` on, None for one that no implicit reaches: boots of 30 % Movement Speed
    beside the 5 % of a base."""
    twin = twins.get(ident)
    if twin and least is not None and twin.startswith("implicit."):
        return twin if least <= _base_implicit_stats(item.category)[twin.partition(".")[2]] else None
    return twin


# GGG refuses a query above its limit without a login ("Query is too complex"). On 30.12.2026 one of 100 went through and
# one of 115 did not: 5 for each modifier, 10 more for a group of either-or, 5 for base, rarity, item level and each
# defence (31.12.2026: a corrupted helmet with an extra socket is 100 and finds offers), up to 10 for each other filter.
MOST_COMPLEX = 100
_LIGHT_FILTERS = frozenset({"rarity", "ilvl", "ar", "ev", "es"})


def _complexity(query):
    stats = [group for group in query["stats"] if group["filters"]]
    others = [name for group in query.get("filters", {}).values() for name in group["filters"]]
    return (25 + sum(5 if name in _LIGHT_FILTERS else 10 for name in others) + 5 * ("type" in query)
            + sum(5 * len(group["filters"]) + 10 * (group["type"] != "and") for group in stats))


def _search_twins(query, item, twins):
    """Searches a line or its twin, the item's implicit first, as far as GGG takes the query without a login."""
    lines = query["stats"][0]["filters"]
    for line in sorted(lines, key=lambda line: not line["id"].startswith("implicit.")):
        twin = market_twin(item, twins, line["id"], line.get("value", {}).get("min"))
        if twin and _complexity(query) + 15 <= MOST_COMPLEX:
            lines.remove(line)
            query["stats"].append({"type": "count", "value": {"min": 1}, "filters": [line, {**line, "id": twin}]})


def _summed_bounds(limits):
    """The bounds of the sum of several lines. A line without a lower end adds nothing to it, one without an upper end
    leaves the sum open."""
    limits = [(_market_number(lower), _market_number(upper)) for lower, upper in limits]
    if any(None not in pair and pair[0] > pair[1] for pair in limits):
        raise ValueError("invalid_bounds")
    lowers, uppers = zip(*limits)
    known = [lower for lower in lowers if lower is not None]
    return _market_bounds(sum(known) if known else None, None if None in uppers else sum(uppers))


def _alternative_filter(alternative, value):
    ident, separator, option = alternative.partition("|")
    if is_affinity_stat(alternative):
        return {"id": alternative}
    if separator:
        return {"id": ident, "value": {"option": int(option) if option.isdecimal() else option}}
    return {"id": ident, **({"value": value} if value else {})}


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
    # When GGG indexed the listing, as UTC ISO text such as "2026-12-12T19:50:32Z"; empty if unknown.
    listed: str = ""
    # An Instant Buyout listing charges a gold fee and needs no seller online.
    instant: bool = False
    # (line as in text without its kind, tier such as "P7", affix name, roll ranges such as "11–18") per modifier.
    affixes: tuple[tuple[str, str, str, str], ...] = ()
    # Tells listings of one seller apart from others' (_seller_mark), never who it is; empty if unknown.
    seller: str = ""


def listing_age(listed, language, now=None):
    """How long ago GGG indexed a listing, e.g. "vor 3 Std." or "3 h ago"; "" if unknown. German in Hybrid, too: it
    is no game term."""
    seconds = listing_seconds(listed, now)
    if seconds is None:
        return ""
    german = language != "en"
    for limit, size, de_unit, en_unit in ((3600, 60, "Min.", "min"), (86400, 3600, "Std.", "h"),
                                          (14 * 86400, 86400, ("Tag", "Tagen"), ("day", "days")),
                                          (61 * 86400, 7 * 86400, ("Woche", "Wochen"), ("week", "weeks"))):
        if seconds < limit:
            count = int(seconds // size)
            if count < 1:
                return "gerade eben" if german else "just now"
            unit = de_unit if german else en_unit
            if isinstance(unit, tuple):
                unit = unit[count != 1]
            return f"vor {count} {unit}" if german else f"{count} {unit} ago"
    months = int(seconds // (30 * 86400))
    return f"vor {months} Monaten" if german else f"{months} months ago"


def listing_seconds(listed, now=None):
    """The seconds since GGG indexed a listing, None if unknown."""
    moment = _listing_moment(listed)
    return None if moment is None else max(0, ((now or datetime.now(timezone.utc)) - moment).total_seconds())


def listing_time(listed, language):
    """Local date and time of a listing, e.g. "12.12.2026, 20:13"; "" if unknown."""
    moment = _listing_moment(listed)
    if moment is None:
        return ""
    local = moment.astimezone()
    return local.strftime("%d.%m.%Y, %H:%M" if language == "de" else "%Y-%m-%d %H:%M")


def _listing_moment(listed):
    if not isinstance(listed, str) or not TRADE_LISTED.fullmatch(listed):
        return None
    try:
        return datetime.fromisoformat(listed.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass(frozen=True)
class TradeOfferCursor:
    """The next page of a GGG search: its ID and the listing IDs it found, read ten at a time."""
    league: str
    search_id: str
    ids: tuple[str, ...]
    offset: int
    # How many listings GGG counted, also those past the IDs it names.
    total: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class RankedSource:
    """One search behind a list ordered by value: what is left to read and what was read but not shown."""
    cursor: TradeOfferCursor | None
    # GGG returned every listing of the search, so nothing follows its last ID.
    complete: bool
    waiting: tuple[TradeOffer, ...] = ()
    # A small complete search is read whole at once to order it; the main search only a page at a time.
    eager: bool = True


@dataclass(frozen=True)
class RankedOfferCursor:
    """The next page of listings ordered by value across currencies, from one or two searches."""
    league: str
    descending: bool
    rates: tuple[tuple[str, float], ...]
    sources: tuple[RankedSource, ...]
    shown: frozenset[str] = frozenset()
    total: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class TradeOfferPage:
    offers: tuple[TradeOffer, ...]
    next_cursor: TradeOfferCursor | RankedOfferCursor | None
    total: int | None = field(default=None, compare=False)


class TradeOfferError(ValueError):
    """Service error suitable for a localized message at the existing Trade button."""

    def __init__(self, code, retry_after=None):
        self.code = code
        # Whole seconds until GGG accepts the next request, where known.
        self.retry_after = retry_after
        super().__init__(code)


@dataclass(frozen=True)
class TradeLimitState:
    """Where one of GGG's trade limits stands for this computer: `used` of the `allowed` requests the Runbook
    sends in `seconds` (GGG's own limit is `hits`), `free_in` seconds until that window is empty again, `wait`
    seconds until the next request may go, `blocked` seconds of a restriction or Retry-After. `kind` is "search"
    or "fetch". `others`: GGG counted more requests than the Runbook sent, so other programs or the browser search
    on this connection too. `cause` names what blocks: ("restricted", hits, seconds) for a rule GGG locked,
    ("full", hits, seconds) for a rule GGG counted full, ("retry", seconds, 0) or ("status", code, 0)."""
    kind: str
    used: int
    allowed: int
    hits: int
    seconds: int
    free_in: float
    wait: float = 0.0
    blocked: float = 0.0
    others: bool = False
    cause: tuple = ()

    @property
    def near(self):
        """A fifth of the allowed requests or fewer are left, at least the last one."""
        return self.allowed > 0 and self.allowed - self.used <= max(1, self.allowed // 5)


def _rate_triples(value):
    """Read "5:10:60,15:60:300" from an X-Rate-Limit header as (hits, seconds, penalty) triples."""
    triples = []
    for part in value.split(",") if isinstance(value, str) else ():
        numbers = part.strip().split(":")
        if len(numbers) == 3 and all(number.isdecimal() for number in numbers):
            triples.append(tuple(int(number) for number in numbers))
    return triples


# (monotonic time of the last look at the research lock, whether a research script was running then)
_research_seen = [float("-inf"), False]


def trade_budget():
    """TRADE_BUDGET, or TRADE_SHARED_BUDGET while a research script holds a fresh lock; looked up every 5 seconds."""
    now = monotonic()
    if now - _research_seen[0] > 5:
        try:
            running = time.time() - TRADE_RESEARCH_LOCK.stat().st_mtime < TRADE_RESEARCH_STALE
        except OSError:
            running = False
        _research_seen[:] = [now, running]
    return TRADE_SHARED_BUDGET if _research_seen[1] else TRADE_BUDGET


class TradeRateLimit:
    """Keep one of GGG's request policies within its published limits and honour its penalties.

    Every request is counted here before it leaves. The answer's X-Rate-Limit headers then replace the
    limits and report the hits GGG counted for this IP, including those of other tools and the browser.
    The Runbook uses trade_budget() of each limit and pads each window by TRADE_LATENCY.
    """

    # Whether a window GGG counted full or locked is always slept out whole (SchonendesLimit).
    WHOLE_WINDOWS = False

    def __init__(self, rules):
        self.rules = tuple(rules)
        self._sent = []
        self._blocked_until = 0.0
        self._cause = ()
        # The hits GGG last reported per window, with the moment of its answer: (hits, monotonic time).
        self._counted = {}
        self._lock = Lock()

    @staticmethod
    def _allowed(hits, seconds=None):
        """How many of a window's `hits` this limit sends; `seconds`, the window, for SchonendesLimit."""
        return max(1, int(hits * trade_budget()))

    def reserve(self):
        """Count a request and return 0 when it may go now, else the seconds until it may."""
        with self._lock:
            now = monotonic()
            longest = max((seconds for _, seconds in self.rules), default=0) + TRADE_LATENCY
            self._sent = [moment for moment in self._sent if moment > now - longest]
            wait = self._wait(now)
            if not wait:
                self._sent.append(now)
            return wait

    def _wait(self, now):
        """Seconds until the next request may go (with the lock held): GGG's lock, and the Runbook's own requests
        where they fill a window by themselves. Those outlast the lock: GGG would only lock again."""
        wait = max(0.0, self._blocked_until - now)
        for hits, seconds in self.rules:
            allowed, window = self._allowed(hits, seconds), seconds + TRADE_LATENCY
            recent = [moment for moment in self._sent if moment > now - window]
            if len(recent) >= allowed:
                wait = max(wait, recent[-allowed] + window - now)
        return wait

    def waiting(self):
        """Seconds until the next request may go, as reserve() counts them, without counting one."""
        with self._lock:
            return self._wait(monotonic())

    def _full_wait(self, seconds, excess, penalty):
        """How long to wait where GGG counted a window of `seconds` full, but locked nothing: until `excess` of the
        Runbook's own requests have dropped out of it. Without that many (other programs search on this connection)
        the whole window, but never longer than GGG's own lock for the rule: the 6 h window kept players waiting
        six hours, GGG itself locks for one (30.12.2026)."""
        if self.WHOLE_WINDOWS:
            return seconds + TRADE_LATENCY
        with self._lock:
            now = monotonic()
            # Without TRADE_LATENCY: a request GGG has just dropped makes no more room.
            recent = [moment for moment in self._sent if moment > now - seconds]
        wait = (recent[excess - 1] - now if len(recent) >= excess else 0) + seconds
        return (min(wait, penalty) if penalty else wait) + TRADE_LATENCY

    def update(self, header):
        """Read the answer's limits, GGG's own count and any restriction or Retry-After."""
        names = header("X-Rate-Limit-Rules")
        rules, wait, counted, cause = [], 0, {}, ()
        for name in names.split(",") if isinstance(names, str) else ():
            name = name.strip()
            if not name.isalnum():
                continue
            limits = _rate_triples(header(f"X-Rate-Limit-{name}"))
            rules += [(hits, seconds) for hits, seconds, _ in limits if hits and seconds]
            allowed = {seconds: self._allowed(hits, seconds) for hits, seconds, _ in limits if hits}
            published = {seconds: hits for hits, seconds, _ in limits if hits}
            penalties = {seconds: penalty for _, seconds, penalty in limits}
            for hits, seconds, restricted in _rate_triples(header(f"X-Rate-Limit-{name}-State")):
                counted[seconds] = max(hits, counted.get(seconds, 0))
                if restricted > wait:
                    wait, cause = restricted, ("restricted", published.get(seconds, 0), seconds)
                # GGG names the end of a lock itself, so only a full window without one is reckoned.
                if ((self.WHOLE_WINDOWS or not restricted) and seconds in allowed
                        and hits >= allowed[seconds]):
                    full = self._full_wait(seconds, hits - allowed[seconds] + 1, penalties.get(seconds, 0))
                    if full > wait:
                        wait, cause = full, ("full", published.get(seconds, 0), seconds)
        retry = header("Retry-After")
        if isinstance(retry, str) and retry.strip().isdecimal() and int(retry.strip()) > wait:
            wait, cause = int(retry.strip()), ("retry", int(retry.strip()), 0)
        with self._lock:
            if rules:
                self.rules = tuple(rules)
            if counted:
                now = monotonic()
                self._counted = {seconds: (hits, now) for seconds, hits in counted.items()}
        if wait:
            self.hold(wait, cause)

    def hold(self, seconds, cause=()):
        """Send nothing for the given seconds; `cause` as TradeLimitState names it."""
        with self._lock:
            until = monotonic() + seconds
            if until > self._blocked_until:
                self._blocked_until, self._cause = until, tuple(cause)

    def sent(self, seconds):
        """How many requests the Runbook sent in the last seconds."""
        with self._lock:
            now = monotonic()
            return sum(1 for moment in self._sent if moment > now - seconds)

    def blocked(self):
        """Seconds until GGG accepts requests again after a restriction."""
        with self._lock:
            return max(0.0, self._blocked_until - monotonic())

    def state(self, kind="search"):
        """The limit nearest its end as TradeLimitState, counting the Runbook's requests and the hits GGG reported
        (the browser's and other tools' among them); None while nothing counts and nothing blocks."""
        with self._lock:
            now = monotonic()
            blocked = max(0.0, self._blocked_until - now)
            nearest, wait, others = None, self._wait(now), False
            for hits, seconds in self.rules:
                allowed, window = self._allowed(hits, seconds), seconds + TRADE_LATENCY
                recent = [moment for moment in self._sent if moment > now - window]
                used, free = len(recent), (recent[-1] + window - now if recent else 0.0)
                counted, at = self._counted.get(seconds, (0, now))
                if counted and now - at < window:
                    # GGG's count moves on with the Runbook's own requests: those sent since then, less those that
                    # were in it and have dropped out. A full one has set `blocked` (update).
                    since = sum(1 for moment in self._sent if moment > at)
                    gone = sum(1 for moment in self._sent if at - seconds < moment <= min(at, now - window))
                    used, free = max(used, counted + since - gone), max(free, at + window - now)
                    # More than the Runbook sent in that window up to GGG's answer.
                    others = others or counted > sum(1 for moment in self._sent if at - window < moment <= at)
                if used and (nearest is None or (used / allowed, free) > (nearest.used / nearest.allowed,
                                                                            nearest.free_in)):
                    nearest = TradeLimitState(kind, used, allowed, hits, seconds, free)
            cause = self._cause if blocked else ()
            if nearest is None:
                return TradeLimitState(kind, 0, 0, 0, 0, 0.0, wait, blocked, others, cause) if blocked else None
            return replace(nearest, wait=wait, blocked=blocked, others=others, cause=cause)


# Starting limits as GGG's answers name them (31.12.2026: 300 searches in six hours, half of the launch's); every answer
# brings the current ones.
TRADE_SEARCH_LIMIT = TradeRateLimit(((5, 10), (15, 60), (30, 300), (300, 21600)))
TRADE_FETCH_LIMIT = TradeRateLimit(((12, 4), (16, 12), (50, 300), (1000, 21600)))


def trade_limit_state():
    """The trade limit nearest its end, searches before fetches at the same level; None while neither counts."""
    states = [state for state in (TRADE_SEARCH_LIMIT.state("search"), TRADE_FETCH_LIMIT.state("fetch")) if state]
    return max(states, key=lambda state: (state.wait, state.used / max(1, state.allowed), state.kind == "search"),
               default=None)


def _ggg_count(header):
    """GGG's policy and own count from an answer's headers for the log:
    "Policy trade-search-request-limit, GGG zählt 3/5 in 10 s, 8/30 in 300 s (gesperrt 1800 s)"."""
    parts = []
    names = header("X-Rate-Limit-Rules")
    for name in names.split(",") if isinstance(names, str) else ():
        name = name.strip()
        if not name.isalnum():
            continue
        limits = {seconds: hits for hits, seconds, _ in _rate_triples(header(f"X-Rate-Limit-{name}"))}
        for hits, seconds, restricted in _rate_triples(header(f"X-Rate-Limit-{name}-State")):
            part = f"{hits}/{limits.get(seconds, '?')} in {seconds} s"
            parts.append(part + (f" (gesperrt {restricted} s)" if restricted else ""))
    retry = header("Retry-After")
    if isinstance(retry, str) and retry.strip():
        parts.append(f"Retry-After {retry.strip()} s")
    policy = header("X-Rate-Limit-Policy")
    policy = f"Policy {policy.strip()}, " if isinstance(policy, str) and policy.strip().isprintable() else ""
    return policy + ("GGG zählt " + ", ".join(parts) if parts else "ohne Zähler")


def trade_search_rules():
    """GGG's search limits as (hits, seconds), shortest window first."""
    return tuple(sorted(TRADE_SEARCH_LIMIT.rules, key=lambda rule: rule[1]))


def _trade_request(limit, method, path, body=None, errors=None, reason=""):
    """Send one request to the Trade API from this computer and return its JSON object. Each request leaves a line
    in the log with its `reason` and what GGG counted, so a lockout can be traced to the requests behind it."""
    if _trade_closed:
        raise TradeOfferError("ssf")
    kind = "Suche" if method == "POST" else "Abruf"
    wait = limit.reserve()
    if 0 < wait <= TRADE_WAIT:
        sleep(wait)
        wait = limit.reserve()
    if wait:
        TRADE_LOG.info("GGG-Trade %s (%s) nicht gesendet: Runbook-Grenze, noch %s s", kind, reason or "-", ceil(wait))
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
            counted = _ggg_count(response.getheader)
            raw = response.read(MAX_OFFER_BYTES + 1)
        held = limit.blocked()
        TRADE_LOG.info("GGG-Trade %s (%s): HTTP %s, %s%s", kind, reason or "-", status, counted,
                       f", Runbook wartet {ceil(held)} s" if held >= 1 else "")
        if status == 429:
            raise TradeOfferError("busy", ceil(limit.waiting()) or None)
        if status in TRADE_BACKOFF or status >= 500:
            limit.hold(TRADE_BACKOFF.get(status, TRADE_SERVER_BACKOFF), ("status", status, 0))
        if status != 200:
            raise TradeOfferError((errors or {}).get(status, "source_unavailable"))
        if len(raw) > MAX_OFFER_BYTES:
            raise TradeOfferError("source_unavailable")
        data = json.loads(raw)
    except TradeOfferError:
        raise
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        TRADE_LOG.info("GGG-Trade %s (%s): keine lesbare Antwort (%s)", kind, reason or "-", type(error).__name__)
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


def _trade_mod_text(mod):
    """A modifier of GGG's fetch: plain text, or an object with its description since December 2026."""
    if isinstance(mod, dict):
        mod = mod.get("description")
    return _trade_plain(mod) if isinstance(mod, str) else ""


def _trade_mods(item, field, tag=""):
    lines = []
    for mod in _trade_list(item, field):
        for line in _trade_mod_text(mod).splitlines():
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


OFFER_MOD_FIELDS = ("enchantMods", "runeMods", "implicitMods", "fracturedMods", "explicitMods", "desecratedMods",
                    "craftedMods", "mutatedMods")
TRADE_TIER = re.compile(r"([A-Za-z]*)(\d{1,3})")


def _offer_range(magnitude):
    if not isinstance(magnitude, dict):
        return ""
    low, high = (_trade_plain(magnitude.get(key)) for key in ("min", "max"))
    if not (NUMERIC.fullmatch(low) and NUMERIC.fullmatch(high)):
        return ""
    return low if low == high else f"{low}–{high}"


def _offer_affixes(item):
    """(line, tier, affix name, roll ranges) of the modifiers GGG describes with their tiers."""
    rows = {}
    for field in OFFER_MOD_FIELDS:
        for mod in _trade_list(item, field):
            sources = [source for source in _trade_list(mod, "mods") if isinstance(source, dict)]
            if not sources:
                continue
            tiers = [_trade_plain(source.get("tier")) for source in sources]
            tier = next((value for value in tiers if TRADE_TIER.fullmatch(value)), "")
            name = " / ".join(dict.fromkeys(value for source in sources
                                            if _offer_label(value := _trade_plain(source.get("name")), 80)))
            ranges = " / ".join(value for source in sources[:1] for magnitude in _trade_list(source, "magnitudes")
                                if (value := _offer_range(magnitude)))
            for line in _trade_mod_text(mod).splitlines():
                if line.strip() and (tier or name or ranges):
                    rows.setdefault(line.strip(), (line.strip(), tier, name, ranges[:80]))
    return tuple(rows.values())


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


_SELLER_KEY = os.urandom(16)


def _seller_mark(name):
    """A short mark that is the same for every listing of an account while this process runs and means nothing after
    it: the key is random and kept nowhere, so no account name can be found from a mark. "" without a name."""
    if not isinstance(name, str) or not name:
        return ""
    return hashlib.blake2s(name.encode("utf-8", "surrogatepass"), key=_SELLER_KEY, digest_size=8).hexdigest()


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
    listed = listing.get("indexed")
    listed = listed if isinstance(listed, str) and TRADE_LISTED.fullmatch(listed) else ""
    instant = type(listing.get("fee")) in (int, float)
    return TradeOffer(ident, text, _offer_sockets(item), amount, TRADE_CURRENCIES.get(currency, currency), online,
                      trade_url, listed, instant, _offer_affixes(item), _seller_mark(account.get("name")))


def _trade_search(league, payload, reason=""):
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(body.encode("utf-8")) > 16_000:
        raise TradeOfferError("query")
    data = _trade_request(TRADE_SEARCH_LIMIT, "POST", f"{TRADE_SEARCH_PATH}/{quote(league, safe='')}", body,
                          {400: "query"}, reason)
    search_id, found = data.get("id"), data["result"]
    if not isinstance(search_id, str) or not TRADE_SEARCH_ID.fullmatch(search_id):
        raise TradeOfferError("source_unavailable")
    ids = tuple(dict.fromkeys(ident for ident in found[:MAX_OFFER_IDS]
                              if isinstance(ident, str) and TRADE_LISTING_ID.fullmatch(ident)))
    if found and not ids:
        raise TradeOfferError("source_unavailable")
    total = data.get("total")
    complete = type(total) is int and total <= len(ids) and len(found) <= MAX_OFFER_IDS
    return TradeOfferCursor(league, search_id, ids, 0, total if type(total) is int and total >= 0 else None), complete


def fetch_trade_offers(league, payload, cursor=None, rates=None, reason="", exact=False):
    """Search GGG's official Trade API from this computer and read one page of up to ten listings.

    Without a cursor this runs the search; the page's next_cursor reads the next ten of its listing IDs.
    `rates` gives the value of each currency by name, such as {"Exalted Orb": 0.0157, "Divine Orb": 1}. With them
    and no currency chosen in the query, listings of every currency come ordered by that value. `reason` names
    what the requests are for in the log, such as "Prüfung geöffnet". `exact` allows a second search for Exalted
    and Divine listings ("Genauere Suchen" in the options); without it a check costs one search.
    """
    league = _market_league(league)
    if isinstance(cursor, RankedOfferCursor):
        if cursor.league != league:
            raise TradeOfferError("query")
        return _ranked_page(cursor, reason)
    if cursor is None and (ranked := _ranked_rates(rates)) and _rankable(payload):
        return _ranked_offers(league, payload, ranked, reason, exact)
    if cursor is None:
        cursor, _ = _trade_search(league, payload, reason)
    elif (not isinstance(cursor, TradeOfferCursor) or cursor.league != league
          or not 0 <= cursor.offset < len(cursor.ids)):
        raise TradeOfferError("query")
    offers, following = _read_page(cursor, reason)
    return TradeOfferPage(offers, following, cursor.total)


def _read_page(cursor, reason=""):
    """The listings of the cursor's next ten IDs in search order, and the cursor after them (None at the end)."""
    page = cursor.ids[cursor.offset:cursor.offset + OFFER_PAGE_SIZE]
    offers = ()
    if page:
        # A later page can outlive its search on GGG's side; then a new search helps.
        errors = {400: "query"} if cursor.offset == 0 else {400: "expired", 404: "expired"}
        path = f"{TRADE_FETCH_PATH}/{','.join(page)}?{urlencode({'query': cursor.search_id})}"
        records = _trade_request(TRADE_FETCH_LIMIT, "GET", path, errors=errors, reason=reason)["result"]
        if len(records) > OFFER_PAGE_SIZE:
            raise TradeOfferError("source_unavailable")
        trade_url = f"{TRADE_SITE}/{quote(cursor.league, safe='')}/{quote(cursor.search_id, safe='')}"
        found = {}
        for record in records:
            if (offer := _offer_record(record, trade_url)) and offer.id in page:
                found.setdefault(offer.id, offer)
        # Sold listings come back as null; listings GGG sends but nobody can read point to a changed format.
        if not found and any(isinstance(record, dict) for record in records):
            raise TradeOfferError("source_unavailable")
        offers = tuple(found[ident] for ident in page if ident in found)
    following = cursor.offset + OFFER_PAGE_SIZE
    return offers, replace(cursor, offset=following) if following < len(cursor.ids) else None


def _ranked_rates(rates):
    """Positive values per currency name, sorted; None without both Exalted and Divine Orb."""
    if not isinstance(rates, dict):
        return None
    known = tuple(sorted((name, float(value)) for name, value in rates.items()
                         if isinstance(name, str) and type(value) in (int, float) and 0 < value < float("inf")))
    return known if {"Exalted Orb", "Divine Orb"} <= {name for name, _ in known} else None


def _rankable(payload):
    """A price order over all currencies: the query names no price currency of its own."""
    query = payload.get("query") if isinstance(payload, dict) else None
    if not isinstance(query, dict) or payload.get("sort") not in ({"price": "asc"}, {"price": "desc"}):
        return False
    filters = query.get("filters", {}).get("trade_filters", {}).get("filters", {})
    return "price" not in filters


def _ranked_offers(league, payload, rates, reason="", exact=False):
    """One search and its first page, ordered by our rates; more on "Mehr laden". A second search for Exalted and
    Divine listings only follows where GGG's order over all currencies put none of them on the first page: at the
    1.0 launch a hundred Alchemy and Chaos listings came before any Exalted one (13.12.2026). A first page that holds
    one holds that currency's cheapest listing, since GGG orders each currency by its price; the rest is ordered as
    it is read (Fabi, 18.12.2026). A search of at most RANKED_WHOLE listings reads its second page instead, and so
    does every search unless `exact` (EXACT_SEARCHES_PREF) allows the second search."""
    descending = payload["sort"]["price"] == "desc"
    first, complete = _trade_search(league, payload, reason)
    read, following = _read_page(first, reason)
    sources = [RankedSource(following, complete, tuple(read), eager=False)]
    # Past the page GGG may hold more listings: read IDs still waiting, or a search cut short.
    if (following is not None or not complete) and not any(offer.currency in RANKED_CURRENCIES for offer in read):
        extra = deepcopy(payload)
        filters = extra["query"].setdefault("filters", {}).setdefault("trade_filters", {}).setdefault("filters", {})
        filters["price"] = {"option": RANKED_EXTRA}
        exact = exact and _complexity({"stats": [], **extra["query"]}) <= MOST_COMPLEX  # GGG would refuse the second one
        if following is not None and (not exact or complete and len(first.ids) <= RANKED_WHOLE):
            # A small search, or any without "Genauere Suchen": its second page costs one fetch, not a search.
            more, following = _read_page(following, reason)
            sources[0] = RankedSource(following, complete, (*read, *more), eager=False)
        elif exact:
            sources.append(RankedSource(*_trade_search(league, extra, f"{reason}, Exalted/Divine" if reason
                                                       else "Exalted/Divine")))
    worth = _ranked_worth(rates, descending)
    sources[0] = replace(sources[0], waiting=tuple(sorted(sources[0].waiting, key=worth)))
    return _ranked_page(RankedOfferCursor(league, descending, rates, tuple(sources), total=first.total), reason)


def _ranked_worth(rates, descending):
    """The order of listings by value under our rates; listings of a currency without a rate come last."""
    rates = dict(rates)

    def worth(offer):
        rate = rates.get(offer.currency)
        if rate is None:
            return (1, 0.0)
        value = offer.amount * rate
        return (0, -value if descending else value)

    return worth


def _ranked_page(cursor, reason=""):
    """The next ten listings by value. Within one currency GGG's order is the price order, so each source is read
    a page at a time once all it gave is shown. The list ends where a search ends before GGG's listings do,
    because listings past it could undercut those still waiting."""
    worth = _ranked_worth(cursor.rates, cursor.descending)
    sources, shown, offers, ended = list(cursor.sources), set(cursor.shown), [], False
    while len(offers) < OFFER_PAGE_SIZE:
        for index, source in enumerate(sources):
            whole = (source.eager and source.complete and source.cursor is not None
                     and len(source.cursor.ids) <= RANKED_WHOLE)
            while source.cursor and (whole or not source.waiting):
                read, following = _read_page(source.cursor, reason)
                waiting = sorted((*source.waiting, *(offer for offer in read if offer.id not in shown)), key=worth)
                source = sources[index] = replace(source, cursor=following, waiting=tuple(waiting))
        if any(not source.waiting and not source.cursor and not source.complete for source in sources):
            ended = True
            break
        heads = [(worth(source.waiting[0]), index) for index, source in enumerate(sources) if source.waiting]
        if not heads:
            break
        index = min(heads)[1]
        offer, *rest = sources[index].waiting
        sources[index] = replace(sources[index], waiting=tuple(rest))
        if offer.id not in shown:
            shown.add(offer.id)
            offers.append(offer)
    more = not ended and any(source.waiting or source.cursor for source in sources)
    following = replace(cursor, sources=tuple(sources), shown=frozenset(shown)) if more else None
    return TradeOfferPage(tuple(offers), following, cursor.total)
