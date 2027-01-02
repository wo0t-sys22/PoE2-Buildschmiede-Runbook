"""Trade searches of the last minutes: the same search, or the same item copied again, asks GGG only once.

Fabi, 24.12.2026: checking an item twice and going back to an earlier choice of modifiers ran into GGG's trade limit.
The app holds one memory for all price checks (`memory_of`); nothing of it is written to disk."""

import json
from collections import OrderedDict
from dataclasses import dataclass, replace
from time import monotonic
from types import SimpleNamespace

# Listings older than this are searched anew: prices move, cheap items sell.
KEEP_SECONDS = 5 * 60
SEARCHES, ITEMS = 40, 40


@dataclass(frozen=True)
class Remembered:
    criteria: tuple  # (league, query)
    page: object  # TradeOfferPage, with the listings "Mehr laden" added
    rates: object
    at: float


class SearchMemory:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.searches = OrderedDict()
        self.items = OrderedDict()

    @staticmethod
    def _key(criteria, variant):
        return json.dumps([*criteria, *variant], sort_keys=True, ensure_ascii=False)

    def _fresh(self, key):
        found = self.searches.get(key)
        if found is not None and self.clock() - found.at >= KEEP_SECONDS:
            del self.searches[key]
            return None
        return found

    def search(self, criteria, variant):
        """The answer to this very search, None without one of the last minutes. `variant` names what else decides the
        listings: whether a second search ran and whether exchange rates ordered them."""
        return self._fresh(self._key(criteria, variant))

    def keep(self, criteria, variant, page, rates):
        key = self._key(criteria, variant)
        self.searches[key] = Remembered(criteria, page, rates, self.clock())
        self.searches.move_to_end(key)
        while len(self.searches) > SEARCHES:
            self.searches.popitem(last=False)

    def extend(self, criteria, variant, offers, cursor):
        """Further listings of a kept search; it stays as old as it is."""
        key = self._key(criteria, variant)
        if (found := self._fresh(key)) is not None:
            page = replace(found.page, offers=(*found.page.offers, *offers), next_cursor=cursor)
            self.searches[key] = replace(found, page=page)

    def forget(self, criteria, variant):
        self.searches.pop(self._key(criteria, variant), None)

    @staticmethod
    def _item(raw, variant):
        return "\n".join(line.rstrip() for line in raw.strip().splitlines()), variant

    def keep_item(self, raw, every, selection, criteria, variant, tolerance=None, listed=None, room=None, rows=None):
        """The search an item was last checked with: its chosen modifiers, the search itself and the tolerance it was
        set up with (percent, way). `listed`: the open list of its modifiers. `room`: its sockets and free affixes.
        `rows`: each row's own tolerance and bounds. `every`: whether the check took every modifier, a changed option
        starts anew."""
        item = self._item(raw, every)
        self.items[item] = dict(selection), self._key(criteria, variant), tolerance, listed, room, rows
        self.items.move_to_end(item)
        while len(self.items) > ITEMS:
            self.items.popitem(last=False)

    def checks(self, raw, every):
        """The modifiers an item was last checked with, also when its search is too old; {} for a new one."""
        return dict(self.items.get(self._item(raw, every), ({},))[0])

    def listed(self, raw, every):
        """The list of modifiers ("pseudo", "base") that was open at the item's last check, None for a new one."""
        return self.items.get(self._item(raw or "", every), (None,) * 6)[3]

    def item(self, raw, every):
        """(chosen modifiers, handover) of the item's last check, None without one of the last minutes."""
        selection, key, tolerance, _, room, rows = self.items.get(self._item(raw, every), (None,) * 6)
        found = self._fresh(key) if key is not None else None
        if found is None:
            return None
        return dict(selection), SimpleNamespace(criteria=found.criteria, offers=found.page.offers, rates=found.rates,
                                                cursor=found.page.next_cursor, at=found.at, tolerance=tolerance,
                                                room=room, rows=rows, total=getattr(found.page, "total", None))


def memory_of(app):
    """The app's memory, made with its first search; None without an app to hold it."""
    if app is None:
        return None
    memory = getattr(app, "search_memory", None)
    if not isinstance(memory, SearchMemory):
        memory = SearchMemory()
        try:
            app.search_memory = memory
        except AttributeError:
            return None
    return memory
