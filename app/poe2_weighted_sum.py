"""Weighted Sum for the price check: which listing has the best modifiers, whatever it costs.

Steve's way on GGG's Trade site (Fabi, 27.12.2026): every modifier counts 100 divided by its best roll, so a perfect one
is worth 100 points and resistances stand in for each other. GGG answers a weighted search only to a player who is
logged in ("Query is too complex. Logging in will increase this limit."), so the Runbook opens it on the Trade site and scores
the listings it has loaded itself. That search is the Item-Finder's (poe2_item_finder_own), here are the points.
"""

from dataclasses import dataclass
from decimal import Decimal

from poe2_item_actions import (PSEUDO_TOTALS, _affix_index, _affix_template, _pseudo_line, _roll_bounds, less_is_better,
                               market_defence_filters, market_pseudo_totals, market_summed_filter, market_trade_bounds,
                               market_trade_filters, market_twins, market_weapon_filters, trade_item)

PERFECT = 100
# The best single modifier each total is measured by: all elemental resistances count as one, so any of them will do.
TOTAL_MODIFIERS = {
    "pseudo.pseudo_total_elemental_resistance": ("#% to fire resistance", "#% to cold resistance",
                                                 "#% to lightning resistance"),
    "pseudo.pseudo_total_resistance": ("#% to fire resistance", "#% to cold resistance", "#% to lightning resistance"),
    "pseudo.pseudo_total_fire_resistance": ("#% to fire resistance",),
    "pseudo.pseudo_total_cold_resistance": ("#% to cold resistance",),
    "pseudo.pseudo_total_lightning_resistance": ("#% to lightning resistance",),
    "pseudo.pseudo_total_chaos_resistance": ("#% to chaos resistance",),
    "pseudo.pseudo_total_life": ("# to maximum life",),
    "pseudo.pseudo_total_mana": ("# to maximum mana",),
    "pseudo.pseudo_total_attributes": ("# to strength", "# to dexterity", "# to intelligence"),
    "pseudo.pseudo_total_strength": ("# to strength",),
    "pseudo.pseudo_total_dexterity": ("# to dexterity",),
    "pseudo.pseudo_total_intelligence": ("# to intelligence",),
}
@dataclass(frozen=True)
class Weight:
    """One counted row: the filter id GGG sums it by, the row's own id, its weight per point, the item's own value."""
    id: str
    row: str
    weight: float
    own: Decimal
    # DPS and defences: GGG's weighted sum cannot count them, only the Runbook.
    here_only: bool = False
    # The same stat as the other kind, where "Pseudo" finds either (market_twins).
    twin: str = ""


def _best_roll(base, templates):
    """The highest roll (the mean of a line with two numbers) of the ordinary modifiers of the base with that text."""
    index = _affix_index(base) if base else {}
    best = [sum(high for _, high in bounds) / len(bounds) for template in templates
            for _, ordinary, _, _, bounds in index.get(template, ()) if ordinary and bounds]
    return max(best, default=None)


def _value(row):
    value = market_trade_bounds(row, 0)[0]
    return None if value is None else Decimal(str(value))


def _filter_id(row):
    return market_summed_filter(row) or row.id


def item_weights(item, selected, extra=(), across=False):
    """The checked rows a sum can count, best roll = 100 points. A row without a number, one that is better the lower it
    is and one of several possible stats stay out; they are asked for as they are. extra: rows of modifiers the player
    added, which the item itself need not have. across: listings with the other kind of a line count, too."""
    selected, found = set(selected), {}
    chosen = [total for total in market_pseudo_totals(item) if total.row.id in selected]
    # A line or a smaller total beside the total that holds it would count twice.
    totals = [total for total in chosen if not any(total.parts < other.parts for other in chosen)]
    inside = {ident for total in totals for ident in total.covers}
    equipment = [*market_weapon_filters(item), *market_defence_filters(item)]
    for row in (*(total.row for total in totals), *(row for row in market_trade_filters(item) if row.id not in inside),
                *equipment, *extra):
        if row.id not in selected or "|" in row.id or row.alternatives or row.well or less_is_better(row):
            continue
        value = 0 if row in extra else _value(row)
        if value is None or value <= 0 and row not in extra:
            continue
        ident = _filter_id(row)
        if ident in found:
            # A fractured line beside an ordinary one of the same stat: one filter counts both.
            found[ident] = Weight(ident, found[ident].row, found[ident].weight, found[ident].own + value)
            continue
        best = _best_roll(item.base, TOTAL_MODIFIERS.get(row.id) or (_affix_template(row.text),))
        if best is None and (ranges := [high for low, high in _roll_bounds(row.text) if low != high]):
            best = sum(ranges) / len(ranges)
        if not (best or value):
            continue
        found[ident] = Weight(ident, row.id, round(float(PERFECT / (best or value)), 2), value, row in equipment)
    # A point of a stat is worth the same as an implicit and as a modifier.
    stats = {weight.id.partition(".")[2]: weight.weight for weight in found.values()
             if weight.id.startswith("explicit.")}
    twins = market_twins(item, extra) if across else {}
    return tuple(Weight(weight.id, weight.row, stats.get(weight.id.partition(".")[2], weight.weight)
                        if weight.id.startswith("implicit.") else weight.weight, weight.own, weight.here_only,
                        twins.get(weight.id, ""))
                 for weight in found.values())


def _total(item, stats):
    """The item's total as GGG's pseudo filter counts it, also from a single line (market_pseudo_totals leaves out the
    totals that say no more than their one line)."""
    lines = [found for _, printed in item.market_modifiers or () if (found := _pseudo_line(printed))]
    return sum((value * sum(stats.get(part, 0) for part in parts) for parts, value in lines), Decimal(0))


def _values(item):
    """{filter id: sum of the item's values}, for every row a weight can name."""
    values = {}
    for row in (*market_trade_filters(item), *market_weapon_filters(item), *market_defence_filters(item)):
        if (value := _value(row)) is not None:
            values[_filter_id(row)] = values.get(_filter_id(row), 0) + value
    for _, stat, _, _, stats, *_ in PSEUDO_TOTALS:
        values[f"pseudo.{stat}"] = _total(item, stats)
    return values


def _points(item, weights):
    values = _values(item)
    return sum(((values.get(weight.id, 0) + values.get(weight.twin, 0)) * Decimal(str(weight.weight))
                for weight in weights), Decimal(0))


def item_score(item, weights):
    """The points of an item, the same sum GGG prints below a listing ("Sum: 421.7")."""
    return float(round(_points(item, weights), 1))


def by_points(offers, weights, worth=lambda offer: None):
    """[(points, (offer, gear, card)), …] of the listings a price check has loaded, the best item first and the cheaper
    one before the dearer of the same points. worth(offer): its price in one currency, None where unknown."""
    scored = [(item_score(trade_item(entry[1]), weights), entry) for entry in offers]

    def place(row):
        price = worth(row[1][0])
        return -row[0], price is None, price or 0
    return sorted(scored, key=place)
