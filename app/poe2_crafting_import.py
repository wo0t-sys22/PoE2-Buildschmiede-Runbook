"""An item copied in the game (Ctrl+C or Ctrl+Alt+C, English or German) as the workbench's starting point.

The text gives the base, rarity, item level and modifier lines. Each line is matched against the tiers of the base's
families: numbers stand in as "#", the tier whose ranges hold the values wins, a hybrid tier takes two or three lines.
German lines are matched against the client's own German text of the tiers. An item of 0.5 keeps the modifiers of that
time that nothing gives any more (engine.Bench.legacy). A corrupted, sanctified or mirrored item keeps that state, which
locks it (engine.sealed); its values may lie outside their tiers, then the row holds them as "values". Enchantments of
corruption and the number of sockets come along. What is in the sockets the text shows by its effect only: the augments
that add up to those lines are put in (_socketed).
"""

from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from itertools import combinations_with_replacement
import math
import re

import poe2_crafting_engine as engine

RARITY = re.compile(r"^(?:Rarity|Seltenheit):\s*(\w+)", re.I)
RARITIES = {"normal": "normal", "magic": "magic", "magisch": "magic", "rare": "rare", "selten": "rare",
            "unique": "unique", "einzigartig": "unique", "currency": "currency", "währung": "currency"}
ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I)
SEPARATOR = re.compile(r"^-{4,}$")
# Ctrl+Alt+C: { Prefix Modifier "Swift" (Tier: 1) — Speed } above the lines of one modifier. The German client calls
# the tier "Level" and the modifier's level "Stufe" (ClientStrings ModDescriptionLineTierLevel, 1.0).
ADVANCED = re.compile(r'^\{\s*(?P<kind>[^"{}()—]+?)\s*(?:"[^"{}]*"\s*)?'
                      r"(?:\((?:(?:Tier|Level|Rank|Rang):\s*(?P<tier>\d+))?(?:,\s*)?(?:(?:Lvl|Stufe):\s*\d+)?\)\s*)?"
                      # A hyphen counts after a space only: "Präfix-Modifikator" is one word.
                      r"(?:(?:—|(?<=\s)-)[^{}]*)?\}$", re.I)
ADVANCED_ROLL = re.compile(r"(?<=\d)\([+−-]?\d+(?:[.,]\d+)?\s*[-–—]\s*[+−-]?\d+(?:[.,]\d+)?\)")
TAG = re.compile(r"\s*\((implicit|enchant|rune|crafted|fractured|desecrated|augmented|mutated)\)\s*$", re.I)
NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)?")
PLACEHOLDER = 731000
SLOTS = re.compile(engine.RANGE.pattern + r"|" + NUMBER.pattern, re.I)
SIDE_WORDS = {"prefix": "prefix", "präfix": "prefix", "suffix": "suffix"}
# "{ Fractured Suffix Modifier … }", "{ Brüchig Suffix-Modifikator … }": the kind of the lines below.
KIND_WORDS = {"fractured": "fractured", "brüchig": "fractured", "desecrated": "desecrated", "entweiht": "desecrated",
              "crafted": "crafted", "angefertigt": "crafted"}
# Property lines ("Quality: +20%", "Requires: Level 58") and states the item text carries besides its modifiers.
SOCKETS = re.compile(r"^(?:Sockets?|Fassungen?):\s*(S(?:[\s-]+S)*)\s*$", re.I)
STATE_LINES = {"corrupted": ("corrupted",), "verderbt": ("corrupted",), "twice corrupted": ("corrupted", "twice"),
               "doppelt verderbt": ("corrupted", "twice"), "sanctified": ("sanctified",), "geheiligt": ("sanctified",),
               "mirrored": ("mirrored",), "gespiegelt": ("mirrored",)}
PROPERTY = re.compile(r"^[A-ZÄÖÜ][\w' -]{1,40}: \S")
# "Quality (Fire Modifiers): +20%": a catalyst's quality, already in the values the plain copy shows. The German words
# are those of the client's catalysts ("Feuermodifikatoren"); an unknown kind changes no value.
CATALYST_LINE = re.compile(r"^(?:Quality|Qualität) \((?P<kind>.+)\): \+?(?P<quality>\d+)%", re.I)
CATALYST_WORDS = {"attribute": ("attribut",), "defences": ("defence", "verteidigung", "rüstung"), "chaos": ("chaos",),
                  "lightning": ("lightning", "blitz"), "life": ("life", "leben"), "minion": ("minion", "kreatur"),
                  "mana": ("mana",), "attack": ("attack", "angriff"), "caster": ("caster", "zauber"),
                  "speed": ("speed", "geschwindigkeit"), "cold": ("cold", "kälte"),
                  "physical": ("physical", "physisch"), "fire": ("fire", "feuer")}
SKIPPED = re.compile(r"^(?:Corrupted$|Verderbt$|Unidentified|Nicht identifiziert|Mirrored|Gespiegelt|Note:|Notiz:|"
                     r"Sockets?:|Fassungen?:|Requires|Benötigt|Requirements|Anforderungen|Item Class|Gegenstandsklasse|"
                     r"Quality|Qualität|Twice Corrupted|Doppelt verderbt|Fractured Item$|Brüchiger Gegenstand$|"
                     r"Sanctified$|Geheiligt$|Hinekora's Lock$|Hinekoras Locke$|"
                     # What the client writes below every jewel (ItemDescriptionPassiveJewel).
                     r"Place into an allocated |Platziere das Juwel )", re.I)
# "Grants Skill: Unleash — Unscalable Value" (DescriptionLabelFixedValueStat), with the advanced descriptions on.
FIXED_VALUE = re.compile(r"\s*[—–-]\s*(?:Unscalable Value|Nicht skalierbarer Wert)\s*$", re.I)


# What stands for a modifier the player has yet to reveal: a hidden desecrated one (ClientStrings ItemDisplayVeiled…) and
# the marks of the Conquerors league (ConquerorsCurrencyTypes: "Greater Forgemark", "Blutspur von Rithva").
VEILED = {"desecrated prefix": "prefix", "desecrated suffix": "suffix",
          "entweihtes präfix": "prefix", "entweihtes suffix": "suffix"}
MARK = re.compile(r"^(?:(?P<great>greater |größere )|(?P<perfect>perfect |perfekte ))?(?:forgemark|schmiedespur)$|"
                  r"^(?P<blood>bloodmark|blutspur)(?:ed)?(?: (?:by|von) .+)?$", re.I)


class ImportProblem(ValueError):
    """The text is no item the workbench can take: "empty", "unique", "base" or "unsupported"."""


@dataclass
class Imported:
    item: dict
    unread: list = field(default_factory=list)
    hidden: list = field(default_factory=list)  # lines of modifiers still to be revealed or reforged
    either: bool = False  # the text leaves open whether one of the modifiers is a prefix or a suffix
    # Every modifier stood under its own header and was placed: only then its tier is certain, a copy without headers
    # adds up equal values.
    exact: bool = False
    places: list = field(default_factory=list)  # the text line (from 0) each modifier of the item begins on
    raw: str = ""  # the text itself: the way back to the price check changes it (poe2_crafting_recheck)
    seen: str = ""  # the text read here where that is not `raw`: the item has been on the workbench before


def _plain_number(text):
    return float(text.replace("−", "-").replace(",", "."))


def _kind(kinds):
    """The kind that decides what may happen to a modifier: a fractured one is locked, also a crafted one."""
    return next((kind for kind in ("fractured", "desecrated", "crafted") if kind in kinds), "")


def _skeleton(text):
    """A line with its numbers as "#": the same for a tier line and for a rolled line of that tier."""
    text = engine.RANGE.sub("#", engine.RADIUS.sub("", text))
    text = NUMBER.sub("#", text)
    text = re.sub(r"[+−-]#", "#", text)  # "+(120—139)" in a tier, "+125" on the item
    text = re.sub(r"\s*%", "%", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def tier_shape(lines):
    """The key of a tier's text in engine.Bench.german."""
    return "\n".join(_skeleton(line) for line in lines)


def _values(line):
    return [_plain_number(number) for number in NUMBER.findall(line)]


class _Lines:
    """The tier lines of a base's families in the language of the copied text, by skeleton."""

    def __init__(self, db, base, language):
        self.by_shape = {}
        profile = base.get("profile")
        rows = [(ident, family, tier) for ident in (*db.profiles.get(profile, ()), *db.legacy.get(profile, ()))
                if (family := db.family(ident)) for tier in family["tiers"] if tier["lines"]]
        if language != "de":
            for ident, family, tier in rows:
                self.add(self.by_shape, ident, family, tier, tier["lines"])
            return
        from poe2_build_items import _display_line

        older = {}
        for ident, family, tier in rows:
            if lines := self.german(db, tier):
                self.add(self.by_shape, ident, family, tier, lines)
            self.add(older, ident, family, tier, [self.shown(line, _display_line) for line in tier["lines"]])
        # The Runbook's own translation where the client's text is missing, and for texts copied before 1.0.
        for shape, found in older.items():
            self.by_shape.setdefault(shape, found)

    def holds(self, text):
        """Whether a tier of this one line has the value in its range."""
        return any(_fit(lines, [text])[0] == 0 for *_, lines in self.by_shape.get((_skeleton(text),), ()))

    @staticmethod
    def add(shapes, ident, family, tier, lines):
        shapes.setdefault(tuple(_skeleton(line) for line in lines), []).append((ident, family, tier, tuple(lines)))

    @staticmethod
    def german(db, tier):
        """The client's German lines of a tier with its ranges, or None."""
        text = db.german.get(tier_shape(tier["lines"]))
        if text is None:
            return None
        ranges = iter([slot.group(0) for line in tier["lines"] for slot in SLOTS.finditer(line)])
        return re.sub("#", lambda _: next(ranges), text).split("\n")

    @staticmethod
    def shown(line, translate):
        ranges = []

        def hold(match):
            ranges.append(match.group(0))
            return str(PLACEHOLDER + len(ranges) - 1)

        text = translate(engine.RANGE.sub(hold, line), "de")
        for index, value in enumerate(ranges):
            text = text.replace(str(PLACEHOLDER + index), value, 1)
        return text


def _fit(tier_lines, rolled_lines):
    """How far a tier misses the rolled values (0 when every value lies in its ranges) and the rolls to keep."""
    rolls, miss = [], 0.0
    for template, line in zip(tier_lines, rolled_lines):
        values = _values(line)
        parts = list(SLOTS.finditer(template))
        if len(parts) != len(values):
            return None, None
        for match, value in zip(parts, values):
            if match.group(1) is not None:
                low, high = sorted((_plain_number(match.group(1)), _plain_number(match.group(2))))
                rolls.append(min(max(value, low), high))
                miss += max(0.0, low - value, value - high)
            elif abs(_plain_number(match.group(0)) - value) > 1e-9:
                miss += abs(_plain_number(match.group(0)) - value)
    return miss, rolls


def _spans(lines):
    """The ranges in lines, [(low, high)]: of a tier, or those the game writes behind the values ("34(30-34)%")."""
    return [tuple(sorted((_plain_number(match.group(1)), _plain_number(match.group(2)))))
            for line in lines for match in engine.RANGE.finditer(line.replace(",", "."))]


def _not_ruled_out(family, tier, kind, hint):
    """Whether the header of a modifier, its kind and tier, leaves this tier open. The data counts the tiers of
    essences, alloys and emotions differently from the game."""
    source = family.get("source", "")
    if source in engine.MOD_SOURCES:
        return kind == "crafted"
    return (source != "Desecrated Modifiers" or kind == "desecrated") and hint.get("tier") in (None, tier["t"])


def _catalyst(db, base, kind):
    """The Breach catalyst that gives a ring, an amulet or a jewel this kind of quality ("Fire Modifiers"), or None."""
    words = kind.casefold()
    tag = next((tag for tag, stems in CATALYST_WORDS.items() if any(stem in words for stem in stems)), None)
    goal = "jewel" if base.get("type") == "Jewel" else "jewellery"
    return next((name for name, record in db.currencies.items() if tag and engine.catalyst(record) == (tag, goal)), None)


def _lowered(text, quality):
    """A line without the catalyst's quality in its values: the least the game raises to what it shows
    (engine.enhance rounds down)."""
    def least(match):
        number = match.group(0)
        scale = 10 ** len(number.replace(",", ".").partition(".")[2])
        value = _plain_number(number) * 100 / (100 + quality)
        value = math.copysign(math.ceil(abs(value) * scale - 1e-6) / scale, value)
        return ("+" if number.startswith("+") else "") + f"{value:g}"
    return NUMBER.sub(least, text)


def _implicit_rolls(db, item, texts, german):
    """The values of the base's implicit ranges in the copied implicit lines, None when they are not all found."""
    if not engine.implicit_fields(item, db):
        return None
    if german:
        from poe2_build_items import _display_line
    left, rolls = [text for text in texts], []
    for line in db.bases[item["base"]]["implicit"]:
        if engine.SKILL_LINE.match(line) or not engine.RANGE.search(line):
            continue
        templates = [line]
        if german:
            templates = [*(_Lines.german(db, {"lines": [line]}) or ()), _Lines.shown(line, _display_line), line]
        for template in templates:
            text = next((text for text in left if _skeleton(text) == _skeleton(template)), None)
            if text is not None and (found := _fit([template], [text])[1]) is not None:
                left.remove(text)
                rolls += found
                break
        else:
            return None
    fields = engine.implicit_fields(item, db)
    rolls = [round(value, field["places"]) for value, field in zip(rolls, fields)]
    return rolls if engine.valid_rolls(rolls, fields) else None


def _enchants(db, base, texts, german):
    """The enchantments of corruption among the "(enchant)" lines; other enchantments (an instilled amulet) are none of
    the workbench's."""
    if german:
        from poe2_build_items import _display_line
    mods, left, result = db.corruption["mods"], list(texts), []
    pool = [ident for ident in db.corruption["pools"].get(base.get("profile"), ())]
    pool += [mods[ident]["upgrade"] for ident in pool if mods[ident].get("upgrade")]
    ranked = []
    for ident in pool:
        lines = mods[ident]["lines"]
        shapes = [lines]
        if german:
            shapes = [*filter(None, [_Lines.german(db, {"lines": lines})]), [_Lines.shown(line, _display_line) for line in lines], lines]
        for shape in shapes:
            found = [next((text for text in left if _skeleton(text) == _skeleton(line)), None) for line in shape]
            if None in found:
                continue
            miss, rolls = _fit(shape, found)
            if miss is not None:
                ranked.append((miss, ident, found, rolls))
            break
    for _miss, ident, found, rolls in sorted(ranked, key=lambda entry: entry[:2]):
        if all(text in left for text in found):
            for text in found:
                left.remove(text)
            fields = engine.roll_fields(mods[ident])
            result.append({"tier": ident, "rolls": [round(value, field["places"]) for value, field in zip(rolls, fields)]})
    return result


def _base_key(db, name, rarity, lines=(), granting=()):
    """The workbench's key of a base named in the game: 1.0 name first, then the German and the 0.5 name; a magic
    item's name holds the base between its affix words. Each kind of name goes through all bases before the next: 1.0
    gave a few bases the name another one had in 0.5 ("Attuned Focus"). lines: a German text's, which tell the bases
    apart that share a German name (shared_base). granting: the text's lines, for those that differ in their skill."""
    from poe2_build_items import BASE_DECORATIONS, _items, granted_base, shared_base

    names, german = {}, _items()
    open_bases = [(key, base) for key, base in db.bases.items()
                  if base.get("release", "released") == "released" and not base.get("hidden")]
    for labels in ((base.get("name10") or key for key, base in open_bases),
                   ((german.get(key) or {}).get("de") for key, _base in open_bases),
                   (key for key, _base in open_bases)):
        for label, (key, _base) in zip(labels, open_bases):
            if label:
                names.setdefault(label.casefold(), key)
    plain = name.strip()
    for pattern in BASE_DECORATIONS:  # "Exceptional …", "Superior …", "… (hochwertig)"
        plain = pattern.sub("", plain, count=1)
    plain = plain.casefold()
    label = plain if plain in names else ""
    if not label and rarity == "magic":
        label = max((label for label in names if f" {label} " in f" {plain} "), key=len, default="")
    if label:
        shared = shared_base(label, lines) if lines else ""
        key = granted_base(shared if shared in db.bases else names[label], granting)
        return key if key in db.bases else names[label]
    return None


def _hidden(item, entry):
    """Puts the placeholder of a hidden modifier on the item; False when the line is none or its side is not known."""
    text, _kind, hint, *_line = entry
    side = VEILED.get(" ".join(text.casefold().split()), "")
    row = {"group": "", "tier": "", "t": None, "side": side, "rolls": []}
    if side:
        item["mods"].append({**row, "kind": "desecrated", "pendingReveal": True})
        return True
    mark = MARK.match(text)
    row["side"] = "suffix" if mark and mark.group("blood") else (hint or {}).get("side", "")
    if not mark or not row["side"]:
        return False
    item["mods"].append({**row, "kind": "forged", "forge": {
        "kind": "blood" if mark.group("blood") else "mark",
        "floor": 50 if mark.group("perfect") else 35 if mark.group("great") else 0}})
    return True


# A rune's second effect for druids: "Bonded: 5% increased maximum Mana"; the augments' own lines do not name it.
BONDED = re.compile(r"^(?:Bonded|Verbunden):", re.I)
# The runes that turn modifiers into those of another element: the item says "Forged by the Passion of Aldur" instead.
TRANSFORMS = re.compile(r"\btransforms all .+ modifiers\b", re.I)


def augment_text(name, lines):
    """The lines of an augment as an item with it shows them."""
    return [f"Forged by the {name}" if TRANSFORMS.search(line) else line for line in lines]


PER = re.compile(r"\b(?:per|pro)\s+$", re.I)


def _number(text):
    return Decimal(text.replace(",", ".").replace("−", "-"))


@lru_cache(maxsize=4096)
def augment_effect(line):
    """(what the line of an augment does, the same for both languages and any amount, the numbers that add up where an
    item has two of it, as matches of NUMBER). The Trade site's own text tells them apart: two of "+# to Deflection
    Rating per 10 maximum Runic Ward" give +6 per 10, not per 20. A line it does not know counts what stands behind
    "per" as fixed."""
    from poe2_item_actions import _market_modifier, trade_stat_name

    numbers = list(NUMBER.finditer(line))
    if found := _market_modifier("rune", line, ""):
        text = trade_stat_name(found.id)
        for own in NUMBER.finditer(text):
            # A German line has them in another order.
            same = [number for number in numbers if abs(_number(number.group())) == abs(_number(own.group()))]
            percent = text[own.end():own.end() + 1] == "%"
            if fixed := min(same, key=lambda number: line[number.end():].lstrip().startswith("%") != percent, default=None):
                numbers.remove(fixed)
        return (found.id, found.inverted), tuple(numbers)
    fixed = [number for number in numbers if PER.search(line[:number.start()])]
    return ((_skeleton(line), *(number.group() for number in fixed)),
            tuple(number for number in numbers if number not in fixed))


def _effect(line):
    what, numbers = augment_effect(line)
    return what, tuple(float(_number(number.group())) for number in numbers)


def _added(effects):
    """{effect: its numbers} of several augments together, as the item shows them; None where two do not add up."""
    total = {}
    for what, numbers in effects:
        if what in total and len(total[what]) != len(numbers):
            return None
        total[what] = tuple(map(sum, zip(total[what], numbers))) if what in total else numbers
    return total


def _german(name, lines):
    """An augment's lines as a German item shows them: its words, not the numbers' order, differ ("Alle 4 Sekunden
    erhaltet Ihr für 2 Sekunden Wache in Höhe von 20%")."""
    from poe2_item_actions import _rune_named
    from poe2_lexicon_explain import augments

    def own(texts, language):
        return [" ".join(line.split()) for line in texts.get(language) or () if not BONDED.match(line)]

    wanted = [" ".join(line.split()) for line in lines]
    return next((german for texts in (augments().get(_rune_named(name)) or {}).values()
                 if isinstance(texts, dict) and own(texts, "en") == wanted and (german := own(texts, "de"))), lines)


@lru_cache(maxsize=512)
def _augment_effects(base, german=False):
    """((name, its effects), ...) of the augments the base's sockets can take."""
    from poe2_item_craft import augment_choices

    return tuple((name, tuple(map(_effect, _german(name, lines) if german and not any(map(TRANSFORMS.search, lines))
                                  else augment_text(name, lines))))
                 for name, lines in augment_choices({"base": base}).items() if lines)


def _socketed(base, lines, sockets, german=False):
    """The augments whose effects add up to the item's rune lines, () where none do. Where several sets do, one that
    fills every socket with as few kinds as possible: the lines are the same."""
    lines = [line for line in lines if not BONDED.match(line)]
    wanted = _added(map(_effect, lines)) if sockets and lines else None
    if not wanted:
        return ()
    fitting = [(name, effects) for name, effects in _augment_effects(base, german)
               if all(what in wanted for what, _ in effects)]
    for size in range(sockets, 0, -1):
        for chosen in sorted(combinations_with_replacement(fitting, size), key=lambda each: len({name for name, _ in each})):
            plain = [name for name, effects in chosen if not any(numbers for _what, numbers in effects)]
            if len(set(plain)) < len(plain):
                continue  # "Forged by the Passion of Aldur" stands there once, two of it would say no more
            total = _added(effect for _name, effects in chosen for effect in effects)
            if total is not None and total.keys() == wanted.keys() and all(
                    len(total[what]) == len(numbers) and all(abs(one - other) < .01 for one, other in zip(total[what], numbers))
                    for what, numbers in wanted.items()):
                return tuple(name for name, _ in chosen)
    return ()


def read_item(raw, db=None, language=""):
    """The copied text as a workbench item; ImportProblem if it is none. Lines it cannot place come back in unread."""
    from poe2_item_actions import RAISED_HEADER

    db = db or engine.bench()
    lines = [line.strip() for line in (raw or "").lstrip("\ufeff").splitlines()]
    start = next((index for index, line in enumerate(lines) if RARITY.match(line)), None)
    if start is None or start + 1 >= len(lines):
        raise ImportProblem("empty")
    rarity = RARITIES.get(RARITY.match(lines[start]).group(1).casefold())
    if rarity == "unique":
        raise ImportProblem("unique")
    if rarity not in engine.RARITY_ORDER:
        raise ImportProblem("unsupported")
    # The game's language decides, whatever the Runbook's is: a German Runbook beside an English client is common.
    german = lines[start].casefold().startswith("seltenheit")
    name = lines[start + 1]
    following = lines[start + 2] if start + 2 < len(lines) else ""
    base_line = following if rarity == "rare" and following and not SEPARATOR.match(following) else name
    key = _base_key(db, base_line, rarity, lines if german else (), lines)
    if key is None:
        raise ImportProblem("base")
    base = db.bases[key]
    level = next((int(match.group(1)) for line in lines if (match := ITEM_LEVEL.match(line))), None)
    level = max(1, min(100, level or 82), base.get("dropLevel") or 1)
    item = engine.new_item(key, level, db)
    item["rarity"] = rarity

    table = _Lines(db, base, "de" if german else "en")
    coat = next((match for line in lines if (match := CATALYST_LINE.match(line))), None)
    if coat and (catalyst := _catalyst(db, base, coat["kind"])):
        item["catalyst"], quality = catalyst, int(coat["quality"])
        if quality != engine.CATALYST_QUALITY:
            item["catalystQuality"] = quality

    # The modifier lines: everything after the item level that is no property, with the advanced headers as hints.
    level_index = next((index for index, line in enumerate(lines) if ITEM_LEVEL.match(line)), start + 1)
    candidates, implicits, enchants, runes, states, both = [], [], [], [], set(), set()
    hint = None
    for number, line in enumerate(lines[level_index + 1:], level_index + 1):
        if not line or SEPARATOR.match(line):
            continue
        if header := ADVANCED.match(line):
            words = re.split(r"[\s-]+", header.group("kind").casefold())
            kinds = {KIND_WORDS[word] for word in words if word in KIND_WORDS}
            hint = {"side": next((SIDE_WORDS[word] for word in words if word in SIDE_WORDS), ""),
                    "kind": _kind(kinds), "crafted": "crafted" in kinds,
                    # "{ Corruption Enhancement … }", "{ Verderbnis-Verstärkung … }"
                    "enchant": any(word in ("enhancement", "verstärkung") for word in words),
                    "tier": int(header.group("tier")) if header.group("tier") else None,
                    # "— 20% Increased": the values below are the rolls, without the catalyst's quality.
                    "raised": bool(RAISED_HEADER.search(line)),
                    "implicit": any(word.startswith(("implicit", "implizit")) for word in words)}
            continue
        states.update(STATE_LINES.get(line.casefold(), ()))
        # Under a prefix or suffix header every line is the modifier's, also "Grants Skill: Unleash".
        if SKIPPED.match(line):
            continue
        text, tags = FIXED_VALUE.sub("", line), set()  # "… (crafted) (fractured)": a modifier can be both
        while tag := TAG.search(text):
            tags.add(tag.group(1).casefold())
            text = text[:tag.start()]
        # "Grants Skill: Decompose" is a modifier, "Grants Skill: Level 11 Malice" the base's own.
        if (PROPERTY.match(line) and not (hint and hint["side"]) and not tags - {"augmented"}
                and (_skeleton(text),) not in table.by_shape):
            continue
        kind = next((name for name in ("implicit", "enchant", "rune", "augmented", "mutated") if name in tags), "") or \
            _kind(tags | ({hint["kind"]} if hint else set()))
        kind = "enchant" if not kind and hint and hint["enchant"] else kind
        text = engine.numbered(ADVANCED_ROLL.sub("", text).strip())
        if kind in ("implicit", "enchant", "rune", "augmented", "mutated") or (hint and hint["implicit"]):
            if kind == "enchant":
                enchants.append(text)
            elif kind == "implicit" or not kind:
                implicits.append(text)
            elif kind == "rune":
                runes.append(text)
            continue
        if kind == "fractured" and ("crafted" in tags or hint and hint["crafted"]):
            both.add(line)
        if (_skeleton(text),) not in table.by_shape:
            text = next((other for other in engine.tier_wordings(text) if table.holds(other)), text)
        candidates.append((text, kind, hint, line, number))

    veiled = [entry for entry in candidates if _hidden(item, entry)]
    hidden = [entry[3] for entry in veiled]
    candidates = candidates if not hidden else [entry for entry in candidates if entry[3] not in hidden]
    legacy = db.legacy.get(base.get("profile"), ())
    # Placed on a tier that neither holds its value nor is the one its header names, or while a tier of another level
    # could be meant as well: gloves get "34% increased Critical Hit Chance" from level 58 and, as Kolr's, 75.
    doubtful = []

    def put(item, prefer=""):
        """(the item with the lines it could place, the others, where in the text each modifier begins); prefer: the
        side of a modifier either could hold."""
        unread, places = [], [entry[4] for entry in veiled]
        index = 0
        while index < len(candidates):
            placed = False
            for size in (3, 2, 1):
                group = candidates[index:index + size]
                if len(group) < size or len({entry[2] and id(entry[2]) for entry in group}) > 1:
                    continue
                shape = tuple(_skeleton(entry[0]) for entry in group)
                options = table.by_shape.get(shape)
                if not options:
                    continue
                kind = group[0][1]
                hint = group[0][2] or {}
                ranked = []
                for ident, family, tier, tier_lines in options:
                    texts = [entry[0] for entry in group]
                    if engine.enhanced({"group": ident}, item, db) and not hint.get("raised"):
                        texts = [_lowered(text, engine.catalyst_quality(item)) for text in texts]
                    miss, rolls = _fit(tier_lines, texts)
                    if miss is None:
                        continue
                    source = family.get("source", "")
                    penalty = (0 if (kind == "desecrated") == (source == "Desecrated Modifiers") else 2,
                               # "Crafted" is what an essence, an alloy or an emotion put there.
                               0 if (source in engine.MOD_SOURCES if kind == "crafted" else source == "Base") else 1,
                               0 if not hint.get("side") or hint["side"] == family["side"] else 3,
                               0 if hint.get("tier") is None or hint["tier"] == tier["t"] else 1,
                               int(ident in legacy))
                    # On a sanctified or corrupted item, or one with quality, a value may lie outside the tier its
                    # header names.
                    named = (bool(states or coat) and hint.get("tier") == tier["t"]
                             and hint.get("side") in ("", family["side"]))
                    ranked.append((miss > 0 and not named, sum(penalty), miss, ident, family, tier, rolls, texts))
                # Several lines are one hybrid modifier only when all fit a tier exactly; else they stay modifiers of
                # their own.
                ranked = [entry for entry in ranked if size == 1 or not entry[0]]
                # The range the game writes behind a value tells tiers apart that both hold it.
                spans = _spans(entry[3] for entry in group)
                meant = [entry for entry in ranked if spans and not entry[2] and _spans(entry[5]["lines"]) == spans
                         and hint.get("side") in ("", None, entry[4]["side"])]
                for _missed, _penalty, miss, ident, family, tier, rolls, texts in sorted(ranked, key=lambda entry: (
                        entry[0], bool(meant) and entry not in meant, *entry[1:3], entry[4]["side"] != prefer)):
                    fields = engine.roll_fields(tier)
                    rolls = [round(value, field["places"]) for value, field in zip(rolls, fields)]
                    row_kind = kind if kind in ("crafted", "fractured", "desecrated") else None
                    try:
                        item = engine.set_mod(item, db, ident, tier["id"], tier["t"], rolls, kind=row_kind)
                    except engine.CraftError as error:
                        if str(error) != "tier-level":
                            continue
                        try:
                            # The copied item is the truth: its level reaches the tier it holds.
                            item = engine.set_mod({**item, "level": max(item["level"], tier["ilvl"])}, db, ident,
                                                  tier["id"], tier["t"], rolls, kind=row_kind)
                        except engine.CraftError:
                            continue  # no room for it: the line stays unread
                    if miss > 0 and states:
                        # Sanctification, a Vaal Orb and a Vaal Siphoner move values out of the tier.
                        item["mods"][-1]["values"] = [value for text in texts for value in _values(text)]
                    others = meant or [entry for entry in ranked if not entry[2]
                                       and _not_ruled_out(*entry[4:6], kind, hint)]
                    # A fractured one stays anyway, whatever its level.
                    if miss > 0 and hint.get("tier") != tier["t"] or kind != "fractured" and any(
                            other["side"] == family["side"] and rival["ilvl"] != tier["ilvl"]
                            for *_, other, rival, _rolls, _texts in others):
                        doubtful.append(group[0][3])
                    if group[0][3] in both:
                        item["mods"][-1]["crafted"] = True
                    places.append(group[0][4])
                    placed = True
                    break
                if placed:
                    index += size
                    break
            if not placed:
                unread.append(candidates[index][3])
                index += 1
        return item, unread, places

    # "17% increased Rarity of Items found" can be a prefix or a suffix, the plain text does not say. Taken for the wrong
    # one it can leave no room for another line: then it was on the other side.
    found, either = put(item), False
    if candidates and not any(entry[2] for entry in candidates):
        ways = found, put(item, "prefix"), put(item, "suffix")
        found = min(ways, key=lambda each: len(each[1]))
        either = len({sum(row["side"] == "prefix" for row in way["mods"]) for way, left, _places in ways
                      if len(left) == len(found[1])}) > 1
    item, unread, places = found
    if (rolls := _implicit_rolls(db, item, implicits, german)) is not None:
        item["implicit"] = rolls
    if found := _enchants(db, base, enchants, german) if "corrupted" in states else ():
        item["enchants"] = found
    if match := next((match for line in lines if (match := SOCKETS.match(line))), None):
        if base.get("socketLimit"):
            item["sockets"] = min(match.group(1).upper().count("S"), base["socketLimit"])
            if held := _socketed(key, runes, item["sockets"], german):
                item["augments"] = [*held, *[""] * (item["sockets"] - len(held))]
    if states:
        item = engine.with_state(item, *states)
    exact = not (unread or either or doubtful) and all(entry[2] and entry[2]["side"] for entry in candidates)
    return Imported(item, unread, hidden, either, exact, places, raw or "")
