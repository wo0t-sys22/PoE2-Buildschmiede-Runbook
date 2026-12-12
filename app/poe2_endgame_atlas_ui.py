"""Compact Tk guide for the bundled Endgame & Atlas data."""

from __future__ import annotations

import json
import time
import tkinter as tk
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tkinter import ttk
from urllib.parse import quote, urlencode
import webbrowser
from poe2_build_art import build_icon
from poe2_overlay_controls import FlowRow, RoundedSurface, ScrollArrows, detail_action, detail_variant, patch_badge
from poe2_overlay_theme_art import mix_color
from poe2_hud_icons import hud_icon
from poe2_language import area_label, display_label, ui_text
from poe2_lexicon import league_guides
from poe2_lexicon_ui import LEAGUE_VISUALS, league_visual
from poe2_overlay_lookup import FARM_GOAL_LEAGUES
from poe2_r18_features import PALETTE, TERM_CATALOG, TIERS, hud_check_id, term_aliases, term_key, term_matches
from poe2_regex import LIMIT, query_length
from poe2_ritual_setup_ui import RitualSetupView


ATLAS_TABS = {
    "progression": (("Atlas-Fortschritt", "Atlas-Fortschritt", "Atlas Progression"), "atlas_progression"),
    "quests": (("Atlas-Quests", "Atlas-Quests", "Atlas quests"), "atlas_quests"),
    "tablets": (("Tafeln", "Tablets", "Tablets"), "atlas_tablets"),
    "device": (("Kartenapparat", "Map Device", "Map Device"), "endgame"),
}
ATLAS_SHORT_TABS = {"progression": ("Fortschritt", "Fortschritt", "Progression"),
                    "quests": ("Quests", "Quests", "Quests"),
                    "device": ("Apparat", "Device", "Device")}
# The tier path names where each Waystone stage leads.
STAGE_GOALS = {
    "early": ("Festung der Wegbereiter", "Precursor Fortress", "Precursor Fortress"),
    "mid": ("Brennender Monolith", "Burning Monolith", "Burning Monolith"),
    "late": ("Turm des Ursprungs", "Origin Tower", "Origin Tower"),
}
PROGRESSION_QUEST_ANCHORS = ("atlas-precursors.start", "atlas-precursors.western", "atlas-precursors.patriarch")
# Checkpoint targets as a short value and what it refers to; the full sentence stays the fallback.
METRIC_SUMMARIES = {
    "75% each before tougher rolls": ("75 %", ("je Element, vor härteren Mods", "je Element, vor härteren Mods",
                                               "each, before tougher mods")),
    "75% each; spare resists for map penalties": ("75 %", ("je Element, mit Reserve für Kartenabzüge",
                                                           "je Element, mit Reserve für Map-Abzüge",
                                                           "each, with spare for map penalties")),
    "75% each; audit penetration and −max res": ("75 %", ("je Element, Durchdringung und −Maximum einrechnen",
                                                          "je Element, Penetration und −Max Res einrechnen",
                                                          "each, count penetration and −max res")),
    "Aim for 0% or better as a gearing target.": ("≥ 0 %", ("als Ausrüstungsziel", "als Gearing-Ziel",
                                                            "as a gearing target")),
    "Aim for +30% or better as a gearing target.": ("≥ +30 %", ("als Ausrüstungsziel", "als Gearing-Ziel",
                                                                "as a gearing target")),
    "Aim for +50% while gearing and work towards 75%.": ("+50 % → 75 %", ("beim Ausrüsten, dann ausbauen",
                                                                          "beim Gear-Ausbau, dann ausbauen",
                                                                          "while gearing, then build up")),
}
LOOT_FILTER_CAPTION = ("Stufe für diese Karten", "Stufe für diese Maps", "tier for these maps")
PROGRESSION_TOPICS = (
    ("entry", "Einstieg", "Getting started", "success"),
    ("advanced", "Für Fortgeschrittene", "For experienced players", "advanced"),
)
PROGRESSION_ANCHORS = {"early": "atlas-plan-early", "mid": "atlas-plan-mid", "late": "atlas-plan-end"}
WAYSTONE_ART = "topics/waystones.webp"
TABLET_ART = "atlas/tablet-generic.webp"
ATLAS_TAB_ART = {"progression": WAYSTONE_ART, "tablets": TABLET_ART}
# White, yellow and red Waystone tiers from the Website Atlas guide.
TIER_COLORS = {"early": "#ebecef", "mid": "#ecd474", "late": "#f39a96"}
TABLET_ART_ROOT = "market/modules/site/images/topics"
QUEST_GROUPS = (
    ("main", "Hauptquest", "Main quest"),
    ("master", "Meister", "Masters"),
    ("mechanic", "Liga-Mechaniken", "League mechanics"),
)
TABLET_TONE = "#c5b49b"
QUEST_ART = {
    "abyss": "atlas/abyss.webp",
    "breach": "topics/breach.webp",
    "delirium": "atlas/delirium.webp",
    "expedition": "atlas/expedition.webp",
    "ritual": "topics/ritual.webp",
    "atziri": "atlas/atziris-temple.webp",
}
MASTER_QUEST_ICONS = {
    "atlas-doryani": ("#e5877f", "atlas_master_science"),
    "atlas-hilda": ("#8bb8ef", "atlas_master_hunt"),
    "atlas-jado": ("#e5c779", "atlas_master_spycraft"),
}
DETAIL_LINE_LIMIT = 5
# A rebuilt page stays covered until Tk has arranged it, at the latest after this time.
# Freshly created native buttons show the system face colour until Tk draws them.
ATLAS_COVER_LIMIT_MS = 600
ATLAS_COVER_POLL_MS = 20
ATLAS_GLOSSARY_REFS = {
    term_key(name): ident
    for ident, names in (
        ("website.abyssal-depths-troves", ("Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen")),
        ("equipment.precursor_tablet", ("Tablet", "Tablets")),
        ("website.irradiated", ("Irradiated Tablet", "Irradiated Tablets", "Bestrahlte Tafel", "Bestrahlte Tafeln")),
        ("website.ritual", ("Ritual-Altar", "Ritual-Altäre", "Ritual-Altären", "Ritualaltar", "Ritualaltäre",
                            "Ritualaltären", "Ritual Altar", "Ritual Altars", "Ritual-Atlas", "Ritual Atlas",
                            "Ritual-Atlaspunkte", "Ritual Atlas points", "Ritual-Atlasfertigkeit",
                            "Ritual Atlas passive", "Rituals", "Rituale", "Ritualen")),
        ("website.arbiter-of-ash-lineage", ("Arbiter of Ash", "Richter der Asche")),
        ("website.arbiter-of-divinity-lineage", ("Arbiter of Divinity", "Richter der Göttlichkeit")),
        ("website.the-burning-monolith", ("Brennender Monolith", "Brennenden Monolithen")),
        ("boss.immured-fury", ("Immured Fury", "Fleischgewordener Zorn", "Fleischgewordenen Zorn")),
    )
    for name in names
}
RITUAL_STRATEGY_REFS = {
    **ATLAS_GLOSSARY_REFS,
    **{term_key(name): ident for ident, names in (
        ("atlas.ritual-reroll", ("Neuwurf", "Neuwürfe", "Neuwürfen", "zusätzliche Neuwürfe", "zusätzlichen Neuwürfen",
                                "günstigere Neuwürfe", "günstigeren Neuwürfen", "Neuwurfkosten", "neu würfeln",
                                "Reroll", "Rerolls", "extra rerolls", "extra-reroll", "Extra-Rerolls", "additional rerolls",
                                "cheaper rerolls", "günstigeren Rerolls", "reduced reroll cost", "reroll cost",
                                "Reroll-Kosten", "rerolling")),
        ("atlas.ritual-deferral", ("Aufbewahren", "aufbewahrst", "aufbewahrt", "günstigeres Aufbewahren", "Aufbewahrungskosten",
                                  "Defer", "Deferral", "Deferring", "cheaper deferral", "cheaper deferrals",
                                  "deferrals", "cheaper deferring", "cheaper defer", "defer cost", "günstigerem Aufbewahren",
                                  "günstigerem Defer", "Bewahre es auf")),
        ("atlas.ritual-omen", ("Omen", "Omens")),
        ("atlas.rite-of-the-nameless", ("Ritus", "Rite", "Ritus-Vorschau", "Rite preview")),
    ) for name in names},
}
# Endgame's names also cover quest objects that have no published article of their own.
ATLAS_TERM_ROLES = {
    term_key(name): role
    for role, names in (
        ("success", ("Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen")),
        ("blue", ("Ziggurat Refuge", "Zikkurat-Zuflucht", "Map Device", "Kartenapparat",
                  "Precursor Tower", "Wegbereiter-Turm", "Precursor Fortress", "Wegbereiter-Festung",
                  "Ancient Gateway", "Uralte Pforte", "Origin Tower", "Turm des Ursprungs",
                  "Patriarch Halls", "Hallen des Patriarchen", "Matriarch Halls", "Hallen der Matriarchin",
                  "Corrupted Nexus", "Verderbter Nexus", "Verderbten Nexus",
                  "Ancient Curiosity", "Uralte Kuriosität", "Genesis Tree", "Genesisbaum",
                  "Monastery of the Keepers", "Kloster der Hüter", "Doryani", "Doryanis", "Doryani's",
                  "Ailith", "Jado")),
        ("gold", ("Arbiter of Ash", "Richter der Asche", "Arbiter of Divinity", "Richter der Göttlichkeit",
                  "Immured Fury",
                  "Fleischgewordener Zorn", "Fleischgewordenen Zorn")),
        ("quest", ("Origin Spark", "Funke des Ursprungs", "Funken des Ursprungs",
                   "Origin Cradle", "Wiege des Ursprungs", "Origin Core", "Kern des Ursprungs",
                   "Wombgift", "Fruchtkeim")),
    )
    for name in names
}
ATLAS_LEAGUE_NAMES = {
    "ritual": ("Ritual", "Rituals", "Rituale", "Ritualen", "Ritualgaben",
               "Ritualaltar", "Ritualaltäre", "Ritualaltären", "Ritualtribut",
               "Ritual Tablet", "Ritual Tablets", "Ritual Precursor Tablet", "Ritual-Tafel", "Ritual-Tafeln",
               "Ritualtafel", "Ritualtafeln", "Ritual-Altar", "Ritual-Altäre", "Ritual-Altären",
               "Ritual Altar", "Ritual Altars", "Ritual Atlas", "Ritual-Atlas", "Ritual-Atlaspunkte",
               "Ritual Atlas points", "Ritual Atlas passive", "Ritual-Atlasfertigkeit"),
    "abyss": ("Abyss", "Abysses", "Abgrund", "Abgründe", "Abgründen",
              "Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen", "Abyss Tablet", "Abyss Tablets",
              "Abgrund-Tafel", "Abgrund-Tafeln", "Abgrundtafel", "Abgrundtafeln"),
    "breach": ("Breach", "Breaches", "Riss", "Risse", "Rissen", "Risses"),
    "delirium": ("Delirium", "Delirious", "Deliriumspiegel", "Deliriumspiegels",
                 "deliriöse", "deliriösen"),
    "expedition": ("Expedition", "Expeditionen", "Expeditions"),
    "azmeri-spirit": ("Azmeri Spirit", "Azmeri Spirits", "Azmeri-Geist", "Azmeri-Geister"),
    "atziri": ("Atziri's Temple", "Temple of Atziri", "Atziris Tempel", "Tempel von Atziri"),
}
ATLAS_LEAGUE_ROLES = {term_key(name): f"league-{slug}"
                      for slug, names in ATLAS_LEAGUE_NAMES.items() for name in names}
ATLAS_LEAGUE_COLORS = {f"league-{slug}": LEAGUE_VISUALS[slug][0] for slug in ATLAS_LEAGUE_NAMES}


def league_role(entry):
    """League color role of a league article, so a longer name of it ("Abyss Pits") keeps the league color."""
    slug = league_guides().get(entry.get("id"), {}).get("slug")
    return f"league-{slug}" if slug in ATLAS_LEAGUE_NAMES else None


@lru_cache(maxsize=3)
def atlas_term_roles(language):
    return {**{name: TERM_CATALOG[ident]["role"] for name, ident in term_aliases(language).items()},
            **ATLAS_TERM_ROLES}


QUEST_STEP_TITLES = {
    "atlas-precursors.start": ("Doryanis erster Wegstein", "Doryanis erster Waystone", "Doryani’s first Waystone"),
    "atlas-precursors.tower": ("Der erste Wegbereiter-Turm", "Der erste Precursor Tower", "The first Precursor Tower"),
    "atlas-precursors.western": ("Westliche Rätselkammer", "Western Enigma Chamber", "Western Enigma Chamber"),
    "atlas-precursors.eastern": ("Östliche Rätselkammer", "Eastern Enigma Chamber", "Eastern Enigma Chamber"),
    "atlas-precursors.ash": ("Richter der Asche", "Arbiter of Ash", "Arbiter of Ash"),
    "atlas-precursors.patriarch": ("Hallen des Patriarchen", "Patriarch Halls", "Patriarch Halls"),
    "atlas-precursors.matriarch": ("Hallen der Matriarchin", "Matriarch Halls", "Matriarch Halls"),
    "atlas-precursors.divinity": ("Richter der Göttlichkeit", "Arbiter of Divinity", "Arbiter of Divinity"),
    "atlas-doryani.nexus": ("Erster Verderbter Nexus", "Erster Corrupted Nexus", "First Corrupted Nexus"),
    "atlas-doryani.next": ("Zwei weitere Nexusgebiete", "Zwei weitere Nexusgebiete", "Two more Nexus areas"),
    "atlas-doryani.fury": ("Fleischgewordener Zorn", "Immured Fury", "Immured Fury"),
    "atlas-hilda.camp": ("Hildas Lagerplatz", "Hilda’s Campsite", "Hilda’s Campsite"),
    "atlas-hilda.hunt": ("Vier Große Bestien", "Vier Great Beasts", "Four Great Beasts"),
    "atlas-jado.vault": ("Versiegeltes Gewölbe", "Sealed Vault", "Sealed Vault"),
    "atlas-jado.others": ("Übrige Anomalien", "Übrige Anomalien", "Remaining anomalies"),
    "atlas-delirium.madox": ("Madox an der Verwelkten Weide", "Madox an der Withered Willow", "Madox at the Withered Willow"),
    "atlas-delirium.bosses": ("Fünf deliriöse Kartenbosse", "Fünf Delirious Map-Bosse", "Five Delirious map bosses"),
    "atlas-delirium.instill": ("Karaffe des Wahnsinns", "Decanter of Madness", "Decanter of Madness"),
    "atlas-delirium.mirror": ("Großer Spiegel", "Grand Mirror", "Grand Mirror"),
    "atlas-delirium.raven": ("Reflexion des Rabens", "Raven’s Reflection", "Raven’s Reflection"),
    "atlas-ritual.aoife": ("Aoife in Caer Tarth", "Aoife in Caer Tarth", "Aoife in Caer Tarth"),
    "atlas-ritual.king": ("König in den Nebeln", "King in the Mists", "King in the Mists"),
    "atlas-ritual.effigy": ("Ritus der Namenlosen", "Rite of the Nameless", "Rite of the Nameless"),
    "atlas-breach.ailith": ("Ailith und der Genesisbaum", "Ailith und der Genesis Tree", "Ailith and the Genesis Tree"),
    "atlas-breach.stone": ("Ailiths Riss-Stein", "Ailiths Breachstone", "Ailith’s Breachstone"),
    "atlas-breach.cocoon": ("Xesht im Verzerrten Reich", "Xesht im Twisted Domain", "Xesht in the Twisted Domain"),
    "atlas-abyss.well": ("Brunnen der Seelen", "Well of Souls", "Well of Souls"),
    "atlas-abyss.vandroth": ("Vandroth und Tasgul", "Vandroth und Tasgul", "Vandroth and Tasgul"),
    "atlas-abyss.kulemak": ("Kulemaks Einladung", "Kulemak’s Invitation", "Kulemak’s Invitation"),
    "atlas-expedition.kingsmarch": ("Makorus Logbuch", "Makorus Logbook", "Makoru’s Logbook"),
    "atlas-expedition.islands": ("Inselroute bis Olroth", "Inselroute bis Olroth", "Island route to Olroth"),
    "atlas-expedition.meteor": ("Abnormität am Meteoriten", "Aberration am Meteoriten", "Aberration at the meteor"),
    "atlas-temple.lira": ("Vaal-Leuchtfeuer in Lira Vaal", "Vaal Beacons in Lira Vaal", "Vaal Beacons in Lira Vaal"),
    "atlas-temple.architect": ("Königlicher Architekt", "Royal Architect", "Royal Architect"),
    "atlas-temple.atziri": ("Atziris Kammer", "Atziri’s chamber", "Atziri’s chamber"),
}
FARM_STRATEGY_ART = {
    "sustain": (WAYSTONE_ART, "atlas_progression"),
    "xp": (TABLET_ART, "atlas_tablets"),
    "jackpot": ("atlas/tablet-overseer.webp", "atlas_tablets"),
    "ritual-farming": ("topics/ritual.webp", "ritual"),
}
FARM_GOAL_ART = {
    "site-waystones": (WAYSTONE_ART, "atlas_progression"),
    "site-omens": ("topics/ritual.webp", "atlas_quests"),
    "site-depths": ("atlas/abyss.webp", "atlas_quests"),
    "site-breach": ("topics/breach.webp", "atlas_quests"),
    "jackpot": ("atlas/tablet-overseer.webp", "atlas_tablets"),
    "danger": (WAYSTONE_ART, "atlas_progression"),
}
# Map Device goal -> stash search, Tablet type, curated affix and the matching strategy in the Atlas data.
DEVICE_GOALS = (
    ("site-waystones", "irradiated", "waystone-quantity", "sustain"),
    ("site-xp", "irradiated", "experience", "xp"),
    ("site-omens", "ritual", "ritual-omens", "jackpot"),
    ("site-depths", "abyss", None, "jackpot"),
    ("site-breach", "breach", "breach-packs", "jackpot"),
)
# Only facts the Atlas data states: shared map, uses, empty slots and Irradiation.
TABLET_RULES_TITLE = ("So greifen die Tafeln ineinander", "So greifen die Tablets ineinander",
                      "How Tablets work together")
TABLET_RULES = (
    ("Alle eingelegten Tafeln wirken auf dieselbe Karte. Jede bringt ihre eigenen Affixe mit.",
     "Alle eingelegten Tablets wirken auf dieselbe Map. Jedes bringt seine eigenen Affixe mit.",
     "Every placed Tablet affects the same map and brings its own affixes."),
    ("Gleiche Tafeln bündeln eine Mechanik. Eine andere Tafel im freien Platz bringt eine zweite Ertragsquelle.",
     "Gleiche Tablets bündeln eine Mechanik. Ein anderes Tablet im freien Slot bringt eine zweite Ertragsquelle.",
     "Matching Tablets stack one mechanic. A different Tablet in a free slot adds a second source of rewards."),
    ("Eine Quelle für Bestrahlung gibt +1 Monsterstufe. Weitere Bestrahlte Tafeln lohnen sich für ihre Affixe.",
     "Eine Irradiation-Quelle gibt +1 Monster Level. Weitere Irradiated Tablets lohnen sich für ihre Affixe.",
     "One source of Irradiation gives +1 monster level. Extra Irradiated Tablets are worth it for their affixes."),
    ("Jede eingelegte Tafel verbraucht beim Öffnen der Karte normalerweise eine Nutzung.",
     "Jedes eingelegte Tablet verbraucht beim Öffnen der Map normalerweise eine Nutzung.",
     "Each placed Tablet normally spends one use when the map opens."),
    ("Jeder leere Platz trägt zu zufälligen Liga-Begegnungen bei, auch ein gesperrter.",
     "Jeder leere Slot trägt zu zufälligem League-Content bei, auch ein gesperrter.",
     "Each empty slot, including a locked one, adds to random league content."),
)
DEVICE_TEXT = {
    "intro": ("Wähle ein Farmziel und die Zahl der Mods auf deinem Wegstein. Die Plätze zeigen, welche Tafel hineingehört.",
              "Wähle ein Farmziel und die Zahl der Mods auf deinem Waystone. Die Slots zeigen, welches Tablet hineingehört.",
              "Pick a farming goal and the number of modifiers on your Waystone. The slots show which Tablet goes in."),
    "goal": ("Farmziel", "Farmziel", "Farming goal"),
    "mods": ("Mods auf dem Wegstein", "Mods auf dem Waystone", "Waystone modifiers"),
    "city": ("Stadtkarte ab Gebietsstufe 75 · Industrielle Fortschritte",
             "City Map ab Area Level 75 · Industrial Improvements",
             "City map, area level 75+ · Industrial Improvements"),
    "slots": ("Tafelplätze", "Tablet-Slots", "Tablet slots"),
    "locked": ("Gesperrt\nfrei ab {mods} Mods", "Gesperrt\nfrei ab {mods} Mods", "Locked\nopens at {mods} mods"),
    "city_slot": ("Stadtkarte\nIndustrielle Fortschritte", "City Map\nIndustrial Improvements",
                  "City map\nIndustrial Improvements"),
    "city_needs": ("Stadtkarte\nbraucht {count} reguläre Plätze", "City Map\nbraucht {count} reguläre Slots",
                   "City map\nneeds {count} regular slots"),
    "strategy": ("Strategie", "Strategie", "Strategy"),
    "affixes": ("Affixe dieser Tafel", "Affixe dieses Tablets", "This Tablet's affixes"),
}


def atlas_text(data, value, language):
    return data.get("localized_text", {}).get(language, {}).get(value, value)


class EndgamePanel(tk.Frame):
    def __init__(self, parent, path: Path, palette: dict, ui_font: str, title_font: str,
                 make_font=None, on_view_change=None, fit_height=None,
                 get_language=None, on_check=None, term_tips=None, scale_pixels=None, *,
                 embedded_navigation=True, on_tab_select=None,
                 make_card=None, card_fill=None, set_card_colors=None, layout_delay=None,
                 allow_experimental=None):
        super().__init__(parent, bg=palette["bg"], bd=0, highlightthickness=0)
        self.path = path
        self.palette = palette
        self.ui_font = ui_font
        self.title_font = title_font
        self.make_font = make_font or (lambda family, points, weight="normal": (family, points, weight))
        self.make_card = make_card or RoundedSurface
        self.card_fill = card_fill or (lambda color: color)
        self.set_card_colors = set_card_colors or RoundedSurface.set_colors
        self.px = scale_pixels or int
        self.embedded_navigation = embedded_navigation
        self.on_tab_select = on_tab_select or (lambda tab: self._set("tab", tab))
        self.tab_colors = {}
        self.color_headings = True
        self.tint_sections = True
        self.roomy = False
        # The vertical HUD is low: tabs and tier cards there keep their icon and caption beside the label.
        self.flat_tiles = lambda: False
        self.card_border = 0
        self.fit_job = None
        self.layout_delay = layout_delay or (lambda: 0)
        self.layout_pending = 0
        self.cover = None
        self.cover_job = None
        self.cover_deadline = 0
        self.cover_signature = None
        self.cover_stable = 0
        self.scroll_target_job = None
        self.copy_feedback_jobs = {}
        self.on_view_change = on_view_change
        self.fit_height = fit_height
        self.get_language = get_language or (lambda: "hybrid")
        self.allow_experimental = allow_experimental or (lambda: False)
        self.on_check = on_check
        self.term_tips = term_tips
        self.term_colors = {**PALETTE, "blue": palette["info"], "info": palette["info"],
                            "gold": palette["gold"], "success": palette["success"], **ATLAS_LEAGUE_COLORS}
        self.term_underlines_enabled = bool(term_tips and term_tips.enabled)
        self.reader_decoration_job = None
        self.term_strokes = []
        self.detail_gutters = []
        self.checklist = None
        self.rendered_language = None
        self.rendered_tab = None
        self.mode = "veteran"
        self.detail_overrides = {}
        self.variant_heading_width = 0
        self.variant_content_width = None
        self.variant_resize_job = None
        self.tab = "progression"
        self.encounter = None
        self.stage_index = 0
        self.progression_topic = "entry"
        self.progression_quest_open = True
        self.progression_quest_card = None
        self.guide_sections = {}
        self.guide_section_index = ""
        self.quest_index = 0
        self.quest_chooser = True
        self.quest_step = ""
        self.quest_jump = False
        self.quest_from_menu = False
        self.quest_category_state = {}
        self.quest_steps = {}
        self.quest_choices = []
        self.quest_detail_index = ""
        self.tab_buttons = []
        self.tab_layout = None
        self.tab_text_widths = {}
        self.progression_cards = []
        self.quest_categories = {}
        self.card_grids = []
        self.detail_backgrounds = {}
        # Detail blocks without a painted line background: the colour-key HUD shades them from behind.
        self.detail_surfaces = {}
        # Text insets of the open detail block, how deep blocks nest and the tags of the innermost one.
        self.detail_inset = 0
        self.detail_right = 0
        self.detail_depth = 0
        self.detail_tag_names = None
        self.tablet_goal_index = ""
        self.reader_surface = self.palette["bg"]
        self.quest_preview = None
        self.slot_index = 0
        self.build_index = 0
        self.layer_index = 0
        self.craft_view = "steps"
        self.tablet_view = "regex"
        self.tablet_index = 0
        self.tablet_query = ""
        self.tablet_affix_note = None
        self.preset_index = None
        self.ritual_setup = RitualSetupView()
        self.regex_index = None
        self.device_goal = "site-waystones"
        self.device_mods = 3
        self.device_city = False
        self.device_goal_cards = []
        self.device_mod_cards = []
        self.device_city_card = None
        self.device_slot_cards = []
        self.stage_cards = []
        self.metric_frame = None
        self.deferred_switch = None
        self.page = 0
        self.focus_title = None
        self.lower_tiers = False
        self.details = False
        self.farming_open = False
        self.data = None
        self.rendered_mode = None
        self.default_compact = True
        self.rendered_compact = None
        self._build_ui()

    def _build_ui(self):
        px = self.px
        self.nav = tk.Frame(self, bg=self.palette["bg"])
        self.nav.columnconfigure(tuple(range(len(ATLAS_TABS))), weight=1, uniform="atlas-tabs")
        if self.embedded_navigation:
            self.nav.pack(fill="x", pady=(0, self.block_gap))
        self.selectors = tk.Frame(self, bg=self.palette["bg"])
        self.controls = tk.Frame(self, bg=self.palette["bg"])
        self.controls.columnconfigure(0, weight=1)
        self.controls.pack(side="bottom", fill="x", pady=(0, px(5)))
        self.control_buttons = FlowRow(self.controls, bg=self.palette["bg"], gap=self.tile_gap)
        self.control_buttons.grid(row=0, column=0, sticky="nsew")
        display = tk.Frame(self, bg=self.palette["bg"])
        display.pack(fill="both", expand=True)
        # Two distances only: blocks stand one block gap apart, tiles in a grid one tile gap.
        # Every line ends with the block gap, so the next block needs no space of its own.
        self.text = tk.Text(
            display, bg=self.palette["bg"], fg=self.palette["text"], font=self.make_font(self.ui_font, 10),
            relief="flat", bd=0, highlightthickness=0, takefocus=False, wrap="word",
            width=1, height=1, padx=0, pady=0, spacing1=0, spacing2=px(2), spacing3=self.block_gap,
            cursor="arrow",
        )
        # A heading introduces what follows it.
        self.text.tag_configure("heading", foreground=self.palette["gold"],
                                font=self.make_font(self.title_font, 12, "bold"),
                                spacing1=0, spacing3=self.tile_gap)
        self.text.tag_configure("variant-heading", tabstyle="wordprocessor")
        self.text.tag_configure("value", foreground=self.palette["info"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(self.ui_font, 9))
        self.text.tag_configure("warning", foreground=self.palette["danger"])
        self.text.tag_configure("response", foreground=self.palette["success"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("decision", foreground=self.palette["gold"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("atlas-card-line", lmargin1=px(7), lmargin2=px(7), rmargin=px(5),
                                spacing1=px(3), spacing3=px(5))
        self.text.tag_configure("list", lmargin2=px(17))
        self.text.tag_configure("task", lmargin2=px(17))
        self.text.tag_configure("quest-step", lmargin1=px(27), lmargin2=px(27))
        # The progress line labels the steps below it.
        self.text.tag_configure("quest-meta", lmargin1=px(10), lmargin2=px(10), rmargin=px(10),
                                spacing1=0, spacing3=self.tile_gap, font=self.make_font(self.ui_font, 9))
        self.text.tag_configure("atlas-term", underline=False)
        if self.term_tips:
            self.text.lexicon_at_point = self._lexicon_at
            self.term_tips.register(self.text)
        for kind, color in self.term_colors.items():
            self.text.tag_configure("item_" + kind, foreground=color)
        self.text.bindtags((str(self.text), str(self.winfo_toplevel()), "all"))
        self.text.tag_configure("card-grid", spacing1=0)
        # Closes a detail block: its padding stays on the surface, the block gap follows outside it.
        self.text.tag_configure("block-gap", spacing1=0, spacing2=0)
        # "attached" and "gap-after" are raised above every block tag where used:
        # a card and the content it opens, a closing note.
        self._configure_gaps()
        self.text.tag_configure("atlas-query", font=self.make_font("Consolas", 9, "bold"))
        self.text.tag_configure("atlas-affix-title", font=self.make_font(self.ui_font, 10, "bold"))
        self.text.bind("<Configure>", self._fit_card_grids, add="+")
        self.text.bind("<Map>", self._schedule_reader_decoration, add="+")
        self.text.bind("<<WidgetViewSync>>", self._schedule_reader_decoration, add="+")
        self.text.pack(side="left", fill="both", expand=True)
        self.scrollbar = ScrollArrows(self.controls, self.text, self.palette["control"],
                                     self.palette["gold"], inset=px(4), inline=True)
        self.text.configure(yscrollcommand=self._scroll_extent, state="disabled")
        for widget in (self.nav, self.selectors, self.controls):
            widget.bind("<Configure>", self._schedule_fit)

    def apply_theme(self, theme, *, surface, body_family, heading_family, control_family,
                    info, success, danger, tab_colors, accents, tint_sections, term_colors=None, roomy=False):
        self.palette.update(edge=theme.edge, text=theme.text, control=theme.control, active=theme.active,
                            gold=theme.accent, info=info, success=success, danger=danger,
                            selection=theme.selection_color, selected_text=theme.selection_text,
                            muted=mix_color(theme.text, theme.control, 0.27))
        self.tab_colors = tab_colors
        self.color_headings = accents
        self.tint_sections = tint_sections
        self.roomy = roomy
        treatment = theme.treatment
        self.ui_font = body_family
        self.title_font = body_family if treatment.motif == "classic" else heading_family
        self.card_border = treatment.card_border
        self.reader_surface = surface
        for frame in (self, self.nav, self.selectors, self.controls, self.control_buttons, self.text.master):
            frame.configure(bg=self.palette["bg"])
        self.text.configure(bg=surface, fg=theme.text,
                            highlightthickness=treatment.card_border, highlightbackground=theme.edge,
                            font=self.make_font(body_family, 10))
        self.text.tag_configure("heading", font=self.make_font(self.title_font, 12, "bold"))
        for tag in ("value", "decision"):
            self.text.tag_configure(tag, font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(body_family, 9))
        self.text.tag_configure("quest-meta", foreground=self.palette["muted"], font=self.make_font(body_family, 9))
        self.text.tag_configure("atlas-query", foreground=theme.accent, font=self.make_font("Consolas", 9, "bold"))
        self.text.tag_configure("atlas-affix-title", font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("value", foreground=info)
        self.text.tag_configure("warning", foreground=danger)
        self.text.tag_configure("response", foreground=success, font=self.make_font(body_family, 10, "bold"))
        if term_colors is not None:
            self.term_colors = {**term_colors, **ATLAS_LEAGUE_COLORS}
            for role, color in self.term_colors.items():
                self.text.tag_configure(f"item_{role}", foreground=color)
                self.text.tag_raise(f"item_{role}")
        self.scrollbar.colors(theme.control, theme.accent)
        self.tab_layout = None
        self.invalidate()

    def display(self, mode: str, checklist=None, *, default_compact=None):
        checklist_changed = checklist != self.checklist
        self.checklist = checklist
        self.default_compact = mode == "veteran" if default_compact is None else default_compact
        if (mode != self.rendered_mode or self.default_compact != self.rendered_compact
                or self.get_language() != self.rendered_language or self.tab != self.rendered_tab):
            self.mode = mode
            scroll = self.text.yview()[0] if self.tab == self.rendered_tab == "quests" else 0
            self.render(scroll=scroll)
        elif checklist_changed:
            self.render(scroll=self.text.yview()[0])

    def _button(self, parent, label, command, active=False, disabled=False, *, tone=None):
        if parent is self.controls:
            parent = self.control_buttons
        palette = self.palette
        accent = self.tab_colors.get(tone, palette["gold"]) if self.color_headings else palette["gold"]
        selection = palette.get("selection", palette["active"])
        background, foreground, border = palette["control"], palette["text"], palette["edge"]
        if active:
            if tone and self.color_headings:
                background, foreground, border = mix_color(background, accent, 0.23), accent, accent
            else:
                background, foreground, border = selection, palette.get("selected_text", foreground), selection
        button = tk.Button(
            parent, text=self._text(label), command=command, bd=0, padx=self.px(6), pady=self.px(4), cursor="hand2",
            font=self.make_font(self.ui_font, 9, "bold"),
            fg=foreground, bg=self.card_fill(background),
            activebackground=self.card_fill(background if active else palette["active"]),
            activeforeground=foreground if active else palette["gold"],
            disabledforeground=palette["muted"], highlightthickness=1,
            highlightbackground=border, highlightcolor=accent,
            state="disabled" if disabled else "normal",
        )
        button.card_backdrop_color = background
        if isinstance(parent, FlowRow):
            parent.reflow()
        elif parent is not self.text:
            button.pack(side="left", padx=(0, self.tile_gap),
                        pady=(0, self.block_gap) if parent is self.selectors else 0)
        return button

    @property
    def block_gap(self):
        """Space between blocks: cards, rows, text fields and the selector rows. The same as in the Build Guide."""
        return self.px(9)

    @property
    def tile_gap(self):
        """Space between tiles of one grid, and between a card and the content it opens."""
        return self.px(4)

    def _configure_gaps(self):
        """Line gaps follow the current HUD scale, which is only known once the HUD is shown."""
        key = self.px(100), self.ui_font
        if getattr(self, "gap_key", None) == key:
            return
        self.gap_key = key
        text, block, tile = self.text, self.block_gap, self.tile_gap
        text.configure(spacing3=block)
        for tag in ("heading", "quest-meta", "attached"):
            text.tag_configure(tag, spacing3=tile)
        for tag in ("card-grid", "gap-after"):
            text.tag_configure(tag, spacing3=block)
        # The spacer line after a detail block counts its own height towards the block gap.
        font = (self.ui_font, -1)
        line = int(self.tk.call("font", "metrics", font, "-linespace"))
        text.tag_configure("block-gap", font=font, spacing3=max(0, block - line))
        self.control_buttons.gap = tile
        if self.nav.winfo_manager() == "pack":
            self.nav.pack_configure(pady=(0, block))

    def _render_tabs(self):
        language = self.get_language()
        layout = (self.tab, language, self.ui_font, self.px(100), self.flat_tiles())
        if self.tab_layout == layout:
            return
        self.tab_layout = layout
        for child in self.nav.winfo_children():
            child.destroy()
        self.tab_buttons.clear()
        palette = self.palette
        labels_and_weights = []
        for column, (tab, (labels, icon)) in enumerate(ATLAS_TABS.items()):
            selected = self.tab == tab
            color = self.tab_colors.get(tab, palette["gold"])
            label = display_label(labels, language)
            short = display_label(ATLAS_SHORT_TABS.get(tab, labels), language)
            labels_and_weights.append((label, short, "bold" if selected else "normal"))
            surface, button = self._card_button(self.nav, label, color, selected,
                                                lambda tab=tab: self._select_tab(tab), ATLAS_TAB_ART.get(tab), icon,
                                                nav=True)
            line = palette["gold"] if selected else button["bg"]
            tk.Frame(surface.body, bg=line, height=self.px(2)).pack(side="bottom", fill="x", padx=self.px(3))
            surface.grid(row=0, column=column, sticky="nsew", padx=self._column_gap(column, len(ATLAS_TABS)))
            self.tab_buttons.append(button)
        self._fit_tab_labels(labels_and_weights)

    def _column_gap(self, index, columns):
        """Neighbouring tiles stand one tile gap apart, the outer edges stay flush with the reader."""
        half = self.tile_gap // 2
        return (half if index else 0, half if index + 1 < columns else 0)

    def _fit_tab_labels(self, labels_and_weights):
        buttons = tuple(self.tab_buttons)
        count = len(buttons)
        variants = {}
        scale = self.px(100)

        def measure(font, label):
            key = (str(font), label, scale)
            if key not in self.tab_text_widths:
                self.tab_text_widths[key] = int(self.tk.call("font", "measure", font, label))
            return self.tab_text_widths[key]

        for size in (9, 8, 7):
            choices = []
            bold = self.make_font(self.ui_font, size, "bold")
            for long, short, weight in labels_and_weights:
                font = self.make_font(self.ui_font, size, weight)
                choices.append(((long, measure(bold, long)), (short, measure(bold, short)), font))
            variants[size] = choices

        def resize(event=None):
            width = event.width if event else self.nav.winfo_width()
            if width <= 1:
                width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
            # Keep tab captions on one line. The selected caption is bold, so fit it
            # as well rather than assuming it occupies the same width as its neighbors.
            limit = max(self.px(16), width // count - self.px(14) - (self.px(22) if self.flat_tiles() else 0))
            for size, prefer_short in ((9, False), (8, False), (9, True), (8, True), (7, True)):
                captions = [(short if prefer_short and long[1] > limit else long, font)
                            for long, short, font in variants[size]]
                if all(caption[1] <= limit for caption, _ in captions):
                    break
            for button, ((caption, length), font) in zip(buttons, captions):
                wrap = 0 if length <= limit else limit
                if (str(button["text"]) != caption or str(button["font"]) != str(font)
                        or button.winfo_pixels(button["wraplength"]) != wrap):
                    button.configure(text=caption, font=font, wraplength=wrap)
            self._schedule_fit()

        if binding := getattr(self.nav, "atlas_wrap_binding", None):
            self.nav.unbind("<Configure>", binding)
        self.nav.atlas_wrap_binding = self.nav.bind("<Configure>", resize)
        resize()

    def _select_tab(self, tab):
        if self.tab != tab:
            self.on_tab_select(tab)

    def _wrap_grid_buttons(self, frame, columns, buttons):
        def resize(event=None):
            width = (event.width if event else frame.winfo_width())
            if width <= 1:
                width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
            for button in buttons:
                icon = getattr(button, "icon", None)
                icon_width = icon.width() if icon else 0
                inset = self.px(20)
                limit = max(self.px(16), width // columns - icon_width - inset)
                if button.winfo_pixels(button["wraplength"]) != limit:
                    button.configure(wraplength=limit)

        if binding := getattr(frame, "atlas_wrap_binding", None):
            frame.unbind("<Configure>", binding)
        frame.atlas_wrap_binding = frame.bind("<Configure>", resize)
        resize()

    def _set(self, field, value):
        setattr(self, field, value)
        if field == "tablet_view":
            self.tablet_query = ""
        self.page = 0
        self.details = False
        self.farming_open = False
        self.render()

    def _view_header(self, label, color, art, fallback):
        if not self.color_headings:
            color = self.palette["text"]
        heading = tk.Label(self.selectors, text=label, anchor="w", bg=self.palette["bg"], fg=color,
                           font=self.make_font(self.title_font, 12, "bold"), compound="left", padx=self.px(2))
        icon = build_icon(heading, art, self.px(25)) or hud_icon(heading, fallback, self.px(22), color)
        heading.configure(image=icon)
        heading.icon = icon
        heading.pack(fill="x", pady=(0, self.tile_gap))

    def _card_button(self, parent, label, color, selected, command, art=None, fallback=None, *,
                     nav=False, centered=False, number=None, color_label=False, roomy=False, bold=None):
        p = self.palette
        background = p["active"] if selected else p["control"]
        if selected and nav:
            background = mix_color(p["control"], background, .48)
        if self.tint_sections:
            background = mix_color(background, color, .10 if selected else .05)
        border = p["gold"] if selected and not nav else p["edge"]
        surface = self.make_card(parent, bg=parent["bg"], fill=background, border=border,
                                 radius=self.px(4), inset=self.px(2))
        align = "center" if nav or centered else "w"
        ink = color if color_label else p["text"]
        flat = nav and self.flat_tiles()
        padding_y = 9 if roomy else 3 if flat else 4 if nav else 5
        button = tk.Button(surface.body, text=label, command=command, width=1,
                           font=self.make_font(self.ui_font, 9 if nav else 10,
                                               "bold" if (selected if bold is None else bold) else "normal"),
                           anchor=align, justify="center" if nav or centered else "left",
                           compound="top" if nav and not flat else "left", padx=self.px(3 if nav else 7),
                           pady=self.px(padding_y), fg=ink, bg=surface.fill,
                           activeforeground=ink, bd=0, cursor="hand2", highlightthickness=0,
                           highlightbackground=border, highlightcolor=p["gold"],
                           activebackground=self.card_fill(mix_color(background, p["text"], .07)))
        size = self.px(30 if roomy else 18 if flat else 22 if nav else 24)
        icon_ink = color if self.color_headings else p["text"]
        icon = build_icon(button, art, size) or (hud_icon(button, fallback, size, icon_ink) if fallback else None)
        if icon:
            button.configure(image=icon)
            button.icon = icon
        if number is not None:
            badge = RoundedSurface(surface.body, bg=surface.fill, fill=surface.fill, border=p["gold"],
                                   radius=self.px(3), inset=self.px(2))
            self.set_card_colors(badge, border=p["gold"])
            badge_text = tk.Label(badge.body, text=str(number), width=2, bg=surface.fill, fg=p["gold"],
                                  font=self.make_font(self.ui_font, 9, "bold"), padx=0, pady=0)
            badge_text.pack()
            badge_text.bind("<ButtonRelease-1>", lambda _event: button.invoke())
            badge.pack(side="left", padx=(self.px(5), 0))
            badge.activate(button)
            button.number_badge = badge
        button.pack(side="top" if nav else "left", fill="both", expand=True)
        surface.activate(button)
        button.atlas_surface = surface
        return surface, button

    def _fit_card_grids(self, event=None):
        self._schedule_reader_decoration()
        width = self.text.winfo_width()
        if event is not None and self.variant_content_width not in (None, width):
            if self.variant_resize_job is not None:
                self.after_cancel(self.variant_resize_job)
            delay = self.layout_delay() if self.variant_content_width > 1 else 0
            self.variant_resize_job = (self.after(delay, self._refit_variants) if delay
                                       else self.after_idle(self._refit_variants))
        if width <= 1:
            width = self.px(250)
        inset = int(self.text["padx"]) + int(self.text["highlightthickness"])
        header_width = max(1, width - 2 * inset)
        if header_width != self.variant_heading_width:
            self.variant_heading_width = header_width
            self.text.tag_configure("variant-heading", tabs=(max(1, header_width - 2 * self.px(10)), "right"))
        for frame, columns, buttons in self.card_grids:
            left = getattr(frame, "detail_inset", 0)
            grid_width = max(1, header_width - left - getattr(frame, "detail_right", left))
            if not frame.winfo_exists() or getattr(frame, "card_width", None) == grid_width:
                continue
            frame.card_width = grid_width
            cell, extra = divmod(grid_width, columns)
            cell = max(1, cell)
            for column in range(columns):
                frame.columnconfigure(column, minsize=cell + int(column < extra))
            for button in buttons:
                icon = getattr(button, "icon", None)
                badge = getattr(button, "number_badge", None)
                button_inset = self.px(20) + getattr(button, "row_indent", 0)
                if badge is not None:
                    button_inset += badge.winfo_reqwidth() + self.px(5)
                icon_width = icon.width() if icon and button.cget("compound") != "top" else 0
                wrap = max(1, cell - button_inset - icon_width)
                if button.winfo_pixels(button["wraplength"]) != wrap:
                    button.configure(wraplength=wrap)

    def _refit_variants(self):
        self.variant_resize_job = None
        if self.winfo_ismapped() and self.variant_content_width not in (None, self.text.winfo_width()):
            self.render(top_index=self.text.index("@0,0"))

    def _control_cards(self, choices, *, color_labels=False):
        columns = len(choices)
        frame = tk.Frame(self.selectors, bg=self.palette["bg"])
        frame.columnconfigure(tuple(range(columns)), weight=1, uniform="atlas-choices")
        frame.pack(fill="x", pady=(0, self.block_gap))
        buttons = []
        for position, choice in enumerate(choices):
            row, column = divmod(position, columns)
            surface, button = self._card_button(frame, *choice, centered=True, color_label=color_labels)
            surface.grid(row=row, column=column, sticky="nsew", padx=self._column_gap(column, columns),
                         pady=(self.tile_gap if row else 0, 0))
            buttons.append(button)
        self._wrap_grid_buttons(frame, columns, buttons)
        return buttons

    def _text_cards(self, choices, columns, *, inset=0, roomy=False, stacked=False, bold=None):
        frame = tk.Frame(self.text, bg=self.text["bg"])
        frame.detail_inset, frame.detail_right = self.detail_inset + inset, self.detail_right + inset
        buttons = []
        for position, choice in enumerate(choices):
            row, column = divmod(position, columns)
            surface, button = self._card_button(frame, *choice, roomy=roomy, centered=stacked, bold=bold)
            if stacked:
                button.configure(compound="top", pady=self.px(7))
            surface.grid(row=row, column=column, sticky="nsew",
                         padx=self._column_gap(column, columns), pady=(self.tile_gap if row else 0, 0))
            buttons.append(button)
        self.card_grids.append((frame, columns, buttons))
        self._embed_line(frame, padx=inset)
        return buttons

    def _embed_line(self, window, *, padx=0, align="center"):
        """An embedded grid or row on a line of its own, tagged as a whole so the block gap follows it."""
        start = self.text.index("end-1c")
        self.text.window_create("end", window=window, padx=padx, align=align)
        self.text.insert("end", "\n")
        self.text.tag_add("card-grid", start, "end-1c")

    def _attach_next(self):
        """The content a card opens follows it at the tile gap instead of the block gap."""
        line = self.text.index("end-1c -1 lines")
        self.text.tag_add("attached", f"{line} linestart", "end-1c")
        self.text.tag_raise("attached")

    def _guide_section(self, scope, key, title, tone, show, *, default=""):
        expanded = self.guide_sections.get(scope, default) == key
        label = self._text(title)

        def toggle():
            self.guide_sections[scope] = "" if expanded else key
            self.render(top_index=self.text.index("@0,0"))

        if expanded and label == self.focus_title:
            self.guide_section_index = self.text.index("end-1c")
        card = (label + ("  ▾" if expanded else "  ▸"), tone, expanded, toggle)
        self._text_cards((card,), 1)
        if expanded:
            self._attach_next()
            with self._detail_block(tone):
                show()

    def _detail_padding(self):
        return self.px(12 if self.roomy else 10)

    def _detail_tags(self, left, right):
        pad = self._detail_padding()
        block, continued = f"detail-block-{left}-{right}", f"detail-list-{left}"
        self.text.tag_configure(block, lmargin1=left + pad, lmargin2=left + pad, rmargin=right + pad,
                                spacing1=self.px(5 if self.roomy else 3), spacing2=self.px(3 if self.roomy else 2),
                                spacing3=self.px(6 if self.roomy else 4))
        self.text.tag_configure(continued, lmargin2=left + pad + self.px(17))
        return block, continued

    @contextmanager
    def _detail_block(self, tone, *, indent=0):
        """A free text field on its own translucent surface, flush with the cards around it, without rules.

        ``indent`` lines the block up with a card that starts further in, such as a quest step.
        """
        p = self.palette
        previous = self.detail_inset, self.detail_right, self.detail_tag_names
        left, right = indent, 0
        block, continued = self._detail_tags(left, right)
        pad = self._detail_padding()
        self.detail_inset, self.detail_right = left + pad, right + pad
        self.detail_tag_names = block, continued
        start = self.text.index("end-1c")
        color = mix_color(p["control"], tone, .06) if self.tint_sections else p["control"]
        fill = self.card_fill(color)
        self.text.tag_configure(block, background=fill if fill != self.text["bg"] else "")
        if fill != self.text["bg"]:
            self.detail_backgrounds[block] = (left, right)
        else:
            self.detail_surfaces[block] = (left, right, color)
        self.detail_depth += 1
        try:
            yield
        finally:
            self.detail_depth -= 1
            end = self.text.index("end-1c")
            self.text.tag_add(block, start, end)
            for tag in ("list", "task"):
                cursor = start
                while span := self.text.tag_nextrange(tag, cursor, end):
                    self.text.tag_add(continued, *span)
                    cursor = span[1]
            if self.text.compare(start, "<", end):
                # The first and last line carry the padding of the surface, above every block tag.
                edge = self.px(8 if self.roomy else 6)
                self.text.tag_configure("detail-first", spacing1=edge)
                self.text.tag_configure("detail-last", spacing3=edge)
                self.text.tag_add("detail-first", start, f"{start} lineend +1c")
                self.text.tag_add("detail-last", f"{end} -1 lines linestart", end)
                self.text.tag_raise("detail-first")
                self.text.tag_raise("detail-last")
            if not self.detail_depth:
                self.text.insert("end", "\n", "block-gap")
            self.detail_inset, self.detail_right, self.detail_tag_names = previous

    def _metric_tile(self, name, value, language):
        if summary := METRIC_SUMMARIES.get(value):
            number, caption = summary
            return name, number.replace(" %", "%") if language == "en" else number, display_label(caption, language)
        if name == "Loot Filter Stage":
            return name, self._text(value), display_label(LOOT_FILTER_CAPTION, language)
        return name, "", self._text(value)

    def _metric_cards(self, tiles):
        """Targets as tiles: the name, a short value and what it refers to."""
        px = self.px
        color = self.tab_colors.get("progression", self.palette["info"])
        raw = mix_color(self.palette["control"], color, .10) if self.tint_sections else self.palette["control"]
        surface = self.card_fill(raw)
        frame = tk.Frame(self.text, bg=self.text["bg"])
        frame.detail_inset, frame.detail_right = self.detail_inset, self.detail_right
        value_font = self.make_font(self.ui_font, 12, "bold")
        name_font = self.make_font(self.ui_font, 9, "bold")
        widest = max(self._widest_word(name_font, [self._text(name) for name, _, _ in tiles]),
                     self._widest_word(value_font, [value for _, value, _ in tiles]))
        width = self.text.winfo_width()
        width = width if width > 1 else max(self.winfo_width(), self.px(270))
        columns = len(tiles)
        while columns > 1 and width // columns - px(20) < widest:
            columns -= 1
        labels = []
        for position, (name, value, caption) in enumerate(tiles):
            row, column = divmod(position, columns)
            last = position == len(tiles) - 1 and column == 0 and columns > 1
            card = tk.Frame(frame, bg=surface)
            card.card_backdrop_color = raw
            card.grid(row=row, column=column, columnspan=columns if last else 1, sticky="nsew",
                      padx=self._column_gap(column, columns), pady=(self.tile_gap if row else 0, 0))
            title = tk.Label(card, text=self._text(name), bg=surface,
                             fg=color if self.color_headings else self.palette["text"], anchor="w", justify="left",
                             font=name_font)
            title.pack(fill="x", padx=px(6), pady=(px(5), px(1)))
            labels.append(title)
            if value:
                number = tk.Label(card, text=value, bg=surface, fg=self.palette["info"], anchor="w", justify="left",
                                  font=value_font)
                number.pack(fill="x", padx=px(6))
                labels.append(number)
            body = tk.Label(card, text=caption, bg=surface, fg=self.palette["text"], anchor="w", justify="left",
                            font=self.make_font(self.ui_font, 9))
            body.pack(fill="x", padx=px(6), pady=(px(1), px(6)))
            labels.append(body)
        self.metric_frame = frame
        self.card_grids.append((frame, columns, labels))
        self._embed_line(frame)
        self._fit_card_grids()

    def _dropdown(self, label, field, names, parent=None, *, index=None, on_change=None):
        parent = self.selectors if parent is None else parent
        cell = tk.Frame(parent, bg=self.palette["bg"])
        tk.Label(cell, text=self._text(label), anchor="w", fg=self.palette["muted"], bg=self.palette["bg"],
                 font=self.make_font(self.ui_font, 8)).pack(fill="x")
        box = ttk.Combobox(cell, values=[self._text(name) for name in names], width=14, state="readonly", style="Atlas.TCombobox",
                           font=self.make_font(self.ui_font, 9))
        box.current(getattr(self, field) if index is None else index)
        box.pack(fill="x")
        change = on_change or (lambda value: self._set(field, value))
        box.bind("<<ComboboxSelected>>", lambda event: change(box.current()))
        if isinstance(parent, FlowRow):
            parent.reflow()
        else:
            cell.pack(fill="x", pady=(0, self.tile_gap) if parent is self.selectors else 0)

    def _text(self, value):
        return atlas_text(self.data or {}, value, self.get_language())

    def _task(self, value, prefix=""):
        key = self.data.get("checklist_keys", {}).get(value, value)
        return hud_check_id("atlas", self.tab, prefix + key)

    def _task_button(self, parent, task, color):
        done = self.checklist["checked"].get(task, False)
        color = self.palette["success"] if done else color
        icon = hud_icon(parent, "checked" if done else "checkbox", self.px(13), color)
        checkbox = tk.Button(parent, image=icon, command=lambda: self.on_check(task, not done),
                             bg=parent.cget("bg"), activebackground=self.palette["active"],
                             bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2")
        checkbox.icon = icon
        return checkbox

    def _line(self, value="", tag=None, *, task=None, label="", label_tag="decision",
              label_separator=" · ", checkable=True, check_color=None, card=False, color_terms=True,
              glossary=True):
        base_tag = tag or ()
        line_start = self.text.index("end-1c linestart")
        if label:
            self._write_prose(label + label_separator, label_tag)
        check = checkable and self.on_check and self.checklist is not None and self.tab != "boss" and value and tag != "heading"
        if check:
            task = task or self._task(value)
            color = check_color or self.tab_colors.get(self.tab, self.palette["gold"])
            checkbox = self._task_button(self.text, task, color)
            self.text.window_create(line_start, window=checkbox, align="center", padx=self.px(2))
        value = self._text(value)
        if check:
            value = value.removeprefix("•  ")
        self._write_prose(value, tag, color_terms=color_terms, glossary=glossary)
        self.text.insert("end", "\n", base_tag)
        if card:
            self.text.tag_add("atlas-card-line", line_start, "end-1c")
        if check:
            self.text.tag_add("task", line_start, "end-1c")

    def _write_prose(self, value, tag, *, color_terms=True, glossary=True):
        origin = self.text.index("end-1c")
        self.text.insert("end", value, tag or ())
        if not value or tag == "atlas-query":
            return
        roles = list(term_matches(value, atlas_term_roles(self.get_language())))
        roles.extend(term_matches(value, ATLAS_LEAGUE_ROLES))
        scoped_names = tuple(term_matches(value, ATLAS_TERM_ROLES))
        if self.term_tips and glossary:
            references = ATLAS_GLOSSARY_REFS
            if self.tab == "tablets" and self.tablet_view == "presets" and self.preset_index is not None:
                if self.data["tablets"]["presets"][self.preset_index]["id"] == "ritual-farming":
                    references = RITUAL_STRATEGY_REFS
            for start, end, entry in self.term_tips.term_entries(value, references, prefer_longer_inferred=True):
                if any(left <= start and end <= right and (start, end) != (left, right)
                       for left, right, _ in scoped_names):
                    continue
                first, last = f"{origin}+{start}c", f"{origin}+{end}c"
                self.text.tag_add("atlas-term", first, last)
                self.text.tag_add(f'lexicon:{entry["id"]}', first, last)
                role = next((role for left, right, role in scoped_names if start <= left and right <= end),
                            None) or league_role(entry) or entry.get("role")
                if role in self.term_colors and not any(left == start and right == end for left, right, _ in roles):
                    # The definition can describe a full phrase whose individual words have their own colours.
                    roles = [span for span in roles if not (start <= span[0] and span[1] <= end)]
                    roles.append((start, end, role))
        if color_terms and not (tag and tag.startswith("item_")):
            for start, end, role in roles:
                if role in self.term_colors:
                    self.text.tag_add(f"item_{role}", f"{origin}+{start}c", f"{origin}+{end}c")

    def scroll_pixels(self, pixels):
        """Scroll the reader and move its drawn underlines and gutters in the same pass, not one frame later."""
        self.text.yview_scroll(pixels, "pixels")
        if self.reader_decoration_job is not None:
            self.after_cancel(self.reader_decoration_job)
            self.reader_decoration_job = None
        self._draw_reader_decoration()

    def set_term_tooltips(self, enabled):
        self.term_underlines_enabled = bool(enabled)
        self._schedule_reader_decoration()

    def _schedule_reader_decoration(self, event=None):
        if self.reader_decoration_job is None and (
                self.term_underlines_enabled or self.term_strokes or self.detail_backgrounds or self.detail_gutters):
            self.reader_decoration_job = self.after_idle(self._draw_reader_decoration)

    def _draw_reader_decoration(self):
        self.reader_decoration_job = None
        self._draw_detail_gutters()
        self._draw_term_underlines()

    def _visible_detail_spans(self, blocks=None):
        """(left, right, top, bottom) of the visible detail blocks, by default those with a painted background."""
        text = self.text
        blocks = self.detail_backgrounds if blocks is None else blocks
        if not (blocks and text.winfo_viewable()):
            return
        height = text.winfo_height()
        edge = text.winfo_pixels(text["pady"]) + text.winfo_pixels(text["highlightthickness"])
        top = text.index("@0,0 display linestart")
        bottom = text.index(f"@0,{height - 1} display lineend +1c")
        for tag, (left, right) in blocks.items():
            ranges = text.tag_ranges(tag)
            for start, stop in zip(ranges[::2], ranges[1::2]):
                if text.compare(stop, "<=", top):
                    continue
                if text.compare(start, ">=", bottom):
                    break
                first = text.dlineinfo(start)
                last = text.dlineinfo(f"{stop} -1c")
                y1 = max(edge, first[1]) if first else edge
                y2 = min(height - edge, last[1] + last[3]) if last else height - edge
                if y1 < y2:
                    yield left, right, y1, y2

    def backdrop_surfaces(self):
        """Visible detail blocks a see-through reader needs shaded from behind: (x1, y1, x2, y2, colour)."""
        width = self.text.winfo_width()
        for tag, (left, right, color) in self.detail_surfaces.items():
            for _, _, y1, y2 in self._visible_detail_spans({tag: (left, right)}):
                yield left, y1, width - right, y2, color

    def _draw_detail_gutters(self):
        # Tk's line background ignores text margins. Cover the painted gutters
        # while keeping text, badges and interactive content in one scrolling reader.
        text = self.text
        width = text.winfo_width()
        count = 0
        for count, (left, right, y1, y2) in enumerate(self._visible_detail_spans(), 1):
            if count > len(self.detail_gutters):
                self.detail_gutters.append((tk.Frame(text), tk.Frame(text)))
            for gutter, x, size in zip(self.detail_gutters[count - 1], (0, width - right), (left, right)):
                if not size:
                    gutter.place_forget()
                    continue
                if gutter["bg"] != text["bg"]:
                    gutter.configure(bg=text["bg"])
                box = (x, y1, size, y2 - y1)
                if getattr(gutter, "detail_box", None) != box or not gutter.winfo_manager():
                    gutter.place(x=x, y=y1, width=size, height=y2 - y1, bordermode="ignore")
                    gutter.detail_box = box
        for pair in self.detail_gutters[count:]:
            for gutter in pair:
                gutter.place_forget()

    def _visible_term_spans(self):
        if not (self.term_underlines_enabled and self.text.winfo_viewable()):
            return
        text = self.text
        height = max(1, self.px(1))
        top = text.index("@0,0 display linestart")
        bottom = text.index(f"@0,{text.winfo_height() - 1} display lineend +1c")
        ranges = text.tag_ranges("atlas-term")
        for start, stop in zip(ranges[::2], ranges[1::2]):
            if text.compare(stop, "<=", top):
                continue
            if text.compare(start, ">=", bottom):
                break
            start = top if text.compare(start, "<", top) else start
            stop = bottom if text.compare(stop, ">", bottom) else stop
            while text.compare(start, "<", stop):
                end = text.index(f"{start} display lineend +1c")
                if text.compare(end, ">", stop):
                    end = stop
                first, last = text.bbox(start), text.bbox(f"{end} -1c")
                line = text.dlineinfo(start)
                if first and last and line:
                    x = max(0, first[0])
                    width = min(text.winfo_width(), last[0] + last[2]) - x
                    y = min(line[1] + line[3] - height, line[1] + line[4] + max(1, self.px(2)))
                    if width > 1 and 0 <= y <= text.winfo_height() - height:
                        background = next((color for tag in reversed(text.tag_names(start))
                                           if (color := text.tag_cget(tag, "background"))), text["bg"])
                        yield x, y, width, background
                start = end

    def _draw_term_underlines(self):
        count = 0
        height = max(1, self.px(1))
        dot_width, pitch = max(1, self.px(2)), max(3, self.px(5))
        for count, (x, y, width, background) in enumerate(self._visible_term_spans(), 1):
            if count > len(self.term_strokes):
                stroke = tk.Canvas(self.text, bd=0, highlightthickness=0, takefocus=False, height=1)
                self.term_strokes.append(stroke)
            stroke = self.term_strokes[count - 1]
            style = (x, y, width, background, self.palette["gold"], height, dot_width, pitch)
            previous = getattr(stroke, "underline_style", ())
            if previous[2:] != style[2:]:
                stroke.configure(bg=background)
                stroke.delete("underline")
                # Win32 rounds one-pixel Canvas dashes up. Draw the dots with exact gaps.
                for left in range(0, width, pitch):
                    stroke.create_rectangle(left, 0, min(left + dot_width, width), height,
                                            width=0, fill=self.palette["gold"], tags="underline")
            if previous != style or not stroke.winfo_manager():
                stroke.place(x=x, y=y, width=width, height=height, bordermode="ignore")
                stroke.underline_style = style
        for stroke in self.term_strokes[count:]:
            stroke.place_forget()

    def _lexicon_at(self, x, y):
        index = self.text.index(f"@{x},{y}")
        box = self.text.bbox(index)
        if box and box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]:
            for tag in self.text.tag_names(index):
                if tag.startswith("lexicon:"):
                    return tag.removeprefix("lexicon:"), box[0], box[1] + box[3]

    def _list(self, lines, ordered=False):
        for index, line in enumerate(lines, start=1):
            prefix = f"{index}. " if ordered else "•  "
            self._line(prefix + self._text(line), "list", task=self._task(line, prefix))

    def _toggle_details(self):
        self.details = not self.details
        self.render()

    def _detail_button(self, label):
        self._button(self.controls, "Back" if self.details else label, self._toggle_details, self.details)

    def _toggle_farming(self):
        self.farming_open = not self.farming_open
        self.render()

    def _farming(self, farming):
        fields = ("rule", "drop_note", "early_note")
        compact = self.data.get("compact_farming", {})
        brief = [compact.get(field, {}).get(self.get_language(), farming[field]) for field in fields]
        condensed = self._variant_heading("Base farming & iLvl breakpoints", brief,
                                          [farming[field] for field in fields], ("atlas-farming",), body_tag=None)
        rule, drop, early = brief if condensed else [farming[field] for field in fields]
        self._line(rule, task=self._task(farming["rule"]))
        for row in farming["breakpoints"]:
            self.text.insert("end", f'iLvl {row["min_ilvl"]} · ', "value")
            self._line(row["unlocks"])
            self._line(f'{self._text("Regular maps")} · {self._text(row["standard"])}', "muted", checkable=False)
            if row.get("irradiated"):
                self._line(f'{self._text("Irradiated")} · {self._text(row["irradiated"])}', "muted", checkable=False)
        self._line(drop, "muted", task=self._task(farming["drop_note"]))
        self._line(early, "muted", task=self._task(farming["early_note"]))

    def _change_page(self, delta):
        self.page += delta
        self.render()

    def _pager(self, count, page_size, label="Page", *, show_position=True):
        pages = (count + page_size - 1) // page_size
        if pages <= 1:
            return
        self._button(self.controls, "Previous", lambda: self._change_page(-1), disabled=self.page == 0)
        if show_position:
            tk.Label(self.control_buttons, text=f'{self._text(label)} {self.page + 1} / {pages}', fg=self.palette["muted"],
                     bg=self.palette["bg"], font=self.make_font(self.ui_font, 8))
            self.control_buttons.reflow()
        self._button(self.controls, "Next", lambda: self._change_page(1), disabled=self.page + 1 >= pages)

    def _variant_copy(self, copy):
        if isinstance(copy, dict):
            return tuple((self._text(label), self._text(line).strip()) for label, line in copy.items() if line.strip())
        if isinstance(copy, str):
            copy = (copy,)
        return tuple(self._text(line).strip() for line in copy or () if line.strip())

    def _detail_exceeds_line_limit(self, paragraphs, tag, *, ordered):
        if len(paragraphs) > DETAIL_LINE_LIMIT:
            return True
        if self.text.winfo_width() <= 1:
            return False
        # Use the actual Text widget to measure wrapping with its current font and margins.
        start = self.text.index("end-1c")
        tags = (tag,) if tag else ()
        checklist = tag == "list" and self.on_check and self.checklist is not None
        if self.detail_tag_names:
            block, continued = self.detail_tag_names
            tags += (block, continued) if tag == "list" else (block,)
        if checklist:
            self.text.tag_configure("variant-check-width", lmargin1=self.detail_inset + self.px(13) + 2 * self.px(2))
            self.text.tag_raise("variant-check-width")
            tags += ("variant-check-width",)
        try:
            for index, paragraph in enumerate(paragraphs, 1):
                line = " · ".join(paragraph) if isinstance(paragraph, tuple) else paragraph
                if ordered:
                    line = f"{index}. {line}"
                elif tag == "list" and not checklist:
                    line = "•  " + line
                self.text.insert("end", line + "\n", tags)
            lines = self.text.tk.call(str(self.text), "count", "-displaylines", start, "end-1c")
            return lines > DETAIL_LINE_LIMIT
        finally:
            self.text.delete(start, "end-1c")

    def _variant_heading(self, title, compact, detailed, key, *, body_tag="list", ordered=False,
                         color_terms=True, art=None, defer_switch=False):
        self.deferred_switch = None
        full = self._variant_copy(detailed)
        use_compact, switch = detail_variant(self._variant_copy(compact), full,
                                             default_compact=self.default_compact,
                                             overrides=self.detail_overrides, key=key)
        if switch:
            self.variant_content_width = self.text.winfo_width()
            if not self._detail_exceeds_line_limit(full, body_tag, ordered=ordered):
                use_compact = switch = False
        start = self.text.index("end-1c")
        if title:
            if art and (icon := build_icon(self.text, art, self.px(26))):
                self.heading_icon = icon
                self.text.image_create("end", image=icon, align="center", padx=self.px(3))
            self._line(title, "heading", color_terms=color_terms)
        if not switch:
            return use_compact

        def toggle():
            top = self.text.index("@0,0")
            self.detail_overrides[key] = not use_compact
            self.render(top_index=top)

        color = self.tab_colors.get(self.tab, self.palette["gold"])
        button = self._button(self.text, *detail_action(use_compact, self.get_language(), toggle))
        background = mix_color(self.palette["control"], color, .22)
        button.card_backdrop_color = background
        button.configure(bg=self.card_fill(background),
                         activebackground=self.card_fill(mix_color(self.palette["control"], color, .34)),
                         activeforeground=self.palette["text"],
                         highlightbackground=mix_color(self.palette["edge"], color, .43))
        if defer_switch and not title:
            self.deferred_switch = button
            return use_compact
        if not title:
            self.text.window_create("end", window=button, align="center")
            self.text.insert("end", "\n", "quest-step")
            return use_compact
        self.text.insert("end-2c", "\t", "heading")
        self.text.window_create("end-2c", window=button, align="center")
        self.text.tag_add("heading", "end-3c", "end-1c")
        self.text.tag_add("variant-heading", start, "end-1c")
        return use_compact

    def _website_sections(self, placement):
        for entry in self.data.get("website_sections", []):
            if entry["placement"] == placement:
                self._website_section(entry, entry["title"][self.get_language()])

    def _website_section(self, entry, title):
        language = self.get_language()
        short = entry.get("compact", {}).get(language, ())
        full = entry["body"].get(language, ())
        use_compact = self._variant_heading(title, short, full, ("website", entry["id"]))
        for index, line in enumerate((short if use_compact else full) or ()):
            self._line("•  " + line, "list", task=hud_check_id("atlas-reference", entry["id"], index))

    def _website_section_cards(self, placement, scope, tone, *, default=""):
        for entry in self.data.get("website_sections", []):
            if entry["placement"] == placement:
                self._guide_section(scope, entry["id"], entry["title"][self.get_language()], tone,
                                    lambda entry=entry: self._website_section(entry, ""), default=default)

    def _web_guide(self, anchor="", *, label="Web guide ↗"):
        query = urlencode({"sprache": self.get_language()})
        fragment = "#" + quote(anchor.lstrip("#")) if anchor else ""
        url = f"https://buildschmiede.de/endgame-atlas/?{query}{fragment}"
        return self._button(self.controls, label, lambda: webbrowser.open(url))

    def _questlines(self):
        if self.quest_preview is None:
            path = self.path.parent / "shared-data" / "atlas-quests-preview.v1.json"
            try:
                preview = json.loads(path.read_text(encoding="utf-8"))
                if preview.get("schema") != "buildschmiede.atlas-questvorschau" or not preview.get("questlines"):
                    raise ValueError("Invalid Atlas quest catalogue")
                self.quest_preview = preview
            except (OSError, ValueError, AttributeError):
                return ()
        return self.quest_preview["questlines"]

    def select_quest_target(self, anchor):
        anchor = anchor.removeprefix("#")
        quests = self._questlines()
        if quests:
            self._remember_quest_category(quests[min(self.quest_index, len(quests) - 1)]["type"])
        self.quest_chooser = False
        self.quest_from_menu = False
        self.quest_jump = True
        for index, quest in enumerate(quests):
            if anchor == quest["id"]:
                self.quest_index, self.quest_step = index, ""
                return
            if any(step["id"] == anchor for step in quest["steps"]):
                self.quest_index, self.quest_step = index, anchor
                return
        self.quest_index, self.quest_step = 0, ""

    def _choose_quest(self, index):
        expanded = not self.quest_chooser and self.quest_index == index
        self.quest_index, self.quest_step = index, ""
        self.quest_chooser = expanded
        self.quest_from_menu = not expanded
        self.quest_jump = True
        self.render(scroll=self.text.yview()[0])

    def _choose_quest_category(self, index):
        quests = self._questlines()
        kind = quests[index]["type"]
        previous = quests[self.quest_index]["type"]
        if kind == previous:
            return
        self._remember_quest_category(previous)
        state = self.quest_category_state.get(kind, (index, True, "", False))
        self.quest_index, self.quest_chooser, self.quest_step, self.quest_from_menu = state
        self.render()

    def _remember_quest_category(self, kind):
        state = (self.quest_index, self.quest_chooser, self.quest_step, self.quest_from_menu)
        self.quest_category_state = {**self.quest_category_state, kind: state}

    def back_from_quests(self):
        if self.quest_chooser or not self.quest_from_menu:
            return False
        self._choose_quest(self.quest_index)
        return True

    def _quest_visual(self, quest):
        kind = quest["type"]
        accent = self.tab_colors.get("quests", self.palette["gold"])
        if kind == "main":
            return accent, None, "atlas_quests"
        if kind == "master":
            color, icon = MASTER_QUEST_ICONS.get(quest["id"], (self.palette["info"], "atlas_quests"))
            return color, None, icon
        slug = quest["id"].removeprefix("atlas-")
        slug = "atziri" if slug == "temple" else slug
        color, ref = league_visual(slug)
        return color or accent, QUEST_ART.get(slug, ref), "atlas_quests"

    def _quests(self):
        language = self.get_language()
        english = language == "en"
        quests = self._questlines()
        if not quests:
            message = "Quest preview unavailable." if english else "Questvorschau nicht verfügbar."
            self._line(message, "warning", checkable=False)
            self._button(self.controls, "Retry", self.render)
            self._web_guide("atlas-questvorschau")
            return

        self.quest_index = min(self.quest_index, len(quests) - 1)
        current_kind = quests[self.quest_index]["type"]
        categories = []
        for kind, de, en in QUEST_GROUPS:
            first = next((index for index, quest in enumerate(quests) if quest["type"] == kind), None)
            if first is not None:
                categories.append((kind, (en if english else de, self.palette["gold"], kind == current_kind,
                                          lambda index=first: self._choose_quest_category(index))))
        buttons = self._control_cards([row for _, row in categories])
        self.quest_categories.update(zip((kind for kind, _ in categories), buttons))
        for index, quest in enumerate(quests):
            if quest["type"] != current_kind:
                continue
            color, ref, icon = self._quest_visual(quest)
            selected = not self.quest_chooser and index == self.quest_index
            title = quest["title"][language] + ("  ▾" if selected else "  ▸")
            if index == self.quest_index:
                self.quest_detail_index = self.text.index("end-1c")
            card = (title, color, selected, lambda index=index: self._choose_quest(index), ref, icon)
            self.quest_choices.extend(self._text_cards((card,), 1))
            if selected:
                self._attach_next()
                button = self.quest_choices[-1]
                palette = self.palette
                fill = mix_color(palette["control"], color, .13) if self.tint_sections else palette["control"]
                edge = mix_color(palette["edge"], color, .40) if self.color_headings or self.tint_sections else palette["edge"]
                self.set_card_colors(button.atlas_surface, fill=fill, border=edge)
                button.configure(font=self.make_font(self.ui_font, 11, "bold"),
                                 bg=button.atlas_surface.fill, fg=palette["text"], highlightbackground=edge,
                                 activebackground=self.card_fill(mix_color(fill, palette["text"], .07)))
                self._quest_detail(quest, color, language)

    def _quest_detail(self, quest, color, language):
        english = language == "en"
        palette, px = self.palette, self.px
        foreground = color if self.color_headings else palette["text"]
        steps = quest["steps"]
        checks = self.checklist["checked"] if self.checklist is not None else None
        if checks is None:
            progress = f"{len(steps)} steps" if english else f"{len(steps)} Schritte"
        else:
            done = sum(bool(checks.get(self._task(step["id"]))) for step in steps)
            progress = f"{done} of {len(steps)} complete" if english else f"{done} von {len(steps)} erledigt"
        self.text.tag_configure("quest-meta", foreground=palette["muted"])
        self._line(progress, "quest-meta", checkable=False)
        for number, step in enumerate(steps, 1):
            ident = step["id"]
            selected = ident == self.quest_step
            titles = QUEST_STEP_TITLES.get(ident)
            title = titles[("de", "hybrid", "en").index(language)] if titles else step["text"][language].split(". ", 1)[0]
            self.quest_steps[ident] = self.text.index("end-1c")
            indent = self._quest_step_row(number, title, ident, foreground, selected)
            if not selected:
                continue
            self._attach_next()
            with self._detail_block(color, indent=indent):
                full = step["text"][language]
                short = self.data.get("quest_step_compact", {}).get(ident, {}).get(language)
                use_compact = self._variant_heading("", short, full, ("atlas-quest-step", ident), body_tag="quest-step")
                self._line(short if use_compact else full, "quest-step", checkable=False)
        preview_label = "Quest preview" if english else "Questvorschau"
        note = self.text.index("end-1c")
        badge = patch_badge(self.text, self.quest_preview["last_patch_considered"], language,
                            base=self.palette["control"], text=self.palette["text"],
                            font=self.make_font(self.ui_font, 8, "bold"), px=self.px,
                            status=self.quest_preview.get("patchStatus"))
        self.text.window_create("end", window=badge, align="center")
        self._line(f'  {preview_label} · {self.quest_preview["checked_on"]}', "quest-meta", checkable=False)
        # The preview note closes the questline: the next questline follows at the block gap.
        self.text.tag_add("gap-after", note, "end-1c")
        self.text.tag_raise("gap-after")
        anchor = self.quest_step or quest["id"]
        if self.quest_step:
            label = "Step on website" if english else "Schritt im Web"
        else:
            label = "Questline on website" if english else "Questreihe im Web"
        link = self._web_guide(anchor, label=label)
        link.icon = hud_icon(link, "external", px(13), palette["text"])
        link.configure(image=link.icon, compound="left")

    def _quest_step_row(self, number, title, ident, color, selected):
        px = self.px
        frame = tk.Frame(self.text, bg=self.text["bg"])
        row = tk.Frame(frame, bg=self.text["bg"])
        inset = px(10)
        row.grid(row=0, column=0, sticky="nsew", padx=(inset, 0))
        if self.on_check and self.checklist is not None:
            checkbox = self._task_button(row, self._task(ident), color)
            checkbox.pack(side="left", padx=(0, px(4)))
            inset += px(17)
        indicator = "▾" if selected else "▸"
        surface, button = self._card_button(row, f"{title}  {indicator}", color, selected,
                                            lambda: self._choose_quest_step(ident), number=number)
        button.row_indent = inset
        surface.pack(side="left", fill="x", expand=True)
        self.card_grids.append((frame, 1, (button,)))
        self._embed_line(frame)
        return inset

    def _choose_quest_step(self, ident):
        top = self.text.index("@0,0")
        self.quest_step = "" if self.quest_step == ident else ident
        self.render(top_index=top)
        if self.quest_step:
            detail = f"{self.quest_steps[ident]}+1line"
            self.scroll_target_job = self.after_idle(self._scroll_to_target, detail, True)

    def _progression(self):
        language = self.get_language()
        english = language == "en"
        progression = self.data["progression"]
        stages = progression["stages"]
        stage = stages[self.stage_index]
        self._stage_cards(stages, language)
        if self.farming_open:
            self._farming(progression["farming"])
            self._button(self.controls, "Back" if english else "Zurück", self._toggle_farming, active=True)
            self._web_guide("atlas-base-farming", label="Base farming on website ↗" if english else "Basen im Web ↗")
            return

        if self.encounter:
            label = "Area boss guide" if english else "Boss-Guide für dieses Gebiet"
            self._button(self.controls, label, lambda: self._set("tab", "boss"))

        self._progression_quest(stage, language)
        if checkpoints := stage["checkpoints"]:
            self._metric_cards([self._metric_tile(name, value, language) for name, value in checkpoints.items()])
        tones = {key: self.palette.get(tone, self.tab_colors.get(tone, "#c6a9ec"))
                 for key, _, _, tone in PROGRESSION_TOPICS}
        # Getting started and the experienced view share one switch below the targets.
        choices = [(en if english else de, tones[key], key == self.progression_topic,
                    lambda key=key: self._choose_progression_topic(key))
                   for key, de, en, _ in PROGRESSION_TOPICS]
        self.progression_cards.extend(self._text_cards(choices, len(choices)))
        if self.progression_topic in tones:
            self._progression_sections(self.progression_topic, stage, progression, language,
                                       tones[self.progression_topic])
        self._web_guide(PROGRESSION_ANCHORS.get(stage.get("id"), "guide-atlas-progression"),
                        label="Tier on website ↗" if english else "Stufe im Web ↗")

    def _stage_cards(self, stages, language):
        """Tier path: the tier in its colour, the goal of the stage in a smaller line below."""
        p, px = self.palette, self.px
        columns = len(stages)
        flat = self.flat_tiles()
        frame = tk.Frame(self.selectors, bg=p["bg"])
        frame.columnconfigure(tuple(range(columns)), weight=1, uniform="atlas-choices")
        frame.pack(fill="x", pady=(0, self.block_gap))
        buttons, captions = [], []
        for column, stage in enumerate(stages):
            selected = column == self.stage_index
            tone = TIER_COLORS.get(stage["id"], p["info"])
            background = p["active"] if selected else p["control"]
            if self.tint_sections:
                background = mix_color(background, tone, .10 if selected else .05)
            border = p["gold"] if selected else p["edge"]
            surface = self.make_card(frame, bg=p["bg"], fill=background, border=border, radius=px(4), inset=px(2))
            hover = self.card_fill(mix_color(background, p["text"], .07))
            title = tk.Button(surface.body, text=stage["label"].removeprefix("Waystones "), width=1,
                              command=lambda index=column: self._set("stage_index", index),
                              font=self.make_font(self.ui_font, 10, "bold"), anchor="center", justify="center",
                              padx=px(3), pady=0, fg=tone, bg=surface.fill, activeforeground=tone,
                              activebackground=hover, bd=0, cursor="hand2", highlightthickness=0,
                              highlightcolor=p["gold"])
            goal = STAGE_GOALS.get(stage["id"])
            caption = tk.Label(surface.body, text=display_label(goal, language) if goal else "", justify="center",
                               font=self.make_font(self.ui_font, 8), fg=p["text"] if selected else p["muted"],
                               bg=surface.fill, padx=px(3), cursor="hand2")
            if flat:
                # One line: the tier, then its goal.
                title.configure(width=0)
                title.pack(side="left", padx=(px(4), 0), pady=px(4))
                caption.configure(justify="left", anchor="w")
                caption.pack(side="left", fill="x", expand=True, pady=px(4))
            else:
                title.pack(fill="x", pady=(px(5), 0))
                caption.pack(fill="x", pady=(px(1), px(5)))
            caption.bind("<ButtonRelease-1>", lambda _event, button=title: button.invoke())
            surface.activate(title)
            surface.grid(row=0, column=column, sticky="nsew", padx=self._column_gap(column, columns))
            title.atlas_surface, title.atlas_caption = surface, caption
            buttons.append(title)
            captions.append(caption)

        def wrap(event):
            for title, caption in zip(buttons, captions):
                limit = max(px(30), event.width // columns - px(14) - (title.winfo_reqwidth() if flat else 0))
                if caption.winfo_pixels(caption["wraplength"]) != limit:
                    caption.configure(wraplength=limit)

        frame.bind("<Configure>", wrap)
        self.stage_cards = buttons
        return buttons

    def _choose_progression_topic(self, key):
        top = self.text.index("@0,0")
        self.progression_topic = "" if key == self.progression_topic else key
        self.details = False
        self.render(top_index=top)

    def _progression_quest(self, stage, language):
        english = language == "en"
        anchor = PROGRESSION_QUEST_ANCHORS[self.stage_index]
        milestones = stage["milestones"]
        color = self.palette["gold"]
        title = display_label(QUEST_STEP_TITLES[anchor], language)
        label = f'{"Next Atlas quest" if english else "Nächste Atlasaufgabe"} · {title}'
        if self.on_check and self.checklist is not None:
            checked = self.checklist["checked"]
            done = sum(bool(checked.get(self._task(line, f"{index}. ")))
                       for index, line in enumerate(milestones, start=1))
            label += f"  ·  {done}/{len(milestones)}"
        label += "  ▾" if self.progression_quest_open else "  ▸"
        card = (label, color, self.progression_quest_open, self._toggle_progression_quest)
        self.progression_quest_card = self._text_cards((card,), 1)[0]
        label = "View quest steps" if english else "Zu den Questschritten"
        if not self.progression_quest_open:
            self._button(self.controls, label, lambda: self._open_progression_quest(anchor))
            return
        self._attach_next()
        with self._detail_block(color):
            switch = self._progression_checklist(stage, "milestones", "", language, ordered=True, defer_switch=True)
            link = self._button(self.text, label + " →", lambda: self._open_progression_quest(anchor))
            self.text.window_create("end", window=link, align="center", padx=self.px(2))
            if switch is not None:
                self.text.window_create("end", window=switch, align="center", padx=self.px(4))
            self.text.insert("end", "\n")

    def _toggle_progression_quest(self):
        top = self.text.index("@0,0")
        self.progression_quest_open = not self.progression_quest_open
        self.render(top_index=top)

    def _progression_sections(self, key, stage, progression, language, tone):
        english = language == "en"
        scope = ("progression", stage["id"], key)
        if key == "entry":
            default = "first-atlas-step" if self.stage_index == 0 else ""
            if default:
                self._website_section_cards("atlas-entry", scope, tone, default=default)
            title = "Playing this tier" if english else "So spielst du diese Stufe"
            self._guide_section(scope, "tier", title, tone, lambda: self._tier_steps(stage), default=default)
            self._website_section_cards("progression", scope, tone, default=default)
            quick = stage.get("quick")
            if quick:
                title = "Gear to farm" if english else "Ausrüstung farmen"
                self._guide_section(scope, "farming", title, tone, lambda: self._line(quick["farm"]),
                                    default=default)
        else:
            title = "Map tactics" if english else "Spielweise"
            self._guide_section(scope, "tactics", title, tone,
                                lambda: self._progression_checklist(stage, "veteran", "", language))
            title = "Tablet slots" if english else "Tafelplätze" if language == "de" else "Tablet-Slots"
            self._guide_section(scope, "slots", title, tone,
                                lambda: self._progression_tablet_slots(progression, language))
            self._website_section_cards("atlas-details", scope, tone)
            title = "Resistance and loot filter" if english else "Widerstände und Beutefilter"
            self._guide_section(scope, "gearing-targets", title, tone,
                                lambda: self._progression_note(progression, "note", language))
            if progression.get("farming"):
                self._button(self.controls, "Bases & iLvl" if english else "Basen & iLvl",
                             self._toggle_farming)

    def _progression_tablet_slots(self, progression, language):
        slots = " · ".join(f'{row["waystone_mods"]} → {row["slots"]}' for row in progression["tablet_slots"])
        self._line(slots, "value", label=self._text("Waystone mods → Tablet slots"), checkable=False)
        self._progression_note(progression, "city_bonus", language)

    def _progression_note(self, progression, field, language):
        full = progression[field]
        short = progression.get("compact_notes", {}).get(field, {}).get(language)
        compact = self._variant_heading("", short, full, ("atlas-progression-note", field), body_tag=None)
        self._line(short if compact else full, task=self._task(full))

    def _progression_checklist(self, stage, field, title, language, *, ordered=False, defer_switch=False):
        original = stage[field]
        compact_key = "compact_milestones" if field == "milestones" else "compact_advanced"
        brief = stage.get(compact_key, {}).get(language, ())
        if len(brief) != len(original):
            brief = original
        use_compact = self._variant_heading(title, brief, original,
                                            ("atlas-progression", stage["id"], field), ordered=ordered,
                                            color_terms=field != "milestones", defer_switch=defer_switch)
        switch = self.deferred_switch
        if not use_compact:
            self._list(original, ordered=ordered)
            return switch
        for index, (canonical, line) in enumerate(zip(original, brief), start=1):
            prefix = f"{index}. " if ordered else "•  "
            self._line(prefix + self._text(line), "list", task=self._task(canonical, prefix))
        return switch

    def select_progression_target(self, anchor):
        anchor = anchor.removeprefix("#")
        topics = {"basis": "entry", "veteran": "advanced"}
        for index, path in enumerate(PROGRESSION_ANCHORS.values()):
            if anchor == path or anchor.startswith(path + "-"):
                self.stage_index = index
                topic = anchor.removeprefix(path + "-")
                if topic in topics:
                    self.progression_topic = topics[topic]
                else:
                    self.progression_quest_open = True
                return
        if anchor == "atlas-start":
            self.stage_index, self.progression_topic = 0, "entry"

    def _open_progression_quest(self, anchor):
        self.select_quest_target(anchor)
        self.on_tab_select("quests")

    def _tier_steps(self, stage):
        quick = stage.get("quick", {})
        short = quick.get("veteran", stage.get("veteran"))
        full = stage["basis"]
        if stage["id"] != "early":
            full = [*quick.get("basis", ()), *full]
        use_compact = self._variant_heading("", short, full, ("progression", stage["id"]))
        if use_compact and isinstance(short, dict):
            for label, tip in short.items():
                self._line(tip, label=self._text(label), label_tag="warning" if label == "Reroll" else "decision")
        else:
            self._list((short if use_compact else full) or ())

    def _toggle_tiers(self):
        self._set("lower_tiers", not self.lower_tiers)

    def _crafting(self, affix_only=False):
        self._web_guide("#guide-crafting")
        data = self.data["crafting"]
        english = self.get_language() == "en"
        color = self.tab_colors.get(self.tab, self.palette["gold"])
        if not affix_only:
            self._view_header("Crafting guides" if english else "Crafting-Guides", color, None, "build")
            self._control_cards([(self._text(label), color, self.craft_view == view,
                                  lambda view=view: self._set("craft_view", view))
                                 for view, label in (("steps", "Crafting Steps"), ("layers", "Special Layers"))])
        fields = FlowRow(self.selectors, bg=self.palette["bg"])
        fields.pack(fill="x", pady=(5, 0))
        if not affix_only and self.craft_view == "layers":
            layers = data["special_layers"]
            self._dropdown("Crafting layer", "layer_index", [item["label"] for item in layers], parent=fields)
            layer = layers[self.layer_index]
            short, full = layer.get("veteran"), layer.get("basis")
            use_compact = self._variant_heading(layer["label"], short, full, ("crafting-layer", layer["id"]),
                                                 body_tag=None)
            self._line((short if use_compact else full) or "")
            if self.details:
                for example in layer["examples"]:
                    self._line(example["label"], "value")
                    self._line(example["text"])
            self._website_sections("crafting")
            self._detail_button("Examples & eligible items")
            return
        slots, builds = data["slots"], data["builds"]
        self._dropdown("Item slot", "slot_index", [item["label"] for item in slots], parent=fields)
        self._dropdown("Build", "build_index", ["All builds"] + [item["label"] for item in builds], parent=fields)
        slot = slots[self.slot_index]
        build = builds[self.build_index - 1] if self.build_index else None
        if not affix_only and self.craft_view == "steps":
            title = f'{self._text(slot["label"])} · {self._text("Crafting Steps")}'
            short, full = slot.get("veteran_craft"), slot.get("basis_craft")
            use_compact = self._variant_heading(title, short, full, ("crafting-steps", slot["id"]), ordered=True)
            self._list((short if use_compact else full) or (), ordered=True)
            if build:
                self._line(build["label"], "heading")
                self._line(build["priorities"], checkable=False)
            self._website_sections("crafting")
            return
        groups = set(build.get("affix_groups", [build["id"]])) if build else set()
        rows = []
        for mod in data["affixes"]:
            if slot["id"] not in mod["slots"] or groups and mod["builds"] and not groups.intersection(mod["builds"]):
                continue
            for group in TIERS.get(mod["id"], []):
                rows.append((mod, group))
        self._website_sections("affixes")
        self._line(data["tier_note"], "muted", checkable=False)
        if build:
            self._line(build["priorities"], "muted")
        if not rows:
            self._line("No curated base affixes for this selection.")
        for mod, group in rows[self.page * 3:(self.page + 1) * 3]:
            self._line(f'{self._text(mod["label"])} · {self._text(mod["side"])}', "item_mod", checkable=False)
            self._line(" / ".join(self._text(source["label"]) for source in group["sources"]) + (
                " · " + self._text(group["restriction"]) if group.get("restriction") else ""), "muted", checkable=False)
            for tier in (group["rows"] if self.lower_tiers else group["rows"][:1]):
                game = f'T{tier["game_tier"]}' if tier.get("game_tier") else self._text("Unverified")
                self._line(f'#{tier["rank"]} · {self._text("In-game tier")} {game} · iLvl {tier["ilvl"]}', "muted", checkable=False)
                self._line(tier["roll"], "item_mod", checkable=False)
            if group.get("count", 3) in (1, 2):
                self._line(f'{group["count"]} {self._text("tiers in pool")}', "muted", checkable=False)
        self._button(self.controls, "Top 3", self._toggle_tiers, self.lower_tiers)
        self._pager(len(rows), 3)

    def _copy(self, pattern, button):
        try:
            self.clipboard_clear()
            self.clipboard_append(pattern)
            button.configure(text=self._text("Copied!"), fg=self.palette["success"])
        except tk.TclError:
            button.configure(text=self._text("Copy failed"), fg=self.palette["danger"])
        previous_job = self.copy_feedback_jobs.pop(button, None)
        if previous_job is not None:
            self.after_cancel(previous_job)

        def reset_feedback():
            self.copy_feedback_jobs.pop(button, None)
            if button.winfo_exists():
                button.configure(text=self._text("Copy"), fg=self.palette["text"])

        self.copy_feedback_jobs[button] = self.after(1600, reset_feedback)

    def _choose_farming_goal(self, index, label):
        if index == self.regex_index:
            self.regex_index = None
            self.render(top_index=self.text.index("@0,0"))
            return
        self.regex_index = index
        self.focus_title = self._text(label)
        self.render()

    def _regexes(self, data, tone):
        for index, item in enumerate(data["regexes"]):
            league = FARM_GOAL_LEAGUES.get(item["id"])
            goal_tone = LEAGUE_VISUALS[league][0] if league else tone
            selected = index == self.regex_index
            if selected:
                self.tablet_goal_index = self.text.index("end-1c")
            card = (self._text(item["label"]), goal_tone, selected,
                    lambda index=index, label=item["label"]: self._choose_farming_goal(index, label),
                    *FARM_GOAL_ART.get(item["id"], (TABLET_ART, "atlas_tablets")))
            self._text_cards((card,), 1)
            if selected:
                self._attach_next()
                with self._detail_block(goal_tone):
                    self._farming_goal_detail(item)
        self._web_guide("#farming-regex")

    def _farming_goal_detail(self, item):
        german = self.get_language() == "de"
        pattern = item.get("pattern_de", "") if german else item["pattern"]
        full = item["tooltip"]
        short = item.get("compact_tooltip", {}).get(self.get_language())
        tag = "warning" if item.get("danger") else None
        use_compact = self._variant_heading(item["label"], short, full, ("tablet-regex", item["id"]), body_tag=tag)
        self._line(short if use_compact else full, tag, checkable=False)
        self._line("German game client" if german else "English game client", "muted", checkable=False)
        self.text.insert("end", pattern + " ", "atlas-query")
        button = self._button(self.text, "Copy", lambda: self._copy(pattern, button),
                              active=True, tone="tablets", disabled=not pattern or query_length(pattern) > LIMIT)
        self.text.window_create("end", window=button, align="center", padx=self.px(5))
        self.text.insert("end", "\n", "atlas-query")
        self._line("Copy a search and paste it into the stash. Read the full modifier lines before opening a map.",
                   "muted", checkable=False)

    def _tablet_filter(self, english):
        p = self.palette
        row = tk.Frame(self.selectors, bg=p["bg"])
        row.pack(fill="x", pady=(0, self.block_gap))
        label = "Find tablet affixes" if english else "Tafel-Affixe suchen"
        tk.Label(row, text=label, anchor="w", bg=p["bg"], fg=p["text"],
                 font=self.make_font(self.ui_font, 9, "bold")).pack(fill="x")
        controls = tk.Frame(row, bg=p["bg"])
        controls.pack(fill="x")
        query = tk.StringVar(row, value=self.tablet_query)
        entry = tk.Entry(controls, textvariable=query, font=self.make_font(self.ui_font, 10),
                         bg=self.card_fill(p["control"]), fg=p["text"], insertbackground=p["text"], relief="flat",
                         highlightthickness=1, highlightbackground=p["edge"], highlightcolor=TABLET_TONE)
        entry.card_backdrop_color = p["control"]

        def search(event=None):
            term = query.get().strip()
            if term != self.tablet_query:
                self._set("tablet_query", term)
            return "break"

        for text, command in (("Clear" if english else "Leeren", lambda: self._set("tablet_query", "")),
                              ("Search" if english else "Suchen", search)):
            control = self._button(controls, text, command)
            control.pack_configure(side="right", padx=(self.px(3), 0))
        entry.pack(side="left", fill="both", expand=True)
        entry.bind("<Return>", search)

    def _tablets(self):
        data = self.data["tablets"]
        language = self.get_language()
        english = language == "en"
        tone = self.tab_colors.get("tablets", TABLET_TONE)
        views = (
            ("regex", "Farming goals" if english else "Farmziele"),
            ("rolls", "Affixes" if english else "Affixe"),
            ("presets", "Strategies" if english else "Strategien"),
        )
        self._control_cards([(label, tone, self.tablet_view == view, lambda view=view: self._set("tablet_view", view))
                             for view, label in views])
        if self.tablet_view == "regex":
            self._regexes(data, tone)
            return
        label = "Tablet guide on website ↗" if english else "Tafeln im Web ↗"
        self._web_guide("guide-tablets", label=label)
        if self.tablet_view == "rolls":
            types = data["types"]
            self._dropdown("Tablet type", "tablet_index", [item["label"] for item in types])
            self._tablet_filter(english)
            tablet = types[self.tablet_index]
            pool = next((item for item in types if item["id"] == tablet.get("shared_type")), tablet)
            full = tablet["tip"]
            short = tablet.get("compact_tip", {}).get(language)
            icon_id = "generic" if tablet["id"] in {"irradiated", "basic"} else tablet["id"]
            artwork = f"{TABLET_ART_ROOT}/tablet-{icon_id}.webp"
            with self._detail_block(tone):
                use_compact = self._variant_heading(tablet["label"], short, full, ("tablet-type", tablet["id"]),
                                                    art=artwork)
                self._line(short if use_compact else full, checkable=False)
            roll_key = "roll_de" if language == "de" else "roll"
            affixes = pool["affixes"]
            words = self.tablet_query.casefold().split()
            if words:
                def matches(mod):
                    fields = [mod.get(key, "") for key in ("label", "roll_de", "roll", "rank", "side", "note")]
                    haystack = " ".join((*fields, *(self._text(field) for field in fields))).casefold()
                    return all(word in haystack for word in words)
                affixes = [mod for mod in affixes if matches(mod)]
            if not affixes:
                self._line("No matching affixes." if english else "Keine passenden Affixe.", "muted", checkable=False)
            visible = affixes[self.page * 4:(self.page + 1) * 4]
            for mod in visible:
                with self._detail_block(tone):
                    self._tablet_affix_row(tablet, mod, roll_key, english)
            self._pager(len(affixes), 4)
            return
        presets = data["presets"]
        if self.details:
            crafting = data["crafting"]
            short, full = crafting.get("veteran"), crafting.get("basis")
            with self._detail_block(tone):
                use_compact = self._variant_heading("Tablet crafting", short, full, ("tablet-crafting",), ordered=True)
                self._list((short if use_compact else full) or (), ordered=True)
                self._line(crafting["caveat"], "warning")
        else:
            for index, preset in enumerate(presets):
                if not self._tablet_preset_available(preset):
                    continue
                selected = index == self.preset_index
                card = (self._text(preset["label"]), tone, selected,
                        lambda index=index: self._choose_tablet_strategy(index),
                        *FARM_STRATEGY_ART.get(preset["id"], (TABLET_ART, "atlas_tablets")))
                if selected and preset["id"] == "ritual-farming" and self.focus_title == card[0]:
                    self.guide_section_index = self.text.index("end-1c")
                self._text_cards((card,), 1)
                if selected:
                    self._attach_next()
                    self._tablet_strategy_detail(data, preset, tone)
            # The general rules behind every strategy, folded below the list.
            language = self.get_language()
            self._guide_section(("tablets",), "rules", display_label(TABLET_RULES_TITLE, language), tone,
                                lambda: self._tablet_rules(language))
        self._detail_button("Tablet crafting")

    def _tablet_rules(self, language):
        for rule in TABLET_RULES:
            self._line("•  " + display_label(rule, language), "list", checkable=False)

    def _tablet_affix_row(self, tablet, mod, roll_key, english):
        self._line(mod.get(roll_key, mod["roll"]), "atlas-affix-title", checkable=False)
        meta = " · ".join((self._text(mod["rank"]), self._text(mod["side"]), f'Max. {mod["max_roll"]}'))
        self._line(meta, "muted", checkable=False)
        if mod["note"]:
            key = tablet["id"], mod["id"]
            expanded = key == self.tablet_affix_note
            label = ("Note" if english else "Hinweis") + (" ▾" if expanded else " ▸")
            button = self._button(self.text, label, lambda: self._toggle_tablet_affix_note(key), active=expanded)
            button.configure(padx=self.px(4), pady=self.px(1))
            self.text.insert("end-2c", " ", "muted")
            self.text.window_create("end-2c", window=button, align="center", padx=self.px(4))
            if expanded:
                self._line(mod["note"], "atlas-affix-note", checkable=False)

    def _toggle_tablet_affix_note(self, key):
        self.tablet_affix_note = None if key == self.tablet_affix_note else key
        self.render(top_index=self.text.index("@0,0"))
        if self.tablet_affix_note and (note := self.text.tag_ranges("atlas-affix-note")):
            self.scroll_target_job = self.after_idle(self._scroll_to_target, note[0], True)

    def _choose_tablet_strategy(self, index):
        self.preset_index = None if index == self.preset_index else index
        preset = self.data["tablets"]["presets"][index]
        if self.preset_index is not None and preset["id"] == "ritual-farming":
            self.focus_title = self._text(preset["label"])
        self.render(top_index=self.text.index("@0,0"))

    def _tablet_preset_available(self, preset):
        return not preset.get("experimental") or self.allow_experimental()

    def _tablet_strategy_detail(self, data, preset, tone):
        if preset["id"] == "ritual-farming":
            self.ritual_setup.render(self, self.data, preset, tone)
            return
        english = self.get_language() == "en"
        scope = ("tablet-preset", preset["id"])
        with self._detail_block(tone):
            self._line(preset["setup"], checkable=False)
        if sections := preset.get("sections"):
            for section in sections:
                key = section["id"]
                self._guide_section(scope, key, section["label"], tone,
                                    lambda section=section, key=key: self._tablet_strategy_steps(section, (*scope, key)))
        else:
            self._guide_section(scope, "steps", "Step by step" if english else "Ablauf", tone,
                                lambda: self._tablet_strategy_steps(preset, scope))
        title = "Affix priorities" if english else "Affix-Prioritäten"
        self._guide_section(scope, "priorities", title, tone, lambda: self._tablet_strategy_affixes(data, preset))
        self._website_section_cards("tablets", scope, tone)

    def _tablet_strategy_steps(self, section, scope):
        short, full = section.get("veteran"), section.get("basis")
        use_compact = self._variant_heading("", short, full, scope)
        self._list((short if use_compact else full) or ())

    def _tablet_strategy_affixes(self, data, preset):
        all_affixes = {mod["id"]: mod for item in data["types"] for mod in item["affixes"]}
        for id_ in preset["priorities"]:
            self._line("•  " + self._text(all_affixes[id_]["label"]), "list", checkable=False)

    def _device(self):
        language = self.get_language()
        english = language == "en"
        progression = self.data["progression"]
        tablets = self.data["tablets"]
        tone = self.tab_colors.get("device", self.palette["gold"])
        regexes = {item["id"]: item for item in tablets["regexes"]}
        types = {item["id"]: item for item in tablets["types"]}
        goals = [goal for goal in DEVICE_GOALS if goal[0] in regexes and goal[1] in types]
        if not goals:
            self._line("No Map Device goals available." if english else "Keine Farmziele verfügbar.", "muted",
                       checkable=False)
            return
        goal_id, type_id, affix_id, preset_id = next((goal for goal in goals if goal[0] == self.device_goal), goals[0])
        tablet = types[type_id]
        affix = next((mod for mod in tablet["affixes"] if mod["id"] == affix_id), None)
        preset = next((item for item in tablets["presets"] if item["id"] == preset_id), None)

        def goal_tone(ident):
            league = FARM_GOAL_LEAGUES.get(ident)
            return LEAGUE_VISUALS[league][0] if league else tone

        self._line(display_label(DEVICE_TEXT["intro"], language), "muted", checkable=False)
        self._line(display_label(DEVICE_TEXT["goal"], language), "heading", color_terms=False, glossary=False)
        labels = [self._text(regexes[ident]["label"]) for ident, *_ in goals]
        # Icons sit beside the goal where two columns fit, otherwise above it.
        columns = self._word_columns(labels, 3, reserve=self.px(30))
        stacked = columns < 2
        self.device_goal_cards = self._text_cards(
            [(label, goal_tone(ident), ident == goal_id, lambda ident=ident: self._set_device("device_goal", ident),
              *FARM_GOAL_ART.get(ident, (TABLET_ART, "atlas_tablets"))) for label, (ident, *_) in zip(labels, goals)],
            self._word_columns(labels, 3) if stacked else columns, stacked=stacked)
        effect = (f'{self._text(affix["label"])} · {self._text(affix["rank"])}' if affix
                  else self._text(regexes[goal_id]["label"]))
        self._device_slots(progression, tablet, effect, goal_tone(goal_id), language)
        # Searches, strategies and Waystone dangers are on the Tablets tab. The footer leads there.
        self._button(self.controls, display_label(DEVICE_TEXT["affixes"], language),
                     lambda: self._open_tablet_affixes(type_id))
        if preset and self._tablet_preset_available(preset):
            self._button(self.controls, display_label(DEVICE_TEXT["strategy"], language),
                         lambda: self._open_tablet_strategy(preset_id))
        self._web_guide("guide-tablets", label="Tablet guide on website ↗" if english else "Tafeln im Web ↗")

    def _device_slots(self, progression, tablet, effect, tone, language):
        rows = progression["tablet_slots"]
        self.device_mods = max(0, min(self.device_mods, len(rows) - 1))
        regular = rows[self.device_mods]["slots"]
        most = max(row["slots"] for row in rows)
        self._line(display_label(DEVICE_TEXT["mods"], language), "heading", color_terms=False, glossary=False)
        self.device_mod_cards = self._text_cards(
            [(row["waystone_mods"], tone, index == self.device_mods,
              lambda index=index: self._set_device("device_mods", index)) for index, row in enumerate(rows)], len(rows))
        # The City map switch belongs to the mod count above, so it keeps the small gap.
        self._attach_next()
        city = (display_label(DEVICE_TEXT["city"], language), tone, self.device_city,
                lambda: self._set_device("device_city", not self.device_city), None,
                "checked" if self.device_city else "checkbox")
        self.device_city_card = self._text_cards((city,), 1)[0]
        # Industrial Improvements adds a fourth slot only when all regular slots are open.
        filled = regular + (1 if self.device_city and regular == most else 0)
        self._line(f'{display_label(DEVICE_TEXT["slots"], language)} · {filled}/{most + 1}', "heading",
                   color_terms=False, glossary=False)
        muted = self.palette["muted"]
        icon = "generic" if tablet["id"] in {"irradiated", "basic"} else tablet["id"]
        cards = []
        for number in range(1, most + 2):
            if number <= filled:
                cards.append((f'{number} · {self._text(tablet["label"])}\n{effect}', tone, True,
                              lambda: self._open_tablet_affixes(tablet["id"]),
                              f"{TABLET_ART_ROOT}/tablet-{icon}.webp", "atlas_tablets"))
            elif number <= most:
                index = next(index for index, row in enumerate(rows) if row["slots"] >= number)
                label = display_label(DEVICE_TEXT["locked"], language).format(mods=rows[index]["waystone_mods"])
                cards.append((f"{number} · {label}", muted, False,
                              lambda index=index: self._set_device("device_mods", index), None, "locked"))
            else:
                key = "city_slot" if regular == most else "city_needs"
                label = display_label(DEVICE_TEXT[key], language).format(count=most)
                cards.append((f"{number} · {label}", muted, False,
                              lambda: self._open_city_slot(len(rows) - 1), None, "locked"))
        width = self.text.winfo_width()
        self.device_slot_cards = self._text_cards(cards, 4 if width > 1 and width // 4 >= self.px(150) else 2,
                                                  bold=False)

    def _widest_word(self, font, labels):
        return max((int(self.tk.call("font", "measure", font, word)) for label in labels for word in label.split()),
                   default=0)

    def _word_columns(self, labels, columns, *, font=None, reserve=0):
        """Use fewer columns when a single word would otherwise be split inside a card."""
        width = self.text.winfo_width()
        if width <= 1:
            width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
        font = font or self.make_font(self.ui_font, 10, "bold")
        widest = max((int(self.tk.call("font", "measure", font, word)) for label in labels for word in label.split()),
                     default=0)
        while columns > 1 and width // columns - self.px(32) - reserve < widest:
            columns -= 1
        return columns

    def _set_device(self, field, value):
        top = self.text.index("@0,0")
        setattr(self, field, value)
        self.render(top_index=top)

    def _open_city_slot(self, mods):
        top = self.text.index("@0,0")
        self.device_city, self.device_mods = True, mods
        self.render(top_index=top)

    def _open_tablet_affixes(self, type_id):
        types = self.data["tablets"]["types"]
        self.tablet_index = next((index for index, item in enumerate(types) if item["id"] == type_id), 0)
        self.tablet_view, self.tablet_query, self.tablet_affix_note = "rolls", "", None
        self.on_tab_select("tablets")

    def _open_tablet_strategy(self, preset_id):
        presets = self.data["tablets"]["presets"]
        self.preset_index = next((index for index, item in enumerate(presets) if item["id"] == preset_id), None)
        self.tablet_view, self.tablet_query = "presets", ""
        self.on_tab_select("tablets")

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("schema_version") == 1 and all(key in data for key in ("progression", "crafting", "tablets")):
                self.data = data
        except (OSError, ValueError, AttributeError):
            self.data = None

    def invalidate(self):
        self.rendered_mode = None

    def set_encounter(self, encounter):
        if encounter != self.encounter:
            self.encounter = encounter
            if not encounter and self.tab == "boss":
                self.tab = "progression"
            self.invalidate()

    def _boss(self):
        if not self.encounter:
            self.tab = "progression"
            self._progression()
            return
        language = self.get_language()
        if self.embedded_navigation:
            label = "← Back to Atlas" if language == "en" else "← Zurück zum Atlas"
            self._button(self.selectors, label, lambda: self._set("tab", "progression"))
        translation = self.encounter.get("de", {}) if language == "hybrid" else self.encounter.get(language, {})
        if language == "hybrid":
            translation = {key: value for key, value in translation.items() if key != "name"}
        boss = {**self.encounter, **translation}
        self._line(boss["name"], "heading")
        with self._detail_block(self.tab_colors.get("boss", self.palette["danger"])):
            self._line(ui_text("Angriffe & Phasen", language), "warning")
            self._line(boss["cue"], label=ui_text("Signal", language))
            self._line(boss["response"], label=ui_text("Reaktion", language), label_tag="response")
            if boss.get("window"):
                self._line(boss["window"], label=ui_text("Konter", language), label_tag="response")
            self._line()
            self._line(ui_text("Fundort", language), "heading")
            for zone in boss["areas"]:
                url = boss.get("areaUrl")
                if url:
                    if language == "de":
                        url = url.replace("poe2db.tw/us/", "poe2db.tw/de/")
                    self._button(self.controls, area_label(zone, language) + " ↗",
                                 lambda url=url: webbrowser.open(url)).configure(fg=self.palette["gold"])
                else:
                    self._line(area_label(zone, language))
        self._button(self.controls, ui_text("Quellen", language),
                     lambda: webbrowser.open(boss["source"])).configure(fg=self.palette["muted"])

    def _scroll_extent(self, first, last):
        self._schedule_reader_decoration()
        footer_height = self.control_buttons.winfo_reqheight()
        if self.scrollbar.winfo_manager():
            footer_height = max(footer_height, self.scrollbar.winfo_reqheight())
        # A stale viewport from the preceding geometry pass would toggle the inline arrows again.
        if not self.winfo_ismapped() or self.controls.winfo_height() == footer_height:
            self.scrollbar.extent(first, last)
        if self.on_view_change:
            self.on_view_change()
        self._schedule_fit()

    def _schedule_fit(self, event=None):
        if not self.fit_height or self.fit_job is not None:
            return
        if self.layout_pending:
            self.fit_job = self.after(self.layout_pending, self._queue_fit)
        else:
            self._queue_fit()

    def _queue_fit(self):
        self.fit_job = self.after_idle(self._fit)

    @property
    def covering(self):
        return self.cover is not None and bool(self.cover.winfo_manager())

    def _cover_content(self):
        delay = self.layout_delay()
        if not delay:
            return
        if self.cover is None:
            self.cover = tk.Frame(self, bd=0, highlightthickness=0)
        self.cover.configure(bg=self.palette["bg"])
        self.cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.cover.lift()
        if self.cover_job is not None:
            self.after_cancel(self.cover_job)
        self.cover_deadline = time.monotonic() + ATLAS_COVER_LIMIT_MS / 1000
        self.cover_signature = None
        self.cover_stable = 0
        self.cover_job = self.after(delay, self._uncover_when_arranged)

    def _uncover_when_arranged(self):
        self.cover_job = None
        # Fitting the HUD height shows more lines, whose embedded cards are created only then.
        signature = (self.winfo_toplevel().winfo_height(), self.text.winfo_width(), self.text.winfo_height(),
                     len(self.text.window_names()))
        # Hiding the scroll arrows can still enlarge the reader after one quiet poll.
        self.cover_stable = self.cover_stable + 1 if signature == self.cover_signature else 0
        self.cover_signature = signature
        settled = self.cover_stable >= 2
        waiting = time.monotonic() < self.cover_deadline
        if waiting and (not settled or self.fit_job is not None or self.variant_resize_job is not None
                        or self.scroll_target_job is not None or self._arrangement_pending()):
            self.cover_job = self.after(ATLAS_COVER_POLL_MS, self._uncover_when_arranged)
            return
        self.cover.place_forget()

    def _arrangement_pending(self):
        if self.text.winfo_height() < self.text.winfo_reqheight():
            # The reader is squeezed while a new HUD height propagates.
            return True
        stack = [self]
        while stack:
            current = stack.pop()
            for child in current.winfo_children():
                manager = child.winfo_manager()
                if not manager or child is self.cover:
                    continue
                if manager == "text" and not child.winfo_ismapped():
                    # Embedded windows outside the visible lines stay unmapped.
                    if current.bbox(child) is None:
                        continue
                    return True
                if not child.winfo_ismapped() or child.winfo_height() <= 1 < child.winfo_reqheight():
                    return True
                stack.append(child)
        return False

    def destroy(self):
        if self.reader_decoration_job is not None:
            self.after_cancel(self.reader_decoration_job)
        if self.variant_resize_job is not None:
            self.after_cancel(self.variant_resize_job)
            self.variant_resize_job = None
        if self.fit_job is not None:
            self.after_cancel(self.fit_job)
            self.fit_job = None
        if self.scroll_target_job is not None:
            self.after_cancel(self.scroll_target_job)
            self.scroll_target_job = None
        if self.cover_job is not None:
            self.after_cancel(self.cover_job)
            self.cover_job = None
        for job in self.copy_feedback_jobs.values():
            self.after_cancel(job)
        self.copy_feedback_jobs.clear()
        super().destroy()

    def _fit(self):
        self.fit_job = None
        settled = self.layout_pending
        self.layout_pending = 0
        if not self.winfo_ismapped():
            return
        if self.fit_height:
            pixels = self.text.tk.call(str(self.text), "count", "-update", "-ypixels", "1.0", "end")
            if pixels:
                # Measure the controls independently of the current viewport height. During a
                # resize, the toplevel and its packed children can report different layout passes.
                controls = tuple(widget for widget in (self.nav, self.selectors, self.controls) if widget.winfo_manager())
                # The previous viewport can still have scroll arrows at this point.
                footer = self.control_buttons.winfo_reqheight()
                chrome = footer + sum(widget.winfo_reqheight() for widget in controls if widget is not self.controls)
                for widget in (*controls, self.text.master):
                    padding = widget.pack_info()["pady"]
                    chrome += sum(padding) if isinstance(padding, tuple) else 2 * int(padding)
                text_padding = int(self.text.cget("pady")) + int(self.text.cget("highlightthickness"))
                text_height = pixels + 2 * text_padding
                # The reader frame and the controls share one layout pass, the text inside lags behind.
                # Mixing both counted the arrow row twice: the arrows vanished and came back endlessly.
                arrow_space = max(0, self.controls.winfo_height() - footer)
                if self.scrollbar.winfo_manager() and self.text.master.winfo_height() + arrow_space >= text_height:
                    self.scrollbar.grid_remove()
                self.fit_height(chrome + text_height)
        if settled and self.on_view_change:
            self.on_view_change()

    def _focus_search_result(self):
        title = self.focus_title
        if not title:
            return
        for section in self.data.get("website_sections", ()):
            if title not in section["title"].values():
                continue
            placement = section["placement"]
            if placement == "atlas-details":
                self.progression_topic = "advanced"
            elif placement == "atlas-entry":
                self.stage_index, self.progression_topic = 0, "entry"
            elif placement == "progression":
                self.progression_topic = "entry"
            elif placement == "tablets":
                self.tablet_view = "presets"
                if self.preset_index is None:
                    self.preset_index = 0
                preset = self.data["tablets"]["presets"][self.preset_index]
                self.guide_sections[("tablet-preset", preset["id"])] = section["id"]
            if placement in ("atlas-entry", "progression", "atlas-details"):
                stage = self.data["progression"]["stages"][self.stage_index]
                self.guide_sections[("progression", stage["id"], self.progression_topic)] = section["id"]
            return

        crafting = self.data["crafting"]
        tablets = self.data["tablets"]
        selectors = {
            "progression": (("stage_index", self.data["progression"]["stages"], {}),),
            "crafting": (("slot_index", crafting["slots"], {"craft_view": "steps"}),
                         ("layer_index", crafting["special_layers"], {"craft_view": "layers"})),
            "tablets": (("tablet_index", tablets["types"], {"tablet_view": "rolls"}),
                        ("preset_index", tablets["presets"], {"tablet_view": "presets"}),
                        ("regex_index", tablets["regexes"], {"tablet_view": "regex"})),
        }
        for field, rows, view in selectors.get(self.tab, ()):
            for index, row in enumerate(rows):
                if field == "preset_index" and not self._tablet_preset_available(row):
                    continue
                if self._text(row["label"]) == title:
                    setattr(self, field, index)
                    for key, value in view.items():
                        setattr(self, key, value)
                    self.page = 0
                    return

    def render(self, *, scroll=0, top_index=None):
        if self.variant_resize_job is not None:
            self.after_cancel(self.variant_resize_job)
            self.variant_resize_job = None
        self.variant_content_width = None
        if self.fit_job is not None:
            self.after_cancel(self.fit_job)
            self.fit_job = None
        self.layout_pending = self.layout_delay() if self.fit_height else 0
        self._cover_content()
        if self.scroll_target_job is not None:
            self.after_cancel(self.scroll_target_job)
            self.scroll_target_job = None
        self._configure_gaps()
        self.rendered_mode = self.mode
        self.rendered_compact = self.default_compact
        self.rendered_language = self.get_language()
        self.rendered_tab = self.tab
        for parent in (self.selectors, self.control_buttons):
            for child in parent.winfo_children():
                child.destroy()
        accent = self.tab_colors.get(self.tab, self.palette["gold"])
        heading = self.palette["gold"] if self.tab == "progression" else accent
        # Endgame pages keep the reader see-through: only cards, buttons and detail blocks carry a surface.
        see_through = self.tab in {*ATLAS_TABS, "boss"}
        modern = see_through or self.tab == "crafting"
        self.scrollbar.colors(self.palette["control"], self.palette["gold"])
        self.text.tag_configure("heading",
                                foreground=heading if self.color_headings else self.palette["text"],
                                background=self.card_fill(mix_color(self.palette["control"], accent, 0.18))
                                if self.tint_sections and not modern else "")
        self.text.tag_configure("decision", foreground=accent if self.color_headings else self.palette["text"])
        self.text.tag_configure("atlas-card-line", background=self.card_fill(mix_color(self.palette["control"], accent, 0.08))
                                if self.tint_sections else "")
        surface = self.palette["bg"] if see_through else self.reader_surface
        self.text.configure(state="normal", bg=surface, highlightthickness=0 if modern else self.card_border)
        self.progression_cards.clear()
        self.quest_categories.clear()
        self.quest_choices.clear()
        self.card_grids.clear()
        self.detail_backgrounds.clear()
        self.detail_surfaces.clear()
        self.detail_inset = self.detail_right = self.detail_depth = 0
        self.detail_tag_names = None
        self.guide_section_index = ""
        self.tablet_goal_index = ""
        for window in self.text.window_names():
            self.text.nametowidget(str(window)).destroy()
        self.text.delete("1.0", "end")
        self.quest_steps.clear()
        self.quest_detail_index = ""
        if self.data is None:
            self._load()
        if self.data is None:
            self._line("Atlas data could not be loaded.", "warning")
            self._button(self.controls, "Retry", self.render)
        else:
            if self.preset_index is not None and not self._tablet_preset_available(
                    self.data["tablets"]["presets"][self.preset_index]):
                self.preset_index = None
            self._focus_search_result()
            if self.embedded_navigation:
                self._render_tabs()
            {
                "progression": self._progression, "crafting": self._crafting,
                "affixes": lambda: self._crafting(affix_only=True),
                "tablets": self._tablets, "boss": self._boss, "quests": self._quests,
                "device": self._device,
            }[self.tab]()
        if self.selectors.winfo_children():
            self.selectors.pack(before=self.text.master, fill="x")
        else:
            self.selectors.pack_forget()
        spacer = "block-gap" in self.text.tag_names("end-2c")
        self.text.delete("end-2c", "end-1c")
        if spacer:
            # The last line of the reader stays: as the closing spacer it keeps the block gap
            # instead of a full empty line at the end of the page.
            self.text.tag_add("block-gap", "end-1c")
        self.text.configure(state="disabled")
        target, self.focus_title = self.focus_title, None
        index = self.guide_section_index or (
            self.text.search(target, "1.0", stopindex="end", nocase=True) if target else "")
        if target and self.tablet_goal_index:
            index = self.tablet_goal_index
        quest_jump = self.tab == "quests" and self.quest_jump
        if quest_jump:
            index = self.quest_steps.get(self.quest_step, self.quest_detail_index)
            self.quest_jump = False
        self._fit_card_grids()
        if index and (quest_jump or self.guide_section_index or self.tab == "tablets" and self.tablet_view == "regex"):
            self.scroll_target_job = self.after_idle(self._scroll_to_target, index)
        elif index or top_index:
            self.text.yview(index or top_index)
        else:
            self.text.yview_moveto(scroll)
        self.control_buttons.reflow()
        self._schedule_fit()

    def _scroll_to_target(self, index, ensure_visible=False):
        self.scroll_target_job = None
        # A newly displayed group can still be resizing its embedded Tk windows.
        self.text.update_idletasks()
        if not self.text.winfo_exists() or self.scroll_target_job is not None:
            return
        if ensure_visible:
            self.text.see(index)
        else:
            self.text.yview(index)
        self._schedule_reader_decoration()
