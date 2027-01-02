"""Compact market data from Buildschmiede's public market endpoint."""

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
import json
import logging
from pathlib import Path
import random
import re
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from time import time
from urllib.parse import urlencode

from poe2_build_art import market_item_art_ref
from poe2_lexicon import FEATURED_TRADE_ITEMS
from poe2_lexicon import catalogue, is_lineage_support, lexicon_item_available
from poe2_overlay_lookup import CURRENCY_LEAGUES, item_league, item_scopes, make, search_text
from poe2_website_content import ContentError, MAX_BYTES, fetch
from poe2_website_connection import connection_problem
from poe2_files import replace_file


MARKET_URL = "https://buildschmiede.de/endgame-atlas/"
API_BASE = "https://buildschmiede.de/wp-json/buildschmiede/v1"
MARKET_ICON_PATH = re.compile(r"(?:shared-art/[a-z0-9_/-]+\.(?:png|webp)|"
                              r"modules/editor/art/gems/[a-z0-9_-]+\.webp)")
MARKET_TYPES = {
    "Currency": ("Währungen", "Currency", "Currency"),
    "Ritual": ("Omen", "Omens", "Omens"),
    "Fragments": ("Fragmente", "Fragments", "Fragments"),
    "LineageSupportGems": ("Abstammungsgemmen", "Lineage Gems", "Lineage Gems"),
    "Runes": ("Runen", "Runes", "Runes"),
    "SoulCores": ("Seelenkerne", "Soul Cores", "Soul Cores"),
    "Essences": ("Essenzen", "Essences", "Essences"),
    "UncutGems": ("Ungeschnittene Gemmen", "Uncut Gems", "Uncut Gems"),
    "Abyss": ("Abgrund", "Abyss", "Abyss"),
    "Idols": ("Götzen", "Idols", "Idols"),
    "Expedition": ("Expedition", "Expedition", "Expedition"),
    "Delirium": ("Flüssige Emotionen", "Liquid Emotions", "Liquid Emotions"),
    "Breach": ("Katalysatoren", "Catalysts", "Catalysts"),
    "Verisium": ("Verisium", "Verisium", "Verisium"),
    "Forgemarks": ("Schmiede- und Blutspuren", "Forgemarks & Bloodmarks", "Forgemarks & Bloodmarks"),
    "PrecursorTablets": ("Wegbereitertafeln", "Precursor Tablets", "Precursor Tablets"),
    "UniqueTablets": ("Einzigartige Tafeln", "Unique Tablets", "Unique Tablets"),
}
# Nine categories and "Alle Kategorien" fill two rows of five on the start card (Fabi, 18.12.2026: four more, so
# the second row is worth its room).
MARKET_START_TYPES = ("Currency", "Ritual", "Fragments", "LineageSupportGems", "Runes",
                      "Essences", "SoulCores", "PrecursorTablets", "Verisium")
# The one shorter form of a name, for the HUD's tiles and the narrow list of the market window.
SHORT_NAMES = {
    "LineageSupportGems": ("Abstammung", "Lineage Gems", "Lineage Gems"),
    "Delirium": ("Emotionen", "Emotions", "Emotions"),
    "Forgemarks": ("Schmiedespuren", "Forgemarks", "Forgemarks"),
    "PrecursorTablets": ("Tafeln", "Tablets", "Tablets"),
}
TABLET_TYPES = {"PrecursorTablets", "UniqueTablets"}
# Unique items by the item check's Trade category, first match: poe.ninja prices each unique by name and base, without
# its rolls. The website serves them as markets of their own (market23), not listed in the market window. A price check
# of a unique shows that price instead of searching GGG (feedback from the Kontrollzentrum, 21.12.2026: unique checks,
# in a Ritual say, ran into the trade limit); the button below still searches by its rolls.
UNIQUE_MARKETS = (("weapon.", "UniqueWeapons"), ("armour.", "UniqueArmours"), ("accessory.", "UniqueAccessories"),
                  ("jewel", "UniqueJewels"), ("flask.charm", "UniqueCharms"), ("flask.", "UniqueFlasks"),
                  ("sanctum.relic", "UniqueSanctumRelics"), ("map.tablet", "UniqueTablets"))
UNIQUE_MARKET_TYPES = frozenset(market for _, market in UNIQUE_MARKETS)
MARKET_ICONS = {
    "Currency": "market_currency", "Ritual": "market_ritual",
    "Fragments": "market_endgame", "LineageSupportGems": "market_support",
    "Runes": "market_rune", "SoulCores": "market_soul_core", "Essences": "market_essence",
    "UncutGems": "market_uncut", "Abyss": "market_abyss", "Idols": "market_idol",
    "Expedition": "market_expedition", "Delirium": "market_delirium", "Breach": "market_catalyst",
    "Verisium": "market_verisium", "Forgemarks": "market_forgemark", "PrecursorTablets": "atlas_tablets", "UniqueTablets": "atlas_tablets",
}
MARKET_SEARCH_SCOPES = {
    "Currency": ("currency",),
    "Ritual": ("currency", "omen", "ritual"),
    "Fragments": ("currency", "fragment", "endgame"),
    "LineageSupportGems": ("skill", "support", "lineage"),
    "Runes": ("currency", "rune"),
    "SoulCores": ("currency", "soulcore"),
    "Essences": ("currency", "essence"),
    "UncutGems": ("currency", "uncut"),
    "Abyss": ("currency", "abyss"),
    "Idols": ("currency", "idol"),
    "Expedition": ("currency", "expedition"),
    "Delirium": ("currency", "delirium", "liquid-emotion"),
    "Breach": ("currency", "breach", "catalyst"),
    "Verisium": ("currency", "expedition", "verisium"),
    "Forgemarks": ("currency",),
    "PrecursorTablets": ("item", "tablet", "precursor-tablet", "endgame"),
    "UniqueTablets": ("item", "tablet", "unique", "unique-tablet", "endgame"),
}
FEATURED = {
    **FEATURED_TRADE_ITEMS,
    "Runes": (
        "Perfect Iron Rune", "Perfect Body Rune", "Perfect Glacial Rune", "Perfect Storm Rune",
        "Perfect Desert Rune", "Perfect Mind Rune", "Perfect Vision Rune", "Perfect Ward Rune",
        "Greater Iron Rune", "Greater Body Rune", "Aldur's Legacy", "Masterwork Rune",
    ),
    "SoulCores": (
        "Soul Core of Azcapa", "Soul Core of Tacati", "Soul Core of Tzamoto", "Soul Core of Opiloti",
        "Atziri's Soul Core of Alacrity", "Atziri's Soul Core of Devotion", "Atziri's Soul Core of Vitality",
        "Soul Core of Zalatl", "Soul Core of Citaqualotl", "Soul Core of Quipolatl",
    ),
    "Essences": (
        "Essence of Horror", "Essence of Hysteria", "Essence of Insanity", "Essence of Delirium",
        "Essence of the Abyss", "Essence of the Breach",
        "Essence of the Sanguar", "Bloodbound Essence", "Perfect Essence of Electricity",
        "Perfect Essence of Sorcery", "Perfect Essence of Battle", "Perfect Essence of Haste",
    ),
    "UncutGems": (
        "Uncut Skill Gem (Level 20)", "Uncut Skill Gem (Level 19)", "Uncut Skill Gem (Level 18)",
        "Uncut Spirit Gem (Level 20)", "Uncut Spirit Gem (Level 19)", "Uncut Spirit Gem (Level 18)",
        "Uncut Support Gem (Level 5)", "Uncut Support Gem (Level 4)", "Uncut Support Gem (Level 3)",
    ),
    "Abyss": (
        "Omen of Light", "Omen of Abyssal Echoes", "Omen of the Liege", "Omen of the Sovereign",
        "Omen of the Blackblooded", "Omen of Putrefaction", "Omen of Dextral Necromancy",
        "Omen of Sinistral Necromancy", "Kulemak's Invitation", "Amanamu's Gaze",
        "Preserved Cranium", "Preserved Vertebrae", "Ancient Jawbone", "Ancient Rib", "Ancient Collarbone",
    ),
    "Idols": ("Idol of the Martyr", "Idol of the Pharisee", "Idol of the Sycophant", "Idol of Ralakesh",
              "Idol of Oak", "Idol of Maxarius", "Wolf Idol", "Stag Idol", "Ox Idol", "Bat Idol"),
    "Expedition": ("Expedition Logbook", "The Triskelion Reforged", "Shattered Triskelion"),
    "Delirium": (
        "Ancient Concentrated Liquid Fear", "Ancient Concentrated Liquid Isolation",
        "Ancient Concentrated Liquid Suffering", "Ancient Potent Liquid Contempt",
        "Ancient Potent Liquid Ferocity", "Ancient Potent Liquid Melancholy",
        "Concentrated Liquid Fear", "Concentrated Liquid Isolation", "Concentrated Liquid Suffering",
    ),
    "Breach": (
        "Refined Adaptive Catalyst", "Refined Carapace Catalyst", "Refined Flesh Catalyst",
        "Refined Neural Catalyst", "Refined Xoph's Catalyst", "Refined Tul's Catalyst",
        "Refined Esh's Catalyst", "Refined Uul-Netol's Catalyst", "Adaptive Catalyst",
    ),
    # The rewards of the Runeshape Tome first: the Thaumaturgic Flux of the two top levels and Verisium.
    "Verisium": (
        "Thaumaturgic Flux (Level 20)", "Thaumaturgic Flux (Level 19)", "Perfect Flux", "Exceptional Verisium",
        "Liquid Verisium", "Verisium", "Revered Starlit Ore", "Venerable Starlit Ore", "Transcendent Alloy",
        "The Runefather's Alloy", "The Runebinder's Alloy", "Olroth's Crest of the Sun", "Vorana's Crest of the Scythe",
        "Uhtred's Crest of the Chalice", "Medved's Crest of the Circle",
    ),
    # All of them, the most valuable first (poe.ninja, 30.12.2026): the catalogue files them under Currency, so this
    # list also says what belongs here (_offline_rows).
    "Forgemarks": (
        "Sovereign Iron", "Eternal Gold", "Undying Hide", "Auric Gold", "Sanguine Iron", "Bloodvial of Komaki",
        "Bloodvial of Eldra", "Raw Bloodstone", "Incurable Hide", "Sanguar Oil", "Bloodvial of Sevira",
        "Bloodvial of Rithva", "Sanguar Resin", "Vermilion Gold", "Sanguar Thread", "Crimson Iron", "Scarlet Hide",
    ),
    "PrecursorTablets": (),
    "UniqueTablets": (),
}
MARKET_FAMILIES = {"SoulCores": "Soul Cores", "UncutGems": "Uncut Gems", "Verisium": "Expedition"}
MARKET_UNITS = {
    "Divine Orb": "Göttliche Sphäre",
    "Exalted Orb": "Erhabene Sphäre",
    "Chaos Orb": "Chaossphäre",
    "Orb of Annulment": "Sphäre der Annullierung",
}
EXTRA_MARKET_UNITS = ("Chaos Orb", "Orb of Annulment")
REFRESH_SECONDS = 3600
# How far apart the price stands of two markets of one league may be for one to borrow rows of the other
# (BORROWED_ROWS): the website renews its categories at different times, and on 18.12.2026 Fabi's Omens stood 74
# minutes behind his Expedition prices, so the Runeshape book had no price for Olroth's Saga. Each borrowed row keeps
# its own market's price, converted with that market's rates.
BORROW_SECONDS = 6 * 3600
# Without any saved prices: five minutes between tries, spread by up to a minute per Runbook, so that many
# Runbooks on a new league do not ask the website together while it has no data yet.
EMPTY_RETRY_SECONDS = 300 + random.randrange(60)
MANUAL_RETRY_SECONDS = 15
PAGE_SIZE = 96
DEFAULT_ITEMS = 12


@dataclass(frozen=True)
class MarketLeague:
    id: str
    name: str


FALLBACK_LEAGUES = (
    MarketLeague("Conquerors of Wraeclast", "Conquerors of Wraeclast"),
    MarketLeague("HC Conquerors of Wraeclast", "HC Conquerors of Wraeclast"),
    MarketLeague("Standard", "Standard"),
    MarketLeague("Hardcore", "Hardcore"),
)


def market_active_league(available):
    for league in available or ():
        ident = league.id.casefold()
        if ident not in ("runes of aldur", "standard", "hardcore") and not ident.startswith(("hc ", "hardcore ")):
            return league
    return None


def market_league_options(available):
    leagues = available or FALLBACK_LEAGUES
    active = market_active_league(leagues)
    options = []
    if active:
        options.append(MarketLeague("", f"{active.name} · Softcore"))
        hardcore_ids = {f"{prefix} {active.id.casefold()}" for prefix in ("hc", "hardcore")}
        hardcore = next((league for league in leagues if league.id.casefold() in hardcore_ids), None)
        if hardcore:
            options.append(MarketLeague(hardcore.id, f"{active.name} · Hardcore"))
    return (*options, MarketLeague("Standard", "Standard · Softcore"), MarketLeague("Hardcore", "Standard · Hardcore"))


def own_market_league(chosen, leagues=None):
    """The league to ask the market for a player whose Trade league is `chosen`: Standard, Hardcore and a league's HC
    name their own, "" stands for the softcore league the website shows itself. The website has no prices for a private
    league ("Name (PL12345)"): "" as well. Only leagues of the market page count, written as `leagues` (the website's
    list) writes them: a saved HC league that has ended gives way to the running one's HC."""
    name = chosen.strip() if isinstance(chosen, str) else ""
    ident = name.casefold()
    if ident not in ("standard", "hardcore") and (not ident.startswith(("hc ", "hardcore ")) or "(pl" in ident):
        return ""
    known = {league.id.casefold(): league.id for league in market_league_options(leagues)}
    if ident in known:
        return known[ident]
    # Without the website's list nobody knows yet whether the league has ended.
    return next((known[other] for other in known if other.startswith(("hc ", "hardcore "))), "") if leagues else name


def own_market_state(app, category):
    """MarketState of a category in the player's own league (the item check's Trade league)."""
    market = app.market
    chosen = (getattr(app, "prefs", None) or {}).get("item_trade_league")
    if not own_market_league(chosen):
        return market.get(category, online=True, current=True)
    leagues = market.get_leagues(online=True)
    league = own_market_league(chosen, leagues)
    # `current` beside another league asks for the website's own one and throws the answer away.
    state = market.get(category, online=True, league=league, current=not league)
    if not leagues and state.snapshot is None and market.leagues_pending:
        return replace(state, status="loading")  # the list on its way may name another league
    return state


def market_request(leagues, chosen):
    """(league id, current) to ask the market with for the league chosen on the market page, "" for the active one."""
    options = [league.id for league in market_league_options(leagues)]
    if chosen not in options:
        chosen = options[0]
    active = market_active_league(leagues)
    league = chosen or (active.id if active else "")
    return league, not chosen and (not leagues or league == leagues[0].id)


def market_league_matrix(leagues):
    """Pair the original selection IDs under each league label."""
    current_name = next((league.name.removesuffix(" · Softcore") for league in leagues if not league.id), None)
    groups = {}
    for league in leagues:
        ident = league.id.casefold()
        label = league.name.removesuffix(" · Softcore").removesuffix(" · Hardcore")
        prefix, _, suffix = ident.partition(" ")
        hardcore = ident == "hardcore" or prefix in ("hc", "hardcore")
        if ident in ("standard", "hardcore"):
            key, label = ("standard",), "Standard"
        elif not ident or (label == current_name and league.name.endswith(" · Hardcore")):
            key = ("current",)
        else:
            key = ("league", suffix if hardcore else ident)
            if hardcore and label.casefold().startswith(("hc ", "hardcore ")):
                label = label.split(" ", 1)[1]
        column = 2 if hardcore else 1
        group = groups.setdefault(key, [label, None, None])
        if group[column] is not None:
            group = groups.setdefault(("alias", league.id), [label, None, None])
        group[column] = league
        if not hardcore:
            group[0] = label
    standard = groups.pop(("standard",), None)
    rows = list(groups.values())
    if standard is not None:
        rows.append(standard)
    return tuple(tuple(row) for row in rows)


def market_url(language, category, league):
    query = {"sprache": language, "marketType": category}
    if league:
        query["marketLeague"] = league
    return f"{MARKET_URL}?{urlencode(query)}#atlas-marktpreise"

@dataclass(frozen=True)
class MarketPricePoint:
    """One price of the history (poe2_market_history) with the exchange rates of its price stand."""

    timestamp: int
    value: float
    unit: str
    rates: tuple[tuple[str, float], ...]

    def quote(self, unit):
        rate = 1 if unit == self.unit else dict(self.rates).get(unit)
        return self.value / rate if rate else None


@dataclass(frozen=True)
class MarketRow:
    id: str
    name: str
    name_de: str
    value: float | None
    volume: float = 0
    variant: str = ""
    historical: bool = False
    icon: str = ""
    # A unique's base ("Ruby", "Runemastered Heavy Belt") and whether the price is of corrupted copies: poe.ninja
    # prices a unique per base and state (UNIQUE_MARKETS).
    base: str = ""
    corrupted: bool = False

    def label(self, language):
        name = self.name_de if language == "de" else self.name
        return f"{name} · {self.variant}" if self.variant else name


@dataclass(frozen=True)
class MarketSnapshot:
    league: str
    timestamp: int
    rate_timestamp: int
    unit: str
    rates: tuple[tuple[str, float], ...]
    rows: tuple[MarketRow, ...]
    league_id: str = ""

    def rate(self, unit):
        return 1 if unit == self.unit else dict(self.rates).get(unit)

    def quote(self, row, unit):
        rate = self.rate(unit)
        return row.value / rate if rate and row.value is not None else None

    def reference_rates(self, unit):
        basis = self.rate(unit)
        if basis is None:
            return ()
        return tuple((target, basis / rate) for target in MARKET_UNITS
                     if target != unit and (rate := self.rate(target)) is not None)


@dataclass(frozen=True)
class MarketState:
    snapshot: MarketSnapshot | None = None
    status: str = "unavailable"
    # The website's price history of the snapshot's rows (poe2_market_history.MarketHistory), if any.
    history: object = None
    history_loading: bool = False
    # Why the last request for these prices failed, in plain words (German, English): fetch_problem.
    problem: tuple = ()


MARKET_LOG = logging.getLogger("poe2.market")
# What fetch_problem says where the website knows no prices for the category in this league.
NO_PRICES = "die Website hat für diese Liga keine Preise", "the website has no prices for this league"


def not_listed_yet(category, state):
    """Whether the website does not know the category yet, new in 2.4.2: its items show "–", no note that the league
    has no prices. After a restart the store still waits with the next request and names no reason."""
    return (category == "Forgemarks" and state.snapshot is None and state.status != "loading"
            and state.problem in ((), NO_PRICES))


# The league list's place among the reasons of failed requests (MarketStore.problems).
LEAGUE_LIST = ("Ligenliste", "alle Ligen")


def fetch_problem(error):
    """A failed request for market prices in a few plain words (German, English), for the HUD and the price check.
    Sadred's Runbook (20.12.2026) only said "nicht verfügbar" while every request failed, and the log said nothing."""
    if problem := connection_problem(error):
        return problem
    text = str(error)
    if text == "Market data is unavailable":
        return NO_PRICES
    if text == "Market snapshot has no newer prices":
        return "die Website hat keine neueren Preise", "the website has no newer prices"
    return "Antwort ohne gültige Preise", "answer without valid prices"


def _refresh_due(checked, snapshot, now):
    interval = REFRESH_SECONDS if snapshot is not None else EMPTY_RETRY_SECONDS
    return not 0 <= now - checked < interval


def _leagues_refresh_due(checked, catalogue, now):
    # At a league launch the list can briefly hold only Standard; ask again within minutes, not after an hour.
    return _refresh_due(checked, catalogue if market_active_league(catalogue) else None, now)


def _number(value, minimum=0, maximum=1e12):
    return type(value) in (int, float) and minimum <= value <= maximum


def _timestamp(value):
    return type(value) is int and 946684800 <= value <= 4102444799


def _name(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def validate_snapshot(data, *, expected_league="", category=""):
    if not isinstance(data, dict) or data.get("available") is not True:
        raise ContentError("Market data is unavailable")
    league, timestamp, unit = data.get("league"), data.get("time"), data.get("unit")
    if not _name(league) or not _timestamp(timestamp) or not isinstance(unit, str) or unit not in MARKET_UNITS:
        raise ContentError("Invalid market snapshot")
    league_id = data.get("leagueId", league)
    if not _name(league_id) or (expected_league and league_id != expected_league):
        raise ContentError("Wrong league in market snapshot")
    rates, rows = data.get("rates"), data.get("rows")
    rate_time = data.get("rateTime")
    if not isinstance(rates, dict) or not isinstance(rows, list) or len(rows) > 3000:
        raise ContentError("Invalid market rates or rows")
    rates_fresh = _timestamp(rate_time) and abs(timestamp - rate_time) <= REFRESH_SECONDS
    rates = tuple((name, rates[name]) for name in MARKET_UNITS
                  if rates_fresh and _number(rates.get(name), 1e-12))
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        ident, name, german, amount = (row.get(field) for field in ("id", "name", "nameDe", "value"))
        if type(ident) is int and 0 <= ident <= 1e12:
            ident = str(ident)
        if not _name(ident) or ident in seen or not _name(name) or not _number(amount):
            continue
        seen.add(ident)
        volume = row.get("volume")
        if not _number(volume):
            volume = row.get("listings")
        variant = row.get("variant")
        icon = row.get("icon")
        if not isinstance(icon, str) or not MARKET_ICON_PATH.fullmatch(icon):
            icon = ""
        base = row.get("base")
        result.append(MarketRow(ident, name.strip(), german.strip() if _name(german) else name.strip(), amount,
                                volume if _number(volume) else 0, variant.strip() if _name(variant) else "",
                                bool(row.get("lastSeen")), icon, base.strip() if _name(base) else "",
                                row.get("corrupted") is True))
    if rows and not result:
        raise ContentError("No valid market prices")
    snapshot = MarketSnapshot(league.strip(), timestamp, rate_time if rates_fresh else timestamp,
                              unit, rates, tuple(result), league_id)
    return _add_currency_rates(snapshot, snapshot) if category == "Currency" else snapshot


def market_exchange_rates(snapshot, league):
    """Value of each currency in the snapshot's unit by English name, for ordering prices in mixed currencies.

    Empty unless the snapshot holds the currency prices of exactly this league."""
    if snapshot is None or snapshot.league_id != league:
        return {}
    rates = {snapshot.unit: 1, **dict(snapshot.rates)}
    for row in snapshot.rows:
        if not row.variant and not row.historical and _number(row.value, 1e-12):
            rates.setdefault(row.name, row.value)
    return rates


def _add_currency_rates(snapshot, currency):
    if snapshot.league_id != currency.league_id or abs(snapshot.timestamp - currency.timestamp) > REFRESH_SECONDS:
        return snapshot
    required = {snapshot.unit, *EXTRA_MARKET_UNITS}
    prices = dict(currency.rates)
    prices[currency.unit] = 1
    for row in currency.rows:
        if row.name in required and not row.variant and not row.historical and _number(row.value, 1e-12):
            prices.setdefault(row.name, row.value)
    basis = prices.get(snapshot.unit)
    if basis is None:
        return snapshot
    added = []
    for unit in EXTRA_MARKET_UNITS:
        if snapshot.rate(unit) is None and unit in prices:
            rate = prices[unit] / basis
            if _number(rate, 1e-12):
                added.append((unit, rate))
    if not added:
        return snapshot
    return replace(snapshot, rate_timestamp=currency.timestamp, rates=(*snapshot.rates, *added))


def validate_leagues(data):
    options = data.get("leagues") if isinstance(data, dict) else None
    if not isinstance(options, list) or not 1 <= len(options) <= 30:
        raise ContentError("Invalid market league list")
    result = {}
    for row in options:
        if not isinstance(row, dict) or not _name(row.get("id")) or not _name(row.get("name")):
            raise ContentError("Invalid market league")
        league = MarketLeague(row["id"].strip(), row["name"].strip())
        if league.id not in result:
            result[league.id] = league
    if next(iter(result)).casefold().startswith(("hc ", "hardcore")):
        raise ContentError("Invalid current Softcore league")
    return tuple(result.values())


# "Stufe 19", "Lvl 19" and "Lv 19" find "(Level 19)" and the German "(Stufe 19)" alike.
_LEVEL_WORD = re.compile(r"\b(?:stufe|lvl|lv)\b")


def _level_words(text):
    return _LEVEL_WORD.sub("level", text)


def matching_rows(rows, query):
    if not query.strip():
        return rows
    query = _level_words(search_text(query))
    if not query:
        return ()
    matches = []
    for row in rows:
        names = tuple(_level_words(search_text(name)) for name in (row.label("en"), row.label("de"), row.id))
        if any(query in name or all(term in name for term in query.split()) for name in names):
            matches.append((query not in names, row))
    return tuple(row for _, row in sorted(matches, key=lambda match: match[0]))


@lru_cache(maxsize=1)
def _market_catalogue():
    data = catalogue()
    items = (item for item in data["items"] if item.get("kind") in {"currency", "tablet"}
             and lexicon_item_available(item))
    gems = (item for item in data["supports"].values() if "Lineage" in item.get("tags", "").split(", "))
    return {search_text(item["name"]): item for item in (*items, *gems)}


@lru_cache(maxsize=1)
def _hidden_items():
    """Currency the Lexicon hides; the market can trade it nonetheless (Soul Core of Vizoma, 30.12.2026)."""
    return {search_text(item["name"]): item for item in catalogue()["items"]
            if item.get("kind") == "currency" and not lexicon_item_available(item)}


def market_unit_art(name, *, source=""):
    key = search_text(name)
    if artwork := market_item_art_ref(key, source):
        return artwork
    item = _market_catalogue().get(key) or _hidden_items().get(key, {})
    return item.get("imageLocal") or item.get("icon", "")


def market_art(row):
    return market_unit_art(row.name, source=row.icon)


def _abyss_omen(name):
    return name.startswith("omen of ") and _market_catalogue().get(name, {}).get("currencyFamily") == "Abyss"


# Words of the Expedition items the Verisium market lists: Verisium, alloys, Starlit Ores, every flux (the Runeshape
# Tome's Thaumaturgic Flux among them) and the Kalguuran crests.
VERISIUM_WORDS = ("verisium", "alloy", "flux", "ore", "crest")


def _verisium_item(name, family="Expedition"):
    """Whether an item (by search_text name) belongs to the Verisium market. The Thaumaturgic Flux of levels 1 to 4
    stands in another catalogue family, but is the same item."""
    if family != "Expedition" and not name.startswith("thaumaturgic flux"):
        return False
    return any(term in name.split() for term in VERISIUM_WORDS)


def _saga(name):
    """Whether an item (by search_text name) is an Expedition Saga, such as Vorana's Saga."""
    return name.endswith(" saga") and _market_catalogue().get(name, {}).get("currencyFamily") == "Expedition"


# Markets that also list items poe.ninja files under another one: the Abyss market the Abyss Omens of the Omen market,
# the Verisium market the fluxes of the Expedition market (the Thaumaturgic Flux the Runeshape Tome offers among them),
# the Expedition market the Sagas poe.ninja lists among the Omens (17.12.2026; the Runeshape Tome offers them too).
BORROWED_ROWS = {"Abyss": ("Ritual", _abyss_omen), "Verisium": ("Expedition", _verisium_item),
                 "Expedition": ("Ritual", _saga)}


def _with_borrowed_rows(market, source, belongs):
    """`market` with the rows of `source` that `belongs` gives to it and it lacks itself, priced in its unit. Only from
    the same league and a price stand at most BORROW_SECONDS apart."""
    if market is None or source is None or market.league_id != source.league_id:
        return market
    if abs(market.timestamp - source.timestamp) > BORROW_SECONDS:
        return market
    names = {search_text(row.name) for row in market.rows}
    additions = []
    for row in source.rows:
        name = search_text(row.name)
        if name in names or not belongs(name):
            continue
        price = source.quote(row, market.unit)
        if price is None and (rate := market.rate(source.unit)) is not None:
            price = row.value * rate if row.value is not None else None
        if price is not None:
            additions.append(replace(row, value=price))
            names.add(name)
    return replace(market, rows=(*market.rows, *additions)) if additions else market


def with_borrowed_rows(category, snapshot, snapshots):
    """The snapshot of `category` with the rows it borrows from another market (BORROWED_ROWS); `snapshots` holds the
    loaded snapshots by category."""
    if category not in BORROWED_ROWS:
        return snapshot
    source, belongs = BORROWED_ROWS[category]
    return _with_borrowed_rows(snapshot, snapshots.get(source), belongs)


def _offline_rows(category, highlights):
    marks = {search_text(name) for name in FEATURED["Forgemarks"]}
    for name, item in _market_catalogue().items():
        if name in marks and category != "Forgemarks":
            continue
        if item.get("kind") == "tablet" and category != "PrecursorTablets":
            continue
        family = item.get("currencyFamily")
        is_verisium = _verisium_item(name, family)
        include = (
            name in highlights
            or (category == "Ritual" and name.startswith("omen of "))
            or (category == "Verisium" and is_verisium)
            or (category != "Verisium" and MARKET_FAMILIES.get(category, category) == family
                and (category != "Expedition" or not is_verisium))
            or (category == "LineageSupportGems" and family is None)
            or (category == "PrecursorTablets" and item.get("kind") == "tablet")
        )
        if include:
            ident = item.get("currencyId", name)
            yield MarketRow(ident, item["name"], item.get("de") or item["name"], None)


@lru_cache(maxsize=1)
def _market_category_index():
    index = {}
    for category in MARKET_TYPES:
        highlights = {search_text(name) for name in FEATURED[category]}
        for row in _offline_rows(category, highlights):
            name = search_text(row.name)
            # The Omens market lists only Omens, even though other Ritual items share the family.
            if category != "Ritual" or name.startswith("omen of "):
                index.setdefault(name, category)
    return index


def market_category_for(name):
    """Market category that lists the item, or an empty string for items without a market price."""
    return _market_category_index().get(search_text(name or ""), "")


# The units a price check names a price in by itself, as players price. In 1.0 the Exalted Orb lost its worth (19.12.:
# 1 Chaos Orb ≈ 14 Exalted Orbs, 1 Divine Orb ≈ 19 Chaos Orbs), so Fabi wants Chaos Orbs before large Exalted
# amounts (19.12.2026): "bevor er 300 oder 5000 X nimmt, dann soll er in Chaos umwandeln", but never "0,01 Chaos".
QUOTE_UNITS = ("Divine Orb", "Chaos Orb", "Exalted Orb")
CHAOS, EXALTED = "Chaos Orb", "Exalted Orb"


def readable_unit(values):
    """The unit of `values` ({unit: price}) a price reads best in, the one rule of every price the price check
    converts (Fabi, 19.12.2026): of QUOTE_UNITS the most valuable one the item is worth at least one of. Today's
    rates make that Divine Orbs from one on, below that Chaos Orbs from one on ("21 Chaos", not "300 Ex"), below
    that Exalted Orbs ("5 Ex", never "0,36 Chaos"). An item worth less than one of each reads in the unit that leaves
    the largest number, 0.5 Exalted Orbs instead of 0.0001 Divine Orbs. Only the Exalted Orb itself, which no price
    names in Exalted Orbs, can read below one Chaos Orb."""
    usual = [(unit, values[unit]) for unit in QUOTE_UNITS if unit in values] or list(values.items())
    whole = [pair for pair in usual if pair[1] >= 1]
    return (min(whole, key=lambda pair: pair[1]) if whole else max(usual, key=lambda pair: pair[1]))[0]


def readable_price(value, unit, rates):
    """(value, unit) of a price in Exalted or Chaos Orbs as readable_unit writes it: 300 Exalted Orbs as 21 Chaos
    Orbs, 0.5 Chaos Orbs as 7 Exalted Orbs. Any other currency stays as it is (a Divine price stays in Divine Orbs,
    a Regal one in Regal Orbs), and so does every price without both rates. `rates` holds each currency's value in
    any one unit, as market_exchange_rates gives it."""
    pair = (EXALTED, CHAOS)
    rates = rates or {}
    if unit not in pair or not all(_number(rates.get(name), 1e-12) for name in pair):
        return value, unit
    values = {name: value if name == unit else value * rates[unit] / rates[name] for name in pair}
    unit = readable_unit(values)
    return values[unit], unit


def readable_divines(divines, per_divine):
    """(value, unit) of a price in Divine Orbs as readable_unit writes it; `per_divine` {unit: how many of it one
    Divine Orb buys}, e.g. {"Exalted Orb": 271, "Chaos Orb": 19.2}. A unit without its rate is left out, so without
    the Chaos rate the price reads in Divine or Exalted Orbs as before."""
    values = {"Divine Orb": divines,
              **{unit: divines * rate for unit, rate in (per_divine or {}).items() if _number(rate, 1e-12)}}
    unit = readable_unit(values)
    return values[unit], unit


@dataclass(frozen=True)
class MarketQuote:
    """One item's price from the market prices, as the price check shows it instead of searching the Trade.
    `values` holds its price in each unit of MARKET_UNITS the prices have a rate for, the item itself left out."""
    category: str
    row: MarketRow
    value: float
    unit: str
    timestamp: int
    values: tuple = ()

    @property
    def auto_unit(self):
        return readable_unit(dict(self.values)) if self.values else self.unit

    def priced_in(self, unit=None):
        """The same price in `unit`; without one, or in a unit it has no rate for, in the one it reads best in."""
        values = dict(self.values)
        unit = unit if unit in values else self.auto_unit
        return replace(self, unit=unit, value=values.get(unit, self.value))


# Items whose prices poe.ninja files under another market than the one of their mechanic, or whose mechanic the catalogue
# does not name: by search_text name the market that lists them (the stored prices of three leagues, 23.12.2026).
FILED_ELSEWHERE = {
    **dict.fromkeys(("simulacrum", "raven s reflection", "shattered triskelion", "the triskelion reforged",
                     "head of the king"), "Fragments"),
    **dict.fromkeys(("raven touched shard", "guatelitzi s thesis", "citaqualotl s thesis", "jiquani s thesis",
                     "quipolatl s thesis", "soul core of vizoma"), "SoulCores"),
    # Atziri's Temple (the stored prices, 25.12.2026): they lay in the Currency tab without a price.
    **dict.fromkeys(("vaal cultivation orb", "architect s orb", "orb of extraction", "crystallised corruption",
                     "core destabiliser", "ancient infuser", "vaal arcanist s infuser", "vaal armourer s infuser",
                     "vaal blacksmith s infuser", "vaal catalysing infuser", "vaal siphoner", "kamasa s orb of sacrifice",
                     "kopec s orb of sacrifice", "yaomac s orb of sacrifice", "yugul s orb of sacrifice"), "Currency"),
}


def market_item_key(name, level=None):
    """(category, search key) of an item the market prices list by its name; an uncut gem by name and level
    ("Uncut Skill Gem (Level 20)"). None for items the market does not price by name, such as tablets with their
    modifiers."""
    if level is not None and (category := market_category_for(f"{name} (Level {level})")):
        return category, search_text(f"{name} (Level {level})")
    category = FILED_ELSEWHERE.get(search_text(name or "")) or market_category_for(name)
    if not category or category in TABLET_TYPES:
        return None
    return category, search_text(name)


# The markets whose items players trade only at the Currency Exchange: GGG's Trade search lists none of them. A price
# check of a Divine Orb whose market price did not come searched it anyway and found "Keine Angebote" (Sadred,
# 20.12.2026). Such an item never goes on to that search; without a market price the check says why.
EXCHANGE_ONLY = frozenset({"Currency", "Forgemarks"})


def exchange_only(key):
    """Whether the item of `key` (market_item_key) trades only at the Currency Exchange, never as a Trade listing."""
    return bool(key) and key[0] in EXCHANGE_ONLY


def unique_market(category):
    """The market of the unique items of a Trade category (UNIQUE_MARKETS), "" for none."""
    return next((market for prefix, market in UNIQUE_MARKETS if (category or "").startswith(prefix)), "")


def market_unique_key(item):
    """(market, search key, base, corrupted) of a unique item for market_quote, None for any other item or a unique
    without a market."""
    if item is None or not item.unique or not (market := unique_market(item.category)):
        return None
    corrupted = any(state in getattr(item, "states", ()) for state in ("corrupted", "twice_corrupted"))
    return market, search_text(item.unique), item.base or "", corrupted


def _unique_row(rows, base, corrupted):
    """The row of a unique's own base and state: the same base or none (a row without base, older data), else no
    price, as a Grand Spectrum costs 12 Divine Orbs as a Ruby and 1.3 as an Emerald. Of the same state if there is
    one, then the one most listed."""
    if own := search_text(base or ""):
        rows = [row for row in rows if not row.base or search_text(row.base) == own]
    rows = [row for row in rows if row.corrupted == corrupted] or rows
    return max(rows, key=lambda row: row.volume or 0, default=None)


def market_quote(snapshot, category, key, base=None, corrupted=False):
    """The price of the item `key` in the snapshot, in the unit it reads best in (readable_unit): a Divine Orb in
    Chaos Orbs, a rune worth 0.12 Divine Orbs in Chaos Orbs, a scroll in Exalted Orbs. A unique (market_unique_key)
    names its base and state. None while the snapshot lacks the item."""
    if snapshot is None:
        return None
    if base is not None:
        row = _unique_row([row for row in snapshot.rows if not row.variant and search_text(row.name) == key], base,
                          corrupted)
    else:
        row = next((row for row in snapshot.rows if not row.variant and search_text(row.name) == key), None)
    if row is None or not _number(row.value, 1e-12):
        return None
    values = {unit: value for unit in MARKET_UNITS
              if search_text(unit) != key and (value := snapshot.quote(row, unit)) is not None}
    if not any(unit in values for unit in QUOTE_UNITS):
        return None
    unit = readable_unit(values)
    return MarketQuote(category, row, values[unit], unit, snapshot.timestamp, tuple(values.items()))


def market_rows(category, snapshot, query, *, show_all=False):
    priority = {search_text(name): rank for rank, name in enumerate(FEATURED[category])}
    known = {(row.id if category in TABLET_TYPES else search_text(row.name)): row
             for row in snapshot.rows} if snapshot else {}
    offline = not known
    if offline or category in {"Abyss", "Fragments"}:
        for row in _offline_rows(category, priority):
            name = search_text(row.name)
            if offline or (category == "Fragments" and name in priority) or (category == "Abyss" and _abyss_omen(name)):
                known.setdefault(name, row)
    if category == "Ritual":
        known = {name: row for name, row in known.items() if name.startswith("omen of ")}
    elif category == "Expedition":
        # poe.ninja lists the fluxes under Expedition; they have their place in the Verisium market.
        known = {name: row for name, row in known.items() if not _verisium_item(name)}
    ranked = sorted(known.values(), key=lambda row: (
        priority.get(search_text(row.name), len(priority)), -row.volume, row.name.casefold()
    ))
    if query.strip():
        return matching_rows(ranked, query)
    if not show_all:
        featured = [row for row in ranked if search_text(row.name) in priority]
        if category == "Abyss":
            ranked = ranked[:max(DEFAULT_ITEMS, len(featured))]
        else:
            ranked = featured or ranked[:DEFAULT_ITEMS]
    return tuple(ranked)


def market_category_league(category):
    # The Omens market groups items from several sources, including the Abyss.
    return "" if category == "Ritual" else CURRENCY_LEAGUES.get(MARKET_FAMILIES.get(category, category), "")


# Currencies every price shows in whole numbers; any other with one decimal (format_price).
WHOLE_UNITS = frozenset({"Exalted Orb", "Chaos Orb"})


def format_price(value, language, unit="Divine Orb"):
    """A price as the HUD's market prices write it, the one rule of the Runbook's prices (Fabi, 20.12.2026: "nicht so
    viele Nachkommastellen", the price check follows it too): Exalted and Chaos Orbs in whole numbers, any other
    currency with one decimal, below that "<1" or "<0,1"; German separators in all interface languages."""
    if value is None:
        return "—"
    whole = unit in WHOLE_UNITS
    rounded = Decimal(str(value)).quantize(Decimal("1" if whole else "0.1"), rounding=ROUND_HALF_UP)
    if not rounded:
        return ("<1" if whole else "<0,1") if value > 0 else "0"
    return f"{rounded:,}".removesuffix(".0").translate(str.maketrans(",.", ".,"))


@lru_cache(maxsize=64)
def market_search_entries(category, snapshot, language):
    prefix = "Price" if language == "en" else "Preis"
    records = _market_catalogue()
    category_league = market_category_league(category)
    entries = []
    for row in market_rows(category, snapshot, "", show_all=True):
        english, german = row.label("en"), row.label("de")
        scopes = set(MARKET_SEARCH_SCOPES[category])
        record = records.get(search_text(row.name), {})
        if record.get("kind") == "currency" or (record.get("kind") == "tablet" and category == "PrecursorTablets"):
            scopes.update(item_scopes(record["kind"], record, complete=True))
        league = item_league(record.get("kind"), record) if record else category_league
        # "Thaumaturgic Flux Stufe 19" and "Flussmittel Level 19" find the level of a gem flux in either language.
        levels = tuple({english.replace("(Level ", "(Stufe "), german.replace("(Stufe ", "(Level ")} - {english, german})
        entries.append(make("market", f"{prefix} · {row.label(language)}", (category, english),
                            aliases=(german, english, record.get("de"), f"Marktpreis {german}", f"price {english}",
                                     *sorted(levels)),
                            favorite_ref=("market", category, row.id), scopes=scopes, artwork=market_art(row), league=league))
    return tuple(entries)


# What the market categories list, in the words of the Lexicon's sections; every other category lists currencies.
# Prices of unique tablets stay hits of their own: one name has several prices there.
PRICED_KINDS = {"LineageSupportGems": "support", "PrecursorTablets": "tablet", "UniqueTablets": ""}


def _priced_thing(entry):
    """(kind, search key) of the thing a search hit stands for, () for one the market prices by no name. The kind
    keeps things apart that only share their name."""
    if entry.category == "market":
        category, name = entry.target
        kind = PRICED_KINDS.get(category, "currency")
    elif entry.category == "lexicon":
        row, facet = entry.target.get("row") or {}, entry.target.get("facet")
        name = row.get("name") or ""
        kind = facet if ((entry.target.get("group"), facet) in (("items", "currency"), ("items", "tablet"))
                         or facet == "support" and is_lineage_support(row)) else ""
    else:
        return ()
    return (kind, search_text(name)) if kind and name else ()


def _price_categories(kind, name, listed):
    """The categories that can hold the price of a thing, the likeliest first. poe.ninja files some pieces of a
    mechanic, such as the Simulacrum, under the fragments."""
    if kind != "currency":
        return next((category,) for category, listed_kind in PRICED_KINDS.items() if listed_kind == kind)
    known = market_category_for(name)
    return tuple(dict.fromkeys((known if known and known not in PRICED_KINDS else "Currency", *listed, "Fragments")))


def priced_hits(matches):
    """The search hits with a Lexicon entry and the "Preis · …" of the same thing as one hit (Fabi, 22.12.2026). It
    stands where the first of the two stood, opens the Lexicon and names its market price in entry.price."""
    hits, places = [], {}
    for entry in matches:
        thing = _priced_thing(entry)
        if not thing:
            hits.append(entry)
            continue
        market = entry.category == "market"
        place = places.setdefault(thing, [len(hits), market, []])
        if market:
            place[2].append(entry.target[0])
        if place[0] == len(hits):
            hits.append(entry)
        elif not market:
            if place[1]:
                hits[place[0]], place[1] = entry, False
            else:
                hits.append(entry)
    for thing, (place, _, listed) in places.items():
        hits[place] = replace(hits[place], price=(thing[1], _price_categories(*thing, listed)))
    return hits


def hit_price(quote, language):
    """((number, currency), …) of a hit's price in the currency it reads best in (readable_unit): "7 [Exalted]". A
    price currency worth less than one of every other names what a Divine Orb costs: "304 [Exalted]" and "1 [Divine]"."""
    name, divines = quote.row.name, dict(quote.values).get("Divine Orb")
    if name in MARKET_UNITS and quote.value < 1 and divines:
        return (format_price(1 / divines, language, name), name), ("1", "Divine Orb")
    return ((format_price(quote.value, language, quote.unit), quote.unit),)


class MarketStore:
    """Fetch and cache market prices independently for each league and category."""

    def __init__(self, directory):
        self.directory = Path(directory) / "website" / "market"
        self.lock = Lock()
        self.states = {}
        self.checked = {}
        # Why the last request of each (category, league) failed (fetch_problem); gone once one succeeds.
        self.problems = {}
        self.pending = set()
        self.manual_checked = {}
        self.league_catalogue = None
        self.leagues_checked = None
        self.leagues_pending = False
        self.leagues_manual_checked = None
        self._history = None

    @property
    def history(self):
        if self._history is None:
            # The history module imports this one, so it is imported here at first use.
            from poe2_market_history import MarketHistoryStore
            self._history = MarketHistoryStore(self)
        return self._history

    def get_history(self, category, snapshot, *, online, refresh=False):
        """(history, loading) of the last 48 hours for the rows of a snapshot that this store holds."""
        return self.history.get(category, snapshot, online=online, refresh=refresh)

    def get_history_detail(self, category, league, ident, *, online):
        """(history, loading) of one item over two weeks."""
        return self.history.detail(category, league, ident, online=online)

    def search_entries(self, language, league):
        # A global search uses the league's already loaded quotes and the offline catalogue.
        with self.lock:
            options = market_league_options(self.league_catalogue)
            if league not in {option.id for option in options}:
                league = ""
            if not league and self.league_catalogue:
                active = market_active_league(self.league_catalogue)
                league = active.id if active else "Standard"
            snapshots = {}
            for category in MARKET_TYPES:
                state = self.states.get((category, league)) or self.states.get((category, ""))
                snapshot = state.snapshot if state else None
                if snapshot and (snapshot.league_id == league if league else
                                 market_active_league((MarketLeague(snapshot.league_id, snapshot.league),))):
                    snapshots[category] = snapshot
        snapshots.update({category: with_borrowed_rows(category, snapshots.get(category), snapshots)
                          for category in BORROWED_ROWS})
        for category in MARKET_TYPES:
            yield from market_search_entries(category, snapshots.get(category), language)

    def get(self, category, *, online, league="", current=False, refresh=False, unit=""):
        if category not in MARKET_TYPES and category not in UNIQUE_MARKET_TYPES:
            raise ValueError("Unknown market category")
        if league and not _name(league):
            raise ValueError("Invalid market league")
        key = (category, league)
        with self.lock:
            state = self.states.get(key)
            if current and league:
                default_key = (category, "")
                default = self.states.get(default_key)
                if state is None and default and default.snapshot and default.snapshot.league_id == league:
                    state = default
                    if default_key not in self.pending:
                        self.states[key] = state
                        self.checked[key] = self.checked.get(default_key, 0)
                        if default_key in self.manual_checked:
                            self.manual_checked[key] = self.manual_checked[default_key]
                if default_key in self.pending:
                    return MarketState(state.snapshot if state else None, "loading")
            now = time()
            last_manual = self.manual_checked.get(key)
            manual = refresh and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            if key not in self.pending and (manual or state is None
                    or online and _refresh_due(self.checked.get(key, 0), state.snapshot, now)):
                self.pending.add(key)
                if manual:
                    self.manual_checked[key] = now
                Thread(target=self._load, args=(category, league, online, current, manual),
                       name=f"market-{category}", daemon=True).start()
            if key in self.pending:
                state = MarketState(state.snapshot if state else None, "loading")
        snapshot = state.snapshot if state else None
        if category != "Currency" and snapshot:
            needs_rate = unit in EXTRA_MARKET_UNITS and snapshot.rate(unit) is None
            if needs_rate:
                currency = self.get("Currency", online=online, league=snapshot.league_id, refresh=refresh)
            else:
                with self.lock:
                    currency = self.states.get(("Currency", snapshot.league_id)) or self.states.get(("Currency", ""))
            if currency and currency.snapshot:
                state = replace(state, snapshot=_add_currency_rates(snapshot, currency.snapshot))
            if needs_rate and currency.status == "loading" and state.snapshot.rate(unit) is None:
                state = replace(state, status="loading")
        if category in BORROWED_ROWS and snapshot:
            source, belongs = BORROWED_ROWS[category]
            lender = self.get(source, online=online, league=snapshot.league_id, current=current, refresh=refresh)
            snapshot = _with_borrowed_rows(state.snapshot, lender.snapshot, belongs)
            state = replace(state, snapshot=snapshot, status="loading" if lender.status == "loading" else state.status)
        return state

    def get_leagues(self, *, online, refresh=False):
        with self.lock:
            now = time()
            last_manual = self.leagues_manual_checked
            manual = refresh and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            if not self.leagues_pending and (manual or self.leagues_checked is None or online
                    and _leagues_refresh_due(self.leagues_checked, self.league_catalogue, now)):
                self.leagues_pending = True
                if manual:
                    self.leagues_manual_checked = now
                Thread(target=self._load_leagues, args=(online, manual), name="market-leagues", daemon=True).start()
            return self.league_catalogue

    def _read(self, path, validate):
        try:
            with path.open("rb") as cached:
                raw = cached.read(MAX_BYTES + 1024)
            envelope = json.loads(raw)
            if not isinstance(envelope, dict):
                raise ContentError("Invalid market cache")
            checked = envelope.get("checked")
            payload = envelope.get("payload")
            snapshot = validate(payload) if payload is not None else None
            return checked if _number(checked) else 0, payload, snapshot, envelope.get("fallback") is True
        except (OSError, ValueError):
            return 0, None, None, False

    def _write(self, path, checked, payload, fallback):
        temporary = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"checked": checked, "payload": payload, "fallback": fallback}, stream,
                          ensure_ascii=False, separators=(",", ":"))
            replace_file(temporary, path)
        except OSError:
            if temporary:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _load_leagues(self, online, manual):
        path = self.directory / "leagues.json"
        checked, payload, catalogue, fallback = self._read(path, validate_leagues)
        answered = checked  # when the website last answered, as the file keeps it (see _load)
        with self.lock:
            if self.league_catalogue is not None and (catalogue is None or (self.leagues_checked or 0) > checked):
                catalogue, payload = self.league_catalogue, None
            checked = max(checked, self.leagues_checked or 0)
            self.league_catalogue = catalogue
        try:
            now = time()
            if online and (manual or _leagues_refresh_due(checked, catalogue, now)):
                checked = now
                reached = False
                try:
                    fresh = fetch("market-leagues", base=API_BASE)
                    reached = True
                    catalogue = validate_leagues(fresh)
                except (OSError, HTTPException, ValueError) as error:
                    fallback = True
                    self._failed(LEAGUE_LIST, error)
                else:
                    payload, fallback = fresh, False
                    with self.lock:
                        self.problems.pop(LEAGUE_LIST, None)
                if payload is not None or catalogue is None:
                    self._write(path, checked if reached else answered, payload, fallback)
        finally:
            with self.lock:
                self.leagues_checked = checked
                self.league_catalogue = catalogue
                self.leagues_pending = False

    def _load(self, category, league, online, current, manual):
        key = (category, league)
        legacy_path = self.directory / f"{category}.json"
        suffix = sha256(league.encode()).hexdigest() if league else ""
        path = self.directory / f"{category}-{suffix}.json" if league else legacy_path

        def validate(payload):
            return validate_snapshot(payload, expected_league=league, category=category)

        checked, payload, snapshot, fallback = self._read(path, validate)
        if league:
            legacy_checked, legacy_payload, legacy_snapshot, legacy_fallback = self._read(legacy_path, validate)
            if legacy_snapshot and (snapshot is None or legacy_snapshot.timestamp > snapshot.timestamp):
                checked = max(checked, legacy_checked)
                payload, snapshot, fallback = legacy_payload, legacy_snapshot, legacy_fallback
        # When the website last answered for these prices, as the file keeps it. A request that got no answer
        # (no connection, certificate, timeout, HTTP error) keeps this time in the file: a restart asks again at
        # once, only this run waits (EMPTY_RETRY_SECONDS). 2.0 kept the failed time, so a restart waited 5–6
        # minutes and kept showing "nicht verfügbar" (Sadred, 20.12.2026).
        answered = checked
        with self.lock:
            previous = self.states.get(key)
            checked = max(checked, self.checked.get(key, 0))
            if previous and previous.snapshot and (snapshot is None
                    or previous.snapshot.league_id == snapshot.league_id and previous.snapshot.timestamp > snapshot.timestamp):
                payload, snapshot, fallback = None, previous.snapshot, previous.status == "cached"
            elif previous and previous.snapshot and snapshot and previous.snapshot.league_id == snapshot.league_id and (
                    previous.snapshot.timestamp == snapshot.timestamp):
                snapshot = previous.snapshot
            self.states[key] = MarketState(snapshot, "loading")
        try:
            now = time()
            if online and (manual or _refresh_due(checked, snapshot, now)):
                checked = now
                reached = False
                try:
                    params = {"type": category}
                    if league and not current:
                        params["league"] = league
                    fresh = fetch("market?" + urlencode(params), base=API_BASE)
                    reached = True
                    validated = validate(fresh)
                    if snapshot and validated.league_id == snapshot.league_id:
                        if validated.timestamp < snapshot.timestamp or (snapshot.rows and not validated.rows):
                            raise ContentError("Market snapshot has no newer prices")
                    payload, snapshot, fallback = fresh, validated, False
                    with self.lock:
                        self.problems.pop(key, None)
                except (OSError, HTTPException, ValueError) as error:
                    fallback = True
                    self._failed(key, error)
                if payload is not None or snapshot is None:
                    self._write(path, checked if reached else answered, payload, fallback)
        finally:
            status = ("cached" if fallback else "ready") if snapshot is not None else "unavailable"
            with self.lock:
                self.states[key] = MarketState(snapshot, status, problem=self.problems.get(key, ()))
                self.checked[key] = checked
                self.pending.discard(key)

    def _failed(self, key, error):
        """Notes why a request failed, and logs it (overlay_fehler.txt) when the reason is new for these prices."""
        problem = fetch_problem(error)
        with self.lock:
            known = self.problems.get(key) == problem
            self.problems[key] = problem
        if not known:
            category, league = key
            # The ways to the website tried (poe2_website_connection.through_routes), e.g. "normal, nur IPv4".
            routes = getattr(error, "website_routes", ())
            MARKET_LOG.warning("Marktpreise %s (%s) nicht geladen: %s – %s: %s%s", category, league or "aktuelle Liga",
                               problem[0], type(error).__name__, error,
                               f" (versucht: {'; '.join(routes)})" if routes else "")
