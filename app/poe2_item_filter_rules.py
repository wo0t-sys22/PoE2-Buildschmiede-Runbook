"""The player's own layer over a FilterBlade filter: rules, colours, and the filter file the game loads.

FilterBlade's easy mode stops where Fabi's wishes start (19.12.2026): "show only tier 4 and 5" also shows weapons and
armour/evasion gear he never picks up, and "only relevant for my build" hides weapons the market would still pay for.
The Runbook keeps what he decides as a small list of rules (`Rule`), stored apart from the filter. Each time
FilterBlade exports anew, or the online filter syncs, the same rules go over the new export again (`build_filter`):

- they stand together as one section right before FilterBlade's own "[[0600]] Normal, Magic, Rare Hiding Rules", the
  place FilterBlade gives its optional hiders. Gold, exotic bases, exceptional items (quality, sockets), identified
  recombinator mods and the rare decorators come before and stay visible; everything else comes after;
- they only ever name Normal, Magic and Rare items (or one base), never uniques;
- a colour set (`PALETTES`, the looks of poe2_item_filter_styles) gives FilterBlade's styles the Runbook's colours,
  sizes, beams and icons by their names, so the order of importance stays FilterBlade's;
- the Divine Orb keeps the look it has in the filter below, in every colour set and under every rule (Fabi,
  22.12.2026: "der Divine Look muss immer bleiben"): the sets skip its block, and a lock block at the top of the file
  wins over any rule. A block the player wrote for it himself, with his own sound, counts like FilterBlade's.

The filter the player chose in the game is the one all of it is about (`resolve`; Fabi, 26.12.2026: "den will ich ja jetzt
gar nicht mehr benutzen sondern eben den aktuellen"):

- a local filter gets the rules in its own file (poe2_item_filter_files keeps the original for good);
- an online filter the game loads anew itself, so its rules go into a filter beside it, "<source> (Runbook).filter",
  which the player chooses once in the game. The file written before is kept as a backup;
- each filter has rules and colours of its own. Those of the others wait on `Layer.shelf` and are never written into a
  filter unasked: the pop-up offers them (`Layer.offered`);
- a local filter names the rules in it itself (`carried`), so a copy or a file under a new name keeps them;
- without a filter chosen in the game nothing is guessed and nothing is written (`no_choice`).
"""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import shutil
import threading
import time
import zlib

from poe2_item_filter import (RUNBOOK_MARK, ItemFacts, base_info, bases_of_class, class_name, copy_source, defence_kind,
                              evaluate, is_plan_file, parse_filter, read_filter)
from poe2_item_filter_files import END, OWN, OWN_TAG, as_text, begin_line, digest, save
from poe2_item_filter_styles import DIVINE, STYLES, StyleEdits, names_divine, saved_style, style_edits

ANCHOR_SECTION = "0600"
SECTION_NUMBER = "0590"
SECTION_TITLE = "Buildschmiede Runbook - eigene Regeln"
OUTPUT_SUFFIX = " (Runbook)"
LAYER_FILE = "poe2_item_filter.json"
BACKUPS = 5

# Item classes by group, in English filter names; "armour" are the classes with armour, evasion or energy shield.
ARMOUR_CLASSES = ("Body Armours", "Helmets", "Gloves", "Boots", "Bucklers", "Targes", "Crest Shields",
                  "Tower Shields", "Foci")
WEAPON_CLASSES = ("Bows", "Crossbows", "Daggers", "Claws", "Flails", "One Hand Axes", "One Hand Maces",
                  "One Hand Swords", "Quarterstaves", "Sceptres", "Spears", "Staves", "Talismans", "Traps",
                  "Two Hand Axes", "Two Hand Maces", "Two Hand Swords", "Wands", "Quivers")
JEWELLERY_CLASSES = ("Amulets", "Rings", "Belts")
GEAR_CLASSES = WEAPON_CLASSES + ARMOUR_CLASSES + JEWELLERY_CLASSES
GEAR_RARITIES = ("Normal", "Magic", "Rare")
# The classes whose items have a rarity; a wish about a plain or rare one leaves the uniques of its base alone.
RARITY_CLASSES = GEAR_CLASSES + ("Jewels", "Charms", "Life Flasks", "Mana Flasks", "Tablet", "Relics", "Waystones")
DEFENCES = ("ar", "ev", "es", "ar_ev", "ar_es", "ev_es", "ar_ev_es")
DEFENCE_CONDITIONS = {"ar": "BaseArmour", "ev": "BaseEvasion", "es": "BaseEnergyShield"}


TUPLE_FIELDS = ("classes", "bases", "keep_bases", "drop_bases", "exceptions", "rarities")
RULE_KINDS = ("hide", "show", "style")
CARRIED = re.compile(rb"^# \[regeln=([\w+/=]+)\]", re.M)


def load_saved(path, aside=False, what="Itemfilter"):
    """(what a JSON file of the player holds, None without; what was wrong: "", "broken" or "locked"; the name a broken
    one has now). aside: it is moved away as "<name>.defekt-<time>", so the next save does not go over what may still
    be saved. "locked": it cannot be read now (a virus scanner, a sync), so nobody may write it either."""
    path = Path(path)
    for wait in (.05, .1, .2, 0):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data, "", ""
            break
        except FileNotFoundError:
            return None, "", ""
        except OSError:
            if not wait:
                logging.warning("%s: %s ist gesperrt.", what, path.name, exc_info=True)
                return None, "locked", ""
            time.sleep(wait)
        except ValueError:
            break
    logging.warning("%s: %s ist beschädigt.", what, path.name)
    if not aside:
        return None, "broken", ""
    try:
        return None, "broken", put_aside(path)
    except OSError:
        return None, "locked", ""


def put_aside(path):
    """Moves a broken file away as "<name>.defekt-<time>"; returns its name now."""
    kept = path.with_name(f"{path.stem}.defekt-{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
    path.replace(kept)
    return kept.name


@dataclass
class Rule:
    """One decision of the player. kind "hide" takes items out of the filter, "show" brings hidden ones back,
    "style" gives items the look of another step of their kind (Fabi, 19.12.2026: "eine Stufe auffälliger", "ab 20
    Stück wie Divine"): colours, size, sound, beam and minimap icon of a FilterBlade block."""
    id: str
    kind: str = "hide"
    classes: tuple[str, ...] = ()
    bases: tuple[str, ...] = ()
    keep_bases: tuple[str, ...] = ()  # FilterBlade's top bases a class rule leaves (they follow each export)
    drop_bases: tuple[str, ...] = ()  # top bases the player hid anyway (pressed on one of them)
    exceptions: tuple[str, ...] = ()  # bases the player keeps by name: "all two-hand maces out, but this one"
    rarities: tuple[str, ...] = GEAR_RARITIES
    defence: str = ""
    max_tier: int | None = None  # only up to this Unidentified Item Tier
    min_tier: int | None = None  # only from this Unidentified Item Tier
    min_item_level: int | None = None
    min_stack: int | None = None  # only stacks of at least this size
    endgame: bool = True  # AreaLevel >= 65
    style: str = ""  # show and style: the FilterBlade style whose look it borrows
    look: str = ""  # style: "type->path|tier" of the FilterBlade block whose look it takes
    like: str = ""  # style: the look of the block that shows this item (English name), "Divine Orb"
    shift: int = 0  # style: every step of a kind stepped by stack size moves this many steps (+1: more prominent)
    level: str = ""  # style: the word for its look where the window made it, "loud" or "quiet" (poe2_filter_state)
    label: str = ""
    created: str = ""
    enabled: bool = True

    @classmethod
    def load(cls, data):
        known = {name: data[name] for name in cls.__dataclass_fields__ if name in data}
        for name in TUPLE_FIELDS:
            if name in known:
                known[name] = tuple(known[name])
        return cls(**known)

    def dump(self):
        data = asdict(self)
        for name in TUPLE_FIELDS:
            data[name] = list(data[name])
        return data

    def scope(self):
        """What the rule is about, without what it does: a new rule of the same scope replaces the old one."""
        return (self.classes, self.bases, self.exceptions, self.rarities, self.defence, self.max_tier, self.min_tier,
                self.min_item_level, self.min_stack, self.endgame)


@dataclass
class Layer:
    """Everything the Runbook adds to a filter, kept between sessions (userdata/poe2_item_filter.json)."""
    source: str = ""  # FilterSource.key of the filter the rules go over
    source_path: str = ""
    palette: str = ""
    rules: list[Rule] = field(default_factory=list)
    written: str = ""  # path of the last filter written
    source_stamp: str = ""  # lastUpdate / mtime of the source when it was last written
    game_folder: str = ""
    area_level: int = 80
    copy: str = ""  # hash of the copy last written: another one was changed by hand (ItemFilter.write)
    foreign: list = field(default_factory=list)  # rules of a kind this version does not know, saved as they are
    settled: bool = False  # the player has answered whether the rules of the filter before shall come along
    shelf: list = field(default_factory=list)  # the rules and colours of the other filters (PART), the last one left last
    trouble, aside = "", ""  # what load_saved said about the file

    @classmethod
    def load(cls, path, aside=False):
        data, trouble, kept = load_saved(path, aside)
        if data is None:
            layer = cls()
            layer.trouble, layer.aside = trouble, kept
            return layer
        layer = cls(**{name: data[name] for name in ("game_folder", "area_level") if name in data})
        layer._take(data)
        layer.shelf = [row for row in data.get("shelf") or () if isinstance(row, dict)]
        return layer

    def _take(self, data):
        """Rules and colours of one filter as they are saved (PART)."""
        for name in ("source", "source_path", "palette", "written", "source_stamp", "copy"):
            setattr(self, name, data.get(name) or "")
        if self.palette != saved_style(self.palette):  # a retired set: the file written last still has its colours
            self.palette, self.source_stamp = saved_style(self.palette), ""
        rows = [row for row in data.get("rules") or () if isinstance(row, dict)]
        self.foreign = [row for row in rows if row.get("kind", "hide") not in RULE_KINDS]
        self.rules = [Rule.load(row) for row in rows if row.get("id") and row not in self.foreign]
        self.settled = bool(data.get("settled", self.rules or self.written))

    def part(self):
        """What belongs to the filter at hand."""
        return {"source": self.source, "source_path": self.source_path, "palette": self.palette,
                "written": self.written, "source_stamp": self.source_stamp, "copy": self.copy, "settled": self.settled,
                "rules": [*(rule.dump() for rule in self.rules), *self.foreign]}

    def move_to(self, target):
        """The rules and colours of another filter: those at hand go on the shelf, those of the target come from it, a
        filter without any starts empty, or with those its file says it has (a copy, or one under a new name). The file
        a local filter is changed in and a copy made from it count as two. Returns whether another filter is at hand
        now."""
        def fits(part, written=True):
            return part["source"] == target.source.key and bool(part.get("written")) == written and (
                not written or _same_path(part["written"], part.get("source_path")) == target.in_place)

        now = self.part()
        if fits(now):
            return False
        kept = [part for part in reversed(self.shelf) if part.get("source")]
        found = next((part for part in kept if fits(part)), None) or carried(target) \
            or next((part for part in kept if fits(part, False)), None)
        if found is None and not self.written and self.source in ("", target.source.key):
            self.source, self.source_path = target.source.key, str(target.source.path)
            return False
        shelf = [part for part in self.shelf if part is not found]
        if now["rules"] or self.palette or self.written and not _same_path(self.written, self.source_path) \
                or self.settled and self.source != target.source.key:
            now["settled"] = self.settled or bool(self.rules)
            shelf.append(now)
        self.shelf = shelf
        self._take(found or {"source": target.source.key, "source_path": str(target.source.path)})
        return True

    def offered(self):
        """The rules of the filter used before that this one has not: what the player may take over. Empty once
        answered."""
        if self.settled:
            return []
        rows = next((rows for part in reversed(self.shelf) if (rows := [
            row for row in part.get("rules") or () if isinstance(row, dict) and row.get("id")
            and row.get("kind", "hide") in RULE_KINDS])), [])
        own = {rule.scope() for rule in self.rules}
        return [rule for rule in map(Rule.load, rows) if rule.scope() not in own]

    def save(self, path):
        data = {**self.part(), "game_folder": self.game_folder, "area_level": self.area_level, "shelf": self.shelf}
        if self.trouble == "locked":
            raise PermissionError(f"{Path(path).name} ist gesperrt.")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        temporary.replace(path)

    def next_id(self):
        numbers = [int(rule.id[1:]) for rule in self.rules if re.fullmatch(r"r\d+", rule.id)]
        return f"r{max(numbers, default=0) + 1}"

    def add(self, rule):
        if not rule.id:
            rule.id = self.next_id()
        if not rule.created:
            rule.created = datetime.now().isoformat(timespec="seconds")
        self.rules.append(rule)
        return rule


def carried_line(layer):
    """The rules and colours in a local filter, as one remark in it: the file itself says what is in it."""
    data = json.dumps({name: value for name, value in layer.part().items() if name in ("palette", "rules")},
                      ensure_ascii=False, separators=(",", ":"))
    return f"# [regeln={base64.b64encode(zlib.compress(data.encode('utf-8'), 9)).decode()}]"


def carried(target):
    """The rules and colours a local filter says it has (a Layer.part), None without any that can be read. The player
    renamed or copied a filter with his rules: they act there already, so they are the rules of that one, too."""
    if not target.in_place:
        return None
    try:
        found = CARRIED.search(target.path.read_bytes())
        if found is None:
            return None
        data = json.loads(zlib.decompressobj().decompress(base64.b64decode(found[1]), 1 << 22))
        rows = [row for row in data["rules"] if all(
            isinstance(row.get(name, []), list) and all(isinstance(value, str) for value in row.get(name, []))
            for name in TUPLE_FIELDS) and re.fullmatch(r"r\d+", row["id"])]
        palette = str(data["palette"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, zlib.error):
        logging.warning("Itemfilter: Regeln in %s nicht lesbar.", target.path.name, exc_info=True)
        return None
    path = str(target.path)
    return {"source": target.source.key, "source_path": path, "written": path, "source_stamp": _file_stamp(path),
            "palette": palette, "settled": True, "rules": rows}


# ---------------------------------------------------------------------------------------------- rules -> text


def _quoted(values):
    """Filter values in quotes. A few quest bases carry quotes in their name ("The Kiss Goodnight"); the filter
    cannot escape them, so those go without and match as part of a name."""
    return " ".join(f'"{value.replace(chr(34), "")}"' for value in values)


def classes_line(classes):
    """The condition for these item classes. "==" with a name the game does not know stops the whole filter from
    loading (NeverSink issue #121): exact matches only for names of the client's tables, anything else as the plain
    (substring) match."""
    exact = all(klass in known_classes() for klass in classes)
    return f"Class {'== ' if exact else ''}{_quoted(classes)}"


def bases_line(bases, kept=()):
    """The condition for these bases, exact as above. kept: the bases a class goes without. Such a long list comes from
    the Runbook's base tables, not from the game at hand: a name a later patch dropped would stop the whole filter after
    "==". As parts of names they cannot, unless one is part of a kept base's name. A few quest bases carry quotes."""
    exact = all(base_info(base) and '"' not in base for base in bases)
    if exact and kept:
        exact = any(base in name for base in bases for name in kept)
    return f"BaseType {'== ' if exact else ''}{_quoted(bases)}"


def rule_bases(rule):
    """The BaseType list of a rule: its own bases, or every base of its classes except those it keeps; None when
    the rule keeps every base it names, so it has nothing left to do (an empty list would mean "every base")."""
    kept = set(rule.keep_bases) | set(rule.exceptions)
    if rule.bases:
        found = tuple(base for base in rule.bases if base not in kept)
        return found or None
    if not kept:
        return ()
    found = []
    for klass in rule.classes:
        found += [base for base in bases_of_class(klass) if base not in kept]
    return tuple(sorted(set(found))) or None


def with_current_top(rule, document):
    """A class rule that keeps FilterBlade's top bases keeps those of the export at hand: when a new export ranks
    other bases at the top, they stay, too."""
    if not rule.keep_bases or rule.bases or not rule.classes or document is None:
        return rule
    top = tuple(sorted({base for klass in rule.classes for base in top_bases(document, klass)}
                       - set(rule.drop_bases)))
    return replace(rule, keep_bases=top) if top else rule


def rule_lines(rule, style_actions=None):
    """The filter block of a rule, as lines without line endings."""
    tag = f"$type->runbook->{rule.kind} $tier->{rule.id}"
    look = f" !{rule.style}" if rule.kind != "hide" and rule.style else " !runbook"
    lines = [f"{'Hide' if rule.kind == 'hide' else 'Show'} # {tag}{look}"]
    if rule.label:
        lines[0] += f" | {rule.label}"
    if rule.label:
        lines[0] = lines[0].replace("\r", " ").replace("\n", " ")
    if rule.rarities and set(rule.rarities) != set(("Normal", "Magic", "Rare", "Unique")):
        lines.append("\tRarity " + " ".join(rule.rarities))
    if rule.classes:
        lines.append("\t" + classes_line(rule.classes))
    if bases := rule_bases(rule):
        lines.append("\t" + bases_line(bases, () if rule.bases else rule.keep_bases + rule.exceptions))
    if rule.defence:
        parts = rule.defence.split("_")
        for key, keyword in DEFENCE_CONDITIONS.items():
            lines.append(f"\t{keyword} {'> 0' if key in parts else '0'}")
    if rule.min_tier and rule.min_tier == rule.max_tier:
        lines.append(f"\tUnidentifiedItemTier == {rule.min_tier}")
    else:
        if rule.max_tier:
            lines.append(f"\tUnidentifiedItemTier <= {rule.max_tier}")
        if rule.min_tier:
            lines.append(f"\tUnidentifiedItemTier >= {rule.min_tier}")
    if rule.min_stack:
        lines.append(f"\tStackSize >= {rule.min_stack}")
    if rule.min_item_level:
        lines.append(f"\tItemLevel >= {rule.min_item_level}")
    if rule.endgame:
        lines.append("\tAreaLevel >= 65")
    if rule.kind == "hide":
        lines.append("\tDisableDropSound True")
    else:
        for action in style_actions or ("SetFontSize 40", "SetTextColor 240 237 231 255",
                                        "SetBorderColor 185 164 130 255", "SetBackgroundColor 26 29 34 240"):
            lines.append("\t" + action)
    return lines


def known_classes():
    from poe2_item_filter import base_data

    return {english for english, _ in base_data()[0]["classes"].values()}


def rule_valid(rule):
    """A rule names at least a class or a base (a rule without either would hide every gear item), and keeps not
    every base it names."""
    return bool(rule.classes or rule.bases) and rule_bases(rule) is not None


def _action_lines(document, block, edits=None, rarities=()):
    """A block's actions as lines, in the look of the chosen set (edits) where that reaches it; rarities: those of the
    items a rule borrows them for."""
    return (edits if edits is not None else StyleEdits()).actions(document, block, rarities)


def look_block(document, rule):
    """The FilterBlade block whose look a show or style rule takes: the one that shows the item it is "like", the block of
    its type and tier, or the first of its style. A new export that renamed a tier still finds the style."""
    if document is None:
        return None
    if rule.like:
        block = like_block(document, rule.like)
        if block is not None:
            return block
    if rule.look:
        type_path, _, tier = rule.look.partition("|")
        for block in document.blocks:
            if block.enabled and not block.runbook and not block.continues and block.kind == "Show" \
                    and block.type_path == type_path and block.tier == tier:
                return block
    # A strict filter switches its quiet looks off; the block still says how they look.
    found = [block for block in document.blocks if rule.style and block.style == rule.style and block.kind == "Show"
             and not block.continues and not block.runbook]
    return next((block for block in found if block.enabled), found[0] if found else None)


def like_block(document, name):
    """The block that shows one stack of a currency (or one item of a base), as FilterBlade has it: "Divine Orb"."""
    info = base_info(name)
    klass = class_name(info[1]) if info else "Stackable Currency"
    rarity = "Currency" if "Currency" in klass or "Gem" in klass else "Normal"
    item = ItemFacts(item_class=klass, base=name, rarity=rarity, resolved=bool(info))
    verdict = evaluate(document, item, 80)
    block = verdict.block
    # Only a block that names it: a catch-all at the end of a filter is no look of its own.
    if block is None or block.runbook or block.kind == "Hide" or name not in block.names("BaseType"):
        return None
    return block


def look_actions(document, rule, edits=None):
    """The action lines of a show or style rule: the look it borrows, or None for the Runbook's own."""
    block = look_block(document, rule) if rule.kind in ("show", "style") else None
    if block is None:
        return None
    lines = _action_lines(document, block, edits, rule.rarities)
    if not any(line.startswith("SetFontSize") for line in lines):
        # Waystones get their size from Continue blocks, which stand behind the rules.
        sizes = [int(size.values[0]) for size in (other.action("SetFontSize") for other in document.blocks
                                                  if other.enabled and other.continues and not other.runbook
                                                  and other.type_path == block.type_path) if size is not None]
        lines = [*lines, f"SetFontSize {max(sizes)}"] if sizes else lines
    return lines


# ---------------------------------------------------------------------------------------------- the Divine Orb


DIVINE_STYLE = "apex_stier"
# NeverSink's look of the Divine Orb (MIT, see DRITTANBIETER.md), the same in every style FilterBlade exports. Only
# used when the filter at hand has no block of its own for it.
DIVINE_ACTIONS = ("SetFontSize 45", "SetTextColor 255 0 0 255", "SetBorderColor 255 0 0 255",
                  "SetBackgroundColor 255 255 255 255", "PlayAlertSound 6 300", "PlayEffect Red",
                  "MinimapIcon 0 Red Star")
DIVINE_PROBES = tuple((stack, area) for stack in (1, 10) for area in (1, 40, 65, 80))


def divine_item(stack=1):
    return ItemFacts(item_class="Stackable Currency", base=DIVINE, rarity="Currency", stack_size=stack, resolved=True)


def divine_block(document):
    """FilterBlade's own block of the Divine Orb: the first tagged one that names it, None in a filter without one.
    Blocks someone wrote by hand carry no tag; `divine_look` knows them."""
    if document is None:
        return None
    return next((block for block in document.blocks if block.enabled and block.type_path and not block.runbook
                 and block.kind == "Show" and not block.continues and names_divine(block)), None)


def _divine_probes(document):
    """(stack, area) of the Divine Orbs to try: DIVINE_PROBES and both sides of each limit a block that names it has."""
    stacks, areas = ({probe[index] for probe in DIVINE_PROBES} for index in (0, 1))
    for block in document.blocks:
        if not block.enabled or not names_divine(block):
            continue
        for found, keyword in ((stacks, "StackSize"), (areas, "AreaLevel")):
            statement = block.condition(keyword)
            for value in statement.values if statement is not None else ():
                if value.isdigit():
                    found.update(max(1, int(value) + side) for side in (-1, 0, 1))
    return [(stack, area) for stack in sorted(stacks) for area in sorted(areas)]


def _divine_actions(document):
    """What the filter does with a Divine Orb: {keyword: values}, one per probe (stack, area); None where it hides."""
    found = []
    for stack, area in _divine_probes(document):
        verdict = evaluate(document, divine_item(stack), area)
        if verdict.shown is False:
            found.append(None)
            continue
        look = {}
        for block in [*verdict.decorators, *([verdict.block] if verdict.block is not None else ())]:
            look.update({action.keyword: action.values for action in block.actions if action.keyword != "Continue"})
        found.append(look)
    return found


def _named_divine(document, stack=1, area=80):
    """(the block that shows a Divine Orb by its name, the action lines the orb gets), (None, ()) without one."""
    verdict = evaluate(document, divine_item(stack), area) if document is not None else None
    block = verdict.block if verdict is not None else None
    if block is None or block.kind == "Hide" or not names_divine(block):
        return None, ()
    look = {}
    for met in (*verdict.decorators, block):
        look.update({line.split()[0]: line for line in _action_lines(document, met)})
    return block, tuple(look.values())


def _divine_fallback(document):
    """The look of a Divine Orb no block shows by its name: FilterBlade's block, where a hiding rule above it has the
    last word; in a filter by someone else what that filter does; else NeverSink's own values."""
    block = divine_block(document)
    if block is not None:
        return tuple(_action_lines(document, block))
    look = _divine_actions(document)[0] if document is not None else None
    return tuple(" ".join((keyword, *values)) for keyword, values in look.items()) if look else DIVINE_ACTIONS


def divine_look(document=None):
    """The action lines of the Divine Orb's look, as this filter shows one in maps: FilterBlade's block, or the one
    the player wrote himself."""
    block, look = _named_divine(document)
    return look if block is not None else _divine_fallback(document)


def divine_lock_lines(document):
    """The lock: the first block of the file, so no rule, colour or price behind it can touch the Divine Orb. More
    than one where the filter gives larger stacks or other areas a look of their own."""
    found = {}
    for stack, area in _divine_probes(document):
        block, look = _named_divine(document, stack, area)
        if block is not None:
            found.setdefault(block.start, (tuple(document.lines[statement.line].strip()
                                                 for statement in block.conditions
                                                 if statement.keyword not in ("Class", "BaseType")), look))
    looks = [found[start] for start in sorted(found)] + [((), _divine_fallback(document))]
    looks = looks[:next(index for index, (limits, _) in enumerate(looks) if not limits) + 1]
    if len({look for _, look in looks}) == 1:
        looks = [((), looks[0][1])]
    lines = []
    for number, (limits, look) in enumerate(looks):
        lines += [f"Show # $type->runbook->lock $tier->divine{number or ''} !{DIVINE_STYLE}",
                  '\tClass == "Stackable Currency"', f'\tBaseType == "{DIVINE}"',
                  *("\t" + line for line in (*limits, *look)), ""]
    return lines


def _divine_lock(document, own_lines, edits):
    """The lock lines a composed filter needs, [] when the source shows its Divine Orb and neither an own rule nor a
    colour (edits) reaches it. A filter by someone else keeps its Divine Orb as it is."""
    rules, probes = parse_filter("\n".join(own_lines) + "\n"), _divine_probes(document)
    touched = any(evaluate(rules, divine_item(stack), area).block is not None for stack, area in probes)
    if not touched and edits:  # a catch-all that shows it, recoloured with the rest
        deciding = [evaluate(document, divine_item(stack), area).block for stack, area in probes]
        touched = any(edits.touches(block) for block in deciding if block is not None)
    if not touched and (divine_block(document) is None
                        or all(_named_divine(document, stack, area)[0] is not None for stack, area in probes)):
        return []
    return divine_lock_lines(document)


# ---------------------------------------------------------------------------------------------- colour sets


@dataclass(frozen=True)
class Palette:
    """A line of the colour menu; what a set does with a filter is poe2_item_filter_styles.STYLES[key]."""
    key: str
    names: tuple[str, str, str]  # de, hybrid, en


# Families as FilterBlade names its styles ("currency_a", "uniques_b", "exotics_btier" ...).
FAMILIES = ("currency", "uniques", "gear", "exotics", "maps", "fragments", "gems", "xeno", "apex", "gold", "utility",
            "other")
FAMILY_NAMES = {
    "currency": ("Währung", "Currency", "Currency"), "uniques": ("Einzigartige", "Uniques", "Uniques"),
    "gear": ("Ausrüstung", "Gear", "Gear"), "exotics": ("Besondere Items", "Exotics", "Exotics"),
    "maps": ("Wegsteine", "Waystones", "Waystones"), "fragments": ("Fragmente", "Fragments", "Fragments"),
    "gems": ("Gemmen", "Gems", "Gems"), "xeno": ("Liga-Items", "League Items", "League items"),
    "apex": ("Spitze", "Top Tier", "Top tier"), "gold": ("Gold", "Gold", "Gold"),
    "utility": ("Sonstiges", "Utility", "Utility"), "other": ("Sonstiges", "Other", "Other"),
}
# FilterBlade's own look comes first and is what a new plan starts with; then Duo, Neon and Velvet (Fabi, 22.12.2026:
# "Behalten: Neon, Duo, Samt · Standard neben FilterBlade: Duo").
PALETTES = {"": Palette("", ("Wie FilterBlade", "Wie FilterBlade", "Like FilterBlade")),
            **{key: Palette(key, style.names) for key, style in STYLES.items()}}


def style_family(style):
    head = style.split("_", 1)[0]
    if head in ("typebased",) and "gem" in style:
        return "gems"
    if head in ("itemproperty", "typebased"):
        return "utility"
    return head if head in FAMILIES else "other"


def _luminance(color):
    r, g, b = (value / 255 for value in color[:3])
    return .2126 * r + .7152 * g + .0722 * b


def style_strength(colors, size=None):
    """How strongly a style stands out, 0 (top: a light background) to 4 (quiet), from its colours alone."""
    background = colors.get("SetBackgroundColor")
    border = colors.get("SetBorderColor")
    text = colors.get("SetTextColor")
    if background and background[3] > 120 and _luminance(background) > .45:
        return 0
    if background and border and background[3] > 200 and max(background[:3]) - min(background[:3]) > 40:
        return 1
    if border and border[3] > 100:
        return 2
    if text and (_luminance(text) > .35 or (size or 0) >= 38):
        return 3
    return 4


# ---------------------------------------------------------------------------------------------- the written filter


def _insert_at(document):
    """Line index before which the Runbook's section goes: the heading block of [[0600]] (or of the first section
    after the Runbook's number, when an export has no [[0600]]), else the first rule."""
    line = document.section_line(ANCHOR_SECTION)
    if line is None:
        later = [start for number, _, start in document.sections if number > SECTION_NUMBER]
        line = min(later) if later else None
    if line is not None:
        while line > 0 and document.lines[line - 1].startswith("#="):
            line -= 1
        return line
    first = next((block.start for block in document.blocks), len(document.lines))
    return first


def insert_place(document):
    """Where the rules stand when the export has no [[0600]]: "" when it has (all as planned), else the number of
    the section they go before, or "top" when the filter has no FilterBlade sections at all. Then earlier sections
    may be reached by the rules, so the pop-up says so."""
    if document is None or document.section_line(ANCHOR_SECTION) is not None:
        return ""
    later = sorted(number for number, _, _ in document.sections if number > SECTION_NUMBER)
    return later[0] if later else "top"


def rule_number(rule):
    return int(rule.id[1:]) if re.fullmatch(r"r\d+", rule.id) else 0


def rule_order(rules):
    """The order the game reads the rules in, the first that fits decides: rules for single bases before rules for
    whole classes (an exception stays one: "all daggers out, but this base"); rules for large stacks before the rest
    ("from 20 like Divine" before "one step up"), the largest first; then the newest first (the player's last word
    counts). The ids keep it when a rule comes back by undo."""
    return sorted(rules, key=lambda rule: (0 if rule.bases else 1, -(rule.min_stack or 0), -rule_number(rule)))


def section_lines(layer, document, edits=None):
    rules = rule_order(rule for rule in layer.rules if rule.enabled and rule_valid(rule))
    bar = "#" + "=" * 111
    lines = [bar, f"# [[{SECTION_NUMBER}]] {SECTION_TITLE}", bar,
             "# Diese Regeln stammen aus dem Buildschmiede Runbook. Es setzt sie bei jedem neuen FilterBlade-Export",
             "# hier wieder ein. Änderungen bitte im Runbook machen, nicht in dieser Datei.", ""]
    for rule in rules:
        rule = with_current_top(rule, document)
        if rule_bases(rule) is None:
            continue
        if rule.kind == "style" and rule.shift:
            for block_lines in shift_blocks(document, rule, edits):
                lines += block_lines + [""]
            continue
        if rule.kind == "style" and look_block(document, rule) is None:
            continue  # the look it takes is gone from this export: the item keeps FilterBlade's own
        lines += rule_lines(rule, look_actions(document, rule, edits)) + [""]
    return lines


def kind_blocks(document, rule):
    """FilterBlade's blocks of the kind a shift rule moves (rule.look names it), that can show its bases: the
    steps of Breach and Simulacrum Splinter by stack size, most prominent first, as the filter lists them."""
    type_path = rule.look.partition("|")[0]
    found = []
    for block in document.blocks if document is not None else ():
        if not block.enabled or block.runbook or block.continues or block.kind == "Hide" \
                or block.type_path != type_path:
            continue
        names = block.names("BaseType")
        if names and not any(base in names for base in rule.bases):
            continue
        found.append(block)
    return found


def shift_blocks(document, rule, edits=None):
    """The blocks of a shift rule: each step of the kind again, for the rule's bases only, with the look the given
    number of steps up (or down, the bottom hides). "Simulacrum Splinter one step up": 3 look like 4, 20 like a
    Divine Orb, Breach Splinter stays (Fabi, 19.12.2026)."""
    blocks = kind_blocks(document, rule)
    if not blocks:
        return []
    anchor = next((block for block in blocks if f"{block.type_path}|{block.tier}" == rule.look), blocks[0])
    steps = look_ladder(document, anchor)
    found = []
    for block in blocks:
        index = step_of(steps, block)
        if index is None:
            continue
        step = steps[max(0, min(len(steps) - 1, index + rule.shift))]
        moved = replace(rule, kind="hide" if step.block is None else "style", style=step.style, shift=0,
                        min_stack=_stack_from(block))
        actions = _action_lines(document, step.block, edits, rule.rarities) if step.block is not None else None
        found.append(rule_lines(moved, actions))
    return found


def build_filter(document, layer, source_name=""):
    """The text of the Runbook's filter: the source with the layer's rules and colours, the Divine Orb untouched."""
    edits = style_edits(document, layer.palette)
    at = _insert_at(document)
    stamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    head = [f"{RUNBOOK_MARK} {source_name or 'Filter'} mit {len([r for r in layer.rules if r.enabled])} eigenen "
            f"Regeln, Farben: {PALETTES.get(layer.palette, PALETTES['']).names[2]}, geschrieben {stamp}",
            "# Quelle: " + (layer.source_path or source_name), ""]
    own = section_lines(layer, document, edits)
    body = _divine_lock(document, own, edits) + edits.lines(document, 0, at) + own + edits.lines(document, at)
    newline = document.newline
    return newline.join(head + body) + newline


def build_in_place(document, layer, sha):
    """(text, the origin of each line) of a local filter with the layer's rules and colours in it, None when it stays as
    it is. sha names its original (poe2_item_filter_files); outside the marks only the colours change lines."""
    own = section_lines(layer, document, edits := style_edits(document, layer.palette))
    ruled = any(OWN_TAG in line for line in own)
    if not ruled and not edits:
        return None
    at = _insert_at(document)
    top = [begin_line(sha, layer.palette, "Regeln und Farben bitte im Runbook ändern, nicht hier"), carried_line(layer), "",
           *_divine_lock(document, own if ruled else [], edits), "", END]
    between = [begin_line(sha, layer.palette), *own, END] if ruled else []
    traced = [*((line, OWN) for line in top), *edits.traced(document, 0, at), *((line, OWN) for line in between),
              *edits.traced(document, at)]
    return as_text([line for line, _ in traced], document), [origin for _, origin in traced]


def output_path(folder, source_name, source_path=None):
    """Where the Runbook writes its filter: next to the game's filters, never over a file it did not write, nor over the
    one it made from another filter of the same name."""
    folder = Path(folder)
    stem = re.sub(r'[<>:"/\\|?*]+', "", source_name).strip() or "Filter"
    for number in range(1, 20):
        suffix = OUTPUT_SUFFIX if number == 1 else f" (Runbook {number})"
        path = folder / f"{stem}{suffix}.filter"
        if not path.exists():
            return path
        try:
            with open(path, "rb") as stream:
                ours = RUNBOOK_MARK.encode() in stream.read(400)
            other = copy_source(path) if ours and source_path is not None else ""
            if ours and (not other or _same_path(other, source_path) or not Path(other).is_file()):
                return path
        except OSError:
            continue
    raise OSError("Kein freier Dateiname für den Runbook-Filter.")


def _same_path(one, other):
    return bool(one and other) and os.path.normcase(str(one)) == os.path.normcase(str(other))


def write_filter(path, text, backups_dir=None):
    """Write the filter (UTF-8, or bytes as they are), keeping the file written before in backups_dir; returns the
    path."""
    path = Path(path)
    if path.exists() and backups_dir is not None:
        backups = Path(backups_dir)
        backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        kept = backups / f"{path.stem}.{stamp}.filter"
        try:
            shutil.copyfile(path, kept)  # without a write protection of the file
        except OSError:
            kept.unlink(missing_ok=True)  # half a copy on a full disk
            raise
        # Exactly this filter's: "Mein.2" has backups of its own beside those of "Mein".
        old = sorted(file for file in backups.iterdir()
                     if re.fullmatch(re.escape(path.stem) + r"\.\d{8}-\d{6}\.filter", file.name))
        for extra in old[:-BACKUPS]:
            try:
                extra.unlink(missing_ok=True)
            except OSError:  # write-protected or in use: an old copy more never keeps the filter from being written
                logging.warning("Itemfilter: Sicherung %s nicht gelöscht.", extra.name, exc_info=True)
    save(path, text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


def source_stamp(source):
    try:
        return f"{source.updated}|{source.path.stat().st_size}|{int(source.path.stat().st_mtime)}"
    except OSError:
        return source.updated


def apply_layer(layer, source, folder, backups_dir=None, document=None, path=None):
    """Read the source, lay the layer over it and write the Runbook's filter beside it (path: the one there is);
    returns (path, document)."""
    document = document or read_filter(source.path)
    layer.source_path = str(source.path)  # the head of the written file names this source
    text = build_filter(document, layer, source.name)
    path = path or output_path(folder, source.name, source.path)
    write_filter(path, text, backups_dir)
    layer.written = str(path)
    layer.copy = digest(text.encode("utf-8"))
    layer.source = source.key
    layer.source_path = str(source.path)
    layer.source_stamp = source_stamp(source)
    return path, document


def apply_in_place(layer, source, files, backups_dir=None):
    """Lay the layer into a local filter itself; returns what takes that back, None when nothing had to change. files:
    the originals kept (poe2_item_filter_files.FilterFiles)."""
    back = files.write(source.path, lambda original: build_in_place(original.document, layer, original.sha),
                       lambda path, raw: write_filter(path, raw, backups_dir))
    layer.written = layer.source_path = str(source.path)
    layer.source = source.key
    layer.source_stamp = _file_stamp(source.path)
    return back


@dataclass
class Target:
    """The filter it is all about: `source` below the rules, and `path`, the file they are written into."""
    source: object  # FilterSource
    path: Path | None  # None for a copy that is still to be written
    in_place: bool  # the source itself, a local filter
    active: bool  # the game reads that very file now
    orphan: bool = False  # the game reads a copy of the Runbook's whose source is gone: it cannot be written anew


def resolve(layer, sources, picked=""):
    """The filter the game has chosen (Target), None without any (`no_choice`): a guess would change a filter nobody
    asked for. Has the game chosen a copy the Runbook wrote, it is about the filter that was made from. picked: the key
    of the filter chosen in the Runbook's own menu."""
    def known(key):
        return next((source for source in sources if source.key == key), None) if key else None

    def at(source):
        if source is None:
            return None
        if source.online:
            copy = next((part["written"] for part in (layer.part(), *reversed(layer.shelf))
                         if part.get("source") == source.key and part.get("written")), None)
            return Target(source, Path(copy) if copy else None, False, active is not None and _same_path(active.path,
                                                                                                         copy))
        return Target(source, source.path, True, source is active)

    active = next((source for source in sources if source.active), None)
    now = None
    if active is not None and not active.runbook:
        now = at(active)
    elif active is not None and not is_plan_file(active.path):
        written = copy_source(active.path)
        part = next((part for part in (layer.part(), *reversed(layer.shelf))
                     if _same_path(part.get("written"), active.path)), {})
        below = next((source for source in sources if not source.runbook and _same_path(source.path, written)), None) \
            or known(part.get("source"))
        now = Target(below, active.path, False, True) if below is not None and not below.runbook else \
            Target(active, active.path, False, True, orphan=True)
    if picked and (chosen := known(picked)) is not None and (now is None or chosen is not now.source):
        return at(chosen)
    return now


def no_choice(sources, name):
    """Why resolve finds no filter: there is none ("no_filter"), the game has chosen none ("none"), one the player built
    in the Runbook ("own") or one that is gone. name: the game's choice (active_filter)."""
    if all(source.runbook for source in sources):
        return "no_filter"
    return "none" if not name else "own" if any(source.active for source in sources) else "gone"


def _file_stamp(path):
    try:
        stat = Path(path).stat()
    except OSError:
        return ""
    return f"{stat.st_size}|{stat.st_mtime_ns}"


def needs_update(layer, source):
    """True when FilterBlade exported or synced anew since the Runbook last wrote the filter."""
    if source is None or not layer.written:
        return False
    if _same_path(layer.written, source.path):
        # Without a stamp the file still has a colour set that is gone (Layer._take).
        return bool(layer.rules or layer.palette or not layer.source_stamp) \
            and _file_stamp(source.path) != layer.source_stamp
    if not Path(layer.written).exists():
        return True
    return source_stamp(source) != layer.source_stamp


def describe_rule(rule, language="de"):
    """A rule in a few words for the list: "Ausblenden: Rüstung/Ausweichwert · Helme, Handschuhe … · bis T4"."""
    from poe2_item_filter import german_class

    german = language == "de"  # Hybrid names items and classes as the English client does
    words = []
    if rule.label:
        return rule.label
    if rule.bases:
        names = [base_info(base)[0] if base_info(base) else base for base in rule.bases] if german else rule.bases
        names = list(dict.fromkeys(names))  # bases of one German name once
        words.append(", ".join(names[:3]) + (" …" if len(names) > 3 else ""))
    elif rule.classes:
        names = [german_class(klass) for klass in rule.classes] if german else rule.classes
        words.append(", ".join(names[:3]) + (" …" if len(names) > 3 else ""))
    if rule.defence:
        words.append(defence_label(rule.defence, language))
    if rule.min_tier and rule.min_tier == rule.max_tier:
        words.append(f"T{rule.min_tier}")
    else:
        if rule.max_tier:
            words.append(f"≤ T{rule.max_tier}")
        if rule.min_tier:
            words.append(f"≥ T{rule.min_tier}")
    if rule.min_stack:
        words.append(("ab {n} Stück", "ab {n} Stück", "from {n}")[language_index(language)].format(n=rule.min_stack))
    if rule.exceptions:
        names = ([base_info(base)[0] if base_info(base) else base for base in rule.exceptions] if german
                 else rule.exceptions)
        names = list(dict.fromkeys(names))
        words.append(("außer ", "außer ", "except ")[language_index(language)] + ", ".join(names[:2])
                     + (" …" if len(names) > 2 else ""))
    return " · ".join(words)


def without_rules(document):
    """The filter without the player's rules: what FilterBlade alone does, in the chosen colours."""
    if document is None:
        return None
    return replace(document, blocks=[block for block in document.blocks if not block.runbook])


def rule_example(rule):
    """An item a rule is about, for its "before → after": its first base, else the best base of its class (of its
    armour type), as a stack or at a tier the rule names."""
    bases = [base for base in rule.bases if base_info(base)]
    if not bases:
        kept = set(rule.keep_bases) | set(rule.exceptions)
        for klass in rule.classes:
            bases += [base for base in bases_of_class(klass) if base not in kept and base_info(base)
                      and (not rule.defence or defence_kind(base) == rule.defence)]
        bases.sort(key=lambda base: -(base_info(base)[2] or 0))
    if not bases:
        return None
    base = bases[0]
    klass = class_of_base(base)
    rarity = rule.rarities[-1] if rule.rarities else ("Currency" if "Currency" in klass or "Gem" in klass
                                                      else "Normal")
    unidentified = rarity in ("Magic", "Rare")
    tier = rule.min_tier or rule.max_tier or (5 if unidentified else None)
    stack = rule.min_stack or 1
    if rule.shift and rule.look:
        found = re.search(r"\|t(\d+)$", rule.look)
        stack = {"t4": 2, "t3": 4, "t2": 8, "t1": 20}.get(f"t{found.group(1)}" if found else "", 1)
    return ItemFacts(item_class=klass, base=base, rarity=rarity, identified=not unidentified, unid_tier=tier,
                     stack_size=stack, item_level=82, resolved=True)


def rule_look_name(rule, language="de"):
    """What a style rule makes its items look like, in a word: "T3", "Divine Orb"; "" for a look without a name."""
    if rule.kind != "style":
        return ""
    if rule.shift:
        return f"{'+' if rule.shift > 0 else '−'}{abs(rule.shift)}"
    if rule.like:
        info = base_info(rule.like)
        return info[0] if info and language == "de" else rule.like
    return step_label(rule.style, rule.look.partition("|")[2])


DEFENCE_LABELS = {
    "ar": ("Rüstung", "Armour", "Armour"), "ev": ("Ausweichwert", "Evasion", "Evasion"),
    "es": ("Energieschild", "Energy Shield", "Energy Shield"),
    "ar_ev": ("Rüstung/Ausweichwert", "Armour/Evasion", "Armour/Evasion"),
    "ar_es": ("Rüstung/Energieschild", "Armour/Energy Shield", "Armour/Energy Shield"),
    "ev_es": ("Ausweichwert/Energieschild", "Evasion/Energy Shield", "Evasion/Energy Shield"),
    "ar_ev_es": ("Rüstung/Ausweichwert/Energieschild", "Armour/Evasion/Energy Shield",
                 "Armour/Evasion/Energy Shield"),
}


def defence_label(defence, language="de"):
    labels = DEFENCE_LABELS.get(defence)
    if not labels:
        return ""
    return labels[{"de": 0, "hybrid": 1}.get(language, 2)]


def class_of_base(base):
    info = base_info(base)
    return class_name(info[1]) if info else ""


# ---------------------------------------------------------------------------------------------- understanding


# What a FilterBlade rule is about, in a few words (type path prefix -> de, hybrid, en). The longest prefix wins.
TYPE_WORDS = {
    "ut->rare": ("Seltene Items nach Tier (nicht identifiziert)", "Rare Items nach Unidentified Tier",
                 "Rare items by unidentified tier"),
    "ut->magic": ("Magische Items nach Tier (nicht identifiziert)", "Magic Items nach Unidentified Tier",
                  "Magic items by unidentified tier"),
    "rr->jewellery": ("Seltener Schmuck nach Basis", "Rare Jewellery nach Base", "Rare jewellery by base"),
    "rr->jewelleryeg": ("Seltener Schmuck ab Gegenstandsstufe 82", "Rare Jewellery ab Item Level 82",
                        "Rare jewellery from item level 82"),
    "rr": ("Seltene Ausrüstung nach Basis", "Rare Gear nach Base", "Rare gear by base"),
    "hidelayer": ("Ausblende-Ebene", "Hide Layer", "Hide layer"),
    "conditionalhide": ("Optionales Ausblenden", "Optionales Hiding", "Optional hiding"),
    "endgame->conditionalhiders": ("Optionales Ausblenden nach Typ", "Optionales Hiding nach Typ",
                                   "Optional hiding by type"),
    "exotic->exceptional": ("Außergewöhnliche Items (Qualität, Sockel)", "Exceptional Items (Quality, Sockets)",
                            "Exceptional items (quality, sockets)"),
    "exoticbases": ("Besondere Basen", "Exotic Bases", "Exotic bases"),
    "exoticmods": ("Besondere Mods", "Exotic Mods", "Exotic mods"),
    "endgame->normalcraft": ("Basen zum Craften", "Crafting Bases", "Crafting bases"),
    "endgame->salvagable": ("Zum Zerlegen", "Salvage", "Salvage"),
    "rare->salvagable": ("Zum Zerlegen", "Salvage", "Salvage"),
    "anyremaining": ("Auffangregel am Ende", "Catch-all am Ende", "Catch-all at the end"),
    "leveling": ("Kampagne", "Kampagne", "Campaign"),
    "currency": ("Währung", "Currency", "Currency"),
    "uniques": ("Einzigartige", "Uniques", "Uniques"),
    "waystones": ("Wegsteine", "Waystones", "Waystones"),
    "gems": ("Gemmen", "Gems", "Gems"),
    "jewels": ("Juwelen", "Jewels", "Jewels"),
    "decorators": ("Hervorhebung", "Decorator", "Decorator"),
    "chancing": ("Basen für die Sphäre der Möglichkeiten", "Bases für den Orb of Chance",
                 "Bases for the Orb of Chance"),
    "endgame->charms": ("Phiolen", "Charms", "Charms"),
    "endgame->flasks": ("Fläschchen", "Flasks", "Flasks"),
    "endgame->jewellery": ("Schmuck nach Basis", "Jewellery nach Base", "Jewellery by base"),
    "exotic->state": ("Doppelt verderbte Items", "Twice Corrupted Items", "Twice corrupted items"),
    "fragments": ("Fragmente", "Fragments", "Fragments"),
    "gold": ("Gold", "Gold", "Gold"),
    "miscmapitemsextra": ("Zugang zu den Prüfungen", "Zugang zu den Trials", "Entry to the trials"),
    "questlikeexception": ("Quest-Gegenstände", "Quest Items", "Quest items"),
    "relics": ("Relikte", "Relics", "Relics"),
    "sockets": ("Sockeleinsätze", "Augments", "Augments"),
    "specialcurrency->wombgifts": ("Fruchtkeime", "Wombgifts", "Wombgifts"),
    "verisium": ("Verisium", "Verisium", "Verisium"),
    "waystone": ("Wegsteine", "Waystones", "Waystones"),
    "runbook->hide": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
    "runbook->show": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
    "runbook->style": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
    "runbook->lock": ("Göttliche Sphäre, bleibt wie in deinem Filter", "Divine Orb, bleibt wie in deinem Filter",
                      "Divine Orb, stays as in your filter"),
    "runbook->rule": ("Deine Einzelregel", "Deine Einzelregel", "Your single rule"),
    "runbook->price": ("Deine Preisgrenze", "Deine Preisgrenze", "Your price limit"),
    "runbook->plan": ("Dein Filter", "Dein Filter", "Your filter"),
}


def language_index(language):
    return {"de": 0, "hybrid": 1}.get(language, 2)


def type_words(type_path, language="de"):
    best = ""
    for prefix in TYPE_WORDS:
        if (type_path == prefix or type_path.startswith(prefix + "->")) and len(prefix) > len(best):
            best = prefix
    if not best:
        # FilterBlade's own tag ("xenotiering") tells a player nothing.
        if type_path:
            return "Sonstige Regel" if language != "en" else "Other rule"
        return "eigene Regel ohne Kennung" if language != "en" else "rule without tag"
    return TYPE_WORDS[best][language_index(language)]


def explain(block, language="de"):
    """(what the rule is about, where it stands) of the deciding block, for the pop-up."""
    if block is None:
        return ("Keine Regel greift: das Spiel zeigt das Item." if language != "en" else
                "No rule applies: the game shows the item."), ""
    where = f"[{block.section}] {block.section_title}" if block.section else ""
    return type_words(block.type_path, language), where


def top_bases(document, klass=""):
    """FilterBlade's best bases (rank A of its rare tiers, T1 of its base lists): the ones the market pays for.
    Only bases of the class, when one is given."""
    found = set()
    for block in document.blocks:
        if block.type_path not in ("ut->rare", "ut->magic", "rr"):
            continue
        if not (re.fullmatch(r"(gear|j)\d+a", block.tier) or block.tier.startswith("t1")):
            continue
        found.update(block.names("BaseType"))
    if klass:
        found = {base for base in found if class_of_base(base) == klass}
    return tuple(sorted(found))


@dataclass
class Choice:
    """One answer the pop-up offers for an item: what the rule would cover, and the rule itself."""
    key: str  # "base", "class", "defence", "show_base", "show_class"
    title: str
    detail: str
    rule: Rule


def choices_for(item, document, language="de", shown=True):
    """What the player may want for an item: hide just its base, its whole class, or every piece of its armour type
    (any tier, FilterBlade's easy mode cannot); or, for an item the filter hides, show it again."""
    from poe2_item_filter import german_class

    index = language_index(language)
    english = index == 2
    klass = item.item_class
    klass_name = klass if language != "de" else german_class(klass)
    info = base_info(item.base)
    base_name = item.base if language != "de" or not info else info[0]
    gear = item.rarity in GEAR_RARITIES
    # A unique's rule stays with uniques; currency, gems and the like have no rarity a filter asks for.
    rarities = GEAR_RARITIES if gear else ("Unique",) if item.rarity == "Unique" else ()
    # The base as the game names it: a base the Runbook does not know would be a name nothing matches. A German
    # name several bases share takes them all, as the player cannot tell them apart.
    bases = (item.base, *getattr(item, "alternatives", ())) if info else ()
    choices = []
    if shown:
        if bases:
            choices.append(Choice("base", ("Nur diese Basis", "Nur diese Base", "Just this base")[index],
                                  base_name, Rule("", bases=bases, rarities=rarities)))
        if klass and gear:
            top = top_bases(document, klass) if klass in WEAPON_CLASSES + ARMOUR_CLASSES + JEWELLERY_CLASSES else ()
            detail = ("jede Basis, jedes Tier", "jede Base, jedes Tier", "every base, every tier")[index]
            choices.append(Choice("class", (f"Alle {klass_name}", f"Alle {klass_name}", f"All {klass_name}")[index],
                                  detail, Rule("", classes=(klass,), rarities=rarities, keep_bases=top)))
        if gear and item.defence and klass in ARMOUR_CLASSES:
            label = defence_label(item.defence, language)
            pieces = ("Helme, Handschuhe, Stiefel, Körperrüstungen, Schilde", "Helmets, Gloves, Boots, Body Armours, "
                      "Shields", "helmets, gloves, boots, body armours, shields")[index]
            choices.append(Choice("defence", (f"Alle {label}-Teile", f"Alle {label}-Teile",
                                              f"All {label} pieces")[index], pieces,
                                  Rule("", classes=ARMOUR_CLASSES, defence=item.defence, rarities=rarities)))
        if klass and gear and bases and klass in WEAPON_CLASSES + ARMOUR_CLASSES + JEWELLERY_CLASSES:
            # Fabi's exception (19.12.2026): the whole class goes, the base in hand stays, by name and for good.
            top = top_bases(document, klass)
            choices.append(Choice("except", ("Alle weg, außer dieser", "Alle weg, außer dieser",
                                             "All out but this one")[index],
                                  (f"{base_name} bleibt", f"{base_name} bleibt", f"{base_name} stays")[index],
                                  Rule("", classes=(klass,), rarities=rarities, exceptions=bases, keep_bases=top)))
    else:
        if bases:
            choices.append(Choice("show_base", ("Diese Basis wieder zeigen", "Diese Base wieder zeigen",
                                                "Show this base again")[index], base_name,
                                  Rule("", kind="show", bases=bases, rarities=rarities)))
        if klass and gear:
            if item.identified or item.rarity == "Normal":
                # No Unidentified Item Tier to ask for: the class comes back in this rarity, every item of it.
                detail = (f"alle {display_rarity(item.rarity, 0)}", f"alle {display_rarity(item.rarity, 1)}",
                          f"every {display_rarity(item.rarity, 2)} one")[index]
                rule = Rule("", kind="show", classes=(klass,), rarities=(item.rarity,))
            else:
                detail = ("ab der gewählten Tierstufe", "ab der gewählten Tier", "from the chosen tier")[index]
                rule = Rule("", kind="show", classes=(klass,), rarities=rarities, min_tier=4)
            choices.append(Choice("show_class", (f"{klass_name} wieder zeigen", f"{klass_name} wieder zeigen",
                                                 f"Show {klass_name} again")[index], detail, rule))
    return choices


def display_rarity(rarity, index):
    """Rarity as the pop-up says it: "normalen", "magischen", "seltenen" (de) or the English word."""
    words = {"Normal": ("normalen", "normalen", "normal"), "Magic": ("magischen", "magischen", "magic"),
             "Rare": ("seltenen", "seltenen", "rare")}
    return words.get(rarity, (rarity, rarity, rarity))[index]


def as_dropped(item):
    """(the item as it lay on the ground, whether that differs from the copy). Magic and rare gear drops
    unidentified, and the filter judges it then. A copy from the inventory after identifying has no Unidentified
    Item Tier, misses every tier rule and fell to FilterBlade's hide layer: the pop-up said "hidden" for items the
    player had just picked up (Fabi, 22.12.2026)."""
    if item.identified and item.rarity in ("Magic", "Rare") and item.item_class in GEAR_CLASSES:
        return replace(item, identified=False, unid_tier=None), True
    return item, False


def tier_outcomes(document, item, area_level=80):
    """{tier: Verdict} for the tiers 1 to 5 of an unidentified magic or rare item: the item copy does not say its
    tier, so the pop-up shows what the filter does at each."""
    from dataclasses import replace

    from poe2_item_filter import evaluate

    if item.identified or item.rarity not in ("Magic", "Rare"):
        return {}
    return {tier: evaluate(document, replace(item, unid_tier=tier), area_level) for tier in range(1, 6)}


# ---------------------------------------------------------------------------------------------- steps of a look


LETTERS = "fedcbas"  # FilterBlade's ranks, quiet to prominent ("exotics_ctier", "currency_a", "apex_stier")
TOP_LIKE = "Divine Orb"  # the top of every ladder: FilterBlade's look of a Divine Orb (Fabi, 19.12.2026)
STACKS = (20, 8, 4, 2)  # FilterBlade's splinter steps, the choice for "from N like Divine" without steps of its own


def style_rank(style):
    """(family, rank) of a FilterBlade style; the rank grows with how much the style stands out. "exotics_ctier" ->
    ("exotics", 3), "fragments_splinter3" -> ("fragments_splinter", -3); a style without a rank stands alone."""
    if not style:
        return "", 0
    found = re.fullmatch(r"(.+?)_([sabcdef])(?:tier)?", style)
    if found:
        return found.group(1), LETTERS.index(found.group(2))
    found = re.fullmatch(r"(.+?)_?(\d+)", style)
    if found:
        return found.group(1), -int(found.group(2))
    return style, 0


def step_label(style, tier=""):
    """The short name of a step: "T3" for FilterBlade's numbered tiers, "C" for its lettered ranks, "" for its other
    marks ("waystone_t15"), which tell a player nothing."""
    found = re.fullmatch(r"t(\d+)", tier or "")
    if found:
        return f"T{found.group(1)}"
    family, rank = style_rank(style)
    if rank < 0:
        return f"T{-rank}"
    if style and family != style:
        return LETTERS[rank].upper()
    return ""


@dataclass
class Step:
    """One look on the ladder of a kind of item: hidden, one of FilterBlade's steps, or the top (Divine Orb)."""
    key: str  # "hide", a style, or "like:<name>"
    label: str
    block: object = None  # the FilterBlade block that carries the look; None: hidden
    stack: int | None = None  # the stack size from which FilterBlade gives it (splinters: from 4)

    @property
    def look(self):
        return f"{self.block.type_path}|{self.block.tier}" if self.block is not None else ""

    @property
    def style(self):
        return self.block.style if self.block is not None else ""


def _stack_from(block):
    statement = block.condition("StackSize") if block is not None else None
    if statement is not None and statement.operator in (">=", ">") and statement.values \
            and statement.values[0].isdigit():
        return int(statement.values[0]) + (1 if statement.operator == ">" else 0)
    return None


def look_ladder(document, block, family_style="", top=TOP_LIKE):
    """The steps of looks of the kind the block belongs to, from hidden to the most prominent, ending with the look
    FilterBlade gives the top currency: what "more" and "less prominent" move along. The block is FilterBlade's own
    for the item; family_style names the kind when FilterBlade hides the item."""
    steps = [Step("hide", "")]
    if document is None:
        return steps
    style = block.style if block is not None and block.kind != "Hide" and not block.runbook else family_style
    family = style_rank(style)[0]
    type_path = block.type_path if block is not None else ""
    found = {}
    for candidate in document.blocks:
        if not candidate.enabled or candidate.runbook or candidate.continues or candidate.kind == "Hide" \
                or not candidate.style or style_rank(candidate.style)[0] != family or not family:
            continue
        old = found.get(candidate.style)
        if old is None or (candidate.type_path == type_path and old.type_path != type_path):
            found[candidate.style] = candidate
    if not found and block is not None and block.kind != "Hide" and not block.runbook:
        found[block.style or f"{block.type_path}|{block.tier}"] = block
    for key, candidate in sorted(found.items(), key=lambda entry: style_rank(entry[1].style)[1]):
        stack = _stack_from(candidate) if candidate.type_path == type_path else None
        steps.append(Step(key, step_label(candidate.style, candidate.tier), candidate, stack))
    best = like_block(document, top)
    if best is not None and best.style not in found:
        steps.append(Step("like:" + top, top, best))
    return steps


def step_of(steps, block):
    """Index of the step a deciding block shows (its style); 0 for a hidden item, None for a look off the ladder."""
    if block is None or block.kind == "Hide":
        return 0
    for index, step in enumerate(steps):
        if step.block is not None and (step.style and step.style == block.style or step.block is block):
            return index
    return None


def stack_steps(document, block):
    """The stack sizes FilterBlade steps this kind by, largest first (splinters: 20, 8, 4, 2); the same for every
    other stack without steps of its own."""
    found = set()
    if document is not None and block is not None:
        for candidate in document.blocks:
            if candidate.enabled and not candidate.runbook and candidate.type_path == block.type_path:
                stack = _stack_from(candidate)
                if stack and stack > 1:
                    found.add(stack)
    return tuple(sorted(found, reverse=True)) or STACKS
