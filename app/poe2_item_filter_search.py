"""The item filter window's search (Fabi, 22.12.2026): one field that knows the whole filter tool, item classes, bases,
kinds, the filter's sections, the player's changes and the window's own options, and understands a wish such as
"Ich will Armour Evasion Bases nicht mehr sehen". It finds like the options search (poe2_settings_catalog.fold) and
answers with what to open and, where an item can go, the rule that hides it. No Tk."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re

from poe2_item_filter import base_data, base_info
from poe2_item_filter_rules import (ARMOUR_CLASSES, DEFENCES, FAMILY_NAMES, GEAR_CLASSES, GEAR_RARITIES,
                                    JEWELLERY_CLASSES, RARITY_CLASSES, WEAPON_CLASSES, Rule, class_of_base,
                                    describe_rule, language_index, top_bases)
from poe2_settings_catalog import fold

# Words that say what should happen. The longer phrases first: "nicht mehr sehen" holds "sehen".
KEEP_WORDS = ("nicht mehr ausblenden", "nicht ausblenden", "nicht mehr verstecken", "nicht verstecken", "dont hide",
              "don t hide", "do not hide", "never hide", "stop hiding")
HIDE_WORDS = ("nicht mehr sehen", "nicht sehen", "nicht mehr anzeigen", "nicht mehr zeigen", "nicht mehr",
              "nicht anzeigen", "nicht zeigen", "ausblenden", "verstecken", "verbergen", "loswerden", "entfernen",
              "weg", "raus", "nerven", "nervt", "keine", "kein", "hide", "hiding", "dont want", "don t want",
              "do not want", "dont show", "don t show", "do not show", "never show", "no more", "stop showing",
              "get rid", "remove")
SHOW_WORDS = ("wieder zeigen", "wieder sehen", "wieder anzeigen", "zurueck", "einblenden", "anzeigen", "zeigen",
              "sehen", "show again", "bring back", "unhide", "show")
# Words of a wish that name nothing to find: they neither count nor block a match.
FILLER = {"ich", "will", "moechte", "mochte", "mag", "bitte", "die", "der", "das", "den", "dem", "des", "alle",
          "allen", "alles", "ein", "eine", "einen", "und", "oder", "mit", "von", "im", "in", "auf", "mehr", "nicht",
          "sehen", "zeigen", "anzeigen", "mir", "mich", "es", "sie", "zu", "bases", "base", "basen", "basis",
          "teile", "pieces", "items", "item", "gegenstaende", "gegenstand", "i", "want", "to", "the", "a", "an",
          "any", "all", "more", "see", "no", "of", "dont", "don", "t", "do", "not", "wieder", "again", "nur",
          "only", "mal", "auch", "noch", "bis", "ab", "unter", "ueber", "tier", "stufe", "level", "endgame"}

# The armour types (Fabi's example: "Armour Evasion Bases"), in folded words.
DEFENCE_WORDS = {"ar": ("armour", "armor", "ruestung", "ruestungs", "str"), "ev": ("evasion", "ausweich",
                 "ausweichwert", "ausweichwerts", "dex"), "es": ("energy shield", "energieschild", "energieschilds",
                 "int")}
# Words for several classes at once.
GROUPS = {
    "weapons": (("waffen", "waffe", "weapons", "weapon"), WEAPON_CLASSES),
    "armour": (("ruestungsteile", "armour pieces", "armor pieces", "ruestungen"), ARMOUR_CLASSES),
    "jewellery": (("schmuck", "jewellery", "jewelry", "accessories", "accessoires"), JEWELLERY_CLASSES),
    "shields": (("schilde", "schild", "shields", "shield"), ("Bucklers", "Targes", "Crest Shields",
                                                             "Tower Shields")),
}
RARITY_WORDS = {"Normal": ("normal", "normale", "normalen", "weiss", "weisse", "white"),
                "Magic": ("magisch", "magische", "magischen", "magic", "blau", "blaue", "blue"),
                "Rare": ("selten", "seltene", "seltenen", "rare", "rares", "gelb", "gelbe", "yellow")}
# Classes beside gear that drop as uniques, too: their rules name the rarities, as the pop-up's do.
# More words for a kind than its name.
FAMILY_WORDS = {"currency": "waehrung orbs orb currency kugeln", "uniques": "uniques unique einzigartig",
                "gear": "ausruestung gear rares rare seltene magische magic", "exotics": "exotics exotic besondere exotische",
                "maps": "wegsteine wegstein waystones waystone maps karten", "fragments": "fragmente fragments",
                "gems": "gemmen gems gemme gem", "xeno": "liga league", "apex": "spitze top",
                "gold": "gold", "utility": "sonstiges utility", "other": "other"}
# The window's own places.
OPTIONS = (
    ("colors", ("Farben des Filters", "Farben des Filters", "Filter colours"),
     "farben farbe farbschema palette colours colors colour color aussehen look kontrast"),
    ("source", ("Filter wählen (FilterBlade)", "Filter wählen (FilterBlade)", "Choose the filter (FilterBlade)"),
     "filter waehlen wechseln quelle source online filterblade neversink strictness strikt"),
    ("blade", ("FilterBlade & Auto-Adjust", "FilterBlade & Auto-Adjust", "FilterBlade & Auto-Adjust"),
     "filterblade auto adjust autoadjust update updates sync economy preise neversink always show alwaysshow"),
    ("builder", ("Regel ohne Item bauen", "Regel ohne Item bauen", "Build a rule without an item"),
     "regel bauen neue regel baukasten new rule build"),
    ("test", ("Item testen", "Item testen", "Test an item"), "testen test pruefen check kopie copy"),
    ("structure", ("Filteraufbau (für Profis)", "Filteraufbau (für Profis)", "Filter structure (for pros)"),
     "aufbau struktur structure sektionen sections bloecke blocks profi pro"),
    ("changes", ("Deine Änderungen", "Deine Änderungen", "Your changes"),
     "aenderungen changes regeln rules rueckgaengig undo"),
)


@dataclass
class Hit:
    """One answer: what it is ("offer", "class", "base", "kind", "change", "section", "option"), its words, the rule
    that would hide or show it (None: only a place to open) and where it leads."""
    kind: str
    key: str
    title: str
    detail: str = ""
    rule: Rule | None = None
    target: tuple = ()
    score: int = 0


def _words(folded):
    return folded.split()


def _has(folded, phrase):
    """A whole word or phrase of the folded query (folded text is words between single spaces)."""
    return f" {phrase} " in f" {folded} "


def intent(folded):
    """"hide", "show" or "" for the wish in the query."""
    if any(_has(folded, phrase) for phrase in KEEP_WORDS):
        return "show"
    for phrase in HIDE_WORDS:
        if _has(folded, phrase):
            return "hide"
    for phrase in SHOW_WORDS:
        if _has(folded, phrase):
            return "show"
    return ""


def _stems(name):
    """A class name and its singular forms: "body armours" -> "body armour", "helme" -> "helm"."""
    found = {name}
    for ending in ("en", "e", "s", "n"):
        if name.endswith(ending) and len(name) - len(ending) >= 4:
            found.add(name[: -len(ending)])
    if name.endswith("ves"):
        found.add(name[:-3] + "f")  # staves -> staff (and quarterstaves)
    if name.endswith("ci"):
        found.add(name[:-1] + "us")  # foci -> focus
    return found


@lru_cache(maxsize=1)
def _class_names():
    """{folded name or stem: English class} of every item class, in English and German."""
    names = {}
    for english, german in base_data()[0]["classes"].values():
        for name in (english, german):
            for stem in _stems(fold(name)):
                names.setdefault(stem, english)
    return names


def defence_of(folded, original=""):
    """The armour type a query names: "armour evasion" -> "ar_ev". The short ar/ev/es count only in capitals: "es"
    is also German for "it"."""
    found = []
    folded = f" {folded} ".replace(" body armour ", " ").strip()  # the class, no armour type
    for key, words in DEFENCE_WORDS.items():
        if any(_has(folded, word) for word in words) or re.search(rf"\b{key.upper()}\b", original):
            found.append(key)
    if not found:
        return ""
    joined = "_".join(key for key in ("ar", "ev", "es") if key in found)
    return joined if joined in DEFENCES else ""


def rarities_of(folded):
    return tuple(rarity for rarity in GEAR_RARITIES if any(_has(folded, word) for word in RARITY_WORDS[rarity]))


def tier_of(folded, want="hide"):
    """(from, up to) of the tier a wish names, or None: "bis T3", "unter T4", "ab T4", "above T3", "T2 bis T4". Without
    such a word hiding goes up to it, showing from it on."""
    span = re.search(r"(?<![a-z0-9])(?:t|tier |stufe |level )([1-5]) (?:(?:bis|to|und|and) )?(?:t|tier |stufe |level )?"
                     r"([1-5])(?![a-z0-9])", folded)
    if span:
        low, high = sorted(map(int, span.groups()))
        return (low if low > 1 else None), high
    found = re.search(r"(?:(?<![a-z0-9])(ab|from|mindestens|ueber|above|over|bis|up to|unter|below|under) )?"
                      r"(?<![a-z0-9])(?:t|tier |stufe |level )([1-5])(?![0-9])", folded)
    if not found:
        return None
    word, tier = found.group(1) or ("bis" if want != "show" else "ab"), int(found.group(2))
    if word in ("ueber", "above", "over"):
        return min(5, tier + 1), None
    if word in ("unter", "below", "under"):
        return None, max(1, tier - 1)
    return (tier, None) if word in ("ab", "from", "mindestens") else (None, tier)


def classes_of(folded):
    """(classes named, group key or "") in the order of the query."""
    text = folded
    for words in DEFENCE_WORDS.values():  # "energy shield" is no shield class
        for word in words:
            if " " in word:
                text = text.replace(word, " ")
    for key, (words, classes) in GROUPS.items():
        if any(_has(text, word) for word in words):
            return tuple(classes), key
    names = _class_names()
    found = []
    # Several words first: "two hand swords" before "swords".
    for name in sorted(names, key=lambda name: -len(name)):
        if len(name) >= 4 and _has(text, name):
            english = names[name]
            if english not in found:
                found.append(english)
            text = text.replace(name, " ")
    return tuple(found), ""


@lru_cache(maxsize=1)
def _base_names():
    """[(English base, its folded English and German names)], folded once: folding all of them for every key
    typed took a third of a second."""
    return [(english, (fold(english), fold(row[0]))) for english, row in base_data()[0]["bases"].items()]


def bases_of(folded, limit=8):
    """[(base, score)] the query names, by English or German name: whole names first, the longest one ahead
    ("Simulacrum Splinter" is no "Simulacrum"), then names whose words start with every word typed, then names that
    only hold them."""
    words = [word for word in _words(folded) if len(word) >= 3 and word not in FILLER]
    if not words:
        return []
    found = []
    padded = f" {folded} "
    for english, names in _base_names():
        best = whole = 0
        for name in names:
            if len(name) >= 5 and f" {name} " in padded:
                best, whole = max(best, 90 + min(len(name), 9)), max(whole, len(name))
            elif all(any(part.startswith(word) for part in name.split()) for word in words):
                best = max(best, 45)
            elif all(word in name for word in words):
                best = max(best, 20)
        if best:
            found.append((-best, -whole, len(english), english))
    return [(english, -score) for score, _, _, english in sorted(found)[:limit]]


def _rule_for(kind, classes, bases, defence, rarities, tier, document=None):
    """The rule of a wish, None without one to grant. A class that goes keeps FilterBlade's best bases, as in the pop-up
    (Fabi, 22.12.2026, L294: "Dolche weg" hides all but six)."""
    gear = bool(classes) and all(klass in GEAR_CLASSES for klass in classes) or bool(bases) and all(
        class_of_base(base) in GEAR_CLASSES for base in bases)
    if not gear and classes:
        return None  # a whole class of currency or gems is no wish to grant in one click
    rare = gear or bool(bases) and all(class_of_base(base) in RARITY_CLASSES for base in bases)
    low, high = tier or (None, None)
    chosen = rarities or (("Magic", "Rare") if gear and (low or high) else GEAR_RARITIES if rare else ())
    rule = Rule("", kind=kind, classes=() if bases else classes, bases=bases, defence=defence if not bases else "",
                rarities=chosen)
    if gear and set(chosen) <= {"Magic", "Rare"}:
        rule.min_tier, rule.max_tier = low, high
    if kind == "hide" and gear and not bases and not defence and document is not None:
        rule.keep_bases = tuple(base for base in top_bases(document) if class_of_base(base) in classes)
    if kind == "show":
        rule.style = "gear_highlightedsize"
    return rule


def search(query, language="de", document=None, rules=(), limit=10, sections=True):
    """The hits for the field, the wish first. `document`: the filter (its best bases and, with `sections`, its
    sections), `rules`: the player's."""
    folded = re.sub(r"\barmor(s?)\b", r"armour\1", fold(query))
    if len(folded) < 2:
        return []
    index = language_index(language)
    english = index == 2
    want = intent(folded)
    defence = defence_of(folded, query)
    classes, group = classes_of(folded)
    if defence and (not classes or group == "armour"):
        classes = ARMOUR_CLASSES  # "Armour Evasion Bases": every piece of that type (the pop-up's "defence")
    elif defence:
        classes = tuple(klass for klass in classes if klass in ARMOUR_CLASSES) or ARMOUR_CLASSES
    rarities = rarities_of(folded)
    tier = tier_of(folded, want)
    named = bases_of(folded)
    whole = [base for base, score in named if score >= 90]
    if whole:
        # A base named in full ("Champion Helm") is the item, not its class that its name holds.
        classes, group, defence = (), "", ""
    bases = [base for base, _ in named] if whole or not (classes or defence) else []
    scores = dict(named)
    hits = []
    # The wish: what the player asked for, ready to add.
    if want and (classes or bases):
        rule = _rule_for(want, classes, tuple(bases[:1]), defence, rarities, tier, document)
        if rule is not None:
            hits.append(Hit("offer", "offer", describe_rule(rule, language), "", rule, score=100))
    # Classes and armour types: open them in the builder, hide them at once.
    if classes and not (want and hits):
        rule = _rule_for("hide", classes, (), defence, rarities, tier, document)
        if rule is not None:
            hits.append(Hit("class", "class", describe_rule(rule, language), "", rule, ("builder",), 80))
    # Bases by name.
    for base in bases if not (want and hits) else bases[1:]:
        info = base_info(base)
        name = base if index or not info else info[0]
        klass = class_of_base(base)
        rule = _rule_for("hide", (), (base,), "", rarities, None) if klass else None
        hits.append(Hit("base", f"base:{base}", name, klass, rule, ("base", base), min(scores.get(base, 20), 60)))
    # Kinds of the first tab.
    tokens = [word for word in _words(folded) if len(word) >= 3 and word not in FILLER]
    for family, names in FAMILY_NAMES.items():
        hay = fold(" ".join(names)) + " " + FAMILY_WORDS.get(family, "")
        if tokens and any(_has(hay, token) for token in tokens):
            hits.append(Hit("kind", f"kind:{family}", names[index], "", None, ("kind", family), 50))
    # The player's own changes.
    for rule in rules:
        hay = fold(describe_rule(rule, "de") + " " + describe_rule(rule, "en") + " " + " ".join(rule.bases)
                   + " " + " ".join(rule.classes))
        if tokens and all(token in hay for token in tokens):
            hits.append(Hit("change", f"change:{rule.id}", describe_rule(rule, language), "", None,
                            ("change", rule.id), 70))
    # The filter's sections, by their titles.
    if document is not None and sections and tokens:
        seen = set()
        for number, title, _ in document.sections:
            if number in seen or not title:
                continue
            seen.add(number)
            if all(token in fold(title) for token in tokens):
                hits.append(Hit("section", f"section:{number}", f"[{number}] {title}", "", None,
                                ("section", number), 55))
    # The window's options.
    for key, names, words in OPTIONS:
        hay = fold(" ".join(names)) + " " + words
        if tokens and all(any(token in word for word in hay.split()) for token in tokens):
            hits.append(Hit("option", f"option:{key}", names[index], "", None, ("option", key), 40))
    hits.sort(key=lambda hit: -hit.score)
    unique = list({hit.key: hit for hit in reversed(hits)}.values())[::-1]
    return unique[:limit]


EXAMPLES = (("Armour Evasion Bases nicht mehr sehen", "Armour Evasion Bases nicht mehr sehen",
             "Stop showing Armour Evasion bases"),
            ("Dolche ausblenden", "Daggers ausblenden", "Hide daggers"),
            ("Währung", "Currency", "Currency"))
