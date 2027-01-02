"""A magic item is a crafting base: it sells for exactly what it is (Fabi, 31.12.2026: "bei Bases (magic) Items brauchen
wir viel genauere Suchergebnisse"). Its search starts without a tolerance (poe2_item_actions.market_exact); only a
modifier of the best tier goes by what that tier rolls, whatever the tolerance: 75 % of 75-79 % is as good a T1 as 78 %.
An essence, a desecration or a breach has tiers of its own, and theirs counts as the best one only while nothing on the base
rolls more of the stat: 42 % Archon Buff duration comes from the breach alone, 40 to 50 %. The first tier of a life essence is
as much life as the third of the ordinary modifiers, the listings with it are those, and it is compared by its own value.
The DPS and the defences such a modifier raises follow it, or their least value would leave the 75 % out again."""
from dataclasses import replace
from decimal import Decimal
from functools import lru_cache
from math import ceil, floor
import re
from types import SimpleNamespace

from poe2_build_interchange import _pob_item
from poe2_item_actions import (EXPLICIT_GROUPS, _affix_index, _affix_template, _fitting, _market_roll_text, _tier_line,
                               less_is_better, market_affix_details, market_defence_filters, market_exact, market_hybrids,
                               market_row_name, market_summed_parts, market_own_value, market_trade_filters,
                               market_weapon_filters, trade_item)
from poe2_trade_interest import interest

ROLLED = re.compile(r"(?P<sign>[+-]?)(?P<value>\d+(?:[.,]\d+)?)\((?P<low>[+-]?\d+(?:[.,]\d+)?)\s*[-–—]\s*"
                    r"(?P<high>[+-]?\d+(?:[.,]\d+)?)\)")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
# GGG counts some lines in another unit than the item prints them: such a line keeps its own value.
SAME = Decimal(".51")


def _number(text):
    return Decimal(text.replace(",", "."))


def row_span(row):
    """(own value, least, most) of a line whose copy names its range, as GGG's Trade counts them, a line of two numbers
    by its mean; None without a range."""
    if "|" in row.id:
        return None
    found = [(_number(match["sign"] + match["value"]), _number(match["low"]), _number(match["high"]))
             for match in ROLLED.finditer(row.text.replace("−", "-"))]
    own = market_own_value(row)
    if not found or own is None:
        return None
    value, low, high = (sum(numbers) / len(found) for numbers in zip(*found))
    low, high, own = min(low, high), max(low, high), Decimal(str(own))
    if own < 0 < value:
        value, low, high = -value, -high, -low
    return (own, low, high) if low <= high and abs(own - value) <= SAME else None


@lru_cache(maxsize=256)
def _best_tiers(base, line, side=""):
    """(whether the line may count as the best tier, the ranges it can have there); of a source beside the ordinary
    modifiers only while nothing on the base rolls more of the stat. A line no tier fits goes by the item's own word."""
    line, side = _tier_line(base, line), side if side in ("Prefix", "Suffix") else ""
    entries = _affix_index(base).get(_affix_template(line), ())
    first = [entry for entry in _fitting(entries, line) if entry[2] == 1 and side in ("", entry[0])]
    ordinary = [entry for entry in first if entry[1]]
    if first and not ordinary:
        def most(entry):
            return sum(high for _low, high in entry[4])

        reach = max(most(entry) for entry in entries if len(entry[4]) == len(first[0][4]))
        ordinary = [entry for entry in first if most(entry) == reach]
        if not ordinary:
            return False, frozenset()
    return True, frozenset(entry[4] for entry in ordinary)


def _tier_range(row, ranges):
    """(own value, least, most) of a line of one number whose copy names no range, by its only range in the best tier."""
    printed, own = NUMBER.findall(_market_roll_text(row.text)), market_own_value(row)
    if (len(ranges) != 1 or len(printed) != 1 or own is None or "\n" in row.text or "|" in row.id
            or row.id.partition(".")[0] not in EXPLICIT_GROUPS):
        return None
    ((low, high),), own = next(iter(ranges)), Decimal(str(own))
    if abs(abs(own) - _number(printed[0])) > SAME:
        return None
    return (own, -high, -low) if own < 0 <= low else (own, low, high)


@lru_cache(maxsize=64)
def top_spans(item):
    """{filter id: (least, most)} of the magic item's modifiers of the best tier, by what the tier rolls."""
    if not market_exact(item):
        return {}
    details, spans = market_affix_details(item), {}
    for row in market_trade_filters(item):
        side, tier = details.get(row.id, ("", None))
        if tier != 1 or row.sources:
            continue
        best, ranges = _best_tiers(item.base, row.text, side)
        span = (row_span(row) or _tier_range(row, ranges)) if best else None
        if span is None:
            continue
        own, low, high = span
        if low <= own <= high and low < high:
            spans[row.id] = float(low), float(high)
    return spans


def top_bounds(row, span, way, ways):
    """(least, most) of a modifier of the best tier; `ways`: (OPEN_END, NO_BETTER, NO_WORSE)."""
    low, high = span
    open_end, no_better, no_worse = ways
    own, less = market_own_value(row), less_is_better(row)
    if way == open_end:
        return (None, high) if less else (low, None)
    if way == (no_worse if less else no_better):
        return low, own
    if way == (no_better if less else no_worse):
        return own, high
    return low, high


@lru_cache(maxsize=64)
def part_shares(item):
    """{filter id: (least, most)} as shares of the sum, for a magic item's stat on both sides: a part of the best tier
    counts from the least of its tier, and beside a hybrid sought for its other line a small extra one does not count
    (+185 Accuracy of the hybrid, +53 of the suffix: from 175 on, not from 238)."""
    if not market_exact(item):
        return {}
    shares, hybrids = {}, market_hybrids(item)
    rows = {row.id: row for row in market_trade_filters(item)}
    worth = {ident: interest(item.category, market_row_name(row)) for ident, row in rows.items()}
    for ident, parts in market_summed_parts(item).items():
        row = rows[ident]
        if ident.partition(".")[0] not in EXPLICIT_GROUPS or row.against:
            continue
        lines = [replace(row, text=line, sources=()) for line in row.sources]
        values = [market_own_value(line) for line in lines]
        if any(value is None or value <= 0 for value in values):
            continue
        values = [float(value) for value in values]
        spans = [row_span(line) if part[1] == 1 and _best_tiers(item.base, line.text, part[0])[0] else None
                 for line, part in zip(lines, parts)]
        sought = {line for hybrid in hybrids if ident in hybrid.idents and any(worth.get(one, 0) > 1 for one in hybrid.idents)
                  for line in hybrid.lines}
        counted = [index for index, part in enumerate(parts) if part[2] in sought] if worth[ident] <= 1 else []
        least = sum(float(spans[index][1]) if spans[index] else values[index] for index in counted or range(len(parts)))
        most = sum(float(span[2]) if span else value for span, value in zip(spans, values))
        if least < sum(values) or most > sum(values):
            shares[ident] = least / sum(values), most / sum(values)
    return shares


@lru_cache(maxsize=64)
def total_shares(item, raw):
    """{filter id: (least, most)} as shares of the item's own DPS and defences, with its modifiers of the best tier at
    either end of what they roll; {} where none of them changes one."""
    if not raw or not top_spans(item):
        return {}
    from poe2_price_whatif import Insert, changed_raw, item_affixes, line_stat

    affixes = item_affixes(raw, item)
    spans = top_spans(item)
    # A plain copy names no range: the line of one number whose tier the affix database knows. By its stat, since a German
    # item's rows read in English: its DPS kept its own 290 as the least, where the English copy searches from 285 on.
    ranked = {row.id.partition(".")[2]: spans[row.id] for row in market_trade_filters(item)
              if row.id in spans and not ROLLED.search(row.text) and len(NUMBER.findall(row.text)) == 1}
    plain = {line: ranked[stat] for affix in affixes for line in affix.lines
             if not ROLLED.search(line) and (stat := line_stat(line, item.category)) in ranked}
    best = [affix for affix in affixes if affix.tier == 1 and any(
        ROLLED.search(line) and _best_tiers(item.base, line, affix.side)[0] for line in affix.lines)
        or any(line in plain for line in affix.lines)]
    own, ends = _totals(item), []
    if not best or not own:
        return {}

    def rolled(line, end):
        if line in plain:
            return NUMBER.sub(f"{plain[line][end == 'high']:g}", line, count=1)
        return ROLLED.sub(lambda match: match["sign"] + match[end].lstrip("+-") + match[0][match[0].index("("):], line)

    for end in ("low", "high"):
        inserts = tuple(Insert(affix.side, affix.kind, affix.tier, tuple(rolled(line, end) for line in affix.lines),
                               affix.key) for affix in best)
        text = changed_raw(raw, item, affixes, frozenset(affix.key for affix in best), inserts)
        gear = _pob_item(SimpleNamespace(text=text)) if text else None
        changed = trade_item(gear) if gear else None
        if changed is None:
            return {}
        ends.append(_totals(changed))
    # A share a rounding alone makes is none.
    return {key: (low, high) for key, value in own.items() if value and all(key in totals for totals in ends)
            and (low := min(1.0, ends[0][key] / value)) < (high := max(1.0, ends[1][key] / value))}


def _totals(item):
    values = {}
    for row in (*market_weapon_filters(item), *market_defence_filters(item)):
        value = _market_roll_text(row.text).rpartition(": ")[2]
        values[row.id] = float(value)
    return values


def widened(row, bounds, share, way, ways):
    """The bounds of a DPS or defence total or of a summed line, as far as its modifiers of the best tier can move it."""
    _open_end, no_better, no_worse = ways
    own, decimals = market_own_value(row), re.search(r"\.(\d+)", _market_roll_text(row.text))
    places = len(decimals[1]) if decimals else 0
    if own is None:
        return bounds
    scale, (lower, upper) = 10 ** places, bounds
    if lower is not None and way != no_worse:
        lower = min(lower, floor(own * share[0] * scale + 1e-6) / scale)
    if upper is not None and way != no_better:
        upper = max(upper, ceil(own * share[1] * scale - 1e-6) / scale)
    return tuple(int(value) if value is not None and not places else value for value in (lower, upper))
