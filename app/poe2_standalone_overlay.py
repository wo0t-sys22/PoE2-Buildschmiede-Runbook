"""Buildschmiede Runbook for campaign, builds, Atlas, and search."""

from __future__ import annotations

import sys

if __name__ == "__main__" and sys.argv[1:] == ["--atlas-read"]:
    # The installed program as its own helper: it reads one picture of the Atlas tree, without the Runbook around it.
    from poe2_atlas_reader import main as read_atlas

    raise SystemExit(read_atlas())
if __name__ == "__main__" and sys.argv[1:2] == ["--browser"]:
    from poe2_browser_window import run as run_browser

    run_browser(sys.argv[2:])

from contextlib import nullcontext
from functools import lru_cache, partial
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk
import webbrowser
from threading import Lock, Thread
from weakref import WeakSet

import poe2_hud_stream as hud_stream
import poe2_lexicon
import server
from poe2_affix_ui import AffixBrowser
from poe2_build_pages_ui import info_mark
from poe2_crafting_helper import CraftingHelperState
from poe2_build_import_interface import (BuildImportStore, bundled_plans, copied_code, guide_address, guide_build,
                                        guide_sources, import_plans, import_problem, import_text, known_guide,
                                        plan_from_guide)
from poe2_companion_ui import CompanionPanel, carried_build_checks, load_companion
from poe2_boss_clips import BossClipStore
from poe2_map_tips import MapTips
from poe2_map_tips_ui import map_title, open_map_card
from poe2_atlas_tree import PREFERENCE as ATLAS_TREE_PREFERENCE
from poe2_atlas_tree_ui import TREE_TONE as ATLAS_TREE_TONE
from poe2_endgame_atlas_ui import ATLAS_TAB_ALIASES, ATLAS_TABS, EndgamePanel
from poe2_experience import (DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, EXTRAS, EXTRAS_ON, FOCUS_MODES, UNLOCK_MARK,
                             capsules_on, chosen_extras, chosen_hud_tabs, experience_allows, extra_on, focus_detail_mode, hud_tab_on,
                             moved_price_view, saved_experience, unlocked_experience)
from poe2_feedback import SUPPORT_URL, feedback_url
from poe2_focus_route import GEONOR, act_one_focus_area, focus_view, focus_zone_key
from poe2_farm_steps import whole_words, word_pieces
from poe2_gif import AnimatedGif, preview_size
from poe2_hud_bubble import DIAMETER as BUBBLE_DIAMETER, HudBubble
from poe2_hud_capsules import CapsuleCard, ClockCapsule, LevelCapsule, TimeCapsule, clock_text, widest_time
from poe2_hud_icons import hud_icon
from poe2_round_art import (check_box, check_box_image, disc, disc_icon, fold_disc, progress_ring, set_hard_edges,
                            spaced)
from poe2_atlas_looks import TREE_ART, WORDS, wrap_lines
from poe2_market import MarketStore
from poe2_money import money_art, money_spans
from poe2_mod_icons import sign_icon
from poe2_note_format import NoteFormat, tasks
from poe2_notes import ImageViewer, NoteContent, NoteImages, NotesStore
from poe2_overlay_controls import (
    BackgroundMirror, ClickTargets, FlowRow, GuideAreaTitle, GuideNotesText, InputRegion, RoundBar, RoundedSurface,
    RoundButton, ScrollArrows, TouchpadWheel, WHEEL_EVENTS, arc_rect_points, bind_split, children_in_view,
    defer_tk_finalizers, free_unused_pictures, patch_badge, round_corners, round_off, set_command, split_patch, square_corners,
)
from poe2_overlay_layout import HUD_MIN_SIZE, HUD_SIZE, ICON_BOOST, TEXT_SIZE_PREF, OverlayLayout, text_size
from poe2_overlay_lookup import (
    AFFIX_TIPS, CATEGORIES, atlas_map_entry, editorial_entries, faq_entry, favorite_key, lineage_support_entries, make,
    published_terms,
)
from poe2_overlay_theme_art import (
    BUILD_TOPIC_ACCENTS, CLASSIC, CHRISTMAS_MOTIF, card_color, mix_color, paint_christmas_ornaments, paint_header,
    paint_rule, status_color,
)
from poe2_regex_ui import RegexState
from poe2_second_character import answered_characters, saved_steps, steps_of_another, with_account_unlocks
from poe2_speedrun import area_segment, elapsed as timer_elapsed
from poe2_speedrun_hud import SpeedrunHUD
from poe2_lexicon import league_guides, lineage_sources, merge_published_lexicon
from poe2_lexicon_ui import LEAGUE_VISUALS, LexiconBrowser, league_visual
from poe2_build_art import build_icon
from poe2_overlay_version import (APP_NAME, BUILD, BUILD_LABEL, DISPLAY_LABEL, INSTALLED_BUILD, PACKAGE_CHANNEL,
                                  VERSION, news_release)
from poe2_companion_update import UpdateError, check_for_update, release_label, stage_setup, verified_setup
from poe2_r18_features import PALETTE, hud_check_id, hub_kind
from poe2_r18_features import (ITEM_COLORS, TERM_CATALOG, item_and_route_names, term_aliases, term_key,
                                term_matches, whole_names)
from poe2_language import (LANGUAGES, CATALOG, area_label, ui_text, boss_text, display_label, guide_edit,
                           guide_edit_roles)
from poe2_r18_panel import show_checklist
from poe2_hotkeys import (HIDEOUT_ACTION, ITEM_CHECK_ACTION, ITEM_CHECK_OLD_DEFAULT, ITEM_COPY_ACTION,
                          ITEM_COPY_ANSWER_WAIT, ITEM_COPY_WAIT, BUBBLE_ACTION,
                          PRICE_CLOSE_ACTION, RUNESHAPE_ACTION, SEARCH_FOCUS_ACTION, copied_text,
                          hotkey_binding, is_pad_binding, HotkeyRegistrationError, OWN_BOOK_KEY, RUNBOOK_KEY_ACTIONS,
                          RUNBOOK_KEY_KNOWN, RUNBOOK_KEYS_BEFORE, RUNBOOK_KEYS_TOGETHER,
                          SECOND_RUNBOOK_ACTION, arranged_keys, default_hotkeys, keys_apart, option_action,
                          runbook_bindings, runbook_key_does_all, runbook_key_upgrade, saved_hotkeys,
                          shared_runbook_key, timer_bindings)
from poe2_hotkeys import ITEM_FILTER_ACTION
from poe2_website_content import ContentError, WebsiteContent, merge_builds
from poe2_website_tips import KEPT as KEPT_TIPS, WebsiteTips, tip_text, tip_url
from poe2_term_tooltip import TermTooltips
from poe2_term_links import link_index, link_spans
from poe2_browser_page import FILTERBLADE, BrowserPage, page_open
from poe2_tool_dock import DockTabs, is_docked
from poe2_tools import TOOLS, findable as findable_tool, tool_hint
from poe2_trade_panel import on_stream as trade_panel_on_stream
from poe2_trade_site import note_copied_item
from plattform import (IS_WINDOWS, create_native_overlay, frame_offset, frame_origin, place_window,
                       register_bundled_fonts, send_command, set_app_id, window_origin)
from poe2_files import replace_file


from poe2_settings_catalog import SETTINGS_TABS
from poe2_settings_dialog import SettingsDialogMixin
from poe2_ssf import apply_ssf
from poe2_start_watch import StartWatch
from poe2_onboarding_ui import OnboardingMixin
from poe2_earlier_runs import EarlierRunsMixin
from poe2_market_view import MarketViewMixin
from poe2_beginner_view import PAGES_OF_ITS_OWN, BeginnerViewMixin
from poe2_lookup_view import LookupViewMixin, button_text_width, tk_lines
from poe2_campaign_bonuses import CAMPAIGN_BONUS_PAGE
from poe2_campaign_view import CampaignViewMixin
from poe2_hideout_view import HideoutViewMixin
from poe2_well_endgame_view import WellEndgameMixin
from poe2_overlay_base import (
    ACTIVE_BG, ATLAS_FILE, ATLAS_TABLET_TONE, ATLAS_WAYSTONE_TONE, BASE_DIR, BOSS_MARKER, BRAND_IMAGES, BRAND_URL,
    BUILD_LAYOUT_SETTLE_MS, CARD_ACCENTS, CARD_BACKGROUNDS, CARD_RADIUS, CARD_TRANSLUCENT_OPACITY, COLOR_INTENSITY,
    PILL_RADIUS,
    COMPANION_FILE, DANGER, DATA_DIR, DEFAULT_FONT_STYLE, DEFAULT_THEME, DESKTOP_RESIZE_SETTLE_MS,
    DETAILED_DEFAULT_ZOOM, ENDGAME_READER_PAGES, ENDGAME_TOOL_ALIASES, ERROR_LOG, ERROR_LOG_LIMIT, FONT_STYLES,
    GAMEPLAY_TITLE, GOLD, GUIDE_BLUE, GUIDE_CHECK_SECONDS, GUIDE_SECTIONS, HUD_COLLAPSED_RED, HUD_HEIGHT_LIMIT, HUD_ICON_ART, HUD_LAYOUTS,
    HUD_QUICK, HUD_TABS, HUD_UNLOCK_REMINDER_SECONDS, INFO, LEGACY_RED_GREEN_THEME, LEXICON_ROLE_COLORS,
    LEXICON_TERM_COLORS, LIVE_TRACKER_FEEDBACK_MS, LOOKUP_TOOL_TITLES, MENU_BACKGROUNDS, MENU_LAYOUT_SETTLE_MS,
    MENU_TRANSLUCENT_OPACITY, MODE_LABELS, MUTED, OBJECTIVE_INSET, OPTIONAL, PANEL_VISIBILITY_MODES,
    PREVIEW_BG, PageTab, QUEST, ROLE_COLORS, ROUTE_RETIRE_MS, ROUTE_STAGE_LIMIT_MS, ROUTE_STAGE_POLL_MS,
    ROUTE_WHEEL_LATCH_S, SEARCH_BAR_SECTIONS, SEARCH_FOCUS_CHECK_MS, SEARCH_FOCUS_GRACE_S, SEARCH_WARMUP_DELAY_MS,
    SECTION_PALETTES, SUCCESS, TEXT, THEMES, THEME_APPEARANCE, TITLE, TOP_BAR_EDGES, TRACKER_TOPICS,
    TRANSPARENT, UPDATE_CHECK_SECONDS,
    NAV_GAP, VERTICAL_ICON_ROW, VERTICAL_ICON_WIDTH, VERTICAL_NAV_COLUMNS, VERTICAL_NAV_ROW, VERTICAL_NAV_TILE,
    VERTICAL_PAGE_HEIGHTS, VERTICAL_SHELL_PADDING, WHEEL_SETTLE_MS, area_clues, campaign_focus_xp_tip, campaign_index, campaign_layout_id,
    format_time, next_objective, without_late_acts, zone_key,
)


# How often a pressed key looks for the game's copy, in ms: with the clipboard's counter (Windows), and without one,
# where each look reads the whole clipboard from the game.
ITEM_COPY_POLL, ITEM_COPY_POLL_TEXT = 12, 40
# The endgame tab's reddish fill, the one exception to the blue of chosen tabs (Fabi, 18.12.2026).
ENDGAME_TAB_RED = "#744346"
WORD = re.compile(r"\S+")


@lru_cache(maxsize=8)
def _button_greys(fill, text):
    """A button's grey and the lighter ones it takes under the pointer."""
    return frozenset(mix_color(fill, text, share) for share in (0, .06, .07, .08, .1, .12, .18))


STARTED = time.time()  # when the Runbook's code was loaded, see code_changed_since_start


def code_changed_since_start(folder=None, started=None):
    """True when a module of the Runbook (app/, app/plattform/) is newer than the running process: an import
    error then comes from new files beside old modules in memory, not from a fault in them."""
    folder = Path(folder or Path(__file__).resolve().parent)
    started = STARTED if started is None else started
    try:
        return any(path.stat().st_mtime > started for pattern in ("*.py", "plattform/*.py")
                   for path in folder.glob(pattern))
    except OSError:
        return False


class GuideWindow(DockTabs, BeginnerViewMixin, CampaignViewMixin, HideoutViewMixin, LookupViewMixin, MarketViewMixin,
                  WellEndgameMixin):
    @property
    def favorites_visible(self):
        # Opt-in under Options › Aussehen › Bedienelemente (StandaloneOverlay.favorites_enabled)
        return getattr(self.app, "favorites_enabled", False) is True

    def __init__(self, app, *, welcome_sample=None):
        self.welcome_sample = welcome_sample
        self.objective_details = False
        self.objective_check = None
        self.objective_previous_check = None
        self.objective_topics_key = None
        self.objective_topics = {}
        self.objective_fit_job = None
        self.live_tracker_context = None
        self.live_tracker_section = ""
        self.live_tracker_alternate = None
        self.live_tracker_compact_override = None
        self.tracker_texts = {}  # heading -> the rows of its section, for the counts of the modern page
        self.modern_page = None  # the page of Intelligent (Modern) in the current content
        self.page_turns = 0  # a page's changes of its columns since the HUD was last at rest
        self.narrow_step = self.narrow_key = None  # its slim card while the HUD is collapsed
        self.focus_confirmation_context = None
        self.focus_confirmations = []
        self.focus_jumps = {}  # the last tick of a catch-up -> the ones ticked with it
        self.focus_run_history = {}
        self.live_tracker_feedback_check = None
        self.live_tracker_feedback_job = None
        self.preview_moved = False
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.live_tracker_feedback = tk.StringVar(self.window)
        self.window.withdraw()
        self.layout = OverlayLayout(self.window, app.directory, app.native,
                                    second_monitor=welcome_sample is None and app.second_monitor_mode,
                                    top_bar_edge=app.top_bar_edge)
        self.layout.text_size = app.text_size
        self.layout.edge_follower = self._follow_bottom_edge
        self.shell_spacer = None
        self._configure_window_frame()
        self.window.protocol("WM_DELETE_WINDOW", app.close)
        if welcome_sample is None:
            for letter, action in (("B", app._open_build_import_interface), ("K", app._open_data_exchange)):
                for key in (letter, letter.lower()):
                    self.window.bind(f"<Control-Shift-Alt-KeyPress-{key}>", action)
        self.backdrop_states = {}
        self.backdrops = {}
        self.backdrop_job = None
        self.hud_bg = self._window_background()
        self.window.configure(bg=self.hud_bg)
        self.guide_section = "quest"
        self.endgame_mode = False
        self.endgame_page = "home"
        # The Atlas page the Atlas tab returns to after a trip elsewhere (Fabi, 18.12.2026).
        self.atlas_return_page = "home"
        self.endgame_history = []
        self.boss_return_section = self.guide_section
        self.last_content = None
        self.lookup_home_view = None
        self.missing_layout_images = set()
        self.measuring = None
        self.route_layout_delay = 0
        self.staged_rows = None
        self.staged_scroll = 0
        self.staging_job = None
        self.staging_deadline = 0
        self.frame_stage = None
        self.frame_stage_job = None
        self.market_render_job = None
        self.retired_frames = []
        self.retire_job = None
        self.desktop_resize_job = None
        self.desktop_size = None
        self.desktop_shell_pack = None
        self.desktop_cover = None
        self.desktop_cover_job = None
        self.desktop_cover_deadline = 0
        self.resize_job = None
        self.desktop_save_job = None
        self.restoring_window = False
        self.feedback_job = None
        self.lock_reminder_visible = False
        self.wheel_job = None
        self.wheel_remainder = 0
        self.wheel_settle_job = None
        # Views in the route that zoom with the wheel instead of scrolling it (the passive tree).
        self.wheel_zoom_views = WeakSet()
        self.route_wheel_at = 0.0
        self.area_name = ""
        self.atlas_map_title = None, None  # (what it was found for, name) of _atlas_map_title
        self.notes_open = False
        self.notes_save_job = None
        self.notes_fit_job = None
        self.notes_path = app.directory / "poe2_private_notes.txt"
        self.notes_store = NotesStore(self.notes_path)
        self.saved_notes = None
        self.note_viewer = None
        self.notes_loaded = False
        self.notes_previous_body = ()
        self.notes_previous_height = None
        self.notes_previous_collapse = False
        self.notes_previous_scroll = 0.0
        self.content_hidden = False
        self.expanded_height = None
        # Vertical HUD pages: shown at full height, cut by the compact limit, and the bar in the header.
        self.reader_expanded = app.vertical_page_height == "expanded"
        self.reader_clipped = False
        self.header_bar = None
        self.lookup_choice = None
        self.book_runs_open = False  # the list of earlier runs in the campaign book
        self.lookup_category = "all"
        self.lookup_subcategory = ""
        self.lookup_faq_overview = False
        self.lookup_unfolded = set()  # (query, title) of the affixes with the same text whose families show
        self.lookup_history = []
        self.lookup_search_context = None
        self.search_origin = None
        self.lookup_launch = None
        self.build_from_lookup = False
        self.game_settings_filter = "", ""
        self.game_settings_expanded = set()
        self.lexicon = LexiconBrowser()
        self.affix_browser = AffixBrowser()
        self.lookup_query = ""
        self.lookup_draft = tk.StringVar(self.window)
        self.lookup_preview_job = None
        # The first search builds a catalogue of over 10,000 entries. Build it early in the background.
        self.search_warmup = None
        self.search_warmup_job = self.window.after(SEARCH_WARMUP_DELAY_MS, self._warm_search_on_start)
        self.lookup_entry = None
        self.lookup_campaign_result = False
        self.lookup_page = 0
        self.market_type, self.market_unit = "", "Divine Orb"
        self.market_league = ""
        self.market_league_auto = False
        self.market_query = ""
        self.market_show_all = False
        self.market_poll_job = None
        self.hit_price_job = None
        self.lookup_dialog = None
        self.favorite_buttons = WeakSet()
        self.companion = CompanionPanel(self, app.companion)
        self.click_targets = None
        self._build()
        if app.native and welcome_sample is None and not self.desktop_mode:
            self._create_click_targets()
        self.background_shape = BackgroundMirror(self) if app.mirrored_background and not self.desktop_mode else None
        # Configure, Map and Unmap of every widget inside the window move the click areas; only the window's own
        # events need the event itself (bind_split, night run 21.12.2026).
        bind_split(self.window, "<Configure>", self._configured, lambda: self._schedule_targets())
        bind_split(self.window, "<Map>", self._mapped, lambda: self._schedule_targets())
        unmapped = self._schedule_targets
        bind_split(self.window, "<Unmap>", unmapped, lambda: unmapped())
        self.window.bind("<ButtonRelease-1>", self._finish_gesture, add="+")
        for event in WHEEL_EVENTS:
            self.window.bind(event, self.scroll_guide, add="+")

    zone_key = staticmethod(zone_key)

    @property
    def desktop_mode(self):
        return self.layout.second_monitor

    def _configure_window_frame(self):
        desktop = self.desktop_mode
        self.window.title(APP_NAME if desktop else f"{TITLE} – Kampagne")
        self.window.overrideredirect(not desktop)
        self.window.attributes("-topmost", not desktop)
        if desktop:
            # Windows changes opacity together with its native input styles.
            if not self.app.color_key:
                self.window.attributes("-alpha", 1)
            self.window.minsize(*(self.layout.px(dimension) for dimension in HUD_MIN_SIZE))
        else:
            self.window.minsize(1, 1)

    def _create_click_targets(self):
        targets = ClickTargets if self.app.color_key else InputRegion
        self.click_targets = targets(self, locked_controls=(self.lock_button, self.options_button, self.eye_button,
                                                             self.vertical_reader_close,
                                                             self.vertical_reader_expand, self.guide_update_bar))

    @property
    def solid_backdrop(self):
        """The HUD stands on a solid ground: the 2nd-screen window, or the in-game HUD with the option of an opaque
        background (Fabi, 18.12.2026: "damit man nicht von irgendwelchen Hintergrundsachen abgelenkt wird")."""
        return self.desktop_mode or (self.welcome_sample is None and getattr(self.app, "solid_hud_background", False))

    def _window_background(self):
        if self.solid_backdrop:
            return self.theme.desktop_panel or self.theme.panel
        return TRANSPARENT if self.app.color_key or self.app.mirrored_background else self.theme.panel

    def _refresh_window_background(self):
        previous = self.hud_bg
        self.hud_bg = self._window_background()
        if self.hud_bg == previous:
            return
        self.window.configure(bg=self.hud_bg)
        widgets = [self.shell]
        while widgets:
            widget = widgets.pop()
            widgets.extend(widget.winfo_children())
            options = widget.keys()
            colors = {key: self.hud_bg for key in ("background", "activebackground", "highlightbackground")
                      if key in options and widget.cget(key) == previous}
            if colors:
                widget.configure(**colors)

    @property
    def view_mode(self):
        return self.welcome_sample.mode if self.welcome_sample else self.app.mode

    @property
    def guide_mode(self):
        return "veteran" if self.focus_mode else self.view_mode

    @property
    def focus_mode(self):
        """Whether the view follows the current step: Intelligent or Intelligent (Modern)."""
        return self.view_mode in FOCUS_MODES

    @property
    def default_focus_compact(self):
        sample = self.welcome_sample
        level = sample.experience_level if sample else self.app.experience_level
        preferred = sample.focus_detail if sample else self.app.prefs.get("focus_detail_mode")
        return focus_detail_mode(level, preferred) == "veteran"

    @property
    def campaign_book_enabled(self):
        return self.welcome_sample is None and self.app.prefs.get("campaign_book") is True

    @property
    def campaign_book_open(self):
        return self.guide_section == "lookup" and self.lookup_category == "campaign" and self.lookup_subcategory == "book"

    @property
    def campaign_bonuses_open(self):
        """The list of permanent bonuses shows; an area opened from it keeps the subcategory for Back."""
        return (self.guide_section == "lookup" and self.lookup_category == "campaign" and not self.lookup_campaign_result
                and self.lookup_subcategory == CAMPAIGN_BONUS_PAGE)

    @property
    def display_language(self):
        return self.welcome_sample.language if self.welcome_sample else self.app.language

    @property
    def experience_level(self):
        return self.welcome_sample.experience_level if self.welcome_sample else self.app.experience_level

    def allows(self, feature):
        if self.welcome_sample:
            return experience_allows(self.welcome_sample.experience_level, feature)
        return self.app.allows(feature)

    def section_available(self, section):
        if section == "quest":
            return True
        if section == "build":
            return self.allows("campaign_tools") or (self.welcome_sample is None and (
                self.app.hud_tab_on("build") or self.companion.current_build() is not None))
        if section == "boss":
            return bool(self.companion.boss_id)
        if section == "endgame":
            # Without its tab the overview and the search of the beginners' HUD lead there.
            return self.allows("atlas") or (self.welcome_sample is None and (
                self.beginner_view or self.app.hud_tab_on("endgame")))
        return section == "lookup"

    def lookup_entry_available(self, entry):
        if not self.section_available("lookup") or not self.lookup_category_available(entry.category):
            return False
        if not self.market_listed and (entry.category == "market" or (
                entry.category == "overlay-menu" and entry.target[:2] == ("lookup", "market"))):
            return False
        if entry.category == "atlas" and entry.target.get("experimental"):
            return self.allows("experimental")
        if entry.category == "overlay-menu":
            route, *where = entry.target
            if route == "tab":
                return self.section_available(where[0])
            if route == "endgame":
                return self.section_available("endgame") and (
                    where[0] != "boss" or (self.app.state.get("bossEncounter") or {}).get("phase") == "endgame")
            if route == "lookup":
                return self.lookup_category_available(where[0])
            if route == "settings" and where == ["streamen"]:
                return self.allows("campaign_tools")
            if route == "campaign-boss":
                return bool(self._lookup_campaign_boss())
            if route in {"lexicon", "league-lexicon"}:
                return self.allows("campaign_tools")
            if route == "tool":
                return findable_tool(TOOLS[where[0]], self)
        if entry.category == "tools":
            if entry.target in {"affixes", "crafting-helper"}:
                return self.allows("crafting")
            if entry.target in ("build-planner-web", "pob-converter", FILTERBLADE):
                return self.allows("campaign_tools")
            return self.allows("endgame") or entry.target in ("respec", "regex")
        if entry.category == "tips" and isinstance(entry.target, str) and entry.target in AFFIX_TIPS:
            return self.allows("crafting") or self.beginner_view and entry.target == "itemGuide"
        if entry.category == "faq" and not self.allows("campaign_tools"):
            return entry.target["topic"] in {"basics", "campaign"}
        return True

    def lookup_category_available(self, category):
        if category == "wayfinder":
            return self.experience_level == "first_steps"
        if category == "build-section":
            return self.allows("campaign_tools")
        if category in PAGES_OF_ITS_OWN:
            return self.beginner_view
        if category == "atlas":
            return self.allows("atlas") or self.beginner_view
        if category == "market":
            return self.market_listed or self.beginner_view  # its row there opens it once, switched off as well
        return True

    @property
    def market_listed(self):
        """Whether the market prices show by themselves: beginners switch them on (poe2_beginner_view)."""
        return self.experience_level != "first_steps" or self.app.beginner_extra_on("market")

    @property
    def showing_atlas(self):
        return self.guide_section == "endgame" and self.endgame_page in ENDGAME_READER_PAGES

    @property
    def active_guide_tab(self):
        return self.boss_return_section if self.guide_section == "boss" else self.guide_section

    @property
    def vertical_hud(self):
        return self.welcome_sample is None and not self.desktop_mode and self.app.hud_layout == "top_bar"

    @property
    def vertical_hud_at_bottom(self):
        return self.vertical_hud and self.layout.top_bar_edge == "bottom"

    @property
    def showing_objective_bar(self):
        return self.vertical_hud and self.guide_section == "quest"

    @property
    def showing_vertical_reader_close(self):
        return (self.vertical_hud and not self.content_hidden
                and (self.notes_open or self.guide_section != "quest"))

    @property
    def theme(self):
        return self.app._theme_for(self.welcome_sample.theme_name) if self.welcome_sample else self.app.theme

    def ui_font(self, points, weight="normal", *, underline=False):
        return self.layout.font(self.app.theme_font(theme=self.theme), points, weight, underline)

    def title_font(self, points, weight="normal"):
        return self.layout.font(self.app.theme_font(theme=self.theme, heading=True), points, weight)

    def patch_badge(self, parent, patch, *, pady=(6, 0), status=None, pack=True):
        """Show the game version of a text as a badge, with any build or tool context beside it.
        pack=False leaves the placement to the parent, such as a FlowRow."""
        version, context = split_patch(patch)
        if not version:
            return None
        px = self.layout.px
        surface = getattr(parent, "guide_card_color", None) or parent.cget("bg")
        row = tk.Frame(parent, bg=surface)
        if pack:
            row.pack(anchor="w", pady=tuple(px(value) for value in pady))
        badge = patch_badge(row, patch, self.display_language, base=self.theme.control, text=self.theme.text,
                            font=self.ui_font(8, "bold"), px=px, status=status)
        badge.pack(side="left")
        # In a FlowRow the row is the child that lays out: it passes the redraw at a new font size on.
        row.fit_font = badge.fit_font
        if context:
            tk.Label(row, text=context, bg=surface, fg=mix_color(self.theme.text, self.theme.control, .35),
                     font=self.ui_font(9)).pack(side="left", padx=(px(6), 0))
        return row

    def small_button(self, parent, label, action):
        return RoundButton(parent, radius=self.layout.px(PILL_RADIUS), text=label, command=action,
                           font=self.ui_font(9, "bold"), cursor="hand2", padx=self.layout.px(10), pady=3,
                           **self._button_colors())

    def round_off(self, widget, radius=CARD_RADIUS):
        """A frame with round corners in place (poe2_overlay_controls.round_off)."""
        return round_off(widget, self.layout.px(radius))

    def favorite_button(self, parent, path, label):
        button = self.small_button(parent, "", lambda: self._toggle_favorite_button(button))
        self.favorite_buttons.add(button)
        self.update_favorite_button(button, path, label)
        return button

    def update_favorite_button(self, button, path, label):
        key = favorite_key(path)
        button.favorite_key, button.favorite_label = key, label
        theme = self.theme
        pinned = key in self.app.favorites
        symbol = "★" if pinned else "☆"
        appearance = (symbol, theme, self.hud_bg)
        if getattr(button, "favorite_appearance", None) == appearance:
            return
        button.favorite_appearance = appearance
        button.configure(text=symbol, font=self.layout.font("Segoe UI Symbol", 12),
                         bg=self.hud_bg, fg=theme.accent if pinned else theme.text,
                         activebackground=theme.control, activeforeground=theme.accent,
                         bd=0, relief="flat", overrelief="flat", padx=self.layout.px(4), pady=0,
                         highlightthickness=1, highlightbackground=self.hud_bg, highlightcolor=theme.accent)

    def _toggle_favorite_button(self, button):
        key = button.favorite_key
        pinned = self.app.toggle_favorite(key, button.favorite_label)
        symbol = "★" if pinned else "☆"
        for other in self.favorite_buttons:
            if other.winfo_exists() and other.favorite_key == key:
                other.favorite_appearance = None
                other.configure(text=symbol, fg=self.theme.accent if pinned else self.theme.text)
        if self.display_language == "en":
            self.flash("Added to favorites" if pinned else "Removed from favorites")
        else:
            self.flash("Als Favorit gespeichert" if pinned else "Favorit entfernt")

    def sync_favorite_controls(self):
        """Add or remove the stars of the fixed controls after the favorites option changed."""
        visible = self.favorites_visible
        for name, parent, path, label in (("lookup_favorite", self.lookup_bar, ("menu", "lookup"), "Nachschlagen"),
                                          ("notes_favorite", self.header, ("menu", "notes"), "Notizen"),
                                          ("atlas_favorite", self.atlas_controls, ("menu", "endgame"), "Endgame")):
            button = getattr(self, name)
            if visible and button is None:
                button = self.favorite_button(parent, path, label)
                if name == "lookup_favorite":
                    button.grid(row=0, column=4, sticky="e")
                setattr(self, name, button)
            elif not visible and button is not None:
                button.destroy()
                setattr(self, name, None)
        self.lookup_bar_style = None
        self.atlas_controls.reflow()
        self._draw_header()
        self.refresh_guide()

    def _favorite_heading(self, parent, path, label, *, with_content=False):
        if not (with_content or self.favorites_visible):
            return None
        row = tk.Frame(parent, bg=self.hud_bg)
        row.pack(fill="x")
        if self.favorites_visible:
            self.favorite_button(row, path, label).pack(side="right")
        return row

    def _button_colors(self):
        theme = self.theme
        if self.desktop_mode:
            # Flat buttons in the Blueprint planner's grey, without an edge (Fabi, 22.12.2026: no frames).
            fill, _, ink, lit = self.plan_colors.tones["plain"]
            return dict(bg=fill, fg=ink, activebackground=lit, activeforeground=theme.accent, bd=0,
                        highlightthickness=1, highlightbackground=fill, highlightcolor=theme.accent,
                        relief="flat", overrelief="flat")
        # Round and without a frame (Fabi, 22.12.2026, L289: "überall rund"), in the quiet grey of a field: blue is
        # only what is chosen, and who draws a chosen button sets that blue. The ring has the button's colour and
        # shows the keyboard focus.
        fill = theme.button_color
        return dict(bg=fill, fg=theme.text, activebackground=mix_color(fill, theme.text, .08),
                    activeforeground=theme.text, bd=0, highlightthickness=1, highlightbackground=fill,
                    highlightcolor=theme.accent, relief="flat", overrelief="flat")

    def back_button(self, button, points=9):
        """The one look of a way back (Fabi, 22.12.2026: five kinds of it): the quiet pill with the drawn arrow, as in
        the search bar of players new to PoE 2, instead of a font's ← or ‹."""
        px, font = self.layout.px, self.ui_font(points, "bold")
        image = spaced(button, hud_icon(button, "back", self._icon_pixels(points + 2), self.theme.text), px(2))
        button.configure(text="Back" if self.app.language == "en" else "Zurück", image=image, compound="left",
                         font=font, padx=px(10))
        button.hud_icon, button.hud_icon_key = image, None
        return button

    def quiet_colors(self):
        """The colours of a choice or a sign beside others, the same grey as every button's since 23.12.2026."""
        return self._button_colors()

    def _theme_rule(self, parent, *, surface):
        canvas = tk.Canvas(parent, bg=surface, bd=0, highlightthickness=0, width=1, height=self.layout.px(7))
        theme = self.theme

        def draw(event):
            canvas.delete("all")
            paint_rule(canvas, theme._replace(edge=self.divider_color), event.width, event.height, self.layout.px)

        canvas.bind("<Configure>", draw)
        return canvas

    @property
    def divider_color(self):
        theme = self.theme
        return mix_color(theme.edge, theme.accent, 0.42)

    @property
    def color_intensity(self):
        return self.welcome_sample.intensity if self.welcome_sample else self.app.color_intensity

    def section_color(self, color):
        accessible = status_color(self.theme, color)
        return accessible if accessible != color else SECTION_PALETTES[self.color_intensity].get(color, color)

    def guide_section_accent(self, tone):
        if tone == "build":
            return self.theme.text
        accent = {"quest": QUEST, "info": INFO, "optional": OPTIONAL, "success": SUCCESS,
                  "gameplay_title": GAMEPLAY_TITLE, "danger": BOSS_MARKER,
                  "gold": self.theme.text,
                  "gem": "#86d6ca" if self.color_intensity == "soft" else "#57e0c9"}.get(tone, GOLD)
        return self.section_color(accent)

    def guide_card(self, parent, tone="gold", *, header_action=None, prominent_action=False,
                   header_status=False, neutral=False, close_action=None, section_icon=None, collapsible=False,
                   see_through=False):
        """A guide card. A see-through card has no surface of its own behind the body: only its header and the
        tiles its sections build carry one, like the Endgame reader."""
        theme = self.theme
        accent = self.guide_section_accent(tone)
        build = tone == "build"
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        # The title is white; the section's colour stands in its sign alone (Fabi, 22.12.2026: green only for done),
        # and there only where the options let the headings have a colour.
        heading_color = accent if build else theme.text
        sign_color = accent if effects in {"headings", "both"} else theme.text
        tinted = not (neutral or build) and effects in {"cards", "both"} and self.card_background != "off"
        strong = self.color_intensity == "strong"
        # Card surfaces stay grey at every setting of the card colours: mixed into a surface, gold turned the cards
        # yellow in the see-through HUD (Fabi, 18.12.2026). A section shows its colour in its heading, its sign and
        # (vivid, square cards) the slim bar on the left.
        backdrop_color = card_color(theme)
        surface = theme.control if neutral else self._card_surface(backdrop_color)
        treatment = theme.treatment
        inset = self.layout.px(treatment.card_inset)
        page = surface
        if see_through:
            page = self._card_surface(backdrop_color)  # as the tiles below its header
            surface = self.hud_bg
        # Design C: a section (Layout, Quest, Tipps, a boss) is a round card; its heading is the title with its sign,
        # without a bar across the card.
        rounded = bool(section_icon) and not see_through
        # Kachel proposal A (Fabi, 18.12.2026, after the glow and the side bar): the heading of a section card sits on
        # a band of the section's colour with round corners, the title white and the sign in the section's colour;
        # the body stays on the grey card. The band follows the cards' setting (half-transparent, opaque, off).
        banded = tinted and rounded
        if banded:
            heading_color = theme.text
        shell = None
        if rounded:
            logical = backdrop_color
            shell = self.card_shell(parent, fill=logical, radius=self.layout.px(12), inset=self.layout.px(3))
            card = shell.body
            surface = page = shell.fill
        else:
            card = tk.Frame(parent, bg=surface, padx=0 if build or section_icon or see_through else inset)
        card.guide_shell = shell or card
        card.guide_card = not neutral and not see_through and not rounded
        card.guide_backdrop_color = backdrop_color
        if getattr(parent, "see_through", False) and card.guide_card:
            # A card inside a see-through page is not one of the reader's top-level cards: it shades itself.
            card.card_backdrop_color = backdrop_color
        gap = self.layout.px(6) if section_icon else 0
        # The search bar keeps the gap above the first card (SEARCH_GAP), the same for every menu.
        card.guide_shell.pack(fill="x", pady=(0, gap))
        if tinted and strong and not section_icon:
            tk.Frame(card, bg=accent).place(x=0, y=0, relheight=1, width=self.layout.px(2), bordermode="ignore")
        header_surface = page
        header_tinted = (section_icon and not rounded and effects in {"headings", "both"}
                         and self.card_background != "off")
        if header_tinted:
            header_color = backdrop_color
            header_surface = self._card_surface(header_color)
        band = None
        if banded:
            band_color = self.section_band_color(accent)
            header_surface = self._tint_surface(band_color)
            band = RoundedSurface(card, bg=page, fill=header_surface, border=header_surface,
                                  radius=self.layout.px(9), inset=self.layout.px(2), border_inset=0)
            band.card_backdrop_color = band_color
            heading_parent = band.body
        else:
            heading_parent = (tk.Frame(card, bg=header_surface)
                              if section_icon or header_action or header_status or close_action or see_through else card)
        top_pad = 0 if section_icon else max(0, self.layout.px(treatment.card_padding - 4))
        if see_through:
            # The header is a round tile of its own without an edge, like the section tiles below it.
            self.round_off(heading_parent)
            heading_parent.pack(fill="x")
            tk.Frame(heading_parent, bg=header_surface, width=inset).pack(side="left", fill="y")
            card.guide_backdrop_tiles = ((heading_parent, backdrop_color),)
        elif band is not None:
            band.pack(fill="x")
        elif heading_parent is not card:
            heading_parent.pack(fill="x", padx=(inset, 0) if build else 0, pady=(top_pad, 0))
        if header_tinted:
            card.guide_backdrop_tiles = ((heading_parent, header_color),)
        button = self.small_button(heading_parent, "", lambda: None)
        button.configure(anchor="w", justify="left", fg=heading_color, bg=header_surface,
                         font=self.title_font(13, "bold"),
                         highlightthickness=0, bd=0, relief="flat", overrelief="flat", activebackground=header_surface,
                         activeforeground=heading_color)
        action = close = None
        caret = None
        icon_size = 0
        if section_icon:
            px = self.layout.px
            icon_size = self._icon_pixels(16)
            if not (build or neutral):
                # The sign alone in the section's colour: the round coloured discs looked rough (Fabi, 18.12.2026).
                # A label of its own: Tk stipples the image of a disabled button, and the heading of the open section
                # is one (a dark square behind the sign).
                _, glyph = HUD_ICON_ART.get(section_icon, ("", section_icon))
                icon_size = self._icon_pixels(18)
                image = hud_icon(button, glyph, icon_size, sign_color)
                section_sign = tk.Label(heading_parent, image=image, bg=header_surface, bd=0, padx=0, pady=0)
                section_sign.pack(side="left", padx=(px(9), 0), pady=px(4))
                section_sign.bind("<ButtonRelease-1>",
                                  lambda _event: button.invoke() if str(button.cget("state")) == "normal" else None)
                section_sign.hud_icon, section_sign.hud_icon_key = image, (glyph, icon_size, sign_color)
                button.section_disc = section_sign
                if banded:
                    button.section_band = band
            else:
                self._set_hud_icon(button, section_icon, icon_size, heading_color)
            button.configure(compound="left", padx=px(7), pady=px(4))
            if collapsible:
                caret = self.small_button(heading_parent, "▾", button.invoke)
                caret.configure(bg=header_surface, fg=theme.text, activebackground=header_surface,
                                activeforeground=theme.text, font=self.ui_font(10, "bold"), padx=px(7), pady=0,
                                takefocus=False, highlightthickness=0, bd=0, relief="flat", overrelief="flat")
                caret.pack(side="right", fill="y")
                # Design C: a chevron in a small disc instead of the old ▸/▾ sign (Fabi, 18.12.2026). The text stays
                # the fold's state for the keyboard and the tests; only the picture shows.
                chevron_size = max(px(14), self.ui_font(10).metrics("linespace"))

                def show_fold(closed, caret=caret, ground=header_surface):
                    image = fold_disc(caret, chevron_size, not closed, ground, theme.accent)
                    caret.configure(text="▸" if closed else "▾", image=image, compound="none")
                    caret.fold_image = image

                caret.show_fold = show_fold
                show_fold(False)
                button.section_caret = caret

        def bind_return(control):
            def invoke(_event):
                control.invoke()
                return "break"

            control.bind("<Return>", invoke)
            control.bind("<KP_Enter>", invoke)

        if section_icon:
            bind_return(button)
        if close_action:
            px = self.layout.px
            close_label = "Close details" if self.display_language == "en" else "Details schließen"
            close_font = self.ui_font(9, "bold")
            close = self.small_button(heading_parent, close_label, close_action)
            # The same quiet pill as "Ansicht schließen" above it, a little lighter: it lies on the section's band.
            band_pill = dict(font=close_font, padx=px(10), pady=px(2), bg=theme.raised_button,
                             activebackground=theme.raised_hover, highlightbackground=theme.raised_button)
            close.configure(**band_pill)
            close.pack(side="right", padx=(px(4), px(3)), pady=px(2))
            bind_return(close)
            parent.hover_actions = (*getattr(parent, "hover_actions", ()), (close, close_label))
            button.section_close = close
        if header_action:
            label, callback = header_action
            action = self.small_button(heading_parent, label if isinstance(label, str) else "", callback)
            bind_return(action)
            if not isinstance(label, str):
                action.configure(textvariable=label)
            if prominent_action and see_through:  # the way back from the page, the same pill as everywhere
                self.back_button(action, 10)
                # Clear of the tile's round corners: they lie over what stands in them.
                action.pack(side="right", padx=(self.layout.px(4), self.layout.px(CARD_RADIUS)), pady=self.layout.px(3))
            elif prominent_action and close:  # two buttons side by side are one size
                action.configure(**band_pill)
                action.pack(side="right", padx=(self.layout.px(4), 0), pady=self.layout.px(2))
            elif prominent_action:
                px = self.layout.px
                # Design C: the action of a card's head is a round pill, grey like every button (Fabi, 22.12.2026:
                # blue is what is chosen), on a tinted band a little lighter than the band.
                color = theme.raised_button if banded else theme.button_color
                lit = theme.raised_hover if banded else theme.button_hover
                pill = self.card_shell(heading_parent, bg=header_surface, fill=color, border=color,
                                       radius=px(PILL_RADIUS), inset=px(1), border_inset=0)
                action.destroy()
                action = self.small_button(pill.body, label if isinstance(label, str) else "", callback)
                bind_return(action)
                if not isinstance(label, str):
                    action.configure(textvariable=label)
                action.configure(bg=pill.fill, fg=theme.text,
                                 activebackground=self._card_surface(lit),
                                 activeforeground=theme.text, font=self.ui_font(10, "bold"), bd=0,
                                 padx=px(9), pady=px(2), highlightthickness=0, highlightcolor=accent,
                                 relief="flat", overrelief="flat")
                action.pack(fill="both", expand=True)
                pill.activate(action, focus_color=accent)
                action.guide_surface = pill
                pill.pack(side="right", padx=(px(4), 0), pady=(0, px(3)))
            else:
                action.configure(bg=header_surface, fg=theme.accent, activebackground=header_surface, bd=0,
                                 padx=self.layout.px(4), highlightthickness=0, font=self.ui_font(9),
                                 relief="flat", overrelief="flat")
                action.pack(side="right")
        if header_status:
            button.section_status = tk.Label(heading_parent, bg=header_surface, fg=self.section_color(SUCCESS),
                                             font=self.ui_font(10, "bold"), padx=0, pady=0)
        if action or close or section_icon:
            button.pack(side="left", fill="x", expand=True)

            def fit_header(event):
                extra = getattr(action, "guide_surface", action).winfo_reqwidth() if action else 0
                if action and prominent_action:  # the gaps beside the pill
                    extra += self.layout.px(4 + CARD_RADIUS if see_through else 7 if close else 4)
                if caret:
                    extra += caret.winfo_reqwidth()
                if header_status and button.section_status.winfo_manager():
                    extra += button.section_status.winfo_reqwidth() + self.layout.px(7)
                if close:
                    title = self.title_font(13, "bold").measure(str(button.cget("text")))
                    fits = title + extra + close_font.measure(close_label) + self.layout.px(46) <= event.width
                    label = close_label if fits else "×"
                    if close.cget("text") != label:
                        close.configure(text=label)
                    extra += close.winfo_reqwidth()
                # What stands beside the words: the section's sign or the picture in the button, and the padding.
                sign = getattr(button, "section_disc", None)
                beside = (sign.winfo_reqwidth() + self.layout.px(9) if sign else icon_size + self.layout.px(2)
                          if icon_size else 0) + 2 * button.winfo_pixels(button.cget("padx")) + 2
                wrap = max(self.layout.px(32), event.width - extra - beside)
                if button.winfo_pixels(button.cget("wraplength")) != wrap:
                    button.configure(wraplength=wrap)
                # Tk breaks a word wider than that anywhere („Aufgedunsen/e“ on the narrow HUD): smaller type then.
                fonts = [self.title_font(points, "bold") for points in (13, 12, 11, 10, 9)]
                current = str(button.cget("font"))
                if current in map(str, fonts):  # a caller's own type stays
                    words = str(button.cget("text")).split()
                    fitting = next((font for font in fonts if all(font.measure(word) <= wrap for word in words)),
                                   fonts[-1])
                    if current != str(fitting):
                        button.configure(font=fitting)

            heading_parent.bind("<Configure>", fit_header)
        elif header_status:
            button.pack(side="left", fill="x", expand=True)

            def fit_title(event):
                padding = button.winfo_pixels(button.cget("padx"))
                wrap = max(self.layout.px(32), event.width - 2 * padding)
                if button.winfo_pixels(button.cget("wraplength")) != wrap:
                    button.configure(wraplength=wrap)

            button.bind("<Configure>", fit_title)
        else:
            button.pack(fill="x", pady=(top_pad, 0))
        if see_through:
            body = tk.Frame(card, bg=surface)
            body.guide_card_color = surface
            body.see_through = True
            body.pack(fill="x", pady=(self.layout.px(6), 0))
            return button, body
        if not section_icon:
            if build:
                rule = tk.Frame(card, bg=surface, height=self.layout.px(1))
            elif treatment == CLASSIC:
                rule = tk.Frame(card, bg=self.divider_color, height=self.layout.px(2))
            else:
                rule = self._theme_rule(card, surface=surface)
            rule.pack(fill="x", padx=0 if build else 4, pady=(0, 4))
        body = tk.Frame(card, bg=surface)
        body.guide_card_color = surface
        if section_icon:
            body.pack(fill="x", padx=inset, pady=self.layout.px(3))
        else:
            body.pack(fill="x")
            tk.Frame(card, bg=surface, height=self.layout.px(treatment.card_padding)).pack(side="bottom", fill="x")
        return button, body

    def _drag_target(self, widget, operation):
        widget.bind("<Button-1>", lambda event: self._begin_gesture(operation, event))
        widget.bind("<B1-Motion>", self._move_gesture)

    def _build(self):
        self.shell = tk.Frame(self.window, bg=self.hud_bg)
        self.shell.pack(fill="both", expand=True, padx=self.layout.px(6), pady=self.layout.px(5))
        # Without the tab row, the remaining widgets can request a width of one pixel.
        # Tk then skips the follow-up grid layout after a geometry request.
        self.shell.grid_columnconfigure(0, weight=1, minsize=2)
        self.shell.grid_rowconfigure(self._hud_row(6), weight=1)

        self.header = tk.Canvas(self.shell, bg=self.theme.control, bd=0, highlightthickness=0, width=1, height=39)
        self.header.grid(row=self._hud_row(0), column=0, sticky="ew")
        self.header.bind("<Configure>", self._draw_header)
        self._drag_target(self.header, "move")
        self.header_menu = tk.Canvas(self.header, bd=0, highlightthickness=0, width=1, height=1)
        self._drag_target(self.header_menu, "move")
        self.header_menu.bind("<Configure>", self._draw_vertical_ornaments)
        self.area_title = GuideAreaTitle(self.header, command=self.toggle_notes,
                                         cursor="hand2", relief="flat", bd=0, highlightthickness=0, padx=0, pady=0)
        self.area_title.bind("<ButtonPress-1>", self._press_area_title)
        self.area_title.bind("<B1-Motion>", self._move_gesture)
        self.area_title.bind("<ButtonRelease-1>", self._release_area_title)
        self.area_title.bind("<Configure>", self._fit_objective_bar)
        self.area_title.bind("<Configure>", self._draw_vertical_ornaments, add="+")
        self.notes_favorite = None
        if self.favorites_visible:
            self.notes_favorite = self.favorite_button(self.header, ("menu", "notes"), "Notizen")
        self.quick_settings = quick = tk.Frame(self.header, bg=self.theme.control)
        self.brand_label = GuideAreaTitle(quick, command=self._brand_pressed, bd=0,
                                         highlightthickness=0, padx=0, pady=0, relief="flat")
        self.brand_label.bind("<ButtonPress-1>", self._press_area_title)
        self.brand_label.bind("<B1-Motion>", self._move_gesture)
        self.brand_label.bind("<ButtonRelease-1>", self._release_brand)
        self.brand_label.bind("<Button-3>", self._brand_menu)
        self.options_button = self.small_button(quick, "Optionen", self.app.open_settings)
        self.quick_visibility = visibility = tk.Frame(self.header, bg=self.theme.control)
        self.lock_button = self.small_button(visibility, "In-game view position", self.app.toggle_click_mode)
        self.eye_button = self.small_button(visibility, "Runbook einklappen", self.toggle_content)
        self.quick_buttons = (self.options_button, self.eye_button, self.lock_button)
        self.vertical_reader_close = self.small_button(self.header, "", self._collapse_vertical_reader)
        self.vertical_reader_expand = self.small_button(self.header, "", self._toggle_reader_height)

        self.navigation = tk.Frame(self.shell, bg=self.theme.edge)
        self.navigation.grid(row=2, column=0, sticky="ew", pady=(0, self.layout.px(5)))
        self.tabs = {}
        self.nav_surfaces = {}
        for view in HUD_TABS:
            surface = RoundedSurface(self.navigation, bg=self.menu_surface, fill=self.menu_surface, border=self.theme.edge,
                                     radius=self.layout.px(4), inset=self.layout.px(2))
            button = self.small_button(surface.body, HUD_TABS[view][0], lambda view=view: self._activate_hud_tab(view))
            button.pack(fill="x")
            surface.activate(button)
            self.tabs[view] = button
            self.nav_surfaces[view] = surface
        self.navigation.bind("<Configure>", self._style_nav_icons)
        self.page_tab_bar = tk.Frame(self.shell, bg=self.hud_bg)
        self.page_tab_bar.bind("<Configure>", lambda _event: (self._sync_page_tabs(), self.place_tool()))
        self.page_tabs = [PageTab(None, None, None, "")]
        self.page_tab_index = 0
        self.page_tab_signature = None
        self.page_tab_hints = ()
        self.restore_route_scroll = None
        self.tabs_styled = None  # _tabs_state of the main tabs as they stand there
        self.campaign_page_scroll = None, 0  # where the campaign book or the bonuses stood before an area opened
        self._style_chrome()

        self.telemetry = tk.Frame(self.shell, bg=self.hud_bg)
        self.telemetry.columnconfigure(0, weight=1)
        # Its row comes on top of the usual height: the longest farm steps fill all of that at 1080 lines.
        self.layout.extra_height = lambda: self.telemetry.winfo_reqheight() if self.telemetry.winfo_manager() else 0
        self.speedrun_clock = ClockCapsule(self.shell, toggle=self.app.toggle_speedrun_clock,
                                           details=self.app.toggle_speedrun_details)
        self.boss_metric = TimeCapsule(self.shell)  # in the vertical HUD beside the level, else in the row of both
        self.level_status = LevelCapsule(self.telemetry)
        self.feedback = round_off(tk.Label(self.shell, bd=0), self.layout.px(12))
        self._style_feedback()
        self.feedback.bind("<Configure>", self._fit_lock_reminder)
        # A newer version of the guide being played waits here until the player takes it over.
        self.guide_update_bar = tk.Frame(self.shell, bg=self.theme.control)
        self.guide_update_bar.columnconfigure(0, weight=1)
        self.guide_update_text = tk.Label(self.guide_update_bar, bg=self.theme.control, fg=self.theme.accent,
                                          font=self.ui_font(9), padx=5, pady=2, width=1, anchor="w", justify="left")
        self.guide_update_text.grid(row=0, column=0, sticky="ew")
        self.guide_update_text.bind("<Configure>", self._fit_guide_update)
        self.guide_update_button = self.small_button(self.guide_update_bar, "", self._take_guide_update)
        self.guide_update_button.grid(row=0, column=1, sticky="e", padx=(0, 2), pady=2)
        self.guide_later_button = self.small_button(self.guide_update_bar, "", self._put_off_guide_update)
        self.guide_later_button.grid(row=0, column=2, sticky="e", padx=(0, 2), pady=2)
        self.guide_update_shown = self.guide_update_key = None

        self.body = tk.Frame(self.shell, bg=self.hud_bg)
        self.body.grid(row=self._hud_row(6), column=0, sticky="nsew")
        self._fit_shell_spacer(self.layout.height)
        self.route_footer = tk.Frame(self.body, bg=self.hud_bg)
        self.campaign_book_button = self.small_button(self.route_footer, "", self._open_campaign_book)
        self.route_footer.bind("<Configure>", self._refit_route)
        self.route_footer.bind("<Configure>", self._fit_objective_bar, add="+")
        self.objective_bar = tk.Frame(self.header, bg=self.hud_bg)
        self.objective_bar.columnconfigure(0, weight=1)
        self.objective_bar.rowconfigure(1, weight=1)
        self.objective_text = tk.Label(self.objective_bar, anchor="w", justify="left", width=1,
                                       bd=0, highlightthickness=0)
        self.objective_text.grid(row=1, column=0, sticky="ew")
        self.objective_xp_tip = tk.Label(self.objective_bar, anchor="w", justify="left", width=1,
                                         bd=0, highlightthickness=0)
        self.objective_focus_detail = tk.Frame(self.objective_bar, bg=self.hud_bg)
        self.objective_focus_detail.bind("<Configure>", self._fit_objective_bar)
        self.objective_focus_detail_key = None
        self.objective_alternate_token = None
        self.objective_town_view = False
        self.objective_level = LevelCapsule(self.objective_bar)
        self._drag_target(self.objective_level, "move")
        self._drag_target(self.objective_bar, "move")
        self._drag_target(self.objective_text, "move")
        self._drag_target(self.objective_xp_tip, "move")
        self.objective_actions = tk.Frame(self.header, bg=self.hud_bg)
        self.objective_done = self.small_button(self.objective_actions, "", self._confirm_objective)
        self.objective_undo = self.small_button(self.objective_actions, "", self._undo_objective)
        self.objective_alternate = self.small_button(
            self.objective_actions, "", lambda: self._choose_focus_alternate(self.objective_alternate_token))
        self.objective_catch_up = None
        self.objective_ahead = self.small_button(
            self.objective_actions, "", lambda: self.objective_catch_up and self._apply_catch_up(self.objective_catch_up))
        self.objective_topic_buttons = {
            heading: self.small_button(self.objective_actions, "", lambda heading=heading: self._show_objective_topic(heading))
            for heading in TRACKER_TOPICS
        }
        self.objective_route = self.objective_topic_buttons["Layout"]
        self.objective_tips = self.objective_topic_buttons["Tipps"]
        self.objective_return = None
        self.objective_bar.bind("<Configure>", self._fit_objective_bar)
        self.objective_text.bind("<Configure>", self._fit_objective_bar)
        self.objective_actions.bind("<Configure>", self._fit_objective_bar)
        self._build_lookup_bar()
        self._build_beginner()
        self.route = tk.Frame(self.body, bg=self.hud_bg)
        self.route.pack(fill="x")
        self.route_links = tk.Frame(self.route_footer, bg=self.hud_bg)
        self.route_canvas = tk.Canvas(self.route, bg=self.hud_bg, bd=0, highlightthickness=0, width=1, height=1)
        self.route_scroll = ScrollArrows(self.body, self.route_canvas, self.theme.control, self.theme.accent, inset=0)
        self.route_canvas.pack(side="left", fill="both", expand=True)
        self.route_rows = tk.Frame(self.route_canvas, bg=self.hud_bg)
        # A width from the start, before the HUD was ever shown: a page that follows its own content instead can change
        # it without end (22.12.2026: Intelligent (Modern) behind the tutorial kept the Runbook from opening).
        self.route_window = self.route_canvas.create_window(
            0, 0, anchor="nw", window=self.route_rows, width=max(1, self.layout.width - 2 * self.layout.px(6)))
        self.shown_rows = self.route_rows
        self.route_canvas.configure(yscrollcommand=self._route_scroll_extent)
        self.body.bind("<Configure>", self._refit_route)
        self.route_canvas.bind("<Configure>", self._refit_route)
        # Back from the Atlas: a page that kept its size sends no event, so the HUD stayed as tall as the Atlas and a
        # beginner's overview as low as the short area page before it.
        self.route.bind("<Map>", self._refit_route)
        self.route_links.bind("<Configure>", self._refit_route)
        self.route_rows.bind("<Configure>", self._refit_route)
        # A child of the shell, so that the vertical header can hold it as well as the body.
        self.atlas_controls = FlowRow(self.shell, bg=self.hud_bg)
        # Controls a page hands to the vertical header, such as the build guide's phase picker.
        self.page_controls = tk.Frame(self.shell, bg=self.hud_bg)
        self.atlas_back = self.small_button(self.atlas_controls, "", self._back_from_endgame)
        self.atlas_home = self.small_button(self.atlas_controls, "", self._open_endgame_home)
        self.atlas_favorite = None
        if self.favorites_visible:
            self.atlas_favorite = self.favorite_button(self.atlas_controls, ("menu", "endgame"), "Endgame")
        self.endgame_from_lookup = False
        self.endgame = EndgamePanel(
            self.body, ATLAS_FILE,
            {"bg": self.hud_bg, "edge": self.theme.edge, "text": self.theme.text, "muted": MUTED,
             "control": self.theme.control, "active": self.theme.active, "gold": self.theme.accent,
             "info": INFO, "success": SUCCESS, "danger": DANGER},
            self.app.ui_family, self.app.title_family, self.layout.font, self._schedule_targets,
            fit_height=self._fit_atlas_height,
            layout_delay=self._menu_layout_delay,
            get_language=lambda: self.app.language, on_check=self.check_atlas_item, term_tips=self.app.term_tips,
            scale_pixels=self.layout.px, on_tab_select=self.open_atlas_tab,
            allow_experimental=lambda: self.allows("experimental"),
            make_card=self.card_shell, card_fill=self._card_surface, set_card_colors=self.set_card_shell,
        )
        self.endgame.flat_tiles = lambda: self.vertical_hud
        # The Map Device's trade links use the item check's league (poe2_device_strip.trade_league).
        self.endgame.app = self.app
        self.endgame.map_tips_source = lambda: getattr(self.app, "map_tips", None)
        self.endgame.map_title = lambda map_id: map_title(self, map_id)
        self.endgame.open_map = lambda map_id: open_map_card(self, map_id)
        self.endgame.open_term = lambda ident: self.open_link(("term", ident))
        self.endgame.height_room = self._atlas_room
        self.endgame.wheel_zoom_views = self.wheel_zoom_views
        if not self.welcome_sample:
            # The own Atlas tree of the Atlas skill tree page stays in the HUD preferences.
            self.endgame.atlas_tree_store = (lambda: self.app.prefs.get(ATLAS_TREE_PREFERENCE),
                                             lambda data: self.app.save_preferences(**{ATLAS_TREE_PREFERENCE: data}))
            self.endgame.open_atlas_planner = lambda: self.app.open_atlas_planner(self.endgame)
            self.endgame.planner_in_tab = lambda: self.desktop_mode
            # The Atlas path's Softcore Trade / SSF choice and the tips hidden on the progression page stay in the
            # profile's preferences (hidden_tips, as the Well helper's); the options bring hidden tips back.
            self.endgame.preferences = (lambda key, default=None: self.app.prefs.get(key, default),
                                        lambda **changes: self.app.save_preferences(**changes))
        self._style_endgame()
        self.notes_text = GuideNotesText(self.body, wrap="word", undo=True, width=1, height=1, relief="flat", bd=0,
                                         cursor="xterm")
        round_off(self.notes_text, self.layout.px(CARD_RADIUS))
        self.note_images = NoteImages(self.notes_text, self.notes_store, on_open=self._open_note_image)
        self.note_format = NoteFormat(self.note_images)
        self.notes_bar = FlowRow(self.body, bg=self.hud_bg, gap=self.layout.px(4))
        self.notes_text.bind("<<Modified>>", self._notes_modified)
        # A new width rewraps the text and resizes the image previews: the page fits its notes again.
        self.notes_text.bind("<Configure>", self._queue_notes_fit, add="+")
        self.notes_text.bind("<<Paste>>", self._paste_notes_image)
        self.notes_text.bind("<FocusOut>", self._save_notes)
        self.notes_hint = tk.Label(self.notes_text, anchor="w", cursor="xterm", bd=0, padx=0, pady=0)
        self.notes_hint.bind("<Button-1>", lambda _event: self.notes_text.focus_force())
        for event in WHEEL_EVENTS:
            self.notes_text.bind(event, self._notes_wheel)
        self._style_notes()

    def _style_chrome(self):
        px = self.layout.px
        self._sync_shell_anchor()
        for widget in (self.header, self.quick_settings, self.quick_visibility, self.navigation):
            widget.configure(bg=self.menu_surface)
        self.navigation.configure(pady=px(2) if self.vertical_hud else px(3))
        if self.navigation.winfo_manager() == "grid":
            self.navigation.grid_configure(pady=(0, px(5) if self.vertical_hud else px(6)))
        for button in (*self.quick_buttons, *self.tabs.values()):
            button.configure(**self._button_colors())
            button.configure(width=1, padx=0, pady=0, bd=0, highlightthickness=0, anchor="center",
                             relief="flat", overrelief="flat")
        self._layout_controls()
        self._style_tabs()
        self._round_menu_block()

    def _round_menu_block(self):
        """The menu block's outer corners slightly round (Fabi, 18.12.2026: "nur ganz leicht abgerundet"): the top
        of the head and the bottom of the tab row. The vertical HUD and a transparent menu bar keep them square."""
        if self.vertical_hud or self.menu_background == "off":
            for widget in (self.header, self.navigation):
                square_corners(widget)
            return
        radius, fill = self.layout.px(7), self.menu_surface
        # Without the tab row the head stands alone.
        round_corners(self.header, radius, fill, self.hud_bg,
                      corners=("nw", "ne", "se", "sw") if self.beginner_view else ("nw", "ne"))
        round_corners(self.navigation, radius, fill, self.hud_bg, corners=("se", "sw"))

    def _hud_row(self, row):
        return 6 - row if self.vertical_hud_at_bottom else row

    def _place_hud_rows(self):
        # Navigation (2) and the lookup bar (3) keep their rows; row 1 is the guide update line's own.
        for widget, row in ((self.header, 0), (self.guide_update_bar, 1), (self.telemetry, 4), (self.feedback, 5),
                            (self.body, 6)):
            if widget.winfo_manager() == "grid":
                widget.grid_configure(row=self._hud_row(row))
        for row in (0, 6):
            self.shell.grid_rowconfigure(row, weight=int(not self.content_hidden and row == self._hud_row(6)))
        self._sync_shell_anchor()

    def _sync_shell_anchor(self):
        """Rest the shell on the lower window edge while the vertical HUD sits at the bottom.

        The shell then keeps a fixed height reaching above the window, and the free space sits above the
        body. Growing or shrinking the HUD moves the window edge above the header instead of every row.
        """
        px = self.layout.px
        padx, pady = px(6), px(VERTICAL_SHELL_PADDING if self.vertical_hud else 5)
        shell = self.shell
        if self.vertical_hud_at_bottom:
            if shell.winfo_manager() == "pack":
                shell.pack_forget()
            height = max(self.window.winfo_screenheight(), self.layout.top_bar_available_height(), self.layout.height)
            shell.place(x=padx, y=-pady, relx=0, rely=1, anchor="sw", relwidth=1, width=-2 * padx, height=height)
            shell.grid_anchor("s")
            self._fit_shell_spacer(self.layout.height)
            return
        if shell.winfo_manager() == "place":
            shell.place_forget()
        shell.pack_configure(fill="both", expand=True, padx=padx, pady=pady)
        shell.grid_anchor("nw")
        self._fit_shell_spacer(self.layout.height)

    def _fit_shell_spacer(self, height):
        """Fill the anchored shell above the body, so that the body ends at the window's top edge."""
        body = getattr(self, "body", None)
        if body is None or body.winfo_manager() != "grid":
            return
        spacer = 0
        if self.shell.winfo_manager() == "place":
            info = self.shell.place_info()
            spacer = max(0, int(float(info["height"])) - height - 2 * int(float(info["y"])))
        if spacer != self.shell_spacer:
            self.shell_spacer = spacer
            body.grid_configure(pady=(spacer, 0))

    def _follow_bottom_edge(self, height):
        """Move the bottom-anchored shell along with the window edge, ahead of Tk's next layout pass."""
        shell = getattr(self, "shell", None)
        if shell is None or shell.winfo_manager() != "place":
            return
        info = shell.place_info()
        offset = int(float(info["y"]))
        if int(float(info["height"])) < height + 2 * offset:
            shell.place_configure(height=height)  # The HUD moved to a taller monitor.
        self._fit_shell_spacer(height)
        move = getattr(self.app.native, "move_child", None)
        if move is not None and shell.winfo_ismapped() and shell.winfo_height() > 1:
            move(shell, shell.winfo_x(), height + offset - shell.winfo_height())

    def _bottom_chrome_height(self):
        height = self.layout.px(VERTICAL_SHELL_PADDING if self.vertical_hud else 5)
        if self.vertical_hud_at_bottom:
            for widget in (self.header, self.lookup_bar, self.guide_update_bar, self.telemetry, self.feedback):
                if widget.winfo_manager() == "grid":
                    padding = widget.grid_info()["pady"]
                    pixels = widget.winfo_pixels
                    height += widget.winfo_reqheight()
                    height += sum(map(pixels, padding)) if isinstance(padding, tuple) else 2 * pixels(padding)
        return height

    def _nav_buttons(self):
        return [(name, button) for name, button in self.tabs.items()
                if self.section_available(name) and (self.welcome_sample or self.app.hud_tab_on(name)
                                                     or name == "build" and self.build_shows_its_tab)]

    @property
    def build_shows_its_tab(self):
        """For players new to PoE 2 an open build brings its tab along, also while its switch is off."""
        return self.experience_level == "first_steps" and self.companion.current_build() is not None

    @property
    def build_tab_shown(self):
        """Whether the HUD leads to the builds itself; without the tab the search's start page does."""
        return any(name == "build" for name, _ in self._nav_buttons())

    def _visible_quick_buttons(self):
        if self.desktop_mode:
            return (self.options_button,)
        hidden = () if self.welcome_sample else self.app.prefs.get("hidden_hud_quick", ())
        if not self.welcome_sample and not self.app.prefs.get("hud_quick_visible", True):
            return (self.options_button,)
        return (self.options_button,) + tuple(button for name, button in (
            ("eye", self.eye_button), ("lock", self.lock_button),
        ) if name not in hidden)

    def hud_hover_actions(self):
        if self.welcome_sample is not None or self.layout.gesture:
            return ()
        # What a tool does and its key show in the game too, as the terms' tooltips do (Fabi, 22.12.2026).
        tool_hints = tuple((tile, tool_hint(tile.tool, self)) for tile in getattr(self.route_rows, "tool_tiles", ()))
        if self.app.click_through:
            # So does what a build's line, its phase and its topics shorten there (Fabi, 22.12.2026: "welcher Build
            # offen ist").
            return () if self.app.locked_mouse_passthrough else (
                *self._capsule_hints(), *tool_hints, *self.companion.build_hints(), *self.beginner_hints())
        english = self.display_language == "en"
        extra_actions = tuple((button, button.cget("text")) for button in
                              (self.companion.build_close_button, self.companion.build_blueprint_button)
                              if button is not None and button.winfo_exists())
        extra_actions += (*self.companion.build_hints(), *self.beginner_hints())
        visibility = (("Runbook ausklappen", "Expand Runbook") if self.content_hidden else
                      ("Runbook einklappen", "Collapse Runbook"))
        brand = (("Runbook-Fenster: anzeigen, Optionen, beenden", "Runbook window: show, settings, quit")
                 if self.desktop_mode else
                 ("Zum Runbook-Knopf einklappen · Rechtsklick: Runbook-Fenster",
                  "Fold into the Runbook button · right-click: Runbook window"))
        return (
            (self.brand_label, brand[english]),
            (self.options_button, ("Runbook-Optionen öffnen", "Open Runbook settings")[english]),
            (self.eye_button, visibility[english]),
            (self.lock_button, ("Spielansicht sperren", "Lock in-game view")[english]),
            (self.vertical_reader_close, ("Ansicht schließen", "Close view")[english]),
            (self.vertical_reader_expand, self._reader_height_hint()[english]),
            *self._capsule_hints(),
            *((button, button.cget("text")) for button in
              (self.lookup_search, self.lookup_hide, self.lookup_home, self.lookup_back)),
            # Hints of the page itself, such as the eye that hides a tip (poe2_well_endgame_view).
            *((widget, label) for widget, label in getattr(self, "page_hints", ()) if widget.winfo_exists()),
            (self.campaign_book_button,
             ("Browse all Atlas maps" if english else "Alle Atlas-Maps ansehen") if self.map_index_mode else
             "Browse all campaign areas" if english else "Alle Kampagnengebiete ansehen"),
            *extra_actions,
            *getattr(self.route_rows, "hover_actions", ()),
            *tool_hints,
            *self.page_tab_hints,
            *((button, HUD_TABS[name][english]) for name, button in self.tabs.items()),
        )

    def _capsule_hints(self):
        """The cards of the level and the clock, each with its button to hide it (Fabi, 30.12.2026)."""
        return tuple((widget, CapsuleCard(self, kind, widget)) for widget, kind in (
            (self.speedrun_clock, "timer"), (self.level_status, "level"), (self.objective_level, "level"))
            if widget.winfo_viewable())

    def _layout_controls(self):
        buttons = self._nav_buttons()
        self.navigation.place_forget()
        if self.content_hidden or not buttons or self.companion.boss_view.bare or self.beginner_view:
            self.navigation.grid_remove()
            return
        vertical = self.vertical_hud
        names = {name for name, _ in buttons}
        for name, surface in self.nav_surfaces.items():
            if name not in names:
                surface.grid_remove()
        for column in range(len(self.nav_surfaces)):
            self.navigation.columnconfigure(column, weight=0, uniform="", minsize=0)
            self.navigation.rowconfigure(column, minsize=0, weight=0, uniform="")
        if vertical:
            self.navigation.grid_remove()
            tile = self.layout.px(VERTICAL_NAV_TILE)
            columns = min(VERTICAL_NAV_COLUMNS, len(buttons))
            self.navigation.configure(bg=self.menu_surface, pady=0, padx=0)
            for widget in (self.header, self.navigation):  # the menu block's round corners stood in the lowest tiles
                square_corners(widget)
            self.navigation.place(in_=self.header, relx=1, x=0, y=0, anchor="ne", width=tile * columns)
            for column in range(columns):
                self.navigation.columnconfigure(column, weight=1, uniform="hud_tools", minsize=tile)
            for index, (name, _) in enumerate(buttons):
                row, column = divmod(index, columns)
                self.navigation.rowconfigure(row, minsize=self.layout.px(VERTICAL_NAV_ROW), weight=1,
                                             uniform="vertical_navigation")
                self.nav_surfaces[name].grid(row=row, column=column, sticky="nsew", padx=0)
            return
        # The outer tabs keep the same room to the edge as between two tabs (Fabi, 18.12.2026).
        self.navigation.configure(bg=self.menu_surface, pady=self.layout.px(2), padx=self.layout.px(NAV_GAP))
        self.navigation.grid()
        for column, (name, _) in enumerate(buttons):
            self.navigation.columnconfigure(column, weight=1, uniform="hud_tools")
            gap = self.layout.px(NAV_GAP) if column < len(buttons) - 1 else 0
            self.nav_surfaces[name].grid(row=0, column=column, sticky="nsew", padx=(0, gap))

    def refresh_experience(self):
        if not self.section_available("endgame"):
            self.endgame_mode = False
            self.endgame_history.clear()
        if not self.section_available(self.guide_section):
            self.guide_section = "quest"
        if not self.section_available("lookup") or not self.lookup_category_available(self.lookup_category):
            if self.lookup_dialog:
                self.lookup_dialog.destroy()
            self.reset_lookup()
        elif self.lookup_entry and not self.lookup_entry_available(self.lookup_entry):
            self.lookup_entry, self.lookup_page = None, 0
        self._layout_controls()
        self._style_tabs()
        self._draw_header()
        self.refresh_guide()

    def _icon_pixels(self, size):
        # Like the text, the larger icons are for the HUD pages, not the fixed rows of the vertical icon bars.
        boost = 1 if getattr(self.layout, "top_bar", False) else ICON_BOOST
        return self.layout.content_px(size * boost * self.layout.scale / 100)

    def _set_hud_icon(self, button, name, size, color, *, artwork=""):
        key = artwork or name, size, color
        if getattr(button, "hud_icon_key", None) != key:
            if name == "brand":
                image = self.app.brand_mark(size)
            else:
                ref, fallback = HUD_ICON_ART.get(name, ("", name))
                image = build_icon(button, artwork or ref, size) or hud_icon(button, fallback, size, color)
            button.configure(image=image)
            button.hud_icon_key = key
            button.hud_icon = image

    def _style_nav_icons(self, event=None):
        theme = self.theme
        px = self.layout.px
        # The main tabs keep the symbol size of colour design B (24 of a 46 pixel tab, Fabi, 18.12.2026: "So nah
        # wie möglich an B"); the larger icons are for the pages below.
        size = self.layout.content_px((26 if self.desktop_mode else 24) * self.layout.scale / 100)
        buttons = self._nav_buttons()
        width = self.navigation.winfo_width()
        english = self.display_language == "en"
        vertical = self.vertical_hud
        labels = {name: HUD_TABS[name][english] for name, _ in buttons
                  if (self.app.hud_icon_labels or (name == "quest" and not self.allows("campaign_tools")))}
        if vertical:
            labels = {}
            size = px(VERTICAL_NAV_ROW - 4)
        font = self.ui_font(9, "bold")
        if width > 1 and buttons and not vertical:
            tile_width = (width - (len(buttons) + 1) * px(NAV_GAP)) // len(buttons)
            size = max(1, min(size, tile_width - px(6)))
            for points in (8, 7, 6):
                if all(font.measure(label) <= tile_width - px(4) for label in labels.values()):
                    break
                font = self.ui_font(points, "bold")
        tab_padding = theme.treatment.tab_padding + (3 if self.desktop_mode else 0)
        # The horizontal tabs are a tenth taller (Fabi, 18.12.2026: the head less pressed).
        height = px(VERTICAL_NAV_ROW) if vertical else round((max(px(25), size) + 2 * px(tab_padding)) * 1.1)
        if labels:
            height += font.metrics("linespace") + px(2)
        self.navigation.rowconfigure(0, minsize=height)
        current = self.active_guide_tab
        # Direction B (Fabi, 18.12.2026: "oben die Tabs sind auch noch sehr veraltet"): solid grey tiles, also over a
        # see-through menu bar, without an outline or ring; the chosen tab in the theme's blue, every sign white.
        # Solid, not see-through like the cards: a see-through tab let the game show through and clicks pass it
        # (Fabi, 18.12.2026). The endgame tab keeps its reddish fill as the one exception ("Die rötliche Farbe darf
        # ... als Exception an diesem Knopf bleiben"). The mode the HUD stands in, campaign or endgame, keeps a faint
        # tint while another tab is open.
        base = theme.control if theme.control != theme.menu_color else mix_color(theme.menu_color, theme.text, .05)
        tile = base
        for name, button in buttons:
            active = name == current
            marked = name == ("endgame" if self.endgame_mode else "quest")
            tint = ENDGAME_TAB_RED if name == "endgame" else theme.active
            if active and name == "endgame":
                background, hover = mix_color(theme.control, tint, .58), mix_color(theme.control, tint, .78)
            elif active:
                background, hover = theme.active, theme.active_hover
            elif marked:
                background = mix_color(base, tint, .25)
                hover = mix_color(background, theme.text, .06)
            else:
                background, hover = tile, mix_color(base, theme.text, .06)
            color = hover_color = theme.text
            border = background
            surface = self.nav_surfaces[name]
            # Design C: the main tabs are round pills with fully round sides (Fabi, 18.12.2026).
            surface.radius = px(7) if vertical else max(px(4), height // 2)
            # The compact top bar keeps its tab row of VERTICAL_NAV_ROW: the button there has the tab's own fill, so
            # its corners need no room inside the round edge (Windows, full suite 18.12.2026: 20 instead of 22 px).
            surface.set_inset(px(1 if vertical else 2), exact=vertical)
            # In the vertical bar the button alone is the tile: rounded once more behind it, two outlines stood one in
            # the other wherever the row was taller than the button (Fabi, 22.12.2026).
            surface.set_colors(bg=self.menu_surface, fill=self.menu_surface if vertical else background,
                               border=self.menu_surface if vertical else border)
            if vertical:
                round_corners(button, surface.radius, background, self.menu_surface, lit=hover)
            else:
                square_corners(button)
            button.configure(bg=background, fg=color, activebackground=hover,
                             activeforeground=hover_color,
                             highlightthickness=0, highlightbackground=border,
                             highlightcolor=theme.text, takefocus=True)
            self._set_hud_icon(button, name, size, color)
            button.configure(text=labels.get(name, ""), compound="top", width=1,
                             height=max(1, height - 2 * surface.inset), padx=0, font=font)
            self._rest_button(button)

    def _rest_button(self, button):
        """A button of the welcome's preview answers no click and no key. It is not disabled: Tk stipples the picture
        of such a button."""
        if self.welcome_sample:
            button.bindtags(tuple(tag for tag in button.bindtags() if tag != "Button"))
            button.configure(command="", takefocus=False, cursor="arrow")

    def _style_quick_icons(self, available):
        theme, px = self.theme, self.layout.px
        english = self.display_language == "en"
        locked = self.welcome_sample is not None or self.app.click_through
        visible = self._visible_quick_buttons()
        vertical = self.vertical_hud
        content_px = self.layout.content_px
        # The horizontal head is about a tenth taller than before, its Runbook mark a little larger than the gear
        # (Fabi, 18.12.2026: less pressed, more room).
        logo_width = content_px(VERTICAL_ICON_WIDTH if vertical else 27)
        size = px(VERTICAL_ICON_ROW - 4) if vertical else min(self._icon_pixels(18), content_px(23))
        space = max(1, available - logo_width)
        tile_width = px(VERTICAL_ICON_WIDTH) if vertical else max(1, min(size + px(8), space // len(visible)))
        size = max(1, min(size, tile_width - px(4)))
        eye_label = ("Einblenden", "Show") if self.content_hidden else ("Ausblenden", "Hide")
        controls = (
            (self.options_button, "settings", "Settings" if english else "Optionen", "#ffffff"),
            (self.eye_button, "eye_off" if self.content_hidden else "eye", eye_label[english],
             status_color(theme, HUD_COLLAPSED_RED) if self.content_hidden else theme.text),
            (self.lock_button, "locked" if locked else "unlocked", "Lock" if english else "Schloss",
             GOLD if locked else status_color(theme, HUD_COLLAPSED_RED)),
        )
        font = self.ui_font(8, "bold")
        show_labels = self.app.hud_icon_labels and not vertical
        if show_labels:
            for points in (8, 7, 6):
                font = self.ui_font(points, "bold")
                if sum(max(tile_width, font.measure(label) + px(6))
                       for button, _, label, _ in controls if button in visible) <= space:
                    break
            else:
                show_labels = False
        height = px(VERTICAL_ICON_ROW) if vertical else max(content_px(28), size + px(8))
        if show_labels:
            height += font.metrics("linespace") + px(1)
        for rail in (self.quick_settings, self.quick_visibility):
            for index in range(2):
                rail.rowconfigure(index, minsize=0, weight=0, uniform="")
                rail.columnconfigure(index, minsize=0)
        # The Runbook mark a twentieth larger than the gear beside it (Fabi, 18.12.2026).
        self._set_hud_icon(self.brand_label, "brand", size if vertical else round(size * 1.05), GOLD)
        clickable = self._brand_clickable
        # Tk stipples the logo in the disabled state. The command gates interaction.
        self.brand_label.configure(bg=self.menu_surface, activebackground=self.menu_surface,
                                   takefocus=clickable and not self.app.click_through,
                                   cursor="hand2" if clickable else "arrow")
        self.brand_label.grid(row=0, column=0, sticky="nsew")
        self.quick_settings.columnconfigure(0, minsize=logo_width)
        self.quick_settings.rowconfigure(0, minsize=height)
        left_width, right_width = logo_width, 0
        right_index = 0
        for column, (button, icon, label, color) in enumerate(controls):
            if button not in visible:
                button.grid_remove()
                continue
            button_width = max(tile_width, font.measure(label) + px(6)) if show_labels else tile_width
            if column == 0:
                self.quick_settings.columnconfigure(1, minsize=button_width)
                button.grid(row=0, column=1, sticky="nsew")
                left_width += button_width
            else:
                self.quick_visibility.columnconfigure(right_index, minsize=button_width)
                self.quick_visibility.rowconfigure(0, minsize=height, weight=int(vertical))
                button.grid(row=0, column=right_index, sticky="nsew")
                right_width += button_width
                right_index += 1
            self._set_hud_icon(button, icon, size, color)
            if button is self.eye_button and not show_labels:
                actions = (("Runbook ausklappen", "Expand Runbook") if self.content_hidden else
                           ("Runbook einklappen", "Collapse Runbook"))
                label = actions[english]
            button.configure(text=label, compound="top" if show_labels else "none", fg=color,
                             disabledforeground=color, activeforeground=color, bg=self.menu_surface, font=font)
            self._rest_button(button)
        if vertical:
            self.quick_settings.rowconfigure(0, weight=1)
        return left_width, right_width, height

    def _tabs_state(self):
        """What the main tabs look like depends on this: the update twice a second leaves them alone without a change."""
        layout = self.layout
        return (self.theme, self.active_guide_tab, self.endgame_mode, self.navigation.winfo_width(), self.vertical_hud,
                self.desktop_mode, layout.dpi, layout.scale, layout.text_size, self.menu_surface,
                self.app.hud_icon_labels,
                self.app.font_style, self.display_language, self.allows("campaign_tools"),
                tuple(name for name, _button in self._nav_buttons()))

    def _style_tabs(self):
        self._style_nav_icons()
        self.tabs_styled = self._tabs_state()

    def apply_theme(self):
        theme = self.theme
        self._refresh_window_background()
        if self.desktop_mode and self.window.winfo_viewable():
            self._style_desktop_frame()
        self._style_chrome()
        self._style_notes()
        self._style_feedback()
        self.guide_update_bar.configure(bg=theme.control)
        self.guide_update_text.configure(bg=theme.control, fg=theme.accent, font=self.ui_font(9))
        for button in (self.guide_update_button, self.guide_later_button):
            button.configure(font=self.ui_font(9, "bold"), **self._button_colors())
        self.route_scroll.colors(theme.control, theme.accent)
        self._style_endgame()
        self._draw_header()
        self.refresh_guide()

    def _style_endgame(self):
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        colors = {"progression": ATLAS_WAYSTONE_TONE, "quests": QUEST, "crafting": "#eaaf79", "affixes": OPTIONAL,
                  "tablets": ATLAS_TABLET_TONE, "tree": ATLAS_TREE_TONE, "farm": self.theme.accent,
                  "advanced": OPTIONAL, "boss": DANGER}
        self.endgame.palette["bg"] = self.hud_bg
        self.endgame.apply_theme(self.theme, surface=self.card_surface,
                                 body_family=self.app.theme_font(theme=self.theme), heading_family=self.app.theme_font(theme=self.theme, heading=True),
                                 control_family=self.app.theme_font(theme=self.theme),
                                 info=self.section_color(INFO), success=self.section_color(SUCCESS),
                                 danger=self.section_color(DANGER),
                                 tab_colors={tab: self.section_color(color) for tab, color in colors.items()},
                                 accents=effects in {"headings", "both"},
                                 term_colors={role: self.section_color(color) for role, color in
                                              {**ROLE_COLORS, "success": SUCCESS}.items()},
                                 tint_sections=effects in {"cards", "both"} and self.card_background != "off",
                                 roomy=self.desktop_mode)

    def check_atlas_item(self, task, checked, others=()):
        """Save a check of the Atlas pages; others are (task, checked) that change with it."""
        if any([self.app.check_item(*change) for change in ((task, checked), *others)]):
            self.update(self.app.state)

    @property
    def card_background(self):
        if self.welcome_sample:
            return self.welcome_sample.background
        value = self.app.card_background
        # On the opaque HUD ground half-transparent cards are drawn solid; "off" stays off.
        return "opaque" if value == "translucent" and self.solid_backdrop and not self.desktop_mode else value

    def _translucent(self, color, opacity):
        """Half-transparent surface without colour key: a key colour for the Linux mirror, else a mix."""
        if self.app.mirrored_background:
            return self.app.translucent_key(color, opacity)
        return mix_color(self.hud_bg, color, opacity)

    @property
    def menu_background(self):
        return "opaque" if self.solid_backdrop else self.app.menu_background

    @property
    def plan_colors(self):
        """The Blueprint planner's palette of this theme: the look of the 2nd-screen window."""
        cached = getattr(self, "_plan_colors", None)
        if cached is None or cached[0] is not self.theme:
            from poe2_build_import_interface_workspace import plan_palette

            cached = self._plan_colors = (self.theme, plan_palette(self.theme))
        return cached[1]

    @property
    def menu_surface(self):
        if self.menu_background == "opaque":
            return self.theme.menu_color
        if self.menu_background == "translucent" and not self.app.color_key:
            return self._translucent(self.theme.menu_color, MENU_TRANSLUCENT_OPACITY)
        return self.hud_bg

    @property
    def card_surface(self):
        return self._card_surface(card_color(self.theme))

    def _solid_surface(self, color):
        """Button design 1 (Fabi, 18.12.2026): what is chosen and the buttons stay solid in the see-through HUD,
        else the game shone through them. They are what is chosen and the grey of the buttons and fields, each with
        its hovers, and the main button; section tints stay see-through. The Runbook's own theme also has the
        website's dark blue family."""
        theme = self.theme
        if not color.startswith("#") or len(color) != 7:
            return False
        if color in _button_greys(theme.button_color, theme.text) or color in _button_greys(theme.active, theme.text):
            return True
        red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
        if getattr(theme, "button", "") and blue - red >= 30 and blue >= green and blue <= 0x70:
            return True
        sand = theme.primary_color
        return sum(abs(int(sand[index:index + 2], 16) - part)
                   for index, part in zip((1, 3, 5), (red, green, blue))) <= 60

    def _card_surface(self, color):
        return color if self._solid_surface(color) else self._tint_surface(color)

    def _tint_surface(self, color):
        """The Tk colour of a card or a section's band: it follows the cards' setting, half-transparent, opaque or
        fully see-through (Fabi, 18.12.2026), also where a band's tint looks like the blue of what is chosen. A see-through
        surface carries its colour as card_backdrop_color for the backdrop window."""
        if self.card_background == "opaque":
            # The cards' grey is made for the half-transparent HUD. Solid it would be the grey of the buttons on it.
            return self.theme.control if color == card_color(self.theme) else color
        if self.card_background == "translucent" and self.desktop_mode:
            return mix_color(self.hud_bg, color, CARD_TRANSLUCENT_OPACITY)
        if self.card_background == "translucent" and not self.app.color_key:
            # Without a colour key the Tk surface is opaque: the preview mixes the colour,
            # the Linux mirror turns a key colour into real partial transparency.
            return self._translucent(color, CARD_TRANSLUCENT_OPACITY)
        return self.hud_bg

    def section_heading_band(self, parent, text, icon, accent=None, *, art="", info=""):
        """A page heading as a grey round band, the title white beside the round icon of the start tiles: art, a
        picture or (picture, zoom), in its dark disc, else the sign's picture or the sign in white (Fabi, 19.12.2026:
        the FAQ's pages still opened on the coloured band with the old line signs; colours direction B since
        18.12.2026, grey as the ground). accent is no longer shown. info stands behind a round i at the right."""
        px = self.layout.px
        color, sign = card_color(self.theme), self.theme.text
        # Like the cards half-transparent, opaque or off.
        fill = self._tint_surface(color)
        band = RoundedSurface(parent, bg=parent.cget("bg"), fill=fill, border=fill, radius=px(9), inset=px(2),
                              border_inset=0)
        band.card_backdrop_color = color
        if info:
            info_mark(self, band.body, text, info).pack(side="right", padx=(px(4), px(5)))
        heading = tk.Label(band.body, text=text, bg=fill, fg=self.theme.text, font=self.title_font(13, "bold"),
                           anchor="w", justify="left", compound="left", padx=px(7), pady=px(4), bd=0)
        ref, glyph = HUD_ICON_ART.get(icon, ("", icon))
        art, zoom = art if isinstance(art, tuple) else (art, 0)
        size = self._icon_pixels(30)
        # The Runbook's own book is a picture, not a glyph (the Runbook's shortcuts).
        image = (self.app.brand_mark(size) if icon == "brand" else
                 disc_icon(heading, size, art=art or ref or None, glyph=glyph, color=sign,
                           ground=mix_color(self.theme.control, "#000000", .3), zoom=zoom if art else 0))
        heading.configure(image=image)
        heading.hud_icon, heading.hud_icon_key = image, (glyph, size, sign)
        heading.pack(fill="x", padx=(px(2), 0))

        def wrap(event):
            width = max(1, event.width - size - px(20))
            if heading.winfo_pixels(heading.cget("wraplength")) != width:
                heading.configure(wraplength=width, text=whole_words(heading, self.title_font(13, "bold"), text, width))

        heading.bind("<Configure>", wrap)
        band.pack(fill="x", pady=(0, px(6)))
        band.heading = heading
        return band

    def notice_card(self, parent, text, detail=""):
        """What a page has to say instead of its content, such as prices that are not there: a quiet card, its reason
        in a second line (Fabi, 22.12.2026: no loose lines on the page)."""
        px, theme = self.layout.px, self.theme
        card = self.card_shell(parent, radius=px(12), inset=px(4))
        card.pack(fill="x", pady=(0, px(6)))
        card.body.guide_card_color = card.fill
        self.pack_message(card.body, text, points=11, padding=4)
        if detail:
            self.pack_message(card.body, detail, tone="muted", points=10, padding=4)
        return card

    def section_band_color(self, accent):
        """The solid band of a section (Kachel proposal A): the card grey with the section's colour mixed in."""
        return mix_color(self.theme.control, accent, .26 if self.color_intensity == "strong" else .18)

    def card_shell(self, parent, *, bg=None, fill=None, border="", radius=5, inset=3, border_inset=1):
        """Keep the logical color separate from the key used by the native HUD. A card has no edge, its surface sets
        it off (Fabi, 22.12.2026: no frames); one in the card's own colour would show as a thin line around a
        see-through card, so it counts as none."""
        bg = parent.cget("bg") if bg is None else bg
        fill = card_color(self.theme) if fill is None else fill
        # Design C: every card has round corners.
        radius = max(radius, self.layout.px(CARD_RADIUS))
        border = self._soft_card_edge(border, fill)
        surface = RoundedSurface(parent, bg=bg, fill=self._card_surface(fill),
                                 border=self._card_border(border), radius=radius,
                                 inset=inset, border_inset=border_inset)
        surface.card_backdrop_color = fill
        return surface

    def _soft_card_edge(self, border, fill):
        if not border or border in (fill, self._card_surface(fill)):
            return ""
        return mix_color(border, fill, .35) if self.desktop_mode and border.startswith("#") else border

    def set_card_shell(self, surface, *, bg=None, fill=None, border=None):
        if fill is not None:
            surface.card_backdrop_color = fill
        if border is not None:
            # A card keeps the soft edge it was drawn with when its border changes, as for a chosen topic.
            border = self._soft_card_edge(border, getattr(surface, "card_backdrop_color", self.theme.control))
        surface.set_colors(bg=bg, fill=self._card_surface(fill) if fill is not None else None,
                           border=self._card_border(border) if border is not None else None)

    def _card_border(self, color):
        return "" if self.card_background == "off" else color

    def enter(self):
        if self.app.welcome is not None and not self.welcome_sample:
            return
        if not self.app.color_key:
            if self.desktop_mode:
                self.window.attributes("-alpha", 1)
            elif self.background_shape and not self.background_shape.stopped:
                # Linux mirror: the ARGB mirror draws the guide, while the Tk window takes input.
                self.window.attributes("-alpha", 1/255)
            else:
                self.window.attributes("-alpha", self.app.overlay_alpha()/255)
        self.restoring_window = True
        try:
            if self.vertical_hud and not self.layout.has_geometry:
                # Let the first vertical layout settle at a real width before mapping it.
                self.window.geometry(f"{self.layout.width}x{self.layout.height}")
            self.window.deiconify()
            self.window.update_idletasks()
            dpi = self.layout.dpi
            self.layout.restore()
        finally:
            self.restoring_window = False
        rescaled = self.layout.dpi != dpi
        if rescaled:
            self._style_chrome()
            self._draw_header()
        self._apply_entry_click_mode()
        self._schedule_targets()
        if rescaled:
            # The page was drawn before the screen's scaling was known: its fonts follow on their own, its pictures
            # and spacing only when drawn again (Fabi, 18.12.2026: the icons grew after the first Alt+Tab).
            self.refresh_guide()
        else:
            self.update(self.app.state)

    def switch_window_mode(self, enabled):
        was_shown = self.window.state() != "withdrawn"
        if enabled and self.objective_details:
            self.objective_details = False
            self.live_tracker_compact_override = None
        if self.desktop_mode:
            self._flush_desktop_geometry()
        if self.content_hidden:
            self.toggle_content(automatic=True)
        self._clear_wheel_target()
        if self.click_targets:
            self.click_targets.hide()
            if self.app.color_key:
                # Tk rebuilds the native owner when changing window decorations.
                # The old owned hit window cannot be mapped again after that.
                self.click_targets.window.destroy()
                self.click_targets = None
        if self.background_shape:
            self.background_shape.close()
            self.background_shape = None
        self._hide_backdrops()
        self.window.withdraw()
        self.layout.set_second_monitor(enabled)
        self._configure_window_frame()
        self._place_hud_rows()
        if not enabled and self.app.native and self.click_targets is None:
            self._create_click_targets()
        if not enabled and self.app.mirrored_background:
            self.background_shape = BackgroundMirror(self)
        self.apply_theme()
        if was_shown:
            self.enter()

    def _apply_entry_click_mode(self):
        try:
            self.set_click_mode(self.app.click_through)
        except (OSError, tk.TclError):
            if not self.app.click_through:
                raise
            logging.exception("Spielmodus konnte nicht aktiviert werden.")
            self.app.click_through = False
            self.set_click_mode(False)
            self.flash("Bearbeiten · F9 zum Spielen")

    def leave(self):
        self._save_notes()
        self._flush_desktop_geometry()
        self._clear_wheel_target()
        self.layout.finish()
        if self.click_targets:
            self.click_targets.hide()
        if self.background_shape:
            self.background_shape.hide()
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self.window.withdraw()
        self._hide_backdrops()

    def _hide_backdrops(self):
        for background, _ in self.backdrops.values():
            background.withdraw()
        self.backdrop_states.clear()

    def close(self):
        self._clear_live_tracker_feedback()
        self._save_notes()
        self._flush_desktop_geometry()
        if self.tool_job is not None:
            self.app.root.after_cancel(self.tool_job)
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self._clear_wheel_target()
        self._finish_gesture()
        if self.click_targets:
            self.click_targets.hide()
        if self.background_shape:
            self.background_shape.close()
        for job in (self.resize_job, self.feedback_job, self.measuring, self.wheel_job, self.wheel_settle_job,
                    self.backdrop_job, self.lookup_preview_job, self.search_warmup_job,
                    self.objective_fit_job, self.market_poll_job,
                    self.staging_job, self.frame_stage_job, self.retire_job, self.market_render_job,
                    self.desktop_resize_job, self.desktop_cover_job, self.hit_price_job):
            if job:
                self.window.after_cancel(job)
        for background, _ in self.backdrops.values():
            background.destroy()
        self.window.destroy()

    def _style_desktop_frame(self, settle=True):
        # The 2nd-screen window wears the Blueprint planner's title bar: its toolbar colour and soft edge.
        if self.app.native:
            if settle:
                self.window.update_idletasks()  # a changed decoration gets a new frame window once Tk maps it
            colors = self.plan_colors
            self.app.native.style_dialog(self.window, palette=(colors.line, colors.bar, colors.text))

    def set_click_mode(self, enabled):
        if self.desktop_mode:
            desktop_mode = getattr(self.app.native, "set_desktop_mode", None)
            if desktop_mode:
                desktop_mode(self.window)
                self._style_desktop_frame()
            self.header.configure(cursor="arrow")
            self._draw_header()
            return
        if self.app.native:
            self.app.native.set_click_mode(self.window, enabled, alpha=self.app.overlay_alpha(), capture=True)
        if not enabled or self.app.locked_mouse_passthrough:
            self._clear_wheel_target()
        self.header.configure(cursor="arrow" if enabled else "fleur")
        try:
            self._sync_click_mode()
        except (OSError, tk.TclError):
            self.click_targets.hide()
            self.app.native.set_click_mode(self.window, False, capture=True)
            self.header.configure(cursor="fleur")
            raise
        if self.app.locked_mouse_passthrough and self.notes_open:
            self.close_notes(clear_title_focus=True)
        self._draw_header()
        # Fields that type follow the lock, such as the note of the map report.
        for watcher in tuple(self.__dict__.get("lock_watchers", {}).values()):
            watcher()
        self._schedule_targets()
        if self.app.settings_visible():
            self.app.settings.lift()

    def _sync_click_mode(self):
        if self.click_targets and self.window.winfo_viewable():
            # Even with an opaque toolbar, guide controls may have a colour-key
            # background. Keep their hit areas available while moving the HUD.
            if not self.desktop_mode and (self.app.color_key or self.app.click_through or self.menu_background != "opaque"):
                self.click_targets.show()
            else:
                self.click_targets.hide()

    def _mapped(self, event):
        # On Windows Tk can replace the native wrapper when first mapping a
        # toplevel. Styles applied by enter() to the old handle do not survive.
        if (event.widget is self.window and (self.app.color_key or self.desktop_mode) and not self.welcome_sample
                and self.app.current is self and self.app.visible and self.app.welcome is None):
            self._apply_entry_click_mode()
        elif event.widget is self.window and self.desktop_mode and not self.welcome_sample:
            self._style_desktop_frame(settle=False)
        self._schedule_targets()

    def _style_feedback(self):
        """The short message below the level and the clock is a capsule like them."""
        px, theme = self.layout.px, self.theme
        self.feedback.configure(bg=theme.control, fg=theme.text, font=self.ui_font(9, "bold"), padx=px(10), pady=px(3))
        self.feedback.round_again()

    def flash(self, message, shown=1800):
        if self.content_hidden:
            return
        if self.feedback_job:
            self.window.after_cancel(self.feedback_job)
        self.lock_reminder_visible = False
        # Longer words than the HUD is wide go on in a second line; cut in the middle they lost both their ends.
        room = self.shell.winfo_width() - 2 * self.feedback.winfo_pixels(self.feedback.cget("padx"))
        self.feedback.configure(text=message, width=0, wraplength=room if room > 1 else 0, justify="left")
        self.feedback.grid(row=self._hud_row(5), column=0, sticky="w", pady=(0, 3))
        if self.layout.top_bar:
            self._fit_objective_bar()
        self.feedback_job = self.window.after(shown, self._clear_feedback)

    def _clear_feedback(self):
        self.feedback.grid_remove()
        self.feedback_job = None
        if self.layout.top_bar:
            self._fit_objective_bar()

    def _fit_lock_reminder(self, event):
        if self.lock_reminder_visible:
            width = max(1, event.width - 2 * self.feedback.winfo_pixels(self.feedback.cget("padx")))
            if self.feedback.winfo_pixels(self.feedback.cget("wraplength")) != width:
                self.feedback.configure(wraplength=width)

    def sync_lock_reminder(self):
        if self.feedback_job:
            return
        unlocked_at = self.app.hud_unlocked_at
        due = (unlocked_at is not None and time.monotonic() - unlocked_at >= HUD_UNLOCK_REMINDER_SECONDS
               and self.app.hud_visible and not self.desktop_mode and not self.content_hidden)
        if due:
            message = ("Please lock the in-game view again. Some Runbook features may be limited while it is unlocked."
                       if self.display_language == "en" else
                       "Bitte sperre die Spielansicht wieder. Sonst können Runbook-Funktionen eingeschränkt sein.")
            if self.lock_reminder_visible and self.feedback.winfo_manager() and self.feedback.cget("text") == message:
                return
            self.lock_reminder_visible = True
            self.feedback.configure(text=message, width=1, anchor="w", justify="left")
            self.feedback.grid(row=self._hud_row(5), column=0, sticky="ew", pady=(0, 3))
        elif self.lock_reminder_visible:
            self.lock_reminder_visible = False
            self.feedback.grid_remove()
        else:
            return
        if self.layout.top_bar:
            self._fit_objective_bar()

    def _fit_guide_update(self, event):
        width = max(1, event.width - 2 * self.guide_update_text.winfo_pixels(self.guide_update_text.cget("padx")))
        if self.guide_update_text.winfo_pixels(self.guide_update_text.cget("wraplength")) != width:
            self.guide_update_text.configure(wraplength=width)

    def sync_guide_update(self):
        """Offer a newer Runbook, else the newer version of the guide being played, else a tip from the website,
        while the Runbook is expanded. One line serves all; the next follows once one is taken or put off."""
        offer = None
        if not (self.content_hidden or self.welcome_sample):
            waiting = self.app.waiting_guide()  # also hands waiting versions to guides no longer in use
            update = self.app.waiting_runbook_update()
            newcomer = getattr(self.app, "new_character_offer", None)
            offer = (("checklist", newcomer, newcomer) if newcomer else ("runbook", *update) if update else
                     ("guide", *waiting) if waiting else None)
            if offer is None and (tip := self.app.waiting_tip()):
                offer = "tip", tip["id"], (tip_text(tip, self.display_language), bool(tip.get("url")))
        shown = (*offer, self.display_language) if offer else None
        if shown == self.guide_update_shown and bool(shown) == (self.guide_update_bar.winfo_manager() == "grid"):
            return
        self.guide_update_shown = shown
        if shown:
            kind, key, detail, language = shown
            english = language == "en"
            self.guide_update_key = kind, key
            later = "Later" if english else "Später"
            if kind == "checklist":
                text = (f"New character “{detail}” detected. Start a fresh checklist? The old ticks stay saved."
                        if english else f"Neuer Charakter „{detail}“ erkannt. Checkliste neu beginnen? "
                        "Die alten Haken bleiben gespeichert.")
                button = "Start fresh" if english else "Neu beginnen"
                later = "Keep ticks" if english else "Haken behalten"
            elif kind == "runbook":
                label, action = detail
                text = (f"Update available for the Runbook ({label})." if english else
                        f"Update für das Runbook verfügbar ({label}).")
                if action == "install":
                    text += " The Runbook restarts for it." if english else " Das Runbook startet dabei neu."
                button = (("Download" if english else "Herunterladen") if action == "download" else
                          "Update" if english else "Aktualisieren")
            elif kind == "tip":
                text = ("Tip: " if english else "Tipp: ") + detail[0]
                button = "Open" if english else "Ansehen"
                later = ("Hide" if english else "Ausblenden") if detail[1] else "Got it" if english else "Alles klar"
            else:
                text = (f"Update available for the build guide “{detail}”." if english else
                        f"Update für den Build-Guide „{detail}“ verfügbar.")
                button = "Update" if english else "Aktualisieren"
            self.guide_update_text.configure(text=text)
            self.guide_update_button.configure(text=button)
            self.guide_later_button.configure(text=later)
            if kind == "tip" and not detail[1]:
                self.guide_update_button.grid_remove()
            else:
                self.guide_update_button.grid()
            self.guide_update_bar.grid(row=self._hud_row(1), column=0, sticky="ew", pady=(0, 3))
        else:
            self.guide_update_key = None
            self.guide_update_bar.grid_remove()
        if self.layout.top_bar:
            self._fit_objective_bar()
        self._schedule_targets()

    def _take_guide_update(self):
        kind, key = self.guide_update_key or (None, None)
        english = self.display_language == "en"
        if kind == "checklist":
            started = self.app.new_checklist_run()
            self.sync_guide_update()
            self.flash(("Fresh checklist started." if english else "Neue Checkliste begonnen.") if started else
                       "Could not start a new checklist." if english else
                       "Die neue Checkliste konnte nicht gestartet werden.")
        elif kind == "runbook":
            self.app.take_runbook_update()
            self.sync_guide_update()
        elif kind == "tip":
            self.app.close_tip(key, follow=True)
            self.sync_guide_update()
        elif key and self.app.take_website_guide(key):
            self.sync_guide_update()
            self.flash("Build guide updated." if english else "Build-Guide aktualisiert.")

    def _put_off_guide_update(self):
        kind, key = self.guide_update_key or (None, None)
        english = self.display_language == "en"
        if kind == "checklist":
            self.app.keep_checklist()
            self.sync_guide_update()
            self.flash("Your ticks stay." if english else "Deine Haken bleiben.")
        elif kind == "runbook":
            self.app.put_off_runbook_update()
            self.sync_guide_update()
            self.flash("The update is offered again at the next start." if english else
                       "Das Update wird beim nächsten Start wieder angeboten.")
        elif kind == "tip":
            self.app.close_tip(key)
            self.sync_guide_update()
        elif key:
            self.app.put_off_website_guide(key)
            self.sync_guide_update()
            self.flash("The new version applies from the next start." if english else
                       "Die neue Fassung gilt ab dem nächsten Start.")

    def _configured(self, event):
        self._schedule_targets()
        if event.widget is self.window and self.desktop_mode and self.app.native:
            size = event.width, event.height
            if size != self.desktop_size:
                first = self.desktop_size is None
                self.desktop_size = size
                if not first:
                    # Tk relayouts and repaints every card on each drag step (about half a second on a
                    # filled page). The content stays out of the window until the edge comes to rest.
                    held = getattr(self.app.native, "mouse_button_held", None)
                    if self.desktop_resize_job is not None:
                        self.window.after_cancel(self.desktop_resize_job)
                    elif self.shell.winfo_manager() == "pack" and held is not None and held():
                        self.desktop_shell_pack = self.shell.pack_info()
                        self.shell.pack_forget()
                    self.desktop_resize_job = self.window.after(DESKTOP_RESIZE_SETTLE_MS, self._desktop_resize_settled)
                    return
        if event.widget is self.window and not self.resize_job:
            self.resize_job = self.window.after_idle(self._update_dpi)
            if self.desktop_mode or self.lookup_bar.winfo_manager():
                self._refit_route()

    def _desktop_resize_settled(self):
        self.desktop_resize_job = None
        if self.app.closed or not self.window.winfo_exists():
            return
        packing, self.desktop_shell_pack = self.desktop_shell_pack, None
        if packing is not None and not self.shell.winfo_manager():
            packing.pop("in", None)
            self._cover_desktop_content()
            self.shell.pack(**packing)
        if self.resize_job is None:
            self.resize_job = self.window.after_idle(self._update_dpi)
        self._refit_route()

    def _cover_desktop_content(self):
        """Keep the returning content out of sight until Tk has wrapped it at the new size."""
        if self.desktop_cover is None:
            self.desktop_cover = tk.Frame(self.window, bd=0, highlightthickness=0)
        self.desktop_cover.configure(bg=self.hud_bg)
        self.desktop_cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.desktop_cover.lift()
        self.desktop_cover_deadline = time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        if self.desktop_cover_job is not None:
            self.window.after_cancel(self.desktop_cover_job)
        self.desktop_cover_job = self.window.after(MENU_LAYOUT_SETTLE_MS, self._uncover_desktop_content)

    def _uncover_desktop_content(self):
        self.desktop_cover_job = None
        if self.app.closed or not self.window.winfo_exists():
            return
        arranging = (self.desktop_resize_job is not None or self.resize_job is not None or self.measuring is not None
                     or self.staged_rows is not None or self._layout_pending(self.shell)
                     or self._layout_pending(self.route_rows))
        if arranging and time.monotonic() < self.desktop_cover_deadline:
            self.desktop_cover_job = self.window.after(ROUTE_STAGE_POLL_MS, self._uncover_desktop_content)
            return
        self.desktop_cover.place_forget()

    def _queue_desktop_geometry(self):
        if self.restoring_window or not self.layout.capture_desktop_geometry():
            return
        if self.desktop_save_job is not None:
            self.window.after_cancel(self.desktop_save_job)
        self.desktop_save_job = self.window.after(250, self._save_desktop_geometry)

    def _save_desktop_geometry(self):
        self.desktop_save_job = None
        self.layout.save()

    def _flush_desktop_geometry(self):
        changed = self.layout.capture_desktop_geometry()
        if self.desktop_save_job is not None:
            self.window.after_cancel(self.desktop_save_job)
            changed = True
        if changed:
            self._save_desktop_geometry()

    def sync_backdrop(self):
        try:
            self._draw_backdrop()
        finally:
            self.backdrop_job = None

    def _draw_backdrop(self):
        native = self.app.native
        if self.desktop_mode or not self.app.color_key or not self.window.winfo_viewable():
            if self.backdrop_states:
                self._hide_backdrops()
            return

        origin_x, origin_y = self.window.winfo_rootx(), self.window.winfo_rooty()
        menu_rectangles = []
        card_rectangles = []
        settling = ((self.endgame.layout_pending or self.endgame.covering) if self.showing_atlas else
                    self.route_layout_delay and self.route.winfo_manager())
        keep_cards = settling and self.card_background == "translucent" and not (self.notes_open or self.content_hidden)

        def clipped(widget, clip):
            if not widget.winfo_viewable():
                return None
            left, top, right, bottom = clip
            x1, y1, x2, y2 = ClickTargets._size(widget)
            box = max(left, x1), max(top, y1), min(right, x2), min(bottom, y2)
            return box if box[0] < box[2] and box[1] < box[3] else None

        def shade(widget, clip, rectangles, color, *, rounded=False):
            box = clipped(widget, clip)
            if box is None:
                return
            x1, y1, x2, y2 = box
            # Round cards and Design C's round tab bars are shaded with their own corners.
            corners = getattr(widget, "backdrop_corners", 0)  # poe2_overlay_controls.round_off
            whole = box == ClickTargets._size(widget)
            round_edge = rounded and isinstance(widget, (RoundedSurface, RoundBar)) and whole
            if round_edge:
                edge = widget.border_inset
                x1, y1, x2, y2 = x1 + edge, y1 + edge, x2 - edge - 1, y2 - edge - 1
            region = (x1-origin_x, y1-origin_y, x2-origin_x, y2-origin_y, color)
            radius = getattr(widget, "backdrop_radius", None) or getattr(widget, "radius", 0)
            rectangles.append((*region, radius) if round_edge else (*region, corners) if corners and whole else region)

        def shade_card_tree(widget, clip):
            visible = clipped(widget, clip)
            if visible is None:
                return
            color = getattr(widget, "card_backdrop_color", None)
            if color is not None:
                shade(widget, visible, card_rectangles, color, rounded=True)
            for child in children_in_view(widget, visible[1], visible[3]):
                shade_card_tree(child, visible)

        if self.menu_background == "translucent":
            clip = ClickTargets._size(self.window)
            menu = self.header_menu if self.vertical_hud else self.header
            shade(menu, clip, menu_rectangles, self.theme.menu_color)
            shade(self.navigation, clip, menu_rectangles, self.theme.menu_color)
        if self.card_background == "translucent" and not self.content_hidden and not keep_cards:
            if self.showing_objective_bar:
                clip = ClickTargets._size(self.window)
                shade(self.objective_bar, clip, card_rectangles, self.theme.control)
                for button in self.objective_actions.winfo_children():
                    if button.winfo_viewable():
                        shade(button, clip, card_rectangles, button.guide_backdrop_color)
            viewport = self._scroll_widget()
            if viewport.winfo_viewable():
                clip = ClickTargets._size(viewport)
                if self.notes_open:
                    shade(viewport, clip, card_rectangles, self.theme.field_color)
                elif self.showing_atlas:
                    # Like the Linux mirror, the reader itself stays see-through. Detail blocks come first,
                    # so the cards and buttons inside them keep their own colour.
                    left, top = viewport.winfo_rootx(), viewport.winfo_rooty()
                    for x1, y1, x2, y2, color, radius in self.endgame.backdrop_surfaces():
                        whole = left + x1, top + y1, left + x2, top + y2
                        box = (max(clip[0], whole[0]), max(clip[1], whole[1]),
                               min(clip[2], whole[2]), min(clip[3], whole[3]))
                        if box[0] < box[2] and box[1] < box[3]:
                            curve = (radius,) if radius and box == whole else ()
                            card_rectangles.append((box[0] - origin_x, box[1] - origin_y,
                                                    box[2] - origin_x, box[3] - origin_y, color, *curve))
                    shade_card_tree(self.endgame, ClickTargets._size(self.endgame))
                else:
                    for card in self.route_rows.winfo_children():
                        if getattr(card, "guide_card", False):
                            shade(card, clip, card_rectangles, card.guide_backdrop_color)
                        for tile, color in getattr(card, "guide_backdrop_tiles", ()):
                            shade(tile, clip, card_rectangles, color)
                    shade_card_tree(self.route_rows, clip)

        target = native.hwnd(self.window)
        rect = native.positioned_at(target)
        if not rect:
            return
        self._paint_backdrop("menu", target, rect, menu_rectangles, MENU_TRANSLUCENT_OPACITY)
        if not keep_cards:
            self._paint_backdrop("cards", target, rect, card_rectangles, CARD_TRANSLUCENT_OPACITY)

    def _paint_backdrop(self, layer, target, rect, rectangles, opacity):
        backdrop = self.backdrops.get(layer)
        previous = self.backdrop_states.get(layer)
        if not rectangles:
            if backdrop is not None and backdrop[0].state() != "withdrawn":
                backdrop[0].withdraw()
            self.backdrop_states.pop(layer, None)
            return

        native = self.app.native
        alpha = max(1, round(self.app.overlay_alpha() * opacity))
        state = (rect, alpha, rectangles)
        if previous == state and backdrop[0].winfo_viewable():
            return
        if backdrop is None:
            bg = tk.Toplevel(self.app.root, bg=TRANSPARENT)
            bg.withdraw()
            bg.overrideredirect(True)
            bg.attributes("-topmost", True)
            bg.attributes("-alpha", 0.0)
            bg.bind("<Map>", lambda event: self._schedule_targets()
                    if event.widget is bg and not self.app.closed else None, add="+")
            canvas = tk.Canvas(bg, bg=TRANSPARENT, bd=0, highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            self.backdrops[layer] = backdrop = (bg, canvas)
        bg, canvas = backdrop
        if previous is None or previous[2] != rectangles:
            canvas.delete("all")
            for x1, y1, x2, y2, color, *curve in rectangles:
                if curve:
                    # The box is given by its last pixels; its corners follow the card's own round edge exactly.
                    points = arc_rect_points(x1, y1, x2 + 1, y2 + 1, curve[0])
                    canvas.create_polygon(*points, fill=color, outline="")
                else:
                    canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")
        mapped = bg.winfo_viewable()
        if not mapped:
            self.backdrop_states.pop(layer, None)
            bg.geometry(f"{rect[2]}x{rect[3]}+{rect[0]}+{rect[1]}")
            bg.deiconify()
            # The Map event retries once Tk has created the native wrapper.
            # A nested idle drain here can get stuck while the HUD is laying out.
            if not bg.winfo_viewable():
                return
        if not mapped or previous is None:
            native.set_click_mode(bg, True, no_activate=True, alpha=alpha)
        elif previous[1] != alpha:
            native.set_opacity(bg, alpha)
        if not mapped or previous is None or previous[0] != rect:
            # FilterBlade's window lies directly below the HUD, above its backgrounds.
            page = self.app.browser_page
            native.stack_below(bg, page.handle if page is not None and page.handle else target, rect)
        self.backdrop_states[layer] = state

    def _schedule_targets(self, event=None):
        if self.app.browser_page is not None:
            self.app.browser_page.schedule()
        if self.app.native and self.wheel_job is None:
            self.wheel_job = self.window.after_idle(self._sync_wheel_target)
        if self.desktop_mode:
            return
        translucent = self.card_background == "translucent" or self.menu_background == "translucent"
        if self.app.color_key and (translucent or self.backdrop_states) and self.backdrop_job is None:
            self.backdrop_job = self.window.after_idle(self.sync_backdrop)
        # While the wheel turns, the click areas follow once it rests.
        if self.click_targets and self.wheel_settle_job is None:
            self.click_targets.schedule()
        if self.background_shape:
            self.background_shape.schedule()

    def _wheel_settled(self):
        self.wheel_settle_job = None
        self._schedule_targets()

    def _scroll_widget(self):
        if self.notes_open:
            return self.notes_text
        return self.endgame.text if self.showing_atlas else self.route_canvas

    def track_lookup_dialog(self, dialog):
        self.lookup_dialog = dialog

        def closed(_event):
            if self.lookup_dialog is dialog:
                self.lookup_dialog = None
                self._schedule_targets()

        bind_split(dialog, "<Destroy>", closed)
        bind_split(dialog, "<Configure>", lambda _event: self._schedule_targets())
        self._schedule_targets()

    def _clear_wheel_target(self):
        self.wheel_remainder = 0
        if self.app.native:
            self.app.native.set_wheel_target(self, None)

    def _sync_wheel_target(self):
        self.wheel_job = None
        widget = self._scroll_widget()
        dialog = self.lookup_dialog or self.app.welcome or self.app.settings
        rect = None
        if (self.app.current is self and self.app.hud_visible
                and (self.desktop_mode or (self.app.click_through and not self.app.locked_mouse_passthrough))
                and widget.winfo_ismapped() and not self.window.tk.call("grab", "current", str(self.window))):
            x, y = widget.winfo_rootx(), widget.winfo_rooty()
            rect = (x, y, x + widget.winfo_width(), y + widget.winfo_height())
            if widget.yview() == (0.0, 1.0):
                # Nothing to scroll: only a zoomable view takes the wheel, elsewhere it stays with the game.
                rect = (self._wheel_zoom_rect(rect) if widget is self.route_canvas or widget is self.endgame.text
                        else None)
        if rect is not None:
            exclude = ClickTargets._size(dialog) if dialog and dialog.winfo_ismapped() else None
            if self.desktop_mode:
                self.app.native.set_wheel_target(self, rect, exclude, hover_window=self.window)
            else:
                self.app.native.set_wheel_target(self, rect, exclude)
        else:
            self._clear_wheel_target()

    def _update_dpi(self):
        self.resize_job = None
        if self.desktop_mode:
            self._queue_desktop_geometry()
        if self.window.winfo_ismapped() and (self.layout.sync_dpi() | self.layout.sync_content_scale()):
            if self.desktop_mode:
                self.window.minsize(*(self.layout.px(dimension) for dimension in HUD_MIN_SIZE))
            self._style_chrome()
            self._draw_header()
            self.refresh_guide()
            if self.layout.top_bar:
                layout = self.layout
                layout.place(layout.x, layout.y, layout.width, layout.height)
                if self.app.settings_open():
                    self.app.settings.sync_hud_dimensions()
        elif self.desktop_mode and self.window.winfo_ismapped() and not self.notes_open:
            self._update_metrics(self.app.state, self.app.state.get("levelCheck", {}))
        if (self.welcome_sample is None and not self.desktop_mode and not self.restoring_window
                and not self.layout.gesture and self.window.winfo_ismapped()):
            # Tk may have put the HUD back to its natural size; see OverlayLayout._repair_narrow. The welcome's
            # preview HUD is placed by the welcome itself.
            self.layout.repair_narrow()

    def _header_inset(self):
        decorated = self.theme.treatment.motif in {"precision", "temple", "terminal", "ledger"}
        return self.layout.px(18 if decorated else 7)

    def _header_min_points(self):
        # Keep a readable floor even when a large HUD zoom meets a narrow monitor.
        return min(10, int(1000 / (self.layout.text_scale * self.layout.content_scale)))

    def _header_line_points(self):
        """How small a name gets to stay on one line: never below the 10 points it has at 100 %, before that it takes
        a second line (26.12.2026: "Der Brunnen der Seelen" was smaller at 130 % than at 100 %)."""
        return min(10, math.ceil(1000 / (self.layout.text_scale * self.layout.content_scale)))

    def _header_text(self):
        language = self.display_language
        fallback = display_label(CATEGORIES["campaign"], language)
        title = self.area_name or fallback
        return "> " + title if self.theme.treatment.motif == "terminal" else title

    def _draw_header(self, event=None):
        size = self.layout.px
        font = self.title_font(13, "bold")
        title = self._header_text()
        theme = self.theme
        left = theme.treatment.motif in ("terminal", "ledger")
        width = self.header.winfo_width()
        if width <= 1:
            return
        inset = self._header_inset()
        if self.vertical_hud:
            controls_width, right_width, _ = self._style_quick_icons(width)
            show_objective = not self.content_hidden and self.showing_objective_bar
            reader = self.showing_vertical_reader_close
            # Like the campaign's objective, a page's own control row uses the free middle of the header.
            page_bar = self.header_bar if reader else None
            if page_bar is None and self.header_bar is not None and self.header_bar.winfo_manager() == "place":
                self.header_bar.place_forget()
            compact_title = show_objective or page_bar is not None
            gap = size(5)
            start = controls_width + gap
            nav_width = int(self.navigation.place_info()["width"]) if self.navigation.winfo_manager() == "place" else 0
            menu_span = end = width - nav_width
            if reader:
                button_font = self.ui_font(9, "bold")
                english = self.display_language == "en"
                buttons = [(self.vertical_reader_close, ("Close view", "Close") if english
                            else ("Ansicht schließen", "Schließen"))]
                if self.reader_clipped:
                    buttons.append((self.vertical_reader_expand, self._reader_height_labels(english)))
                else:
                    self.vertical_reader_expand.place_forget()
                available = max(1, (end - start) // 2)
                labels = [full for _, (full, _) in buttons]
                if sum(button_font.measure(label) + size(22) + gap for label in labels) > available:
                    labels = [short for _, (_, short) in buttons]
                button_height = max(size(VERTICAL_ICON_ROW), button_font.metrics("linespace") + size(4))
                for (button, _), label in zip(buttons, labels):
                    # Room beside the words for the whole round end (round_off keeps the corners off the label).
                    button_width = min(available, button_font.measure(label) + size(22))
                    button.configure(text=label, font=button_font, padx=size(10), pady=0, **self._button_colors())
                    end -= button_width + gap
                    button.place(x=end, rely=.5, anchor="w", width=button_width, height=button_height)
                end -= gap
            else:
                self.vertical_reader_close.place_forget()
                self.vertical_reader_expand.place_forget()
            points = 12 if width >= size(600) else min(10, round(1100 / self.layout.text_scale))
            font = self.title_font(points, "bold")
            title_limit = min(font.measure("MMMMMMMM"), (end - start) // 4) if compact_title else end - start
            if page_bar is not None and not show_objective:
                # Next to a page's controls the area name may wrap between words, never inside one.
                title_limit = max(title_limit, max(map(font.measure, title.split() or [""])))
            clock = self.speedrun_clock
            show_clock = (not self.content_hidden and self.app.timer_visible and self.allows("timers")
                          and bool(clock.text))
            title_width = max(1, min(font.measure(title) + gap, title_limit + gap))
            if show_clock:
                self._show_vertical_clock(clock.text, clock.running)
                clock_width = int(clock.cget("width"))
                # Room for the hours from the start, so the bar beside it does not move in a long run.
                clock_room = clock_width + max(0, clock.font.measure(widest_time("0:00:00", clock.font))
                                               - clock.font.measure(widest_time(clock.text, clock.font)))
                title_width = max(1, min(end - start, max(title_width, clock_room)))
            menu_end = start + title_width if compact_title else menu_span
            self.header.configure(bg=self.hud_bg)
            self.header.delete("all")
            self.header_menu.configure(bg=self.menu_surface)
            self.header_menu.place(x=0, y=0, width=menu_end, relheight=0)
            self.quick_settings.place(x=0, y=0, rely=0, anchor="nw", width=controls_width, relheight=0)
            if right_width:
                self.quick_visibility.place(relx=0, x=0, rely=0, anchor="nw", width=right_width,
                                            relheight=0)
            else:
                self.quick_visibility.place_forget()
            self.area_title.configure(text=title, font=font, fg=theme.text, bg=self.menu_surface,
                                      wraplength=max(1, title_width - gap), justify="left", anchor="w",
                                      activeforeground=theme.text, activebackground=self.menu_surface)
            title_x = start if compact_title else start + max(0, end - start - title_width) // 2
            self.area_title.place(x=title_x, rely=0, anchor="w", width=title_width, height="")
            if show_clock:
                if clock.winfo_manager() == "grid":
                    clock.grid_forget()
                clock.place(in_=self.header, x=title_x if compact_title else title_x + (title_width - clock_width) // 2,
                            anchor="nw")
            else:
                clock.place_forget()
            if show_objective:
                objective_start = menu_end
                objective_width = max(1, end - objective_start)
                # At the bottom edge the actions sit above the bar. Keep the offset from _size_objective_header,
                # otherwise every state refresh moves the bar up for a frame.
                bar_y = self.objective_actions.winfo_reqheight() if self.vertical_hud_at_bottom else 0
                self.objective_bar.place(x=objective_start, y=bar_y, rely=0, anchor="nw", width=objective_width)
                self.objective_actions.place(x=objective_start, anchor="nw", width=objective_width)
            if page_bar is not None:
                bar_x = menu_end + gap
                page_bar.place(in_=self.header, x=bar_x, rely=.5, anchor="w", width=max(1, end - bar_x))
            self._draw_vertical_ornaments()
            self._fit_objective_bar()
            return
        self.vertical_reader_close.place_forget()
        self.vertical_reader_expand.place_forget()
        if self.header_bar is not None and self.header_bar.winfo_manager() == "place":
            self.header_bar.place_forget()
        if self.speedrun_clock.winfo_manager() == "place":
            self.speedrun_clock.place_forget()
        self.header_menu.place_forget()
        self.header.configure(bg=self.menu_surface)
        has_favorite = self.notes_open and self.notes_favorite is not None
        star_width = size(25) if has_favorite else 0
        favorite_space = star_width + size(3) if has_favorite else 0
        controls_width, right_width, controls_height = self._style_quick_icons(
            width - 2 * inset - favorite_space - size(45))
        height = max(size(34), font.metrics("linespace") + size(10), controls_height + size(4))
        self.quick_settings.place(x=inset, y=0, rely=.5, anchor="w", width=controls_width, height=controls_height,
                                  relheight=0)
        start = inset + controls_width + size(4)
        right = inset + right_width + favorite_space + size(4)
        if right_width:
            self.quick_visibility.place(relx=1, x=-inset, y=0, rely=.5, anchor="e", width=right_width,
                                        height=controls_height, relheight=0)
        else:
            self.quick_visibility.place_forget()
        if has_favorite:
            self.update_favorite_button(self.notes_favorite, ("menu", "notes"),
                                        "Notes" if self.display_language == "en" else "Notizen")
            self.notes_favorite.configure(bg=self.menu_surface, highlightbackground=self.menu_surface)
            self.notes_favorite.place(relx=1, x=-(inset + right_width + size(2)), rely=.5, anchor="e",
                                      width=star_width, height=height-size(4))
        elif self.notes_favorite is not None:
            self.notes_favorite.place_forget()
        title_x = start if left else width / 2
        usable = width - start - right
        centered_space = width - 2 * max(start, right)
        if not left:
            if font.measure(title) + size(8) <= centered_space:
                usable = centered_space
            else:
                title_x = (start + width - right) / 2
        for points in range(12, self._header_line_points() - 1, -1):
            if font.measure(title) + size(8) <= usable:
                break
            font = self.title_font(points, "bold")
        text_width = max(1, usable - size(8))
        lines = [title]
        if font.measure(title) > text_width:
            # A longer name goes on below instead of ending with "…" (26.12.2026: "Das Geschmolzene Gew…"), in the
            # largest type that keeps its words whole on two lines.
            for points in range(10, self._header_min_points() - 1, -1):
                font = self.title_font(points, "bold")
                lines = tk_lines(font, whole_words(self.header, font, title, text_width), text_width)
                if len(lines) <= 2 and " ".join(lines) == title:
                    break
            title = "\n".join(lines)
        text_height = len(lines) * font.metrics("linespace")
        height = max(height, text_height + size(8))
        if int(self.header.cget("height")) != height:
            self.header.configure(height=height)
        self.header.delete("all")
        if theme.treatment != CLASSIC:
            paint_header(self.header, theme._replace(control=self.menu_surface), width, height, size)
        foreground = theme.accent
        self.area_title.configure(text=title, font=font, fg=foreground, bg=self.menu_surface, anchor="center",
                                  wraplength=0, justify="left" if left else "center",
                                  activeforeground=theme.text, activebackground=self.menu_surface,
                                  disabledforeground=foreground, state="disabled" if self.welcome_sample else "normal")
        # Clear the absolute offset from the vertical HUD before centering.
        title_width = max(1, min(usable, max(map(font.measure, lines)) + size(8)))
        self.area_title.place(x=title_x, y=0, rely=0.5, width=title_width,
                              height=text_height + size(4), anchor="w" if left else "center")
        if theme.treatment.motif == CHRISTMAS_MOTIF:
            title_left = title_x if left else title_x - title_width / 2
            paint_christmas_ornaments(self.header, theme, (start, 0, title_left, height), size)
            paint_christmas_ornaments(self.header, theme, (title_left + title_width, 0, width - right, height), size)

    def _draw_vertical_ornaments(self, event=None):
        canvas, theme, px = self.header_menu, self.theme, self.layout.px
        canvas.delete("christmas_ornament")
        if not (self.vertical_hud and theme.treatment.motif == CHRISTMAS_MOTIF):
            return
        left, top = self.area_title.winfo_x(), self.area_title.winfo_y() + self.area_title.winfo_height()
        # Leave the strip under the wrapped area name clear when the clock uses it.
        if self.speedrun_clock.winfo_manager() == "place":
            left += self.area_title.winfo_width() + px(3)
        paint_christmas_ornaments(canvas, theme, (left, top, canvas.winfo_width() - px(3),
                                                  canvas.winfo_height()), px, limit=5)

    def _style_notes(self):
        px, theme = self.layout.px, self.theme
        # A field to write in: lighter than a card, with a quiet word while it is empty.
        ground = self._tint_surface(theme.field_color)
        self.notes_text.configure(bg=ground, fg=theme.text, insertbackground=theme.text,
                                  selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                                  font=self.ui_font(11), padx=px(9), pady=px(7), spacing1=px(2),
                                  highlightthickness=0)
        self.notes_text.round_again()
        self.note_format.style(font=self.ui_font(11), title_fonts=[self.ui_font(points, "bold") for points in (14, 12, 11)],
                               ink=theme.text, muted=mix_color(theme.field_color, theme.text, .6), accent=theme.text,
                               ground=ground)
        if self.notes_open:
            self._fill_notes_bar()
        self.notes_hint.configure(text="Write notes" if self.app.language == "en" else "Notizen schreiben",
                                  bg=ground, fg=mix_color(theme.field_color, theme.text, .6), font=self.ui_font(11))
        self._sync_notes_hint()

    def _sync_notes_hint(self):
        """The word stands while nothing is written, just behind the caret: the page opens ready to type."""
        px = self.layout.px
        if self.notes_text.compare("end-1c", ">", "1.0"):
            self.notes_hint.place_forget()
        else:
            self.notes_hint.place(x=px(9) + 2, y=px(7) + px(2))

    def _fill_notes_bar(self):
        """The small menu above the notes (Fabi, 23.12.2026): its buttons set the Markdown signs one could type."""
        bar, english, px = self.notes_bar, self.app.language == "en", self.layout.px
        done = self.note_format.has_done()
        look = english, done, self.theme, self.hud_bg, str(self.ui_font(9, "bold"))
        if getattr(bar, "look", None) == look:
            return
        bar.look = look
        bar.configure(bg=self.hud_bg)
        bar.gap = px(4)
        for child in bar.winfo_children():
            child.destroy()
        kinds = self.note_format
        self.notes_buttons = {}
        for key, sign, words, action in (
                ("check", "todo", ("Häkchen", "To-do"), partial(kinds.mark, "check")),
                ("bullet", "bullets", ("Liste", "List"), partial(kinds.mark, "bullet")),
                ("title", "heading", ("Titel", "Title"), partial(kinds.mark, "title")),
                ("bold", "letter_bold", ("Fett", "Bold"), kinds.bold),
                *((("done", "trash", ("Erledigte löschen", "Clear done"), kinds.clear_done),) if done else ())):
            button = self.small_button(bar, words[english], action)
            icon = sign_icon(button, sign, px(13), self.theme.text)
            button.configure(image=icon, compound="left", takefocus=False)
            button.icon = icon
            self.notes_buttons[key] = button
        bar.reflow()

    def _press_area_title(self, event):
        if not self.welcome_sample:
            self._begin_gesture("move", event)
        return "break"

    @property
    def _brand_clickable(self):
        """The brand folds the HUD into its round button, locked for play as well. The second-screen window opens
        the Runbook window from it instead, while it takes input."""
        if self.welcome_sample is not None:
            return False
        return not (self.desktop_mode and self.app.click_through)

    def _brand_pressed(self):
        if not self._brand_clickable:
            return
        if self.desktop_mode:
            self.app.show_runbook_window()
        else:
            self._fold_into_bubble()

    def _brand_menu(self, _event=None):
        # Show, settings, welcome, updates and quit stay one right-click away, also without a tray icon (Linux).
        if self.welcome_sample is None and not self.app.click_through:
            self.app.show_runbook_window()
        return "break"

    def _fold_into_bubble(self):
        """The whole HUD becomes the round Runbook button, centred on the brand or where it was last dragged to."""
        if self.app.bubble_at is not None:
            self.app.set_hud_minimized(self.app.bubble_at)
            return
        brand, size = self.brand_label, self.layout.px(BUBBLE_DIAMETER)
        if brand.winfo_viewable():
            x = brand.winfo_rootx() + (brand.winfo_width() - size) // 2
            y = brand.winfo_rooty() + (brand.winfo_height() - size) // 2
        else:
            x, y = self.layout.x, self.layout.y
        self.app.set_hud_minimized((x, y))

    def _release_brand(self, event):
        gesture = self.layout.gesture
        if gesture:
            _, (start_x, start_y), _ = gesture
            x, y = self.layout.pointer(event)
            self._finish_gesture()
            if max(abs(x - start_x), abs(y - start_y)) > self.layout.px(4):
                return "break"
        if 0 <= event.x < self.brand_label.winfo_width() and 0 <= event.y < self.brand_label.winfo_height():
            self._brand_pressed()
        return "break"

    def _release_area_title(self, event):
        gesture = self.layout.gesture
        if gesture:
            origin = gesture[2][:2]
            self._finish_gesture()
            if (self.layout.x, self.layout.y) != origin:
                return "break"
        title = self.area_title
        if (title.cget("state") != "disabled" and
                0 <= event.x < title.winfo_width() and 0 <= event.y < title.winfo_height()):
            self.toggle_notes(from_pointer=True)
        return "break"

    def _read_saved_notes(self):
        if self.saved_notes is not None:
            return self.saved_notes
        try:
            self.saved_notes = self.notes_store.load()
        except (OSError, ValueError):
            logging.exception("Eigene Notizen konnten nicht gelesen werden.")
            self.flash("Could not read local notes." if self.display_language == "en"
                       else "Eigene Notizen konnten nicht gelesen werden.")
            self.saved_notes = NoteContent()
        return self.saved_notes

    def _load_notes(self):
        if not self.notes_loaded:
            self.note_images.load(self._read_saved_notes())
            self._sync_notes_hint()
            self.notes_loaded = True

    def struck_font(self, points):
        """The HUD's letters with a line through them, for a point that is done."""
        kept = self.__dict__.setdefault("struck_fonts", {})
        font = kept.setdefault(points, tkfont.Font(root=self.window))
        font.configure(**{**tkfont.Font(root=self.window, font=self.ui_font(points)).actual(), "overstrike": True})
        return font

    def note_tasks(self):
        """The points to tick off in the notes, for the hideout's own list."""
        return tasks(self._read_saved_notes().text)

    def tick_note(self, line, done):
        """Ticks a point of the notes from the hideout and keeps it at once."""
        self._load_notes()
        if self.note_format.tick(line, done):
            self._save_notes()

    def _paste_notes_image(self, _event):
        if not self.notes_open or not self.app.native:
            return None
        try:
            payloads = self.app.native.clipboard_images(self.window)
            if not payloads:
                return None  # Tk handles text paste normally.
            if self.note_images.insert(payloads):
                return "break"
        except (OSError, ValueError, tk.TclError):
            pass
        self.flash("Could not paste the image." if self.display_language == "en"
                   else "Bild konnte nicht eingefügt werden.")
        return "break"

    def _open_note_image(self, digest):
        """Show a pasted note image larger in its own window, with zoom."""
        english = self.display_language == "en"
        if self.note_viewer is not None:
            self.note_viewer.close()
        layout, theme = self.layout, self.theme
        try:
            data = self.notes_store.read_image(digest)
            self.note_viewer = ImageViewer(
                self.window, data, bounds=layout._work_area(layout.x, layout.y, layout.width, layout.height),
                colors={"bg": theme.panel, "muted": MUTED}, font=self.ui_font(9),
                labels={"title": "Note image" if english else "Notizbild", "fit": "Fit" if english else "Einpassen",
                        "hint": ("Wheel: zoom · Drag: move · Click: 100 % / fit" if english
                                 else "Mausrad: Zoom · Ziehen: verschieben · Klick: 100 % / Einpassen")},
                make_button=self.small_button, on_close=self._note_viewer_closed)
        except (OSError, tk.TclError):
            self.note_viewer = None
            self.flash("Could not open the image." if english else "Bild konnte nicht geöffnet werden.")

    def _note_viewer_closed(self, viewer):
        if self.note_viewer is viewer:
            self.note_viewer = None

    def _notes_modified(self, _event):
        if not self.notes_text.edit_modified():
            return
        self.note_format.refresh()
        self.notes_text.edit_modified(False)
        self._sync_notes_hint()
        self.note_images.record_edit()
        self._fill_notes_bar()
        if self.notes_save_job is not None:
            self.window.after_cancel(self.notes_save_job)
        self.notes_save_job = self.window.after(450, self._save_notes)
        self._queue_notes_fit()

    def _notes_height(self):
        """The height the notes want: all their lines and images, at least the empty page of a few lines."""
        text = self.notes_text
        try:
            pixels = int(text.tk.call(str(text), "count", "-update", "-ypixels", "1.0", "end") or 0)
        except (tk.TclError, ValueError):
            pixels = 0
        padding = int(text.cget("pady")) + int(text.cget("highlightthickness"))
        return max(self.layout.px(170), pixels + 2 * padding) + self.notes_bar.winfo_reqheight() + self.layout.px(4)

    def _queue_notes_fit(self, _event=None):
        if self.notes_open and self.notes_fit_job is None and not self.app.closed:
            self.notes_fit_job = self.window.after_idle(self._fit_notes)

    def _fit_notes(self):
        """The notes page grows downward with its text up to the HUD's height limit, then the notes scroll. It never
        gets shorter than the page it replaced."""
        self.notes_fit_job = None
        if not self.notes_open:
            return
        if self.layout.top_bar:
            self._fit_objective_bar()
            return
        chrome = self.body.winfo_rooty() - self.window.winfo_rooty()
        wanted = chrome + self._notes_height() + self._bottom_chrome_height()
        self.fit_height(max(self.notes_previous_height or 0, wanted))

    def _notes_wheel(self, event):
        self.scroll_guide(event)
        return "break"

    def _save_notes(self, _event=None):
        if self.notes_save_job is not None:
            self.window.after_cancel(self.notes_save_job)
            self.notes_save_job = None
        if not self.notes_loaded:
            return
        value = self.note_images.read()
        if value == self.saved_notes:
            return
        try:
            self.notes_store.save(value)
        except OSError:
            logging.exception("Eigene Notizen konnten nicht gespeichert werden.")
            self.flash("Could not save local notes." if self.display_language == "en"
                       else "Eigene Notizen konnten nicht gespeichert werden.")
            return
        self.saved_notes = value

    def toggle_notes(self, *, from_pointer=False, search_result=False):
        if self.welcome_sample is not None:
            return
        if self.notes_open:
            self.close_notes(clear_title_focus=from_pointer)
            return
        if self.app.locked_mouse_passthrough:
            return
        if not search_result:
            self.search_origin = None
            self.lookup_launch = None
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        self.notes_previous_collapse = self.content_hidden
        if self.content_hidden:
            self.toggle_content(automatic=True)
        self._load_notes()
        self.notes_previous_scroll = self.page_scroll()
        self.notes_open = True
        self._sync_objective_bar()
        self.companion.boss_view.lay_out()
        self._lookup_controls()
        self.notes_previous_height = self.layout.height
        self.route_scroll.pack_forget()
        self.notes_previous_body = tuple((child, child.pack_info()) for child in self.body.pack_slaves())
        for child, _ in self.notes_previous_body:
            child.pack_forget()
        self.telemetry.grid_remove()
        self._fill_notes_bar()
        self.notes_bar.pack(fill="x", pady=(0, self.layout.px(4)))
        self.notes_text.pack(fill="both", expand=True)
        self._draw_header()
        self.window.update_idletasks()
        self._fit_notes()
        self.notes_text.focus_force()
        self._schedule_targets()

    def close_notes(self, *, restore_collapse=True, clear_title_focus=False):
        self._save_notes()
        focused = self.window.focus_get()
        if focused is self.notes_text or (clear_title_focus and focused is self.area_title):
            self.window.focus_set()
        self.notes_open = False
        if self.notes_fit_job is not None:
            self.window.after_cancel(self.notes_fit_job)
            self.notes_fit_job = None
        self.notes_text.pack_forget()
        self.notes_bar.pack_forget()
        for child, info in self.notes_previous_body:
            child.pack(**info)
        self.notes_previous_body = ()
        if restore_collapse and self.content_hidden != self.notes_previous_collapse:
            self.toggle_content(automatic=True)
        if not self.desktop_mode and not self.content_hidden and self.notes_previous_height is not None:
            layout = self.layout
            layout.place(layout.x, layout.y, layout.width, self.notes_previous_height)
        self.notes_previous_height = None
        self._draw_header()
        self.update(self.app.state)
        self._scroll_widget().yview_moveto(self.notes_previous_scroll)
        self._refit_route()
        self._schedule_targets()

    @staticmethod
    def _ink(canvas, x, y, value, font, fg, *, anchor="nw", width=0, outline=False):
        shadow = ((-1, 0), (1, 0), (0, -1), (0, 1)) if outline else ((0, 1),)
        for dx, dy in shadow:
            canvas.create_text(x + dx, y + dy, text=value, font=font, fill="#100e0b", anchor=anchor,
                               width=width, tags="ink")
        canvas.create_text(x, y, text=value, font=font, fill=fg, anchor=anchor, width=width, tags="ink")

    def pack_message(self, parent, value, *, tone="text", points=11, padding=3, marker=False, highlight=None,
                     font=None, body_color=None, term_colors=None, manual_colors=None, check_state=None,
                     lead="", lead_tone="info", term_refs=None, glossary_colors=False, faq_link=None,
                     plain=False, word_art=None, word_icons=None, everyday=()):
        palette = {"text": self.theme.text, "gold": self.theme.accent, "muted": MUTED, "info": INFO, "quest": QUEST, "optional": OPTIONAL,
                   "danger": DANGER, "success": SUCCESS, "gameplay": self.theme.text,
                   "gameplay_title": GAMEPLAY_TITLE, "build": self.theme.accent}
        color = palette[tone]
        canvas = tk.Canvas(parent, bg=getattr(parent, "guide_card_color", self.hud_bg), bd=0, highlightthickness=0, width=1, height=1)
        if font is None:
            font = self.ui_font(points, "bold" if tone in {"gold", "danger", "info", "quest", "success", "build"}
                                else "normal")
            if tone in {"gold", "quest"}:
                font = self.title_font(points, "bold")
        prefix = lead + " · " if lead else ""
        lead_font = self.ui_font(points, "bold") if lead else font
        value = prefix + str(value)
        build_spans = []
        is_build = (self.guide_section == "build" or (self.guide_section == "lookup"
                    and getattr(self.lookup_entry, "category", None) == "builds"))
        outline_text = is_build and self.card_background != "opaque"
        inline_art = {}
        if is_build:
            value, build_spans = self.app.term_tips.build_markup(value, getattr(self, "build_gem_ids", ()),
                                                                 getattr(self, "build_reference_context", ()))
            if not plain:
                # A gem, passive or glossary term of a build text shows its small picture before the word, no larger
                # than the letters (Fabi, 18.12.2026): pictures bring the guide's text to life.
                for start, _, target, _ in build_spans:
                    try:
                        ref = self.app.term_tips.target_art(target)
                    except (AttributeError, KeyError, TypeError, ValueError):
                        ref = ""
                    # Once per text: a skill named again stays a word.
                    if ref and ref not in inline_art.values():
                        inline_art[start] = ref
        elif not plain and self.guide_section == "lookup":
            # The search's texts (map cards, articles, FAQ): a glossary term with a picture shows it before the
            # word, once per text (Fabi, 18.12.2026: "bei den Begriffen direkt die Icons").
            from poe2_term_tooltip import tooltip_art_ref

            refs = {term_key(phrase): ident for phrase, ident in (term_refs or {}).items()}
            try:
                found = self.app.term_tips.term_entries(value, refs)
            except (AttributeError, KeyError, TypeError, ValueError):
                found = ()
            for start, _, record in found:
                try:
                    ref = tooltip_art_ref(record or {})
                except (AttributeError, KeyError, TypeError, ValueError):
                    ref = ""
                if not ref:
                    # A league mechanic (Abyss, Breach, Delirium …) shows its Atlas picture, else its article's.
                    slug = league_guides().get((record or {}).get("id"), {}).get("slug")
                    ref = TREE_ART.get(slug) or league_visual(slug)[1]
                if ref and ref not in inline_art.values():
                    inline_art[start] = ref
        # word_art {word: picture}: the small picture before each of these words, e.g. the Exalted Orb before "Ex"
        # in prices (Fabi, 18.12.2026).
        for word, ref in (word_art or {}).items():
            for found in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", value):
                if ref:
                    inline_art.setdefault(found.start(), ref)
        # word_icons {word: picture}: the word itself gives way to its picture, e.g. "1 Divine = 271 Ex" shows the Divine
        # and the Exalted Orb without their names (Fabi, 19.12.2026: with the picture the word is not needed).
        hidden = {}
        for word, ref in (word_icons or {}).items():
            for found in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", value):
                if ref:
                    inline_art[found.start()] = ref
                    hidden[found.start()] = found.end()
        # Every price shows its currency's picture in place of the word, in every text the guide draws (poe2_money;
        # Fabi, 22.12.2026: "immer und überall"): "≈ 1.7 Chaos je Map" reads "≈ 1.7 [Chaos Orb] je Map".
        for _first, _last, left, right, currency in money_spans(value):
            if ref := money_art(currency):
                inline_art[left] = ref
                hidden[left] = right
        canvas.term_refs = {term_key(phrase): ident for phrase, ident in (term_refs or {}).items()}
        colors = {term_key(term): shade for term, shade in (term_colors or {}).items()}
        manual = {term_key(phrase): shade for phrase, shade in (manual_colors or {}).items()}
        if glossary_colors:
            accents = list(term_matches(value, {**colors, **manual}))
        else:
            # Same matches as one pattern over ITEM_COLORS, term_colors and manual_colors, but ITEM_COLORS and the
            # route names of the language (route_term_colors) share one cached pattern: boss names and a row's own
            # words get a small one. A merged pattern per guide row cost 11 ms in the VM (20.12.2026).
            language = self.app.language
            route = term_aliases(language)
            shared = item_and_route_names(language) if route.keys() <= colors.keys() else ITEM_COLORS
            accents = list(term_matches(value, shared, colors, manual))
        # The longest name gives the colour, whichever list it comes from (whole_names): "Energy Shield" and "Djinn
        # Barya" stood there in two colours.
        entries = [] if is_build and not glossary_colors else self.app.term_tips.term_entries(value, canvas.term_refs)
        hover_terms = [(start, end) for start, end, _ in entries]
        if glossary_colors:
            terms = []
            for start, end, record in entries:
                guide = league_guides().get(record["id"], {})
                visual = LEAGUE_VISUALS.get(guide.get("slug"))
                terms.append((start, end, visual[0] if visual else LEXICON_ROLE_COLORS.get(record.get("role"))))
            aliases = list(term_matches(value, LEXICON_TERM_COLORS[self.app.language]))
            for start, end, accent in (*whole_names(terms, aliases), *whole_names(aliases, terms)):
                if accent and all(end <= left or start >= right for left, right, _ in accents):
                    accents.append((start, end, accent))
        else:
            accents = whole_names(accents, [(start, end, PALETTE.get(record.get("role")))
                                            for start, end, record in entries])
        if lead:
            accents.insert(0, (0, len(prefix), palette[lead_tone]))
        links = self.link_spans(value)
        if build_spans:
            # Authored gem labels can also be ordinary words in the campaign glossary.
            links = [(a, b, dest) for a, b, dest in links
                     if all(b <= start or a >= end for start, end, _, _ in build_spans)]
            links.extend((a, b, target) for a, b, target, _ in build_spans)
            link_inks = {PALETTE["gem"]: BUILD_TOPIC_ACCENTS["gem"], PALETTE["support"]: BUILD_TOPIC_ACCENTS["gem"],
                         PALETTE["mod"]: BUILD_TOPIC_ACCENTS["passive"], PALETTE["normal"]: self.theme.text}
            accents = [(a, b, link_inks.get(shade, shade)) for a, b, _, shade in build_spans if shade] + accents
            accents.extend((a, b, self.theme.accent) for a, b, _, shade in build_spans if not shade)
        if not self.allows("campaign_tools"):
            links = [(a, b, target) for a, b, target in links if target[0] in ("item", "boss")]
        if faq_link:
            label, ident = faq_link
            faq_spans = list(term_matches(value, {term_key(label): ("faq", ident)}))
            links = faq_spans + links
            accents = [(a, b, self.theme.accent) for a, b, _ in faq_spans] + accents
        if plain:
            # Headings keep one ink, without glossary underlines or term colors.
            accents, hover_terms, links = [], [], []
        if everyday:
            # everyday (keys of term_key): words that are no terms of the game in this text, such as "Wand" for a wall.
            accents, hover_terms = ([span for span in spans if term_key(value[span[0]:span[1]]) not in everyday]
                                    for spans in (accents, hover_terms))
        highlights = highlight if isinstance(highlight, (list, tuple)) else [highlight]
        highlights = [word for word in highlights if word and word in value]
        for word in highlights:
            start = value.index(word)
            end = start + len(word)
            if not any(start < stop and end > begin for begin, stop, _ in accents):
                accents.append((start, end, color))

        default_ink = body_color or (self.theme.text if highlights else color)
        # A level and its number stay on one line (WORDS); unit is the end of what belongs together.
        units = [unit.span() for unit in WORDS.finditer(value)]
        words = []
        # Only create_text knows line breaks.
        glued = "\n" not in value and any(" " in value[start:end] for start, end in units)
        if accents or hover_terms or links or inline_art or glued:
            for start, end, unit in ((*word.span(), unit) for begin, unit in units
                                     for word in WORD.finditer(value, begin, unit)):
                shades = [(max(a, start), min(b, end), shade) for a, b, shade in accents if a < end and b > start]
                cuts = {start, end}
                if is_build:
                    for a, b, _ in shades:
                        cuts.update((a, b))
                edges = sorted(cuts)
                parts = [(a, b, next((shade for left, right, shade in shades if left < b and right > a), default_ink))
                         for a, b in zip(edges, edges[1:])]
                destinations = [(a, b, destination) for a, b, destination in links if a < end and b > start]
                hover = next(((a, b) for a, b in hover_terms if a < end and b > start), None)
                words.append((start, end, unit, parts, destinations, hover))

        drawn_width = 0
        inline_images = {}

        def inline_image(start):
            """The small picture before the word at `start`, as tall as the letters, or None."""
            ref = inline_art.get(start)
            if not ref:
                return None
            if ref not in inline_images:
                inline_images[ref] = build_icon(canvas, ref, max(8, font.metrics("ascent")))
            return inline_images[ref]

        def draw(event):
            nonlocal drawn_width
            width = event.width
            if width <= 1 or width == drawn_width:
                return
            drawn_width = width
            size = self.layout.px
            line_x = size(30 if check_state is not None and marker else
                          26 if check_state is not None else 20 if marker else 4)
            line_y = size(padding)
            canvas.delete("ink")
            if check_state is not None:
                theme = self.theme
                x, side = size(4), size(16)
                y = line_y + max(0, (font.metrics("linespace") - side) // 2)
                # A sharp square box drawn on the canvas, no picture: the round checks, rings or discs, looked blurry
                # and were hardly seen as something to click (Fabi, 18.12.2026). Open, a light edge round a dark
                # box; done, the light box with a dark check mark.
                # Grey in every section (Fabi, 18.12.2026: coloured boxes looked childish).
                check_box(canvas, x, y, side, bool(check_state),
                          theme.accent if check_state else mix_color(theme.control, theme.text, .5),
                          mix_color(theme.control, "#000000", .25), theme.control,
                          tags=("ink", "check_box", "check_mark") if check_state else ("ink", "check_box"))
            if marker:
                x = size(25 if check_state is not None else 8)
                y = line_y + font.metrics("linespace") / 2
                theme = self.theme
                bullet = GOLD if theme.treatment == CLASSIC else theme.accent
                marker_color = {"text": bullet, "gameplay": GAMEPLAY_TITLE}.get(tone, color)
                # Design C: a smooth round dot instead of the old diamond (Fabi, 18.12.2026).
                dot = disc(canvas, max(4, size(6)), self.section_color(marker_color))
                canvas.marker_image = dot
                canvas.create_image(x, y, image=dot, tags=("ink", "marker"))
            right = width - size(4)
            if words:
                x, y = line_x, line_y
                boxes = []  # screen areas of highlighted terms for the glossary tooltips
                link_boxes = []
                waiting = words[::-1]
                while waiting:
                    word_start, word_end, unit, parts, destinations, hover, *joint = waiting.pop()
                    # A word shown as its picture draws only what follows it, such as the ")" of "(255 Ex)".
                    shown = hidden.get(word_start, word_start)
                    if shown > word_start:
                        parts = [(max(a, shown), b, accent) for a, b, accent in parts if b > shown]
                        destinations, hover = [], None
                    span = value[shown:word_end]
                    ink_font = lead_font if word_start < len(prefix) else font
                    advance = ink_font.measure(span + "".join(joint))
                    # A word longer than its line goes on below, at a hyphen or a joint of the compound: its end stood
                    # over the edge of the card (26.12.2026).
                    if not joint and shown == word_start and advance > right - line_x and (
                            pieces := word_pieces(canvas, ink_font, value, word_start, word_end, right - line_x)):
                        waiting.extend((a, b, b, [(max(a, c), min(b, d), shade) for c, d, shade in parts if c < b and d > a],
                                        [place for place in destinations if place[0] < b and place[1] > a],
                                        hover if hover and hover[0] < b and hover[1] > a else None, sign)
                                       for a, b, sign in reversed(pieces))
                        continue
                    picture = inline_image(word_start)
                    lead_width = picture.width() + (size(3) if span and shown == word_start else 0) if picture else 0
                    whole = lead_width + advance + (ink_font.measure(value[word_end:unit]) if unit > word_end else 0)
                    if whole > right - line_x:
                        whole = lead_width + advance
                    if x > line_x and (x + whole > right or joint and value[word_start-1:word_start].strip()):
                        x = line_x
                        y += font.metrics("linespace")
                    if picture:
                        canvas.create_image(x, y + font.metrics("linespace") / 2, image=picture, anchor="w",
                                            tags=("ink", "inline_icon"))
                        x += lead_width
                    for a, b, accent in parts:
                        left = x if a == shown else x + ink_font.measure(value[shown:a])
                        said = value[a:b] + (joint[0] if joint and b == word_end else "")
                        self._ink(canvas, left, y, said, ink_font, self.section_color(accent), outline=outline_text)
                    for start, end, target in destinations:
                        left = x + ink_font.measure(value[word_start:max(word_start, start)])
                        if picture and start <= word_start:
                            # The gem's picture before its name belongs to the link: Fabi clicked "[Bild] Contagion"
                            # in the key gems and nothing happened (19.12.2026, "mal wieder").
                            left -= lead_width
                        right_edge = x + ink_font.measure(value[word_start:min(word_end, end)])
                        bottom = y + font.metrics("linespace")
                        # extend over the space to the next word of the same name
                        if end > word_end:
                            right_edge += font.measure(" ")
                        link_boxes.append((left, y, right_edge, bottom, target))
                        if self.app.tooltips_enabled:
                            canvas.create_line(left, bottom - 1, right_edge, bottom - 1,
                                               fill=self.section_color(self.theme.accent),
                                               dash=(1, max(2, size(3))), tags=("ink", "link_underline"))
                        hover = None  # the link replaces the glossary tooltip on the same words
                    if hover:
                        start, end = hover
                        left = x + ink_font.measure(value[word_start:max(word_start, start)])
                        right_edge = x + ink_font.measure(value[word_start:min(word_end, end)])
                        bottom = y + font.metrics("linespace")
                        boxes.append((left, y, right_edge, bottom, value[start:end]))
                        if self.app.tooltips_enabled:
                            canvas.create_line(left, bottom - 1, right_edge, bottom - 1,
                                               fill=self.section_color(self.theme.accent),
                                               dash=(1, max(2, size(3))), tags=("ink", "term_underline"))
                    x += advance + font.measure(" ")
                canvas.term_boxes = boxes
                changed = links and getattr(canvas, "link_boxes", ()) != link_boxes
                canvas.link_boxes = link_boxes
                if changed:
                    self._schedule_targets()
                if boxes or link_boxes:
                    self.app.term_tips.register(canvas)
            else:
                room = max(20, right - line_x)
                self._ink(canvas, line_x, line_y, whole_words(canvas, font, value, room), font, self.section_color(body_color or color), width=room,
                          outline=outline_text)
            bounds = canvas.bbox("ink")
            if bounds:
                height = max(1, bounds[3] + size(padding))
                if height != canvas.winfo_pixels(canvas.cget("height")):
                    canvas.configure(height=height)

        canvas.bind("<Configure>", draw)
        if links:
            # Every link answers in the game as well: boss and area names in campaign texts had no click area there
            # and ticked a task row instead of opening their page.
            canvas.inline_links = True
            canvas.bind("<ButtonRelease-1>", lambda event: self.open_link_at(canvas, event))
            canvas.bind("<Motion>", lambda event: canvas.configure(
                cursor="hand2" if self.link_at(canvas, event) or getattr(canvas, "invoke", None) else ""))
        canvas.pack(fill="x")
        return canvas

    # Boss and area names in guide texts link to their page -----------------------------------

    def _link_data(self):
        clues = self.app.state.get("routeClues", ())
        bosses = self.companion.data.get("bosses", ()) if self.companion else ()
        campaign = campaign_index(clues)
        areas = {area: act for act, places in campaign.items() for area in places}
        # The state poll creates a new list even if only the live character data has changed.
        # Keep area and boss order because it resolves conflicting aliases.
        key = tuple(areas.items()), tuple((boss["id"], boss["name"]) for boss in bosses)
        if getattr(self, "_link_cache", (None,))[0] != key:
            self._link_cache = (key, link_index(bosses, areas), areas)
        return self._link_cache[1], self._link_cache[2]

    def link_spans(self, value):
        try:
            index, _ = self._link_data()
        except (AttributeError, KeyError, TypeError):
            return []
        return link_spans(value, index, getattr(self, "link_skip", ()))

    @staticmethod
    def link_at(canvas, event):
        for left, top, right, bottom, target in getattr(canvas, "link_boxes", ()):
            if left <= event.x < right and top <= event.y < bottom:
                return target
        return None

    def link_title(self, target):
        kind, ident = target
        language = self.app.language
        if kind == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ()) if boss["id"] == ident), None)
            return boss_text(boss, language)["name"] if boss else ident
        name = area_label(ident, language)
        return ident.title() if name == ident else name

    def open_link_at(self, canvas, event):
        target = self.link_at(canvas, event)
        if target is None or self.welcome_sample:
            return False
        return self.open_link(target)

    def open_link(self, target):
        kind, ident = target
        if kind == "faq":
            entry = faq_entry(self.app.language, ident)
            if entry is None or not self.lookup_entry_available(entry):
                return False
            self.search_origin = self._capture_search_origin()
            self.reset_lookup()
            self.lookup_category, self.lookup_entry = "faq", entry
            self.route_canvas.yview_moveto(0)
            if self.guide_section == "lookup":
                self.refresh_guide()
            else:
                self.select_guide_section("lookup", preserve_lookup=True)
            return True
        if kind == "item":
            key, phase, slot = ident
            self.app.show_build_guide(key, phase, gear_slot=slot)
            return True
        if kind == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ()) if boss["id"] == ident), None)
            if boss:
                self._show_boss(boss)
            return bool(boss)
        if not self.allows("campaign_tools"):
            return False
        if kind in ("gem", "term", "node"):
            entry = self.app.term_tips.build_lexicon_entry(target)
            if entry:
                from_atlas = self.showing_atlas
                if from_atlas:
                    self.search_origin = self._capture_search_origin()
                    self.reset_lookup()
                self.guide_section = "lookup"
                self._style_tabs()
                self._set_lookup("lexicon", query="", entry=entry)
                if from_atlas:
                    self.lookup_history.clear()
            return True
        act = self._link_data()[1].get(ident)
        if act:
            self._show_lookup_area((act, ident))
        return True

    def campaign_area_for_layout(self, ident):
        state = self.app.state
        index = campaign_index(state.get("routeClues", ()))
        for areas in index.values():
            for key, name in areas.items():
                if campaign_layout_id(CATALOG, name, area_clues(state, name)) == ident:
                    return key
        return None

    def pack_task(self, parent, value, task, *, on_checked=None, **options):
        interactive = self.app.checklist_enabled
        if not task or not (interactive or self.campaign_book_open):
            return self.pack_message(parent, value, **options)
        done = self.app.checklist["checked"].get(task, False)
        options.pop("marker", None)
        row = self.pack_message(parent, value, check_state=done, **options)
        if not interactive:
            return row
        row.configure(cursor="hand2", takefocus=True)

        def toggle():
            if self.app.check_item(task, not done):
                if on_checked:
                    on_checked(not done)
                self.update(self.app.state)

        row.invoke = toggle
        row.bind("<ButtonPress-1>", lambda event: row.focus_set())
        row.bind("<ButtonRelease-1>", lambda event: self.open_link_at(row, event) or (toggle()
                 if 0 <= event.x < row.winfo_width() and 0 <= event.y < row.winfo_height() else None))
        row.bind("<space>", lambda event: toggle())
        row.bind("<Return>", lambda event: toggle())
        return row

    def _begin_gesture(self, operation, event):
        if self.welcome_sample or not self.app.click_through:
            self.layout.begin(operation, event)

    def _move_gesture(self, event):
        if self.welcome_sample or not self.app.click_through:
            self.layout.move(event)
            if self.app.browser_page is not None:
                self.app.browser_page.follow()

    def _finish_gesture(self, _event=None):
        if self.welcome_sample:
            if self.layout.gesture:
                origin = self.layout.gesture[2][:2]
                self.preview_moved |= (self.layout.x, self.layout.y) != origin
            self.layout.finish(persist=False)
        else:
            moved = self.layout.gesture is not None
            self.layout.finish()
            if moved and self.app.settings_open():
                self.app.settings.sync_hud_dimensions()

    def set_text_size(self, value):
        """The writing alone larger or smaller; pictures and widths stay as the zoom has them."""
        if self.layout.set_text_size(value):
            self._redraw_scaled()

    def zoom(self, step):
        self.layout.zoom(step)
        self._redraw_scaled()
        self.app._restyle_price_check()

    def _redraw_scaled(self):
        self._style_chrome()
        self._draw_header()
        if self.content_hidden:
            self._place_collapsed()
        if self.app.settings_open():
            self.app.settings.sync_zoom(self)
        self.refresh_guide()

    def _menu_layout_delay(self):
        return MENU_LAYOUT_SETTLE_MS if self.app.native else 0

    def _refit_route(self, event=None):
        if self.app.closed:
            return
        if self.staged_rows is not None:
            # The next page is still arranging itself outside the viewport.
            self._queue_route_stage()
            return
        if self.measuring is not None or self.desktop_resize_job is not None:
            # While the desktop window edge is dragged, the settled resize refits once.
            return
        if self.route_layout_delay:
            # Embedded cards can send several geometry events while a page is mounting.
            self.measuring = self.window.after(self.route_layout_delay, self._queue_route_fit)
        else:
            self._queue_route_fit()

    def _queue_route_fit(self):
        self.measuring = self.window.after_idle(self._flow_route)

    def _stage_route_rows(self, scroll):
        """Arrange a new page at the viewport width but out of sight; the old page stays until it settles.

        Tk wraps labels and flowing tiles over several geometry rounds. Showing the page only
        afterwards avoids half-built frames, repeated HUD resizes and controls that are mapped
        before Windows has painted them.
        """
        rows = self.route_rows
        width = self._route_width()
        self.staged_rows, self.staged_scroll = rows, scroll
        self.staging_deadline = time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        rows.place(x=-width - self.layout.px(40), y=0, width=width)
        self._queue_route_stage()

    def _queue_route_stage(self):
        # Every geometry event of the staged page restarts the quiet period, up to the limit.
        if self.staging_job is not None:
            self.window.after_cancel(self.staging_job)
        remaining = round(1000 * (self.staging_deadline - time.monotonic()))
        quiet = self.route_layout_delay or MENU_LAYOUT_SETTLE_MS
        self.staging_job = self.window.after(max(0, min(quiet, remaining)), self._finish_route_stage)

    def _cancel_route_stage(self):
        if self.staging_job is not None:
            self.window.after_cancel(self.staging_job)
            self.staging_job = None
        self.staged_rows = None
        self._retire_route_frame(self._cancel_frame_stage())

    def _finish_route_stage(self):
        self.staging_job = None
        rows = self.staged_rows
        if rows is None or self.app.closed:
            return
        waiting = time.monotonic() < self.staging_deadline
        width = self.route_canvas.winfo_width()
        if waiting and width > 1 and rows.winfo_width() != width:
            # The HUD changed its width meanwhile: wrap the page again before showing it.
            rows.place_configure(x=-width - self.layout.px(40), width=width)
            self._queue_route_stage()
            return
        if waiting and self._layout_pending(rows):
            self.staging_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_route_stage)
            return
        self.staged_rows = None
        self._show_route_rows(self.staged_scroll, settled=True)
        self._schedule_targets()

    def _show_route_rows(self, scroll, *, settled=False):
        rows, previous = self.route_rows, self.shown_rows
        if rows.winfo_manager() == "place":
            rows.place_forget()
        if rows is not previous:
            self.route_canvas.itemconfigure(self.route_window, window=rows)
            self.shown_rows = rows
            self._retire_route_frame(previous)
        self.wheel_remainder = 0
        if settled:
            # The page already has its final height: resize the HUD once, together with the swap.
            if self.measuring is not None:
                self.window.after_cancel(self.measuring)
            self._flow_route()
            self.route_canvas.yview_moveto(scroll)
        else:
            self.route_canvas.yview_moveto(scroll)
            self._refit_route()

    def _route_width(self):
        """Viewport width for a staged page; a route view that was never shown borrows the shell width.

        _finish_route_stage wraps the page again once the viewport has its real width.
        """
        width = self.route_canvas.winfo_width()
        if width > 1:
            return width
        return self.shell.winfo_width() - 2 * self.layout.px(6) if self.shell.winfo_width() > 1 else 1

    def _route_showing(self):
        """Whether the route view is on screen or about to be mapped by the pending idle round.

        Opening the vertical reader packs the route view in the same call that renders the page.
        """
        if self.route_canvas.winfo_ismapped():
            return True
        if not self.window.winfo_viewable():
            return False
        widget = self.route_canvas
        while widget is not self.window:
            if not widget.winfo_manager():
                return False
            widget = widget.master
        return True

    @staticmethod
    def _layout_pending(widget):
        """Whether Tk has yet to map or size part of a page.

        Tk maps and arranges nested widgets over several idle rounds, so a page can keep its
        final outer size while rows inside are still unplaced.
        """
        stack = [widget]
        while stack:
            for child in stack.pop().winfo_children():
                manager = child.winfo_manager()
                if not manager or manager == "canvas":
                    continue  # Hidden on purpose, or shown by a canvas only within its view.
                if not child.winfo_ismapped() or child.winfo_height() <= 1 < child.winfo_reqheight():
                    return True
                stack.append(child)
        return False

    def _stage_frame(self, frame, done):
        """Arrange a replacement for part of the visible page out of sight, then call done()."""
        self._retire_route_frame(self._cancel_frame_stage())
        width = frame.master.winfo_width()
        frame.place(x=-width - self.layout.px(40), y=0, width=width)
        self.frame_stage = frame, done, time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000
        self.frame_stage_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_frame_stage)

    def _finish_frame_stage(self):
        self.frame_stage_job = None
        if self.frame_stage is None or self.app.closed:
            return
        frame, done, deadline = self.frame_stage
        if not frame.winfo_exists():
            self.frame_stage = None
            return
        if time.monotonic() < deadline and self._layout_pending(frame):
            self.frame_stage_job = self.window.after(ROUTE_STAGE_POLL_MS, self._finish_frame_stage)
            return
        self.frame_stage = None
        done()
        self._schedule_targets()

    def _cancel_frame_stage(self):
        if self.frame_stage_job is not None:
            self.window.after_cancel(self.frame_stage_job)
            self.frame_stage_job = None
        stage, self.frame_stage = self.frame_stage, None
        return stage[0] if stage else None

    def _retained_home(self):
        return self.lookup_home_view[1] if self.lookup_home_view is not None else None

    def _retire_route_frame(self, frame):
        """Hide a replaced page or result list now and destroy it after the new content is on screen."""
        if (frame is None or frame is self.shown_rows or frame is self.staged_rows or frame is self.route_rows
                or frame is self._retained_home() or any(frame is retired for retired in self.retired_frames)
                or not frame.winfo_exists()):
            return
        if not self._menu_layout_delay():
            frame.destroy()  # Without the native HUD there is no settle phase to wait for.
            return
        manager = frame.winfo_manager()
        if manager == "pack":
            frame.pack_forget()
        elif manager == "place":
            frame.place_forget()
        elif manager == "grid":
            frame.grid_forget()
        self.retired_frames.append(frame)
        if self.retire_job is None:
            self.retire_job = self.window.after(ROUTE_RETIRE_MS, self._destroy_retired_frames)

    def _destroy_retired_frames(self):
        self.retire_job = None
        if self.staged_rows is not None or self.frame_stage is not None or self.measuring is not None:
            self.retire_job = self.window.after(ROUTE_RETIRE_MS, self._destroy_retired_frames)
            return
        frames, self.retired_frames = self.retired_frames, []
        kept = (self.shown_rows, self.route_rows, self._retained_home())
        for frame in frames:
            if not any(frame is widget for widget in kept) and frame.winfo_exists():
                frame.destroy()

    def _route_scroll_extent(self, first, last):
        if self.route.winfo_ismapped():
            self.route_scroll.extent(first, last, manage=False)
        self._schedule_targets()

    def height_limit(self):
        layout = self.layout
        return layout.height_limit((layout.x, layout.y, layout.x+layout.width, layout.y+layout.height))

    def compact_height_limit(self):
        layout = self.layout
        return layout.compact_height_limit((layout.x, layout.y, layout.x+layout.width, layout.y+layout.height))

    def _above_atlas(self):
        if self.vertical_hud_at_bottom:
            above = self.layout.px(VERTICAL_SHELL_PADDING)
            if self.atlas_controls.winfo_manager() == "pack":
                above += self.atlas_controls.winfo_reqheight()
        else:
            above = self.endgame.winfo_rooty() - self.window.winfo_rooty()
        return above

    def _fit_atlas_height(self, content_height):
        self.fit_height(content_height + self._above_atlas() + self._bottom_chrome_height())

    def _atlas_room(self):
        """The tallest the Endgame's page may get before its reader scrolls (fit_height); None for the HUD at an edge,
        which opens its pages itself, and while nothing is laid out."""
        layout = self.layout
        if layout.top_bar or self.content_hidden or not self.window.winfo_ismapped():
            return None
        tallest = layout.height if self.desktop_mode else self._height_range()[1]
        return tallest - self._above_atlas() - self._bottom_chrome_height()

    def _height_range(self):
        """The least and the most the HUD's window may be tall where it stands."""
        layout = self.layout
        _, top, _, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        maximum = min(self.height_limit() + layout.extra_height(), bottom - top)
        minimum = min(maximum, layout.px(HUD_MIN_SIZE[1] * layout.scale / 100))
        preferred = self.app.prefs.get(HUD_HEIGHT_LIMIT, maximum)
        # Saved with the slider at its end: as tall as it gets, the row of level and time included.
        own = type(preferred) is int and preferred < self.height_limit()
        limit = min(maximum, max(minimum, preferred)) if own else maximum
        return minimum, max(minimum, min(limit, bottom - layout.y))

    def fit_height(self, wanted):
        layout = self.layout
        if self.desktop_mode or self.content_hidden or (self.welcome_sample and self.welcome_sample.fixed_size):
            return
        if not self.window.winfo_ismapped() or layout.gesture:
            return
        if layout.top_bar:
            if not self.notes_open and (self.objective_details or not self.showing_objective_bar):
                minimum = layout.top_bar_height + self._objective_detail_space()
                limit = self.height_limit()
                if self.showing_vertical_reader_close:
                    # Pages stay compact unless expanded in the header or in Options.
                    compact = self.compact_height_limit()
                    self._set_reader_clipped(int(wanted) > compact)
                    if not self.reader_expanded:
                        limit = min(limit, compact)
                height = min(layout.top_bar_available_height(), max(minimum, min(limit, int(wanted))))
                if layout.height != height:
                    layout.place(layout.x, layout.y, layout.width, height)
            return
        minimum, limit = self._height_range()
        height = max(minimum, min(limit, int(wanted)))
        if layout.height != height:
            layout.place(layout.x, layout.y, layout.width, height)

    def _make_room_for_page(self):
        """Where the rows above and the links below fill the whole HUD, Tk never lays the page out, so it cannot ask for
        its height: the HUD grows first, then the page fits it as always. True when it grew. (23.12.2026: "Ich bin neu"
        at 80 % with the Endgame row and the campaign book showed no step at all.)"""
        if self.layout.top_bar or self.body.winfo_manager() != "grid" or not self.route.winfo_manager():
            return False
        before = self.layout.height
        around = self.shell.winfo_reqheight() - self.route.winfo_reqheight() + 2 * self.layout.px(5)
        if around < before:
            return False
        self.fit_height(around + self.route_rows.winfo_reqheight())
        return self.layout.height != before

    def _flow_route(self):
        self.measuring = None
        if self.staged_rows is not None:
            return  # Showing the staged page fits the HUD to it.
        if self.content_hidden or not self.route.winfo_ismapped():
            self.route_layout_delay = 0
            self._make_room_for_page()
            return
        if not self.body.winfo_ismapped() and self._make_room_for_page():
            return
        width = self.route_canvas.winfo_width()
        if width <= 1 or self.body.winfo_height() <= 1:
            self._make_room_for_page()
            return
        book = self.campaign_book_button
        book_width = book.winfo_reqwidth() if book.winfo_manager() else 0
        if self.route_links.winfo_manager():
            self._place_route_links()
            if self.route_links.pack_info()["side"] == "top":
                book_width = 0  # in a row of their own
        wrap = max(1, width - book_width - self.layout.px(16))
        for child in self.route_links.winfo_children():
            button = getattr(child, "link_button", child)
            if "wraplength" not in button.keys() or hasattr(button, "pill_images"):
                continue  # A round pill keeps its one line: its picture would not grow with the text.
            room = max(1, wrap - getattr(child, "link_inset", 0))
            if button.winfo_pixels(button.cget("wraplength")) != room:
                button.configure(wraplength=room, justify="left")
        if float(self.route_canvas.itemcget(self.route_window, "width")) != width:
            self.route_canvas.itemconfigure(self.route_window, width=width)
            if self.route_layout_delay:
                self._queue_route_fit()
                return
        if self.vertical_hud_at_bottom:
            chrome = self.layout.px(VERTICAL_SHELL_PADDING) + self._bottom_chrome_height()
        else:
            chrome = self.route.winfo_rooty() - self.window.winfo_rooty() + self.layout.px(5)
        content_height = self.route_rows.winfo_reqheight()
        if self.guide_section == "lookup" and content_height <= 1 and self.route_rows.winfo_children():
            # A newly mounted page has not requested its final height yet.
            return
        footer = self.route_footer.winfo_reqheight() if self.route_footer.winfo_manager() else 0
        self.route_layout_delay = 0
        self.fit_height(chrome + footer + content_height)
        height = self.window.winfo_height() if self.desktop_mode else self.layout.height
        space = height - chrome - footer
        if page_open(self):  # the page scrolls itself: it takes the room there is
            content_height = min(content_height, max(1, space))
        if content_height > space:
            if not self.route_scroll.winfo_manager():
                self.route_scroll.pack(anchor="e", after=self.route)
            space -= self.route_scroll.winfo_reqheight()
        else:
            self.route_scroll.pack_forget()
        view_height = min(max(1, space), content_height)
        if self.route_canvas.winfo_pixels(self.route_canvas.cget("height")) != view_height:
            self.route_canvas.configure(height=view_height)
        region = f"0 0 {width} {content_height}"
        if self.route_canvas.cget("scrollregion") != region:
            self.route_canvas.configure(scrollregion=region)
        self._schedule_targets()

    def scroll_guide(self, event):
        if self.app.locked_mouse_passthrough:
            return
        delta = {4: 120, 5: -120}.get(getattr(event, "num", None), getattr(event, "delta", 0))
        point = getattr(event, "x_root", None), getattr(event, "y_root", None)
        self.scroll_by(delta, point if None not in point else None)
        if self.desktop_mode:
            return "break"

    def _wheel_zoom_rect(self, clip):
        for view in tuple(self.wheel_zoom_views):
            if view.winfo_exists() and view.winfo_viewable():
                x, y = view.winfo_rootx(), view.winfo_rooty()
                rect = (max(x, clip[0]), max(y, clip[1]),
                        min(x + view.winfo_width(), clip[2]), min(y + view.winfo_height(), clip[3]))
                if rect[0] < rect[2] and rect[1] < rect[3]:
                    return rect
        return None

    def _wheel_zoom_view(self, x, y):
        """The zoomable view under the pointer. Geometry, because the click-through HUD hides from hit tests."""
        def inside(widget):
            left, top = widget.winfo_rootx(), widget.winfo_rooty()
            return left <= x < left + widget.winfo_width() and top <= y < top + widget.winfo_height()

        # The Endgame reader holds zoomable views too: the Atlas skill tree.
        viewport = self.endgame.text if self.showing_atlas else self.route_canvas
        if self.notes_open or not viewport.winfo_ismapped() or not inside(viewport):
            return None
        return next((view for view in tuple(self.wheel_zoom_views)
                     if view.winfo_exists() and view.winfo_viewable() and inside(view)), None)

    def scroll_by(self, delta, point=None):
        if self.content_hidden or not delta:
            return
        widget = self._scroll_widget()
        zoomable = widget is self.route_canvas or widget is self.endgame.text
        if zoomable and time.monotonic() - self.route_wheel_at > ROUTE_WHEEL_LATCH_S:
            x, y = point or self.window.winfo_pointerxy()
            view = self._wheel_zoom_view(x, y)
            # A view that cannot zoom further (False) leaves the turn to the reader.
            if view is not None and view.overlay_wheel(delta, x, y) is not False:
                self.wheel_remainder = 0
                return
        if widget.yview() == (0.0, 1.0):
            return
        if zoomable:
            self.route_wheel_at = time.monotonic()
        total = self.wheel_remainder + delta
        if widget is self.endgame.text:
            # Even steps of a tenth of the view, like the campaign route. Three display lines jumped
            # by whole cards, from 100 to 340 px per notch.
            step = max(self.layout.px(40), widget.winfo_height() // 10)
            pixels = int(total * step / 120)
            self.wheel_remainder = total - pixels * 120 / step
            if pixels:
                # Collecting the click areas walks every widget. While the wheel turns, they follow afterwards.
                if self.wheel_settle_job is not None:
                    self.window.after_cancel(self.wheel_settle_job)
                self.wheel_settle_job = self.window.after(WHEEL_SETTLE_MS, self._wheel_settled)
                self.endgame.scroll_pixels(-pixels)
            self._schedule_targets()
            return
        steps, remainder = divmod(abs(total), 120)
        sign = 1 if total >= 0 else -1
        self.wheel_remainder = sign * remainder
        if steps:
            if widget is self.route_canvas:
                # As in the Endgame reader the click areas follow once the wheel rests: collecting them twice per
                # notch made a long page such as the map index lag (Fabi, 19.12.2026).
                if self.wheel_settle_job is not None:
                    self.window.after_cancel(self.wheel_settle_job)
                self.wheel_settle_job = self.window.after(WHEEL_SETTLE_MS, self._wheel_settled)
            widget.yview_scroll(-sign * steps * (3 if widget is self.notes_text else 1), "units")
        self._schedule_targets()

    def _activate_hud_tab(self, section, *, search_result=False):
        # Leaving a tool draws the page below it, and the new one follows at once: only that one.
        with self.drawn_once() if self.tool_shown() is not None else nullcontext():
            self.leave_tool()
            if not search_result:
                self.search_origin = None
                self.lookup_launch = None
                if section == "lookup":
                    self._remember_lookup_launch()
            if section == "quest":
                self._return_to_campaign()
            elif section == "endgame":
                self._open_atlas_return()
            else:
                self.select_guide_section(section)

    def select_guide_section(self, section, *, preserve_lookup=False):
        if section != "lookup":
            self.lookup_launch = None
        if self.notes_open and self.section_available(section):
            self.close_notes(restore_collapse=False)
        if self.section_available(section) and section != self.guide_section:
            previous = self.guide_section
            if previous == "build" and section == "lookup" and self.build_from_lookup:
                preserve_lookup = True
                self.lookup_draft.set(self.lookup_query)
            self.build_from_lookup = section == "build" and previous == "lookup" and preserve_lookup
            if section == "endgame":
                self.endgame_mode = True
                self.endgame_from_lookup = preserve_lookup
                if previous != "lookup":
                    self.endgame.farm_reopens()
                app = getattr(self, "app", None)
                if getattr(app, "in_endgame_map", False):
                    # Folding the Runbook in a map is for entering it, not for the player's own way to the Atlas
                    # (Fabi, 18.12.2026: "Endgame" from the map page folded the HUD away).
                    app.ignored_collapse_triggers = frozenset(app.ignored_collapse_triggers | {"endgame_map"})
            routes = {section, previous}
            if "lookup" in routes and "boss" not in routes and not preserve_lookup:
                self.reset_lookup()
            self.guide_section = section
            self.note_guide_section(section)
            self._layout_controls()
            self._style_tabs()
            self.refresh_guide()

    def _main_home(self):
        if self.endgame_mode:
            self._open_endgame_home()
        else:
            self.select_guide_section("quest")

    def _return_to_campaign(self):
        self.endgame_mode = False
        self.endgame_history.clear()
        if self.objective_details and self.guide_section != "quest":
            self.objective_details = False
        self.select_guide_section("quest")

    def _reader_height_labels(self, english):
        grow, shrink = ("▴", "▾") if self.vertical_hud_at_bottom else ("▾", "▴")
        if self.reader_expanded:
            return (f"{shrink} Collapse" if english else f"{shrink} Einklappen"), shrink
        return (f"{grow} Expand" if english else f"{grow} Ausklappen"), grow

    def _reader_height_hint(self):
        if self.reader_expanded:
            return "Seite wieder kompakt zeigen", "Show the page compact again"
        return "Seite in voller Höhe zeigen", "Show the page at full height"

    def _toggle_reader_height(self):
        self.set_reader_expanded(not self.reader_expanded)

    def set_reader_expanded(self, expanded):
        if expanded == self.reader_expanded:
            return
        self.reader_expanded = expanded
        self._draw_header()
        if self.showing_atlas:
            self.endgame._fit()
        else:
            self._refit_route()

    def _set_reader_clipped(self, clipped):
        if clipped != self.reader_clipped:
            self.reader_clipped = clipped
            self._draw_header()

    def _dock_header_bar(self, bar):
        """Show a page's control row inside the vertical header instead of below it."""
        manager = bar.winfo_manager()
        if manager == "grid":
            bar.grid_remove()
        elif manager == "pack":
            bar.pack_forget()
        if self.header_bar is not bar:
            if self.header_bar is not None and self.header_bar.winfo_manager() == "place":
                self.header_bar.place_forget()
            self.header_bar = bar
        self._draw_header()

    def _undock_header_bar(self, bar):
        if bar.winfo_manager() == "place":
            bar.place_forget()
        if self.header_bar is bar:
            self.header_bar = None

    def _clear_page_controls(self):
        """The header row of the page drawn last goes; the next page brings its own if it has one."""
        docked = self.header_bar is self.page_controls
        self._undock_header_bar(self.page_controls)
        for child in self.page_controls.winfo_children():
            child.destroy()
        self.page_controls.configure(bg=self.hud_bg)
        if docked:
            self._draw_header()

    def _hide_atlas_controls(self):
        self._undock_header_bar(self.atlas_controls)
        self.atlas_controls.pack_forget()

    def _collapse_vertical_reader(self):
        if self.showing_vertical_reader_close:
            self.search_origin = self.lookup_launch = None
            self.endgame_mode = False
            self.objective_details = False
            self.select_guide_section("quest", preserve_lookup=True)

    def _open_atlas_return(self):
        """The Atlas tab lands on the Atlas tree, its home, at first; after a trip elsewhere it returns to the Atlas
        page last open, such as the Atlas quests, the Atlas tree as fallback (Fabi, 18.12.2026). Within the Atlas the
        tab leads home."""
        page = self.atlas_return_page
        if self.guide_section == "endgame" or page not in ENDGAME_READER_PAGES or page == "boss":
            self._open_endgame_home()
            return
        self.endgame_history.clear()
        self.endgame_from_lookup = False
        self._open_endgame_page(page, remember=False)

    def _open_endgame_home(self):
        self.endgame_history.clear()
        self.endgame_from_lookup = False
        self._open_endgame_page("home", remember=False)

    def _back_from_endgame(self):
        if self.endgame_history:
            self._open_endgame_page(self.endgame_history.pop(), remember=False)
        elif self.endgame_from_lookup:
            self.endgame_from_lookup = False
            self.select_guide_section("lookup", preserve_lookup=True)
        else:
            self._open_endgame_home()

    def _open_lookup_tool(self, target):
        entry = make("tools", LOOKUP_TOOL_TITLES[target][self.display_language == "en"], target)
        if not self.lookup_entry_available(entry):
            return
        if target == "regex":
            self.app.regex_state.reset_page()
        elif target == "affixes" and self._open_affixes():
            return
        self.select_guide_section("lookup", preserve_lookup=True)
        self._set_lookup("tools", query="", entry=entry)

    def open_atlas_tab(self, tab, anchor=None, *, page_title=None, from_lookup=False):
        self._open_endgame_page(tab, anchor=anchor, page_title=page_title, from_lookup=from_lookup)

    def _open_endgame_page(self, page, *, remember=True, anchor=None, page_title=None, from_lookup=False):
        if not self.section_available("endgame"):
            return
        page = ATLAS_TAB_ALIASES.get(page, page)
        if page == "tree":
            # The Atlas tree is the Atlas home since 18.12.2026 (Fabi: "sollte immer auf dem Atlas-Tree landen").
            page = "home"
        if tool := ENDGAME_TOOL_ALIASES.get(page):
            self._open_lookup_tool(tool)
            return
        if page not in ENDGAME_READER_PAGES:
            return
        within_endgame = self.guide_section == "endgame"
        if not within_endgame:
            self.endgame_history.clear()
            if not from_lookup and page != "home":
                self.endgame_history.append("home")
        elif remember and self.endgame_page != page:
            self.endgame_history.append(self.endgame_page)
        self.endgame_page = page
        if page != "boss":
            self.atlas_return_page = page
        if page in ENDGAME_READER_PAGES:
            tab = "tree" if page == "home" else page
            if self.endgame.tab != tab:
                self.endgame.page = 0
            if tab == "quests" and anchor:
                self.endgame.select_quest_target(anchor)
            elif tab == "progression" and anchor:
                self.endgame.select_progression_target(anchor)
            self.endgame.tab = tab
            self.endgame.details = False
            self.endgame.focus_title = page_title
        if within_endgame:
            if self.notes_open:
                self.close_notes(restore_collapse=False)
            self.refresh_guide()
        else:
            self.select_guide_section("endgame", preserve_lookup=from_lookup)

    def refresh_guide(self, *, in_place=False):
        """Draws the page anew from its top; in_place keeps where it is scrolled to and draws only what changed."""
        if not in_place:
            self.last_content = None
        if self.showing_atlas:
            self.endgame.invalidate()
        self.update(self.app.state)

    def route_term_colors(self, bosses):
        colors = {term_key(boss_text(boss, self.app.language)["name"]): GOLD for boss in bosses}
        colors.update({name: ROLE_COLORS[TERM_CATALOG[ident]["role"]]
                       for name, ident in term_aliases(self.app.language).items()})
        return colors

    def _layout_image(self, parent, filename):
        try:
            original = tk.PhotoImage(master=parent, file=str(BRAND_IMAGES / filename))
        except tk.TclError as error:
            if filename not in self.missing_layout_images:
                logging.warning("Kampagnenbild %s konnte nicht geladen werden: %s", filename, error)
                self.missing_layout_images.add(filename)
            return
        self.missing_layout_images.discard(filename)
        label = tk.Label(parent, image=original, anchor="w",
                         bg=getattr(parent, "guide_card_color", self.hud_bg), bd=0, padx=0, pady=0)
        label.image = original

        def fit(event):
            scale = max(1, min(8, event.width * 8 // original.width()))
            if scale != getattr(label, "scale", 8):
                label.scale = scale
                label.image = original if scale == 8 else original.zoom(scale).subsample(8)
                label.configure(image=label.image)

        label.bind("<Configure>", fit)
        label.pack(fill="x", padx=4, pady=(2, 5))

    def editor_colors(self, row):
        return {phrase: ROLE_COLORS[role]
                for phrase, role in guide_edit_roles(row, self.app.language).items() if role in ROLE_COLORS}

    def editor_markup(self, row):
        return {"manual_colors": self.editor_colors(row),
                "term_refs": row.get("termRefs", {}).get(self.app.language, {})}

    def _atlas_map_title(self, zone):
        """The name of the Atlas map the character is in, in the HUD's language: the client's log names it in its own
        („Headland“ stood over the card „Landzunge“, 22.12.2026). None outside one or without a lexicon entry."""
        place = self.place_here(zone) if zone else None
        if not zone or not (place or getattr(self.app, "in_endgame_map", False)):
            return None
        website = self.app.website_lexicon()
        area_id = server.get_location_status().get("area_id") or ""
        key = zone, area_id, place, self.display_language, id(website)
        if self.atlas_map_title[0] != key:
            entry = website.get(place or atlas_map_entry(website, zone, area_id)) or {}
            # Several areas can share a page, such as the twelve sites below an Expedition: each keeps its name.
            names = entry.get("areaNames", {}).get(area_id) or entry.get("title") or {}
            self.atlas_map_title = key, names.get(self.display_language) or names.get("en")
        return self.atlas_map_title[1]

    def _bonus_ticked(self, key):
        """Whether the campaign book or its permanent bonuses are on screen and only the checklist differs."""
        previous, page = self.last_content, getattr(self.route_rows, "campaign_page", None)
        if not (self.campaign_bonuses_open or self.campaign_book_open) or not previous:
            return False
        if page is None or not page.winfo_exists():
            return False
        return all(new is self.app.checklist for old, new in zip(previous, key, strict=True) if old != new)

    def update(self, state, *, force=False):
        if self.held_back:
            self.page_due = True
            if force:
                self.last_content = None
            return
        if self.window.winfo_ismapped():
            if self.desktop_mode and self.app.color_key:
                # Restore desktop input on the regular HUD update if the native frame changes.
                self.app.native.set_desktop_mode(self.window)
            self.layout.enforce_width()
        self._sync_objective_bar()
        if self.vertical_hud:
            clock = self.speedrun_clock
            label, running = ("", False) if self.content_hidden else self._speedrun_clock_state(state)
            resized = self._show_vertical_clock(label, running)
            if resized or bool(label) != (clock.winfo_manager() == "place"):
                self._draw_header()
        progress = state.get("progress", {})
        zone = str(progress.get("currentAct", "") or "")
        title = self._atlas_map_title(zone) or area_label(zone, self.display_language)
        if self.welcome_sample:
            title = f"{APP_NAME} · Preview" if self.display_language == "en" else f"{APP_NAME} · Vorschau"
        section = "welcome" if self.welcome_sample else self.guide_section
        checks = self.app.checklist
        confirmation_context = (focus_zone_key(zone), checks["character"].casefold(), checks["runId"])
        if confirmation_context != self.focus_confirmation_context:
            self.focus_confirmations.clear()
            self.focus_jumps.clear()
            self.live_tracker_alternate = None
            self.focus_confirmation_context = confirmation_context
        self.focus_confirmations[:] = [ident for ident in self.focus_confirmations if checks["checked"].get(ident)]
        if history := self.focus_run_history.get(confirmation_context[1:]):
            for ident in tuple(history):
                if not checks["checked"].get(ident):
                    del history[ident]
        town_in_list = (not self.focus_mode and
                        hub_kind(confirmation_context[0].removesuffix(" (past)")) in {"clearfell", "town"})
        # A place of the endgame shows its own page, also where the campaign has an area of that name (Vaal Ruins).
        place = self.place_here(zone) if section == "quest" else None
        live_tracker = (self.app.live_tracker_for_area(zone, any_mode=self.showing_objective_bar or town_in_list,
                                                       alternate=self.live_tracker_alternate)
                        if section == "quest" and not place else None)
        town_view = live_tracker if town_in_list else None
        act_one = live_tracker is not None and self.focus_mode and act_one_focus_area(zone)
        finished_camp = bool(confirmation_context[0] == "clearfell encampment" and checks["checked"].get(GEONOR))
        tracker_context = ((zone_key(zone), checks["character"], checks["runId"], finished_camp,
                            self.experience_level, self.view_mode)
                           if live_tracker else None)
        if tracker_context != self.live_tracker_context:
            self._clear_live_tracker_feedback()
            self.live_tracker_context = tracker_context
            self.beginner_more = False
            town_id = self._town_tip_id(zone) if tracker_context else None
            hidden = set(self.app.prefs.get("hidden_sections", ()))
            # Without Layout and Quests the area tips are the only content Intelligent opens by itself.
            route_hidden = {"Layout", "Quest"} <= hidden
            # The modern page keeps them behind their pill.
            opens_tips = self.view_mode != "modern" and (act_one or town_id is not None)
            show_tips = (not finished_camp and (opens_tips or route_hidden)
                         and not self._town_tips_closed(town_id) and "Tipps" not in hidden)
            self.live_tracker_section = "Tipps" if show_tips else ""
            self.live_tracker_compact_override = None
        if self.showing_objective_bar and act_one:
            detail = self.live_tracker_section or False
            if self.objective_details != detail:
                self.objective_details = detail
                self._sync_objective_bar()
        boss_view = self.companion.boss_view
        boss_view.sync((self.companion.boss_id, *confirmation_context) if section == "boss" else None)
        if section == "boss":
            title = boss_view.title() or title
        if self.live_tracker_feedback_check is not None:
            if checks["checked"].get(self.live_tracker_feedback_check):
                label = "✓ Previous task done" if self.display_language == "en" else "✓ Letzte Aufgabe erledigt"
                if self.live_tracker_feedback.get() != label:
                    self.live_tracker_feedback.set(label)
            else:
                self._clear_live_tracker_feedback()
        if title != self.area_name:
            self.area_name = title
            self._draw_header()
        self._lookup_controls()
        self._sync_page_tabs()
        if self.notes_open:
            self._schedule_targets()
            return
        if self.showing_objective_bar:
            self._render_objective_bar(state, zone, live_tracker, town_view=bool(town_view))
            if not self.objective_details:
                return
        level_check = state.get("levelCheck", {})
        if self.welcome_sample:
            sample_check = server.campaign_level_check("Mausoleum of the Praetor", 10, 10)
            self._update_metrics({}, sample_check)
        elif not self.showing_objective_bar:
            self._update_metrics(state, level_check)
        if self._tabs_state() != self.tabs_styled:
            self._style_tabs()
        self.page_due = self.page_covered()
        if self.page_due:
            if force:
                self.last_content = None
            return
        self.due_scroll = None
        boss_from_lookup = section == "boss" and self.boss_return_section == "lookup"
        lookup_route = section == "lookup" and self.lookup_campaign_result
        book = self.campaign_book_open
        if section == "lookup":
            index = campaign_index(state.get("routeClues", ()))
        if lookup_route:
            act, area = self.lookup_choice or ("", "")
            if area not in index.get(act, {}):
                fallback_act = next(iter(index))
                act, area = next(((act, zone_key(zone)) for act, areas in index.items() if zone_key(zone) in areas),
                                 (fallback_act, next(iter(index[fallback_act]))))
                self.lookup_choice = act, area
            zone = index[act][area]
        if self.showing_atlas:
            # The Atlas is no route page, so another page's header controls go before it shows.
            if self.header_bar is self.page_controls:
                self._clear_page_controls()
            if not self.endgame.winfo_manager():
                self.route_scroll.pack_forget()
                self.route.pack_forget()
                self.route_footer.pack_forget()
                self.endgame.pack(fill="both", expand=True)
                self.endgame.lead_gap = 0
                self.wheel_remainder = 0
            # Below the search bar the bar itself keeps the gap (SEARCH_GAP), as in every other menu.
            lead = 0
            if getattr(self.endgame, "lead_gap", None) != lead:
                self.endgame.lead_gap = lead
                self.endgame.pack_configure(pady=(lead, 0))
            if not self.lookup_bar.winfo_manager() or self.atlas_favorite is not None:
                if self.showing_vertical_reader_close and self.header_bar in (None, self.atlas_controls):
                    if self.atlas_controls.winfo_manager() != "place":
                        self._dock_header_bar(self.atlas_controls)
                elif self.atlas_controls.winfo_manager() != "pack":
                    self._undock_header_bar(self.atlas_controls)
                    self.atlas_controls.pack(in_=self.body, fill="x", padx=self.layout.px(6), before=self.endgame)
                self.atlas_back.configure(**self._button_colors())
                self.back_button(self.atlas_back)
                self._style_home_button(self.atlas_home)
                self.atlas_controls.reflow()
            else:
                self._hide_atlas_controls()
            encounter = state.get("bossEncounter") or {}
            self.endgame.set_encounter(encounter if encounter.get("phase") == "endgame" else None)
            checks = self.app.checklist if self.app.checklist_enabled else None
            # The Atlas opens short in every profile; each block explains in detail on request.
            self.endgame.display(self.guide_mode, checks, default_compact=True)
            if self.atlas_favorite is not None:
                tab = self.endgame.tab
                path, label = ("menu", "endgame"), "Endgame"
                if tab in ATLAS_TABS and tab != "progression":
                    path, label = ("atlas", "menu", tab), display_label(ATLAS_TABS[tab][0], self.display_language)
                self.update_favorite_button(self.atlas_favorite, path, label)
            self._schedule_targets()
            return
        if self.endgame.winfo_manager():
            self._hide_atlas_controls()
            self.endgame.pack_forget()
            self.route.pack(fill="x")
            self.wheel_remainder = 0

        uses_route = section not in {"lookup", "endgame"} or lookup_route
        matches = area_clues(state, zone) if uses_route and not place else ()
        bosses = self.companion.bosses_here(zone) if uses_route and not place else ()
        tracked = checks["checked"] if self.app.checklist_enabled and section != "lookup" else {}
        goal = next_objective({} if section == "lookup" else progress, matches, bosses, tracked) if uses_route else None
        level = level_check.get("characterLevel") or max(1, int(progress.get("level", 1) or 1))
        respec_level = min(100, max(1, level))
        showing_respec = section == "lookup" and self.lookup_entry and self.lookup_entry.target == "respec"
        build = self.companion.current_build() if section == "build" else None
        build_campaign_section = ""
        if build and any(stage.get("guide_section") for stage in build["stages"]):
            location = server.get_location_status()
            if (location.get("enabled") and location.get("status") in {"detected", "last_log_entry"}
                    and not location["atlasLocation"]["kind"]):
                build_campaign_section = area_segment(location.get("area_id") or "") or ""
        stage = self.companion.stage_for_level(build, level, build_campaign_section) if build else None
        build_phase_mode = self.companion.automatic_stage(build, level, build_campaign_section)[1] if build else None
        market = None
        if section == "lookup" and self.lookup_category == "market" and self.market_type:
            load_online = not self.content_hidden and self.window.winfo_ismapped()
            market = self._market_view(online=load_online)
        article_uses_mode = self.lookup_category == "lexicon" and self.lookup_entry is not None
        # The Well of Souls in the endgame shows its own page (poe2_well_endgame_view, Fabi's L124/L130).
        well_page = self.well_endgame_key(zone) if section == "quest" and uses_route and not book else None
        reader_mode = self.guide_mode if section != "lookup" or lookup_route or article_uses_mode else None
        if section in {"quest", "boss"} or self.objective_details == "Boss-Guide":
            reader_mode = self.view_mode
        if book and lookup_route or self.campaign_bonuses_open:
            # An area opened from the campaign book and the way to a bonus follow the player's detail level instead of
            # always the detailed one (Fabi, 18.12.2026). Intelligent has no live goal there: it reads like its tiles.
            reader_mode = (("veteran" if self.default_focus_compact else "basis") if self.focus_mode
                           else self.guide_mode)
        live_zone = zone_key(state.get("progress", {}).get("currentAct"))
        key = (section, zone if uses_route else "", reader_mode, self.app.language, self.app.font_style, goal, matches,
               live_tracker, self._focus_undo_id(live_tracker) if live_tracker else None,
               self.live_tracker_section, self.live_tracker_compact_override, self.objective_details,
               (build["id"], stage["id"], build_phase_mode) if build else None,
               (self.companion.boss_id, *boss_view.key) if section == "boss" else None,
               self.endgame_page if section == "endgame" else None,
               checks if (book or self.campaign_bonuses_open or
                          live_tracker and self.view_mode == "modern" or
                          self.app.checklist_enabled and (section in {"quest", "boss", "build"} or lookup_route))
               else None,
               live_zone == zone_key(zone) if lookup_route else
               live_zone if self.campaign_bonuses_open or book else None,
               (self.lookup_choice, self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
                self.lookup_campaign_result, self.lookup_subcategory, self.lookup_faq_overview)
               if section == "lookup" else None, self.welcome_sample, self.beginner_key(),
               index if (book or self.campaign_bonuses_open) and not lookup_route else None,
               respec_level if showing_respec and "level" not in self.app.respec_values else None,
               id(self.app.website_lexicon()), self.app.tooltips_enabled,
               # The map card of the campaign page: Klippe is two maps, the area id tells which.
               server.get_location_status().get("area_id") if section == "quest" and (place or self.app.in_endgame_map) else None,
               # The hideout's block, its facts and the market stand it shows (Fabi's L25, 18.12.2026).
               self.hideout_key(zone) if section == "quest" and uses_route and not book else None, well_page,
               (market[1:], self.market_type, self.market_league, self.market_unit, self.market_query,
                self.market_show_all)
               if market is not None else None)
        if (not force and market is not None and key != self.last_content and self._market_switch_only(key)
                and callable(getattr(self.route_rows, "retarget_market", None))):
            # League and price currency only restyle their tiles and replace the price list.
            self.route_rows.retarget_market(market)
            self.last_content = key
            self.route_layout_delay = self._menu_layout_delay()
            self._refit_route()
        elif not force and key != self.last_content and self._bonus_ticked(key):
            # A ticked bonus or another run is drawn anew in place: a new page flashed (feedback on the 2.3 beta,
            # 24.12.2026) and lost the place in the book.
            self.route_rows.campaign_page.refresh(state, index)
            self.last_content = key
        elif force or key != self.last_content:
            if self.route_layout_delay and self.measuring is not None:
                self.window.after_cancel(self.measuring)
                self.measuring = None
            # A newer page replaces one that is still being arranged.
            self._cancel_route_stage()
            self.route_layout_delay = self._menu_layout_delay()
            if section == "build" and self.route_layout_delay:
                self.route_layout_delay = BUILD_LAYOUT_SETTLE_MS
            scroll = self.route_canvas.yview()[0] if self.last_content and key[:3] == self.last_content[:3] else 0
            if self.restore_route_scroll is not None:
                scroll = self.restore_route_scroll
            self.drawn_scroll = scroll  # where the page drawn now will stand (LaterRows)
            old_rows, old_links = self.route_rows, self.route_links
            home = (section == "lookup" and not lookup_route and self.lookup_category == "all"
                    and not self.lookup_query and self.lookup_entry is None)
            cached_home = self.lookup_home_view
            home_style = None
            if home:
                home_style = (self.app.language, self.app.font_style, self.theme, self.hud_bg, self.color_intensity,
                              self.card_background, self.layout.dpi, self.layout.scale, self.layout.text_size,
                              bool(self.app.color_key),
                              self.allows("campaign_tools"), self.app.second_monitor_mode,
                              self.desktop_mode and self.allows("endgame"),
                              # The Blueprint planner's tile shows from this level on.
                              self.allows("experimental"),
                              # The vertical HUD lays its tiles out in more columns.
                              self.vertical_hud,
                              self.favorites_visible and tuple(self.app.favorites.items()),
                              # The start page's chosen tab (Liga-FAQ, Marktpreise, Tools), and the builds' while the
                              # HUD has none for them.
                              getattr(self, "lookup_home_tab", None), self.build_tab_shown, self.beginner_key())
            reuse_home = home and cached_home is not None and cached_home[0] == home_style
            if reuse_home:
                self.route_rows = cached_home[1]
            else:
                self.route_rows = tk.Frame(self.route_canvas, bg=self.hud_bg)
                self.route_rows.bind("<Configure>", self._refit_route)
            self.route_links = tk.Frame(self.route_footer, bg=self.hud_bg)
            self.route_links.bind("<Configure>", self._refit_route)
            self.objective_return = self.modern_page = None
            # Individual tools can replace Back for their own subpages while rendering.
            set_command(self.lookup_back, self._search_back)
            self._clear_page_controls()
            if section == "welcome":
                self._render_welcome_sample()
            elif section in {"boss", "build"}:
                if section == "boss":
                    # From the search the bar's own arrow leads back; the bare page of an attack has no bar.
                    if not boss_view.narrow and (boss_view.bare or not (boss_from_lookup or self.beginner_view)):
                        back = self.back_button(self.small_button(self.route_rows, "", self._boss_back), 10)
                        back.pack(anchor="w", pady=(0, self.layout.px(6)))
                        path, name = self._boss_favorite()
                        self._favorite_heading(self.route_rows, path, name)
                self.companion.render(self.route_rows, section, self.guide_mode, level, campaign_section=build_campaign_section)
                if section == "boss" and boss_view.state == "before" and self.boss_return_section == "quest":
                    for boss in self.companion.bosses_here(zone):
                        if boss["id"] != self.companion.boss_id:
                            self._boss_link(boss)
            elif section == "lookup" and not lookup_route:
                if not reuse_home:
                    self._render_lookup(state, index, respec_level, market)
            elif well_page is not None:
                self.render_well_endgame(self.route_rows)
            elif isinstance(self.objective_details, str) and section == "quest":
                self._render_tracker_sections(matches, bosses, goal, zone, heading=self.objective_details, view=live_tracker)
            elif live_tracker and self.focus_mode and not self.showing_objective_bar:
                self._render_live_tracker(live_tracker, matches, bosses, goal, zone)
            else:
                if section == "quest":
                    self._favorite_heading(self.route_rows, ("menu", "quest"), HUD_TABS["quest"][self.app.language == "en"])
                if lookup_route:
                    name = title if zone_key(zone) == zone_key(progress.get("currentAct", "")) else \
                        area_label(zone, self.display_language)
                    if not self._render_area_head(self.route_rows, state, zone, name):
                        self.pack_message(self.route_rows, name, tone="gold")
                self._route_rows(matches, bosses, goal, zone, mode=reader_mode if book else None,
                                 town_view=None if self.showing_objective_bar else town_view)
                self.render_town_tips()
                if (book or section == "quest" and self.app.checklist_enabled) and not self.structured_guide:
                    show_checklist(self, state, zone, matches, bosses, checks, integrated=self.integrated_tasks)
                self.finish_sections()
                if zone and not place:
                    client_id = next((ident for ident, name in server.CLIENT_AREA_IDS.items()
                                      if zone_key(name) == zone_key(zone)), None)
                    if client_id:
                        note = guide_edit("areaNotes", client_id, self.guide_mode)
                        text = note.get(self.app.language)
                        if text:
                            self.pack_task(self.route_rows, text, hud_check_id("area-note", client_id), marker=True,
                                           **self.editor_markup(note))
                if "Boss-Guide" in self.app.prefs.get("hidden_sections", []):
                    for child in self.route_links.winfo_children():
                        # The hideout's buttons stand in this row too; only the boss guide goes.
                        if not getattr(child, "hideout_actions", False):
                            child.destroy()
            if (self.showing_objective_bar and self.objective_details and
                    (self.objective_return is None or not self.objective_return.master.master.winfo_manager())):
                children = self.route_rows.pack_slaves()
                header, body = self.guide_card(self.route_rows, "gameplay_title",
                                               close_action=self._toggle_objective_details)
                header.configure(text="Route", state="disabled", takefocus=False, cursor="arrow",
                                 disabledforeground=header.cget("fg"))
                self.objective_return = header.section_close
                if children:
                    body.master.pack_configure(before=children[0])
            if home and not reuse_home:
                self.lookup_home_view = (home_style, self.route_rows)
            old_links.destroy()
            self._sync_route_footer()
            # The page on screen stays until its replacement is shown; other replaced pages go now.
            if old_rows is not self.route_rows:
                self._retire_route_frame(old_rows)
            if home and not reuse_home and cached_home is not None:
                self._retire_route_frame(cached_home[1])
            self.last_content = key
            if (self.route_layout_delay and not reuse_home and self.route_rows is not self.shown_rows
                    and self._route_showing() and self._route_width() > 1):
                self._stage_route_rows(scroll)
            else:
                self._show_route_rows(scroll)
        elif market is not None and self.route_rows.update_market_results(market[0]):
            self.route_layout_delay = self._menu_layout_delay()
            self._refit_route()
        self._sync_narrow_step()
        self._schedule_targets()

    def _sync_narrow_step(self):
        """The collapsed HUD's slim card of the modern campaign page."""
        if self.narrow_step is None and self.view_mode != "modern":
            return
        from poe2_campaign_modern import sync_narrow

        if sync_narrow(self) and self.content_hidden:
            self._place_collapsed()

    def _place_collapsed(self):
        self.window.update_idletasks()
        padding = 2 * self.layout.px(VERTICAL_SHELL_PADDING) if self.vertical_hud else self.layout.px(10)
        self.layout.collapsed_height = self.shell.winfo_reqheight() + padding
        self.layout.place(self.layout.x, self.layout.y, self.layout.width, self.layout.collapsed_height)

    def guide_topic_grid(self, parent, *, responsive=False, inset=4):
        px = self.layout.px
        topics = tk.Frame(parent, bg=self.hud_bg, width=1)
        topics.guide_backdrop_tiles = []
        topics.pack(fill="x", padx=px(inset) if inset else 0, pady=(0, px(4)))
        topics.columnconfigure((0, 1), weight=1, uniform="guide_topics")
        if responsive:
            columns = 2
            minimum = self.layout.content_px(190 * self.layout.scale / 100)

            def fit(event):
                nonlocal columns
                tiles = topics.winfo_children()
                count = max(2, min(4, len(tiles), event.width // max(1, minimum)))
                if columns == count:
                    return
                for column in range(max(columns, count)):
                    active = column < count
                    topics.columnconfigure(column, weight=int(active), uniform="guide_topics" if active else "")
                for index, tile in enumerate(tiles):
                    row, column = divmod(index, count)
                    tile.grid_configure(row=row, column=column,
                                        padx=(px(4) if column else 0, px(4) if column < count - 1 else 0))
                for row in range((len(tiles) + 1) // 2):
                    active = row * count < len(tiles)
                    topics.rowconfigure(row, weight=int(active), uniform="guide_topics" if active else "")
                columns = count

            topics.bind("<Configure>", fit)
        return topics

    def guide_goal_row(self, parent):
        """Design C: topics as round goal icons in one row, two rows where the HUD is too narrow. row.goal_keep, a
        number, names the tiles that always show; the ones after them only where one row holds them too. Such a row
        stays one row, all its short names in one size; without room for them the pictures stand alone and the names
        are their hints (CompanionPanel.build_hints)."""
        px = self.layout.px
        bg = getattr(parent, "guide_card_color", self.hud_bg)
        row = tk.Frame(parent, bg=bg, width=1)
        row.guide_card_color = bg
        row.pack(fill="x", pady=(0, px(4)))
        row.goal_layout, row.goal_keep = None, 0

        def corner_room(font, name, width):
            """How far a corner may reach into a tile of this width: to the side of its name, or up to the name's
            baseline where no letter it touches hangs below that."""
            side = (width - font.measure(name)) // 2
            reach = px(CARD_RADIUS) - side
            touched = {letter for index, letter in enumerate(name)
                       if min(font.measure(name[:index]), font.measure(name[index + 1:])) < reach}
            return side if touched & set("gjpqyQ") else max(side, px(6) + font.metrics("descent") - 1)

        def fit(event):
            tiles = row.winfo_children()
            if not tiles or event.width <= 1:
                return
            # Below 100 % the pictures and names of a one-size row are smaller and so may its tiles be.
            minimum = px(64 * min(100, self.layout.scale) / 100) if row.goal_keep else px(64)
            columns, shared = len(tiles) if event.width >= minimum * len(tiles) else -(-len(tiles) // 2), None
            picture = self._icon_pixels(40)
            if row.goal_keep:
                def common(count, per_row):
                    """The largest font in which the first tiles have their short names beside each other: with air
                    inside a blue tile, whichever of them is chosen, and closer only where no font leaves that."""
                    names = [tile.goal_short or tile.goal_label for tile in tiles[:count]]
                    return next((font for air in (px(14), px(6)) for font in fonts
                                 if max(map(font.measure, names)) <= event.width // per_row - air), None)

                # A large zoom may set them as small as they are at 100 %.
                fonts = *tiles[0].goal_fonts, *(self.ui_font(min(7, size / self.layout.text_scale))
                                                for size in (800, 750, 700))
                keep = min(row.goal_keep, len(tiles))
                count = next((count for count in range(max(keep, min(len(tiles), event.width // minimum)), keep - 1, -1)
                              if common(count, count)), 0)
                columns, shared = count or keep, common(count, count) if count else None
                for tile in tiles[columns:]:
                    tile.grid_remove()
                tiles = tiles[:columns]
            else:
                columns = max(1, min(columns, event.width // minimum))
            # The cell less its grid gap and the button's own padding and border.
            cell = event.width // columns - px(10)
            for tile in tiles:
                tile.goal_draw(min(picture, event.width // columns - px(6)))
                if row.goal_keep:
                    caption = tile.goal_short or tile.goal_label if shared else ""
                    tile.configure(text=caption, font=shared or fonts[-1])
                    if tile.goal_round:
                        tile.goal_round(corner_room(shared, caption, event.width // columns - px(4)) if shared else
                                        px(CARD_RADIUS))
                    continue
                # The full title where it fits, else the short one, in the smaller font if need be.
                font, caption = tile.goal_fonts[-1], ""
                for candidate in (tile.goal_label, tile.goal_short):
                    fitting = next((font for font in tile.goal_fonts if font.measure(candidate) <= cell), None)
                    if candidate and fitting is not None:
                        font, caption = fitting, candidate
                        break
                if not caption:
                    # A long word ("Fertigkeiten") takes a smaller size instead of losing its ends.
                    words = (tile.goal_short or tile.goal_label).split()
                    fonts = font, *map(self.ui_font, (7.5, 7, 6.5))
                    font = next((font for font in fonts if max(map(font.measure, words)) <= cell + px(4)), fonts[-1])
                    caption = "\n".join(wrap_lines(row, font, " ".join(words), cell + px(4)))
                if tile.cget("text") != caption or str(tile.cget("font")) != str(font):
                    tile.configure(text=caption, font=font)
            if row.goal_layout == (columns, len(tiles)):
                return
            row.goal_layout = columns, len(tiles)
            for column in range(max(len(tiles), 8)):
                active = column < columns
                row.columnconfigure(column, weight=int(active), uniform="guide_goals" if active else "")
            for index, tile in enumerate(tiles):
                line, column = divmod(index, columns)
                tile.grid(row=line, column=column, sticky="new", padx=px(2), pady=(0, px(4)))

        row.bind("<Configure>", fit)
        return row

    def guide_goal_button(self, row, label, icon, color, command, *, short_label="", artwork="", selected=False,
                          ground=None):
        """A topic as a round picture with its name; the chosen one on a round tile in the theme's blue."""
        px, theme = self.layout.px, self.theme
        bg = row.guide_card_color
        button = tk.Button(row, text=label, command=command, compound="top", bg=bg, activebackground=bg,
                           fg=theme.text, activeforeground=color, disabledforeground=theme.text,
                           font=self.ui_font(9), bd=0, highlightthickness=0, relief="flat",
                           overrelief="flat", padx=px(1), pady=px(6 if row.goal_keep else 2), cursor="hand2",
                           justify="center")
        self._rest_button(button)
        _, fallback = HUD_ICON_ART.get(icon, ("", icon))
        ground = ground or (theme.active if selected else mix_color(theme.control, "#000000", .3))

        def draw(size):
            if size != getattr(button, "goal_size", None):
                button.goal_size = size
                # Without a ring (Fabi, 22.12.2026).
                button.hud_icon = disc_icon(button, size, art=artwork or None, glyph=fallback, color=color, ground=ground)
                button.configure(image=button.hud_icon)

        button.goal_draw, button.goal_round = draw, None
        draw(self._icon_pixels(40))
        if selected:
            button.configure(bg=theme.active, activebackground=theme.active, activeforeground=theme.text)

            def round_tile(room):
                """The corners stay within the padding or beside the name, else they cut a name as wide as its tile."""
                round_corners(button, max(px(6), min(px(CARD_RADIUS), room)), theme.active, bg)

            button.goal_round = round_tile
            round_tile(0)
        button.hud_icon_key = "goal", icon, color
        button.goal_label, button.goal_short = label, short_label
        button.goal_fonts = self.ui_font(9), self.ui_font(8)
        # The cell sets the width, so a shorter caption never changes the row it was chosen for.
        button.configure(width=1)
        button.guide_surface = button
        for event in ("<Return>", "<KP_Enter>"):
            button.bind(event, lambda _event: button.invoke() or "break")
        return button

    def build_guide_font(self, points, weight="normal", *, heading=False):
        return (self.title_font if heading else self.ui_font)(points, weight)

    def build_guide_button(self, parent, label, command, *, selected=False, outlined=False, field=False):
        """field: a control in the grey of the search field, where only something else on the page is the chosen."""
        theme = self.theme
        surface = theme.field_color if selected or field else card_color(theme)
        fill = self._card_surface(surface)
        # Buttons without a frame (Fabi, 18.12.2026).
        border = theme.active if selected else surface
        shell = None
        if outlined:
            px = self.layout.px
            if selected:
                # Colour direction B: the chosen pill is the theme's active colour (Fabi, 18.12.2026).
                surface = border = theme.active
            # Design C: outlined build controls are round pills.
            shell = self.card_shell(parent, fill=surface, border=border, radius=px(PILL_RADIUS + 3), inset=px(2),
                                    border_inset=0)
            if field:
                # As solid as the search field, and like it without an edge.
                shell.set_colors(fill=surface, border="")
            fill = shell.fill
        button = self.small_button(shell.body if shell else parent, label, command)
        hover = self._card_surface(mix_color(surface, theme.text, .07) if outlined else theme.field_color)
        button.configure(bg=fill, activebackground=hover,
                         fg=theme.text, activeforeground=theme.text, disabledforeground=theme.accent,
                         highlightbackground=border, highlightthickness=0 if outlined else 1,
                         highlightcolor=theme.accent, bd=0, relief="flat", overrelief="flat")
        if shell:
            button.pack(fill="both", expand=True)
            button.guide_surface = shell
            shell.activate(button)
        else:
            if not hasattr(parent, "guide_backdrop_tiles"):
                parent.guide_backdrop_tiles = []
            parent.guide_backdrop_tiles.append((button, surface))
        return button

    def build_phase_arrow(self, parent, label, icon, available, command):
        theme, px = self.theme, self.layout.px
        # Design C: the phase arrows are round discs beside the phase pill.
        # Buttons without a frame (Fabi, 18.12.2026).
        fill = card_color(theme)
        shell = self.card_shell(parent, fill=fill, border=fill, radius=px(PILL_RADIUS + 3), inset=px(2), border_inset=0)
        style_name = "BuildPhaseArrow.TButton"
        style = ttk.Style(shell)
        style.layout(style_name, [("Button.label", {"sticky": "nswe"})])
        style.configure(style_name, background=shell.fill, padding=0)
        style.map(style_name, background=[("disabled", shell.fill), ("pressed", shell.fill), ("active", shell.fill)])
        button = ttk.Button(shell.body, text=label, command=command, style=style_name, width=0,
                            takefocus=available, state="normal" if available else "disabled")
        ink = theme.text if available else mix_color(theme.text, theme.control, .55)
        self._set_hud_icon(button, icon, self._icon_pixels(16), ink)
        image = button.hud_icon
        button.configure(compound="image", image=(image, "disabled", image))
        button.pack(fill="both", expand=True)
        button.guide_surface = shell
        shell.activate(button, focus_color=theme.accent)
        cursor = "hand2" if available else "arrow"
        shell.configure(cursor=cursor)
        button.configure(cursor=cursor)
        return button

    def guide_topic_button(self, parent, label, icon, tone, command, *, index, selected=False, short_label="", artwork="",
                           icon_size=None):
        px = self.layout.px
        color = self.guide_section_accent(tone)
        if tone == "build":
            button = self.build_guide_button(parent, label, command, selected=selected, outlined=True)
            if self.app.card_accents in {"cards", "both"}:
                color = BUILD_TOPIC_ACCENTS.get(icon, self.theme.accent)
        else:
            # Kachel proposal A (Fabi, 18.12.2026): a topic is the colour band of its section card, solid like the
            # band, with a white caption and the sign in the section's colour; the chosen one wears the theme's blue.
            # Without section colours on the cards it stays a grey pill.
            control = card_color(self.theme)
            effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
            # Only a section's own colour makes a band: "gold" is the theme's light grey in colour direction B and
            # turned the Hideout's tiles pale grey.
            banded = effects in {"cards", "both"} and self.card_background != "off" and tone != "gold"
            if selected:
                tint = self.theme.active
            elif banded:
                tint = self.section_band_color(color)
            else:
                tint = control
            if banded or selected:
                # The chosen one solid blue, a band see-through like the cards.
                surface = tint if selected else self._tint_surface(tint)
                shell = RoundedSurface(parent, bg=parent.cget("bg"), fill=surface, border=surface,
                                       radius=max(px(PILL_RADIUS + 3), px(CARD_RADIUS)), inset=px(1), border_inset=0)
                if not selected:
                    shell.card_backdrop_color = tint
            else:
                shell = self.card_shell(parent, fill=tint, border=self._card_surface(tint),
                                        radius=px(PILL_RADIUS + 3), inset=px(1), border_inset=0)
            button = self.small_button(shell.body, label, command)
            ink = self.theme.text
            button.configure(fg=ink, activeforeground=ink, bg=shell.fill,
                             activebackground=mix_color(tint, self.theme.text, .1) if banded or selected
                             else self._card_surface(mix_color(control, self.theme.text, .1)),
                             highlightthickness=0, bd=0, disabledforeground=ink, relief="flat", overrelief="flat")
            button.pack(fill="both", expand=True)
            button.guide_surface = shell
            shell.activate(button, focus_color=color)
        build = tone == "build"
        padding = self.layout.content_px(7)
        font = self.build_guide_font(11, "bold") if build else self.ui_font(10, "bold")
        if build:
            # A shorter caption must not change the grid width that selected it.
            button.configure(width=1)
        button.configure(font=font, compound="left", anchor="w",
                         padx=padding, pady=px(7 if self.desktop_mode else 5))
        self._rest_button(button)
        size = (26 if artwork else 21) if build else (20 if artwork else 16)
        if build:
            self._set_hud_icon(button, icon, self._icon_pixels(size), color, artwork=artwork)
        elif artwork:
            # The sign sits in a dark disc without a ring.
            ref, fallback = HUD_ICON_ART.get(icon, ("", icon))
            ground = mix_color(self.theme.control, "#000000", .3)
            image = disc_icon(button, self._icon_pixels(icon_size or 24), art=artwork or None, glyph=fallback,
                              color=color, ground=ground, edge=ground)
            button.configure(image=image)
            button.hud_icon, button.hud_icon_key = image, None
        else:
            # The sign alone in the section's colour, as on the band (no disc: those looked rough).
            self._set_hud_icon(button, icon, self._icon_pixels(icon_size - 6 if icon_size else 18), color)
        if short_label:
            chrome = self._lookup_label_chrome(button, padding)
            minimum = font.measure(label) + chrome
            compact = self.build_guide_font(9, "bold") if build else font

            def fit(event):
                caption = label if event.width >= minimum else short_label
                fitted_font = font if font.measure(caption) + chrome <= event.width else compact
                if button.cget("text") != caption or str(button.cget("font")) != str(fitted_font):
                    button.configure(text=caption, font=fitted_font)

            button.bind("<Configure>", fit, add="+")
        elif not build:
            def whole(event):
                """A size smaller where the word is a little too long for its half, else two lines (26.12.2026: "Optionale
                Zi" in the beginner's tiles)."""
                width = button_text_width(button, event.width, button.hud_icon.width() if button.hud_icon else 0)
                face = next((face for face in (font, self.ui_font(9, "bold")) if face.measure(label) <= width), font)
                look = str(face), "\n".join(tk_lines(face, whole_words(button, face, label, width), width))
                if (str(button.cget("font")), button.cget("text")) != look:
                    button.configure(font=face, text=look[1], justify="left")

            button.bind("<Configure>", whole, add="+")
        row, column = divmod(index, 2)
        gap = px(4)
        parent.rowconfigure(row, weight=1, uniform="guide_topics")
        cell = button.guide_surface
        cell.grid(row=row, column=column, sticky="nsew",
                  padx=(gap, 0) if column else (0, gap), pady=(0, gap))
        return button

    def guide_now_card(self, parent, heading, *, tone="gold", progress="", ring=None):
        px = self.layout.px
        theme = self.theme
        build = tone == "build"
        # Design C: the current task is a round card.
        outline = self.card_shell(parent, radius=px(14), inset=px(10 if build else 8))
        card = outline.body
        card_surface = outline.fill
        card.guide_now_tone = outline.guide_now_tone = tone
        card.guide_card_color = card_surface
        outline.pack(fill="x", pady=(0, px(9 if build else 6)))
        header = tk.Frame(card, bg=card_surface)
        header.guide_card_color = card_surface
        header.pack(fill="x")
        if progress:
            font = self.build_guide_font if build else self.ui_font
            # Design C: the heading is a small gold chip, the progress a ring in front of it.
            first = 0
            if ring is not None:
                done, total = ring
                image = progress_ring(header, self._icon_pixels(34), done, total, theme.accent,
                                      track=mix_color(theme.control, theme.text, .16))
                badge = tk.Label(header, image=image, text=f"{done}/{total}", compound="center", bg=card_surface,
                                 fg=theme.text, font=font(9, "bold"), bd=0, padx=0, pady=0)
                badge.image = image
                badge.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, px(6)))
                header.progress_ring = badge
                first = 1
            title = tk.Label(header, text=heading, bg=mix_color(card_surface, theme.accent, .2), fg=theme.accent,
                             font=font(9 if build else 9, "bold"), padx=px(7), pady=0)
            count = tk.Label(header, text=progress, bg=card_surface, fg=mix_color(theme.text, theme.control, .19),
                             font=font(10 if build else 9), padx=px(4), pady=px(2), justify="left")
            rule = tk.Frame(header, bg=theme.edge, width=px(1), height=px(15 if build else 12))
            title.grid(row=0, column=first, sticky="w")
            count.grid(row=0, column=first + 2, sticky="w")
            header.columnconfigure(first + 2, weight=1)
            minimum = title.winfo_reqwidth() + count.winfo_reqwidth() + px(7) + (px(40) if first else 0)

            def fit_progress(event):
                if ring is not None:
                    # Beside the ring, the count always stands below the chip.
                    count.grid_configure(row=1, column=first, columnspan=3)
                    count.configure(wraplength=max(1, event.width - px(48)))
                elif event.width >= minimum:
                    rule.grid(row=0, column=first + 1, padx=px(3))
                    count.grid_configure(row=0, column=first + 2, columnspan=1)
                    count.configure(wraplength=0)
                else:
                    rule.grid_remove()
                    count.grid_configure(row=1, column=first, columnspan=3)
                    count.configure(wraplength=max(1, event.width - px(8)))

            header.bind("<Configure>", fit_progress)
        else:
            self.pack_message(header, heading, tone=tone, points=10,
                              font=self.build_guide_font(11, "bold") if build else None)
        return card, header

    def guide_now_actions(self, card, english, complete=None):
        px = self.layout.px
        theme = self.theme
        actions = tk.Frame(card, bg=card.guide_card_color)
        actions.pack(fill="x", pady=(px(6), px(2)))
        if complete:
            # Design C: "Done" is a round pill with an open round check, solid like every button.
            color = theme.button_color
            outline = self.card_shell(actions, bg=card.guide_card_color, fill=color, border=color,
                                      radius=px(PILL_RADIUS), inset=px(1), border_inset=0)
            fill = outline.fill
            outline.pack(anchor="w")
            done = self.small_button(outline.body, "Done" if english else "Erledigt", complete)
            font = self.ui_font(10, "bold")
            done.configure(font=font, compound="left", anchor="w",
                           padx=px(9), pady=px(3), fg=theme.text, activeforeground=theme.text, bg=fill,
                           activebackground=self._card_surface(theme.button_hover),
                           highlightbackground=theme.edge, highlightthickness=0,
                           relief="flat", overrelief="flat")
            self._rest_button(done)
            # The sharp grey box of the checklists (Fabi, 18.12.2026): every mode shows a step the same way.
            box = mix_color(theme.control, theme.text, .5)
            check = check_box_image(done, self.layout.px(16), box, mix_color(theme.control, "#000000", .25))
            done.configure(image=check)
            done.hud_icon, done.hud_icon_key = check, ("checkbox", self.layout.px(16), box)
            done.pack(fill="x")
            outline.activate(done)
        return actions

    def _pack_focus_detail(self, parent, view, colors=None):
        english = self.display_language == "en"
        if view.note:
            leads = {"bonus": ("Bonus", "success"), "optional": ("Optional", "optional")}
            lead, tone = leads.get(view.note_kind, ("", "muted"))
            self.pack_message(parent, view.note, tone="muted", points=10, lead=lead, lead_tone=tone,
                              term_colors=colors)
        if view.following:
            self.pack_message(parent, view.following, tone="muted", points=10,
                              lead="Next" if english else "Danach", lead_tone="muted", term_colors=colors)

    def _render_now_card(self, view, matches, zone, bosses=()):
        english = self.display_language == "en"
        parent = self.route_rows
        px = self.layout.px
        card, header = self.guide_now_card(parent, "Now" if english else "Jetzt")
        feedback = tk.Label(header, textvariable=self.live_tracker_feedback, bg=card.guide_card_color,
                            fg=self.section_color(SUCCESS), font=self.ui_font(10, "bold"), padx=0, pady=0)
        feedback.place(relx=1, rely=.5, x=-px(3), anchor="e")
        # The task in the colours of the route below it: bosses, areas and glossary terms (Fabi, 18.12.2026: the
        # now card showed them white).
        colors = self.route_term_colors(bosses)
        self.pack_message(card, view.current, font=self.ui_font(13, "bold"), points=13, term_colors=colors)
        self._pack_focus_detail(card, view, colors)
        if not self.welcome_sample:
            xp_tip = campaign_focus_xp_tip(CATALOG, zone, matches, view.check_id, self.display_language)
            if xp_tip:
                self.pack_message(card, xp_tip, tone="muted", points=10, term_colors=colors)

        previous_check = self._focus_undo_id(view)
        ahead = self._catch_up(view, zone)
        if view.check_id or previous_check or view.alternate or ahead:
            complete = (lambda: self._confirm_live_tracker_step(view.check_id)) if view.check_id else None
            actions = self.guide_now_actions(card, english, complete)
            if previous_check:
                undo = self.small_button(actions, "Back to previous task" if english else "Zurück zur letzten Aufgabe",
                                         lambda: self._restore_live_tracker_step(previous_check))
                undo.configure(padx=px(7), pady=px(5), bg=card.guide_card_color, activebackground=card.guide_card_color)
                undo.pack(anchor="w", pady=(px(4) if view.check_id else 0, 0))
            if view.alternate:
                alternative = self.small_button(actions, "Other task" if english else "Andere Aufgabe",
                                                lambda: self._choose_focus_alternate(view.alternate))
                alternative.pack(anchor="w", pady=(px(3), 0))
            if ahead:
                further = self.small_button(actions, "Already done?" if english else "Quest schon erledigt?",
                                            lambda: self._apply_catch_up(ahead))
                further.pack(anchor="w", pady=(px(3), 0))

    def _render_live_tracker(self, view, matches, bosses, goal, zone):
        if self.quiet_area or self.welcome_sample and self.beginner_view and self.view_mode == "focus":
            return self._render_quiet_area(view, matches, bosses, zone)
        if self.view_mode == "modern":
            from poe2_campaign_modern import render_page

            return render_page(self, view, matches, bosses, goal, zone)
        hidden = set() if self.welcome_sample else set(self.app.prefs.get("hidden_sections", ()))
        # The current objective comes from Layout and Quests; without both it would only spoil the area.
        # Hidden sections stay available as topics, they just never open by themselves.
        now_card = not {"Layout", "Quest"} <= hidden
        shot = None if self.welcome_sample else self._area_shot(zone, matches)
        if shot and not now_card:
            self._render_area_banner(self.route_rows, zone, matches)
        if now_card:
            self._render_now_card(view, matches, zone, bosses)
            if shot:
                # The area's screenshot faint behind the now card (Fabi's L130, 19.12.2026: Gebietsbild A, zart).
                from poe2_area_backdrop import backdrop

                outline = next((slave for slave in reversed(self.route_rows.pack_slaves())
                                if getattr(slave, "guide_now_tone", None)), None)
                if outline is not None:
                    backdrop(self, outline, shot)
        english = self.display_language == "en"
        topics = self.guide_topic_grid(self.route_rows, inset=0)
        if self.welcome_sample:
            sections = {"Layout": "info", "Quest": "quest", "Optionale Ziele": "optional", "Boss-Guide": "danger"}
        else:
            sections = self._render_tracker_sections(matches, bosses, goal, zone, view=view)
            if bosses:
                sections["Boss-Guide"] = "danger"
        if self.live_tracker_section not in sections:
            self.live_tracker_section = ""
            self.live_tracker_compact_override = None

        for index, (heading, tone) in enumerate(sections.items()):
            de, en, icon = TRACKER_TOPICS.get(heading, (heading, ui_text(heading, "en"), "detailed"))
            if heading == "Permanenter Bonus":
                de = en = "Bonus"
            action = (lambda: self._show_area_boss(bosses, view.check_id)) if heading == "Boss-Guide" else (
                lambda h=heading: self._toggle_tracker_section(h))
            self.guide_topic_button(topics, en if english else de, icon, tone, action, index=index,
                                    selected=heading == self.live_tracker_section)

    def _render_welcome_sample(self):
        language = self.display_language
        if self.focus_mode:
            zone = "Mausoleum of the Praetor"
            self._render_live_tracker(focus_view(zone, {}, language), (), (), None, zone)
            return
        mode = self.guide_mode
        accents = self.welcome_sample.accents
        en, hybrid = language == "en", language == "hybrid"
        compact = mode == "veteran"
        waypoint = "Waypoint" if en or hybrid else "Wegpunkt"
        gem = "Uncut Skill Gem" if en or hybrid else "Ungeschnittene Fertigkeitengemme"
        examples = (
            ("Layout", "info", "◆", waypoint,
             "follow the area edge" if en else "Gebietsrand folgen",
             "Activate it, then follow the edge toward the exit." if en else
             "Aktiviere ihn und folge dann dem Gebietsrand zum Ausgang."),
            ("Permanenter Bonus", "success", "⚔ BOSS", "Beira",
             "+10 % Cold Resistance" if en or hybrid else "+10 % Kältewiderstand",
             "Defeat Beira and use her quest item." if en else
             "Besiege Beira und benutze ihren Questgegenstand."),
            ("Questbelohnungen", "quest", "", "Renly", gem,
             "Talk to Renly to claim your quest reward." if en else
             "Sprich mit Renly, um die Questbelohnung abzuholen."),
            ("Optionale Ziele", "optional", "", "Mysteriöser Lagerplatz" if not (en or hybrid) else "Mysterious Campsite",
             gem, "Open the chest at the campsite when you pass it." if en else
             "Öffne die Truhe am Lagerplatz, wenn du vorbeikommst."),
        )
        for heading, tone, symbol, target, reward, hint in examples:
            button, body = self.guide_card(self.route_rows, tone, section_icon=TRACKER_TOPICS[heading][2],
                                           collapsible=True)
            button.configure(text=ui_text(heading, language), state="disabled",
                             disabledforeground=button.cget("fg"), cursor="arrow")
            button.section_caret.configure(state="disabled", disabledforeground=self.theme.text, cursor="arrow")
            lead = f"{symbol}  {target}" if symbol else target
            text = f"{lead} → {reward}" if compact else f"{lead} · {reward}. {hint}"
            colors = self.route_term_colors([])
            if accents in {"headings", "both"} and symbol:
                colors[symbol] = BOSS_MARKER if tone == "success" else INFO
            colors[target] = {"info": INFO, "success": GOLD, "quest": GUIDE_BLUE, "optional": INFO}[tone]
            if tone == "success":
                colors[reward] = SUCCESS
            self.pack_message(body, text, tone=tone, body_color=self.theme.text,
                              term_colors=colors, check_state=tone == "info")

    # Browser-style page tabs in the second-monitor window ---------------------------------

    def open_gif_viewer(self, clip, title):
        if self.lookup_dialog:
            self.lookup_dialog.lift()
            self.lookup_dialog.focus_force()
            return
        layout = self.layout
        left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        width, height = clip.screen.width(), clip.screen.height()
        limit = max(1, min(right - left - layout.px(40),
                           (bottom - top - layout.px(80)) * width // height))
        view_width, view_height = preview_size(width, height, limit, max_zoom=2)
        theme = self.theme
        dialog = tk.Toplevel(clip)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(self.window)
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        dialog.configure(bg=theme.panel, padx=layout.px(8), pady=layout.px(8))
        content = tk.Frame(dialog, bg=theme.panel, width=view_width, height=view_height)
        content.pack()
        content.pack_propagate(False)
        AnimatedGif(content, clip.path, background=theme.panel, max_zoom=2).pack(fill="both", expand=True)

        self.track_lookup_dialog(dialog)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.update_idletasks()
        x = left + (right - left - dialog.winfo_reqwidth()) // 2
        y = top + (bottom - top - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"{x:+d}{y:+d}")
        dialog.deiconify()
        if self.app.native:
            dialog.update_idletasks()
            self.app.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.focus_force()
        self._schedule_targets()

    def _open_input_dialog(self, title, initial, on_submit, confirm, *, validate=None, width=31):
        if self.lookup_dialog:
            self.lookup_dialog.lift()
            self.lookup_dialog.focus_force()
            return
        english = self.app.language == "en"
        dialog = self.app.show_prompt(title, parent=self.window, fields=(("", initial),), accept=confirm,
                                      cancel="Cancel" if english else "Abbrechen", wait=False,
                                      width=max(360, 120 + 10 * width))
        entry = dialog.entries[0]

        def submit():
            entered = entry.get().strip()
            if validate and not validate(entered):
                dialog.bell()
                entry.focus_set()
                entry.select_range(0, "end")
                return
            dialog.destroy()
            on_submit(entered)

        dialog.ok = submit
        dialog.accept.button.configure(command=submit)
        # Like the HUD's other lookups it stays open beside the game instead of holding the input.
        dialog.grab_release()
        self.track_lookup_dialog(dialog)
        dialog.update_idletasks()
        width, height = dialog.winfo_width(), dialog.winfo_reqheight()
        x = self.window.winfo_rootx() + (self.window.winfo_width() - width) // 2
        y = self.window.winfo_rooty() + self.layout.px(48)
        if self.vertical_hud_at_bottom:
            y = self.header.winfo_rooty() - self.layout.px(8) - height
        self.app.place_prompt(dialog, self.window, at=(x, y))
        entry.focus_force()
        entry.select_range(0, "end")
        self._schedule_targets()

    def _speedrun_clock_state(self, state):
        """(the time as text, whether it runs); no text without the clock."""
        visible = self.welcome_sample.timer_visible if self.welcome_sample else self.app.timer_visible
        if not self.allows("timers") or not visible:
            return "", False
        clock = server.timer_snapshot(state)
        return clock_text(timer_elapsed(clock, time.time())), clock["status"] == "live"

    def _show_vertical_clock(self, text, running):
        """The clock under the area's name of the vertical HUD. Whether its size changed."""
        clock = self.speedrun_clock
        if not text:
            clock.text = ""
            return False
        font = self.ui_font(min(9, round(900 / self.layout.text_scale)), "bold")
        return clock.show(text, running, theme=self.theme, font=font, px=self.layout.px, ground=self.menu_surface)

    def _boss_time(self):
        """(the time of the boss fight as text, whether it runs); no text without one."""
        app = self.app
        if self.welcome_sample or not self.allows("timers") or app.boss_seconds is None:
            return "", False
        seconds = time.monotonic() - app.boss_started if app.boss_started else app.boss_seconds
        return f"Boss {clock_text(seconds)}", bool(app.boss_started)

    def _update_metrics(self, state, level_check):
        if self.content_hidden:
            return
        px = self.layout.content_px
        font = self.ui_font(10 if self.desktop_mode else 9, "bold")
        look = dict(theme=self.theme, font=font, px=px, ground=self.hud_bg)
        time_text, running = ("", False) if self.vertical_hud else self._speedrun_clock_state(state)
        boss_text, boss_running = self._boss_time()
        gap, reserved = px(6), 0
        # The clock keeps its place at the edge when a boss fight starts beside it.
        for column, widget, text, live in ((2, self.speedrun_clock, time_text, running),
                                           (1, self.boss_metric, boss_text, boss_running)):
            if text:
                widget.show(text, live, **look)
                reserved += int(widget.cget("width")) + gap
                if widget.winfo_manager() != "grid" or widget.grid_info()["in"] is not self.telemetry:
                    widget.grid(in_=self.telemetry, row=0, column=column, sticky="e", padx=(gap, 0), pady=(0, px(4)))
            elif widget.winfo_manager() == "grid":
                widget.grid_remove()

        compare = self._can_compare_level(level_check)
        show_level = (self.active_guide_tab not in {"build", "lookup"}
                      and self._show_level(level_check, compare))
        if show_level:
            width = (self.window.winfo_width() if self.desktop_mode else self.layout.width) - reserved - self.layout.px(12)
            self.level_status.show(level_check, compare, language=self.display_language, width=width, **look)
            self.level_status.grid(row=0, column=0, sticky="w", pady=(0, px(4)))
        elif self.level_status.winfo_manager():
            self.level_status.grid_remove()

        if time_text or boss_text or show_level:
            if not self.telemetry.winfo_manager():
                self.telemetry.grid(row=self._hud_row(4), column=0, sticky="ew")
        elif self.telemetry.winfo_manager():
            self.telemetry.grid_remove()

    def _can_compare_level(self, check):
        return "areaLevel" in check and (self.welcome_sample is not None or not self.app.in_endgame)

    def _show_level(self, check, compare):
        visible = self.welcome_sample.level_visible if self.welcome_sample else self.app.level_visible
        return visible and (compare or check.get("characterLevel") is not None)

    def _update_objective_level(self, state, surface):
        """The vertical HUD's level above the next step, with the time of a boss fight beside it."""
        check = state.get("levelCheck", {})
        compare = self._can_compare_level(check)
        px, boss, taken = self.layout.px, self.boss_metric, 0
        look = dict(theme=self.theme, font=self.ui_font(9, "bold"), px=px, ground=surface)
        boss_text, boss_running = self._boss_time()
        if boss_text:
            boss.show(boss_text, boss_running, **look)
            taken = int(boss.cget("width")) + px(6)
        if self._show_level(check, compare):
            self.objective_level.show(check, compare, language=self.display_language,
                                      width=self.objective_bar.winfo_width() - 2 * px(OBJECTIVE_INSET) - taken, **look)
            self.objective_level.grid(row=0, column=0, sticky="w", pady=(0, px(2)))
        else:
            self.objective_level.grid_remove()
        if boss_text:
            left = int(self.objective_level.cget("width")) + px(6) if self.objective_level.winfo_manager() else 0
            boss.grid(in_=self.objective_bar, row=0, column=0, sticky="w", padx=(left, 0), pady=(0, px(2)))
        elif boss.winfo_manager():
            boss.grid_remove()

    def toggle_content(self, *, automatic=False):
        """Temporarily hide the navigation and content while keeping the quick controls."""
        if self.desktop_mode:
            return
        if not automatic:
            self.app.auto_collapsed_for_context = False
            self.app.ignored_collapse_triggers = self.app.collapse_triggers
        self.content_hidden = not self.content_hidden
        if self.content_hidden:
            self.expanded_height = self.layout.height
            self.layout.expanded_height = self.expanded_height
            self.navigation.grid_remove()
            self.navigation.place_forget()
            self.objective_bar.place_forget()
            self.objective_actions.place_forget()
            self.body.grid_remove()
            self.lookup_bar.grid_remove()
            self._undock_header_bar(self.lookup_bar)
            self.question_bar.sync()
            self.telemetry.grid_remove()
            self.feedback.grid_remove()
            self.guide_update_bar.grid_remove()
            self.guide_update_shown = None
            self.shell.grid_rowconfigure(self._hud_row(6), weight=0)
            self._draw_header()
            self._sync_narrow_step()
            self._place_collapsed()
            self._clear_wheel_target()
        else:
            self._sync_narrow_step()
            self.layout.collapsed_height = None
            self.shell.grid_rowconfigure(self._hud_row(6), weight=1)
            self._layout_controls()
            self._draw_header()
            self.body.grid(row=self._hud_row(6))
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, self.expanded_height or self.layout.height)
            self.update(self.app.state, force=True)
            self.sync_guide_update()
            if self.showing_atlas:
                self.endgame._fit()
            self.app._modern_note_due()
        self._schedule_targets()
        self.app._refresh_speedrun_hud()


class StandaloneOverlay(OnboardingMixin, EarlierRunsMixin, SettingsDialogMixin):
    guide_type = GuideWindow  # dialogs in other modules build previews from it
    modern_start = None  # the watch over a start with Intelligent (Modern), see poe2_start_watch
    modern_fell_back = False  # the player has yet to read why Intelligent is open instead
    modern_note_job = None

    def __init__(self, http, directory, native=None):
        self.http = http
        self.directory = directory
        self.native = native
        # Only a colour-key backend (Windows) can show the HUD background as see-through.
        self.color_key = bool(native and native.color_key)
        # On the colour key smooth round edges leave a dark fringe; draw them without half tones there (C4).
        set_hard_edges(self.color_key)
        register_bundled_fonts(BASE_DIR / "fonts")
        # X11 window class for taskbars and .desktop matching (StartupWMClass).
        self.root = tk.Tk() if IS_WINDOWS else tk.Tk(className="Buildschmiede-Runbook")
        self.root.withdraw()
        # Closed windows really go now; when a worker thread collects them, the Tk thread still frees their pictures.
        defer_tk_finalizers(self.root)
        free_unused_pictures(self.root)
        TouchpadWheel(self.root)
        # Windows asks programs to close before an update or a logoff (the setup's Restart Manager sends
        # WM_QUERYENDSESSION), and Tk passes that on as WM_SAVE_YOURSELF. Without a handler the Runbook agreed and kept
        # running, so the setup hung until it was quit by hand (Fabi, 19.12.2026).
        self.root.protocol("WM_SAVE_YOURSELF", lambda: self.root.after_idle(self.close))
        self.tray_menu = None
        self.runbook_panel = None  # the Runbook window's content, see _fill_runbook_window
        self.settings_on_start = False  # started from the taskbar button's "Settings" task
        self.brand_image = tk.PhotoImage(master=self.root, file=str(BRAND_IMAGES / "buildschmiede-runbook.png"))
        if IS_WINDOWS:
            icon_path = str(BASE_DIR / "runbook.ico")
            self.root.iconbitmap(default=icon_path)
            self.root.iconbitmap(icon_path)
        else:
            self.root.iconphoto(True, self.brand_image)
        self.brand_sizes = {}
        self.root.report_callback_exception = self.callback_error
        self._watch_closed_windows()
        families = {family.lower(): family for family in tkfont.families(self.root)}
        self.font_families = families
        candidates = ("fontin", "constantia", "palatino linotype", "georgia", "p052", "liberation serif", "dejavu serif")
        default_family = tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")
        neutral = ("segoe ui", "noto sans", "liberation sans", "dejavu sans")
        self.neutral_family = next((families[name] for name in neutral if name in families), default_family)
        self.ui_family = next((families[name] for name in candidates if name in families), default_family)
        self.title_family = families.get("fontin small caps", self.ui_family)
        self.brand_family = next((families[name] for name in ("cinzel", "trajan pro", "constantia", "georgia")
                                  if name in families), self.title_family)
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.companion = load_companion(COMPANION_FILE)
        self.state = server.load_state()
        self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        # A new character seen in Client.txt (server.LOCATION["new_character"]): its serial and the name of the one
        # whose fresh checklist the HUD's update line offers.
        self.new_character_seen = 0
        self.new_character_offer = None
        self.character_seen = None  # (name, level, area level) looked at last, see offer_new_checklist
        self.mode = self.state["guideMode"]
        self.modern_start = StartWatch(directory)
        # Only after a start that got stuck in the page of Intelligent (Modern) the Runbook opens in Intelligent.
        if self.mode == "modern" and self.modern_start.stuck_last_time():
            self.mode = self.state["guideMode"] = server.save_guide_mode("focus")
            self.modern_start.use()
            self.modern_fell_back = True
        else:
            self.modern_fell_back = self.mode == "focus" and self.modern_start.untold()
        if not self.modern_fell_back:
            self.modern_start.forget()
        self.build_id = self.state["guideBuild"]
        self.respec_values = {}
        self.regex_state = RegexState(self)
        self.pob_conversion = None
        self.crafting_helper = CraftingHelperState()
        self.crafting_window = None
        self.market_window = None
        self.lexicon_window = None
        self.regex_window = None
        self.anoint_window = None
        self.item_finder = None
        self.browser = None  # the item filter's window (poe2_browser_window), from its first opening on
        self.browser_page = None  # and the same as a page of the HUD (poe2_browser_page)
        self.trade_panel = None  # the Trade site beside the price check (poe2_trade_panel), from its first opening on
        self.trade_shots = None  # its pictures for the OBS page, once the player wants them there
        self.atlas_planner = None
        self.current = None
        self.visible = False
        self.closed = False
        self.click_through = True
        self.in_endgame = False
        self.last_location = None
        self.in_quiet_hub = False
        self.in_endgame_map = False
        self.endgame_map_entry = None
        self.ignored_collapse_triggers = frozenset()
        self.auto_collapsed_for_context = False
        self.auto_hidden_for_context = False
        self.auto_campaign_boss = ""
        self.hotkeys = queue.Queue()
        self.item_copy_job = None
        # Open price windows, oldest first: Escape and B close the newest. An item check from the game hands the
        # keyboard back to the game once its window closes.
        self.price_windows = []
        self.price_from_game = False
        self.price_return = False
        self.price_settle_job = None
        # The empty price window built ahead for the next check (poe2_price_opening.SpareWindow), once the tables are
        # read.
        self.price_spare = None
        # The Runeshape book's hotkey (poe2_runeshape_ui.RuneshapeReader), made at its first press.
        self.runeshape = None
        self.search_focus_job = None
        self.settings = None
        self.welcome = None
        self.appearance_save = None
        self.prefs_path = directory / "poe2_hud_preferences.json"
        self.tutorial_marker = directory / "tutorial.pending"
        # Whether the Runbook ran here before, asked before this start writes either file: every start since 2.0 saves
        # the preferences, older ones the window's place as it closes. A damaged file counts as well.
        known_profile = self.prefs_path.exists() or (directory / "poe2_overlay_window.json").exists()
        self.prefs = server.load_preferences(self.prefs_path)
        self.state = self.story_state(self.state)
        if self.second_character:
            self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        migrated_themes = {key: DEFAULT_THEME for key in ("theme", "beginner_theme")
                           if self.prefs.get(key) == LEGACY_RED_GREEN_THEME}
        if migrated_themes:
            self.save_preferences(red_green_aid=self.prefs.get("red_green_aid", True), **migrated_themes)
        if self.prefs.get("campaign_live_tracker", self.prefs.get("campaign_focus_mode")) is True:
            self.mode = self.state["guideMode"] = server.save_guide_mode("focus")
            self.save_preferences(campaign_live_tracker=False)
        unlock = {**unlocked_experience(self.prefs), **moved_price_view(self.prefs),
                  **capsules_on(self.prefs)}
        if unlock:
            self.save_preferences(**unlock)
        self.experience_level = saved_experience(self.prefs)
        # SSF mode closes GGG's Trade before anything asks it.
        apply_ssf(self.prefs)
        self.boss_clips = BossClipStore(directory, self.clip_staging)
        self.map_tips = MapTips(directory)
        self.clip_job = False
        self.companion_update_busy = False
        self.startup_update_checked = False
        # (release, confirmed package or None) of a newer Runbook from the check at the start and every hour after;
        # the HUD offers it in the guide's update line.
        self.waiting_update = None
        # Build of the newest Runbook put off with "Later" (or taken): its line stays hidden until the next start.
        self.put_off_update = 0
        self.update_check_job = None
        # Newer versions of a full guide in use, taken over with "Update" in the HUD (or on the next start).
        self.waiting_guides = {}
        # The waiting version the player put off with "Later": its line stays hidden until a newer one arrives.
        self.dismissed_guides = {}
        self.guide_check_job = None
        self.item_check_warmed = False
        if self.prefs.get("card_background") == "glass":
            self.prefs["card_background"] = "translucent"
        self.prefs.pop("level_warnings", None)
        self.prefs.pop("item_check_weighted_form", None)  # the answers of the former questions, by kind of item
        self.theme_name = self._preferred_profile_theme()
        self.theme = self._theme_for(self.theme_name)
        self.style_theme()
        self.checklist_enabled = self.prefs.get("checklist_enabled", "Checkliste" not in self.prefs.get("hidden_sections", []))
        language = self.prefs.get("language")
        self.language = language if isinstance(language, str) and language in LANGUAGES else "hybrid"
        self.timer_visible = self.prefs.get("timer") is not False
        self.speedrun_details_open = False
        self.speedrun_hud = None
        # (x, y) of the round Runbook button the HUD is folded into, None while it is open; see set_hud_minimized.
        saved = self.prefs.get("hud_minimized")
        self.minimized_at = (tuple(saved) if isinstance(saved, list) and len(saved) == 2
                             and all(type(value) is int for value in saved) else None)
        # Where the round button was last dragged to: the HUD folds into it there; None: on the brand.
        saved = self.prefs.get("hud_bubble_at")
        self.bubble_at = (tuple(saved) if isinstance(saved, list) and len(saved) == 2
                          and all(type(value) is int for value in saved) else None)
        self.hud_bubble = None
        self.auto_boss = self.prefs.get("auto_boss", True) is True
        self.boss_started = None
        self.boss_seconds = None
        saved_keys = self.prefs.get("hotkeys")
        saved_keys = saved_keys if isinstance(saved_keys, dict) else {}
        # A profile from before the one Runbook key: its keys, never saved ones too, are read as they were then.
        old_profile = known_profile and self.prefs.get(RUNBOOK_KEY_KNOWN) is not True
        self.keys = saved_hotkeys(saved_keys, old_profile)
        self.hotkey_capture = None
        try:
            bindings = timer_bindings(self.keys)
        except ValueError:
            self.keys = default_hotkeys(old_profile)
            bindings = timer_bindings(self.keys)
        if saved_keys and None in (self.prefs.get("item_check_key_default"), self.prefs.get("item_check_key_alt")):
            # "Item prüfen" has had a key since 1.0.1: Ctrl+D up to 1.0.2, Alt+E since. Profiles that saved their
            # keys before still hold the empty field or Ctrl+D; they get Alt+E once, unless another action
            # already uses it, and see the price check note again with the new key.
            current = self.keys[ITEM_CHECK_ACTION]
            empty = self.prefs.get("item_check_key_default") is None and not current
            old = (self.prefs.get("item_check_key_alt") is None and current
                   and hotkey_binding(current) == hotkey_binding(ITEM_CHECK_OLD_DEFAULT))
            changes = {}
            proposal = self.keys | {ITEM_CHECK_ACTION: RUNBOOK_KEYS_BEFORE[ITEM_CHECK_ACTION]}
            # Not where the book has it: that key does everything as it is.
            if (empty or old) and not shared_runbook_key(proposal):
                try:
                    bindings = timer_bindings(proposal)
                except ValueError:
                    pass
                else:
                    self.keys = proposal
                    if old and self.prefs.get("item_check_intro_seen") is True:
                        changes["item_check_intro_seen"] = False
            self.save_preferences(hotkeys={str(action): key for action, key in self.keys.items()},
                                  item_check_key_default=True, item_check_key_alt=True, **changes)
        if self.prefs.get(RUNBOOK_KEY_KNOWN) is not True:
            # One key does everything since 2.3 (Fabi, 26.12.2026): a profile from before keeps both of its keys. They
            # are saved with it: the defaults it never changed are others now.
            changes = {RUNBOOK_KEY_KNOWN: True}
            if old_profile:
                self.keys = runbook_key_upgrade(self.keys, apart=not self._runbook_key_possible())
                changes["hotkeys"] = {str(action): key for action, key in self.keys.items()}
            self.save_preferences(**changes)
        if not self._runbook_key_possible() and str(RUNESHAPE_ACTION) not in saved_keys and not old_profile:
            # One key cannot do everything here (Linux without XTEST): the book gets its own, if one is free.
            self.keys = keys_apart(self.keys)
        bindings = timer_bindings(self.keys)
        self.website = WebsiteContent(directory)
        self.website_tips = WebsiteTips(directory)
        self.market = MarketStore(directory)
        self.build_import_store = BuildImportStore(directory)
        self.build_import_interface = None
        self._lexicon_snapshot = (None, None)
        self.term_tips = TermTooltips(self)
        self.package_stamps = {}
        self.package_plans = bundled_plans(stamps=self.package_stamps)
        # Official guides: the website's last downloaded copy replaces the package's, a withdrawn one is gone.
        self.bundled_plans = (self.website.official_plans(self.package_plans) if self.website_enabled
                              else dict(self.package_plans))
        for key, plan in self.bundled_plans.items():
            self._register_editor_build(key, plan)
        if self.website_enabled:
            # Website builds from the last valid download; new downloads apply on the next start.
            added = merge_builds(self.companion, self.website.get("builds"))
            if added:
                server.register_builds(added)
        for key in self.build_import_store.plans:
            self.update_imported_build(key)
        self.state.update(server.guide_preferences())
        self.build_id = self.state["guideBuild"]
        with self._modern_watch():
            self.current = GuideWindow(self)
            self.current.update(self.state)
        self._follow_location()
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(bindings))
            self.apply_focus_rules()
            self.native.start_hotkeys(self.hotkeys)
        self.hotkey_job = self.root.after(35, self.poll_hotkeys)
        self.update_job = self.root.after(500, self.update)
        self.stream_job = self.root.after(hud_stream.IDLE_MS, self._stream_hud)

    def apply_focus_rules(self):
        """The options "Overlays nur über PoE2 und Runbook" (off unless switched on: Fabi, 20.12.2026, the windows
        stayed invisible but clickable after a click elsewhere) and "Tasten nur in PoE2 und Runbook" (on unless
        switched off): with another program in front the Runbook's windows no longer lie above it and its keys reach
        it unchanged (plattform.FocusGate)."""
        apply = getattr(self.native, "set_focus_rules", None)
        if apply is not None:
            apply(self.root, overlays=self.prefs.get("overlays_follow_game") is True,
                  keys=self.prefs.get("hotkeys_follow_game", True) is not False)

    @property
    def website_enabled(self):
        """The option "Lexikon und Builds von buildschmiede.de laden": glossary, builds, tips and the counts of the map
        reports. Prices and Trade searches never go by it (Fabi, 30.12.2026: a player had switched it off and no item
        search worked any more)."""
        return self.prefs.get("website_content", True) is True

    @property
    def hud_icon_labels(self):
        return self.prefs.get("hud_icon_labels") is True

    @property
    def favorites_enabled(self):
        return self.prefs.get("favorites_enabled") is True

    @property
    def vertical_hud_active(self):
        return self.hud_layout == "top_bar" and not self.second_monitor_mode

    @property
    def campaign_context_tips_enabled(self):
        overrides = self.prefs.get("campaign_context_tips")
        enabled = overrides.get(self.experience_level) if isinstance(overrides, dict) else None
        return enabled if isinstance(enabled, bool) else self.experience_level in {"first_steps", "campaign"}

    def show_hidden_tips(self):
        """Brings back every tip hidden with its crossed-out eye (poe2_well_endgame_view.tip_eye)."""
        had = bool(self.prefs.get("hidden_tips"))
        self.save_preferences(hidden_tips=[])
        self.current.refresh_guide()
        english = self.language == "en"
        self.current.flash(("Hidden tips show again." if had else "No tip is hidden.") if english else
                           ("Ausgeblendete Tipps erscheinen wieder." if had else "Kein Tipp ist ausgeblendet."))

    def set_campaign_context_tips_enabled(self, enabled):
        overrides = self.prefs.get("campaign_context_tips")
        overrides = overrides.copy() if isinstance(overrides, dict) else {}
        overrides[self.experience_level] = bool(enabled)
        self.save_preferences(campaign_context_tips=overrides)
        self.current.refresh_guide()

    def search_bar_visible(self, section):
        if section == "lookup":
            return True
        if self.experience_level == "first_steps":
            return not self.vertical_hud_active
        if self.vertical_hud_active:
            shown = self.prefs.get("shown_vertical_search_bars", ())
            return isinstance(shown, (list, tuple)) and section in shown
        hidden = self.prefs.get("hidden_search_bars", ())
        return not isinstance(hidden, (list, tuple)) or section not in hidden

    def set_search_bar_visible(self, section, visible):
        if (self.experience_level == "first_steps" or section not in SEARCH_BAR_SECTIONS
                or section == "lookup" or self.search_bar_visible(section) == visible):
            return
        default = not self.vertical_hud_active
        preference = "hidden_search_bars" if default else "shown_vertical_search_bars"
        overrides = [key for key in SEARCH_BAR_SECTIONS if key not in (section, "lookup")
                     and self.search_bar_visible(key) != default]
        if visible != default:
            overrides.append(section)
        self.save_preferences(**{preference: sorted(overrides)})
        if self.settings_open():
            variable = self.settings.search_bar_visibility.get(section)
            if variable is not None:
                variable.set(visible)
        if self.current.search_bar_section == section:
            self.current.refresh_guide()

    @property
    def hud_layout(self):
        return "top_bar" if self.prefs.get("hud_layout") == "top_bar" else "standard"

    @property
    def top_bar_edge(self):
        return "bottom" if self.prefs.get("top_bar_edge") == "bottom" else "top"

    @property
    def vertical_page_height(self):
        return "expanded" if self.prefs.get("vertical_page_height") == "expanded" else "compact"

    @property
    def second_monitor_mode(self):
        return self.prefs.get("second_monitor_mode") is True

    @property
    def click_through(self):
        return self._click_through and not self.second_monitor_mode

    @click_through.setter
    def click_through(self, enabled):
        if enabled:
            self.hud_unlocked_at = None
        elif getattr(self, "_click_through", True):
            self.hud_unlocked_at = time.monotonic()
        self._click_through = enabled

    def set_second_monitor_mode(self, enabled):
        if enabled == self.second_monitor_mode:
            return
        # The desktop window has its own taskbar button: the HUD opens before it becomes one.
        self._expand_hud()
        self._undock_tools()
        self.save_preferences(second_monitor_mode=enabled)
        guide = self.current
        guide.switch_window_mode(enabled)
        guide.sync_lock_reminder()
        guide.layout.save()
        self._sync_automatic_collapse()
        self._sync_taskbar_window()
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
            self.speedrun_hud.apply_opacity()
        if self.settings_open():
            self.settings.sync_hud_layout()
            self.settings.attributes("-topmost", not enabled)
            if not enabled:
                self.settings.lift()
        if enabled and guide.window.winfo_viewable():
            # The newly decorated desktop window may overlap Options. Raise
            # it after restoring the native styles and the Options stacking.
            guide.window.lift()
            guide.window.focus_force()

    @property
    def price_check_only(self):
        """Only "Item prüfen" shows by itself, as in Exiled Exchange: the HUD waits for its key or the tray."""
        return self.prefs.get("price_check_only") is True

    def set_price_check_only(self, enabled):
        enabled = bool(enabled)
        if enabled == self.price_check_only:
            return
        self.save_preferences(price_check_only=enabled)
        self.apply_price_check_only()

    def apply_price_check_only(self):
        """Hides the HUD or shows it as the option says now."""
        enabled = self.price_check_only
        if enabled and self.visible:
            self.visible = False
            self._sync_automatic_collapse()
            self._sync_hud_visibility()
        elif not enabled and not self.visible and self.welcome is None:
            self.toggle_visibility()

    def set_hud_layout(self, layout):
        if layout not in HUD_LAYOUTS or layout == self.hud_layout:
            return
        self.save_preferences(hud_layout=layout)
        guide = self.current
        guide.objective_details = False
        if layout == "top_bar":
            self._close_auto_boss()
        guide.refresh_guide()
        if self.settings_open():
            self.settings.sync_hud_layout()

    def set_top_bar_edge(self, edge):
        if edge not in TOP_BAR_EDGES or edge == self.top_bar_edge:
            return
        self.save_preferences(top_bar_edge=edge)
        guide = self.current
        guide.refresh_guide()
        guide.layout.save()
        if self.settings_open():
            self.settings.sync_hud_layout()

    def set_vertical_page_height(self, height):
        if height not in VERTICAL_PAGE_HEIGHTS or height == self.vertical_page_height:
            return
        self.save_preferences(vertical_page_height=height)
        self.current.set_reader_expanded(height == "expanded")
        if self.settings_open():
            self.settings.sync_hud_layout()

    def allows(self, feature):
        return experience_allows(self.experience_level, feature) or self.beginner_extra_on(feature)

    def beginner_extra_on(self, name):
        """Whether a player new to PoE 2 switched this function on in the HUD's overview (poe2_beginner_view)."""
        return extra_on(self.prefs, self.experience_level, name)

    def set_beginner_extra(self, name, on):
        if name in EXTRAS:
            self.save_preferences(**chosen_extras(self.prefs, name, on))
            self.current.refresh_experience()
        else:
            self.set_hud_visibility("hidden_hud_tabs", names=(name,), visible=on)

    def hud_tab_on(self, name):
        """The switch of a HUD tab in the options, one truth for both places it stands in (poe2_experience)."""
        return hud_tab_on(self.prefs, self.experience_level, name)

    def _active_bindings(self, bindings, keys=None):
        """The bindings the native layer gets. keys: those about to be saved, where they are not the app's yet."""
        # Controller buttons only where the backend reads a controller (Windows); elsewhere they stay saved, unused.
        pads = bool(getattr(self.native, "controller_hotkeys", False))
        return {key: value for key, value in runbook_bindings(bindings, runbook_key_does_all(self, keys)).items()
                if self._allows_hotkey(key) and (pads or not is_pad_binding(value))}

    def _allows_hotkey(self, action):
        """Every hotkey works at every experience level; only /hideout needs a way to type into the game chat."""
        if action == HIDEOUT_ACTION:
            return bool(getattr(self.native, "game_chat_hotkey", False))
        return True

    def apply_experience(self, level):
        previous_staging = self.clip_staging
        appearance_changes = (self.experience_level == "first_steps") != (level == "first_steps")
        self.experience_level = level
        self._sync_profile_theme(refresh=appearance_changes)
        if self.clip_staging != previous_staging:
            self.boss_clips = BossClipStore(self.directory, self.clip_staging)
        if not self.allows("campaign_tools"):
            self.auto_campaign_boss = ""
            self.term_tips.hide()
        self.current.refresh_experience()
        self._refresh_speedrun_hud()
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))

    @property
    def clip_staging(self):
        return self.allows("experimental") and self.prefs.get("boss_clips_staging") is True

    def set_experience(self, level):
        if level not in EXPERIENCE_LEVELS or level == self.experience_level:
            return
        try:
            self.save_preferences(experience_level=level, experience_unlock=UNLOCK_MARK)
        except (OSError, ValueError):
            logging.exception("Funktionsumfang konnte nicht gespeichert werden.")
            self.current.flash("Could not save the experience setting." if self.language == "en"
                               else "Der Funktionsumfang konnte nicht gespeichert werden.")
            return
        page = self.settings.current_page() if self.settings_open() else None
        if page is not None:
            self.settings.destroy()
        self.apply_experience(level)
        self.sync_state()
        if page is not None:
            # Built anew with the rows of this level, where the choice was made.
            self.open_settings(page=page)

    def run_clip_job(self, action, complete):
        if self.clip_job:
            return False
        self.clip_job = True
        result = queue.Queue(maxsize=1)

        def work():
            try:
                result.put((True, action()))
            except Exception as error:
                logging.exception("Boss-Clips konnten nicht geladen werden.")
                result.put((False, str(error)))

        def poll():
            try:
                ok, value = result.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self.clip_job = False
            if self.current:
                self.current.refresh_guide()
            complete(ok, value)

        Thread(target=work, name="boss-clips", daemon=True).start()
        self.root.after(100, poll)
        return True

    def _run_companion_update(self, action, complete):
        self.companion_update_busy = True
        result = queue.Queue(maxsize=1)

        def work():
            try:
                result.put((True, action()))
            except Exception as error:
                logging.warning("Runbook-Update: %s", error)
                result.put((False, None))

        def poll():
            try:
                succeeded, value = result.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self.companion_update_busy = False
            complete(succeeded, value)

        Thread(target=work, name="companion-update", daemon=True).start()
        self.root.after(100, poll)

    def check_companion_update(self, *, manual=False):
        """Ask the release feed for a newer Runbook. Asked for in the menu, the answer comes as a question; the
        automatic check at the start and every hour after keeps a newer Runbook for the HUD's update line."""
        english = self.language == "en"
        title = "Runbook update" if english else "Runbook-Update"
        if self.companion_update_busy:
            if manual:
                self.inform(title, "An update operation is already running." if english else
                            "Die Updateprüfung oder der Download läuft bereits.",
                            parent=self._companion_dialog_parent())
            return
        waiting = self.waiting_update

        def check():
            if IS_WINDOWS and INSTALLED_BUILD:
                from plattform.companion_update_windows import cleanup_finished_updaters, cleanup_old_setups

                cleanup_finished_updaters()
                cleanup_old_setups()
            release = check_for_update(BUILD)
            if release and waiting and waiting[0] == release and waiting[1] is not None:
                return waiting  # the release on offer, confirmed an hour ago; a failed confirmation is asked again
            if release and IS_WINDOWS and INSTALLED_BUILD:
                try:
                    from plattform.companion_update_windows import can_install_update

                    # An installed setup updates itself once the GitHub release holds the same setup file.
                    if can_install_update():
                        return release, verified_setup(release)
                except Exception as error:
                    logging.warning("Runbook-Update: Setup konnte nicht bei GitHub bestätigt werden: %s", error)
            if release and PACKAGE_CHANNEL == "appimage":
                try:
                    from plattform.companion_update_appimage import verified_update

                    return release, verified_update(release)
                except Exception as error:
                    logging.warning("Runbook-Update: AppImage konnte nicht bei GitHub bestätigt werden: %s", error)
            return release, None

        def complete(succeeded, value):
            if not succeeded or value is None:
                if manual:
                    self._offer_companion_download(title, None)
                return
            release, setup = value
            if not release:
                self.waiting_update = None
                if manual:
                    self.inform(title, "No newer release is available." if english else
                                "Kein neuer freigegebener Build verfügbar.", parent=self._companion_dialog_parent())
                return
            if not manual:
                self.waiting_update = value
                return
            if setup is None:
                self._offer_companion_download(title, release)
            elif self.ask(
                title, f"Download and install Runbook {release.version}? Runbook will restart." if english else
                f"Runbook {release.version} herunterladen und installieren? Das Runbook startet danach neu.",
                parent=self._companion_dialog_parent(), accept="Install" if english else "Installieren",
                cancel="Later" if english else "Später",
            ):
                self._install_companion_update(title, release, setup)

        self._run_companion_update(check, complete)

    def _companion_update_parent(self):
        if self.settings_open() and self.settings.winfo_viewable():
            return self.settings
        # Asked in the Runbook window: the answer over it. Beside the HUD it would share the Runbook window's place,
        # and KWin keeps the active window in front of a new one that is not its own. Minimised in the taskbar
        # (Windows), the Runbook window would hide a prompt that belongs to it.
        if self.runbook_panel is not None and self.root.state() == "normal" and self.root.winfo_viewable():
            return self.root
        if self.current.window.winfo_viewable():
            return self.current.window
        return self.root

    def _companion_dialog_parent(self):
        """Window of the next update prompt: Options while they are open, the Runbook window while it shows,
        else the HUD."""
        return self._companion_update_parent()

    def _check_companion_update_hourly(self):
        """Hourly: ask the release feed again while the Runbook runs."""
        self.update_check_job = None
        if self.closed:
            return
        self.check_companion_update()
        self.update_check_job = self.root.after(UPDATE_CHECK_SECONDS * 1000, self._check_companion_update_hourly)

    def waiting_runbook_update(self):
        """(build, (label, action)) of the newer Runbook for the HUD's update line, None while there is none, it was
        put off or an update runs. action: "install" for a confirmed package, "package" for a system package,
        else "download"."""
        if not self.waiting_update or self.companion_update_busy:
            return None
        release, setup = self.waiting_update
        if release.build <= self.put_off_update:
            return None
        action = "install" if setup is not None else "package" if PACKAGE_CHANNEL == "aur" else "download"
        return release.build, (release_label(release.version), action)

    def _closed_tips(self):
        closed = self.prefs.get("closed_website_tips")
        return [ident for ident in closed if isinstance(ident, str)] if isinstance(closed, list) else []

    def waiting_tip(self):
        """The website's tip for the HUD's update line; one the player closed never comes back."""
        return self.website_tips.current(self._closed_tips()) if self.website_enabled else None

    def close_tip(self, ident, follow=False):
        tip = self.waiting_tip()
        self.save_preferences(closed_website_tips=[*self._closed_tips(), ident][-KEPT_TIPS:])
        if follow and tip and tip["id"] == ident and tip.get("url"):
            tip_url(tip["url"], "url")
            webbrowser.open(tip["url"])

    def take_runbook_update(self):
        """The update line's button: install a confirmed package (the Runbook restarts), else open its download
        or, for a system package, name the package manager. The line leaves for this release either way."""
        if not self.waiting_update or self.companion_update_busy:
            return
        release, setup = self.waiting_update
        self.put_off_update = release.build
        title = "Runbook update" if self.language == "en" else "Runbook-Update"
        if setup is None:
            self._offer_companion_download(title, release, confirmed=True)
        else:
            self._install_companion_update(title, release, setup)

    def put_off_runbook_update(self):
        """Hide the line for this release until the next start; a newer release brings it back sooner."""
        if self.waiting_update:
            self.put_off_update = self.waiting_update[0].build

    # Prompts --------------------------------------------------------------------------------------------------
    # Questions, notes and one-line forms in the look of the Blueprint planner's prompts.

    def prompt_looks(self, window):
        """Rounded buttons and fields in the theme's colours, shared with the Blueprint planner."""
        from poe2_build_import_interface_controls import PlanLooks
        from poe2_build_import_interface_workspace import plan_palette

        scale = max(1.0, window.winfo_fpixels("1i") / 96)
        return PlanLooks.of(window, plan_palette(self.theme), self.theme_font(), scale,
                            heading_family=self.theme_font(heading=True), native=self.native)

    def show_prompt(self, title, message="", *, parent=None, accept=None, cancel=None, tone="primary", fields=(),
                    safe_default=False, wait=True, width=440, extra=None):
        """A prompt over its window, or beside the HUD. Returns it; its result is True or the field values once
        accepted, None otherwise. safe_default: Return cancels, for questions whose safe answer is no."""
        from poe2_build_import_interface_controls import PlanPrompt

        window = (parent or self._companion_update_parent()).winfo_toplevel()
        prompt = PlanPrompt(window, self.prompt_looks(window), title, message, fields=fields, accept=accept or "OK",
                            cancel=cancel, tone=tone, width=width, wait=False, extra=extra,
                            default="cancel" if safe_default else "accept")
        self.place_prompt(prompt, window)
        if wait:
            prompt.wait_window(prompt)
        return prompt

    def place_prompt(self, prompt, window, *, at=None):
        """Keep a prompt on the screen of its window, always in front of the game and every other window. Over
        the HUD it moves beside it, where the HUD's always-on-top picture cannot cover it; at places it there
        instead."""
        if not window.winfo_viewable():
            # A transient window shares the state of its master: the prompt of a hidden window shows alone.
            prompt.wm_transient("")
            prompt.deiconify()
        prompt.attributes("-topmost", True)
        prompt.update_idletasks()
        match = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", prompt.wm_geometry())
        width, _height, x, y = ((int(value) for value in match.groups()) if match else
                                (prompt.winfo_reqwidth(), 0, prompt.winfo_rootx(), prompt.winfo_rooty()))
        width, height = max(width, prompt.winfo_reqwidth()), prompt.winfo_reqheight()
        x, y = at or frame_origin(prompt) or (x, y)
        rect = (window.winfo_rootx(), window.winfo_rooty(), window.winfo_rootx() + window.winfo_width(),
                window.winfo_rooty() + window.winfo_height())
        area = None
        if self.native:
            try:
                area = self.native.work_area(rect=rect)
            except (OSError, ValueError, AttributeError):
                area = None
        area = area or (0, 0, prompt.winfo_screenwidth(), prompt.winfo_screenheight())
        # The position names the outer frame; its border and title bar count towards the room it needs.
        # KWin under Wayland draws its frame around the window without Tk seeing it.
        frame_left, frame_top = frame_offset(prompt)
        border = max(0, prompt.winfo_rootx() - prompt.winfo_x(), frame_left)
        outer = (width + 2 * border, height + max(0, prompt.winfo_rooty() - prompt.winfo_y(), frame_top) + border)
        hud = self.current.window
        if at is None and window is hud and hud.winfo_viewable():
            x, y = dialog_beside(area, rect, outer, (x, y))
        centred = at is None and not window.winfo_viewable()
        if centred:
            # Without a visible window, such as the startup questions before the HUD shows: centred on the screen.
            x = area[0] + max(0, (area[2] - area[0] - outer[0]) // 2)
            y = area[1] + max(0, (area[3] - area[1] - outer[1]) // 2)
        x = max(area[0], min(x, area[2] - outer[0]))
        y = max(area[1], min(y, area[3] - outer[1]))
        place_window(prompt, x, y, width, height)
        if centred:
            # KWin places a window it has just mapped itself and drops a move made in the same moment.
            prompt.after(150, lambda: prompt.winfo_exists() and place_window(prompt, x, y))

    def ask(self, title, message, *, parent=None, accept=None, cancel=None, danger=False, warning=False,
            safe_default=False):
        """A question with an answer and a way out; True once accepted. Danger: red answer, warning: amber,
        both cancel on Return."""
        english = self.language == "en"
        tone = "danger" if danger else "warning" if warning else "primary"
        return self.show_prompt(title, message, parent=parent, accept=accept or ("Yes" if english else "Ja"),
                                cancel=cancel or ("Cancel" if english else "Abbrechen"), tone=tone,
                                safe_default=safe_default or danger or warning).result is True

    def inform(self, title, message, *, parent=None):
        """A note or an error with one OK button."""
        self.show_prompt(title, message, parent=parent, accept="OK")

    def _offer_companion_download(self, title, release, *, install_failed=False, confirmed=False):
        """Point to the download of a release that cannot install itself. confirmed: asked for with the HUD's
        update line, so the download opens without another question."""
        english = self.language == "en"
        if release and PACKAGE_CHANNEL == "aur":
            # The package manager owns the files of a system install; a download would not replace them.
            self.inform(title, f"Runbook {release.version} is available. Update the package with your "
                        "AUR helper, for example yay -Syu." if english else
                        f"Runbook {release.version} ist verfügbar. Aktualisiere das Paket mit deinem "
                        "AUR-Helfer, zum Beispiel yay -Syu.", parent=self._companion_dialog_parent())
            return
        accept = "Open download page" if english else "Downloadseite öffnen"
        if install_failed:
            question = ("The installation could not be prepared. Open the download page?" if english else
                        "Die Installation konnte nicht vorbereitet werden. Downloadseite öffnen?")
        elif release and PACKAGE_CHANNEL == "appimage":
            accept = "Download" if english else "Herunterladen"
            # Without a GitHub confirmation or a writable folder the user replaces the file manually.
            question = (f"Runbook {release.version} is available. Download the new AppImage? "
                        "You can delete the old file afterwards." if english else
                        f"Runbook {release.version} ist verfügbar. Neue AppImage herunterladen? "
                        "Die alte Datei kannst du danach löschen.")
        elif release:
            accept = "Open download" if english else "Download öffnen"
            question = (f"Runbook {release.version} is available. Open the download?" if english else
                        f"Runbook {release.version} ist verfügbar. Download öffnen?")
        else:
            question = ("The update check is unavailable. Open the download page?" if english else
                        "Die Updateprüfung ist gerade nicht verfügbar. Downloadseite öffnen?")
        if not (confirmed and release and not install_failed) and not self.ask(
                title, question, parent=self._companion_dialog_parent(), accept=accept,
                cancel="Later" if english else "Später"):
            return
        if IS_WINDOWS:
            platform = "windows-setup" if INSTALLED_BUILD else "windows-portable"
        else:
            platform = "linux-appimage" if PACKAGE_CHANNEL == "appimage" else "linux"
        package = (release.packages.get(platform) if release and not install_failed
                   and platform != "windows-setup" else None)
        webbrowser.open(package.url if package else
                        f"{BRAND_URL}runbook/?bereich=download&sprache={self.language}#companion-download")

    def _install_companion_update(self, title, release, setup):
        if not IS_WINDOWS:
            self._install_appimage_update(title, release, setup)
            return
        from plattform.companion_update_windows import (
            approve_update_install, cancel_update_install, prepare_update_installer, start_update_installer,
        )

        english = self.language == "en"
        language = self.language
        self.current.flash("Downloading the update …" if english else "Update wird heruntergeladen …")

        def download():
            path = stage_setup(setup, self.directory / "update-downloads")
            try:
                if not prepare_update_installer(path, setup.size, setup.sha256):
                    raise UpdateError("Setup does not match the confirmed release")
                return start_update_installer(path, setup.size, setup.sha256, build=release.build, language=language)
            except Exception:
                path.unlink(missing_ok=True)
                raise

        def complete(succeeded, helper):
            if not succeeded:
                self._offer_companion_download(title, release, install_failed=True)
                return
            # Commit before closing: a helper that died after "ready" leaves the Runbook open with the download
            # instead of closing it for nothing (review 22.12.2026). A Runbook that stays open cancels again.
            committed = False
            try:
                planner = self.build_import_interface
                if planner is not None and planner.window.winfo_exists():
                    planner.close()  # asks about unsaved changes; before the commit the helper waits without a limit
                    if planner.window.winfo_exists():
                        return
                approve_update_install(helper)
                committed = True
                self.close()
            except (OSError, ValueError) as error:
                logging.warning("Runbook-Setup konnte nicht gestartet werden: %s", error)
                if not self.closed:
                    self._offer_companion_download(title, release, install_failed=True)
            finally:
                if not committed or not self.closed:
                    cancel_update_install(helper)

        self._run_companion_update(download, complete)

    def _install_appimage_update(self, title, release, update):
        from plattform.companion_update_appimage import install_update, restart_after_exit

        english = self.language == "en"
        self.current.flash("Downloading the update …" if english else "Update wird heruntergeladen …")

        def complete(succeeded, path):
            if not succeeded:
                self._offer_companion_download(title, release, install_failed=True)
                return
            self.close()
            if not self.closed:
                self.inform(title, f"Runbook {release.version} is installed and starts next time." if english
                            else f"Runbook {release.version} ist installiert und startet beim nächsten Mal.",
                            parent=self._companion_dialog_parent())
                return
            try:
                restart_after_exit(path, os.getpid())
            except OSError as error:
                logging.warning("Neue AppImage konnte nicht gestartet werden: %s", error)

        self._run_companion_update(lambda: install_update(update, BUILD_LABEL), complete)

    def _sync_appimage_menu_entry(self):
        """Keep the menu entry on the current AppImage file and offer it once."""
        if PACKAGE_CHANNEL != "appimage":
            return
        from plattform import companion_update_appimage as appimage

        path = appimage.running_appimage()
        choice = self.prefs.get("appimage_menu_entry")
        if path is None or choice is False:
            return
        try:
            if appimage.has_desktop_entry():
                appimage.refresh_desktop_entry(path)
                return
            if choice is True:
                appimage.write_desktop_entry(path)
                return
            if appimage.integrated_elsewhere(path):
                return
            english = self.language == "en"
            add = self.ask(
                "Application menu" if english else "Anwendungsmenü",
                "Add Runbook to your application menu? You can change this later under Options → Startup & updates."
                if english else
                "Runbook ins Anwendungsmenü aufnehmen? Du kannst das später unter Optionen → Start & Updates ändern.",
                parent=self._companion_dialog_parent(), accept="Add" if english else "Aufnehmen",
                cancel="Not now" if english else "Nicht jetzt")
            self.save_preferences(appimage_menu_entry=add)
            if add:
                appimage.write_desktop_entry(path)
        except (OSError, ValueError) as error:
            logging.warning("Menüeintrag der AppImage konnte nicht angelegt werden: %s", error)

    def set_appimage_menu_entry(self, enabled):
        from plattform import companion_update_appimage as appimage

        self.save_preferences(appimage_menu_entry=enabled)
        try:
            if enabled and (path := appimage.running_appimage()):
                appimage.write_desktop_entry(path)
            elif not enabled:
                appimage.remove_desktop_entry()
        except (OSError, ValueError) as error:
            logging.warning("Menüeintrag der AppImage konnte nicht geändert werden: %s", error)

    def website_lexicon(self):
        live = self.website.get("lexicon") if self.website_enabled else None
        source, index = self._lexicon_snapshot
        if live is not source or index is None:
            index = merge_published_lexicon(live)
            self._lexicon_snapshot = (live, index)
        return index

    def set_website_enabled(self, enabled):
        self.save_preferences(website_content=enabled)
        if enabled:
            self.website.refresh_in_background()
            self.website_tips.refresh_in_background()
        else:
            self.term_tips.hide()

    @property
    def can_mirror_background(self):
        """Linux backend: the HUD can be shown see-through through an ARGB mirror window."""
        return bool(self.native and getattr(self.native, "transparent_background", False))

    @property
    def mirrored_background(self):
        # POE2_SHAPE=0 is the emergency switch if the see-through HUD misbehaves on a desktop.
        return (self.can_mirror_background and self.prefs.get("linux_transparent", True) is True
                and os.environ.get("POE2_SHAPE", "1") != "0")

    def translucent_key(self, color, opacity):
        """Key colour (#02xxxx, never 0xFF) the Linux mirror turns into `color` at `opacity`."""
        keys = self.__dict__.setdefault("_translucent_keys", {})
        entry = (color.lower(), round(opacity * 255))
        if entry not in keys:
            index = len(keys) + 1
            keys[entry] = f"#02{index // 250 + 1:02x}{index % 250 + 1:02x}"
        return keys[entry]

    def translucent_colors(self):
        """{(r, g, b) key: ((r, g, b) colour, alpha)} for BackgroundMirror."""
        rgb = lambda value: tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        return {rgb(key): (rgb(color), alpha)
                for (color, alpha), key in self.__dict__.get("_translucent_keys", {}).items()}

    def set_mirrored_background(self, enabled):
        self.save_preferences(linux_transparent=enabled)
        self.current.flash("Wirkt nach dem Neustart" if self.language != "en" else "Applies after restart")

    @property
    def tooltips_enabled(self):
        return self.prefs.get("term_tooltips", True) is True

    def set_tooltips_enabled(self, enabled):
        self.save_preferences(term_tooltips=enabled)
        self.current.endgame.set_term_tooltips(enabled)
        if not enabled:
            self.term_tips.hide()
        if self.current.guide_section == "lookup" and self.current.lookup_entry:
            self.current.refresh_guide()

    def website_status(self, only=None):
        """Where the glossary and the builds stand, a line each; `only` one of them ("lexicon", "builds")."""
        en = self.language == "en"
        names = {"lexicon": ("Lexikon", "Glossary"), "builds": ("Builds", "Builds")}
        states = {"current": ("aktuell", "current"), "cached": ("letzter Stand", "last download"),
                  "bundled": ("mitgelieferte Daten", "bundled data")}
        lines = []
        for key, label in names.items():
            if only not in (None, key):
                continue
            state, revision = self.website.status.get(key, ("bundled", ""))
            text = f"{label[en]}: {states[state][en]}"
            digest = revision.removeprefix("sha256:")[:12] if revision.startswith("sha256:") else revision
            # Why the last download failed (WebsiteContent.problems), e.g. a rejected certificate (Sadred, 20.12.2026).
            problem = getattr(self.website, "problems", {}).get(key)
            lines.append(text + (f" · {digest}" if digest else "") + (f" · {problem[en]}" if problem else ""))
        return "\n".join(lines)

    def brand_mark(self, pixels):
        mark = build_icon(self.root, "topics/runbook-brand.png", pixels)
        if mark is not None:
            return mark
        factor = max(1, round(self.brand_image.width() / pixels))
        if factor not in self.brand_sizes:
            self.brand_sizes[factor] = self.brand_image.subsample(factor)
        return self.brand_sizes[factor]

    def _open_taskbar_window(self):
        """The Runbook window: the root window with the taskbar button on Windows, also behind the HUD's brand
        icon. It shows, sets up or quits the Runbook when the HUD is out of reach or confusing."""
        self._fill_runbook_window()
        self._sync_taskbar_window()

    def _fill_runbook_window(self):
        root = self.root
        if self.runbook_panel is None:
            root.title(f"{APP_NAME} {DISPLAY_LABEL}")
            root.resizable(False, False)
            root.protocol("WM_DELETE_WINDOW", self.hide_runbook_window)
            # A click on the taskbar button restores it, too: in front of the game like the HUD.
            root.bind("<Map>", self._runbook_window_mapped, add="+")
        else:
            self.runbook_panel.destroy()  # the root's other children are the HUD's windows
        from poe2_build_import_interface_controls import Pill

        looks = self.prompt_looks(root)
        colors, px = looks.palette, looks.px
        english = self.language == "en"
        root.configure(bg=colors.shell)
        panel = self.runbook_panel = tk.Frame(root, bg=colors.shell)
        panel.pack(fill="both", expand=True, padx=px(22), pady=(px(20), px(16)))
        head = tk.Frame(panel, bg=colors.shell)
        head.pack(fill="x")
        root.brand_wordmark = self.brand_mark(px(56))
        tk.Label(head, image=root.brand_wordmark, bg=colors.shell, bd=0).pack(side="left")
        names = tk.Frame(head, bg=colors.shell)
        names.pack(side="left", padx=(px(12), 0))
        tk.Label(names, text=APP_NAME, bg=colors.shell, fg=colors.accent, bd=0,
                 font=(looks.heading_family, 18, "bold")).pack(anchor="w")
        tk.Label(names, text=f"{DISPLAY_LABEL} · {'running' if english else 'läuft'}", bg=colors.shell,
                 fg=colors.muted, bd=0, font=(looks.family, 11)).pack(anchor="w")
        actions = tk.Frame(panel, bg=colors.shell)
        actions.pack(fill="x", pady=(px(20), 0))
        # Wide enough for the whole title "Buildschmiede Runbook v.…" in the title bar, and easy to hit.
        tk.Frame(actions, bg=colors.shell, width=px(420), height=0).pack()
        root.action_icons = []
        for german, english_text, icon, tone, action in self._runbook_actions():
            if tone == "danger":
                tk.Frame(actions, bg=looks.edge_soft(colors.shell), height=1).pack(fill="x", pady=(px(6), px(12)))
            image = hud_icon(root, icon, px(22), colors.tones[tone][2])
            root.action_icons.append(image)
            pill = Pill(actions, english_text if english else german,
                        lambda action=action: self._run_runbook_action(action), looks=looks, tone=tone, size=13,
                        image=image, padx=14, pady=10, ground=colors.shell)
            base = pill.button.cget("style")
            # Icons in one column: the row's label starts at the left like a menu entry.
            looks.style.configure(f"Row.{base}", anchor="w", space=px(12))
            pill.button.configure(style=f"Row.{base}")
            pill.pack(fill="x", pady=(0, px(8)))
        site = tk.Label(panel, text="buildschmiede.de ↗", bg=colors.shell, fg=colors.muted, bd=0, cursor="hand2",
                        font=(looks.family, 10))
        site.pack(anchor="w", pady=(px(8), 0))
        site.bind("<Button-1>", lambda _: webbrowser.open(BRAND_URL))
        site.bind("<Enter>", lambda _: site.configure(fg=colors.accent))
        site.bind("<Leave>", lambda _: site.configure(fg=colors.muted))
        root.update_idletasks()
        self._fit_runbook_window()
        if root.winfo_ismapped():
            looks.dress(root, caption=colors.bar)

    def _fit_runbook_window(self):
        """At least as large as its content, where it stands. Its size is fixed once it has been placed, and Windows
        restores a window that was minimised before it ever showed at Tk's empty 200 × 200: a click on the
        taskbar button brought back a window too small to read. A new language or font needs more room, too."""
        root = self.root
        if self.runbook_panel is None or not root.winfo_exists():
            return
        root.update_idletasks()
        width, height = root.winfo_reqwidth(), root.winfo_reqheight()
        if not root.winfo_ismapped():
            root.geometry(f"{width}x{height}")
            return
        if root.winfo_width() >= width and root.winfo_height() >= height:
            return
        # Under KWin even a size alone moves a framed window down by its title bar: the frame's place goes along.
        place_window(root, *window_origin(root), max(width, root.winfo_width()), max(height, root.winfo_height()))

    def _runbook_actions(self):
        """The Runbook window's and the tray menu's actions; quit stands apart, in red."""
        return (
            ("Runbook anzeigen", "Show Runbook", "eye", "signal", self.recover),
            ("Optionen", "Settings", "settings", "plain", self.open_settings),
            ("Willkommen", "Welcome", "learn", "plain", self.open_welcome),
            ("Nach Updates suchen", "Check for updates", "refresh", "plain",
             lambda: self.check_companion_update(manual=True)),
            ("Runbook beenden", "Quit Runbook", "power", "danger", self.close),
        )

    def _run_runbook_action(self, action):
        # Show, settings and welcome lead elsewhere; the window steps aside. Updates answer over it.
        if action in (self.recover, self.open_settings, self.open_welcome):
            self.hide_runbook_window()
        action()

    def _runbook_window_mapped(self, event):
        if event.widget is self.root:
            self.root.attributes("-topmost", True)
            self.root.lift()
            # Restored by the taskbar button the frame kept Windows' white title bar (Fabi, 18.12.2026): dress it
            # each time it maps.
            if self.runbook_panel is not None:
                looks = self.prompt_looks(self.root)
                self.root.after_idle(lambda: looks.dress(self.root, caption=looks.palette.bar))
            # Restored by the taskbar button without show_runbook_window: its size once the restore has settled.
            self.root.after_idle(self._fit_runbook_window)

    def show_runbook_window(self):
        """The Runbook window in front, beside the HUD."""
        root = self.root
        if self.runbook_panel is None:
            self._fill_runbook_window()
        root.deiconify()
        hud = self.current.window
        # Above the game like the HUD; place_prompt keeps it clear of the HUD's always-on-top picture.
        self.place_prompt(root, hud)
        root.lift()
        try:
            root.focus_force()
        except tk.TclError:
            pass
        looks = self.prompt_looks(root)
        self.runbook_panel.after_idle(lambda: looks.dress(root, caption=looks.palette.bar))

    def hide_runbook_window(self):
        # Windows keeps it in the taskbar; elsewhere and in second-screen mode the HUD has its own button.
        if IS_WINDOWS and not self.second_monitor_mode:
            self.root.iconify()
        else:
            self.root.withdraw()

    def _set_jump_list(self):
        """Tasks in the taskbar button's right-click menu (Windows). Settings and quit reach the running Runbook
        through a second start, see main()."""
        setter = getattr(self.native, "set_jump_list", None)
        if not IS_WINDOWS or setter is None:
            return
        english = self.language == "en"
        program, arguments = runbook_command()
        tasks = (
            ("Show Runbook" if english else "Runbook anzeigen", program, arguments),
            ("Settings" if english else "Optionen", program, f"{arguments} --runbook settings".strip()),
            None,
            ("Quit Runbook" if english else "Runbook beenden", program, f"{arguments} --runbook quit".strip()),
        )
        try:
            setter(tasks, icon=str(BASE_DIR / "runbook.ico"))
        except OSError:
            logging.warning("Sprungliste der Taskleiste konnte nicht gesetzt werden.", exc_info=True)

    def _restyle_runbook_window(self):
        if self.runbook_panel is not None:
            self._fill_runbook_window()
        # The round Runbook button wears the same theme.
        if self.hud_bubble is not None and self.hud_bubble.visible:
            self.hud_bubble.show(self.minimized_at)

    def _open_tray_menu(self, x, y):
        """The tray icon's menu: the Runbook window's actions in a small popup of the interface's colours.

        A Tk menu on X11 has no item padding and draws its hover as a raised bevel. A click outside, Escape or
        leaving the popup for another window closes it.
        """
        self._close_tray_menu()
        looks = self.prompt_looks(self.root)
        colors, px = looks.palette, looks.px
        surface = colors.card
        popup = self.tray_menu = tk.Toplevel(self.root, bg=looks.edge_soft(surface))
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        items = tk.Frame(popup, bg=surface, pady=px(5))
        items.pack(padx=1, pady=1)
        font = (looks.family, 12)
        popup.icons = []
        # As wide as the shell's own menus at least; the rows are easy to hit.
        tk.Frame(items, bg=surface, width=px(260), height=0).pack()
        english = self.language == "en"
        for german, english_text, icon, tone, action in self._runbook_actions():
            ink = DANGER if tone == "danger" else colors.text
            if tone == "danger":
                tk.Frame(items, bg=looks.edge_soft(surface), height=1).pack(fill="x", padx=px(12), pady=px(5))
            image = hud_icon(popup, icon, px(20), colors.accent if tone in {"primary", "signal"} else ink)
            popup.icons.append(image)
            tk.Button(items, text=english_text if english else german, image=image, compound="left", anchor="w",
                      font=font, command=lambda action=action: self._run_tray_action(action), cursor="hand2",
                      bd=0, relief="flat", overrelief="flat", highlightthickness=0, padx=px(16), pady=px(9),
                      bg=surface, fg=ink, activebackground=colors.tones["plain"][3],
                      activeforeground=colors.accent if tone != "danger" else ink).pack(fill="x")
        for button in items.winfo_children():
            if isinstance(button, tk.Button):
                # A blank between icon and text.
                button.configure(text=f"  {button.cget('text')}")
        popup.update_idletasks()
        width, height = popup.winfo_reqwidth(), popup.winfo_reqheight()
        area = None
        if self.native is not None and hasattr(self.native, "work_area"):
            try:
                area = self.native.work_area(point=(x, y))
            except (OSError, ValueError, AttributeError, TypeError):
                area = None
        left, top, right, bottom = area or (0, 0, popup.winfo_screenwidth(), popup.winfo_screenheight())
        # Like the shell's own menus: above the pointer and never under the taskbar.
        x = max(left, min(x, right - width))
        y = max(top, min(y - height if y + height > bottom else y, bottom - height))
        popup.geometry(f"+{x}+{y}")
        popup.deiconify()
        popup.lift()
        if self.native is not None and hasattr(self.native, "style_popup"):
            try:
                self.native.style_popup(popup, border=looks.edge_soft(surface))
            except (OSError, tk.TclError, AttributeError):
                pass
        popup.opened = time.monotonic()
        popup.bind("<Escape>", lambda _: self._close_tray_menu())
        popup.bind("<ButtonPress>", self._tray_menu_press)
        popup.bind("<FocusOut>", lambda _: popup.after(80, self._tray_menu_focus_left, popup))
        popup.focus_force()
        # The tray click can still hold the pointer, so take the grab a little later.
        popup.after(150, self._grab_tray_menu, popup)

    def _grab_tray_menu(self, popup):
        if popup is self.tray_menu:
            try:
                popup.grab_set_global()
            except tk.TclError:
                pass  # Another program holds the pointer; Escape and the focus check still close the popup.

    def _tray_menu_press(self, event):
        popup = self.tray_menu
        if popup is not None and not (0 <= event.x_root - popup.winfo_rootx() < popup.winfo_width()
                                      and 0 <= event.y_root - popup.winfo_rooty() < popup.winfo_height()):
            self._close_tray_menu()

    def _tray_menu_focus_left(self, popup):
        # A window manager may take the focus back right after the popup opens; ignore that moment.
        if popup is not self.tray_menu or time.monotonic() - popup.opened < .5:
            return
        try:
            focus = popup.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        if focus is None or not str(focus).startswith(str(popup)):
            self._close_tray_menu()

    def _run_tray_action(self, action):
        self._close_tray_menu()
        action()

    def _close_tray_menu(self):
        popup, self.tray_menu = self.tray_menu, None
        if popup is not None:
            try:
                popup.destroy()
            except tk.TclError:
                pass

    def _sync_taskbar_window(self):
        if IS_WINDOWS and hasattr(self.root, "brand_wordmark"):
            if self.second_monitor_mode:
                self.root.withdraw()
            elif self.root.state() == "withdrawn":
                self.root.iconify()

    def _watch_closed_windows(self):
        """Windows 11 keeps a caption tooltip ("Schließen") of a closed window on screen: clean up after each one."""
        if hasattr(self.native, "hide_stale_tooltips"):
            self.root.bind_class("Toplevel", "<Destroy>", self._window_closed, add="+")

    def _window_closed(self, event):
        """A window of the guide closed: hide a caption tooltip it left behind, at once and once more after the
        tooltip delay, in case Windows showed it just before."""
        hide = getattr(self.native, "hide_stale_tooltips", None)
        if hide is None or event.widget.winfo_class() != "Toplevel":
            return
        for delay in (60, 600):
            try:
                self.root.after(delay, hide)
            except tk.TclError:  # the guide itself is closing
                return

    def callback_error(self, kind, value, trace):
        logging.error("Fehler im Runbook", exc_info=(kind, value, trace))
        if not self.current:
            return
        if issubclass(kind, ImportError) and code_changed_since_start():
            # Fabi's Runbook runs from the working copy: a window opened after new files came loads them against the
            # modules still in memory (20.12.2026, the Atlas planner: "lässt sich nicht öffnen"). A restart heals it.
            self.current.flash("Runbook updated · please restart it." if self.language == "en"
                               else "Runbook wurde aktualisiert · bitte einmal neu starten.")
            return
        self.current.flash("Fehler im Runbook · Details in Optionen.")

    @property
    def api_base(self):
        return f"http://127.0.0.1:{self.http.server_port}"

    def _open_data_exchange(self, _event):
        query = f"?lang={self.language}&mode={self.current.guide_mode}"
        try:
            webbrowser.open(self.api_base + "/datenaustausch.html" + query)
        except (OSError, webbrowser.Error):
            logging.exception("Datenaustausch konnte nicht geöffnet werden.")
        return "break"

    def open_module(self, module, *, show=True):
        if module == "settings":
            self.open_settings()
            return
        self.current.leave_tool()
        if module == "builds" and self.current.section_available("build"):
            self.current._layout_controls()
            from_results = self.current.guide_section == "lookup" and bool(self.current.lookup_query)
            self.current.select_guide_section("build", preserve_lookup=from_results)
        else:
            self.current._main_home()
        if show and not self.visible:
            self.toggle_visibility()

    @property
    def font_style(self):
        value = self.prefs.get("font_style")
        return value if isinstance(value, str) and value in FONT_STYLES else DEFAULT_FONT_STYLE

    def set_font_style(self, style):
        if style in FONT_STYLES and style != self.font_style:
            self.save_preferences(font_style=style)
            self.current.apply_theme()
            self._refresh_speedrun_hud()
            self._restyle_build_import_interface()
            self._restyle_market_window()
            self._restyle_price_check()
            self._restyle_lexicon_window()
            self._restyle_regex_window()
            self._restyle_anoint_window()
            self._restyle_item_finder()
            self._restyle_runbook_window()

    @property
    def text_size(self):
        return text_size(self.prefs)

    def set_text_size(self, value):
        value = text_size({TEXT_SIZE_PREF: value})
        if value != self.text_size:
            self.save_preferences(**{TEXT_SIZE_PREF: value})
            self.current.set_text_size(value)
            self._restyle_windows()

    def _restyle_windows(self):
        """The open windows beside the HUD in its new text size."""
        self._restyle_market_window()
        self._restyle_price_check()
        self._restyle_lexicon_window()
        self._restyle_regex_window()
        self._restyle_anoint_window()
        self._restyle_item_finder()
        self._restyle_runbook_window()
        self._reopen_windows()

    def _reopen_windows(self):
        """The crafting workbench and the Atlas planner have no restyle of their own: where one is open, it comes back
        in the new look at its place, with its item or its tree."""
        from poe2_atlas_planner import AtlasPlannerWindow
        from poe2_build_import_interface_ui import take_window
        from poe2_crafting_window import CraftingWindow

        look, holder = self.window_look, self.root.focus_get() if self.settings_open() else None
        for name, build in (
                ("crafting_window", lambda _old: CraftingWindow(self)),
                ("atlas_planner", lambda old: AtlasPlannerWindow(self, old.state, old.save, resolve=old.resolve))):
            old = getattr(self, name)
            if old is None or not old.window.winfo_exists() or getattr(old, "look", look) == look:
                continue
            kept = {field: getattr(old, field) for field in ("materials_open", "shown", "master_shown", "step")
                    if hasattr(old, field)}
            if hasattr(old, "remember"):
                old.remember()
            # On the second monitor it takes its old tab, behind another tool's as well.
            new = self.quiet_docks(lambda: build(old))
            take_window(old.window, new.window)
            if not is_docked(new.window):
                new.window.positionfrom("user")  # else an X11 window manager puts it in the middle again
            old.close()
            if name == "atlas_planner":
                new.state.watch("planner", new._external_change)  # the old one's end took this away
            new.look = look
            setattr(self, name, new)
            for field, value in kept.items():
                setattr(new, field, value)
            new.refresh()
        if holder is not None:
            self._hold_focus(holder)
            # A window manager gives the new windows the focus only once they are on the screen.
            self.root.after(250, self._hold_focus, holder)

    def _hold_focus(self, widget):
        """The options and the slider in them stay under the hand while windows are built anew."""
        if self.settings_open() and widget.winfo_exists():
            self.settings.lift()
            widget.focus_force()

    def theme_font(self, *, heading=False, fallback=None, theme=None):
        if self.font_style == "poe2":
            return self.ui_family
        treatment = (theme or self.theme).treatment
        families = treatment.heading_fonts + treatment.body_fonts if heading else treatment.body_fonts
        return next((self.font_families[name.lower()] for name in families if name.lower() in self.font_families),
                    fallback or self.neutral_family)

    def style_theme(self):
        theme = self.theme
        style = ttk.Style(self.root)
        field = theme.field_color
        selected = theme.selection_color
        selected_text = theme.selection_text
        for name, inset in (("Atlas.TCombobox", (8, 5)), ("Guide.TCombobox", (12, 8))):
            style.configure(name, fieldbackground=field, foreground=theme.text, background=field,
                            arrowcolor=theme.accent, bordercolor=theme.edge, lightcolor=field,
                            darkcolor=field, arrowsize=15, padding=inset,
                            selectbackground=selected, selectforeground=selected_text)
            style.map(name, fieldbackground=[("readonly", field)], foreground=[("readonly", theme.text)],
                      bordercolor=[("focus", theme.accent), ("active", theme.accent)])
        for key, color in (("background", field), ("foreground", theme.text),
                           ("selectBackground", selected), ("selectForeground", selected_text)):
            self.root.option_add("*TCombobox*Listbox." + key, color)

        # Tk creates the listbox lazily and caches it, including across theme switches.
        def update_popdowns(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Combobox):
                    listbox = str(child) + ".popdown.f.l"
                    if child.tk.getboolean(child.tk.call("winfo", "exists", listbox)):
                        child.tk.call(listbox, "configure", "-background", field, "-foreground", theme.text,
                                      "-selectbackground", selected, "-selectforeground", selected_text)
                update_popdowns(child)
        update_popdowns(self.root)

    def _preferred_profile_theme(self, level=None):
        expert_theme = self.prefs.get("theme")
        if (level or self.experience_level) == "first_steps":
            beginner_theme = self.prefs.get("beginner_theme")
            if isinstance(beginner_theme, str) and beginner_theme in THEMES:
                return beginner_theme
        if expert_theme == "Default":
            return "PoE2"
        return expert_theme if isinstance(expert_theme, str) and expert_theme in THEMES else DEFAULT_THEME

    def _sync_profile_theme(self, *, refresh=False):
        name = self._preferred_profile_theme()
        if name != self.theme_name or self.theme.red_green_aid != self.red_green_aid:
            self._apply_theme_preset(name)
        elif refresh:
            self.current.apply_theme()

    def set_theme(self, name):
        if name not in THEMES or name == self.theme_name:
            return
        background, accents, intensity = THEME_APPEARANCE[name]
        if self.experience_level == "first_steps":
            self.save_preferences(beginner_theme=name, beginner_card_background=background)
        else:
            self.save_preferences(theme=name, card_background=background, card_accents=accents, color_intensity=intensity)
        self._apply_theme_preset(name)

    def _apply_theme_preset(self, name):
        self.theme_name = name
        self.theme = self._theme_for(name)
        self.style_theme()
        self.current.apply_theme()
        self._refresh_speedrun_hud()
        self._restyle_build_import_interface()
        self._restyle_market_window()
        self._restyle_price_check()
        self._restyle_lexicon_window()
        self._restyle_regex_window()
        self._restyle_anoint_window()
        self._restyle_item_finder()
        self._restyle_runbook_window()

    def _theme_for(self, name):
        return THEMES[name]._replace(red_green_aid=True) if self.red_green_aid else THEMES[name]

    def set_red_green_aid(self, enabled):
        if enabled != self.red_green_aid:
            self.save_preferences(red_green_aid=enabled)
            self._sync_profile_theme()

    def _sync_hub_content(self, status):
        enabled = self.prefs.get("collapse_in_hubs") is True
        hub = hub_kind(status.get("zone", ""))
        if not enabled or status.get("status") in ("detected", "last_log_entry"):
            self.in_quiet_hub = enabled and hub in ("clearfell", "town", "hideout", "ziggurat")
        location = status.get("atlasLocation") or {}
        was_in_map = self.in_endgame_map
        self.in_endgame_map = (status.get("status") in ("detected", "last_log_entry")
                               and not hub and location.get("kind") == "map")
        if self.in_endgame_map != was_in_map:
            # The Farm folds in a map and starts the ticks of a map again (EndgamePanel.farm_map_changed).
            panel = getattr(self.current, "endgame", None)
            if panel is not None and hasattr(panel, "farm_map_changed"):
                panel.farm_map_changed(self.in_endgame_map)
        entry = location.get("entry") if self.in_endgame_map else None
        if entry != self.endgame_map_entry:
            self.ignored_collapse_triggers -= {"endgame_map"}
            self.endgame_map_entry = entry
        self._sync_automatic_collapse()

    def _sync_automatic_collapse(self):
        triggers = self.collapse_triggers
        self.ignored_collapse_triggers &= triggers
        if not self.visible or self.welcome is not None:
            return
        active = triggers - self.ignored_collapse_triggers
        hide = set()
        if self.prefs.get("hide_in_hubs") is True:
            hide.add("hub")
        if self.endgame_map_visibility == "hide":
            hide.add("endgame_map")
        hidden = bool(active & hide)
        visibility_changed = self.auto_hidden_for_context != hidden
        self.auto_hidden_for_context = hidden
        if visibility_changed and hidden:
            self._sync_hud_visibility()

        collapse = active - hide
        if not self.current.notes_open:
            if collapse and not self.current.content_hidden:
                self.auto_collapsed_for_context = True
                self.current.toggle_content(automatic=True)
            elif not collapse and self.auto_collapsed_for_context:
                self.auto_collapsed_for_context = False
                if self.current.content_hidden:
                    self.current.toggle_content(automatic=True)

        if visibility_changed and not hidden:
            self._sync_hud_visibility()

    @property
    def collapse_triggers(self):
        if self.second_monitor_mode:
            return frozenset()
        triggers = {"hub"} if self.in_quiet_hub else set()
        if self.in_endgame_map and self.current.endgame_mode and self.endgame_map_visibility != "visible":
            triggers.add("endgame_map")
        return frozenset(triggers)

    @property
    def endgame_map_visibility(self):
        mode = self.prefs.get("endgame_map_visibility")
        return mode if isinstance(mode, str) and mode in PANEL_VISIBILITY_MODES else "collapse"

    def set_endgame_map_visibility(self, mode):
        self.save_preferences(endgame_map_visibility=mode)
        self.ignored_collapse_triggers -= {"endgame_map"}
        self._sync_automatic_collapse()

    def set_collapse_in_hubs(self, enabled, *, hide=None):
        changes = {"collapse_in_hubs": enabled}
        if hide is not None:
            if hide != (self.prefs.get("hide_in_hubs") is True):
                self.ignored_collapse_triggers -= {"hub"}
            changes["hide_in_hubs"] = hide
        self.save_preferences(**changes)
        self._sync_hub_content(server.get_location_status())

    def _follow_location(self):
        status = server.get_location_status()
        self.offer_new_checklist(status)
        self._sync_hub_content(status)
        zone = status.get("zone", "")
        location = status.get("atlasLocation", {})
        kind = location.get("kind")
        key = (zone_key(zone), kind, location.get("entry"))
        if key == self.last_location:
            return
        self.last_location = key
        hub = hub_kind(zone)
        if hub == "ziggurat" or (not hub and kind):
            self.in_endgame = True
        elif hub == "hideout":
            pass
        elif hub or key[0] in server.CAMPAIGN_ZONES:
            self.in_endgame = False
        else:
            return
        encounter = self.state.get("bossEncounter") if self.auto_boss and self.allows("campaign_tools") else None
        guide = self.current
        if guide.notes_open:
            return
        if self.in_endgame:
            self._close_auto_boss()
            if not hub and encounter and encounter["phase"] == "endgame" and guide.guide_section != "lookup" and (
                    self.hud_tab_on("endgame")):
                guide.open_atlas_tab("boss")
            return
        if (not hub and encounter and encounter["phase"] == "campaign" and not guide.endgame_mode
                and not (guide.guide_section == "quest"
                         and self.live_tracker_for_area(zone, any_mode=guide.showing_objective_bar))
                and guide.guide_section != "lookup"):
            guide._show_boss(encounter, automatic=True)
        else:
            self._close_auto_boss()

    def _close_auto_boss(self):
        if self.auto_campaign_boss:
            guide = self.current
            if guide.guide_section == "boss" and guide.companion.boss_id == self.auto_campaign_boss:
                guide._close_boss()
            self.auto_campaign_boss = ""

    def confirmed_checklist(self, snapshot):
        # Every saved tick shows, also those of the unnamed run "initial" that every HUD plays (it names no
        # character): until 2.1 the HUD hid that run's ticks from earlier starts, and each restart looked like a reset
        # (tresto89, 20.12.2026). A new character gets a fresh run on request: offer_new_checklist and the Options.
        # Steps the account already unlocked count as done only in memory; the saved run keeps the real checks.
        return {**snapshot, "checked": with_account_unlocks(snapshot["checked"])} if self.second_character else snapshot

    def check_item(self, ident, checked, *, live_tracker=False):
        if not self.checklist_enabled and not live_tracker:
            return
        try:
            snapshot = server.change_checklist({"id": ident, "checked": checked,
                                                      "character": self.checklist["character"],
                                                      "runId": self.checklist["runId"]})
        except (OSError, ValueError):
            self.current.flash("Checkliste konnte nicht gespeichert werden.")
            return False
        self.checklist = self.confirmed_checklist(snapshot)
        return True

    def new_checklist_run(self):
        """Start a fresh checklist for the active character; the previous run stays in the file. False on failure."""
        try:
            self.checklist = self.confirmed_checklist(server.change_checklist(
                {"action": "new", "character": self.checklist["character"], "runId": self.checklist["runId"]}))
        except (OSError, ValueError):
            return False
        self.keep_checklist()
        self.current.refresh_guide()
        self.earlier_runs_changed()
        return True

    def start_checklist_run(self, dialog):
        english = self.language == "en"
        title = "New run checklist" if english else "Neue Run-Checkliste"
        message = ("Start a new checklist for the active character? The previous run stays saved." if english else
                   "Eine neue Checkliste für den aktiven Charakter starten? Der bisherige Run bleibt gespeichert.")
        if not self.ask(title, message, parent=dialog, accept="Start new" if english else "Neu starten"):
            return
        self._fresh_checklist(title, dialog)

    def _fresh_checklist(self, title, dialog):
        if not self.new_checklist_run():
            english = self.language == "en"
            self.inform(title, "Could not start a new checklist." if english else
                        "Die neue Checkliste konnte nicht gestartet werden.", parent=dialog)

    def offer_new_checklist(self, status):
        """A character that reached level 2 is new (server._announce_new_character): offer it a fresh checklist in
        the HUD's update line while the saved run holds ticks. One made without the Runbook is asked once, when the
        ticks cannot be its own. Nothing starts fresh on its own (Fabi, 20.12.2026)."""
        announced = status.get("new_character")
        if announced and announced[0] != self.new_character_seen:
            self.new_character_seen = announced[0]
            if saved_steps(server.checklist_snapshot(self.state)["checked"]):
                self.new_character_offer = announced[1]
                return
        name = status.get("character_name")
        seen = name, status.get("character_level"), status.get("area_level")
        if not name or self.new_character_offer or seen == self.character_seen:
            return
        self.character_seen = seen
        if name not in answered_characters(self.prefs) and steps_of_another(
                *seen[1:], server.checklist_snapshot(self.state)["checked"]):
            self.new_character_offer = name

    def keep_checklist(self):
        """Whether to start fresh is answered, for the character offered and the one being played for good."""
        names = [name for name in dict.fromkeys((self.new_character_offer, server.get_location_status()["character_name"]))
                 if name]
        self.new_character_offer = None
        known = answered_characters(self.prefs)
        if not set(names) <= set(known):
            self.save_preferences(checklist_characters=[*(name for name in known if name not in names), *names][-30:])

    def toggle_mode(self):
        modes = tuple(MODE_LABELS)
        self.set_mode(modes[(modes.index(self.mode) + 1) % len(modes)])

    def set_checklist_enabled(self, enabled):
        self.save_preferences(checklist_enabled=enabled)
        self.checklist_enabled = enabled
        if self.settings_open():
            self.settings.sync_checklist()
        self.current.refresh_guide()

    def set_sections_visible(self, visible, names):
        hidden = set(self.prefs.get("hidden_sections", []))
        hidden.difference_update(("Checkliste", "Questbelohnungen"))
        hidden.update(names)
        hidden.difference_update(visible)
        self._save_hidden_sections(hidden)

    def set_section_visible(self, name, enabled):
        hidden = set(self.prefs.get("hidden_sections", []))
        hidden.difference_update(("Checkliste", "Questbelohnungen"))
        if enabled:
            hidden.discard(name)
        else:
            hidden.add(name)
        self._save_hidden_sections(hidden)

    def _save_hidden_sections(self, hidden):
        self.save_preferences(hidden_sections=sorted(hidden), checklist_enabled=self.checklist_enabled)
        # Intelligent picks the section it opens by itself again, e.g. the tips once the route is hidden.
        self.current.live_tracker_context = None
        self.current.refresh_guide()

    def live_tracker_for_area(self, zone, *, any_mode=False, alternate=None, checked=None):
        """The current step in an area; checked asks what it would be with other ticks."""
        if self.mode not in FOCUS_MODES and not any_mode:
            return None
        location = server.get_location_status()
        visited = location.get("recent_zones", ()) if focus_zone_key(location.get("zone")) == focus_zone_key(zone) else ()
        checked = self.checklist["checked"] if checked is None else checked
        view = focus_view(zone, checked, self.language, visited=visited, alternate=alternate)
        if view is None and self.mode == "modern" and not any_mode and not self.in_endgame_map:
            # Acts 5 and 6 have no steps of their own; the modern page makes them from the area's way, unless their
            # guides are hidden (then the area has no clues).
            if area_clues(self.state, zone):
                from poe2_campaign_short import way_step

                view = way_step(zone, checked, self.language)
        return view

    def _sync_campaign_view_settings(self):
        if self.settings_open() and hasattr(self.settings, "sync_campaign_view"):
            self.settings.sync_campaign_view()

    def set_mode(self, mode):
        self.mode = server.save_guide_mode(mode)
        self._initialize_detailed_zoom()
        self._sync_campaign_view_settings()
        self.sync_state()

    def _initialize_detailed_zoom(self):
        layout = self.current.layout
        if self.mode != "basis" or layout.detailed_zoom_initialized:
            return
        layout.detailed_zoom_initialized = True
        if layout.scale != DETAILED_DEFAULT_ZOOM:
            self.current.zoom(DETAILED_DEFAULT_ZOOM - layout.scale)
        else:
            layout.save()

    def select_build(self, build_id):
        closed = "" if build_id else self.build_id
        try:
            server.save_guide_setting("build", build_id)
        except (OSError, ValueError):
            logging.exception("Build-Auswahl konnte nicht gespeichert werden.")
            self.current.flash("Build-Auswahl konnte nicht gespeichert werden.")
            return False
        if closed and self.prefs.get("last_build") != closed:
            self.save_preferences(last_build=closed)  # stands first where the next build is chosen
        self.sync_state()
        self.current.refresh_guide()
        return True

    def close_build_guide(self):
        """Closes the build and shows the page to choose one on: in the Build tab, or in the search where the tab
        leaves with the build (first steps)."""
        if not self.select_build(""):
            return
        guide = self.current
        if guide.guide_section != "build":
            guide.open_build_choice(back=False)
            return
        guide.search_origin = guide.lookup_launch = None
        guide.reset_lookup()
        guide._scroll_widget().yview_moveto(0)
        guide._lookup_controls()

    def _await_website(self, worker):
        """Wait in the Tk loop for the background download, then take over the guides it brought."""
        if self.closed:
            return
        if worker.is_alive():
            self.root.after(500, self._await_website, worker)
            return
        self.apply_website_guides()
        # "Geprüft 18:31" under the guide's title follows each check, also when nothing changed.
        if self.current:
            self.current.companion.update_build_stamp()

    def _check_website_guides(self):
        """Hourly: ask the website for newer guides and tips while the Runbook runs."""
        self.guide_check_job = None
        if self.closed:
            return
        if self.website_enabled:
            self._await_website(self.website.refresh_guides_in_background())
            self.website_tips.refresh_in_background()
        self.guide_check_job = self.root.after(GUIDE_CHECK_SECONDS * 1000, self._check_website_guides)

    def apply_website_guides(self):
        """Take over new and updated planner guides from the website at once. A full guide in use never changes
        under the player: its newer version waits for "Update" in the HUD or the next start. A withdrawn guide
        leaves at once too (Fabi, 23.12.2026), the one in use on the next start."""
        plans = self.website.official_plans(self.package_plans)
        for key in [key for key in self.bundled_plans if key not in plans and key != self.build_id]:
            del self.bundled_plans[key]
            self.waiting_guides.pop(key, None)
            self.dismissed_guides.pop(key, None)
            self._forget_build(key)
        changed = [key for key, plan in plans.items() if self.bundled_plans.get(key) is not plan
                   and self.waiting_guides.get(key) is not plan]
        # The version on show, downloaded again (first start after an update, a cleared cache), is no new version:
        # it replaces its twin without a notice and ends any offer of another version.
        for key in [key for key in changed if plans[key] == self.bundled_plans.get(key)]:
            self.bundled_plans[key] = plans[key]
            self.waiting_guides.pop(key, None)
            self.dismissed_guides.pop(key, None)
            changed.remove(key)
        waiting = {key for key in changed if key == self.build_id and key in self.bundled_plans}
        for key in waiting:
            self.waiting_guides[key] = plans[key]
        changed = [key for key in changed if key not in waiting]
        for key in changed:
            self.waiting_guides.pop(key, None)
            self.dismissed_guides.pop(key, None)
            self._replace_guide(key, plans[key])
        if changed and self.current:
            entry = self.current.lookup_entry
            if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") in changed:
                self.current.lookup_entry = None
            self.current.refresh_guide()
        return changed

    def waiting_guide(self):
        """(key, name) of the newer version that waits for the guide in use. A guide no longer in use takes
        its waiting version at once."""
        for key in [key for key in self.waiting_guides if key != self.build_id]:
            self.take_website_guide(key)
        plan = self.waiting_guides.get(self.build_id)
        if plan is None or self.dismissed_guides.get(self.build_id) is plan:
            return None
        return self.build_id, plan.get("name") or self.build_id

    def put_off_website_guide(self, key):
        """Hide the offer for this waiting version; it still applies on the next start or another build."""
        if key in self.waiting_guides:
            self.dismissed_guides[key] = self.waiting_guides[key]

    def build_updated(self, key):
        """(changed, checked) of the build version on show: the website's release time of an official guide
        (or of the package's copy), the last save of a local plan; and for a website guide while the hourly check
        runs, when the website last answered for it (None before that)."""
        plan = self.bundled_plans.get(key)
        if plan is not None:
            stamp = self.website.guide_updated(key, plan)
            if stamp is None and self.package_plans.get(key) is plan:
                stamp = self.package_stamps.get(key)
            checked = self.website.guides_checked if self.website_enabled and key.startswith("editor-guide-") else None
            return stamp, checked
        return self.build_import_store.updated_at(key), None

    def _replace_guide(self, key, plan):
        """Register a newer version of an official guide. Ticks follow their lines by text within each phase, so
        an inserted or removed line does not move them onto another task."""
        old = next((build for build in self.companion.get("builds", ()) if build["id"] == key), None)
        self.bundled_plans[key] = plan
        self._register_editor_build(key, plan)
        new = next((build for build in self.companion.get("builds", ()) if build["id"] == key), None)
        if old is not None and new is not None and self.checklist_enabled:
            for ident, checked in carried_build_checks(old, new, self.checklist["checked"], self.language).items():
                if not self.check_item(ident, checked):
                    break

    def take_website_guide(self, key):
        """Switch to the waiting version of a guide."""
        plan = self.waiting_guides.pop(key, None)
        self.dismissed_guides.pop(key, None)
        if plan is None:
            return False
        self._replace_guide(key, plan)
        if self.current:
            entry = self.current.lookup_entry
            if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") == key:
                self.current.lookup_entry = None
            self.current.refresh_guide()
        return True

    def update_imported_build(self, key):
        self._register_editor_build(key, self.build_import_store.plans[key])
        if self.current:
            entry = self.current.lookup_entry
            if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") == key:
                self.current.lookup_entry = None
            self.current.refresh_guide()

    def confirm_delete_imported_build(self, key, parent):
        plan = self.build_import_store.plans.get(key)
        if not plan or key in self.bundled_plans:
            return False
        name = plan["name"]
        english = self.language == "en"
        title = "Delete local build" if english else "Lokalen Build löschen"
        prompt = f'Delete “{name}” from this device?' if english else f'„{name}“ lokal löschen?'
        if not self.ask(title, prompt, parent=parent, accept="Delete" if english else "Löschen", danger=True):
            return False
        try:
            return self.delete_imported_build(key)
        except OSError as error:
            self.inform(title, str(error), parent=parent)
            return False

    def delete_imported_build(self, key):
        if key in self.bundled_plans or not self.build_import_store.delete(key):
            return False
        self._forget_build(key)
        return True

    def _forget_build(self, key):
        """A build that is gone leaves the lists, the search and the open windows."""
        builds = self.companion.get("builds", [])
        builds[:] = [build for build in builds if build["id"] != key]
        sources = self.companion.get("sources", {})
        for ident in tuple(sources):
            if ident.startswith(f"{key}:"):
                del sources[ident]
        server.unregister_build(key)
        if not self.current:
            return
        entry = self.current.lookup_entry
        if entry and entry.category == "builds" and isinstance(entry.target, dict) and entry.target.get("id") == key:
            self.current.lookup_entry = None
        interface = self.build_import_interface
        if interface is not None and interface.window.winfo_exists():
            interface.build_deleted(key)
        self.sync_state()
        self.current.refresh_guide()

    def open_build_import_interface(self):
        """The Blueprint planner of the Runbook (also Ctrl+Shift+Alt+B): the reading view with its three tabs, the
        Build Import Interface as its editor."""
        self._open_build_import_interface(None)

    def open_build_in_blueprint(self, build_id, phase_id=None, section=None, *, target=None, tree_scope=None):
        """Open a Runbook build in the Blueprint planner at its phase; the guide's tree passes its path and node.

        Own builds open as themselves, shipped and website guides as a draft that saving in the editor copies.
        """
        if not self.allows("experimental"):
            return
        self.open_build_import_interface()
        interface = self.build_import_interface
        if interface is None:
            return
        if build_id not in (interface.key, interface.hud_source_key):
            if build_id in self.build_import_store.plans:
                plan, key, source = self.build_import_store.plans[build_id], build_id, None
            elif build_id in self.bundled_plans:
                plan, key, source = self.bundled_plans[build_id], None, build_id
            else:
                build = next((row for row in self.companion.get("builds", ()) if row.get("id") == build_id), None)
                if build is None:
                    return
                try:
                    plan = plan_from_guide(build, self.companion.get("sources", {}))
                except (KeyError, TypeError, ValueError) as error:
                    interface.error(error)
                    return
                key, source = None, build_id
            if not interface.discard():
                return
            interface.load(plan, key, hud_source_key=source)
        if phase_id is not None:
            interface.open_hud_section(phase_id, section, target, tree_scope)

    def _open_build_import_interface(self, _event):
        # Only "I open PoB before the game" sees the planner; every other level imports builds as files or codes.
        if not self.allows("experimental"):
            return "break"
        from poe2_blueprint_window import BlueprintWindow

        if self.build_import_interface is None or not self.build_import_interface.window.winfo_exists():
            self.build_import_interface = BlueprintWindow(self)
        elif self._misplaced(self.build_import_interface):
            self.build_import_interface = self.build_import_interface.moved()
        window = self.build_import_interface.window
        window.deiconify()
        window.lift()
        window.focus_force()
        return "break"

    @property
    def window_look(self):
        """What a window of its own is drawn in. One opened before the player changed it is built anew once it is
        asked for again."""
        return self.language, self.theme, self.font_style, self.text_size

    def quiet_docks(self, work):
        """Runs work without a tool built in it coming forward on the second monitor."""
        guide = self.current
        guide.docks_quiet = True
        try:
            return work()
        finally:
            guide.docks_quiet = False

    def _misplaced(self, tool):
        """A tool that is still open where the other mode had it: a window of its own, or a tab of the HUD."""
        return tool is not None and tool.window.winfo_exists() and is_docked(tool.window) != self.second_monitor_mode

    def _undock_tools(self):
        """The HUD leaves the second monitor: its tabs go, and with them the tools in them. A plan that is not saved
        moves to a window of its own."""
        if not self.second_monitor_mode:
            return
        plan = self.build_import_interface
        for tool in (self.crafting_window, self.market_window, self.lexicon_window, self.regex_window,
                     self.anoint_window, self.item_finder, self.atlas_planner,
                     getattr(getattr(self, "item_filter", None), "window", None)):
            if tool is not None and tool.window.winfo_exists() and is_docked(tool.window):
                tool.close()
        if plan is not None and plan.window.winfo_exists() and is_docked(plan.window):
            if plan.unsaved():
                self.prefs["second_monitor_mode"] = False  # the window it moves to is no tab any more
                self.build_import_interface = plan.moved()
            else:
                plan.close()

    def open_crafting_window(self):
        """The crafting workbench of the website as its own window; it keeps its item while the Runbook runs."""
        from poe2_crafting_window import CraftingWindow

        look, bench = self.window_look, self.crafting_window
        if (bench is not None and bench.window.winfo_exists()
                and (getattr(bench, "look", look) != look or self._misplaced(bench))):
            bench.close()
        if bench is None or not bench.window.winfo_exists():
            bench = self.crafting_window = CraftingWindow(self)
            bench.look = look
        window = bench.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def open_market_window(self, category=None, league=None):
        """The market as its own large window beside the HUD's market page, at that page's category and league."""
        from poe2_market_window import MarketWindow

        if self._misplaced(self.market_window):
            self.market_window.close()
        if self.market_window is None or not self.market_window.window.winfo_exists():
            self.market_window = MarketWindow(self, category, league)
        else:
            self.market_window.show(category, league)
        window = self.market_window.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def _restyle_market_window(self):
        if self.market_window is not None:
            self.market_window.restyle()

    def _restyle_price_check(self):
        """The open price checks in the options' zoom, text size, theme and font, with the same item and listings; the empty one
        waiting for the next check is built anew."""
        if self.price_spare is not None:
            self.price_spare.prepare()
        for window in tuple(self.price_windows):
            restyle = getattr(getattr(window, "trade_dialog", None), "restyle", None)
            if restyle is not None and window.winfo_exists():
                restyle()

    def open_lexicon_window(self, entry=None, place=None):
        """The Lexicon as its own large window beside the HUD's pages, at the article or the list of the HUD's page."""
        from poe2_lexicon_window import LexiconWindow

        if self._misplaced(self.lexicon_window):
            self.lexicon_window.close()
        if self.lexicon_window is None or not self.lexicon_window.window.winfo_exists():
            self.lexicon_window = LexiconWindow(self, GuideWindow, entry, place)
        else:
            self.lexicon_window.show(entry, place)
        window = self.lexicon_window.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def _restyle_lexicon_window(self):
        if self.lexicon_window is not None:
            self.lexicon_window.restyle()

    def open_regex_window(self):
        """The search text tool as its own large window beside the HUD's page, with the search the page shows."""
        from poe2_regex_window import RegexWindow

        if self._misplaced(self.regex_window):
            self.regex_window.close()
        if self.regex_window is None or not self.regex_window.window.winfo_exists():
            self.regex_window = RegexWindow(self)
        window = self.regex_window.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def open_anoint_window(self, stock=False):
        """Which liquid emotions put which notable on an amulet; stock: with those the Delirium tab was read for."""
        from poe2_anoint_window import FIND, OWN, AnointWindow

        if self._misplaced(self.anoint_window):
            self.anoint_window.close()
        if self.anoint_window is None or not self.anoint_window.window.winfo_exists():
            self.anoint_window = AnointWindow(self, OWN if stock else FIND)
        elif stock:
            self.anoint_window.show_stock()
        window = self.anoint_window.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def _restyle_anoint_window(self):
        if self.anoint_window is not None:
            self.anoint_window.restyle()

    def open_item_finder(self, search=None, lost=None):
        """The Item-Finder; one that is open already comes to the front as it is, or with the search of the small one in the
        price check (poe2_item_finder_mini) and what it goes without."""
        from poe2_item_finder_window import ItemFinder

        if self._misplaced(self.item_finder):
            self.item_finder.close()
        if self.item_finder is None or not self.item_finder.window.winfo_exists():
            self.item_finder = ItemFinder(self)
        if search is not None:
            self.item_finder.reopen(search, lost)
        window = self.item_finder.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def _restyle_item_finder(self):
        if self.item_finder is not None:
            self.item_finder.restyle()

    def _restyle_regex_window(self):
        if self.regex_window is not None:
            self.regex_window.restyle()

    def show_in_hud(self, work, *, search=False):
        """A large window's way to a page of the HUD: it shows itself, work(guide) opens the page (search: one of the
        search's own) and the HUD comes in front."""
        self._expand_hud()
        if not self.visible:
            self.toggle_visibility()
        guide = self.current
        if guide.content_hidden:
            guide.toggle_content()
        guide.leave_tool()
        if search:
            guide.select_guide_section("lookup")
        work(guide)
        if self.hud_visible:
            guide.window.lift()

    def open_atlas_planner(self, panel):
        """The Atlas planner as its own window. It shares the Endgame reader's state: what it sets, the reader shows
        at once and stores with the own tree."""
        from poe2_atlas_planner import AtlasPlannerWindow

        state, look = panel.atlas_state(), self.window_look
        planner = self.atlas_planner
        if (planner is not None and planner.window.winfo_exists()
                and (planner.state is not state or getattr(planner, "look", look) != look
                     or self._misplaced(planner))):
            planner.close()
            planner = None
        if planner is None or not planner.window.winfo_exists():
            self.atlas_planner = AtlasPlannerWindow(self, state, panel.save_atlas_state, resolve=panel.atlas_link)
            self.atlas_planner.look = look
        window = self.atlas_planner.window
        window.deiconify()
        window.lift()
        window.focus_force()

    def _restyle_build_import_interface(self):
        """An open Blueprint planner follows theme, font and language, keeping its draft."""
        interface = self.build_import_interface
        if interface is not None and interface.window.winfo_exists():
            self.build_import_interface = interface.restyle()

    def _register_editor_build(self, key, plan):
        build = guide_build(key, plan)
        builds = self.companion.setdefault("builds", [])
        index = next((i for i, row in enumerate(builds) if row["id"] == key), len(builds))
        builds[index:index + 1] = [build]
        sources = guide_sources(plan)
        stages = [build, *build["stages"]]
        for stage in stages:
            verified = []
            for ident in stage["sources"]:
                source = sources.get(ident.removeprefix(f"{key}:"))
                if isinstance(source, dict) and all(isinstance(source.get(field), str) for field in ("url", "label")):
                    if source["url"].startswith(("https://", "http://")):
                        self.companion.setdefault("sources", {})[ident] = source
                        verified.append(ident)
            stage["sources"] = verified
        server.register_builds((key,))

    def show_build_guide(self, key, phase_id=None, *, gear_slot=None, topic=None):
        # Each of these steps drew the page of its own: up to four of them until the one asked for (24.12.2026).
        with self.current.drawn_once():
            if not self.select_build(key):
                return
            self.open_module("builds", show=False)
            panel = self.current.companion
            stage = phase_id or ""
            panel.show_build(key)
            if gear_slot and stage:
                context = ("build", key, stage)
                panel.gear_selection[context] = gear_slot
                topic = "craft"
            if topic:
                panel.build_topic = topic
            if panel.stage_id != stage or topic:
                panel._pick_stage(stage)
        if not self.visible:
            self.toggle_visibility()

    def import_build(self):
        """Build importieren reads everything the Blueprint planner reads, for every experience level."""
        source = self.ask_build_source()
        if source is None:
            return
        from poe2_blueprint import short_link_key

        link = short_link_key(source[1]) if source[0] == "code" else None
        unknown = self.unknown_guide(*source)
        if unknown or link:
            self.current.flash("Looking for the build …" if self.language == "en" else "Build wird gesucht …")
        if unknown:
            self.fetch_new_guides(lambda: self._import_build(source))
        elif link:
            self.fetch_link_page(link, lambda page: self._import_build(source, page))
        else:
            self._import_build(source)

    def fetch_link_page(self, link, done):
        """Ask for the page of a short link beside the Tk loop, then call done(page): the website may take seconds, and
        the HUD goes on meanwhile."""
        from poe2_blueprint import fetch_short_link

        found = []
        Thread(target=lambda: found.append(fetch_short_link(link)), name="build-short-link", daemon=True).start()

        def wait():
            if self.closed:
                return
            if found:
                done(found[0])
            else:
                self.root.after(60, wait)

        self.root.after(60, wait)

    def _import_build(self, source, page=None):
        first, error = self.take_build(*source, page=page)
        if error is not None:
            english = self.language == "en"
            words = import_problem(*source, error)[english] if first is None else (
                "Not every build of the file could be read." if english else "Nicht jeder Build der Datei war lesbar.")
            if source[0] == "file" and not english:
                words = f"{words}\n\n{error}"  # the reader names the broken part; it speaks German only
            self.inform("Import build" if english else "Build importieren", words, parent=self.current.window)
        if first:
            self.show_build_guide(first)

    def unknown_guide(self, kind, value):
        """Whether a pasted text is the page of a guide on buildschmiede.de that the Runbook does not know yet: the
        website may have it since the last hourly check."""
        return (kind == "code" and self.website_enabled and bool(guide_address(value))
                and known_guide(value, self.companion.get("builds", ())) is None)

    def fetch_new_guides(self, done):
        """Ask buildschmiede.de for new guides in the background, then call done(). The pasted address itself is never
        opened: the check has its own host, sizes and time limits (poe2_website_content)."""
        worker = self.website.refresh_guides_in_background()

        def wait():
            if self.closed:
                return
            if worker.is_alive():
                self.root.after(100, wait)
                return
            self.apply_website_guides()
            done()

        self.root.after(50, wait)

    def take_build(self, kind, value, *, parent=None, page=None):
        """Read a pasted link or code ("code") or a file ("file") and save it among the Runbook's builds: (id of the
        first build or None, error or None). The import of the HUD and the one on the options' Builds page share it.
        `page`: a short link's page asked for beforehand (poe2_blueprint.fetch_short_link)."""
        first = known_guide(value, self.companion.get("builds", ())) if kind == "code" else None
        if first:
            return first, None
        try:
            plans = import_plans(value) if kind == "file" else (
                import_text(value, page=page) if page else import_text(value))
            plans = self.with_planner_gems(plans, parent=parent)
            if parent is not None and not parent.winfo_exists():
                return None, None  # its window closed while it asked for the gems: that was a no
            for plan in plans:
                key = next((key for key, saved in self.build_import_store.plans.items() if saved == plan), None)
                if key is None:
                    guide_build("check", plan)  # a damaged plan fails here, not at every start once it is saved
                    try:
                        key = self.build_import_store.save(plan, origin="imported")
                    except OSError as error:
                        raise ContentError(f"Speichern fehlgeschlagen: {error}", reason="save") from error
                self._register_editor_build(key, self.build_import_store.plans[key])
                first = first or key
        except (OSError, ValueError) as error:
            return first, error
        except Exception:
            # A damaged file meets a reader that expects another kind of value.
            logging.exception("Build konnte nicht gelesen werden.")
            return first, ContentError("Die Angaben im Build sind beschädigt.")
        return first, None

    def convert_build_to_pob(self, parent=None):
        """PoB2 converter: a build file or code in, a Path of Building 2 code out on the clipboard. Nothing is saved
        among the Runbook's builds. Returns the conversion (also kept for the converter page) or None."""
        from poe2_pob_export import pob_export

        english = self.language == "en"
        title = "PoB2 converter" if english else "PoB2-Konverter"
        parent = parent or self.current.window
        source = self.ask_build_source(title=title, accept="Convert" if english else "Umwandeln", message=(
            "Paste a poe.ninja or PoB2 code, a Blueprint code or a Schmiedeplan short link, or choose a file: "
            "Mobalytics ZIP, PoE2 build, Buildschmiede JSON or PoB2 XML." if english else
            "Füge einen poe.ninja- oder PoB2-Code, einen Blueprint-Code oder einen Kurzlink aus dem Schmiedeplan ein "
            "oder wähle eine Datei: Mobalytics-ZIP, PoE2-Build, Buildschmiede-JSON oder PoB2-XML."))
        if source is None:
            return None
        kind, value = source
        try:
            plans = self.with_planner_gems(import_plans(value) if kind == "file" else import_text(value))
            conversion = pob_export(plans)
        except (OSError, ValueError) as error:
            self.inform(title, str(error), parent=parent)
            return None
        conversion["name"] = " · ".join(plan.get("name") or "Build" for plan in plans)
        self.pob_conversion = conversion
        self.copy_pob_code(parent)
        return conversion

    def copy_pob_code(self, parent=None):
        english = self.language == "en"
        try:
            window = (parent or self.current.window).winfo_toplevel()
            window.clipboard_clear()
            window.clipboard_append(self.pob_conversion["code"])
        except tk.TclError:
            self.current.flash("Could not copy." if english else "Kopieren fehlgeschlagen.")
            return
        self.current.flash("PoB2 code copied. In PoB2: Import/Export Build › Import from code." if english else
                           "PoB2-Code kopiert. In PoB2: Import/Export Build › Import from code.")

    def save_pob_file(self, parent=None):
        """The last conversion as a PoB2 build file, by default in PoB2's own build folder where its list shows it."""
        conversion = self.pob_conversion
        english = self.language == "en"
        folder = Path.home() / "Documents" / "Path of Building (PoE2)" / "Builds"
        name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", conversion["name"]).split()).strip(" .")[:80] or "Build"
        path = filedialog.asksaveasfilename(
            parent=parent or self.current.window, title="Save as PoB2 file" if english else "Als PoB2-Datei speichern",
            initialdir=str(folder) if folder.is_dir() else None, initialfile=name + ".xml", defaultextension=".xml",
            filetypes=[("Path of Building 2", "*.xml"), ("All files" if english else "Alle Dateien", "*")])
        if not path:
            return
        try:
            Path(path).write_bytes(conversion["xml"])
        except OSError as error:
            self.inform("Save as PoB2 file" if english else "Als PoB2-Datei speichern", str(error), parent=parent)
            return
        self.current.flash(f"Saved: {Path(path).name}" if english else f"Gespeichert: {Path(path).name}")

    def with_planner_gems(self, plans, *, parent=None):
        """A PoB2 code without gems, as poe.ninja exports its characters, takes them from a Build Planner file."""
        from poe2_build_interchange import PLANNER_GEMS_PROMPT, needs_planner_gems, planner_gems

        if not needs_planner_gems(plans):
            return plans
        english = self.language == "en"
        title, message, accept, dialog = PLANNER_GEMS_PROMPT["en" if english else "de"]
        parent = parent or self.current.window
        if self.show_prompt(title, message, parent=parent, accept=accept,
                            cancel="Cancel" if english else "Abbrechen").result is not True:
            return plans
        path = filedialog.askopenfilename(parent=parent, title=dialog, filetypes=[
            ("Build Planner", "*.build *.zip"), ("All files" if english else "Alle Dateien", "*")])
        return [planner_gems(plans[0], path)] if path else plans

    def ask_build_source(self, *, title=None, message=None, accept=None, parent=None, guides=None):
        """("code", text) for a pasted Blueprint code, short link or PoB2 code, ("file", path) for a build file. guides:
        whether a copied address of a guide is filled in, by itself only without a title of its own."""
        parent = parent or self.current.window
        english = self.language == "en"
        # The converter names its own title; a guide's page holds nothing it could turn into a code.
        pasted = self.copied_build(parent, guides=title is None if guides is None else guides)
        title = title or ("Import build" if english else "Build importieren")

        prompt = self.show_prompt(title, message or (
            "Paste the link of a build on buildschmiede.de, a Blueprint code, a Schmiedeplan short link or a PoB2 "
            "export code. Files work too: Buildschmiede JSON, PoE2 build, Mobalytics ZIP and PoB2 XML." if english else
            "Füge den Link eines Builds auf buildschmiede.de ein, einen Blueprint-Code, einen Kurzlink aus dem "
            "Schmiedeplan oder einen PoB2-Exportcode. Dateien gehen auch: Buildschmiede-JSON, PoE2-Build, "
            "Mobalytics-ZIP und PoB2-XML."),
            parent=parent, fields=(("Link or code" if english else "Link oder Code", pasted),),
            accept=accept or ("Import" if english else "Importieren"), cancel="Cancel" if english else "Abbrechen",
            extra="Choose file …" if english else "Datei wählen …", width=540, wait=False)
        prompt.validate = lambda: bool(prompt.entries[0].get().strip())
        prompt.wait_window(prompt)
        if prompt.result == "extra":
            path = self.choose_build_file(parent, title)
            return ("file", path) if path else None
        if prompt.result:
            return "code", prompt.result[0]
        return None

    def copied_text(self, parent):
        try:
            return parent.clipboard_get().strip()
        except tk.TclError:
            return ""

    def copied_build(self, parent, *, guides=True):
        """The clipboard's text if it is a build code or a link to a build, else "". `guides`: also the page of a guide
        on buildschmiede.de."""
        from poe2_blueprint import is_code, short_link_key

        clipboard = self.copied_text(parent)
        if is_code(clipboard) or short_link_key(clipboard) or guides and guide_address(clipboard):
            return clipboard
        return copied_code(clipboard)

    def choose_build_file(self, parent, title):
        english = self.language == "en"
        return filedialog.askopenfilename(
            parent=parent, title=title,
            filetypes=[("Build files" if english else "Build-Dateien",
                        "*.json *.build *.zip *.xml *.pob *.pob2 *.txt"),
                       ("Buildschmiede JSON", "*.json"), ("PoE2 / Mobalytics", "*.build *.zip"),
                       ("Path of Building 2", "*.xml *.txt *.pob *.pob2"),
                       ("All files" if english else "Alle Dateien", "*")])

    def sync_state(self):
        previous_default = self.state["guideMode"]
        self.state = self.story_state(server.load_state())
        previous_run = self.checklist["character"], self.checklist["runId"]
        self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        if previous_run != (self.checklist["character"], self.checklist["runId"]):
            self.earlier_runs_changed()
        if self.state["guideMode"] != previous_default:
            self.mode = self.state["guideMode"]
            self._initialize_detailed_zoom()
            if self.live_tracker_for_area(self.state.get("progress", {}).get("currentAct", "")):
                self._close_auto_boss()
            self._sync_campaign_view_settings()
            self.current._draw_header()
        previous_build = self.build_id
        self.build_id = self.state.get("guideBuild", self.build_id)
        if self.experience_level == "first_steps" and self.build_id != previous_build:
            self.current.refresh_experience()
        self._follow_location()
        self.current.update(self.state)
        self._refresh_speedrun_hud()
        if self.settings_open() and hasattr(self.settings, "sync_build"):
            self.settings.refresh_manual_level()
            self.settings.sync_build()

    def update(self):
        self.update_job = None
        try:
            self.sync_state()
            self._sync_automatic_collapse()
            self.current.sync_lock_reminder()
            self.current.sync_guide_update()
        finally:
            if not self.closed:
                self.update_job = self.root.after(500, self.update)

    def _stream_hud(self):
        """Hand the HUD and the Runbook's windows over the game to the OBS browser source /hud-overlay.html while
        the page asks for them."""
        self.stream_job = None
        if self.closed:
            return
        delay = hud_stream.IDLE_MS
        if hud_stream.STREAM.wanted():
            timer = self.speedrun_hud
            delay = hud_stream.STREAM.pace = (
                hud_stream.TIMER_MS if timer is not None and timer.running else hud_stream.FRAME_MS)
            try:
                hud_stream.STREAM.publish(*self._stream_frame())
            except (OSError, tk.TclError):
                logging.debug("HUD-Bild für OBS nicht lesbar", exc_info=True)
                hud_stream.STREAM.publish(None, ())
            except Exception as error:  # noqa: BLE001 - one bad frame must not end the stream until the next start
                # Logged once per kind of error, not ten times a second (Fabi's OBS test of 19.12.2026 ended here).
                if getattr(self, "stream_error", None) != repr(error):
                    self.stream_error = repr(error)
                    logging.exception("HUD-Bild für OBS: Fenster nicht lesbar")
                hud_stream.STREAM.publish(None, ())
        self.stream_job = self.root.after(delay, self._stream_hud)

    def _stream_frame(self):
        """(monitor, windows) for the OBS page: every Runbook window shown on the HUD's monitor, bottom to top.

        Besides the HUD these are the windows over the game: price check, Well of Souls, item filter, rune book
        and stash value prices, tooltips and everything else the Runbook shows there (on Dom's stream of 18.12.2026
        the viewers saw the HUD, but not his price check). A window is (key, rect, layers). Each window is read on its
        own, so the stream never holds the screen below it. With the HUD hidden, the monitor of the lowest window; the speedrun
        timer stays open then and may stand on another screen than the game, so it only counts when it is alone.
        """
        guide, native = self.current, self.native
        capture = getattr(native, "window_pixels", None)
        if guide is None or capture is None:
            return None, ()
        translucent = tuple(sorted(self.translucent_colors().items()))
        hud = self._stream_hud_layers(guide, capture, translucent)
        monitor = native.display_bounds(guide.window) if hud else None
        timer = getattr(self.speedrun_hud, "window", None)
        shots = []
        for window in self._stream_toplevels(guide):
            if window is guide.window:
                if hud:
                    shots.append((window, None, None, None))
                continue
            try:
                alpha = native.window_alpha(window)
                # Practically invisible windows only catch clicks (ClickTargets): nothing to see, nothing to read.
                shot = capture(window, content=True) if alpha >= hud_stream.MIN_ALPHA else None
                bounds = (monitor or native.display_bounds(window)) if shot else None
            except (OSError, tk.TclError):
                logging.debug("Fenster %s für OBS nicht lesbar", window, exc_info=True)
                continue
            if shot:
                shots.append((window, shot, alpha, bounds))
        if monitor is None and shots:
            monitor = next((bounds for window, _, _, bounds in shots if window is not timer), shots[0][3])
        windows = []

        def add(key, shot, alpha):
            x, y, width, height = shot[:4]
            left, top, right, bottom = monitor
            if x < right and x + width > left and y < bottom and y + height > top:
                windows.append((key, shot[:4], ((*shot, alpha, translucent),)))

        page, price = self._stream_trade_site() if monitor else (None, None)
        if page and price is None:
            add(hud_stream.TRADE, page, 255)
        for window, shot, alpha, _ in shots:
            if shot is None:
                windows.append((hud_stream.HUD, hud[-1][:4], hud))
                continue
            if page and window is price:
                add(hud_stream.TRADE, page, 255)
            add(str(window), shot, alpha)
        if hud and not any(key == hud_stream.HUD for key, _, _ in windows):
            windows.insert(0, (hud_stream.HUD, hud[-1][:4], hud))
        return monitor, windows

    def _stream_trade_site(self):
        """(picture, the price check it lies below) of the Trade site's window for the OBS page, (None, None) without
        one. Only where the player switched it on: viewers read the account name there."""
        shown = self.prefs.get(hud_stream.TRADE_PREF) is True and trade_panel_on_stream(self)
        if not shown and self.trade_shots is None:
            return None, None
        if self.trade_shots is None:
            self.trade_shots = hud_stream.PageShots(self.native.page_pixels)
        handle, price = shown or (None, None)
        shot = self.trade_shots.latest(handle)
        rect = shot and self.native.client_area(handle)
        # Its picture is a moment old: it goes where the window stands now, one of another size waits for the next.
        return ((*rect, shot[4]), price) if rect and rect[2:] == shot[2:4] else (None, None)

    def _stream_hud_layers(self, guide, capture, translucent):
        """The HUD's layers: translucent backdrops first, then the HUD window. None while the HUD is hidden."""
        if guide.window.state() == "withdrawn" or not guide.window.winfo_viewable():
            return None
        layers = []
        # Both backdrops lie directly below the HUD, the card backdrop above the menu backdrop.
        for name in ("menu", "cards"):
            state, backdrop = guide.backdrop_states.get(name), guide.backdrops.get(name)
            if state and backdrop and backdrop[0].winfo_viewable():
                shot = capture(backdrop[0])
                if shot:
                    layers.append((*shot, state[1]))
        shot = capture(guide.window)
        if not shot:
            return None
        keyed = (self.color_key or self.mirrored_background) and not guide.desktop_mode
        alpha = self.overlay_alpha() if keyed else 255
        layers.append((*shot, alpha, translucent))
        return layers

    def _stream_toplevels(self, guide):
        """The Runbook's windows on screen from bottom to top, the HUD's backdrops left out (they are its layers)."""
        backdrops = {str(entry[0]) for entry in guide.backdrops.values() if entry}
        try:
            # Tk 9 (Python 3.14 on Windows) hands the paths over as Tcl_Obj, which Python can neither hash nor
            # compare with a string: as such the stream stopped on Fabi's PC on 19.12.2026 (Tk 8.6 gives strings).
            names = [str(name) for name in self.root.tk.splitlist(self.root.tk.call("wm", "stackorder", self.root))]
        except tk.TclError:
            names = ()
        for name in names:
            if name in backdrops or name == str(self.root):
                continue
            try:
                window = self.root.nametowidget(name)
            except (KeyError, tk.TclError):
                continue
            if window is guide.window or window.winfo_viewable():
                yield window

    def poll_hotkeys(self):
        self.hotkey_job = None
        try:
            if self.native and self.native.recovery_requested():
                self.recover()
            for command in self.native.requested_commands() if self.native else ():
                if command == "settings":
                    self.open_settings()
                elif command == "quit":
                    self.close()  # the Blueprint planner may still ask about unsaved changes
            if self.closed:
                return
            while True:
                action = self.hotkeys.get_nowait()
                if isinstance(action, tuple):
                    owner, delta = action
                    if (self.hud_visible and owner is self.current
                            and (self.second_monitor_mode or (self.click_through and not self.locked_mouse_passthrough))):
                        owner.scroll_by(delta)
                    continue
                if not self._allows_hotkey(action):
                    continue
                if self.hotkey_capture is not None and option_action(action) in self.keys:
                    # A hotkey field in the options has focus: the key goes into the field, its action rests.
                    self.hotkey_capture(self.keys[option_action(action)])
                    continue
                if action == 1:
                    self.visibility_key()
                elif action == 2:
                    self.toggle_click_mode()
                elif action == 3:
                    self.close()
                    if self.closed:
                        return
                elif action == 4:
                    self.recover()
                elif action == 5:
                    self.control_timer("toggle")
                elif action == 6:
                    self.control_timer("reset")
                elif action == 7:
                    self.control_boss_timer()
                elif action == 8:
                    self.open_settings()
                elif action == 9 and self.hud_visible:
                    self.current.toggle_content()
                elif action == 9 and self.hud_bubble_visible:
                    self._expand_hud()
                elif action == BUBBLE_ACTION and self.welcome is None:
                    self.toggle_hud_bubble()
                elif action == 10:
                    self.open_lookup()
                elif action == SEARCH_FOCUS_ACTION:
                    self.focus_search()
                elif action == 11:
                    self.toggle_mode()
                elif action == 12 and not self.second_monitor_mode:  # that window is never locked
                    enabled = self.prefs.get("mouse_passthrough_when_locked") is not True
                    self.set_locked_mouse_passthrough(enabled)
                    labels = ("Mausdurchlässigkeit aus", "Mausdurchlässigkeit an") if self.language != "en" else (
                        "Mouse passthrough off", "Mouse passthrough on")
                    self.current.flash(labels[enabled])
                elif action in (ITEM_CHECK_ACTION, SECOND_RUNBOOK_ACTION) and self.welcome is None:
                    # No game to copy an item from: the native layer sends ITEM_COPY_ACTION else.
                    if (self.native and getattr(self.native, "runeshape_reading", False)
                            and runbook_key_does_all(self)):
                        self._runeshape_reader().runbook_key_elsewhere()
                    else:
                        self.current._open_market_item_check()
                elif action == ITEM_COPY_ACTION and self.welcome is None:
                    if runbook_key_does_all(self):
                        self.runbook_key()
                    else:
                        self.check_hovered_item()
                elif action == PRICE_CLOSE_ACTION:
                    self.close_price_window()
                elif action == RUNESHAPE_ACTION and self.welcome is None:
                    self.read_runeshape_book()
                elif action == ITEM_FILTER_ACTION and self.welcome is None:
                    self.item_filter_key()
                elif action == 14:
                    self.open_lookup("market", subcategory="")
                elif action in (15, 16):
                    self._open_hotkey_tab("endgame" if action == 15 else "build")
                elif action == 17 and self.hud_visible:
                    self.current._search_back()
                elif action == 18 and self.welcome is None:
                    self.set_second_monitor_mode(not self.second_monitor_mode)
        except queue.Empty:
            pass
        except (OSError, tk.TclError):
            logging.exception("Runbook-Tastenkürzel fehlgeschlagen.")
        finally:
            # Whatever went wrong with one key, the next ones act: without the next round all keys were dead until a
            # restart (30.12.2026).
            if not self.closed:
                self.hotkey_job = self.root.after(35, self.poll_hotkeys)

    def check_hovered_item(self, on_item=None):
        """Let the game copy the item under the mouse and open it in "Item prüfen" (or hand it to on_item, without an
        item when the game copied none). Without a copy counter (X11) an unchanged clipboard counts as nothing
        copied: the same item copied twice in a row looks just like a copy the game missed."""
        self.drop_item_copy()  # pressed again while waiting: the new press starts over, its copy must not wait in vain
        # The game was in front: the price window that opens hands the keyboard back to it when it closes.
        self.price_from_game = True
        # The clipboard stays untouched: its copy counter (or its text) tells the fresh copy apart.
        sequence = self.native.clipboard_sequence()
        previous = self._clipboard_text()
        self.native.allow_item_copy()
        self._await_copied_item(sequence, previous, time.monotonic() + 1, on_item)

    def drop_item_copy(self):
        """Nobody waits any more for the item of the last check."""
        if self.item_copy_job is not None:
            self.root.after_cancel(self.item_copy_job)
            self.item_copy_job = None

    def _clipboard_text(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ""

    def _await_copied_item(self, sequence, previous, deadline, on_item=None):
        self.item_copy_job = None
        copied = copied_text(sequence, self.native.clipboard_sequence, self._clipboard_text, previous)
        if copied is not None:
            # The game wrote it in its own language: Trade links open on that language's site (poe2_trade_site).
            note_copied_item(self, copied)
            (on_item or self.current._open_market_item_check)(copied)
            return
        now = time.monotonic()
        # Past the first second the wait goes on while the keys are still held or the item may still arrive.
        busy = getattr(self.native, "item_copy_busy", None)
        if now < deadline or (now < deadline + ITEM_COPY_WAIT + ITEM_COPY_ANSWER_WAIT
                              and callable(busy) and busy() is True):
            self.item_copy_job = self.root.after(
                ITEM_COPY_POLL_TEXT if sequence is None else ITEM_COPY_POLL,
                lambda: self._await_copied_item(sequence, previous, deadline, on_item))
        elif on_item is not None:
            on_item()
        else:
            # Nothing copied: "Item prüfen" waits empty and says so. The item still in the clipboard or in an open
            # price window is the one before and does not show as this one (HotteMaxx, 20.12.2026). Where the keys
            # were held for too long it says that (26.12.2026).
            failure = getattr(self.native, "item_copy_failure", None)
            failure = failure() if callable(failure) else None
            if failure == "went_on":
                # The player clicks, writes or walks by now: a note, no window that takes the keyboard.
                self._runeshape_reader().no_item()
                return
            from poe2_runeshape_ui import after_controller

            pad = failure is None and after_controller(self)
            self.current._open_market_item_check(missed="held" if failure == "held" else "controller" if pad else True)

    def _browser(self):
        if self.browser is None:
            from poe2_browser_window import Browser

            self.browser = Browser(self.directory, self.native)
            self.browser_page = BrowserPage(self, self.browser)
        return self.browser

    def item_filter_key(self):
        """Itemfilter: FilterBlade as a page of the HUD, a second press leads back. Its own window where the HUD has no
        place for it now, or while it is large."""
        browser = self._browser()
        page = self.browser_page
        if not page.possible() or page.large and browser.running():
            page.window("toggle")
        elif page_open(self.current) and not self.current.content_hidden:
            page.leave()
        else:
            page.open()

    def open_item_filter(self):
        self._browser()
        if self.browser_page.possible():
            self.browser_page.open()
        else:
            self.show_item_filter_window()

    def show_item_filter_window(self):
        self._browser()
        self.browser_page.window("show")

    def _start_item_filter(self):
        """A new FilterBlade export or sync gets the player's own filter rules again, in the background."""
        if not self.closed:
            from poe2_item_filter_ui import start

            start(self)

    def _runeshape_reader(self):
        if self.runeshape is None:
            from poe2_runeshape_ui import RuneshapeReader

            self.runeshape = RuneshapeReader(self)
        return self.runeshape

    def read_runeshape_book(self):
        """Runenbuch-Preise: one reading of the open book per press, its prices beside it, or the overview."""
        self._runeshape_reader().press()

    def runbook_key(self):
        """The Runbook key in game: the item under the mouse is copied, then the book, the Well of Souls, the Ritual
        window or the stash tab is read; an item wins (poe2_runeshape_ui.RuneshapeReader.runbook_key). Only a new copy
        is an item: over the book the item copied last must not open again in place of the note."""
        self._runeshape_reader().runbook_key(self.check_hovered_item)

    def track_price_window(self, window):
        """A price window opened: while one is open, Escape closes the newest, also with the game in front, and B
        does on a controller."""
        self.price_windows.append(window)
        bind_split(window, "<Destroy>", lambda event: self._price_window_gone(event, window))
        if self.native and hasattr(self.native, "set_price_close"):
            self.native.set_price_close(True)

    def close_price_window(self):
        while self.price_windows:
            window = self.price_windows[-1]
            if window.winfo_exists():
                dialog = getattr(window, "trade_dialog", None)
                # step_back: what is open in the price check closes first (poe2_item_finder_mini).
                (getattr(dialog, "step_back", None) or getattr(dialog, "close", window.destroy))()
                return
            self.price_windows.pop()

    def price_window_closed(self):
        """A price window that held the keyboard closed. Windows hands the keyboard to the HUD then, and the next
        item check would find the Runbook in front instead of the game: an item from the game gives it back."""
        if self.price_from_game:
            self.price_return = True

    def price_keyboard_back(self):
        """A price window that held the keyboard gave way to one that takes none (the notice): an item from the game
        gives the keyboard back at once."""
        if self.price_from_game and self.native and hasattr(self.native, "return_to_game"):
            self.native.return_to_game()

    def _price_window_gone(self, event, window):
        if event.widget is not window:
            return
        if window in self.price_windows:
            self.price_windows.remove(window)
        if not self.price_windows and not self.closed and self.price_settle_job is None:
            # The detailed view replaces a small one in the same step: only a check that really ended counts.
            self.price_settle_job = self.root.after_idle(self._price_windows_settled)

    def _price_windows_settled(self):
        self.price_settle_job = None
        if self.price_windows or self.closed:
            return
        native = self.native
        if native and hasattr(native, "set_price_close"):
            native.set_price_close(False)
            if self.price_return:
                native.return_to_game()
        # A note that closed as the next item check began (poe2_runeshape_ui._look_over): that one is from the game.
        self.price_from_game, self.price_return = self.item_copy_job is not None, False
        if self.price_spare is not None:
            self.price_spare.prepare()

    def _open_hotkey_tab(self, section):
        if self.welcome is not None:
            return
        self._expand_hud()
        if not self.current.section_available(section):
            english = self.language == "en"
            name, page = {"endgame": (("Der Atlas", "The Atlas"), "reiter"),
                          "build": (("Der Build-Guide", "The build guide"), "builds")}[section]
            place = SETTINGS_TABS[page][english]
            self.current.flash(f"{name[english]} is hidden. Switch it on under Settings › {place}." if english else
                               f"{name[english]} ist ausgeblendet. Einschalten: Optionen › {place}.")
            return
        if not self.hud_visible:
            self.toggle_visibility()
        if self.current.content_hidden:
            self.current.toggle_content()
        self.current._activate_hud_tab(section)

    def open_lookup(self, category=None, *, subcategory=None, entry=None):
        if self.welcome is not None:
            return
        self._expand_hud()
        if not self.visible or (category is not None and not self.hud_visible):
            self.toggle_visibility()
        guide = self.current
        if guide.content_hidden:
            guide.toggle_content()
        guide.leave_tool()
        guide._remember_lookup_launch()
        guide.select_guide_section("lookup")
        if category is not None:
            guide._set_lookup(category, subcategory=subcategory, entry=entry)
        if self.hud_visible:
            if category is not None:
                guide.window.lift()
            guide.lookup_input.focus_force()

    def focus_search(self):
        """Hotkey: open the search with the cursor in its field, ready to type.

        A locked HUD takes no keyboard input. The hotkey unlocks it and locks it again as soon as the
        Runbook loses the focus, for example when the player clicks back into the game.
        """
        if self.welcome is not None:
            return
        self.open_lookup()
        guide = self.current
        if self.click_through and not self.second_monitor_mode and not guide.desktop_mode:
            self.set_click_mode(False)
            if not self.click_through:
                self._watch_search_focus(time.monotonic() + SEARCH_FOCUS_GRACE_S, seen=False)
        guide.window.focus_force()
        guide.lookup_input.focus_force()
        guide.lookup_input.select_range(0, "end")
        guide.lookup_input.icursor("end")

    def _watch_search_focus(self, deadline, *, seen):
        """Lock the HUD again once the Runbook loses the focus the search hotkey gave it."""
        if self.search_focus_job is not None:
            self.root.after_cancel(self.search_focus_job)
        self.search_focus_job = None
        if self.closed or self.click_through:
            return  # closed, or the player locked the HUD in the meantime
        try:
            focused = self.root.focus_get() is not None
        except (KeyError, tk.TclError):
            focused = False  # focus inside a widget that is just being destroyed
        if focused or (not seen and time.monotonic() < deadline):
            self.search_focus_job = self.root.after(
                SEARCH_FOCUS_CHECK_MS, lambda: self._watch_search_focus(deadline, seen=seen or focused))
            return
        self.set_click_mode(True)

    def toggle_click_mode(self):
        if not self.second_monitor_mode:
            self.set_click_mode(not self.click_through)

    @property
    def locked_mouse_passthrough(self):
        return bool(self.native and self.click_through and self.prefs.get("mouse_passthrough_when_locked") is True)

    def set_locked_mouse_passthrough(self, enabled):
        self.save_preferences(mouse_passthrough_when_locked=enabled)
        if self.settings_open() and hasattr(self.settings, "sync_mouse_passthrough"):
            self.settings.sync_mouse_passthrough()
        if self.hud_visible:
            self.current.set_click_mode(self.click_through)
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
        self.term_tips.hide()

    def set_click_mode(self, enabled):
        old_mode = self.click_through
        unlocked_at = getattr(self, "hud_unlocked_at", None)
        self.click_through = enabled
        try:
            if self.hud_visible:
                if self.locked_mouse_passthrough:
                    self.term_tips.hide()
                self.current.set_click_mode(enabled)
                if not enabled and self.color_key and not self.settings_visible() and not self.current.lookup_dialog:
                    self.current.window.focus_force()
        except (OSError, tk.TclError):
            self.click_through = old_mode
            self.hud_unlocked_at = unlocked_at
            self.current._draw_header()
            logging.exception("Klickmodus konnte nicht gesetzt werden. Vorgabe: %s", enabled)
            self.current.flash("F9 nicht übernommen · Strg+Umschalt+F9 setzt Bedienung zurück.")
            return
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()

    @property
    def hud_minimized(self):
        """The HUD is folded into its round Runbook button. Not in second-screen mode: that window has its own taskbar
        button to minimise it."""
        return self.minimized_at is not None and not self.second_monitor_mode

    @property
    def hud_visible(self):
        return self.visible and not self.auto_hidden_for_context and self.welcome is None and not self.hud_minimized

    @property
    def hud_bubble_visible(self):
        return self.visible and not self.auto_hidden_for_context and self.welcome is None and self.hud_minimized

    def _sync_hud_visibility(self):
        if self.hud_visible:
            if self.current.window.state() == "withdrawn":
                self.current.enter()
        elif self.current.window.state() != "withdrawn":
            self.term_tips.hide()
            self.current.leave()
        self._sync_hud_bubble()
        self._refresh_speedrun_hud()
        self._modern_note_due()

    def _sync_hud_bubble(self):
        if self.hud_bubble_visible:
            if self.hud_bubble is None:
                self.hud_bubble = HudBubble(self)
            self.hud_bubble.show(self.minimized_at)
        elif self.hud_bubble is not None:
            self.hud_bubble.hide()

    def set_hud_minimized(self, position):
        """position (x, y): fold the HUD into the round Runbook button there; None: open it again in its old size
        and place. Kept over a restart. F8 opens the HUD from there (visibility_key), the lock hotkey keeps working on
        the button's HUD."""
        if position is not None and self.second_monitor_mode:
            return
        self.minimized_at = tuple(int(value) for value in position) if position is not None else None
        self._sync_hud_visibility()
        if self.minimized_at is not None and self.hud_bubble is not None and self.hud_bubble.position:
            # Where the button really landed on the screen, so it comes back there after a restart.
            self.minimized_at = self.hud_bubble.position
        self.save_preferences(hud_minimized=list(self.minimized_at) if self.minimized_at is not None else None)

    def hud_bubble_moved(self, position):
        """The round Runbook button was dragged to position (x, y): it stays there, and the HUD folds into it at
        that place from now on, also after a restart."""
        self.bubble_at = tuple(int(value) for value in position)
        if self.minimized_at is not None:
            self.minimized_at = self.bubble_at
        self.save_preferences(hud_bubble_at=list(self.bubble_at),
                              hud_minimized=list(self.minimized_at) if self.minimized_at is not None else None)

    def _expand_hud(self):
        """The HUD back from its round button, or from the taskbar on the second monitor."""
        if self.hud_minimized:
            self.set_hud_minimized(None)
        if self.second_monitor_mode and self.current.window.state() == "iconic":
            self.current.window.deiconify()

    def toggle_hud_bubble(self):
        """Hotkey "Runbook zum Icon minimieren / öffnen": folds the HUD into its round Runbook button, or opens it
        again from there, also when the HUD was hidden meanwhile. Not in second-screen mode, whose window has a
        taskbar button for that."""
        if self.second_monitor_mode:
            return
        if self.hud_minimized:
            self.set_hud_minimized(None)
            if not self.visible:
                self.toggle_visibility()
        elif self.hud_visible:
            self.current._fold_into_bubble()

    def visibility_key(self):
        """F8 shows the HUD itself whenever it is not on screen, else it hides it. Folded into the round Runbook button
        it only hid and showed that button (Fabi, 30.12.2026: "Im Mini Modus scheint F8 zum Zurückholen nicht zu
        gehen"). With the welcome, the tutorial or the news open the HUD follows them anyway."""
        if self.welcome is not None:
            return
        in_taskbar = self.second_monitor_mode and self.current.window.state() == "iconic"
        if self.hud_visible and not in_taskbar:
            self.toggle_visibility()
            return
        self._expand_hud()
        if not self.visible:
            self.toggle_visibility()
        if self.auto_hidden_for_context:
            # Hidden by hand first, then a town or map that hides it too: one press is enough.
            self._restore_context_visibility()

    def toggle_visibility(self):
        if self.visible and self.auto_hidden_for_context:
            self._restore_context_visibility()
            return
        self.visible = not self.visible
        if self.visible:
            self._sync_hub_content(server.get_location_status())
        else:
            self._sync_automatic_collapse()
        self._sync_hud_visibility()

    def _restore_context_visibility(self):
        self.ignored_collapse_triggers = self.collapse_triggers
        self._sync_automatic_collapse()

    def recover(self):
        if self.second_monitor_mode and self.current.window.state() == "iconic":
            self.current.window.deiconify()
            self.current.window.lift()
            return
        self.current.leave()
        if not self.second_monitor_mode:
            self.click_through = False
        if self.minimized_at is not None:
            self.minimized_at = None
            self.save_preferences(hud_minimized=None)
        self.visible = True
        self._sync_hub_content(server.get_location_status())
        if self.auto_hidden_for_context:
            self._restore_context_visibility()
        self._sync_hud_visibility()
        if self.speedrun_hud is not None and self.speedrun_hud.visible:
            self.speedrun_hud._sync_click_mode()
        self.current.flash("Bedienbar")

    @property
    def card_accents(self):
        value = self.prefs.get("card_accents") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in CARD_ACCENTS else THEME_APPEARANCE[self.theme_name][1]

    @property
    def card_background(self):
        key = "beginner_card_background" if self.experience_level == "first_steps" else "card_background"
        value = self.prefs.get(key)
        return value if isinstance(value, str) and value in CARD_BACKGROUNDS else THEME_APPEARANCE[self.theme_name][0]

    def _confirm_cards_off(self, parent):
        english = self.language == "en"
        title = "Turn off card effects?" if english else "Kacheleffekte ausschalten?"
        message = ("Turning off all card effects can make the layout look unusual." if english else
                   "Wenn alle Kacheleffekte aus sind, kann das Layout ungewohnt aussehen.")
        return self.ask(title, message, parent=parent, accept="Turn off" if english else "Ausschalten", warning=True)

    @property
    def menu_background(self):
        value = self.prefs.get("menu_background") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in MENU_BACKGROUNDS else "opaque"

    @property
    def solid_hud_background(self):
        """The in-game HUD on an opaque ground instead of the see-through window (an option for focus)."""
        return self.prefs.get("hud_background") == "opaque"

    def set_solid_hud_background(self, enabled):
        self.save_preferences(hud_background="opaque" if enabled else "transparent")
        guide = self.current
        guide.apply_theme()
        self.apply_opacity()
        guide._sync_click_mode()
        guide._schedule_targets()

    @property
    def color_intensity(self):
        value = self.prefs.get("color_intensity") if self.experience_level != "first_steps" else None
        return value if isinstance(value, str) and value in COLOR_INTENSITY else THEME_APPEARANCE[self.theme_name][2]

    @property
    def red_green_aid(self):
        return self.prefs.get("red_green_aid") is True

    def overlay_alpha(self):
        if self.solid_hud_background and not self.second_monitor_mode:
            return 255  # "Deckender HUD-Hintergrund": nothing shines through, whatever the transparency was before
        return max(26, round(255 * (1 - self.prefs.get("transparency", 0) / 100)))

    def apply_opacity(self):
        """The in-game windows at overlay_alpha; the window on the second monitor always stays opaque."""
        window, alpha = self.current.window, self.overlay_alpha()
        if not self.second_monitor_mode:
            if self.native:
                self.native.set_opacity(window, alpha)
            else:
                window.attributes("-alpha", alpha / 255)
        if self.speedrun_hud is not None:
            self.speedrun_hud.apply_opacity()

    def settings_open(self):
        return self.settings is not None and self.settings.winfo_exists()

    def settings_visible(self):
        return self.settings_open() and self.settings.winfo_viewable()

    @property
    def show_welcome_on_start(self):
        return (self.prefs.get("welcome_setup_completed") is not True
                or self.prefs.get("show_welcome_on_start") is True)

    @property
    def late_act_guides(self):
        """Guides for Acts 5 and 6: on unless the player chose to play the end of the story unspoiled."""
        return self.prefs.get("late_act_guides") is not False

    @property
    def late_act_choice_open(self):
        return not isinstance(self.prefs.get("late_act_guides"), bool)

    def story_state(self, state):
        return state if self.late_act_guides else without_late_acts(state)

    @property
    def second_character(self):
        """Second character mode: campaign steps the account already unlocked drop out of the guide."""
        return getattr(self, "prefs", {}).get("second_character") is True

    def set_second_character(self, enabled):
        self.save_preferences(second_character=bool(enabled))
        self.checklist = self.confirmed_checklist(server.checklist_snapshot(self.state))
        if self.current is not None:
            self.current.live_tracker_context = None
            self.current.refresh_guide()

    def switch_second_character(self, enabled, dialog):
        """The switch in the options. The ticks of the first character stay until one asks for a fresh checklist
        (report BS-7E8C, 30.12.2026: the second one saw them all as done)."""
        self.set_second_character(enabled)
        if not enabled or not saved_steps(server.checklist_snapshot(self.state)["checked"]):
            return
        english = self.language == "en"
        title = "New run checklist" if english else "Neue Run-Checkliste"
        if self.ask(title, "Start the checklist over for your second character? The old ticks stay saved." if english else
                    "Checkliste für deinen zweiten Charakter neu beginnen? Die alten Haken bleiben gespeichert.",
                    parent=dialog, accept="Start fresh" if english else "Neu beginnen",
                    cancel="Keep ticks" if english else "Haken behalten"):
            self._fresh_checklist(title, dialog)
        else:
            self.keep_checklist()

    def set_late_act_guides(self, enabled):
        self.save_preferences(late_act_guides=bool(enabled))
        self.sync_state()
        if self.current is not None:
            self.current.refresh_guide()

    def ask_late_act_guides(self, on_done=None):
        """Ask once, after the welcome and before the tutorial, whether Acts 5 and 6 get guides; then on_done."""
        english = self.language == "en"
        title = "Acts 5 and 6" if english else "Akt 5 und 6"
        message = ("Acts 5 and 6 tell the end of the story. Do you want guides with areas, quests and routes for "
                   "these acts, or would you rather experience the ending spoiler-free?\n\nYou can change this "
                   "any time under Options → Campaign." if english else
                   "Akt 5 und 6 erzählen das Ende der Geschichte. Möchtest du für diese Akte Guides mit Gebieten, "
                   "Aufgaben und Routen sehen, oder das Ende lieber spoilerfrei selbst erleben?\n\nDu kannst das "
                   "jederzeit unter Optionen → Kampagne ändern.")
        prompt = self.show_prompt(title, message, accept="Enable guides" if english else "Guides aktivieren",
                                  cancel="Play spoiler-free" if english else "Spoilerfrei spielen", wait=False)

        def answered(event):
            if event.widget is not prompt or self.closed:
                return
            # Closing the question keeps the story unspoiled; the settings switch brings the guides back.
            self.root.after_idle(chosen, prompt.result is True)

        def chosen(enabled):  # after the question is gone: drawing inside <Destroy> crashes Tk (_resume_after_welcome)
            if self.closed:
                return
            self.set_late_act_guides(enabled)
            if on_done is not None:
                on_done()

        prompt.bind("<Destroy>", answered, add="+")
        return prompt

    def after_late_act_choice(self, on_done):
        """on_done, preceded by the Acts 5 and 6 question while the player has not answered it."""
        if not self.late_act_choice_open:
            return on_done
        return lambda: self.ask_late_act_guides(on_done)

    @property
    def item_check_intro_open(self):
        return self.prefs.get("item_check_intro_seen") is not True and bool(self.keys.get(ITEM_CHECK_ACTION))

    def show_item_check_intro(self, on_done=None):
        """Once, before the tutorial: the key that checks an item's price, beside the real price check window with
        an example; then on_done. It is the price check page of the news window, in the look of the tutorial; the
        note before drew the window by hand (Fabi, 18.12.2026). Closing it marks the note seen."""
        self.open_news(on_done=on_done, startup=True, pages=("price",))

    def after_item_check_intro(self, on_done):
        """on_done, preceded by the note on the price check key while the player has not seen it. The news of a new
        version carry the same page, so the note waits for them."""
        if not self.item_check_intro_open or getattr(self, "news_on_start", False):
            return on_done
        return lambda: self.show_item_check_intro(on_done)

    def after_startup_questions(self, on_done):
        """The Acts 5 and 6 question and the price check note, each while still open, then on_done."""
        return self.after_late_act_choice(self.after_item_check_intro(on_done))

    @property
    def show_tutorial_on_start(self):
        choice = self.prefs.get("show_tutorial_on_start")
        if isinstance(choice, bool):
            return choice
        # After an update the news since the last update take the tutorial's place (Fabi, 18.12.2026); a new
        # profile and a fresh installation still get the tutorial.
        return self.prefs.get("tutorial_seen_build") is None or self.tutorial_marker.is_file()

    @property
    def news_due(self):
        """The news of this version are still unseen by a player who used an earlier one."""
        known = self.prefs.get("welcome_setup_completed") is True or self.prefs.get("tutorial_seen_build") is not None
        return known and news_release(self.prefs.get("news_seen_version")) != news_release()

    def _show_startup_news(self):
        self.open_news(on_done=self._finish_startup_after_news, startup=True)

    def _finish_startup_after_news(self):
        if self.closed:
            return
        self.news_on_start = False
        self.finish_startup()

    def open_feedback(self):
        webbrowser.open(feedback_url(self.language))

    def open_support(self):
        webbrowser.open(SUPPORT_URL)

    def pick_client_log(self):
        path = filedialog.askopenfilename(parent=self.settings, title=ui_text("PoE2-Spiel-Log auswählen", self.language),
                                          filetypes=[(ui_text("PoE2-Log", self.language), "Client.txt"), (ui_text("Textdateien", self.language), "*.txt")])
        if path:
            server.set_location_config({"enabled": True, "client_log_path": path})
            self.settings.destroy()
            self.current.flash(ui_text("Spiel-Log gespeichert.", self.language))

    def set_language(self, language):
        if language in LANGUAGES and language != self.language:
            self.save_preferences(language=language)
            self.language = language
            guide = self.current
            selected = guide.lookup_entry
            guide.lookup_entry = None
            if selected and selected.category in ("faq", "constructs"):
                guide.lookup_entry = next((entry for entry in editorial_entries(language)
                                           if entry.category == selected.category
                                           and entry.target["id"] == selected.target["id"]), None)
            elif selected and selected.category == "tips" and selected.url:
                guide.lookup_entry = next((entry for entry in editorial_entries(language)
                                           if entry.category == "tips" and entry.target == selected.target), None)
            elif selected and selected.category == "lexicon":
                group = selected.target["group"]
                if group == "terms":
                    ident = selected.target["row"]["id"]
                    if ident in league_guides() or ident in lineage_sources().locations:
                        term = self.website_lexicon().get(ident)
                        if term:
                            guide.lookup_entry = next(published_terms(language, {ident: term}), None)
                elif group == "nodes" and selected.target["facet"] == "support":
                    guide.lookup_entry = lineage_support_entries(language).get(selected.target["ident"])
            guide._draw_header()
            guide._style_nav_icons()
            guide.update(self.state)
            self._refresh_speedrun_hud()
            self._restyle_build_import_interface()
            self._restyle_market_window()
            self._restyle_lexicon_window()
            self._restyle_regex_window()
            self._restyle_anoint_window()
            self._restyle_item_finder()
            self._restyle_runbook_window()
            if self.atlas_planner is not None and self.atlas_planner.window.winfo_exists():
                self.atlas_planner.set_language(language)
            self._set_jump_list()

    def set_timer(self, enabled):
        """The clock in the HUD. An open timer window stays: only its own cross closes it (_refresh_speedrun_hud)."""
        self.save_preferences(timer=enabled)
        self.timer_visible = enabled
        if self.settings_open():
            self.settings.timer_visible.set(enabled)
        self.current.update(self.state)
        self._refresh_speedrun_hud()

    def toggle_speedrun_clock(self):
        """The round button of the clock: its own sign shows what runs, a message below would only move the page."""
        server.run_timer("toggle")
        self.sync_state()

    def toggle_speedrun_details(self):
        self.set_speedrun_details(not self.speedrun_details_open)

    def set_speedrun_details(self, enabled):
        self.speedrun_details_open = enabled and self.timer_visible and self.allows("timers")
        if not self.timer_visible and self.settings_open():
            self.settings.refresh_rules()  # without the clock in the HUD its options went with this window
        self._refresh_speedrun_hud()

    @property
    def speedrun_compact(self):
        """The timer window shows only the digits."""
        return self.prefs.get("speedrun_compact") is True

    def set_speedrun_compact(self, compact):
        self.save_preferences(speedrun_compact=compact)
        if self.settings_open():
            self.settings.timer_view.set("compact" if compact else "full")
            self.settings.sync_option("timer_view")
        self._refresh_speedrun_hud()

    def _refresh_speedrun_hud(self):
        """The open timer window stays when the HUD goes, whatever hides it: F8, the eye, the round Runbook button, the
        options for towns and maps, and the clock switched off in the HUD (Fabi, 30.12.2026: nobody should need the HUD
        open just to see the timer). Its own cross closes it."""
        visible = self.speedrun_details_open and self.allows("timers") and self.welcome is None
        if not visible:
            if self.speedrun_hud is not None:
                self.speedrun_hud.hide()
            return
        if self.speedrun_hud is None:
            self.speedrun_hud = SpeedrunHUD(self)
        self.speedrun_hud.refresh(server.speedrun_snapshot(self.state))
        self.speedrun_hud.show()

    @property
    def level_visible(self):
        return self.prefs.get("level_visible") is not False

    def set_level_visible(self, enabled):
        self.save_preferences(level_visible=enabled)
        if self.settings_open():
            self.settings.level_visible.set(enabled)
        self.current.update(self.state)

    def set_manual_level(self, level):
        server.set_manual_character_level(level)
        self.sync_state()

    def set_auto_boss(self, enabled):
        self.save_preferences(auto_boss=enabled)
        self.auto_boss = enabled

    def set_hud_visibility(self, key, *, names=(), visible):
        guide = self.current
        if not names:
            self.save_preferences(**{key: visible})
        elif key == "hidden_hud_tabs":
            self.save_preferences(**chosen_hud_tabs(self.prefs, self.experience_level, names, visible))
            # A beginner's HUD opens it without its tab too: switched off, its page closes all the same.
            if not guide.section_available("endgame") or guide.beginner_view and "endgame" in names and not visible:
                guide.endgame_mode = False
                guide.endgame_history.clear()
        else:
            hidden = set(self.prefs.get(key, ()))
            if visible:
                hidden.difference_update(names)
            else:
                hidden.update(names)
            self.save_preferences(**{key: sorted(hidden)})
        tabs = [name for name, _ in guide._nav_buttons()]
        if guide.guide_section in guide.tabs and guide.guide_section not in tabs:
            guide.select_guide_section(tabs[0] if tabs else "quest")
        if guide.content_hidden and guide.eye_button not in guide._visible_quick_buttons():
            guide.toggle_content()
        guide._layout_controls()
        guide._style_tabs()
        guide._draw_header()
        guide.refresh_guide()

    def set_favorites_enabled(self, enabled):
        """Stars and the favorites list stay off unless chosen; saved favorites survive either way."""
        self.save_preferences(favorites_enabled=enabled)
        self.current.sync_favorite_controls()

    def set_hud_icon_labels(self, enabled):
        self.save_preferences(hud_icon_labels=enabled)
        self.current._style_tabs()
        self.current._draw_header()
        if self.current.guide_section == "build":
            self.current.refresh_guide()
        if self.current.content_hidden:
            guide, layout = self.current, self.current.layout
            guide.window.update_idletasks()
            layout.collapsed_height = guide.shell.winfo_reqheight() + layout.px(10)
            layout.place(layout.x, layout.y, layout.width, layout.collapsed_height)
        self.current._schedule_targets()

    def save_preferences(self, **changes):
        prefs = self.prefs | changes
        # Keep the change for this session even if the file stays locked; the next save writes it again.
        self.prefs = prefs
        # Open options grey out at once what another part of the Runbook took the effect of.
        if (refresh_rules := getattr(getattr(self, "settings", None), "refresh_rules", None)) is not None:
            refresh_rules()
        temporary = self.prefs_path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            replace_file(temporary, self.prefs_path)
            self.preferences_unsaved = False
        except OSError:
            logging.exception("Einstellungen konnten nicht gespeichert werden.")
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            # Said once: without a word the next start came with the old settings (24.12.2026).
            if not getattr(self, "preferences_unsaved", False) and getattr(self, "current", None) is not None:
                self.preferences_unsaved = True
                self.current.flash("The settings could not be saved." if self.language == "en" else
                                   "Die Einstellungen ließen sich nicht speichern.")

    @property
    def favorites(self):
        stored = self.prefs.get("favorites", {})
        return stored if isinstance(stored, dict) else {}

    def toggle_favorite(self, key, label):
        favorites = self.favorites.copy()
        if key in favorites:
            del favorites[key]
        else:
            favorites[key] = label
        self.save_preferences(favorites=favorites)
        return key in favorites

    def flush_appearance(self):
        self.appearance_save = None
        self.save_preferences()

    def reset_options(self):
        english = self.language == "en"
        title = "Reset settings" if english else "Einstellungen zurücksetzen"
        prompt = ("Restore the factory settings for Runbook?" if english
                  else "Möchtest du die Werkseinstellungen des Runbooks wiederherstellen?")
        if not self.ask(title, prompt, parent=self.settings, accept="Reset" if english else "Zurücksetzen",
                        danger=True):
            return
        self.settings.destroy()
        self._expand_hud()
        self.bubble_at = None  # the round button folds onto the brand again
        self.prefs.pop("hud_bubble_at", None)
        self.set_second_monitor_mode(False)
        self.set_price_check_only(False)
        self.set_hud_layout("standard")
        self.set_top_bar_edge("top")
        self.set_vertical_page_height("compact")
        background, accents, intensity = THEME_APPEARANCE[DEFAULT_THEME]
        self.keys = default_hotkeys()
        if not self._runbook_key_possible():
            self.keys = keys_apart(self.keys)
        self.prefs.pop(OWN_BOOK_KEY, None)
        self.prefs.pop(RUNBOOK_KEYS_TOGETHER, None)
        self.prefs.pop(HUD_HEIGHT_LIMIT, None)
        self.prefs.pop("endgame_height_limit", None)
        self.prefs.pop("background_blur", None)
        self.prefs.pop("menu_background", None)
        self.prefs.pop("hud_background", None)
        self.prefs.pop(TEXT_SIZE_PREF, None)
        self.prefs.pop("item_check_width", None)
        self.prefs.pop("currency_check_width", None)
        self.prefs.pop("columns_check_width", None)
        self.prefs.pop("trade_panel_width", None)
        self.prefs.pop(hud_stream.TRADE_PREF, None)
        self.prefs.pop("collapsed_town_tips", None)
        self.prefs.pop("campaign_context_tips", None)
        # Of the automatic reading of the screen, gone since 2.3.
        for key in ("hide_when_panels_open", "collapse_panels", "collapse_controller_menu", "collapse_when_panels_open",
                    "game_panel_modes", "boss_fight_visibility", "build_guide_panels_visible"):
            self.prefs.pop(key, None)
        for key in ("overlays_follow_game", "hotkeys_follow_game"):  # defaults again, see apply_focus_rules
            self.prefs.pop(key, None)
        self.prefs.pop("shown_hud_tabs", None)  # each level shows its own tabs again (hud_tab_on)
        self.prefs.pop(EXTRAS_ON, None)
        self.save_preferences(hotkeys=self.keys, language="hybrid", hidden_sections=[], checklist_enabled=True,
                              theme=DEFAULT_THEME, beginner_theme=DEFAULT_THEME, font_style=DEFAULT_FONT_STYLE,
                              red_green_aid=False,
                              auto_boss=True, timer=True, speedrun_compact=False, level_visible=True, transparency=0,
                              collapse_in_hubs=False, hide_in_hubs=False, mouse_passthrough_when_locked=False,
                              endgame_map_visibility="collapse",
                              card_background=background, beginner_card_background=background,
                              card_accents=accents, color_intensity=intensity,
                              focus_detail_mode=None,
                              campaign_book=False, focus_detail_checklist=False,
                              checklist_fold_completed=True, checklist_hide_completed=False,
                              hidden_hud_tabs=[], hidden_search_bars=[], shown_vertical_search_bars=[],
                              hidden_hud_quick=[], hud_quick_visible=True, hud_icon_labels=False,
                              favorites_enabled=False)
        self._sync_profile_theme()
        self.language, self.checklist_enabled, self.auto_boss, self.timer_visible = "hybrid", True, True, True
        self.speedrun_details_open = False
        self._sync_automatic_collapse()
        self._sync_hub_content(server.get_location_status())
        if self.hud_visible:
            self.current.set_click_mode(self.click_through)
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))
            self.apply_focus_rules()
        guide, layout = self.current, self.current.layout
        layout.reset_top_bar_geometry()
        layout.reset_second_monitor_geometry()
        layout.scale = layout.text_size = 100
        layout._resize_fonts()
        layout.place(layout.x, layout.y, layout.px(HUD_SIZE[0]), layout.px(HUD_SIZE[1]))
        guide.apply_theme()
        guide._schedule_targets()
        if self.native:
            self.native.set_opacity(guide.window, 255)
        else:
            guide.window.attributes("-alpha", 1)
        layout.save()
        self.set_mode(DEFAULT_GUIDE_MODE)
        self._restyle_windows()
        self.open_settings()

    def save_hotkeys(self, fields):
        keys = {action: entry.get().strip() for action, entry in fields.items()}
        try:
            parsed = timer_bindings(keys, lambda text: ui_text(text, self.language))
            if not getattr(self.native, "controller_hotkeys", False) and (pad := next(
                    (keys[action] for action, binding in parsed.items() if is_pad_binding(binding)), None)):
                # Only the Windows backend reads a controller: elsewhere the key would be saved and do nothing.
                raise ValueError(ui_text("Controller-Knöpfe gehen als Kürzel bisher nur unter Windows: {key}",
                                         self.language).format(key=pad))
            if shared_runbook_key(keys) and not self._runbook_key_possible():
                raise ValueError(
                    "One key for everything works only where the Runbook can copy items from the game. On Linux this "
                    "needs the X11 extension XTEST." if self.language == "en" else
                    "Eine Taste für alles geht nur, wenn das Runbook Items aus dem Spiel kopieren kann. Unter Linux "
                    "braucht das die X11-Erweiterung XTEST.")
            bindings = self._active_bindings(parsed, keys)
            if self.native:
                self.native.configure_hotkeys(bindings, strict=True)
            try:
                # Saved keys are the player's choice: the key migration of older profiles never runs again.
                self.save_preferences(hotkeys=keys, item_check_key_default=True, item_check_key_alt=True)
            except OSError:
                if self.native:
                    self.native.configure_hotkeys(self._active_bindings(timer_bindings(self.keys)))
                raise
        except HotkeyRegistrationError as error:
            message = ui_text(str(error), self.language).format(key=keys.get(option_action(error.action), ""))
            self.inform(ui_text("Hotkeys", self.language), message, parent=self.settings)
            return
        except (OSError, ValueError) as error:
            self.inform(ui_text("Hotkeys", self.language), str(error), parent=self.settings)
            return
        self.keys = keys
        self.current.refresh_guide()
        self.current.flash(ui_text("Hotkeys gespeichert", self.language))

    def set_own_book_key(self, enabled):
        """"Preis-Check auf eigener Taste": the first key checks items only, the second only reads. Switched on without
        a second key both stand as up to 2.2.1, Alt+E and Alt+R (keys_apart). Switched off the keys stand as before,
        or, changed meanwhile, both stay and do everything."""
        together = self.prefs.get(RUNBOOK_KEYS_TOGETHER)
        if enabled:
            keys, together = keys_apart(self.keys), [self.keys.get(action, "") for action in RUNBOOK_KEY_ACTIONS]
        else:
            keys = arranged_keys(self.keys, False)
            if isinstance(together, list) and len(together) == 2 and all(isinstance(key, str) for key in together):
                before = {**self.keys, **dict(zip(RUNBOOK_KEY_ACTIONS, together))}
                if keys_apart(before) == self.keys:
                    keys = before
            together = None
        self.keys = keys
        self.save_preferences(hotkeys={str(action): key for action, key in keys.items()},
                              **{OWN_BOOK_KEY: enabled, RUNBOOK_KEYS_TOGETHER: together})
        if self.native:
            self.native.configure_hotkeys(self._active_bindings(timer_bindings(keys)))
        self.current.refresh_guide()

    def control_timer(self, action):
        clock = server.run_timer(action)
        if not (self.timer_visible or self.speedrun_details_open):
            self.set_timer(True)
        self.sync_state()
        if action == "reset":
            labels = ("Timer zurückgesetzt", "Timer reset")
        elif action == "finish":
            labels = ("Lauf beendet", "Run finished")
        elif clock["status"] == "live":
            labels = ("Timer läuft", "Timer running")
        else:
            labels = ("Timer pausiert", "Timer paused")
        self.current.flash(labels[self.language == "en"])

    def control_boss_timer(self):
        if self.boss_started is None:
            self.boss_started = time.monotonic()
            self.boss_seconds = 0
            self.current.flash("Boss time is running" if self.current.display_language == "en" else "Boss-Zeit läuft")
        else:
            self.boss_seconds = time.monotonic() - self.boss_started
            self.boss_started = None
            name = "Boss time" if self.current.display_language == "en" else "Boss-Zeit"
            self.current.flash(f"{name} {format_time(self.boss_seconds)}")
        self.current.companion.boss_view.follow_fight(self.boss_started is not None)
        self.current.update(self.state)

    def close(self):
        if self.closed:
            return
        if self.build_import_interface is not None and self.build_import_interface.window.winfo_exists():
            self.build_import_interface.close()
            if self.build_import_interface.window.winfo_exists():
                return
        self.closed = True
        self.term_tips.stop()
        if self.price_spare is not None:
            self.price_spare.close()
        if self.speedrun_hud is not None:
            self.speedrun_hud.close()
        if self.hud_bubble is not None:
            self.hud_bubble.close()
        if self.welcome is not None:
            self.welcome.destroy()
        if self.appearance_save:
            self.root.after_cancel(self.appearance_save)
            self.flush_appearance()
        for job in (self.hotkey_job, self.update_job, self.item_copy_job, self.search_focus_job,
                    self.stream_job, self.price_settle_job):
            if job:
                self.root.after_cancel(job)
        if self.browser is not None:
            self.browser_page.close()
            self.browser.close()
        if self.trade_panel is not None:
            self.trade_panel.end()
        if self.modern_start is not None:
            self.modern_start.done()
        self.current.close()
        self.root.destroy()

    def _modern_watch(self):
        """Watches the drawing of Intelligent (Modern) at the start (poe2_start_watch); nothing in the other views."""
        return self.modern_start if self.modern_start is not None and self.mode == "modern" else nullcontext()

    def _modern_note_due(self):
        """Says why Intelligent is open, as soon as the HUD and its page are on screen: with only the price check, or
        folded into its button, that is long after the start."""
        if self.modern_fell_back and self.modern_note_job is None and self.hud_visible:
            self.modern_note_job = self.root.after(300, self._say_modern_fell_back)  # the HUD has its width by then

    def _say_modern_fell_back(self):
        self.modern_note_job = None
        if self.closed or not self.hud_visible or self.current.content_hidden:
            return
        if self.mode == "focus":
            if self.current.feedback_job:  # another short message first, such as "Bedienbar"
                self._modern_note_due()
                return
            self.current.flash("Intelligent (Modern) got stuck at the start, so Intelligent is open now."
                               if self.language == "en" else
                               "Intelligent (Modern) hing beim Start, deshalb ist jetzt Intelligent offen.", 8000)
        self.modern_fell_back = False
        self.modern_start.forget()

    def _watch_modern_until_idle(self):
        if self.modern_start is not None and self.mode == "modern":
            self.modern_start.until_idle(self.root)

    def finish_startup(self):
        if self.closed:
            return
        if not self.visible and not self.price_check_only:
            with self._modern_watch():
                self.toggle_visibility()
        if getattr(self, "startup_finished_at", None) is None:
            # The search catalogue is built in the background only after this (GuideWindow._warm_search_on_start).
            self.startup_finished_at = time.monotonic()
        if IS_WINDOWS:
            self._open_taskbar_window()
            self._set_jump_list()
        if show_tray_icon := getattr(self.native, "show_tray_icon", None):
            try:
                show_tray_icon(self.root, self.brand_image, self.recover, self._open_tray_menu,
                               icon=str(BASE_DIR / "runbook.ico"))
            except (OSError, tk.TclError):
                logging.warning("Tray-Symbol konnte nicht angelegt werden.", exc_info=True)
        if self.settings_on_start:
            self.settings_on_start = False
            self.open_settings()
        if self.website_enabled:
            self._await_website(self.website.refresh_in_background())
            self.website_tips.refresh_in_background()
        if self.guide_check_job is None:
            self.guide_check_job = self.root.after(GUIDE_CHECK_SECONDS * 1000, self._check_website_guides)
        if not self.startup_update_checked:
            self.startup_update_checked = True
            self._sync_appimage_menu_entry()
            self.check_companion_update()
            self.update_check_job = self.root.after(UPDATE_CHECK_SECONDS * 1000, self._check_companion_update_hourly)
        self.term_tips.start()
        self.root.after(1500, self._warm_item_check)
        self.root.after(2500, self.warm_options)
        self.root.after(4000, self._start_item_filter)
        self._watch_modern_until_idle()

    def _warm_item_check(self):
        """Read the item tables once in the background, so the first "Item prüfen" opens without a wait."""
        if self.closed or self.item_check_warmed or not any(self.keys.get(action) for action in RUNBOOK_KEY_ACTIONS):
            return
        self.item_check_warmed = True
        from poe2_item_actions_ui import warm_item_check
        from poe2_price_opening import BACKSTAGE, SpareWindow
        language, lexicon = self.language, self.website_lexicon()

        def warm(pause):
            try:
                # The words with a tooltip first: every sentence of the check asks for them.
                self.term_tips.prepare(lexicon, language)
            except Exception:
                logging.warning("Begriffe: Vorladen fehlgeschlagen.", exc_info=True)
            try:
                warm_item_check(language, pause)
            except Exception:
                logging.warning("Item prüfen: Vorladen fehlgeschlagen.", exc_info=True)
            try:
                # The Well of Souls helper opens from the same key: its modules and pools as well (L262).
                from poe2_well_view import warm_well

                warm_well(language, pause)
            except Exception:
                logging.warning("Brunnen der Seelen: Vorladen fehlgeschlagen.", exc_info=True)

        def work():
            with BACKSTAGE.work() as pause:
                warm(pause)

        Thread(target=work, name="item-check-warm", daemon=True).start()
        self.price_spare = SpareWindow(self)
        self.price_spare.prepare(SpareWindow.START_WAIT)

    def _show_startup_tutorial(self):
        self.open_tutorial(on_done=self._finish_startup_after_tutorial, startup=True)

    def _finish_startup_after_tutorial(self):
        if self.closed:
            return
        news = getattr(self, "news_on_start", False) \
            and news_release(self.prefs.get("news_seen_version")) != news_release()
        try:
            # A new profile has nothing new to see in this version: its news wait for the next one.
            self.save_preferences(tutorial_seen_build=BUILD, **({} if news else {"news_seen_version": VERSION}))
            self.tutorial_marker.unlink(missing_ok=True)
        except OSError:
            logging.exception("Tutorial-Status konnte nicht gespeichert werden.")
        if news:
            self._show_startup_news()
        else:
            self.finish_startup()

    def run(self):
        # Decided once, before the welcome completes a new profile.
        self.news_on_start = self.news_due
        next_step = (self._show_startup_tutorial if self.show_tutorial_on_start
                     else self._show_startup_news if self.news_on_start else self.finish_startup)
        if self.show_welcome_on_start:
            # The welcome asks the Acts 5 and 6 question and shows the price check note once it closes.
            self.root.after_idle(lambda: self.open_welcome(on_done=next_step, startup=True))
        else:
            self.root.after_idle(self.after_startup_questions(next_step))
        self._watch_modern_until_idle()
        self.root.mainloop()


def dialog_beside(area, avoid, size, current):
    """Where a dialog of size fits in area clear of the avoid rectangle; current if it already is."""
    left, top, right, bottom = area
    width, height = size
    x, y = current

    def clear(spot_x, spot_y):
        return (spot_x + width <= avoid[0] or spot_x >= avoid[2] or spot_y + height <= avoid[1]
                or spot_y >= avoid[3])

    if clear(x, y):
        return current
    room_left, room_right = avoid[0] - left, right - avoid[2]
    if max(room_left, room_right) >= width:
        y = max(top, min(bottom - height, y))
        if room_right >= room_left:
            return avoid[2] + (room_right - width) // 2, y
        return left + (room_left - width) // 2, y
    room_top, room_bottom = avoid[1] - top, bottom - avoid[3]
    if max(room_top, room_bottom) >= height:
        x = max(left, min(right - width, x))
        if room_bottom >= room_top:
            return x, avoid[3] + (room_bottom - height) // 2
        return x, top + (room_top - height) // 2
    return current


def _rotate_log(path, limit=ERROR_LOG_LIMIT):
    """Keep one previous log as <name>.alt.txt once the log exceeds the limit."""
    try:
        if path.stat().st_size > limit:
            os.replace(path, path.with_name(f"{path.stem}.alt{path.suffix}"))
    except OSError:
        # Missing log, or the previous guide still holds it open: keep appending.
        pass


class RepeatedLogFilter(logging.Filter):
    """Keeps overlay_fehler.txt small when one error repeats in a fast loop: the first few of each kind per
    minute are written, the rest only counted and named with the next one written after that minute."""

    WINDOW, LIMIT = 60.0, 3

    def __init__(self):
        super().__init__()
        self.lock = Lock()
        self.seen = {}  # (level, place, message, error type) -> (start of the minute, count)

    def filter(self, record):
        kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else ""
        key = (record.levelno, record.pathname, record.lineno, record.getMessage()[:200], kind)
        now = time.monotonic()
        with self.lock:
            start, count = self.seen.get(key, (now, 0))
            if now - start >= self.WINDOW:
                if count > self.LIMIT:
                    record.msg = f"{record.msg} [{count - self.LIMIT} gleiche Meldungen davor nicht protokolliert]"
                start, count = now, 0
            if len(self.seen) > 512:
                self.seen.clear()
            self.seen[key] = (start, count + 1)
        return count < self.LIMIT


def runbook_command():
    """Program and arguments that start this Runbook again: the installed program or Python with this script."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    python = Path(sys.executable)
    windowed = python.with_name("pythonw.exe")
    if python.name.lower() == "python.exe" and windowed.exists():
        python = windowed  # no console window
    compiled = f'-X "pycache_prefix={sys.pycache_prefix}"' if sys.pycache_prefix else "-B"
    return str(python), f'-E {compiled} "{Path(__file__).resolve()}"'


def updated_build_matches(argv):
    """The helper starts the new Runbook with --updated-build N. Another build is only logged: the Runbook starts
    anyway instead of quitting without a word, e.g. after a typo in the feed (review 22.12.2026)."""
    if argv[1:2] == ["--updated-build"] and argv[2:] != [str(BUILD)]:
        logging.warning("Runbook-Update: Installierte Buildnummer %s passt nicht zur Freigabe %s.", BUILD,
                        " ".join(argv[2:]))
        return False
    return True


def map_photos(port):
    """Only on Fabi's PC: photographs the maps without a picture while they are played (tools/map_fotos.py), in a
    process of its own that ends with the Runbook. Needs the working copy and the folder userdata/map-fotos."""
    tool, folder = BASE_DIR.parent / "tools" / "map_fotos.py", DATA_DIR / "map-fotos"
    if INSTALLED_BUILD or not IS_WINDOWS or not folder.is_dir() or not tool.is_file():
        return None
    try:
        return subprocess.Popen([sys.executable, "-B", str(tool), "--ordner", str(folder), "--lauf", str(port)],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    except OSError:
        logging.exception("Map-Fotos starten nicht.")
        return None


def main():
    log = ERROR_LOG
    native = None
    http = None
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        # The prepared Lexicon catalogue for the next start (poe2_lexicon.catalogue).
        poe2_lexicon.CATALOGUE_CACHE = DATA_DIR / "cache" / "lexicon-catalogue.marshal"
        set_app_id()
        _rotate_log(log)
        logging.basicConfig(filename=log, encoding="utf-8", format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
        for handler in logging.getLogger().handlers:
            handler.addFilter(RepeatedLogFilter())
        # The taskbar button's tasks: settings and quit go to the running Runbook; quit starts none.
        command = sys.argv[2] if sys.argv[1:2] == ["--runbook"] and len(sys.argv) > 2 else ""
        if command in ("settings", "quit") and (send_command(command) or command == "quit"):
            return 0
        if IS_WINDOWS and INSTALLED_BUILD:
            from plattform.companion_update_windows import update_in_progress

            updated_build_matches(sys.argv)
            if update_in_progress():
                return 0
        native = create_native_overlay()
        if native and not native.claim():
            return 0
        http = server.start_local_server(DATA_DIR, port=server.PORT, allow_alternate_port=True)
        overlay = StandaloneOverlay(http, DATA_DIR, native)
        overlay.settings_on_start = command == "settings"
        logging.info("%s %s gestartet.", APP_NAME, BUILD_LABEL)
        overlay.map_photos = map_photos(http.server_port)
        overlay.run()
        return 0
    except Exception as error:
        logging.exception("%s konnte nicht starten.", APP_NAME)
        messagebox.showerror(f"{TITLE} · {DISPLAY_LABEL}", f"{error}\n\nDiagnose: {log}")
        return 1
    finally:
        if http:
            http.stop()
        if native:
            native.close()


if __name__ == "__main__":
    raise SystemExit(main())
