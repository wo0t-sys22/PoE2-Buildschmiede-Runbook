"""The Item-Finder's search without its window: what the player has picked, and the page of GGG's Trade site it opens.

Fabi, 28.12.2026: "ich wähle 5 Prefixe und 5 Suffixe, … von den 5 Prefixen sind 2 ein Muss und bei den Suffixen ist 1
ein Muss, d.h. die anderen gehen jeweils in Count und Weighted Sum steht darüber".

A Search never changes: every click (add, toggle_must, step, with_template, with_snipe, switch, ...) returns a new one,
so the window keeps one variable and draws what it says. On each side of the item

- the musts have to be there, at most as many as the side has places (room),
- the rest is counted, "at least need() of these" beside the musts, at most limit(),
- once the musts fill the side the rest is not searched at all (full).

The bases, modifiers and templates come from poe2_item_finder_data.json.gz (tools/export_item_finder.py), names as
[German, Hybrid, English]. The Runbook sends no search itself: url() is opened on the Trade site.
"""

from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import cached_property, lru_cache
import gzip
import json
import math
from pathlib import Path
import re

from poe2_affix_catalog import _fold
from poe2_item_actions import (DEFENCE_FILTERS, MARKET_PRICE_UNITS, SOCKET_LIMITS, WEAPON_FILTERS, market_trade_url,
                               trade_stat_name)
from poe2_language import display_label, pair_text, span_text

DATA_FILE = Path(__file__).with_name("poe2_item_finder_data.json.gz")
SCHEMA = "buildschmiede.item-finder.v1"
SAVED_PREF = "item_finder_saved"
SIDES = PREFIX, SUFFIX = "prefix", "suffix"
# One and several of them, in German and English.
SIDE_NAMES = {PREFIX: (("Präfix", "Präfixe"), ("prefix", "prefixes")),
              SUFFIX: (("Suffix", "Suffixe"), ("suffix", "suffixes"))}
CLASSIC, WEIGHTED = KINDS = "classic", "weighted"
# What the item is: with up to three modifiers a side, with one a side, or a base without any (Fabi, 28.12.2026: "was
# wenn man gezielt nach Bases snipen will?"). German, Hybrid, English.
RARE, MAGIC, NORMAL = RARITIES = "rare", "magic", "normal"
RARITY_NAMES = {RARE: ("Selten", "Rare", "Rare"), MAGIC: ("Magisch", "Magic", "Magic"),
                NORMAL: ("Normal", "Normal", "Normal")}
MOST_LEVEL, MOST_SOCKETS, MOST_QUALITY = 100, 6, 100
MORE_SOCKETS = "+1 to maximum Sockets"
# The price check's currencies in its order (TradeDialog.CURRENCIES), "" for any price.
UNITS = {"exalted": "Exalted Orb", "divine": "Divine Orb", "chaos": "Chaos Orb"}
PERFECT = 100
# Fire, cold and lightning resistance as one modifier, as the price check counts them, and the lines it is made of:
# beside it they give no points, or the same resistance would count twice.
TOTAL_RESISTANCE = "s_elemental"
IN_TOTAL_RESISTANCE = frozenset(("explicit.stat_3372524247", "explicit.stat_4220027924", "explicit.stat_1671376347",
                                 "explicit.stat_2901986750"))
# Among what must not be there ("Ohne"): no modifier, but a state of the item. German, Hybrid, English.
CORRUPTED = "corrupted"
CORRUPTED_NAMES = "Verderbt", "Corrupted", "Corrupted"
LEAST_SHARE, MOST_SHARE = 1, 200
# The tooltip of the item level: so many levels, and so many modifiers of each.
LEVEL_LINES, LEVEL_NAMES = 3, 4
# What a change of the rarity changes with it.
CHOICE = "template", "prefix", "suffix", "totals", "before", "mine", "share"
# "Decent rolls" of a modifier the template names no number for in Snipe Mode: the third best tier, sooner where there
# are few.
DECENT_TIER = 3
TOTAL_NAMES = {**{key: (german, english) for key, english, german in (*WEAPON_FILTERS, *DEFENCE_FILTERS)},
               "crit": ("Kritische Trefferchance", "Critical Hit Chance"), "spirit": ("Wille", "Spirit")}
# Those GGG gives as they would be at 20 % quality.
AT_QUALITY = "dps", "pdps", "ar", "ev", "es"
# "1.000" and "12,500" are thousands in a price, "0.125" and "2,5" are not.
THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:[.,]\d{3})+")
# GGG reads a limit without a currency as Exalted Orbs and converts every listing at a rate of its own. On 28.12.2026 a
# Divine Orb was worth 3 to 7 % more there than on Buildschmiede: a limit of 30 at our rate ended at 29. A tenth more
# keeps the listings at the limit itself in the search. (The same answer as the weighted sum's questions.)
PRICE_ROOM = Decimal("1.1")


# Numbers ----------------------------------------------------------------------------------------------------------------

def read_number(text):
    """What a player typed into a field: a number, None for an empty field. ValueError for anything else."""
    text = str(text if text is not None else "").strip().replace("−", "-")
    if not text:
        return None
    if THOUSANDS.fullmatch(text):
        text = re.sub("[.,]", "", text)
    if not re.fullmatch(r"-?\d{1,9}(?:[.,]\d{1,3})?", text):
        raise ValueError("invalid_number")
    return _plain(float(text.replace(",", ".")))


def _plain(value):
    return int(value) if value == int(value) else round(float(value), 2)


def _number(value):
    """A number out of a saved search or the data, None for anything else."""
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return _plain(value) if good and abs(value) < 1e9 else None


def _whole(value, most):
    """A whole number from 1 to most, None for nothing."""
    return None if value is None or value < 1 else min(int(value), most)


def _listed(names):
    """"Fire, Cold, Lightning Resistance"."""
    word = " Resistance"
    return ", ".join(name.removesuffix(word) if place + 1 < len(names) and name.endswith(word)
                     and names[place + 1].endswith(word) else name for place, name in enumerate(names))


def number_text(value, language):
    text = f"{value:g}" if abs(value) < 1e5 else str(value)
    return (text if language == "en" else text.replace(".", ",")).replace("-", "−")


def _writer(language):
    """The function that puts a German and an English sentence into the language."""
    return lambda german, english: pair_text(german, english, language)


# Data -------------------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=2)
def finder_data(path=DATA_FILE):
    """The data file as FinderData. OSError or ValueError when it is missing or no such file."""
    return FinderData(json.loads(gzip.decompress(Path(path).read_bytes())))


class FinderData:
    """The slots, rail entries, bases, modifiers and templates of the data file, by their ids."""

    def __init__(self, raw):
        if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
            raise ValueError("not an item finder file")
        self.raw, self.game = raw, raw.get("game", "")
        self.slots = {slot["id"]: slot for slot in raw["slots"]}
        self.rail, self.bases, self.mods = raw["rail"], raw["bases"], raw["mods"]
        self.templates = raw.get("templates", {})

    @cached_property
    def slot_of(self):
        """{rail entry: its slot}; the Quiver stands in two, its own slot comes first."""
        found = {}
        for slot in sorted(self.slots.values(), key=lambda slot: slot["id"] in ("weapon", "offhand", "off-hand")):
            for entry in slot["rail"]:
                found.setdefault(entry, slot["id"])
        return found

    def pool(self, entry, base=""):
        """The name of the modifier pool: a base can have one of its own (Withered Wand, Time-Lost Diamond)."""
        record = self.rail[entry]
        base = record.get("base") or base
        return base and self.bases[base].get("pool") or record["pool"]

    def pooled(self, pool, side):
        """The modifier ids of a side, the most wanted first."""
        return self.raw["pools"].get(pool, {}).get(side, ())

    def side(self, pool, mod):
        """Which side of the pool's items the modifier is on, "" for none."""
        return next((side for side in SIDES if mod in self.pooled(pool, side)), "")

    def twin(self, pool, side, mod):
        """(side, id) of the modifier in another pool, which may list it on the other side or under another of its Trade
        numbers (Critical Hit Chance of gear and of weapons). ("", "") for none."""
        sides = sorted(SIDES, key=lambda other: other != side)
        found = next(((other, mod) for other in sides if mod in self.pooled(pool, other)), None)
        return found or next(((other, name) for other in sides for name in self.pooled(pool, other)
                              if self.same_filter(mod, name)), ("", ""))

    def caps(self, entry, base=""):
        """(prefixes, suffixes) an item can have at most. Without one base in particular: as most of them have."""
        record = self.rail[entry]
        if base := record.get("base") or base:
            return tuple(self.bases[base]["caps"])
        names = record.get("bases") or [
            name for other in self.slots.get(self.slot_of.get(entry), {}).get("rail", ())
            if self.rail[other]["pool"] == record["pool"]
            for name in (self.rail[other].get("bases") or [self.rail[other].get("base")]) if name]
        most = Counter(tuple(self.bases[name]["caps"]) for name in names).most_common(1)
        return most[0][0] if most else (3, 3)

    def template(self, template, entry):
        """The template with the words it has on the entry."""
        record = self.templates[template]
        return {**record, **record.get("on", {}).get(entry, {})}

    def top_level(self, pool, mod):
        """The item level the best tier of the modifier needs on the pool's items, 0 where there is none."""
        level = self.mods[mod].get("top", 0)
        return level.get(pool, 0) if isinstance(level, dict) else level

    def rolls(self, pool, mod):
        """[[tier, lowest, highest], ...] of the modifier on the pool's items as the Trade site counts them, the best
        tier first. A modifier with two numbers ("Adds # to #") has the mean of both, a "reduced" one negative rolls."""
        return (self.mods[mod].get("rolls") or {}).get(pool) or []

    def best(self, pool, mod):
        """The best roll, None for a modifier without a number."""
        ends = [end for _, low, high in self.rolls(pool, mod) for end in (low, high)]
        return (min if self.mods[mod].get("less") else max)(ends, default=None)

    def worst(self, pool, mod):
        ends = [end for _, low, high in self.rolls(pool, mod) for end in (low, high)]
        return (max if self.mods[mod].get("less") else min)(ends, default=None)

    def decent(self, pool, mod):
        """The number Snipe Mode asks for where the template names none: the weak end of a good tier. None without a
        choice of rolls, there every item with the modifier has the same."""
        rolls = self.rolls(pool, mod)
        if not rolls or self.best(pool, mod) == self.worst(pool, mod):
            return None
        _, low, high = rolls[min(DECENT_TIER, (len(rolls) + 1) // 2) - 1]
        return _plain(max(low, high) if self.mods[mod].get("less") else min(low, high))

    def group(self, pool, mod):
        """Two modifiers of one group are never on the same item."""
        group = self.mods[mod].get("group")
        if isinstance(group, dict):
            group = group.get(pool)
        return group or f"#{mod}"

    def same_filter(self, one, other):
        """Whether the Trade site cannot tell the two apart: Rarity as prefix and as suffix is one filter there."""
        one, other = self.mods[one], self.mods[other]
        return one.get("option") == other.get("option") and bool(set(one["stats"]) & set(other["stats"]))

    def base_art(self, base):
        """The name of the base's picture for poe2_build_art.item_art_ref: the pack has a few under the name the base
        had before 1.0 (Greatbow under Double Limb Bow)."""
        return self.bases[base].get("art") or base

    def name(self, record, language, key="names"):
        return display_label(record[key], language)

    def mod_name(self, mod, language):
        return self.name(self.mods[mod], language)

    def mod_lines(self, pool, mod, language):
        """The modifier's full text as the game prints it, "+(10–119) to maximum Life". Of a modifier with two numbers
        the file knows the mean only: "Adds X to Y Fire damage"."""
        lines = self.mods[mod]["lines"]
        lines = [*(lines.get("de" if language == "de" else "en") or lines["en"])]
        rolls = [] if self.summed(mod) else self.rolls(pool, mod)
        if rolls and lines[0].count("#") == 1:
            low, high = sorted(abs(end) for end in (self.best(pool, mod), self.worst(pool, mod)))
            low, high = number_text(low, language), number_text(high, language)
            lines[0] = lines[0].replace("#", low if low == high else f"({low}–{high})")
        return "\n".join(line.replace("#", "X", 1).replace("#", "Y", 1) for line in lines)

    def summed(self, mod):
        """Whether it is the sum of several lines, which can lie above every roll."""
        return bool(self.mods[mod].get("total"))

    def paired(self, mod):
        """Whether the modifier has two numbers, of which the Trade site takes the mean."""
        return self.mods[mod]["lines"]["en"][0].count("#") > 1

    def percent(self, mod):
        """Whether the modifier's number is one of percent."""
        return "#%" in trade_stat_name(self.mods[mod]["stats"][0])


# The search -------------------------------------------------------------------------------------------------------------

# A weapon's Accuracy. The Snipe Mode of the physical weapons wants the modifier that comes with % Physical Damage; the
# Trade site knows only the sum of each.
MIXED_ACCURACY = "p691932474"


@dataclass(frozen=True)
class Pick:
    """A chosen modifier. least: the roll it has to reach (at most, where less is better), None for any."""
    mod: str
    must: bool = False
    least: float | None = None


@dataclass(frozen=True)
class Side:
    """One side of the item. total: so many modifiers of it are wanted in all, musts included. It stays the same while
    a modifier turns into a must and back, so "at least 2 of these 5" becomes "this one and at least 1 of these 4".
    counted: at least one of the rest is wanted as long as there is a choice; off once the player has set 0."""
    picks: tuple[Pick, ...] = ()
    total: int = 0
    counted: bool = True


@dataclass(frozen=True)
class Before:
    """What Snipe Mode replaced and brings back. given: the ids it left behind, which tell what the player has changed
    since."""
    prefix: Side
    suffix: Side
    totals: tuple
    given: tuple[str, ...] = ()


@dataclass(frozen=True)
class Search:
    data: FinderData = field(repr=False, compare=False)
    entry: str
    # A base chosen within the entry (its `bases`), "" for any of them.
    base: str = ""
    template: str = ""
    prefix: Side = Side()
    suffix: Side = Side()
    # The template's least totals, ((equipment filter, number), ...).
    totals: tuple = ()
    without: tuple[str, ...] = ()
    unit: str = ""
    most: str = ""
    kind: str = CLASSIC
    before: Before | None = None
    # What the player's own item has, ((modifier id, its number), ...), also of modifiers that are not chosen.
    mine: tuple = ()
    # So many percent of its points a listing has to have, None for no limit.
    share: float | None = None
    uncorrupted: bool = False
    # The rarity the player has chosen; rarity says which one counts, flasks and charms are never rare.
    wanted: str = RARE
    # The least item level, None for any. sockets, quality: the same of a base without modifiers.
    level: int | None = None
    sockets: int | None = None
    quality: int | None = None
    # The state before the rarity was changed, which a click back brings back (with_rarity).
    origin: "Search | None" = field(default=None, compare=False, repr=False)
    # What that change made of it (_chosen), None after loading: the same still means nothing else has changed since.
    turned: tuple | None = field(default=None, compare=False, repr=False)

    # What it says ------------------------------------------------------------------------------------------------------

    @property
    def record(self):
        return self.data.rail[self.entry]

    @property
    def slot(self):
        return self.data.slot_of.get(self.entry, "")

    @property
    def pool(self):
        return self.data.pool(self.entry, self.base)

    @property
    def exact_base(self):
        """The one base that is searched, "" for any."""
        return self.record.get("base") or self.base

    @property
    def snipe(self):
        return self.before is not None

    def __post_init__(self):
        # The usual rarity of the entry has one name, so two searches that look for the same are equal.
        if self.wanted != RARE and self.wanted not in self.rarities[1:]:
            object.__setattr__(self, "wanted", RARE)

    @property
    def rarities(self):
        """What the entry's items can be: flasks and charms are never rare, jewels never normal (none on the Trade site,
        29.12.2026)."""
        most = max(self.data.caps(self.entry, self.base))
        return tuple(kind for kind in RARITIES if (kind != RARE or most > 1) and (kind != NORMAL or not self.slot == "jewel"))

    @property
    def rarity(self):
        return self.wanted if self.wanted in self.rarities else self.rarities[0]

    @property
    def rare(self):
        return self.rarity == RARE

    @property
    def plain(self):
        """A base without modifiers is searched. The chosen ones wait until another rarity brings them back."""
        return self.rarity == NORMAL

    @property
    def lone(self):
        """One modifier a side, where the entry's items can have more."""
        return self.rarity == MAGIC and RARE in self.rarities

    @property
    def most_sockets(self):
        """The rune sockets the bases can have, an Exceptional one's additional one counted; 0 for none."""
        limit = SOCKET_LIMITS.get(self.record["category"])
        return limit + 1 + self._roomy if limit else 0

    @property
    def _roomy(self):
        """1 where a base has room for one more by itself: "+1 to maximum Sockets" of some swords."""
        names = (self.exact_base,) if self.exact_base else self.record.get("bases") or ()
        return int(any(MORE_SOCKETS in self.data.bases[name]["implicit"]["en"] for name in names))

    @property
    def refined(self):
        """Whether a normal base of the category can have a quality: weapons, armour, flasks and charms."""
        return bool(self.most_sockets) or self.slot in ("flask", "charm")

    @property
    def least_sockets(self):
        return min(self.sockets or 0, self.most_sockets) if self.plain else 0

    @property
    def least_quality(self):
        return (self.quality or 0) if self.plain and self.refined else 0

    def picks(self, side):
        return getattr(self, side).picks

    def musts(self, side):
        return tuple(pick for pick in self.picks(side) if pick.must)

    def rest(self, side):
        return tuple(pick for pick in self.picks(side) if not pick.must)

    def rows(self, side):
        """The chosen modifiers as the column lists them: the musts, then the rest."""
        return self.musts(side) + self.rest(side)

    def pick(self, side, mod):
        return next((pick for pick in self.picks(side) if pick.mod == mod), None)

    def own(self, mod):
        """The number of the modifier on the player's own item, None where it is not there."""
        return dict(self.mine).get(mod)

    @property
    def bans(self):
        """What "Ohne" lists."""
        return (CORRUPTED,) * self.uncorrupted + (() if self.plain else self.without)

    def room(self, side):
        """How many modifiers an item can have on the side."""
        most = self.data.caps(self.entry, self.base)[side == SUFFIX]
        return 1 if self.lone else most

    def full(self, side):
        """The musts fill the side: the rest is not searched."""
        return len(self.musts(side)) >= self.room(side)

    def possible(self, side):
        """The rest without modifiers that can never stand beside a must, and without those the other side counts."""
        if self.full(side):
            return ()
        taken = {self.data.group(self.pool, pick.mod) for pick in self.musts(side)}
        return tuple(pick for pick in self.rest(side) if self.data.group(self.pool, pick.mod) not in taken
                     and not self.counted_there(side, pick.mod))

    def counted_there(self, side, mod):
        """Whether the same stat is searched on the other side already (Rarity is prefix and suffix): the Trade site
        knows one sum of both and cannot ask for it twice."""
        there = PREFIX if side == SUFFIX else SUFFIX
        if any(self.data.same_filter(mod, pick.mod) for pick in self.musts(there)):
            return True
        return side == SUFFIX and any(self.data.same_filter(mod, pick.mod) for pick in self.possible(PREFIX)) \
            and self.need(PREFIX) > 0

    def limit(self, side):
        """The most of the rest an item can have beside the musts."""
        groups = {self.data.group(self.pool, pick.mod) for pick in self.possible(side)}
        return min(self.room(side) - len(self.musts(side)), len(groups))

    def need(self, side):
        """At least so many of the rest have to be there."""
        state = getattr(self, side)
        # With a choice left one of them is wanted, however many musts there are already.
        least = 1 if state.counted and len(self.possible(side)) > 1 else 0
        return min(self.limit(side), max(state.total - len(self.musts(side)), least))

    def searched(self, side, mod):
        """Whether the search asks for the modifier or gives points for it at all; the window dims the others."""
        pick = self.pick(side, mod)
        return pick is not None and (pick.must or pick in self.possible(side)
                                     and (self.need(side) > 0 or self.kind == WEIGHTED))

    def obstacle(self, side, mod):
        """Why the modifier cannot become a must: "full", or the id of the must it never stands beside. "" if it can."""
        pick = self.pick(side, mod)
        if pick is None or pick.must:
            return ""
        if self.full(side):
            return "full"
        group = self.data.group(self.pool, mod)
        return next((other.mod for other in self.musts(side) if self.data.group(self.pool, other.mod) == group), "")

    def offers(self, side="", text=""):
        """The modifiers "+ Mod" lists for the side, for "Ohne" (side "") those of both, without what is chosen already.
        text: what the player typed."""
        words = _fold(text).split()
        chosen = [pick.mod for key in ((side,) if side else SIDES) for pick in self.picks(key)]
        chosen += [] if side else self.without
        found, sides = [], () if self.plain else (side,) if side else SIDES
        for mod in (mod for key in sides for mod in self.data.pooled(self.pool, key)):
            if mod in chosen or not side and any(self.data.same_filter(mod, other) for other in (*chosen, *found)):
                continue
            if self._spelled(mod, words):
                found.append(mod)
        if not side and not self.uncorrupted and self._spelled(CORRUPTED, words):
            found.insert(0, CORRUPTED)
        return tuple(found)

    def _spelled(self, mod, words):
        """Whether all typed words are in its names or lines."""
        record = {"names": CORRUPTED_NAMES, "lines": {"de": (), "en": ()}} if mod == CORRUPTED else self.data.mods[mod]
        inside = _fold(" ".join((*record["names"], *record["lines"]["de"], *record["lines"]["en"])))
        return all(word in inside for word in words)

    def has_already(self, side, text):
        """Whether what the player typed is among the chosen modifiers of the list, which offers() leaves out."""
        words = _fold(text).split()
        chosen = [pick.mod for key in ((side,) if side else SIDES) for pick in self.picks(key)]
        return any(self._spelled(mod, words) for mod in (*chosen, *(() if side else self.bans)))

    @property
    def untouched(self):
        """The modifiers are still the template's (or none at all where the entry has no template)."""
        if self.mine or not self.template and self.record.get("templates"):
            return False
        fresh = replace(self, before=None).with_template(self.template)
        if self.snipe:
            fresh = fresh.with_snipe(True)
        return self.totals == fresh.totals and all(
            getattr(self, side) == getattr(fresh, side) or not (self.picks(side) or fresh.picks(side))
            for side in SIDES)

    # Clicks ------------------------------------------------------------------------------------------------------------

    def _with(self, side, **changes):
        return replace(self, **{side: replace(getattr(self, side), **changes)})

    def _picks(self, side, change):
        return self._with(side, picks=tuple(change(pick) for pick in self.picks(side)))

    def add(self, side, mod):
        """The modifier joins the rest. The first one there is wanted at once: "at least 1 of these"."""
        if self.pick(side, mod) or mod not in self.data.pooled(self.pool, side):
            return self
        state = getattr(self, side)
        least = self._decent(mod) if self.snipe else None
        changed = self._with(side, picks=(*state.picks, Pick(mod, least=least)))
        if not self.rest(side):
            changed = changed._with(side, total=len(self.musts(side)) + 1, counted=True)
        return replace(changed, without=tuple(other for other in self.without if not self.data.same_filter(mod, other)))

    def remove(self, side, mod):
        """The modifier goes; of a must its place goes with it, the number of the others stays."""
        pick = self.pick(side, mod)
        if pick is None:
            return self
        state = getattr(self, side)
        return self._with(side, picks=tuple(other for other in state.picks if other is not pick),
                          total=max(0, state.total - pick.must))

    def toggle_must(self, side, mod):
        """The switch in the row. Nothing happens where obstacle() names a reason."""
        if self.obstacle(side, mod):
            return self
        return self._picks(side, lambda pick: replace(pick, must=not pick.must) if pick.mod == mod else pick)

    def set_least(self, side, mod, least):
        """least: what the player typed (read_number), None for any roll. "20" of "20% reduced" is -20 on the site."""
        if least is not None and self.data.mods[mod].get("less"):
            least = -abs(least)
        return self._picks(side, lambda pick: replace(pick, least=least) if pick.mod == mod else pick)

    def step(self, side, change):
        """The − (-1) or the + (1) beside the number, between 0 and limit()."""
        if not self.limit(side):
            return self
        need = max(0, min(self.limit(side), self.need(side) + change))
        return self._with(side, total=len(self.musts(side)) + need, counted=need > 0)

    def exclude(self, mod):
        """The modifier must not be on the item. Chosen ones the site cannot tell from it go."""
        if mod == CORRUPTED:
            return replace(self, uncorrupted=True)
        if not self.data.side(self.pool, mod) or any(self.data.same_filter(mod, other) for other in self.without):
            return self
        changed = self
        for side in SIDES:
            for pick in self.picks(side):
                if self.data.same_filter(pick.mod, mod):
                    changed = changed.remove(side, pick.mod)
        return replace(changed, without=(*self.without, mod))

    def _bans(self):
        """What must not be there, as far as the entry's items can have it at all."""
        found = (self.data.twin(self.pool, "", mod)[1] for mod in self.without)
        return tuple(dict.fromkeys(mod for mod in found if mod))

    def include(self, mod):
        """Takes the modifier out of "Ohne"."""
        if mod == CORRUPTED:
            return replace(self, uncorrupted=False)
        return replace(self, without=tuple(other for other in self.without if other != mod))

    def set_total(self, key, least):
        """The chip of a total: another number, or None to switch it off."""
        if least is None:
            return replace(self, totals=tuple(row for row in self.totals if row[0] != key))
        if key in dict(self.totals):
            return replace(self, totals=tuple((name, least if name == key else old) for name, old in self.totals))
        return replace(self, totals=(*self.totals, (key, least)))

    def with_share(self, share):
        """How strong a listing has to be beside the player's own item, in percent; None or nothing switches it off."""
        if share is None or share <= 0:
            return replace(self, share=None)
        return replace(self, share=_plain(max(LEAST_SHARE, min(MOST_SHARE, share))))

    def with_price(self, unit, most=None):
        """unit: one of UNITS, "" for any price; most: the text of the field, None leaves it."""
        return replace(self, unit=unit if unit in UNITS else "", most=self.most if most is None else str(most).strip())

    def with_rarity(self, rarity):
        """Another rarity. What was there comes back with it as long as nothing else has changed in between."""
        if rarity not in self.rarities or rarity == self.rarity:
            return self
        if rarity == NORMAL:
            # The chosen modifiers wait as a rare item has them.
            return replace(self.with_rarity(self.rarities[0]), wanted=NORMAL)
        now, old = replace(self, wanted=self.rarities[0]) if self.plain else self, self.origin
        if now.rarity == rarity:
            return now
        if old is not None and old.rarity == rarity and now._chosen() == (self.turned or old._as(now.rarity)._chosen()):
            changed = replace(now, wanted=rarity, **{name: getattr(old, name) for name in CHOICE})
        else:
            changed = now._as(rarity)
            if rarity == RARE and old is not None and changed.entry == old.entry:
                changed = now._back_to(old, changed)
        return replace(changed, origin=replace(now, origin=None, turned=None), turned=changed._chosen())

    def _back_to(self, old, changed):
        """changed, this magic search as a rare one, with what the old rare one had to give up for it: its totals and
        the musts that had no place. What the player has changed since stays as it is."""
        if self.untouched:
            return changed
        # Another template, base or Snipe Mode since: the old one goes the same way first.
        if self.template != old.template:
            old = old.with_template(self.template)
        old = old.with_base(self.base).with_snipe(self.snipe)
        left, sides = old._as(self.rarity), {}
        for side in SIDES:
            state, picks, total = getattr(changed, side), [], getattr(old, side).total - getattr(left, side).total
            for pick in state.picks:
                was, then = old.pick(side, pick.mod), left.pick(side, pick.mod)
                if was and then:
                    pick = replace(pick, must=was.must if pick.must == then.must else pick.must,
                                   least=was.least if pick.least == then.least else pick.least)
                picks.append(pick)
            total -= sum(was.must and not then.must for was in old.picks(side)
                         if (then := left.pick(side, was.mod)) and not self.pick(side, was.mod))
            sides[side] = replace(state, picks=tuple(picks), total=max(0, state.total + total))
        before = changed.before
        if before is not None:
            before = old.before if self.before == left.before else replace(before, totals=old.before.totals)
        return replace(changed, **sides, before=before, totals=changed.totals or old.totals)._fitted(changed)[0]

    def _chosen(self):
        return self.entry, self.base, *(getattr(self, name) for name in CHOICE)

    def _as(self, rarity):
        """The same search for another rarity. An untouched template is filled in anew. Of the player's own choice the
        musts that have no place any more join the rest, and a rare item's totals are out of a magic one's reach."""
        changed = replace(self, wanted=rarity)
        if self.untouched:
            return changed.with_template(self.template)
        changed = changed._fitted(self)[0]
        if not changed.lone:
            return changed
        return replace(changed, totals=(), before=changed.before and replace(changed.before, totals=()))

    def with_level(self, level):
        """The least item level; None or nothing for any."""
        return replace(self, level=_whole(level, MOST_LEVEL))

    def with_sockets(self, sockets):
        return replace(self, sockets=_whole(sockets, MOST_SOCKETS))

    def with_quality(self, quality):
        return replace(self, quality=_whole(quality, MOST_QUALITY))

    def with_kind(self, kind):
        return replace(self, kind=kind if kind in KINDS else CLASSIC)

    def cleared(self):
        """Without any chosen modifier; what must not be there and the price stay."""
        return replace(self, template="", prefix=Side(), suffix=Side(), totals=(), before=None, mine=(), share=None)

    def with_template(self, template):
        """The template's modifiers and totals in place of the chosen ones, "" for none. Snipe Mode stays as it is."""
        plan = self.data.templates.get(template, {}) if template in self.record.get("templates", ()) else {}
        changed = replace(self, template=template if plan else "", before=None, mine=(), share=None,
                          totals=() if self.lone else tuple(self._fair(plan.get("totals")).items()),
                          **{side: self._planned(side, plan) for side in SIDES})
        chosen = [pick.mod for side in SIDES for pick in changed.picks(side)]
        changed = replace(changed, without=tuple(
            mod for mod in self._bans() if not any(self.data.same_filter(mod, other) for other in chosen)))
        return changed.with_snipe(True) if self.snipe else changed

    def _fair(self, totals):
        """A template's totals: meant for the strongest of the entry's bases, a weaker one that was chosen gets as much
        less of a defence as it has less of its own."""
        fair = dict(totals or {})
        own = self.data.bases.get(self.base, {}).get("defence") or {} if self.base else {}
        for key in fair.keys() & own.keys():
            best = max((self.data.bases[base].get("defence") or {}).get(key, 0) for base in self.record["bases"])
            if best > own[key]:
                fair[key] = int(fair[key] * own[key] / best)
        return fair

    def _planned(self, side, plan):
        """The Side a template (or its `snipe`) describes, as far as the entry's items can have it."""
        rows, least, pool = plan.get(side) or {}, plan.get("min") or {}, self.data.pooled(self.pool, side)
        must = [mod for mod in rows.get("must", ()) if mod in pool]
        rest = [mod for mod in rows.get("rest", ()) if mod in pool and mod not in must]
        room, need = self.room(side), rows.get("need", 0)
        return Side((*(Pick(mod, place < room, _number(least.get(mod))) for place, mod in enumerate(must)),
                     *(Pick(mod, False, _number(least.get(mod))) for mod in rest)),
                    min(len(must), room) + need, need > 0)

    def _allowed(self, state):
        """The Side without what the player does not want on the item."""
        picks = tuple(pick for pick in state.picks
                      if not any(self.data.same_filter(pick.mod, other) for other in self.without))
        gone = sum(pick.must for pick in state.picks) - sum(pick.must for pick in picks)
        return replace(state, picks=picks, total=state.total - gone)

    # Snipe Mode --------------------------------------------------------------------------------------------------------

    def _decent(self, mod):
        """The number Snipe Mode asks for: of a sum the player's own, no roll of a single line says what is much there."""
        own = self.own(mod) if self.data.summed(mod) else None
        return self.data.decent(self.pool, mod) if own is None else own

    def _good(self, pick):
        """The pick with a number for Snipe Mode. A template's own counts on the modifiers beside it: the one or two of a
        magic item have to be good by themselves."""
        good = self._decent(pick.mod)
        if pick.least is None or good is None or not self.lone:
            return pick if pick.least is not None else replace(pick, least=good)
        return replace(pick, least=(min if self.data.mods[pick.mod].get("less") else max)(pick.least, good))

    def with_snipe(self, on):
        """The template's strict numbers over the chosen modifiers; off brings back what was there, without taking back
        modifiers the player has added or removed since."""
        if bool(on) == self.snipe:
            return self
        if not on:
            return replace(self, before=None, totals=self.before.totals,
                           **{side: self._restored(side, getattr(self.before, side)) for side in SIDES})
        template = self.data.templates.get(self.template, {})
        strict, untouched = template.get("snipe") or {}, self.untouched
        changed = replace(self, before=Before(self.prefix, self.suffix, self.totals))
        for side in SIDES:
            state = (self._allowed(self._planned(side, strict)) if untouched and strict else
                     self._stricter(side, template, strict))
            state = replace(state, picks=tuple(map(self._good, state.picks)))
            changed = replace(changed, **{side: state})
        totals = {} if self.lone else self._fair(strict.get("totals"))
        kept = totals if untouched else {
            # A total the player has switched off stays off.
            key: max(least, totals.get(key, least)) for key, least in self.totals}
        given = tuple(pick.mod for side in SIDES for pick in changed.picks(side))
        return replace(changed, totals=tuple(kept.items()), before=replace(changed.before, given=given))

    def _stricter(self, side, template, strict):
        """The player's own choice with the strict numbers of the template where it has them."""
        state, plan, least = getattr(self, side), strict.get(side) or {}, strict.get("min") or {}
        known = {mod for key in SIDES for part in ("must", "rest") for mod in (template.get(key) or {}).get(part, ())}
        own = [pick.mod for pick in state.picks]
        # What the template wants in Snipe Mode only; what the player has thrown out of it stays out.
        more = [mod for part in ("must", "rest") for mod in plan.get(part, ())
                if mod not in known and mod not in own and mod in self.data.pooled(self.pool, side)
                and not any(self.data.same_filter(mod, other) for other in self.without)]
        picks, room = [], self.room(side) - len(self.musts(side))
        groups = {self.data.group(self.pool, pick.mod) for pick in self.musts(side)}
        for pick in (*state.picks, *map(Pick, more)):
            group = self.data.group(self.pool, pick.mod)
            if not pick.must and pick.mod in plan.get("must", ()) and room > 0 and group not in groups:
                pick, room = replace(pick, must=True), room - 1
                groups.add(group)
            wanted = _number(least.get(pick.mod))
            if wanted is None:
                wanted = self._decent(pick.mod)
            if pick.least is not None and wanted is not None:
                wanted = (min if self.data.mods[pick.mod].get("less") else max)(wanted, pick.least)
            picks.append(replace(pick, least=pick.least if wanted is None else wanted))
        total = len(plan.get("must", ())) + plan.get("need", 0) if plan else self._strict_total(side)
        return replace(state, picks=tuple(picks), total=max(state.total, total), counted=True)

    def _strict_total(self, side):
        """Without a template: every chosen modifier has to be there, as far as they fit. With both sides full one may
        be missing, six good ones out of six hardly exist."""
        wanted = {key: min(self.room(key), len(self.picks(key))) for key in SIDES}
        spare = side == PREFIX and min(wanted.values()) >= 3
        return wanted[side] - spare

    def _restored(self, side, before):
        now, given = getattr(self, side), self.before.given
        there = {pick.mod for pick in now.picks}
        old = tuple(pick for pick in before.picks if pick.mod in there or pick.mod not in given
                    and not any(self.data.same_filter(pick.mod, other) for other in self.without))
        new = tuple(Pick(pick.mod) for pick in now.picks if pick.mod not in given
                    and all(pick.mod != other.mod for other in before.picks))
        gone = sum(pick.must for pick in before.picks) - sum(pick.must for pick in old)
        total = max(0, before.total - gone)
        if new and all(pick.must for pick in old):
            total = len(old) + 1
        return Side(old + new, total, before.counted or bool(new))

    # Another base ------------------------------------------------------------------------------------------------------

    def with_base(self, base):
        """One of the entry's bases, "" for any."""
        if base and base not in self.record.get("bases", ()):
            return self
        changed = replace(self, base=base)
        return changed.with_template(self.template) if self.untouched else changed._fitted(self)[0]

    def gone_since(self, old):
        """Ids of the chosen modifiers of another state that this one no longer has, for lost_text() after with_base():
        a few bases have modifiers of their own."""
        now = [pick.mod for side in SIDES for pick in self.picks(side)] + [*self.without]
        return tuple(mod for mod in (*(pick.mod for side in SIDES for pick in old.picks(side)), *old.without)
                     if not any(self.data.same_filter(mod, other) for other in now))

    def switch(self, entry):
        """(the search on another rail entry, ids of the modifiers it cannot have). An untouched template gives way to
        the new entry's own, what the player has put together goes along as far as it can."""
        if entry == self.entry or entry not in self.data.rail:
            return self, ()
        templates = self.data.rail[entry].get("templates") or ()
        keeps = self.template if self.template in templates else ""
        moved = replace(self, entry=entry, base="")
        if self.untouched:
            return (moved.with_template(keeps or next(iter(templates), "")),
                    tuple(mod for mod in self.without if not self.data.twin(moved.pool, "", mod)[0]))
        return replace(moved, template=keeps)._fitted(self)

    def _fitted(self, old):
        """(the search with what its entry and base allow, ids of the modifiers that are gone)."""
        lost, changes = [], {}
        # The numbers of the player's own item move first: how high a modifier can be asked for hangs on them.
        mine = Counter()
        for mod, value in self.mine:
            mine[self.data.twin(self.pool, self.data.side(old.pool, mod), mod)[1] or mod] += value
        self = replace(self, mine=tuple(mine.items()))
        for name, holder in (("", self), ("before", self.before)):
            if holder is None:
                continue
            picks = {side: [] for side in SIDES}
            for side in SIDES:
                for pick in getattr(holder, side).picks:
                    place, mod = self.data.twin(self.pool, side, pick.mod)
                    if not place:
                        lost.append(pick.mod)
                    elif all(mod != other.mod for other in picks[place]):
                        # A saved number stays as the player typed it, on another base it is cut to what rolls there.
                        pick = replace(pick, mod=mod)
                        picks[place].append(pick if old.pool == self.pool else self._reachable(pick))
            sides = {}
            for side in SIDES:
                room, musts, groups = self.room(side), 0, set()
                for place, pick in enumerate(picks[side]):
                    group = self.data.group(self.pool, pick.mod)
                    if pick.must and (musts >= room or group in groups):
                        picks[side][place] = replace(pick, must=False)
                    elif pick.must:
                        musts += 1
                        groups.add(group)
                state = getattr(holder, side)
                gone = sum(pick.must for pick in state.picks) - sum(pick.must for pick in picks[side])
                sides[side] = replace(state, picks=tuple(picks[side]), total=max(0, state.total - max(0, gone)))
            totals = self._carried(holder.totals, old, bool(name) or not self.snipe)
            changes |= {"before": replace(self.before, **sides, totals=totals)} if name else {**sides, "totals": totals}
        lost += [mod for mod in self.without if not self.data.twin(self.pool, "", mod)[0]]
        return replace(self, without=self._bans(), **changes), tuple(dict.fromkeys(lost))

    def beyond(self, pick):
        """Whether it asks for more than a single modifier rolls here and more than the player's own item has: two of
        them give one stat there often (% Physical Damage, alone and beside Accuracy). A sum has no best roll."""
        best, own, less = self.data.best(self.pool, pick.mod), self.own(pick.mod), self.data.mods[pick.mod].get("less")
        if pick.least is None or best is None or self.data.summed(pick.mod):
            return False
        best = best if own is None else (min if less else max)(best, own)
        return pick.least < best if less else pick.least > best

    def _reachable(self, pick):
        """The pick with the weak end of the best tier where the items never roll as high as it asks."""
        less = self.data.mods[pick.mod].get("less")
        if not self.beyond(pick):
            return pick
        _, low, high = self.data.rolls(self.pool, pick.mod)[0]
        return replace(pick, least=_plain(max(low, high) if less else min(low, high)))

    def _carried(self, totals, old, solid):
        """The totals that make sense on the new entry: one the player has left as the template gave it takes the
        number of the new entry's template, or of the new base."""
        def given(search):
            plans = [search.data.templates.get(name, {}) for name in
                     dict.fromkeys((search.template, *(search.record.get("templates") or ()))) if name]
            found = {}
            for plan in plans:
                for key, least in search._fair((plan if solid else plan.get("snipe") or {}).get("totals")).items():
                    found.setdefault(key, least)
            return found
        same = old.entry == self.entry
        if same and old.base == self.base:
            return totals
        mine, theirs = given(self), given(old)
        return tuple((key, mine[key] if key in mine and least == theirs.get(key) else least) for key, least in totals
                     if same or key in mine)

    # The Trade site ----------------------------------------------------------------------------------------------------

    def _entries(self, pick, value):
        """One filter for each stat the modifier can be listed under."""
        option = self.data.mods[pick.mod].get("option")
        if option is not None:
            value = {"option": option}
        elif not value and self.data.summed(pick.mod):
            value = {"min": 1}  # a sum without a number is met by items that have none of it
        return [{"id": stat, **({"value": value} if value else {})} for stat in self.data.mods[pick.mod]["stats"]]

    def _bounds(self, pick):
        return {} if pick.least is None else {"max" if self.data.mods[pick.mod].get("less") else "min": pick.least}

    def _with_other_side(self, side, pick):
        """The pick of a side with the least number of its twin among the other side's rest, which it stands for: the
        site knows the sum of Rarity as prefix and as suffix only."""
        there = PREFIX if side == SUFFIX else SUFFIX
        twins = () if self.full(there) else [other.least for other in self.rest(there)
                                             if other.least is not None and self.data.same_filter(other.mod, pick.mod)]
        return replace(pick, least=_plain((pick.least or 0) + sum(twins))) if twins else pick

    def _conditions(self):
        """The groups of the musts, the counts and "Ohne", every stat in one of them only."""
        groups, single, used = [], {}, set()
        if self.plain:
            return groups

        def key(pick):
            return tuple(sorted(self.data.mods[pick.mod]["stats"])), self.data.mods[pick.mod].get("option")

        for pick in (pick for side in SIDES for pick in self.musts(side)):
            if known := single.get(key(pick)):
                # Prefix and suffix of one stat: the site knows their sum only.
                least = [one.least for one in (known, pick) if one.least is not None]
                pick = replace(known, least=_plain(sum(least)) if least else None)
            single[key(pick)] = pick
        plain = [entry for pick in single.values() for entry in self._entries(pick, self._bounds(pick))
                if len(self.data.mods[pick.mod]["stats"]) == 1]
        if plain:
            groups.append({"type": "and", "filters": plain})
        groups += [{"type": "count", "value": {"min": 1}, "filters": self._entries(pick, self._bounds(pick))}
                   for pick in single.values() if len(self.data.mods[pick.mod]["stats"]) > 1]
        used.update((stat, option) for stats, option in single for stat in stats)
        for side in SIDES:
            filters, mods = [], 0
            for pick in self.possible(side) if self.need(side) else ():
                stats, option = key(pick)
                if used.isdisjoint((stat, option) for stat in stats):
                    filters += self._entries(pick, self._bounds(self._with_other_side(side, pick)))
                    used.update((stat, option) for stat in stats)
                    mods += 1
            if filters:
                groups.append({"type": "count", "value": {"min": min(self.need(side), mods)}, "filters": filters})
        banned = {entry["id"]: entry for mod in self.without for entry in self._entries(Pick(mod), {})}
        # A few templates leave out a base of the kind that is no use to them; the site knows it by its implicit.
        for row in () if self.exact_base else self.data.templates.get(self.template, {}).get("without") or ():
            banned[row["stat"]] = {"id": row["stat"]}
        if banned:
            groups.append({"type": "not", "filters": [*banned.values()]})
        return groups

    def weights(self):
        """((stat id, points per unit), ...): the best roll of each chosen modifier is worth 100. Modifiers without a
        number and those that are better the lower they are give no points; what is not searched gives none either."""
        found, picks = {}, [pick for side in SIDES for pick in (*self.musts(side), *self.possible(side))]
        counted = IN_TOTAL_RESISTANCE if any(pick.mod == TOTAL_RESISTANCE for pick in picks) else ()
        for pick in picks:
            record, best = self.data.mods[pick.mod], self.data.best(self.pool, pick.mod)
            if best is None or best <= 0 or record.get("less") or record.get("option") is not None:
                continue
            for stat in record["stats"]:
                if stat in counted:
                    continue
                weight = round(PERFECT / best, 2)
                found[stat] = min(weight, found.get(stat, weight))
        return tuple(found.items())

    @property
    def scored(self):
        """Weighted Sum is chosen and there is something to add up."""
        return self.kind == WEIGHTED and not self.plain and bool(self.weights())

    def own_points(self):
        """The points of the player's own item in this search. Each stat counts once with all the item has of it, also
        where only one of two rows of it is chosen (Rarity): the Trade site adds up both. Of a modifier with several
        numbers there the item has one."""
        weights = dict(self.weights())
        if self.lone:
            # A magic item has one modifier on each side: only the best of the player's own counts there.
            best = dict.fromkeys(SIDES, 0)
            for mod, value in self.mine:
                points = min(PERFECT, weights.get(self.data.mods[mod]["stats"][0], 0) * value)
                side = self.data.side(self.pool, mod)
                best[side] = max(best.get(side, 0), points)
            return best[PREFIX] + best[SUFFIX]
        own = Counter()
        for mod, value in self.mine:
            own[self.data.mods[mod]["stats"][0]] += value
        return sum(weight * own[stat] for stat, weight in weights.items())

    def floor(self):
        """The points a listing needs, 0 for no limit."""
        if not self.share or self.kind != WEIGHTED:
            return 0
        return max(0, math.floor(round(self.own_points() * self.share / 100, 6)))

    def payload(self, rates=None):
        """The search for GGG's Trade site. rates: what currencies are worth (poe2_market.market_exchange_rates)."""
        record = self.record
        query = {"status": {"option": "securable"}}
        if self.exact_base:
            # The file has the names of the 1.0 client. Not market_trade_type: it turns the catalogue's 0.5 names into
            # these, and 1.0 has given some of them to another base (Greatbow and Double Limb Bow changed places).
            query["type"] = self.exact_base
        kinds = {"category": {"option": record["category"]}, "rarity": {"option": self.rarity}}
        if self.level:
            kinds["ilvl"] = {"min": self.level}
        if self.least_quality:
            kinds["quality"] = {"min": self.least_quality}
        filters = {"type_filters": {"filters": kinds}}
        # A base of its own has the defences of its kind anyway.
        kind = {} if self.exact_base else record.get("filters") or {}
        equipment = {key: dict(value) for key, value in kind.items()}
        for key, least in () if self.plain else self.totals:
            equipment[key] = {**equipment.get(key, {}), "min": least}
        if self.least_sockets:
            equipment["rune_sockets"] = {"min": self.least_sockets}
        if equipment:
            filters["equipment_filters"] = {"filters": equipment}
        if price := price_limit(self.unit, self.most, rates):
            filters["trade_filters"] = {"filters": {"price": price}}
        if self.uncorrupted:
            filters["misc_filters"] = {"filters": {"corrupted": {"option": "false"}}}
        stats, sort = self._conditions(), {"price": "asc"}
        if self.scored:
            floor = self.floor()
            stats.insert(0, {"type": "weight", "filters": [{"id": stat, "value": {"weight": weight}}
                                                           for stat, weight in self.weights()],
                             **({"value": {"min": floor}} if floor else {})})
            sort = {"statgroup.0": "desc"}
        query["stats"] = stats or [{"type": "and", "filters": []}]
        return {"query": {**query, "filters": filters}, "sort": sort}

    def url(self, league, rates=None):
        """The page "Angebote zeigen" opens. ValueError for a price that is none and without a league."""
        return market_trade_url(league, self.payload(rates))

    # Words -------------------------------------------------------------------------------------------------------------

    def title(self, language):
        """"EV/ES Helmet", or the base once there is only one."""
        if self.exact_base:
            return self.data.name(self.data.bases[self.exact_base], language)
        return self.data.name(self.record, language, "title")

    def template_name(self, language):
        """"" without a template."""
        return self.data.name(self.data.template(self.template, self.entry), language) if self.template else ""

    @property
    def art(self):
        """The name poe2_build_art.item_art_ref knows the picture by, or three of them."""
        return self.data.base_art(self.exact_base) if self.exact_base else self.record["art"]

    def least_text(self, side, mod, language):
        """"ab 80" in the row, "" for any roll."""
        pick = self.pick(side, mod)
        if pick is None or pick.least is None:
            return ""
        return f"{pair_text('ab', 'from', language)} {self.least_typed(side, mod, language)}"

    def least_typed(self, side, mod, language):
        """The number alone, as it stands in the field while the player changes it."""
        pick = self.pick(side, mod)
        return "" if pick is None or pick.least is None else self._typed(mod, pick.least, language)

    def own_typed(self, mod, language):
        """The number of the player's own item in the same way, "" where it has none."""
        own = self.own(mod)
        return "" if own is None else self._typed(mod, own, language)

    def _typed(self, mod, value, language):
        return number_text(abs(value) if self.data.mods[mod].get("less") else value, language)

    def adjustable(self, mod):
        """Whether the modifier has different rolls here, so that a least one makes sense."""
        return self.data.summed(mod) or self.data.best(self.pool, mod) != self.data.worst(self.pool, mod)

    def mod_tip(self, side, mod, language):
        """(the modifier as the game prints it, what it rolls here and what a click on the row does): a chosen one, one
        in the list of "+ Mod", or with side "" one of "Ohne"."""
        text = _writer(language)
        if mod == CORRUPTED:
            state = "verderbt" if language == "de" else "Corrupted"
            return display_label(CORRUPTED_NAMES, language), (
                text(f"Kein Angebot ist {state}. Mit × sind sie wieder erlaubt.",
                     "No listing is corrupted. × allows them again.") if self.uncorrupted else
                text(f"Klick: Das Item darf nicht {state} sein.", "Click: the item must not be corrupted."))
        title = self.data.mod_lines(self.pool, mod, language)
        if not side:
            return title, (text("Kein Angebot hat diesen Mod. Mit × ist er wieder erlaubt.",
                                "No listing has this mod. × allows it again.") if mod in self.without else
                           text("Klick: Das Item darf diesen Mod nicht haben.",
                                "Click: the item must not have this mod."))
        pick, body = self.pick(side, mod), []
        if own := self.own_typed(mod, language):
            own += text(" %", "%") if self.data.percent(mod) else ""
            body.append(text(f"Dein Item: {own}.", f"Your item: {own}."))
        body.append(text("Feuer, Kälte und Blitz zusammen, auch vom Implicit und von Runen.",
                         "Fire, cold and lightning together, also from the implicit and from runes.")
                    if self.data.summed(mod) else self.rolls_text(mod, language))
        if mod == MIXED_ACCURACY and pick and pick.must and self.snipe:
            body.append(text("Steht hier für den Mod, der % Physical Damage und Accuracy zusammen gibt.",
                             "Stands for the mod that gives % Physical Damage and Accuracy together."))
        if also := self.data.mods[mod].get("also", {}).get(self.pool):
            also = self.data.name({"names": also}, language)
            body.append(text(f"Bringt hier auch „{also}“ mit.", f"Comes with “{also}” here."))
        if pick and not self.searched(side, mod):
            other = self.obstacle(side, mod)
            if other == "full":
                body.append(text("Wird gerade nicht gesucht: Alle Plätze sind mit Muss belegt.",
                                 "Not searched right now: must-haves take every place."))
            elif other:
                other = self.data.mod_name(other, language)
                body.append(text(f"Wird gerade nicht gesucht: Ein Item hat nur ihn oder „{other}“.",
                                 f"Not searched right now: an item has only this one or “{other}”."))
            elif self.counted_there(side, mod):
                german, english = SIDE_NAMES[PREFIX if side == SUFFIX else SUFFIX]
                body.append(text(f"Zählt schon beim {german[0]} mit: Die Trade-Seite kennt nur die Summe aus beiden.",
                                 f"The {english[0]} counts it already: the Trade site only knows the sum of both."))
            else:
                body.append(text("Wird gerade nicht gesucht: Die Zahl darüber steht auf 0.",
                                 "Not searched right now: the number above is 0."))
        if pick and pick.least is not None:
            if self.beyond(pick):
                body.append(text("Ein einzelner Mod rollt hier nie so hoch, damit findest du kaum etwas.",
                                 "A single mod never rolls that high here, you will find next to nothing."))
            body.append(text("Klick: Mindestwert ändern.", "Click: change the least roll."))
        elif pick and self.adjustable(mod):
            body.append(text("Klick: Mindestwert setzen.", "Click: set the least roll."))
        elif not pick:
            body.append(text("Klick: dazunehmen.", "Click: add it."))
        return title, "\n".join(line for line in body if line)

    def rolls_text(self, mod, language):
        """"Beste Stufe: 100 bis 119." below the modifier's text, which has the whole range."""
        rolls, text = self.data.rolls(self.pool, mod), _writer(language)
        if not rolls or not self.adjustable(mod):
            return ""

        def span(ends):
            low, high = (number_text(end, language) for end in sorted(map(abs, ends)))
            return (low if low == high else f"{low} {text('bis', 'to')} {high}") + (
                text(" %", "%") if self.data.percent(mod) else "")
        best = span(rolls[0][1:])
        if self.data.paired(mod):
            every = span((self.data.worst(self.pool, mod), self.data.best(self.pool, mod)))
            return text(f"Gezählt wird die Mitte der beiden Zahlen, hier {every}. Beste Stufe: {best}.",
                        f"What counts is the middle of the two numbers, here {every}. Best tier: {best}.")
        return text(f"Beste Stufe: {best}.", f"Best tier: {best}.")

    def must_tip(self, side, mod, language):
        """The switch "Muss": what a click does, or why it is locked."""
        text, pick = _writer(language), self.pick(side, mod)
        title = text("Muss", "Must-have")
        if pick and pick.must:
            return title, text("Jedes Angebot hat diesen Mod. Klick: Er ist kein Muss mehr und zählt nur noch mit.",
                               "Every listing has this mod. Click: no longer a must-have, it only counts along.")
        reason = self.obstacle(side, mod)
        if reason == "full":
            room, (german, english) = self.room(side), SIDE_NAMES[side]
            return title, text(
                f"Geht gerade nicht: Mehr als {room} {german[room > 1]} hat das Item nicht. Nimm erst bei einem anderen "
                "das Muss weg.",
                f"Not possible right now: the item has no more than {room} {english[room > 1]}. Switch another "
                "must-have off first.")
        if reason:
            other = self.data.mod_name(reason, language)
            return title, text(f"Geht nicht zusammen mit „{other}“: Ein Item hat nur einen von beiden.",
                               f"Not together with “{other}”: an item has only one of the two.")
        return title, text("Klick: Das Item muss diesen Mod haben.", "Click: the item must have this mod.")

    def need_tip(self, side, language, change=0):
        """The number, or its − (-1) and + (1): what it means and why it goes no further."""
        text, need, limit = _writer(language), self.need(side), self.limit(side)
        others = len(self.possible(side)) or len(self.rest(side))
        if not others:
            return text("Keine weiteren Mods", "No other mods"), text("Mit „+ Mod“ nimmst du welche dazu.",
                                                                      "Add some with “+ Mod”.")
        title = text(f"Mindestens {need} von diesen {others}", f"At least {need} of these {others}")
        if not limit:
            return title, text("Keiner der übrigen Mods passt noch neben deine Muss-Mods.",
                               "None of the other mods fits beside your must-haves any more.")
        if change < 0 and need:
            return title, text("Klick: einer weniger muss drauf sein.", "Click: one fewer has to be there.")
        if change > 0 and need < limit:
            return title, text("Klick: einer mehr muss drauf sein.", "Click: one more has to be there.")
        body = text("So viele der übrigen Mods muss das Item mindestens haben, egal welche.",
                    "The item must have at least this many of the other mods, whichever they are.")
        if not need:
            body = (text("Die übrigen Mods geben nur Punkte, keiner muss drauf sein.",
                         "The other mods only give points, none has to be there.") if self.kind == WEIGHTED else
                    text("Die übrigen Mods werden so nicht gesucht. Mit + muss mindestens einer drauf sein.",
                         "The other mods are not searched like this. With + at least one has to be there."))
        elif need == limit and (change > 0 or not change):
            musts, free = len(self.musts(side)), self.room(side) - len(self.musts(side))
            german, english = SIDE_NAMES[side]
            if limit == free:
                body += " " + (text(f"Mehr geht nicht: Neben {musts} Muss {'ist' if free == 1 else 'sind'} nur "
                                    f"{free} {german[free > 1]} frei.",
                                    f"No more fit: beside {musts} must-have{'s' * (musts > 1)} there is room for {free} "
                                    f"{english[free > 1]} only.") if musts else
                               text(f"Mehr als {free} {german[free > 1]} hat das Item nicht.",
                                    f"The item has no more than {free} {english[free > 1]}."))
        return title, body

    def total_tip(self, key, language):
        """The chip of a total."""
        german, english = TOTAL_NAMES.get(key, (key, key))
        text, least = _writer(language), number_text(dict(self.totals).get(key, 0), language)
        if key == "crit":
            least += text(" %", "%")
        german_too, english_too = (", mit 20 % Qualität gerechnet", ", counted with 20% quality") if key in AT_QUALITY \
            else ("", "")
        return (german if language == "de" else english,
                text(f"Das ganze Item hat mindestens {least}{german_too}. Klick: ändern oder abschalten.",
                     f"The whole item has at least {least}{english_too}. Click: change it or switch it off."))

    def share_tip(self, language):
        """The chip that compares the listings with the player's own item."""
        text, points, floor = _writer(language), math.floor(round(self.own_points(), 6)), self.floor()
        title = text("Verglichen mit deinem Item", "Compared to your item")
        click = text("Klick: anderen Anteil eintragen. ×: abschalten.", "Click: enter another share. ×: switch it off.")
        if self.kind != WEIGHTED:
            body = text("Zählt nur mit Weighted Sum.", "Counts with Weighted Sum only.")
        elif floor:
            body = text(f"Der beste Roll eines Mods gibt {PERFECT} Punkte. Deins hat {points}, gesucht wird ab {floor}.",
                        f"The best roll of a mod gives {PERFECT} points. Yours has {points}, the search starts at {floor}.")
            if self.lone:
                body += "\n" + text("Ein magisches Item hat je Seite nur einen Mod, darum zählt von deinem dort auch nur der beste.",
                                    "A magic item has one mod a side, so only the best of yours counts there too.")
        else:
            body = text("Dein Item hat keinen der gewählten Mods, so gibt es nichts zu vergleichen.",
                        "Your item has none of the chosen mods, so there is nothing to compare.")
        return title, f"{body}\n{click}"

    def ban_name(self, mod, language):
        """The name of what "Ohne" lists."""
        return display_label(CORRUPTED_NAMES, language) if mod == CORRUPTED else self.data.mod_name(mod, language)

    def note(self, language):
        """What keeps the search from doing what its kind promises, "" if nothing does."""
        if self.kind == WEIGHTED and self.plain:
            return pair_text("Ohne Mods gibt es nichts zusammenzuzählen. Das billigste Angebot steht oben.",
                             "Without mods there is nothing to add up. The cheapest listing is on top.", language)
        if self.kind == WEIGHTED and not self.scored:
            return pair_text("Für Weighted Sum fehlt noch ein Mod mit einer Zahl.",
                             "Weighted Sum still needs a mod with a number.", language)
        return ""

    def level_tip(self, level, language):
        """(title, what a least item level is good for): the modifiers whose best tier needs a higher one."""
        text, tops = _writer(language), {}
        name = text("Gegenstandsstufe", "Item level")
        for side in SIDES:
            for mod in self.data.pooled(self.pool, side):
                if (top := self.data.top_level(self.pool, mod)) > (level or 0):
                    tops.setdefault(top, []).append(self.data.mod_name(mod, language))
        if not level:
            highest = max(tops, default=0)
            return name, text("Ist egal.", "Does not matter.") + (
                "\n" + text(f"Ab {highest} kann jeder Mod seine beste Stufe haben.",
                            f"From {highest} on every mod can have its best tier.") if highest > 1 else "")
        title = self.asked_level(level, language)
        if not tops:
            return title, text("Jeder Mod kann seine beste Stufe haben.", "Every mod can have its best tier.")
        lines = [text("Für die beste Stufe zu niedrig:", "Too low for the best tier of:")]
        for top in sorted(tops, reverse=True)[:LEVEL_LINES]:
            names = list(dict.fromkeys(tops[top]))
            more = len(names) - LEVEL_NAMES
            lines.append(f"{top}: {_listed(names[:LEVEL_NAMES] if more > 1 else names)}" + (
                text(f" und {more} weitere", f" and {more} more") if more > 1 else ""))
        if below := sum(len(set(tops[top])) for top in sorted(tops, reverse=True)[LEVEL_LINES:]):
            lines.append(text(f"Dazu {below} {'andere, die weniger brauchen' if below > 1 else 'anderer, der weniger braucht'}.",
                              f"And {below} other{'s that need' if below > 1 else ' that needs'} less."))
        return title, "\n".join(lines)

    def asked_level(self, level, language):
        return pair_text(f"Gegenstandsstufe ab {level}", f"Item level {level}+", language)

    def asked(self, language):
        """What the search wants of the item itself, in words: ["Itemlevel ab 82", ...]."""
        text, found = _writer(language), []
        if self.level:
            found.append(self.asked_level(self.level, language))
        if least := self.least_sockets:
            found.append(text(f"Runenplätze ab {least}", f"Rune sockets {least}+"))
        if least := self.least_quality:
            found.append(text(f"Qualität ab {least} %", f"Quality {least}%+"))
        return found

    def lost_text(self, lost, language):
        """The note after switch(): what the new base cannot have. "" if nothing is gone."""
        names = ", ".join(self.data.mod_name(mod, language) if mod in self.data.mods else mod for mod in lost)
        return names and pair_text(f"Gibt es hier nicht: {names}", f"Not possible here: {names}", language)

    def price_text(self, rates, language):
        """The note below the price: whether listings in other currencies are in it. "" for any price."""
        if not self.unit or not self.most:
            return ""
        try:
            limit = price_limit(self.unit, self.most, rates)
        except ValueError:
            return pair_text("Das ist keine Zahl.", "That is not a number.", language)
        if "option" in limit:
            return pair_text("Es kommen nur Angebote in dieser Währung. Günstigere in anderen Währungen fehlen.",
                             "Only listings in this currency come up. Cheaper ones in other currencies are missing.",
                             language)
        return pair_text("Angebote in anderen Währungen kommen mit, ungefähr umgerechnet.",
                         "Listings in other currencies are included, roughly converted.", language)


def price_limit(unit, most, rates=None):
    """GGG's price filter for "at most so much", over all currencies; {} for any price. Without Buildschmiede's market
    price of the currency it holds "option": the site then shows listings in this currency alone. ValueError for a
    price that is none."""
    if not unit or most in (None, ""):
        return {}
    limit = read_number(most)
    if unit not in UNITS or unit not in MARKET_PRICE_UNITS or limit is None or limit < 0:
        raise ValueError("invalid_price")
    if unit == "exalted":
        return {"max": limit}
    worth, basis = ((rates or {}).get(UNITS[name]) for name in (unit, "exalted"))
    if not worth or not basis:
        return {"option": unit, "max": limit}
    return {"max": math.ceil(Decimal(str(limit)) * Decimal(str(worth)) / Decimal(str(basis)) * PRICE_ROOM)}


def base_tip(data, base, language):
    """(the base's name, its whole implicit as in the game, the level and what else is special)."""
    record, text = data.bases[base], _writer(language)
    lines = []
    for line in (record.get("implicit") or {}).get("de" if language == "de" else "en") or ():
        # Lament Amulet grants one of more than forty skills.
        head, colon, listed = line.partition(": ")
        choice = listed.split(" / ")
        if len(choice) > 5:
            line = head + colon + ", ".join(choice[:3]) + text(f" oder eine von {len(choice) - 3} weiteren",
                                                             f" or one of {len(choice) - 3} others")
        lines.append(line.replace("—", "–"))
    if record.get("either"):
        lines = [text("Eins davon:", "One of these:"), *lines]
    prefixes, suffixes = record["caps"]
    if prefixes != suffixes:
        (german, english), (german_too, english_too) = SIDE_NAMES[PREFIX], SIDE_NAMES[SUFFIX]
        lines.append(text(f"Höchstens {prefixes} {german[prefixes > 1]} und {suffixes} {german_too[suffixes > 1]}",
                          f"At most {prefixes} {english[prefixes > 1]} and {suffixes} {english_too[suffixes > 1]}"))
    if record.get("levels"):
        lines.append(f"{text('Ab Level', 'From level')} {text(' oder ', ' or ').join(map(str, record['levels']))}")
    elif record.get("level"):
        lines.append(f"{text('Ab Level', 'From level')} {record['level']}")
    return data.name(record, language), "\n".join(lines)


def template_tip(data, template, entry, language):
    """(the template's name on the entry, what it is for and which bases it leaves out)."""
    record = data.template(template, entry)
    lines = [data.name(record, language, "hint")]
    if bases := [data.name(data.bases[row["base"]], language) for row in record.get("without") or ()]:
        lines.append(f"{pair_text('Nicht dabei', 'Left out', language)}: {', '.join(bases)}")
    return data.name(record, language), "\n".join(line for line in lines if line)


def entry_tip(data, entry, language):
    """A tile of the rail."""
    record = data.rail[entry]
    if record.get("base"):
        return base_tip(data, record["base"], language)
    number = len(record.get("bases") or ())
    body = pair_text("Welche Basis es ist, spielt keine Rolle.", "Any base will do.", language)
    if number > 1:
        body = pair_text(f"Alle {number} Basen zusammen. Eine bestimmte wählst du danach oben aus.",
                         f"All {number} bases together. Pick a certain one at the top afterwards.", language)
    return data.name(record, language, "title"), body


# Opening, saving --------------------------------------------------------------------------------------------------------

def open_entry(data, entry, kind=CLASSIC):
    """A new search on a rail entry, its first template filled in."""
    return Search(data, entry).with_kind(kind).with_template(next(iter(data.rail[entry].get("templates") or ()), ""))


def open_slot(data, slot, kind=CLASSIC):
    """A new search from the start page."""
    return open_entry(data, data.slots[slot]["rail"][0], kind)


ASKED = "level", "sockets", "quality"
# The rare search a magic one was made from (Search.origin).
ORIGIN = "origin"


def pack(search):
    """The search as a record for the preferences (SAVED_PREF)."""
    def side(state):
        return {"picks": [[pick.mod, int(pick.must), pick.least] for pick in state.picks], "total": state.total,
                "counted": int(state.counted)}

    record = {"entry": search.entry, "slot": search.slot, "base": search.exact_base, "template": search.template,
              **{name: side(getattr(search, name)) for name in SIDES}, "totals": dict(search.totals),
              "without": list(search.without), "unit": search.unit, "most": search.most, "kind": search.kind}
    if search.snipe:
        record["before"] = {**{name: side(getattr(search.before, name)) for name in SIDES},
                            "totals": dict(search.before.totals), "given": list(search.before.given)}
    # Only where they say something: is_saved() and forgotten() compare whole records, also those from before them.
    if search.mine:
        record["mine"] = [list(row) for row in search.mine]
    if search.share is not None:
        record["share"] = search.share
    if search.uncorrupted:
        record["uncorrupted"] = 1
    if search.wanted != RARE:
        record["rarity"] = search.wanted
    record |= {name: value for name in ASKED if (value := getattr(search, name)) is not None}
    if search.lone and search.origin is not None and search.origin.rarity == RARE:
        record[ORIGIN] = pack(search.origin)
    return record


def unpack(data, record):
    """The search of a record, without what the data no longer knows. None if nothing can be made of it."""
    if not isinstance(record, dict):
        return None

    def words(value):
        return value if isinstance(value, str) else ""

    entry, base = words(record.get("entry")), words(record.get("base"))
    if entry not in data.rail:
        # The entry has another name by now: the one with the same base.
        rail = data.slots.get(words(record.get("slot")), {}).get("rail", ())
        entry = next((name for name in rail if base and base in (data.rail[name].get("base"),
                                                                 *(data.rail[name].get("bases") or ()))), None)
        if entry is None:
            return None
    if base not in (data.rail[entry].get("bases") or ()):
        base = ""

    def side(value):
        value = value if isinstance(value, dict) else {}
        rows = [row for row in value.get("picks") or () if isinstance(row, list) and len(row) == 3
                and isinstance(row[0], str) and row[0] in data.mods] if isinstance(value.get("picks"), list) else []
        total = value.get("total")
        return Side(tuple(Pick(mod, bool(must), _number(least)) for mod, must, least in rows),
                    total if isinstance(total, int) and 0 <= total <= 12 else 0, bool(value.get("counted", True)))

    def totals(value):
        rows = value.items() if isinstance(value, dict) else ()
        return tuple((key, number) for key, least in rows
                     if key in TOTAL_NAMES and (number := _number(least)) is not None)

    def ids(value):
        rows = value if isinstance(value, list) else ()
        return tuple(dict.fromkeys(mod for mod in rows if isinstance(mod, str) and mod in data.mods))

    mine = record.get("mine")
    mine = {row[0]: number for row in (mine if isinstance(mine, list) else ())
            if isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and row[0] in data.mods
            and (number := _number(row[1])) is not None}
    before, template = record.get("before"), words(record.get("template"))
    if isinstance(before, dict):
        before = Before(*(side(before.get(name)) for name in SIDES), totals(before.get("totals")),
                        ids(before.get("given")))
    else:
        before = None
    search = Search(
        data, entry, base, template if template in (data.rail[entry].get("templates") or ()) else "",
        *(side(record.get(name)) for name in SIDES), totals(record.get("totals")), ids(record.get("without")),
        before=before, mine=tuple(mine.items()), uncorrupted=bool(record.get("uncorrupted")),
        wanted=words(record.get("rarity")) if record.get("rarity") in RARITIES else RARE)
    for name in ASKED:
        search = getattr(search, f"with_{name}")(_number(record.get(name)))
    search = search.with_share(_number(record.get("share")))
    most = record.get("most")
    search = search.with_price(words(record.get("unit")), words(most) if len(words(most)) <= 12 else "")
    search = search.with_kind(record.get("kind"))._fitted(search)[0]
    if search.lone and isinstance(record.get(ORIGIN), dict):
        rare = unpack(data, _bare(record[ORIGIN]))
        if rare is not None and (rare.entry, rare.rarity) == (search.entry, RARE):
            search = replace(search, origin=rare)
    return search


def saved_searches(data, prefs):
    """((record, search), ...) as "Gemerkt" lists them. A record nothing can be made of stays in the preferences."""
    return tuple((record, search) for record in _records(prefs) if (search := unpack(data, record)) is not None)


def remembered(prefs, search):
    """The new value of SAVED_PREF with this search first; one like it moves up."""
    record = pack(search)
    return [record, *(other for other in _records(prefs) if _bare(other) != _bare(record))]


def forgotten(prefs, record):
    """The new value of SAVED_PREF without the record (as saved_searches gave it)."""
    return [other for other in _records(prefs) if _bare(other) != _bare(record)]


def is_saved(prefs, search):
    return _bare(pack(search)) in map(_bare, _records(prefs))


def _bare(record):
    """The record without the search it was made from: with another one there it is still the same search."""
    return {key: value for key, value in record.items() if key != ORIGIN}


def _records(prefs):
    records = prefs.get(SAVED_PREF) if isinstance(prefs, dict) else None
    return [record for record in records if isinstance(record, dict)] if isinstance(records, list) else []
