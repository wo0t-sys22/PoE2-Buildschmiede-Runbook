"""The price check without trade (SSF, solo self-found): what a copied item is worth in your own game.

Data only, no window: read() turns the copied text into a Card, which every design of the check draws the same way. It
says what the item could still become (base and item level), which modifiers are worth keeping, which slots are free,
the next craft with its odds from the crafting core, where a unique or a Lineage Support drops and how well a unique
rolled. What the data does not prove stays empty (None or an empty tuple): a chance without published weights, a place
nobody confirmed. poe2_ssf_view draws it: in the price check behind its switch "Preis | Crafting", in SSF mode alone.
"""

from dataclasses import dataclass, field, replace
from functools import lru_cache
import re

import poe2_crafting_engine as engine
import poe2_crafting_path as crafting
from poe2_crafting_import import ImportProblem, read_item
from poe2_item_source import support_places, unique_places
from poe2_trade_interest import CHECK_SCORE, interest, tier_quality

PREF = "item_check_ssf"
# Fabi's design B "Mods zuerst" (Lagebericht L188, 22.12.2026) is built: the options show the switch.
CARD_READY = True

STRONG_SCORE = 7.2  # interest 3 at tier 3 or better; from CHECK_SCORE on a modifier is worth keeping
GRADES = ("strong", "useful", "weak")
# The orb that adds a modifier to an item of this rarity while a slot is free.
ADDING = {"normal": "transmute", "magic": "augment", "rare": "exalt"}
FROZEN = re.compile(r"^(?:(?:Twice )?Corrupted|(?:Doppelt )?Verderbt|Mirrored|Gespiegelt|Sanctified|Geheiligt)\s*$",
                    re.M | re.I)
UNIDENTIFIED = re.compile(r"^(?:Unidentified|Nicht identifiziert)\s*$", re.M | re.I)
SOCKETS = re.compile(r"^(?:Sockets|Fassungen):\s*\S", re.M | re.I)
QUALITY = re.compile(r"^(?:Quality|Qualität)[^:\n]*:\s*\+?\d", re.M | re.I)


def ssf_mode(prefs):
    """True while the price check shows this card and the Runbook sends nothing to GGG's Trade."""
    return CARD_READY and (prefs or {}).get(PREF) is True


def apply_ssf(prefs):
    """Closes GGG's Trade for the whole Runbook in SSF mode and opens it again without; at the start and on change."""
    from poe2_item_actions import set_trade_closed

    set_trade_closed(ssf_mode(prefs))


@dataclass(frozen=True)
class Mod:
    side: str        # "prefix" or "suffix"
    name: str        # short English name of the family, "Movement Speed"
    kind: str        # "explicit", "crafted", "fractured", "desecrated"
    lines: tuple     # English lines with the rolled values
    tier: int        # 1 is best
    tiers: int       # how many the family has
    grade: str       # one of GRADES
    place: int = -1  # which of the copied item's modifiers, as Card.whittled counts them


@dataclass(frozen=True)
class Goal:
    """A strong modifier the base can roll: its best tier at the item's level, and the level its tier 1 needs."""
    side: str
    name: str
    lines: tuple
    tier: int
    top_level: int


@dataclass(frozen=True)
class Base:
    key: str
    level: int               # item level
    drop_level: int          # the base drops from this level on
    goals: tuple = ()        # strong modifiers, the ones every build looks for
    better: str = ""         # armour only: the base of the same kind with the highest defences, "" if it is this one
    better_level: int = 0

    @property
    def missing(self):
        """Strong modifiers whose tier 1 needs a higher item level."""
        return tuple(goal for goal in self.goals if goal.tier > 1)

    @property
    def verdict(self):
        """"top": every strong modifier can roll tier 1 and no armour of its kind defends better; "good": tier 2 or
        better for all of them; "weak": the item level cuts more. "" without a strong modifier to go by."""
        if not self.goals:
            return ""
        worst = max(goal.tier for goal in self.goals)
        return "top" if worst == 1 and not self.better else "good" if worst <= 2 else "weak"


@dataclass(frozen=True)
class Step:
    """One craft. `chance` is the lowest and highest odds of a modifier worth keeping, `strong` of a strong one: equal
    when only one side can come, a span when the orb may add a prefix or a suffix, None while too many modifiers of the
    pool have no weight. `about`: a few of them have none and count like the others (poe2_crafting_path)."""
    names: tuple             # the currencies to use, English
    step: str
    chance: tuple | None = None
    strong: tuple | None = None
    sides: tuple = ()
    lines: tuple = ()        # what an essence adds for certain
    risk: float | None = None  # how often it removes a modifier worth keeping
    about: bool = False


@dataclass(frozen=True)
class Rolled:
    """A line of a unique that rolls within a range: its English text and the Roll (poe2_price_verdict)."""
    line: str
    roll: object


@dataclass(frozen=True)
class Card:
    kind: str                # "craft", "unique", "gem", "other"
    name: str
    base: Base | None = None
    rarity: str = ""
    mods: tuple = ()
    free: tuple | None = None    # (prefixes, suffixes) still free, all of them on a white base; None if unsure
    steps: tuple = ()
    places: tuple = ()
    state: str = ""          # "open", "done", "frozen", "unidentified", "unsure"
    salvage: bool = False    # the salvage bench takes it (quality or sockets) and nothing on it is worth keeping
    rolls: tuple = ()        # a unique's Rolled lines in the item's order
    unread: tuple = field(default=())
    whittled: object = None  # engine.Whittled: what an Omen of Whittling would take, None where that is not certain
    lines: tuple = ()        # the text line (from 0) each modifier begins on, by its place, with `whittled` only


# ---------------------------------------------------------------- modifiers

@lru_cache(maxsize=512)
def _category(base):
    from poe2_item_actions import _trade_category

    return _trade_category(base)


def _score(base, tier):
    if not tier["lines"]:
        return 0
    weight = max(interest(_category(base), engine.RANGE.sub("#", line)) for line in tier["lines"])
    return weight * weight * tier_quality(tier["t"])


def grade(base, tier):
    """How much a modifier tier helps on this base, by the interest table of the price check."""
    score = round(_score(base, tier), 3)
    return "strong" if score >= STRONG_SCORE else "useful" if score >= CHECK_SCORE else "weak"


def _mods(item, db):
    rows = []
    for place, row in enumerate(item["mods"]):
        if not row["group"]:
            continue
        family, tier = db.family(row["group"]), db.tier(row["group"], row["tier"], row.get("t"))
        rows.append(Mod(row["side"], family["name"], row["kind"], tuple(engine.row_lines(row, db)), tier["t"],
                        max(entry["t"] for entry in family["tiers"]), grade(item["base"], tier), place))
    return tuple(sorted(rows, key=lambda mod: (mod.side, GRADES.index(mod.grade), mod.tier)))


# ---------------------------------------------------------------- base

def _defences(key):
    from poe2_build_items import _items

    return sum(((_items().get(key) or {}).get("item") or {}).get("armour", {}).get(name, 0)
               for name in ("Armour", "Evasion", "EnergyShield"))


@lru_cache(maxsize=256)
def _best_base(key):
    """The released base of the same profile with the highest defences; "" for anything but armour."""
    db = engine.bench()
    own = db.bases[key]
    if own.get("type") not in engine.ARMOUR or not _defences(key):
        return ""
    rivals = [name for name, base in db.bases.items() if base.get("profile") == own.get("profile")
              and base.get("release", "released") == "released" and not base.get("hidden")
              and base.get("craftable") is not False and base.get("rarity") == own.get("rarity")]
    best = max(rivals, key=_defences, default=key)
    return best if _defences(best) > _defences(key) else ""


def base_info(item, db):
    base = db.bases[item["base"]]
    goals = []
    for ident in db.profiles.get(base.get("profile"), ()):
        family = db.family(ident)
        if not family or family["source"] != "Base":
            continue
        tiers = sorted((tier for tier in family["tiers"] if (tier.get("weight") or 0) > 0), key=lambda tier: tier["t"])
        if not tiers or grade(item["base"], tiers[0]) != "strong":
            continue
        reached = next((tier for tier in tiers if tier["ilvl"] <= item["level"]), None)
        if reached:
            goals.append(Goal(family["side"], family["name"], tuple(reached["lines"]), reached["t"], tiers[0]["ilvl"]))
    better = _best_base(item["base"])
    return Base(item["base"], item["level"], base.get("dropLevel") or 1,
                tuple(sorted(goals, key=lambda goal: (goal.side, goal.lines))), better,
                (db.bases[better].get("dropLevel") or 1) if better else 0)


# ---------------------------------------------------------------- craft

def _hit_shares(pool, base):
    """(share of the pool's weight on modifiers worth keeping, on strong ones, whether every weight is published), None
    if too many of its modifiers have none: the workbench's own weights (poe2_crafting_path)."""
    rows, few = crafting._pool({"pool": pool})
    total = sum(weight for *_, weight, _known in rows)
    if not few or not total:
        return None
    worth = [(grade(base, tier), weight) for _, tier, weight, _known in rows]
    return (sum(weight for value, weight in worth if value != "weak") / total,
            sum(weight for value, weight in worth if value == "strong") / total, all(known for *_, known in rows))


def odds(item, db, step, orb=0):
    """(chance of a modifier worth keeping, chance of a strong one, the sides it can come on, whether that is only about
    right) of one orb; a chance is (lowest, highest) or None.

    The weights compare modifiers of one side. An orb that may add either side therefore gets the span between its
    prefix and its suffix odds instead of one number."""
    try:
        plan = engine.prepare(item, db, step, orb)
    except engine.CraftError:
        return None, None, (), False
    spans, sides = [], set()
    known, about = True, False
    for branch in plan.get("branches") or [plan]:
        if not branch:
            continue
        by_side = {}
        for row in branch["pool"]:
            by_side.setdefault(db.family(row["group"])["side"], []).append(row)
        sides |= set(by_side)
        shares = [_hit_shares(pool, item["base"]) for pool in by_side.values()]
        if any(share is None for share in shares):
            known = False
            continue
        about = about or not all(share[2] for share in shares)
        spans.append([(min(values), max(values)) for values in zip(*(share[:2] for share in shares))])
    if not known or not spans:
        return None, None, tuple(sorted(sides)), False
    # Every modifier a Chaos Orb may take is equally likely: the mean over its branches.
    chance, strong = (tuple(sum(span[kind][end] for span in spans) / len(spans) for end in (0, 1)) for kind in (0, 1))
    return chance, strong, tuple(sorted(sides)), about


def _orb_steps(item, db, step, risk=None):
    """The plain orb first, then its Greater and Perfect grade where they do better at this item level."""
    steps = []
    for orb, prefix in enumerate(engine.GRADES[:len(engine.FLOORS[step])]):
        if not engine.can_apply(item, db, step, orb):
            continue
        chance, strong, sides, about = odds(item, db, step, orb)
        if steps and (chance is None or (chance, strong) == (steps[-1].chance, steps[-1].strong)):
            continue
        steps.append(Step((prefix + engine.BASIC[step],), step, chance, strong, sides, risk=risk, about=about))
    return steps


def _essences(item, db, limit=2):
    """Essences that turn the magic item rare with a modifier worth keeping for certain, the best tier first."""
    if item["rarity"] != "magic":
        return []
    found = []
    for action in engine.choices(item, db, "en"):
        if action.category != "Essences" or action.disabled or action.omens or not action.outcomes \
                or action.min_level > item["level"] or action.removes_existing:
            continue
        tiers = [db.tier(row["group"], row["tier"], row["rank"]) for row in action.outcomes]
        if any(tier is None or grade(item["base"], tier) == "weak" for tier in tiers):
            continue
        sides = tuple(sorted({db.family(row["group"])["side"] for row in action.outcomes}))
        sure = float(all(grade(item["base"], tier) == "strong" for tier in tiers))
        found.append((-min(_score(item["base"], tier) for tier in tiers), action.name,
                      Step((action.name,), "essence", (1.0, 1.0), (sure, sure) if sure or len(tiers) == 1 else None,
                           sides, tuple(tiers[0]["lines"]) if len(tiers) == 1 else ())))
    return [entry[2] for entry in sorted(found, key=lambda entry: entry[:2])[:limit]]


def next_steps(item, db):
    """What to use next, the recommended craft first; () when every further orb would risk more than it can add."""
    info = engine.inspect(item, db)
    if engine.locked(item, db) or info["freePrefixes"] is None:
        return ()
    step = ADDING[item["rarity"]]
    steps = _orb_steps(item, db, step)
    if not steps and item["rarity"] == "normal" and engine.can_apply(item, db, "alchemy"):
        # The Absent Amulet holds no modifier while magic: it goes straight to rare.
        steps = [Step((engine.BASIC["alchemy"],), "alchemy")]
    if item["rarity"] == "magic":
        # With a free slot the Augmentation comes first, a full one goes on to rare; an essence does that for certain.
        steps = [*(steps or _orb_steps(item, db, "regal")), *_essences(item, db)]
    if not steps and item["rarity"] == "rare":
        # Full: a Chaos Orb swaps one modifier at random, worth it only while most of them are weak.
        rows = engine.eligible_removals(item, db)
        kept = sum(grade(item["base"], db.tier(row["group"], row["tier"], row.get("t"))) != "weak" for row in rows)
        if rows and kept * 2 < len(rows):
            steps = _orb_steps(item, db, "chaos", kept / len(rows))
    return tuple(steps)


# ---------------------------------------------------------------- card

def _trade_item(raw):
    from types import SimpleNamespace

    from poe2_build_interchange import _pob_item
    from poe2_item_actions import trade_item

    try:
        return trade_item(_pob_item(SimpleNamespace(text=raw)))
    except (KeyError, TypeError, ValueError):
        return None


def _rolls(item):
    """How well a unique's lines rolled, in the order its card lists them; only those a high roll makes better."""
    from poe2_item_actions import market_trade_filters
    from poe2_price_verdict import rates_roll, unique_rolls

    rolls = unique_rolls(item)
    return tuple(Rolled(row.text, rolls[row.id]) for row in market_trade_filters(item)
                 if row.id in rolls and rates_roll(item, row, rolls[row.id]))


def _gem_card(item):
    from poe2_lexicon import catalogue, is_lineage_support

    ident, record = next(((key, row) for key, row in catalogue()["supports"].items() if row.get("name") == item.base),
                         ("", None))
    if record is None or not is_lineage_support(record):
        return Card("other", item.base)
    return Card("gem", item.base, places=support_places(ident))


def _headers(raw):
    """(prefixes, suffixes) by the headers of advanced text, None without them."""
    from poe2_item_actions import _advanced_affixes

    sides = _advanced_affixes(raw)
    return (sides.count("Prefix"), sides.count("Suffix")) if sides else None


def read(raw, db=None):
    """The card of a copied item, None if the text is no item. English or German: the text says it, whatever language
    the Runbook runs in."""
    db = db or engine.bench()
    raw = (raw or "").replace("\r\n", "\n")
    try:
        imported = read_item(raw, db)
    except ImportProblem as problem:
        if str(problem) == "empty":
            return None
        item = _trade_item(raw)
        if item is None:
            return None
        if item.unique:
            return Card("unique", item.unique, rarity="unique", places=unique_places(item.unique),
                        rolls=_rolls(item))
        return _gem_card(item) if item.gem_level is not None or not item.category else Card("other", item.base)
    # No advice on an item that still hides a modifier: the card counts its line with the unread ones.
    item, unread = imported.item, (*imported.hidden, *imported.unread)
    mods, whole = _mods(item, db), item
    item = {**item, "mods": [row for row in item["mods"] if row["group"]]}
    info = engine.inspect(item, db)
    free = (tuple(engine.limits(item, db, "rare") or (None, None)) if item["rarity"] == "normal"
            else (info["freePrefixes"], info["freeSuffixes"]))
    counted = _headers(raw)
    sure = (not unread and not imported.either and None not in free
            and (counted is None or counted == (info["prefixes"], info["suffixes"])))
    card = Card("craft", item["base"], base_info(item, db), item["rarity"], mods, free if sure else None,
                unread=unread)
    keep = any(mod.grade != "weak" for mod in mods) if mods else card.base.verdict != "weak"
    salvage = bool(SOCKETS.search(raw) or QUALITY.search(raw)) and not keep
    if UNIDENTIFIED.search(raw):
        return replace(card, free=None, state="unidentified")
    if FROZEN.search(raw):
        return replace(card, state="frozen", salvage=salvage)
    if imported.exact:
        # Also with a modifier still hidden: that one counts, though the card has no row for it.
        every = engine.inspect(whole, db)
        if counted == (every["prefixes"], every["suffixes"]):
            card = replace(card, whittled=engine.whittled(whole, db), lines=tuple(imported.places))
    if not sure:
        return replace(card, state="unsure")
    steps = next_steps(item, db)
    return replace(card, steps=steps, state="open" if steps else "done", salvage=salvage)
