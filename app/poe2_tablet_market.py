"""Tablet prices fresh every day (Fabi, 22.12.2026: the Atlas planner showed "Markt vom 18.12." four days on).

The market values in poe2_tablets.json ("market") are read by hand with tools/tafel_marktwerte.py and ship with the
Runbook, so they age with every day after a release. What the planner and the Farm card show of a strategy's tablets
are its tiers (poe2_farming_strategies.tablet_tiers: low with the required modifier, mid and high with the fewest
bonus modifiers besides that cost clearly more) and whether crafting comes cheaper (a plain tablet of the base). Those
few searches the Runbook now runs itself, once a day per league and only for the strategy one looks at: a background
worker sends the very queries the Trade button opens (budget_trade) through the item check's search, so its limits
and lock-outs hold for the whole Runbook, and keeps the median of the ten cheapest instant buyouts in Exalted Orbs
in the user data (CACHE_NAME), each value with its day and that day's Chaos rate. with_market() lays those values over
the shipped ones; the day shown is that of the oldest value in the prices shown (checked_day).

The player's own price checks go first: one search a minute (PAUSE), none while others search (OTHERS), and the end of
the reading at the first lock of GGG's (22.12.2026: five searches in four seconds left the next price check waiting).

tablets_today() is the one source of every tablet price the Runbook shows (Fabi, 22.12.2026: the HUD showed 16–34
Chaos while the planner showed 30): the planner, the Farm card and the Map Device all read it, and it reads the cache
again once the file changed. The league is the item check's (use_league, set by the planner and the Farm page).

No Tk here: the planner and the Farm page poll the day's Reading themselves; both get the same one.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from statistics import median

from poe2_farming_strategies import (BONUS_STEPS, UNIQUE_PREFIX, base_key, base_trade, bonus_fits, budget_key,
                                     budget_trade, budget_values, tablet_mods)
from poe2_files import replace_file

CACHE_NAME = "tafel_marktwerte.json"
CHEAPEST = 10
REASON = "Tafel-Preise des Tages"
# Set (tests/__init__.py does): no reading of GGG's trade in the background, the stored prices stay.
NO_TRADE = "BUILDSCHMIEDE_NO_TRADE"
RETRY_SECONDS = 1800  # a refused or offline reading waits this long before the next try of the day
# One search a minute: at three a minute GGG locked this computer after nine minutes (20.12.2026), at one a minute it
# never did in hours, and beside it the player still has four price checks a minute.
PAUSE = 60
OTHERS = 2  # so many searches of the player's within a PAUSE: the reading waits another one
WAITS = 30  # as often at most, then it stops for now
KEEP_DAYS = 30  # older values of the cache go
_RUNNING = {}  # (league, day) -> the Reading the worker runs right now
_TRIED = {}  # (league, day) -> when the last reading failed or stopped early
_TODAY = {}  # (cache path, league) -> (the file's mtime, the tablets' data with its prices)
_LEAGUE = {"name": ""}
_LOCK = threading.Lock()


class Reading:
    """The day's reading of a league: every view that asks while it runs gets this one and polls done()."""

    def __init__(self):
        self.event = threading.Event()
        self.cache = None

    def done(self):
        return self.event.is_set()

    def wait(self, timeout=None):
        """The new cache (None: nothing new) once the reading is done, else None after the timeout."""
        self.event.wait(timeout)
        return self.cache

    def finish(self, cache):
        self.cache = cache
        self.event.set()


def cache_path(directory=None):
    if directory is None:
        from poe2_overlay_base import DATA_DIR
        directory = DATA_DIR
    return Path(directory) / CACHE_NAME


def load_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("leagues"), dict) else {}


def _league_part(cache, league):
    part = (cache or {}).get("leagues", {}).get(league)
    return part if isinstance(part, dict) and isinstance(part.get("values"), dict) else None


def _day(value):
    """A stored day as YYYY-MM-DD, "" for anything else."""
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def _price(value):
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def _readable(value):
    """Whether a stored summary is one (summary()): the file can be damaged or edited by hand."""
    return (isinstance(value, dict) and all(_price(value[key]) for key in ("floor", "median") if key in value) and
            isinstance(value.get("cheapest", []), list) and all(map(_price, value.get("cheapest", []))))


def _stored(part):
    """{key: summary} of a league's part of the cache, each with its "day" and "chaos" (Exalted Orbs per Chaos Orb
    that day); those of a cache from before each value kept them are of the part's day."""
    return {key: {"chaos": part.get("chaos"), **value, "day": _day(value.get("day")) or _day(part.get("checked"))}
            for key, value in part["values"].items() if _readable(value)}


def _at_rate(value, now, then):
    """A summary at today's rate: tablets are priced in Chaos Orbs, so a value read while a Chaos Orb was worth 11
    Exalted Orbs is worth that many Chaos Orbs still when it is worth 30."""
    if not (_price(now) and _price(then)) or now == then:
        return value
    factor = now / then
    return {**value, **{key: round(value[key] * factor, 2) for key in ("floor", "median") if key in value},
            **({"cheapest": [round(price * factor, 2) for price in value["cheapest"]]} if "cheapest" in value else {})}


def with_market(tablets, cache, league):
    """The tablets' data with the league's prices of the cache over the shipped budgets: a copy where the cache has
    some, else the shipped data itself. A value older than the shipped ones (a newer Runbook brought them) stays
    aside; each keeps its day, and all are read at the newest rate."""
    part = _league_part(cache, league)
    shipped = tablets.get("market", {})
    budgets = shipped.get("budgets", {})
    values = budgets.get("values", {})
    # Another league's shipped prices are no newer reading of this one.
    newest = _day(budgets.get("checked")) if budgets.get("league") == league else ""
    found = {key: value for key, value in (_stored(part) if part else {}).items()
             if "refused" not in value and (value["day"] >= newest or key not in values)}
    if not found:
        return tablets
    then = shipped.get("chaos")
    now = part.get("chaos") if _price(part.get("chaos")) and _day(part.get("checked")) >= newest else then
    market = {**shipped, "chaos": now}
    for kind in ("base", "mods"):
        if kind in shipped:
            market[kind] = {key: _at_rate(value, now, then) for key, value in shipped[kind].items()}
    market["budgets"] = {**budgets, "values": {
        **{key: _at_rate(value, now, then) for key, value in values.items()},
        **{key: _at_rate(value, now, value["chaos"]) for key, value in found.items()}}}
    return {**tablets, "market": market}


def today_tablets(league, path=None):
    """The shipped tablets' data with the league's prices of the cache over them (with_market), kept until the file
    changes. Tests (NO_TRADE) read the shipped prices unless they name a cache file."""
    from poe2_tablets import load_tablets
    if path is None and os.environ.get(NO_TRADE) == "1":
        return load_tablets()
    path = Path(path or cache_path())
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        stamp = None
    key = (str(path), league)
    with _LOCK:
        found = _TODAY.get(key)
    if found is not None and found[0] == stamp:
        return found[1]
    data = with_market(load_tablets(), load_cache(path) if stamp is not None else {}, league)
    with _LOCK:
        _TODAY[key] = (stamp, data)
    return data


def use_league(league):
    """The league whose prices tablets_today() gives without one: the item check's (poe2_device_strip.trade_league)."""
    if isinstance(league, str) and league:
        _LEAGUE["name"] = league


def tablets_today(league=None, path=None):
    """The tablets' data with the prices of today: the one source of every tablet price the Runbook shows. In SSF
    mode there are none (Fabi, 23.12.2026: "Mind. im SSF Modus müssen wir daran denken")."""
    from poe2_item_actions import trade_closed
    if trade_closed():
        from poe2_tablets import without_prices
        return without_prices()
    if path is None and os.environ.get(NO_TRADE) == "1":
        from poe2_tablets import load_tablets
        return load_tablets()
    if not league:
        league = _LEAGUE["name"]
    if not league:
        from poe2_item_actions import OFFLINE_TRADE_LEAGUES
        league = OFFLINE_TRADE_LEAGUES[0]
    return today_tablets(league, path)


def jobs(entries, tablets):
    """(key, query) of every normal tablet slot of the strategies, each once: the required modifier with at least 0
    to 3 bonus modifiers, as many as fit on it (BONUS_STEPS, bonus_fits; tablet_tiers picks from them), and a plain tablet
    of its base (whether crafting comes cheaper, craft_offer)."""
    found = {}
    for entry in entries:
        part = entry["pillars"].get("tablets", {})
        for index, (base, _count, _mods, _extra) in enumerate(tablet_mods(part)):
            if base.startswith(UNIQUE_PREFIX):
                continue
            for bonus in BONUS_STEPS:
                if (bonus_fits(part, index, bonus, tablets)
                        and (body := budget_trade(part, index, bonus, tablets)) is not None):
                    found.setdefault(budget_key(part, index, bonus), body)
            if (body := base_trade(base, tablets)) is not None:
                found.setdefault(base_key(base), body)
    return list(found.items())


def due(entries, tablets, cache, league, today=None):
    """The jobs whose value the cache does not hold from today for the league; a value read before the cheapest
    listings were kept (a median alone) is read again."""
    today = (today or date.today()).isoformat()
    part = _league_part(cache, league)
    fresh = {key: value for key, value in (_stored(part) if part else {}).items() if value["day"] == today}
    return [(key, body) for key, body in jobs(entries, tablets)
            if key not in fresh or "median" in fresh[key] and "cheapest" not in fresh[key]]


def checked_day(tablets, part):
    """The day the prices shown of a Tablets pillar were read (YYYY-MM-DD, else ""): the oldest of them, as a sum is
    only as fresh as its oldest part; a slot no search was read for shows the modifiers' market values."""
    market = (tablets or {}).get("market", {})
    shipped = _day(market.get("budgets", {}).get("checked"))
    days = []
    for index, (base, _count, _mods, _extra) in enumerate(tablet_mods(part)):
        if base.startswith(UNIQUE_PREFIX):
            continue
        found = budget_values(part, index, tablets or {})
        days += [_day(value.get("day")) or shipped for value in found.values() if isinstance(value, dict)]
        if not found:
            days.append(_day(market.get("checked")))
    return min(filter(None, days), default="")


def summary(prices, rates):
    """{"count", "floor", "median", "cheapest"} in Exalted Orbs of the cheapest offers [(amount, currency)]: floor
    and median as tools/tafel_marktwerte.py writes them, cheapest every value from the cheapest on (what buying a few
    such tablets costs, poe2_farming_strategies.tier_value); without a value only the count (a budget nobody sells:
    it is not searched again that day)."""
    unit = rates.get("Exalted Orb")
    values = sorted(amount * rates[currency] / unit for amount, currency in prices
                    if unit and amount and currency in rates)
    if not values:
        return {"count": len(prices)}
    return {"count": len(prices), "floor": round(values[0], 2), "median": round(median(values), 2),
            "cheapest": [round(value, 2) for value in values]}


def _searches(seconds):
    """How many searches the Runbook sent in the last seconds, the player's price checks among them."""
    from poe2_item_actions import TRADE_SEARCH_LIMIT
    return TRADE_SEARCH_LIMIT.sent(seconds)


def _locked():
    """Whether GGG itself locked this computer's searches or fetches, not only the Runbook's own share."""
    from poe2_item_actions import trade_limit_state
    state = trade_limit_state()
    return bool(state and state.cause and state.cause[0] in ("retry", "restricted"))


def read(league, work, rates, keep, fetch=None, sleep=time.sleep, searches=_searches, locked=_locked):
    """Reads the jobs, one search and one page each and a PAUSE between them, and hands every summary to keep(key,
    summary) at once; True when all of them were read. While the player searches it waits, a short wait of the
    limits it sits out; it stops at a lock of GGG's, a longer wait, offline or when keep() cannot store. A search GGG
    does not take ("query") is marked "refused" for the day, the others go on."""
    if fetch is None:
        from poe2_item_actions import fetch_trade_offers

        def fetch(body):
            page = fetch_trade_offers(league, body, reason=REASON)
            return [(offer.amount, offer.currency) for offer in page.offers[:CHEAPEST]]
    waits = 0
    for number, (key, body) in enumerate(work):
        if number:
            sleep(PAUSE)
        while True:
            if waits > WAITS:
                return False
            if searches(PAUSE) >= OTHERS:
                waits += 1
                sleep(PAUSE)
                continue
            try:
                found = summary(fetch(body), rates)
            except Exception as error:  # noqa: BLE001 - busy, offline or a lock-out: what was read so far stays
                code, wait = getattr(error, "code", ""), getattr(error, "retry_after", None)
                if code == "query":
                    found = {"count": 0, "refused": True}
                elif code == "busy" and wait and wait <= PAUSE and not locked():
                    waits += 1
                    sleep(wait)
                    continue
                else:
                    return False
            break
        keep(key, found)
    return True


def store(path, league, values, rates, today=None):
    """Adds the values to the cache under the league, each with today's day and rate; the older ones stay until they
    are read again or KEEP_DAYS old. OSError where the file cannot be written."""
    today = today or date.today()
    cache = load_cache(path) or {"leagues": {}}
    part = _league_part(cache, league)
    chaos, unit = rates.get("Chaos Orb"), rates.get("Exalted Orb")
    rate = round(chaos / unit, 3) if chaos and unit else None
    oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
    kept = {key: value for key, value in (_stored(part) if part else {}).items() if value["day"] >= oldest}
    kept.update({key: {**value, "day": today.isoformat(), "chaos": rate} for key, value in values.items()})
    cache.setdefault("leagues", {})[league] = {
        "checked": today.isoformat(), "values": kept, "chaos": rate,
        "method": f"je Budget die {CHEAPEST} billigsten Sofortkauf-Tafeln (Trade-API) in Exalted: Median und die "
                  "billigsten einzeln, je Wert Tag und Chaos-Kurs"}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    replace_file(fresh, path)
    return cache


def currency_rates(market, league, wait=60):
    """The league's exchange rates from the Runbook's market store (poe.ninja through the website), waiting for it to
    load; {} without them."""
    from poe2_market import market_exchange_rates
    if market is None:
        return {}
    for _ in range(wait):
        try:
            state = market.get("Currency", online=True, league=league)
        except ValueError:
            return {}
        if state.status != "loading":
            return market_exchange_rates(state.snapshot, league) if state.snapshot else {}
        time.sleep(1)
    return {}


def refresh(entries, tablets, league, market, path, today=None):
    """Starts the day's reading in the background unless it failed or stopped early a short while ago or nothing is
    due; returns its Reading, the running one where it runs already (the planner and the Farm page both show the new
    prices), else None."""
    from poe2_item_actions import trade_closed
    if os.environ.get(NO_TRADE) == "1" or trade_closed():
        return None
    day = (today or date.today()).isoformat()
    with _LOCK:
        if (league, day) in _RUNNING:
            return _RUNNING[(league, day)]
        if time.monotonic() - _TRIED.get((league, day), -RETRY_SECONDS) < RETRY_SECONDS:
            return None
    work = due(entries, tablets, load_cache(path), league, today)
    if not work:
        return None
    with _LOCK:
        if (league, day) in _RUNNING:
            return _RUNNING[(league, day)]
        reading = _RUNNING[(league, day)] = Reading()

    def run():
        cache, complete = None, False
        try:
            rates = currency_rates(market, league)

            def keep(key, value):
                nonlocal cache
                cache = store(path, league, {key: value}, rates, today)
            complete = "Exalted Orb" in rates and read(league, work, rates, keep)
        except Exception:  # noqa: BLE001 - the prices read so far stay, a file nobody can write ends the reading
            complete = False
        finally:
            with _LOCK:
                _RUNNING.pop((league, day), None)
                # Refused, offline or stopped by the trade limits: the next try of the day waits a while.
                if not complete:
                    _TRIED[(league, day)] = time.monotonic()
            reading.finish(cache)

    threading.Thread(target=run, name="tablet-market", daemon=True).start()
    return reading
