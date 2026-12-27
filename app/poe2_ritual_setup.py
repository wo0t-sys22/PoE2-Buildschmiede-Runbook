"""Offline rules for planning Ritual tablets with the Atlas guide."""

import json
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path


TABLET_KINDS = {
    "": ("Leer", "Leer", "Empty"),
    "ritual": ("Ritual-Tafel", "Ritual Tablet", "Ritual Tablet"),
    "freedom-of-faith": ("Freiheit des Glaubens", "Freedom of Faith", "Freedom of Faith"),
    "abyss": ("Abgrund-Tafel", "Abyss Tablet", "Abyss Tablet"),
    "irradiated": ("Bestrahlte Tafel", "Irradiated Tablet", "Irradiated Tablet"),
}
GOALS = {
    "omens": ("Omen-Farm", "Omen-Farm", "Omen farming"),
    "tier-zero": ("T0-Ausbau", "T0-Ausbau", "Tier 0 investment"),
    "mixed": ("Ritual als Zusatz", "Ritual als Zusatz", "Mixed setup"),
    "foundation": ("Einstieg", "Einstieg", "Getting started"),
}
COMMON_AFFIXES = {
    "waystone-quantity", "effectiveness", "rare-monsters", "magic-monsters", "pack-size", "experience",
}
RITUAL_KINDS = {"ritual", "freedom-of-faith"}
MAX_AFFIXES = 4
MAX_SIDE_AFFIXES = 2
_OMEN_PAIR = ("ritual-omens", "ritual-deferrals")


@dataclass(frozen=True)
class Tablet:
    kind: str = ""
    affixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RitualSetup:
    waystone_mods: int = 6
    city: bool = False
    # History of the Precursors (1.0.0c): on City maps the choice "An additional Tablet may be used", with 25%
    # reduced effect of explicit modifiers on tablets.
    precursor: bool = False
    rite: bool = False
    tablets: tuple[Tablet, ...] = (Tablet(), Tablet(), Tablet(), Tablet())


@dataclass(frozen=True)
class Assessment:
    goal: str
    summary: tuple[str, str, str]
    notes: tuple[tuple[str, str, str], ...]


class SetupError(ValueError):
    def __init__(self, labels):
        super().__init__(labels[2])
        self.labels = labels


PRESETS = {
    "omens": RitualSetup(tablets=(
        Tablet("ritual", _OMEN_PAIR),
        Tablet("ritual", ("ritual-tribute",)),
        Tablet(),
        Tablet(),
    )),
    "tier-zero": RitualSetup(tablets=(
        Tablet("freedom-of-faith"),
        Tablet("ritual", ("ritual-more-tribute", "ritual-tribute")),
        Tablet("ritual", ("ritual-rerolls", "ritual-omens")),
        Tablet(),
    )),
}


def slot_count(setup):
    """Regular slots come from the Waystone. City maps add one with the History of the Precursors choice."""
    mods = setup.waystone_mods
    regular_slots = sum(mods >= threshold for threshold in (1, 3, 6))
    city_slot = setup.precursor and setup.city
    return regular_slots + city_slot


@lru_cache(maxsize=1)
def _default_atlas():
    return json.loads(Path(__file__).with_name("poe2_endgame_atlas.json").read_text(encoding="utf-8"))


def affix_options(kind, atlas_data=None):
    """Return the catalogued mods for this base and the supported common mods."""
    if kind not in TABLET_KINDS or kind in ("", "freedom-of-faith"):
        return ()
    data = _default_atlas() if atlas_data is None else atlas_data
    types = {row["id"]: row for row in data["tablets"]["types"]}
    specific = types.get(kind, {}).get("affixes", ())
    if kind == "irradiated":
        return tuple(specific)
    common = tuple(row for row in types.get("irradiated", {}).get("affixes", ())
                   if row["id"] in COMMON_AFFIXES)
    return (*specific, *common)


def _replace_tablet(setup, index, tablet):
    return replace(setup, tablets=(*setup.tablets[:index], tablet, *setup.tablets[index + 1:]))


def _require_slot(setup, index):
    if not 0 <= index < min(slot_count(setup), len(setup.tablets)):
        raise SetupError((
            "Dieser Tafelplatz ist für die Map nicht verfügbar.",
            "Dieser Tablet-Slot ist für die Map nicht verfügbar.",
            "This tablet slot is unavailable on the map.",
        ))


def set_tablet(setup, index, kind):
    _require_slot(setup, index)
    if kind not in TABLET_KINDS:
        raise SetupError(("Unbekannte Tafel.", "Unbekanntes Tablet.", "Unknown tablet."))
    if setup.tablets[index].kind == kind:
        return setup
    if kind == "freedom-of-faith" and any(tablet.kind == kind for tablet in setup.tablets):
        raise SetupError((
            "Freiheit des Glaubens kann nur einmal eingelegt werden.",
            "Freedom of Faith kann nur einmal eingelegt werden.",
            "You can place only one Freedom of Faith.",
        ))
    return _replace_tablet(setup, index, Tablet(kind))


def set_affixes(setup, index, affixes, atlas_data=None):
    _require_slot(setup, index)
    tablet = setup.tablets[index]
    options = {row["id"]: row["side"] for row in affix_options(tablet.kind, atlas_data)}
    affixes = tuple(dict.fromkeys(affixes))
    if any(affix not in options for affix in affixes):
        raise SetupError((
            "Dieser Affix gehört nicht zu dieser Tafel.",
            "Dieser Affix gehört nicht zu diesem Tablet.",
            "This modifier cannot roll on this tablet.",
        ))
    sides = Counter(options[affix] for affix in affixes)
    if len(affixes) > MAX_AFFIXES or max(sides.values(), default=0) > MAX_SIDE_AFFIXES:
        raise SetupError((
            "Pro Tafel sind bis zu zwei Präfixe und zwei Suffixe vorgesehen.",
            "Pro Tablet sind bis zu zwei Prefixes und zwei Suffixes vorgesehen.",
            "Plan up to two prefixes and two suffixes per tablet.",
        ))
    return _replace_tablet(setup, index, replace(tablet, affixes=affixes))


def tablet_needs_rare(tablet, atlas_data=None):
    sides = {row["id"]: row["side"] for row in affix_options(tablet.kind, atlas_data)}
    counts = Counter(sides[affix] for affix in tablet.affixes if affix in sides)
    return len(tablet.affixes) > 2 or any(count > 1 for count in counts.values())


def _goal(ritual_count, extra_rerolls, omen_chance, freedom, rite, requested):
    if not ritual_count:
        return "foundation"
    if requested in GOALS:
        return requested
    if extra_rerolls or (not omen_chance and (freedom or rite)):
        return "tier-zero"
    if omen_chance:
        return "omens"
    return "mixed" if ritual_count == 1 else "foundation"


def _summary(goal, available, ritual_count, tribute, cheaper, extra_rerolls, omen_chance, deferrals):
    if not available:
        return (
            "Wähle einen Wegstein mit mindestens einem Modifikator, um einen Platz für eine Ritual-Tafel zu öffnen.",
            "Wähle einen Waystone mit mindestens einem Mod, um einen Slot für ein Ritual Tablet zu öffnen.",
            "Choose a Waystone with at least one modifier to open a slot for a Ritual Tablet.",
        )
    if not ritual_count:
        return (
            "Lege eine Ritual-Tafel ein, damit ein Ritual auf der Map garantiert ist.",
            "Lege ein Ritual Tablet ein, damit Ritual auf der Map garantiert ist.",
            "Add a Ritual Tablet to guarantee the encounter on the map.",
        )
    if goal == "tier-zero":
        if not (tribute or cheaper):
            return (
                "Sichere zuerst mehr Tribut oder günstigere Neuwürfe. Zusätzliche Neuwürfe brauchen ein Budget.",
                "Sichere zuerst mehr Tribute oder günstigere Rerolls. Extra-Rerolls brauchen ein Budget.",
                "Start with more Tribute or cheaper rerolls. Extra rerolls need a budget.",
            )
        return (
            "Sichere den Kauf guter Gaben. Nutze restlichen Tribut für mehr Chancen auf Tier-0-Unikate.",
            "Sichere den Kauf guter Favours. Nutze restlichen Tribute für mehr Chancen auf Tier-0-Uniques.",
            "Reserve Tribute for good Favours. Spend the rest on more chances at Tier 0 Uniques.",
        )
    if goal == "omens":
        if not omen_chance:
            return (
                "Erhöhe die Chance auf Omen und halte das Budget für Neuwürfe klein.",
                "Erhöhe die Omen-Chance und halte das Budget für Rerolls klein.",
                "Increase Omen chance and keep your reroll budget low.",
            )
        if extra_rerolls:
            return (
                "Deine Omen-Chance passt. Prüfe, wie viel du für zusätzliche Neuwürfe ausgeben willst.",
                "Deine Omen-Chance passt. Prüfe, wie viel du für Extra-Rerolls ausgeben willst.",
                "You have Omen chance. Decide how much you want to spend on extra rerolls.",
            )
        if not (tribute or cheaper or deferrals):
            return (
                "Du erhöhst die Chance auf Omen. Halte Tribut zurück, damit du einen guten Fund sichern kannst.",
                "Du erhöhst die Omen-Chance. Halte Tribute zurück, damit du einen guten Fund sichern kannst.",
                "You are raising Omen chance. Set aside Tribute so you can secure a good Favour.",
            )
        return (
            "Diese Kombination sucht nach wertvollen Omen und lässt Tribut für einen guten Fund übrig.",
            "Diese Kombination sucht nach wertvollen Omens und hält Tribute für einen guten Fund zurück.",
            "This setup looks for valuable Omens and leaves room to buy or defer a good one.",
        )
    return (
        "Ritual ist eingeplant. Nutze weitere Plätze für Ritual-Affixe oder eine zweite Mechanik.",
        "Ritual ist eingeplant. Nutze weitere Slots für Ritual-Mods oder eine zweite Mechanik.",
        "You have Ritual covered. Use other slots for Ritual modifiers or a second mechanic.",
    )


def _investment_notes(goal, tribute, cheaper, extra_rerolls, omen_chance, deferrals, freedom, rite):
    if goal == "omens" and omen_chance and deferrals:
        yield (
            "Chance auf Omen und günstiges Aufbewahren passen zusammen. So kannst du etwa ein Omen des Schnitzens für später sichern.",
            "Omen-Chance und günstigeres Defer passen zusammen. Sichere ein wertvolles Omen of Whittling für später.",
            "Omen chance and cheaper deferrals work together. You can set aside a valuable Omen of Whittling for later.",
        )
    if extra_rerolls:
        if tribute and cheaper:
            yield (
                "Mehr Tribut und günstigere Neuwürfe ergänzen sich. So kannst du zusätzliche Neuwürfe besser bezahlen.",
                "Mehr Tribute und günstigere Rerolls ergänzen sich. So kannst du Extra-Rerolls besser bezahlen.",
                "More Tribute and cheaper rerolls work together so you can afford more of your extra rerolls.",
            )
        elif not (tribute or cheaper):
            yield (
                "Zusätzliche Neuwürfe erhöhen die Zahl der Versuche. Ergänze mehr Tribut oder senke die Neuwurfkosten.",
                "Extra-Rerolls erhöhen die Zahl der Versuche. Ergänze mehr Tribute oder senke die Reroll-Kosten.",
                "Extra rerolls give you more attempts. Add more Tribute or lower the reroll cost.",
            )
        elif tribute:
            yield (
                "Mehr Tribut hilft beim Bezahlen zusätzlicher Neuwürfe. Günstigere Neuwürfe lassen dir mehr Tribut für Funde.",
                "Mehr Tribute hilft beim Bezahlen von Extra-Rerolls. Günstigere Rerolls lassen dir mehr Tribute für Funde.",
                "More Tribute helps pay for extra rerolls. Cheaper rerolls would leave more Tribute for Favours.",
            )
        else:
            yield (
                "Günstigere Neuwürfe helfen bei den zusätzlichen Versuchen. Mehr Opfertribut schafft weiteren Spielraum.",
                "Günstigere Rerolls helfen bei den zusätzlichen Versuchen. Mehr Tribute aus Opfern schafft weiteren Spielraum.",
                "Cheaper rerolls help pay for extra attempts. More Tribute from sacrificed monsters would stretch the budget further.",
            )
    elif cheaper:
        yield (
            "Günstigere Neuwürfe lassen mehr Tribut zum Kaufen oder Aufbewahren übrig.",
            "Günstigere Rerolls lassen mehr Tribute für Kauf oder Defer übrig.",
            "Cheaper rerolls leave more Tribute to buy or defer a Favour.",
        )
    elif tribute:
        yield (
            "Geopferte Monster bringen dir mehr Tribut für Gaben, Aufbewahren oder Neuwürfe.",
            "Geopferte Monster bringen dir mehr Tribute für Favours, Defer oder Rerolls.",
            "Sacrificed monsters give you more Tribute to buy, defer or reroll Favours.",
        )
    if freedom:
        yield (
            "Freiheit des Glaubens verdoppelt die Neuwürfe und erhöht die Tributkosten der Gaben. Plane den Kauf vorher ein.",
            "Freedom of Faith verdoppelt die Rerolls und erhöht die Tribute-Kosten der Favours. Plane den Kauf vorher ein.",
            "Freedom of Faith doubles rerolls and makes Favours cost more Tribute. Set aside enough to buy them.",
        )
    if omen_chance and goal == "tier-zero":
        yield (
            "Wertvolle Omen können einen Teil der Tafelkosten decken, während du auf Tier-0-Unikate gehst.",
            "Wertvolle Omens können einen Teil der Tablet-Kosten decken, während du auf Tier-0-Uniques gehst.",
            "Valuable Omens can offset some tablet costs while you look for Tier 0 Uniques.",
        )
    if goal == "tier-zero":
        yield (
            "Teure Tafeln brauchen das Budget für mehrere Maps. Ein Tier-0-Fund kann lange ausbleiben.",
            "Teure Tablets brauchen Budget für mehrere Maps. Ein Tier-0-Fund kann lange ausbleiben.",
            "Budget for several maps when using expensive tablets. A Tier 0 drop may take a long time.",
        )
    if rite:
        yield (
            "Prüfe die Ritus-Vorschau auf mehr Tribut oder günstigere Neuwürfe. Mit der Stunde der Namenlosen kann dort Magierblut angekündigt werden. Plane dann den Kauf in der ersten Gabenliste ein.",
            "Prüfe die Rite-Vorschau auf mehr Tribute oder günstigere Rerolls. Mit Hour of the Nameless kann dort Mageblood angekündigt werden. Plane dann den Kauf in der ersten Favour-Liste ein.",
            "Check the Rite preview for more Tribute or cheaper rerolls. Hour of the Nameless lets Mageblood appear in the preview. If listed, plan to buy it from the first Favour list.",
        )


def evaluate(setup, goal=None, atlas_data=None):
    """Explain interactions using selected effects. Rolls, prices and drops are variable."""
    available = slot_count(setup)
    tablets = setup.tablets[:available]
    ritual = tuple(tablet for tablet in tablets if tablet.kind in RITUAL_KINDS)
    affixes = {affix for tablet in ritual for affix in tablet.affixes}
    tribute = "ritual-more-tribute" in affixes
    cheaper = "ritual-tribute" in affixes
    freedom = any(tablet.kind == "freedom-of-faith" for tablet in ritual)
    additive_rerolls = "ritual-rerolls" in affixes
    extra_rerolls = freedom or additive_rerolls
    omen_chance = "ritual-omens" in affixes
    deferrals = "ritual-deferrals" in affixes
    goal = _goal(len(ritual), additive_rerolls, omen_chance, freedom, setup.rite, goal)
    notes = []
    if any(tablet.kind for tablet in setup.tablets[available:]):
        notes.append((
            "Gesperrte Plätze zählen nicht. Prüfe die Wegstein-Mods und die Map-Optionen.",
            "Gesperrte Slots zählen nicht. Prüfe die Waystone-Mods und die Map-Optionen.",
            "Locked slots do not apply. Check the Waystone modifiers and map options.",
        ))
    if setup.precursor and not setup.city:
        notes.append((
            "Die zusätzliche Tafel von „Geschichte der Wegbereiter“ gibt es nur auf Stadt-Maps.",
            "Das zusätzliche Tablet von History of the Precursors gibt es nur auf City Maps.",
            "The extra tablet of History of the Precursors works on City maps only.",
        ))
    elif setup.precursor and available > 3:
        notes.append((
            "Mit der vierten Tafel wirken die expliziten Mods aller Tafeln 25 % schwächer.",
            "Mit dem vierten Tablet wirken die Explicit Mods aller Tablets 25 % schwächer.",
            "With the fourth tablet, explicit modifiers on all tablets have 25% reduced effect.",
        ))
    if ritual:
        notes.extend(_investment_notes(goal, tribute, cheaper, extra_rerolls, omen_chance, deferrals,
                                       freedom, setup.rite))
    if len(ritual) > 1:
        notes.append((
            "Mehr als eine Ritual-Tafel kann einen zusätzlichen Altar hinzufügen, wenn die Map Platz hat.",
            "Mehr als ein Ritual Tablet kann einen zusätzlichen Altar hinzufügen, wenn die Map Platz hat.",
            "More than one Ritual Tablet can add an altar if the map has room.",
        ))
    if any(tablet.kind == "abyss" for tablet in tablets):
        notes.append((
            "Die Abgrund-Tafel bringt eine zweite Ertragsquelle. Sie belegt einen Platz für zusätzliche Ritual-Affixe.",
            "Das Abyss Tablet bringt eine zweite Ertragsquelle. Es belegt einen Slot für zusätzliche Ritual-Affixe.",
            "The Abyss Tablet adds another reward source and takes a slot from extra Ritual affixes.",
        ))
    if any(tablet.kind == "irradiated" for tablet in tablets):
        notes.append((
            "Die Bestrahlte Tafel erhöht die Monsterstufe. Weitere Bestrahlte Tafeln lohnen sich für ihre Affixe.",
            "Das Irradiated Tablet erhöht das Monster Level. Weitere Irradiated Tablets lohnen sich für ihre Affixe.",
            "An Irradiated Tablet raises monster level. Further Irradiated Tablets are for their affixes.",
        ))
    if ritual and any(not tablet.kind for tablet in tablets):
        notes.append((
            "Freie Tafelplätze lassen zufällige Ligainhalte zu. Mit einer passenden Tafel kannst du den Inhalt gezielt wählen.",
            "Freie Tablet-Slots lassen zufällige League-Inhalte zu. Mit einem passenden Tablet kannst du den Inhalt gezielt wählen.",
            "Empty tablet slots allow random league content. Fill them to choose the content yourself.",
        ))
    if any(tablet_needs_rare(tablet, atlas_data) for tablet in tablets):
        notes.append((
            "Einige Affixe brauchen eine seltene Tafel. Prüfe beim Kauf, ob sie gemeinsam auf derselben Tafel stehen.",
            "Einige Affixe brauchen ein Rare Tablet. Prüfe beim Kauf, ob sie gemeinsam auf demselben Tablet stehen.",
            "Some modifiers need a rare tablet. Check they are on the same tablet when buying.",
        ))
    if goal == "omens" and any(set(_OMEN_PAIR).issubset(tablet.affixes) for tablet in ritual):
        notes.append((
            "Für die magische Variante wähle auf der Omen-Tafel nur Chance auf Omen. Günstiges Aufbewahren kannst du später ergänzen.",
            "Für die Magic-Variante wähle auf dem Omen-Tablet nur Omen-Chance. Günstigeres Defer kannst du später ergänzen.",
            "For a magic tablet, keep only the Omen chance modifier on that tablet. You can add cheaper deferrals later.",
        ))
    summary = _summary(goal, available, len(ritual), tribute, cheaper, extra_rerolls, omen_chance, deferrals)
    return Assessment(goal, summary, tuple(notes))
