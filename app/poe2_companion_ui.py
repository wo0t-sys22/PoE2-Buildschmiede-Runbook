"""Campaign boss and build views for the standalone overlay."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from functools import partial
import json
from pathlib import Path
import re
import tkinter as tk
import webbrowser

from poe2_boss_view import BossView
from poe2_build_art import build_icon
from poe2_build_editorial import (
    BUILD_TOPICS, LANG_ORDER, PHASE_TOPICS, editorial_lines, guide_facts, localized_text, phase_label, plain_guide_text,
    stage_view,
)
from poe2_build_import_interface import CLASS_DE
from poe2_build_loadout import SLOTS, Asset, resolve_asset, slot_label, stage_loadout
from poe2_build_choice_ui import BuildChoice, PageParts, guide_title, say
from poe2_build_gear_ui import fold_card, render_gear
from poe2_build_pages_ui import BuildLine, Rotation, Step, fit_phase, key_gems, line_sign, phase_place, topic_body
from poe2_build_loadout_ui import render_gem_references, render_gems, render_items, render_tree_link, section_tile
from poe2_build_terms import phase_gem_ids
from poe2_build_tree_ui import _disclosure as disclosure, render_passive_list, render_passive_tree
from poe2_language import area_label, display_label, ui_text
from poe2_lexicon import catalogue
from poe2_shared_content import project
from poe2_overlay_controls import FlowRow, WHEEL_EVENTS
from poe2_overlay_theme_art import BUILD_TOPIC_ACCENTS, card_color, mix_color
from poe2_round_art import CARD_RADIUS, disc_icon, fit_pill, pill_image
from poe2_overlay_lookup import make
from poe2_r18_features import GUIDE, hud_check_id
from poe2_website_content import BUILD_PLANNER_URL, LEGACY_BUILD_CLASSES, build_planner_url


CLASS_ART_KEYS = {label.casefold(): key.casefold() for key, label in CLASS_DE.items()}
BUILD_BROWSER_CLASS_DE = {**CLASS_DE, "Duelist": "Duellant", "Shadow": "Schatten"}
# Topic art used by the website's homepage, glossary categories and basics guides.
BUILD_TILE_ART = {
    "playstyle": "topics/book-of-specialisation.webp",
    "skills": "game/skill-ancestralcryplayer.webp",
    "craft": "topics/gear-sceptre.webp",
    "passives": "topics/lexicon-passive.webp",
    "quests": "topics/area-jungle-ruins.webp",
    "why": "topics/book-of-specialisation.webp",
    "glossary": "topics/book-of-specialisation.webp",
    "rotation": "game/skill-ancestralcryplayer.webp",
    "web": "topics/planner-passive.webp",
}
BUILD_TILE_SHORT_LABELS = {
    "skills": ("Fertigkeiten", "Skills", "Skills"),
    "rotation": ("Rotation", "Rotation", "Rotation"),
    "craft": ("Ausrüstung", "Gear", "Gear"),
    "passives": ("Passivbaum", "Passives", "Passives"),
    "quests": ("Questwahl", "Questwahl", "Quests"),
    "why": ("Erklärung", "Erklärung", "Why"),
    "glossary": ("Begriffe", "Begriffe", "Glossary"),
    "phase-profile": ("Phasengraph", "Phasengraph", "Phase ratings"),
    "traits": ("Merkmale", "Merkmale", "Traits"),  # the same page without a rating: no graph, only the build's tags
    "web": ("Web-Planer", "Web-Planer", "Web planner"),
}
BUILD_TRAITS = ("Merkmale", "Merkmale", "Build traits")
# The topics that always show in the row above a topic page; the others where the row has room for them.
MAIN_TOPICS = ("playstyle", "skills", "rotation", "craft", "passives")
ROTATION_TITLES = {"clear": ("Gebiete", "Clear", "Clear"), "boss": ("Boss", "Boss", "Boss")}
GUIDE_FOLD_LINES = 6  # longer guide lists (target bases, reference items) start folded
# Authors of the Buildschmiede's own guides; their titles name no creator of their own.
HOUSE_AUTHORS = frozenset(("buildschmiede", "terence"))
PHASE_RATINGS = (
    ("tempo", "Tempo", "Pace"), ("clear", "Gebietskampf", "Area clear"),
    ("boss", "Bosskampf", "Bossing"), ("defense", "Defensive", "Defence"),
    ("comfort", "Spielkomfort", "Ease of play"),
)
PHASE_TAGS = {
    "cold": ("Kälte", "Cold"), "fire": ("Feuer", "Fire"), "lightning": ("Blitz", "Lightning"),
    "melee": ("Nahkampf", "Melee"), "ranged": ("Fernkampf", "Ranged"), "projectile": ("Projektil", "Projectile"),
    "minion": ("Kreatur", "Minion"), "spell": ("Zauber", "Spell"), "mapper": ("Kartenspezialist", "Mapper"),
    "bosser": ("Bossspezialist", "Bosser"),
}


def _first_sentence(text):
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def phase_scores(phase):
    """The phase's rating from 1 to 5 per row of PHASE_RATINGS, None where it has none."""
    assessment = phase.get("assessment")
    values = [assessment.get(key) if isinstance(assessment, dict) else None for key, _, _ in PHASE_RATINGS]
    return [value if type(value) is int and 1 <= value <= 5 else None for value in values]


def _profile_strings(values):
    if not isinstance(values, (list, tuple)):
        return ()
    return tuple(value for value in values if isinstance(value, str) and value.strip())


def _localized_strings(notes, language):
    """The first language of LANG_ORDER with texts in {"de": [...], "en": [...]}."""
    if not isinstance(notes, dict):
        return ()
    return next(filter(None, (_profile_strings(notes.get(lang)) for lang in LANG_ORDER[language])), ())


def _phase_traits(phase, language):
    """Whether the phase names tags, strengths or weaknesses."""
    assessment = phase.get("assessment")
    return isinstance(assessment, dict) and bool(
        _profile_strings(assessment.get("tags"))
        or any(_localized_strings(assessment.get(key), language) for key in ("strengths", "weaknesses")))


def build_classes(language):
    classes = catalogue().get("plannerTree", {}).get("classes", {})
    names = dict.fromkeys([*(classes or CLASS_DE), "Duelist", "Shadow"])
    return tuple((name, BUILD_BROWSER_CLASS_DE.get(name, name) if language == "de" else name) for name in names)


def build_class_photo(master, class_key, size=32):
    if not isinstance(class_key, str) or not class_key:
        return None
    key = class_key.casefold()
    return build_icon(master, f"art/classes/{CLASS_ART_KEYS.get(key, key)}.webp", size)


def build_class_ref(class_key):
    key = class_key.casefold()
    return f"art/classes/{CLASS_ART_KEYS.get(key, key)}.webp"


def build_class_disc(master, class_key, size, theme):
    """The class picture cut to a round disc (Design C)."""
    if not isinstance(class_key, str) or not class_key:
        return None
    ref = build_class_ref(class_key)
    if build_icon(master, ref, size) is None:
        return None
    return disc_icon(master, size, art=ref, ground=theme.control)


def build_entry_class(build):
    return build.get("className") or LEGACY_BUILD_CLASSES.get(build.get("id")) or next(
        (setup["className"] for stage in build.get("stages", [])
         if (setup := stage.get("passiveSetup") or {}).get("className")), "")


def build_creator(build):
    """The creator a build's title names: anyone but the Buildschmiede, unless the name already says who."""
    author = str(build.get("author") or "").strip()
    if not author or author.casefold() in HOUSE_AUTHORS or author.casefold() in str(build.get("name", "")).casefold():
        return ""
    return author


# The website's tags of a guide for a fresh character.
STARTER_TAGS = {"league starter", "top-leveling"}
FIRST_ACT = 15  # a guide that begins up to this level leads through the campaign


def build_start(build):
    """The level a guide begins at, or None where it names none: an import is one character, a guide the Runbook has
    not downloaded yet a single line."""
    stages = build.get("stages") or ()
    levels = [stage["min_level"] for stage in stages if not stage.get("manual_phase")
              and isinstance(stage.get("min_level"), int) and 1 <= stage["min_level"] <= 100]
    return min(levels) if levels and len(stages) > 1 else None


def build_rank(build):
    """What a new character looks for first: 0 a guide made for the start, 1 one that covers it, 2 any other."""
    start = build_start(build)
    if start is None or start > FIRST_ACT:
        return 2
    tags = build.get("buildTags")
    return 0 if isinstance(tags, list) and STARTER_TAGS & {str(tag).casefold() for tag in tags} else 1


def build_level_label(build):
    """(German, English) of the chip that says when a guide begins, or None."""
    if build_rank(build) == 0:
        return "Zum Leveln", "For leveling"
    start = build_start(build)
    return None if start is None else (f"Ab Level {start}", f"From level {start}")


def build_core(build, caption):
    """A build's caption without the author its name opens with: "Terence · Dark Magus …" is one of his guides, "Dark
    Magus …" says which."""
    head, _, rest = caption.partition(" · ")
    authors = {*HOUSE_AUTHORS, str(build.get("author") or "").strip().casefold()}
    return rest if rest and head.strip().casefold() in authors else caption


def load_companion(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") == 2 and isinstance(data["bosses"], list):
            return project(path.name, data)
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return {}


def _stage_upgrades(build, stage):
    return [row for row in GUIDE.get("upgrades", ()) if row["scope"] == build["id"] and row.get("stage") == stage["id"]]


def carried_build_checks(old, new, checked, language):
    """Ticks to set when a guide changes to a newer version: {check id: checked}. Build ticks belong to a line's
    position in its phase; matching the old and new lines by text lets each tick follow its line."""
    before = {stage["id"]: stage for stage in old["stages"]}
    changes = {}
    for raw in new["stages"]:
        previous = before.get(raw["id"])
        if previous is None:
            continue
        context = ("build", new["id"], raw["id"])
        earlier, current = (CompanionPanel._build_tasks(context, stage_view(stage, language, keep_references=True),
                                                        _stage_upgrades(build, stage), language)
                            for build, stage in ((old, previous), (new, raw)))
        for kind, rows in current.items():
            done = Counter(text for text, ident in earlier.get(kind, ()) if checked.get(ident))
            for text, ident in rows:
                tick = done[text] > 0
                done[text] -= tick
                if bool(checked.get(ident)) != tick:
                    changes[ident] = tick
    return changes


class CompanionPanel:
    def __init__(self, overlay, data):
        self.overlay = overlay
        self.data = data
        self.boss_id = ""
        self.build_id = ""
        self.stage_id = ""
        self.build_topic = None
        self.build_phases_expanded = False
        self.build_choice = None  # the page to choose a build on, once it was shown
        self.build_browse = []  # the selections opened on it in the Build tab, for the way back
        self.build_close_button = None
        self.build_blueprint_button = None
        self.card_folds = {}
        self.gear_selection = {}
        self.boss_view = BossView(self)

    def bosses_here(self, zone):
        key = self.overlay.zone_key(zone)
        return [
            boss for boss in self.data.get("bosses", [])
            if key and key in [self.overlay.zone_key(name) for name in [boss["zone"], *boss.get("aliases", [])]]
        ]

    def _row(self, parent, text, *, tone="text", points=11, marker=False, manual_colors=None, task=None, lead="", font=None):
        if text:
            return self.overlay.pack_task(parent, ui_text(text, self.overlay.app.language), task, tone=tone,
                                             points=points, font=font, padding=3, marker=marker,
                                             body_color=self.overlay.app.theme.text if marker else None,
                                             manual_colors=manual_colors, lead=lead, lead_tone=tone)

    def _card(self, parent, context, key, title, *, tone="gold", closed=False, pinned=False, neutral=False,
              header_action=None, icon=None, see_through=False):
        """Fold a guide card; with an icon it uses the section cards of the campaign view."""
        title = ui_text(title, self.overlay.app.language)
        identity = (*context, key)

        def toggle():
            folded = not self.card_folds.get(identity, closed)
            self.card_folds[identity] = folded
            set_fold(folded)
            self.overlay._refit_route()
            self.overlay._schedule_targets()

        header, body = self.overlay.guide_card(parent, tone, neutral=neutral,
                                               header_action=header_action, prominent_action=bool(header_action),
                                               section_icon=icon, collapsible=bool(icon) and not pinned,
                                               see_through=see_through)
        if pinned:
            header.configure(text=title, cursor="", state="disabled", disabledforeground=header.cget("fg"))
            return body
        caret = getattr(header, "section_caret", None)
        placement = {option: value for option, value in body.pack_info().items() if option != "in"}

        def set_fold(folded):
            if caret is None:
                header.configure(text=("▸ " if folded else "▾ ") + title)
            else:
                header.configure(text=title)
                caret.show_fold(folded)
            if folded:
                body.pack_forget()
            else:
                body.pack(**placement)

        # Once: each configure(command=…) leaves Tk one more command until the card goes.
        header.configure(command=toggle)
        set_fold(self.card_folds.get(identity, closed))
        return body

    def _tile(self, body):
        """The next section's own tile on a see-through build page; elsewhere the sections share their card."""
        if not getattr(body, "see_through", False):
            return body
        tile = section_tile(self.overlay, body, padx=7, pady=4)
        tile.pack(fill="x", pady=(0, self.overlay.layout.px(6)))
        return tile

    def _render_source_links(self, body, sources):
        body = self._tile(body)
        footer = FlowRow(body, bg=body.guide_card_color)
        footer.pack(fill="x")
        self._sources(footer, sources)

    def _sources(self, parent, sources):
        for code in sources:
            source = self.data["sources"].get(code)
            if source:
                self.overlay.small_button(parent, source["label"], lambda url=source["url"]: webbrowser.open(url))
        parent.reflow()

    def render(self, parent, section, mode, level, *, campaign_section=""):
        if section == "boss" and not self.data:
            self._row(parent, "Guide-Daten konnten nicht geladen werden.")
            return
        if section == "boss":
            self.boss_view.render(parent)
        else:
            self._render_build(parent, level, campaign_section=campaign_section)

    def available_builds(self):
        return self.data.get("builds", [])

    def current_build(self, builds=None):
        if builds is None:
            builds = self.available_builds()
        return next((build for build in builds if build["id"] == self.overlay.app.build_id), None)

    @staticmethod
    def auto_stage(build, level):
        stages = build["stages"]
        eligible = (row for row in reversed(stages) if row["min_level"] <= min(level, 100))
        return max(eligible, key=lambda row: row["min_level"], default=min(stages, key=lambda row: row["min_level"]))

    def stage_for_level(self, build, level, campaign_section=""):
        stages = build["stages"]
        if self.build_id == build["id"] and self.stage_id:
            selected = next((row for row in stages if row["id"] == self.stage_id), None)
            if selected is not None:
                return selected
        return self.automatic_stage(build, level, campaign_section)[0]

    @classmethod
    def automatic_stage(cls, build, level, campaign_section):
        if campaign_section:
            stages = [stage for stage in build["stages"] if stage.get("guide_section") == campaign_section]
            if stages:
                return cls.auto_stage({"stages": stages}, level), "auto"
        stage = cls.auto_stage(build, level)
        if stage.get("manual_phase") or stage["min_level"] > 100:
            return stage, "manual"
        return stage, "preview" if stage["min_level"] > min(level, 100) else "auto"

    def _build_overview(self, body, build, language):
        english = language == "en"
        parts = {key: editorial_lines(build, key, language) for key in BUILD_TOPICS}
        facts = guide_facts(build, language)
        # As on the page to choose a build: Terence's guides carry the house as author, their title names him.
        author = guide_title(build)[0]
        recommendations = build.get("toolRecommendations")
        recommendations = ([tip for tip in recommendations if isinstance(tip, dict)]
                           if isinstance(recommendations, list) else [])
        title = build.get("guideTitle", "")
        tags = _profile_strings(build.get("buildTags"))
        class_notes = build.get("classNotes", "")
        fact_labels = {"playstyle": ("Spielstil", "Playstyle"), "budget": ("Budget", "Budget"),
                       "difficulty": ("Schwierigkeit", "Difficulty")}
        intro = []
        if title and title != build.get("name"):
            intro.append((title, {"tone": "gold", "points": 12}))
        if not (author or facts or any(parts.values()) or recommendations or class_notes):
            intro.append(("No build description saved." if english else "Keine Build-Beschreibung hinterlegt.",
                          {"tone": "muted"}))
        chips = ([say("by", language, author)] if author else []) + list(tags)
        if intro or chips:
            tile = self._tile(body)
            for text, options in intro:
                self._row(tile, text, **options)
            if chips:
                self._tag_chips(tile, chips)
        # The imported texts stay as the website writes them, but each stands in a rounded card of its own under a
        # fixed title that folds like the gem setup's sections; the idea is open from the start (Fabi, 19.12.2026:
        # one long block looked chaotic, the square tiles dated).
        sections = [(BUILD_TOPICS["overview"][english], parts["overview"])]
        sections += [(fact_labels[key][english], [value]) for key, value in facts.items()]
        if class_notes:
            sections.append((display_label(("Klassen-Notizen", "Klassen-Notizen", "Class notes"), language),
                             class_notes.splitlines()))
        sections += [(f"{glyph}  {BUILD_TOPICS[key][english]}", parts[key])
                     for key, glyph in (("strengths", "+"), ("weaknesses", "−"))]
        sections = [(heading, lines) for heading, lines in sections if lines]
        for index, (heading, lines) in enumerate(sections):
            fold_card(self.overlay, body, heading, partial(self._build_rows, lines), opened=not index)
        if recommendations:
            self._build_recommendations(body, build["id"], recommendations, language)

    def open_planner_website(self, url=BUILD_PLANNER_URL):
        window = self.overlay
        try:
            if webbrowser.open(url):
                return
        except webbrowser.Error:
            pass
        window.flash("Could not open the browser." if window.app.language == "en"
                     else "Der Browser konnte nicht geöffnet werden.")

    def _build_recommendations(self, body, build_id, recommendations, language):
        from poe2_build_editorial import LANG_ORDER
        from poe2_regex import LIMIT, available, fresh, query_length, search_query, type_names
        from poe2_regex_ui import copy_regex
        from poe2_shared_content import CAMPAIGN, SHARED

        english = language == "en"
        client = "de" if language == "de" else "en"
        campaign = SHARED.current(CAMPAIGN)
        locations = {row["id"]: area_label(row["zones"][0], language) for row in campaign["pages"] if row["zones"]}
        locations.update({"atlas-entry": "First maps" if english else "Erste Maps",
                          "atlas": "Tablet farming" if english else "Tablet-Farming"})
        visits = {"first": ("Beim ersten Besuch", "On your first visit"),
                  "return": ("Beim nächsten Händlerbesuch", "On a return visit"),
                  "any": ("Bei jedem Besuch", "On any visit")}
        label = "Gear recommendations" if english else "Ausrüstungsempfehlungen"
        content = self._card(body, ("build", build_id), "recommendations", label, tone="build", icon="inventory")
        bases = type_names("Vendor", client)
        for tip in recommendations:
            where = plain_guide_text(tip.get("where"))
            title = locations.get(where, "")
            when = visits.get(plain_guide_text(tip.get("when")))
            if when and where not in {"atlas", "atlas-entry"}:
                title = " · ".join(filter(None, (title, when[english])))
            texts = tip.get("text")
            if isinstance(texts, dict):
                text = next((line for lang in LANG_ORDER[language] if (line := plain_guide_text(texts.get(lang)))), "")
            else:
                text = plain_guide_text(texts)
            self._row(content, text, lead=title)

            base, mods = tip.get("base"), tip.get("mods")
            if not isinstance(base, str) or base not in bases or not isinstance(mods, list) or not mods:
                continue
            profile = fresh()
            profile["types"] = [base]
            known = {mod["id"]: mod for mod in available(profile).values()}
            selected = [known[mod] for mod in mods if isinstance(mod, str) and mod in known]
            if len(selected) != len(mods):
                continue
            self._row(content, " · ".join([bases[base], *(mod[client] for mod in selected)]), points=10, tone="muted")
            if not all(mod.get(client + "Pattern") for mod in selected):
                continue
            profile["rules"] = [{"key": mod["en"], "use": "want", "min": 0} for mod in selected]
            query = search_query(profile, client)
            if query_length(query) <= LIMIT:
                button = self.overlay.small_button(content, "Copy regex" if english else "Regex kopieren",
                                                   partial(copy_regex, self.overlay, query, language))
                button.pack(anchor="w", padx=self.overlay.layout.px(4), pady=(0, self.overlay.layout.px(4)))

    @staticmethod
    def _wrap_build_button(button, inset, *, fonts=(), lines=1):
        """Wrap the caption at the button's width; with fonts, take the first in which it keeps to `lines` and its
        sign ▾ does not stand alone in the last one."""
        from poe2_lookup_view import tk_lines

        def keeps(font, caption, width):
            wrapped = tk_lines(font, caption, width)
            # tk_lines counts the two spaces before the sign as one, Tk does not.
            return font.measure(caption) <= width if len(wrapped) == 1 else (
                len(wrapped) <= lines and wrapped[-1] not in ("▾", "▴"))

        def fit(event):
            width = max(1, event.width - inset)
            if fonts:
                caption = button.cget("text")
                font = next((font for font in fonts if keeps(font, caption, width)), fonts[-1])
                if str(button.cget("font")) != str(font):
                    button.configure(font=font)
            if button.winfo_pixels(button.cget("wraplength")) != width:
                button.configure(wraplength=width)

        button.bind("<Configure>", fit, add="+")

    def _build_line(self, parent, build):
        app = self.overlay.app
        source = "" if build["id"] not in app.build_import_store.plans else "Local" if app.language == "en" else "Lokal"
        caption = " · ".join(filter(None, (build["name"], build_creator(build), source)))
        line = self.build_line = BuildLine(self, parent, build, caption, build_core(build, caption))
        self.build_close_button, self.build_blueprint_button = line.close, line.blueprint
        if line.day is not None:
            self.build_stamp = line.day

    def build_hints(self):
        """(widget, hint) of the page to choose a build on, or of a topic page's build line and phase, as they stand
        now."""
        if self.build_choice is not None:
            yield from self.build_choice.hints()
        line = getattr(self, "build_line", None)
        if line is None:
            return
        yield from line.hints()
        phase = self._phase_focus_target
        if phase.winfo_exists() and getattr(phase, "shortened", False):
            yield phase, phase.full
        # A narrow HUD shows the topics as pictures alone; their names stand here then.
        for topic in getattr(self, "topic_tiles", ()):
            if topic.winfo_exists() and topic.winfo_ismapped() and not topic.cget("text"):
                yield topic, topic.goal_label

    def _build_stamp_texts(self, key):
        """[(text, width)] from the full line to the shortest, None without a time."""
        window, app = self.overlay, self.overlay.app
        stamp, checked = app.build_updated(key)
        if stamp is None:
            return None
        en = app.language == "en"
        changed = (f"{'Updated' if en else 'Geändert'} "
                   + datetime.fromtimestamp(stamp).strftime("%Y-%m-%d · %H:%M" if en else "%d.%m.%Y · %H:%M"))
        lines = [changed]
        if checked is not None:
            lines.insert(0, f"{changed} · {'Checked' if en else 'Geprüft'} {datetime.fromtimestamp(checked):%H:%M}")
        font = window.ui_font(9, "bold")
        return [(text, font.measure(text)) for text in lines]

    def update_build_stamp(self):
        """Show the time of the latest website check on the open build's line."""
        label = getattr(self, "build_stamp", None)
        if label is None or not label.winfo_exists():
            return
        texts = self._build_stamp_texts(label.build_id)
        if texts:
            label.texts = texts

    def render_build_choice(self, parent, selection, choose):
        """The page to choose a build on (poe2_build_choice_ui), also in the search's Builds."""
        self.build_choice = BuildChoice(self, parent, selection, choose)

    def _browse_builds(self, selection=None):
        """Another selection on the Build tab's page without an open build; None goes back to the last, "" to the
        first."""
        if selection:
            self.build_browse.append(selection)
        else:
            del self.build_browse[-1 if selection is None else 0:]
        self.overlay.refresh_guide()

    def show_build(self, build_id):
        """Another build starts at its own phase and overview."""
        if self.build_id != build_id:
            self.build_id = build_id
            self.stage_id = ""
            self.build_topic = None
            self.build_phases_expanded = False

    def _render_build(self, parent, level, *, campaign_section=""):
        window = self.overlay
        language = window.app.language
        english = language == "en"
        self.build_close_button = self.build_blueprint_button = self.build_line = None
        self.topic_tiles = ()
        build = self.current_build()
        if not build:
            self.build_id = self.stage_id = ""
            self.build_topic = None
            self.build_phases_expanded = False
            window.build_reference_context = ()
            window.build_gem_ids = ()
            window._favorite_heading(parent, ("menu", "build"), "Build guide" if english else "Build-Guide")
            self.render_build_choice(parent, self.build_browse[-1] if self.build_browse else "", self._browse_builds)
            return
        self.build_browse.clear()
        self.show_build(build["id"])
        stages = build["stages"]
        if self.stage_id and not any(row["id"] == self.stage_id for row in stages):
            self.stage_id = ""
        selected = self.stage_for_level(build, level, campaign_section)
        stage = stage_view(selected, language, keep_references=True)
        self.overlay.build_reference_context = (build["id"], stage["id"])
        self.overlay.build_gem_ids = phase_gem_ids(stage)
        context = ("build", build["id"], stage["id"])
        upgrades = _stage_upgrades(build, stage)
        tasks = self._build_tasks(context, stage, upgrades, language)
        tiles = self._build_tiles_for_stage(build, context, stage, upgrades, tasks, language)
        if self.build_topic != "overview" and self.build_topic not in tiles:
            self.build_topic = None
        topic_page = self.build_topic not in (None, "overview")
        # Players new to PoE 2 have a quiet start page: the build's name, its next step and the main topics.
        beginner = self.build_topic is None and getattr(window, "beginner_view", False)
        if beginner:
            window.render_beginner_build(parent, build)
        else:
            # The build stands on the same flat line on every page (Fabi, 23.12.2026: "Build-Kopf: überall schmal").
            self._build_line(parent, build)
        automatic, selection_mode = self.automatic_stage(build, level, campaign_section)
        if not beginner or self.build_phases_expanded:
            self._build_phase_picker(parent, stages, selected, automatic, selection_mode, language)
        if self.build_phases_expanded:
            return
        # The same way back as the arrow of the search bar.
        back = (partial(window.select_guide_section, "lookup") if getattr(window, "build_from_lookup", False)
                else self._open_build_page)
        if topic_page:
            self._render_build_tiles(parent, tiles, build_planner_url(build, language), back=back)
            tiles[self.build_topic][2](topic_body(window, parent))
            return
        if self.build_topic:
            # The page itself has no surface: every section below the header is a tile of its own.
            self._build_overview(self._card(parent, context, self.build_topic,
                                            "Build overview" if english else "Build-Überblick", tone="build",
                                            pinned=True, header_action=("← Back" if english else "← Zurück", back),
                                            see_through=True),
                                 build=build, language=language)
            return
        if beginner:
            self._build_now(parent, tasks, english, note=stage.get("nowNote", ""),
                            phase=self._phase_caption(selected, language))
            self._beginner_tiles(parent, {key: tiles[key] for key in MAIN_TOPICS if key in tiles} or tiles, language)
            return
        self._build_now(parent, tasks, english, note=stage.get("nowNote", ""))
        self._render_build_tiles(parent, tiles, build_planner_url(build, language))

    def _phase_caption(self, stage, language):
        """Phase names come from imported guides; German mode shows the German game names there too."""
        label = phase_label(stage, language)
        tips = getattr(self.overlay.app, "term_tips", None)
        return tips.build_markup(label, phase_gem_ids(stage))[0] if tips and language == "de" else label

    def _build_phase_picker(self, parent, stages, selected, automatic, selection_mode, language):
        window = self.overlay
        px = window.layout.px
        modes = {"auto": ("Auto", "Auto"), "preview": ("Vorschau", "Preview"), "manual": ("Phase wählen", "Select phase")}
        auto_caption = f"{modes[selection_mode][language == 'en']} · {self._phase_caption(automatic, language)}"
        active = stages.index(selected)
        # The vertical HUD shows the picker in its header, beside the area name, to keep the page low.
        holder = getattr(window, "page_controls", None)
        in_header = holder is not None and window.showing_vertical_reader_close
        row = tk.Frame(holder if in_header else parent, name="build_phase_picker", bg=window.hud_bg, width=1)
        row.pack(fill="x", pady=(0, 0 if in_header else px(9)))
        row.columnconfigure(1, weight=1)
        caption = self._phase_caption(selected, language) if self.stage_id else auto_caption
        sign = "▴" if self.build_phases_expanded else "▾"
        # The phase stands in the same grey on every page of the build; blue is only the chosen phase in the open list
        # (Fabi, 22.12.2026). A topic page keeps it to one line.
        topic_page = self.build_topic not in (None, "overview")
        selector = window.build_guide_button(row, f"{caption}  {sign}", self._toggle_build_phases, outlined=True,
                                             field=True)
        fonts = tuple(window.build_guide_font(points, "bold") for points in (11, 10, 9))
        selector.configure(font=fonts[0], width=1, justify="center",
                           padx=px(4), pady=px(3))
        selector.guide_surface.grid(row=0, column=1, sticky="nsew")
        self._phase_focus_target = selector
        for event in ("<Return>", "<KP_Enter>", "<space>"):
            selector.bind(event, self._phase_key)
        if not self.build_phases_expanded:
            selector.bind("<Down>", self._phase_key)
        if topic_page:
            place = phase_place(self._phase_caption(selected, language), language)
            if place and not self.stage_id:
                place = f"{modes[selection_mode][language == 'en']} · {place}"
            fit_phase(selector, px(12), caption, place, sign, fonts)
        else:
            self._wrap_build_button(selector, px(12), fonts=fonts)
        if window.desktop_mode:
            for event in WHEEL_EVENTS:
                selector.bind(event, window.scroll_guide)
                selector.guide_surface.bind(event, window.scroll_guide)

        if len(stages) > 1:
            row.columnconfigure((0, 2), minsize=window._icon_pixels(34), uniform="phase_arrows")
            arrows = (("‹", "back", 0, active - 1, (0, px(6))), ("›", "forward", 2, active + 1, (px(6), 0)))
            for glyph, icon, column, index, gap in arrows:
                available = 0 <= index < len(stages)
                button = window.build_phase_arrow(row, glyph, icon, available,
                                                  lambda index=index: self._pick_stage(stages[index]["id"]))
                button.guide_surface.grid(row=0, column=column, sticky="nsew", padx=gap)
                for event in ("<Return>", "<KP_Enter>", "<space>"):
                    button.bind(event, self._phase_key)
                if window.desktop_mode:
                    for event in WHEEL_EVENTS:
                        button.bind(event, window.scroll_guide)
                        button.guide_surface.bind(event, window.scroll_guide)
        if in_header:
            window._dock_header_bar(holder)

        if self.build_phases_expanded:
            choices = tk.Frame(parent, name="build_phase_choices", bg=window.hud_bg, width=1)
            choices.pack(fill="x")
            entries = [("", auto_caption), *((stage["id"], self._phase_caption(stage, language)) for stage in stages)]
            for index, (stage_id, label) in enumerate(entries):
                current = stage_id == self.stage_id
                # Round like the phase above it, the chosen one blue (Fabi, 22.12.2026: no frames, no square buttons).
                button = window.build_guide_button(choices, f"✓  {label}" if current else label,
                                                   lambda stage_id=stage_id: self._pick_stage(stage_id), selected=current,
                                                   outlined=True)
                button.configure(width=1, anchor="w", justify="left", padx=px(6), pady=0)
                button.guide_surface.pack(fill="x", pady=(0, px(3)))
                self._wrap_build_button(button, px(16))
                if current:
                    self._phase_focus_target = button
                if index:
                    button.bind("<Up>", lambda event: event.widget.tk_focusPrev().focus_set() or "break")
                if index + 1 < len(entries):
                    button.bind("<Down>", lambda event: event.widget.tk_focusNext().focus_set() or "break")
                for event in ("<Return>", "<KP_Enter>", "<space>", "<Escape>"):
                    button.bind(event, self._phase_key)
            selector.bind("<Escape>", self._phase_key)

    def _phase_key(self, event):
        if event.keysym == "Escape":
            self._toggle_build_phases()
        else:
            event.widget.invoke()
        # A phase change rebuilds the reader, including the focused button.
        self._phase_focus_target.focus_set()
        return "break"

    def _toggle_build_phases(self, _event=None):
        self.build_phases_expanded = not self.build_phases_expanded
        self.overlay.refresh_guide()

    def _open_build_page(self, topic=None):
        self.build_phases_expanded = False
        self.build_topic = topic
        self.overlay.refresh_guide()

    def _choose_another_build(self):
        """The page to choose a build on. The open build stays, and Back leads to the page it was on."""
        self.overlay.open_build_choice()

    @staticmethod
    def _build_tasks(context, stage, upgrades, language):
        # Keep the same keys existing profiles have saved. A loadout or gear note alone is not a task.
        role = "quick" if stage["next"] == stage["quick"] else "next"
        first = hud_check_id(*context, role)
        return {
            "next": [(line, hud_check_id(*context, role, index) if index else first)
                     for index, line in enumerate(stage["nextSteps"]) if line != stage.get("reference_next")],
            "quests": [(line, hud_check_id(*context, "quests", index)) for index, line in enumerate(stage["quests"])],
            "craft": [(row["body"].get(language, row["body"]["de"]), hud_check_id(*context, "upgrade", index))
                      for index, row in enumerate(upgrades)],
        }

    def _build_now(self, parent, groups, english, *, note="", phase=""):
        """phase: its name stands beside the heading and opens the list of them, instead of how many tasks are done."""
        window = self.overlay
        checks = window.app.checklist["checked"] if window.app.checklist_enabled else {}
        tasks = [task for group in groups.values() for task in group]
        remaining = [(text, task) for text, task in tasks if not checks.get(task)]
        progress = ""
        if tasks and window.app.checklist_enabled and not phase:
            count = f"{len(tasks) - len(remaining)} / {len(tasks)}"
            progress = f"{count} phase tasks done" if english else f"{count} Aufgaben dieser Phase erledigt"
        ring = (len(tasks) - len(remaining), len(tasks)) if progress else None
        if phase:
            body = window.beginner_now_card(parent, phase)
        else:
            body, _ = window.guide_now_card(parent, "Now" if english else "Jetzt", tone="build", progress=progress,
                                            ring=ring)
        def now_row(text):
            # Short tasks large; longer ones step down so the card does not grow massive (Fabi, 18.12.2026).
            points = 13 if len(text) <= 80 else 12 if len(text) <= 160 else 11
            self._row(body, text, points=points, font=window.build_guide_font(points, "bold"))

        if not tasks:
            if note:
                now_row(note)
            else:
                label = "This phase has no written tasks." if english else "Für diese Phase sind keine Aufgaben hinterlegt."
                self._row(body, label, tone="muted")
            return
        if not remaining:
            label = "All phase tasks checked off." if english else "Alle Aufgaben dieser Phase sind abgehakt."
            self._row(body, label, tone="success")
            return
        current, check_id = remaining[0]
        now_row(current)
        if len(remaining) > 1:
            self._row(body, remaining[1][0], tone="muted", points=10, lead="Next" if english else "Danach")
        if window.app.checklist_enabled:
            def confirm():
                if window.app.check_item(check_id, True):
                    window.refresh_guide()

            window.guide_now_actions(body, english, confirm)

    def _build_phase_profile(self, build, stage_id, language, body):
        window = self.overlay
        theme = window.theme
        px = window.layout.px
        english = language == "en"
        phases = build["stages"]
        unrated = "Not rated" if english else "Nicht bewertet"

        def score_text(score):
            number = f"{score:.1f}"
            return (number if english else number.replace(".", ",")) + "/5"

        def select_with_keyboard(event):
            event.widget.invoke()
            self._phase_graph_focus.focus_set()
            return "break"

        page = body
        body = self._tile(page)
        self._row(body, "Strength across phases" if english else "Stärke im Phasenverlauf", tone="gold")
        chart = FlowRow(body, bg=body.guide_card_color, gap=px(3), distribute=True)
        chart.pack(fill="x", pady=(px(3), px(6)))
        track, filled = window._card_surface(theme.field_color), theme.accent
        width, height = px(10), px(34)
        for index, phase in enumerate(phases, 1):
            assessment = phase.get("assessment")
            if not isinstance(assessment, dict):
                assessment = {}
            scores = phase_scores(phase)
            total = sum(scores) / len(scores) if None not in scores else None
            rating = score_text(total) if total is not None else unrated
            selected = phase["id"] == stage_id
            button = window.small_button(chart, str(index), partial(self._pick_stage, phase["id"]))
            bar = tk.PhotoImage(master=button, width=width, height=height)
            bar.put(track, to=(0, 0, width, height))
            if total is not None:
                bar.put(filled, to=(0, height - round(height * total / 5), width, height))
            button.phase_graph_bar = bar
            button.configure(image=bar, compound="top", padx=px(2), pady=px(2), bd=0, relief="flat",
                             bg=body.guide_card_color, fg=filled if selected else theme.text,
                             highlightthickness=px(1), highlightcolor=theme.text,
                             highlightbackground=filled if selected else track)
            button.bind("<Return>", select_with_keyboard)
            button.bind("<KP_Enter>", select_with_keyboard)
            button.bind("<space>", select_with_keyboard)
            label = self._phase_caption(phase, language)
            if tips := getattr(window.app, "term_tips", None):
                button.detail_at_point = lambda _x, _y, key=phase["id"], label=label, rating=rating: (
                    key, (label, rating))
                tips.register(button)
            if selected:
                self._phase_graph_focus = button
                active = assessment, scores, rating, f"{index} / {len(phases)} · {label}"

        assessment, scores, rating, caption = active
        body = self._tile(page)
        self._row(body, caption, lead="Phase", points=10)
        self._row(body, rating, lead="Overall" if english else "Gesamt", points=11)
        meters = tk.Frame(body, bg=body.guide_card_color)
        meters.pack(fill="x", pady=(px(2), px(4)))
        meters.columnconfigure(1, weight=1)
        for index, ((_, german, english_label), score) in enumerate(zip(PHASE_RATINGS, scores)):
            label = tk.Label(meters, text=english_label if english else german, anchor="w", padx=0,
                             bg=body.guide_card_color, fg=theme.text, font=window.ui_font(10))
            label.grid(row=index, column=0, sticky="w", padx=(0, px(6)))
            meter = tk.Frame(meters, bg=track, height=px(5))
            meter.grid(row=index, column=1, sticky="ew")
            if score is not None:
                tk.Frame(meter, bg=filled).place(relwidth=score / 5, relheight=1)
            tk.Label(meters, text=f"{score}/5" if score is not None else "–", padx=0, fg=theme.text,
                     bg=body.guide_card_color, font=window.ui_font(10)).grid(row=index, column=2, padx=(px(6), 0))

        self._build_traits(build, next(phase for phase in phases if phase["id"] == stage_id), language, body, page)

    def _build_traits(self, build, phase, language, tile, page):
        """The tags of the build and the phase, in the open tile or one of their own, then the phase's strengths and
        weaknesses."""
        english = language == "en"
        assessment = phase.get("assessment")
        if not isinstance(assessment, dict):
            assessment = {}
        body = tile
        for values, labels in ((build.get("buildTags"), ("Merkmale des Builds", "Build tags")),
                               (assessment.get("tags"), ("Merkmale dieser Phase", "Phase tags"))):
            if tags := _profile_strings(values):
                body = body or self._tile(page)
                tags = [PHASE_TAGS.get(tag, (tag, tag))[language != "de"] for tag in tags]
                self._row(body, labels[english], tone="muted", points=10)
                self._tag_chips(body, tags)
        for key, labels in (("strengths", ("Stärken", "Strengths")), ("weaknesses", ("Schwächen", "Weaknesses"))):
            if lines := _localized_strings(assessment.get(key), language):
                tile = self._tile(page)
                self._row(tile, labels[english], tone="gold", points=10)
                for line in lines:
                    self._row(tile, line)

    def _tag_chips(self, body, tags):
        """Traits as quiet chips in a row that wraps, as on the page to choose a build on."""
        window = self.overlay
        flow = FlowRow(body, bg=getattr(body, "guide_card_color", body.cget("bg")), gap=window.layout.px(5))
        flow.pack(fill="x", padx=window.layout.px(4), pady=(0, window.layout.px(5)))
        parts = PageParts(window, flow, window.app.language)
        flow.chips = [parts.chip(flow, tag) for tag in tags]
        return flow

    def searchable_build_sections(self, language):
        builds = tuple(self.available_builds())
        cached = getattr(self, "_build_search_index", None)
        if cached and cached[0] == language and len(builds) == len(cached[1]) and all(
                current is previous for current, previous in zip(builds, cached[1])):
            return cached[2]
        entries = []
        for build in builds:
            for raw_stage in build["stages"]:
                stage = stage_view(raw_stage, language, keep_references=True)
                context = ("build", build["id"], stage["id"])
                upgrades = _stage_upgrades(build, stage)
                tasks = self._build_tasks(context, stage, upgrades, language)
                tiles = self._build_tiles_for_stage(build, context, stage, upgrades, tasks, language, search_terms=True)
                for topic, (title, _, _, terms, _) in tiles.items():
                    phase = self._phase_caption(raw_stage, language)
                    subtitle = " · ".join(filter(None, (build["name"], phase)))
                    entries.append(make("build-section", title, (build["id"], stage["id"], topic),
                                        details=(subtitle, build["name"], phase or ""),
                                        aliases=(plain_guide_text(term) for term in terms)))
        self._build_search_index = language, builds, entries
        return entries

    def _build_tiles_for_stage(self, build, context, stage, upgrades, tasks, language, *, search_terms=False):
        english = language == "en"
        tiles = {}

        def add(key, title, icon, render, terms, *, artwork=""):
            tiles[key] = (title, icon, render, terms, artwork or BUILD_TILE_ART.get(key, ""))

        if tasks["next"]:
            title = "Tasks" if english else "Aufgaben"
            add("next", title, "checklist", partial(self._build_task_rows, tasks["next"]),
                [line for line, _ in tasks["next"]])

        loadout = stage_loadout(stage, language)
        assigned_gems = tuple(gem for group in loadout.gems for gem in (group.skill, *group.sockets))
        equipped = {(gem.kind, gem.id or gem.name.casefold()) for gem in assigned_gems}
        references = {}
        for ref in stage.get("gemReferences") or ():
            if not isinstance(ref, dict):
                continue
            kind = "support" if ref.get("kind") == "support" else "skill"
            gem = resolve_asset(kind, ref, language)
            if gem is None:
                continue
            key = gem.kind, gem.id or gem.name.casefold()
            if gem.note or key not in equipped:
                references.setdefault((*key, gem.note), gem)
        references = tuple(references.values())
        blocks = [block for block in stage.get("guideBlocks", ()) if isinstance(block, dict) and block.get("text")]
        block_texts = {block["text"] for block in blocks}

        def topic_blocks(topic):
            return [block for block in blocks if block.get("topic") == topic]

        def block_terms(topic):
            return [text for block in topic_blocks(topic) for text in (block.get("title", ""), block["text"]) if text]

        playstyle = [line for line in stage["playstyle"] if line != stage["next"]]
        if note := stage.get("reference_next"):
            playstyle.append(note)
        playstyle = [line for line in playstyle if plain_guide_text(line) not in block_texts]
        skill_icon = ""
        if playstyle or topic_blocks("playstyle"):
            title = "How to play" if english else "Spielweise"
            skill_icon = next((group.skill.icon for group in loadout.gems if group.skill.icon), "")
            add("playstyle", title, "build", partial(self._build_topic, topic_blocks("playstyle"), playstyle),
                [*playstyle, *block_terms("playstyle")], artwork=skill_icon)

        def asset_names(asset):
            record = asset.record or {}
            return (asset.name, record.get("name", ""), record.get("de", ""), asset.note)

        loadout_terms = {
            "skills": [text for gem in (*assigned_gems, *references) for text in asset_names(gem)],
            "craft": [text for item in loadout.items for text in (
                slot_label(item.slot, language), *(asset_names(item.item) if item.item else ()),
                item.goal, item.base, item.mod)],
            "passives": [text for path in loadout.passives for node in path.nodes for text in asset_names(node)],
        } if search_terms else {}
        sections = (
            ("skills", ("Fertigkeiten & Supports", "Skills & Supports", "Skills & supports"), "gem", loadout.gems),
            ("craft", ("Ausrüstung & Crafting", "Gear & Crafting", "Gear & crafting"), "inventory", loadout.items),
            ("passives", ("Passivbaum & Aszendenz", "Passives & Ascendancy", "Passives & ascendancy"), "passive",
             loadout.passives),
        )
        for key, labels, icon, structured in sections:
            lines = [line for line in dict.fromkeys(stage.get(key, [])) if plain_guide_text(line) not in block_texts]
            tree_url = loadout.tree_url if key == "passives" else ""
            if key == "craft":
                lines = [line for line in lines if line != stage["next"]]
            gem_references = references if key == "skills" else ()
            if lines or structured or tree_url or gem_references or topic_blocks(key) or (key == "craft" and upgrades):
                render = partial(self._build_loadout_body, context, key, structured, tree_url, stage.get("passiveSetup"),
                                 lines, upgrades, tasks["craft"], language, gem_references=gem_references,
                                 blocks=topic_blocks(key), stage=stage)
                terms = [*labels, *lines, *loadout_terms.get(key, ()), *block_terms(key)]
                if key == "craft":
                    terms.extend(line for line, _ in tasks["craft"])
                add(key, display_label(labels, language), icon, render, terms)
            if key == "skills" and (rotation := self._rotation_steps(stage, block_texts, language)):
                title = display_label(("Fertigkeitsrotation", "Skillrotation", "Skill rotation"), language)
                # The rotation's own skill picture, not the main skill's that "Spielweise" already shows (Fabi,
                # 18.12.2026: twice the same picture side by side); else another skill of the phase.
                idents = dict.fromkeys(ident for steps in stage.get("rotations", {}).values() for step in steps
                                       for ident in step.get("skills", ()))
                pictures = [art.icon for ident in idents if ident
                            and (art := resolve_asset("skill", {"id": ident}, language)) and art.icon]
                pictures += [group.skill.icon for group in loadout.gems if group.skill.icon]
                artwork = next((icon for icon in pictures if icon != skill_icon), "")
                add("rotation", title, "gem", partial(self._build_rotation, rotation, context),
                    [title, *(text for _, heading, steps in rotation
                              for text in (heading, *(f"{step.name} {step.text}".strip() for step in steps)))],
                    artwork=artwork)

        if tasks["quests"]:
            add("quests", PHASE_TOPICS["quests"][english], "quest",
                partial(self._build_task_rows, tasks["quests"]), [line for line, _ in tasks["quests"]])
        if stage["why"]:
            add("why", PHASE_TOPICS["why"][english], "detailed", partial(self._build_lines, stage["why"]), stage["why"])
        # Without a single rating there is no strength to show (Fabi, 22.12.2026, L289): then only the build's and the
        # phase's tags and notes, under their own title, and no tile at all where those are missing too.
        if any(score is not None for each in build["stages"] for score in phase_scores(each)):
            title = "Build strength by phase" if english else "Build-Stärke je Phase"
            add("phase-profile", title, "detailed", partial(self._build_phase_profile, build, stage["id"], language),
                [title, "Phasengraph", "Phase ratings", *(row[2 if english else 1] for row in PHASE_RATINGS)])
        elif _profile_strings(build.get("buildTags")) or _phase_traits(stage, language):
            title = display_label(BUILD_TRAITS, language)
            add("phase-profile", title, "detailed", partial(self._build_traits, build, stage, language, None), [title])
        if build.get("glossary"):
            title = ui_text("Begriffe erklären", language)
            add("glossary", title, "learn", partial(self._build_glossary, build["glossary"]),
                [text for pair in build["glossary"].items() for text in pair])
        sources = self.data.get("sources", {})
        cited = tuple(dict.fromkeys(code for code in (*stage.get("sources", ()), *build.get("sources", ()))
                                    if code in sources))
        if cited and (build.get("website_guide") or stage.get("assessment")):
            add("sources", "Sources" if english else "Quellen", "external",
                partial(self._render_source_links, sources=cited), [sources[code]["label"] for code in cited])
        return tiles

    @staticmethod
    def _short_label(key, title, language):
        """The short name below a topic's picture, "" for none."""
        key = "traits" if key == "phase-profile" and title == display_label(BUILD_TRAITS, language) else key
        return display_label(BUILD_TILE_SHORT_LABELS.get(key, ("", "", "")), language)

    def _beginner_tiles(self, parent, tiles, language):
        self.overlay.beginner_topics(parent, [
            (self._short_label(key, title, language) or title, artwork,
             icon, partial(self._open_build_page, key))
            for key, (title, icon, _, _, artwork) in tiles.items()])

    def _render_build_tiles(self, parent, tiles, planner_url, *, back=None):
        """The build's topics as round pictures. back, the way back from a topic page, puts them on that page: Back
        first, then the main topics with the open one marked, the others where the row has room."""
        window = self.overlay
        matches = [(key, title, icon, artwork, partial(self._open_build_page, key))
                   for key, (title, icon, _, _, artwork) in tiles.items()]
        if planner_url:
            title = "Open in web planner" if window.app.language == "en" else "Im Web-Planer öffnen"
            matches.append(("web", title, "external", BUILD_TILE_ART["web"], partial(self.open_planner_website, planner_url)))
        if not matches:
            return

        px = window.layout.px
        # Design C: the build's topics are round goal icons in one row.
        topics = window.guide_goal_row(parent)
        tinted = window.app.card_accents in {"cards", "both"}
        if back is not None:
            shown = [row for row in matches if row[0] in MAIN_TOPICS or row[0] == self.build_topic]
            matches = shown + [row for row in matches if row not in shown]
            topics.goal_keep = 1 + len(shown)
            window.guide_goal_button(topics, "Back" if window.app.language == "en" else "Zurück", "back",
                                     window.theme.text, back, ground=window.theme.field_color)
        for key, title, icon, artwork, action in matches:
            short_label = self._short_label(key, title, window.app.language)
            color = BUILD_TOPIC_ACCENTS.get(icon, window.theme.accent) if tinted else window.theme.accent
            window.guide_goal_button(topics, title, icon, color, action, short_label=short_label, artwork=artwork,
                                     selected=back is not None and key == self.build_topic)
        if back is not None:
            self.topic_tiles = tuple(topics.winfo_children())

    def _build_rows(self, lines, body):
        for line in lines:
            self._row(body, line)

    def _build_lines(self, lines, body):
        """Guide lines without a section title: together in one tile."""
        if lines:
            self._build_rows(lines, self._tile(body))

    def _build_topic(self, blocks, lines, body):
        """How to play: the guide's lines without a title open in a card of their own, its titled sections folded
        below, rounded like the gem setup's (Fabi, 19.12.2026)."""
        if lines:
            title = "Overview" if self.overlay.app.language == "en" else "Überblick"
            fold_card(self.overlay, body, title, partial(self._build_rows, lines), opened=True)
        self._build_blocks(body, blocks, folded=True)

    def _build_blocks(self, body, blocks, *, folded=False):
        """The guide's titled sections; prioritised lists first, long lists folded. folded puts each titled one in a
        rounded card that opens on its title, as below the gear."""
        for block in sorted(blocks, key=lambda block: not block.get("ordered")):
            rows = [line.strip() for line in block["text"].splitlines() if line.strip()]
            if block.get("ordered") and len(rows) > 1:
                rows = [f"{number}. {row}" for number, row in enumerate(rows, 1)]
            title = block.get("title", "")
            if folded and title:
                fold_card(self.overlay, body, title, partial(self._build_rows, rows),
                          count=str(len(rows)) if len(rows) > GUIDE_FOLD_LINES else "")
                continue
            tile = self._tile(body)
            if title and len(rows) > GUIDE_FOLD_LINES:
                self._fold(tile, f"{title} · {len(rows)}", partial(self._build_rows, rows))
                continue
            if title:
                self._row(tile, title, tone="gold")
            self._build_rows(rows, tile)

    def _fold(self, body, label, populate):
        card = getattr(body, "guide_card_color", body.cget("bg"))

        def fill(parent):
            parent.guide_card_color = card
            populate(parent)

        disclosure(self.overlay, body, ui_text(label, self.overlay.app.language), fill)

    @staticmethod
    def _gem_asset(ident, language):
        return next((asset for kind in ("skill", "support")
                     if (asset := resolve_asset(kind, {"id": ident}, language)) and asset.record), None)

    def _gem_name(self, ident, language):
        asset = self._gem_asset(ident, language)
        return asset.name if asset else ident

    def _rotation_steps(self, stage, block_texts, language):
        """[(key, title, [Step, ...])] for clear and boss and the weapon-set roles the guide text lacks."""
        sections = []
        for situation, rows in stage.get("rotations", {}).items():
            steps = [Step(str(number), " + ".join(self._gem_name(ident, language) for ident in row.get("skills", ())),
                          localized_text(row, "note", language) or "",
                          tuple(filter(None, (self._gem_asset(ident, language) for ident in row.get("skills", ())))))
                     for number, row in enumerate(rows, 1)]
            if steps:
                title = display_label(ROTATION_TITLES.get(situation, (situation,) * 3), language)
                sections.append((situation, title, steps))
        covered = {_first_sentence(text) for text in block_texts}
        advice = stage.get("setAdvice", {})
        sets = [Step(weapon_set, f"Set {weapon_set}", text) for weapon_set in ("I", "II")
                if (text := localized_text(advice, weapon_set, language)) and _first_sentence(text) not in covered]
        if sets:
            sections.append(("sets", display_label(("Waffensets", "Weapon Sets", "Weapon sets"), language), sets))
        return sections

    def _build_rotation(self, sections, context, body):
        Rotation(self.overlay, body, sections, self._row, context, self.gear_selection)

    def _build_key_gems(self, body, stage, language):
        idents = stage.get("keyGems", ())
        label = display_label(("Schlüssel-Gems", "Key Gems", "Key gems"), language)
        gems = [self._gem_asset(ident, language) or Asset(ident, ident, "skill") for ident in idents]
        if gems and key_gems(self.overlay, body, label, gems) is None:
            self._row(self._tile(body), " · ".join(self._gem_name(ident, language) for ident in idents), points=10,
                      lead=label)

    def _build_stat_priorities(self, body, stage, language):
        priorities = stage.get("statPriorities", {})
        if not priorities:
            return
        purposes = stage.get("gearPriority", {})
        order = (*SLOTS, "lifeFlask", "manaFlask")
        rows = []
        for slot in sorted(priorities, key=lambda slot: order.index(slot) if slot in order else len(order)):
            texts = [text for row in priorities[slot] if (text := localized_text(row, "text", language))]
            label = slot_label(slot, language)
            if purposes.get(slot) == "upgrade":
                label += " · " + display_label(("Aufwertung", "Upgrade", "Upgrade"), language)
            if texts:
                rows.append((label, " · ".join(f"{number}. {text}" for number, text in enumerate(texts, 1))))
        title = display_label(("Stat-Prioritäten je Platz", "Stat-Prioritäten je Slot", "Stat priorities per slot"),
                              language)

        def populate(parent):
            for label, text in rows:
                self._row(parent, text, points=10, lead=label)

        if rows:
            self._fold(self._tile(body), f"{title} · {len(rows)}", populate)

    def _build_setup_notes(self, body, stage, prefix, block_texts, language, *, folded=False):
        notes = [(key.removeprefix(prefix), text) for key, text in stage.get("setupNotes", {}).items()
                 if key.startswith(prefix) and text not in block_texts]
        if not notes:
            return
        title = display_label(("Hinweise zum Setup", "Hinweise zum Setup", "Setup notes"), language)

        def populate(parent):
            for ident, text in notes:
                lead = self._gem_name(ident, language) if prefix == "gem:" else slot_label(ident, language)
                self._row(parent, text, lead=lead)

        if folded:
            # Folded in a round card like the guide's sections above it (Fabi, 18.12.2026).
            fold_card(self.overlay, body, title, populate,
                      count=str(len(notes)) if len(notes) > GUIDE_FOLD_LINES else "")
            return
        tile = self._tile(body)
        self._row(tile, title, tone="gold")
        populate(tile)

    def _build_task_rows(self, rows, body):
        tile = self._tile(body) if rows else body
        for line, task in rows:
            self._row(tile, line, marker=True, task=task)

    def _build_glossary(self, glossary, body):
        for term, meaning in glossary.items():
            tile = self._tile(body)
            self._row(tile, term, tone="gold")
            self._row(tile, meaning)

    def _build_passive_body(self, structured, tree_url, passive_setup, body, context=None):
        """The passive tree with its version switch: 0.5, or the 1.0 preview where app/preview holds it."""
        window = self.overlay
        language = window.app.language
        px = window.layout.px
        body = self._tile(body)
        bg = body.cget("bg")
        holder = tk.Frame(body, bg=bg)
        holder.guide_card_color = getattr(body, "guide_card_color", bg)
        holder.pack(fill="x")

        def render():
            for child in holder.winfo_children():
                child.destroy()
            blueprint = None
            if context and window.allows("experimental"):
                _, build_id, stage_id = context

                def blueprint(scope, node):
                    window.app.open_build_in_blueprint(build_id, stage_id, "passives", target=node, tree_scope=scope)
            view = (render_passive_tree(window, holder, structured, passive_setup, blueprint=blueprint)
                    if structured else None)
            render_passive_list(window, holder, structured, view, passive_setup)
            if tree_url and not view:
                render_tree_link(window, holder, tree_url)

        render()

    def _build_loadout_body(self, context, key, structured, tree_url, passive_setup, lines, upgrades, upgrade_tasks,
                            language, body, *, gem_references=(), blocks=(), stage=None):
        window = self.overlay
        stage = stage or {}
        if key == "skills":
            self._build_key_gems(body, stage, language)
            # Fabi's choice C (L47, 18.12.2026): the chosen skill of the socket strip stays per build and phase.
            chosen = ("skills", *context)
            render_gems(window, body, structured, selected=self.gear_selection.get(chosen, ""),
                        on_select=partial(self.gear_selection.__setitem__, chosen))
            render_gem_references(window, body, gem_references)
        elif key == "craft":
            def select(slot):
                self.gear_selection[context] = slot

            # Fabi, 18.12.2026 (Doku/Entwurf-Gear-Crafting): what is new in the phase, the next upgrade with its way
            # into the workbench, the gear as tiles with each slot's stat priorities instead of their own list.
            build = next((row for row in self.available_builds() if row["id"] == context[1]), None)
            gear = build is not None and render_gear(
                window, body, build, stage, structured, language, self.gear_selection.get(context, ""), select,
                state=self.gear_selection) is not None
            if not gear:
                tile = self._tile(body)
                if render_items(window, tile, structured, self.gear_selection.get(context, ""), select) is None \
                        and tile is not body:
                    tile.destroy()
        else:
            self._build_passive_body(structured, tree_url, passive_setup, body, context)
        # Below the socket strip and the reworked gear the guide's sections stay folded in round cards (Fabi,
        # 18.12.2026, draft C of L47 and the gear's).
        folded = key == "skills" or key == "craft" and bool(gear)
        self._build_blocks(body, blocks, folded=folded)
        if key == "craft" and not gear:
            self._build_stat_priorities(body, stage, language)
        if prefix := {"skills": "gem:", "craft": "item:"}.get(key):
            self._build_setup_notes(body, stage, prefix, {block["text"] for block in stage.get("guideBlocks", ())
                                                          if isinstance(block, dict) and block.get("text")}, language,
                                    folded=folded)
        self._build_lines(lines, body)
        if key == "craft":
            for upgrade, (line, task) in zip(upgrades, upgrade_tasks):
                title = upgrade["title"].get(language, upgrade["title"]["de"])
                tile = self._tile(body)
                self._row(tile, title, tone="gold", points=10)
                self._row(tile, line, task=task)

    def _pick_stage(self, stage_id):
        self.stage_id = stage_id
        self.build_phases_expanded = False
        self.overlay.refresh_guide()
