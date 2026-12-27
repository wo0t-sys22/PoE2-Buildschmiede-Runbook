"""Atlas skill tree of PoE 2 1.0 without Tk: data, allocation, summary, rating and goal suggestions.

The tree comes from poe2_atlas_tree.json (tools/import_atlas_tree.py: PoE2DB's tree with the client's names and
conditions). An allocation is the set of picked nodes plus the option picked on each choice node. Its dict form,
{"version": "1.0", "nodes": [...], "choices": {node: option}}, is what a build guide can carry as its Atlas tree.
Points of the league trees (Breach, Delirium, ...) are separate from the Atlas points, so goals and ratings look at
the Atlas tree itself.

The player's own tree lives in the Runbook preferences under PREFERENCE ({"version", "goal", "subtree", "mine"});
saved_allocation() reads it back and region_bonuses() says what it does in one Atlas region, for the map card.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re

from poe2_language import display_label


DATA_PATH = Path(__file__).with_name("poe2_atlas_tree.json")
FORMAT_VERSION = "1.0"
MAIN_TREE = "atlas"
# As the tabs of the game's Atlas stand (feedback on the 2.3 beta, 24.12.2026).
TREE_ORDER = ("atlas", "breach", "expedition", "delirium", "ritual", "abyss", "temple")
# A choice node whose own line only asks for a pick: the picked option is its whole effect.
PROMPT = re.compile(r"^(Select|Wählt)\b")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
CHOICE_LABEL = ("Wahl", "Wahl", "Choice")
LEVEL_TEXT = ("Gilt für Gebiete der Stufe {0}+", "Applies to Level {0}+ Areas", "Applies to Level {0}+ Areas")
# The preference that keeps the player's own tree (poe2_atlas_tree_ui.AtlasTreeState.to_dict()).
PREFERENCE = "atlas_tree"
# Atlas regions named as in the map tips (shared-data/map-tips.v1.json, poe2_map_tips.REGION_LABELS), found by the
# biome word of the client's English lines: "Select a bonus within Grass Areas", "... Strongboxes in Mountain Areas".
BIOME_REGIONS = {"Desert": "Desert", "Forest": "Forest", "Grass": "Grassland", "Mountain": "Mountains",
                 "Swamp": "Swamp", "Water": "Water"}
REGION_LINE = re.compile(r"\b(?:within|in) (Desert|Forest|Grass|Mountain|Swamp|Water) Areas\b")


def game_language(language):
    """Game texts in the language's client: German for de, English for hybrid and en."""
    return "de" if language == "de" else "en"


class AtlasTree:
    """The exported tree: nodes with position, links, names, stats, choices and conditions."""

    def __init__(self, data):
        self.source = data.get("source", {})
        self.patch = self.source.get("patch", "")
        self.trees = data["trees"]
        self.nodes = data["nodes"]
        self.frames = data.get("frames", {})
        self.curves = {tuple(key.split("-")): tuple(value) for key, value in data.get("curves", {}).items()}
        self.starts = {tree: info["start"] for tree, info in self.trees.items()}
        self.start_ids = frozenset(self.starts.values())
        self.links = {ident: tuple(node.get("links", ())) for ident, node in self.nodes.items()}
        self.biomes = {}
        for ident, node in self.nodes.items():
            if match := REGION_LINE.search(" ".join(node.get("stats", {}).get("en", ()))):
                self.biomes[ident] = match.group(1)
        self.regions = {ident: BIOME_REGIONS[biome] for ident, biome in self.biomes.items()}
        # The points one can spend at most in a sub-tree: every node but its start.
        self.sizes = {tree: sum(1 for ident in self.members(tree) if ident not in self.start_ids)
                      for tree in self.trees}
        self.main_size = self.sizes.get(MAIN_TREE, 0)

    def tree_of(self, ident):
        return self.nodes[ident]["tree"]

    def size(self, tree=MAIN_TREE):
        return self.sizes.get(tree, 0)

    def members(self, tree):
        return [ident for ident, node in self.nodes.items() if node["tree"] == tree]

    def edges(self, tree):
        """Each link of a sub-tree once, as (lower, higher) in string order like the curve keys."""
        return sorted({(ident, other) if ident < other else (other, ident)
                       for ident in self.members(tree) for other in self.links[ident]})

    def tree_name(self, tree, language):
        return self.trees[tree]["name"][game_language(language)]

    def name(self, ident, language):
        node = self.nodes[ident]
        if ident in self.start_ids:
            return self.tree_name(node["tree"], language)
        return node["name"].get(game_language(language)) or node["name"]["en"]

    def choice(self, ident, option):
        if option is None:
            return None
        return next((entry for entry in self.nodes[ident].get("choices", ()) if entry["id"] == str(option)), None)

    def option_text(self, ident, option, language):
        entry = self.choice(ident, option)
        if entry is None:
            return ""
        return " / ".join(entry["stats"].get(game_language(language)) or entry["stats"]["en"])

    def region(self, ident):
        """The Atlas region a node works in ("Grassland", "Mountains", ...) as the map tips name it, else None."""
        return self.regions.get(ident)

    def group(self, ident):
        """The map tips' group of a region's mastery ("mountain-mastery"); None for other nodes."""
        if ident not in self.biomes or not self.nodes[ident].get("choices"):
            return None
        return f"{self.biomes[ident].lower()}-mastery"

    def conditions(self, ident, language):
        """The node's area level and requirement lines, in the client's wording."""
        node = self.nodes[ident]
        lines = []
        if node.get("level"):
            lines.append(display_label(LEVEL_TEXT, language).format(node["level"]))
        if requires := node.get("requires"):
            lines.append(requires.get(game_language(language)) or requires["en"])
        return lines

    def path(self, allocated, target):
        """The nodes to add, from the allocation outwards, so that target reaches its start; None if it cannot."""
        tree = self.tree_of(target)
        start = self.starts[tree]
        if target in allocated or target == start:
            return []
        sources = {start} | {ident for ident in allocated if self.nodes[ident]["tree"] == tree}
        previous = {target: None}
        queue = deque([target])
        while queue:
            ident = queue.popleft()
            for other in self.links[ident]:
                if other in previous:
                    continue
                if other in sources:
                    steps = []
                    while ident is not None:
                        steps.append(ident)
                        ident = previous[ident]
                    return steps
                previous[other] = ident
                queue.append(other)
        return None

    def paths_from(self, allocated, tree):
        """The shortest way from the allocation (or the start) to every other node of a sub-tree, outwards."""
        sources = {self.starts[tree]} | {ident for ident in allocated if self.nodes[ident]["tree"] == tree}
        previous = dict.fromkeys(sources)
        queue = deque(sorted(sources, key=int))
        while queue:
            ident = queue.popleft()
            for other in self.links[ident]:
                if other not in previous:
                    previous[other] = ident
                    queue.append(other)
        paths = {}
        for target in previous:
            if target in sources:
                continue
            steps, ident = [], target
            while ident not in sources:
                steps.append(ident)
                ident = previous[ident]
            paths[target] = steps[::-1]
        return paths

    def connected(self, allocated):
        """The allocated nodes that still reach their start through allocated nodes."""
        keep = set()
        for start in self.starts.values():
            stack = [start]
            while stack:
                for other in self.links[stack.pop()]:
                    if other in allocated and other not in keep:
                        keep.add(other)
                        stack.append(other)
        return keep

    def route(self, allocated, targets, tree=MAIN_TREE):
        """Allocated nodes on the way from the start to the targets, the targets included."""
        start = self.starts[tree]
        previous = {start: None}
        queue = deque([start])
        while queue:
            ident = queue.popleft()
            for other in self.links[ident]:
                if other in allocated and other not in previous:
                    previous[other] = ident
                    queue.append(other)
        on = set()
        for target in targets:
            ident = target if target in previous else None
            while ident is not None and ident != start and ident not in on:
                on.add(ident)
                ident = previous[ident]
        return on


@lru_cache(maxsize=2)
def load_tree(path=DATA_PATH):
    return AtlasTree(json.loads(Path(path).read_text(encoding="utf-8")))


class AtlasAllocation:
    """Picked nodes and options. Start nodes are always there and never listed."""

    def __init__(self, tree, nodes=(), choices=None):
        self.tree = tree
        wanted = {str(ident) for ident in nodes} & tree.nodes.keys()
        self.nodes = tree.connected(wanted - tree.start_ids)
        self.choices = {}
        for ident, option in (choices or {}).items():
            ident = str(ident)
            if ident in self.nodes and tree.choice(ident, option):
                self.choices[ident] = str(option)

    @classmethod
    def from_dict(cls, tree, data):
        """An allocation from its dict form; unknown or cut off nodes fall away."""
        if not isinstance(data, dict):
            return cls(tree)
        nodes = data.get("nodes")
        choices = data.get("choices")
        return cls(tree, nodes if isinstance(nodes, (list, tuple)) else (),
                   choices if isinstance(choices, dict) else None)

    def to_dict(self):
        return {"version": FORMAT_VERSION, "nodes": sorted(self.nodes, key=int),
                "choices": {ident: self.choices[ident] for ident in sorted(self.choices, key=int)}}

    def copy(self):
        return AtlasAllocation(self.tree, self.nodes, self.choices)

    def __eq__(self, other):
        return isinstance(other, AtlasAllocation) and (self.nodes, self.choices) == (other.nodes, other.choices)

    def allocate(self, ident):
        """Pick a node with the shortest way to it; returns the added nodes."""
        if ident in self.tree.start_ids:
            return []
        steps = self.tree.path(self.nodes, ident) or []
        self.nodes.update(steps)
        return steps

    def deallocate(self, ident):
        """Drop a node and every node that only reached the start through it; returns the dropped nodes."""
        if ident not in self.nodes:
            return []
        keep = self.tree.connected(self.nodes - {ident})
        dropped = self.nodes - keep
        self.nodes = keep
        for gone in dropped:
            self.choices.pop(gone, None)
        return sorted(dropped, key=int)

    def toggle(self, ident):
        return self.deallocate(ident) if ident in self.nodes else self.allocate(ident)

    def choose(self, ident, option):
        """Pick an option of a choice node, allocating the node first; None clears the pick."""
        if option is None:
            self.choices.pop(ident, None)
            return
        if self.tree.choice(ident, option) is None:
            raise ValueError(f"{ident} hat keine Wahl {option}.")
        if ident not in self.nodes:
            self.allocate(ident)
        if ident in self.nodes:
            self.choices[ident] = str(option)

    def clear(self, tree=None):
        if tree is None:
            self.nodes, self.choices = set(), {}
            return
        self.nodes = {ident for ident in self.nodes if self.tree.tree_of(ident) != tree}
        self.choices = {ident: option for ident, option in self.choices.items() if ident in self.nodes}

    def spent(self, tree=None):
        if tree is None:
            return len(self.nodes)
        return sum(1 for ident in self.nodes if self.tree.tree_of(ident) == tree)

    def spent_by_tree(self):
        return {tree: count for tree in TREE_ORDER if (count := self.spent(tree))}

    def open_choices(self):
        return sorted((ident for ident in self.nodes
                       if self.tree.nodes[ident].get("choices") and ident not in self.choices), key=int)

    def ordered(self):
        """Allocated nodes, the Atlas tree first, then the league trees."""
        rank = {tree: index for index, tree in enumerate(TREE_ORDER)}
        return sorted(self.nodes, key=lambda ident: (rank.get(self.tree.tree_of(ident), 99), int(ident)))


def saved_allocation(saved, tree=None):
    """The player's own Atlas from the preference PREFERENCE, or None while nothing is picked."""
    if not isinstance(saved, dict):
        return None
    allocation = AtlasAllocation.from_dict(tree or load_tree(), saved.get("mine"))
    return allocation if allocation.nodes else None


@dataclass(frozen=True)
class RegionBonus:
    """A picked node that works in one Atlas region: its game lines, the picked option and the area level."""

    node: str
    name: str
    lines: tuple
    option: str | None
    group: str | None
    level: int | None


def region_bonuses(allocation, region, language):
    """What an allocation does in a region ("Mountains"): its masteries with their pick and its adepts.

    A mastery without a pick has no lines. The map card can find its tips by `group` and the option's lines.
    """
    tree = allocation.tree
    game = game_language(language)
    bonuses = []
    for ident in allocation.ordered():
        if tree.region(ident) != region:
            continue
        node = tree.nodes[ident]
        option = allocation.choices.get(ident)
        if node.get("choices"):
            entry = tree.choice(ident, option)
            lines = tuple(entry["stats"].get(game) or entry["stats"]["en"]) if entry else ()
        else:
            lines = tuple(node["stats"].get(game) or node["stats"]["en"])
        bonuses.append(RegionBonus(ident, tree.name(ident, language), lines, option, tree.group(ident),
                                   node.get("level")))
    return bonuses


def node_lines(tree, ident, language, option=None):
    """What a node does: its lines, a choice node's prompt replaced by the picked option.

    A prompt such as "Select a bonus within Grass Areas" names where the option works, so the option keeps the
    node's name. Options of nodes with their own lines ("Strength", "Weapons") follow as "Wahl: ...".
    """
    node = tree.nodes[ident]
    stats = node.get("stats", {})
    game = game_language(language)
    lines = list(stats.get(game) or stats.get("en") or ())
    if not node.get("choices"):
        return lines
    english = stats.get("en", ())
    prompts = {index for index, line in enumerate(english) if PROMPT.match(line)}
    kept = [line for index, line in enumerate(lines) if index not in prompts and not PROMPT.match(line)]
    entry = tree.choice(ident, option)
    if entry is None:
        return kept
    picked = entry["stats"].get(game) or entry["stats"]["en"]
    if prompts:
        name = tree.name(ident, language)
        return kept + [f"{line} ({name})" for line in picked]
    return kept + [f"{display_label(CHOICE_LABEL, language)}: {line}" for line in picked]


@dataclass(frozen=True)
class SummedLine:
    text: str
    count: int
    nodes: tuple


def _number(value, separator):
    text = str(round(value)) if abs(value - round(value)) < 1e-9 else f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", separator)


def summed_lines(allocation, language, tree=None):
    """All lines of the allocation; lines that differ only in their numbers add up, as the game adds them."""
    groups = {}
    for ident in allocation.ordered():
        if tree is not None and allocation.tree.tree_of(ident) != tree:
            continue
        for line in node_lines(allocation.tree, ident, language, allocation.choices.get(ident)):
            template = NUMBER.sub("#", line)
            values = [float(number.replace(",", ".")) for number in NUMBER.findall(line)]
            if template not in groups:
                separator = "," if any("," in number for number in NUMBER.findall(line)) else "."
                groups[template] = [values, [ident], separator]
                continue
            group = groups[template]
            group[0] = [first + second for first, second in zip(group[0], values)]
            if ident not in group[1]:
                group[1].append(ident)
    result = []
    for template, (values, nodes, separator) in groups.items():
        numbers = iter(_number(value, separator) for value in values)
        result.append(SummedLine(re.sub("#", lambda _: next(numbers), template), len(nodes), tuple(nodes)))
    # Lines that several nodes add up to come first: they are what the allocation stacks.
    return sorted(result, key=lambda line: line.count == 1)


def line_changes(before, after, language, tree=None):
    """What another allocation does differently, in numbers: [(kind, text)] with "more"/"less" ("10 → 15 % mehr …"),
    "new" and "gone" for a whole line; the changed numbers first."""
    old, new = ({NUMBER.sub("#", line.text): line.text for line in summed_lines(allocation, language, tree)}
                for allocation in (before, after))
    changes = []
    for template in [*old, *(each for each in new if each not in old)]:
        first, second = old.get(template), new.get(template)
        if first == second:
            continue
        if second is None or first is None:
            changes.append(("gone" if second is None else "new", first or second))
            continue
        pairs = list(zip(NUMBER.findall(first), NUMBER.findall(second)))
        values = iter(one if one == other else f"{one} → {other}" for one, other in pairs)
        rises = sum(float(other.replace(",", ".")) - float(one.replace(",", ".")) for one, other in pairs) > 0
        changes.append(("more" if rises else "less", re.sub("#", lambda _: next(values), template)))
    order = ("less", "more", "gone", "new")
    return sorted(changes, key=lambda change: order.index(change[0]))


@dataclass(frozen=True)
class Tag:
    key: str
    labels: tuple
    pattern: re.Pattern


def _tag(key, labels, pattern):
    return Tag(key, labels, re.compile(pattern))


# Searched in the English lines; the labels are the clients' words.
TAGS = (
    _tag("currency", ("Währung", "Currency", "Currency"), r"Currenc|\bOrbs?\b"),
    _tag("rarity", ("Seltenheit", "Rarity", "Rarity"), r"Rarity"),
    _tag("waystones", ("Wegsteine", "Waystones", "Waystones"), r"Waystone"),
    _tag("tablets", ("Tafeln", "Tablets", "Tablets"), r"Tablet"),
    _tag("runes", ("Runen", "Runes", "Runes"), r"Runes found"),
    _tag("strongboxes", ("Tresore", "Strongboxes", "Strongboxes"), r"Strongbox"),
    _tag("essences", ("Essenzen", "Essences", "Essences"), r"Essence"),
    _tag("exiles", ("Abtrünnige Verbannte", "Rogue Exiles", "Rogue Exiles"), r"Rogue Exile"),
    _tag("exceptional", ("Außergewöhnliche Gegenstände", "Exceptional Items", "Exceptional Items"), r"Exceptional"),
    _tag("monsters", ("Mehr Monster", "Mehr Monster", "More monsters"),
         r"Pack Size|increased (Magic|Rare) Monsters|Additional Rare Monster|Duplicated|additional packs?\b"
         r"|number of Monster Packs"),
    _tag("experience", ("Erfahrung", "Experience", "Experience"), r"Experience"),
    _tag("shrines", ("Schreine", "Shrines", "Shrines"), r"Shrine"),
    _tag("spirits", ("Azmeri-Geister", "Azmeri Spirits", "Azmeri Spirits"), r"Azmeri|Spirit"),
    _tag("circles", ("Beschwörungskreise", "Summoning Circles", "Summoning Circles"), r"Summoning Circle"),
    _tag("gems", ("Gemmen", "Gems", "Gems"), r"Uncut Gems|Lineage Support"),
    _tag("uniques", ("Einzigartige Gegenstände", "Unique Items", "Unique Items"), r"(?i)unique items?\b|uniques"),
    _tag("gold", ("Gold", "Gold", "Gold"), r"\bGold\b"),
    _tag("bosses", ("Kartenbosse", "Map Bosses", "Map Bosses"), r"Map Boss|Citadel Boss"),
    _tag("cities", ("Städte", "Cities", "Cities"), r"\bCit(y|ies)\b"),
    _tag("corruption", ("Verderbtheit", "Corruption", "Corruption"), r"Corrupt"),
    _tag("difficulty", ("Schlagkraft", "Effectiveness", "Effectiveness"), r"Effectiveness of|Toughness"),
)
TAG_BY_KEY = {tag.key: tag for tag in TAGS}


def node_tags(tree, ident, option=None):
    text = "\n".join(node_lines(tree, ident, "en", option))
    return [tag.key for tag in TAGS if tag.pattern.search(text)]


def tags(allocation, language, limit=6):
    """The Atlas tree's topics by how many picked nodes touch them, then each league tree with points."""
    tree = allocation.tree
    counts = {}
    for ident in allocation.ordered():
        if tree.tree_of(ident) == MAIN_TREE:
            for key in node_tags(tree, ident, allocation.choices.get(ident)):
                counts[key] = counts.get(key, 0) + 1
    order = {tag.key: index for index, tag in enumerate(TAGS)}
    ranked = sorted(counts, key=lambda key: (-counts[key], order[key]))[:limit]
    result = [(key, display_label(TAG_BY_KEY[key].labels, language), counts[key]) for key in ranked]
    for league, count in allocation.spent_by_tree().items():
        if league != MAIN_TREE:
            result.append((league, tree.tree_name(league, language), count))
    return result


@dataclass(frozen=True)
class Key:
    """A node a goal wants; `accept` lists the fitting options of a choice node, the first is suggested."""
    node: str
    accept: tuple = ()
    weight: int = 1


@dataclass(frozen=True)
class Goal:
    key: str
    labels: tuple
    topics: tuple
    summaries: tuple
    keys: tuple
    tags: tuple
    tree: str = MAIN_TREE
    icon: str = ""  # an art reference of the Runbook's packs
    links: tuple = ()  # (kind, target) pairs: where the goal goes on in the Runbook
    avoid: tuple = ()  # nodes that harm the goal: no plan of it takes them, not even with every point
    last: tuple = ()  # nodes that harm it for now: a plan takes them with its very last points


GOALS = (
    Goal("currency", ("Währung", "Currency", "Currency"), ("Währung", "Currency", "currency"),
         ("Sphären werden aufgewertet, Chaossphären fallen als Erhabene Sphären, mehr Seltenheit.",
          "Orbs werden upgegradet, Chaos Orbs droppen als Exalted Orbs, mehr Rarity.",
          "Orbs get upgraded, Chaos Orbs drop as Exalted Orbs, more Rarity."),
         (Key("717", ("65034",), 3), Key("49430", ("12379",), 3), Key("2427", ("4779",), 2),
          Key("16758", ("5320",), 2), Key("64838", ("33563",)), Key("59620"), Key("21512"), Key("46509"),
          Key("56668")),
         ("currency", "rarity"), icon="currency/currency-1f071f03b48ff6c2.webp"),
    Goal("runes", ("Runen", "Runes", "Runes"), ("Runen", "Runes", "runes"),
         ("60 % mehr Runen in Gebirgs-Gebieten, mehr und bessere Tresore. Tresore können zusätzliche Runen "
          "enthalten.",
          "60% mehr Runes in Mountain Areas, mehr und bessere Strongboxes. Strongboxes können additional Runes "
          "enthalten.",
          "60% more Runes in Mountain areas, more and better Strongboxes. Strongboxes can contain additional Runes."),
         (Key("39795", ("45476",), 3), Key("17096", (), 2), Key("9153", (), 2), Key("55675", ("45262",), 2),
          Key("36527", ("14326",)), Key("40290"), Key("58856"), Key("50672"), Key("30270", ("16403",))),
         ("runes", "strongboxes"),
         icon="currency/b9f1f49236aaf5f75cb5d893415aab073c1b23c1606648663eb757f4738584aa.webp"),
    Goal("bases", ("Gute Basen", "Gute Bases", "Good bases"), ("gute Basen", "gute Bases", "good bases"),
         ("Waffen und Rüstungen als außergewöhnliche Gegenstände, Abtrünnige Verbannte und Tresore mit passenden "
          "Attributen.",
          "Weapons und Armour als Exceptional Items, Rogue Exiles und Strongboxes mit passenden Attributes.",
          "Weapons and Armour as Exceptional Items, Rogue Exiles and Strongboxes with matching attributes."),
         (Key("58273", (), 3), Key("16378", (), 2), Key("28472"), Key("29194"),
          Key("8652", ("28522", "34252", "9847")), Key("1242", ("51374", "45812", "22093")), Key("1963"),
          Key("8064")),
         ("exceptional", "exiles"), icon="topics/gear-sceptre.webp"),
    Goal("levelling", ("Schnell leveln", "Schnell leveln", "Fast levelling"),
         ("schnelles Leveln", "schnelles Leveln", "fast levelling"),
         ("Mehr Monster pro Map: größere Gruppen, mehr magische und seltene Monster, Erfahrung von "
          "Schrein-Verehrern.",
          "Mehr Monster pro Map: mehr Pack Size, mehr Magic und Rare Monsters, Experience von Shrine Worshippers.",
          "More monsters per map: bigger packs, more Magic and Rare Monsters, Experience from Shrine Worshippers."),
         (Key("16758", ("56435",), 3), Key("49430", ("43214",), 2), Key("52474", ("2338",), 2), Key("23851"),
          Key("46509"), Key("35678", ("53792",)), Key("39067"), Key("62781"), Key("5401", ("58023",))),
         ("monsters", "experience"), icon="atlas/tree/52"),
    Goal("waystones", ("Wegsteine", "Waystones", "Waystones"), ("Wegsteine", "Waystones", "waystones"),
         ("Mehr Wegsteine von Kartenbossen, Abtrünnige Verbannte droppen zusätzliche Wegsteine.",
          "Mehr Waystones von Map Bosses, Rogue Exiles droppen additional Waystones.",
          "More Waystones from Map Bosses, Rogue Exiles drop additional Waystones."),
         (Key("58273", (), 2), Key("23851"), Key("46509"), Key("1621"), Key("59620"), Key("21512"),
          Key("1963")),
         ("waystones",), icon="topics/waystones.webp"),
    Goal("tablets", ("Tafeln", "Tablets", "Tablets"), ("Tafeln", "Tablets", "tablets"),
         ("Mehr Tafeln, dazu Aufseher- und Bestrahlte Wegbereitertafeln und seltene Tafeln.",
          "Mehr Tablets, dazu Overseer und Irradiated Precursor Tablets und Rare Tablets.",
          "More Tablets, plus Overseer and Irradiated Precursor Tablets and rare Tablets."),
         (Key("39795", ("33167",), 3), Key("59620"), Key("21512"), Key("25768"), Key("1621"), Key("23851"),
          Key("23554"), Key("58273")),
         ("tablets",), icon="atlas/tablet-generic.webp"),
    Goal("essences", ("Essenzen", "Essences", "Essences"), ("Essenzen", "Essences", "essences"),
         ("Mehr Essenzen, zusätzliche Essenzen auf Monstern, mehr Perfekte Essenzen.",
          "Mehr Essences, additional Essences auf Monstern, mehr Perfect Essences.",
          "More Essences, extra Essences on monsters, more Perfect Essences."),
         (Key("10745", (), 3), Key("53033", (), 2), Key("35292", (), 2), Key("53605"),
          Key("55675", ("55244",), 2), Key("32649", ("10577",)), Key("17073"), Key("62587", ("48130",)),
          Key("63810", ("44036", "19189", "25867", "40217", "19943", "20541", "11305", "46407")),
          Key("26988", ("3847", "61637", "6806", "41202", "26213", "47094", "21630"))),
         ("essences",), icon="currency/currency-d2afe5cf8ea2296f.webp"),
    # Two large parts of the tree had no goal (Fabi, 23.12.2026: are all there, and the best ones?).
    Goal("bosses", ("Kartenbosse", "Map Bosses", "Map Bosses"), ("Kartenbosse", "Map Bosses", "Map Bosses"),
         ("Kartenbosse lassen mehr und seltenere Gegenstände fallen, dazu mehr mächtige Kartenbosse und Bosse, die "
          "seltene Monster ersetzen.",
          "Map Bosses droppen mehr und bessere Items, dazu mehr Powerful Map Bosses und Bosse, die Rare Monsters "
          "ersetzen.",
          "Map Bosses drop more and rarer items, plus more Powerful Map Bosses and bosses in place of Rare "
          "Monsters."),
         (Key("1621", (), 3), Key("56668", (), 3), Key("26077", (), 2), Key("9735", (), 2), Key("28472"),
          Key("23554")),
         ("bosses",), icon="atlas/tablet-overseer.webp"),
    Goal("spirits", ("Azmeri-Geister", "Azmeri Spirits", "Azmeri Spirits"),
         ("Azmeri-Geister", "Azmeri Spirits", "Azmeri Spirits"),
         ("Deutlich mehr und stärkere Azmeri-Geister. Besessene Monster lassen öfter Götzen und Riten der Passage "
          "fallen.",
          "Deutlich mehr und stärkere Azmeri Spirits. Possessed Monsters droppen öfter Idols und Rites of Passage.",
          "Far more and stronger Azmeri Spirits. Possessed Monsters drop Idols and Rites of Passage more often."),
         (Key("38378", (), 3), Key("9447", (), 3), Key("47897", (), 2), Key("55675", ("3229",), 2),
          Key("47296", (), 2), Key("26531", ("28601",)), Key("36527", ("26814",)), Key("62781"), Key("41094")),
         ("spirits",), icon="atlas/tree/37"),
)
GOAL_BY_KEY = {goal.key: goal for goal in GOALS}
# The planning mode in the goal row: no goal, one plans the tree freely. The game's pencil (FourIconEdit from the
# client, app/poe2_ui_art.zip); the treasure map before looked like Expedition (Fabi, 18.12.2026).
EXPLORE_ICON = "ui/edit.png"


def _keys(nodes, weight=1):
    return tuple(Key(ident, (), weight) for ident in nodes)


# The small nodes of the league trees: one stat each, many of them.
WOMBGIFT_NODES = ("1686", "2691", "12042", "12119", "24392", "28090", "28372", "29987")
HIVEBLOOD_NODES = ("4050", "13553", "17695", "18365", "24877", "25547", "52664", "56019")
MIRROR_NODES = ("317", "2479", "10544", "10793", "15334", "16491", "17779", "22753", "35619", "36773", "45796",
                "52982", "55157", "56053", "61491", "62149")
TRIBUTE_NODES = ("5933", "7074", "7610", "10989", "13672", "14783", "18492", "21690", "26782", "27231", "31048",
                 "31156", "33010", "37467", "40563", "43314", "56566", "63372")
LOGBOOK_NODES = ("5892", "9360", "9419", "17995", "18339", "18733", "22997", "37138", "45535", "53148", "62418",
                 "63183")
DESTABILISATION_NODES = ("9667", "14166", "16576", "18741", "24536", "28832", "29154", "46849", "50279", "56570",
                         "57157", "57669", "59707", "60900", "62081", "62361", "64039", "65378")
# What else the full Temple tree of the snake holds. The Lost Architect (1126) stays out: it comes last, once the
# temple stands (Fubgun, 24.12.2026). Loyal Gatekeepers (20479) comes by itself; named here it tied the snake to the
# Atlas goal Essences.
TEMPLE_REST_NODES = ("13222", "16211", "18154", "20160", "20973", "32210", "40651", "48293", "56804")
DEPTH_NODES = ("3240", "4414", "13563", "13784", "15399", "15444", "26230", "34344", "35886", "39054", "49887",
               "53378", "57107", "59654", "59726", "62471", "62943")


def _league(tree, key, labels, topics, summaries, keys, icon, links=(), avoid=(), last=()):
    return Goal(key, labels, topics, summaries, keys, (), tree, icon, links, avoid, last)


# Goals of the league trees, each from its nodes' own lines in the client (1.0.0c): the weight says how much a node
# does for the goal. Small nodes of the goal's kind count one each.
LEAGUE_GOALS = (
    _league("breach", "breach-wombgifts", ("Fruchtkeime", "Wombgifts", "Wombgifts"),
            ("Fruchtkeime", "Wombgifts", "Wombgifts"),
            ("5 % mehr Fruchtkeime je kleinem Knoten, Zuchtprogramm für die Sorte, die du brauchst, und mit Moment des "
             "Risikos Fruchtkeime eine Stufe höher.",
             "5 % mehr Wombgifts pro Small Node, Breeding Program für deine Sorte und mit Moment of Risk Wombgifts "
             "ein Level höher.",
             "5% more Wombgifts per small node, Breeding Program for the kind you need and, with Moment of Risk, "
             "Wombgifts a level higher."),
            (Key("4871", ("52600", "52614", "57255", "48081"), 3), Key("53394", (), 2), *_keys(WOMBGIFT_NODES)),
            "currency/d6031f2db33e95d0f11f8e6092eaf70617a7452c12ba85ad4a41d2ba058c2f76.webp"),
    _league("breach", "breach-hiveblood", ("Schwarmblut", "Hiveblood", "Hiveblood"),
            ("Schwarmblut", "Hiveblood", "Hiveblood"),
            ("5 % mehr Schwarmblut je kleinem Knoten, eine zusätzliche Welle in Riss-Schwärmen und 10 % Chance auf "
             "einen weiteren Schwarm.",
             "5 % mehr Hiveblood pro Small Node, eine zusätzliche Welle in Breach Hives und 10 % Chance auf einen "
             "weiteren Hive.",
             "5% more Hiveblood per small node, an extra wave in Breach Hives and a 10% chance of another Hive."),
            (Key("63540", (), 3), Key("7110", (), 2), Key("24869"), Key("24620", ("42637",)),
             *_keys(HIVEBLOOD_NODES)),
            "currency/currency-6b2a4155b1227449.webp"),
    _league("breach", "breach-genesis", ("Genesis-Währung", "Genesis Currency", "Genesis currency"),
            ("Währung vom Genesisbaum", "Currency vom Genesis Tree", "currency from the Genesis Tree"),
            ("Der Genesisbaum bekommt 5 Punkte extra für die Währungs-Fruchthöhle und 2 für jede Fruchthöhle.",
             "Der Genesis Tree bekommt 5 Punkte extra für den Currency Womb und 2 für jeden Womb.",
             "The Genesis Tree gets 5 extra points for the Currency Womb and 2 for each Womb."),
            (Key("29245", (), 3), Key("21252", (), 2), Key("4871", ("52600", "52614", "57255", "48081"))),
            "currency/currency-1f071f03b48ff6c2.webp"),
    _league("breach", "breach-vruun", ("Vruun", "Vruun", "Vruun"),
            ("Vruun und Abstammungs-Gemmen", "Vruun und Lineage Supports", "Vruun and Lineage Supports"),
            ("Vruun, Marschall von Xesht, erscheint mit 100 % erhöhter Chance in Instabilen Rissen und lässt 50 % "
             "öfter Abstammungs-Unterstützungsgemmen fallen.",
             "Vruun, Marshal of Xesht, kommt mit 100 % increased Chance in Unstable Breaches und droppt 50 % öfter "
             "Lineage Supports.",
             "Vruun, Marshal of Xesht, appears with 100% increased chance in Unstable Breaches and drops Lineage "
             "Supports 50% more often."),
            (Key("48183", (), 3), Key("16962", (), 3), Key("52868", (), 2)),
            "atlas/tree/95"),
    _league("delirium", "delirium-emotions", ("Emotionen", "Emotions", "Emotions"),
            ("Flüssige Emotionen", "Liquid Emotions", "Liquid Emotions"),
            ("25 % mehr Flüssige Emotionen, davon 20 % Uralte. Einzigartige Monster im Nebel lassen mit 5 % Chance "
             "Wirkungsvolle Emotionen fallen.",
             "25 % mehr Liquid Emotions, davon 20 % Ancient. Unique Monsters im Fog droppen mit 5 % Chance Potent "
             "Emotions.",
             "25% more Liquid Emotions, 20% of them Ancient. Unique monsters in the Fog have a 5% chance to drop "
             "Potent Emotions."),
            (Key("25235", (), 3), Key("25571", (), 3), Key("55251", (), 2)),
            "currency/currency-91f3355bf0f3625e.webp"),
    _league("delirium", "delirium-simulacrum", ("Simulakrum", "Simulacrum", "Simulacrum"),
            ("das Simulakrum", "Simulacrum", "the Simulacrum"),
            ("Simulakrum-Splitter von Delirium-Monstern ab Stufe 75, 25 % Chance auf ein zusätzliches Simulakrum und "
             "+30 % Deliriösität im Nebel.",
             "Simulacrum Splinters von Delirium Monsters ab Level 75, 25 % Chance auf ein zusätzliches Simulacrum "
             "und +30 % Deliriousness im Fog.",
             "Simulacrum Splinters from Delirium monsters in level 75+ maps, a 25% chance of an extra Simulacrum and "
             "+30% Deliriousness in the Fog."),
            (Key("43672", (), 3), Key("11083", (), 3), Key("39508", (), 2), Key("21420", ("15891",), 2),
             Key("35968"), *_keys(MIRROR_NODES)),
            "currency/f03aeb77215b285b54913d63961b209841e3d5306acbd115e7c526a62edb2dc8.webp"),
    _league("delirium", "delirium-fog", ("Nebel ausbreiten", "Fog ausbreiten", "Spread the Fog"),
            ("den Nebel auf dem Atlas", "den Fog auf dem Atlas", "the Fog on the Atlas"),
            ("Der Nebel breitet sich auf 4 Maps mehr aus. Darin manifestieren seltene Monster immer "
             "Delirium-Dämonen, dazu 50 % mehr zerbrechende Spiegel.",
             "Der Fog breitet sich auf 4 Maps mehr aus. Darin manifestieren Rare Monsters immer Delirium Demons, "
             "dazu 50 % mehr Fracturing Mirrors.",
             "The Fog spreads to 4 more maps. Inside it Rare monsters always manifest Delirium Demons, and 50% more "
             "Fracturing Mirrors appear."),
            (Key("21420", ("14911",), 3), Key("39508", (), 2), Key("55418", (), 2), Key("58666", (), 2),
             Key("41113"), Key("47144"), *_keys(MIRROR_NODES)),
            "atlas/delirium.webp"),
    _league("delirium", "delirium-bosses", ("Delirium-Bosse", "Delirium Bosses", "Delirium bosses"),
            ("Delirium-Bosse", "Delirium Bosses", "Delirium bosses"),
            ("Splitter für einen zusätzlichen Boss in der Kartenboss-Arena, 25 % mehr einzigartige Boss-Splitter "
             "und 50 % mehr Eskalationssplitter im Nebel.",
             "Shards für einen zusätzlichen Boss in der Map Boss Arena, 25 % mehr Unique Boss Shards und 50 % mehr "
             "Escalation Shards im Fog.",
             "Shards for an extra boss in the Map Boss arena, 25% more Unique Boss Shards and 50% more Escalation "
             "Shards in the Fog."),
            (Key("41958", (), 3), Key("2311", (), 3), Key("62042", (), 2)),
            "atlas/tablet-overseer.webp"),
    _league("ritual", "ritual-omens", ("Omen", "Omens", "Omens"),
            ("Omen aus Ritualen", "Omens aus Rituals", "Omens from Rituals"),
            ("8 % Chance auf das Ritual der Königin mit 10 zusätzlichen Omen, ein Würfeln mehr, 20 % kostenloses "
             "Würfeln und Aufbewahren für 50 % weniger Tribut.",
             "8 % Chance auf das Queen's Ritual mit 10 zusätzlichen Omens, ein Reroll mehr, 20 % Free Rerolls und "
             "Defer für 50 % weniger Tribute.",
             "An 8% chance of the Queen's Ritual with 10 extra Omens, one more reroll, 20% free rerolls and deferring "
             "for 50% less Tribute."),
            (Key("62860", (), 3), Key("62548", (), 3), Key("50899", (), 2), Key("15208", (), 2),
             Key("20223", ("26717",), 2), *_keys(TRIBUTE_NODES)),
            "currency/f4eec75e635e331746119d9a996de2578bea6cc58e9667934d08a1b5ab75f687.webp"),
    _league("ritual", "ritual-uniques", ("Uniques & König", "Uniques & King", "Uniques & King"),
            ("einzigartige Gegenstände und den König", "Uniques und den King", "Uniques and the King"),
            ("Schneller zur Audienz mit dem König. Der Ritus der Namenlosen hält eine Map länger und kann wertvolle "
             "einzigartige Gegenstände anbieten.",
             "Schneller zur Audience with the King. Der Rite of the Nameless hält eine Map länger und kann wertvolle "
             "Uniques anbieten.",
             "Faster to an Audience with the King. The Rite of the Nameless lasts one more map and can offer valuable "
             "Unique Items."),
            (Key("58461", (), 3), Key("50796", (), 3), Key("64959", (), 2), Key("62996", (), 2), Key("58867", (), 2),
             Key("60870"), Key("17452"), Key("39561", ("9267", "53136", "19267", "12943", "62842"))),
            "currency/5cdbee72759fc412db3d0e8209f30cec2d41a3600eb3ebe25506f7b9d10543fd.webp"),
    _league("ritual", "ritual-tribute", ("Mehr Tribut", "Mehr Tribute", "More Tribute"),
            ("Tribut", "Tribute", "Tribute"),
            ("5 % mehr Tribut je kleinem Knoten, mehr magische und seltene wiederbelebte Monster und eine zusätzliche "
             "Gruppe Finsterwald-Monster je Ritual.",
             "5 % mehr Tribute pro Small Node, mehr Magic und Rare revived Monsters und ein zusätzliches Pack "
             "Wildwood Monsters pro Ritual.",
             "5% more Tribute per small node, more magic and rare revived monsters and an extra pack of Wildwood "
             "monsters per Ritual."),
            (Key("41045", (), 2), Key("57558", (), 2), Key("33554", (), 2), Key("20223", ("44681", "51939"), 2),
             Key("26375"), *_keys(TRIBUTE_NODES)),
            "topics/ritual.webp"),
    _league("expedition", "expedition-logbooks", ("Logbücher", "Logbooks", "Logbooks"),
            ("Expeditions-Logbücher", "Expedition Logbooks", "Expedition Logbooks"),
            ("5 % mehr Logbücher je kleinem Knoten, dazu 50 % höhere Chance je Runen-Modifikator der Runenmonster.",
             "5 % mehr Logbooks pro Small Node, dazu 50 % höhere Chance pro Runic Modifier der Runic Monsters.",
             "5% more Logbooks per small node, plus a 50% higher chance per Runic Modifier of Runic monsters."),
            (Key("11918", (), 3), *_keys(LOGBOOK_NODES)),
            "currency/40dacece06297a23e6719b7f089577bac5adadfd2edad76d8120985c71a9a712.webp"),
    _league("expedition", "expedition-grand", ("Große Expeditionen", "Grand Expeditions", "Grand Expeditions"),
            ("Große Expeditionen", "Grand Expeditions", "Grand Expeditions"),
            ("Große Expeditionen mit bis zu 3 Modifikatoren und +1 Gebietsstufe. Das Grab des Gefallenen Ritters "
             "kann in Expeditionen erscheinen.",
             "Grand Expeditions mit bis zu 3 Modifiers und +1 Area Level. Das Tomb of the Fallen Knight kann in "
             "Expeditions erscheinen.",
             "Grand Expeditions with up to 3 modifiers and +1 area level. The Tomb of the Fallen Knight can appear in "
             "Expeditions."),
            (Key("11295", (), 3), Key("41292", (), 2), Key("42673", ("12321",), 2), Key("11918")),
            "atlas/expedition.webp"),
    _league("expedition", "expedition-loot", ("Mehr Beute", "Mehr Loot", "More loot"),
            ("Beute aus Expeditionen", "Loot aus Expeditions", "loot from Expeditions"),
            ("1 % mehr Gegenstände je Runen-Modifikator, 25 % Chance auf einen zusätzlichen Runen-Modifikator und "
             "mehr Verisium-Relikte.",
             "1 % mehr Item Quantity pro Runic Modifier, 25 % Chance auf einen zusätzlichen Runic Modifier und mehr "
             "Verisium Remnants.",
             "1% more items per Runic Modifier, a 25% chance of an extra Runic Modifier and more Verisium Remnants."),
            (Key("51877", ("21181",), 3), Key("42673", ("12321",), 2), Key("2098", (), 2), Key("12090", ("6730",), 2),
             Key("52933", ("8574",)), Key("16035")),
            "currency/1c606c6f339d2cdd947ec5f8de8f977fc3006cc4bba4d82df1d0885e78ddd0ea.webp"),
    # Lord of the Pit on Effectiveness per closed Pit, not the extra Abyss, as in Steve's 1.0 Abyss tree (Fabi,
    # 20.12.2026: "deutlich besser fürs Choosing als die Extra Pit"; checked by Fabi).
    _league("abyss", "abyss-omens", ("Omen", "Omens", "Omens"), ("Omen aus Abgründen", "Omens aus Abysses",
                                                                   "Omens from Abysses"),
            ("50 % erhöhte Chance auf Omen aus Abgründen, etwa das Omen des Lichts, dazu mehr Gruben und mehr "
             "Schlagkraft je geschlossener Grube.",
             "50 % increased Chance auf Omens aus Abysses wie Omen of Light, dazu mehr Pits und mehr Effectiveness "
             "pro geschlossenem Pit.",
             "50% increased chance of Omens from Abysses such as the Omen of Light, plus more Pits and more "
             "Effectiveness per closed Pit."),
            (Key("25524", ("40536",), 3), Key("35469", ("1400",), 2), Key("6847", (), 2), Key("53609", (), 2),
             Key("46056")),
            "currency/9df37d91a763c1c4099401c804ca696a40acdbae841130d7845a39eeb141dd3d.webp"),
    _league("abyss", "abyss-chests", ("Truhen & Tresore", "Chests & Strongboxes", "Chests & Strongboxes"),
            ("Abgrund-Truhen", "Abyss Chests", "Abyss chests"),
            ("Ulaman-Abgründe können Truhen mit Währung enthalten, große Truhen aus Gruben werden zu Abgründigen "
             "Tresoren, dazu mehr Gruben je Abgrund.",
             "Ulaman-Abysses können Currency Chests enthalten, große Chests aus Pits werden zu Abyssal Strongboxes, "
             "dazu mehr Pits pro Abyss.",
             "Ulaman Abysses can hold currency chests, large chests from Pits become Abyssal Strongboxes, and there "
             "are more Pits per Abyss."),
            (Key("25005", (), 3), Key("965", ("21135",), 3), Key("48255", (), 3), Key("6847", (), 2),
             Key("53609", (), 2)),
            "topics/strongbox.webp"),
    _league("abyss", "abyss-desecrated", ("Entweihte Währung", "Desecrated Currency", "Desecrated currency"),
            ("entweihte Währung", "Desecrated Currency", "desecrated currency"),
            ("25 % höhere Chance auf uralte entweihte Währung. Seltene Ausrüstung der Stufe 5 von Abgrund-Monstern "
             "hat einen entweihten Modifikator.",
             "25 % höhere Chance auf Ancient Desecrated Currency. Rare Equipment der Stufe 5 von Abyssal Monsters "
             "hat einen Desecrated Modifier.",
             "25% higher chance of Ancient Desecrated Currency. Tier 5 rare equipment from Abyssal monsters has a "
             "Desecrated Modifier."),
            (Key("41515", (), 3), Key("59874", ("4446",), 2), Key("43912"), Key("4357"), Key("25524", ("48280",))),
            "currency/80aae5d0ccc4bedcde6fe092f948d0a4cc095d2329ed5db3e9cc4c818d6cc505.webp"),
    _league("abyss", "abyss-depths", ("Abgründige Tiefen", "Abyssal Depths", "Abyssal Depths"),
            ("Abgründige Tiefen", "Abyssal Depths", "Abyssal Depths"),
            ("10 % höhere Chance auf Abgründige Tiefen je kleinem Knoten. In Gebieten ab Stufe 78 können sie einen "
             "Boss enthalten.",
             "10 % höhere Chance auf Abyssal Depths pro Small Node. In Areas ab Level 78 können sie einen Boss "
             "enthalten.",
             "A 10% higher chance of Abyssal Depths per small node. In level 78+ areas they can hold a boss."),
            (Key("64878", (), 3), Key("3570", (), 2), Key("43434"), *_keys(DEPTH_NODES)),
            "atlas/abyss.webp"),
    # The temple has two ways to play it and no more (Fabi, 27.12.2026), each a farming strategy of its own
    # (poe2_farming_strategies.json): the straight road to Atziri and the snake of rooms.
    _league("temple", "temple-rush", ("Atziri-Rush", "Atziri Rush", "Atziri Rush"),
            ("Atziris Gewölbe", "Atziri's Vault", "Atziri's Vault"),
            ("Eine gerade Straße zu Atziri und ihr Gewölbe so oft wie möglich: Es enthält zusätzlich Tempelwährung, "
             "Tempelwährung wird mit 15 % Chance verdoppelt.",
             "Eine gerade Straße zu Atziri und ihr Vault so oft wie möglich: Es enthält zusätzlich Temple Currency, "
             "Temple Currency wird mit 15 % Chance dupliziert.",
             "A straight road to Atziri and her Vault as often as you can: it holds extra Temple Currency, which has a "
             "15% chance to be duplicated."),
            (Key("63159", (), 3), Key("20973", (), 2), Key("6151", ("18647",), 3), Key("13222", (), 3),
             Key("50623", (), 2), Key("40651"), Key("56804")),
            "currency/4bf2ab85a0d103a53e0e7e0bb50fc469a353b33abde9af60e2a79f82e3a9a3f2.webp", avoid=("1126",)),
    _league("temple", "temple-snake", ("Schlange", "Snake", "Snake"),
            ("die Schlange aus Tempelräumen", "die Snake aus Temple Rooms", "the snake of Temple rooms"),
            ("Alle Räume in einer langen Kette bis zum Architekten: Räume bis Level 4, stärkere Raum-Modifikatoren und "
             "1 % weniger Destabilisierung je kleinem Knoten.",
             "Alle Rooms in einer langen Kette bis zum Architect: Rooms bis Level 4, stärkere Room Modifiers und 1 % "
             "weniger Destabilisation pro Small Node.",
             "Every room in one long chain up to the Architect: rooms up to level 4, stronger room modifiers and 1% "
             "less Destabilisation per small node."),
            (Key("9471", (), 3), Key("14731", (), 2), Key("62606", (), 2), Key("50623", (), 2), Key("2270", (), 2),
             Key("63159"), *_keys(DESTABILISATION_NODES), Key("6151"), *_keys(TEMPLE_REST_NODES, .5)),
            "topics/temple/golemworks.png", last=("1126",)),
)
ALL_GOALS = GOALS + LEAGUE_GOALS
STRATEGY_GOALS = frozenset({"abyss-omens", "abyss-depths"})  # the strategy "Abyss Depths Farm" plans both
# What a choice node takes where the goal does not say: Ulaman, whose monsters get the most from Effectiveness (Steve's
# cheat sheet for 1.0, as in the strategies), not the first of the list.
USUAL_OPTIONS = {"965": "21135"}
GOAL_BY_KEY = {goal.key: goal for goal in ALL_GOALS}
# Goals of earlier versions a profile may still name, and the goal that took their place.
RENAMED_GOALS = {"temple-currency": "temple-rush", "temple-medallions": "temple-rush", "temple-atziri": "temple-rush",
                 "temple-rooms": "temple-snake"}


def known_goal(key):
    """The key of today's goal for a saved one: its own, the one that took its place, else ""."""
    key = RENAMED_GOALS.get(key, key) if isinstance(key, str) else ""
    return key if key in GOAL_BY_KEY else ""


# Where each league goes on in the Runbook: its Lexicon entry, its maps and its pinnacle arena. Its tablets show in
# the Map Device strip beside the goal (poe2_device_strip).
LEAGUE_LINKS = {
    "breach": (("region", "Breach Stronghold"), ("map", "map.hive-colony"), ("lexicon", "website.breach")),
    "delirium": (("map", "map.the-withered-willow"), ("lexicon", "website.delirium")),
    "ritual": (("map", "map.crux-of-nothingness"), ("map", "map.caer-tarth"), ("lexicon", "website.ritual")),
    "expedition": (("region", "Island"), ("lexicon", "website.expedition")),
    "abyss": (("map", "map.the-well-of-souls"), ("lexicon", "website.abyss")),
    "temple": (("lexicon", "website.atziri"),),
}
# Tags of the Atlas tree that name the same thing in a league node: the Atlas node helps that league goal too. Only
# things one finds on the map count; "Map Bosses" or "Waystones" in a league line set a condition, not a reward.
SYNERGY_TAGS = ("currency", "strongboxes", "essences", "exiles", "spirits", "circles", "gems", "uniques")
# Currency of a league's own kind is no Orb the Atlas currency nodes upgrade.
OWN_CURRENCY = re.compile(r"(Desecrated|Temple) Currency")


def synergy_tags(tree, ident, option=None):
    text = OWN_CURRENCY.sub("", "\n".join(node_lines(tree, ident, "en", option)))
    return {tag.key for tag in TAGS if tag.key in SYNERGY_TAGS and tag.pattern.search(text)}


MAPS_PATH = Path(__file__).with_name("shared-data") / "lexicon-maps.v1.json"


@lru_cache(maxsize=1)
def _map_entries():
    try:
        return tuple(json.loads(MAPS_PATH.read_text(encoding="utf-8"))["entries"])
    except (OSError, ValueError, KeyError, TypeError):
        return ()


def map_title(map_id, language):
    """The name of a map of the map lexicon, or "" when it has none."""
    entry = next((entry for entry in _map_entries() if entry.get("id") == map_id), None)
    if entry is None:
        return ""
    title = entry.get("title", {})
    return title.get(language) or title.get("en", "")


@lru_cache(maxsize=1)
def _map_regions():
    """Atlas maps per region of the map lexicon: {English region: (names per language, map count)}."""
    regions = {}
    for entry in _map_entries():
        if entry.get("kind") != "map":
            continue
        fact = next((fact for fact in entry.get("facts", ()) if fact.get("label", {}).get("en") == "Atlas regions"),
                    None)
        if not fact:
            continue
        split = {language: re.split(r", | und | and ", fact["value"].get(language, ""))
                 for language in ("de", "hybrid", "en")}
        for index, name in enumerate(split["en"]):
            labels = tuple(split[language][index] if index < len(split[language]) else name
                           for language in ("de", "hybrid", "en"))
            known = regions.get(name)
            regions[name] = (labels, (known[1] if known else 0) + 1)
    return regions


def region_maps(region):
    """The names and the number of Atlas maps of a region, or None when the map lexicon has none."""
    return _map_regions().get(region)


# The Atlas nodes about a region of the map lexicon, found by the words of the client's English lines: the six biomes
# by their Adept and Mastery ("... in Mountain Areas"), the cities by the city nodes ("City Areas have ...", "Faridun
# Cities are also considered to be another Biome"), water and islands by Cultivate the Sea ("Ocean and Island Areas").
# No line names the Breach Stronghold.
REGION_WORDS = {
    "Desert": r"\bDesert Areas\b", "Forest": r"\bForest Areas\b", "Grassland": r"\bGrass Areas\b",
    "Mountains": r"\bMountain Areas\b", "Swamp": r"\bSwamp Areas\b",
    "Water": r"\bWater Areas\b|\bOcean and Island Areas\b", "Island": r"\bIsland Areas\b",
    # Not "Non-City Areas": such a line leaves the cities out.
    "Ezomyte City": r"\b(?<!Non-)City Areas\b|\bEzomyte Cities\b",
    "Faridun City": r"\b(?<!Non-)City Areas\b|\bFaridun Cities\b",
    "Vaal City": r"\b(?<!Non-)City Areas\b|\bVaal Cities\b",
}


def region_nodes(tree, region):
    """The Atlas nodes whose lines name a region of the map lexicon ("Faridun City"), the Atlas tree first; () for a
    region no line names."""
    cache = tree.__dict__.setdefault("_region_nodes", {})
    if region not in cache:
        pattern = re.compile(REGION_WORDS[region]) if region in REGION_WORDS else None
        found = []
        for ident, node in tree.nodes.items():
            lines = [*node.get("stats", {}).get("en", ()),
                     *(line for entry in node.get("choices", ()) for line in entry["stats"].get("en", ()))]
            if pattern and any(pattern.search(line) for line in lines):
                found.append(ident)
        order = {key: index for index, key in enumerate(TREE_ORDER)}
        cache[region] = tuple(sorted(found, key=lambda ident: order.get(tree.tree_of(ident), len(order))))
    return cache[region]


def region_line(node, region):
    """The index of the node's first line about the region: "Lord of the Runes" opens with the Ezomyte Cities, what it
    gives a Faridun City stands in its second line. 0 where no line names the region."""
    pattern = REGION_WORDS.get(region)
    return next((index for index, line in enumerate(node.get("stats", {}).get("en", ()))
                 if pattern and re.search(pattern, line)), 0)


def goals_of(tree):
    """The goals of one sub-tree, in their order."""
    return tuple(goal for goal in ALL_GOALS if goal.tree == tree)


def offered_goals(tree, chosen=""):
    """The goals one can pick in a sub-tree. What a farming strategy covers from tree to tablets stands there only
    (Fabi, 23.12.2026: the same farm stood twice, once with the old picks); a chosen goal always shows."""
    return tuple(goal for goal in goals_of(tree) if goal.key not in STRATEGY_GOALS or goal.key == chosen)


def goal_links(goal):
    """Where a goal goes on: its own links, then its league's."""
    return tuple(goal.links) + LEAGUE_LINKS.get(goal.tree, ())


@lru_cache(maxsize=64)
def synergies(tree, goal):
    """Atlas nodes for a league goal (or league goals for an Atlas goal) that name the same thing: (tag, nodes).

    A league node about Essences works with the Atlas nodes about Essences, and so on; only the tags in
    SYNERGY_TAGS count, the general ones (monsters, rarity) would tie everything to everything.
    """
    if goal.tree == MAIN_TREE:
        return ()
    found = []
    for key in goal.keys:
        for tag in sorted(synergy_tags(tree, key.node, key.accept[0] if key.accept else None)):
            if tag not in found:
                found.append(tag)
    result = []
    for tag in found:
        nodes = tuple(sorted((ident for ident in tree.members(MAIN_TREE)
                              if ident not in tree.start_ids and tag in synergy_tags_any(tree, ident)), key=int))
        if nodes:
            result.append((tag, nodes))
    return tuple(result)


def synergy_tags_any(tree, ident):
    """The synergy tags of a node with any of its options."""
    found = synergy_tags(tree, ident)
    for entry in tree.nodes[ident].get("choices", ()):
        found |= synergy_tags(tree, ident, entry["id"])
    return found


def league_matches(tree, goal):
    """League goals that serve the same thing as an Atlas goal: those whose nodes carry one of its tags."""
    if goal.tree != MAIN_TREE:
        return ()
    wanted = set(goal.tags) & set(SYNERGY_TAGS)
    matches = []
    for other in LEAGUE_GOALS:
        tags = {tag for key in other.keys
                for tag in synergy_tags(tree, key.node, key.accept[0] if key.accept else None)}
        if tags & wanted:
            matches.append(other)
    return tuple(matches)


def suggest(tree, goal):
    """The goal's nodes on short ways from the start: always the key node closest to what is picked so far."""
    allocation = AtlasAllocation(tree)
    pending = list(goal.keys)
    while pending:
        costs = [(len(tree.path(allocation.nodes, key.node) or ()), index) for index, key in enumerate(pending)]
        key = pending.pop(min(costs)[1])
        allocation.allocate(key.node)
        if key.accept:
            allocation.choices[key.node] = key.accept[0]
    # Choice nodes on the way get the option closest to the goal's topics, else their first one.
    for ident in allocation.open_choices():
        options = [entry["id"] for entry in tree.nodes[ident]["choices"]]
        fits = [len(set(node_tags(tree, ident, option)) & set(goal.tags)) for option in options]
        allocation.choices[ident] = options[fits.index(max(fits))] if any(fits) else USUAL_OPTIONS.get(ident, options[0])
    return allocation


def best_option(tree, ident, goal):
    """The option of a choice node that serves a goal and the goal's topics it touches; (None, ()) if none does.

    A key node names its fitting options; any other choice node takes the option with the most of the goal's topics.
    """
    key = next((key for key in goal.keys if key.node == ident and key.accept), None)
    if key is not None:
        return key.accept[0], tuple(tag for tag in node_tags(tree, ident, key.accept[0]) if tag in goal.tags)
    best, best_tags = None, ()
    for entry in tree.nodes[ident].get("choices", ()):
        fitting = tuple(tag for tag in node_tags(tree, ident, entry["id"]) if tag in goal.tags)
        if len(fitting) > len(best_tags):
            best, best_tags = entry["id"], fitting
    return best, best_tags


def fitting_options(tree, ident, goal):
    """Every option of a choice node that serves a goal best: a key node's accepted ones, else all options with the
    most of the goal's topics (such as any attribute when each brings rarity); () when none serves it."""
    key = next((key for key in goal.keys if key.node == ident and key.accept), None)
    if key is not None:
        return tuple(key.accept)
    best, most = [], 0
    for entry in tree.nodes[ident].get("choices", ()):
        count = sum(1 for tag in node_tags(tree, ident, entry["id"]) if tag in goal.tags)
        if count > most:
            best, most = [entry["id"]], count
        elif count and count == most:
            best.append(entry["id"])
    return tuple(best)


def choose_options(allocation, goal):
    """Every allocated choice node gets the option that serves the goal, else its first one."""
    tree = allocation.tree
    for ident in sorted(allocation.nodes, key=int):
        options = tree.nodes[ident].get("choices")
        if options:
            option = best_option(tree, ident, goal)[0]
            allocation.choices[ident] = option if option is not None else USUAL_OPTIONS.get(ident, options[0]["id"])


# What a node of the Atlas tree is worth to a goal: its key weight, or this much when it touches the goal's topics.
TOPIC_VALUE = .5


@lru_cache(maxsize=16)
def goal_values(tree, goal):
    keys = {key.node: key.weight for key in goal.keys}
    values = {}
    for ident in tree.members(goal.tree):
        if ident in tree.start_ids:
            continue
        if ident in keys:
            values[ident] = float(keys[ident])
        elif tree.nodes[ident].get("choices"):
            if best_option(tree, ident, goal)[0] is not None:
                values[ident] = TOPIC_VALUE
        elif set(node_tags(tree, ident)) & set(goal.tags):
            values[ident] = TOPIC_VALUE
    return values


def _valuable(tree, goal, points):
    """The nodes with the most worth per point for a goal, way by way, as long as the points last."""
    values, kept = goal_values(tree, goal), (*goal.avoid, *goal.last)
    nodes, left = set(), max(0, int(points))
    while left:
        best = None
        for target, steps in tree.paths_from(nodes, goal.tree).items():
            if target not in values or len(steps) > left or any(step in kept for step in steps):
                continue
            gain = sum(values.get(step, 0) for step in steps)
            rank = (gain / len(steps), gain, -len(steps), -int(target))
            if best is None or rank > best[0]:
                best = (rank, steps)
        if best is None:
            break
        nodes.update(best[1])
        left -= len(best[1])
    return nodes


def point_order(tree, nodes, subtree, values, last=()):
    """The nodes of a planned sub-tree in the order one sets them in the game: from the start on, always the way with
    the most worth per point first (values: node -> worth), what is worth nothing at the end. It rests on the planned
    nodes alone, so it stays the same however many of them are set already; every node hangs on one before it. The nodes
    of last (Goal.last) stand behind all others."""
    late = [ident for ident in last if ident in nodes and tree.tree_of(ident) == subtree]
    left = {ident for ident in nodes if tree.tree_of(ident) == subtree} - tree.start_ids - set(late)
    done, order = {tree.starts[subtree]}, []
    while left:
        ways, queue = {ident: () for ident in done}, sorted(done, key=int)
        for ident in queue:
            for other in sorted(tree.links[ident], key=int):
                if other in left and other not in ways:
                    ways[other] = (*ways[ident], other)
                    queue.append(other)
        reached = [steps for steps in ways.values() if steps]
        if not reached:
            order += sorted(left, key=int)  # cut off from the start: nothing planned looks like this
            break

        def rank(steps):
            gain = sum(values.get(step, 0) for step in steps)
            return bool(values.get(steps[-1])), gain / len(steps), gain, -len(steps), -int(steps[-1])

        best = max(reached, key=rank)
        order += best
        done.update(best)
        left.difference_update(best)
    return (*order, *late)


def plan(tree, goal, budget=None):
    """The best sub-tree for a goal with this many points: with all of them only the options of the choice nodes
    differ. The allocation holds the goal's sub-tree only.

    With fewer points than the tree has nodes, the way with the most worth per point comes next, again and again
    (key nodes by their weight, nodes with the goal's topics by half a point), as long as the points last.
    """
    allocation = AtlasAllocation(tree)
    if budget is None or budget >= tree.size(goal.tree):
        allocation.nodes = {ident for ident in tree.members(goal.tree) if ident not in tree.start_ids}
        allocation.nodes.difference_update(goal.avoid)
    else:
        left = max(0, int(budget))
        allocation.nodes = _valuable(tree, goal, left)
        left -= len(allocation.nodes)
        # Points the goal cannot use go where they cost least, nodes with more topics first: in the game one
        # spends them all the same.
        kept = {*goal.avoid, *goal.last}
        while left:
            paths = [(len(steps), -len(node_tags(tree, target)), int(target), steps)
                     for target, steps in tree.paths_from(allocation.nodes, goal.tree).items()
                     if len(steps) <= left and not any(step in kept for step in steps)]
            if not paths and kept != set(goal.avoid):
                kept = set(goal.avoid)
                continue
            if not paths:
                break
            steps = min(paths)[3]
            allocation.nodes.update(steps)
            left -= len(steps)
    choose_options(allocation, goal)
    return allocation


@dataclass(frozen=True)
class Advice:
    """The pick a goal wants on one allocated choice node."""
    node: str
    option: str | None  # the option to take; None when no option serves the goal
    accept: tuple  # every option that serves it as well
    picked: str | None
    weight: int  # the key node's weight, 0 for other choice nodes
    tags: tuple  # the goal's topics the option touches

    @property
    def status(self):
        if self.option is None:
            return "free"
        if self.picked is None:
            return "open"
        return "ok" if self.picked in self.accept else "change"


def advise(allocation, goal):
    """For each allocated choice node the option the goal wants, the most important first."""
    tree = allocation.tree
    keys = {key.node: key for key in goal.keys}
    rank = {name: index for index, name in enumerate(TREE_ORDER)}
    advice = []
    for ident in allocation.nodes:
        if not tree.nodes[ident].get("choices") or tree.tree_of(ident) != goal.tree:
            continue
        option, fitting = best_option(tree, ident, goal)
        key = keys.get(ident)
        accept = fitting_options(tree, ident, goal)
        advice.append(Advice(ident, option, accept, allocation.choices.get(ident), key.weight if key else 0, fitting))
    order = {"change": 0, "open": 1, "ok": 2, "free": 3}
    return sorted(advice, key=lambda item: (item.option is None, -item.weight, order[item.status],
                                            rank.get(tree.tree_of(item.node), 99), int(item.node)))


ADVICE_REASONS = {
    3: ("Wichtigste Wahl für {topic}", "Wichtigste Wahl für {topic}", "Most important pick for {topic}"),
    2: ("Kernwahl für {topic}", "Kernwahl für {topic}", "Core pick for {topic}"),
    1: ("Passt zu {topic}", "Passt zu {topic}", "Fits {topic}"),
    0: ("Bringt {tags}", "Bringt {tags}", "Gives {tags}"),
}
FREE_REASON = ("Für {topic} egal, freie Wahl", "Für {topic} egal, freie Wahl", "Does not matter for {topic}, your pick")


def advice_reason(advice, goal, language):
    """Why the option: a short line for the reader."""
    topic = display_label(goal.topics, language)
    if advice.option is None:
        return display_label(FREE_REASON, language).format(topic=topic)
    labels = ", ".join(display_label(TAG_BY_KEY[tag].labels, language) for tag in advice.tags)
    template = ADVICE_REASONS[min(3, advice.weight)] if advice.weight or labels else ADVICE_REASONS[1]
    reason = display_label(template, language).format(topic=topic, tags=labels)
    if len(advice.accept) > 1:
        reason += f" · {'any of' if language == 'en' else 'jede der'} {len(advice.accept)} " + \
                  ("fits" if language == "en" else "passt")
    return reason


@lru_cache(maxsize=64)
def useful_points(tree, goal):
    """The most points that can serve a goal: the ways to all its valuable nodes."""
    useful = AtlasAllocation(tree, _valuable(tree, goal, tree.size(goal.tree)))
    choose_options(useful, goal)
    return len(_on_goal(useful, goal, useful.nodes))


@lru_cache(maxsize=256)
def _best(tree, goal, budget):
    """Rating and stray points of the best tree for a goal with a budget: the measure for any tree with it."""
    best = plan(tree, goal, budget)
    rating = rate(best, goal)
    return (rating.focus + rating.coverage) / 2, rating.off


@dataclass(frozen=True)
class Hint:
    kind: str
    node: str = ""
    option: str = ""
    count: int = 0


@dataclass(frozen=True)
class Rating:
    goal: Goal
    score: int
    focus: float
    coverage: float
    spent: int
    off: int
    hints: tuple

    @property
    def fit(self):
        """Focus and coverage without the cap for unfitting options: which goal the points aim at."""
        return self.focus + self.coverage

    @property
    def level(self):
        return 3 if self.score >= 75 else 2 if self.score >= 50 else 1 if self.score >= 25 else 0


def _on_goal(allocation, goal, main):
    tree = allocation.tree
    keys = {key.node for key in goal.keys}
    wanted = [ident for ident in main
              if ident in keys or set(node_tags(tree, ident, allocation.choices.get(ident))) & set(goal.tags)]
    return tree.route(main, wanted, goal.tree)


def rate(allocation, goal, budget=None):
    """How well the Atlas tree's points serve a goal.

    focus: share of points on the way to the goal's nodes (or nodes with its topics); points beyond what the goal can
    use at all do not count against it. coverage: weighted share of the goal's key nodes with a fitting option. A key
    node with an option that does not fit keeps the rating below "good direction": that is the point of
    specialising. With a budget of Atlas points the score compares with the best tree for those points.
    """
    tree = allocation.tree
    size = tree.size(goal.tree)
    main = {ident for ident in allocation.nodes if tree.tree_of(ident) == goal.tree}
    spent = len(main)
    total = sum(key.weight for key in goal.keys)
    gained = 0
    wrong, unpicked, missing = [], [], []
    for key in goal.keys:
        if key.node not in main:
            missing.append((key, len(tree.path(main, key.node) or ())))
            continue
        picked = allocation.choices.get(key.node)
        if tree.nodes[key.node].get("choices") and picked is None:
            unpicked.append(key)
        elif key.accept and picked not in key.accept:
            wrong.append(key)
        else:
            gained += key.weight
    on = _on_goal(allocation, goal, main)
    useful = useful_points(tree, goal)
    off = max(0, min(spent - len(on), useful - len(on)))
    focus = min(1.0, len(on) / min(spent, useful)) if spent and useful else 0.0
    coverage = gained / total if total else 0.0
    raw = (focus + coverage) / 2
    if budget is not None and budget < size:
        best, best_off = _best(tree, goal, max(0, int(budget)))
        raw = min(1.0, raw / best) if best else 0.0
        # Points even the best tree cannot spend on the goal with this budget are no fault of this one.
        off = max(0, off - best_off)
    score = round(100 * raw)
    if wrong:
        score = min(score, 49)
    hints = [Hint("wrong", key.node, key.accept[0]) for key in wrong]
    hints += [Hint("open", key.node) for key in unpicked]
    missing.sort(key=lambda item: (-item[0].weight, item[1]))
    hints += [Hint("missing", key.node, key.accept[0] if key.accept else "", cost) for key, cost in missing[:2]]
    if off:
        hints.append(Hint("off", count=off))
    if budget is not None and spent < budget < size:
        hints.append(Hint("unspent", count=budget - spent))
    # Other picks without an option are no goal's business, but they have no effect yet.
    goal_nodes = {key.node for key in goal.keys}
    hints += [Hint("open", ident) for ident in allocation.open_choices()
              if ident not in goal_nodes and tree.tree_of(ident) == goal.tree]
    return Rating(goal, score, focus, coverage, spent, off, tuple(hints))


def best_goal(allocation, budget=None, subtree=MAIN_TREE):
    """The goal of a sub-tree its points serve best, or None while none of them fits."""
    ratings = [rate(allocation, goal, budget) for goal in goals_of(subtree)]
    ratings = [rating for rating in ratings if rating.coverage > 0]
    if not ratings:
        return None
    return max(ratings, key=lambda rating: (rating.fit, rating.coverage))


VERDICTS = (
    ("Kaum auf {topic} ausgerichtet", "Kaum auf {topic} ausgerichtet", "Barely aimed at {topic}"),
    ("Nicht sehr spezialisiert", "Nicht sehr spezialisiert", "Not very specialised"),
    ("Gute Richtung", "Gute Richtung", "Good direction"),
    ("Stark spezialisiert", "Stark spezialisiert", "Highly specialised"),
)


def verdict(rating, language):
    topic = display_label(rating.goal.topics, language)
    return display_label(VERDICTS[rating.level], language).format(topic=topic)


def _points(count, language):
    if language == "en":
        return f"{count} point" + ("" if count == 1 else "s")
    return f"{count} " + ("Punkt" if count == 1 else "Punkte")


def hint_text(tree, hint, goal, language):
    topic = display_label(goal.topics, language)
    name = tree.name(hint.node, language) if hint.node else ""
    option = tree.option_text(hint.node, hint.option, language) if hint.option else ""
    english = language == "en"
    if hint.kind == "wrong":
        return (f"{name}: pick “{option}” for {topic}." if english
                else f"{name}: für {topic} besser „{option}“ wählen.")
    if hint.kind == "open":
        return (f"{name}: nothing picked yet, so it does nothing." if english
                else f"{name}: noch keine Wahl, wirkt so nicht.")
    if hint.kind == "missing":
        cost = _points(hint.count, language)
        if option:
            return (f"Missing: {name} with “{option}” ({cost})." if english
                    else f"Es fehlt {name} mit „{option}“ ({cost}).")
        return f"Missing: {name} ({cost})." if english else f"Es fehlt {name} ({cost})."
    if hint.kind == "off":
        if english:
            return f"{_points(hint.count, language)} do{'es' if hint.count == 1 else ''} nothing for {topic}."
        return f"{_points(hint.count, language)} {'bringt' if hint.count == 1 else 'bringen'} nichts für {topic}."
    if hint.kind == "unspent":
        if english:
            return f"{_points(hint.count, language)} still free."
        return f"Noch {_points(hint.count, language)} frei."
    return ""


@dataclass(frozen=True)
class Note:
    """A hint as the verdict card shows it (Fabi, 18.12.): its kind, the node it is about (or ""), a short title and
    what it means and what to do, in words for a new player."""
    kind: str
    node: str
    title: str
    text: str


NOTE_TEXTS = {
    "open": ("Wahlknoten ohne Wahl: Er wirkt erst, wenn du eine seiner Optionen wählst.",
             "Node mit Auswahl ohne Wahl: Er wirkt erst, wenn du eine seiner Optionen wählst.",
             "Choice node with nothing picked: it only works once you pick one of its options."),
    "wrong": ("Für {topic} passt „{option}“ besser.", "Für {topic} passt „{option}“ besser.",
              "For {topic}, “{option}” fits better."),
    "missing": ("Fehlt noch für {topic} und kostet {cost} bis dorthin.",
                "Fehlt noch für {topic} und kostet {cost} bis dorthin.",
                "Still missing for {topic}, {cost} to get there."),
    "missing_option": ("Fehlt noch für {topic}, mit „{option}“. Kostet {cost} bis dorthin.",
                       "Fehlt noch für {topic}, mit „{option}“. Kostet {cost} bis dorthin.",
                       "Still missing for {topic}, with “{option}”. {cost} to get there."),
    "off": ("Sie liegen nicht auf dem Weg zu den Knoten des Ziels. Nimm sie zurück, wenn du sie anders brauchst.",
            "Sie liegen nicht auf dem Weg zu den Nodes des Ziels. Nimm sie zurück, wenn du sie anders brauchst.",
            "They are not on the way to the goal's nodes. Take them back if you need them elsewhere."),
    "unspent": ("Klicke Knoten im Baum an, um sie zu verteilen.", "Klicke Nodes im Tree an, um sie zu verteilen.",
                "Click nodes in the tree to spend them."),
}
NOTE_TITLES = {
    "off": ("{points} ohne Nutzen für {topic}", "{points} ohne Nutzen für {topic}", "{points} of no use for {topic}"),
    "unspent": ("Noch {points} frei", "Noch {points} frei", "{points} still free"),
}


def hint_note(tree, hint, goal, language):
    """A hint for the verdict card, or None for a kind it does not show."""
    topic = display_label(goal.topics, language)
    name = tree.name(hint.node, language) if hint.node else ""
    option = tree.option_text(hint.node, hint.option, language) if hint.option else ""
    points = _points(hint.count, language)
    if hint.kind in ("open", "wrong"):
        return Note(hint.kind, hint.node, name,
                    display_label(NOTE_TEXTS[hint.kind], language).format(topic=topic, option=option))
    if hint.kind == "missing":
        wording = NOTE_TEXTS["missing_option" if option else "missing"]
        return Note("missing", hint.node, name,
                    display_label(wording, language).format(topic=topic, option=option, cost=points))
    if hint.kind in NOTE_TITLES:
        return Note(hint.kind, "", display_label(NOTE_TITLES[hint.kind], language).format(points=points, topic=topic),
                    display_label(NOTE_TEXTS[hint.kind], language))
    return None


def requirements(allocation, language):
    """The conditions the picked nodes ask for, the strictest first, each once."""
    tree = allocation.tree
    found = {}
    for ident in allocation.ordered():
        node = tree.nodes[ident]
        text = " · ".join(tree.conditions(ident, language))
        if text:
            found.setdefault(text, node.get("level") or 0)
    return sorted(found, key=lambda text: -found[text])


@dataclass(frozen=True)
class Summary:
    title: str
    detail: str
    score: int | None
    level: int | None
    goal: str
    tags: tuple
    lines: tuple
    hints: tuple
    points: dict
    requirements: tuple
    notes: tuple = ()  # the hints as Note for the verdict card of the Atlas tree page


def summarize(allocation, language, goal_key=None, *, hint_limit=3, budget=None, subtree=MAIN_TREE):
    """Verdict, topics, added-up values and hints of an allocation, for one goal or the sub-tree's best fitting one."""
    tree = allocation.tree
    english = language == "en"
    goal = GOAL_BY_KEY.get(goal_key)
    if goal is not None:
        subtree = goal.tree
    rating = rate(allocation, goal, budget) if goal else best_goal(allocation, budget, subtree)
    points = allocation.spent_by_tree()
    lines = tuple(summed_lines(allocation, language, subtree))
    topic_tags = tuple(tags(allocation, language))
    needs = tuple(requirements(allocation, language))
    if not allocation.spent(subtree):
        title = "Nothing picked yet" if english else "Noch nichts gewählt"
        detail = ("Click nodes in the tree or pick a goal above." if english
                  else "Klicke Knoten im Baum an oder wähle oben ein Ziel.")
        return Summary(title, detail, None, None, goal.key if goal else "", (), (), (), points, ())
    if rating is None:
        title = "No clear goal" if english else "Kein klares Ziel"
        detail = ("The picked Atlas nodes do not serve one of the goals yet." if english
                  else "Die gewählten Atlas-Knoten dienen noch keinem der Ziele.")
        first = (goals_of(subtree) or GOALS)[0]
        opened = [Hint("open", ident) for ident in allocation.open_choices() if tree.tree_of(ident) == subtree]
        hints = tuple(hint_text(tree, hint, first, language) for hint in opened)[:hint_limit]
        notes = tuple(hint_note(tree, hint, first, language) for hint in opened)[:hint_limit]
        return Summary(title, detail, None, None, "", topic_tags, lines, hints, points, needs, notes)
    label = display_label(rating.goal.labels, language)
    title = verdict(rating, language)
    if goal:
        detail = display_label(rating.goal.summaries, language)
    else:
        detail = (f"Best match: {label}." if english else f"Passt am ehesten zu: {label}.")
    hints = tuple(text for hint in rating.hints if (text := hint_text(tree, hint, rating.goal, language)))
    notes = tuple(note for hint in rating.hints if (note := hint_note(tree, hint, rating.goal, language)))
    # Hints at a node first: they say what to do there; spare and stray points come after.
    notes = tuple(sorted(notes, key=lambda note: not note.node))
    return Summary(title, detail, rating.score, rating.level, rating.goal.key, topic_tags, lines,
                   hints[:hint_limit], points, needs, notes[:hint_limit])
