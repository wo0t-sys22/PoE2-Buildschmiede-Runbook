"""The Endgame pages "Atlas-Fortschritt" and "Atlas-Quests" in the look of the Farm page (Fabi, 23.12.2026): pictures
instead of text rows, the next step large, everything else a click away.

The first half reads what the pages show without Tk (tier_view, way_view, topic_sections, quest_view). The second half
draws it with the Farm's pieces (poe2_farm_steps.StepCanvas); only the walkthrough of a quest step stays in the reader's
Tk text below its card. The check ids, quest ids and preferences are those of EndgamePanel and never change here.
"""

from __future__ import annotations

import re
import tkinter as tk

from poe2_atlas_looks import DISC, SELECT, TEXT_LIGHT, linespace, measure
from poe2_atlas_tree_ui import FONT_STEP
from poe2_build_art import _currency_pack, market_item_art_ref
from poe2_endgame_atlas_ui import (ATLAS_GLOSSARY_REFS, ATLAS_TERM_ROLES, FORTRESS_ART, MASTER_QUEST_ART, PATH_ART,
                                   PATH_BOSSES, PATH_HEADING, PATH_LEAGUES, PATH_MASTERS, PATH_MODES, PATH_ORDER,
                                   PATH_STATES, QUEST_ART, QUEST_FACT_LABELS, QUEST_GROUPS, STAGE_GOALS, TABLET_ART,
                                   TARGET_TIP, TARGET_TIP_TITLE, TIER_STEPS, TIP_UNDERSTOOD, WAYSTONE_ART, atlas_path,
                                   league_role, path_text)
from poe2_farm_steps import (BODY, DONE, DONE_TEXT, LEAD, SMALL, STOP, TICK, TICK_TEXT, TITLE, Label, StepCanvas, Tile,
                             text as farm_text)
from poe2_language import display_label
from poe2_map_tips import SUPPLIES, SUPPLY_LABELS, label as supply_label
from poe2_overlay_controls import detail_variant
from poe2_overlay_theme_art import mix_color
from poe2_r18_features import hud_check_id, term_matches

TEXT = {
    "next": ("Nächster Schritt", "Nächster Schritt", "Next step"),
    "step": ("Schritt {number}", "Schritt {number}", "Step {number}"),
    "guide": ("Anleitung", "Anleitung", "Walkthrough"),
    "steps": ("{count} Schritte", "{count} Schritte", "{count} steps"),
    "task": ("Nächste Atlasaufgabe", "Nächste Atlasaufgabe", "Next Atlas quest"),
    "to_steps": ("Zu den Questschritten", "Zu den Questschritten", "View quest steps"),
    "full": ("Ausführlich", "Ausführlich", "In detail"),
    "short": ("Kompakt", "Kompakt", "Compact"),
    "more": ("Mehr zu dieser Stufe", "Mehr zu dieser Stufe", "More on this tier"),
    "supply": ("Was suchst du?", "Was suchst du?", "What are you looking for?"),
    "checked": ("Geprüft am {date}", "Geprüft am {date}", "Checked on {date}"),
    "tier": ("So spielst du diese Stufe", "So spielst du diese Stufe", "Playing this tier"),
    "farming": ("Ausrüstung farmen", "Ausrüstung farmen", "Gear to farm"),
    "tactics": ("Spielweise", "Spielweise", "Map tactics"),
    "slots": ("Tafelplätze", "Tablet-Slots", "Tablet slots"),
    "slot": ("{count} Tafel", "{count} Tablet", "{count} tablet"),
    "slot_count": ("{count} Tafeln", "{count} Tablets", "{count} tablets"),
    "no_map": ("Dazu ist noch keine Map bekannt. In einer Map fragt die Kampagnenseite, was dir aufgefallen ist: Ab 10 "
               "Meldungen zeigt das Runbook es hier.",
               "Dazu ist noch keine Map bekannt. In einer Map fragt die Kampagnenseite, was dir aufgefallen ist: Ab 10 "
               "Meldungen zeigt das Runbook es hier.",
               "No map is known for this yet. In a map, the campaign page asks what you noticed: from 10 reports the "
               "Runbook shows it here."),
    "regular": ("Normal", "Normal", "Regular"),
    "boss": ("Boss", "Boss", "Boss"),
    "rares": ("Selten", "Rares", "Rares"),
    "others": ("Übrige", "Übrige", "Others"),
    "irradiated": ("Bestrahlt", "Irradiated", "Irradiated"),
}
TOPICS = {
    "entry": ("Einstieg", "Einstieg", "Getting started"),
    "advanced": ("Für Erfahrene", "Für Erfahrene", "Experienced"),
    "supplies": ("Vorräte", "Vorräte", "Supplies"),
    "bases": ("Basen und Gegenstandsstufe", "Bases und Itemlevel", "Bases and item level"),
}

# Pictures ------------------------------------------------------------------------------------------------------------
# Every one shows what it stands for: the item a step gives, the boss, the person who gives the quest, the game's own
# emblem of a place. "currency." and "market." name a picture of the item packs, "atlas/tree/…" one of the Atlas tree.
ASH_ART, DIVINITY_ART = "quests/arbiter-of-ash", "quests/arbiter-of-divinity"
STAGE_ART = {"early": FORTRESS_ART, "mid": ASH_ART, "late": DIVINITY_ART}
TOWER_ART = "atlas/tree/82"  # "Spires of the Precursors"
QUESTLINE_ART = {
    "atlas-precursors": FORTRESS_ART, **MASTER_QUEST_ART,
    "atlas-delirium": QUEST_ART["delirium"], "atlas-ritual": QUEST_ART["ritual"], "atlas-breach": QUEST_ART["breach"],
    "atlas-abyss": QUEST_ART["abyss"], "atlas-expedition": QUEST_ART["expedition"],
    "atlas-temple": QUEST_ART["atziri"],
}
STEP_ART = {
    "atlas-precursors.start": WAYSTONE_ART,
    "atlas-precursors.tower": TOWER_ART,
    "atlas-precursors.western": "campaign/boss:geonor",
    "atlas-precursors.eastern": "campaign/boss:doryani",
    "atlas-precursors.ash": ASH_ART,
    "atlas-precursors.patriarch": "currency.origin-spark",
    "atlas-precursors.matriarch": "currency.origin-cradle",
    "atlas-precursors.divinity": DIVINITY_ART,
    "atlas-doryani.nexus": "atlas/tree/117",  # "Heart of Corruption"
    "atlas-doryani.next": "campaign/icon/altar",
    "atlas-doryani.fury": "campaign/icon/boss",
    "atlas-hilda.camp": "quests/camp",
    "atlas-hilda.hunt": "ui/atlas-masters/HildaKeystone2-active.png",  # "Mighty Prey"
    "atlas-jado.vault": "atlas/tree/36",  # "Treasured Caches"
    "atlas-jado.others": "ui/atlas-masters/JadoKeystone4-active.png",  # reveals Anomaly Maps
    "atlas-delirium.madox": "quests/madox",
    "atlas-delirium.bosses": "market/modules/site/images/topics/tablet-delirium.webp",
    "atlas-delirium.instill": "market.diluted liquid ire",
    "atlas-delirium.mirror": "atlas/tree/114",  # "The mirrors... the mirrors!"
    "atlas-delirium.raven": "currency.ravens-reflection",
    "atlas-ritual.aoife": "quests/aoife",
    "atlas-ritual.king": "currency.an-audience-with-the-king",
    "atlas-ritual.effigy": "currency.head-of-the-king",
    "atlas-breach.ailith": "quests/ailith",
    "atlas-breach.stone": "currency.breachstone",
    "atlas-breach.cocoon": "currency.breachlord-sac",
    "atlas-abyss.well": "quests/lurking-creature",
    "atlas-abyss.vandroth": "atlas/tree/123",  # "Abyssal Ire": the bosses of the Abyssal Depths
    "atlas-abyss.kulemak": "currency.kulemaks-invitation",
    "atlas-expedition.kingsmarch": "campaign/npc.makoru",
    "atlas-expedition.islands": "currency.expedition-logbook",
    "atlas-expedition.meteor": "currency.the-triskelion-reforged",
    "atlas-temple.lira": "campaign/act3.alva",
    "atlas-temple.architect": "atlas/tree/21",  # "Xipocado's Machinations"
    "atlas-temple.atziri": QUEST_ART["atziri"],
}
# The first thing a step's reward names, where the packs have its picture.
REWARD_ART = {
    "atlas-precursors.start": "topics/book-of-specialisation.webp",
    "atlas-precursors.western": "currency.ancient-crisis-fragment",
    "atlas-precursors.eastern": "currency.weathered-crisis-fragment",
    "atlas-breach.ailith": "currency.lavish-wombgift",
    "atlas-breach.stone": "market/modules/site/images/topics/tablet-breach.webp",
    "atlas-abyss.vandroth": "currency.kulemaks-invitation",
    "atlas-expedition.kingsmarch": "currency.expedition-logbook",
    "atlas-temple.atziri": "",
}
TOPIC_ART = {"entry": "topics/book-of-specialisation.webp", "advanced": "atlas/tree/110",
             "supplies": "topics/strongbox.webp", "bases": "topics/reforging-hammer.png"}
SECTION_ART = {"first-atlas-step": MASTER_QUEST_ART["atlas-doryani"], "tier": TOWER_ART,
               "waystone-reserve": WAYSTONE_ART, "farming": "topics/gear-sceptre.webp",
               "tactics": "campaign/icon/boss", "slots": TABLET_ART, "first-atlas-gear": "topics/gear-sceptre.webp"}
SUPPLY_ART = {"waystones": WAYSTONE_ART, "tablets": TABLET_ART, "runes": "topics/market/Runes",
              "bases": "topics/gear-sceptre.webp", "currency": "topics/market/Currency",
              "items": "topics/strongbox.webp"}
# Pictures that fill their round ground; an item lies on it with a margin.
FULL = ("topics/masters/", "quests/madox", "quests/aoife", "quests/ailith", "quests/lurking", "campaign/npc",
        "campaign/act", "campaign/boss:", "atlas/tree/", "ui/atlas-masters/", FORTRESS_ART, QUEST_ART["atziri"],
        "quests/arbiter")
# Emblems of the game with an empty margin of their own.
MARGIN = {QUEST_ART[key]: 1.32 for key in ("breach", "delirium", "ritual", "expedition")} | {
    QUEST_ART["abyss"]: 1.5, ASH_ART: 1.14, DIVINITY_ART: 1.14, "topics/gear-sceptre.webp": 1.2,
    "topics/reforging-hammer.png": 1.2}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def art_ref(name):
    """The picture of a name above: an item of the currency or the market pack by its key, else the reference itself."""
    kind, _, key = name.partition(".")
    if kind == "currency":
        try:
            return _currency_pack()[1]["currencySources"].get(name, "")
        except (KeyError, OSError, TypeError, ValueError):
            return ""
    return market_item_art_ref(key) if kind == "market" else name


def stations(short):
    """A step's short line "A → B → C." as its stations."""
    return [part.strip().rstrip(".") for part in short.split(" → ") if part.strip().rstrip(".")]


# What the pages show, without Tk --------------------------------------------------------------------------------------
def tier_view(stages, chosen, language, done):
    """The three tiers: name, goal, picture, the one shown and whether all of its milestones are checked."""
    return [{"index": index, "label": stage["label"].removeprefix("Waystones "), "chosen": index == chosen,
             "goal": display_label(STAGE_GOALS[stage["id"]], language), "art": STAGE_ART[stage["id"]],
             "done": done(index)} for index, stage in enumerate(stages)]


def milestone_lines(stage, language, compact):
    full = stage["milestones"]
    brief = stage.get("compact_milestones", {}).get(language, ())
    return brief if compact and len(brief) == len(full) else full


def reached_steps(step_done):
    """The steps of the main quest that are done."""
    return {step for tier in TIER_STEPS for steps in tier for step in steps if step_done(step)}


def tier_step(stage_index, reached):
    """The step of the main quest a tier is at: (step id, whether it is still open); its last one once all are done."""
    steps = [step for steps in TIER_STEPS[stage_index] for step in steps]
    following = next((step for step in steps if step not in reached), "")
    return following or steps[-1], bool(following)


def way_view(stage_index, mode, progress, shown, language):
    """Where to go first: the steps of the path with their state, the one shown and its words."""
    order, states, now = atlas_path(stage_index, mode, progress)
    shown = shown if shown in states else now
    return {"now": now, "shown": shown, "mode": mode, "states": states,
            "steps": [{"key": step, "label": path_text(step, "short", language, mode, states), "art": PATH_ART[step],
                       "state": states[step], "chosen": step == shown} for step in order],
            "state": display_label(PATH_STATES[states[shown]], language),
            "title": path_text(shown, "title", language, mode, states),
            "note": path_text(shown, "note", language, mode, states)}


def way_goals(view, titles, counts, progress, stage_index, language, reached=()):
    """What the shown step of the path leads to: the quests of the first tower (not on the first tier, whose large card
    shows them), the Atlas Masters, the Fortress bosses or the league mechanics, each with its picture, its progress and
    the anchor of its quest."""
    def line(ident, name):
        done, total = counts(ident)
        return {"anchor": ident, "name": name, "art": QUESTLINE_ART[ident],
                "chip": f"{done} / {total}" if total else "", "done": bool(total) and done == total}

    beaten = {"atlas-precursors.ash": progress.get("ash") or progress.get("divinity") or stage_index >= 2,
              "atlas-precursors.divinity": progress.get("divinity")}
    bosses = [{"anchor": ident, "name": titles(ident), "art": STEP_ART[ident], "chip": tier,
               "done": bool(beaten[ident])} for ident, tier in PATH_BOSSES if titles(ident)]
    if view["shown"] == "tower":
        return [{"anchor": ident, "name": titles(ident), "art": STEP_ART[ident], "chip": "", "done": ident in reached}
                for steps in TIER_STEPS[0] for ident in steps if stage_index and titles(ident)]
    if view["shown"] == "master":
        return [line(ident, ident.removeprefix("atlas-").title()) for ident in PATH_MASTERS]
    if view["shown"] == "fortress":
        return bosses
    goals = [line(ident, display_label(names, language)) for ident, names in PATH_LEAGUES.items()]
    if view["states"].get("fortress") == "open":
        # The Fortress goes on alongside up to its last boss.
        goals += [{**boss, "beside": display_label(PATH_STATES["open"], language)}
                  for boss in bosses if not boss["done"]]
    return goals


def topic_sections(panel, topic, stage, language):
    """What "Einstieg" and "Für Erfahrene" hold: the sections with their title and their lines (compact, detailed),
    each line as (check id, text) and maybe a small word above it. The check ids are those of the lines' canonical
    English text (panel._task), whichever version is shown."""
    english, words, task = language == "en", panel._text, panel._task

    def website(placement):
        return [{"key": entry["id"], "title": entry["title"][language], "detail": ("website", entry["id"]),
                 "rows": tuple([(hud_check_id("atlas-reference", entry["id"], number), line)
                                for number, line in enumerate(lines)]
                               for lines in (entry.get("compact", {}).get(language, ()), entry["body"][language]))}
                for entry in panel.data.get("website_sections", ()) if entry["placement"] == placement]

    def listed(lines, shown=None):
        return [(task(line, "•  "), words(say)) for line, say in zip(lines, shown or lines)]

    if topic == "entry":
        quick, early = stage["quick"], stage["id"] == "early"
        full = stage["basis"] if early else [*quick["basis"], *stage["basis"]]
        return [*(website("atlas-entry") if early else ()),
                {"key": "tier", "title": text("tier", language), "detail": ("progression", stage["id"]),
                 "rows": ([(task(tip), words(tip), words(name)) for name, tip in quick["veteran"].items()],
                          listed(full))},
                *website("progression"),
                {"key": "farming", "title": text("farming", language), "detail": ("progression", "farm"),
                 "rows": ((), [(task(quick["farm"]), words(quick["farm"]))])}]
    progression = panel.data["progression"]
    note, brief = progression["city_bonus"], progression["compact_notes"]["city_bonus"][language]
    return [{"key": "tactics", "title": text("tactics", language),
             "detail": ("atlas-progression", stage["id"], "veteran"),
             "rows": (listed(stage["veteran"], stage["compact_advanced"].get(language)), listed(stage["veteran"]))},
            {"key": "slots", "title": text("slots", language), "detail": ("atlas-progression-note", "city_bonus"),
             "pairs": [(f"{row['waystone_mods']} {'mods' if english else 'Mods'}",
                        text("slot" if row["slots"] == 1 else "slot_count", language, count=row["slots"]), None)
                       for row in progression["tablet_slots"]],
             "rows": ([(task(note), brief)], [(task(note), words(note))])},
            *website("atlas-details")]


def supply_reasons(tips, supply, language, title, open_map, limit=10):
    """Why a supply drops more somewhere: the maps of one reason together, then the rules that hold on every map. Each
    is {"words": the short line, "texts": what stands behind its i, "source": how it is known, "players": whether it
    comes from their reports, "maps": [(map, act, name)]}."""
    from poe2_map_tips_ui import badge_text, tip_tag, tip_text
    reasons = {}
    for map_id, tip in tips.maps_for(supply)[:limit]:
        reason = reasons.setdefault((tip_tag(tip, language), badge_text(tip, language)),
                                    {"players": tip["badge"] != "verified", "maps": [], "texts": {}})
        reason["maps"].append((map_id, "map" if open_map else None, title(map_id)))
        reason["texts"].setdefault(tip_text(tip, language), []).append(title(map_id))
    found = [{**reason, "words": words, "source": source,
              "texts": list(reason["texts"]) if len(reason["texts"]) == 1 else
              [f"{', '.join(names)}: {full}" for full, names in reason["texts"].items()]}
             for (words, source), reason in reasons.items()]
    if not found:
        found = [{"words": text("no_map", language), "texts": (), "source": "", "players": False, "maps": ()}]
    return found + [{"words": first_sentence(rule["text"][language]), "texts": [rule["text"][language]],
                     "source": badge_text({**rule, "badge": "verified", "count": 0}, language), "players": False,
                     "maps": ()} for rule in tips.general(supply)]


def first_sentence(words):
    return re.split(r"(?<=\.) (?=[A-ZÄÖÜ„“])", words, maxsplit=1)[0]


def base_levels(breakpoints, language):
    """The table of the item levels: (level, [(kind of map, its tier for the boss, rare monsters and all others)]). The
    data writes the tiers as "T5 boss · T6 rares · T7 normal/magic", without those that do not exist."""
    return [(f"iLvl {row['min_ilvl']}",
             [(text(key, language), [part.split()[0] for part in row[field].split(" · ")])
              for key, field in (("regular", "standard"), ("irradiated", "irradiated"))])
            for row in breakpoints]


def quest_view(quests, index, picked, language, checked):
    """A questline as the page shows it: its group, the lines beside it and its steps. The step picked, else the first
    one open, is the large one ("" once all are done). checked(step id) is None where nothing can be checked."""
    quest = quests[index]
    states = {step["id"]: bool(checked(step["id"])) for line in quests for step in line["steps"]}

    def done(line):
        return sum(states[step["id"]] for step in line["steps"])

    following = next((step["id"] for step in quest["steps"] if not states[step["id"]]), "")
    shown = picked if any(step["id"] == picked for step in quest["steps"]) else following
    kinds = [kind for kind, *_names in QUEST_GROUPS if any(line["type"] == kind for line in quests)]
    names = {kind: (de, de, en) for kind, de, en in QUEST_GROUPS}
    return {
        "groups": [{"kind": kind, "label": display_label(names[kind], language), "chosen": kind == quest["type"]}
                   for kind in kinds],
        "lines": [{"index": number, "id": line["id"], "art": QUESTLINE_ART[line["id"]], "chosen": number == index,
                   "label": display_label(PATH_LEAGUES[line["id"]], language) if line["id"] in PATH_LEAGUES else
                   line["id"].removeprefix("atlas-").title(),
                   "done": done(line) == len(line["steps"]), "share": done(line) / len(line["steps"])}
                  for number, line in enumerate(quests) if line["type"] == quest["type"]],
        "title": quest["title"][language], "art": QUESTLINE_ART[quest["id"]], "done": done(quest),
        "total": len(quest["steps"]), "next": following, "shown": shown,
        "steps": [{"id": step["id"], "number": number, "title": step["title"][language], "art": STEP_ART[step["id"]],
                   "done": states[step["id"]], "next": step["id"] == following,
                   "route": stations(step["short"][language]),
                   "facts": [(key, display_label(names, language), step[key][language],
                              REWARD_ART.get(step["id"], "") if key == "reward" else "")
                             for key, names in QUEST_FACT_LABELS.items() if step.get(key)]}
                  for number, step in enumerate(quest["steps"], 1)],
    }


# Drawing --------------------------------------------------------------------------------------------------------------
class PageCanvas(StepCanvas):
    """A card of the two pages. terms(words) names the lexicon entries in a text as (start, end, entry id, colour);
    room() is the width it will have, so it draws itself before Tk has laid it out."""

    def __init__(self, parent, *, terms=None, room=None, **values):
        super().__init__(parent, **values)
        self.view, self.terms, self.expected, self.term_spots = None, terms, room, []

    def show(self, view):
        self.view = view
        self.draw()

    def draw(self):
        if self.winfo_exists() and self.winfo_width() <= 1 and self.expected and (width := self.expected()) > 1:
            self.draw_at(width)
        else:
            super().draw()

    def draw_at(self, width):
        """Draw at a width Tk has not given it yet."""
        self.drawn_width = width
        self.paint.reset()
        self.commands.clear()
        self.configure(height=round(self.render(width)))

    def render(self, width):
        if self.view is None:
            return 1
        self.read_zoom()
        self.tips, self.surfaces, self.term_spots = [], [], []
        bottom = self._render(width)
        # The fields below the words they hold, the cards below everything.
        self.tag_lower("field")
        self.tag_lower("ground")
        return bottom

    def _ground(self, width, y0, y1, tags=()):
        self.surface(0, y0, width, y1, tags=("ground", *tags))
        return y1

    def _field(self, x0, y0, x1, y1, fill=None, tags=(), radius=12):
        self.paint.box(x0, y0, x1, y1, self.px(radius), fill or self.field, over=self.card, tags=("field", *tags))

    # Pictures and marks ---------------------------------------------------------------------------------------------
    def medal(self, name, x, y, size, over, *, tags=(), dim=False):
        """A picture on its round ground, centred at x, y."""
        ref, shade = art_ref(name) if name else "", .62 if dim else 1.0
        full, margin = ref.startswith(FULL), MARGIN.get(ref, 1.0)
        self.paint.disc(x, y, size, DISC, over=over, tags=tags)
        self.picture(ref, x, y, size if full or margin > 1 else size * .78, circle=full or margin > 1, tags=tags,
                     zoom=margin, shade=shade)

    def check(self, x, y, size, done, over, tags=()):
        """The round check mark: green once done, else a quiet one that says where to click."""
        fill = TICK if done else self.lift(over, .1)
        self.paint.disc(x, y, size, fill, over=over, tags=tags)
        self.sign("farm_check", x, y, size * .72, TICK_TEXT if done else self.lift(fill, .22), tags)

    def count(self, words, done):
        """The chip that says how far it is."""
        return Label(words), {"fill": DONE, "ink": DONE_TEXT} if done else {}

    # Texts ----------------------------------------------------------------------------------------------------------
    def prose(self, x, y, words, width, font, fill, *, tags=()):
        """A text in lines from x, y; a lexicon name in it takes its colour and opens its tile. Returns the bottom."""
        return self._prose_lines(x, y, self.wrap(font, words, width), words, font, fill, tags)

    def _prose_lines(self, x, y, lines, words, font, fill, tags=()):
        spans, place, tall = self.terms(words) if self.terms else (), 0, linespace(self, font)
        for line in lines:
            runs = []  # (start, end, entry, colour) in this line
            for token in re.finditer(r"\S+", line):
                word = token.group()
                found = words.find(word, place)
                if found < 0 and word.endswith("-"):
                    word = word[:-1]
                    found = words.find(word, place)
                if found < 0:
                    continue
                place = found + len(word)
                for start, end, ident, color in spans:
                    first, last = max(start, found), min(end, place)
                    if first < last:
                        first, last = token.start() + first - found, token.start() + last - found
                        if runs and runs[-1][2] == ident and first - runs[-1][1] <= 1:
                            first = runs.pop()[0]
                        runs.append((first, last, ident, color))
            if not runs:
                self.write(x, y, [line], font, fill, tags=tags)
            at = 0
            for first, last, ident, color in runs:
                self._part(x, y, line, at, first, font, fill, tags)
                self._part(x, y, line, first, last, font, mix_color(fill, color, .5) if color else fill, tags)
                left = x + measure(self, font, line[:first])
                self.term_spots.append((left, y, left + measure(self, font, line[first:last]), y + tall, ident))
                at = last
            if runs:
                self._part(x, y, line, at, len(line), font, fill, tags)
            y += tall
        return y

    def _part(self, x, y, line, first, last, font, fill, tags):
        if line[first:last].strip():
            self.create_text(round(x + measure(self, font, line[:first])), round(y), text=line[first:last], anchor="nw",
                             fill=fill, font=font, tags=tags)

    def term_at(self, x, y):
        """The lexicon name under the pointer as (entry id, left, bottom), for poe2_term_tooltip."""
        return next(((ident, x0, y1) for x0, y0, x1, y1, ident in self.term_spots if x0 <= x < x1 and y0 <= y < y1),
                    None)

    # Pieces ---------------------------------------------------------------------------------------------------------
    def lead(self, x0, x1, y, art, chips, title, *, size=60, tags=()):
        """A card's head: its picture, chips and beside it the title in large letters. Returns the bottom."""
        size, tall, gap = self.px(size), self.rem(22), self.px(5)
        left = x0 + size + self.px(12)
        rows, x = [[]] if chips else [], left
        for label, look in chips:
            wide = self.label_width(label)
            if x > left and x + wide > x1:
                rows.append([])
                x = left
            rows[-1].append((x, label, look))
            x += wide + gap
        font, lines = self.fitted(title, x1 - left, (LEAD, 19, 18, 17))
        chip_room = len(rows) * tall + max(0, len(rows) - 1) * gap + (self.px(4) if rows else 0)
        block = chip_room + len(lines) * linespace(self, font)
        at = y + max(0, size - block) / 2
        for number, row in enumerate(rows):
            for x, label, look in row:
                self.label(x, at + number * (tall + gap) + tall / 2, label, self.card, tags=tags, **look)
        self.write(left, at + chip_room, lines, font, TEXT_LIGHT, tags=("title", *tags))
        self.medal(art, x0 + size / 2, y + max(size, block) / 2, size, self.card, tags=tags)
        return y + max(size, block)

    def route(self, x0, x1, y, words):
        """The stations of a step as chips with arrows between them. Returns the bottom."""
        px, font = self.px, self.face(SMALL, "bold")
        pad, arrow, line = px(10), px(17), linespace(self, font)
        x, row = x0, 0
        for number, station in enumerate(words):
            lines = self.wrap(font, station, x1 - x0 - 2 * pad - arrow)
            wide = max(measure(self, font, part) for part in lines) + 2 * pad
            tall, after = max(self.rem(27), len(lines) * line + 2 * px(4)), arrow if number + 1 < len(words) else 0
            if x > x0 and x + wide + after > x1:
                x, y, row = x0, y + row + px(5), 0
            self.paint.box(x, y, x + wide, y + tall, min(tall // 2, px(14)), self.field, over=self.card)
            self._prose_lines(x + pad, y + (tall - len(lines) * line) / 2, lines, station, font, TEXT_LIGHT)
            x, row = x + wide + after, max(row, tall)
            if after:
                self.sign("farm_right", x - arrow / 2, y + tall / 2, px(12), "#8b929b")
        return y + row

    def facts(self, x0, x1, y, rows):
        """"Wo" and "Belohnung" as a small word before their text, a reward with its picture. Returns the bottom."""
        px, small, body = self.px, self.face(SMALL, "bold"), self.face(BODY)
        left = x0 + max(measure(self, small, label) for _key, label, _words, _art in rows) + px(12)
        for number, (_key, label, words, art) in enumerate(rows):
            y += px(6) if number else 0
            icon = px(30) if art else 0
            lines = self.wrap(body, words, x1 - left - (icon + px(7) if art else 0))
            tall = max(icon, len(lines) * linespace(self, body))
            top = y + (tall - len(lines) * linespace(self, body)) / 2
            self.write(x0, top, [label], small, self.muted)
            if art:
                self.picture(art_ref(art), left + icon / 2, y + tall / 2, icon)
            self._prose_lines(left + (icon + px(7) if art else 0), top, lines, words, body, self.text_color)
            y += tall
        return y

    def checks(self, x0, x1, y, rows, first=0):
        """Lines to check off, each on a field of its own: (check id, text, done) and maybe a small word above the
        text; without an id only the text. first is the number of the first on its card."""
        px, body, small, size = self.px, self.face(BODY), self.face(SMALL, "bold"), self.rem(23)
        for number, (task, words, done, *over) in enumerate(rows):
            y += px(5) if number else 0
            tag = f"check:{first + number}"
            left = x0 + px(9) + (size + px(9) if task else 0)
            lines = self.wrap(body, words, x1 - px(10) - left)
            head = linespace(self, small) if over else 0
            block = head + len(lines) * linespace(self, body)
            tall = max(size + 2 * px(7), block + 2 * px(8))
            tags = (tag,) if task else ()
            self._field(x0, y, x1, y + tall, tags=tags)
            if task:
                self.check(x0 + px(9) + size / 2, y + tall / 2, size, done, self.field, tags)
                self.act(tag, "check", task, not done)
            top = y + (tall - block) / 2
            if over:
                self.write(left, top, [over[0]], small, self.muted, tags=tags)
            self._prose_lines(left, top + head, lines, words, body, self.muted if done else TEXT_LIGHT, tags)
            y += tall
        return y

    def pairs(self, x0, x1, y, items):
        """Small names above their large values, side by side on fields: (name, value, tile or None)."""
        px, gap, small, bold = self.px, self.px(6), self.face(SMALL), self.face(TITLE, "bold")
        cell = (x1 - x0 - gap * (len(items) - 1)) / len(items)
        texts = [(self.wrap(small, name, cell - 2 * px(9)), self.wrap(bold, value, cell - 2 * px(9)))
                 for name, value, _tile in items]
        room = max(len(name) * linespace(self, small) + len(value) * linespace(self, bold)
                   for name, value in texts) + 2 * px(8)
        for number, ((name, value), (*_words, tile)) in enumerate(zip(texts, items)):
            left = x0 + number * (cell + gap)
            self._field(left, y, left + cell, y + room)
            at = self.write(left + px(9), y + px(8), name, small, self.muted)
            self.write(left + px(9), at, value, bold, TEXT_LIGHT)
            if tile:
                self.tile((left, y, left + cell, y + room), f"pair:{number}", tile)
        return y + room

    def links(self, x0, x1, y, items, over):
        """Round names with an arrow, as many to a line as fit: (tag, act, name); without an act only the name."""
        px, font, tall = self.px, self.face(SMALL, "bold"), self.rem(28)
        fill, x = self.lift(over, .08), x0
        for tag, act, name in items:
            wide = measure(self, font, name) + 2 * px(11) + (px(14) if act else 0)
            if x > x0 and x + wide > x1:
                x, y = x0, y + tall + px(5)
            self.paint.box(x, y, x + wide, y + tall, tall // 2, fill, over=over, tags=(tag,))
            self.create_text(round(x + px(11)), round(y + tall / 2), text=name, anchor="w", fill=TEXT_LIGHT, font=font,
                             tags=(tag,))
            if act:
                self.sign("farm_right", x + wide - px(12), y + tall / 2, px(12), self.side, (tag,))
                self.act(tag, *act)
            x += wide + px(5)
        return y + tall

    def tiles(self, x0, x1, y, items, columns):
        """Pictures with their name on fields, side by side: beside the picture where every name has the room, else
        below it. An item has tag, act, art and name, may have a chip, be chosen (blue) or done (a green check)."""
        px, gap, font = self.px, self.px(6), self.face(BODY, "bold")
        cell = (x1 - x0 - gap * (columns - 1)) / columns
        icon = px(36)
        beside = cell - icon - px(8) - 2 * px(9)
        lines = [self.wrap(font, item["name"], beside) for item in items]
        # A short word is never parted: "Tempel" ran over the edge beside its picture (26.12.2026).
        stacked = any(part.endswith("-") or measure(self, font, part) > beside for found in lines for part in found) \
            or max(map(len, lines)) > 2
        if stacked:
            lines = [self.wrap(font, item["name"], cell - 2 * px(5)) for item in items]
        rise, chip = linespace(self, font), self.rem(20)
        for start in range(0, len(items), columns):
            row = list(zip(items, lines))[start:start + columns]
            block = max(len(found) * rise + (chip + px(3) if item.get("chip") else 0) for item, found in row)
            tall = icon + px(4) + block + 2 * px(8) if stacked else max(icon, block) + 2 * px(9)
            for column, (item, found) in enumerate(row):
                left, tag = x0 + column * (cell + gap), item["tag"]
                fill = self.chosen if item.get("chosen") else self.field
                self._field(left, y, left + cell, y + tall, fill, (tag,))
                own = len(found) * rise + (chip + px(3) if item.get("chip") else 0)
                centre = left + cell / 2 if stacked else left + px(9) + icon / 2
                middle = y + px(8) + icon / 2 if stacked else y + tall / 2
                self.medal(item["art"], centre, middle, icon, fill, tags=(tag,))
                if item.get("done"):
                    self.check(centre + icon / 2 - px(2), middle + icon / 2 - px(4), px(17), True, fill, (tag,))
                at = middle + icon / 2 + px(4) if stacked else y + (tall - own) / 2
                words = left + cell / 2 if stacked else left + px(9) + icon + px(8)
                at = self.write(words, at, found, font, TEXT_LIGHT, anchor="n" if stacked else "nw", tags=(tag,))
                if item.get("chip"):
                    self.create_text(round(words), round(at + px(3) + chip / 2), text=item["chip"],
                                     anchor="center" if stacked else "w", fill=self.muted, font=self.face(SMALL),
                                     tags=(tag,))
                self.act(tag, *item["act"])
            y += tall + gap
        return y - gap

    def strip(self, x0, x1, y, items, over, *, arrows=False):
        """Pictures with their name below, as the way of the Farm: the chosen one blue, a green check on what is done,
        what comes later dimmed; a share draws a thin line below the name. Returns the bottom."""
        px, icon, arrow = self.px, self.px(38), self.px(15) if arrows else 0
        share = any("share" in item for item in items)
        room, columns = x1 - x0 - arrow * (len(items) - 1), len(items)
        for size, side, parts in ((SMALL, 5, "$"), (SMALL, 6, r"\s+"), (SMALL, 3, r"\s+"), (STOP, 3, r"\s+"),
                                  (STOP, 1, r"\s+"), (STOP, 1, r"\s+|(?<=-)")):
            font = self.face(size)
            wide = [max(icon + 2 * px(4), max(measure(self, font, word) for word in re.split(parts, item["label"]))
                        + 2 * px(side)) for item in items]
            if sum(wide) <= room:
                rest = (room - sum(wide)) / columns
                wide = [width + rest for width in wide]
                break
        else:
            # More names than one row holds go on in a second one, in cells of one width: "Tempel" ran over the edge
            # (26.12.2026).
            font = self.face(SMALL)
            cells = range(columns - 1, 0, -1) if columns < 4 else range(-(-columns // 2), 0, -1)
            columns = next((count for count in cells if (x1 - x0 - arrow * (count - 1)) / count >= icon + 2 * px(4)
                            and all(measure(self, font, word) + 2 * px(1) <= (x1 - x0 - arrow * (count - 1)) / count
                                    for item in items for word in re.split(r"\s+|(?<=-)", item["label"]))), 1)
            wide = [(x1 - x0 - arrow * (columns - 1)) / columns] * len(items)
        lines = [self.wrap(font, item["label"], width - 2 * px(1)) for item, width in zip(items, wide)]
        most, rise = max(map(len, lines)), linespace(self, font)
        tall = px(6) + icon + px(3) + most * rise + px(5) + (px(6) if share else 0)
        x = x0
        for number, (item, width, found) in enumerate(zip(items, wide, lines)):
            if number and number % columns == 0:
                x, y = x0, y + tall + px(3)
            elif number and arrows:
                self.sign("farm_right", x + arrow / 2, y + px(6) + icon / 2, px(13), "#8b929b")
                x += arrow
            tag, on = item["tag"], item["chosen"]
            fill = self.chosen if on else over
            self.paint.box(x, y, x + width, y + tall, px(12), fill, over=over, tags=("field", tag))
            centre, middle = x + width / 2, y + px(6) + icon / 2
            self.medal(item["art"], centre, middle, icon, fill, tags=(tag,), dim=item.get("dim", False))
            if item.get("done"):
                self.check(centre + icon / 2 - px(1), middle + icon / 2 - px(5), px(17), True, fill, (tag,))
            self.write(centre, y + px(9) + icon, found, font, TEXT_LIGHT if on else self.side, anchor="n", tags=(tag,))
            if share:
                left, right, line = x + px(8), x + width - px(8), y + tall - px(6)
                self.paint.box(left, line, right, line + px(3), px(2), self.lift(fill, .1), over=fill, tags=(tag,))
                if item["share"]:
                    self.paint.box(left, line, left + max(px(4), (right - left) * item["share"]), line + px(3), px(2),
                                   TICK, over=fill, tags=(tag,))
            self.act(tag, *item["act"])
            x += width
        return y + tall

    def switch(self, right, middle, items, *, left=None):
        """Round choices in one pill ending at right, the chosen one blue; from left they share the width. Returns its
        left edge."""
        px, height, pad = self.px, self.rem(32), self.px(3)
        # Large writing on a narrow HUD closes up, then gets smaller: "Hauptquest", "Meister" and "Liga-Mechaniken" lay
        # over each other (26.12.2026).
        for size, side in ((SMALL, 11), (SMALL, 7), (14, 7), (13, 7), (12, 6), (11, 5), (10, 4)):
            font = self.face(size, "bold")
            wide = [measure(self, font, label) + 2 * px(side) for _tag, _act, label, _on in items]
            if sum(wide) <= right - 2 * pad - (px(10) if left is None else left):
                break
        if left is not None:
            rest = (right - left - 2 * pad - sum(wide)) / len(items)
            wide = [width + rest for width in wide]
        x = right - sum(wide) - 2 * pad
        self.paint.box(x, middle - height / 2, right, middle + height / 2, height // 2,
                       self.field if left is None else self.card, over=self.card, tags=("field",))
        start, x = x, x + pad
        for (tag, act, label, on), width in zip(items, wide):
            ground = self.field if left is None else self.card
            self.paint.box(x, middle - height / 2 + pad, x + width, middle + height / 2 - pad, height // 2 - pad,
                           self.chosen if on else ground, over=ground, tags=(tag,))
            self.create_text(round(x + width / 2), round(middle), text=label, font=font, tags=(tag,),
                             fill=TEXT_LIGHT if on else self.side)
            self.act(tag, *act)
            x += width
        return start


class TierBar(PageCanvas):
    """The three tiers with the picture of their goal: the shown one blue, a green check once its milestones are."""

    def _render(self, width):
        px, tiers, arrow = self.px, self.view, self.px(15)
        cell = (width - arrow * (len(tiers) - 1)) / len(tiers)
        pad, icon, small, bold = px(3), px(38), self.face(SMALL), self.face(BODY, "bold")
        beside = cell - 2 * pad - icon - 3 * px(6)
        lines = [self.wrap(small, tier["goal"], beside) for tier in tiers]
        stacked = any(part.endswith("-") and "-" not in tier["goal"] or measure(self, small, part) > beside
                      for tier, found in zip(tiers, lines) for part in found) or max(map(len, lines)) > 2 or \
            max(measure(self, bold, tier["label"]) for tier in tiers) > beside
        if stacked:
            lines = [self.wrap(small, tier["goal"], cell - 2 * pad - 2 * px(4), balance=True) for tier in tiers]
        rise, head = linespace(self, small), linespace(self, bold)
        words = head + max(map(len, lines)) * rise
        tall = (icon + px(3) + words if stacked else max(icon, words)) + 2 * px(7)
        for number, (tier, found) in enumerate(zip(tiers, lines)):
            x, tag = number * (cell + arrow), f"tier:{tier['index']}"
            if number:
                self.sign("farm_right", x - arrow / 2, pad + tall / 2, px(13), "#8b929b")
            self.surface(x, 0, x + cell, tall + 2 * pad, 13, tags=("ground",))
            fill = self.chosen if tier["chosen"] else self.card
            self._field(x + pad, pad, x + cell - pad, pad + tall, fill, (tag,), 11)
            centre = x + cell / 2 if stacked else x + pad + px(6) + icon / 2
            middle = pad + px(7) + icon / 2 if stacked else pad + tall / 2
            self.medal(tier["art"], centre, middle, icon, fill, tags=(tag,))
            if tier["done"]:
                self.check(centre + icon / 2 - px(3), middle + icon / 2 - px(4), px(18), True, fill, (tag,))
            left = x + cell / 2 if stacked else x + pad + 2 * px(6) + icon
            anchor = "n" if stacked else "nw"
            top = middle + icon / 2 + px(3) if stacked else pad + (tall - head - len(found) * rise) / 2
            top = self.write(left, top, [tier["label"]], bold, TEXT_LIGHT, anchor=anchor, tags=(tag,))
            self.write(left, top, found, small, TEXT_LIGHT if tier["chosen"] else self.side, anchor=anchor, tags=(tag,))
            self.act(tag, "tier", tier["index"])
        return tall + 2 * pad


class TaskCard(PageCanvas):
    """The next quest of the tier, large: its picture and name, its milestones to check off, the way to its steps."""

    def _render(self, width):
        px, view = self.px, self.view
        x0, x1 = px(10), width - px(10)
        y = self.lead(x0, x1, px(10), view["art"], view["chips"], view["title"])
        y = self.checks(x0, x1, y + px(10), view["rows"])
        buttons = [{"label": view["to_steps"], "tag": "steps", "act": ("steps",), "kind": "main"}]
        if view["switch"]:
            buttons.append({"label": view["switch"], "tag": "detail", "act": ("detail",)})
        y = self.buttons(x0, x1, y + px(9), buttons, self.card)
        return self._ground(width, 0, y + px(10))


class TipCard(PageCanvas):
    """The tier's targets: one quiet line with an i; open, the targets on fields, a note and "Verstanden"."""

    def _render(self, width):
        px, view, x0, x1 = self.px, self.view, self.px(10), width - self.px(10)
        font, tall = self.face(BODY, "bold"), self.rem(42)
        middle, mark = tall / 2, self.rem(22)
        self._field(0, 0, width, tall, self.card, ("tip",))
        self.paint.disc(x0 + mark / 2, middle, mark, self.lift(self.card, .1), over=self.card, tags=("tip",))
        self.create_text(round(x0 + mark / 2), round(middle), text="i", fill=TEXT_LIGHT, tags=("tip",),
                         font=("Georgia", -self.rem(14), "bold italic"))
        left, right = x0 + mark + px(9), x1 - px(22)
        lines = self.wrap(font, view["title"], right - left)
        self.write(left, middle - len(lines) * linespace(self, font) / 2, lines, font, TEXT_LIGHT, tags=("tip",))
        self.sign("farm_up" if view["open"] else "farm_down", x1 - px(8), middle, px(15), self.side, ("tip",))
        self.act("tip", "tip")
        if not view["open"]:
            return self._ground(width, 0, tall)
        y = self.pairs(x0, x1, tall, view["targets"])
        y = self.prose(x0, y + px(8), view["note"], x1 - x0, self.face(SMALL), self.side)
        y = self.buttons(x0, x1, y + px(9), [{"label": view["understood"], "tag": "understood", "act": ("understood",),
                                             "lead": "farm_check"}], self.card)
        return self._ground(width, 0, y + px(10))


class WayCard(PageCanvas):
    """Where to go first: the path with its pictures, the switch Softcore Trade / SSF and what the shown step holds."""

    def _render(self, width):
        px, view, x0, x1 = self.px, self.view, self.px(10), width - self.px(10)
        title, tall = self.face(TITLE, "bold"), self.rem(32)
        y = px(9)
        left = self.switch(x1, y + tall / 2, [(f"mode:{key}", ("mode", key), label, on)
                                              for key, label, on in view["modes"]])
        if x0 + measure(self, title, view["heading"]) > left - px(6):
            y += tall + px(4)
        self.create_text(x0, round(y + tall / 2), text=view["heading"], anchor="w", fill=TEXT_LIGHT, font=title)
        y = self.strip(px(5), width - px(5), y + tall + px(6), [
            {**step, "tag": f"way:{step['key']}", "act": ("way", step["key"]), "done": step["state"] == "done",
             "dim": step["state"] == "later" and not step["chosen"]} for step in view["steps"]], self.card, arrows=True)
        y += px(10)
        state = Label(view["state"])
        look = {"fill": DONE, "ink": DONE_TEXT} if view["states"][view["shown"]] == "done" else {}
        at = self.label(x0, y + self.rem(22) / 2, state, self.card, **look) + px(8)
        lines = self.wrap(title, view["title"], x1 - at)
        if len(lines) > 2:
            y, at = y + self.rem(22) + px(4), x0
            lines = self.wrap(title, view["title"], x1 - at)
        y = max(y + self.rem(22), self.write(at, y, lines, title, TEXT_LIGHT))
        y = self.prose(x0, y + px(3), view["note"], x1 - x0, self.face(SMALL), self.side)
        for goals in ([goal for goal in view["goals"] if not goal.get("beside")],
                      [goal for goal in view["goals"] if goal.get("beside")]):
            if goals:
                y = self._goals(x0, x1, y + px(8), goals)
        return self._ground(width, 0, y + px(10))

    def _goals(self, x0, x1, y, goals):
        """The tiles of the shown step. What goes on alongside says so in a chip at the right of its tile, where that
        has no room in front of its tier."""
        px, columns = self.px, 3 if len(goals) > 2 else len(goals)
        room = (x1 - x0 - px(6) * (columns - 1)) / columns - 2 * px(9) - px(36) - 2 * px(8)
        font, beside = self.face(BODY, "bold"), goals[0].get("beside")
        aside = beside and all(measure(self, font, goal["name"]) + self.label_width(Label(beside)) <= room
                               for goal in goals)
        chips = [f"{beside} · {goal['chip']}" if beside and not aside else goal["chip"] for goal in goals]
        top, y = y, self.tiles(x0, x1, y, [{**goal, "tag": f"goal:{goal['anchor']}", "act": ("goal", goal["anchor"]),
                                            "chip": chip} for goal, chip in zip(goals, chips)], columns)
        for number, goal in enumerate(goals if aside else ()):
            right = x0 + (number + 1) * ((x1 - x0 + px(6)) / columns) - px(6) - px(10)
            self.label(right - self.label_width(Label(beside)), (top + y) / 2, Label(beside), self.field,
                       tags=(f"goal:{goal['anchor']}",))
        return y


class TopicBar(PageCanvas):
    """A title and the topics of the tier with their picture in one row, the open one blue."""

    def _render(self, width):
        px, view, font = self.px, self.view, self.face(TITLE, "bold")
        y = self.write(px(10), px(9), self.wrap(font, view["title"], width - 2 * px(10)), font, TEXT_LIGHT)
        y = self.strip(px(5), width - px(5), y + px(4), view["topics"], self.card)
        return self._ground(width, 0, y + px(5))


class TileGrid(PageCanvas):
    """A title and choices with a picture, three to a row, the chosen one blue."""

    def _render(self, width):
        px, view, x0, x1 = self.px, self.view, self.px(10), width - self.px(10)
        font = self.face(TITLE, "bold")
        y = self.write(x0, px(9), self.wrap(font, view["title"], x1 - x0), font, TEXT_LIGHT) + px(7)
        return self._ground(width, 0, self.tiles(x0, x1, y, view["tiles"], 3) + px(10))


class SectionCard(PageCanvas):
    """A section to open: its picture, its name and an arrow; open, its lines to check off below."""

    def _render(self, width):
        px, view, icon, font = self.px, self.view, self.px(32), self.face(BODY, "bold")
        left, right, x0, x1 = px(10) + icon + px(10), width - px(32), px(10), width - px(10)
        lines = self.wrap(font, view["title"], right - left)
        tall = max(icon + 2 * px(6), len(lines) * linespace(self, font) + 2 * px(8))
        self._field(0, 0, width, tall, self.card, ("open",), 14)
        self.medal(view["art"], px(10) + icon / 2, tall / 2, icon, self.card, tags=("open",))
        self.write(left, (tall - len(lines) * linespace(self, font)) / 2, lines, font, TEXT_LIGHT, tags=("open",))
        self.sign("farm_up" if view["open"] else "farm_down", width - px(18), tall / 2, px(15), self.side, ("open",))
        self.act("open", "open")
        if not view["open"]:
            return self._ground(width, 0, tall)
        y = tall
        if view["pairs"]:
            y = self.pairs(x0, x1, y, view["pairs"]) + px(5)
        y = self.checks(x0, x1, y, view["rows"])
        if view["switch"]:
            y = self.buttons(x0, x1, y + px(8), [{"label": view["switch"], "tag": "detail", "act": ("detail",)}],
                             self.card)
        return self._ground(width, 0, y + px(10))


class SupplyCard(PageCanvas):
    """Where more of a supply drops: each reason in a short line with its maps, all of it and how it is known behind
    the i, then what holds on every map. What players report names their number in a chip."""

    def _render(self, width):
        px, x0, x1, y = self.px, self.px(10), width - self.px(10), self.px(10)
        for number, reason in enumerate(self.view["reasons"]):
            y += px(6) if number else 0
            top, y, left, right = y, y + px(9), x0 + px(10), x1 - px(10)
            font = self.face(BODY, "bold" if reason["maps"] else "normal")
            middle = y + linespace(self, font) / 2
            if reason["players"]:
                chip = Label(reason["source"])
                right -= self.label_width(chip)
                self.label(right, middle, chip, self.field)
                right -= px(8)
            elif reason["source"]:
                right -= self.rem(20)
                self.info(right, middle, self.field, self._tile(reason), f"supply-info:{number}")
                right -= px(8)
            y = self.prose(left, y, reason["words"], right - left, font, TEXT_LIGHT)
            if reason["maps"]:
                y = self.links(left, x1 - px(10), y + px(7), [(f"map:{key}", act and (act, key), name)
                                                              for key, act, name in reason["maps"]], self.field)
            y += px(9)
            self._field(x0, top, x1, y)
        return self._ground(width, 0, y + px(10))

    def _tile(self, reason):
        return Tile(self.view["title"], art=self.view["art"], rows=(
            *(("text", words) for words in reason["texts"]),
            ("chips", [Label(part) for part in reason["source"].split(" · ")])))


class BaseTable(PageCanvas):
    """Which map level drops which item level: per item level a check, what it brings and where it drops. The names of
    the columns stand once above them."""

    def _render(self, width):
        px, view, x0, x1 = self.px, self.view, self.px(10), width - self.px(10)
        y = self.checks(x0, x1, px(10), view["rule"]) + px(9)
        body, small, bold = self.face(BODY), self.face(SMALL), self.face(TITLE, "bold")
        size, rise, columns = self.rem(23), linespace(self, small), view["columns"]
        left = x0 + px(9) + (size + px(9) if view["rule"][0][0] else 0)
        first = left + max(measure(self, small, name) for _level, _check, rows in view["levels"]
                           for name, _places in rows) + px(16)
        cell = (x1 - px(6) - first) / len(columns)
        heads = [self.wrap(small, name, cell - px(4)) for name in columns]
        for column, found in enumerate(heads):
            self.write(first + column * cell, y, found, small, self.muted)
        y += max(map(len, heads)) * rise + px(3)
        for number, (level, (task, words, done), rows) in enumerate(view["levels"]):
            y += px(5) if number else 0
            tag, lines = f"level:{number}", self.wrap(body, words, x1 - px(10) - left)
            tags, ink = (tag,) if task else (), self.muted if done else TEXT_LIGHT
            at = self.write(left, y + px(8), [level], bold, ink, tags=tags)
            at = self._prose_lines(left, at, lines, words, body, ink, tags) + px(4)
            for name, places in rows:
                self.write(left, at, [name], small, self.muted, tags=tags)
                for column in range(len(columns)):
                    self.write(first + column * cell, at, [places[column] if column < len(places) else "–"],
                               self.face(SMALL, "bold"), ink, tags=tags)
                at += rise + px(2)
            bottom = at + px(7)
            self._field(x0, y, x1, bottom, tags=tags)
            if task:
                self.check(x0 + px(9) + size / 2, (y + bottom) / 2, size, done, self.field, tags)
                self.act(tag, "check", task, not done)
            y = bottom
        y = self.checks(x0, x1, y + px(8), view["notes"], len(view["rule"]))
        y = self.buttons(x0, x1, y + px(8), [{"label": view["switch"], "tag": "detail", "act": ("detail",)}], self.card)
        return self._ground(width, 0, y + px(10))


class QuestBar(PageCanvas):
    """The groups of questlines, the questlines of the shown group with their pictures, and the head of the open one."""

    def _render(self, width):
        px, view = self.px, self.view
        tall = self.rem(32) + 2 * px(3)
        self.surface(0, 0, width, tall, 19, tags=("ground",))
        self.switch(width - px(3), tall / 2, [(f"group:{group['kind']}", ("group", group["kind"]), group["label"],
                                               group["chosen"]) for group in view["groups"]], left=px(3))
        y = tall + px(6)
        if len(view["lines"]) > 1:
            bottom = self.strip(px(3), width - px(3), y + px(3), [
                {**line, "tag": f"quest:{line['id']}", "act": ("quest", line["index"])} for line in view["lines"]],
                self.card)
            self.surface(0, y, width, bottom + px(3), 14, tags=("ground",))
            y = bottom + px(3) + px(6)
        top, x0, x1 = y, px(10), width - px(10)
        chips = [self.count(f"{view['done']} / {view['total']}" if view["checkable"] else
                            text("steps", view["language"], count=view["total"]),
                            view["done"] == view["total"])]
        y = self.lead(x0, x1, y + px(9), view["art"], chips, view["title"], size=52)
        self.info(x1 - self.rem(20), top + px(9) + self.rem(11), self.card, view["tile"], "quest-info")
        if view["checkable"]:
            y += px(9)
            self.paint.box(x0, y, x1, y + px(5), px(3), self.lift(self.card, .1), over=self.card)
            if view["done"]:
                self.paint.box(x0, y, x0 + (x1 - x0) * view["done"] / view["total"], y + px(5), px(3), TICK,
                               over=self.card)
            y += px(5)
        return self._ground(width, top, y + px(10))


class QuestSteps(PageCanvas):
    """Steps of a questline as rows: a check, the picture, the name; a click shows the step large."""

    def _render(self, width):
        px, view, y = self.px, self.view, 0
        icon, mark, font = px(34), self.rem(23), self.face(BODY, "bold")
        edge = px(10) + (mark + px(10) if view["checkable"] else 0)
        for number, step in enumerate(view["steps"]):
            y += px(5) if number else 0
            tag, left = f"step:{step['id']}", edge + icon + px(10)
            lines = self.wrap(font, step["title"], width - px(34) - left)
            tall = max(icon + 2 * px(6), len(lines) * linespace(self, font) + 2 * px(8))
            self.paint.box(0, y, width, y + tall, px(14), self.card, tags=("field", tag))
            self.medal(step["art"], edge + icon / 2, y + tall / 2, icon, self.card, tags=(tag,), dim=step["done"])
            self.write(left, y + (tall - len(lines) * linespace(self, font)) / 2, lines, font,
                       self.muted if step["done"] else TEXT_LIGHT, tags=(tag,))
            self.sign("farm_down", width - px(18), y + tall / 2, px(15), self.side, (tag,))
            self.act(tag, "step", step["id"])
            if view["checkable"]:
                tick = f"tick:{step['id']}"
                self.paint.box(px(3), y + px(3), edge, y + tall - px(3), px(11), self.card, tags=(tick,))
                self.check(px(10) + mark / 2, y + tall / 2, mark, step["done"], self.card, (tick,))
                self.act(tick, "tick", step["id"])
            y = self._ground(width, y, y + tall)
        return y


class QuestStep(PageCanvas):
    """The step one is at, large: its picture, the stations on the way, where it is and what it gives."""

    def _render(self, width):
        px, view, step = self.px, self.view, self.view["step"]
        x0, x1, language = px(10), width - px(10), view["language"]
        chip = text("next", language) if step["next"] else text("step", language, number=step["number"])
        chips = [(Label(chip), {})]
        if step["next"]:
            chips.append((Label(f"{step['number']} / {view['total']}"), {}))
        y = self.lead(x0, x1, px(10), step["art"], chips, step["title"], size=68)
        if step["route"]:
            y = self.route(x0, x1, y + px(10), step["route"])
        if step["facts"]:
            y = self.facts(x0, x1, y + px(11), step["facts"])
        buttons = []
        if view["checkable"]:
            buttons.append({"label": farm_text("ticked" if step["done"] else "tick", language), "tag": "tick",
                            "act": ("tick", step["id"]), "kind": "done" if step["done"] else "main",
                            **({"lead": "farm_check"} if step["done"] else {})})
        buttons.append({"label": text("guide", language), "tag": "guide", "act": ("guide", step["id"]),
                        "trail": "farm_up" if view["guide"] else "farm_down"})
        y = self.buttons(x0, x1, y + px(12), buttons, self.card)
        return self._ground(width, 0, y + px(10))


# The pages ------------------------------------------------------------------------------------------------------------
class CardPage:
    """What both pages share: their canvases on lines of the reader's text, and the calls back into the panel."""

    def __init__(self, panel):
        self.panel, self.px, self.language, self.canvases = panel, panel.px, panel.get_language(), []
        self.checkable = bool(panel.on_check and panel.checklist is not None)

    def _font(self, size, weight="normal", title=False):
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _width(self):
        reader = self.panel.text
        width = reader.winfo_width()
        return width - 2 * (int(reader["padx"]) + int(reader["highlightthickness"])) if width > 1 else 0

    def _terms(self, words):
        """The lexicon names of a text as (start, end, entry id, colour), in the colours of the reader."""
        panel = self.panel
        if not panel.term_tips:
            return ()
        scoped = list(term_matches(words, ATLAS_TERM_ROLES))
        found = []
        for start, end, entry in panel.term_tips.term_entries(words, ATLAS_GLOSSARY_REFS, prefer_longer_inferred=True):
            role = next((role for left, right, role in scoped if start <= left and right <= end), None) \
                or league_role(entry) or entry.get("role")
            found.append((start, end, entry["id"], panel.term_colors.get(role)))
        return found

    def add(self, cls, view, on, *, attach=False):
        """A canvas on a line of its own; attached, it follows the card above at the small gap."""
        panel, palette = self.panel, self.panel.palette
        band = tk.Frame(panel.text, bg=panel.text["bg"])
        band.detail_inset = band.detail_right = 0
        band.columnconfigure(0, weight=1)
        if attach and self.canvases:
            panel._attach_next()
        panel.card_grids.append((band, 1, []))
        panel._embed_line(band)
        canvas = cls(band, ground=panel.text["bg"], card=panel.card_fill(palette["control"]), raw=palette["control"],
                     text=palette["text"], muted=palette["muted"], px=self.px, font=self._font, on=on,
                     chosen=palette.get("active") or SELECT, terms=self._terms, room=self._width, height=40)
        canvas.grid(row=0, column=0, sticky="ew")
        canvas.detail_at_point, canvas.lexicon_at_point = canvas.tip_at, canvas.term_at
        canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(canvas)
        self.canvases.append(canvas)
        canvas.show(view)
        return canvas

    def fit(self):
        """Draw every card at the reader's width. Tk lays an embedded card out only once it comes into view, so the
        page would grow while one scrolls through it."""
        if (width := self._width()) > 1:
            for canvas in self.canvases:
                if canvas.winfo_exists() and canvas.drawn_width != width:
                    canvas.draw_at(width)

    def backdrop_surfaces(self):
        """The cards a see-through HUD needs shaded from behind, as EndgamePanel.backdrop_surfaces."""
        reader = self.panel.text
        for canvas in self.canvases:
            if not canvas.winfo_exists() or not canvas.winfo_viewable():
                continue
            left, top = canvas.winfo_rootx() - reader.winfo_rootx(), canvas.winfo_rooty() - reader.winfo_rooty()
            for x0, y0, x1, y1, radius in canvas.surfaces:
                yield left + x0, top + y0, left + x1, top + y1, canvas.raw, radius

    def tick(self, task, done):
        self.panel.on_check(task, done)


class ProgressPage(CardPage):
    """Atlas-Fortschritt: the tiers, the tier's quest large, the targets, where to go first and the rest to open."""

    def __init__(self, panel):
        super().__init__(panel)
        progression = panel.data["progression"]
        self.progression, self.stage = progression, progression["stages"][panel.stage_index]
        self.tiers = self.add(TierBar, tier_view(progression["stages"], panel.stage_index, self.language,
                                                 panel.tier_done),
                              {"tier": lambda index: panel._set("stage_index", index)})
        self.reached = reached_steps(panel._quest_step_done)
        self.task, self.tip = self._task(), self._tip()
        self.way = self._way()
        self.sections, self.table, self.supplies, self.maps = {}, None, None, None
        self.more = self._more()

    def _checks(self, lines):
        """[(check id, text, done)] of [(canonical line, what is shown)]: the canonical English line carries the id."""
        panel = self.panel
        tasks = [panel._task_on("progression", line) if self.checkable else "" for line, _shown in lines]
        return [(task, panel._text(shown), panel._checked(task)) for task, (_line, shown) in zip(tasks, lines)]

    def _task(self):
        panel, stage, language = self.panel, self.stage, self.language
        key = "atlas-progression", stage["id"], "milestones"
        compact = panel.detail_overrides.get(key, panel.default_compact)
        index = panel.stage_index
        rows = [(panel._milestone_task(index, number) if self.checkable else "", panel._text(shown),
                 panel.milestone_done(index, number))
                for number, shown in enumerate(milestone_lines(stage, language, compact), 1)]
        numbers = {task: number for number, (task, *_row) in enumerate(rows, 1)}
        anchor, following = tier_step(index, self.reached)
        done, green = sum(done for _task, _words, done in rows), {"fill": DONE, "ink": DONE_TEXT}
        chips = [(Label(text("task", language)), {}) if following else
                 (Label(display_label(PATH_STATES["done"], language)), green)]
        if self.checkable:
            chips.append((Label(f"{done} / {len(rows)}"), green if done == len(rows) else {}))
        return self.add(TaskCard, {
            "art": STEP_ART[anchor], "chips": chips, "rows": rows,
            "title": panel._quest_step_title(anchor, language) or display_label(STAGE_GOALS[stage["id"]], language),
            "to_steps": text("to_steps", language), "switch": text("full" if compact else "short", language)},
            {"check": lambda task, done: panel.check_milestone(index, numbers[task], done),
             "steps": lambda: panel._open_progression_quest(anchor),
             "detail": lambda: panel.set_detail(key, not compact)})

    def _tip(self):
        panel, stage, language = self.panel, self.stage, self.language
        tip = TARGET_TIP.format(stage=stage["id"])
        if not stage.get("checkpoints") or panel.tip_hidden(tip):
            return None
        targets = [panel._metric_tile(name, value, language) for name, value in stage["checkpoints"].items()]
        note = self.progression.get("compact_notes", {}).get("note", {}).get(language)
        return self.add(TipCard, {
            "title": display_label(TARGET_TIP_TITLE, language), "open": panel.target_tip_open,
            "targets": [(name, value or full, Tile(title, rows=(("text", full),)))
                        for name, value, (title, full) in targets],
            "note": note or panel._text(self.progression["note"]),
            "understood": display_label(TIP_UNDERSTOOD, language)},
            {"tip": panel._toggle_target_tip, "understood": lambda: panel.hide_tip(tip)})

    def _way(self):
        panel, language, mode = self.panel, self.language, self.panel.path_mode()
        progress = panel.path_progress()
        picked = panel.path_shown[1] if panel.path_shown and panel.path_shown[0] == panel.stage_index else None
        view = way_view(panel.stage_index, mode, progress, picked, language)
        panel.path_now = view["now"]
        view |= {"heading": display_label(PATH_HEADING, language),
                 "modes": [(key, display_label(PATH_MODES[key], language), key == mode) for key in PATH_ORDER],
                 "goals": way_goals(view, lambda ident: panel._quest_step_title(ident, language), self._count, progress,
                                    panel.stage_index, language, self.reached)}
        return self.add(WayCard, view, {"mode": panel.set_path_mode, "way": panel._show_path_step,
                                        "goal": panel._open_progression_quest})

    def _count(self, ident):
        """(done, total) of a questline; nothing where nothing can be checked."""
        if not self.checkable:
            return 0, 0
        steps = next((quest["steps"] for quest in self.panel._questlines() if quest["id"] == ident), ())
        return sum(self.panel._quest_step_done(step["id"]) for step in steps), len(steps)

    # What opens on a click --------------------------------------------------------------------------------------------
    def _more(self):
        panel, language = self.panel, self.language
        more = self.add(TopicBar, {"title": text("more", language), "topics": [
            {"tag": f"topic:{key}", "act": ("topic", key), "art": TOPIC_ART[key],
             "label": display_label(names, language), "chosen": key == panel.progression_topic}
            for key, names in TOPICS.items()]},
            {"topic": panel._choose_progression_topic})
        topic = panel.progression_topic
        if topic == "supplies":
            self._supplies()
        elif topic == "bases":
            self._bases()
        elif topic in TOPICS:
            for section in topic_sections(panel, topic, self.stage, self.language):
                self._section(("progression", self.stage["id"], topic), section)
        return more

    def _section(self, scope, section):
        """A row that opens its lines; which one is open stays with the panel (guide_sections)."""
        panel, key, title, (short, full) = self.panel, section["key"], section["title"], section["rows"]
        opened = panel.guide_sections.get(scope, "") == key
        if opened and title == panel.focus_title:
            panel.guide_section_index = panel.text.index("end-1c")
        compact, switch = detail_variant(short, full, default_compact=panel.default_compact,
                                         overrides=panel.detail_overrides, key=section["detail"])
        rows = [(task if self.checkable else "", words, panel._checked(task), *over)
                for task, words, *over in (short if compact else full)]
        self.sections[key] = self.add(SectionCard, {
            "title": title, "art": SECTION_ART[key], "open": opened, "rows": rows, "pairs": section.get("pairs", ()),
            "switch": text("full" if compact else "short", self.language) if switch else ""},
            {"open": lambda: panel.toggle_section(scope, key), "check": self.tick,
             "detail": lambda: panel.set_detail(section["detail"], not compact)}, attach=True)

    def _supplies(self):
        panel, language = self.panel, self.language
        self.supplies = self.add(TileGrid, {"title": text("supply", language), "tiles": [
            {"tag": f"supply:{key}", "act": ("supply", key), "art": SUPPLY_ART[key], "chosen": key == panel.supply,
             "name": supply_label(SUPPLY_LABELS[key], language)} for key in SUPPLIES]},
            {"supply": panel._choose_supply}, attach=True)
        if panel.supply and (tips := panel.map_tips_source()) is not None:
            self.maps = self.add(SupplyCard, {
                "title": supply_label(SUPPLY_LABELS[panel.supply], language), "art": art_ref(SUPPLY_ART[panel.supply]),
                "reasons": supply_reasons(tips, panel.supply, language, panel.map_title, bool(panel.open_map))},
                {"map": panel.open_map}, attach=True)

    def _bases(self):
        panel, farming, language, key = self.panel, self.progression["farming"], self.language, ("atlas-farming",)
        compact = panel.detail_overrides.get(key, panel.default_compact)
        short = panel.data.get("compact_farming", {}) if compact else {}
        rule, drop, early = self._checks([(farming[name], short.get(name, {}).get(language, farming[name]))
                                          for name in ("rule", "drop_note", "early_note")])
        brings = self._checks([(row["unlocks"], row["unlocks"]) for row in farming["breakpoints"]])
        self.table = self.add(BaseTable, {
            "rule": [rule], "notes": [drop, early], "switch": text("full" if compact else "short", language),
            "columns": [text(name, language) for name in ("boss", "rares", "others")],
            "levels": [(level, check, rows)
                       for (level, rows), check in zip(base_levels(farming["breakpoints"], language), brings)]},
            {"check": self.tick, "detail": lambda: panel.set_detail(key, not compact)}, attach=True)


class QuestPage(CardPage):
    """Atlas-Quests: the groups, their questlines with picture and progress, and of the open one the next step large
    between the steps done and those to come."""

    def __init__(self, panel):
        super().__init__(panel)
        quests, language = panel._questlines(), self.language
        self.view = view = quest_view(quests, panel.quest_index, panel.quest_step, language, panel._quest_step_done)
        preview = panel.quest_preview
        common = {"checkable": self.checkable, "language": language, "total": view["total"]}
        tile = Tile(view["title"], f"Patch {preview.get('patch') or preview['last_patch_considered']}",
                    art_ref(view["art"]), (("text", text("checked", language, date=preview["checked_on"])),))
        panel.quest_detail_index = panel.text.index("end-1c")
        self.bar = self.add(QuestBar, {**view, **common, "tile": tile},
                            {"group": panel._choose_quest_group, "quest": panel._choose_quest})
        on = {"step": panel._choose_quest_step, "tick": self.toggle, "guide": panel.toggle_quest_guide}
        place = next((number for number, step in enumerate(view["steps"]) if step["id"] == view["shown"]),
                     len(view["steps"]))
        self.rows, self.step = [], None
        for steps in (view["steps"][:place], view["steps"][place:place + 1], view["steps"][place + 1:]):
            for step in steps:
                panel.quest_steps[step["id"]] = panel.text.index("end-1c")
            if steps and steps[0]["id"] == view["shown"]:
                self._large(steps[0], common, on)
            elif steps:
                self.rows.append(self.add(QuestSteps, {**common, "steps": steps}, on, attach=True))

    def _large(self, step, common, on):
        panel = self.panel
        guide = panel.quest_guide_open(step["id"])
        self.step = self.add(QuestStep, {**common, "step": step, "guide": guide}, on, attach=True)
        if guide:
            panel._attach_next()
            with panel._detail_block(panel.palette["control"]):
                panel._quest_step_detail(step["id"], self.language)

    def toggle(self, ident):
        """A check of a step; the large one checked makes room for the next."""
        panel, done = self.panel, not self.panel._quest_step_done(ident)
        if done and panel.quest_step == ident:
            panel.quest_step = ""
        panel.check_quest_step(ident, done)
