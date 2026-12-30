"""Crafts experienced players use, step by step: what the way finder (poe2_crafting_path) does not come up with itself.

Fabi, 23.12.2026: the recipes for beginners are fine, real ones are missing, "for example the trick with two fractured
prefixes". Every guide is played on the workbench's own rules: its chances are counted over the pools the engine rolls
from (poe2_crafting_engine), none is written down. Where the community has no weight the chance stays None and the text
says what may come. tests/test_crafting_guides.py plays each step on the engine.

A Guide answers what the recipe list asks of a Recipe: title, base, targets and plan() instead of a worked-out way.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import poe2_crafting_engine as engine
import poe2_crafting_path as crafting


@dataclass
class GuideStep:
    names: tuple  # the materials in the order they are used; () for what one brings along
    text: tuple  # de, en, hybrid
    chance: float | None = 1  # of one try
    average: float = 1  # how often it is done on average until the item is finished
    price: float | None = None  # of one try, in Exalted Orbs
    about: bool = False  # the chance is only about right: a bone's, as nobody knows how often the Abyss comes

    @property
    def cost(self):
        return 0 if not self.names else None if self.price is None else self.price * self.average


@dataclass
class GuidePath:
    steps: list
    difficulty: str = "hard"
    left: list = field(default_factory=list)

    @property
    def cost(self):
        costs = [step.cost for step in self.steps]
        return None if None in costs else sum(costs)


@dataclass(frozen=True)
class Guide:
    key: str
    title: tuple
    base: str
    wishes: tuple
    make: object  # (guide, db, prices) -> [GuideStep], or a generator: None while it still counts, then that list
    start: object = None  # (guide, db) -> the item to try it on; a normal base without one
    difficulty: str = "hard"
    level: int = 82
    group: str = "tricks"

    def item(self, db):
        return self.start(self, db) if self.start else self.white(db)

    def white(self, db):
        return engine.new_item(self.base, self.level, db)

    def targets(self, db):
        return wishes_of(self.white(db), db, self.wishes)

    def plan(self, db, prices):
        return next(path for path in self.planning(db, prices) if path is not None)

    def planning(self, db, prices):
        """The GuidePath, after None for every bit of the work: a window goes on between them."""
        made = self.make(self, db, prices)
        for steps in [made] if isinstance(made, list) else made:
            if steps is None:
                yield None
                continue
            for step in steps:
                if step.price is None and step.names:
                    step.price = prices.of(step.names)
            yield GuidePath(steps, self.difficulty)


# Chances ----------------------------------------------------------------------------------------------------------

def wishes_of(item, db, words):
    groups = crafting.wish_groups(item, db)
    return [crafting.make_wish(crafting.find_group(item, db, text, groups), value) for text, value in words]


def fits(row, wish):
    """Whether a row of a pool fulfils the wish, whatever it rolls within its tier."""
    if row["group"] not in (wish.get("ids") or [wish["id"]]):
        return False
    bounds = engine.target_range(row["tier"])
    return wish.get("value") is None or bool(bounds) and bounds[0] >= wish["value"]


def _by_family(pool, db, wish):
    """{exclusive group: [weight, weight that fulfils the wish, a row that does or any]}"""
    found = {}
    for row in pool:
        entry = found.setdefault(db.family(row["group"])["group"], [0, 0, row])
        weight = row["tier"].get("weight") or 0
        entry[0] += weight
        if fits(row, wish):
            entry[1] += weight
            entry[2] = row
    return found


def pool_chance(pool, *wishes):
    """How likely one draw fulfils any of the wishes."""
    total = sum(row["tier"].get("weight") or 0 for row in pool)
    return sum(row["tier"].get("weight") or 0 for row in pool if any(fits(row, wish) for wish in wishes)) / total if total else 0


def forge_chance(item, db, wishes):
    """How likely the marks of the item become exactly these modifiers, in any order."""
    index = next((index for index, row in enumerate(item["mods"]) if row["kind"] == "forged"), None)
    if index is None:
        return float(not wishes)
    pool = engine.forge_pool(item, db, index)
    total, chance = sum(row["tier"].get("weight") or 0 for row in pool), 0
    for place, wish in enumerate(wishes):
        hits = [row for row in pool if fits(row, wish)]
        if not hits:
            continue
        row = hits[0]
        after = {**item, "mods": list(item["mods"])}
        after["mods"][index] = {"group": row["group"], "tier": row["tier"]["id"], "t": row["tier"]["t"], "rolls": [],
                                "side": item["mods"][index]["side"], "kind": "fractured"}
        share = sum(hit["tier"].get("weight") or 0 for hit in hits) / total
        chance += share * forge_chance(after, db, [*wishes[:place], *wishes[place + 1:]])
    return chance


def reveal_chance(item, db, side, wish, floor=0, options=3):
    """How likely the Well of Souls offers the wish among its three modifiers, each of another kind."""
    families = _by_family(engine.reveal_weights(engine._reveal_pool(item, db, side, floor, False)), db, wish)

    def miss(left, draws):
        total = sum(left[key][0] for key in left)
        if not draws or not total:
            return 1
        return sum((weight - hit) / total * miss({k: v for k, v in left.items() if k != key}, draws - 1)
                   for key, (weight, hit, _row) in left.items() if weight > hit)

    return 1 - miss(families, options)


# What the guides are played on ------------------------------------------------------------------------------------

def rare(item, db, rows):
    """A rare item with these modifiers: (words, value, kind)."""
    item = {**item, "rarity": "rare"}
    for words, value, kind in rows:
        group = crafting.find_group(item, db, words)
        tiers = [(ident, tier) for ident in group.ids for tier in db.family(ident)["tiers"]
                 if db.family(ident)["source"] == "Base" and tier["ilvl"] <= item["level"]]
        fitting = [(ident, tier) for ident, tier in tiers
                   if value is None or (engine.target_range(tier) or (0, 0))[0] <= value <= (engine.target_range(tier) or (0, 0))[1]]
        ident, tier = (fitting or tiers)[0]
        item = engine.set_mod(item, db, ident, tier["id"], tier["t"], kind=kind)
    return item


def action(item, db, name, *omens):
    """The craft of this material on the item, None when its state does not allow it."""
    return next((each for each in engine.choices({**item, "omens": list(omens)}, db, "en") if each.name == name), None)


def cheapest(names, prices):
    return min(names, key=lambda name: prices.guess((name,)))


# Two fractured prefixes -------------------------------------------------------------------------------------------

ES_AMULET = (("to maximum Energy Shield", None), ("increased maximum Energy Shield", None), ("to Spirit", 30))
FILLERS = ("Perfect Essence of Enhancement", "Sovereign Alloy", "Runic Alloy")


def twice_fractured(guide, db):
    """The amulet once both prefixes are fractured and its suffixes are full."""
    return rare(guide.white(db), db, (("to maximum Energy Shield", 65, "fractured"),
                                      ("increased maximum Energy Shield", 35, "fractured"),
                                      ("to Fire Resistance", 38, "explicit"), ("to Cold Resistance", 38, "explicit"),
                                      ("to Lightning Resistance", 38, "explicit")))


def _double_fracture(guide, db, prices):
    flat, share, spirit = guide.targets(db)
    rng, white = random.Random(7), guide.white(db)
    alchemy = action(white, db, "Orb of Alchemy")
    tries, two, example = 300, 0, None
    for _ in range(tries):
        rolled = alchemy.apply(rng)
        places = [index for index, row in enumerate(rolled["mods"]) if row["side"] == "prefix"]
        if len(places) == 2:
            two, example = two + 1, example or (rolled, places)
        yield None
    rolled, places = example
    marked = rolled
    for index in places[:2]:
        marked = action(marked, db, "Vermilion Gold").at(index).apply(rng)
    yield None
    both, ready = forge_chance(marked, db, [flat, share]), two / tries
    yield None
    done = twice_fractured(guide, db)
    yield None
    hit = reveal_chance(done, db, "prefix", spirit)
    filler = cheapest(FILLERS, prices)
    starts = 1 / both
    yield [
        GuideStep(("Orb of Alchemy",), ("Mach weiße Basen selten, bis eine genau zwei Präfixe hat. Welche, ist egal.",
                                        "Make white bases rare until one has exactly two prefixes. Which ones does not matter.",
                                        "Mach weiße Basen rare, bis eine genau zwei Prefixe hat. Welche, ist egal."),
                  ready, starts / ready),
        GuideStep(("Vermilion Gold", "Vermilion Gold"),
                  ("Setz auf beide Präfixe eine Schmiedespur und schmiede das Item um. Treffer sind Energieschild flach und in Prozent.",
                   "Put a Forgemark on both prefixes and reforge the item. A hit is flat and increased Energy Shield.",
                   "Setz auf beide Prefixe eine Forgemark und schmiede das Item um. Treffer sind Energy Shield flat und in %."),
                  both, starts),
        GuideStep(("Omen of Dextral Exaltation", "Exalted Orb"),
                  ("Füll das letzte Suffix. Danach ist nur noch ein Präfix frei.",
                   "Fill the last suffix. Only one prefix is left free then.",
                   "Füll das letzte Suffix. Danach ist nur noch ein Prefix frei.")),
        GuideStep(("Preserved Collarbone",),
                  ("Entweih das Item und deck am Brunnen der Seelen auf. Der Mod kommt sicher als Präfix, Treffer ist Wille.",
                   "Desecrate the item and reveal it at the Well of Souls. It is a prefix for certain, a hit is Spirit.",
                   "Entweih das Item und deck am Well of Souls auf. Der Mod kommt sicher als Prefix, Treffer ist Spirit."),
                  hit, 1, about=True),
        GuideStep((filler,),
                  ("Daneben? Das hier ersetzt den entweihten Mod, denn die anderen Präfixe sind brüchig und bleiben. Ein Omen des Lichts brauchst du nicht.",
                   "Missed? This replaces the desecrated modifier, as the other prefixes are locked. No Omen of Light needed.",
                   "Daneben? Das hier ersetzt den desecrated Mod, denn die anderen Prefixe sind fractured und bleiben. Ein Omen of Light brauchst du nicht."),
                  1, 1 / hit - 1),
        GuideStep(("Omen of Sinistral Necromancy", "Preserved Collarbone"),
                  ("Entweih wieder auf Präfix. Weg geht nur der Lückenfüller. Wiederhol die letzten beiden Schritte bis zum Treffer.",
                   "Desecrate a prefix again. Only the filler can go. Repeat the last two steps until it hits.",
                   "Entweih wieder auf Prefix. Weg geht nur der Lückenfüller. Wiederhol die letzten beiden Schritte bis zum Treffer."),
                  hit, 1 / hit - 1, about=True),
    ]


# One modifier locked for good --------------------------------------------------------------------------------------

def _fractured_boots(guide, db, prices):
    wish, = guide.targets(db)
    white = guide.white(db)
    names = [name for name in ("Greater Orb of Transmutation", "Perfect Orb of Transmutation", "Orb of Transmutation")]
    chances = {}
    for name in names:
        craft = action(white, db, name)
        chances[name] = crafting.odds(white, db, craft, wish)[2]
    first = min((name for name in names if chances[name]), key=lambda name: (prices.guess((name,)) + 1) / chances[name])
    chance = chances[first]
    return [
        GuideStep((first,), ("Nimm weiße Basen, bis 30 % oder mehr Bewegungsgeschwindigkeit drauf ist.",
                             "Use white bases until one has 30 % Movement Speed or more.",
                             "Nimm weiße Basen, bis 30 % oder mehr Movement Speed drauf ist."), chance, 4 / chance),
        GuideStep(("Orb of Augmentation", "Regal Orb", "Exalted Orb"),
                  ("Füll das Item auf genau vier Mods. Was dazukommt, ist egal.",
                   "Fill the item up to exactly four modifiers. What comes does not matter.",
                   "Füll das Item auf genau vier Mods. Was dazukommt, ist egal."), 1, 4),
        GuideStep(("Fracturing Orb",), ("Macht einen der vier Mods brüchig: Er bleibt für immer. Trifft es den falschen, fang neu an.",
                                        "Locks one of the four modifiers for good. If it is the wrong one, start again.",
                                        "Macht einen der vier Mods fractured: Er bleibt für immer. Trifft es den falschen, fang neu an."),
                  1 / 4, 4),
        GuideStep(("Chaos Orb", "Exalted Orb"),
                  ("Jetzt kannst du den Rest würfeln, so oft du willst. Der brüchige Mod bleibt immer.",
                   "Now reroll the rest as often as you like. The locked modifier always stays.",
                   "Jetzt kannst du den Rest würfeln, so oft du willst. Der fractured Mod bleibt immer."), None, 0),
    ]


# One bad modifier on a good item ----------------------------------------------------------------------------------

def good_ring(guide, db):
    return rare(guide.white(db), db, (("to maximum Life", 80, "explicit"), ("to maximum Mana", 100, "explicit"),
                                      ("to Accuracy Rating", 200, "explicit"), ("to Fire Resistance", 38, "explicit"),
                                      ("to Cold Resistance", 38, "explicit"), ("to Strength", 5, "explicit")))


def _bad(item):
    return len(item["mods"]) - 1


BRING = GuideStep((), ("Nimm einen Ring mit fünf guten Mods und einem schlechten Suffix.",
                       "Take a ring with five good modifiers and one bad suffix.",
                       "Nimm einen Ring mit fünf guten Mods und einem schlechten Suffix."), None, 0)


def _whittle(guide, db, prices):
    wish, = guide.targets(db)
    item = good_ring(guide, db)
    without = engine.remove(item, db, _bad(item))
    chances = {name: pool_chance(engine.addition_pool(without, db, floor), wish)
               for name, floor in zip(("Chaos Orb", "Greater Chaos Orb", "Perfect Chaos Orb"), engine.FLOORS["chaos"])}
    orb = min(chances, key=lambda name: prices.guess(("Omen of Whittling", name)) / chances[name])
    return [
        BRING,
        GuideStep(("Omen of Whittling", orb),
                  ("Das Omen lässt die Sphäre genau den Mod mit der niedrigsten Stufe ersetzen. Prüf vorher, dass das der schlechte ist.",
                   "The omen makes the orb replace the modifier with the lowest level. Check that this is the bad one.",
                   "Das Omen lässt die Orb genau den Mod mit dem niedrigsten Level ersetzen. Prüf vorher, dass das der schlechte ist."),
                  chances[orb], 1 / chances[orb]),
        GuideStep((), ("Daneben? Wiederhol es, solange der neue Mod die niedrigste Stufe hat.",
                       "Missed? Repeat it while the new modifier has the lowest level.",
                       "Daneben? Wiederhol es, solange der neue Mod das niedrigste Level hat."), None, 0),
    ]


def _forge_one(guide, db, prices):
    wish, = guide.targets(db)
    item = good_ring(guide, db)
    without = engine.remove(item, db, _bad(item))
    chances = {name: pool_chance(engine.addition_pool(without, db, floor, "suffix"), wish)
               for name, floor in (("Vermilion Gold", 0), ("Auric Gold", 35), ("Eternal Gold", 50))}
    gold = "Auric Gold"
    return [
        BRING,
        GuideStep((gold,), ("Rechtsklick auf das Gold, dann klick den schlechten Mod an. Du suchst ihn selbst aus.",
                            "Right-click the gold, then click the bad modifier. You choose it yourself.",
                            "Rechtsklick auf das Gold, dann klick den schlechten Mod an. Du suchst ihn selbst aus."), 1),
        GuideStep((), ("Schmiede das Item an der Umschiedewerkbank um. Aus der Schmiedespur wird ein neuer, brüchiger Mod.",
                       "Reforge the item at the Reforging Bench. The mark becomes a new, locked modifier.",
                       "Schmiede das Item an der Reforging Bench um. Aus der Forgemark wird ein neuer, fractured Mod."),
                  chances[gold], 0),
        GuideStep((), ("Das geht nur einmal pro Item. Setz also alle Schmiedespuren, bevor du umschmiedest.",
                       "It works once per item, so place all marks before you reforge.",
                       "Das geht nur einmal pro Item. Setz also alle Forgemarks, bevor du umschmiedest."), None, 0),
    ]


def _bloodforge(guide, db, prices):
    count = len(engine.blood_pool(guide.item(db), db, db.currencies["Bloodvial of Sevira"]["forge"]["tag"]))
    return [
        GuideStep((), ("Nimm einen fertigen Gürtel, dem ein Suffix fehlt oder egal ist.",
                       "Take a finished belt with a suffix you can spare.",
                       "Nimm einen fertigen Belt mit einem Suffix, das egal ist."), None, 0),
        GuideStep(("Bloodvial of Sevira",),
                  ("Setz die Blutspur auf dieses Suffix. Pro Item geht nur eine.",
                   "Put the Bloodmark on that suffix. An item takes only one.",
                   "Setz die Bloodmark auf dieses Suffix. Pro Item geht nur eine."), 1),
        GuideStep((), (f"Schmiede das Item um. Es kommt einer von {count} Mods, die es sonst nirgends gibt, etwa ein Phiolen-Platz oder 15–20 % mehr von einem Ring.",
                       f"Reforge the item. One of {count} modifiers comes that nothing else gives, such as a Charm slot or 15–20 % more from a ring.",
                       f"Schmiede das Item um. Es kommt einer von {count} Mods, die es sonst nirgends gibt, etwa ein Charm Slot oder 15–20 % mehr von einem Ring."),
                  None, 0),
    ]


def good_belt(guide, db):
    return rare(guide.white(db), db, (("to maximum Life", 110, "explicit"), ("to Fire Resistance", 38, "explicit"),
                                      ("to Cold Resistance", 38, "explicit"), ("to Strength", 5, "explicit")))


_RES = (("to Lightning Resistance", 26),)
GUIDES = (
    Guide("double-fracture", ("Zwei brüchige Präfixe, dann Wille", "Two locked prefixes, then Spirit",
                              "Zwei fractured Prefixe, dann Spirit"), "Solar Amulet", ES_AMULET, _double_fracture),
    Guide("fractured-speed", ("Tempo für immer fest", "Movement Speed locked for good", "Movement Speed für immer fest"),
          "Drakeskin Boots", (("Movement Speed", 30),), _fractured_boots),
    Guide("whittling", ("Schlechtesten Mod tauschen", "Swap the worst modifier", "Schlechtesten Mod tauschen"),
          "Sapphire Ring", _RES, _whittle, good_ring, "medium"),
    Guide("forgemark", ("Einen Mod gezielt tauschen", "Swap one modifier of your choice", "Einen Mod gezielt tauschen"),
          "Sapphire Ring", _RES, _forge_one, good_ring, "medium"),
    Guide("bloodmark", ("Exklusiver Mod per Blutspur", "Exclusive modifier by Bloodmark", "Exklusiver Mod per Bloodmark"),
          "Heavy Belt", (), _bloodforge, good_belt, "easy"),
)
