"""Was wäre wenn: the price check's hypothetical item (Fabi, 20.12.2026). Plain data, no Tk; poe2_price_whatif_ui
draws it.

Fabi's Tasalian Focus missed "+# to Level of all Minion Skills" with its desecration: what would it be worth with
it? The price check takes a modifier off the item ("Mod entfernen"), adds another ("+ Mod hinzufügen") and searches
the changed item. Like the free affix's trial (poe2_price_verdict._trial) it changes the copied item text itself and
reads it again, so the free slots, the totals (pseudo resistances, Energy Shield) and the Verdict's own search follow
the changed item. The view keeps the original text and knows from `removed` and `inserted` what differs, to mark it
and to go back.

Phase 1 knows no crafting rules: any explicit modifier of a rare or magic item can go, fractured ones included.
poe2_price_recipes builds on it what a craft could bring (Omen of Light on a focus).
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import re

from poe2_item_actions import (ADVANCED_HEADER, DAMAGE_RANGE, DEFENCE_LINES, FIXED_VALUE, GAME_TAG, NUMERIC, _header_traits,
                               _market_modifier, _market_roll_text, market_affix_side, market_trade_bounds,
                               trade_stat_name)
from poe2_price_verdict import DEFENCE_LABELS, ITEM_LEVEL, TAGGED, _defence_parts, _defence_value, _explicit_section

SEPARATOR = "--------"
TIER = re.compile(r"\((?:Tier|Stufe|Level):\s*(\d+)\)")
# What the game writes in front of a desecrated, crafted or fractured modifier's header ("Desecrated Suffix Modifier",
# "Crafted Prefix Modifier"); German by the word stem.
KINDS = (("desecrated", ("desecrat", "entweih")), ("crafted", ("crafted", "hergestellt", "gefertigt")),
         ("fractured", ("fractured", "brüchig")))
# The item's states that keep it as it is: the hypothetical item of such a one is no craft, but still a question.
GERMAN = re.compile(r"^(?:Seltenheit|Gegenstandsklasse):", re.M | re.I)


@dataclass(frozen=True)
class Affix:
    """One explicit affix of the copied item text. `key` is its place among the item's affixes, stable for one
    text; `side` "Prefix", "Suffix" or "" where the text does not say; `kind` "explicit", "desecrated", "crafted" or
    "fractured"; `lines` as printed (rolls with their ranges), without the game's tag; `start` and `count` the lines
    it takes in the text, its header included."""
    key: int
    side: str
    kind: str
    tier: object
    name: str
    lines: tuple
    start: int
    count: int


@dataclass(frozen=True)
class Insert:
    """A modifier the hypothetical item gets: `lines` as the item text prints them (its language), `at` the key of
    the affix whose place it takes, None for the end of the modifiers; `raised`: the percent a catalyst puts on top of
    the lines' values."""
    side: str
    kind: str
    tier: object
    lines: tuple
    at: object = None
    raised: int = 0


def plain_line(line):
    """A printed modifier line as the filter rows compare it: no game tag, no fixed value, single spaces."""
    return " ".join(FIXED_VALUE.sub("", GAME_TAG.sub("", line.strip())).split())


def _kind(text):
    text = text.casefold()
    return next((kind for kind, words in KINDS if any(word in text for word in words)), "explicit")


def _tag_kind(line):
    match = GAME_TAG.search(line.strip())
    tag = match["tag"].strip("()") if match else ""
    return tag if tag in ("desecrated", "crafted", "fractured") else "explicit"


def _lines(raw):
    return raw.replace("\r\n", "\n").split("\n")


def item_affixes(raw, item=None):
    """The explicit affixes of an item text, in order. Advanced text (Ctrl+Alt+C) names each affix in a header: a
    hybrid of two lines is one affix. Plain text has no headers: each line of the explicit section is one, its side
    from the affix database where `item` (the parsed item) is given."""
    if not raw:
        return ()
    lines = _lines(raw)
    found, current = [], None
    advanced = False
    for index, line in enumerate(lines):
        text = line.strip()
        if header := ADVANCED_HEADER.match(text):
            advanced = True
            side, group, _ = _header_traits(header["kind"])
            current = None
            if group == "explicit" and side:
                tier = TIER.search(text)
                current = {"side": side, "kind": _kind(header["kind"]), "tier": int(tier[1]) if tier else None,
                           "name": (header["name"] or "").strip(), "lines": [], "start": index, "count": 1}
                found.append(current)
            continue
        if not text or text.startswith(("--", "{")):
            current = None
            continue
        if current is not None:
            current["lines"].append(plain_line(text))
            current["count"] += 1
            if current["kind"] == "explicit" and (kind := _tag_kind(text)) != "explicit":
                current["kind"] = kind
    if advanced:
        return tuple(Affix(key, row["side"], row["kind"], row["tier"], row["name"], tuple(row["lines"]),
                           row["start"], row["count"]) for key, row in enumerate(row for row in found if row["lines"]))
    start, end = _explicit_span(lines)
    if start is None:
        return ()
    affixes = []
    for index in range(start, end):
        text = lines[index].strip()
        if not text:
            continue
        plain = plain_line(text)
        side = market_affix_side(item, plain) if item is not None else ""
        affixes.append(Affix(len(affixes), side, _tag_kind(text), None, "", (plain,), index, 1))
    return tuple(affixes)


def _explicit_span(lines):
    """(first, end) lines of the plain text's explicit section, (None, None) without one."""
    end = _explicit_section(lines)
    if end is None:
        return None, None
    start = max((index for index in range(end) if lines[index].strip().startswith(SEPARATOR)), default=-1) + 1
    return start, end


def row_stats(ident):
    """The trade stats of a filter row, without their group: a desecrated or fractured line searches the same stat."""
    return {part.partition(".")[2] for part in ident.split("|")}


@lru_cache(maxsize=1024)
def _line_row(line, category):
    """(trade stat, whether the line lowers it) of a printed modifier line, (None, False) if GGG does not search it."""
    row = _market_modifier("explicit", line, category)
    return (row.id.partition(".")[2], row.inverted) if row else (None, False)


def line_stat(line, category):
    """The trade stat of a printed modifier line (German or English), None for a line GGG does not search."""
    return _line_row(line, category)[0]


def row_affixes(affixes, row, inserted=(), category=""):
    """(affix keys, insert indexes) behind a filter row: the affixes whose lines search its stat. A total of several
    affixes (110% increased Energy Shield from two) names each; a line of a hybrid names its whole affix. By stat,
    not by text: a German item's rows read in English where the catalogue translates them. Beside "23% increased
    Attack Speed" an affix with "15% reduced" is no part of its row."""
    stats = row_stats(row.id)

    def signs(lines):
        return {lowered for stat, lowered in (_line_row(line, category) for line in lines) if stat in stats}

    keys = {affix.key: found for affix in affixes if (found := signs(affix.lines))}
    inserts = {index: found for index, insert in enumerate(inserted) if (found := signs(insert.lines))}
    if any(row.inverted in found for found in (*keys.values(), *inserts.values())):
        keys, inserts = ({key: found for key, found in side.items() if row.inverted in found}
                         for side in (keys, inserts))
    return tuple(keys), tuple(inserts)


def inserted_stats(inserted, category):
    """The trade stats the inserted modifiers bring; a sentence broken over two lines counts as one."""
    return {line_stat(line, category) for insert in inserted for line in (*insert.lines, "\n".join(insert.lines))} - {None}


def _defence_line(item, key, line):
    """(increased?, value) of a modifier line that gives the defence `key`, None for any other line."""
    row = _market_modifier("explicit", line, item.category)
    name = trade_stat_name(row.id) if row else ""
    if not row or not DEFENCE_LINES[key].fullmatch(name or ""):
        return None
    value = market_trade_bounds(row, 0)[0]
    return None if value is None else (name.startswith("#%"), Decimal(str(value)))


def defences_after(item, removed=(), added=(), quality=None):
    """{filter: value} of the defences the item shows once `removed` lines are gone and `added` ones are there,
    quality multiplying on its own as in poe2_price_verdict.defence_after; only the defences that change. `quality`:
    the percent it has then, None for its own."""
    changed = {}
    after_quality = 1 + Decimal(item.quality or 0 if quality is None else quality) / 100
    quality = 1 + Decimal(item.quality or 0) / 100
    for key in DEFENCE_LABELS:
        total = _defence_value(item, key)
        if total is None:
            continue
        flat, increased = _defence_parts(item, key)
        more_flat = more_increased = Decimal(0)
        touched = quality != after_quality
        for sign, lines in ((-1, removed), (1, added)):
            for line in lines:
                if (part := _defence_line(item, key, line)) is None:
                    continue
                touched = True
                if part[0]:
                    more_increased += sign * part[1]
                else:
                    more_flat += sign * part[1]
        if not touched:
            continue
        base = total / ((1 + increased / 100) * quality)
        after = (base + more_flat) * (1 + (increased + more_increased) / 100) * after_quality
        changed[key] = max(0, int(after.quantize(Decimal(1), ROUND_HALF_UP)))
    return changed


# What a weapon (a sceptre's Spirit, a shield's block) shows besides its damage: the property's names in the item text,
# the stat that adds to it, the one that increases it, its decimals; the reload time gets shorter.
VALUES = ((("Critical Hit Chance", "Kritische Trefferchance"), "#% to Critical Hit Chance",
           "#% increased Critical Hit Chance", 2),
          (("Attacks per Second", "Angriffe pro Sekunde"), None, "#% increased Attack Speed (Local)", 2),
          (("Reload Time", "Nachladezeit"), None, "#% increased Reload speed", 2),
          (("Spirit", "Wille"), "# to Spirit", "#% increased Spirit", 0),
          (("Block Chance", "Block chance", "Blockchance"), None, "#% increased Block chance", 0))
DAMAGE = {"physical": ("Physical Damage", "Physischer Schaden"), "chaos": ("Chaos Damage", "Chaosschaden")}
ELEMENTAL = ("Elemental Damage", "Elementarschaden")
# The game names a single element's damage after it: "Lightning Damage: 1-53 (lightning)".
ELEMENTS = {"fire": ("feuer", "Fire Damage", "Feuerschaden"), "cold": ("kälte", "Cold Damage", "Kälteschaden"),
            "lightning": ("blitz", "Lightning Damage", "Blitzschaden")}
ADDED_DAMAGE = re.compile(r"Adds # to # (Physical|Fire|Cold|Lightning|Chaos) Damage", re.I)


@lru_cache(maxsize=1024)
def _local_line(group, line, category):
    """(stat as GGG's Trade names it, (values)) of a modifier line, whatever its language; ("", ()) if none is known."""
    row = _market_modifier(group, line, category)
    if row is None:
        return "", ()
    name = trade_stat_name(row.id) or ""
    if ADDED_DAMAGE.fullmatch(name):
        values = tuple(Decimal(number) for number in NUMERIC.findall(_market_roll_text(row.text)))
        return name, values if len(values) == 2 else ()
    value = market_trade_bounds(row, 0)[0]
    return name, () if value is None else (Decimal(str(value)),)


def _local_totals(rows, category):
    """{stat: [values summed]} of (group, line) rows; added damage by its kind: {"fire": [low, high]}."""
    totals = {}
    for group, line in rows:
        name, values = _local_line(group, line, category)
        if not values:
            continue
        if match := ADDED_DAMAGE.fullmatch(name):
            name = match[1].casefold()
        kept = totals.setdefault(name, [Decimal(0)] * len(values))
        totals[name] = [each + more for each, more in zip(kept, values)]
    return totals


def _whole(value):
    return max(0, int(value.quantize(Decimal(1), ROUND_HALF_UP)))


def values_after(lines, item, removed=(), added=(), quality=None):
    """The item text's `lines` with the damage, critical hit chance, speed, Spirit and block chance of a changed item,
    worked out from what it shows and its own local modifiers, as defences_after does for armour."""
    if not item.category.startswith(("weapon.", "armour.")) or item.market_modifiers is None:
        return lines
    before = _local_totals(item.market_modifiers, item.category)
    after = {name: list(values) for name, values in before.items()}
    for sign, changed in ((-1, removed), (1, added)):
        for name, values in _local_totals([("explicit", line) for line in changed], item.category).items():
            after[name] = [each + sign * more for each, more in zip(after.get(name, [Decimal(0)] * len(values)), values)]
    now = Decimal(item.quality or 0)
    then = now if quality is None else Decimal(quality)

    def total(totals, name):
        return totals[name][0] if totals.get(name) else Decimal(0)

    def factor(totals, name):
        return 1 + total(totals, name) / 100

    def damage(kind, low, high, scale=Decimal(1), new_scale=Decimal(1)):
        """The pair of a kind of damage once the base's own, a whole number, has the new modifiers."""
        pairs = []
        for index, shown in enumerate((low, high)):
            own = (shown / scale - before.get(kind, (Decimal(0),) * 2)[index]).quantize(Decimal(1), ROUND_HALF_UP)
            pairs.append(_whole((max(Decimal(0), own) + after.get(kind, (Decimal(0),) * 2)[index]) * new_scale))
        return tuple(pairs)

    def pairs_of(value):
        return [tuple(Decimal(re.sub(r"[,.]", "", number)) for number in match.groups())
                for part in re.split(r",\s+", value) if (match := DAMAGE_RANGE.search(part))]

    out = list(lines)
    german = any(GERMAN.match(line.strip()) for line in lines[:2])
    level = next((index for index, line in enumerate(out) if ITEM_LEVEL.match(line.strip())), len(out))
    shown = {}  # property: its place in the text
    for index, line in enumerate(out[:level]):
        label, separator, _ = line.strip().partition(": ")
        if separator:
            shown.setdefault(label, index)

    def place(labels):
        return next((shown[label] for label in labels if label in shown), None)

    def value_of(index):
        return out[index].strip().partition(": ")[2]

    new = {}  # {place in the text: line, None for one that goes}; the lines without a place yet
    fresh = []
    physical = "#% increased Physical Damage"
    scale = factor(before, physical) * (1 + now / 100)
    new_scale = factor(after, physical) * (1 + then / 100)
    for kind, labels in DAMAGE.items():
        scales = (scale, new_scale) if kind == "physical" else (Decimal(1), Decimal(1))
        index = place(labels)
        if before.get(kind) == after.get(kind) and scales[0] == scales[1]:
            continue
        pairs = pairs_of(value_of(index)) if index is not None else [(Decimal(0), Decimal(0))]
        if not pairs:
            continue
        low, high = damage(kind, *pairs[0], *scales)
        text = f"{out[index].strip().partition(': ')[0] if index is not None else labels[german]}: {low}-{high} (augmented)"
        if index is not None:
            new[index] = text if high else None
        elif high and item.category.startswith("weapon."):
            fresh.append(text)
    if any(before.get(kind) != after.get(kind) for kind in ELEMENTS) and item.category.startswith("weapon."):
        places = [index for label, index in shown.items()
                  if label in ELEMENTAL or any(label in names[1:] for names in ELEMENTS.values())]
        found = {}
        for index in places:
            label, _, value = out[index].strip().partition(": ")
            for part in re.split(r",\s+", value):
                kind = next((kind for kind, names in ELEMENTS.items()
                             if kind in part.casefold() or names[0] in part.casefold() or label in names[1:]), None)
                if kind and (pairs := pairs_of(part)):
                    found[kind] = pairs[0]
        parts = {kind: pair for kind in ELEMENTS
                 if (pair := damage(kind, *found.get(kind, (Decimal(0), Decimal(0)))))[1]}
        label = ELEMENTS[next(iter(parts))][1 + german] if len(parts) == 1 else ELEMENTAL[german]
        text = f"{label}: " + ", ".join(f"{low}-{high} ({kind})" for kind, (low, high) in parts.items())
        new.update(dict.fromkeys(places))
        if parts and places:
            new[min(places)] = text
        elif parts:
            fresh.append(text)
    for labels, flat, increased, places in VALUES:
        index = place(labels)
        if index is None or all(total(before, name) == total(after, name) for name in (flat, increased)):
            continue
        number = re.search(r"\d+(?:[.,]\d+)?", value_of(index))
        if number is None:
            continue
        own, comma = Decimal(number[0].replace(",", ".")), "," in number[0]
        if labels[0] == "Reload Time":
            value = own * factor(before, increased) / factor(after, increased)
        else:
            own = own / factor(before, increased) - total(before, flat)
            value = (own + total(after, flat)) * factor(after, increased)
        value = f"{max(Decimal(0), value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"
        text = out[index]
        at = text.index(number[0], text.index(": "))
        new[index] = text[:at] + (value.replace(".", ",") if comma else value) + text[at + len(number[0]):]
    # A kind of damage the item did not have stands before its critical hit chance.
    before_line = place(VALUES[0][0]) if place(VALUES[0][0]) is not None else place(VALUES[1][0])
    result = []
    for index, line in enumerate(out):
        if index == before_line:
            result.extend(fresh)
        if (text := new.get(index, line)) is not None:
            result.append(text)
    return result


def _header(insert, german, advanced):
    if not advanced:
        return []
    side = insert.side if insert.side in ("Prefix", "Suffix") else "Suffix"
    if german:
        kind = ("Präfix-Modifikator" if side == "Prefix" else "Suffix-Modifikator")
        # As the client writes them: "{ Entweiht Suffix-Modifikator … }".
        kind = {"desecrated": "Entweiht ", "crafted": "Angefertigt ", "fractured": "Brüchig "}.get(insert.kind, "") + kind
        tier = f' (Level: {insert.tier})' if insert.tier else ""
    else:
        kind = {"desecrated": "Desecrated ", "crafted": "Crafted ", "fractured": "Fractured "}.get(
            insert.kind, "") + f"{side} Modifier"
        tier = f' (Tier: {insert.tier})' if insert.tier else ""
    raised = f" — {insert.raised}% {'erhöht' if german else 'Increased'}" if insert.raised else ""
    return [f'{{ {kind} ""{tier}{raised} }}']


def _printed(insert, advanced):
    if advanced or insert.kind not in ("desecrated", "crafted", "fractured"):
        return list(insert.lines)
    # Plain text marks the kind behind each line, as the game copies it.
    return [f"{line} ({insert.kind})" for line in insert.lines]


def modifiers_end(lines, affixes):
    """The line after the item's explicit modifiers; for an item without any the place of the first: after its item
    level and what the base, the sockets and an enchantment give. None without an item level."""
    if affixes:
        # By the affixes, not by the section: a modifier like "Grants Skill: Unleash" reads as a property there.
        return max(affix.start + affix.count for affix in affixes)
    end = next((index for index, line in enumerate(lines) if ITEM_LEVEL.match(line.strip())), None)
    if end is None:
        return None
    end += 1
    while end < len(lines):
        section = end + 1
        while section < len(lines) and not lines[section].strip().startswith(SEPARATOR):
            section += 1
        body = [line.strip() for line in lines[end + 1:section] if line.strip()]
        header = ADVANCED_HEADER.match(body[0]) if body else None
        if (not lines[end].strip().startswith(SEPARATOR) or not body
                or not (header and _header_traits(header["kind"])[1] != "explicit"
                        or all(TAGGED.search(line) or line.startswith(("Grants Skill:", "Gewährt Fertigkeit:"))
                               for line in body))):
            break
        end = section
    return end


def changed_raw(raw, item, affixes, removed=frozenset(), inserted=()):
    """The item text without the `removed` affixes (their keys) and with the `inserted` modifiers, its defences and
    damage worked out anew; None when the text has no place for an insert. `item` is the parsed original."""
    lines = _lines(raw)
    advanced = any(ADVANCED_HEADER.match(line.strip()) for line in lines)
    german = bool(GERMAN.search(raw))
    by_start = {affix.start: affix for affix in affixes if affix.key in removed}
    placed = {insert.at for insert in inserted if insert.at in removed}
    tail = [insert for insert in inserted if insert.at not in placed]
    end = None
    if tail:
        end = modifiers_end(lines, affixes)
        if end is None:
            return None
        while end > 0 and not lines[end - 1].strip():
            end -= 1
    out, index = [], 0
    while index <= len(lines):
        if index == end:
            if not affixes:
                out.append(SEPARATOR)
            for insert in tail:
                out.extend(_header(insert, german, advanced) + _printed(insert, advanced))
        if index == len(lines):
            break
        affix = by_start.get(index)
        if affix is None:
            out.append(lines[index])
            index += 1
            continue
        for insert in inserted:
            if insert.at == affix.key:
                out.extend(_header(insert, german, advanced) + _printed(insert, advanced))
        index += affix.count
    gone = [line for affix in affixes if affix.key in removed for line in affix.lines]
    new = [line for insert in inserted for line in insert.lines]
    for key, value in defences_after(item, gone, new).items():
        english, german_label = DEFENCE_LABELS[key]
        pattern = re.compile(rf"^(\s*(?:{re.escape(english)}|{re.escape(german_label)}):\s*)\d[\d.,]*")
        out = [pattern.sub(lambda match: f"{match[1]}{value}", text) for text in out]
    return "\n".join(values_after(out, item, gone, new))

