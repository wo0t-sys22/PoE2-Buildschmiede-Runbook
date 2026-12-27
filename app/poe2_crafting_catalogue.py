"""Everything a base can carry and what puts it there, for the workbench's expert mode.

Without Tk; the website's modules/werkzeuge/crafting/wege.js counts the same way (katalog, wieDrauf). A player looks
at an item with a free place, picks "crit" and sees what brings it and how likely (feedback of 23.12.2026).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import poe2_crafting_engine as engine
import poe2_crafting_path as crafting

# Families that only steer other crafts, as in engine.wish_families.
SILENT = ("AbyssTargetMod", "PrefixSuffixAllowed")
STEPS = {"normal": "transmute", "magic": "augment", "rare": "exalt"}
ORB_OF = {"transmute": "Orb of Transmutation", "augment": "Orb of Augmentation", "regal": "Regal Orb",
          "exalt": "Exalted Orb"}
ROLLING = ("transmute", "augment", "regal", "exalt", "chaos")


@dataclass
class TierEntry:
    t: int
    family: str
    id: object
    level: int
    lines: tuple
    allowed: bool  # by the item level
    share: float | None = None


@dataclass
class Entry:
    """One modifier of one source; families that say the same stand together."""
    ids: list
    source: str
    side: str
    label: str  # English, the numbers as "#"
    tags: tuple
    tiers: list = field(default_factory=list)
    share: float | None = None  # of the next roll; None without a weight
    there: bool = False  # on the item
    blocked: bool = False  # another modifier of its kind is on the item

    @property
    def key(self):
        return self.source, self.side, self.label

    @property
    def best(self):
        return next((tier for tier in self.tiers if tier.allowed), None)


@dataclass
class Catalogue:
    step: str  # the plain orb the shares are for; "" where none fits
    free: dict  # side: whether the next roll can land there
    entries: list


def catalogue(item, db):
    """What can lie on the item's base. A share is the chance of the next plain orb; on a side without a free place it
    counts among its own, as if one were free."""
    info, rarity = engine.inspect(item, db), item["rarity"]
    step = STEPS.get(rarity, "")
    if rarity == "magic" and not (info["freePrefixes"] or info["freeSuffixes"]):
        step = "regal"
    try:
        plan = engine.prepare(item, db, step) if step else {}
    except engine.CraftError:
        plan = {}
    on = [row["group"] for row in item["mods"] if row["side"] and row["group"]]
    taken = frozenset().union(*(db.exclusive.get(ident, ()) for ident in on))
    found, rolls = {}, {"prefix": [], "suffix": []}
    for ident in db.profiles.get((db.bases.get(item["base"]) or {}).get("profile"), ()):
        family = db.family(ident)
        if not family or family["group"] in SILENT or family["side"] not in rolls:
            continue
        base = family["source"] == "Base"
        tiers = [tier for tier in family["tiers"] if not base or (tier.get("weight") or 0) > 0]
        if not tiers:
            continue
        label = " / ".join(crafting.generic(line) for line in tiers[0]["lines"])
        entry = found.setdefault((family["source"], family["side"], label),
                                 Entry([], family["source"], family["side"], label, tuple(family.get("tags") or ())))
        entry.ids.append(ident)
        busy = ident in on or bool(taken & db.exclusive.get(ident, frozenset()))
        entry.there = entry.there or ident in on
        entry.blocked = entry.blocked or busy
        for tier in tiers:
            each = TierEntry(tier["t"], ident, tier["id"], tier["ilvl"], tuple(tier["lines"]), tier["ilvl"] <= item["level"])
            entry.tiers.append(each)
            if each.allowed and base and not busy:
                rolls[family["side"]].append((each, tier.get("rollWeight") or None, (ident, str(tier["id"]), tier["t"])))
    free, together = {}, []
    inside = {(row["group"], str(row["tier"]["id"]), row["tier"]["t"]) for row in plan.get("pool", ())}
    for side, listed in rolls.items():
        now = [roll for roll in listed if roll[2] in inside]
        free[side] = bool(now)
        together += now
    for pool in [together, *(rolls[side] for side in rolls if not free[side])]:
        known = [weight for _tier, weight, _key in pool if weight]
        if not known or len(pool) - len(known) > crafting.UNKNOWN_SHARE * len(pool):
            continue
        average = sum(known) / len(known)
        total = sum(weight or average for _tier, weight, _key in pool)
        for tier, weight, _key in pool:
            if weight:
                tier.share = weight / total
    for entry in found.values():
        entry.tiers.sort(key=lambda tier: (tier.t, -tier.level))
        shares = [tier.share for tier in entry.tiers if tier.allowed]
        if shares and None not in shares:
            entry.share = sum(shares)
    return Catalogue(step, free, sorted(found.values(), key=lambda entry: (
        1 if entry.share is None else -entry.share, entry.label)))


def wish_of(entry, group=None, rank=None):
    """The wish for an entry: this tier or better, or any; whatever else brings the same modifier (`group`, the
    window's WishGroup of it) counts as well."""
    ids = list(dict.fromkeys([*entry.ids, *(group.ids if group and rank is None else ())]))
    wish = {"id": entry.ids[0]}
    if len(ids) > 1:
        wish["ids"] = ids
    if rank is not None:
        wish.update(rank=rank, minimum=True)
    return wish


@dataclass
class Way:
    names: tuple  # omens first
    status: str
    step: str
    chance: float | None
    about: bool
    risk: bool
    price: float | None
    guess: float = 0.  # to choose by where the chance is None, never shown

    @property
    def likely(self):
        """To compare the ways by: those with a chance first, the others by the guess."""
        return self.guess - 1 if self.chance is None else self.chance


def _pool_chance(item, db, action, wish):
    """Quality only moves values, not which modifier comes: without a smallest value the pool tells the chance."""
    try:
        plan = engine.prepare({**item, "omens": list(action.omens)}, db, action.step, action.grade, action.rule)
    except engine.CraftError:
        return None
    found, ids = [], wish.get("ids") or [wish["id"]]
    for branch in plan.get("branches") or [plan]:
        if not branch:
            found.append(0)
            continue
        rows, few = crafting._pool(branch)
        hits = [(weight, known) for ident, tier, weight, known in rows
                if ident in ids and engine.tier_eligible(tier, wish)]
        if not few or branch["count"] > 1 or not all(known for _weight, known in hits):
            return None
        found.append(sum(weight for weight, _known in hits) / sum(weight for *_, weight, _known in rows))
    return sum(found) / len(found) if found else None


def ways_to(item, db, wish, prices):
    """[Way] of every material that can bring this one modifier now, the surest first."""
    found = []
    for entry in crafting._candidates(item, db, [wish], engine.Plan()):
        action, setup = entry["action"], entry["status"] == "setup"
        (chance, guess), about = crafting._any(entry), entry["about"]
        if chance is None and action.step in ROLLING:
            chance = _pool_chance(item, db, action, wish)
            about = about and chance is None
        if chance == 0 and not setup:
            continue
        found.append(Way(entry["names"], entry["status"], action.step or "", chance, about,
                         bool(entry["risk"]), prices.of(entry["names"]), guess))

    def idle(way):
        """An omen that brings nothing for this modifier is not worth a line of its own."""
        return not way.risk and len(way.names) > 1 and any(
            other is not way and other.status == way.status and not other.risk and len(other.names) < len(way.names)
            and set(other.names) <= set(way.names) and other.likely >= way.likely - 1e-9
            for other in found)

    rank = lambda way: 3 if way.status == "setup" else 0 if way.chance == 1 else 1
    return sorted((way for way in found if not idle(way)), key=lambda way: (
        rank(way), way.risk, -way.likely, 1e9 if way.price is None else way.price,
        len(way.names)))
