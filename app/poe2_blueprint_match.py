"""The player's own character against a phase of the build, without any window: the Blueprint planner's third tab
("Was fehlt dir noch?", poe2_blueprint_missing) draws what this module works out.

    match = compare(data.phases[6], data.character)      a Match; both are Setups of poe2_blueprint_data
    match.places                                         one Place per item the build wants, in the order of the slots
    match.upgrades                                       the places that do not fit yet, the most useful first
    match.count("fits"), ("better"), ("missing")

    place.goal, place.own                                the two Items (own None: nothing there)
    place.lines                                          (Line("Level of all Minion Skills", need_text="+4", …), …)
    place.losses                                         what the own item has and the build's does not
    place.why()                                          the sentences behind "Warum zuerst?"

The rules are plain on purpose, nothing here calculates damage:
    A line of the build's item is reached at 80 percent of the guide's value; below that it counts in part. Where the
    guide names no value, the middle tier the base can have at the phase's level stands in for it.
    An item fits when its leading line is reached and two thirds of all important lines are. A unique fits by its name,
    a charm by its trigger, a flask by its size.
    The first upgrade is the place with the most weight times what is still missing there, less what the own item has
    and the build's does not.

Rings, charms, flasks and jewels are compared with the own one that suits them best, wherever it sits, and the two
weapon sets the other way round when that suits better. A hand that only one weapon set fills counts for both
(in_both_sets): what the game locks for both sets stands in the codes only once.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
import re
from types import SimpleNamespace

from poe2_blueprint_calc import DEFENCE_PROPERTIES, consumed_lines, item_view, planned_defences
from poe2_blueprint_data import SLOT_WEIGHT, WANTED_KINDS, number_text, read_item, say
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITIES, RARITY_HEADER, _display_line, _gear_data, _items, canonical_base, item_card
from poe2_item_actions import _english_sections, _english_stat_patterns, _known_english_stat, _trade_category
from poe2_trade_interest import interest, theme

REACHED = .8  # of the guide's value: a roll a little lower is no reason to buy
ENOUGH = 2 / 3  # of the important lines
IMPORTANT = 2  # a line's weight from here on; accuracy, thorns and the like stay out
GROUPS = ("ring", "charm", "flask", "jewel")
GROUP = re.compile(r"(ring|charm|jewel)-?\d*|(?:life|mana)?(flask)\d*", re.I)
MINOR_WEIGHT = {"flask": 1.2, "charm": .8, "jewel": 1.5}
CROSSED = {"main1": "main2", "off1": "off2", "main2": "main1", "off2": "off1"}
MARKED = 1.5  # times the weight of a place the guide itself names for an upgrade
TOO_EARLY = .25  # times the weight of an item the character cannot wear yet
CHANGED = .75  # at least this much is missing at another kind of weapon or a unique one does not have
FILLER = .5  # times the weight of a place where the build wants nothing important, such as a spare weapon set
LOSS = .75  # of the own value: below it the change costs something worth saying
SPIRIT_LOSS = .95  # every point of Spirit holds a skill
UNASKED = .5  # what only the own item has counts half: the build gets it elsewhere

NUMBER = r"(?:\([+-]?\d+(?:\.\d+)?\s*[-–—]\s*[+-]?\d+(?:\.\d+)?\)|\d+(?:[.,]\d+)?)"  # a value or a tier's range
TOKEN = rf"[+-]?{NUMBER}%?"
VALUE = re.compile(rf"({TOKEN})(?:\s+(?:to|bis)\s+({TOKEN}))?")
BOUNDS = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\s*[-–—]\s*([+-]?\d+(?:\.\d+)?)\)")
ROLL_RANGE = re.compile(r"(?<=\d)\([+-]?\d+(?:[.,]\d+)?\s*[-–—]\s*[+-]?\d+(?:[.,]\d+)?\)")  # Ctrl+Alt+C
PROPERTY_LINE = re.compile(r"[A-Za-z ]+: *[\d.,%+ ]*")
KIND_TAG = re.compile(r"\s*\((implicit|enchant|rune|crafted|fractured|desecrated|augmented|mutated)\)\s*$", re.I)
ELEMENTS = ("fire", "cold", "lightning")
RESISTANCE = re.compile(r"[+-]?#%? to (all elemental|(?:fire|cold|lightning|chaos)"
                        r"(?: and (?:fire|cold|lightning|chaos))?) resistances?")
ATTRIBUTES = ("strength", "dexterity", "intelligence")
ATTRIBUTE = re.compile(r"[+-]?# to (all attributes|(?:strength|dexterity|intelligence)"
                       r"(?: and (?:strength|dexterity|intelligence))?)")
LEVELS = re.compile(r"level of all (.+?) skills?\b", re.I)
MINIONS = re.compile(r"\bminions?\b|\ballies\b|companion", re.I)
# What only the character's own hits need; a build that fights with minions has no use for it.
OWN_HITS = frozenset(("physical", "elemental", "chaos", "spell", "attack_speed", "cast_speed", "crit", "projectile",
                      "accuracy", "leech"))
# The lines that have a short name in every language: German, English.
NAMES = {"fire": ("Feuerwiderstand", "Fire Resistance"), "cold": ("Kältewiderstand", "Cold Resistance"),
         "lightning": ("Blitzwiderstand", "Lightning Resistance"), "chaos": ("Chaoswiderstand", "Chaos Resistance"),
         "strength": ("Stärke", "Strength"), "dexterity": ("Geschick", "Dexterity"),
         "intelligence": ("Intelligenz", "Intelligence"), "life": ("Leben", "Life"), "mana": ("Mana", "Mana"),
         "total:energyShield": ("Energieschild", "Energy Shield"), "total:armour": ("Rüstung", "Armour"),
         "total:evasion": ("Ausweichwert", "Evasion Rating"), "total:spirit": ("Wille", "Spirit")}
KIND_LEAD = re.compile(r"^(?:to|zu[rm]?) ", re.I)
LEADING = re.compile(r"^(?:to|zu[rm]?|increased|erhöhte?[rnsm]?|vergrößerte?[rnsm]?) ", re.I)
STOP_WORDS = frozenset("to of the a an all and or with on for from by in increased rating gem skill chance maximum"
                       .split())
# What German lines call after "zu", standing by itself.
ALONE = {"Maximalem Energieschild": "Maximaler Energieschild", "Maximalem Runenschutz": "Maximaler Runenschutz",
         "Maximalem Leben": "Maximales Leben", "Maximalem Mana": "Maximales Mana",
         "Allen Elementarwiderständen": "Alle Elementarwiderstände", "Allen Attributen": "Alle Attribute"}
LESS = ("reduced", "less ", "drawback")
WEAPONS = ("main", "off")


# Lines and their values -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Amount:
    """What an item gives of one kind: (lowest, highest) of its value, two of them for "5 to 8"."""
    numbers: tuple
    english: str
    label: str
    long_label: str = ""  # with the word for its kind: "Increased maximum Energy Shield"
    sign: str = ""
    unit: str = ""
    weight: float = 0
    line: str = ""  # the whole line, or the lines it adds up

    @property
    def value(self):
        """The least it gives; the roll of a unique that may also cost something counts with its best."""
        rolls = [low if low > 0 else high for low, high in self.numbers]
        return sum(rolls) / len(rolls) if rolls else None

    def plus(self, other):
        if len(self.numbers) != len(other.numbers):
            return self
        return replace(self, line="\n".join(filter(None, (self.line, other.line))),
                       numbers=tuple((a + c, b + d) for (a, b), (c, d) in zip(self.numbers, other.numbers)))

    def text(self, language):
        if not self.numbers:
            return ""
        low, high = self.numbers[0][0], self.numbers[-1][1]
        shown = number_text(_plain(low), language)
        if high != low:
            between = "–" if low >= 0 else say(language, " bis ", " to ")
            shown += between + number_text(_plain(high), language)
        return f"{self.sign if low >= 0 else ''}{shown}{self.unit}"


@dataclass(frozen=True)
class Line:
    """One thing the build wants at a place and what the character has of it. Without a value (`need` None) `have` is
    how much of it is there: 1 or None for a charm's trigger, a share of a usual roll for a line the guide only
    names."""
    key: str
    label: str
    need: float | None
    have: float | None
    need_text: str
    have_text: str
    weight: float = 2
    usual: str = ""  # a common roll of it, where the guide names no value

    @property
    def share(self):
        if self.have is None:
            return 0
        if self.need is None:
            return max(0, min(1, self.have))
        return max(0, min(1, self.have / self.need)) if self.need > 0 else 1

    @property
    def met(self):
        return self.share >= REACHED

    @property
    def state(self):
        return "met" if self.met else "part" if self.share > 0 else "open"


def _plain(value):
    return int(value) if float(value).is_integer() else round(value, 2)


def _number(token):
    if bounds := BOUNDS.search(token):
        return tuple(sorted((float(bounds[1]), float(bounds[2]))))
    value = float(re.sub(r"[^\d.\-]", "", token.replace(",", ".")))
    return value, value


def _amounts(text, english, language):
    """[(key, Amount)] of a line: a line for several resistances or attributes counts for each of them."""
    english = KIND_TAG.sub("", english)
    found = None if re.match(r"Grants Skill|Used when", english) else VALUE.search(english)
    if found is None:
        return [(english.casefold(), Amount((), english, text, line=text))]
    tokens = [token for token in found.groups() if token]
    numbers = tuple(_number(token) for token in tokens)
    unit = "%" if tokens[-1].endswith("%") else ""
    sign = "+" if tokens[0].startswith("+") else ""
    template = f"{english[:found.start()]}{'+' if sign else ''}#{unit}{english[found.end():]}".casefold()
    keys = [template]
    if match := RESISTANCE.fullmatch(template):
        keys = ELEMENTS if match[1] == "all elemental" else match[1].split(" and ")
    elif match := ATTRIBUTE.fullmatch(template):
        keys = ATTRIBUTES if match[1] == "all attributes" else match[1].split(" and ")
    elif template in ("+# to maximum life", "+# to maximum mana"):
        keys = [template.rsplit(" ", 1)[1]]
    return [(key, Amount(numbers, english, say(language, *NAMES[key], NAMES[key][1]) if key in NAMES
                         else line_label(text), line_label(text, KIND_LEAD), sign, unit, line=text)) for key in keys]


def line_label(text, lead=LEADING):
    """A line's words without its value: "+4 to Level of all Minion Skills" -> "Level of all Minion Skills"."""
    plain = KIND_TAG.sub("", text)
    found = VALUE.search(plain)
    if found:
        plain = " ".join((plain[:found.start()] + plain[found.end():]).split())
        if not found.start():
            plain = lead.sub("", plain)
    plain = plain[:1].upper() + plain[1:]
    return ALONE.get(plain, plain) if lead is KIND_LEAD else plain


def base_name(item):
    return canonical_base(item.gear.get("base") or item.base or item.name)


def item_class(item):
    """The game's class of an item, such as "Sceptre", "Focus" or "Life Flask"; "" when its base is unknown."""
    return (_gear_data()["bases"].get(base_name(item)) or {}).get("type") or ""


def two_handed(item):
    return "twohand" in (_items().get(base_name(item), {}).get("tags") or ())


def _category(item):
    # The traps of 1.0 have no Trade category yet; they are weapons.
    return _trade_category(base_name(item)) or ("weapon.dagger" if item_class(item) == "TrapTool" else "")


@lru_cache(maxsize=1024)
def _known_totals(base, lines, source):
    """{defence key: (value, whether one of the lines raises it)} of an armour piece, {"spirit": …} of a sceptre.
    `source` holds the values the copied item text states itself."""
    stats = tuple((_gear_data()["bases"].get(base) or {}).get("stats") or ())
    stated, found = dict(source), {}
    raised = {key for keys in consumed_lines(stats, lines).values() for key in keys}
    planned = planned_defences(list(stats), stats, lines, 0)
    for key, term in DEFENCE_PROPERTIES:
        line = next((line for line in planned if re.match(rf"{term}:", line)), None)
        if line and any(re.match(rf"{term}:", stat) for stat in stats):
            numbers = re.findall(r"\d+", line.split(":", 1)[1].replace(",", ""))
            if len(numbers) == 1:
                found[key] = stated.get(key, int(numbers[0])), key in raised
    spirit = next((int(match[1]) for line in stats if (match := re.fullmatch(r"Spirit: (\d+)", line))), None)
    if spirit is not None:
        rolls = [int(match[1]) for line in lines if (match := re.fullmatch(r"(\d+)% increased Spirit", line))]
        found["spirit"] = stated.get("spirit", round(spirit * (1 + sum(rolls) / 100))), bool(rolls)
    return found


def _stated(item):
    """The totals the item text names itself, quality and runes included."""
    if not item.gear.get("sourceText"):
        return ()
    found = {}
    for line in item_view(item.gear)["properties"]:
        for key, term in (*DEFENCE_PROPERTIES, ("spirit", "Spirit")):
            if match := re.match(rf"{term}: (\d+)", line):
                found[key] = int(match[1])
    return tuple(sorted(found.items()))


def readings(item, language, *, runes=True):
    """{key: Amount} of everything an item gives, and the keys of the lines it is bought for. The defences of an armour
    piece and the Spirit of a sceptre count as one total each: base, flat and increased lines together."""
    mods = [mod for mod in item.mods if (runes or mod.kind != "rune") and not PROPERTY_LINE.fullmatch(mod.english)]
    lines = tuple(KIND_TAG.sub("", mod.english) for mod in mods)
    totals = _known_totals(base_name(item), lines, _stated(item)) if item.rarity != "unique" else {}
    local = consumed_lines(tuple((_gear_data()["bases"].get(base_name(item)) or {}).get("stats") or ()), lines) \
        if totals else {}
    found, wanted = {}, []
    for key, (value, raised) in totals.items():
        name = f"total:{key}"
        found[name] = Amount(((value, value),), f"+{value} to {NAMES[name][1]}", say(language, *NAMES[name],
                                                                                    NAMES[name][1]))
        if raised:
            wanted.append(name)
    for mod, line in zip(mods, lines):
        if line in local or "spirit" in totals and re.fullmatch(r"\d+% increased Spirit", line):
            continue
        for key, amount in _amounts(mod.text, line, language):
            found[key] = found[key].plus(amount) if key in found else amount
            if mod.kind in WANTED_KINDS and key not in wanted:
                wanted.append(key)
    return found, wanted


# What matters to the build -------------------------------------------------------------------------------------------

def _words(text):
    """What tells one line from another: "Added Physical Damage" and "Adds 5 to 8 Physical Damage" are the same."""
    return frozenset({"add" if word == "added" else word.rstrip("s")
                      for word in re.findall(r"[a-z]+", text.casefold())} - STOP_WORDS)


class Taste:
    """How much each kind of line matters to a phase: the guide's own priorities for the place first, then what the
    item class is bought for, both seen through the skills the phase raises."""

    def __init__(self, phase):
        raised = Counter(match[1].casefold() for item in phase.items.values() for mod in item.wanted
                         if (match := LEVELS.search(mod.english)))
        most = max(raised.values(), default=0)
        self.levels = {word for word, count in raised.items() if count == most}
        self.minions = any("minion" in word for word in self.levels)
        self.wishes = {}
        for slot, rows in (phase.stat_priorities or {}).items():
            texts = [(row.get("textI18n") or {}).get("en") or row.get("text") or "" for row in rows or ()
                     if isinstance(row, Mapping)]
            self.wishes[slot] = [(text, words) for text in texts if (words := _words(text))]

    def place(self, slot, words):
        """The place of a line in the guide's priorities, None when it names others."""
        return next((index for index, (_text, wish) in enumerate(self.wishes.get(slot, ())) if wish <= words), None)

    def weight(self, slot, category, english):
        named = self.place(slot, _words(english))
        if named is not None:
            return 5 - min(named, 4) / 2
        level = LEVELS.search(english)
        kind = theme(english)
        if level:
            worth = 4 if level[1].casefold() in self.levels else 1
        elif MINIONS.search(english):
            worth = 3 if self.minions else 1
        elif self.minions and kind in OWN_HITS:
            worth = 1
        elif kind == "movement" and category == "armour.boots":
            worth = 4
        else:
            worth = interest(category, english)
        return min(worth, 2) if self.wishes.get(slot) else worth


# A place of the build -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Place:
    slot: str
    state: str  # "fits", "better" (there is a better one) or "missing"
    goal: object  # the build's Item
    own: object | None  # the character's Item it is compared with
    own_slot: str  # where the character has it or would put it
    lines: tuple = ()  # the most important first
    losses: tuple = ()  # (Amount, …): what goes with the own item
    cost: float = 0  # their weight, like the gap's
    gives_up: object | None = None  # the own offhand a two-handed weapon leaves no room for
    blocked_by: object | None = None  # the own two-handed weapon that fills this place
    other_kind: bool = False  # another kind of weapon or offhand
    marked: bool = False  # the guide names it for an upgrade
    early: bool = False  # the character's level is too low for the build's item
    language: str = "de"

    @property
    def label(self):
        return self.goal.label

    @property
    def important(self):
        return tuple(line for line in self.lines if line.weight >= IMPORTANT) or self.lines

    @property
    def gap(self):
        """0 to 1: how much of what the build wants here is still missing."""
        if self.state == "fits":
            return 0
        if self.own is None:
            return 1
        lines = self.important
        total = sum(line.weight for line in lines)
        gap = 1 - sum(line.weight * line.share for line in lines) / total if total else .5
        return max(gap, CHANGED) if self.other_kind or self.goal.rarity == "unique" else gap

    @property
    def balance(self):
        """How much of the change is a gain, 1 when nothing is lost."""
        gain = sum(line.weight * (1 - line.share) for line in self.important)
        return gain / (gain + self.cost) if self.cost and gain else 1

    @property
    def worth(self):
        """The rank of an upgrade: the weight of its place times what is missing there."""
        weight = MINOR_WEIGHT.get(group_of(self.slot)) or SLOT_WEIGHT.get(self.slot, 1)
        filler = self.goal.rarity != "unique" and all(line.weight < IMPORTANT for line in self.lines)
        return weight * self.gap * self.balance * (MARKED if self.marked else 1) * (TOO_EARLY if self.early else 1) \
            * (FILLER if filler and self.lines else 1)

    @property
    def open_line(self):
        """The most important line that is not reached yet."""
        return next((line for line in self.lines if not line.met), None)

    @property
    def kind_text(self):
        """What the chip of an item of another kind says."""
        if self.slot.startswith("off"):
            return say(self.language, "Andere Nebenhand", "Another kind of offhand", "Andere Offhand")
        return say(self.language, "Andere Waffenart", "Another kind of weapon")

    @property
    def gain(self):
        """What the change brings, in as few words as possible."""
        if self.goal.rarity == "unique":
            return say(self.language, *RARITIES["unique"][:2], RARITIES["unique"][1])
        # The base stands above it with its name already.
        line = next((line for line in self.lines if not line.met and line.key != "base"), None)
        if line is None:
            return self.kind_text if self.other_kind else say(self.language, "Bessere Basis", "Better base",
                                                              "Bessere Base") if self.open_line else ""
        if line.need is None:
            return say(self.language, f"{line.label}: höherer Wert", f"{line.label}: higher roll") if line.share \
                else line.label
        if line.have is None:
            return f"{line.need_text} {line.label}"
        return say(self.language, f"{line.need_text} statt {line.have_text} {line.label}",
                   f"{line.need_text} instead of {line.have_text} {line.label}")

    def why(self):
        """Why this one ranks where it does, in plain sentences."""
        tell = lambda de, en: say(self.language, de, en)  # noqa: E731
        found = []
        if self.marked:
            found.append(tell("Der Guide selbst nennt diesen Platz als nächstes Upgrade.",
                              "The guide itself names this slot for the next upgrade."))
        if self.slot.startswith("main"):
            found.append(tell("Die Waffe zählt am meisten für deinen Schaden.",
                              "The weapon counts the most for your damage."))
        elif self.slot == "body":
            found.append(tell("Die Körperrüstung zählt am meisten für deine Verteidigung.",
                              "The body armour counts the most for your defence."))
        if self.blocked_by is not None:
            found.append(tell("Deine Zweihandwaffe belegt diesen Platz noch.",
                              "Your two-handed weapon still fills this slot."))
        elif self.own is None:
            found.append(tell("Hier trägst du noch nichts.", "You wear nothing here yet."))
        elif self.goal.rarity == "unique":
            found.append(tell("Der Build ist auf dieses Item gebaut.", "The build is made around this item."))
        else:
            if self.other_kind:
                found.append(tell("Du trägst hier eine andere Art von Item als der Build.",
                                  "You use another kind of item here than the build."))
            open_lines = [line for line in self.important if not line.met and line.key != "base"]
            if open_lines:
                count = sum(line.key != "base" for line in self.important)
                found.append(tell(f"{len(open_lines)} von {count} wichtigen Werten fehlen dir noch.",
                                  f"You still lack {len(open_lines)} of {count} important values."))
            if any(line.need is None and 0 < line.share < REACHED for line in self.important):
                found.append(tell("Der Guide nennt hier keine Zahlen. Verglichen wird mit einem mittleren Wert für "
                                  "dieses Level.", "The guide names no numbers here. They are compared with a middle "
                                  "roll for this level."))
        if self.balance < .5:
            found.append(tell("Beim Tausch verlierst du auch Wichtiges, darum steht es weiter hinten.",
                              "The change also costs you something important, so it ranks lower."))
        if self.early:
            found.append(tell(f"Du kannst es erst ab Level {self.goal.level} tragen, darum zählt es weniger.",
                              f"You can only wear it from level {self.goal.level}, so it counts for less."))
        found.append(tell("Faustregel aus Platz und fehlenden Werten. Kein berechneter Schaden.",
                          "A rule of thumb from the slot and the missing values. No calculated damage."))
        return tuple(found)


@dataclass(frozen=True)
class Match:
    places: tuple
    upgrades: tuple

    def count(self, state):
        return sum(place.state == state for place in self.places)

    def place(self, slot):
        return next((place for place in self.places if place.slot == slot), None)


def group_of(slot):
    match = GROUP.fullmatch(slot)
    return (match[1] or match[2]).lower() if match else ""


def all_items(setup):
    """The items of a Setup with the jewels of its passive tree, which Path of Building keeps apart: "jewel-<node>"."""
    found = dict(setup.items)
    jewels = setup.raw.get("treeJewels")
    for node, gear in (jewels.items() if isinstance(jewels, Mapping) else ()):
        if isinstance(gear, Mapping) and (item := read_item(f"jewel-{node}", gear, setup.language)):
            found.setdefault(f"jewel-{node}", item)
    return found


def in_both_sets(items, slot):
    """Whether the item in a hand serves both weapon sets: the other set names none of its own for this hand and could
    hold it beside what it has. Codes do not say what is locked, only this shows it."""
    other = CROSSED.get(slot)
    if other is None or slot not in items or other in items:
        return False
    beside = items.get(other.replace("main", "off") if other.startswith("main") else other.replace("off", "main"))
    if beside is None:
        return True
    weapon, offhand = (items[slot], beside) if slot.startswith("main") else (beside, items[slot])
    return item_class(weapon) == "Bow" if item_class(offhand) == "Quiver" else not two_handed(weapon)


class Matcher:
    def __init__(self, phase, character):
        self.phase, self.character, self.language = phase, character, phase.language
        self.taste = Taste(phase)
        self.goals = all_items(phase)
        self.owns = all_items(character)
        self._lines = {}

    # One item against another -----------------------------------------------------------------------------------------

    def lines(self, goal, own):
        """The Lines of the build's item, the most important first."""
        key = goal.slot, own.slot if own else None
        if key not in self._lines:
            self._lines[key] = self._compare(goal, own)
        return self._lines[key]

    def _compare(self, goal, own):
        needs, wanted = readings(goal, self.language)
        has = readings(own, self.language)[0] if own else {}
        unique, category, found = goal.rarity == "unique", _category(goal), []
        for key in wanted:
            need, have = needs[key], has.get(key)
            found.append(Line(key, need.label, need.value, have.value if have and have.numbers else 1 if have else None,
                              need.text(self.language), have.text(self.language) if have else "",
                              max(self.taste.weight(goal.slot, category, need.english), IMPORTANT * unique)))
        kind = item_class(goal)
        if not wanted:
            found = [*self._base(goal, own), *self._wishes(goal, has)]
        if kind in ("Life Flask", "Mana Flask"):
            found = [*self._recovery(goal, own), *found]
        elif kind == "Charm" and goal.rarity != "unique":
            found = [*self._trigger(goal, own), *found]
        twice = {label for label, count in Counter(line.label for line in found).items() if count > 1}
        found = [replace(line, label=needs[line.key].long_label) if line.label in twice and line.key in needs else line
                 for line in found]
        if same_item(goal, own):
            # "Hab ich" counts for the guide's wishes as well, which its own item does not name as lines.
            found = [replace(line, have=line.need or 1, have_text=line.have_text or line.need_text) for line in found]
        # A line of no use to the build stays out while there are others.
        order = sorted(found, key=lambda line: -line.weight)
        return tuple([line for line in order if line.weight >= IMPORTANT] or order)

    def _base(self, goal, own):
        """The base itself, when it is all the guide names: that one, or one of its class at least as high."""
        if goal.minor or not goal.gear.get("base"):
            return []
        same = own is not None and (base_name(own) == base_name(goal) or item_class(own) == item_class(goal)
                                    and _base_level(own) >= _base_level(goal))
        return [Line("base", goal.base or goal.name, None, 1 if same else None, "", "", 6)]

    def _wishes(self, goal, has):
        """The guide's priorities for an item without rolls, each against one line of the own item."""
        found, free = [], dict(has)
        for text, words in self.taste.wishes.get(goal.slot, ()):
            line = affix_line(text)
            if line is None:
                continue
            key, want = _amounts(line, line, "en")[0]
            fitting = [each for each, amount in free.items() if each == key or words <= _words(amount.english)
                       and (each.startswith("total:") or _alike(amount, want))]
            have = free.get(fitting[0]) if fitting else None
            if fitting and not fitting[0].startswith("total:"):
                del free[fitting[0]]  # one own line answers one wish
            label = line_label(_display_line(line, "de") if self.language == "de" else line)
            weight = IMPORTANT if goal.minor else 5 - min(len(found), 4) / 2
            usual = self._usual(goal, line, want, fitting[0] if fitting else "")
            share = None if have is None else have.value / usual if usual and have.numbers else 1
            total = fitting and fitting[0].startswith("total:")
            found.append(Line(line, label, None, share, "", have.text(self.language) if have else "", weight,
                              f"{number_text(round(usual), self.language)}{'' if total else want.unit}"
                              if usual and len(want.numbers) == 1 else ""))
        return found

    def _usual(self, goal, line, want, key):
        """What a usual roll of a line gives, None when the workbench knows none; `key`: a total it is a part of."""
        usual = usual_roll(base_name(goal), line, self.phase.level or 100)
        if usual and key.startswith("total:"):
            base = readings(goal, self.language)[0].get(key)
            usual = base and (base.value * (1 + usual / 100) if want.unit else base.value + usual)
        return usual

    def _asked(self, goal, amount):
        """Whether the guide names this line for an item it gives no rolls for."""
        return any(words <= _words(amount.english) for _text, words in self.taste.wishes.get(goal.slot, ()))

    def _recovery(self, goal, own):
        """What a flask gives back, by its base."""
        def amount(item):
            lines = (_gear_data()["bases"].get(base_name(item)) or {}).get("stats") or ()
            return next((int(match[1]) for line in lines
                         if (match := re.fullmatch(r"(?:Life|Mana) Recovered: (\d+)", line))), None)

        need = amount(goal)
        if need is None:
            return []
        have = amount(own) if own and item_class(own) == item_class(goal) else None
        card = dict(item_card({"base": base_name(goal)}, self.language).sections)
        label = next((line.split(":")[0] for lines in card.values() for line in lines if line.endswith(f": {need}")),
                     "")
        return [Line("recovery", label or item_class(goal), need, have, number_text(need, self.language),
                     number_text(have, self.language) if have else "", 4)]

    def _trigger(self, goal, own):
        """When a charm acts; the build needs that one, not any charm."""
        def line(item):
            return next((mod for mod in item.mods if mod.kind == "implicit"), None) if item else None

        def base_line(item):
            if item is None:
                return None
            return line(item) or line(read_item(item.slot, {"base": base_name(item)}, self.language))

        need, have = base_line(goal), base_line(own)
        if need is None:
            return []
        same = own is not None and (base_name(own) == base_name(goal) or have and have.english == need.english)
        return [Line("trigger", need.text, None, 1 if same else None, "", "", 5)]

    def suits(self, goal, own):
        """How well an own item stands in for one of the build's, to pair rings, charms and weapon sets."""
        if goal.rarity == "unique":
            return 2 if same_unique(goal, own) else 0
        lines = self.lines(goal, own)
        total = sum(line.weight for line in lines)
        share = sum(line.weight * line.share for line in lines) / total if total else 0
        return share + .3 * (item_class(goal) == item_class(own)) + .1 * (base_name(goal) == base_name(own))

    # Which own item belongs to which place ----------------------------------------------------------------------------

    @cached_property
    def pairs(self):
        """{slot of the build: (slot of the character, its Item or None)}."""
        found = {slot: (slot, self.owns.get(slot)) for slot in self.goals}
        goal_sets, own_sets = ({slot[-1] for slot in CROSSED if slot in items} for items in (self.goals, self.owns))
        if len(goal_sets) == len(own_sets) == 1:  # one set against one set, whatever its number
            if goal_sets != own_sets:
                found.update({slot: (crossed, self.owns.get(crossed)) for slot, crossed in CROSSED.items()
                              if slot in self.goals})
        elif any(slot in self.goals or slot in self.owns for slot in ("main2", "off2")):
            def score(turned):
                # A hand the build wants in one set only may be the one the own sets share.
                return sum(self.suits(self.goals[slot], own) for slot, crossed in CROSSED.items() if slot in self.goals
                           and (own := (self.owns.get if crossed in self.goals else self._beside)(
                               crossed if turned else slot)))
            if score(True) > score(False) + .25:
                found.update({slot: (crossed, self.owns.get(crossed)) for slot, crossed in CROSSED.items()
                              if slot in self.goals})
            taken = {own_slot for own_slot, own in found.values() if own}
            for slot, crossed in CROSSED.items():
                if slot in self.goals and found[slot][1] is None:
                    other = CROSSED[found[slot][0]]
                    if other not in taken and in_both_sets(self.owns, other):
                        found[slot] = other, self.owns[other]
                        taken.add(other)
        for group in GROUPS:
            goals = [slot for slot in self.goals if group_of(slot) == group]
            owns = [slot for slot in self.owns if group_of(slot) == group]
            taken = best_pairs(goals, owns, lambda goal, own: self.suits(self.goals[goal], self.owns[own])
                               + .05 * (goal == own))
            found.update({slot: (own, self.owns[own]) for slot, own in taken.items()})
            # A place that stays empty: where the build has it, else wherever there is room.
            free = [slot for slot in goals if slot not in self.owns]
            for slot in goals:
                if slot not in taken:
                    free.sort(key=lambda each, slot=slot: each != slot)
                    found[slot] = (free.pop(0) if free else slot), None
        return found

    def places(self):
        return tuple(self._place(slot, goal, *self.pairs[slot]) for slot, goal in self.goals.items())

    def _place(self, slot, goal, own_slot, own):
        lines = self.lines(goal, own)
        other_kind = own is not None and slot.startswith(WEAPONS) and item_class(own) != item_class(goal) \
            and bool(item_class(own) and item_class(goal))
        gives_up = blocked_by = None
        partner = slot.replace("main", "off") if slot.startswith("main") else slot.replace("off", "main")
        if slot.startswith("main") and two_handed(goal) and partner not in self.goals:
            gives_up = self._beside(CROSSED[partner] if own_slot != slot else partner)
        elif slot.startswith("off") and own is None:
            other = self._beside(CROSSED[partner] if own_slot != slot else partner)
            if other is not None and two_handed(other) and item_class(goal) != "Quiver":
                blocked_by = other
        # A two-handed weapon leaves the build's offhand no room, however good it is.
        crowded = slot.startswith("main") and own is not None and two_handed(own) and not two_handed(goal) \
            and partner in self.goals and item_class(self.goals[partner]) != "Quiver"
        state = "missing" if own is None else "better" if other_kind or crowded else self._state(goal, own, lines)
        losses, cost = self._losses(goal, own)
        character_level = self.character.level
        return Place(slot, state, goal, own, own_slot, lines, losses, cost, gives_up, blocked_by, other_kind,
                     (self.phase.stage.get("gearPriority") or {}).get(slot) == "upgrade",
                     bool(goal.level and character_level and goal.level > character_level), self.language)

    def _beside(self, slot):
        """The own item in a hand, also one the other weapon set shares with it."""
        return self.owns.get(slot) or (self.owns[CROSSED[slot]] if in_both_sets(self.owns, CROSSED[slot]) else None)

    @staticmethod
    def _state(goal, own, lines):
        if goal.rarity == "unique":
            return "fits" if same_unique(goal, own) else "better"
        if same_item(goal, own) or lines and lines[0].met and group_of(goal.slot) in ("charm", "flask"):
            return "fits"
        if not lines:  # words of the guide without anything to compare
            return "fits"
        lines = [line for line in lines if line.weight >= IMPORTANT] or lines
        leads = len(lines) == 1 or lines[0].weight > lines[1].weight
        enough = sum(line.met for line in lines) >= ENOUGH * len(lines) - 1e-9
        return "fits" if enough and (lines[0].met or not leads) else "better"

    def _losses(self, goal, own):
        """The important things the own item has and the build's gives clearly less of, and their weight together.
        Runes move along."""
        if own is None or same_unique(goal, own):
            return (), 0
        gets, wanted = readings(goal, self.language)
        category, found, cost = _category(own), [], 0
        for key, amount in readings(own, self.language, runes=False)[0].items():
            enough = SPIRIT_LOSS if key.endswith("spirit") else LOSS
            if not amount.numbers or key in gets and gets[key].value >= amount.value * enough:
                continue
            if not wanted and self._asked(goal, amount):
                continue
            weight = max(self.taste.weight("", category, amount.english), 3 if key.startswith("total:") else 0)
            if weight < IMPORTANT or amount.value <= 0:
                continue
            cost += UNASKED * weight * (1 - max(0, gets[key].value) / amount.value if key in gets else 1)
            if key in gets and len(amount.numbers) == 1:
                rest = amount.value - gets[key].value
                amount = replace(amount, numbers=((rest, rest),))
            found.append(replace(amount, weight=weight))
        return tuple(sorted(found, key=lambda amount: -amount.weight)), cost


def _base_level(item):
    return (_gear_data()["bases"].get(base_name(item)) or {}).get("reqLevel") or 1


@lru_cache(maxsize=1)
def _affix_lines():
    """((words, line), …) of every line gear can roll."""
    return tuple({line: (_words(line), line) for tiers in _gear_data()["tiers"].values()
                  for lines in tiers.values() for line in lines}.values())


@lru_cache(maxsize=256)
def affix_line(text):
    """The line a priority of the guide means: the one with all its words and the fewest others. None for advice that
    names no line, such as "compare the Lead Trap as well"."""
    words, plain = _words(text), text.casefold()
    more, less = ("increased" in plain, any(word in plain for word in LESS))
    for wanted in dict.fromkeys((words, words - {"weapon"})):  # "Added weapon Physical Damage"
        found = [(any(word in line for word in LESS) != less, ("increased" in line) != more, len(have), len(line), line)
                 for have, line in _affix_lines() if wanted and wanted <= have]
        if found:
            return min(found)[-1]
    return None


def wish_label(text, language):
    """What a priority of the guide asks for, in the game's words and without a value: "Attack speed" -> "Increased
    Attack Speed". "" for advice that names no line."""
    line = affix_line(text)
    if line is None:
        return ""
    amounts = _amounts(line, line, language)
    if len(amounts) == 1 and amounts[0][0] in NAMES:
        return amounts[0][1].label
    return line_label(_display_line(line, "de") if language == "de" else line, KIND_LEAD)


def telling_mods(phase, item):
    """The modifiers an item is bought for, the most telling first: by the weights of the comparison, where a roll far
    below a usual one counts half; among equals the ones buyers of its class look for."""
    taste, category = Taste(phase), _category(item)

    def rank(mod):
        usual, weight = usual_roll(base_name(item), mod.english, phase.level or 100), \
            taste.weight(item.slot, category, mod.english)
        value = _amounts(mod.english, mod.english, "en")[0][1].value
        share = min(1, value / usual) if usual and value else 1
        return -(weight if share >= .5 else weight / 2), -interest(category, mod.english), -share
    return sorted(item.wanted, key=rank)


def _alike(amount, other):
    """Whether two lines count the same way: per cent, a plain number or a range such as "5 to 8"."""
    return amount.unit == other.unit and len(amount.numbers) == len(other.numbers)


@lru_cache(maxsize=512)
def usual_roll(base, line, level):
    """The middle of the middle tier a base can have of a line up to a level, None when the workbench knows none."""
    import poe2_crafting_engine as engine

    db, tiers = engine.bench(), {}
    for ident in db.profiles.get((db.bases.get(base) or {}).get("profile"), ()):
        family = db.family(ident) or {}
        for tier in family.get("tiers", ()) if family.get("source") == "Base" else ():
            if len(tier["lines"]) == 1 and tier["ilvl"] <= level and _shape(tier["lines"][0]) == _shape(line):
                numbers = [value for _key, amount in _amounts(tier["lines"][0], tier["lines"][0], "en")[:1]
                           for bounds in amount.numbers for value in bounds]
                if numbers:
                    tiers[tier["ilvl"]] = sum(numbers) / len(numbers)
    order = [tiers[each] for each in sorted(tiers)]
    return order[len(order) // 2] if order else None


def _own_words(gear):
    return {key: value for key, value in gear.items() if key not in ("goal", "mod")}


def same_item(goal, own):
    """The build's very item, as "Hab ich" puts it on the character."""
    return own is not None and _own_words(goal.gear) == _own_words(own.gear)


def same_unique(goal, own):
    if goal.rarity != "unique" or own is None or own.rarity != "unique":
        return False
    name = lambda item: str(item.gear.get("unique") or item.name).casefold()  # noqa: E731
    return name(goal) == name(own) or goal.name.casefold() == own.name.casefold()


def best_pairs(goals, owns, score):
    """{goal: own} with the highest sum of scores; every own one stands for one goal at most."""
    owns = tuple(owns)[:12]  # more jewels than any passive tree holds
    values = {(goal, own): score(goal, own) for goal in goals for own in owns}

    @lru_cache(maxsize=None)
    def best(index, used):
        if index == len(goals):
            return 0, ()
        top = best(index + 1, used)
        for place, own in enumerate(owns):
            if not used >> place & 1:
                total, rest = best(index + 1, used | 1 << place)
                total += values[goals[index], own]
                if total > top[0]:
                    top = total, ((goals[index], own), *rest)
        return top

    # A place without any likeness still faces an own item: there is something to replace.
    found = dict(best(0, 0)[1])
    spare = [own for own in owns if own not in found.values()]
    for goal in goals:
        if goal not in found and spare:
            found[goal] = spare.pop(0)
    return found


def compare(phase, character):
    """The Match of a character against a phase, None without a character."""
    if character is None:
        return None
    places = Matcher(phase, character).places()
    order = {place.slot: index for index, place in enumerate(places)}
    ranked = sorted((place for place in places if place.state != "fits"),
                    key=lambda place: (-round(place.worth, 6), order[place.slot]))
    return Match(places, tuple(ranked))


# The own character gets an item ---------------------------------------------------------------------------------------

def _shape(line):
    """A line with every value as "#", the same for a tier's range and for a roll."""
    return re.sub(NUMBER, "#", line).replace("+#", "#").casefold()


@lru_cache(maxsize=1)
def _german_shapes():
    """{shape of a German line: its English line} for every line gear can roll."""
    return {_shape(_display_line(line, "de")): line for _, line in reversed(_affix_lines())}


def _english_line(line):
    """A line of a German copy the item reader did not know, such as a roll above its base's own tiers."""
    english = _german_shapes().get(_shape(line))
    if english is None:  # such as "zur Stufe aller Fallen-Fertigkeiten", the client's own words since 1.0
        return _known_english_stat(line, _english_stat_patterns())
    rolls = iter(re.findall(r"\d+(?:[.,]\d+)?", line))
    return re.sub(NUMBER, lambda match: next(rolls, match[0]).replace(",", "."), english)


def read_copy(raw):
    """The gear record of an item copied in the game (Ctrl+C or Ctrl+Alt+C, German or English), None for any other
    text. Its lines are kept in English, so it reads like an item out of Path of Building."""
    raw = (raw or "").strip().lstrip("\ufeff").strip()
    if not raw or len(raw) > 32000 or not RARITY_HEADER.search(raw):
        return None
    gear = _pob_item(SimpleNamespace(text=ROLL_RANGE.sub("", raw)))
    if not gear.get("base") or gear["rarity"] not in RARITIES:
        return None
    card = item_card(gear, "en")
    base = canonical_base(card.base or card.title)
    if (_gear_data()["bases"].get(base) or {}).get("type") not in PLACES:
        return None
    groups = _english_sections(gear, card, base)
    if re.search(r"^Seltenheit:", raw, re.M | re.I):
        groups = {key: lines if key in ("properties", "requirements") else [_english_line(line) for line in lines]
                  for key, lines in groups.items()}
    lines = [f"Rarity: {RARITIES[gear['rarity']][1]}"]
    lines += [card.title, base] if gear["rarity"] in ("rare", "unique", "relic") else [base]
    lines += [line for line in groups.get("properties", ()) if ":" in line]
    level = next((match[1] for line in groups.get("requirements", ()) if (match := re.search(r"Level:? (\d+)", line))),
                 None)
    if level:
        lines.append(f"LevelReq: {level}")
    implicit = groups.get("implicit", ())
    lines += [f"Implicits: {len(implicit)}", *implicit]
    for kind in ("enchant", "rune", "explicit", "crafted", "fractured", "desecrated", "mutated"):
        for line in groups.get(kind, ()):
            if not PROPERTY_LINE.fullmatch(line):
                lines.append(line if kind == "explicit" else f"{{{kind}}}{line}")
    record = {"sourceName": card.title, "base": base, "sourceText": "\n".join(lines), "rarity": gear["rarity"]}
    if gear.get("unique"):
        record["unique"] = gear["unique"]
    return record


# The places of an item class; a one-handed weapon may also sit in the offhand.
PLACES = {"Helmet": ("helm",), "Body Armour": ("body",), "Gloves": ("gloves",), "Boots": ("boots",), "Belt": ("belt",),
          "Amulet": ("amulet",), "Ring": ("ring1", "ring2", "ring3"), "Charm": ("charm1", "charm2", "charm3"),
          "Life Flask": ("flask1", "lifeFlask"), "Mana Flask": ("flask2", "manaFlask"), "Jewel": ("jewel-1",),
          **dict.fromkeys(("Shield", "Buckler", "Focus", "Quiver"), ("off1", "off2")),
          **dict.fromkeys(("Sceptre", "Wand", "Dagger", "Claw", "Spear", "Flail", "One Hand Sword", "One Hand Axe",
                           "One Hand Mace"), ("main1", "main2", "off1", "off2")),
          **dict.fromkeys(("Staff", "Quarterstaff", "Warstaff", "Bow", "Crossbow", "Talisman", "TrapTool",
                           "Two Hand Sword", "Two Hand Axe", "Two Hand Mace"), ("main1", "main2"))}


def place_for(gear, match, chosen="", shown=""):
    """The character's slot a pasted item goes to: the chosen place when it can sit there, else the first open place
    of the build for it. Without an open one the place that shows goes before another that is no better off, then the
    one whose own item is of less use: of two worn rings the better one stays."""
    kind = (_gear_data()["bases"].get(canonical_base(gear["base"])) or {}).get("type")
    slots = PLACES[kind]
    jewel = kind == "Jewel"
    own_kind = [place for place in match.places if (group_of(place.slot) == "jewel" if jewel else place.slot in slots)
                and (group_of(place.slot) != "flask" or item_class(place.goal) in (kind, ""))] if match else []
    picked = next((place for place in own_kind if place.slot == chosen), None)
    if picked is None:
        own_kind.sort(key=lambda place: (item_class(place.goal) != kind,
                                         ("missing", "better", "fits").index(place.state), place.slot != shown,
                                         -place.gap))
        picked = own_kind[0] if own_kind else None
    return picked.own_slot if picked else slots[0]


def with_item(plan, slot, gear):
    """A copy of the character's plan with an item at a slot. A two-handed weapon leaves the offhand beside it no
    room, and the other way round; a bow keeps its quiver."""
    plan = deepcopy(plan)
    plan.pop("pobStats", None)  # Path of Building worked those out with the item before
    jewels = plan.get("treeJewels")
    if slot.startswith("jewel-") and isinstance(jewels, dict) and slot[6:] in jewels:
        jewels[slot[6:]] = deepcopy(dict(gear))
        return plan
    items = plan.setdefault("gear", {})
    items[slot] = deepcopy(dict(gear))
    if slot.startswith(WEAPONS):
        beside = slot.replace("main", "off") if slot.startswith("main") else slot.replace("off", "main")
        weapon, offhand = (read_item(each, items[each], "en") if isinstance(items.get(each), Mapping) else None
                           for each in sorted((slot, beside)))
        if weapon and offhand and two_handed(weapon) and item_class(offhand) != "Quiver":
            del items[beside]  # a saved plan holds items only, no empty places
    return plan


def with_goal(plan, place):
    """"Hab ich": the character wears the build's item from now on, with the guide's values."""
    return with_item(plan, place.own_slot, _own_words(place.goal.gear))

