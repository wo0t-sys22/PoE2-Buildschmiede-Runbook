"""The item on the crafting workbench back in the price check (Fabi, 28.12.2026: "hmm was wäre da Amulett wert mit +
Spell Level -> Werkbank -> hinzufügen -> zurückkommen und erneut Preischecken"). Plain data, no Tk.

An item that came to the workbench as copied text keeps that text ("source", poe2_crafting_window.take_item). It is
changed line by line, never written anew: runes, tiers, ranges and what the workbench cannot read stay as they were
copied. On a second trip it still is the text from the game; "seen" is the one the item came with then, changed. What the price check shows as its what-if are the modifiers exchanged; everything else that changed (rarity,
new values, quality, sockets, a corruption) is in the text it starts from. An item built on the workbench is written
whole (poe2_crafting_export.item_text).
"""

from dataclasses import dataclass
from functools import lru_cache
import re
from types import SimpleNamespace

import poe2_crafting_engine as engine
from poe2_crafting_export import NAME, item_text, modifier_lines
from poe2_crafting_import import (ADVANCED, BONDED, CATALYST_LINE, ITEM_LEVEL, RARITY, SEPARATOR, SOCKETS, STATE_LINES,
                                  TAG, TRANSFORMS, VEILED, ImportProblem, _Lines, _number, augment_effect, augment_text,
                                  read_item)

LINE = "--------"
QUALITY = re.compile(r"^(?:Quality|Qualität):", re.I)
FRACTURED_LINE = re.compile(r"^(?:Fractured Item|Brüchige[rs]? (?:Gegenstand|Item))$", re.I)
RAISED = re.compile(r"\s*[—–-]\s*\d+\s*% (?:increased|erhöht)(?=\s*\}$)", re.I)
# (German, English) as the game writes them on an item.
RARITIES = {"normal": ("Normal", "Normal"), "magic": ("Magisch", "Magic"), "rare": ("Selten", "Rare")}
KIND_WORDS = {"fractured": ("Brüchig ", "Fractured "), "desecrated": ("Entweiht ", "Desecrated "),
              "crafted": ("Angefertigt ", "Crafted ")}
VEILED_LINES = {"prefix": ("Entweihtes Präfix", "Desecrated Prefix"), "suffix": ("Entweihtes Suffix", "Desecrated Suffix")}


@dataclass(frozen=True)
class Recheck:
    """`raw`: the item's text as the price check reads it. For one that came as copied text also `source`, that text,
    and what turns it into `raw`: `base`, the text with all that is no exchange of modifiers ("" where that changed
    nothing), the keys of the affixes `removed` and the modifiers `inserted` (poe2_price_whatif)."""
    raw: str
    source: str = ""
    base: str = ""
    removed: frozenset = frozenset()
    inserted: tuple = ()

    @property
    def changed(self):
        return bool(self.source and (self.base or self.removed or self.inserted))


@lru_cache(maxsize=8)
def _read(raw, db):
    try:
        return read_item(raw, db)
    except ImportProblem:
        return None


def recheck(item, db=None):
    """The workbench's item for the price check, None for one that no longer exists."""
    db = db or engine.bench()
    whole = item_text(item, db)
    if not whole:
        return None
    raw = item.get("source") or ""
    found = _read(raw, db) if raw else None
    if found is None or found.item["base"] != item["base"]:
        return Recheck(whole)
    return _Changes(item, found, raw, db).result() or Recheck(whole)


def summed(lines):
    """Lines that say the same as one with their numbers added up: two Iron Runes show "32% increased Physical Damage"."""
    found = {}
    for line in lines:
        what, places = augment_effect(line)
        numbers = [_number(number.group()) for number in places]
        first, total = found.get((what, len(numbers)), (line, [0] * len(numbers)))
        found[what, len(numbers)] = first, [*map(sum, zip(total, numbers))]

    def write(line, total):
        for number, value in reversed([*zip(augment_effect(line)[1], total)]):
            line = f"{line[:number.start()]}{value:{'+' if number[0][0] == '+' else ''}f}{line[number.end():]}"
        return line

    return [write(*row) for row in found.values()]


def _kind(row):
    """What the game writes in front of a modifier: the kind that locks it first."""
    return next((kind for kind in ("fractured", "desecrated", "crafted") if row["kind"] == kind or row.get(kind)),
                "explicit")


class _Changes:
    """What differs between the item on the workbench and the text it came from."""

    def __init__(self, item, found, raw, db):
        from poe2_price_whatif import GERMAN, item_affixes

        self.item, self.before, self.raw, self.db = item, found.item, raw, db
        self.places = self.lines_of(found)  # the lines of the text each modifier of the copied item stands on
        self.lines = raw.replace("\r\n", "\n").split("\n")
        self.german = bool(GERMAN.search(raw))
        self.advanced = any(ADVANCED.match(line.strip()) for line in self.lines)
        self.affixes_of = item_affixes
        self.listing = self.parse(raw)
        self.brought = 0  # the quality from the workbench it had when it came here again
        self.dropped = ()  # the lines that were gone by then, each with its header
        self.joined = frozenset()  # the places of those the workbench has read as part of a new modifier since
        self.unread = ()  # the modifiers put in the first time that it could not read again
        if item.get("seen"):
            self.follow(item["seen"])
        # The lines a modifier lost and gained where it stands: the defences and the damage above follow them.
        self.gone, self.new = [], []

    @staticmethod
    def parse(text):
        """The item the price check reads from a text, None for none."""
        from poe2_build_interchange import _pob_item
        from poe2_item_actions import trade_item

        gear = _pob_item(SimpleNamespace(text=text.strip()))
        return trade_item(gear) if gear else None

    def text(self, de, en):
        return de if self.german else en

    def lines_of(self, found):
        return [tuple(range(first, first + max(1, len(engine.row_lines(row, self.db)))))
                for row, first in zip(found.item["mods"], found.places)]

    def follow(self, seen):
        """The item is here again, `seen` the text it came with: what stands in both texts word for word, header
        included, counts as the workbench has read it there. Among other lines the same line can read as another
        modifier, or as one at all, and would pass for a change (Review 28.12.2026: "+35 to maximum Life" stood on the
        item twice)."""
        from poe2_price_whatif import Insert

        found = _read(seen, self.db)
        if found is None or found.item["base"] != self.before["base"]:
            return
        now, then = self.headed(seen), self.headed(self.raw)
        self.brought = next((int(match.group(1)) for _, line in now if QUALITY.match(line)
                             and (match := re.search(r"([+-]?\d+)", line))), 0)
        taken, joined, rows, read = set(), set(), [], self.lines_of(found)
        for row, places in zip(found.item["mods"], read):
            words, count = [now[place] for place in places], len(places)
            spot = next((spot for start in range(len(then) - count + 1) if then[start:start + count] == words
                         and taken.isdisjoint(spot := tuple(range(start, start + count)))), None)
            if spot is None:
                # A line that stood between them is gone.
                spot = tuple(next((place for place, line in enumerate(then) if line == word and place not in taken), None)
                             for word in words)
            if None not in spot and len(set(spot)) == count:
                taken.update(spot)
                rows.append((row, spot))
            else:
                joined.update(place for place in spot if place is not None)
        unread = {line for place, line in enumerate(now) if not any(place in places for places in read)}
        for row, places in zip(self.before["mods"], self.places):
            left = tuple(place for place in places if place not in taken)
            if left and (left != places or any(then[place] in unread for place in left)):
                # Of a hybrid one line was taken off, the other is a modifier of its own there, or none it could read.
                rows += [(row, (place,)) for place in left if then[place] not in unread]
            elif left:
                rows.append((row, places))
        self.joined = frozenset(joined - taken - {place for places in self.places for place in places})
        self.before = {**self.before, "mods": [row for row, _ in rows]}
        self.places = [places for _, places in rows]
        self.dropped = frozenset(then) - frozenset(now)
        listing = self.parse(seen)
        self.unread = tuple(
            Insert(affix.side, affix.kind, affix.tier, tuple(TAG.sub("", line) for _, line in lines))
            for affix in (self.affixes_of(seen, listing) if listing and found.unread else ())
            if (lines := [now[place] for place in self.span(affix) if not ADVANCED.match(now[place][1])])
            and all(line in unread and line not in then for line in lines))

    @staticmethod
    def headed(text):
        """[(the header it stands under in an advanced copy, the line)] of an item text."""
        found, header = [], ""
        for line in map(str.strip, text.replace("\r\n", "\n").split("\n")):
            header = line if ADVANCED.match(line) else "" if SEPARATOR.match(line) else header
            found.append((header, line))
        return found

    def result(self):
        from poe2_price_whatif import changed_raw

        if self.listing is None:
            return None
        affixes = self.affixes_of(self.raw, self.listing)
        removed, inserted = self.mods(affixes)
        self.rest()
        base = "\n".join(self.lines)
        listing = self.listing
        if base != self.raw.replace("\r\n", "\n"):
            listing = self.parse(base)
            if listing is None:
                return None
            affixes = self.affixes_of(base, listing)
        else:
            base = ""
        raw = changed_raw(base or self.raw, listing, affixes, removed, inserted) if removed or inserted else base or self.raw
        if raw is None or self.parse(raw) is None:
            return None
        return Recheck(raw, self.raw, base, frozenset(removed), tuple(inserted))

    # ---- modifiers

    def raise_of(self, row, item):
        """The percent the item's catalyst puts on a modifier."""
        return engine.catalyst_quality(item) if row["group"] and engine.enhanced(row, item, self.db) else 0

    def shown(self, row, item):
        """What tells two modifiers of the item apart: side, kind and the text with its values."""
        alone = {**item, "mods": [row]}
        return row["side"], _kind(row), bool(row.get("pendingReveal")), tuple(line for line, _ in modifier_lines(alone, self.db))

    def mods(self, affixes):
        """({keys of the affixes gone}, [modifiers new]); one that only has other values or another kind is written
        into the text where it stands."""
        left = list(range(len(self.before["mods"])))
        pairs = []  # (row on the workbench, its index in the copied item or None)
        rows = list(self.item["mods"])
        kept = {}
        for same in (lambda now, then: self.shown(now, self.item) == self.shown(then, self.before),
                     lambda now, then: bool(now["group"]) and (now["group"], now["tier"], now.get("t"), now["side"]) ==
                     (then["group"], then["tier"], then.get("t"), then["side"])):
            for place, row in enumerate(rows):
                if place in kept:
                    continue
                index = next((index for index in left if same(row, self.before["mods"][index])), None)
                if index is not None:
                    kept[place] = index
                    left.remove(index)
        pairs = [(row, kept.get(place)) for place, row in enumerate(rows)]
        for row, index in pairs:
            if index is not None and self.shown(row, self.item) != self.shown(self.before["mods"][index], self.before):
                self.rewrite(row, self.before["mods"][index], self.block(index, affixes))
        removed, cut = set(), []
        for index in left:
            block = self.block(index, affixes)
            removed.update(affix.key for affix in block)
            if not block and index < len(self.places):
                cut.append(self.places[index][0])  # still hidden: no affix the price check knows
        # What the workbench never could read the first time: gone by the second, or read by then.
        known = {place for places in self.places for place in places}
        text = self.headed(self.raw)
        removed.update(affix.key for affix in affixes if self.dropped and known.isdisjoint(self.span(affix))
                       and all(text[place] in self.dropped for place in self.span(affix))
                       or not self.joined.isdisjoint(self.span(affix)))
        hidden = [row for row, index in pairs if index is None and row.get("pendingReveal")]
        inserted = [self.insert(row) for row, index in pairs if index is None and not row.get("pendingReveal")]
        if cut or hidden:
            self.hidden(cut, hidden, affixes)
        return removed, [*(insert for insert in inserted if insert.lines), *self.unread]

    @staticmethod
    def span(affix):
        return range(affix.start, affix.start + affix.count)

    def block(self, index, affixes):
        """The affixes of the text that a modifier of the copied item takes: one, or in a copy without headers one per
        line of a hybrid."""
        if index >= len(self.places):
            return []
        return [affix for affix in affixes if not set(self.places[index]).isdisjoint(self.span(affix))]

    def tier_lines(self, row):
        """The lines of the modifier's tier in the text's language, its ranges open."""
        tier = self.db.tier(row["group"], row["tier"], row.get("t"))
        if tier is None:
            return []
        if self.german:
            from poe2_build_items import _display_line

            return _Lines.german(self.db, tier) or [_Lines.shown(line, _display_line) for line in tier["lines"]]
        return list(tier["lines"])

    def printed(self, row):
        """(lines, percent on top): a modifier as the game prints it, with the range behind each value in an advanced
        copy."""
        if row["kind"] == "forged" and not row["group"]:
            return (engine.mark_name(row),), 0
        lines, raised = self.tier_lines(row), self.raise_of(row, self.item)
        plain = engine.rolled(lines, row.get("rolls"))
        if row.get("values") and lines:
            return tuple(engine.with_values(plain, row["values"])), 0
        if not self.advanced:
            return tuple(engine.enhance(plain, raised) if raised else plain), 0
        rolls = iter(row.get("rolls") or ())

        def value(match):
            roll = next(rolls, None)
            span = match.group(0).strip("()").replace("—", "-")
            return match.group(0) if roll is None else f"{engine._plain(roll)}({span})"

        wide = [engine.RANGE.sub(value, line) for line in lines]
        # "Legacy of Ruby", "20% reduced": the item words the value, no range stands behind it.
        bare = engine.rolled(lines, row.get("rolls"))
        return tuple(line if engine.worded(text) == text and self.same(line, text) else text
                     for line, text in zip(wide, bare)), raised

    @staticmethod
    def same(wide, bare):
        return re.sub(r"(?<=\d)\([^()]*\)", "", wide) == bare

    def insert(self, row):
        from poe2_price_whatif import Insert

        lines, raised = self.printed(row)
        lines = tuple(self.radius(line) for line in lines)
        family = self.db.family(row["group"]) or {}
        # The data counts the tiers of essences, alloys and emotions differently from the game.
        tier = None if family.get("source") in engine.MOD_SOURCES else row.get("t")
        return Insert(row["side"].title(), _kind(row), tier, lines, raised=raised)

    def radius(self, line):
        """A line for a Time-Lost Jewel with the words the game puts before it, which the tiers leave out: those under
        which GGG's Trade knows it."""
        if not self.item["base"].startswith("Time-Lost"):
            return line
        from poe2_build_items import RADIUS_GRANTS
        from poe2_item_actions import _market_modifier

        known = [words for words in RADIUS_GRANTS.items()
                 if _market_modifier("explicit", words[not self.german] + line, "jewel")]
        return known[0][not self.german] + line if len(known) == 1 else line

    def rewrite(self, row, before, block):
        """The modifier keeps its place in the text and gets its new values, kind or raise."""
        lines, raised = self.printed(row)
        lines = list(lines)
        kind, was = _kind(row), _kind(before)
        for affix in block:
            start = affix.start
            if header := ADVANCED.match(self.lines[start].strip()):
                text = RAISED.sub("", self.lines[start].strip())
                if raised:
                    text = text[:-1].rstrip() + self.text(f" — {raised}% erhöht }}", f" — {raised}% Increased }}")
                if kind != was:
                    words = header.group("kind")
                    side = next((word for word in re.split(r"\s+", words) if re.match(r"(?:prefix|suffix|präfix)", word, re.I)),
                                words)
                    clean = words[words.index(side):]
                    text = text.replace(words, KIND_WORDS.get(kind, ("", ""))[not self.german] + clean, 1)
                self.lines[start] = text
                start += 1
            tag = "" if self.advanced or kind == "explicit" else f" ({kind})"
            for place in range(start, affix.start + affix.count):
                if lines:
                    grant = engine.RADIUS.match(self.lines[place].strip())
                    self.gone.append(TAG.sub("", self.lines[place].strip()))
                    self.lines[place] = (grant.group(0) if grant else "") + lines.pop(0) + tag
                    self.new.append(TAG.sub("", self.lines[place]))

    def hidden(self, cut, veiled, affixes):
        """The line of a modifier revealed on the workbench goes, the one of a new hidden one comes."""
        from poe2_price_whatif import modifiers_end

        end = modifiers_end(self.lines, affixes) if veiled else None
        for place in cut:
            self.lines[place] = None
        if end is not None:
            while end > 0 and not (self.lines[end - 1] or "").strip():
                end -= 1
            self.lines[end:end] = [LINE] * (not affixes) + [
                line for row in veiled for line in (*self.veil(row["side"]), VEILED_LINES[row["side"]][not self.german])]
        self.lines = [line for line in self.lines if line is not None]
        self.tidy()

    def veil(self, side):
        """The header the game writes above a hidden modifier: "{ Suffix Modifier "of the Veil" }"."""
        if not self.advanced:
            return ()
        name = {"prefix": "Veiled", "suffix": "of the Veil"}[side]
        words = {"prefix": ("Präfix-Modifikator", "Prefix Modifier"), "suffix": ("Suffix-Modifikator", "Suffix Modifier")}
        return (f'{{ {words[side][not self.german]} "{name}" }}',)

    # ---- everything else

    def rest(self):
        item, before = self.item, self.before
        if item["rarity"] != before["rarity"]:
            self.rarity()
        if item["level"] != before["level"]:
            self.each(ITEM_LEVEL, lambda line: re.sub(r"\d+", str(item["level"]), line))
        if (item.get("catalyst"), engine.catalyst_quality(item)) != (before.get("catalyst"), engine.catalyst_quality(before)):
            self.catalyst()
        count = engine.socket_count(item, self.db)
        if count and item.get("sockets") is not None and count != engine.socket_count(before, self.db):
            self.property(SOCKETS, self.text("Fassungen: ", "Sockets: ") + " ".join("S" * count))
        if (held := engine.augments(item, self.db)) != (known := engine.augments(before, self.db)) and any(held):
            # Lines whose augments the import could not tell stay until every socket has got a new one.
            self.runes(self.rune_lines(zip(held, engine.augment_lines(item, self.db))), any(known) or all(held))
        enchants = engine.enchant_lines(item, self.db)
        known = engine.enchant_lines(before, self.db)
        if new := [line for lines in enchants if lines not in known for line in lines]:
            self.new += new
            self.after_level([f"{line} (enchant)" for line in new])
        if item.get("implicit") and item.get("implicit") != before.get("implicit"):
            self.implicit()
        self.quality()
        self.states()

    def each(self, pattern, change):
        for index, line in enumerate(self.lines):
            if pattern.match(line.strip()):
                self.lines[index] = change(line)
                return True
        return False

    def rarity(self):
        """The rarity's line and the names below it: a rare item has a name of its own, here it says where the item
        comes from."""
        from poe2_build_items import _items

        start = next(index for index, line in enumerate(self.lines) if RARITY.match(line.strip()))
        end = next((index for index in range(start, len(self.lines)) if SEPARATOR.match(self.lines[index].strip())),
                   len(self.lines))
        base = self.item["base"]
        name = re.sub(r" \([^()]*\)$", "", self.db.bases[base].get("name10") or base)
        if self.german:
            name = (_items().get(base) or {}).get("de") or name
        rarity = self.item["rarity"]
        self.lines[start:end] = [self.text("Seltenheit: ", "Rarity: ") + RARITIES[rarity][not self.german],
                                 *([NAME] if rarity == "rare" else []), name]

    def property(self, pattern, text):
        """A line above the item level, in place of the one there was."""
        if self.each(pattern, lambda _line: text):
            return
        level = next((index for index, line in enumerate(self.lines) if ITEM_LEVEL.match(line.strip())), None)
        if level is not None:
            self.lines[level:level] = [text, LINE]

    def quality(self):
        """Quality given on the workbench; one the item brought along is not read there and stays as it is. With it the
        defences and the damage, also for lines that got other values."""
        from poe2_price_whatif import DEFENCE_LABELS, defences_after, values_after

        quality, own = self.item.get("quality") or self.brought, self.listing.quality or 0
        if not quality or quality == own:
            quality = own
        if quality != own or self.gone or self.new:
            self.lines = values_after(self.lines, self.listing, self.gone, self.new, quality)
            for key, value in defences_after(self.listing, self.gone, self.new, quality).items():
                self.each(re.compile(rf"^(?:{'|'.join(map(re.escape, DEFENCE_LABELS[key]))}):"),
                          lambda line, value=value: re.sub(r"(?<=: )\d[\d.,]*", str(value), line, count=1))
        if quality == own:
            return
        text = self.text("Qualität", "Quality") + f": {quality:+d}% (augmented)"
        if self.each(QUALITY, lambda _line: text):
            return
        end = next((index for index, line in enumerate(self.lines) if SEPARATOR.match(line.strip())), None)
        if end is not None:
            stats = any(": " in line for line in self.section(end + 1)) and not any(
                re.match(r"(?:Requires|Benötigt|Erfordert|Item Level|Gegenstandsstufe)", line.strip())
                for line in self.section(end + 1))
            self.lines[end + 1:end + 1] = [text] if stats else [text, LINE]

    def section(self, start):
        end = next((index for index in range(start, len(self.lines)) if SEPARATOR.match(self.lines[index].strip())),
                   len(self.lines))
        return self.lines[start:end]

    def catalyst(self):
        """The line of the catalyst's quality; the values it raises are written with their modifiers."""
        found = engine.catalyst(self.db.currencies.get(self.item.get("catalyst") or ""))
        if not found:
            self.lines = [line for line in self.lines if not CATALYST_LINE.match(line.strip())]
            return
        kind = {"defences": "Defence"}.get(found[0], found[0].title())
        text = f"Quality ({kind} Modifiers): +{engine.catalyst_quality(self.item)}% (augmented)"
        if self.each(CATALYST_LINE, lambda _line: text):
            return
        end = next((index for index, line in enumerate(self.lines) if SEPARATOR.match(line.strip())), None)
        if end is not None:
            self.lines[end + 1:end + 1] = [text, LINE]

    def rune_lines(self, held):
        """What the runes give, in the item's language, one line per effect as on the item. The bonded lines only where
        the copied text shows any: the Trade site names them, the game itself does not."""
        from poe2_item_actions import rune_texts

        shows = any(BONDED.match(line.strip()) for line in self.lines)
        given, bonded = [], []
        for name, lines in held:
            texts = rune_texts(name, self.listing.category, self.german) if name else None
            if shows and texts:
                bonded += texts[1]
            own = self.german and texts and not any(map(TRANSFORMS.search, lines))
            given += texts[0] if own else augment_text(name, lines)
        return summed(given) + summed(bonded)

    def runes(self, lines, instead):
        """The lines of what is in the sockets, `instead` of those copied."""
        old = [index for index, line in enumerate(self.lines) if instead
               and (tag := TAG.search(line.strip())) and tag.group(1).casefold() == "rune"]
        for index in reversed(old):
            self.gone.append(TAG.sub("", self.lines.pop(index).strip()))
        if old:
            self.tidy()
        self.new += lines
        self.after_level([f"{line} (rune)" for line in lines])

    def after_level(self, lines):
        level = next((index for index, line in enumerate(self.lines) if ITEM_LEVEL.match(line.strip())), None)
        if level is None or not lines:
            return
        self.lines[level + 1:level + 1] = [LINE, *lines]

    def tidy(self):
        """No empty section where all lines of one went."""
        kept = []
        for line in self.lines:
            if SEPARATOR.match(line.strip()) and kept and SEPARATOR.match(kept[-1].strip()):
                continue
            kept.append(line)
        while kept and SEPARATOR.match(kept[-1].strip()):
            kept.pop()
        self.lines = kept

    def implicit(self):
        """New values of the base's implicit where the text's own lines say the same."""
        from poe2_crafting_import import _skeleton

        lines = [line for line in engine.implicit_lines(self.item, self.db) if not engine.SKILL_LINE.match(line)]
        if self.german:
            from poe2_build_items import _display_line

            lines = [_display_line(line, "de") for line in lines]
        for index, line in enumerate(self.lines):
            text = line.strip()
            plain = re.sub(r"(?<=\d)\([^()]*\)", "", TAG.sub("", text))
            new = next((new for new in lines if _skeleton(new) == _skeleton(plain)), None)
            before = self.lines[index - 1].strip() if index else ""
            if new is not None and (re.search(r"\(implicit\)$", text, re.I) or re.match(r"\{\s*Impli[cz]it", before, re.I)):
                self.gone.append(plain)
                self.new.append(new)
                self.lines[index] = new + (" (implicit)" if re.search(r"\(implicit\)$", text, re.I) else "")
                lines.remove(new)

    def states(self):
        """The states and the line of a fractured item, as the game writes them at the end."""
        now, then = set(self.item.get("state") or ()), set(self.before.get("state") or ())
        if now != then:
            self.lines = [line for line in self.lines if line.strip().casefold() not in STATE_LINES]
            self.tidy()
            words = []
            if "corrupted" in now:
                words.append(self.text("Doppelt verderbt", "Twice Corrupted") if "twice" in now
                             else self.text("Verderbt", "Corrupted"))
            words += [word for state, word in (("sanctified", self.text("Geheiligt", "Sanctified")),
                                               ("mirrored", self.text("Gespiegelt", "Mirrored"))) if state in now]
            self.end(words)
        now, then = (any(row["kind"] == "fractured" for row in item["mods"]) for item in (self.item, self.before))
        if now and not then and not any(FRACTURED_LINE.match(line.strip()) for line in self.lines):
            self.end([self.text("Brüchiger Gegenstand", "Fractured Item")])
        elif then and not now:
            self.lines = [line for line in self.lines if not FRACTURED_LINE.match(line.strip())]
            self.tidy()

    def end(self, words):
        while self.lines and not self.lines[-1].strip():
            self.lines.pop()
        for word in words:
            self.lines += [LINE, word]


def veiled(raw):
    """Whether the text still hides a desecrated modifier."""
    return any(" ".join(line.split()).casefold() in VEILED for line in raw.splitlines())
