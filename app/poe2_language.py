"""Offline language preview. Content IDs and saved run state are language-neutral."""
import re

from poe2_r18_features import HIDEOUTS, TERM_CATALOG, bundled, template_labels

LANGUAGES = {"hybrid": "Hybrid", "de": "Deutsch", "en": "English"}
LABEL_INDEX = {"de": 0, "hybrid": 1, "en": 2}
CATALOG = bundled("poe2_language_pilot.json")
BOSS_LANGUAGES = bundled("poe2_boss_languages.json")
CHECKLIST_TERMS = {key: labels for term in TERM_CATALOG.values() for key, labels in template_labels(term).items()}


def _area_key(zone):
    return zone.strip().casefold().replace("’", "'").removeprefix("the ")


TERM_AREA_LABELS = {
    _area_key(term["labels"]["en"]): term["labels"]
    for term in TERM_CATALOG.values() if term.get("labels", {}).get("en") and term["role"] in {"blue", "info"}
}
# A hideout by the name of either client.
HIDEOUT_LABELS = {_area_key(name): {"en": english, "hybrid": english, "de": german}
                  for english, german in HIDEOUTS.items() for name in (english, german)}


def checklist_text(ident, language):
    template = CATALOG.get("checklist", {}).get(ident, {}).get(language)
    if template is None:
        return None
    return template.format_map({key: row[language] for key, row in CHECKLIST_TERMS.items()})


def ui_text(text, language):
    return CATALOG.get("ui", {}).get(text, {}).get(language, text)


def area_label(zone, language):
    key = _area_key(zone)
    return (CATALOG.get("areas", {}).get(key, {}).get(language)
            or TERM_AREA_LABELS.get(key, {}).get(language)
            or HIDEOUT_LABELS.get(key, {}).get(language)
            or zone)


# The client's names in captions the Runbook writes only in German and English: Hybrid keeps the German sentence with
# the English names (Regelwerk, "Spielbegriffe in drei Sprachen"). Longer names stand before the shorter ones in them.
HYBRID_NAMES = (
    ("Brunnen, Ritual, Truhe", "Well, Ritual, Stash"), ("Ritual oder Truhe", "Ritual oder Stash"),
    ("Ritual bzw. Truhe", "Ritual bzw. Stash"),
    ("Ritual, Truhe", "Ritual, Stash"), ("Ritual und Truhe", "Ritual und Stash"),
    ("Brunnen der Seelen", "Well of Souls"), ("Lagertruhe", "Stash"),
    ("Truhenfach", "Stash-Tab"),
    ("Währung, Runen und mehr", "Currency, Runes und mehr"),
    ("Einzigartige Gegenstände", "Uniques"), ("Seltene Gegenstände", "Rare Items"), ("Gegenstandstyp", "Item-Typ"),
    ("Modifikatoren", "Mods"), ("Modifikator", "Mod"),
    ("Orientierung oder Aufgaben", "Layout oder Quests"),  # the parts of the area guide
    ("Städten und Verstecken", "Städten und Hideouts"),
    ("Städte und Verstecke", "Städte und Hideouts"), ("im Versteck", "im Hideout"),
    ("Unterstützungsgemmen", "Support Gems"), ("Schemen unterwerfen", "Bind Spectre"),
    ("eine Fertigkeit", "einen Skill"), ("einer Fertigkeit", "einem Skill"), ("Erste Fertigkeit", "Ersten Skill"),
    ("Fertigkeiten", "Skills"), ("Fertigkeit", "Skill"), ("Gemmensockel", "Gem-Sockel"), ("Gemmen", "Gems"),
    ("Gemme", "Gem"), ("Passivbaum", "Passive Tree"), ("Passivpunkte", "Passives"), ("Aszendenz", "Ascendancy"),
    ("Fläschchen", "Flasks"), ("Phiolen", "Charms"), ("Sockeleinsätze", "Augments"), ("Runen", "Runes"),
    ("Juwelensockel", "Jewel Socket"), ("Juwelenslot", "Jewel-Slot"), ("Juwelen", "Jewels"),
    ("Wegsteine", "Waystones"), ("Wegstein", "Waystone"), ("Tafelplätze", "Tablet Slots"),
    ("Tafelplatz", "Tablet Slot"), ("Tafeltyp", "Tablet-Typ"), ("Tafeln", "Tablets"),
    ("Tafel", "Tablet"), ("Relikte", "Relics"), ("Waffensets", "Weapon Sets"), ("Waffenset", "Weapon Set"),
    # Words of the item itself: the same window said "Prefix" and "Präfix", "Base" and "Basis" (23.12.2026).
    ("Präfixe", "Prefixes"), ("Präfix", "Prefix"), ("Suffixe", "Suffixes"), ("Implizit", "Implicit"),
    ("Gegenstandsbasis", "Item Base"), ("Basis", "Base"), ("Basen", "Bases"),
    ("eine höhere Gegenstandsstufe", "ein höheres Itemlevel"), ("eine ganze Gegenstandsstufe", "ein ganzes Itemlevel"),
    ("der Gegenstandsstufe", "dem Itemlevel"), ("Gegenstandsstufe", "Itemlevel"),
    ("Einzigartiger Gegenstand", "Unique"), ("einen einzigartigen Gegenstand", "ein Unique"),
    ("Gegenstände", "Items"), ("Gegenstand", "Item"),
    # The window's own name, as its title and the tools say it (Fabi, 20.12.2026: "Price Check, Currency Price Check").
    ("Preis-Check-Hotkey", "Price-Check-Hotkey"), ("Preis-Check", "Price Check"),
)
# Words that are a name only when they are the whole caption: a rarity or an item's state.
HYBRID_CAPTIONS = {
    "Magisch": "Magic", "Selten": "Rare", "Einzigartig": "Unique", "Relikt": "Relic", "Währung": "Currency",
    "Verderbt": "Corrupted", "Doppelt verderbt": "Twice Corrupted", "Geheiligt": "Sanctified", "Brüchig": "Fractured",
    "Bedeutende Passive": "Notable", "Schlüsselfertigkeit": "Keystone", "Affinitäten": "Affinities",
}
_HYBRID_PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name) for name, _ in HYBRID_NAMES) + r")(?!\w)")
_HYBRID_WORDS = dict(HYBRID_NAMES)


def pair_text(german, english, language):
    """A caption of the two the code holds: English, or the German one, in Hybrid with the client's English names."""
    if language == "en":
        return english
    if language != "hybrid" or not isinstance(german, str):
        return german
    return HYBRID_CAPTIONS.get(german) or _HYBRID_PATTERN.sub(lambda match: _HYBRID_WORDS[match[0]], german)


def without_well(texts):
    """(German, English) of a text on what the Runbook key reads ("Runenbuch, Brunnen der Seelen, Ritual oder Truhe")
    without the Well of Souls: for a system where the key does not read it (Linux, the native layer's well_reading)."""
    for name in (", Brunnen der Seelen", ", Brunnen", ", the Well of Souls", ", Well of Souls"):
        texts = tuple(text.replace(f"{name},", ",") for text in texts)
    return texts


def span_text(lower, upper, language):
    """A range as text, "≥ 9" where it has no end. Beside a minus sign the dash reads as one more sign: „-28 bis -24“
    instead of „-28–-24“."""
    if not lower or not upper:
        return f"≥ {lower}" if lower else f"≤ {upper}" if upper else ""
    if not (lower + upper).count("-"):
        return f"{lower}–{upper}"
    return f"{lower} {'to' if language == 'en' else 'bis'} {upper}"


def display_label(labels, language):
    """Select a label from a (German, hybrid, English) tuple."""
    return labels[LABEL_INDEX[language]]


def guide_edit(collection, ident, *path):
    key = "/".join(map(str, path))
    return CATALOG.get(collection, {}).get(ident, {}).get(key, {})


def guide_edit_roles(row, language):
    roles = {phrase: TERM_CATALOG[ident]["role"]
             for phrase, ident in row.get("termRefs", {}).get(language, {}).items()
             if ident in TERM_CATALOG}
    roles.update(row.get("accents", {}).get(language, {}))
    return roles


def boss_text(boss, language):
    fields = BOSS_LANGUAGES.get(boss["id"], {}).get(language, {})
    if not fields:
        return boss
    localized = {**boss, **fields}
    if "attacks" in fields:
        attacks = boss.get("attacks", ())
        localized["attacks"] = [
            {**attacks[index], **attack} if index < len(attacks) else attack
            for index, attack in enumerate(fields["attacks"])
        ]
    return localized
