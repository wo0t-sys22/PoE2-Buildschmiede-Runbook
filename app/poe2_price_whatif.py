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

from poe2_item_actions import (ADVANCED_HEADER, DEFENCE_LINES, FIXED_VALUE, GAME_TAG, _header_traits, _market_modifier,
                               market_affix_side, market_trade_bounds, trade_stat_name)
from poe2_price_verdict import DEFENCE_LABELS, _defence_parts, _defence_value, _explicit_section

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
    the affix whose place it takes, None for the end of the modifiers."""
    side: str
    kind: str
    tier: object
    lines: tuple
    at: object = None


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
    """The trade stats the inserted modifiers bring."""
    return {line_stat(line, category) for insert in inserted for line in insert.lines} - {None}


def _defence_line(item, key, line):
    """(increased?, value) of a modifier line that gives the defence `key`, None for any other line."""
    row = _market_modifier("explicit", line, item.category)
    name = trade_stat_name(row.id) if row else ""
    if not row or not DEFENCE_LINES[key].fullmatch(name or ""):
        return None
    value = market_trade_bounds(row, 0)[0]
    return None if value is None else (name.startswith("#%"), Decimal(str(value)))


def defences_after(item, removed=(), added=()):
    """{filter: value} of the defences the item shows once `removed` lines are gone and `added` ones are there,
    quality multiplying on its own as in poe2_price_verdict.defence_after; only the defences that change."""
    changed = {}
    quality = 1 + Decimal(item.quality or 0) / 100
    for key in DEFENCE_LABELS:
        total = _defence_value(item, key)
        if total is None:
            continue
        flat, increased = _defence_parts(item, key)
        more_flat = more_increased = Decimal(0)
        touched = False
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
        after = (base + more_flat) * (1 + (increased + more_increased) / 100) * quality
        changed[key] = max(0, int(after.quantize(Decimal(1), ROUND_HALF_UP)))
    return changed


def _header(insert, german, advanced):
    if not advanced:
        return []
    side = insert.side if insert.side in ("Prefix", "Suffix") else "Suffix"
    if german:
        kind = ("Präfix-Modifikator" if side == "Prefix" else "Suffix-Modifikator")
        kind = {"desecrated": "Entweihter ", "crafted": "Hergestellter "}.get(insert.kind, "") + kind
        tier = f' (Level: {insert.tier})' if insert.tier else ""
    else:
        kind = {"desecrated": "Desecrated ", "crafted": "Crafted "}.get(insert.kind, "") + f"{side} Modifier"
        tier = f' (Tier: {insert.tier})' if insert.tier else ""
    return [f'{{ {kind} ""{tier} }}']


def _printed(insert, advanced):
    if advanced or insert.kind not in ("desecrated", "crafted", "fractured"):
        return list(insert.lines)
    # Plain text marks the kind behind each line, as the game copies it.
    return [f"{line} ({insert.kind})" for line in insert.lines]


def changed_raw(raw, item, affixes, removed=frozenset(), inserted=()):
    """The item text without the `removed` affixes (their keys) and with the `inserted` modifiers, its defences
    worked out anew; None when the text has no place for an insert. `item` is the parsed original."""
    lines = _lines(raw)
    advanced = any(ADVANCED_HEADER.match(line.strip()) for line in lines)
    german = bool(GERMAN.search(raw))
    by_start = {affix.start: affix for affix in affixes if affix.key in removed}
    placed = {insert.at for insert in inserted if insert.at in removed}
    tail = [insert for insert in inserted if insert.at not in placed]
    end = None
    if tail:
        end = _explicit_section(lines)
        if end is None:
            return None
        while end > 0 and not lines[end - 1].strip():
            end -= 1
    out, index = [], 0
    while index <= len(lines):
        if index == end:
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
    return "\n".join(out)

