"""The way from an item to the wanted one, what it costs and the ready recipes of the crafting workbench.

Without Tk. The workbench's tabs (poe2_crafting_window, poe2_crafting_tabs) read it: "Rezepte" and "Wunsch-Item" show
the whole way, "Schritt für Schritt" its next step, so all of them say the same.

find_path plays the craft through as if every step hit: it takes the best craft towards the open wishes for the chosen
budget, puts the wanted modifier on the item and goes on from there. Chances are the workbench's
(poe2_crafting_engine.route_info, the community's weights as PoE2DB shows them). Where that stays silent because a
modifier of either side may come or a few modifiers have no weight, odds() counts them all together and marks the
number as about right; a chance the weights do not give stays None and is never shown as a number. Prices are the
market's (Prices); a step without one makes the sum None.

After every outcome the way is worked out anew from what is on the item, with every material that works on it: the orbs
with their omens, essences and alloys, the bones of the Abyss and removing a modifier first. Where the wish has no place,
a craft that makes room counts with how likely it frees the right side, what it may take instead and what the next craft
costs then (_onward); worths() says what losing a modifier costs. A bone offers three modifiers at once, so an
item without a desecrated modifier is often better off with one than with an Exalted Orb (Fabi, 27.12.2026).

A craft from a normal base starts again when a step fails for good, so its sum is what the finished item costs on
average with all the bases that went wrong; an item that already carries something is only played through once.

Budgets (Fabi, 22.12.2026: the helper had suggested a Perfect Exalted Orb worth more than two Divine Orbs first, without
a word on its price): "cheap" spends least, however many bases it takes, "balanced" also saves bases, "best" takes the
highest chance that an item comes good at any price.
"""

from __future__ import annotations

import random
import re
from copy import deepcopy
from dataclasses import dataclass, field

import poe2_crafting_engine as engine

EXALTED, CHAOS, DIVINE = "Exalted Orb", "Chaos Orb", "Divine Orb"
BUDGETS = ("cheap", "balanced", "best")
# Modifiers that come another way than all others, and whose chance the community does not know: a wish of their own, also
# where a rolled one says the same ("Exposure Effect" on a Ring).
APART = engine.ABYSS
# The families a wish may be met by: rolled, by an essence, by a perfect essence or an alloy.
WISH_SOURCES = ("Base", "Essence", "Perfect Essence / Alloy", *APART)
MARKETS = ("Currency", "Essences", "Ritual", "Abyss", "Verisium", "Forgemarks")
MAX_STEPS = 12
UNVEIL = "Well of Souls"  # the action of unveil(); it needs no material
# Three modifiers wished for as one, any of them will do: most items only want some resistance to fill up.
ANY_RESISTANCE = "#% to Fire, Cold or Lightning Resistance"
RESISTANCES = ("#% to Fire Resistance", "#% to Cold Resistance", "#% to Lightning Resistance")
NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)?")
# What a failed try costs beside the materials already spent, in Exalted Orbs: the next normal base and the trouble.
# Only used to choose between crafts, never shown. "cheap" looks at the price alone.
LOSS = {"cheap": 0, "balanced": 5, "best": 5}
UNKNOWN_CHANCE = .15  # to choose between crafts whose chance the weights do not give
UNKNOWN_SHARE = .1  # so many modifiers of a pool may have no weight: they count like the others on average
# What a modifier the item carries beside its wishes is worth to the choice: how many Exalted Orbs it takes on average to
# bring it back, as far as buyers of the class ask for it (poe2_trade_interest). "cheap" looks at it less.
INTEREST = {0: 0, 1: .1, 2: .5, 3: 1}
MOST_WORTH = 3000  # the community's rarest modifiers have no real weight
SPECIAL_WORTH = 100  # one only an essence, an alloy or a bone gives, in Exalted Orbs
CLOSE = .1  # crafts whose cost differs by less are as good as each other: the prices and weights are no closer
PRECIOUS = 100  # from here on a modifier is named before a craft may take it
CARE = {"cheap": .25, "balanced": 1.5, "best": 1.5}  # losing one hurts more than its price: rather a craft that spares it
KINDS = {"Amulet": "amulet", "Ring": "ring", "Belt": "belt", "Body Armour": "chest", "Helmet": "helmet",
         "Gloves": "gloves", "Boots": "boots", "Shield": "shield", "Buckler": "shield", "Focus": "focus",
         "Quiver": "quiver", "Wand": "caster", "Staff": "caster", "Sceptre": "sceptre", "Jewel": "jewel"}
# Materials without a price of the day: only an order, never shown.
GUESSES = ((r"^Perfect Essence", 60), (r"^Perfect (?:Exalted|Chaos)", 800), (r"^Perfect ", 150), (r"^Omen of Light", 5000),
           (r"^Omen .*(?:Annulment|Erasure|Whittling)", 1500), (r"^Omen of Abyssal Echoes", 800), (r"^Omen .*Necromancy", 100),
           (r"^Omen ", 20), (r"^(?:Fracturing|Divine) Orb", 300), (r"^Orb of Annulment", 100),
           (r"^Greater (?:Exalted|Chaos)", 12), (r"^Chaos Orb", 12), (r"^Ancient ", 700), (r"^(?:Preserved|Altered) ", 40),
           (r"Alloy$", 20), (r"^Greater Essence", 3))


class Prices:
    """What the materials cost in Exalted Orbs, from the market's snapshots of the day."""

    def __init__(self, snapshots=()):
        self.values, self.timestamp, self.rates = {}, 0, {}
        for snapshot in snapshots:
            if snapshot is None:
                continue
            self.timestamp = max(self.timestamp, snapshot.timestamp or 0)
            for row in snapshot.rows:
                if row.variant or row.name in self.values:
                    continue
                value = 1 if row.name == EXALTED else snapshot.quote(row, EXALTED)
                if value:
                    self.values[row.name] = value
        self.rates = {name: self.values[name] for name in (CHAOS, DIVINE) if self.values.get(name)}
        if self.values:
            self.values.setdefault(EXALTED, 1)

    def __bool__(self):
        return bool(self.values)

    @property
    def omens(self):
        """Whether the omens' prices are among them; a category can still be on its way."""
        return any(name.startswith("Omen ") for name in self.values)

    def of(self, names):
        """The price of all the materials together, None when one has none."""
        found = [self.values.get(name) for name in names]
        return sum(found) if found and all(value is not None for value in found) else None

    def guess(self, names):
        """A price to choose by, also for materials the market does not list."""
        total = 0
        for name in names:
            value = self.values.get(name)
            if value is None:
                value = next((guess for pattern, guess in GUESSES if re.search(pattern, name)), 1)
            total += value
        return total

    def label(self, exalted, language="de"):
        """"11 Ex", "21 Chaos", "2,4 Div": in the unit the price reads best in, as everywhere in the Runbook
        (poe2_price_summary.shown_price); the views draw the unit as the currency's picture."""
        from poe2_market import format_price
        from poe2_price_summary import shown_price

        if exalted is None:
            return ""
        amount, unit = shown_price(exalted, EXALTED, {EXALTED: 1, **self.rates})
        return f"{format_price(amount, language, unit)} {({CHAOS: 'Chaos', DIVINE: 'Div'}).get(unit, 'Ex')}"


# Wishes -----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class WishGroup:
    """One modifier a player can wish for, whatever puts it on the item: "+# to maximum Life" as rolled and by essence."""
    id: str
    ids: tuple
    side: str
    label: str  # English, the numbers as "#"
    values: tuple  # the smallest value of each tier the item level allows, highest first; () for lines without one
    ranks: tuple  # (tier, its lines) instead, highest first, where a line has no single value
    weight: int  # the rolled tiers' weight at this level: 0 when only a material gives it
    source: str = ""  # one of APART, or "" for whatever else gives it


def generic(text):
    return NUMBER.sub("#", engine.RANGE.sub("#", text)).replace("+#", "#").strip()


def wish_groups(item, db):
    """Every modifier of the base one can wish for, those that say the same as one, rolled ones first by weight."""
    groups = {}
    for ident, family in engine.wish_families(item, db):
        if family["source"] not in WISH_SOURCES:
            continue
        tiers = [tier for tier in family["tiers"] if tier["ilvl"] <= item["level"]
                 and (family["source"] != "Base" or (tier.get("weight") or 0) > 0)]
        if not tiers:
            continue
        key = (family["side"], tuple(generic(line) for line in tiers[0]["lines"]),
               family["source"] if family["source"] in APART else "")
        groups.setdefault(key, []).append((ident, family, tiers))
    result = []
    for (side, lines, source), found in groups.items():
        found.sort(key=lambda entry: WISH_SOURCES.index(entry[1]["source"]))
        ident, family, tiers = found[0]
        single = all(engine.target_range(tier) for _, _, listed in found for tier in listed)
        values = tuple(sorted({engine.target_range(tier)[0] for _, _, listed in found for tier in listed},
                              reverse=True)) if single else ()
        ranks = () if single else tuple((tier["t"], tuple(tier["lines"])) for tier in tiers)
        weight = sum(tier.get("weight") or 0 for tier in tiers) if family["source"] == "Base" else 0
        result.append(WishGroup(ident, tuple(entry[0] for entry in found), side,
                                " / ".join(lines), values, ranks, weight, source))
    three = [group for group in result if group.label in RESISTANCES and group.weight]
    if len(three) == 3:
        result.append(WishGroup(three[0].id, tuple(ident for group in three for ident in group.ids), three[0].side,
                                ANY_RESISTANCE, tuple(sorted({value for group in three for value in group.values},
                                                             reverse=True)), (), sum(group.weight for group in three)))
    result.sort(key=lambda group: (not group.weight, -group.weight, group.label))
    return result


def wish_source(db, wish):
    """One of APART where only such a modifier fulfils the wish, else ""."""
    source = (db.family(wish["id"]) or {}).get("source", "")
    return source if source in APART else ""


def make_wish(group, value=None, rank=None):
    """The wish for a group: any value, at least a value or at least a tier."""
    wish = {"id": group.id}
    if rank is not None and group.ranks:
        # A tier counts in its own family: an essence numbers its tiers differently.
        wish.update(rank=rank, minimum=True)
        return wish
    if len(group.ids) > 1:
        wish["ids"] = list(group.ids)
    if value is not None and group.values:
        wish["value"] = value
    return wish


def wish_clash(wish, others, db):
    """The wish of `others` that can never share an item with `wish`, None when they fit together: the game keeps
    modifiers of one exclusion family apart (Bench.exclusive), such as the skill levels of Melee and of Minions on an
    amulet. A wish for one of several modifiers clashes only when none of them is left for it."""
    def fit(wishes, taken=frozenset()):
        if not wishes:
            return True
        keys = (db.exclusive.get(ident, frozenset()) for ident in wishes[0].get("ids") or (wishes[0]["id"],))
        return any(not taken & key and fit(wishes[1:], taken | key) for key in keys)

    for other in others:
        if not fit([wish, other]):
            return other
    if fit(others) and not fit([wish, *others]):
        return next((other for other in others if fit([wish, *(kept for kept in others if kept is not other)])),
                    others[0])
    return None


def find_group(item, db, words, groups=None):
    """The wish group a recipe names by its line's words ("Movement Speed"): the shortest line that holds them all,
    one the base rolls before one only a material gives, a desecrated or otherworldly one last."""
    wanted = words.casefold().split()
    found = [group for group in groups or wish_groups(item, db) if group.label == words or all(word in group.label.casefold() for word in wanted)]
    return min(found, key=lambda group: (group.label != words, bool(group.source), not group.weight,
                                            len(group.label))) if found else None


def reached(item, db, wishes):
    """[row or None] for each wish: the modifier that fulfils it, every modifier for one wish only. The narrower wish
    comes first: of "Fire Resistance" and "any resistance" the second stays open, it is the easier one."""
    fits = [[index for index, row in enumerate(item["mods"])
             if engine.wish_reached({**item, "mods": [row]}, db, wish)] for wish in wishes]
    taken = {}  # row: wish

    def place(wish, seen):
        for index in fits[wish]:
            if index not in seen:
                seen.add(index)
                if index not in taken or place(taken[index], seen):
                    taken[index] = wish
                    return True
        return False

    for wish in sorted(range(len(wishes)), key=lambda index: (len(wishes[index].get("ids") or "1"),
                                                              -(wishes[index].get("value") or 0))):
        place(wish, set())
    rows = {wish: item["mods"][index] for index, wish in taken.items()}
    return [rows.get(wish) for wish in range(len(wishes))]


# The way ----------------------------------------------------------------------------------------------------------

@dataclass
class Step:
    names: tuple  # the materials, omens first
    action: object
    status: str
    wishes: tuple  # the wishes this step can fulfil; () when it only prepares
    chance: float | None  # 0–1 of a try that hits one of them, None where the weights do not say
    about: bool  # the chance is only about right (odds)
    tries: int  # how often it can be tried on this item; 0: any number, each on a new base
    price: float | None  # of one try, in Exalted Orbs
    risk: bool
    before: dict = field(repr=False)
    after: dict = field(repr=False)
    safe: float = 1  # how likely it spares what is already on the item for a wish
    room: tuple = ()  # the wishes a craft makes room for: always one of status "setup", perhaps a Chaos Orb
    uses: float | None = None  # how many of its tries it takes on average, where that is not told by chance and tries
    safer: tuple = ()  # the materials that make the same room for certain, where this step only may
    at_risk: tuple = ()  # the item's best modifiers this step may take, the most precious first
    places: tuple = ()  # the places of all the modifiers of `before` one of which goes

    @property
    def average(self):
        """How many tries it takes on average, at most those the item allows; None without a chance."""
        if self.uses is not None:
            return self.uses
        if self.chance is None:
            return None
        if self.chance >= 1:
            return 1
        if not self.chance:
            return None
        return 1 / self.chance if not self.tries else (1 - (1 - self.chance) ** self.tries) / self.chance

    @property
    def cost(self):
        """What the tries on one item cost on average."""
        return None if self.price is None or self.average is None else self.price * self.average

    @property
    def hit(self):
        """How likely the step comes good on this item, all its tries together: 1 where every try takes a new base. One
        that takes a wished modifier away did not come good."""
        if self.chance is None:
            return None
        if self.status == "setup":  # it goes on until there is room
            return self.safe
        return self.safe * (1 if not self.tries else 1 - (1 - self.chance) ** self.tries)

    @property
    def sure(self):
        return self.chance == 1


@dataclass
class CraftPath:
    steps: list
    left: list  # wishes this way does not fulfil

    fresh: bool = True  # started from a normal base

    @property
    def chance(self):
        """How many of the items started this way come good; None without every step's chance."""
        product = 1
        for step in self.steps:
            if step.hit is None:
                return None
            product *= step.hit
        return product

    @property
    def about(self):
        """Whether the chance is only about right, as that of one step is."""
        return any(step.about for step in self.steps)

    @property
    def cost(self):
        """What the way costs on average (module text), None without every price and chance."""
        total, starts = 0, 1
        for step in reversed(self.steps):
            if step.cost is None or not step.hit:
                return None
            starts /= step.hit if self.fresh else 1
            total += step.cost * starts
        return total if self.steps else None

    @property
    def once(self):
        """What the materials cost used once each, for a way whose average is not known."""
        prices = [step.price for step in self.steps]
        return sum(prices) if prices and all(price is not None for price in prices) else None

    @property
    def bases(self):
        """How many normal bases a finished item takes on average."""
        return max((step.average or 1 for step in self.steps if not step.tries),
                   default=int(self.fresh and bool(self.steps))) / (self.chance or 1)

    @property
    def difficulty(self):
        """"easy", "medium" or "hard", by how many items come good and how many bases the first modifier takes. An item
        one already has is the only one: it counts how likely that one comes good."""
        if self.left or any(step.risk for step in self.steps):
            return "hard"
        if not self.fresh:
            chance = UNKNOWN_CHANCE if self.chance is None else self.chance
            return "easy" if chance >= .5 else "medium" if chance >= .1 else "hard"
        bases = self.bases / (UNKNOWN_CHANCE if self.chance is None else 1)
        return "easy" if bases <= 25 else "medium" if bases <= 150 else "hard"

    def shopping(self):
        """[(material, amount)] in the order they are needed, the amounts whole orbs: on average, every new start
        counted; one each where a chance is not known."""
        amounts, starts = {}, 1
        for step in reversed(self.steps):
            starts /= (step.hit or 1) if self.fresh else 1
            for name in step.names:
                amounts[name] = amounts.get(name, 0) + (step.average or 1) * starts
        order = list(dict.fromkeys(name for step in self.steps for name in step.names))
        return [(name, max(1, round(amounts[name]))) for name in order]


def _side(db, wish):
    return (db.family(wish["id"]) or {}).get("side")


def _pool(branch):
    """([(family id, tier, weight)], all known) of a pool: a modifier without a weight counts like the others on average,
    as long as few of them have none (UNKNOWN_SHARE)."""
    weights = [row["tier"].get("rollWeight") or None for row in branch["pool"]]
    known = [weight for weight in weights if weight]
    average = sum(known) / len(known) if known else 1
    few = bool(known) and len(weights) - len(known) <= UNKNOWN_SHARE * len(weights)
    return [(row["group"], row["tier"], weight or average, weight is not None)
            for row, weight in zip(branch["pool"], weights)], few


def odds(item, db, action, *wishes):
    """(chance of 0–1 or None, about, guess) that the action puts the wish on the item, or one of several: the
    workbench's own number where it gives one, else counted over the whole pool (module text). The guess is for choosing
    between crafts only: a modifier without a weight counts little there, so an unknown never beats a known chance by
    luck."""
    if len(wishes) == 1:
        exact = engine.route_info(item, db, action, wishes[0], "en")["chance"]
        if exact is not None:
            return exact / 100, False, exact / 100
    if action.step == "bone":
        return _offered(item, db, action, wishes)
    if action.step not in ("transmute", "augment", "regal", "exalt", "chaos") or item.get("quality"):
        return None, True, UNKNOWN_CHANCE
    try:
        plan = engine.prepare(item, db, action.step, action.grade, action.rule)
    except engine.CraftError:
        return None, True, 0
    found, sure = [], True
    for branch in plan.get("branches") or [plan]:
        if not branch:
            found.append(0)
            continue
        rows, few = _pool(branch)
        sure = sure and few and branch["count"] == 1
        hits = 0
        for ident, tier, weight, known in rows:
            shares = [engine._fraction(tier, wish) for wish in wishes if ident in (wish.get("ids") or [wish["id"]])
                      and engine.tier_eligible(tier, {**wish, "value": None})]
            if shares:
                # A roll that is enough for the higher value is enough for the lower one as well.
                sure = sure and known and None not in shares
                hits += weight * max(share or 0 for share in shares) * (1 if known else .1)
        found.append(hits / sum(weight for *_, weight, _known in rows))
    chance = sum(found) / len(found)
    return (chance if sure else None), True, chance


def _miss(groups, first=None):
    """How likely none of three offers of the Well of Souls hits: they are drawn one after the other, each exclusion
    group once. `groups` is [(weight, weight of what hits)], `first` those of the first offer where an omen decides it."""
    total, hits = sum(weight for weight, _hit in groups), sum(hit for _weight, hit in groups)
    start = first or groups
    whole, missed = sum(weight for weight, _hit in start), 0
    for one, (weight, hit) in enumerate(start):
        if weight <= hit:
            continue
        gone, good = groups[one]
        rest, left = total - gone, hits - good
        if rest <= 0:
            missed += (weight - hit) / whole
            continue
        second = 0
        for other, (each, own) in enumerate(groups):
            if other == one or each <= own:
                continue
            last = rest - each
            second += (each - own) / rest * (1 - (left - own) / last if last > 0 else 1)
        missed += (weight - hit) / whole * second
    return min(1, max(0, missed))


def _hides(item, db, action):
    """([(side, the item without the hidden modifier)], floor) of a bone or of UNVEIL; without any side where the bone
    has nothing to do or fills the whole item (Omen of Putrefaction)."""
    if action.name == UNVEIL:
        return _hidden(item), 0
    plan = engine._bone_plan(item, db, engine._base(item, db), action.name, action.rule)
    return (plan["branches"](), plan["floor"]) if plan and "branches" in plan else ([], 0)


def _offered(item, db, action, wishes, echo=False):
    """odds() of a bone: that one of its three offers fulfils a wish, `echo` with a second look at three others. The
    weights are those the simulator and the Well of Souls helper draw by (engine.reveal_weights); for the guess a tier
    without one counts like the others on average. The chance stays None where one of those or a modifier of the Abyss
    has to come, or where many of what the base rolls have none (UNKNOWN_SHARE): the others would look like certain."""
    hides, floor = _hides(item, db, action) if engine._base(item, db) else ([], 0)
    if not hides:
        return None, True, 0
    special, shown, guessed, sure = action.rule.get("abyssTag") or "", [], [], True
    for side, draft in hides:
        rows = engine.reveal_weights(engine._reveal_pool(draft, db, side, floor, action.name.startswith("Altered ")))
        rolled = [row["tier"] for row in rows if row["source"] == "Base"]
        known = [tier["weight"] for tier in rolled if tier.get("rollWeight")]
        average = sum(known) / len(known) if known else 1
        few = sum(not tier.get("rollWeight") for tier in rolled) <= UNKNOWN_SHARE * len(rolled)
        for found, unknown in ((shown, None), (guessed, average)):
            groups, tagged = {}, {}
            for row in rows:
                tier, ident = row["tier"], row["group"]
                weight = unknown if unknown and row["source"] == "Base" and not tier.get("rollWeight") else tier["weight"]
                share = max((engine._fraction(tier, wish) or 0 for wish in wishes
                             if ident in (wish.get("ids") or [wish["id"]]) and engine.tier_eligible(tier, wish)), default=0)
                sure = sure and not (share and not (few and tier.get("rollWeight")))
                key = db.family(ident)["group"]
                for kept in (groups, tagged):
                    old = kept.get(key, (0, 0))
                    kept[key] = old if kept is tagged and special not in row["tags"] else (old[0] + weight, old[1] + weight * share)
            if not any(hit for _weight, hit in groups.values()):
                found.append(0)  # exactly: a rest of the rounding is no chance
                continue
            missed = _miss(list(groups.values()), list(tagged.values()) if special and any(w for w, _h in tagged.values()) else None)
            found.append(1 - missed ** (2 if echo else 1))
    chance, guess = (sum(found) / len(found) if found else 0 for found in (shown, guessed))
    return (chance if sure else None), True, guess


def _hidden(item):
    """[(side, the item without it)] of the modifier the item hides, [] where it hides none or several."""
    places = [index for index, row in enumerate(item["mods"]) if row.get("pendingReveal")]
    return [(item["mods"][places[0]]["side"], {**item, "pending": None, "mods": [
        row for index, row in enumerate(item["mods"]) if index != places[0]]})] if len(places) == 1 else []


def unveil(item, db):
    """The Well of Souls for an item that came with a hidden modifier: its offers are drawn there. None without one."""
    if not _hidden(item) or engine.sealed(item):
        return None

    def apply(rng):
        draft = {**deepcopy(item), "omens": []}
        if not draft.get("pending") and not engine._next_reveal(draft, db, {"currency": "", "floor": 0}, rng):
            raise engine.CraftError("unavailable")
        return draft

    return engine.Action("Abyss", UNVEIL, "bone", "", apply)


def outcomes(item, db, action):
    """What a craft can do, for the workbench's "Was kommen kann": ("add" or "lose", [(side, English line with "#",
    share of 0–1 or None)], about), the likeliest first. Empty where only the material's own text says it. A bone names
    what only it can bring ("abyss")."""
    if action.outcomes:
        found = []
        for out in action.outcomes:
            tier = db.tier(out["group"], out["tier"], out["rank"])
            if tier:
                found.append(((db.family(out["group"]) or {}).get("side", ""), " / ".join(tier["lines"]),
                              1 if len(action.outcomes) == 1 else None))
        return "add", found, False
    if action.step == "annul":
        rows = engine.eligible_removals(item, db, action.rule)
        count = min(len(rows), (action.rule or {}).get("count") or 1)
        return "lose", [(row["side"], " / ".join(engine.row_lines(row, db)), count / len(rows)) for row in rows], False
    if action.step == "bone":
        return "abyss", _abyss(item, db, action), False
    if action.step not in ("transmute", "augment", "regal", "exalt", "chaos", "alchemy"):
        return "add", [], False
    try:
        plan = engine.prepare(item, db, action.step, action.grade, action.rule)
    except engine.CraftError:
        return "add", [], False
    shares, sure = {}, True
    branches = [branch for branch in plan.get("branches") or [plan] if branch]
    for branch in branches:
        rows, few = _pool(branch)
        sure = sure and few
        total = sum(weight for *_, weight, _known in rows)
        for ident, _tier, weight, known in rows:
            family = db.family(ident)
            key = family["side"], " / ".join(generic(line) for line in family["tiers"][0]["lines"])
            entry = shares.setdefault(key, [0, True])
            entry[0] += weight / total / len(branches)
            entry[1] = entry[1] and known
    several = any(branch["count"] > 1 for branch in branches)
    found = [(side, line, share if sure and known and not several else None)
             for (side, line), (share, known) in shares.items()]
    order = {key: share for key, (share, _known) in shares.items()}
    found.sort(key=lambda row: -order[row[0], row[1]])
    return "add", found, True


def _abyss_rows(item, db, action, level=None):
    """(side, row) of the modifiers of the Abyss a bone can bring, those of an item of a higher level on demand."""
    if action.rule.get("all"):  # the Omen of Putrefaction empties the item first
        bare = {**item, "mods": [row for row in item["mods"] if row["kind"] == "fractured"]}
        hides, floor = [(side, bare) for side in action.sides], action.min_level
    else:
        hides, floor = _hides(item, db, action)
    for side, draft in hides:
        for row in engine._reveal_pool({**draft, "level": level or draft["level"]}, db, side, floor,
                                       action.name.startswith("Altered ")):
            if row["source"] in APART:
                yield side, row


def _abyss(item, db, action):
    """outcomes() of a bone: the modifiers of the Abyss it can bring, without a share, as nobody knows it. First those
    this very craft is for: of the lich its omen calls, of another world with an Altered bone."""
    special, found = action.rule.get("abyssTag") or "", {}
    for side, row in _abyss_rows(item, db, action):
        key = side, " / ".join(generic(line) for line in row["tier"]["lines"])
        first = special in row["tags"] if special else row["source"] == "Otherworldly"
        found[key] = found.get(key) or first
    return [(side, line, None) for side, line in sorted(found, key=lambda key: not found[key])]


def abyss_level(item, db, action):
    """From which item level on a bone brings modifiers of the Abyss, None where it does on this item or never."""
    first = min((row["tier"]["ilvl"] for _side, row in _abyss_rows(item, db, action, 100)), default=0)
    return first if first > item["level"] else None


def _candidates(item, db, wishes, plan):
    """[{action, names, status, risk, hits: [(index, wish, chance or None, estimate)], threatened, together, room}] of
    every craft that can bring one of the wishes closer, the wishes of one craft together. `room` are the places of the
    modifiers whose loss makes room (status "setup"); its chance says how often one of them goes."""
    current = engine.choices(item, db, "en")
    states = engine._actions_for_omens(item, db, current, plan, "en")
    found = {}
    for index, wish in enumerate(wishes):
        for route in engine.compare(item, db, wish, current, plan, "en", states):
            action = route["action"]
            if (action.rule or {}).get("count") == 2:
                continue
            setup = route["status"] == "setup"
            state = {**item, "omens": list(action.omens)} if action.omens else item
            info = engine.route_info(state, db, action, wish, "en")
            if setup:
                chance, about = len(route["room"]) / len(info["threatened"]), False
                guess = chance
            else:
                chance, about, guess = ((1, False, 1) if route["status"] in ("guaranteed", "reveal")
                                        else odds(state, db, action, wish))
            key = (action.ident or action.name, tuple(sorted(action.omens)), setup)
            entry = found.setdefault(key, {"action": action, "names": tuple(route["names"]), "status": route["status"],
                                           "risk": route["risk"], "hits": [], "threatened": info["threatened"], "about": False,
                                           "together": None, "state": state, "room": {}})
            entry["about"] = entry["about"] or about
            entry["hits"].append((index, wish, chance, guess))
            entry["risk"] = entry["risk"] or route["risk"]
            if setup:
                entry["room"][index] = route["room"]
    for entry in list(found.values()):
        hits, state = entry["hits"], entry["state"]
        if entry["status"] == "setup":
            continue
        ids = [set(wish.get("ids") or [wish["id"]]) for _index, wish, *_ in hits]
        if entry["action"].step == "bone" and len(hits) > 1:
            chance, _about, guess = odds(state, db, entry["action"], *(wish for _index, wish, *_ in hits))
            entry["together"] = chance, guess
        elif any(first & second for place, first in enumerate(ids) for second in ids[:place]):
            # Wishes the same modifiers fulfil ("any resistance" twice, or beside Fire Resistance) share those rolls.
            chance, _about, guess = odds(state, db, entry["action"], *(wish for _index, wish, *_ in hits))
            if entry["action"].step not in ("transmute", "augment", "regal", "exalt", "chaos"):
                chances = [hit[2] for hit in hits]
                chance, guess = None if None in chances else max(chances), max(hit[3] for hit in hits)
            entry["together"] = chance, guess
        if (entry["action"].step == "bone" and engine.ECHO in db.currencies and "Ritual" in plan.enabled
                and not entry["action"].rule.get("abyssTag")):
            # The same bone with a second look at the Well of Souls.
            chance, _about, guess = _offered(state, db, entry["action"], [wish for _index, wish, *_ in hits], echo=True)
            found[entry["names"], engine.ECHO] = {
                **entry, "names": (*entry["names"][:-1], engine.ECHO, entry["names"][-1]), "together": (chance, guess)}
    for entry in found.values():
        entry.pop("state", None)
    return list(found.values())


def _any(entry):
    """(chance or None, guess) that a try hits one of the craft's wishes."""
    if entry["together"]:
        chance, guess = entry["together"]
        return None if chance is None else min(1, chance), min(1, guess)
    chances, guesses = zip(*(hit[2:] for hit in entry["hits"]))
    return None if None in chances else min(1, sum(chances)), min(1, sum(guesses))


_WEIGHTS = {}  # (profile, side, item level): the weight of all modifiers the base rolls there


def _weight(item, db, side):
    key = (db.bases.get(item["base"]) or {}).get("profile"), side, item["level"]
    if key not in _WEIGHTS:
        _WEIGHTS[key] = sum(tier.get("weight") or 0 for ident in db.profiles.get(key[0], ())
                            if (family := db.family(ident))["source"] == "Base" and family["side"] == side
                            for tier in family["tiers"] if tier["ilvl"] <= item["level"])
    return _WEIGHTS[key]


def worths(item, db):
    """What each modifier of the item is worth to the choice, in Exalted Orbs (INTEREST); 0 for one that cannot go."""
    from poe2_trade_interest import MATRIX, WORTHLESS, theme

    base = db.bases.get(item["base"]) or {}
    kinds, result = MATRIX.get(KINDS.get(base.get("type"), "weapon" if base.get("slot") == "main" else ""), {}), []
    for row in item["mods"]:
        family = db.family(row["group"]) if row["kind"] != "fractured" and row["side"] and row["group"] else None
        tier = db.tier(row["group"], row["tier"], row.get("t")) if family else None
        if not tier:
            result.append(0)
            continue
        about = theme(tier["lines"][0])
        rate = 0 if about in WORTHLESS else INTEREST[kinds.get(about, 1)]
        weight = sum(each.get("weight") or 0 for each in family["tiers"]
                     if each["t"] <= tier["t"] and each["ilvl"] <= item["level"]) if family["source"] == "Base" else 0
        if not weight:
            result.append(rate * SPECIAL_WORTH)
            continue
        result.append(rate * min(MOST_WORTH, _weight(item, db, row["side"]) / weight))
    return result


def treasure(item, db):
    """What the modifiers one would not throw away are worth together: junk keeps no item from a new white base."""
    return sum(each for each in worths(item, db) if each >= PRECIOUS)


def _loss(entry, worth):
    """What one use of the craft takes on average of what the item is worth, one that makes room until it has made it: of
    the others each goes before the first of the right ones with 1 in (those + 1)."""
    places = entry["threatened"] if entry["risk"] else ()
    if not places:
        return 0
    if entry["status"] == "setup":
        room = entry["frees"]
        return (sum(worth[index] for index in places if index not in room) / (len(room) + 1)
                + sum(worth[index] for index in room) / len(room))
    return sum(worth[index] for index in places) / len(places) * (.5 if entry["status"] == "divine" else 1)


def _taken(worth, places, uses):
    """What so many uses take of the modifiers at these places, one by chance each time: nothing goes twice."""
    return sum(worth[index] for index in places) * (1 - (1 - 1 / len(places)) ** uses) if places else 0


def _misses(item, db, entry, budget, prices, spent, worth, hit):
    """What the misses cost until the craft hits, `hit` how likely one round of it does. Each fills a place of a rare item:
    Orbs of Annulment clear it and take others with it, unless a new item is cheaper."""
    again = (1 - hit) / hit
    new = again * (LOSS[budget] + spent)
    if item["rarity"] != "rare":
        return new
    care, sides = CARE[budget], {_side(db, wish) for _index, wish, *_ in entry["hits"]}
    loose = [index for index, row in enumerate(item["mods"]) if engine.changeable(row, item, db)]
    # The modifier of the miss is one more of them.
    uses = again * (len(loose) + 2) / (sum(item["mods"][index]["side"] in sides for index in loose) + 2)
    return min(new + (1 - hit) * care * sum(worth),
               uses * prices.guess(("Orb of Annulment",)) + care * _taken(worth, loose, uses * len(loose) / (len(loose) + 1)))


def _rate(item, db, entry, budget, prices, spent, tries, worth, onward=None, swap=None):
    """(sort key, cost) of a craft of a state for a budget, the best first: what it takes on average until one of its
    wishes is on the item, by the prices and guesses to choose by. `spent` is what went into the item so far, `onward`
    (cost, chance) of the craft after one that makes room, `swap` the cost of the best Chaos Orb: it goes on where a craft
    missed, without clearing the place first."""
    chance, price = _any(entry)[1] or .001, prices.guess(entry["names"])
    loss, care = _loss(entry, worth), CARE[budget]
    spare = 1 - loss / sum(worth) if loss else 1
    if entry["status"] == "setup":
        cost = price * _uses(entry) + care * loss + onward[0]
        return ((True, -round(spare * onward[1], 3), cost) if budget == "best" else (cost, price)), cost
    if entry["action"].step == "chaos":
        # A miss leaves as many places as before: the same orb again.
        cost = price / chance + care * _taken(worth, entry["threatened"], 1 / chance)
        if onward:
            # Where the new modifier comes on the other side, the one that went leaves room for a wish.
            done = chance + entry["opens"]
            opened = price / done + care * _taken(worth, entry["threatened"], 1 / done) + entry["opens"] / done * onward[0]
            entry["opening"] = opened < cost
            cost = min(cost, opened)
        hit = chance
    else:
        hit = 1 - (1 - chance) ** tries if tries else chance
        cost = (price + care * loss) / chance + _misses(item, db, entry, budget, prices, spent, worth, hit)
        if swap is not None and tries:
            cost = min(cost, (price + care * loss) * hit / chance + (1 - hit) * swap)
    if budget == "best":
        return (entry["risk"], -round(hit * spare, 3) if tries else -1, (price + LOSS[budget]) / chance), cost
    return (cost, price), cost


def _ranked(item, db, entries, todo, budget, prices, spent, worth, onward, anew=None):
    """[(sort key, cost, entry)] of the crafts of a state, the best first. `onward(entry)` is what follows one that makes
    room, None for the others; `anew` what all the wishes cost from a new white base."""
    found, swap = [], None
    for entry in sorted(entries, key=lambda each: each["action"].step != "chaos"):
        tries = _tries(item, db, entry, todo)
        if entry["action"].step == "chaos":
            again = _rate(item, db, entry, budget, prices, spent, 1, worth)[1]
            swap = min(again, swap or again)
        found.append([*_rate(item, db, entry, budget, prices, spent, tries, worth, onward(entry), swap), entry, tries])
    direct = [cost for _key, cost, entry, tries in found if entry["status"] != "setup" and tries]
    if direct and item["rarity"] == "rare" and budget != "best":
        # A dearer craft with the better chance is worth it as the one try the place is good for, when a miss costs more
        # than the difference: after it the way goes on with the cheapest of the others, or on a new white base.
        after = LOSS[budget] + spent + min(direct)
        if anew is not None:
            after = min(after, LOSS[budget] + anew + CARE[budget] * sum(worth))
        for each in found:
            _key, cost, entry, tries = each
            if entry["status"] != "setup" and tries:
                chance, price = _any(entry)[1] or .001, prices.guess(entry["names"])
                hit = 1 - (1 - chance) ** tries
                once = (price + CARE[budget] * _loss(entry, worth)) * hit / chance + (1 - hit) * after
                if once < cost:
                    each[:2] = (once, price), once
    found = sorted(([key, cost, entry] for key, cost, entry, _tries_left in found), key=lambda each: each[0])
    if budget == "balanced" and item["rarity"] == "rare" and found and found[0][2]["status"] != "setup":
        # As good as the same cost: rather the craft that hits more often, such as a bone with its three offers. A chance
        # that is only guessed does not come before a known one that way.
        known = _any(found[0][2])[0] is not None
        close = [each for each in found if each[2]["status"] != "setup" and each[1] <= found[0][1] * (1 + CLOSE)
                 and not (known and _any(each[2])[0] is None)]
        best = max(close, key=lambda each: round(_any(each[2])[1] or 0, 3))
        found = [best, *(each for each in found if each is not best)]
    return found


def _uses(entry):
    """How often a craft that makes room is used on average until it has."""
    return (len(entry["threatened"]) + 1) / (len(entry["frees"]) + 1)


def _fulfil(item, db, entry, wish, keep, rng):
    """The item after the craft hit the wish: its modifier rolled until it does; None when it cannot."""
    action = entry["action"]
    if action.step in engine.FLOORS and action.step not in ("annul",):
        plan = engine.prepare(item, db, action.step, action.grade, action.rule)
        ids = wish.get("ids") or [wish["id"]]
        branches = [branch for branch in plan.get("branches") or [plan] if branch and branch.get("pool")]
        # A chaos orb that spares the wished modifiers, where one can.
        branches.sort(key=lambda branch: -sum(row in branch["draft"]["mods"] for row in keep))
        for branch in branches:
            hits = [row for row in branch["pool"] if row["group"] in ids and engine.tier_eligible(row["tier"], wish)]
            hits.sort(key=lambda row: -(row["tier"].get("weight") or 0))
            for row in hits:
                for _ in range(60):
                    draft = engine.insert(branch["draft"], db, row, rng)
                    if engine.wish_reached(draft, db, wish):
                        return {**draft, "omens": []}
        return None
    if entry["status"] == "setup":
        return engine.remove({**item, "omens": []}, db, entry["goes"])
    if action.step == "bone":
        return _revealed(item, db, action, wish, keep, rng)
    for _ in range(80):
        try:
            draft = action.apply(rng)
        except engine.CraftError:
            return None
        if action.step == "echo":
            for reveal in engine.choices(draft, db, "en"):
                if reveal.step == "reveal":
                    shown = reveal.apply(rng)
                    if engine.wish_reached(shown, db, wish):
                        return shown
        elif engine.wish_reached(draft, db, wish) and all(any(row == k for row in draft["mods"]) for k in keep):
            return draft
    return None


def _revealed(item, db, action, wish, keep, rng):
    """The item with the wish as its desecrated modifier, as the best of the three offers."""
    branches, floor = _hides(item, db, action)
    ids = wish.get("ids") or [wish["id"]]
    for side, draft in sorted(branches, key=lambda each: -sum(row in each[1]["mods"] for row in keep)):
        rows = [row for row in engine._reveal_pool(draft, db, side, floor, action.name.startswith("Altered "))
                if row["group"] in ids and engine.tier_eligible(row["tier"], wish)]
        for row in sorted(rows, key=lambda row: -(row["tier"].get("weight") or 0)):
            for _ in range(60):
                shown = engine.insert({**draft, "omens": []}, db, row, rng, "desecrated")
                if engine.wish_reached(shown, db, wish):
                    if action.name != UNVEIL:
                        shown["mods"][-1]["currency"] = action.name
                    return shown
    return None


def _prepare_step(item, db, todo, plan, prices, memo):
    """Raises the rarity without a target, when only a later material gives what is still wished for; or fills a place of
    a rare item, when an alloy could only take a wished modifier in return."""
    step = {"normal": "transmute", "magic": "regal"}.get(item["rarity"])
    if not step and any(entry["status"] == "guaranteed" for entry in _open(item, db, todo, plan, memo)):
        step = "exalt"
    actions = [action for action in engine.choices(item, db, "en")
               if action.step == step and not action.omens and action.min_level <= item["level"]] if step else ()
    return min(actions, key=lambda action: prices.guess((action.name,)), default=None)


def _prepared(item, db, action, wishes, rng):
    """The item after a step without a target: an example that is not lucky, as the step promises no wish. A lucky one
    ended the way there: a plain Orb of Transmutation for a rare resistance, and "Done, everything's on it!" after any
    modifier (23.12.2026). One that leaves the wishes their modifier groups comes before one that blocks them."""
    before = sum(row is not None for row in reached(item, db, wishes))
    wanted = {ident for wish in wishes for ident in wish.get("ids") or [wish["id"]]}
    old = {row.get("group") for row in item["mods"]}
    best = None
    for _ in range(60):
        after = action.apply(rng)
        if after.get("pending"):  # one of the three offers has to stay
            shown = [each.apply(rng) for each in engine.choices(after, db, "en") if each.step == "reveal"]
            after = rng.choice(shown) if shown else {**after, "pending": None}
        lucky = sum(row is not None for row in reached(after, db, wishes)) > before
        blocks = any(row.get("group") in wanted for row in after["mods"] if row.get("group") not in old)
        if best is None or (lucky, blocks) < best[0]:
            best = (lucky, blocks), after
        if not lucky and not blocks:
            break
    return best[1]


def _open(item, db, todo, plan, memo):
    """_candidates of an item, worked out once in a way: what follows a craft that makes room asks for the same item."""
    key = item["rarity"], repr(item["mods"]), repr(item.get("pending")), repr(todo)
    if key not in memo:
        memo[key] = [entry for entry in _candidates(item, db, todo, plan) if entry["action"].step != "alchemy"]
    return memo[key]


def _sold(entries, prices):
    """Those with omens somebody sells: another is no way to go, and its price would be missing in the sum."""
    offered = [entry for entry in entries if all(name in prices.values for name in entry["names"]
                                                 if name.startswith("Omen "))] if prices.omens else ()
    return offered or entries


def _opens(item, db, entry, kept, plan):
    """What a Chaos Orb may do for a wish whose side is full while the other one has a free place: it takes a modifier
    there, and the new one comes on the other side. {} where that cannot happen."""
    info = engine.inspect(item, db)
    free = {"prefix": info["freePrefixes"] or 0, "suffix": info["freeSuffixes"] or 0}
    room = {}
    for index, wish, *_ in entry["hits"]:
        side, found = _side(db, wish), engine.obstacle(item, db, wish, plan.enabled)
        if found and found[1] and not found[0] and any(count for other, count in free.items() if other != side):
            room[index] = side
    if len(set(room.values())) != 1:
        return {}
    side = next(iter(room.values()))
    frees = [index for index in entry["threatened"] if item["mods"][index]["side"] == side and index not in kept]
    own, other = (_weight(item, db, each) for each in (side, "suffix" if side == "prefix" else "prefix"))
    chance = len(frees) / len(entry["threatened"]) * other / ((own + other) or 1)
    return {"frees": frees, "room": room, "opens": chance} if chance else {}


def _fallback(item, db, todo, worth, memo):
    """What all the wishes cost from a new white base (_anew) where that is what one would do after a miss: nobody throws
    an amulet with +3 Minion Skills away, unless they shut the wish out and have to go anyway."""
    wished = [ident for wish in todo for ident in wish.get("ids") or [wish["id"]]]
    for row, each in zip(item["mods"], worth):
        if each >= PRECIOUS and row["group"] not in wished and not any(
                db.exclusive.get(ident, frozenset()) & db.exclusive.get(row["group"], frozenset()) for ident in wished):
            return None
    return memo.get("anew")


def _onward(item, db, entry, todo, budget, prices, plan, spent, worth, memo):
    """(cost, chance) of the best craft once the room is made, for the wishes it is made for; averaged over what may go:
    without the desecrated modifier a bone works again."""
    groups = {}
    for index in entry["frees"]:
        groups.setdefault(item["mods"][index]["kind"] == "desecrated", []).append(index)
    cost = hit = 0
    for places in groups.values():
        after = {**item, "omens": [], "mods": [row for index, row in enumerate(item["mods"])
                                                if index != min(places, key=worth.__getitem__)]}
        if any(row.get("pendingReveal") for row in item["mods"]) and not _hidden(after):
            after["pending"] = None
        direct = []
        for other in _sold(_open(after, db, todo, plan, memo), prices):
            hits = [each for each in other["hits"] if each[0] in entry["room"]]
            if hits and other["status"] != "setup":
                direct.append(other if len(hits) == len(other["hits"]) else {**other, "hits": hits, "together": None})
        left = worths(after, db)
        best = next(iter(_ranked(after, db, direct, todo, budget, prices, spent, left, lambda _entry: None,
                                 _fallback(after, db, todo, left, memo))), None)
        if best:  # where another one still has to go, every way there has that in common
            cost += len(places) * best[1]
            hit += len(places) * (_any(best[2])[1] or .001)
    return cost / len(entry["frees"]), hit / len(entry["frees"])


def next_steps(item, db, wishes, budget, prices, plan=None, spent=0, memo=None):
    """(crafts that make sense now, best first; the rows that already fulfil a wish; the open wishes)."""
    plan, memo = plan or engine.Plan(), {} if memo is None else memo
    rows = reached(item, db, wishes)
    keep = [row for row in rows if row is not None]
    kept = _needed(item, db, wishes, keep)
    todo = [wish for wish, row in zip(wishes, rows) if row is None]
    if not todo:
        return [], keep, todo
    entries = []
    for entry in _open(item, db, todo, plan, memo):
        if entry["status"] == "setup":
            # A wished modifier makes no room: another wish would go for this one.
            room = {index: free for index, places in entry["room"].items()
                    if (free := [place for place in places if place not in kept])}
            frees = sorted({place for free in room.values() for place in free})
            if not frees:
                continue
            chance = len(frees) / len(entry["threatened"])
            entry = {**entry, "room": room, "frees": frees, "together": (chance, chance),
                     "hits": [hit for hit in entry["hits"] if hit[0] in room]}
        elif entry["risk"] and entry["status"] != "divine" and entry["threatened"] and all(
                index in kept for index in entry["threatened"]):
            continue
        entries.append(entry)
    entries = _sold(entries, prices)
    safe = [entry for entry in entries if not any(index in kept for index in entry["threatened"])]
    entries = safe or entries
    if item["rarity"] == "normal":
        # The rarest wish first: a failed transmutation only costs a normal base.
        sure = {index for index, wish in enumerate(todo) if _by_essence(item, db, wish)}
        rolls = [entry for entry in entries if entry["action"].step == "transmute"]
        chances = {}
        for entry in rolls:
            for index, _wish, _chance, guess in entry["hits"]:
                chances[index] = max(chances.get(index, 0), guess)
        targets = [index for index in chances if index not in sure or len(sure) > 1 and index != min(sure)]
        if targets:
            target = min(targets, key=chances.get)
            entries = [{**entry, "hits": [hit for hit in entry["hits"] if hit[0] == target], "together": None}
                       for entry in rolls]
            entries = [entry for entry in entries if entry["hits"]]
        else:
            entries = []
    elif item["rarity"] == "magic":
        # Augmentation closes with the rarity: try it while a side with an open wish is free.
        augment = [entry for entry in entries if entry["action"].step == "augment"]
        entries = augment or entries
    worth = worths(item, db)

    def onward(entry):
        return _onward(item, db, entry, todo, budget, prices, plan, spent, worth, memo) if "frees" in entry else None
    entries = [{**entry, "goes": min(entry["frees"], key=worth.__getitem__)} if entry["status"] == "setup" else
               {**entry, **_opens(item, db, entry, kept, plan)} if entry["action"].step == "chaos" else entry
               for entry in entries]
    anew = _fallback(item, db, todo, worth, memo)
    rated = _ranked(item, db, entries, todo, budget, prices, spent, worth, onward, anew)
    return _room_first(item, db, rated, todo, budget, prices, spent, worth, kept, anew), keep, todo


def _room_first(item, db, rated, todo, budget, prices, spent, worth, kept, anew):
    """The crafts in their order; one that makes room by chance comes before a craft for another wish, as what that one
    brings could go with it. Not where a new white base costs less than the room (`anew`)."""
    entries = [entry for *_, entry in rated]
    if not entries or entries[0]["status"] == "setup":
        return entries
    for _key, cost, entry in rated:
        if (entry["status"] != "setup" or anew is not None and anew < cost or len(entry["frees"]) == len(entry["threatened"])
                or any(index in kept for index in entry["threatened"])
                or any(hit[0] in entry["room"] for hit in entries[0]["hits"])):
            continue
        direct = [_rate(item, db, {**other, "hits": hits, "together": None}, budget, prices, spent,
                        _tries(item, db, other, todo), worth)[1] for other in entries if other["status"] != "setup"
                  and (hits := [hit for hit in other["hits"] if hit[0] in entry["room"]])]
        if cost < min(direct, default=float("inf")):
            return [entry, *(other for other in entries if other is not entry)]
    return entries


def _needed(item, db, wishes, keep):
    """The places of the modifiers that fulfil a wish (`keep`) and that no other modifier of the item stands in for: of
    three resistances one may go where any of them will do."""
    return [index for index, row in enumerate(item["mods"]) if any(row is each for each in keep) and sum(
        there is not None for there in reached({**item, "mods": item["mods"][:index] + item["mods"][index + 1:]}, db, wishes)) < len(keep)]


def _by_essence(item, db, wish):
    """True when an essence gives the wish for certain on a magic item of this base."""
    recipes = db.guaranteed.get((db.bases.get(item["base"]) or {}).get("profile"), {})
    ids = wish.get("ids") or [wish["id"]]
    for name, entries in recipes.items():
        record = db.currencies.get(name)
        if not record or not engine._upgrades_magic(record) or len(entries) != 1:
            continue
        entry = entries[0]
        tier = db.tier(entry["group"], entry["tier"])
        if entry["group"] in ids and tier and tier["ilvl"] <= item["level"] and engine.tier_eligible(tier, wish):
            return True
    return False


def _tries(item, db, entry, todo):
    """How often the craft can be tried on this item: every miss fills a slot of the side it aims at."""
    action = entry["action"]
    if action.step == "transmute":
        return 0
    if action.step != "exalt":
        return 1
    info = engine.inspect(item, db)
    free = {"prefix": info["freePrefixes"] or 0, "suffix": info["freeSuffixes"] or 0}
    sides = {_side(db, wish) for _index, wish, *_ in entry["hits"]}
    open_ = {side: sum(_side(db, wish) == side for wish in todo) for side in sides}
    return max(1, sum(free[side] - open_[side] for side in sides) + 1)


def _spent(steps, prices):
    """What the steps cost to reach their last item, by the prices to choose by."""
    return sum(prices.guess(step.names) * (step.average or 1) for step in steps)


_MADE = {}  # the last white bases' stages (_at_stake): every step and budget of an item asks for the same ones


def _state(item, db, wishes):
    return item["rarity"], [row is not None for row in reached(item, db, wishes)]


def _made(item, db, wishes, budget, prices, plan):
    """(_stages, _anew) of the wishes."""
    key = (item["base"], item["level"], repr(wishes), budget, tuple(plan.enabled), frozenset(prices.values.items()))
    made = _MADE.get(key)
    if made is None:
        if len(_MADE) > 30:
            _MADE.clear()
        path = find_path(engine.new_item(item["base"], item["level"], db), db, wishes, budget, prices, plan)
        cost, good = expected(path, prices)
        made = _MADE[key] = ([(_state(step.after, db, wishes), _spent(path.steps[:number], prices))
                              for number, step in enumerate(path.steps, 1)], None if path.left or not good else cost / good)
    return made


def _stages(item, db, wishes, budget, prices, plan):
    """[(state, what was spent up to it)] of the way from a white base of this item to the wishes."""
    return _made(item, db, wishes, budget, prices, plan)[0]


def _anew(item, db, wishes, budget, prices, plan):
    """What all the wishes cost from a new white base, with the bases that go wrong; None where no way leads there."""
    if item["rarity"] == "normal" or budget == "best" or engine.sealed(item):
        return None
    try:
        return _made(item, db, wishes, budget, prices, plan)[1]
    except (engine.CraftError, KeyError):
        return None


def _at_stake(item, db, wishes, budget, prices, plan):
    """What a started item is worth to the choice of its next craft: what it takes to bring a white base as far. Without
    it the way of an item differed from the recipe it came from: "cheap" went on with a plain Orb of Augmentation where
    the recipe takes the Greater one, and the finished belt cost 1.7 times what was said (played with dice, 23.12.2026)."""
    if item["rarity"] == "normal" or budget == "best":  # "best" does not ask what an item cost (_worth)
        return 0
    now = _state(item, db, wishes)
    kept = [wish for wish, there in zip(wishes, now[1]) if there]
    if not kept or len(kept) == len(wishes):  # a finished item has no next craft
        return 0
    try:
        spent = next((spent for made, spent in _stages(item, db, wishes, budget, prices, plan) if made == now), None)
        if not spent:  # it came another way: what its wishes take on their own
            stages = _stages(item, db, kept, budget, prices, plan)
            spent = stages[-1][1] if stages else 0
        return spent
    except (engine.CraftError, KeyError):
        return 0


def expected(path, prices):
    """(what the tries cost until the item comes good or is lost, how likely it comes good), with the guesses for what
    the market and the weights do not say: to choose by, never shown."""
    cost, reach = 0, 1
    for step in path.steps:
        chance = UNKNOWN_CHANCE if step.chance is None else step.chance
        if step.status == "setup" and step.uses is not None:
            hit, uses = 1, step.uses
        else:
            hit = 1 - (1 - chance) ** step.tries if step.tries else 1
            uses = hit / chance if chance else 1
        cost += reach * prices.guess(step.names) * uses
        reach *= hit * step.safe
    return cost, reach


def worth_saving(rescue, fresh, prices, worth=0):
    """Whether an item that missed is worth going on with (`rescue`, its way) instead of starting again on a white base
    (`fresh`, the way from there): going on ends on a white base as well when it fails. `worth` is what else is on it
    (treasure): a good amulet does not go because Life missed it."""
    if rescue.left or not rescue.steps:
        return not rescue.left
    cost, reach = expected(rescue, prices)
    again, good = expected(fresh, prices)
    if fresh.left or not good:
        return True
    return cost < reach * again / good + worth


def better_anew(path, item, db, wishes, budget, prices, plan):
    """Whether a new white base costs less than going on with the started item (`path`), by worth_saving's rule."""
    anew = _anew(item, db, wishes, budget, prices, plan) if path.steps and not path.left else None
    if anew is None:
        return False
    cost, reach = expected(path, prices)
    return cost >= reach * anew + treasure(item, db)


def find_path(item, db, wishes, budget="balanced", prices=None, plan=None, limit=MAX_STEPS):
    """The way from the item to its wishes for a budget (module text)."""
    prices = prices if prices is not None else Prices()
    plan = plan or engine.Plan()
    rng = random.Random(11)
    steps, state, spent, memo = [], item, _at_stake(item, db, wishes, budget, prices, plan), {}
    memo["anew"] = _anew(item, db, wishes, budget, prices, plan)
    while len(steps) < limit:
        hidden = unveil(state, db)
        if hidden and not state.get("pending"):
            entries, keep, todo = [_unveiling(state, db, hidden, wishes)], [], [
                wish for wish, row in zip(wishes, reached(state, db, wishes)) if row is None]
        else:
            entries, keep, todo = next_steps(state, db, wishes, budget, prices, plan, spent, memo)
        if not todo:
            break
        step = None
        for entry in entries[:4]:
            # The least likely of its wishes stays for a try of its own; the way goes on with the likeliest hit.
            hits = sorted(entry["hits"], key=lambda hit: -hit[3])
            after = next((draft for hit in hits
                          if (draft := _fulfil(state, db, entry, hit[1], keep, rng)) is not None), None)
            if after is None:
                continue
            step = _step(state, db, wishes, todo, keep, entry, entries, after, prices)
            break
        if step is None and hidden:
            # None of the offers is wished for: one of them has to stay all the same.
            step = Step((), hidden, "prepare", (), 1, False, 1, 0, False, state, _prepared(state, db, hidden, wishes, rng))
        if step is None:
            action = _prepare_step(state, db, todo, plan, prices, memo)
            if action is None:
                break
            step = Step((action.name,), action, "prepare", (), 1, False, 1, prices.of((action.name,)), False, state,
                        _prepared(state, db, action, wishes, rng))
        steps.append(step)
        spent += _spent((step,), prices)
        state = step.after
    return CraftPath(steps, [wish for wish, row in zip(wishes, reached(state, db, wishes)) if row is None],
                     item["rarity"] == "normal")


def _unveiling(item, db, action, wishes):
    """The craft of unveil(): it costs nothing, so it comes before all others."""
    hits = []
    for index, (wish, row) in enumerate(zip(wishes, reached(item, db, wishes))):
        if row is None and (found := _offered(item, db, action, [wish]))[2]:
            hits.append((index, wish, found[0], found[2]))
    together = _offered(item, db, action, [hit[1] for hit in hits]) if hits else (0, True, 0)
    return {"action": action, "names": (), "status": "desecrate", "risk": False, "hits": hits, "threatened": (),
            "about": True, "together": (together[0], together[2])}


def _step(state, db, wishes, todo, keep, entry, entries, after, prices):
    """The Step of the chosen craft."""
    setup, places = entry["status"] == "setup", entry["threatened"] if entry["risk"] else ()
    chance, tries, safe, more = _any(entry)[0], _tries(state, db, entry, todo), 1, {}
    needed = _needed(state, db, wishes, keep)
    lost = [index for index in places if index in needed]
    if setup:
        frees, worth = entry["frees"], worths(state, db)
        others = [index for index in places if index not in frees]
        # Used until one of the right ones goes: none of the wished ones goes before.
        safe, tries = len(frees) / (len(frees) + len(lost)), len(others) + 1
        sure = next((other["names"] for other in entries if other["status"] == "setup" and other is not entry
                     and len(other["frees"]) == len(other["threatened"])
                     and set(entry["room"]) <= set(other["room"])), ()) if others else ()
        more = {"room": tuple(hit[1] for hit in entry["hits"]), "uses": _uses(entry), "safer": sure}
    elif places:
        safe, worth = 1 - len(lost) / len(places), worths(state, db)
    if entry.get("opening"):
        more["room"] = tuple(hit[1] for hit in entry["hits"] if hit[0] in entry["room"])
    if places and entry["status"] != "divine":
        more["places"] = tuple(places)
        precious = [index for index in places if index in lost or worth[index] >= PRECIOUS]
        more["at_risk"] = tuple(state["mods"][index] for index in sorted(
            precious, key=lambda index: (index not in lost, -worth[index])))
    return Step(entry["names"], entry["action"], entry["status"], () if setup else tuple(hit[1] for hit in entry["hits"]),
                chance, entry["about"], tries, prices.of(entry["names"]) if entry["names"] else 0, bool(entry["risk"]),
                state, after, safe, **more)


def settled(ways):
    """{budget: way} from a white base with each budget's word kept: find_path takes the best craft step by step, so now
    and then the way of another budget costs less than "cheap", comes good more often than "best" or reaches a wish this
    one leaves open."""
    if not all(way.fresh and way.steps for way in ways.values()):
        return ways
    least = min(len(way.left) for way in ways.values())
    whole = [way for way in ways.values() if len(way.left) == least]
    priced, sure = [way for way in whole if way.cost is not None], [way for way in whole if way.chance is not None]
    result = {budget: way if way in whole else whole[0] for budget, way in ways.items()}
    if len(priced) == len(whole):
        result["cheap"] = min((result["cheap"], *priced), key=lambda way: way.cost)
    if len(sure) == len(whole):
        result["best"] = max((result["best"], *sure), key=lambda way: way.chance)
    return result


# Recipes ----------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Recipe:
    """A goal to start from: a base and the modifiers wanted on it. Its way, amounts and price are worked out."""
    key: str
    group: str  # armour, jewellery, weapons
    title: tuple  # de, en, hybrid
    base: str
    wishes: tuple  # (words of the modifier's line, smallest value or None)
    level: int = 82

    def item(self, db):
        return engine.new_item(self.base, max(self.level, db.bases[self.base].get("dropLevel") or 1), db)

    def targets(self, db):
        item, found = self.item(db), []
        groups = wish_groups(item, db)
        for words, value in self.wishes:
            group = find_group(item, db, words, groups)
            if group is not None:
                found.append(make_wish(group, value))
        return found


_ANY = (ANY_RESISTANCE, None)
RECIPES = (
    Recipe("boots-speed", "armour", ("Schnelle Stiefel", "Fast boots", "Schnelle Boots"), "Drakeskin Boots",
           (("Movement Speed", 25), ("to maximum Life", 80), _ANY)),
    Recipe("body-life", "armour", ("Rüstung mit Leben", "Body armour with Life", "Body Armour mit Life"),
           "Warlord Cuirass", (("to maximum Life", 120), _ANY, _ANY)),
    Recipe("bow-physical", "weapons", ("Physischer Bogen", "Physical bow", "Physical Bow"), "Warmonger Bow",
           (("#% increased Physical Damage", 85), ("Adds # to # Physical Damage", None))),
    Recipe("staff-physical", "weapons", ("Physischer Kampfstab", "Physical quarterstaff", "Physical Quarterstaff"),
           "Aegis Quarterstaff", (("#% increased Physical Damage", 85), ("Adds # to # Physical Damage", None))),
    Recipe("ring-life", "jewellery", ("Ring mit Leben", "Ring with Life", "Ring mit Life"), "Sapphire Ring",
           (("to maximum Life", 60), _ANY, _ANY)),
    Recipe("belt-life", "jewellery", ("Gürtel mit Leben", "Belt with Life", "Belt mit Life"), "Heavy Belt",
           (("to maximum Life", 100), _ANY, _ANY)),
    Recipe("helmet-es", "armour", ("Helm mit Energieschild", "Helmet with Energy Shield", "Helmet mit Energy Shield"),
           "Kamasan Tiara", (("#% increased Energy Shield", 56), ("to maximum Energy Shield", 42), _ANY)),
    Recipe("amulet-spirit", "jewellery", ("Amulett mit Wille", "Amulet with Spirit", "Amulet mit Spirit"),
           "Solar Amulet", (("to Spirit", 30), _ANY)),
    Recipe("ring-rarity", "jewellery", ("Ring mit Seltenheit", "Ring with Rarity", "Ring mit Rarity"),
           "Sapphire Ring", (("increased Rarity of Items found", 11), _ANY)),
)
