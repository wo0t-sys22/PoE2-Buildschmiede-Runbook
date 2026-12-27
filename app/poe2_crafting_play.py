"""The simulator of the step by step guide: uses the material of the next step for real, on the bench's own rules.

Fabi, 26.12.2026: "Ich möchte doch gerade den Simulator nutzen, was soll geklappt haben?" The guide asked what had come
up in the game while one only wanted to try the way here. Now one chooses: here (this module rolls) or in the game.

Without Tk. find_path (poe2_crafting_path) plays a way through with a fixed seed and as if every step hit; here the dice
fall as on the bench (Action.apply), so a step hits as often as its chance says. After a miss the way goes on from what
came, or on a new white base where that costs less (worth_saving), as with a miss in the game.

A step is done, and stands behind the item with its check, only once it hit: every further try is the same step. One that
makes room hit when the side a wish needs has a place, not when just any modifier went (Fabi, 27.12.2026: an Orb of
Annulment took a suffix, the guide was green, and Life still had no prefix).

Game.play() is one use of a material, or with `until` as many as it takes until the step hit or its time is up. The
window lets it run in a thread of its own (Run): a way from a missed item takes up to a third of a second to work out,
some need dozens of them.
"""

import logging
import random
import threading
import time
from dataclasses import dataclass, field

import poe2_crafting_engine as engine
import poe2_crafting_path as crafting

SECONDS = 5  # as long as "Würfeln, bis es klappt" rolls in one go
TRIES = 20  # a craft with several outcomes may draw one the item has no room for: the bench draws again


@dataclass
class Rolled:
    """What one use of a material did, and where the way goes on."""
    step: crafting.Step
    came: dict = field(repr=False)  # the item right after it
    hit: bool
    gained: list  # the modifiers that came
    gone: list  # those that went
    lost: bool  # one of them was wished for
    missing: list = field(default_factory=list)  # those of them that were
    also: bool = False  # another wish than the step's came, and the item is worth going on with
    wrong: bool = False  # it should make room, and a modifier went that does not
    opened: bool = False  # it missed, but a wish has its place now (a Chaos Orb: _opens)
    fresh: bool = False  # the item is lost: a new white base takes its place
    item: dict = field(default=None, repr=False)  # what to go on with


@dataclass
class Played:
    """What play() leaves behind."""
    last: Rolled
    item: dict = field(repr=False)
    trail: list  # the materials of the steps done on this item
    rolls: int = 0
    bases: int = 0  # new white bases
    used: dict = field(default_factory=dict)  # material: how many
    reached: bool = False  # the aim of the first step is on the item


class Game:
    """The rules of one way: the item's wishes, and way(item) that works out the way from an item with the materials
    of the `enabled` groups."""

    def __init__(self, item, db, wishes, prices, way, rng=None, enabled=engine.CATEGORIES):
        self.db, self.wishes, self.prices, self.way, self.enabled = db, list(wishes), prices, way, enabled
        self.rng = rng or random.Random()
        self.white = engine.new_item(item["base"], item["level"], db)

    def count(self, item, wishes=None):
        return sum(row is not None for row in crafting.reached(item, self.db, self.wishes if wishes is None else wishes))

    def use(self, step):
        """The item after the step's material. A desecrated modifier is revealed at once, the best of the three stays;
        the Omen of Abyssal Echoes draws three others when none of them is wished for."""
        for _ in range(TRIES):
            try:
                item = step.action.apply(self.rng)
            except engine.CraftError:
                continue
            shown = self.offers(item) if item.get("pending") else ()
            if shown and engine.ECHO in step.names and max(map(self.count, shown)) <= self.count({
                    **item, "mods": [row for row in item["mods"] if not row.get("pendingReveal")]}):
                again = next((each for each in engine.choices(item, self.db, "en") if each.step == "echo"), None)
                shown = self.offers(again.apply(self.rng)) if again else shown
            if shown:
                item = max(shown, key=lambda each: (self.count(each), -(self.revealed(each).get("t") or 99)))
            return {**item, "omens": []}
        return None

    def offers(self, item):
        """The items the choices at the Well of Souls make."""
        return [action.apply(self.rng) for action in engine.choices(item, self.db, "en") if action.step == "reveal"]

    @staticmethod
    def revealed(item):
        return next((row for row in reversed(item["mods"]) if row["kind"] == "desecrated"), {})

    def judge(self, step, item):
        """Rolled of an item the step's material made of step.before."""
        before = step.before
        old, new = list(before["mods"]), []
        for row in item["mods"]:
            if row in old:
                old.remove(row)
            else:
                new.append(row)
        there = crafting.reached(before, self.db, self.wishes)
        kept = [wish for wish, row in zip(self.wishes, there) if row is not None]
        still = self.count(item, kept)
        lost = still < len(kept)
        if step.status == "prepare":
            hit = True
        elif step.status == "setup":
            hit = not lost and (not step.room or self.placed(item, step.room))
        else:
            # One of its wishes on top of what was there: a second Fire Resistance fulfils no second "any resistance".
            hit = any(self.count(item, [*kept, wish]) > still for wish in step.wishes)
        gone = [row for row in old if row["side"]]
        return Rolled(step, item, hit, [row for row in new if row["side"]], gone, lost,
                      [row for row in gone if row in there] if lost else [],
                      wrong=step.status == "setup" and not hit and not lost,
                      opened=step.status != "setup" and not hit and not lost and self.placed(item, step.room))

    def placed(self, item, wishes):
        """Whether nothing is in the way of one of the wishes."""
        return any(engine.in_the_way(item, self.db, wish, self.enabled) == 0 for wish in wishes)

    def follow(self, rolled):
        """Where the way goes on: with the item, or on a new white base when it is not worth saving."""
        step, came = rolled.step, rolled.came
        good = rolled.hit and not rolled.lost
        more = self.count(came) > self.count(step.before)
        rolled.item = came
        if not good and not rolled.wrong and not rolled.opened:  # those cost the item nothing it needs
            if not step.tries and not more:
                rolled.fresh = True  # only a white base is gone
            else:
                again = self.way(self.white)
                rolled.fresh = not again.left and not crafting.worth_saving(self.way(came), again, self.prices,
                                                                              crafting.treasure(came, self.db))
            if rolled.fresh:
                rolled.item = self.white
            rolled.also = more and not rolled.hit and not rolled.fresh
        return rolled

    def roll(self, step):
        """One use of the step's material, None when it cannot be used."""
        came = self.use(step)
        return None if came is None else self.follow(self.judge(step, came))

    def on(self, item, wishes):
        """Whether one of the wishes is among those the item fulfils."""
        return any(row is not None and wish in wishes
                   for wish, row in zip(self.wishes, crafting.reached(item, self.db, self.wishes)))

    def play(self, item, trail=(), *, until=False, seconds=SECONDS, stop=None, tell=None):
        """Played: one roll on the item's next step, or with `until` as many as it takes until one of its wishes is on
        the item beside those already there, for so many seconds at most. `stop` is an Event that ends it, tell(rolls)
        hears of every roll. None when there is nothing to roll."""
        end, first, played, aim = time.monotonic() + seconds, self.count(item), None, None
        trail = list(trail)
        while True:
            steps = self.way(item).steps
            rolled = self.roll(steps[0]) if steps else None
            if rolled is None:
                break
            step = steps[0]
            aim = aim or step.wishes
            played = played or Played(rolled, item, trail)
            played.rolls += 1
            for name in step.names:
                played.used[name] = played.used.get(name, 0) + 1
            if rolled.fresh:
                trail = []
                played.bases += 1
            elif rolled.hit or rolled.also or rolled.opened:
                trail = [*trail, step.names]
            item = rolled.item
            played.last, played.item, played.trail = rolled, item, trail
            played.reached = self.count(item) > first and self.on(item, aim)
            if tell:
                tell(played.rolls)
            if not until or played.reached or time.monotonic() >= end or stop is not None and stop.is_set():
                break
        if played:
            self.way(item)  # worked out here, so the window has it at hand
        return played


class Run:
    """Game.play beside the window. It never touches Tk: the window looks at `done` now and then."""

    def __init__(self, game, item, trail, until, seconds=None):
        self.until, self.rolls, self.played = until, 0, None
        self.halt, self.ready = threading.Event(), threading.Event()
        self.work = lambda: game.play(item, trail, until=until, seconds=SECONDS if seconds is None else seconds,
                                      stop=self.halt, tell=self.tell)

    @property
    def done(self):
        return self.ready.is_set()

    def tell(self, rolls):
        self.rolls = rolls

    def start(self):
        threading.Thread(target=self.go, name="crafting-simulator", daemon=True).start()
        return self

    def go(self):
        try:
            self.played = self.work()
        except Exception:  # the window says that it did not work
            logging.exception("Der Simulator konnte nicht würfeln.")
        self.ready.set()

    def wait(self, seconds):
        self.ready.wait(seconds)

    def stop(self):
        self.halt.set()
