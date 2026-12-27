"""The search text tool without a window: a search as a sentence, and the text the game understands.

A search is one sentence: "I am looking for BOOTS with MOVEMENT SPEED from 20 % and without …". It names item types,
wishes that belong together with "and" or "or", what must not be on the item, and properties such as the item level.
One search can hold a whole build: every type it needs and all wishes joined by "or".
"""

from copy import deepcopy
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
from itertools import product, repeat
from string import capwords

from poe2_overlay_lookup import search_text
from poe2_regex import available, digit_range

LIMIT = 250                                        # characters the game's search field takes
AREAS = ("gear", "way", "tab", "relic")
# What one chooses from above the search, in the order of the website (Fabi, 26.12.2026). Jewels, Flasks and Charms are
# gear to a search, with a text and modifiers of their own; a search for them names their types.
CATEGORIES = ("gear", "tab", "way", "relic", "jewel", "flask")
SPECIAL = ("jewel", "flask")
GROUPS = {"gear": ("armour", "jewellery", "weapon"), "way": ("way",), "tab": ("tab",), "relic": ("relic",)}
RARITY_WORDS = {"Normal": ("n", "n"), "Magic": ("ma", "m"), "Rare": ("se", "ra")}  # behind "Rarity: ", "Seltenheit: "
OWN_LIMIT = 40
MOST = 9999
# The defences a base has, as the item names them: German client, English client, and the end of both as search parts.
DEFENCES = {"Armour": ("Rüstung", "Armour", "rüstung: ", "armour: "),
            "Evasion": ("Ausweichwert", "Evasion Rating", "chwert: ", "rating: "),
            "EnergyShield": ("Energieschild", "Energy Shield", "schild: ", "shield: ")}

# Key: steps, the part of a search text in the German and the English client, the most digits a value has, the largest
# value. The part is as short as it can be without standing on another line ("m level: " is only "Item Level: ", "rt: stufe"
# is not the level of a granted skill), the client's own words behind it are in LABELS. "#" is the number.
BOUNDS = {
    "gear": {
        "ilvl": ((0, 20, 40, 50, 60, 65, 70, 75, 79, 82), "dsstufe: #", "m level: #", 2, 99),
        "sockets": ((0, 1, 2, 3, 4), "gen:", "ets:", 0, 6),
        "req": ((0, 12, 20, 28, 36, 45, 52, 60, 65), "rt: stufe #", "s: level #", 2, 99),
        "quality": ((0, 5, 10, 15, 20), r"lität.*: \+#", r"ality.*: \+#", 2, 99),
    },
    "way": {
        "tier": ((0, 5, 10, 11, 12, 13, 14, 15, 16), r"n \(level #\)", r"r #\)", 2, 16),
        "pack": ((0, 10, 15, 20, 25, 30, 40), r"größe: \+#", r"size: \+#", 3, 999),
        "rarity": ((0, 10, 20, 30, 40, 60), r"dsselt.*: \+#", r"m rarity: \+#", 3, 999),
        "drop": ((0, 50, 75, 100, 125), r"steine: \+#", r"chance: \+#", 3, 999),
        "mr": ((0, 10, 20, 30, 40, 60), r"rselt.*: \+#", r"r rarity: \+#", 3, 999),
        "eff": ((0, 10, 15, 20, 30), r"kraft: \+#", r"ness: \+#", 3, 999),
        "rev": ((0, 1, 2, 3, 4, 5), "bar: #", "able: #", 1, 6),
    },
    "tab": {
        "uses": ((0, 3, 5, 7, 10), "# nutz", "# use", 2, 99),
        "ilvl": ((0, 65, 75, 79, 81, 82), "dsstufe: #", "m level: #", 2, 99),
    },
    "relic": {"ilvl": ((0, 45, 60, 70, 75, 80, 82), "dsstufe: #", "m level: #", 2, 99)},
}
# What the two clients write on an item (client 1.0.0.5): key: German, English.
LABELS = {
    "class": ("Gegenstandsklasse", "Item Class"), "rarity": ("Seltenheit", "Rarity"),
    "req": ("Erfordert", "Requires"), "sockets": ("Fassungen", "Sockets"), "ilvl": ("Gegenstandsstufe", "Item Level"),
    "rev": ("Wiederbelebungen verfügbar", "Revives Available"),
}
GAINS = {
    "rarity": ("Gegenstandsseltenheit", "Item Rarity"), "pack": ("Monstergruppengröße", "Pack Size"),
    "mr": ("Monsterseltenheit", "Monster Rarity"), "eff": ("Monster-Schlagkraft", "Monster Effectiveness"),
    "drop": ("Chance auf fallen gelassene Wegsteine", "Waystone Drop Chance"),
}


@lru_cache(maxsize=1)
def catalog():
    """What tools/build_regex_items.py gathered, and behind it the Jewels, Flasks and Charms of
    tools/import_regex_extra.py: their modifiers go on counting where the others end."""
    read = lambda name: json.loads(gzip.decompress(Path(__file__).with_name(name).read_bytes()))     # noqa: E731
    data, extra = read("poe2_regex_items.json.gz"), read("poe2_regex_extra.json.gz")
    for row in data["mods"]:
        row.update(extra["strict"].get(row["i"], ()))
    data["types"] += extra["types"]
    data["mods"] += extra["mods"]
    for row, rank in zip(data["mods"], extra["rank"]):
        row["r"] = rank
    for part in ("of", "from", "low", "ways", "caps", "was"):
        data[part].update(extra[part])
    data["bases"] = extra["bases"]
    data["type"] = {row["k"]: row for row in data["types"]}
    data["index"] = {row["i"]: index for index, row in enumerate(data["mods"])}
    return data


def mod(index):
    return catalog()["mods"][index]


def spread(values, count=6):
    """At most this many of the sorted values, the first and the last among them."""
    if len(values) <= count:
        return list(values)
    return [values[round(index * (len(values) - 1) / (count - 1))] for index in range(count)]


def steps(search, index):
    """The least values one can ask a modifier for: those of its tiers on the types of the search. A Ring's Fire Damage
    ends at 34 where a Two Hand Mace's goes on to 209."""
    data, found = catalog(), set()
    for kind in search["types"] or types_of(search["area"]):
        if index in data["of"].get(kind, ()):
            found.update(data["low"][kind][data["of"][kind].index(index)])
    return spread(sorted(found)) if found or search["types"] else mod(index).get("w", [])


def item_type(key):
    return catalog()["type"][key]


def is_special(key):
    """Whether a type is a Jewel, a Flask or a Charm."""
    return item_type(key)["g"] in SPECIAL


def area_of(key):
    group = item_type(key)["g"]
    return "gear" if group in (*GROUPS["gear"], *SPECIAL) else group


def types_of(area, special=False):
    """The types of an area; special: with Jewels, Flasks and Charms, which a search for "any gear" does not offer."""
    groups = GROUPS[area] + SPECIAL * (special and area == "gear")
    return [row["k"] for row in catalog()["types"] if row["g"] in groups]


def category_types(category):
    """The types a new search of a category names; gear, Tablets and Relics need none."""
    return [row["k"] for row in catalog()["types"] if row["g"] == category] if category in ("way", *SPECIAL) else []


def category_of(area, types):
    """The category of a search for these types: "jewel" and "flask" where it names nothing else, else its area."""
    groups = {item_type(kind)["g"] for kind in types}
    return next(iter(groups)) if area == "gear" and len(groups) == 1 and groups <= set(SPECIAL) else area


def category(search):
    return category_of(search["area"], search["types"])


def is_whole(search):
    """Whether a search means all Jewels, or all Flasks and Charms."""
    here = category(search)
    return here in SPECIAL and len(search["types"]) == len(category_types(here))


def said(row, language):
    """A name in the language of the Runbook: German names, English ones in a German or an English interface."""
    return row["n"][{"de": 0, "en": 2}.get(language, 1)]


def fresh(area="gear", types=()):
    """bounds: least values, most: largest values of the properties; a wish has its largest in "max"."""
    return {"area": area, "types": list(types), "want": [], "not": [], "rarity": [], "bounds": {}, "most": {},
            "defence": [], "corrupted": "", "delirious": False, "own": ""}


def blank(category):
    """The empty search of a category."""
    return fresh(category if category in AREAS else "gear", category_types(category))


def armoured(search):
    """Whether the chosen types have a defence to ask for."""
    return search["area"] == "gear" and (not search["types"] or any(
        item_type(kind)["g"] == "armour" and kind != "Quivers" for kind in search["types"]))


def is_empty(search):
    return search == fresh(search["area"])


MARKS = ("", "des", "ess", "lig", "cor", "rune")    # where a modifier comes from, the usual way first


@lru_cache(maxsize=64)
def _origins(area, types):
    """{modifier: where it comes from on the types that can have it, in the most usual way}"""
    data, found = catalog(), {}
    for kind in types or types_of(area):
        for index, mark in zip(data["of"].get(kind, ()), data["from"].get(kind, ()) or repeat("")):
            found[index] = min(MARKS.index(mark), found.get(index, len(MARKS)))
    return found


@lru_cache(maxsize=64)
def _pool(area, types):
    data, first, names = catalog(), {}, {}
    for kind in types:                             # a heading stands where the type puts it that needs it most
        for place, key in enumerate(item_type(kind)["o"]):
            first[key] = min(place, first.get(key, place))
    marks = _origins(area, types)
    for index in sorted(marks, key=marks.get):     # two of one name and one pattern are one choice
        names.setdefault((mod(index)["n"][1], mod(index)["e"]), index)
    order = {key: (first.get(key, 0), place) for place, key in enumerate(data["order"][area])}
    return tuple(sorted(names.values(), key=lambda index: (marks[index], order[mod(index)["h"]], mod(index)["r"])))


def pool(search):
    """The modifiers one can wish for: those of the chosen types, else of the whole area. They stand under their headings,
    what players look for first at the top: Movement Speed on Boots, Skill Levels on Amulets. What none of the types has
    by itself (desecrated, from an essence, league crafting, a corruption or a rune) stands behind, by its origin."""
    return list(_pool(search["area"], tuple(search["types"])))


def heading(search, index):
    """The names of the heading a modifier stands under."""
    mark = _origins(search["area"], tuple(search["types"])).get(index, 0)
    return catalog()["heads"][search["area"]][MARKS[mark] or mod(index)["h"]]


def sections(search, rows):
    """Modifiers of a pool as [(names of the heading, those below it)]."""
    result = {}
    for index in rows:
        result.setdefault(tuple(heading(search, index)), []).append(index)
    return list(result.items())


@lru_cache(maxsize=1)
def _words():
    """([(what players type, what the lines say instead)], longest first; words that say nothing) from
    poe2_regex_words.json, which the website reads as well"""
    data = json.loads(Path(__file__).with_name("poe2_regex_words.json").read_text(encoding="utf-8"))
    phrases = lambda rows: tuple(dict.fromkeys(tuple(search_text(phrase).split()) for phrase in rows))       # noqa: E731
    found = {}
    for lines, typed in data["same"]:
        for phrase in phrases([*lines, *typed]):
            found[phrase] = (*found.get(phrase, ()), *phrases(lines))
    return sorted(found.items(), key=lambda row: -len(row[0])), frozenset(data["skip"])


def _stands(word, words, text):
    """One or two letters are a whole word, three the beginning of one: "ES" is not "Resistance"."""
    return word in words if len(word) < 3 else f" {word}" in text if len(word) == 3 else word in text


def _forms(word):
    """A typed word, and what it is for someone who types "ruestung" where the lines have "rustung" without its dots."""
    parts = [(part, part[0]) if place % 2 else (part,) for place, part in enumerate(re.split("([aou]e)", word))]
    return tuple(form for form in map("".join, product(*parts)) if form == word or len(form) > 3)


def matching(search, query):
    """The modifiers of a search's types that fit some typed words: their names, both of the game's lines, where they come
    from ("desecrated") and what else players call them. Numbers and "and" do not count. Where nothing fits, the words can
    mean a heading."""
    phrases, skip = _words()
    words = [word for word in search_text(query).split() if word not in skip and not word.isdecimal()]
    asked = []                                     # each a list of phrases, one of which has to stand there
    while words:
        phrase, same = next(((phrase, same) for phrase, same in phrases if len(phrase) <= len(words)
                             and all(part in _forms(word) for part, word in zip(phrase, words))),
                            (words[:1], [(form,) for form in _forms(words[0])]))
        asked.append(same)
        del words[:len(phrase)]
    if not asked:
        return pool(search)

    def fits(index, *more):
        text = " " + search_text(" ".join((*mod(index)["n"], mod(index)["t"], mod(index)["g"], *more)))
        there = set(text.split())
        return all(any(all(_stands(word, there, text) for word in phrase) for phrase in same) for same in asked)
    rows, marks = pool(search), _origins(search["area"], tuple(search["types"]))
    return ([index for index in rows if fits(index, *(heading(search, index) if marks[index] else ()))]
            or [index for index in rows if fits(index, *heading(search, index))])


def named(search, name):
    """The modifier with a short name (as a German interface writes it) among those of a search."""
    return next((index for index in pool(search) if mod(index)["n"][1] == name), None)


def make(area, types=(), want=(), *, no=(), either=False, **more):
    search = fresh(area, types)
    search.update(more)
    for wish in want:
        name, least = wish if isinstance(wish, tuple) else (wish, 0)
        index = named(search, name)
        if index is not None:
            search["want"].append({"mod": index, "min": least, "or": bool(either and search["want"])})
    search["not"] = [index for index in (named(search, name) for name in no) if index is not None]
    return search


WHOLE_BUILD = ("Boots", "Gloves", "Helmets", "Body_Armours", "Belts", "Rings", "Amulets")
RISKS = ("Elemental Penetration", "Weniger max. Resistances", "Weniger Recovery", "Monster Crit")
# Key, words (German, German with English game terms, English), the search.
_READY = (
    ("ms", ("Stiefel mit Bewegungsgeschwindigkeit", "Boots mit Movement Speed", "Boots with Movement Speed"),
     dict(area="gear", types=("Boots",), want=(("Movement Speed", 20),))),
    ("build", ("Ganzer Build: Tempo, Leben, Widerstände", "Ganzer Build: Speed, Life, Resistances",
               "Whole build: speed, Life, Resistances"),
     dict(area="gear", types=WHOLE_BUILD, either=True,
          want=("Movement Speed", "Life", "Fire Resistance", "Cold Resistance", "Lightning Resistance"))),
    ("res", ("Ringe mit Widerständen", "Rings mit Resistances", "Rings with Resistances"),
     dict(area="gear", types=("Rings",), want=("Fire Resistance", "Cold Resistance", "Lightning Resistance"), either=True)),
    ("safe", ("Wegsteine ohne die vier Risiken", "Waystones ohne die vier Risiken", "Waystones without the four risks"),
     dict(area="way", types=("Waystones",), no=RISKS)),
    ("t15", ("Wegsteine ab Stufe 15", "Waystones ab Tier 15", "Waystones from Tier 15"),
     dict(area="way", types=("Waystones",), bounds={"tier": 15}, corrupted="no")),
    ("life", ("Rüstung mit viel Leben", "Rüstung mit viel Life", "Armour with a lot of Life"),
     dict(area="gear", types=("Body_Armours", "Helmets", "Gloves"), want=(("Life", 80),))),
    ("rit", ("Ritual-Tafeln mit Omen oder Neuwürfeln", "Ritual Tablets mit Omens oder Rerolls",
             "Ritual Tablets with Omens or Rerolls"),
     dict(area="tab", types=("Ritual_Tablet",), want=("Omen Chance", "Mehr Rerolls"), either=True)),
    ("hon", ("Relikte mit Ehre", "Relics mit Honour", "Relics with Honour"),
     dict(area="relic", want=("Honour Resistance", "Max. Honour", "Honour restored"), either=True)),
    ("sus", ("Tafeln, die Wegsteine bringen", "Tablets, die Waystones bringen", "Tablets that bring Waystones"),
     dict(area="tab", want=("Mehr Waystones",))),
    ("mf", ("Amulette mit Seltenheit", "Amulets mit Item Rarity", "Amulets with Item Rarity"),
     dict(area="gear", types=("Amulets",), want=(("Item Rarity", 12),))),
    ("rsp", ("Relikte mit Tempo", "Relics mit Movement Speed", "Relics with Movement Speed"),
     dict(area="relic", want=("Movement Speed",))),
    ("pack", ("Wegsteine mit großen Gruppen", "Waystones mit viel Pack Size", "Waystones with a lot of Pack Size"),
     dict(area="way", types=("Waystones",), bounds={"pack": 15})),
    ("wand", ("Zauberstäbe für Zauber", "Wands für Spells", "Wands for Spells"),
     dict(area="gear", types=("Wands",), want=("Level aller Spell Skills", ("More Spell Damage", 32)), either=True)),
    ("tpk", ("Tafeln mit Gruppen oder seltenen Monstern", "Tablets mit Pack Size oder Rares",
             "Tablets with Pack Size or Rares"),
     dict(area="tab", want=("Pack Size", "Rare Monsters"), either=True)),
    ("sock", ("Ausrüstung mit zwei Fassungen", "Gear mit zwei Sockets", "Gear with two Sockets"),
     dict(area="gear", bounds={"sockets": 2})),
    ("base", ("Crafting-Basen ab Gegenstandsstufe 79", "Crafting-Bases ab Item Level 79", "Crafting bases from Item Level 79"),
     dict(area="gear", bounds={"ilvl": 79}, rarity=["Normal"])),
)


@lru_cache(maxsize=1)
def _ready():
    return tuple((key, names, make(**{"types": (), **spec})) for key, names, spec in _READY)


def ready(language, area=""):
    """The finished searches as (key, name, search), all or those of one category; each call hands out its own copies."""
    place = {"de": 0, "en": 2}.get(language, 1)
    return [(key, names[place], deepcopy(search)) for key, names, search in _ready() if area in ("", category(search))]


# The text for the game ----------------------------------------------------------------------------------------------
def _digit(value):
    return {0: r"\d", 8: "[89]", 9: "9"}.get(value, f"[{value}-9]")


def at_least(value, digits=3, alone=False):
    """A number from ``value`` up, as short as a pattern can say it: 20 as "[2-9]\\d" where no value has three digits. alone:
    nothing but the number may stand there, so that it needs all its digits."""
    text = str(int(value))
    tail = min(len(text) - 1, len(text) - len(text.rstrip("0")))
    head, tail = text[:len(text) - tail], r"\d" * tail
    parts = [head[:-1] + _digit(int(head[-1]))]
    for index in range(len(head) - 2, -1, -1):
        if head[index] != "9":
            parts.append(head[:index] + _digit(int(head[index]) + 1) + r"\d" * (len(head) - 1 - index))
    parts = [part + tail for part in parts]
    if text == "1" + "0" * (len(text) - 1):
        parts = [r"\d" * len(text) if len(text) > 1 else "[1-9]"]
    if len(text) < digits:
        parts.append(r"\d" * (len(text) + 1) + "+" * (alone and len(text) + 1 < digits))
    return parts[0] if len(parts) == 1 else "(" + "|".join(parts) + ")"


def mod_pattern(index, least, client, most=0, strict=False):
    """The search part of a modifier as (what comes before, piece). Where a wording of it has no number, "an additional Arrow",
    or says "reduced" instead of "increased", a largest value takes that wording in. strict: a part that stands on no other
    line of a Jewel, a Flask or a Charm either."""
    row, german = mod(index), client == "de"
    if strict and (whole := row.get("D" if german else "E")):
        row = {**row, **({"d": whole, "dn": row.get("DN", whole)} if german else {"e": whole, "en": row.get("EN", whole)})}
    turn = row["turn"][german] if "turn" in row else None
    if least == 1 and not (most or turn or "f" in row):      # every item has it
        least = 0
    if not (least or most) or not row.get("w"):
        return "", row["d" if german else "e"]
    if "one" in row and most and least < 2:
        return "", f"{row['one'][german]}|{''.join(_valued(row, 1, german, most))}"
    before, piece = _valued(row, least, german, most)
    if turn:                                       # its piece ends with the number, the word behind it tells the two apart
        start, _, number = piece.rpartition(".*")
        piece = f"{start}.*{number}.*{turn[0]}" if least else f"{start}.*({number}.*{turn[0]}|{turn[1]})"
    return before, piece


def _valued(row, least, german, most):
    """A modifier with a least or a largest value: the number stands before the piece. The piece never holds a number itself:
    with "Advanced Mod Descriptions" the game reads "25(20-30)% increased". Of two numbers, "Adds 5 to 12", the higher one
    counts."""
    part, line = row["d" if german else "e"], row["g" if german else "t"]
    two, to = row.get("zwei"), "bis " if german else "to "
    percent = line[line.index("#") + 1:].startswith("%")
    exact = digit_range(str(least), str(most)) if most else at_least(least, row["x"], True)     # where a word ends before it
    behind = ("[(%]" if row["v"] else "%") if percent else "[( ]" if row["v"] else " "
    if row.get("f"):                                # "Leeches 7.3% of …": read from its first digit on, not from "3%"
        behind = r"([.,]\d+)?" + behind if most else r"\S*" + ("%" if percent else " ")
    lower = (r"\S+ " + to if most else rf"(\S+ {to})?") if two else ""
    sign, piece = f"[ +{'-' * row.get('m', 0)}]", row.get("dn" if german else "en", part)
    if r"\S+" in piece:                             # the piece names the number's place itself
        start, _, end = piece.rpartition(r"\S+")
        return "", start + exact + (r"(\D\S*)?" if most else r"\S*") * bool(row["v"] or row.get("f")) + end
    if two and re.match(r"\^\w+(?: \w+)? \\d\.\*", piece):     # "^fügt \d.*phy", "^fügt angriffen \d.*phy"
        return "", piece.replace(r"\d.*", f"{lower}{exact}{behind}.*", 1)
    before, _, after = piece.partition(".*")

    def stands(words):
        return bool(before) and not before.startswith(("^\\", "$")) and re.search(before, words, re.I) is not None

    if (after and ".*" not in after and not piece.endswith(">") and stands(line[:line.index("#")])
            and not stands(line[line.rindex("#"):])):    # the number stands inside the piece ("Minions have #% ...")
        return "", f"{before}.*{to if two and most else sign}{exact}{behind}.*{after}"
    if not two and line.startswith("#") and re.search(r"\d", line):  # a second, fixed number in the line
        return "", f"^{exact}{behind}.*{piece}"
    if piece.endswith(">"):                         # the words that tell it from others stand before its number
        sign = to if two and most else r"\+" if "+#" in line and not row.get("m") else sign
        return "", f"{piece[:-1]}.*{sign}{exact}{behind}"
    if piece.startswith((r"^\+.*", r"^\d.*")):       # the number is the first thing of the line
        return "", "^" + r"\+" * (piece[2] == "+") + lower + exact + behind + piece[3:]
    if two and most:
        return f"{to}{exact}{behind}.*", piece
    value = r"\b" * (not row.get("f")) + exact if most else at_least(least, row["x"])
    first = "^" if line.startswith("#") else r"\+" if "+#" in line else " "       # what stands before the first digit
    return first * bool(row.get("f")) + value + behind + ".*", piece


def joined(parts):
    """Alternatives in as few characters as possible: "o fire r|o cold r" as "o (fire|cold) r"."""
    parts = list(dict.fromkeys(parts))
    best = (0, None)
    plain = [part for part in parts if not set(part) & set("|()^$\\")]
    for first in plain:
        for head in range(len(first) + 1):
            for tail in range(len(first) - head + 1):
                if head + tail < 2:
                    continue
                start, end = first[:head], first[len(first) - tail:]
                if start.endswith(".") or end.startswith("*"):
                    continue
                group = [part for part in plain if len(part) >= head + tail and part.startswith(start) and part.endswith(end)]
                saved = (len(group) - 1) * (head + tail) - 2
                if saved > best[0]:
                    best = saved, (start, end, group)
    if best[1] is None:
        return "|".join(parts)
    start, end, group = best[1]
    middle = "|".join(part[len(start):len(part) - len(end)] for part in group)
    rest = [part for part in parts if part not in group]
    return "|".join([f"{start}({middle}){end}", *([joined(rest)] if rest else [])])


def alternatives(wishes, client, strict=False):
    """The wishes of one group; those with the same values share their number."""
    by_number = {}
    for wish in wishes:
        before, part = mod_pattern(wish["mod"], wish["min"], client, wish.get("max", 0), strict)
        by_number.setdefault(before, []).append(part)
    result = []
    for before, parts in by_number.items():
        pieces = joined(parts)
        single = len(set(parts)) == 1 or not before or re.fullmatch(r"[^|()]*\([^()]*\)[^|()]*", pieces)
        result.append(before + (pieces if single else f"({pieces})"))
    return "|".join(result)


def wish_groups(search):
    """The wishes, joined where "or" stands: a wish with "or" belongs to the one before it."""
    groups = []
    for index, wish in enumerate(search["want"]):
        if index and wish["or"]:
            groups[-1].append(wish)
        else:
            groups.append([wish])
    return groups


# Prefixes, and as many suffixes, an item can have. A corrupted Waystone has up to four of a side.
SLOTS = {"gear": {"Magic": 1, "Rare": 3}, "way": {"Magic": 1, "Rare": 3}, "tab": {"Magic": 1, "Rare": 2},
         "relic": {"Magic": 1}}


SOCKETLESS = {"Rings", "Amulets", "Belts", "Quivers", "Traps"}


def carries(search, kind, *, rolled=False):
    """Whether one item of a type can have what the search asks for: something of every group of wishes, on as many
    prefixes and suffixes as it has and no two of one family. A rune or a corruption takes no slot; with "rolled" they
    do not count."""
    if search["bounds"].get("sockets") and kind in SOCKETLESS:
        return False
    slots = SLOTS[search["area"]]
    most = max((slots.get(name, 0) for name in search["rarity"] or slots), default=0)
    if search["area"] == "way" and most == 3 and search["corrupted"] != "no":
        most = 4
    room = [(most, most)]
    if most > 1 if is_special(kind) else most == 3 and not rolled:     # a Dusk Ring has four prefixes, a Jewel two
        room = catalog()["caps"].get(kind, room)
    ways = [(side, frozenset(groups), frozenset(lines)) for side, groups, lines in catalog()["ways"].get(kind, ())
            if side < 2 or not rolled]
    asked = sorted(({wish["mod"] for wish in group} for group in wish_groups(search)),
                   key=lambda group: sum(bool(lines & group) for _side, _groups, lines in ways))

    def fill(place, left, taken, there):
        while place < len(asked) and asked[place] & there:
            place += 1
        if place == len(asked):
            return True
        tried = set()
        for side, groups, lines in ways:
            if not lines & asked[place] or groups & taken or (side < 2 and not left[side]):
                continue
            rest = left if side == 2 else (left[0] - (side == 0), left[1] - (side == 1))
            step = rest, groups, lines & frozenset().union(*asked[place:])
            if step not in tried:
                tried.add(step)
                if fill(place + 1, rest, taken | groups, there | lines):
                    return True
        return False
    return any(fill(0, tuple(left), frozenset(), frozenset()) for left in room)


def possible(search):
    """Whether any item can have all the search asks for (Dom, 25.12.2026: three suffixes for a Tablet found nothing)."""
    return any(carries(search, kind) for kind in search["types"] or types_of(search["area"], True))


def _jewels(kinds, german):
    """The parts that find some Jewels, one of which has to stand there, and whether a Time-Lost one has to stay out. All
    Jewels have one class, so their name tells them apart. "… while you have a Ruby and a Sapphire socketed" stands on an
    Emerald: behind its colour a name only goes on with "of"."""
    named = {kind: item_type(kind)["s"][german] for kind in kinds}
    lost = [name for kind, name in named.items() if kind.startswith("Time-Lost")]
    plain = [name for kind, name in named.items() if not kind.startswith("Time")]
    either = lambda names: f"({'|'.join(names)})" if len(names) > 1 else names[0]                    # noqa: E731
    colour, end = [name.split(" ")[-1] for name in lost], "( [^ue]|$)" if german else "( of|$)"
    parts = [("immerw" if german else "timeless")] if "Timeless_Jewel" in named else []
    colours = sum(kind.startswith("Time-Lost") for kind in category_types("jewel"))
    if len(lost) == colours and not plain:
        parts.append("zeitverl" if german else "e-lost")
    elif len(lost) == len(plain) == colours or plain and not lost:
        parts.append(either(plain) + end)
    else:
        if lost:
            parts.append(("zeitv.* " if german else "e-lost ") + either(colour))
        if plain:                                  # "Ruby", "Sapphire Ruby" and "Overgrown Ruby", but no "Time-Lost Ruby"
            parts.append(("(^|[^r] |[^n]er |[^r]ener )" if german else "(^|[^t] |[^s]t )") + either(plain) + end)
    return parts, bool(plain) and not lost


def _gear_terms(kinds, german):
    """The parts for types of gear, one of which has to be the item's. Jewels are found by their name, the rest by its
    class."""
    jewels = [kind for kind in kinds if item_type(kind)["g"] == "jewel"]
    # A class of two names has brackets of its own.
    names = [re.sub(r"^\((.*)\)$", r"\1", item_type(kind)["s"][german]) for kind in kinds if kind not in jewels]
    parts, result = [], []
    if len(jewels) == len(category_types("jewel")):
        names.append("juw" if german else "jew")
    elif jewels:
        parts, no_lost = _jewels(jewels, german)
        if not names:
            result.append(("e: juw" if german else "s: jew", False))
        result += [("zeitverl" if german else "e-lost", True)] * no_lost
    if names:
        several = len(names) > 1 or "|" in names[0]
        parts.insert(0, ("e: " if german else "s: ") + (f"({'|'.join(names)})" if several else names[0]))
    if parts:                                      # behind the class, before what must not be there
        result.insert(sum(not no for _part, no in result), ("|".join(parts), False))
    return result


def terms(search, client):
    """The parts of the text as (pattern, must not be there); all of them have to hold."""
    german, area, result = client == "de", search["area"], []
    names = [item_type(kind)["s"][0 if not german else 1] for kind in search["types"] if area != "way"]
    strict = any(map(is_special, search["types"]))
    if area == "gear":
        result += _gear_terms(search["types"], german)
    elif area == "way":
        if not {*search["bounds"], *search["most"]} & {"tier"}:        # the tier only stands on a Waystone
            result.append(("e: weg" if german else "s: way", False))
    else:
        result.append((joined(names) or {"tab": ("tafel", "tablet"), "relic": ("relikt", "relic")}[area][0 if german else 1],
                       False))
    if search["rarity"]:
        words = [RARITY_WORDS[name][0 if german else 1] for name in search["rarity"]]
        result.append((("heit: " if german else "y: ") + (f"({'|'.join(words)})" if len(words) > 1 else words[0]), False))
    if search["corrupted"]:
        result.append(("rderbt$" if german else "pted$", search["corrupted"] == "no"))
    if search["delirious"]:
        result.append(("deliri", False))
    for key, (_steps, de, en, digits, cap) in BOUNDS[area].items():
        least, most, part = search["bounds"].get(key, 0), search["most"].get(key), de if german else en
        if key == "sockets":
            if least:
                result.append((part + " s" * least, False))
            if most is not None:
                result.append((part + " s" * (most + 1), True))
        elif least:
            number = (digit_range(str(least), str(most)) if most is not None else
                      digit_range(str(least), str(cap)) if key == "tier" else at_least(least, digits))
            edges = (r"\b" if most is not None and side else "" for side in (part.startswith("#"), part.endswith("#")))
            result.append((part.replace("#", number.join(edges)), False))
        elif most is not None:                      # not above it: an item without the line fits as well
            if key == "tier":
                result.append(("e: weg" if german else "s: way", False))
            if most < cap:
                number = digit_range(str(most + 1), str(cap)) if key == "tier" else at_least(most + 1, digits)
                result.append((part.replace("#", number), True))
    if search["defence"]:
        result.append((joined([DEFENCES[key][2 if german else 3] for key in search["defence"]]), False))
    for group in wish_groups(search):
        # "Longer Curses" without a value is not the "25% reduced" the same modifier can be; "without" keeps out both.
        result.append((alternatives([{**wish, "min": 1} if "turn" in mod(wish["mod"]) and not wish["min"]
                                     and not wish.get("max") else wish for wish in group], client, strict), False))
    if search["not"]:
        result.append((alternatives([{"mod": index, "min": 0} for index in search["not"]], client, strict), True))
    return result


def text(search, client):
    """What goes into the game's search field; "" for a search that asks for nothing."""
    if is_empty(search):
        return ""
    parts = [f'"{"!" if no else ""}{pattern}"' for pattern, no in terms(search, client)]
    return " ".join([*parts, *filter(None, [search["own"].strip()])])


def _round(value):
    return value // 10 * 10 if value >= 10 else value


def shorter(search, client):
    """The same search with rounder least values, so that it fits: 183 as 180, 21 as 20. None if that does not help."""
    result = deepcopy(search)
    for wish in result["want"]:
        wish["min"] = _round(wish["min"])
    for key, value in result["bounds"].items():
        if key not in ("tier", "sockets", "rev", "uses"):
            result["bounds"][key] = _round(value)
    return result if len(text(result, client)) < len(text(search, client)) else None


# Example items ------------------------------------------------------------------------------------------------------
def item_lines(item, client):
    """An example item as the game shows it: rows of (kind, text, modifier or None)."""
    german, area = client == "de", area_of(item["y"])
    row = item_type(item["y"])
    classes = {"way": ("Wegsteine", "Waystones"), "tab": ("Tafel", "Tablet"), "relic": ("Relikte", "Relics")}.get(
        area, item.get("c") or (row["d"][:1].upper() + row["d"][1:], capwords(row["e"])))
    rarity = {"Normal": "Normal", "Magic": "Magisch", "Rare": "Selten", "Unique": "Einzigartig"}[item["r"]] if german else item["r"]
    place = 0 if german else 1
    rows = [("class", f"{LABELS['class'][place]}: {classes[place]}", None),
            ("rarity", f"{LABELS['rarity'][place]}: {rarity}", None), ("name", item["b"][place], None)]
    if area == "gear":
        rows += [(key, f"{names[place]}: {item['v'][key]}", None) for key, names in DEFENCES.items()
                 if key in item.get("v", ())]
        if item["q"] > 1:
            rows.append(("req", f"{LABELS['req'][place]}: {'Stufe' if german else 'Level'} {item['q']}", None))
        if item["k"]:
            rows.append(("sockets", f"{LABELS['sockets'][place]}:" + " S" * item["k"], None))
    if area == "way":
        rows.append(("rev", f"{LABELS['rev'][place]}: {item['rev']}", None))
        rows += [(key, f"{names[place]}: +{item['x'][key]}%", None) for key, names in GAINS.items() if item["x"].get(key)]
    rows.append(("ilvl", f"{LABELS['ilvl'][place]}: {item['l']}", None))
    if item.get("u"):
        rows.append(("uses", f"{item['u']} Nutzungen übrig" if german else f"{item['u']} uses remaining", None))
    rows += [("mod", line[1 if german else 2], line[0]) for line in item["m"]]
    if item.get("cor"):
        rows.append(("corrupted", "Verderbt" if german else "Corrupted", None))
    return rows


def item_card(item, client):
    """The example item for the game's own card (poe2_build_items.render_item_card)."""
    from poe2_build_items import SECTIONS, ItemCard

    place, sections = 0 if client == "de" else 1, {}
    keys = {"req": "requirements", "mod": "explicit", "corrupted": "status"}
    title = ""
    for kind, text, _modifier in item_lines(item, client):
        if kind == "name":
            title = text
        elif kind == "class":
            sections.setdefault("properties", []).append(text.split(": ", 1)[1])
        elif kind != "rarity":
            sections.setdefault(keys.get(kind, "properties"), []).append(text)
    return ItemCard(title, "", item["r"].casefold(), "",
                    tuple((SECTIONS[key][place], tuple(lines)) for key, lines in sections.items()), "")


def item_marks(search, item, client):
    """The item's modifier lines a search asks for (True) or keeps out (False)."""
    wanted, kept_out = {wish["mod"] for wish in search["want"]}, set(search["not"])
    return {line[1 if client == "de" else 2]: line[0] in wanted for line in item["m"]
            if line[0] in wanted or line[0] in kept_out}


def finder(search, client):
    """A check whether the text would light up an example item; it reads the item's lines as the game does."""
    rules = [(re.compile(pattern, re.I | re.M), no) for pattern, no in terms(search, client)]
    for part in re.findall(r'"([^"]+)"', search["own"]):
        try:
            rules.append((re.compile(part.lstrip("!"), re.I | re.M), part.startswith("!")))
        except re.error:                           # half typed
            pass

    def found(item):
        words = "\n".join(row[1] for row in item_lines(item, client))
        return all(bool(rule.search(words)) != no for rule, no in rules)
    return found


def examples(search, kind, count):
    """Example items of a type the samples have none of, a Jewel, a Flask or a Charm: modifiers of the type with values of
    their tiers, most of them led by one the search wants. The same ones as on the website."""
    data, group = catalog(), item_type(kind)["g"]
    names, places = data["bases"].get(kind, [item_type(kind)["n"][::2]]), {index: place for place, index in enumerate(data["of"][kind])}
    fixed = {"y": kind, "l": 82, "q": 1, "k": 0, **({"c": ("Juwelen", "Jewels")} if group == "jewel" else {})}
    if not data["ways"][kind]:                     # Timeless Jewels are unique, they roll nothing
        return [{**fixed, "b": names[0][:2], "r": "Unique", "m": []}][:count]

    def usable(index):
        row = mod(index)
        return index in places and not row.get("zwei") and not row.get("f") and (
            "#" not in row["t"] or bool(data["low"][kind][places[index]]))
    ways = [way for way in data["ways"][kind] if way[0] < 2 and all(map(usable, way[2]))]
    rolled = [way for way in ways if not any(data["from"][kind][places[index]] for index in way[2])]
    wishes, result = {wish["mod"]: wish for wish in search["want"]}, []
    for number in range(count):
        rare = group == "jewel" and (number % 2 == 0 or search["rarity"] == ["Rare"])
        left, taken, lines, wanted = [1 + rare, 1 + rare], set(), [], number % 3 < 2      # every third is a stranger

        def take(way):
            side, groups, rows = way
            if (not left[side] or taken.intersection(groups) or any(
                    index in [line[0] for line in lines] or wanted and index in search["not"] for index in rows)):
                return
            left[side] -= 1
            taken.update(groups)
            for index in rows:
                wish, steps_ = wishes.get(index, {}), data["low"][kind][places[index]]
                fit = [step for step in steps_ if wish.get("min", 0) <= step <= (wish.get("max") or MOST)] or steps_
                value = str(fit[(number * 3 + 1) % len(fit)]) if fit else ""
                lines.append([index, *(mod(index)[key].replace("#", value, 1) for key in ("g", "t"))])
        for group_ in wish_groups(search) if wanted else ():
            for place in range(len(group_)):
                asked, before = group_[(number + place) % len(group_)]["mod"], len(lines)
                if way := next((way for way in ways if asked in way[2] and left[way[0]]), None):
                    take(way)
                if len(lines) > before:
                    break
        for side in (0, 1):
            rows = [way for way in rolled if way[0] == side]
            for place in range(len(rows)):
                if left[side]:
                    take(rows[(number * 7 + place * 5 + 2) % len(rows)])
        result.append({**fixed, "b": names[number % len(names)][:2], "r": "Rare" if rare else "Magic", "m": lines})
    return result


def stash(search):
    """Sixteen example items that fit a search: most of the types it names, a few others among them."""
    samples = catalog()["samples"]
    if search["area"] != "gear":
        return samples[{"way": "Waystones"}.get(search["area"], search["area"])]
    kinds = search["types"]
    if not kinds:
        return [item for kind in ("Boots", "Rings", "Body_Armours", "Wands", "Helmets", "Amulets", "Gloves", "Bows")
                for item in samples[kind][4:6]]
    others = [kind for kind in ("Rings", "Helmets", "Amulets", "Gloves", "Boots", "Wands", "Bows", "Belts")
              if kind not in kinds][:4]
    each = -(-12 // len(kinds))
    chosen = {kind: samples.get(kind) or examples(search, kind, each) for kind in kinds}
    result = [item for step in range(each) for kind in kinds for item in chosen[kind][step:step + 1]][:12]
    for place, kind in enumerate(others):
        result.insert(3 + place * 4, samples[kind][place])
    return result[:16]


# Changing a search --------------------------------------------------------------------------------------------------
def set_types(search, area, types):
    """Another choice of types. Wishes the new types also have stay, those of another area go."""
    if area != search["area"]:
        kept = fresh(area, types)
        search.clear()
        search.update(kept)
        return
    tops = [max(steps(search, wish["mod"]), default=0) for wish in search["want"]]
    search["types"] = list(types)
    if not armoured(search):
        search["defence"] = []
    now = pool(search)
    names = {mod(index)["n"][1]: index for index in now}

    def moved(index):
        return index if index in now else names.get(mod(index)["n"][1])
    for wish, before in zip(search["want"], tops):  # a Mace's 209 is more than any Ring has
        top = 0 if moved(wish["mod"]) is None else max(steps(search, moved(wish["mod"])), default=0)
        if top < before and wish["min"] > top:
            wish["min"] = top
            if (wish.get("max") or top) < top:
                wish.pop("max")
    leave(search, [moved(wish["mod"]) for wish in search["want"]])
    search["not"] = list(dict.fromkeys(moved(index) for index in search["not"] if moved(index) is not None))


def leave(search, mods):
    """The wishes with their modifiers of now, None for one that goes. When the first of some joined by "or" goes, the next
    of them takes its place: Life and (Fire or Cold) without Fire is Life and Cold, not Life or Cold."""
    rows, joins, there = [], False, set()
    for wish, index in zip(search["want"], mods):
        joins = joins and wish["or"]               # whether something of its own group is left to join
        if index is not None and index not in there:
            there.add(index)
            rows.append({**wish, "mod": index, "or": joins})
            joins = True
    search["want"] = rows


def wants(search, index):
    return any(wish["mod"] == index for wish in search["want"])


def want(search, index):
    """Wish for a modifier, or take the wish back; it joins with the word the last wish has. The second one on a Tablet
    or a Relic joins with "or": they have few modifiers, and whatever a mechanic such as Expedition gives is a suffix.
    Three of them joined by "and" found no Tablet at all (Dom, 25.12.2026). "and" also becomes "or" where it would leave
    a chosen type without any item: Movement Speed and Cast Speed on Boots and Rings."""
    if wants(search, index):
        drop(search, index)
        return
    drop(search, index)
    count = len(search["want"])
    either = search["want"][-1]["or"] if count > 1 else count == 1 and search["area"] in ("tab", "relic")
    search["want"].append({"mod": index, "min": 0, "or": either})
    if count and not either:
        kinds = search["types"] or types_of(search["area"], True)
        able = [carries(search, kind, rolled=True) for kind in kinds]
        search["want"][-1]["or"] = not (all(able) if search["types"] else any(able))


def refuse(search, index):
    """Keep a modifier off the items, or allow it again."""
    refused = index in search["not"]
    drop(search, index)
    if not refused:
        search["not"].append(index)


def read_range(text, most=MOST):
    """What someone types for a value as (least, largest or None): "25", "20-30", "-30" or "bis 30", "25-". A search
    counts whole values: "7,5" is from 7, "3,5-4,5" from 3 to 4."""
    numbers = [min(most, int(number)) for number in re.findall(r"(\d{1,9})(?:[.,]\d*)?", text)][:2]
    if len(numbers) == 2:
        return min(numbers), max(numbers)
    if not numbers:
        return 0, None
    down = re.match(r"\s*(?:[-–<]|bis|to|up|max)", text, re.I)
    return (0, numbers[0]) if down else (numbers[0], None)


def limit(search, key, least, most=None):
    """A least and a largest value for a property; 0 and None are of no matter, nor is the largest there is."""
    cap = BOUNDS[search["area"]][key][4]
    most = None if most is None or most >= cap else most
    for target, value in ((search["bounds"], min(least, cap) or None), (search["most"], most)):
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value


def limit_wish(search, index, least, most=None):
    """The same for a modifier someone wishes for."""
    for wish in search["want"]:
        if wish["mod"] == index:
            wish["min"] = least
            wish.pop("max", None)
            if most:
                wish["max"] = most


def drop(search, index):
    leave(search, [None if wish["mod"] == index else wish["mod"] for wish in search["want"]])
    search["not"] = [other for other in search["not"] if other != index]


# Own searches in the settings ---------------------------------------------------------------------------------------
def store(search):
    """A search for the settings file: modifiers by their line, so that new game data does not move them. "upto" and the
    largest values among the bounds are how the website and a Runbook before 2.3 read them."""
    ident, only = lambda index: mod(index)["i"], [key for key in search["most"] if not search["bounds"].get(key)]   # noqa: E731
    return {**deepcopy(search), "want": [{**wish, "mod": ident(wish["mod"])} for wish in search["want"]],
            "not": [ident(index) for index in search["not"]],
            "bounds": {**{key: search["most"][key] for key in only if search["most"][key]}, **search["bounds"]}, "upto": only}


@lru_cache(maxsize=1)
def _places():
    data = catalog()
    return {_alike(ident): place for rows in (data["was"], data["index"]) for ident, place in rows.items()}


def _alike(line):
    """A line without its numbers and plurals: "1 additional Shrines" is "an additional Shrine" now, "Skill Gems" "Skills"."""
    line = re.sub(r"\([-\d.–—]+\)|[-+]?(?:#|\d+(?:\.\d+)?)|\ban\b", "#", line.casefold().replace(" gems", "s"))
    return re.sub(r"[es]+\b", "", line)


def places_of(ident):
    """The modifiers a stored line stands for, also one of earlier game data: several where it meant any of them, "+# to
    Strength, Dexterity or Intelligence", none where the game has it no more."""
    data = catalog()
    found = data["index"].get(ident, data["was"].get(ident, _places().get(_alike(ident))))
    return found if isinstance(found, list) else [] if found is None else [found]


def place_of(ident):
    return next(iter(places_of(ident)), None)


def _known(ident):
    """Whether game data ever had the line, even where the game has it no more."""
    return bool(places_of(ident)) or ident in catalog()["was"]


def _fill(search, wishes, refused):
    """Takes wishes, [(stored line, wish)], and lines to keep out from a file."""
    search["want"], places = [], []
    for ident, wish in wishes:
        for number, place in enumerate(places_of(ident) or [None]):
            search["want"].append({**wish, "or": wish["or"] or number > 0})
            places.append(place)
    leave(search, places)
    search["not"] = list(dict.fromkeys(place for ident in refused for place in places_of(ident)))


def _number(value, most=MOST):
    """A whole number from 0 to the most of a file, None for anything else."""
    try:
        return max(0, min(most, int(value)))
    except (TypeError, ValueError, OverflowError):
        return None


def _limits(search, least, most):
    """Takes least and largest values of properties from a file."""
    for rows, target in ((least, search["bounds"]), (most, search["most"])):
        for key, value in dict(rows or {}).items():
            if key in BOUNDS[search["area"]] and (number := _number(value, BOUNDS[search["area"]][key][4])) is not None:
                target[key] = number
    search["bounds"] = {key: value for key, value in search["bounds"].items() if value}
    search["most"] = {key: value for key, value in search["most"].items()
                      if search["bounds"].get(key, 0) <= value < BOUNDS[search["area"]][key][4]}


def _wish(index, least, most, either):
    least, most = _number(least) or 0, _number(most) or 0
    return {"mod": index, "min": least, "or": bool(either), **({"max": most} if most and most >= least else {})}


def restore(record):
    """A stored search; None where it is not one. What the game no longer has is left out."""
    try:
        data, area = catalog(), record["area"]
        if area not in AREAS:
            return None
        search = fresh(area, [kind for kind in record["types"] if kind in data["type"] and area_of(kind) == area])
        _fill(search, [(wish["mod"], _wish(None, wish["min"], wish.get("max"), wish["or"])) for wish in record["want"]], record["not"])
        search["rarity"] = [name for name in record["rarity"] if name in RARITY_WORDS]
        down = {"req", *record.get("upto", ())} if "most" not in record else set(record.get("upto", ()))
        _limits(search, {key: value for key, value in record["bounds"].items() if key not in down},
                {**{key: value for key, value in record["bounds"].items() if key in down}, **record.get("most", {})})
        search["defence"] = [key for key in record["defence"] if key in DEFENCES and armoured(search)]
        search["corrupted"] = record["corrupted"] if record["corrupted"] in ("yes", "no") else ""
        search["delirious"], search["own"] = bool(record["delirious"]), str(record["own"])[:LIMIT]
        return search
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


# Files --------------------------------------------------------------------------------------------------------------
# The families of the website's earlier tool, for the "one of them is enough" of its files.
FAMILIES = {
    "skills": "level.+(?:skills?|gems?)", "movement": "movement speed", "attribute": "strength|dexterity|intelligence|attributes?",
    "resistance": "resistanc", "attackspeed": "attack speed", "castspeed": "cast speed",
    "defence": "armour|energy shield|evasion|block chance|defences|deflection", "life": "life|recovery", "mana": "mana|spirit",
    "critical": "critical", "physical": "physical damage|as extra physical",
    "element": "elemental damage|(?:fire|cold|lightning) damage|damage as extra (?:fire|cold|lightning)",
    "spell": "spell damage", "chaos": "chaos damage|damage as extra chaos",
    "loot": "rarity of items|quantity of items|waystones found|dropped|tribute|logbooks", "encounter": "monster|bosses|pack size",
}


WAYSTONE_TIERS = {"Waystones_low_tier": (1, 5), "Waystones_mid_tier": (6, 10), "Waystones_top_tier": (11, 16)}


@lru_cache(maxsize=4)
def _old_groups(category):
    return {line: row.get("group", "Modifiers") for line, row in available({"cat": category, "types": []}).items()}


def _website(data):
    """(search, what the Runbook has no counterpart for) of a file of the website's tool; the search is None where nothing
    of it is left. "satz" is the search itself, "profile" the form of the earlier tool."""
    exact, profile = data.get("satz"), data.get("profile")
    if isinstance(exact, dict) and exact.get("area") in AREAS:
        keys = "types", "off", "bases", "offBases", "rar", "def", "want", "not"
        missing, record = [], {key: exact.get(key) or [] for key in keys}
        search = fresh(exact["area"])
        wishes = [(wish.get("m", wish.get("mod")), wish.get("min"), wish.get("max"), wish.get("or")) for wish in record["want"]]
        refused, limits = record["not"], (exact.get("b"), exact.get("bis"))
        missing += [*record["off"], *record["bases"], *record["offBases"]]
        missing += ["only these defences"] * bool(exact.get("defNur")) + [
            wish["art"] for wish in record["want"] if wish.get("art") and record["types"] != [wish["art"]]]
        search["corrupted"], search["delirious"] = exact.get("cor"), exact.get("del")
        search["own"] = str(exact.get("own") or "")
    else:
        profile = profile if isinstance(profile, dict) else {}
        area = {"Vendor": "gear", "Waystones": "way", "Tablet": "tab", "Relic": "relic"}[profile["cat"]]
        search, scope = fresh(area), profile.get("scope") or {}
        record = {"types": [*(profile.get("types") or []), *(scope.get("include") or [])], "rar": profile.get("rarities") or [],
                  "def": []}
        away = scope.get("exclude") or []
        missing = [*(kind for kind in away if kind not in WAYSTONE_TIERS), *(scope.get("bases") or []),
                   *(scope.get("excludedBases") or []), *filter(None, [profile.get("defence")])]
        limits, own, tens = ({}, {}), [], bool(profile.get("round"))
        client = next((name for name in (profile.get("client"), data.get("client")) if name in ("de", "en")), "en")
        if area == "way":
            chosen = [kind for kind in WAYSTONE_TIERS if kind in record["types"]]
            tiers = [tier for kind, tier in WAYSTONE_TIERS.items() if kind in (chosen or WAYSTONE_TIERS) and kind not in away]
            record["types"] = []
            if not tiers:
                missing.append("Tier")
            elif len(tiers) < 3:
                limits[0]["tier"], limits[1]["tier"] = tiers[0][0], tiers[-1][1]
                if tiers[-1][0] - tiers[0][1] > 1:  # low and high ones without those between
                    own.append(r'"![lr] ([6-9]|10)\)"')
        for key, value in (profile.get("bounds") or {}).items():
            key = {"level": "req", "revives": "rev"}.get(key, key)
            for target, number, narrow in zip(limits, map(_number, value), (max, min)):
                if number is not None:
                    number = _round(number) if tens and target is limits[0] else number
                    target[key] = narrow(number, target.get(key, number))
        refused, groups = [], {}
        for rule in profile.get("rules") or []:
            line, least = rule["key"], _number(rule.get("min")) or 0
            parts = [part for part in (line, *line.split(" · ")) if _known(f"{area}:{part}")][:1]
            most = _number(rule.get("max"))
            if not parts:
                missing.append(line)
                continue
            fixed = re.search(r"\d+", parts[0]) if "#" not in parts[0] else None     # "+3 to Level of all Melee Skills"
            fixed = int(fixed[0]) if fixed else 0
            least = max(_round(least) if tens else least, fixed)
            if rule.get("use") == "avoid":
                # One of two lines, not only "· Base Prefix" behind it: the website keeps out the whole modifier.
                if fixed and any(part != parts[0] and not part.endswith((" Prefix", " Suffix")) for part in line.split(" · ")):
                    least, fixed = _number(rule.get("min")) or 0, 0
                    least = _round(least) if tens else least
                most = least if fixed else most if most and most >= least else 0
                for place in places_of(f"{area}:{parts[0]}"):
                    if mod(place).get("w") and (least or most):      # this value alone, not the whole modifier
                        own.append(f'"!{"".join(mod_pattern(place, least, client, most))}"')
                    else:
                        refused.append(mod(place)["i"])
                if not places_of(f"{area}:{parts[0]}"):
                    refused.append(f"{area}:{parts[0]}")
            else:
                family = next((name for name, way in (profile.get("familyModes") or {}).items()
                               if way == "any" and name in FAMILIES and re.search(FAMILIES[name], line, re.I)), None)
                old = _old_groups(profile["cat"]).get(line, "Modifiers")
                group = "all" if profile.get("mode") == "any" else (
                    family or (old if (profile.get("groups") or {}).get(old) == "any" else line))
                place, most = place_of(f"{area}:{parts[0]}"), most or None
                again = next(((name, row) for name, rows in groups.items() for row in rows
                              if place is not None and place_of(row[0]) == place), None)
                if again:                          # "+3 …" and "+4 to Level of …" are one modifier now
                    (name, row), either = again, again[0] == group
                    row[1] = (min if either else max)(row[1], least)
                    row[2] = (None if either and None in (row[2], most) else
                              (max if either else min)(filter(None, (row[2], most)), default=None))
                    continue
                groups.setdefault(group, []).append([f"{area}:{parts[0]}", least, most])
        wishes = [(*wish, place > 0) for group in groups.values() for place, wish in enumerate(group)]
        search["corrupted"] = {"corrupt": "yes", "clean": "no"}.get(profile.get("state"))
        search["delirious"] = profile.get("delirious")
        search["own"] = " ".join(filter(None, [*own, str(profile.get("custom") or "")]))
    area, kinds = search["area"], catalog()["type"]
    search["types"] = ["Waystones"] if area == "way" else [
        kind for kind in dict.fromkeys(record["types"]) if kind in kinds and area_of(kind) == area]
    strange = [kind for kind in record["types"] if kind not in kinds and area != "way"]
    _fill(search, [(wish[0], _wish(None, *wish[1:])) for wish in wishes], refused)
    missing += strange + [name for name in record["rar"] if name not in RARITY_WORDS]
    missing += [ident.partition(":")[2] for ident in (*(wish[0] for wish in wishes), *refused) if place_of(ident) is None]
    search["rarity"] = [name for name in record["rar"] if name in RARITY_WORDS]
    missing += [key for key in {**dict(limits[0] or {}), **dict(limits[1] or {})} if key not in BOUNDS[area]]
    _limits(search, *limits)
    search["defence"] = [key for key in record["def"] if key in DEFENCES and armoured(search)]
    search["corrupted"] = search["corrupted"] if search["corrupted"] in ("yes", "no") else ""
    search["delirious"], search["own"] = area == "way" and bool(search["delirious"]), search["own"][:LIMIT]
    lost = is_empty(search) or strange and not search["types"]
    return None if lost else search, list(dict.fromkeys(name.replace("_", " ") for name in missing))


def read_export(data):
    """The searches of a file as [(name or "", search or None, what the Runbook does not know of it)]: one the Runbook saved,
    or one of the website's tool. ValueError where the file holds no search at all."""
    try:
        if data["format"] == "buildschmiede-regex":
            rows = [(str(row.get("name") or "")[:120], restore(row.get("search")), []) for row in data["searches"]
                    if isinstance(row, dict)]
            rows = [row for row in rows if row[1] is not None][:OWN_LIMIT]
        elif data["format"] == "buildschmiede-farming":
            rows = [(str(data.get("name") or "")[:120], *_website(data))]
            rows = [row for row in rows if row[1] is not None or row[2]]
        else:
            rows = []
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
        raise ValueError("file") from error
    if not rows:
        raise ValueError("search")
    return rows
