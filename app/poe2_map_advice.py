"""Map advice: does the map one is in suit what one farms, and what would it suit (Fabi, 18.12.2026)?

The Atlas planner knows the strategy: the chosen goal (Currency, Abyss: Omens ...), the own Atlas tree with its Atlas
points and the tablets of the Map Device. The overlay knows the map. From both, advise() gives a verdict for the goal
with its reasons, a short view of what one farms and, without a goal or on a weak map, the goals the map suits.

Every reason names its source and nothing is guessed:
- client: the content the Atlas can give the map (EndgameMapContentSet, shared-data/map-content.v1.json, written by
  tools/build_map_content.py). A league mechanic the map's set leaves out cannot come up there.
- atlas: the own tree's nodes of the map's regions (masteries with their pick, adepts) that serve the goal, and those of
  the goal that work only in other regions.
- tips: the verified map tips (shared-data/map-tips.v1.json) whose supply the goal is after.
- community: what enough players reported about the map (MapTips.community_supplies).
- density: how good a map is for a league mechanic, from a list in the content file's "density" (for Abyss the pits
  per map with Omen of Light at patch 0.4, a rating and a layout hint). It reads in our own words with its stand,
  without a name or a source (Fabi, 18.12.2026). A map the list leaves out has no data yet, and a mechanic without a
  list says so too. There players fill the gap: the map card asks for Abyss little, normal or much (Advice.ask), and
  enough reports count like the list.
- state: what the player tapped of the map's Atlas node (Fabi, 18.12.2026), which the overlay cannot see: "Overrun by
  the Abyssal", "Essence Trove", a biome the map also counts as ... (the content file's "states", from the client).

Fabi's choice of 18.12.2026 on how strict: a goal whose nodes work only in other regions makes the map weak. Beside
the goal's own key nodes this holds for every regional node whose game text serves its needs (REGION_WORDS): the
Forest Adept's Rogue Exiles for bases and tablets, the Mountain Adept's Strongboxes for bases, the monsters of the
Water and Forest Adepts for levelling. A mastery works from area level 75 (after the Burning Monolith) only.
"""

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re

from poe2_atlas_tree import (GOAL_BY_KEY, MAIN_TREE, MAPS_PATH, game_language, load_tree, map_title, rate,
                             region_maps)
from poe2_map_tips import LANGUAGES, REPORT_PHRASES, label, level_tier
from poe2_tablets import base_name, parse_tablet, plan_for


CONTENT_FILE = Path(__file__).parent / "shared-data" / "map-content.v1.json"
CONTENT_SCHEMA = "buildschmiede.map-content.v1"
VERDICTS = ("good", "neutral", "bad", "unknown")
KINDS = ("block", "plus", "minus", "even", "gap", "info")
SOURCES = ("client", "atlas", "tips", "community", "density", "state", "gap")
SUGGESTIONS = 3

# What a goal needs on the map: a league goal its league's content, an Atlas goal the extra content of the Atlas its
# plan stars (more Strongboxes, Rogue Exiles, Essences), as the client's EndgameMapContent names it.
CONTENT = {"abyss": "Abyss", "breach": "Breach", "delirium": "Delirium", "ritual": "Ritual",
           "expedition": "Expedition", "temple": "Incursion", "strongboxes": "ConquerorsAdditionalStrongbox",
           "essences": "ConquerorsAdditionalEssence", "exiles": "ConquerorsAdditionalExiles"}
ATLAS_NEEDS = {"runes": ("strongboxes",), "bases": ("exiles", "strongboxes"), "tablets": ("exiles",),
               "essences": ("essences",)}
LEAGUES = ("abyss", "breach", "delirium", "ritual", "expedition", "temple")
# The supplies of the map tips and the players' reports a goal is after; the reports that speak against it.
GOAL_REPORTS = {"currency": ("currency",), "runes": ("runes", "strongboxes"), "bases": ("bases", "strongboxes"),
                "levelling": ("density",), "waystones": ("waystones",), "tablets": ("tablets",)}
GOAL_AGAINST = {"levelling": ("density-low",)}
# The reports of a league's content: they weigh like a list where the list has no row.
LEAGUE_REPORTS = {"abyss": ("abyss",)}
LEAGUE_AGAINST = {"abyss": ("abyss-low",)}
# Regional nodes whose English game text serves a need or a goal count for it beside the goal's own key nodes.
REGION_WORDS = {"strongboxes": ("Strongbox",), "exiles": ("Rogue Exile",), "essences": ("Essence",),
                "levelling": ("increased Pack Size", "increased Rare Monsters", "increased Magic Monsters")}
# The states the map card offers without a goal: those built for one goal.
STRONG_STATE = 3
# Of the map itself: the layout is said for every goal but weighs for none; the boss counts where the plan farms him.
LAYOUT_REPORTS = {"layout": "info", "layout-bad": "info"}
BOSS_REPORTS = {"boss-easy": "plus", "boss": "minus"}

EXTRA_LABELS = {
    "strongboxes": ("Tresore", "Strongboxes", "Strongboxes"),
    "essences": ("Essenzen", "Essences", "Essences"),
    "exiles": ("Abtrünnige Verbannte", "Rogue Exiles", "Rogue Exiles"),
}
GROUP_LABELS = {
    "All": ("alle Inhalte", "alle Inhalte", "any content"),
    "DisallowAll": ("keine Inhalte", "keine Inhalte", "no content"),
    "BasicContentOnly": ("nur Liga-Inhalte und mächtige Kartenbosse", "nur League-Inhalte und Powerful Map Bosses",
                         "only league content and Powerful Map Bosses"),
    "FortressTower": ("nur Liga-Inhalte, mächtige Kartenbosse und den Turm",
                      "nur League-Inhalte, Powerful Map Bosses und den Tower",
                      "only league content, Powerful Map Bosses and the tower"),
    "IrradiatedOnly": ("nur „Bestrahlt“", "nur „Irradiated“", "only Irradiated"),
    "IrradiatedAndPowerfulBossOnly": ("nur „Bestrahlt“ und mächtige Kartenbosse",
                                      "nur „Irradiated“ und Powerful Map Bosses",
                                      "only Irradiated and Powerful Map Bosses"),
    "QuestAreaOnly": ("nur Quest-Inhalte", "nur Quest-Inhalte", "only quest content"),
    "ConquerorMissions": ("nur Eroberer-Missionen", "nur Conqueror-Missionen", "only Conqueror missions"),
    "MovingPlatform": ("nur Expedition und Abgrund", "nur Expedition und Abyss", "only Expedition and Abyss"),
}
# A list's rating of a map for a mechanic: what it counts for the verdict and how it reads.
DENSITY_RATINGS = {"outstanding": ("plus", 3), "very-good": ("plus", 2), "good": ("plus", 1), "mid": ("even", 0),
                   "bad": ("minus", 2)}
DENSITY_LABELS = {"outstanding": ("überragend", "überragend", "outstanding"),
                  "very-good": ("sehr gut", "sehr gut", "very good"), "good": ("gut", "gut", "good"),
                  "mid": ("mittel", "mittel", "middling"), "bad": ("schlecht", "schlecht", "bad")}
# What a list says about a map's layout, in our own words.
LAYOUT_LABELS = {
    "narrow": ("enge Wege", "enge Wege", "narrow paths"),
    "some-narrow": ("teils enge Wege", "teils enge Wege", "some narrow paths"),
    "very-narrow": ("sehr enge Map", "sehr enge Map", "a very narrow map"),
    "narrow-long": ("sehr enge Wege und eine lange Map", "sehr enge Wege und eine lange Map",
                    "very narrow paths and a long map"),
    "cramped": ("etwas eng und verbaut", "etwas eng und verbaut", "somewhat narrow and cramped"),
    "awkward": ("sehr verwinkelt", "sehr verwinkelt", "a very awkward layout"),
    "long": ("sehr lang und groß", "sehr lang und groß", "very long and big"),
    "ledges": ("viele Kanten", "viele Kanten", "many ledges"),
    "hallways": ("viele enge Gänge", "viele enge Gänge", "many narrow hallways"),
    "chokepoints": ("viele Engstellen und Wände", "viele Engstellen und Wände", "many chokepoints and walls"),
}

TEXT = {
    "good": ("Gute Map für {goal}", "Gute Map für {goal}", "A good map for {goal}"),
    "neutral": ("Normale Map für {goal}", "Normale Map für {goal}", "An ordinary map for {goal}"),
    "bad": ("Schwache Map für {goal}", "Schwache Map für {goal}", "A weak map for {goal}"),
    "unknown": ("Zu {goal} ist hier nichts belegt", "Zu {goal} ist hier nichts belegt",
                "Nothing is known here about {goal}"),
    "suits": ("Eignet sich für {goals}", "Eignet sich für {goals}", "Suits {goals}"),
    "nothing": ("Für diese Map ist nichts Besonderes belegt", "Für diese Map ist nichts Besonderes belegt",
                "Nothing special is known about this map"),
    "possible": ("{mechanic} kann hier erscheinen", "{mechanic} kann hier erscheinen", "{mechanic} can come up here"),
    "allowed": ("{mechanic} kann hier erscheinen: {map} bekommt vom Atlas {group}.",
                "{mechanic} kann hier erscheinen: {map} bekommt vom Atlas {group}.",
                "{mechanic} can come up here: {map} gets {group} from the Atlas."),
    "block": ("Hier kann kein {mechanic} erscheinen: Laut Spieldaten bekommt {map} vom Atlas {group}.",
              "Hier kann kein {mechanic} erscheinen: Laut Spieldaten bekommt {map} vom Atlas {group}.",
              "No {mechanic} can come up here: the game files give {map} {group} from the Atlas."),
    "extras": ("Keine Atlas-Zusätze wie mehr {extra}: {map} bekommt {group}.",
               "Keine Atlas-Zusätze wie mehr {extra}: {map} bekommt {group}.",
               "No Atlas extras such as more {extra}: {map} gets {group}."),
    "here": ("„{node}“ wirkt hier (Region {region}): {option}",
             "„{node}“ wirkt hier (Region {region}): {option}",
             "“{node}” works here ({region} region): {option}"),
    "away": ("„{node}“ wirkt nur in der Region {region}, {map} liegt dort nicht.",
             "„{node}“ wirkt nur in der Region {region}, {map} liegt dort nicht.",
             "“{node}” works only in the {region} region, and {map} is not there."),
    "away_many": ("{nodes} wirken nur in der Region {region}, {map} liegt dort nicht.",
                  "{nodes} wirken nur in der Region {region}, {map} liegt dort nicht.",
                  "{nodes} work only in the {region} region, and {map} is not there."),
    "and": (" und ", " und ", " and "),
    "could": ("„{node}“ würde hier wirken: {map} liegt in der Region {region}.",
              "„{node}“ würde hier wirken: {map} liegt in der Region {region}.",
              "“{node}” would work here: {map} lies in the {region} region."),
    "tip": ("{tag} (Map-Tipp, {source})", "{tag} (Map-Tipp, {source})", "{tag} (map tip, {source})"),
    "reported": ("{count} Spieler melden hier {report}.", "{count} Spieler melden hier {report}.",
                 "{count} players report {report} here."),
    "gap": ("Wie viel {mechanic} diese Map hat, ist noch nicht belegt.",
            "Wie viel {mechanic} diese Map hat, ist noch nicht belegt.",
            "How much {mechanic} this map holds is not known yet."),
    "density": ("Für {mechanic} {rating} ({patch}){counts}.", "Für {mechanic} {rating} ({patch}){counts}.",
                "{rating} for {mechanic} ({patch}){counts}."),
    "patch": ("Stand {patch}", "Stand {patch}", "patch {patch}"),
    "before": ("Stand {patch}, vor 1.0", "Stand {patch}, vor 1.0", "patch {patch}, before 1.0"),
    "pits": (": {pits} Gruben, dazu {extra} zusätzliche", ": {pits} Pits, dazu {extra} zusätzliche",
             ": {pits} pits plus {extra} additional"),
    "layout": (" Layout: {layout}.", " Layout: {layout}.", " Layout: {layout}."),
    "no_data": ("Für {mechanic} hat diese Map noch keine Daten ({patch}).",
                "Für {mechanic} hat diese Map noch keine Daten ({patch}).",
                "No data for {mechanic} on this map yet ({patch})."),
    "state": ("„{name}“ auf dem Atlas: {text}", "„{name}“ auf dem Atlas: {text}", "“{name}” on the Atlas: {text}"),
    "later": ("„{node}“ wirkt erst ab T{tier}, nach dem Brennenden Monolithen.",
              "„{node}“ wirkt erst ab T{tier}, nach The Burning Monolith.",
              "“{node}” works only from T{tier}, after the Burning Monolith."),
}


def text(key, language, **values):
    return label(TEXT[key], language).format(**values)


@dataclass(frozen=True)
class Reason:
    kind: str  # block, plus, minus, even, gap or info
    source: str  # client, atlas, tips, community, density or gap
    text: str
    node: str = ""  # an Atlas node the reason is about, to show it in the tree
    weight: int = 1
    url: str = ""  # where the source can be read


@dataclass(frozen=True)
class Strategy:
    """What the Atlas planner plans: the goal, the further goals of other sub-trees, the tablets in the Map Device,
    the own Atlas tree and the Atlas points per sub-tree."""

    goal: str = ""
    others: tuple = ()
    tablets: tuple = ()  # the bases of the Map Device's slots, in order
    allocation: object = None
    budgets: tuple = ()  # (sub-tree, points) pairs
    farm: str = ""  # the farming strategy the goal comes from


@dataclass(frozen=True)
class Farming:
    """The short view of what one farms: the goal with its icon, the tablets, the Atlas points and the tree's score."""

    goal: str
    label: str
    icon: str
    tablets: tuple  # (base name, count) pairs
    spent: int | None
    budget: int | None
    score: int | None


@dataclass(frozen=True)
class Judgement:
    goal: str
    verdict: str
    score: int
    reasons: tuple


@dataclass(frozen=True)
class Advice:
    map_id: str
    goal: str  # the goal judged; "" without one
    verdict: str  # good, neutral, bad or unknown
    title: str
    reasons: tuple
    suggestions: tuple  # (goal key, label) of the goals the map suits, best first
    farming: Farming | None
    states: tuple = ()  # (state id, name, text) of the Atlas states the card offers to tap
    ask: tuple = ()  # the report scales the card asks for (poe2_map_tips.ASKED_RATINGS)


# Data ------------------------------------------------------------------------------------------------------------

def validate_content(data):
    if not isinstance(data, dict) or data.get("schema") != CONTENT_SCHEMA:
        raise ValueError("unknown map content schema")
    groups, maps = data.get("groups"), data.get("maps")
    if not isinstance(groups, dict) or not isinstance(maps, dict):
        raise ValueError("map content without groups or maps")
    for name, content in groups.items():
        if content is not None and not (isinstance(content, list) and all(isinstance(item, str) for item in content)):
            raise ValueError(f"content group {name} is no list")
    for map_id, group in maps.items():
        if group not in groups:
            raise ValueError(f"{map_id}: unknown content group {group}")
    density = data.get("density", {})
    if not isinstance(density, dict):
        raise ValueError("density is no mapping")
    for mechanic, found in density.items():
        source = found.get("source") if isinstance(found, dict) else None
        if not isinstance(source, dict) or not str(source.get("patch", "")).strip():
            raise ValueError(f"density {mechanic}: a stand (patch) needed")
        for map_id, row in (found.get("maps") or {}).items():
            if row.get("rating") not in DENSITY_RATINGS:
                raise ValueError(f"density {mechanic} {map_id}: unknown rating")
            if row.get("layout") and row["layout"] not in LAYOUT_LABELS:
                raise ValueError(f"density {mechanic} {map_id}: unknown layout")
    return data


@lru_cache(maxsize=1)
def load_content(path=CONTENT_FILE):
    try:
        return validate_content(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {"schema": CONTENT_SCHEMA, "groups": {}, "maps": {}, "density": {}}


@lru_cache(maxsize=1)
def _lexicon():
    try:
        return {entry["id"]: entry for entry in json.loads(MAPS_PATH.read_text(encoding="utf-8"))["entries"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def map_regions(map_id):
    """The Atlas regions of a map, in the map lexicon's English names ("Grassland", "Breach Stronghold")."""
    entry = _lexicon().get(map_id) or {}
    fact = next((fact for fact in entry.get("facts", ()) if fact.get("label", {}).get("en") == "Atlas regions"), None)
    if not fact:
        return ()
    return tuple(region for region in re.split(r", | and ", fact["value"].get("en", "")) if region)


def allowed(content, map_id, need):
    """True when the Atlas can give the map the content a need asks for, False when its set leaves it out, None when
    the client names no set for the map."""
    group = content.get("maps", {}).get(map_id)
    if group is None or group not in content.get("groups", {}):
        return None
    listed = content["groups"][group]
    return True if listed is None else CONTENT[need] in listed


# Labels ----------------------------------------------------------------------------------------------------------

def goal_label(goal_key, language, tree=None):
    """The goal's name; a league goal with its league first ("Abgrund: Omen")."""
    goal = GOAL_BY_KEY[goal_key]
    name = label(goal.labels, language)
    if goal.tree == MAIN_TREE:
        return name
    return f"{(tree or load_tree()).tree_name(goal.tree, language)}: {name}"


def need_label(need, language, tree=None):
    if need in LEAGUES:
        return (tree or load_tree()).tree_name(need, language)
    return label(EXTRA_LABELS[need], language)


def region_label(region, language):
    found = region_maps(region)
    return label(found[0], language) if found else region


def needs_of(goal_key):
    goal = GOAL_BY_KEY[goal_key]
    return (goal.tree,) if goal.tree != MAIN_TREE else ATLAS_NEEDS.get(goal_key, ())


def farms_boss(goal_key):
    plan = plan_for(goal_key)
    return plan is not None and "overseer" in plan.slots


# The verdict -----------------------------------------------------------------------------------------------------

EFFECT_LINES = 2


@dataclass(frozen=True)
class Serving:
    """A regional node that serves a goal through its game text (REGION_WORDS), like a Key of the goal."""

    node: str
    accept: tuple = ()
    weight: int = 1
    words: tuple = ()


def regional_keys(goal, tree):
    """The goal's key nodes and the regional nodes whose game text serves its needs or the goal itself."""
    words = tuple(word for need in (*needs_of(goal.key), goal.key) for word in REGION_WORDS.get(need, ()))
    keys = list(goal.keys)
    if not words:
        return keys
    taken = {key.node for key in goal.keys}
    for ident in tree.regions:
        if ident in taken:
            continue
        node = tree.nodes[ident]
        if node.get("choices"):
            accept = tuple(choice["id"] for choice in node["choices"]
                           if any(word in line for line in choice["stats"].get("en", ()) for word in words))
            if accept:
                keys.append(Serving(ident, accept, 1, words))
        elif any(word in line for line in node.get("stats", {}).get("en", ()) for word in words):
            keys.append(Serving(ident, (), 1, words))
    return keys


def _node_effect(tree, ident, option, language, words=()):
    """What a node does, short: the picked option, else the lines that serve the goal, else its first lines."""
    if option is not None:
        return tree.option_text(ident, option, language)
    stats = tree.nodes[ident].get("stats", {})
    english = list(stats.get("en") or ())
    lines = list(stats.get(game_language(language)) or english)
    if words and len(lines) == len(english):
        lines = [line for line, plain in zip(lines, english) if any(word in plain for word in words)] or lines
    return " / ".join(lines[:EFFECT_LINES]) + (" …" if len(lines) > EFFECT_LINES else "")


def _quoted(name, language):
    return f"“{name}”" if language == "en" else f"„{name}“"


def _region_reasons(goal, map_id, regions, allocation, language, tree, level=None):
    """The goal's nodes that work in one region (regional_keys). Held ones that work here count for the map; when
    none of the held ones works here, each counts against it (a goal with masteries in three regions is no worse for
    a map of one of them). A missing one that would work here is said without weight, and so is a held mastery below
    its area level."""
    here, away, could, later = [], [], [], []
    title = map_title(map_id, language) or map_id
    for key in regional_keys(goal, tree):
        region = tree.region(key.node)
        if region is None:
            continue
        held = allocation is not None and key.node in allocation.nodes
        picked = allocation.choices.get(key.node) if held else None
        fits = held and (not tree.nodes[key.node].get("choices") or (picked is not None and
                                                                      (not key.accept or picked in key.accept)))
        needed = tree.nodes[key.node].get("level")
        if fits and region in regions and level is not None and needed and level < needed:
            later.append((key, needed))
        elif fits:
            (here if region in regions else away).append((key, region, picked))
        elif not held and region in regions:
            could.append((key, region))
    reasons = []
    for key, region, picked in here:
        effect = _node_effect(tree, key.node, picked, language, getattr(key, "words", ()))
        reasons.append(Reason("plus", "atlas", text("here", language, node=tree.name(key.node, language),
                                                     region=region_label(region, language), option=effect),
                              key.node, key.weight))
    for key, needed in later:
        reasons.append(Reason("info", "atlas", text("later", language, node=tree.name(key.node, language),
                                                     tier=level_tier(needed)), key.node))
    if not here and not later:
        # One reason per region, as heavy as its heaviest node: two nodes of one region are one plan.
        for region in dict.fromkeys(region for _, region, _ in away):
            keys = [key for key, other, _ in away if other == region]
            where = region_label(region, language)
            if len(keys) == 1:
                line = text("away", language, node=tree.name(keys[0].node, language), region=where, map=title)
            else:
                names = label(TEXT["and"], language).join(_quoted(tree.name(key.node, language), language)
                                                           for key in keys)
                line = text("away_many", language, nodes=names, region=where, map=title)
            reasons.append(Reason("minus", "atlas", line, keys[0].node, max(key.weight for key in keys)))
    for key, region in could:
        reasons.append(Reason("info", "atlas", text("could", language, node=tree.name(key.node, language),
                                                     region=region_label(region, language), map=title), key.node))
    return reasons


def _density_reason(found, map_id, mechanic, language):
    """What a mechanic's list says about the map: its rating with the counts and the list's stand, in our own words
    and without a name or a source (Fabi, 18.12.2026); that the map is not on the list; or, without a list, that
    nothing is known yet."""
    if not found:
        return Reason("gap", "gap", text("gap", language, mechanic=mechanic))
    source = found["source"]
    patch = text("before" if str(source["patch"]).startswith("0.") else "patch", language, patch=source["patch"])
    row = (found.get("maps") or {}).get(map_id)
    if row is None:
        return Reason("gap", "density", text("no_data", language, mechanic=mechanic, patch=patch))
    kind, weight = DENSITY_RATINGS[row["rating"]]
    counts = text("pits", language, pits=row["pits"], extra=row.get("extra", 0)) if "pits" in row else ""
    line = text("density", language, mechanic=mechanic, rating=label(DENSITY_LABELS[row["rating"]], language),
                patch=patch, counts=counts)
    if row.get("layout") in LAYOUT_LABELS:
        line += text("layout", language, layout=label(LAYOUT_LABELS[row["layout"]], language))
    return Reason(kind, "density", line[:1].upper() + line[1:], weight=weight)


def _state_reasons(content, goal_key, states, language):
    """The tapped Atlas states that serve the goal: its needs, or the goal itself."""
    needs = set(needs_of(goal_key))
    reasons = []
    for ident in states:
        state = content.get("states", {}).get(ident)
        if not state or not (needs & set(state.get("needs", ())) or goal_key in state.get("goals", ())):
            continue
        name = state["name"]["de" if language == "de" else "en"]
        line = state["text"]["de" if language == "de" else "en"]
        reasons.append(Reason("plus", "state", text("state", language, name=name, text=line),
                              weight=state.get("weight", 1)))
    return reasons


def state_regions(content, states):
    """The biomes the tapped states make the map count as ("Also counts as a Water Area")."""
    return tuple(content["states"][ident]["region"] for ident in states
                 if content.get("states", {}).get(ident, {}).get("region"))


def judge(map_id, goal_key, language, *, strategy=None, content=None, tips=(), reports=(), regions=None,
          tree=None, states=(), level=None):
    """How well a map serves a goal: the verdict, a score (plus minus minus) and the reasons, strongest first.

    tips: the map's tips as MapTips.for_map gives them (only verified ones without regions count, the regions are the
    Atlas tree's business); reports: (kind, players) as MapTips.community_supplies gives them; states: the Atlas
    states tapped on the map card; level: the area level of the run, for the masteries."""
    tree = tree or load_tree()
    content = content if content is not None else load_content()
    regions = tuple(regions) if regions is not None else map_regions(map_id)
    regions = tuple(dict.fromkeys(regions + state_regions(content, states)))
    allocation = strategy.allocation if strategy is not None else None
    goal = GOAL_BY_KEY[goal_key]
    title = map_title(map_id, language) or map_id
    group = content.get("maps", {}).get(map_id)
    reasons = []
    for need in needs_of(goal_key):
        mechanic = need_label(need, language, tree)
        possible = allowed(content, map_id, need)
        if possible is False and need in LEAGUES:
            reasons.append(Reason("block", "client", text("block", language, mechanic=mechanic, map=title,
                                                           group=label(GROUP_LABELS.get(group, (group,) * 3),
                                                                       language)), weight=3))
        elif possible is False:
            reasons.append(Reason("minus", "client", text("extras", language, extra=mechanic, map=title,
                                                           group=label(GROUP_LABELS.get(group, (group,) * 3),
                                                                       language))))
        if need in LEAGUES and possible:
            reasons.append(Reason("info", "client", text("allowed", language, mechanic=mechanic, map=title,
                                                          group=label(GROUP_LABELS.get(group, (group,) * 3),
                                                                      language))))
        if need in LEAGUES and possible is not False:
            reasons.append(_density_reason(content.get("density", {}).get(need), map_id, mechanic, language))
    reasons += _region_reasons(goal, map_id, regions, allocation, language, tree, level)
    reasons += _state_reasons(content, goal_key, states, language)
    wanted = GOAL_REPORTS.get(goal_key, ())
    league_wanted, league_against = LEAGUE_REPORTS.get(goal.tree, ()), LEAGUE_AGAINST.get(goal.tree, ())
    for tip in tips:
        # A tip with a topic of its own (Castaway: Gold) is not about its supply.
        if (tip.get("badge") == "verified" and not tip.get("regions") and tip.get("supply") in wanted
                and not tip.get("topic")):
            tag = (tip.get("tag") or {}).get(language) or (tip.get("tag") or {}).get("en") or tip["text"][language]
            reasons.append(Reason("plus", "tips", text("tip", language, tag=tag,
                                                        source=(tip.get("source") or {}).get("label", "")), weight=2))
    for kind, count in reports:
        if kind in league_wanted or kind in league_against:
            # Players say how much of the league the map holds: no longer a gap of the list.
            reasons = [reason for reason in reasons if not (reason.kind == "gap" and reason.source == "density")]
            reasons.append(Reason("plus" if kind in league_wanted else "minus", "community",
                                  text("reported", language, count=count,
                                       report=label(REPORT_PHRASES[kind], language)), weight=2))
            continue
        sign = ("plus" if kind in wanted else "minus" if kind in GOAL_AGAINST.get(goal_key, ())
                else LAYOUT_REPORTS.get(kind) or (BOSS_REPORTS.get(kind) if farms_boss(goal_key) else None))
        if sign:
            reasons.append(Reason(sign, "community", text("reported", language, count=count,
                                                           report=label(REPORT_PHRASES[kind], language))))
    score = (sum(reason.weight for reason in reasons if reason.kind == "plus")
             - sum(reason.weight for reason in reasons if reason.kind in ("minus", "block")))
    if any(reason.kind == "block" for reason in reasons):
        verdict = "bad"
    elif score > 0:
        verdict = "good"
    elif score < 0:
        verdict = "bad"
    elif any(reason.kind in ("plus", "minus", "even") for reason in reasons):
        verdict = "neutral"
    else:
        verdict = "unknown"
    # What carries the verdict first: a good map's pluses, else what speaks against it; gaps and notes last.
    order = (("block", "plus", "minus") if verdict == "good" else ("block", "minus", "plus")) + ("even", "gap", "info")
    reasons.sort(key=lambda reason: (order.index(reason.kind), -reason.weight))
    return Judgement(goal_key, verdict, score, tuple(reasons))


def candidates(strategy=None):
    """The goals a map is weighed for: the seven Atlas goals and, per league, the chosen goal or its first."""
    chosen = {GOAL_BY_KEY[key].tree: key for key in ((strategy.goal,) + strategy.others if strategy else ())
              if key in GOAL_BY_KEY}
    keys = [key for key, goal in GOAL_BY_KEY.items() if goal.tree == MAIN_TREE]
    for league in LEAGUES:
        keys.append(chosen.get(league) or next(key for key, goal in GOAL_BY_KEY.items() if goal.tree == league))
    return keys


def farming(strategy, language, tree=None):
    if strategy is None or strategy.goal not in GOAL_BY_KEY:
        return None
    tree = tree or load_tree()
    goal = GOAL_BY_KEY[strategy.goal]
    counts = {}
    for base in strategy.tablets:
        counts[base] = counts.get(base, 0) + 1
    tablets = tuple((base_name(base, language), count) for base, count in counts.items())
    budget = dict(strategy.budgets).get(goal.tree)
    spent = score = None
    if strategy.allocation is not None:
        spent = sum(1 for ident in strategy.allocation.nodes if tree.tree_of(ident) == goal.tree)
        if spent:
            score = rate(strategy.allocation, goal, budget).score
    return Farming(goal.key, goal_label(goal.key, language, tree), goal.icon, tablets, spent, budget, score)


def offered_states(content, goal_key, map_id, chosen=(), away=(), language="de"):
    """(id, name, text) of the Atlas states the card offers: with a goal those that serve it and the biomes its
    nodes work in elsewhere (away), without one the states built for a goal; the tapped ones always."""
    states = content.get("states", {})
    needs = set(needs_of(goal_key)) if goal_key else set()
    offered = []
    for ident, state in states.items():
        if goal_key:
            wanted = (needs & set(state.get("needs", ())) or goal_key in state.get("goals", ())
                      or state.get("region") in away)
        else:
            wanted = state.get("weight", 0) >= STRONG_STATE
        if wanted or ident in chosen:
            word = "de" if language == "de" else "en"
            offered.append((ident, state["name"][word], state["text"][word]))
    return tuple(offered)


def _asked(content, map_id, strategy, goal):
    """The report scales to ask for: Abyss where one farms it (the goal or tablets) and its list has no row."""
    farms = (goal and GOAL_BY_KEY[goal].tree == "abyss") or (strategy is not None and "abyss" in strategy.tablets)
    if not farms or allowed(content, map_id, "abyss") is False:
        return ()
    listed = (content.get("density", {}).get("abyss") or {}).get("maps") or {}
    return () if map_id in listed else ("abyss",)


def advise(map_id, strategy, language, *, content=None, tips=(), reports=(), regions=None, tree=None, states=(),
           level=None):
    """The advice for the map one is in: the verdict for the strategy's goal with its reasons, the short view of what
    one farms and the goals the map suits better (all of them without a goal), the Atlas states to tap and the
    report scales to ask for. states: the tapped ones; level: the area level of the run."""
    tree = tree or load_tree()
    content = content if content is not None else load_content()
    regions = tuple(regions) if regions is not None else map_regions(map_id)
    states = tuple(states)
    weigh = dict(strategy=strategy, content=content, tips=tips, reports=reports, regions=regions, tree=tree,
                 states=states, level=level)
    goal = strategy.goal if strategy is not None and strategy.goal in GOAL_BY_KEY else ""
    others = [judge(map_id, key, language, **weigh) for key in candidates(strategy) if key != goal]
    others = sorted((item for item in others if item.verdict == "good"), key=lambda item: -item.score)
    ask = _asked(content, map_id, strategy, goal)
    if goal:
        found = judge(map_id, goal, language, **weigh)
        better = [item for item in others if item.score > found.score] if found.verdict != "good" else []
        title = text(found.verdict, language, goal=goal_label(goal, language, tree))
        league = GOAL_BY_KEY[goal].tree
        if found.verdict == "unknown" and league != MAIN_TREE and allowed(content, map_id, league):
            title = text("possible", language, mechanic=need_label(league, language, tree))
        suggestions = tuple((item.goal, goal_label(item.goal, language, tree)) for item in better[:SUGGESTIONS - 1])
        away = {tree.region(reason.node) for reason in found.reasons
                if reason.kind == "minus" and reason.source == "atlas" and reason.node}
        return Advice(map_id, goal, found.verdict, title, found.reasons, suggestions, farming(strategy, language, tree),
                      offered_states(content, goal, map_id, states, away, language), ask)
    offered = offered_states(content, "", map_id, states, (), language)
    suggestions = tuple((item.goal, goal_label(item.goal, language, tree)) for item in others[:SUGGESTIONS])
    if suggestions:
        title = text("suits", language, goals=", ".join(name for _, name in suggestions))
        found = [reason for item in others[:SUGGESTIONS] for reason in item.reasons]
        reasons = tuple(dict.fromkeys([reason for reason in found if reason.kind == "plus"] +
                                      [reason for reason in found if reason.kind == "info"
                                       and reason.source == "community"]))
        return Advice(map_id, "", "good", title, reasons, suggestions, None, offered, ask)
    return Advice(map_id, "", "unknown", text("nothing", language), (), (), None, offered, ask)


# The Atlas planner's state ---------------------------------------------------------------------------------------

def device_bases(state, goal_key):
    """The bases in the Map Device for a goal: its plan's, with the bases and own tablets one put in when the device
    plans for this goal."""
    plan = plan_for(goal_key)
    if plan is None:
        return ()
    bases = [*plan.slots, *((plan.city,) if state.device_city else ())]
    if state.device_key != goal_key:
        return tuple(bases)
    for number in range(1, len(bases) + 1):
        own = state.device_own.get(number)
        tablet = parse_tablet(state.own_tablets[own]) if own is not None and own < len(state.own_tablets) else None
        bases[number - 1] = tablet.base if tablet else state.device_bases.get(number, bases[number - 1])
    return tuple(bases)


def strategy_from_state(state):
    """The Strategy of an AtlasTreeState: the goal the Map Device plans for when it is chosen, else the first chosen
    league goal, else the Atlas tree's goal."""
    chosen = [key for key in state.goals.values() if key in GOAL_BY_KEY]
    leagues = [key for key in chosen if GOAL_BY_KEY[key].tree != MAIN_TREE]
    goal = (state.device_key if state.device_key in chosen else
            leagues[0] if leagues else state.goals.get(MAIN_TREE, ""))
    goal = goal if goal in GOAL_BY_KEY else ""
    return Strategy(goal, tuple(key for key in chosen if key != goal), device_bases(state, goal) if goal else (),
                    state.mine, tuple(sorted(state.budgets.items())),
                    getattr(state, "strategy", "") if goal and goal in getattr(state, "strategy_goals", {}).values() else "")


__all__ = ["Advice", "Farming", "Judgement", "LANGUAGES", "Reason", "Strategy", "advise", "allowed",
           "candidates", "device_bases", "farming", "goal_label", "judge", "load_content", "map_regions",
           "offered_states", "regional_keys", "state_regions", "strategy_from_state", "validate_content"]
