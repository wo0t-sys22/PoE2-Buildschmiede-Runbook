"""What the workbench says about the crafts that end an item or change it for good: corruption, sanctification, fluxes,
sockets, Hinekora's Lock and the Mirror of Kalandra (24.12.2026).

The rules are the engine's (poe2_crafting_engine). Here stand their words in the three languages, the risk before the
click, what can happen, and what a craft did or, under Hinekora's Lock, would do. BenchTab (poe2_crafting_tabs) draws it;
`owner` is the crafting window.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from poe2_atlas_looks import linespace, wrap_lines
import poe2_crafting_engine as engine
import poe2_crafting_path as crafting
from poe2_build_art import build_icon
from poe2_build_items import _items
from poe2_mod_icons import sign_icon
from poe2_money import money_art
from poe2_overlay_theme_art import mix_color
from poe2_sheet import BAD, GOOD

LOCK = "Hinekora's Lock"
# As the game writes them on an item: red, gold and the mirror's blue.
RED, GREY, YELLOW = "#e8796f", "#b9bcc2", "#e6d27a"
STATE_COLORS = {"corrupted": RED, "twice": RED, "destroyed": RED, "sanctified": "#e6c86e", "mirrored": "#a3b8f2"}
SEALED_KINDS = ("architect", "sacrifice", "siphoner")  # what still works on a corrupted item
OUTCOMES = {
    "nothing": ("minus", GREY, ("Keine Änderung", "No change")),
    "reroll": ("swap", BAD, ("1 bis 3 Mods werden ersetzt", "Replaces 1 to 3 modifiers")),
    "enchant": ("spark", RED, ("Verderbte Verzauberung dazu", "Adds a corruption enchantment",
                               "Corruption Enchantment dazu")),
    "socket": ("mod_ring", "#8fc7dd", ("Eine Fassung mehr", "One more socket", "Ein Socket mehr")),
    "values": ("again", YELLOW, ("Alle Werte × 0,78 bis 1,22", "All values × 0.78 to 1.22")),
    "quality": ("again", YELLOW, ("Qualität −10 bis +10", "Quality −10 to +10")),
    "destroy": ("close", BAD, ("Item wird zerstört", "The item is destroyed")),
    "corrupt": ("close", BAD, ("Item wird verderbt", "The item is corrupted", "Item wird Corrupted")),
    "safe": ("check", GOOD, ("Item bleibt craftbar", "The item stays craftable")),
}
HARMFUL = ("destroy", "corrupt", "reroll")
ELEMENTS = {"fire": ("Feuer", "Fire"), "cold": ("Kälte", "Cold"), "lightning": ("Blitz", "Lightning"),
            "chaos": ("Chaos", "Chaos")}


@dataclass
class Block:
    """What can happen: a title and its rows (sign, colour, text, share or None, harmful), a sign without a colour being
    the English line it stands for; `slots`: [(text, English line)], too long for one line."""
    title: str
    rows: tuple = ()
    slots: tuple = ()


def kind_of(owner, name):
    return ((owner.db.currencies.get(name) or {}).get("craft") or {}).get("kind", "")


def states(item):
    """The states to show: "Doppelt verderbt" says "Verderbt" too, and of a destroyed item nothing else counts."""
    held = (item or {}).get("state") or ()
    if "destroyed" in held:
        return ["destroyed"]
    return [name for name in engine.STATES if name in held and not (name == "corrupted" and "twice" in held)]


def state_name(owner, item):
    """"Verderbt", the game's word on the item; the hybrid view has the English one."""
    return " · ".join(engine.STATES[name][owner.language != "de"] for name in states(item))


def finished(item):
    """Whether no craft at all works on the item any more: sanctified, mirrored or destroyed."""
    return bool(set((item or {}).get("state") or ()) & {"sanctified", "mirrored", "destroyed"})


def locked_words(owner, item):
    """Why the item takes no normal craft: "Das Item ist verderbt."."""
    name = state_name(owner, item)
    name = name if owner.language == "hybrid" else name.casefold()
    return owner.text(f"Das Item ist {name}.", f"The item is {name}.")


def state_chips(owner, item):
    tips = {
        "corrupted": owner.text("Normale Währungen gehen nicht mehr.", "Normal currency no longer works.",
                                "Normale Currency geht nicht mehr."),
        "twice": owner.text("Normale Währungen gehen nicht mehr, die Sphäre des Architekten auch nicht.",
                            "Normal currency no longer works, nor does the Architect's Orb.",
                            "Normale Currency geht nicht mehr, der Architect's Orb auch nicht."),
        "sanctified": owner.text("Hier geht kein Craft mehr.", "No craft works any more."),
        "mirrored": owner.text("Eine Kopie lässt sich nicht mehr verändern.", "A copy can no longer be changed."),
        "destroyed": owner.text("Im Spiel ist es weg.", "In the game it is gone."),
    }
    chips = []
    for name in states(item):
        label = engine.STATES[name][owner.language != "de"]
        chips.append({"text": label, "color": STATE_COLORS[name], "tip": (label, tips[name])})
    return chips


def lock_chip(owner, item):
    if not item.get("lock"):
        return None
    return {"text": owner.text("Vorschau aktiv", "Preview on"), "art": money_art(LOCK), "tip": (
        owner.material_name(LOCK), owner.text(
            "Wähle eine Währung. Rechts steht dann, was sie genau macht. Jede Änderung am Item verbraucht die Locke.",
            "Choose a currency. On the right you then see exactly what it does. Any change to the item uses the lock up.",
            "Wähle eine Currency. Rechts steht dann, was sie genau macht. Jede Änderung am Item verbraucht den Lock."))}


def quality_chip(owner, item):
    """The equipment quality, once the item has one; a catalyst has a chip of its own."""
    quality = item.get("quality") or 0
    return {"text": owner.text(f"Qualität {quality:+d} %", f"Quality {quality:+d} %")} if quality else None


# The defences of an item: the base's own field, its line as poe2_blueprint_calc reads it, its name in three languages.
DEFENCES = (("Armour", ("Rüstung", "Armour", "Armour")), ("Evasion", ("Ausweichen", "Evasion", "Evasion")),
            ("EnergyShield", ("Energieschild", "Energy Shield", "Energy Shield")))


def defences(item, db):
    """{"EnergyShield": (total, the base's own)}: what the item gives with its modifiers, augments and quality."""
    from poe2_blueprint_calc import planned_defences

    armour = ((_items().get(item["base"]) or {}).get("item") or {}).get("armour") or {}
    stats = {key: f"{names[1]}: {armour[key]}" for key, names in DEFENCES if armour.get(key)}
    if not stats:
        return {}
    lines = [line for row in item["mods"] for line in engine.row_lines(row, db)]
    lines += [*engine.implicit_lines(item, db), *(line for found in engine.enchant_lines(item, db) for line in found),
              *(line for found in engine.augment_lines(item, db) for line in found)]
    base = list(stats.values())
    planned = planned_defences(base, base, lines, item.get("quality") or 0)
    return {key: (int(re.search(r": (\d+)", line)[1]), armour[key]) for key, line in zip(stats, planned)}


def defence_chips(owner, item):
    """"Energieschild 143": what the item adds up to (feedback on the 2.3 beta, 24.12.2026)."""
    names = dict(DEFENCES)
    return [{"text": f"{owner.text(names[key][0], names[key][1])} {total}",
             "tip": (owner.text(names[key][0], names[key][1]), owner.text(
                 f"Gesamtwert mit Mods, Sockeln und Qualität. Die Basis allein hat {own}.",
                 f"Total with modifiers, sockets and quality. The base alone has {own}."))}
            for key, (total, own) in defences(item, owner.db).items()]


# A material in words ------------------------------------------------------------------------------------------------

def resistances(owner, elements):
    """"Kälte- oder Blitzwiderstand": the elements a flux takes or gives."""
    names = [ELEMENTS[element][owner.language != "de"] for element in elements]
    joined = owner.text(" oder ", " or ")
    if owner.language == "de":
        heads = ", ".join(f"{name}-" for name in names[:-1])
        return (heads + joined if heads else "") + f"{names[-1]}widerstand"
    return (", ".join(names[:-1]) + joined if names[1:] else "") + f"{names[-1]} Resistance"


def effect(owner, name, action=None):
    """What the material does in one or two short sentences, "" where the game's own text serves."""
    rule = action.rule if action else {}
    if rule.get("sanctify"):
        return owner.text("Heiligt das Item: Jeder Mod wird mit 78 bis 122 % malgenommen.",
                          "Sanctifies the item: each modifier is multiplied by 78% to 122%.",
                          "Macht das Item Sanctified: Jeder Mod wird mit 78 bis 122 % malgenommen.")
    if rule.get("all"):
        return owner.text("Ersetzt alle Mods durch unenthüllte und verderbt das Item. Danach deckst du sie auf.",
                          "Replaces all modifiers with unrevealed ones and corrupts the item. Then you reveal them.",
                          "Ersetzt alle Mods durch unrevealed Mods. Das Item ist danach Corrupted, du deckst sie dann auf.")
    if rule.get("only") == "implicit":
        return owner.text("Würfelt nur die Werte der impliziten Mods neu.", "Rerolls only the values of implicit modifiers.",
                          "Würfelt nur die Werte der implicit Mods neu.")
    kind, craft = kind_of(owner, name), (owner.db.currencies.get(name) or {}).get("craft") or {}
    if kind == "flux":
        source, target = resistances(owner, craft["from"]), resistances(owner, [craft["to"]])
        return owner.text(f"Macht aus einem {source} einen {target}.", f"Turns one {source} into {target}.",
                          f"Macht aus einer {source} eine {target}.")
    if kind == "infuser":
        most = engine.max_quality(owner.item, owner.db) + 10
        return owner.text(f"Erhöht die Qualität über das Maximum, höchstens auf {most} %.",
                          f"Raises the quality above its maximum, up to {most}%.")
    return {
        "vaal": owner.text("Verändert das Item zufällig und verderbt es.", "Changes the item at random and corrupts it.",
                           "Verändert das Item zufällig. Danach ist es Corrupted."),
        "architect": owner.text("Gibt einem verderbten Item noch eine Verzauberung oder zerstört es. Geht nur einmal.",
                                "Gives a corrupted item another enchantment or destroys it. Works only once.",
                                "Gibt einem Corrupted Item noch ein Enchantment oder zerstört es. Geht nur einmal."),
        "sacrifice": owner.text("Macht eine verderbte Verzauberung stärker. Dafür geht ein zufälliger Mod.",
                                "Makes a corruption enchantment stronger. A random modifier goes for it.",
                                "Macht ein Corruption Enchantment stärker. Dafür geht ein zufälliger Mod."),
        "siphoner": owner.text("Nach genug Tötungen verliert ein zufälliger Mod eine Stufe. Die Werte der anderen steigen, "
                               "bis 10 % über ihr Maximum.",
                               "After enough kills a random modifier loses a tier. The values of the others rise, up to 10% "
                               "above their maximum.",
                               "Nach genug Kills verliert ein zufälliger Mod ein Tier. Die Werte der anderen steigen, bis "
                               "10 % über ihr Maximum."),
        "sockets": owner.text("Gibt dem Item eine Fassung, zum Beispiel für eine Rune.",
                              "Gives the item a socket, for a rune for example.",
                              "Gibt dem Item einen Socket, zum Beispiel für eine Rune."),
        "lock": owner.text("Zeigt dir vorab, was die nächste Währung mit dem Item macht.",
                           "Shows you beforehand what the next currency does to the item.",
                           "Zeigt dir vorab, was die nächste Currency mit dem Item macht."),
        "mirror": owner.text("Macht eine Kopie von deinem Item. Dein Original behältst du.",
                             "Makes a copy of your item. You keep the original."),
    }.get(kind, "")


def orb_reason(owner, name):
    """What keeps an orb off the item, "" where it is none of the basic ones (Fabi, 24.12.2026: "does not fit" left him
    guessing at a Fracturing Orb)."""
    item, db = owner.item, owner.db
    step = next((step for step, key in engine.BASIC.items() if name.endswith(key)), "")
    fracture = name == "Fracturing Orb"
    if not step and not fracture:
        return ""
    allowed = ("rare",) if fracture else engine.ALLOWED_RARITY[step]
    if item["rarity"] not in allowed:
        words = {"normal": ("normales", "normal", "normales"), "magic": ("magisches", "magic", "Magic"),
                 "rare": ("seltenes", "rare", "Rare")}
        kinds = [owner.text(*words[rarity]) for rarity in allowed]
        return owner.text(f"Braucht ein {' oder '.join(kinds)} Item.", f"Needs a {' or '.join(kinds)} item.",
                          f"Braucht ein {' oder '.join(kinds)} Item.")
    grade = 0 if fracture or name == engine.BASIC[step] else 1 + name.startswith("Perfect ")
    if step and item["level"] < (floor := engine.FLOORS[step][grade]):
        return owner.text(f"Braucht Gegenstandsstufe {floor}.", f"Needs item level {floor}.", f"Braucht Itemlevel {floor}.")
    if fracture and any(row["kind"] == "fractured" for row in item["mods"]):
        return owner.text("Das Item hat schon einen brüchigen Mod. Darauf geht die Sphäre nicht mehr.",
                          "The item already has a fractured modifier. The orb cannot be used on it.",
                          "Das Item hat schon einen Fractured Mod. Darauf geht der Orb nicht mehr.")
    if any(row.get("pendingReveal") for row in item["mods"]):
        return owner.text("Decke zuerst den versteckten Mod auf.", "Reveal the hidden modifier first.")
    if fracture:
        count = len(engine.fracture_candidates(item, db))
        if count >= 4:
            return ""
        lost = any(row["kind"] == "desecrated" for row in item["mods"])
        return (owner.text(f"Braucht 4 Mods, die brüchig werden können. Dein Item hat {count}.",
                           f"Needs 4 modifiers that can be fractured. Your item has {count}.",
                           f"Braucht 4 Mods, die fractured werden können. Dein Item hat {count}.")
                + (" " + owner.text("Der entweihte zählt nicht.", "The desecrated one does not count.",
                                    "Der Desecrated Mod zählt nicht.") if lost else ""))
    if step in ("augment", "regal", "exalt") and not item.get("omens"):
        info = engine.inspect(item, db)
        if not (info["freePrefixes"] or 0) + (info["freeSuffixes"] or 0):
            return owner.text("Kein Platz mehr frei.", "No room left.")
    if step in ("annul", "chaos") and not engine.eligible_removals(item, db):
        return owner.text("Kein Mod da, der weg kann.", "No modifier it can remove.")
    return ""


def why_not(owner, name):
    """What the material needs that the item does not have, "" where nothing better can be said."""
    item, db, kind = owner.item, owner.db, kind_of(owner, name)
    held = item.get("state") or ()
    if engine.sealed(item) and kind not in SEALED_KINDS:
        return locked_words(owner, item) + " " + owner.text("Damit geht das nicht mehr.", "This no longer works on it.")
    if reason := orb_reason(owner, name):
        return reason
    if kind and any(row.get("pendingReveal") for row in item["mods"]):
        return owner.text("Decke zuerst den versteckten Mod auf.", "Reveal the hidden modifier first.")
    if kind in ("vaal", "mirror") and any(row["kind"] == "forged" for row in item["mods"]):
        return owner.text("Schmiede zuerst die Spuren um.", "Reforge the marks first.", "Schmiede zuerst die Marks um.")
    if kind == "flux":
        source = resistances(owner, db.currencies[name]["craft"]["from"])
        return owner.text(f"Braucht einen Mod mit {source}.", f"Needs a modifier with {source}.")
    if kind == "infuser":
        most = engine.max_quality(item, db)
        jewellery = db.bases[item["base"]].get("type") in ("Ring", "Amulet")
        now = engine.catalyst_quality(item) if jewellery else item.get("quality") or 0
        return (owner.text(f"Braucht zuerst {most} % Qualität.", f"Needs {most}% quality first.") if now < most else
                owner.text("Mehr Qualität geht nicht.", "No more quality is possible."))
    if kind == "sockets":
        return owner.text("Das Item hat schon alle Fassungen.", "The item already has all its sockets.",
                          "Das Item hat schon alle Sockets.")
    if kind == "lock":
        return owner.text("Die Locke liegt schon auf dem Item.", "The lock is already on the item.",
                          "Der Lock liegt schon auf dem Item.")
    if kind not in SEALED_KINDS:
        return ""
    if "twice" in held and kind == "architect" or item.get("siphoned") and kind == "siphoner":
        return owner.text("Geht nur einmal pro Item.", "Works only once on an item.")
    if "corrupted" not in held:
        return owner.text("Braucht ein verderbtes Item. Das macht die Vaalsphäre.",
                          "Needs a corrupted item. The Vaal Orb makes one.",
                          "Braucht ein Corrupted Item. Das macht der Vaal Orb.")
    if item["rarity"] != "rare":
        return owner.text("Braucht ein seltenes Item.", "Needs a rare item.", "Braucht ein rare Item.")
    if kind == "sacrifice":
        return owner.text("Braucht eine verderbte Verzauberung, die noch stärker werden kann.",
                          "Needs a corruption enchantment that can still get stronger.",
                          "Braucht ein Corruption Enchantment, das noch stärker werden kann.")
    return ""


def risk(owner, action):
    """The chip before the click, None where the window's own rules say it."""
    rule, kind = action.rule, action.step
    if kind == "vaal" or rule.get("sanctify") or rule.get("all"):
        words = "Danach nicht mehr craftbar", "No more crafting afterwards"
    elif kind == "architect":
        words = "Kann das Item zerstören", "May destroy the item"
    elif kind == "sacrifice":
        words = "Ein Mod geht verloren", "Loses a modifier"
    elif kind == "siphoner":
        words = "Ein Mod wird schwächer", "Weakens a modifier"
    elif kind == "infuser" and any(name == "corrupt" for name, *_ in action.odds):
        words = "Kann das Item verderben", "May corrupt the item", "Item kann Corrupted werden"
    elif kind == "flux":
        return {"text": owner.text("Ändert einen Widerstand", "Changes a resistance", "Ändert eine Resistance")}
    elif kind == "mirror":
        return {"text": owner.text("Kopie nicht mehr craftbar", "The copy cannot be crafted")}
    else:
        return None
    return {"text": owner.text(*words), "tone": "bad"}


def estimate_chip(owner, action):
    """A quiet word that the numbers are none of GGG's."""
    if not action.estimate:
        return None
    title, source = owner.text("Schätzung", "Estimate"), f" ({action.source})" if action.source else ""
    return {"text": title, "tone": "dim", "tip": (title, owner.text(
        f"GGG nennt dazu keine Zahlen. Diese hier sind eine Schätzung der Community{source}.",
        f"GGG gives no numbers for this. These are an estimate of the community{source}."))}


def usual_chip(owner):
    """Beside the modifiers of the Abyss a bone can bring: what else its three offers hold."""
    title = owner.text("und normale Mods", "and base modifiers")
    return {"text": title, "tone": "dim", "tip": (title, owner.text(
        "Du bekommst drei Mods zur Wahl. Auch normale Mods der Base sind dabei. Wie oft ein Abgrund-Mod kommt, ist nicht "
        "bekannt.",
        "You get three modifiers to choose from. The usual ones of the base are among them. How often one of the Abyss "
        "comes is not known.",
        "Du bekommst drei Mods zur Wahl. Auch normale Mods der Base sind dabei. Wie oft ein Abyss-Mod kommt, ist nicht "
        "bekannt."))}


def level_chip(owner, action):
    """Of a bone that brings none of the Abyss to this item: from which item level on one does."""
    level = crafting.abyss_level(owner.item, owner.db, action)
    if not level:
        return None
    title = owner.text(f"Abgrund-Mods ab Gegenstandsstufe {level}", f"Abyss modifiers from item level {level}",
                       f"Abyss-Mods ab Itemlevel {level}")
    return {"text": title, "tone": "dim", "tip": (title, owner.text(
        "Auf diesem Item bringt der Knochen nur normale Mods.", "On this item the bone brings base modifiers only."))}


def enchantments_chip(owner, action):
    """Which enchantments a corruption may bring; the client has no weights for them."""
    if not any(name == "enchant" for name, *_ in action.odds):
        return None
    mods = owner.db.corruption["mods"]
    lines = sorted({owner.short_line(" / ".join(mods[ident]["lines"])) for ident in engine.enchant_pool(owner.item, owner.db)},
                   key=str.casefold)
    count = len(lines)
    title = (owner.text("1 mögliche Verzauberung", "1 possible enchantment", "1 mögliches Enchantment") if count == 1 else
             owner.text(f"{count} mögliche Verzauberungen", f"{count} possible enchantments",
                        f"{count} mögliche Enchantments"))
    if count > 18:
        lines = [*lines[:17], owner.text(f"und {count - 17} weitere", f"and {count - 17} more")]
    return {"text": title, "tip": (title, "\n".join(lines))}


def outlook(owner, action):
    """[Block] of what the craft can do, for the crafts poe2_crafting_path.outcomes does not count."""
    item, db = owner.item, owner.db

    def lose(indexes):
        rows = [item["mods"][index] for index in indexes]
        return tuple((" / ".join(engine.row_lines(row, db)), "", owner.mod_text(row)[0], 1 / len(rows), True) for row in rows)

    this = owner.text("Das passiert", "This happens")
    if action.odds:
        rows = tuple((*OUTCOMES[name][:2], owner.text(*OUTCOMES[name][2]), share / 100, name in HARMFUL)
                     for name, _text, share in action.odds)
        return [Block(owner.text("Was passieren kann", "What may happen") if len(rows) > 1 else this, rows)]
    if action.step == "sacrifice":
        slots = []
        for row, lines in zip(item["enchants"], engine.enchant_lines(item, db)):
            if better := (db.corruption["mods"].get(row["tier"]) or {}).get("upgrade"):
                line = " / ".join(db.corruption["mods"][better]["lines"])
                slots.append((f"{owner.short_line(' / '.join(lines))} → {owner.short_line(line)}", line))
        title = (owner.text("Das wird stärker", "This gets stronger") if len(slots) == 1 else
                 owner.text("Eine davon wird stärker", "One of these gets stronger", "Eins davon wird stärker"))
        return [Block(title, slots=tuple(slots)), Block(owner.text("Was gehen kann", "What may go"), lose(action.removals))]
    if action.step == "siphoner":
        return [Block(owner.text("Was schwächer werden kann", "What may get weaker"), lose(action.removals))]
    if action.step == "flux":
        slots = []
        for index, _group, tier, _guess in engine.flux_targets(item, db, db.currencies[action.name]["craft"]):
            line = " / ".join(tier["lines"])
            slots.append((f"{owner.mod_text(item['mods'][index])[0]} → {owner.short_line(line)}", line))
        return [Block(this if len(slots) == 1 else owner.text("Einer davon, zufällig", "One of these, at random"),
                      slots=tuple(slots))]
    return []


# What a craft did or would do -----------------------------------------------------------------------------------------

def changes(owner, before, after):
    """[chip]: the new modifiers in green, the lost ones in red, values that moved in one chip with their numbers. What
    became of the item itself stands on its card (state_chips)."""
    same = lambda row: (row["group"], row["tier"], row.get("t"), row["kind"], bool(row.get("pendingReveal")))
    left, gained, moved = list(before["mods"]), [], []
    for row in after["mods"]:
        place = next((index for index, each in enumerate(left) if same(each) == same(row)), None)
        if place is None:
            gained.append(row)
            continue
        old = left.pop(place)
        if (old["rolls"], old.get("values")) != (row["rolls"], row.get("values")):
            moved.append((owner.mod_text(old)[0], owner.mod_text(row)[0]))
    good, bad = [owner.mod_text(row)[0] for row in gained], [owner.mod_text(row)[0] for row in left]
    was, now = ([owner.short_line(" / ".join(each)) for each in engine.enchant_lines(item, owner.db)]
                for item in (before, after))
    good += [text for text in now if text not in was]
    bad += [text for text in was if text not in now]
    if before.get("implicit") != after.get("implicit"):
        moved += [(owner.short_line(old), owner.short_line(new)) for old, new in zip(
            engine.implicit_lines(before, owner.db), engine.implicit_lines(after, owner.db)) if old != new]
    if engine.socket_count(after, owner.db) > engine.socket_count(before, owner.db):
        good.append(owner.text("Fassung", "Socket", "Socket"))
    for old, new in zip(engine.augments(before, owner.db), engine.augments(after, owner.db)):
        if old != new:
            good += [augment_name(owner, new)] if new else []
            bad += [augment_name(owner, old)] if old else []
    chips = [{"text": f"{texts.count(text)} × {text}" if texts.count(text) > 1 else text, "tone": tone, "sign": sign}
             for texts, tone, sign in ((good, "good", "plus"), (bad, "bad", "close")) for text in dict.fromkeys(texts)]
    for old, new in ((before.get("quality") or 0, after.get("quality") or 0),
                     (engine.catalyst_quality(before), engine.catalyst_quality(after))):
        if old != new:
            chips.append({"text": owner.text(f"Qualität {old} → {new} %", f"Quality {old} → {new} %"),
                          "tone": "good" if new > old else "bad"})
    if moved:
        title = owner.text("Ein neuer Wert", "One new value") if len(moved) == 1 else owner.text(
            f"{len(moved)} neue Werte", f"{len(moved)} new values")
        chips.append({"text": title, "sign": "again", "tip": (title, "\n".join(f"{old} → {new}" for old, new in moved))})
    fresh = [name for name in states(after) if name not in states(before)]
    if fresh and not chips and not set(fresh) & {"destroyed", "mirrored"}:
        chips.append({"text": owner.text("Keine Änderung", "No change")})
    return chips


def preview(owner, action):
    """[chip] of what the material will do to an item under Hinekora's Lock, None without a preview."""
    after = engine.foresee(owner.item, owner.db, action)
    if after is None:
        return None
    chips = changes(owner, owner.item, after) + (state_chips(owner, after) if after.get("state") else [])
    return chips or [{"text": owner.text("Keine Änderung", "No change")}]


# What an Omen of Whittling takes ---------------------------------------------------------------------------------------

WHITTLING = "Omen of Whittling"


def whittle_tips(owner, found, name):
    """{place: (title, text, card)} for the modifiers a Chaos Orb with an Omen of Whittling would replace
    (engine.whittled, or None); `name(place)` is a modifier as its row shows it, "" for a hidden one. The card
    ({"omens": blocks, "foot": lines}, draw_omens) says it with the pictures of the materials, the text in words alone:
    the modifier that goes, and the one that goes instead with the omen of the other side (Fabi, 27.12.2026)."""
    if found is None:
        return {}
    hidden = owner.text("Unenthüllter Mod", "Unrevealed modifier")
    of = {"prefix": owner.text("Präfix", "Prefix", "Prefix"), "suffix": "Suffix"}
    side_of = {place: side for side, (places, _level) in found.sides.items() for place in places}

    def block(names, title, lead, places, level):
        return {"names": names, "title": title, "lead": lead,
                "mods": tuple((f"{of[side_of[place]]} · {owner.text('Mod-Level', 'modifier level')} {level}",
                               name(place) or hidden) for place in places)}

    count = len(found.taken)
    first = block((WHITTLING, "Chaos Orb"), f"{owner.material_name(WHITTLING)} + {owner.material_name('Chaos Orb')}",
                  owner.text("Dieser Mod wird entfernt:", "This modifier is removed:") if count == 1 else
                  owner.text(f"Einer dieser {count} Mods wird entfernt:", f"One of these {count} modifiers is removed:"),
                  found.taken, found.level)
    tips = {}
    for place in found.taken:
        blocks, shown = [first], set(found.taken)
        other = "suffix" if side_of[place] == "prefix" else "prefix"
        if other in found.sides:
            places, level = found.sides[other]
            omen, more = engine.ERASURE[other], len(places)
            blocks.append(block(
                (WHITTLING, omen, "Chaos Orb"),
                owner.text(f"Zusammen mit dem {owner.material_name(omen)}", f"Together with {owner.material_name(omen)}"),
                owner.text("Dann wird dieser Mod entfernt:", "Then this modifier is removed:") if more == 1 else
                owner.text(f"Dann wird einer dieser {more} Mods entfernt:",
                           f"Then one of these {more} modifiers is removed:"), places, level))
            shown |= set(places)
        foot = []
        if any(not name(each) for each in shown):
            foot.append(owner.text("Ein unenthüllter Mod zählt als Mod-Level 1.",
                                   "An unrevealed modifier counts as modifier level 1."))
        else:
            foot.append(owner.text("Es zählt das Mod-Level, nicht das Tier.",
                                   "The modifier level counts, not the tier."))
        if found.fractured:
            foot.append(owner.text("Brüchige Mods bleiben immer.", "Fractured modifiers always stay.",
                                   "Fractured Mods bleiben immer."))
        text = "\n".join([line for number, each in enumerate(blocks) for line in (
            *((each["title"],) if number else ()), each["lead"], *(f"{fact}: {mod}" for fact, mod in each["mods"]))]
            + foot)
        tips[place] = first["title"], text, {"omens": tuple(blocks), "foot": tuple(foot)}
    return tips


def draw_omens(sheet, width, card):
    """The card of whittle_tips on a sheet: for each way the pictures of its materials, their names, and the modifier
    that goes on a tile; returns the bottom."""
    px, colors, y = sheet.px, sheet.owner.palette, 0
    disc, fill = px(30), mix_color(sheet.ground, colors.text, .16)
    for number, block in enumerate(card["omens"]):
        if number:
            y += px(12)
        left = 0
        for name in block["names"]:
            sheet.paint.disc(left + disc / 2, y + disc / 2, disc, fill)
            art = money_art(name)
            sheet.paint.image(build_icon(sheet, art, disc, zoom=1.25) if art else None, left + disc / 2, y + disc / 2)
            left += disc + px(4)
        left += px(6)
        # Beside the pictures, one line in their middle.
        lines = len(wrap_lines(sheet, sheet.font(11, "bold"), block["title"], width - left))
        top = y + max(0, (disc - lines * round(linespace(sheet, sheet.font(11, "bold")) * 1.1)) / 2)
        y = max(y + disc, sheet.words(left, top, block["title"], 11, "bold", width=width - left)) + px(6)
        y = sheet.words(0, y, block["lead"], 10, fill=colors.muted, width=width) + px(5)
        for index, (fact, mod) in enumerate(block["mods"]):
            tag, pad = f"omen{number}-{index}", px(11)
            bottom = sheet.words(pad, y + px(7), fact, 10, fill=colors.muted, width=width - 2 * pad, tags=(tag,))
            bottom = sheet.words(pad, bottom, mod, 11, "bold", width=width - 2 * pad, tags=(tag,)) + px(8)
            sheet.paint.box(0, y, width, bottom, px(10), mix_color(sheet.ground, colors.text, .07), tags=(f"{tag}-tile",))
            sheet.tag_raise(tag)
            y = bottom + px(5)
    y += px(5)
    for line in card["foot"]:
        y = sheet.words(0, y, line, 10, fill=colors.muted, width=width)
    return y


# On the item ----------------------------------------------------------------------------------------------------------

def augment_name(owner, name):
    if owner.language != "de":
        return name
    return (_items().get(name) or {}).get("de") or (owner.db.currencies.get(name) or {}).get("de") or name


def augment_words(owner, name, effects):
    """What the augment does on the item, and that the workbench does not follow it where it changes the crafting."""
    words = [owner.line(line) for line in effects]
    if name in owner.db.augments.get("textOnly", ()):
        words.append(owner.text("Die Werkbank rechnet diese Wirkung noch nicht mit.",
                                "The workbench does not count this effect yet."))
    return "\n".join(words)


def orb_words(owner):
    orb = owner.material_name("Artificer's Orb")
    return owner.text(f"Die Fassung kommt von selbst dazu. Im Spiel brauchst du dafür: {orb}.",
                      f"The socket comes with it. In the game you need this for it: {orb}.",
                      f"Der Socket kommt von selbst dazu. Im Spiel brauchst du dafür: {orb}.")


def draw_sockets(sheet, left, middle):
    """The item's sockets as round places beside its picture, two in a column; a click fills one. Those an Artificer's
    Orb can still add stand there as well (Fabi, 24.12.2026: "wo sind eigentlich die ganzen Runen jetzt hin?")."""
    owner, px, item, db = sheet.owner, sheet.px, sheet.owner.item, sheet.owner.db
    held = engine.augments(item, db)
    there = len(held)
    if any(kind_of(owner, action.name) == "sockets" and not action.disabled for action in owner.actions()):
        held += [""] * (db.bases[item["base"]]["sockets"] - there)
    if not held:
        return
    lines = engine.augment_lines(item, db)
    size, gap, open_ = px(42), px(8), len(held) > there or bool(engine.augment_choices(item, db))
    fill, top = mix_color(sheet.ground, owner.palette.text, .07), middle - (min(len(held), 2) - 1) * (size + gap) / 2
    for index, name in enumerate(held):
        ident, x, middle = f"socket{index}", left + index // 2 * (size + gap) + size / 2, top + index % 2 * (size + gap)
        bound = name in db.augments.get("bound", ())
        sheet.paint.disc(x, middle, size, fill, tags=(ident,))
        if name:
            sheet.material(name, x, middle, size * .82, tags=(ident,))
            words = augment_words(owner, name, lines[index] if index < len(lines) else ())
            if bound:
                words += "\n" + owner.text("Lässt sich nicht ersetzen.", "Cannot be replaced.")
            sheet.tips[ident] = (augment_name(owner, name), words)
        else:
            sheet.paint.image(sign_icon(sheet, "plus" if open_ else "mod_ring", px(16), owner.palette.muted), x, middle,
                              tags=(ident,))
            words = owner.text("Klick, um eine Rune oder einen Seelenkern einzusetzen.",
                               "Click to put a rune or a soul core in.",
                               "Klick, um eine Rune oder einen Soul Core einzusetzen.") if open_ else ""
            if index >= there:
                words += "\n" + orb_words(owner)
            sheet.tips[ident] = (owner.text("Freie Fassung", "Free socket", "Freier Socket"), words)
        if open_ and not bound:
            sheet.click(ident, lambda index=index: owner.pick_augment(index))


def lasting_rows(sheet, width, y):
    """The corruption enchantments and the implicit values the item has, above its modifiers as in the game."""
    owner, px, item = sheet.owner, sheet.px, sheet.owner.item
    enchants = [" / ".join(lines) for lines in engine.enchant_lines(item, owner.db)]
    implicit = [line for line in engine.implicit_lines(item, owner.db)
                if not engine.SKILL_LINE.match(line)] if item.get("implicit") else []
    for title, lines, ink in (
            (owner.text("Verderbte Verzauberung", "Corruption enchantment", "Corruption Enchantment"), enchants, RED),
            (owner.text("Implizit", "Implicit", "Implicit"), implicit, None)):
        if not lines:
            continue
        y = sheet.words(px(2), y, title, 10, "bold", fill=owner.palette.muted) + px(4)
        for line in lines:
            y = sheet.slot(0, width, y, owner.short_line(line), line=line, ink=ink, tip=(owner.line(line), title)) + px(8)
        y += px(4)
    return y
