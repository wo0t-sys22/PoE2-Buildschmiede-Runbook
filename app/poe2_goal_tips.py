"""What a Waystone and the Tablets should have for an Atlas goal, also without a farming strategy (Fabi, 23.12.2026:
"auch für die normalen Atlas-Modi sollte es wenigstens bestmögliche Tipps geben").

A farm of poe2_farming_strategies.json knows its Waystone and Tablets exactly. For the other goals the values follow
from what the game says about them (poe2_farming_rules.json: Effectiveness is quantity and experience, Monster Rarity
more magic and rare monsters, Item Rarity worth instead of quantity, Pack Size more monsters) and from what a goal's
own tree adds. A goal nothing special is known about gets the values that are good on every map, and says so.
"""

from __future__ import annotations

from dataclasses import dataclass

from poe2_farming_strategies import UNIQUE_PREFIX, load_rules, load_strategies, slot_name, strategy, tablet_mods
from poe2_farming_strategies import text as data_text
from poe2_language import display_label
from poe2_tablets import (GENERAL, base_name, load_tablets, plan_for, short_name, slots as plan_slots, tablet_art,
                          REGULAR_SLOTS)

TIER = 15  # what Trade asks for at least; the stash search takes every tier, as one may still be on the way up
ANYWHERE = ("effectiveness", "monster_rarity", "item_rarity")  # good on every map, in this order
VALUES = {  # what a value does, for the i beside them
    "effectiveness": ("Monster-Schlagkraft: mehr Beute und Erfahrung je Monster.",
                      "Monster Effectiveness: mehr Loot und XP je Monster.",
                      "Monster Effectiveness: more loot and experience per monster."),
    "monster_rarity": ("Monsterseltenheit: mehr magische und seltene Monster.",
                       "Monster Rarity: mehr Magic und Rare Monsters.",
                       "Monster Rarity: more magic and rare monsters."),
    "item_rarity": ("Gegenstandsseltenheit: wertvollere Beute, nicht mehr davon.",
                    "Item Rarity: wertvollerer Loot, nicht mehr davon.",
                    "Item Rarity: loot of more worth, not more of it."),
    "pack_size": ("Gruppengröße: mehr Monster.", "Pack Size: mehr Monster.", "Pack Size: more monsters."),
    "waystone_chance": ("Wegstein-Chance: mehr Wegsteine, Tafeln und Omen.",
                        "Waystone Chance: mehr Waystones, Tablets und Omens.",
                        "Waystone chance: more Waystones, Tablets and Omens."),
}
NOTHING_SPECIAL = ("Für dieses Ziel zählt kein Wert besonders. Diese sind auf jeder Map gut.",
                   "Für dieses Ziel zählt kein Wert besonders. Diese sind auf jeder Map gut.",
                   "No value matters most for this goal. These are good on every map.")


@dataclass(frozen=True)
class Tip:
    want: tuple  # stat kinds of the rules, the one that counts most first
    why: tuple  # (de, hybrid, en)
    avoid: tuple = ()


DEPTHS = Tip(("effectiveness", "item_rarity", "monster_rarity"),
             ("Mit „Nah an der Oberfläche“ gelten die Wegstein-Mods auch in den Abgründigen Tiefen.",
              "Mit „Close to the Surface“ gelten die Waystone Mods auch in den Abyssal Depths.",
              "With Close to the Surface the Waystone's modifiers also apply to the Abyssal Depths."), ("pack_size",))
EXPEDITION = Tip(("effectiveness", "monster_rarity", "item_rarity"),
                 ("Für Expeditionen am besten 8 Mods mit viel Schlagkraft.",
                  "Für Expeditions am besten 8 Mods mit viel Effectiveness.",
                  "For Expeditions best 8 modifiers with much Effectiveness."))
TIPS = {
    "currency": Tip(("item_rarity", "effectiveness", "monster_rarity"),
                    ("Seltene Währung hat eine eigene Seltenheit: Mit mehr davon fällt eher Wertvolles.",
                     "Seltene Currency hat eine eigene Rarity: Mit mehr davon droppt eher Wertvolles.",
                     "Currency has a rarity of its own: with more of it the dear kinds drop more often.")),
    "levelling": Tip(("effectiveness", "pack_size", "monster_rarity"),
                     ("Schlagkraft gibt direkt mehr Erfahrung, Gruppengröße mehr Monster.",
                      "Effectiveness gibt direkt mehr XP, Pack Size mehr Monster.",
                      "Effectiveness gives experience directly, Pack Size more monsters.")),
    "waystones": Tip(("waystone_chance", "effectiveness", "monster_rarity"),
                     ("Jeder Mod auf dem Wegstein gibt Wegstein-Chance: möglichst viele Mods.",
                      "Jeder Mod auf dem Waystone gibt Waystone Chance: möglichst viele Mods.",
                      "Every modifier of the Waystone grants Waystone chance: as many as you can.")),
    "tablets": Tip(("waystone_chance", "effectiveness", "monster_rarity"),
                   ("Tafeln fallen öfter mit mehr Wegstein-Chance.",
                    "Tablets droppen öfter mit mehr Waystone Chance.",
                    "Tablets drop more often with more Waystone chance.")),
    "breach-wombgifts": Tip(("effectiveness", "monster_rarity", "item_rarity"),
                            ("Je Mod auf der Map 5 % Chance auf einen Fruchtkeim eine Stufe höher: lieber 8 Mods.",
                             "Je Mod auf der Map 5 % Chance auf ein Wombgift eine Stufe höher: lieber 8 Mods.",
                             "5% chance of a Wombgift one level higher per modifier on the map: rather 8 modifiers.")),
    "breach-vruun": Tip(("waystone_chance", "effectiveness", "monster_rarity"),
                        ("Wegstein-Chance bringt auch mehr Abstammungs-Unterstützungsgemmen.",
                         "Waystone Chance bringt auch mehr Lineage Supports.",
                         "Waystone chance also brings more Lineage Supports.")),
    "expedition-logbooks": EXPEDITION, "expedition-grand": EXPEDITION, "expedition-loot": EXPEDITION,
    "abyss-omens": Tip(("effectiveness", "waystone_chance", "monster_rarity"),
                       ("Omen aus Abgründen hängen seit 1.0 an der Menge.",
                        "Omens aus Abysses hängen seit 1.0 an der Quantity.",
                        "Since 1.0 Omens from Abysses scale with quantity.")),
    "abyss-depths": DEPTHS,
}


def waystone_part(goal):
    """The goal's Waystone in the shape of a strategy's pillar (poe2_atlas_strategy_ui.waystone_view, waystone_trade
    and waystone_search read it); None without a goal."""
    if not goal:
        return None
    tip = TIPS.get(goal)
    want = tip.want if tip else ANYWHERE
    return {"tier": TIER, "tier_min": None, "irradiated": "no",
            "mods": {"want": list(want), "avoid": list(tip.avoid if tip else ()),
                     **({"first": want[0]} if tip else {})}}


def waystone_reason(goal, language):
    """Why these values: the goal's own reason, then what each of them does."""
    tip = TIPS.get(goal)
    return "\n".join(display_label(line, language) for line in
                     (tip.why if tip else NOTHING_SPECIAL, *(VALUES[kind] for kind in (tip.want if tip else ANYWHERE))))


def strategy_entry(ident):
    return strategy(load_strategies(), ident) if ident else None


@dataclass(frozen=True)
class Wish:
    """A line of what goes on the map: its name, picture, how many and [(modifier in short, whether it matters
    most)]."""
    name: str
    art: str
    count: int
    mods: tuple
    unique: bool = False


def waystone_wish(goal, farm, language, rules=None):
    """The values on top of the Waystone, of the farm where one is at work, else the goal's tip."""
    entry = strategy_entry(farm)
    part = entry["pillars"]["waystone"] if entry else waystone_part(goal)
    if part is None:
        return ()
    kinds = (rules or load_rules())["stat_kinds"]
    first = part["mods"].get("first")
    wanted = sorted((kind for kind in part["mods"].get("want", ()) if kind in kinds), key=lambda kind: kind != first)
    return tuple((data_text(kinds[kind], language), kind == first) for kind in wanted)


def waystone_name(farm, language):
    """What the line is called: with the tier where a farm asks for one."""
    entry = strategy_entry(farm)
    if entry is None:
        return display_label(("Wegstein", "Waystone", "Waystone"), language)
    return display_label(("Wegstein Stufe {}", "Waystone T{}", "Waystone T{}"), language).format(
        entry["pillars"]["waystone"]["tier"])


def tablet_wishes(goal, bases, farm, language, data=None, extras=2):
    """[Wish] for the Map Device: a farm's own Tablets with the modifiers it asks for, else the goal's plan on the
    bases the device has. One line per Tablet with what that one carries: two Ritual Tablets share four suffixes and
    one line with all four asked for a Tablet that cannot exist (feedback 25.12.2026). Tablets planned alike share a
    line. A base's own modifiers first; of the ones that are good anywhere at most `extras`."""
    data = data or load_tablets()
    entry = strategy_entry(farm)
    if entry:
        return _farm_wishes(entry["pillars"]["tablets"], language, data, extras)
    plan = plan_for(goal)
    if plan is None:
        return ()
    from dataclasses import replace

    known = [base for base in bases if base in data["bases"]]
    if not known:
        return ()
    regular = tuple((*known, *plan.slots[len(known):])[:REGULAR_SLOTS])
    city = len(known) > REGULAR_SLOTS
    found = plan_slots(replace(plan, slots=regular, city=known[REGULAR_SLOTS] if city else plan.city), city, data)
    counts = {}  # {base: {its modifiers as shown: how many Tablets}}
    for slot in found[:len(known)]:
        lead = [mod for mod in slot.stars if data["mods"][mod]["pool"] == slot.base] or \
            [mod for mod in slot.stars if mod not in GENERAL]
        rest = [mod for mod in slot.stars if mod not in lead]
        shown = tuple((mod, mod in lead) for mod in (*lead, *rest[:extras]))
        alike = counts.setdefault(slot.base, {})
        alike[shown] = alike.get(shown, 0) + 1
    return tuple(Wish(base_name(base, language, data), tablet_art(base, data), count,
                      tuple((short_name(mod, language, data), best) for mod, best in shown))
                 for base, alike in counts.items() for shown, count in alike.items())


def _farm_wishes(part, language, data, extras):
    labels = part.get("labels", {})

    def name(mod):
        return data_text(labels[mod], language) if mod in labels else short_name(mod, language, data)
    wishes = []
    for slot, (base, count, mods, extra) in zip(part.get("slots", ()), tablet_mods(part)):
        real, unique = slot.get("tablet") or base, base.startswith(UNIQUE_PREFIX)
        if real not in data["bases"]:
            continue
        shown = (*mods, *[mod for mod in extra if mod not in mods][:extras])
        wishes.append(Wish(slot_name(slot, language, data), tablet_art(real, data), count,
                           tuple((name(mod), mod in mods) for mod in shown if mod in data["mods"]), unique))
    return tuple(wishes)


__all__ = ["ANYWHERE", "TIPS", "Tip", "VALUES", "Wish", "tablet_wishes", "waystone_name", "waystone_part",
           "waystone_reason", "waystone_wish"]
