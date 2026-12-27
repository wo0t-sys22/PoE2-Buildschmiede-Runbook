"""Crafting suggestions of the price check: what a known craft could bring the copied item, worked out by the
crafting helper's rules (poe2_crafting_engine), searched as a hypothetical item (poe2_price_whatif). Plain data, no
Tk.

Fabi (20.12.2026): his Tasalian Focus got "+16% to Fire and Chaos Resistances" from its desecration instead of the
minion levels he hoped for. Would another try with an Omen of Light pay? Trade and crafting are too wide to work out
in general, so each recipe is one way of crafting, written down by hand, that the rules check for the item:

1. "light": an Omen of Light makes the next Orb of Annulment take only the desecrated modifier
   (engine.SPECIAL_OMENS); an Abyss bone of the item's kind then desecrates the freed side again and the Well of
   Souls offers three modifiers (engine._bone_plan, _reveal_pool). The rules say whether the wanted modifier can be
   among them: the side must be free, no other modifier of its group on the item, the item level high enough.
   The chance is not given: the game data has no spawn weights for the Abyssal lords' modifiers
   (poe2_well_of_souls.UNKNOWN_WEIGHT).

A recipe names its item classes and the wanted modifiers by their English game text with # for the roll; adding a
case is a line in RECIPES.
"""

from collections import defaultdict
from dataclasses import dataclass
import re

import poe2_crafting_engine as engine
from poe2_item_actions import CORRUPTION_STATES, _affix_template, _market_modifier
from poe2_price_whatif import GERMAN, Insert, changed_raw, item_affixes
from poe2_well_of_souls import _german_lines, _line_groups

OMEN = "Omen of Light"
ANNUL = "Orb of Annulment"
# Bones by grade, the cheapest first: Gnawed ones reach only item level 64, Ancient ones offer tiers of level 40 or more
# (engine._bone_plan).
BONE_GRADES = ("Gnawed", "Preserved", "Ancient")
BONE_PARTS = ("Rib", "Jawbone", "Collarbone")
STATES = (*CORRUPTION_STATES, "sanctified")


@dataclass(frozen=True)
class Target:
    """A wanted modifier: its English text with # for the roll, and a short name (German, Hybrid, English)."""
    text: str
    short: tuple


@dataclass(frozen=True)
class Recipe:
    key: str
    craft: str
    classes: tuple
    targets: tuple


RECIPES = (
    # Foci: minion levels come only from the desecration (Amanamu's prefix since 1.0, a suffix before), spell levels
    # from the ordinary prefix pool, which the Well of Souls draws from as well (client 1.0.1.1).
    Recipe("light-focus", "light", ("armour.focus",), (
        Target("+# to Level of all Minion Skills", ("Kreaturen-Stufe", "Minion-Level", "minion level")),
        Target("+# to Level of all Spell Skills", ("Zauber-Stufe", "Spell-Level", "spell level")))),
    # Amulets: "+1 to Level of all Skills" only from the desecration (Ulaman's suffix).
    Recipe("light-amulet", "light", ("accessory.amulet",), (
        Target("+# to Level of all Skills", ("Fertigkeiten-Stufe", "Skill-Level", "skill level")),)),
)


@dataclass(frozen=True)
class Suggestion:
    """A recipe that works on the item: `removed` the desecrated Affix the omen takes, `target` the Target, `side`
    where the new desecration lands, `lines` and `german` the modifier as the Well would offer it (best tier the item
    level reaches, rolled to its middle), `bone` the cheapest bone that can bring it, `materials` what one try
    uses, `inserted` the Insert and `raw` the item text with the modifier in place of the old one."""
    recipe: Recipe
    target: Target
    removed: object
    side: str
    tier: int
    lines: tuple
    german: tuple
    bone: str
    materials: tuple
    inserted: object
    raw: str

    @property
    def key(self):
        return f"{self.recipe.key}:{self.target.text}"


def _template(text):
    return " ".join(re.sub(r"\([^()]*\)|[+-]?\d+(?:\.\d+)?|#", "#", text).casefold().replace("+#", "#").split())


def _groups(affixes, profile):
    """{affix key: modifier group} where the lines name one group of the base; a group two affixes could have goes to
    the one that names nothing else (an item has each group once)."""
    index = _line_groups(profile)
    options = {}
    for affix in affixes:
        sets = [set(index.get(_affix_template(line), ())) for line in affix.lines]
        options[affix.key] = set.intersection(*sets) if sets and all(sets) else set()
    found = {}
    while True:
        sure = {key: next(iter(groups)) for key, groups in options.items() if len(groups) == 1 and key not in found}
        if not sure:
            break
        found.update(sure)
        taken = set(found.values())
        options = {key: (groups - taken if key not in found else groups) for key, groups in options.items()}
    return found


def _draft(item, affixes, db):
    """The item as the crafting helper sees it: each affix a row of its side and kind, with its group where the text
    names one (an unknown group still takes its slot)."""
    base = db.bases.get(item.base) or {}
    profile = base.get("profile")
    members = defaultdict(list)
    for ident in db.profiles.get(profile, ()):
        family = db.family(ident)
        members[(family["group"], family["side"])].append((ident, family["source"]))
    groups = _groups(affixes, profile)
    rows = []
    for affix in affixes:
        side = affix.side.casefold()
        if side not in engine.SIDES:
            return None
        source = {"desecrated": "Desecrated Modifiers", "crafted": "Essence"}.get(affix.kind, "Base")
        choices = members.get((groups.get(affix.key), side), ())
        ident = next((ident for ident, origin in choices if origin == source), choices[0][0] if choices else "")
        rows.append({"group": ident, "tier": "", "t": None, "side": side, "kind": affix.kind, "rolls": [],
                     "affix": affix.key})
    return {"base": item.base, "level": item.item_level, "rarity": "rare", "mods": rows, "omens": [],
            "pending": None, "quality": 0}


def _families(db, profile, target):
    wanted = _template(target.text)
    return {ident for ident in db.profiles.get(profile, ())
            if (family := db.family(ident)) and family["tiers"]
            and _template(" / ".join(family["tiers"][0]["lines"])) == wanted}


def _german(profile, tier, values):
    german = _german_lines(profile).get(str(tier["id"]))
    if not german or len(german) != len(tier["lines"]):
        return None
    return tuple(re.sub(r"(\d)\.(\d)", r"\1,\2", " ".join(line.split()))
                 for line in engine.rolled(list(german), values))


def craft_suggestions(item, raw):
    """The recipes that work on the item, one Suggestion per wanted modifier the rules let the craft bring; () for
    any other item."""
    if (not item or not raw or item.unique or item.rarity != "rare" or not item.item_level
            or any(state in item.states for state in STATES)):
        return ()
    recipes = [recipe for recipe in RECIPES if item.category in recipe.classes]
    if not recipes:
        return ()
    db = engine.bench()
    base = db.bases.get(item.base)
    if not base or base.get("craftable") is False:
        return ()
    affixes = item_affixes(raw, item)
    draft = _draft(item, affixes, db)
    if draft is None:
        return ()
    found = []
    for recipe in recipes:
        if recipe.craft == "light":
            found.extend(_light(recipe, item, raw, affixes, draft, db, base))
    return tuple(found)


def _light(recipe, item, raw, affixes, draft, db, base):
    """Omen of Light, Orb of Annulment, a bone: the desecrated modifier goes, the bone desecrates again."""
    try:
        plan = engine.prepare(draft, db, "annul", 0, engine.omen_rule(OMEN))
    except engine.CraftError:
        return ()
    if len(plan["removable"]) != 1:
        # Several desecrated modifiers: the omen would take one of them at random.
        return ()
    row = plan["removable"][0]
    removed = next(affix for affix in affixes if affix.key == row["affix"])
    freed = engine.remove(draft, db, row["index"])
    profile = base.get("profile")
    german = bool(GERMAN.search(raw))
    found = []
    for target in recipe.targets:
        families = _families(db, profile, target)
        if not families:
            continue
        for part in BONE_PARTS:
            reached = None
            for grade in BONE_GRADES:
                name = f"{grade} {part}"
                bone = engine._bone_plan(freed, db, base, name, {}) if engine.bone_kind(base, name) else None
                if (bone is None or bone["removesExisting"] or item.item_level < bone["minLevel"]
                        or not bone["canRevealTarget"](lambda group, *_: group in families)):
                    continue
                floor = 40 if grade == "Ancient" else 0
                rows = [(side, pool_row) for side in bone["sides"]
                        for pool_row in engine._reveal_pool(freed, db, side, floor, False)
                        if pool_row["group"] in families]
                if rows:
                    reached = (name, *min(rows, key=lambda pair: pair[1]["tier"]["t"]))
                    break
            if reached is None:
                continue
            name, side, pool_row = reached
            tier = pool_row["tier"]
            values = [field["value"] for field in engine.roll_fields(tier)]
            lines = tuple(" ".join(line.split()) for line in engine.rolled(tier["lines"], values))
            shown = _german(profile, tier, values) or lines
            if any(_market_modifier("explicit", line, item.category) is None for line in lines):
                continue
            side = side.capitalize()
            insert = Insert(side, "desecrated", tier["t"], shown if german else lines, at=removed.key)
            changed = changed_raw(raw, item, affixes, frozenset({removed.key}), (insert,))
            if changed is None:
                continue
            found.append(Suggestion(recipe, target, removed, side, tier["t"], lines, shown, name,
                                    (OMEN, ANNUL, name), insert, changed))
            break
    return found


def suggestion_text(suggestion, language):
    """"+1 Diener-Stufe" – the wanted modifier in short, with its roll."""
    short = suggestion.target.short[{"de": 0, "en": 2}.get(language, 1)]
    number = re.search(r"[+-]?\d+(?:[.,]\d+)?", suggestion.lines[0])
    value = number[0] if number else ""
    if value and not value.startswith(("+", "-")):
        value = "+" + value
    return f"{value} {short}".strip()
