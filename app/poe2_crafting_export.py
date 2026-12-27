"""An item of the crafting workbench as text, the way the game copies an item (Fabi, 24.12.2026).

Path of Building, the Runbook's own item check and the workbench read it like a copied one. Always English: Path of
Building knows no other language. The properties are what the game shows: the base's values with the item's own
modifiers, augments and quality. What the workbench leaves open (the values of a base's implicit) stands at its middle.
"""

from __future__ import annotations

import math
import re

import poe2_crafting_engine as engine
from poe2_build_items import _items

NAME = "Buildschmiede Craft"  # a rare item has a name of its own, here it says where the item comes from
LINE = "--------"
FOUNDATIONS = (("Armour", "Armour"), ("Evasion", "Evasion Rating"), ("EnergyShield", "Energy Shield"))
ELEMENTS = ("Fire", "Cold", "Lightning")
ADDED = re.compile(r"^Adds (\d+(?:\.\d+)?) to (\d+(?:\.\d+)?) (Physical|Fire|Cold|Lightning|Chaos) Damage$")
# The local increases of a weapon, as Path of Building counts them.
LOCAL = {name: re.compile(rf"^([+-]?\d+(?:\.\d+)?)% {words}$") for name, words in (
    ("physical", "increased Physical Damage"), ("speed", "increased Attack Speed"),
    ("critical", "increased Critical Hit Chance"), ("critical_added", "to Critical Hit Chance"),
    ("reload", "increased Reload Speed"))}
VARIANT = re.compile(r"\{[^{}]*\}")


def _round(value, places=0):
    step = 10 ** places
    return math.floor(value * step + .5) / step


def _middle(lines):
    """The lines with every open range at its middle."""
    return engine.rolled(lines, [field["value"] for field in engine.roll_fields({"lines": lines})])


def modifier_lines(item, db):
    """[(line, kind)] of the item's modifiers with the values it shows."""
    result = []
    for row in item["mods"]:
        if row.get("pendingReveal"):
            result.append((f"Desecrated {row['side'].title()}", ""))
            continue
        lines = _middle(engine.row_lines(row, db))
        if engine.enhanced(row, item, db):
            lines = engine.enhance(lines, engine.catalyst_quality(item))
        kinds = [kind for kind in ("crafted", "desecrated", "fractured") if row["kind"] == kind or row.get(kind)]
        result += [(line, "".join(f" ({kind})" for kind in kinds)) for line in lines]
        if row["kind"] == "forged" and row["group"]:  # an Upgrading Forgemark leaves the modifier in place
            result.append((engine.mark_name(row), ""))
    return result


def weapon_lines(weapon, lines, quality):
    """The weapon's damage, critical hit chance and speed with its local modifiers."""
    if not weapon:
        return []
    added, total = {}, dict.fromkeys(LOCAL, 0.0)
    for line in lines:
        if match := ADDED.match(line):
            low, high = added.get(match[3], (0, 0))
            added[match[3]] = low + float(match[1]), high + float(match[2])
        for name, pattern in LOCAL.items():
            if match := pattern.match(line):
                total[name] += float(match[1])

    def damage(kind, scale=1.0):
        low, high = added.get(kind, (0, 0))
        low, high = (int(weapon.get(kind + end) or 0) + more for end, more in (("Min", low), ("Max", high)))
        return f"{_round(low * scale):.0f}-{_round(high * scale):.0f}" if high else ""

    def mark(changed):
        return " (augmented)" if changed else ""

    result = []
    if text := damage("Physical", (1 + total["physical"] / 100) * (1 + quality / 100)):
        result.append(f"Physical Damage: {text}" + mark(added.get("Physical") or total["physical"] or quality))
    if parts := [f"{text} ({kind.casefold()})" for kind in ELEMENTS if (text := damage(kind))]:
        result.append("Elemental Damage: " + ", ".join(parts))
    if text := damage("Chaos"):
        result.append(f"Chaos Damage: {text}" + mark(added.get("Chaos")))
    if base := weapon.get("CritChanceBase"):
        value = _round((base + total["critical_added"]) * (1 + total["critical"] / 100), 2)
        result.append(f"Critical Hit Chance: {value:.2f}%" + mark(total["critical"] or total["critical_added"]))
    if base := weapon.get("AttackRateBase"):
        result.append(f"Attacks per Second: {_round(base * (1 + total['speed'] / 100), 2):.2f}" + mark(total["speed"]))
    if base := weapon.get("ReloadTimeBase"):
        result.append(f"Reload Time: {_round(base / (1 + total['reload'] / 100), 2):.2f}" + mark(total["reload"]))
    return result


def properties(item, db, lines):
    from poe2_crafting_finish import defences

    facts = (_items().get(item["base"]) or {}).get("item") or {}
    result = []
    quality = item.get("quality") or 0
    if quality:
        result.append(f"Quality: {quality:+d}% (augmented)")
    if found := engine.catalyst(db.currencies.get(item.get("catalyst") or "")):
        # The values below already hold it, as in the game; Path of Building counts it no second time.
        kind = {"defences": "Defence"}.get(found[0], found[0].title())
        result.append(f"Quality ({kind} Modifiers): +{engine.catalyst_quality(item)}% (augmented)")
    totals = defences(item, db)
    result += [f"{name}: {totals[key][0]}" + (" (augmented)" if totals[key][0] != totals[key][1] else "")
               for key, name in FOUNDATIONS if key in totals]
    return result + weapon_lines(facts.get("weapon"), lines, quality)


def requirements(item, db):
    needs = ((_items().get(item["base"]) or {}).get("item") or {}).get("req") or {}
    level = needs.get("level") or 0
    for row in item["mods"]:
        if row["group"] and (tier := db.tier(row["group"], row["tier"], row.get("t"))):
            level = max(level, tier["ilvl"] * 4 // 5)  # a modifier asks for four fifths of its level
    parts = [f"Level {level}"] if level > 1 else []
    return parts + [f"{needs[key]} {key.title()}" for key in ("str", "dex", "int") if needs.get(key)]


def item_text(item, db=None):
    """The item as the game's clipboard text, "" for one that no longer exists."""
    db = db or engine.bench()
    states = item.get("state") or ()
    base = db.bases.get(item["base"])
    if not base or "destroyed" in states:
        return ""
    # What the game counts for the properties: implicit, enchantments, augments and the modifiers.
    implicit = [VARIANT.sub("", line) for line in _middle(engine.implicit_lines(item, db))]
    skills = [line for line in implicit if engine.SKILL_LINE.match(line)]
    implicit = [line for line in implicit if line not in skills]
    if len(skills) > 1:  # "Lament Amulet": one of many, and which one the workbench does not know
        skills = []
    enchants = [line for lines in engine.enchant_lines(item, db) for line in _middle(lines)]
    runes = [line for lines in engine.augment_lines(item, db) for line in _middle(lines)]
    mods = modifier_lines(item, db)
    name = re.sub(r" \([^()]*\)$", "", base.get("name10") or item["base"])  # "Shrine Sceptre (Purity of Fire)"
    parts = [[f"Item Class: {engine.TYPE_LABELS.get(base.get('type'), ('', base.get('type') or ''))[1]}",
              f"Rarity: {item['rarity'].title()}", *([NAME] if item["rarity"] == "rare" else []), name],
             properties(item, db, [*implicit, *enchants, *runes, *(line for line, _kind in mods)])]
    if needs := requirements(item, db):
        parts.append(["Requires: " + ", ".join(needs)])
    if sockets := engine.socket_count(item, db):
        # Path of Building's own line for an augment: its effect alone fits several of them.
        parts.append(["Sockets: " + "S " * sockets, *(f"Rune: {name}" for name in engine.augments(item, db) if name)])
    parts += [[f"Item Level: {item['level']}"], [f"{line} (enchant)" for line in enchants],
              [f"{line} (rune)" for line in runes], skills, [f"{line} (implicit)" for line in implicit],
              [line + kind for line, kind in mods]]
    if states:
        parts.append(["Twice Corrupted" if "twice" in states else "Corrupted"] if "corrupted" in states else [])
        parts += [[engine.STATES[state][1]] for state in ("sanctified", "mirrored") if state in states]
    return f"\n{LINE}\n".join("\n".join(part) for part in parts if part)
