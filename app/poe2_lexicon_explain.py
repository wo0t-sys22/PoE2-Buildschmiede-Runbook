"""Shared localized descriptions and practice notes for Lexicon details and previews."""

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re

from poe2_ascendancies import owner_name, root_ascendancy
from poe2_lexicon import (GERMAN_ITEM_TYPES, catalogue, display_stats, league_guides, lexicon_practice, lexicon_prose,
                          verified_reference_currencies)

LANGUAGES = ("de", "hybrid", "en")

# Whole phrases only: translate game vocabulary while leaving the German sentence intact.
HYBRID_TERMS = {
    "Sphäre der Umwandlung": "Orb of Transmutation", "Umwandlungssphäre": "Orb of Transmutation",
    "Aufwertungssphäre": "Orb of Augmentation", "Vaalsphäre": "Vaal Orb", "Hoheitliche Sphäre": "Regal Orb",
    "Hinekoras Locke": "Hinekora's Lock", "Verderbte Essenz": "Corrupted Essence",
    "Legierung, Perfekte oder Verderbte Essenz": "Alloy, Perfect oder Corrupted Essence",
    "Sphäre der Verstärkung": "Orb of Augmentation",
    "Sphäre der Möglichkeiten": "Orb of Chance", "Sphäre der Extraktion": "Orb of Extraction",
    "Sphäre der Auslöschung": "Orb of Annulment", "Vaal-Sphäre": "Vaal Orb",
    "Königliche Sphäre": "Regal Orb", "Göttliche Sphäre": "Divine Orb", "Erhabene Sphäre": "Exalted Orb",
    "Chaossphäre": "Chaos Orb", "Handwerkersphäre": "Artificer's Orb",
    "Hinekoras Schloss": "Hinekora's Lock", "Spiegel von Kalandra": "Mirror of Kalandra",
    "Perfekte Essenz": "Perfect Essence", "Korrumpierte Essenz": "Corrupted Essence",
    "Brennenden Monolithen": "Burning Monolith", "Brennende Monolith": "Burning Monolith",
    "Eiserne Zitadelle": "Iron Citadel", "Eisernen Zitadelle": "Iron Citadel",
    "Kupferne Zitadelle": "Copper Citadel", "Kupfernen Zitadelle": "Copper Citadel",
    "Steinerne Zitadelle": "Stone Citadel", "Steinernen Zitadelle": "Stone Citadel",
    "Brunnen der Seelen": "Well of Souls", "Prüfung der Sekhemas": "Trial of the Sekhemas",
    "Prüfung des Chaos": "Trial of Chaos", "Verwertungsbank": "Salvage Bench",
    # The client's name is "Währungsmarkt"; older texts of the website still say "Währungstausch".
    "Währungsmarkt": "Currency Exchange", "am Währungsmarkt": "an der Currency Exchange",
    "Währungstausch": "Currency Exchange", "Kartenapparat": "Map Device",
    "Waffenset-Passivpunkte": "Weapon Set Passive Points", "Waffenset I": "Weapon Set I",
    "Waffenset II": "Weapon Set II", "Gegenstandsstufe": "Item Level", "Gemmenstufe": "Gem Level",
    "Augmentationssockel": "Augment Socket", "Augmentationsfassung": "Augment Socket",
    # The English noun is masculine: "eine Augmentationsfassung" becomes "einen Augment Socket".
    "eine Augmentationsfassung": "einen Augment Socket", "einer Augmentationsfassung": "einem Augment Socket",
    "die Augmentationsfassung": "den Augment Socket", "der Augmentationsfassung": "dem Augment Socket",
    "eine leere Augmentationsfassung": "einen leeren Augment Socket",
    "Unterstützungssockel": "Support Socket",
    "Unterstützungsgemmen": "Support Gems", "Unterstützungsgemme": "Support Gem",
    "Fertigkeitsgemme": "Skill Gem", "Fertigkeitsgemmen": "Skill Gems",
    "Entweihter Modifikator": "Desecrated Modifier", "entweihten Modifikator": "Desecrated Modifier",
    "Seelenkerne": "Soul Cores", "Seelenkern": "Soul Core", "Wegsteine": "Waystones", "Wegstein": "Waystone",
    "Sturmglocke": "Tempest Bell", "Wirbelnder Schlag": "Whirling Slash", "Wirbelnden Schlag": "Whirling Slash",
    "Unterstützendes Feuer": "Supporting Fire", "Unterstützungsfeuer": "Supporting Fire",
    "Energie-Ladungen": "Power Charges", "Energie-Ladung": "Power Charge",
    "Raserei-Ladungen": "Frenzy Charges", "Raserei-Ladung": "Frenzy Charge",
    "Widerstands-Ladungen": "Endurance Charges", "Widerstands-Ladung": "Endurance Charge",
    "Energieschild": "Energy Shield", "Ehrenwiderstand": "Honour Resistance",
    "Rüstungsbruch": "Armour Break", "vollständig gebrochene Rüstung": "Fully Broken Armour",
    "Kältewiderstand": "Cold Resistance", "Blitzwiderstand": "Lightning Resistance",
    "Feuerwiderstand": "Fire Resistance", "Chaoswiderstand": "Chaos Resistance",
    "Elementarwiderstände": "Elemental Resistances", "Elementarresistenzen": "Elemental Resistances",
    "Bewegungsgeschwindigkeit": "Movement Speed", "Zaubergeschwindigkeit": "Cast Speed",
    "Angriffsgeschwindigkeit": "Attack Speed", "Treffgenauigkeit": "Accuracy",
    "Abklingzeiterholung": "Cooldown Recovery", "Abklingzeit": "Cooldown",
    "Lebensraub": "Life Leech", "Manaraub": "Mana Leech", "Wirkungsbereich": "Area of Effect",
    "Chaos-Schaden über Zeit": "Chaos Damage over Time", "Schaden über Zeit": "Damage over Time",
    "Elektrokution": "Electrocution", "Unterkühlen": "Chill", "Aszendenzpunkte": "Ascendancy Points",
    "Aszendenz": "Ascendancy", "Phiolen": "Charms", "Phiole": "Charm",
    "Entweihung": "Desecration", "Rüstungsspalter": "Armour Break", "verbundenen Bonus": "Bonded-Bonus",
    "Ursprungsturm": "Origin Tower", "Kern des Ursprungs": "Origin Core",
    "Wiege des Ursprungs": "Origin Cradle", "Funken des Ursprungs": "Origin Spark",
    "Gefallenen Stern": "Fallen Star", "Verisium-Amboss": "Verisium Anvil",
    "Verdorrten Weide": "Withered Willow", "Simulakrum-Splitter": "Simulacrum Splinters",
    "Simulakrum": "Simulacrum", "Genesis-Baum": "Genesis Tree", "Uralte Augmentation": "Ancient Augment",
    "Wille": "Spirit", "Einflößung": "Instilling", "Vorzeichen": "Omen",
    "Präfixe": "Prefixes", "Präfix": "Prefix", "Suffixe": "Suffixes", "Suffix": "Suffix",
}
_MARKUP = re.compile(r"\[([^\[\]\n]+)\|([^\[\]\n]+)\]")
_SENTENCE_BOUNDARY = re.compile(r"(?<!\b\w\.)(?<=[.!?])\s+(?=[A-ZÄÖÜ])")


@lru_cache(maxsize=1)
def _hybrid_vocabulary():
    data = catalogue()
    candidates = defaultdict(set)
    records = (*currencies().values(), *data["skills"].values(), *data["supports"].values())
    for row in records:
        original, german = row["name"], row.get("de") or ""
        if row.get("referenceOnly") or not german or original.casefold() == german.casefold():
            continue
        if " " in german or german.casefold().endswith(("rune", "sphäre", "gemme", "seelenkern")):
            candidates[german.casefold()].add(original)
    table = {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}
    table.update((k.casefold(), v) for k, v in HYBRID_TERMS.items())
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(table, key=len, reverse=True))) + r")(?!\w)",
        re.IGNORECASE,
    )
    return table, pattern


# "Orb" and "Augment Socket" are masculine, the German names in their place are not: "deine nächste Erhabene Sphäre"
# becomes "dein nächster Exalted Orb".
_ORB = r"(?=(?:[A-Z][\w']* )*Orb\b)"
_MASCULINE = tuple((re.compile(pattern), text) for pattern, text in (
    (r"\bdeine nächste (?=Divine Orb, die )(Divine Orb), die ", r"dein nächster \1, der "),
    (r"\bdeine nächste " + _ORB, "dein nächster "),
    (r"(?<=entfernt )deine " + _ORB, "dein "),
    (r"(?<=für )eine " + _ORB, "einen "),
    (r"(?:(?<=kann )|(?<=, ob )|(?<=daraus )|(?<=liegt ))eine " + _ORB, "ein "),
    (r"(?<=[Nn]utze )eine " + _ORB, "einen "),
    (r"(?<= ist )die (?=Divine Orb kostbar)", "der "),
    (r"\beine Augment Socket\b", "einen Augment Socket"),
    (r"(?<=Augment Socket, )die (?=eine Rune )", "der "),
))


def _masculine(text):
    """A hybrid text with the articles its English names need."""
    if "Orb" in text or "Augment Socket" in text:
        for wrong, right in _MASCULINE:
            text = wrong.sub(right, text)
    return text


def localized_copy(values, language):
    value = lexicon_prose(values, language).replace(r"\n", "\n").strip()
    value = _MARKUP.sub(r"\2", value)
    if value and language == "hybrid":
        table, pattern = _hybrid_vocabulary()
        value = pattern.sub(lambda match: table.get(match[0].casefold(), match[0]), value)
        value = _masculine(value)
    return value


_RANK = re.compile(r" (?:I{1,3}|IV|V)$")


def own_name(text, german, english, source, language):
    """A gem's description in Hybrid with the gem's own name as in its title: "unter dem Einfluss von Contagion"
    below "Contagion", not "Verseuchung". Only where source, the English description, has the name too: elsewhere the
    German word is an ordinary one, "eine blutige Sense" for Reap's "a bloody scythe"."""
    german, english = _RANK.sub("", german or ""), _RANK.sub("", english or "")
    if language != "hybrid" or not german or not english:
        return text
    # The client writes "Skeletal Warriors" only in the plural, whose German is that of one of them.
    named = re.findall(rf"(?<!\w){re.escape(english)}s?(?!\w)", source or "")
    if not named:
        return text
    return re.sub(rf"(?<!\w){re.escape(german)}(?!\w)", lambda _match: min(named, key=len), text)


def line(de, en, language):
    return localized_copy({"de": de, "en": en}, language)


@lru_cache(maxsize=1)
def currencies():
    return {r["currencyId"]: r for r in catalogue()["items"] if r.get("kind") == "currency"}


@lru_cache(maxsize=1)
def currency_names():
    return {r["name"].casefold(): r for r in currencies().values()}


@lru_cache(maxsize=1)
def augments():
    """Socket effects from the Runbook import (with its corrections). currency.v1.json only fills in
    currencies the import does not know, so an older website file cannot bring back old numbers."""
    result = json.loads(Path(__file__).with_name("poe2_lexicon_augments.json").read_text(encoding="utf-8"))
    for ident, row in currencies().items():
        if row.get("socketEffects") and not result.get(ident):
            result[ident] = row["socketEffects"]
    return result


# The game text of an Essence or Alloy only says "a guaranteed modifier". Which one it is per item class comes
# from the Essence and Alloy groups of the catalogue's modifier profiles, so every catalogue export updates it.
GUARANTEED_GROUPS = ("Essence Prefix", "Essence Suffix", "Perfect Essence / Alloy Prefix",
                     "Perfect Essence / Alloy Suffix")
MARTIAL_WEAPONS = ("Martial Weapons", "Kampfwaffen")
# Claws are in the game data but not in the game: they would keep the group from ever being complete.
MARTIAL_CLASSES = frozenset(("Bows", "Crossbows", "Daggers", "Flails", "One Hand Axes", "One Hand Maces",
                             "One Hand Swords", "Quarterstaves", "Spears", "Talismans", "Traps", "Two Hand Axes",
                             "Two Hand Maces", "Two Hand Swords"))


def _class_label(label):
    return re.sub(r"\(.*\)$", "", label).strip()


@lru_cache(maxsize=1)
def _guaranteed_index():
    """{currency name: {(English lines, German lines): {English class: German class}}}"""
    found, classes = {}, set()
    for de_class, en_class, _de_url, _en_url, groups in catalogue()["profiles"].values():
        en_label, de_label = _class_label(en_class), _class_label(de_class)
        classes.add(en_label)
        for _de_group, en_group, mods in groups:
            if en_group not in GUARANTEED_GROUPS:
                continue
            for _key, tiers in mods:
                for tier in tiers:
                    if tier[2] and tier[4]:
                        effect = (tuple(tier[4]), tuple(tier[5] or tier[4]))
                        found.setdefault(tier[2][0], {}).setdefault(effect, {}).setdefault(en_label, de_label)
    return found, frozenset(classes & MARTIAL_CLASSES)


def guaranteed_modifiers(row):
    """The guaranteed modifier of an Essence or Alloy per item class: [((German, English label), en, de)]."""
    index, martial = _guaranteed_index()
    result = []
    for (en_lines, de_lines), classes in index.get(row.get("name"), {}).items():
        names = list(classes.items())
        if martial and martial <= set(classes):
            names = [MARTIAL_WEAPONS] + [pair for pair in names if pair[0] not in martial]
        label = (", ".join(de for _, de in names), ", ".join(en for en, _ in names))
        result.append((label, en_lines, de_lines))
    return result


@lru_cache(maxsize=1)
def _compact_data():
    return json.loads(Path(__file__).with_name("poe2_lexicon_compact.json").read_text(encoding="utf-8"))


def _compact_excerpt(text):
    """Keep a complete opening sentence when no compact copy was authored."""
    return _SENTENCE_BOUNDARY.split(text.partition("\n\n")[0].strip(), maxsplit=1)[0]


def league_summary(guide, language, *, compact=False):
    """The league guide's lead paragraph in the selected display mode."""
    if compact:
        note = _compact_data()["league"].get(guide["slug"], {}).get("summary")
        if short := localized_copy(note, language):
            return short
        return _compact_excerpt(guide["summary"][language])
    return guide["summary"][language]


def league_sections(guide, language, *, compact=False):
    """Yield localized section keys and copy without mutating the shared guide."""
    if compact:
        notes = _compact_data()["league"].get(guide["slug"], {}).get("sections")
        if notes is not None:
            for key, copy in notes.items():
                if section := localized_copy(copy, language):
                    yield key, section
            return
    for section in guide["sections"]:
        copy = section["text"][language]
        yield section["key"], _compact_excerpt(copy) if compact else copy


# Standard texts for entries without a hand text. A standard text only stands where it tells the reader something
# the card does not show anyway: how an item family works, a comparison with the usual currency, a status. A
# sentence that only restates the effect row, names the category or gives advice that fits any item stays out:
# the card then shows the game text and the data alone (Fabi, 09.12.2026). Hybrid is derived from the German
# sentence unless a third wording is given.
AUGMENT_SLOTS = {
    "weapon": "Martial Weapon", "armour": "Armour", "body armour": "Body Armour",
    "boots": "Boots", "bow": "Bow", "buckler": "Buckler", "caster": "Caster Weapon",
    "crossbow": "Crossbow", "focus": "Focus", "gloves": "Gloves", "helmet": "Helmet",
    "martial weapon wand or staff": "Martial Weapon, Wand or Staff", "one hand mace": "One Hand Mace",
    "quarterstaff": "Quarterstaff", "sceptre": "Sceptre", "shield": "Shield", "spear": "Spear",
    "staff": "Staff", "talisman": "Talisman", "two hand mace": "Two Hand Mace", "wand": "Wand",
    "dagger": "Dagger", "one hand sword": "One Hand Sword", "two hand sword": "Two Hand Sword",
    # Any sword, a trap (the client's SoulCoreStats, Ancient Rune of Blades and of Mechanism; PoE2DB de "Schwert",
    # "Falle").
    "sword": "Sword", "trap": "Trap",
    # The game names no weapon class here, only "Weapon" (Jiquani's soul cores).
    "any weapon": "Weapon",
}
AUGMENT_SLOTS_DE = {
    "Martial Weapon": "Kampfwaffe", "Armour": "Rüstung", "Caster Weapon": "Zauberwaffe",
    "Martial Weapon, Wand or Staff": "Kampfwaffe, Zauberstab oder Stab", "Quarterstaff": "Kampfstab", "Weapon": "Waffe",
    "Sword": "Schwert", "Trap": "Falle",
}
REFERENCE_CURRENCY = (
    "Dieser Gegenstand ist in den Referenzdaten erfasst. Seine Verfügbarkeit im aktuellen Spiel ist offen.",
    "This item is recorded in reference data. Its availability in the current game is unconfirmed.",
    "Diesen Gegenstand gibt es in den Spieldaten, im Spiel ist er aber nicht bestätigt. Plane erst mit ihm, wenn du ihn wirklich findest oder kaufen kannst.",
    "This item exists in the game data but is not confirmed in the game. Only plan with it once you actually find it or can buy it.")


def augment_slot_label(slot, language):
    label_en = AUGMENT_SLOTS.get(slot, slot)
    if language == "en":
        return label_en
    return AUGMENT_SLOTS_DE.get(label_en) or GERMAN_ITEM_TYPES.get(label_en, label_en)


def _augment_summary(row):
    """Where the augment goes and, if it is the same everywhere, what it does: (de, en, hybrid) or None. Hybrid names
    gear and modifiers as the card "Wirkung je Ausrüstung" below it, in English."""
    effects = augments().get(row.get("currencyId")) or {}
    if not effects:
        return None
    slots = {language: [augment_slot_label(slot, language) for slot in effects] for language in ("de", "en")}
    de_slots, en_slots = _join(slots["de"], "und"), _join(slots["en"], "and")
    hybrid_slots = _join(slots["en"], "und")
    texts = {json.dumps(value, sort_keys=True, ensure_ascii=False) for value in effects.values()}
    if len(texts) == 1:
        effect = next(iter(effects.values()))
        de_effect = "; ".join(effect.get("de") or effect.get("en") or ())
        en_effect = "; ".join(effect.get("en") or ())
        if de_effect and en_effect:
            return f"{de_slots}: {de_effect}", f"{en_slots}: {en_effect}", f"{hybrid_slots}: {en_effect}"
    return (f"Eigene Wirkung je Ausrüstung: {de_slots}.", f"A different effect in each kind of gear: {en_slots}.",
            f"Eigene Wirkung je Ausrüstung: {hybrid_slots}.")


def template_line(tip, language):
    """A template given as (de, en) or, where the derived hybrid wording would be wrong, (de, en, hybrid)."""
    if not tip:
        return ""
    if language == "hybrid" and len(tip) > 2:
        return tip[2]
    return line(tip[0], tip[1], language)


def currency_template(row):
    """German and English practice text for a currency without a written one, or None when nothing general
    would help: then the card shows no practice."""
    name, family = row.get("name", ""), currency_family(row)
    effect = " ".join(row.get("description", {}).get("en", "").split()).casefold()
    if unconfirmed(row):
        return REFERENCE_CURRENCY[2:]
    if effect.startswith("while this item is active"):
        if "your next logbook" in effect:
            return ("Aktiviere die Saga im Inventar, bevor du dein nächstes Logbuch öffnest. Ohne Saga ist zufällig, was das Logbuch im aufgedeckten Biom bringt. Mit der Saga bekommst du sicher, was unter Wirkung steht.",
                    "Activate the Saga in your inventory before you open your next Logbook. Without it, what the Logbook brings to the revealed biome is random. With it you are sure to get what is listed under Effect.")
        if name.startswith("Omen"):
            return ("Aktiviere das Omen im Inventar, bevor du die Aktion ausführst, die es auslöst. Es wirkt einmal auf die nächste passende Aktion und ist danach verbraucht. Was sich dabei ändert, steht unter Wirkung.",
                    "Activate the Omen in your inventory before you take the action that triggers it. It works once on the next matching action and is then used up. What it changes is listed under Effect.")
        return ("Aktiviere den Gegenstand im Inventar, bevor du die Aktion ausführst, die ihn auslöst. Er wirkt einmal auf die nächste passende Aktion und ist danach verbraucht. Was sich dabei ändert, steht unter Wirkung.",
                "Activate the item in your inventory before you take the action that triggers it. It works once on the next matching action and is then used up. What it changes is listed under Effect.")
    if "upgrades a magic item to a rare item" in effect and family == "Essences":
        return ("Nutze die Essenz auf einem magischen Gegenstand, um ihn selten zu machen. Eine Hoheitliche Sphäre würde dabei einen zufälligen Modifikator hinzufügen, die Essenz fügt sicher ihren garantierten Modifikator hinzu. Die vorhandenen Modifikatoren bleiben erhalten.",
                "Use the Essence on a magic item to make it rare. A Regal Orb would add a random modifier, the Essence is sure to add its guaranteed modifier. The existing modifiers stay.",
                "Nutze die Essence auf einem Magic Item, um es Rare zu machen. Ein Regal Orb würde dabei einen zufälligen Modifier hinzufügen, die Essence fügt sicher ihren garantierten Modifier hinzu. Die vorhandenen Modifier bleiben erhalten.")
    if "removes a random modifier and augments a rare item with a new guaranteed" in effect and family == "Essences":
        return ("Nutze die Essenz auf einem seltenen Gegenstand, wenn du einen schwachen Modifikator gegen ihren garantierten tauschen willst. Ohne Omen ist zufällig, welcher Modifikator verschwindet, auch ein guter kann gehen. Ein Omen der rechtsseitigen Kristallisation beschränkt das auf Suffixe, ein Omen der linksseitigen Kristallisation auf Präfixe.",
                "Use the Essence on a rare item when you want to trade a weak modifier for its guaranteed one. Without an Omen the removed modifier is random and can be a good one. An Omen of Dextral Crystallisation limits it to suffixes, an Omen of Sinistral Crystallisation to prefixes.",
                "Nutze die Essence auf einem Rare Item, wenn du einen schwachen Modifier gegen ihren garantierten tauschen willst. Ohne Omen ist zufällig, welcher Modifier verschwindet, auch ein guter kann gehen. Ein Omen of Dextral Crystallisation beschränkt das auf Suffixe, ein Omen of Sinistral Crystallisation auf Präfixe.")
    if effect.startswith("desecrates a rare"):
        return ("Der Knochen fügt einem seltenen Gegenstand einen verhüllten entweihten Modifikator hinzu. Sind alle Modifikatorplätze belegt, wird dafür ein zufälliger Modifikator entfernt. Am Brunnen der Seelen deckst du ihn auf und wählst aus mehreren Optionen.",
                "The bone adds an unrevealed desecrated modifier to a rare item. If all modifier slots are taken, a random modifier is removed for it. At the Well of Souls you reveal it and choose from several options.")
    if "resistance modifier on an item to an equivalent" in effect:
        return ("Nutze das Flussmittel, wenn deine Widerstände schief verteilt sind, zum Beispiel zu viel Kälte und zu wenig Feuer. Es wandelt einen der genannten Widerstandsmodifikatoren in die Art aus der Wirkung um. Hat der Gegenstand mehrere davon, ist zufällig, welcher. Die übrigen Modifikatoren bleiben unverändert.",
                "Use the flux when your resistances are unbalanced, for example too much cold and too little fire. It converts one of the listed resistance modifiers into the type under Effect. If the item has several of them, which one is random. All other modifiers stay unchanged.")
    if "exceeding maximum quality" in effect:
        return ("Der Verstärker wirkt nur auf Gegenstände, die schon die maximale Qualität haben. Nutze ihn erst, wenn du am Gegenstand nichts mehr verändern willst: Wird der Gegenstand dabei verderbt, lässt er sich danach kaum noch verändern.",
                "The infuser only works on items that already have maximum quality. Only use it once you do not want to change the item any more: if it corrupts the item, the item can hardly be changed afterwards.")
    if "caches within the trials" in effect:
        # Fabi, 09.12.2026: keys drop in the Trial of the Sekhemas and stay there.
        return ("Schlüssel findest du zufällig während der Prüfung der Sekhemas. Am Ende der Abschnitte, etwa bei Balbala, öffnest du damit Truhen derselben Art: Bronze, Silber oder Gold. Mitnehmen kannst du die Schlüssel nach der Prüfung nicht. Spielst du bis Zarokh, heb sie dir auf, vor allem Goldschlüssel: Die Goldtruhen am Schluss enthalten besonders wertvolle Belohnungen.",
                "You find keys at random during the Trial of the Sekhemas. At the end of the stages, for example at Balbala, they open chests of the same kind: bronze, silver or gold. You cannot keep the keys after the trial. If you play on to Zarokh, save them, especially Gold Keys: the gold chests at the very end hold particularly valuable rewards.",
                "Keys findest du zufällig während des Trial of the Sekhemas. Am Ende der Abschnitte, etwa bei Balbala, öffnest du damit Truhen derselben Art: Bronze, Silber oder Gold. Mitnehmen kannst du die Keys nach dem Trial nicht. Spielst du bis Zarokh, heb sie dir auf, vor allem Gold Keys: Die Goldtruhen am Schluss enthalten besonders wertvolle Belohnungen.")
    if family == "Uncut Gems" and name.startswith("Uncut Spirit Gem"):
        return ("Dauerhafte Fertigkeiten reservieren Wille. Prüfe vor dem Einsatz, ob dein Wille für die neue Fertigkeit reicht.",
                "Persistent skills reserve Spirit. Before using the gem, check that you have enough Spirit for the new skill.")
    return None


def unconfirmed(row):
    """Only in the reference data and not confirmed in the game. A confirmed one reads like any currency."""
    return bool(row.get("referenceOnly")) and row.get("currencyId") not in verified_reference_currencies()


def currency_family(row):
    """The family the standard texts use. A confirmed reference currency with socket effects is a rune,
    like the Legacy runes."""
    family = row.get("currencyFamily")
    if family == "Reference" and not unconfirmed(row) and augments().get(row.get("currencyId")):
        return "Runes"
    return family


def currency_summary_rule(row):
    """The standard effect text, (de, en) or (de, en, hybrid), of a currency without game or hand text, or None."""
    if unconfirmed(row):
        return REFERENCE_CURRENCY[:2]
    # Runes, soul cores, idols and every other augment with known effects, such as Atziri's theses.
    return _augment_summary(row)


@lru_cache(maxsize=1)
def template_texts():
    """Every standard text the Runbook ships or has written into shared data.

    currency.v1.json carries a copy of them in `summary` and `practice`. A copy is never a hand text: the
    current template replaces it, so a rewritten template reaches every currency even when an older
    website file comes back. Older wordings stay listed in poe2_lexicon_review.json (templateTexts),
    tools/sync_shared_currency.py adds each one it writes.
    """
    from poe2_lexicon_review import recorded_template_texts
    known = set(recorded_template_texts())
    known.update(line(*REFERENCE_CURRENCY[:2], language) for language in LANGUAGES)
    for row in currencies().values():
        if rule := currency_summary_rule(row):
            known.update(template_line(rule, language) for language in LANGUAGES)
            known.add(line(*rule[:2], "hybrid"))  # derived from the German one, as it was until 01.01.2027
        if tip := currency_template(row):
            known.update(template_line(tip, language) for language in LANGUAGES)
    return frozenset(known)


def authored_currency_practice(row, language):
    """Runbook practice text from poe2_lexicon_practice.json. It wins over `practice` in the shared
    currency.v1.json, so a website import or a regenerated catalogue cannot replace it."""
    note = lexicon_practice()["currency"].get(row.get("currencyId"), {})
    return tuple(filter(None, (localized_copy(p, language) for p in note.get("article", ()))))


def _written(text, language):
    """A text of the shared currency.v1.json with the articles of localized_copy, "" for a copy of a standard text: a copy
    written before those articles is one as well."""
    right = _masculine(text) if language == "hybrid" else text
    return "" if {text, right} & template_texts() else right


def shared_currency_practice(row, language):
    """A practice text the website wrote itself, or () when currency.v1.json only holds a standard text."""
    value = (row.get("practice") or {}).get(language)
    value = [text for text in value if isinstance(text, str) and text.strip()] if isinstance(value, list) else []
    value = tuple(_written(text, language) for text in value)
    return value if all(value) else ()


def currency_effect(row, language):
    """Wirkung: the game text of the newest import, with a Runbook notice in front (no longer obtainable).
    Without game text a Runbook summary, then a summary the website wrote itself, then the standard text.
    A copied game text in the shared `summary` never wins, so new numbers from an export show at once."""
    note = lexicon_practice()["currency"].get(row.get("currencyId"), {})
    if description := localized_copy(row.get("description"), language):
        notice = localized_copy(note.get("notice"), language)
        return f"{notice}\n{description}" if notice else description
    if authored := localized_copy(note.get("summary"), language):
        return authored
    if shared := _written(lexicon_prose(row.get("summary"), language), language):
        return shared
    rule = currency_summary_rule(row)
    return template_line(rule, language)


def currency_practice(row, language, notes=()):
    """Runbook text, then a text the website wrote for this currency (shared practice, then its article),
    then the standard text. The standard text never hides a written one. Without any, the card shows none."""
    standard = template_line(currency_template(row), language)
    return (authored_currency_practice(row, language) or shared_currency_practice(row, language)
            or tuple(notes) or ((standard,) if standard else ()))


def currency_copy(row, language, notes=()):
    return currency_effect(row, language), currency_practice(row, language, notes)


UNUSED_SUPPORT = (
    "Diese Gemme steht in den Spieldaten, im Spiel ist sie aber nicht bestätigt. Plane erst mit ihr, wenn du sie im Spiel findest.",
    "This gem is in the game data but not confirmed in the game. Only plan with it once you find it in the game.")


def node_copy(row, facet, ident, language):
    """Effect and practice of a skill, support or passive. The effect is the game text, an Ascendancy node without
    one names its class. The stats card below shows what a passive does, so practice only comes from a hand
    text or a status, never from advice that would fit any node."""
    description = own_name(localized_copy(row.get("description"), language), row.get("de"), row.get("name"),
                           (row.get("description") or {}).get("en"), language)
    if not description and row.get("preview"):
        # Until the game client brings German texts, a preview entry shows its English game text.
        description = (row.get("description") or {}).get("en", "")
    owner = row.get("class") if facet in ("small", "notable") else ""
    if owner and not description:
        name = owner_name(owner, language)
        description = line(*((f"Startpunkt der Aszendenzklasse {name}.", f"The starting point of the {name} Ascendancy.")
                             if root_ascendancy(ident) == owner else
                             (f"Bedeutender Knoten der Aszendenzklasse {name}.", f"A notable of the {name} Ascendancy.")
                             if facet == "notable" else
                             (f"Kleiner Knoten der Aszendenzklasse {name}.", f"A small node of the {name} Ascendancy.")),
                           language)
    note = lexicon_practice()["nodes"].get(ident, {})
    paragraphs = tuple(filter(None, (localized_copy(p, language) for p in note.get("article", ()))))
    if not paragraphs and facet == "support" and "unused" in row.get("description", {}).get("en", "").casefold():
        paragraphs = (line(*UNUSED_SUPPORT, language),)
    return description, paragraphs


def compact_league_copy(guide, language):
    """Return the compact article only when it has authored copy for this language."""
    notes = _compact_data()["league"].get(guide["slug"], {})
    if not (localized_copy(notes.get("summary"), language)
            or any(localized_copy(value, language) for value in notes.get("sections", {}).values())):
        return ()
    return league_summary(guide, language, compact=True), tuple(league_sections(guide, language, compact=True))


def compact_practice(entry, language):
    target = entry.target
    row = target.get("row", {})
    ident = row.get("currencyId") or row.get("id") or target.get("ident") or ""
    note = _compact_data()["practice"].get(str(ident).replace("_", "-"))
    return localized_copy(note, language)


def entry_copy(entry, language, *, compact=False):
    """A summary and any practical paragraphs for a visible Lexicon result."""
    summary, paragraphs = _detailed_copy(entry, language)
    if not compact:
        return summary, paragraphs
    target = entry.target
    row = target.get("row", {})
    if target["group"] == "terms" and (guide := league_guides().get(row.get("id"))):
        return league_summary(guide, language, compact=True), ()
    if short := compact_practice(entry, language):
        return summary, (short,)
    return summary, (_compact_excerpt(paragraphs[0]),) if paragraphs else ()


def _detailed_copy(entry, language):
    target = entry.target
    group, row = target["group"], target.get("row", {})
    if group == "terms":
        summary = term_summary(row, language)
        if guide := league_guides().get(row.get("id")):
            return summary, tuple(section["text"][language] for section in guide["sections"] if section["key"] == "scale")
        paragraphs = tuple(filter(None, (localized_copy(p, language) for p in row.get("article", ()))))
        # Without an article the sheet shows no practice card instead of a filler sentence.
        return summary, paragraphs
    if group == "nodes":
        return node_copy(row, target["facet"], target["ident"], language)
    if group == "items":
        if target["facet"] == "currency":
            article = target.get("article", {})
            # A website text recorded in templateTexts is hidden (Fabi's review, 09.12.2026).
            hidden = template_texts()
            notes = tuple(filter(None, (localized_copy(p, language) for p in article.get("article", ())
                                        if not any(text in hidden for text in p.values()))))
            return currency_copy(row, language, notes)
        return item_copy(row, target["facet"], language)
    return modifier_copy(target, language)


def term_summary(row, language):
    if guide := league_guides().get(row.get("id")):
        return guide["summary"][language]
    if linked := currencies().get(row.get("currencyId")):
        if active := currency_effect(linked, language):
            return active
    if tooltip := lexicon_prose(row.get("tooltipSummary"), language):
        return tooltip
    if row.get("topic") == "currency" and (item := currency_names().get(row["title"].get("en", "").casefold())):
        actual = localized_copy(item.get("description"), language)
        if actual:
            return actual
    return localized_copy(row.get("summary"), language)


UNIQUE_VERSIONS = (
    "Dieses Unique gibt es in mehreren Versionen. Prüfe beim Kauf die Werte am konkreten Angebot, denn der Katalog zeigt Werte aus allen Versionen. Ein starker Wert hier gehört vielleicht zu einer anderen Version.",
    "This unique exists in several versions. When buying, check the stats on the actual listing, because the catalogue shows values from every version. A strong value here may belong to another version.")


def _join(words, conjunction):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + f" {conjunction} " + words[-1]


def item_copy(row, facet, language):
    """Overview and practice of an equipment base, unique, Waystone or Tablet: a hand text from
    poe2_lexicon_practice.json (items, by English name), then the game text. Class, defences, implicit and
    modifiers already stand on the card, so without a text there is no overview row. A Waystone names its area
    level, a unique with several versions warns that the catalogue mixes their values."""
    note = lexicon_practice().get("items", {}).get(row.get("name"), {})
    summary = localized_copy(note.get("summary"), language) or localized_copy(row.get("description"), language)
    paragraphs = tuple(filter(None, (localized_copy(paragraph, language) for paragraph in note.get("article", ()))))
    if not summary and facet == "waystone" and row.get("areaLevel"):
        summary = line(f"Die Karte aus diesem Wegstein hat die Gebietsstufe {row['areaLevel']}.",
                       f"The map from this Waystone has area level {row['areaLevel']}.", language)
    if not paragraphs and facet == "unique" and row.get("variants"):
        paragraphs = (line(*UNIQUE_VERSIONS, language),)
    return summary, paragraphs


def modifier_copy(target, language):
    """A modifier's card shows every variant with item level, tier, roll weight and tags. A sentence that only
    counted them would add nothing, so the card has no overview and no practice row."""
    return "", ()


def preview_summary(entry, language):
    """The line a hover preview shows for a related entry: the effect or overview, else what the card shows first,
    the stats of a passive or the modifiers of an item."""
    summary = entry_copy(entry, language)[0]
    if summary:
        return summary
    row = entry.target.get("row") or {}
    if entry.target["group"] == "nodes":
        return "\n".join(display_stats(row.get("stats", ()), language, german=row.get("statsDe", ()),
                                        hybrid=row.get("statsHybrid", ())))
    if entry.target["group"] == "items":
        stats = (row.get("item", {}).get("implicit") or "", *row.get("stats", ()))
        return "\n".join(display_stats(stats, language)[:3])
    return ""
