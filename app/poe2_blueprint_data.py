"""What the Blueprint planner's reading view shows: one object per open build, without any window or widget.

The window (poe2_blueprint_window.BlueprintWindow) keeps it as `owner.data` and makes a new one whenever the build, the
language or the player's own character changes. The three tabs only read from here. Everything is worked out on first
use and then kept, every text is already in the reader's language (German client names for "de", English game terms for
"hybrid" and "en"), and every picture is a reference for poe2_build_art.build_icon (Sheet.art takes it as it is; "" for
the few without one) or, for `art`, a name for poe2_blueprint_art.

    data = BlueprintData(plan, key="editor-guide-929", language="hybrid", progress=BlueprintProgress(path))
    data.name, data.author, data.ascendancy        "Archon Djinn · Varashta", "terence_", "Disciple of Varashta"
    data.art                                       "Disciple of Varashta", for poe2_blueprint_art.picture
    data.about()                                   [Section("Build-Idee", ("…",)), Section("Stärken", …)]

Phases. An index is the phase's place in data.phases; the window hands it to the tabs as owner.phase.
    phase = data.phases[3]
    phase.title, phase.level, phase.level_text     "Kelari übernimmt", 21, "ab Level 21"   (level None: no level given)
    phase.variant                                  True for "Handelsvariante mit Ruzhan": another way to end, no step
    phase.short                                    one or two sentences for the page's head
    phase.why, phase.play, phase.quests            tuples of plain paragraphs, () without one
    phase.rotations                                (Rotation("Clear", (RotationStep((Gem, …), "note"), …)), …)
    phase.explanation                              [Section(title, paragraphs)]: the guide's whole text of the phase
    data.stops                                     the timeline: [Stop((0,)), …, Stop((8, 9, 10, 11), variants=True)]
    data.phase_at(24)                              3: the phase for character level 24
    data.following(3)                              4: the step after a phase, None at the end and for a variant

A phase, the setup without phases and the player's own character are all a Setup:
    setup.items["main1"]                           Item(slot="main1", label="Mainhand I", name="Omen Sceptre", …)
      .name .base .rarity .color .icon             "Omen Sceptre", "", "rare", "#ffff77", "assets/items/…"
      .mods                                        (Mod("+1 to Level of all Minion Skills", kind="explicit"), …)
      .properties .requires .level                 ("Spirit: 100",), ("Level 16",), 16
      .goal .priorities                            what the guide looks for: ("Trap-Gem-Level", …)
      .card                                        the ItemCard for poe2_build_items.render_item_card
    setup.skills                                   (Skill(gem=Gem(name="Kelari…", level=9), supports=(Gem, …)), …)
    setup.nodes                                    {"35645": "main", "4739": "asc"}: every allocated passive -> its path
    setup.node("35645")                            Node(id, name, kind="notable", icon, lines=("Minions …",), path)
    setup.stat("life")                             Stat(label="Leben", text="1.234", value=1234, status="partial", …)
    setup.stats("fire", "cold")                    [Stat, …] of the ones that are known

What is new in a phase, against data.before(index), the phase it follows; in the first one that is everything:
    news = data.news(3)
    news.skills                                    (SkillNews(skill, change="new"|"supports", added=(Gem, …)), …)
    news.items                                     (ItemNews(item, before, change="new"|"swap"|"better"), …)
    news.tree                                      TreeChange(added=("…", …), removed=(…), kept=frozenset(…), …)
    news.steps                                     the up to three big things: (Step(id="skill:…", kind="skill"), …)
    news.rest                                      (ItemNews, …) for "only swap it when it is better"
    data.tree_change(2, 3)                         the same TreeChange for any two phases

Ticks, kept per build and phase:
    data.done(3, step.id), data.set_done(3, step.id, True), data.done_count(3)  -> (1, 3); data.phase_done(3) -> False

The player's own character (None without one; poe2_blueprint_match compares it with a phase):
    data.character.name, .level, .items            a Setup like a phase

The ways out of an item (the window opens them: owner.open_trade(item), owner.craft(index, slot)):
    trade_link(item, league)                       the trade site's search for it, "" for one it cannot search
    data.bench(6, "body")                          (base, level, wishes) for the crafting workbench, None without one
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cached_property
import json
import logging
from pathlib import Path
import re

from poe2_blueprint_calc import STAT_NAMES, resolve_stats
from poe2_build_editorial import BUILD_TOPICS, PHASE_TOPICS, WEBSITE_TOPICS, editorial_lines, guide_facts, \
    localized_text, phase_label, plain_guide_text, stage_view
from poe2_build_import_interface import CLASS_LABELS_DE, blank_setup, export_plan, guide_build, import_plans
from poe2_build_items import SECTIONS, item_card, rarity_color
from poe2_build_loadout import SLOTS, resolve_asset, slot_label
from poe2_build_tree_routes import node_effective_record
from poe2_files import replace_file
from poe2_language import pair_text
from poe2_lexicon import catalogue, display_stats
from poe2_spectre import spectre_title, unbound_name
from poe2_tree_versions import planner_tree

MOD_KINDS = ("explicit", "desecrated", "implicit", "enchant", "rune")
WANTED_KINDS = ("explicit", "desecrated")  # what an item is bought for; the base brings the rest
MINOR_SLOTS = re.compile(r"(?:flask|charm|jewel)|(?:life|mana)Flask")
# The gear a phase leads with, the most telling first.
SLOT_WEIGHT = {"main1": 9, "body": 7, "off1": 6, "amulet": 6, "helm": 5, "gloves": 4, "boots": 4, "main2": 4,
               "ring1": 3, "ring2": 3, "belt": 3, "off2": 2}
MAPS_LEVEL = 65  # from the maps on, the campaign's whole resistance penalty counts
MAPS_PENALTY = -60
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=\S)")
SHORT_TEXT = 170  # letters of a phase's text at its head
STEP_COUNT = 3
# As the HUD's build page names them (poe2_companion_ui.ROTATION_TITLES): German, English, hybrid.
SITUATIONS = {"clear": ("Gebiete", "Clear", "Clear"), "boss": ("Boss", "Boss", "Boss")}


def say(language, de, en, hybrid=None):
    """A text in the reader's language; without a third the hybrid view takes the German one with English names."""
    return hybrid if language == "hybrid" and hybrid is not None else pair_text(de, en, language)


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _paragraphs(lines):
    rows = (part.strip() for line in lines if isinstance(line, str) for part in plain_guide_text(line).split("\n"))
    return tuple(dict.fromkeys(row for row in rows if row))


def shorten(text, limit=SHORT_TEXT):
    """The first sentences of a text up to the limit; a single long one ends at a word."""
    kept = ""
    for sentence in SENTENCE.split(" ".join(text.split())):
        if kept and len(kept) + 1 + len(sentence) > limit:
            break
        kept = f"{kept} {sentence}".strip()
    return kept if len(kept) <= limit * 1.3 else kept[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + " …"


@dataclass(frozen=True)
class Section:
    title: str
    paragraphs: tuple


@dataclass(frozen=True)
class Mod:
    """A line of an item: its text in the reader's language and in English, where the numbers and signs come from."""
    text: str
    english: str
    kind: str = "explicit"


@dataclass(frozen=True)
class Item:
    slot: str
    label: str
    name: str
    base: str  # "" when the name is the base
    rarity: str  # normal, magic, rare, unique, …
    icon: str
    mods: tuple = ()
    properties: tuple = ()
    requires: tuple = ()
    level: int | None = None  # the character level it needs
    goal: str = ""
    priorities: tuple = ()
    gear: Mapping = field(default_factory=dict, repr=False, compare=False)  # the plan's own record
    card: object = field(default=None, repr=False, compare=False)

    @property
    def color(self):
        return rarity_color(self.rarity)

    @property
    def minor(self):
        """A flask, charm or jewel: it comes after the gear."""
        return bool(MINOR_SLOTS.match(self.slot))

    @property
    def identity(self):
        gear = self.gear
        return gear.get("unique") or gear.get("base") or self.base or self.name

    @property
    def wanted(self):
        return tuple(mod for mod in self.mods if mod.kind in WANTED_KINDS)


@dataclass(frozen=True)
class Gem:
    id: str
    name: str
    icon: str  # 64 px art
    kind: str  # "skill" or "support"
    level: int | None = None
    quality: int | None = None
    text: str = ""  # what it does
    note: str = ""  # what the guide says about it

    @property
    def level_text(self):
        return f"Level {self.level}" if self.level else ""


@dataclass(frozen=True)
class Skill:
    gem: Gem
    supports: tuple = ()
    sockets: tuple = ()  # supports and skills in their order
    enabled: bool = True
    weapon_set: str = ""  # "I", "II" or "" for both
    granted: tuple = ()  # what grants it, such as an item or a passive
    main: bool = False  # one of the guide's key gems, else the one with the most supports

    @property
    def id(self):
        return self.gem.id

    @property
    def name(self):
        return self.gem.name


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    kind: str  # small, notable, keystone, attribute, jewel, root
    icon: str
    lines: tuple
    path: str = "main"  # main, I, II or asc

    @property
    def big(self):
        return self.kind in ("notable", "keystone")


@dataclass(frozen=True)
class Stat:
    key: str
    label: str
    value: float
    text: str
    status: str  # computed, partial or manual
    cap: float | None = None
    before_penalty: bool = False  # a resistance whose campaign penalty is not in yet


@dataclass(frozen=True)
class RotationStep:
    gems: tuple
    note: str = ""


@dataclass(frozen=True)
class Rotation:
    title: str
    steps: tuple


class Setup:
    """The gear, skills, passives and values of one state of a character."""

    section = None  # the guide's part a phase belongs to ("act1", "end"): a later act's quest rewards do not count yet

    def __init__(self, setup, language, *, level=None, priorities=None, key_gems=()):
        self.raw = {**blank_setup(), **setup}
        self.language, self.level = language, level
        self.stat_priorities = priorities or {}
        # The guide may name a gem by the website's ID.
        self.key_gems = {asset.id for ident in key_gems if (asset := resolve_asset("skill", {"id": ident}, "en"))}
        self._readings = {}

    @property
    def class_name(self):
        name = self.raw.get("className") or ""
        return CLASS_LABELS_DE.get(name, name) if self.language == "de" else name

    @property
    def ascendancy(self):
        name = self.raw.get("ascendancy") or ""
        return catalogue().get("ascendancyLabelsDe", {}).get(name, name) if self.language == "de" else name

    @property
    def art(self):
        """The name of its picture (poe2_blueprint_art): the ascendancy, else the class."""
        return self.raw.get("ascendancy") or self.raw.get("className") or ""

    @cached_property
    def items(self):
        gear = {slot: row for slot, row in _mapping(self.raw.get("gear")).items() if isinstance(row, Mapping)}
        found = {}
        for slot in dict.fromkeys((*SLOTS, *gear)):
            if slot in gear and (item := read_item(slot, gear[slot], self.language, self.stat_priorities)):
                found[slot] = item
        return found

    @cached_property
    def skills(self):
        groups = []
        for row in self.raw.get("gems") or ():
            if not isinstance(row, Mapping) or not (gem := read_gem(row, "skill", self.language)):
                continue
            sockets = tuple(read for socket in row.get("sockets") or () if (read := read_gem(
                socket, "skill" if _mapping(socket).get("kind") == "skill" else "support", self.language)))
            granted = tuple(source["source"] for source in row.get("grantedSources") or ()
                            if isinstance(source, Mapping) and isinstance(source.get("source"), str))
            groups.append(Skill(gem, tuple(each for each in sockets if each.kind == "support"), sockets,
                                row.get("enabled") is not False, str(row.get("weaponSet") or ""), granted,
                                gem.id in self.key_gems))
        if groups and not any(skill.main for skill in groups):
            lead = max(range(len(groups)), key=lambda index: (len(groups[index].supports), -index))
            groups[lead] = Skill(**{**groups[lead].__dict__, "main": True})
        return tuple(groups)

    @cached_property
    def nodes(self):
        """Every allocated passive and its path. A jewel socket the tree does not reach yet is left out."""
        tree, geometry = _mapping(self.raw.get("tree")), planner_tree()["nodes"]
        found = {}
        for path in ("main", "I", "II", "asc"):
            for ident in tree.get(path) or ():
                if geometry.get(str(ident), {}).get("kind") != "root":
                    found.setdefault(str(ident), path)
        loose = [ident for ident in found if geometry.get(ident, {}).get("kind") == "jewel" and not any(
            link in found for link in _links(ident))]
        for ident in loose:
            del found[ident]
        return found

    def node(self, ident):
        ident = str(ident)
        record = node_effective_record(ident, self.raw)
        icon = record.get("atlasIcon", -1)
        lines = display_stats(record.get("stats", ()), self.language, german=record.get("statsDe") or (),
                              hybrid=record.get("statsHybrid") or ())
        return Node(ident, (record.get("de") if self.language == "de" else None) or record.get("name") or ident,
                    planner_tree()["nodes"].get(ident, {}).get("kind", "small"),
                    f"tree/{icon}" if isinstance(icon, int) and icon >= 0 else "", tuple(lines),
                    self.nodes.get(ident, "main"))

    def reading(self, weapon_set=1):
        """The whole result of the calculator (poe2_blueprint_calc.resolve_stats) for a weapon set."""
        if weapon_set not in self._readings:
            setup = reckoned(self.raw, self.level)
            if self.section:
                setup["phaseSection"] = self.section
            self._readings[weapon_set] = resolve_stats(setup, weapon_set)
        return self._readings[weapon_set]

    def stat(self, key, weapon_set=1):
        """A value of the calculator, None while it is unknown."""
        result = self.reading(weapon_set)
        value = result["display"].get(key)
        if key not in STAT_NAMES or not isinstance(value, (int, float)) or isinstance(value, bool):
            return None
        de, en, unit = STAT_NAMES[key]
        resist = result["resists"].get(key) or {}
        return Stat(key, say(self.language, de, en, en), value, number_text(value, self.language) + unit,
                    result["status"].get(key, "partial"), resist.get("cap"), bool(resist.get("beforePenalty")))

    def stats(self, *keys, weapon_set=1):
        return [stat for key in keys if (stat := self.stat(key, weapon_set))]


def reckoned(setup, level):
    """The setup as the calculator reads it, here and in the editor: at the phase's level, where the setup names none of
    its own, and with the gear the phase shows, whether or not its level is there yet."""
    plan = _mapping(setup.get("blueprintPlan"))
    known = _mapping(plan.get("calculation"))
    calculation = dict(known)
    if level and not known.get("level"):
        calculation["level"] = level
    if (calculation.get("level") or 0) >= MAPS_LEVEL and known.get("penalty") is None:
        calculation["penalty"] = MAPS_PENALTY
    calculation.setdefault("previewEquipment", True)
    return {**setup, "blueprintPlan": {**plan, "calculation": calculation}}


def number_text(value, language):
    """1234.5 -> "1.234,5" in German views, "1,234.5" in English ones."""
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) and not value.is_integer() \
        else f"{int(value):,}"
    return text if language == "en" else text.translate(str.maketrans(",.", ".,"))


def _links(ident):
    """The neighbours of a passive in both directions."""
    global _NEIGHBOURS
    nodes = planner_tree()["nodes"]
    if _NEIGHBOURS is None or _NEIGHBOURS[0] is not nodes:
        found = {}
        for one, row in nodes.items():
            for other in map(str, row.get("links") or ()):
                found.setdefault(one, set()).add(other)
                found.setdefault(other, set()).add(one)
        _NEIGHBOURS = nodes, found
    return _NEIGHBOURS[1].get(ident, ())


_NEIGHBOURS = None


def read_item(slot, gear, language, stat_priorities=None):
    """An Item from a plan's gear record; None for an empty place without a wish."""
    card = item_card(gear, language)
    english = card if language != "de" else item_card(gear, "en")
    goal = " ".join(plain_guide_text(gear.get(key)) for key in ("goal", "mod") if plain_guide_text(gear.get(key)))
    if not card.title and not goal:
        return None
    lines, source = _sections(card), _sections(english)
    mods = []
    for kind in MOD_KINDS:
        shown, plain = lines.get(kind, ()), source.get(kind, ())
        if len(plain) != len(shown):
            plain = shown
        mods.extend(Mod(text, line, kind) for text, line in zip(shown, plain))
    requires = lines.get("requirements", ())
    level = next((int(match[1]) for line in source.get("requirements", ())
                  if (match := re.match(r"Level (\d+)", line))), None)
    interval = gear.get("levelInterval")
    if level is None and isinstance(interval, (list, tuple)) and interval and type(interval[0]) is int:
        level = interval[0] if interval[0] > 1 else None
    rarity = card.rarity
    if rarity == "unknown":
        # A copy without its rarity line: as many modifiers as only a rare item has make it one.
        count = sum(mod.kind in WANTED_KINDS for mod in mods)
        rarity = "rare" if count > 2 else "magic" if count else "normal"
    wanted = tuple(text for row in (stat_priorities or {}).get(slot) or () if isinstance(row, Mapping)
                   and (text := localized_text(row, "text", _wish_language(row, language))))
    return Item(slot, slot_label(slot, language), card.title or goal, card.base, rarity, card.icon or "", tuple(mods),
                tuple(lines.get("properties", ())), tuple(requires), level, goal, wanted, gear, card)


def _wish_language(row, language):
    """The hybrid view names modifiers in English. Many a guide only repeats its German wish there."""
    variants = _mapping(row.get("textI18n"))
    german = variants.get("hybrid") in (None, variants.get("de"))
    return "en" if language == "hybrid" and german and variants.get("en") else language


def _sections(card):
    """An ItemCard's lines by the key of their section."""
    keys = {label: key for key, labels in SECTIONS.items() for label in labels}
    return {keys.get(heading, heading): lines for heading, lines in card.sections}


def read_gem(entry, kind, language):
    """A Gem from a plan's record or bare ID, None without one."""
    row = entry if isinstance(entry, Mapping) else {"id": entry}
    ident = row.get("id") if isinstance(row.get("id"), str) else ""
    ref = _mapping(row.get("overlayRef"))
    asset = resolve_asset(kind, {"id": ident}, language) if ident else None
    if (asset is None or asset.record is None) and ref:
        asset = resolve_asset(kind, ref, language) or asset
    if asset is None or not (asset.name or ident):
        return None
    name = asset.name or ident
    if kind == "skill":
        name = spectre_title(catalogue(), asset.id, row.get("monster"), language) or unbound_name(name)
    numbers = {key: row[key] for key in ("level", "quality") if type(row.get(key)) is int}
    record = _mapping(asset.record)
    text = record.get("description")
    if isinstance(text, Mapping):
        # "hybrid" is the German text with English names; the reading view keeps to the English client there.
        order = {"en": ("en",), "hybrid": ("en", "hybrid", "de")}.get(language, ("de", "en"))
        text = next((text[each] for each in order if text.get(each)), "")
    return Gem(asset.id or ident, name, asset.icon, kind, text=text if isinstance(text, str) else "",
               note=plain_guide_text(ref.get("note")), **numbers)


class Phase(Setup):
    """One step of the guide, or the whole setup of a build without phases (index 0 as well)."""

    def __init__(self, build, index, stage, plan, language):
        self.index, self.stage, self.plan = index, stage, plan
        level = stage["min_level"] if not stage.get("manual_phase") and 1 <= stage["min_level"] <= 100 else None
        super().__init__(plan["setup"], language, level=level, priorities=stage.get("statPriorities"),
                         key_gems=stage.get("keyGems") or ())
        self.build = build
        self.id = stage["id"]
        self.section = plan.get("guideSection")
        self.variant = plan.get("guidePath") == "variant"

    @property
    def title(self):
        return phase_label({**self.plan, "range": ""}, self.language) or say(self.language, "Ohne Namen", "Untitled")

    @property
    def range(self):
        """The guide's own words, such as "Akt 1 · Level 6–21"."""
        return self.plan.get("range") or ""

    @property
    def level_text(self):
        return say(self.language, f"ab Level {self.level}", f"from level {self.level}") if self.level else ""

    @cached_property
    def view(self):
        return stage_view(self.stage, self.language)

    @cached_property
    def short(self):
        now = plain_guide_text(self.stage.get("nowNote"))
        for text in (now, *(line for key in ("nextSteps", "playstyle", "why") for line in self.view[key])):
            if text and (kept := shorten(text)):
                return kept
        return ""

    @cached_property
    def why(self):
        return _paragraphs(self.view["why"])

    @cached_property
    def play(self):
        return _paragraphs(self.view["playstyle"])

    @cached_property
    def quests(self):
        return _paragraphs(self.view["quests"])

    @cached_property
    def rotations(self):
        found = []
        for situation, steps in (self.stage.get("rotations") or {}).items():
            rows = tuple(RotationStep(tuple(filter(None, (read_gem(ident, "skill", self.language)
                                                          for ident in step["skills"]))),
                                      localized_text(step, "note", self.language)) for step in steps)
            found.append(Rotation(say(self.language, *SITUATIONS.get(situation, (situation, situation))), rows))
        return tuple(found)

    @cached_property
    def explanation(self):
        """Everything the guide writes about this phase, each text once."""
        blocks = [Section(row["title"] or say(self.language, *_topic(row["topic"])), _paragraphs([row["text"]]))
                  for row in self.stage.get("guideBlocks") or ()]
        titled = {line for block in blocks for line in block.paragraphs}
        found = []
        intro = tuple(line for line in _paragraphs([self.stage.get("nowNote") or "", *self.view["nextSteps"]])
                      if line not in titled)
        if intro:
            found.append(Section(say(self.language, *PHASE_TOPICS["next"]), intro))
        for key in ("playstyle", "why", "skills", "craft", "passives", "quests"):
            lines = tuple(line for line in _paragraphs(self.view[key]) if line not in titled and line not in intro)
            if lines:
                found.append(Section(say(self.language, *_topic(key)), lines))
        advice = [localized_text(self.stage["setAdvice"], each, self.language) for each in ("I", "II")
                  if each in self.stage.get("setAdvice", ())]
        if any(advice):
            found.append(Section("Weapon Sets" if self.language != "de" else "Waffensets",
                                 tuple(filter(None, advice))))
        return found + [block for block in blocks if block.paragraphs]


def _topic(key):
    return PHASE_TOPICS[{"nextSteps": "next", "skills": "gems", "craft": "gear", "passives": "tree"}.get(key, key)]


class Character(Setup):
    """The player's own character as last read in."""

    def __init__(self, plan, language, saved_at=None):
        calculation = _mapping(_mapping(plan.get("blueprintPlan")).get("calculation"))
        level = plan.get("sourceLevel") or calculation.get("level")
        super().__init__(plan, language, level=level if type(level) is int else None)
        self.plan, self.name, self.saved_at = plan, plan.get("name") or "", saved_at


@dataclass(frozen=True)
class SkillNews:
    skill: Skill
    change: str  # "new", "supports", "prepare" (in the build but still switched off) or "gone"
    added: tuple = ()  # its new supports
    removed: tuple = ()


@dataclass(frozen=True)
class ItemNews:
    item: Item
    before: Item | None
    change: str  # "new" for a place that was empty, "swap" for another base or unique, "better" for other modifiers


@dataclass(frozen=True)
class TreeChange:
    """The passives of two phases: added in the order they connect, removed, and the ones that stay."""
    added: tuple
    removed: tuple
    kept: frozenset
    ascendancy: tuple  # the added ones in the ascendancy, also in `added`
    goals: tuple  # Node: the new keystones and notables, what the phase runs towards
    lost: tuple  # Node: the notables given back
    points: int = 0  # to set outside the ascendancy, which has points of its own
    returned: int = 0  # to take back there

    def __bool__(self):
        return bool(self.added or self.removed)


@dataclass(frozen=True)
class Step:
    id: str
    kind: str  # "skill", "tree" or "gear"
    news: object  # SkillNews, TreeChange or ItemNews


@dataclass(frozen=True)
class News:
    skills: tuple = ()
    gone: tuple = ()  # SkillNews: the skills that leave the build or are switched off
    items: tuple = ()
    tree: TreeChange | None = None
    steps: tuple = ()
    rest: tuple = ()


@dataclass(frozen=True)
class Stop:
    """A place on the timeline: one phase, or all variants at its end as one."""
    phases: tuple
    variants: bool = False


class BlueprintData:
    def __init__(self, build, *, key=None, language="de", progress=None, character=None):
        self.build, self.language, self.progress = build, language, progress
        self.key = key or build.get("id") or ""
        self.guide = guide_build(self.key, build)
        plans = build.get("phases") or [{"id": "setup", "name": build.get("name") or "", "setup": build}]
        self.phases = tuple(Phase(self, index, stage, plan, language)
                            for index, (stage, plan) in enumerate(zip(self.guide["stages"], plans)))
        self._mark_variants()
        self.character = Character(character, language) if isinstance(character, Mapping) else character
        self._news, self._changes = {}, {}

    # The build ---------------------------------------------------------------------------------------------------

    @property
    def name(self):
        return self.build.get("name") or ""

    @property
    def author(self):
        return self.guide.get("author") or ""

    @property
    def lead(self):
        """The phase that stands for the whole build: the last one that names an ascendancy."""
        return next((phase for phase in reversed(self.phases) if phase.raw.get("ascendancy")), self.phases[-1])

    @property
    def ascendancy(self):
        return self.lead.ascendancy or self.lead.class_name

    @property
    def art(self):
        return self.build.get("ascendancy") or self.lead.art or self.build.get("className") or ""

    @property
    def empty(self):
        """Nothing in it yet, as in a new blank plan."""
        return all(not phase.items and not phase.raw.get("gems") and not phase.nodes for phase in self.phases)

    @property
    def level_text(self):
        levels = [phase.level for phase in self.phases if phase.level]
        if not levels:
            return ""
        if min(levels) == max(levels):
            return f"Level {levels[0]}"
        return say(self.language, f"Level {min(levels)} bis {max(levels)}", f"Level {min(levels)} to {max(levels)}")

    def about(self):
        """What the guide says about the build as a whole."""
        found = [Section(say(self.language, *BUILD_TOPICS[key]), lines) for key in WEBSITE_TOPICS
                 if (lines := _paragraphs(editorial_lines(self.build, key, self.language)))]
        facts = guide_facts(self.build, self.language)
        if notes := plain_guide_text(self.build.get("classNotes")):
            found.append(Section(self.ascendancy, _paragraphs([notes])))
        if facts:
            found.append(Section(say(self.language, "Auf einen Blick", "At a glance"), tuple(facts.values())))
        return found

    # Phases ------------------------------------------------------------------------------------------------------

    def _mark_variants(self):
        """Phases without a level behind at least two with one are other ways to end the build, not steps."""
        if sum(phase.level is not None for phase in self.phases) >= 2:
            for phase in self.phases[1:]:
                phase.variant = phase.variant or phase.level is None

    @cached_property
    def stops(self):
        steps = [Stop((phase.index,)) for phase in self.phases if not phase.variant]
        others = tuple(phase.index for phase in self.phases if phase.variant)
        return [*steps, *([Stop(others, True)] if others else [])]

    def index_of(self, phase_id):
        return next((phase.index for phase in self.phases if phase.id == phase_id), None)

    def phase_at(self, level):
        """The step a character of this level is in."""
        steps = [phase for phase in self.phases if not phase.variant] or list(self.phases)
        return max((phase for phase in steps if (phase.level or 1) <= (level or 1)),
                   key=lambda phase: phase.level or 1, default=steps[0]).index

    def before(self, index):
        """The phase this one follows, None for the first: a variant follows the last step below its level."""
        phase = self.phases[index]
        if index == 0:
            return None
        if phase.variant:
            base = next((row.index for row in self.phases if row.id == phase.plan.get("guideBaseId")), None)
            if base is not None:
                return base
            limit = phase.level or 101
            steps = [row for row in self.phases if not row.variant and (row.level or 1) < limit]
            return max(steps, key=lambda row: row.level or 1, default=self.phases[0]).index
        return max((row.index for row in self.phases[:index] if not row.variant), default=None)

    def following(self, index):
        """The step after a phase, None at the end and for a variant."""
        if self.phases[index].variant:
            return None
        return next((phase.index for phase in self.phases[index + 1:] if not phase.variant), None)

    # News of a phase ---------------------------------------------------------------------------------------------

    def news(self, index):
        if index not in self._news:
            self._news[index] = self._read_news(index, self.before(index))
        return self._news[index]

    def _read_news(self, index, since):
        now, old = self.phases[index], self.phases[since] if since is not None else None
        skills, gone = skill_news(old.skills if old else (), now.skills)
        items = item_news(old.items if old else {}, now.items)
        tree, steps = self.tree_change(since, index), []
        if skills:
            steps.append(Step(f"skill:{skills[0].skill.id}", "skill", skills[0]))
        if tree:
            steps.append(Step("tree", "tree", tree))
        lead = self._leading_items(index, items)
        steps += [Step(f"item:{row.item.slot}", "gear", row) for row in lead[:1]]
        # A phase without one of the three kinds shows more of the others, unless everything in it is new.
        spare = [] if old is None else [
                 *(Step(f"skill:{row.skill.id}", "skill", row) for row in (skills[1:] if skills else gone)),
                 *(Step(f"item:{row.item.slot}", "gear", row) for row in lead[1:])]
        steps = tuple((steps + spare)[:STEP_COUNT])
        shown = {step.news.item.slot for step in steps if step.kind == "gear"}
        return News(skills, gone, items, tree, steps, tuple(row for row in lead if row.item.slot not in shown))

    def _leading_items(self, index, items):
        """The items the phase leads with first: what the guide marks for an upgrade, uniques, the weapon."""
        purposes = self.phases[index].stage.get("gearPriority") or {}
        change = {"new": 1, "swap": 1, "better": 0}

        def weight(row):
            item = row.item
            return (not item.minor, purposes.get(item.slot) == "upgrade", change[row.change],
                    SLOT_WEIGHT.get(item.slot, 0) + 3 * (item.rarity == "unique"))
        return sorted(items, key=weight, reverse=True)

    def tree_change(self, since, index):
        if (since, index) not in self._changes:
            old = self.phases[since].nodes if since is not None else {}
            self._changes[since, index] = tree_change(old, self.phases[index], self.phases[since or 0])
        return self._changes[since, index]

    # Ticks -------------------------------------------------------------------------------------------------------

    def done(self, index, step):
        return bool(self.progress and step in self.progress.ticks(self.key, self.phases[index].id))

    def set_done(self, index, step, value=True):
        if self.progress:
            self.progress.tick(self.key, self.phases[index].id, step, value)

    def done_count(self, index):
        """(ticked, all) of the phase's big steps."""
        steps = self.news(index).steps
        return sum(self.done(index, step.id) for step in steps), len(steps)

    def phase_done(self, index):
        ticked, count = self.done_count(index)
        return bool(count) and ticked == count

    # Ways out of an item -----------------------------------------------------------------------------------------

    def bench(self, index, slot):
        """(base, level, wishes) for CraftingWindow.take_goal, None for an item the workbench cannot start."""
        import poe2_crafting_engine as engine
        from poe2_build_gear_ui import bench_base

        phase, db = self.phases[index], engine.bench()
        item = phase.items.get(slot)
        if item is None or item.rarity == "unique":
            return None
        base = bench_base(db, item.gear.get("base") or item.name)
        if not base:
            return None
        level = max(phase.level or 1, db.bases[base].get("dropLevel") or 1)
        blank, wishes = engine.new_item(base, level, db), []
        wanted = [(row.get("textI18n") or {}).get("en") or row.get("text") or ""
                  for row in phase.stat_priorities.get(slot) or () if isinstance(row, Mapping)]
        for line in wanted or [mod.english for mod in item.wanted]:
            ident = engine.guide_wish(blank, db, line) if line else None
            if ident and ident not in wishes:
                wishes.append(ident)
        return base, level, tuple(wishes)


def skill_news(old, now):
    """The skills that are new, have new supports or can be prepared, the leading one first, and the ones that go.
    A skill a phase lists switched off is not in use yet: it is new in the phase that turns it on."""
    def counted(skills):
        seen, found = Counter(), {}
        for skill in skills:
            found[skill.id, seen[skill.id]] = skill
            seen[skill.id] += 1
        return found

    before, after, found = counted(old), counted(now), []
    for key, skill in after.items():
        known = before.get(key)
        had = {gem.id for gem in known.supports} if known else set()
        added = tuple(gem for gem in skill.supports if gem.id not in had)
        if not skill.enabled:
            if known is None or added and not known.enabled:
                found.append(SkillNews(skill, "prepare", added))
        elif known is None or not known.enabled:
            found.append(SkillNews(skill, "new", skill.supports))
        elif added:
            has = {gem.id for gem in skill.supports}
            found.append(SkillNews(skill, "supports", added, tuple(gem for gem in known.supports if gem.id not in has)))
    order = ("new", "supports", "prepare")
    found.sort(key=lambda row: (order.index(row.change), not row.skill.main, -len(row.skill.supports)))
    gone = tuple(SkillNews(skill, "gone") for key, skill in before.items()
                 if skill.enabled and not (key in after and after[key].enabled))
    return tuple(found), gone


def item_news(old, now):
    """The slots whose item changes. Rings and charms count wherever they sit: two that only trade places are no
    news, one that stays keeps its item before."""
    found, before_of = [], {**old, **_moved(old, now, "ring"), **_moved(old, now, "charm")}
    for slot, item in now.items():
        before = before_of.get(slot)
        if before is None:
            found.append(ItemNews(item, None, "new"))
        elif before.identity != item.identity:
            found.append(ItemNews(item, before, "swap"))
        elif {mod.english for mod in item.wanted} - {mod.english for mod in before.wanted}:
            found.append(ItemNews(item, before, "better"))
    return tuple(found)


def _moved(old, now, group):
    """{slot: the item before} for the interchangeable places of a group: the same item first, then the same place."""
    free = {slot: item for slot, item in old.items() if slot.startswith(group)}
    found = {slot: None for slot in now if slot.startswith(group)}
    rules = (lambda slot, own: slot == own and now[slot].identity == free[own].identity,
             lambda slot, own: now[slot].identity == free[own].identity, lambda slot, own: slot == own,
             lambda slot, own: True)
    for rule in rules:
        for slot in found:
            if found[slot] is None and (own := next((own for own in free if rule(slot, own)), None)):
                found[slot] = free.pop(own)
    return found


def _spent(paths):
    """The passive points of allocated nodes, by their path: the two weapon sets each have points of their own, so one
    point for the first and one for the second set come together."""
    count = Counter(paths)
    return count["main"] + max(count["I"], count["II"])


def tree_change(old, phase, before):
    """The TreeChange from the passives `old` to the ones of `phase`; `before` names the ones given back."""
    now = phase.nodes
    added = _in_order([ident for ident in now if ident not in old], {ident for ident in now if ident in old})
    removed = tuple(ident for ident in old if ident not in now)
    goals = [phase.node(ident) for ident in added]
    lost = [before.node(ident) for ident in removed]
    return TreeChange(added, removed, frozenset(ident for ident in now if ident in old),
                      tuple(ident for ident in added if now[ident] == "asc"),
                      tuple(sorted((node for node in goals if node.big), key=lambda node: node.kind != "keystone")),
                      tuple(node for node in lost if node.big), _spent(now[ident] for ident in added),
                      _spent(old[ident] for ident in removed))


def _in_order(fresh, reached):
    """New passives as they can be allocated: each next to one that is already there."""
    fresh, geometry, order = list(fresh), planner_tree(), []
    reached = set(reached) | {str(row.get("root")) for row in geometry["classes"].values()} \
        | set(map(str, geometry["ascRoots"].values()))
    while fresh:
        ready = [ident for ident in fresh if any(link in reached for link in _links(ident))] or fresh
        order += ready
        reached.update(ready)
        fresh = [ident for ident in fresh if ident not in reached]
    return tuple(order)


def trade_link(item, league, app=None):
    """The trade site's search for an item of the guide: a unique by its name, else its base's class and its few most
    telling modifiers a little below the guide's roll. "" for one the site cannot search."""
    from poe2_item_actions import market_trade_type, market_trade_url, trade_item, trade_url
    from poe2_trade_interest import interest
    from poe2_trade_site import trade_site_url

    try:
        listing = trade_item(item.gear)
        if listing is None or not hasattr(listing, "filters"):
            return ""
        if not listing.category and not listing.unique:
            # A class the search does not know yet, such as the traps of 1.0: every item of this base.
            query = {"status": {"option": "securable"}, "type": market_trade_type(item.gear.get("base") or item.name)}
            return trade_site_url(market_trade_url(league, {"query": query, "sort": {"price": "asc"}}), app)
        rows = [row for row in listing.filters if row.selected and row.group != "equipment"]
        rows.sort(key=lambda row: -interest(listing.category, row.text))
        chosen = () if listing.unique else {row.id for row in rows[:4]}
        # A charm is bought for what sets it off, and that is its base.
        exact = True if listing.category == "flask.charm" and not listing.unique else None
        return trade_site_url(trade_url(listing, league, chosen, 70, exact_base=exact,
                                        minimums=_small_minimums(rows[:4])), app)
    except (KeyError, TypeError, ValueError):
        logging.info("Kein Trade-Link für %s", item.name, exc_info=True)
        return ""


def _small_minimums(rows):
    """{filter: lowest value} for the small numbers, where 70 percent would be half: "+4 to Level of …" stays 4."""
    found = {}
    for row in rows:
        value = float(row.value or 0)
        if 0 < value < 10 and value.is_integer():
            found[row.id] = int(value) - (value > 3 and "level of" not in row.text.casefold())
    return found


class BlueprintProgress:
    """What the reading view keeps: ticks and the last phase of each build, and the player's own character.

    Both files lie beside the saved builds, not in them: ticking a step never changes a plan."""

    def __init__(self, folder):
        self.path = Path(folder) / "blueprint-progress.json"
        self.character_path = Path(folder) / "blueprint-character.json"
        self.character_trouble = ""  # why there is no own character though its file exists: "locked" or "broken"
        self.builds, self.locked = self._read()

    def _read(self):
        """(the builds of the file, whether it is locked). A broken file is moved aside, a locked one stays."""
        from poe2_item_filter_rules import load_saved

        data, trouble, _kept = load_saved(self.path, aside=True, what="Blueprint-Planer")
        builds = (data or {}).get("builds")
        if trouble or data is not None and not isinstance(builds, dict):
            logging.error("Blueprint-Fortschritt nicht lesbar (%s).", trouble or "Inhalt")
        rows = builds.items() if isinstance(builds, dict) else ()
        return {key: row for key, row in rows if isinstance(row, dict)}, trouble == "locked"

    def _catch_up(self):
        """The file was locked when the window opened (a virus scanner, a sync): what it holds goes under what was
        done since. False while it still is, so nothing is written over it."""
        if not self.locked:
            return True
        rows, self.locked = self._read()
        if self.locked:
            return False
        for key, new in self.builds.items():
            old = rows.setdefault(key, {})
            ticks = {**_mapping(old.get("ticks"))}
            for phase, steps in _mapping(new.get("ticks")).items():
                before = ticks.get(phase)
                ticks[phase] = list(dict.fromkeys([*(before if isinstance(before, list) else ()), *steps]))
            old.update(new)
            if ticks:
                old["ticks"] = ticks
        self.builds = rows
        return True

    def save(self):
        if not self._catch_up():
            return  # load_saved has logged it; the next change tries again
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_bytes(json.dumps({"version": 1, "builds": self.builds}, ensure_ascii=False,
                                             indent=1).encode("utf-8"))
            replace_file(temporary, self.path)
        except OSError:
            logging.exception("Blueprint-Fortschritt konnte nicht gespeichert werden.")

    def _row(self, key):
        return self.builds.setdefault(key, {})

    def ticks(self, key, phase_id):
        rows = _mapping(_mapping(self.builds.get(key)).get("ticks")).get(phase_id)
        return rows if isinstance(rows, list) else []

    def tick(self, key, phase_id, step, value=True):
        rows = [row for row in self.ticks(key, phase_id) if row != step] + ([step] if value else [])
        ticks = self._row(key).setdefault("ticks", {})
        ticks[phase_id] = rows
        if not rows:
            del ticks[phase_id]
        self.save()

    def phase(self, key):
        """The phase the build was last read at."""
        return _mapping(self.builds.get(key)).get("phase")

    def visit(self, key, phase_id):
        """Remembers the phase; the build read last leads the start page, after a restart, too."""
        self._row(key).update(phase=phase_id, opened=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self.save()

    def opened(self, key):
        return _mapping(self.builds.get(key)).get("opened") or ""

    def adopt(self, old, new):
        """A guide saved as an own copy takes its ticks along."""
        if old in self.builds and new and old != new and new not in self.builds:
            self.builds[new] = deepcopy(self.builds[old])
            self.save()

    def forget(self, key):
        if self.builds.pop(key, None) is not None:
            self.save()

    def character(self):
        """The plan of the player's own character, None without one (character_trouble says why, if there is a file)."""
        from poe2_item_filter_rules import load_saved

        data, self.character_trouble, _kept = load_saved(self.character_path, what="Blueprint-Planer")
        try:
            return import_plans(self.character_path)[0] if data is not None else None
        except (OSError, ValueError, IndexError) as error:
            self.character_trouble = "locked" if isinstance(error, OSError) else "broken"
            logging.exception("Der eigene Charakter ist nicht lesbar.")
            return None

    def save_character(self, plan):
        """Writes the own character and notes the import in its history (poe2_character), whose answer it returns:
        "first", "progress", "same" or "other". Not over a file nobody could read so far: a locked one raises OSError, a
        broken one is moved aside first."""
        from poe2_character import note_import
        from poe2_item_filter_rules import put_aside

        old = self.character()
        if self.character_trouble == "locked":
            raise PermissionError(f"{self.character_path.name} ist gesperrt.")
        at = datetime.fromtimestamp(self.character_path.stat().st_mtime, timezone.utc) if old else None
        if self.character_trouble == "broken" and self.character_path.is_file():
            put_aside(self.character_path)
        self.character_trouble = ""
        self.character_path.parent.mkdir(parents=True, exist_ok=True)
        export_plan(plan, self.character_path)
        return note_import(self.character_path.parent, plan, old, at)

    def forget_character(self):
        """Removes it with its history."""
        from poe2_character import forget_history

        self.character_path.unlink(missing_ok=True)
        forget_history(self.character_path.parent)
