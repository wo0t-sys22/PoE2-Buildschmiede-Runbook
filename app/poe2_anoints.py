"""Which three liquid emotions put which notable on an amulet, and what one's own emotions are enough for (Fabi,
24.12.2026: "auswählen, was man anointen möchte, und dann steht da das Rezept … und auch umgekehrt").

The recipes come from the game's tables (tools/import_client_anoints.py), the notables' names and effects from the
passive catalogue. No window here: poe2_anoint_window draws it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

from poe2_overlay_lookup import search_text

STOCK_PREF = "own_emotions"  # {emotion id: count}, from the Delirium tab or by hand
REFORGE_PREF = "reforge_emotions"  # whether three of an emotion count as the next better one
REFORGED = 3
DELIRIUM_TAB = "delirium"
MOST = 9999
WORDS = {"Divine Orb": "Div", "Chaos Orb": "Chaos", "Exalted Orb": "Ex"}


@dataclass(frozen=True)
class Emotion:
    id: str  # as the stash layouts name its slot, "DistilledEmotion1"
    name: str
    de: str

    def label(self, language):
        return self.de if language == "de" else self.name


@dataclass(frozen=True)
class Anoint:
    node: str
    name: str
    de: str
    stats: tuple
    stats_de: tuple
    icon: str
    recipe: tuple  # three places in emotions(), in the order they go in
    only: bool  # stands on no passive tree: an amulet is the one way to it
    words: str  # what the search looks through
    title: str  # its names alone, which come first

    def label(self, language):
        return self.de if language == "de" else self.name

    def lines(self, language):
        return self.stats_de if language == "de" else self.stats


@lru_cache(maxsize=1)
def _data():
    return json.loads(Path(__file__).with_name("poe2_anoints.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def emotions():
    return tuple(Emotion(**row) for row in _data()["emotions"])


@lru_cache(maxsize=1)
def anoints():
    from poe2_term_tooltip import catalogue, tooltip_art_ref

    nodes, found = catalogue()["nodes"], []
    for node, recipe in _data()["recipes"].items():
        row = nodes.get(node)
        if row is None:  # a tree of another patch than the recipes
            continue
        name, stats = row["name"], tuple(row.get("stats") or ())
        german, stats_de = row.get("de") or name, tuple(row.get("statsDe") or stats)
        title = search_text(f"{name} {german} {' '.join(row.get('aliases') or ())}")
        found.append(Anoint(node, name, german, stats, stats_de, tooltip_art_ref(row, node_id=node), tuple(recipe),
                            bool(row.get("anointOnly")), f"{title} {search_text(' '.join((*stats, *stats_de)))}", title))
    return tuple(found)


def matches(query, rows=None):
    """The anoints whose names or effects hold every word; one named so comes before one that only does so."""
    rows, words = anoints() if rows is None else rows, search_text(query or "").split()
    found = [row for row in rows if all(word in row.words for word in words)]
    return sorted(found, key=lambda row: not all(word in row.title for word in words)) if words else found


@lru_cache(maxsize=1)
def _lower():
    """{emotion: the one three of which become it at the bench}, places in emotions(), the best first"""
    return {better: lower for lower, better in reversed(_data()["reforged"])}


@dataclass(frozen=True)
class Supply:
    """What a stock gives for a recipe, by places in emotions()."""
    missing: dict  # how many it lacks
    made: dict  # how many of an emotion must be reforged from three times as many of the next lower one, lowest first


def supply(recipe, stock, reforge=False):
    """One's own emotions go first; what they lack is reforged from the next lower one, down the whole row. An emotion
    that cannot be had that way either is missing, and nothing is reforged for it."""
    names, need = emotions(), Counter(recipe)
    have = {place: stock.get(emotion.id, 0) for place, emotion in enumerate(names)}
    lacking = {place: count - have[place] for place, count in need.items() if have[place] < count}
    if not lacking or not reforge:
        return Supply(lacking, {})
    left = {place: have[place] - min(have[place], need[place]) for place in have}
    missing, made = {}, {}

    def reforged(place):
        """One more of an emotion from the lower ones: {place: how many were made} and what is left, None without it."""
        lower = _lower().get(place)
        if lower is None:
            return False
        for _ in range(REFORGED):
            if left[lower]:
                left[lower] -= 1
            elif not reforged(lower):
                return False
        made[place] = made.get(place, 0) + 1
        return True

    for place in sorted(lacking):
        for _ in range(lacking[place]):
            before = dict(left), dict(made)
            if not reforged(place):
                left.clear(), left.update(before[0])
                made.clear(), made.update(before[1])
                missing[place] = missing.get(place, 0) + 1
    return Supply(missing, dict(sorted(made.items())))


def missing(recipe, stock, reforge=False):
    """{place in emotions(): how many the stock lacks for the recipe}"""
    return supply(recipe, stock, reforge).missing


def possible(stock, reforge=False):
    return [row for row in anoints() if not missing(row.recipe, stock, reforge)]


def own_stock(prefs):
    """What the player owns, as last read or set by hand."""
    saved = (prefs or {}).get(STOCK_PREF)
    known = {emotion.id for emotion in emotions()}
    return {ident: count for ident, count in (saved if isinstance(saved, dict) else {}).items()
            if ident in known and type(count) is int and 0 < count <= MOST}


def stock_of(reading, before=None):
    """The emotions in a read Delirium tab, None for another tab. A slot whose number could not be read or that
    something covered keeps the number known before; at least one lies where digits showed."""
    if reading.placement.tab.key != DELIRIUM_TAB:
        return None
    before, known = before or {}, {emotion.id for emotion in emotions()}
    stock = {stack.slot.id: min(MOST, stack.count) for stack in reading.stacks if stack.slot.id in known and stack.count}
    for stack in reading.unsure:
        if stack.slot.id in known:
            stock[stack.slot.id] = before.get(stack.slot.id) or 1
    for slot in reading.covered:
        if slot.id in known and before.get(slot.id):
            stock[slot.id] = before[slot.id]
    return stock


class Prices:
    """What the emotions cost, in Divine Orbs to add them up, from the market's Delirium prices."""

    def __init__(self, snapshot=None):
        from poe2_market import market_item_key, market_quote

        self.each, self.rates = {}, {}
        for place, emotion in enumerate(emotions()):
            quote = market_quote(snapshot, *market_item_key(emotion.name)) if snapshot is not None else None
            values = dict(quote.values) if quote else {}
            if values.get("Divine Orb"):
                self.each[place] = values["Divine Orb"]
                # What one orb of each kind is worth in Divine Orbs.
                self.rates = self.rates or {unit: values["Divine Orb"] / value for unit, value in values.items()
                                            if value and unit in ("Divine Orb", "Exalted Orb", "Chaos Orb")}

    def __bool__(self):
        return bool(self.each)

    def of(self, recipe):
        """What the recipe costs in Divine Orbs, None where the market lacks one of its emotions."""
        return sum(self.each[place] for place in recipe) if all(place in self.each for place in recipe) else None

    def text(self, divines, language):
        """"12 Chaos", as every price of the Runbook reads (poe2_price_summary.shown_price): the drawing puts the
        currency's picture for its word (poe2_money)."""
        from poe2_price_summary import price_text, shown_price

        value, unit = shown_price(divines, "Divine Orb", self.rates)
        return f"{price_text(value, language, unit)} {WORDS[unit]}"
