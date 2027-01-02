"""The item of the price check as a search of the Item-Finder: what is checked there becomes a Weighted Sum for items about
as strong as the own one (Fabi, 28.12.2026: "die Fragen kommen entsprechend auch weg stattdessen machen wir das Fenster
als Mini Vorschau des Item Finders").

Without a click a listing needs SHARE percent of the item's points, one of three and more modifiers may be missing, and
DPS and defences may be SHARE percent of the own ones. Single numbers are asked for only where the player has fixed or
typed them: with a least roll on every modifier a search finds copies of the item and nothing else.
"""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
import math
import re

from poe2_item_actions import (ATTRIBUTE_BASES, EXPLICIT_GROUPS, WELL_MARK, _listed_as, _market_base_name,
                               _market_roll_text, market_affix_details, market_attribute_defences,
                               market_base_level, market_defence_covers, market_dps_covers, market_own_base,
                               market_pseudo_totals, market_summed_parts, market_trade_filters, market_trade_type, trade_stat_name)
from poe2_item_finder import (CLASSIC, PREFIX, RARITIES, RARE, SIDES, SUFFIX, TOTAL_RESISTANCE, WEIGHTED, Pick, Search, Side, finder_data,
                              read_number)
from poe2_weighted_sum import _value

SHARE = 80
ELEMENTAL_TOTAL = "pseudo.pseudo_total_elemental_resistance"
BOTH_RESISTANCES = "pseudo.pseudo_total_resistance"
# Damage lines a DPS total does not count, by its filter; attack speed raises both kinds.
OTHER_DAMAGE = {"pdps": re.compile("Fire|Cold|Lightning"), "edps": re.compile("Physical")}


@dataclass(frozen=True)
class Own:
    """search: the item as the Item-Finder's state. lost: {side: what is checked and the finder has no modifier for, as
    the item prints it}. base: the base "Nur diese Base" means, spot: where the finder has it, wide: the entry without
    a base in particular. summed: the resistances the item's elemental total counts already."""
    search: Search
    lost: dict
    base: str
    spot: tuple[str, str]
    wide: str
    summed: frozenset = frozenset()

    @property
    def narrow(self):
        return bool(self.search.exact_base)

    def with_base(self, search, on):
        """The search on the one base, or on any of its kind."""
        entry, base = self.spot if on else (self.wide, "")
        return search.switch(entry)[0].with_base(base)


@lru_cache(maxsize=256)
def base_spot(data, category, base):
    """(rail entry, base chosen within it) of a base by its name in the catalogue, None where the finder has none."""
    name = market_trade_type(_market_base_name(base))
    for entry, record in data.rail.items():
        if record["category"] == category:
            if record.get("base") == name:
                return entry, ""
            if name in (record.get("bases") or ()):
                return entry, name
    return None


def finder_knows(category, base):
    """Whether the finder has modifiers for the base: not for tablets, relics and what has no file."""
    try:
        return base_spot(finder_data(), category, base) is not None
    except (OSError, ValueError):
        return False


def _wide_entry(data, entry):
    """The entry of any base of the kind: of a ring's own one the first of its slot."""
    return data.slots[data.slot_of[entry]]["rail"][0] if data.rail[entry].get("base") else entry


def _place(data, item, choice):
    """(name, spot, wide entry) for the base chosen in the price check: one base, "" for all of the class or
    "attributes:str+int" for those of one kind."""
    own = market_own_base(item)
    spot = base_spot(data, item.category, own)
    if spot is None:
        return None
    if choice.startswith(ATTRIBUTE_BASES):
        wanted = market_attribute_defences(choice)
        return market_trade_type(own), spot, next(
            (entry for entry, record in data.rail.items() if record["category"] == item.category
             and record.get("filters") == wanted), spot[0])
    if choice and choice != own and (other := base_spot(data, item.category, choice)):
        own, spot = choice, other
    return market_trade_type(own), spot, _wide_entry(data, spot[0])


def _own_modifiers(data, spot, wide):
    """Whether the base has modifiers the others of its kind lack: Grasping Mail and the Time-Lost Jewels."""
    here, there = ({mod for side in SIDES for mod in data.pooled(pool, side)}
                   for pool in (data.pool(*spot), data.pool(wide)))
    return not here <= there


def _plain_text(text):
    return re.sub(r"\([^()]*—[^()]*\)|\d+(?:\.\d+)?", "#", text).replace("+", "").replace(" (Local)", "").casefold()


def _from_base(data, item, row, name, tier):
    """Whether the base brings the implicit line. The Vaal Orb puts others in its place."""
    printed = {_plain_text(line) for line in (data.bases[name].get("implicit") or {}).get("en") or ()}
    # GGG's trade words some lines otherwise than the item ("Dazes on Hit").
    if {_plain_text(trade_stat_name(row.id) or row.text), _plain_text(row.text)} & printed:
        return True
    return (tier != "corrupted" and not any("corrupted" in state for state in item.states)
            and name == market_trade_type(market_own_base(item)))


def _least(text):
    """The number of a field of the price check, None for none."""
    try:
        return read_number(text)
    except ValueError:
        return None


def _parted(least, values):
    """A least number for the sum of several rows as one for each: the later ones keep their own part, the first takes
    the rest. 34 % Rarity of 19 and 15 is asked for as 19 and 15, not twice as 34."""
    if least is None or len(values) < 2:
        return [least] * len(values)
    parts = []
    for value in reversed(values[1:]):
        parts.insert(0, max(0, min(value or 0, least)))
        least -= parts[0]
    return [part or None for part in (least, *parts)]


def _scaled(least, whole, values):
    """The same of a total with other lines beside the rows, implicits, runes and attributes: each its share."""
    return [None if least is None or value is None else (value if least == whole else math.floor(least * value / whole))
            or None for value in values]


class _Item:
    """What the item has, in the modifiers of one pool."""

    def __init__(self, data, pool, item):
        self.data, self.pool = data, pool
        self.rows = {row.id: row for row in market_trade_filters(item)}
        self.order = {ident: place for place, ident in enumerate(self.rows)}
        self.sides = {ident: section.lower() for ident, (section, _tier) in market_affix_details(item).items()}
        self.parts = market_summed_parts(item)
        self.totals = {total.row.id: total for total in market_pseudo_totals(item)}
        self.mine = Counter()
        for ident in filter(_explicit, self.rows):
            for _side, mod, value in self.lines(ident):
                if value is not None:
                    self.mine[mod] += value
                elif data.best(pool, mod) is not None:
                    # "Loads an additional bolt" has no number and counts as one: the finder's best roll of it is 2.
                    self.mine[mod] += 1
        if data.side(pool, TOTAL_RESISTANCE) and (total := self.totals.get(ELEMENTAL_TOTAL)):
            self.mine[TOTAL_RESISTANCE] = float(_value(total.row))

    def found(self, row, side="", taken=()):
        """(side, modifier) of a filter: on its own side, else on the other one, first those not in `taken`. None where
        the pool has none."""
        stats = {_listed_as(ident) for ident in (row.id.removesuffix(WELL_MARK), *row.alternatives)}
        spots = [(place, mod) for place in sorted(SIDES, key=lambda place: place != (side or PREFIX))
                 for mod in self.data.pooled(self.pool, place) if stats.intersection(self.data.mods[mod]["stats"])]
        return next((spot for spot in spots if spot not in taken), spots[0] if spots else None)

    def lines(self, ident):
        """((side, modifier, its number), ...) for an explicit row: Rarity as prefix and as suffix are two."""
        row, found = self.rows[ident], {}
        for section, _tier, line in self.parts.get(ident) or ((self.sides.get(ident, ""), None, None),):
            section = section.lower()
            if spot := self.found(row, section if section in SIDES else "", found):
                value = _value(row if line is None else replace(row, text=line, sources=()))
                old = found.get(spot)
                found[spot] = old if value is None else (old or 0) + float(value)
        return tuple((*spot, value) for spot, value in found.items())


def _explicit(ident):
    return ident.partition(".")[0] in EXPLICIT_GROUPS


@dataclass
class _Wish:
    """A modifier that becomes a row. lines: the least number of the item's lines, which add up, total: of a total."""
    order: int
    must: bool = False
    lines: float | None = None
    total: float | None = None

    @property
    def least(self):
        return max((least for least in (self.lines, self.total) if least is not None), key=abs, default=None)


def own_search(data, item, rows, base="", unit="", most="", uncorrupted=False):
    """The Own of an item, None where the finder does not know its base.

    rows: ((TradeFilter, checked, locked, least), ...) of all rows of the price check, `least` the number the player has
    fixed or typed, "" for none. base: the chosen one of market_trade_bases. unit, most: the highest price.
    uncorrupted: only such listings (market_corruption_scope)."""
    base = base or ""
    place = None if item is None or item.unique else _place(data, item, base)
    if place is None:
        return None
    name, spot, wide = place
    details, checked = market_affix_details(item), [row for row in rows if row[1]]
    # With another kind of base chosen the item's own one is not meant.
    same = wide == _wide_entry(data, spot[0])
    totals = {total.row.id: total for total in market_pseudo_totals(item)}
    kept = {row.id for row, *_ in checked if same and row.id.startswith("implicit.")
            and _from_base(data, item, row, name, details.get(row.id, ("", ""))[1])}
    # Chaos of nothing but an Amethyst Ring's implicit: its total stands for the base as well.
    kept |= {row.id for row, *_ in checked if same and row.id in totals
             and not any(map(_explicit, totals[row.id].covers))
             and any(ident.startswith("implicit.") for ident in totals[row.id].covers)}
    kept -= {ELEMENTAL_TOTAL, BOTH_RESISTANCES}
    narrow = same and (bool(kept) or _own_modifiers(data, spot, wide)) or bool(base) and not base.startswith(
        ATTRIBUTE_BASES)
    entry, chosen = spot if narrow else (wide, "")
    own, lost = _Item(data, data.pool(entry, chosen), item), {side: [] for side in SIDES}
    wishes, chips, offers = {}, {}, {side: set() for side in SIDES}

    def lose(row):
        side = details.get(row.id, ("",))[0].lower()
        text, names = _market_roll_text(row.text).replace("\n", " "), lost[side if side in SIDES else PREFIX]
        if text not in names:
            names.append(text)

    def wish(found, order, must=False, lines=(), total=()):
        for place, (side, mod, *_value_) in enumerate(found):
            row = wishes.setdefault((side, mod), _Wish(order))
            row.order, row.must = min(row.order, order), row.must or must
            if lines and lines[place] is not None:
                row.lines = (row.lines or 0) + lines[place]
            if total and total[place] is not None:
                row.total = max(row.total or 0, total[place])

    # A search on one base leaves the defences of its kind to it.
    kind = {} if narrow else data.rail[entry].get("filters") or {}
    for row, _checked, locked, typed in checked:
        least = _least(typed)
        if row.group in ("weapon", "defence"):
            # What the number counts stands there as rows, too: without them almost every weapon had empty columns.
            covers = market_dps_covers(item) if row.group == "weapon" else market_defence_covers(item, row.id)
            other = OTHER_DAMAGE.get(row.id)
            for ident in filter(_explicit, covers):
                if not (other and other.search(trade_stat_name(ident) or "")):
                    wish(own.lines(ident), own.order[ident])
            if kind.get(row.id, {}).get("max") != 0 and (value := _value(row)):
                chips[row.id] = math.floor(value * SHARE / 100) if least is None else least
        elif row.id in (ELEMENTAL_TOTAL, BOTH_RESISTANCES) and row.id in totals:
            whole, elemental = float(_value(totals[row.id].row)), own.mine[TOTAL_RESISTANCE]
            if elemental:
                wish(((SUFFIX, TOTAL_RESISTANCE),), -1, locked, total=_scaled(least, whole, [elemental]))
            else:
                lose(row)
            for ident, parts in totals[row.id].counted if row.id == BOTH_RESISTANCES else ():
                if parts == ("chaos",) and _explicit(ident):
                    found = own.lines(ident)
                    wish(found, own.order[ident], locked, total=_scaled(least, whole, [value for *_, value in found]))
        elif row.id in totals:
            whole, found = float(_value(totals[row.id].row)), ()
            for ident in filter(_explicit, totals[row.id].covers):
                found = own.lines(ident)
                wish(found, own.order[ident], locked, total=_scaled(least, whole, [value for *_, value in found]))
            if not found and row.id not in kept:
                lose(row)
        elif row.id in own.rows and _explicit(row.id) and (found := own.lines(row.id)):
            wish(found, own.order[row.id], locked, lines=_parted(least, [value for *_, value in found]))
        elif row.id not in own.rows and _explicit(row.id) and (found := own.found(row, row.well)):
            # A modifier the player has added.
            wish((found,), len(own.rows), locked, lines=[least])
            if row.well:
                offers[found[0]].add(found[1])
        elif row.id not in kept:
            lose(row)

    wishes = dict(sorted(wishes.items(), key=lambda row: row[1].order))
    search = Search(data, entry, chosen, kind=WEIGHTED, totals=tuple(chips.items()), mine=tuple(own.mine.items()),
                    uncorrupted=bool(uncorrupted), wanted=item.rarity if item.rarity in RARITIES else RARE, **{side: Side(tuple(
                        Pick(mod, least=row.least) for (place, mod), row in wishes.items() if place == side))
                        for side in SIDES}).with_share(SHARE).with_price(unit, most or "")
    for (side, mod), row in wishes.items():
        search = search.toggle_must(side, mod) if row.must else search
    # Of the Well of Souls' offers for a side only one comes true.
    count = {side: len(search.picks(side)) - max(0, len(offers[side]) - 1) for side in SIDES}
    for side, missing in _missing(search, count, item.category).items():
        total = min(count[side] - missing, search.room(side))
        search = replace(search, **{side: replace(getattr(search, side), total=total)})
    summed = frozenset(mod for ident in filter(_explicit, totals[ELEMENTAL_TOTAL].covers) for _side, mod, _value_ in
                       own.lines(ident)) if ELEMENTAL_TOTAL in totals else frozenset()
    if search.plain:
        search = _as_base(search, item)
    return Own(search, {side: tuple(names) for side, names in lost.items()}, name, spot, wide, summed)


def _as_base(search, item):
    """The search for white bases as good as the item. A level beyond what the best tiers need is worth no more; gear goes
    from the level the price check does (market_base_level). For the other rarities the first template waits: a white item
    has no modifiers to start from."""
    data, pool = search.data, search.pool
    level = market_base_level(item) or min(item.item_level or 0, max((data.top_level(pool, mod) for side in SIDES
                                                                      for mod in data.pooled(pool, side)), default=0))
    search = replace(search, kind=CLASSIC).with_template(next(iter(search.record.get("templates") or ()), ""))
    return search.with_level(level).with_sockets(item.sockets).with_quality(item.quality)


def _missing(search, count, category):
    """{side: how many of its modifiers may be missing}: one of three and more, on the side with more of them. On a
    jewel, which has two a side, one on each."""
    if category == "jewel":
        return {side: int(count[side] > 1) for side in SIDES}
    sides = [side for side in SIDES if count[side] > 1] if sum(count.values()) > 2 else []
    # Where all of one side are musts the other one may lack something.
    sides = [side for side in sides if len(search.musts(side)) < len(search.picks(side))] or sides
    side = max(sides, key=count.get, default="")
    return {other: int(other == side) for other in SIDES}
