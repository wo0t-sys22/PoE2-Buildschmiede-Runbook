"""Price history of the market, read from Buildschmiede's market-history endpoint.

The website stores the current league's market prices from poe.ninja every hour and keeps them for two weeks
(Doku/SCHNITTSTELLE_WEBSITE.md, "Preisverlauf"). The Runbook reads the history only from the website and never
asks poe.ninja itself. One request per category brings the last 48 hours of all items for the small graphs in the
price list; the detail window asks for one item over two weeks.
"""

from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
from threading import Lock, Thread
from time import time
from urllib.parse import urlencode

from poe2_market import (API_BASE, MARKET_TYPES, MARKET_UNITS, MarketPricePoint, _name, _number, _timestamp,
                         format_price)
from poe2_website_content import ContentError, fetch


HOUR = 3600
ROW_HOURS = 48
DETAIL_HOURS = 336
# Ranges of the detail window in hours, with their German and English labels.
HISTORY_RANGES = (
    (1, "1h", "1h"), (12, "12h", "12h"), (24, "24h", "24h"), (48, "48h", "48h"), (72, "72h", "72h"),
    (168, "1 Woche", "1 week"), (336, "2 Wochen", "2 weeks"),
)
# A price stand before a range starts its line at the left edge if it is at most this old (the website's lead-in).
LEAD_IN = 3 * HOUR
# The website records each new poe.ninja answer within a quarter hour; asking more often brings nothing new.
REFRESH_SECONDS = 15 * 60
# Without a newer market snapshot the history is asked again after an hour at the latest.
STALE_SECONDS = HOUR
MANUAL_RETRY_SECONDS = 15
MAX_STANDS = 2000
MAX_ITEMS = 3000
# Markets that list items of another one (poe2_market.BORROWED_ROWS): the Abyss market the Abyss Omens of the Omen
# market, the Verisium market the fluxes of the Expedition market, the Expedition market the Sagas of the Omen market.
EXTRA_SOURCES = {"Abyss": ("Ritual",), "Verisium": ("Expedition",), "Expedition": ("Ritual",)}


@dataclass(frozen=True, eq=False)
class MarketHistory:
    """Price stands of one category and league by item ID. Equal only to itself: a new answer is a new object."""

    league_id: str
    category: str
    hours: int
    items: dict
    newest: int = 0
    sources: dict = None

    def points(self, ident):
        return self.items.get(ident, ())

    def source(self, ident):
        """The market category whose history holds the item."""
        return (self.sources or {}).get(ident, self.category)


def validate_history(data, *, league, category, ident=""):
    if not isinstance(data, dict):
        raise ContentError("Invalid market history")
    if data.get("available") is not True:
        # The website records only the current league: the others have no history, which is no error.
        return MarketHistory(league, category, 0, {})
    if data.get("leagueId") != league or data.get("type") != category:
        raise ContentError("Wrong league or category in market history")
    hours, samples, items = data.get("hours"), data.get("samples"), data.get("items")
    if (type(hours) is not int or not 1 <= hours <= DETAIL_HOURS or not isinstance(samples, list)
            or len(samples) > MAX_STANDS or not isinstance(items, dict) or len(items) > MAX_ITEMS):
        raise ContentError("Invalid market history")
    stands = []
    previous = 0
    for sample in samples:
        stand = None
        if isinstance(sample, dict):
            moment, unit, rates = sample.get("time"), sample.get("unit"), sample.get("rates")
            if _timestamp(moment) and moment > previous and unit in MARKET_UNITS and isinstance(rates, dict):
                previous = moment
                stand = moment, unit, tuple((name, rates[name]) for name in MARKET_UNITS
                                            if _number(rates.get(name), 1e-12))
        # Unusable stands keep their place, so that the values of the items stay aligned with them.
        stands.append(stand)
    result = {}
    for key, values in items.items():
        if ident and key.casefold() != ident.casefold():
            continue
        if not _name(key) or not isinstance(values, list) or len(values) != len(samples):
            continue
        points = tuple(MarketPricePoint(stand[0], value, stand[1], stand[2])
                       for stand, value in zip(stands, values)
                       if stand is not None and _number(value, 1e-12))
        if points:
            result[ident or key] = points
    newest = max((stand[0] for stand in stands if stand is not None), default=0)
    return MarketHistory(league, category, hours, result, newest)


def history_series(points, unit, start=None, end=None):
    """(time, price in unit) of the stands from start to end. A stand shortly before start becomes the price at
    start, so that a range's line begins at its left edge."""
    values = [(point.timestamp, quote) for point in points if (quote := point.quote(unit)) is not None]
    if start is None:
        return tuple(values)
    inside = [(moment, value) for moment, value in values if start <= moment <= end]
    before = [(moment, value) for moment, value in values if moment < start]
    if before and start - before[-1][0] <= LEAD_IN and (not inside or inside[0][0] > start):
        moment, value = before[-1]
        if inside:
            later, target = inside[0]
            value += (target - value) * (start - moment) / (later - moment)
        inside.insert(0, (start, value))
    return tuple(inside)


@dataclass(frozen=True)
class SeriesStats:
    first: float
    last: float
    low: tuple
    high: tuple
    change: float
    percent: float | None


def series_stats(series):
    if len(series) < 2:
        return None
    first, last = series[0][1], series[-1][1]
    low = min(series, key=lambda point: point[1])
    high = max(series, key=lambda point: point[1])
    return SeriesStats(first, last, low, high, last - first, (last / first - 1) * 100 if first > 0 else None)


def trend_direction(stats, tolerance=.5):
    """1 rising, -1 falling, 0 for changes within the tolerance in percent."""
    if stats is None or stats.percent is None or abs(stats.percent) < tolerance:
        return 0
    return 1 if stats.percent > 0 else -1


def format_change(stats, unit, language="de"):
    """The change of a history in `unit` as the price list writes prices (poe2_market.format_price, Fabi 20.12.2026:
    no more "0,569"): "+48 (+13,6 %)". A change below the currency's smallest step says only its percentage:
    "−9,9 %" rather than "−<1 (−9,9 %)"."""
    if stats is None:
        return ""
    sign = "+" if stats.change > 0 else "−" if stats.change < 0 else "±"
    amount = format_price(abs(stats.change), language, unit)
    if stats.percent is None:
        return f"{sign}{amount}"
    percent = f"{sign}{abs(stats.percent):.1f} %".replace(".", ",")
    return percent if amount.startswith("<") else f"{sign}{amount} ({percent})"


class MarketHistoryStore:
    """Fetches and keeps the histories for a MarketStore, whose cache folder and price states it shares."""

    def __init__(self, market):
        self.market = market
        self.lock = Lock()
        self.batches = {}
        self.details = {}
        self.checked = {}
        self.manual_checked = {}
        self.pending = set()

    def _path(self, category, league):
        return self.market.directory / f"{category}-{sha256(league.encode()).hexdigest()}-history{ROW_HOURS}.json"

    def _holds(self, category, league):
        """Only leagues whose prices the market store holds get a history; this keeps tests and previews offline."""
        with self.market.lock:
            return any(name == category and state.snapshot is not None and state.snapshot.league_id == league
                       for (name, _), state in self.market.states.items())

    def get(self, category, snapshot, *, online, refresh=False):
        """(history, loading) for the rows of a market snapshot: the last 48 hours of every item."""
        if category not in MARKET_TYPES or snapshot is None or not _name(snapshot.league_id):
            return None, False
        league = snapshot.league_id
        if not self._holds(category, league):
            return None, False
        histories = []
        loading = False
        for source in (category, *EXTRA_SOURCES.get(category, ())):
            history, busy = self._batch(source, league, snapshot.timestamp, online, refresh)
            histories.append(history)
            loading |= busy
        main = histories[0]
        if main is None or len(histories) == 1:
            return main, loading
        return self._merged(main, histories[1:]), loading

    def _merged(self, main, extras):
        # One merged history for each market: a search asks for several in turn.
        key, cache = (main, *extras), self.__dict__.setdefault("_merge_cache", {})
        cached = cache.get((main.category, main.league_id))
        if cached is not None and cached[0] == key:
            return cached[1]
        items, sources = dict(main.items), {}
        for extra in extras:
            if extra is None:
                continue
            for ident, points in extra.items.items():
                if ident not in items:
                    items[ident] = points
                    sources[ident] = extra.category
        merged = MarketHistory(main.league_id, main.category, main.hours, items,
                               max([main.newest, *(extra.newest for extra in extras if extra is not None)]), sources)
        cache[main.category, main.league_id] = key, merged
        return merged

    def _batch(self, category, league, market_time, online, refresh):
        key = (category, league)
        with self.lock:
            history = self.batches.get(key)
            now = time()
            last_manual = self.manual_checked.get(key)
            manual = refresh and online and (last_manual is None or not 0 <= now - last_manual < MANUAL_RETRY_SECONDS)
            checked = self.checked.get(key)
            due = online and checked is not None and not 0 <= now - checked < REFRESH_SECONDS and (
                history is None or market_time > history.newest or not 0 <= now - checked < STALE_SECONDS)
            if key not in self.pending and (checked is None or manual or due):
                self.pending.add(key)
                if manual:
                    self.manual_checked[key] = now
                Thread(target=self._load_batch, args=(category, league, online, checked is None, manual),
                       name=f"market-history-{category}", daemon=True).start()
            return history, key in self.pending

    def _load_batch(self, category, league, online, first, manual):
        key = (category, league)
        path = self._path(category, league)

        def validate(payload):
            return validate_history(payload, league=league, category=category)

        try:
            checked, history = 0, None
            if first:
                checked, payload, history, _ = self.market._read(path, validate)
                if history is not None:
                    with self.lock:
                        self.batches.setdefault(key, history)
            now = time()
            if online and (manual or not first or not 0 <= now - checked < REFRESH_SECONDS):
                checked = now
                try:
                    payload = fetch("market-history?" + urlencode({"type": category, "league": league,
                                                                   "hours": ROW_HOURS}), base=API_BASE)
                    history = validate(payload)
                except (OSError, HTTPException, ValueError):
                    pass
                else:
                    self.market._write(path, checked, payload, False)
                    with self.lock:
                        known = self.batches.get(key)
                        # An unchanged answer keeps the known object, so the price list is not drawn again.
                        if known is None or (known.newest, known.items) != (history.newest, history.items):
                            self.batches[key] = history
        finally:
            with self.lock:
                # 0 if the website was not asked yet: the next call while online asks at once.
                self.checked[key] = checked
                self.pending.discard(key)

    def detail(self, category, league, ident, *, online):
        """(history, loading) of one item over two weeks for the detail window."""
        if category not in MARKET_TYPES or not _name(league) or not _name(ident):
            return None, False
        key = (category, league, ident)
        with self.lock:
            history = self.details.get(key)
            now = time()
            checked = self.checked.get(key)
            batch = self.batches.get((category, league))
            due = checked is None or not 0 <= now - checked < REFRESH_SECONDS and (
                history is None or batch is not None and batch.newest > history.newest
                or not 0 <= now - checked < STALE_SECONDS)
            if online and due and key not in self.pending:
                self.pending.add(key)
                Thread(target=self._load_detail, args=key, name=f"market-history-{category}", daemon=True).start()
            return history, key in self.pending

    def _load_detail(self, category, league, ident):
        key = (category, league, ident)
        history = None
        try:
            payload = fetch("market-history?" + urlencode({"type": category, "league": league, "id": ident,
                                                           "hours": DETAIL_HOURS}), base=API_BASE)
            history = validate_history(payload, league=league, category=category, ident=ident)
        except (OSError, HTTPException, ValueError):
            pass
        finally:
            with self.lock:
                if history is not None:
                    self.details[key] = history
                self.checked[key] = time()
                self.pending.discard(key)
