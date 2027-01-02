"""Search in the HUD: search bar, filters, page tabs, start page tiles, FAQ, and result rows."""

from __future__ import annotations

import re
import time
import tkinter as tk
import webbrowser
from dataclasses import replace as dataclass_replace
from functools import partial
from itertools import chain
from threading import Thread
from tkinter import ttk

import server
from poe2_affix_ui import AffixBrowser, render_affix_tip, render_affix_tool
from poe2_beginner_view import PAGES_OF_ITS_OWN
from poe2_build_art import build_icon
from poe2_build_choice_ui import PageParts
from poe2_campaign_bonuses import CAMPAIGN_BONUS_PAGE, CAMPAIGN_BONUSES
from poe2_companion_ui import build_class_photo, build_classes, build_entry_class
from poe2_round_art import disc_icon, disc_with, fold_chevron, fold_disc, photo_disc, pill_image
from poe2_crafting_helper import render_craft_helper
from poe2_endgame_atlas_ui import ATLAS_TABS
from poe2_farm_steps import COMPOUND_ENDS, whole_words
from poe2_game_settings_ui import render_game_settings
from poe2_hotkeys import (HUD_HOTKEYS, RUNBOOK_KEY_ACTIONS, RUNESHAPE_ACTION, display_hotkey,
                          runbook_key_does_all)
from poe2_item_sheet import FACT_LABELS, ItemSheet, prose_paragraphs
from poe2_language import CATALOG, LANGUAGES, area_label, boss_text, display_label, ui_text
from poe2_later_rows import LaterRows
from poe2_lexicon import league_guides
from poe2_lexicon_lists import open_group
from poe2_lexicon_ui import (
    LEAGUE_VISUALS, LexiconBrowser, RUNBOOK_ACTIONS_LABEL, WEB_ENTRY_LABEL, _native_guide,
    gem_attribute_badges, lexicon_entry_visual, render_lexicon,
)
from poe2_hideout_view import BAND_ICON, MARKET_ART, UNCUT_SKILL_GEM_ART, currency_art

# One size for the names below all round pictures of the HUD, whatever the page (24.12.2026: 8 to 12 points before).
GOAL_LABEL_POINTS = 10
# Where a long word of these names divides in a narrow tile, instead of smaller letters.
JOINTS = {word.replace("|", ""): word.split("|") for word in (
    "Unge|schnittene", "Schlüssel|fertigkeiten", "Unter|stützungen", "Spiel|mechaniken", "Kataly|satoren",
    "Wald|läuferin", "Einzig|artige", "Gegen|stände", "Beloh|nungen", "Fertig|keiten", "Abstam|mung", "Seelen|kerne",
    "Mecha|niken", "Wäh|rungen", "Expe|dition", "Abstammungs|gemmen", "Wegbereiter|tafeln",
    "Schmiede|spuren", "Forge|marks")}
from poe2_market import MARKET_ICONS, MARKET_SEARCH_SCOPES, MARKET_TYPES, market_category_league, priced_hits
from poe2_overlay_base import (
    ATLAS_SLOT_ART, BUILD_IMPORT_ACCENT, GUIDE_BLUE, HUD_ICON_ART, HUD_TABS,
    KEY_GROUP_ICONS, LOOKUP_MENU_AREAS,
    LOOKUP_VISUALS, PAGE_TAB_LIMIT, SEARCH_GAP, PageTab, SEARCH_BAR_SECTIONS,
    SEARCH_WARMUP_DELAY_MS, SEARCH_WARMUP_START_LIMIT_MS, SEARCH_WARMUP_STEP_MS,
    SUCCESS, SearchOrigin, area_clues, campaign_index, campaign_layout_id, campaign_rows, zone_key,
)
from poe2_overlay_controls import FlowRow, GuideSearchEntry, patch_badge, round_corners, set_command, square_corners
from poe2_overlay_lookup import (
    AFFIX_TIPS, CATEGORIES, CONSTRUCT_STATUS, FAQ_TOPICS, GAME_SETTINGS_GUIDE, PAGE_SIZE, QUERY_LIMIT,
    SHORTCUT_TOPICS, TOOL_WORDS, affix_family, construct_catalog, editorial_entries, find_entries, game_key_groups,
    game_settings_guide,
    group_affixes, lookup_alternate_title, favorite_key, favorite_path, lookup_entries, lookup_favorite_path,
    lookup_kind, lookup_tag, make, published_terms, same_named_values, search_entries,
    shortcut_entries, shortcut_pages, warm_search_catalogue,
)
from poe2_overlay_theme_art import card_color, mix_color
from poe2_pob_converter_ui import POB_CONVERTER, render_pob_converter
from poe2_price_opening import BACKSTAGE
from poe2_r18_features import TERM_CATALOG, term_aliases, term_key, term_labels
from poe2_regex_ui import render_regex
from poe2_respec import render_respec
from poe2_settings_catalog import PAGES, RUNBOOK_KEY_NAMES, SETTINGS_TABS
from poe2_stash_tabs import STASH_TABS_FAQ, render_stash_tabs
from poe2_browser_page import FILTERBLADE, render_filterblade
from poe2_tools import ENTRY_TOOLS, TOOLS, available_windows, open_tool, tool_entries
from poe2_tools_view import render_tools_page, render_tools_tab
from poe2_wayfinder import WAYFINDER_QUESTIONS, WAYFINDER_TITLE, wayfinder_tool_url, wayfinder_tour_url
from poe2_website_content import localized_text
from poe2_map_tips import supply_for_query
from poe2_map_tips_ui import (boss_screenshot, map_screenshot, mostly_pictured, render_map_query_group,
                              render_supply_group)
from poe2_mod_icons import OTHER, mod_icon, mod_sign

# The pictures of the start page's tabs, apart from the hideout's switch (Fabi's mix of the drafts, 18.12.2026): our
# book for the league FAQ, the Uncut Skill Gem for the builds (only in a HUD without its Build tab), the heap of gold
# as in the hideout for the market prices, the Reforging Hammer for the tools (Fabi, 22.12.2026).
LOOKUP_HOME_TAB_ART = {"faq": "topics/runbook-brand.png", "builds": UNCUT_SKILL_GEM_ART,
                       "market": MARKET_ART, "tools": "topics/reforging-hammer.png"}
# Their names on a HUD too narrow for the whole ones.
LOOKUP_HOME_TAB_SHORT = {"faq": ("FAQ", "FAQ", "FAQ"), "market": ("Markt", "Markt", "Market")}
# The pictures of the league FAQ's topics (same choice): a currency by its English name, a picture of the Runbook, or
# (picture, zoom) for a scene or an emblem with a margin that fills its whole disc. The tools show the game's
# Reforging Hammer (Fabi's choice among the client's workbenches, 18.12.2026).
FAQ_TOPIC_ART = {
    "basics": "Scroll of Wisdom",
    "tools": "topics/reforging-hammer.png",
    "builds": "Uncut Support Gem",
    "campaign": ("topics/area-jungle-ruins.webp", 1.3),
    "mechanics": ("atlas/abyss.webp", 1.4),
    "atlas": "topics/waystones.webp",
    "bonuses": "topics/book-of-specialisation.webp",
}


def faq_topic_art(topic):
    """The picture of a league FAQ topic for _lookup_tile: a ref, (ref, zoom), or "" for its sign."""
    art = FAQ_TOPIC_ART.get(topic, "")
    ref, zoom = art if isinstance(art, tuple) else (art, 0)
    if ref and "/" not in ref:
        ref = currency_art(ref)
    return (ref, zoom) if ref and zoom else ref or ""



def page_label(category, language):
    """The name of a category's tab and page. The tools are "Tools" in German too (Fabi, 22.12.2026)."""
    return "Tools" if category == "tools" else display_label(CATEGORIES[category], language)


def shared_widths(needs, width):
    """The columns of a row: the same width for all, only what needs more than its share takes it from the others."""
    widths, rest = [0] * len(needs), len(needs)
    for index in sorted(range(len(needs)), key=needs.__getitem__, reverse=True):
        widths[index] = max(needs[index], width // rest)
        width, rest = width - widths[index], rest - 1
    return widths


def button_text_width(button, width, picture=0):
    """The room a tk.Button of this width leaves its text beside a picture (compound="left"): all Tk adds around it
    counts, else the caption loses a few pixels at both ends."""
    pad = button.winfo_pixels(button.cget("padx"))
    rim = button.winfo_pixels(button.cget("bd")) + button.winfo_pixels(button.cget("highlightthickness"))
    return max(1, width - picture - (3 if picture else 2) * pad - 2 * rim - 2)


def tk_lines(font, text, width, measure=None):
    """The lines Tk makes of text at wraplength width: it breaks only at spaces."""
    measure = measure or font.measure
    lines, line = [], ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if line and measure(joined) > width:
            lines.append(line)
            line = word
        else:
            line = joined
    return lines + [line] if line else lines


def word_parts(word):
    """What a word may divide into: at its joint in JOINTS, after its own hyphens, else before COMPOUND_ENDS."""
    if word in JOINTS:
        return [JOINTS[word][0] + "-", JOINTS[word][1]]
    *parts, last = word.split("-")
    if parts and last:
        return [part + "-" for part in parts if part] + [last]
    end = next((end for end in COMPOUND_ENDS if word.endswith(end) and len(word) - len(end) > 3), None)
    return [word[:-len(end)] + "-", end] if end and len(word) > 13 else [word]


def divided(text, width, measure):
    """The text with a break in each word too long for the width (word_parts); None where a part of one still does
    not fit."""
    words = []
    for word in text.split():
        if measure(word) > width:
            parts = [end for part in word_parts(word) for end in (word_parts(part) if measure(part) > width else [part])]
            if any(measure(part) > width for part in parts):
                return None
            word = "\n".join(parts)
        words.append(word)
    return " ".join(words) if any("\n" in word for word in words) else text


class LookupViewMixin:
    """Methods of GuideWindow, kept apart to keep the HUD module readable."""

    def _build_lookup_bar(self):
        bar = self.lookup_bar = tk.Frame(self.shell, bg=self.hud_bg)
        bar.columnconfigure(3, weight=1)
        bar.bind("<Configure>", self._refit_route, add="+")
        self.shell.bind("<Configure>", self._fit_lookup_bar_width, add="+")
        self.lookup_bar_style = None
        self.lookup_favorite = None
        if self.favorites_visible:
            self.lookup_favorite = self.favorite_button(bar, ("menu", "lookup"), "Nachschlagen")
            self.lookup_favorite.grid(row=0, column=4, sticky="e")
        # Classic Tk stipples disabled image buttons, obscuring the muted arrow.
        self.lookup_back = ttk.Button(bar, command=self._search_back, style="LookupBack.TButton", width=0)
        self.lookup_back.grid(row=0, column=0, sticky="nsew", padx=(0, self.layout.px(4)))
        self.lookup_home = self.small_button(bar, "", self._search_home)
        self.lookup_home.grid(row=0, column=1, sticky="nsew", padx=(0, self.layout.px(4)))
        self.lookup_input = GuideSearchEntry(bar, textvariable=self.lookup_draft, width=1)
        self.lookup_input.grid(row=0, column=3, sticky="nsew")
        self.lookup_placeholder = tk.Label(self.lookup_input, anchor="w", cursor="xterm", bd=0, padx=0)
        self.lookup_placeholder.bind("<Button-1>", lambda _: self.lookup_input.focus_force())
        self.lookup_input.bind("<FocusIn>", self._sync_lookup_placeholder)
        self.lookup_input.bind("<FocusOut>", self._sync_lookup_placeholder)
        self.lookup_input.bind("<Return>", self._submit_lookup)
        self.lookup_input.bind("<KP_Enter>", self._submit_lookup)
        self.lookup_input.bind("<Escape>", self._clear_lookup)
        self.lookup_search = self.small_button(bar, "", self._submit_lookup)
        self.lookup_search.grid(row=0, column=2, sticky="ns")  # one round field with the entry beside it
        self.lookup_hide = self.small_button(bar, "", self._hide_lookup_bar)
        self.lookup_hide.grid(row=0, column=4, sticky="nsew", padx=(self.layout.px(4), 0))
        for button in (self.lookup_home, self.lookup_hide):
            button.bind("<Enter>", lambda _event, button=button: button.configure(image=button.disc_lit), add="+")
            button.bind("<Leave>", lambda _event, button=button: button.configure(image=button.hud_icon), add="+")
        self.lookup_draft.trace_add("write", self._sync_lookup_placeholder)
        self.lookup_draft.trace_add("write", self._queue_lookup_preview)

    @property
    def search_points(self):
        """The letters of every search field in the HUD; the beginner's pages are larger throughout."""
        return 11 if self.beginner_view else 10

    def search_height(self):
        """One height for every search field in the HUD and the buttons beside it (24.12.2026: there were four); its
        ends are half circles."""
        line, px = self.ui_font(self.search_points).metrics("linespace"), self.layout.px
        return 2 * max(px(21 if self.beginner_view else 17), (line + px(12) + 1) // 2)

    def search_surface(self, parent):
        """The round ground of a search field. `line`: what its entry needs above and below its letters to fill it;
        `lead`: the room before the magnifier, clear of the round end as in the search bar."""
        theme, high = self.theme, self.search_height()
        surface = self.card_shell(parent, fill=theme.field_color, radius=high // 2, inset=0)
        surface.set_colors(fill=theme.field_color)  # a field to write in stays solid at every setting
        surface.line = max(0, (high - self.ui_font(self.search_points).metrics("linespace")) // 2 - surface.inset)
        surface.lead = max(0, high // 2 - surface.inset)
        return surface

    def _search_disc(self, button, icon, size, ink, lit=None):
        """A button of the search bar: one round picture, its sign within. Rounded corners around so small a button
        would cover the sign."""
        high, ground = self.search_height(), self.theme.control
        button.hud_icon, button.disc_lit = (disc_icon(button, high, glyph=icon, color=ink, ground=fill,
                                                      fill_share=size / (.78 * high)) for fill in (ground, lit or ground))
        button.hud_icon_key = icon, size, ink

    @property
    def search_bar_section(self):
        return "notes" if self.notes_open else self.active_guide_tab

    def _hide_lookup_bar(self):
        self.app.set_search_bar_visible(self.search_bar_section, False)

    def _sync_lookup_placeholder(self, *_):
        beginner = self.beginner_view  # the words stay beside the caret until something is typed
        if self.lookup_draft.get() or not beginner and self.lookup_input.focus_get() is self.lookup_input:
            self.lookup_placeholder.place_forget()
        else:
            # Where the typed words begin: the entry's own border is its padding.
            self.lookup_placeholder.place(x=self.layout.px(3) if beginner else 0, rely=.5, anchor="w")

    def _fit_lookup_bar_width(self, event=None):
        # The search row is as wide as the page below it; in a large window on the second monitor both keep to a
        # column in the middle (Fabi, 23.12.2026).
        inset = self.layout.page_inset(self.shell.winfo_width())
        for part in (self.lookup_bar, self.body):
            if part.winfo_manager() == "grid" and part.grid_info()["padx"] != inset:
                part.grid_configure(padx=inset)

    def _lookup_controls(self):
        if self.beginner_view:
            self._beginner_controls()
            return
        self._drop_shells()
        bar = self.lookup_bar
        section = self.search_bar_section
        if (self.welcome_sample or self.content_hidden or self.companion.boss_view.bare
                or not self.app.search_bar_visible(section)):
            bar.grid_remove()
            self._undock_header_bar(bar)
            return
        lookup = section == "lookup"
        show_back = self._search_back_action() is not None
        px, theme = self.layout.px, self.theme
        english = self.app.language == "en"
        home_labels = ("Startseite", "Home")
        if self.search_origin is not None:
            target = "notes" if self.search_origin.notes else self.search_origin.section
            labels = SEARCH_BAR_SECTIONS.get(target, ("Boss-Guide", "Boss guide"))
            home_labels = f"{labels[0]} wieder öffnen", f"Return to {labels[1]}"
        can_hide = self.experience_level != "first_steps"
        # The vertical HUD shows the bar in the header's free middle, like the campaign's objective.
        in_header = self.showing_vertical_reader_close
        style = (section, show_back, can_hide, self.desktop_mode, in_header, self.lookup_query, home_labels,
                 english, self.app.font_style, theme, self.hud_bg, self.layout.dpi, self.layout.scale,
                 self.layout.text_size, self.layout.content_scale)
        if self.lookup_favorite is not None:
            if lookup:
                self.lookup_favorite.grid()
                self.update_favorite_button(self.lookup_favorite, *self._lookup_favorite())
            else:
                self.lookup_favorite.grid_remove()
        if style == self.lookup_bar_style and bar.winfo_manager():
            return
        self.lookup_bar_style = style
        if in_header:
            self._dock_header_bar(bar)
        else:
            self._undock_header_bar(bar)
            bar.grid(row=3, column=0, sticky="ew", pady=(0, px(SEARCH_GAP)))
            self._fit_lookup_bar_width()
        high = self.search_height()
        bar.configure(bg=self.hud_bg)
        bar.rowconfigure(0, minsize=high)
        for column, there in ((0, True), (1, True), (4, not lookup and can_hide)):
            bar.columnconfigure(column, minsize=(high + px(4)) * there)
        if lookup or not can_hide:
            self.lookup_hide.grid_remove()
        else:
            self.lookup_hide.grid()
        set_command(self.lookup_back, self._search_back)
        self.lookup_back.configure(state="normal" if show_back else "disabled", cursor="hand2" if show_back else "arrow",
                                   takefocus=show_back)
        self._style_search_entry(self.lookup_input)
        self.lookup_input.configure(font=self.ui_font(self.search_points))
        self.lookup_placeholder.configure(bg=theme.field_color, fg=mix_color(theme.text, theme.field_color, .27),
                                          font=self.ui_font(self.search_points))
        self._fit_placeholder()
        self._sync_lookup_placeholder()
        size = self._icon_pixels(17 if self.desktop_mode else 15)
        back_style = self.lookup_back.cget("style")
        control_style = ttk.Style(self.lookup_back)
        skin = theme.control
        muted = mix_color(theme.text, skin, .58)
        hover = mix_color(skin, theme.text, .10)
        # Direction B: the search row's buttons and field are flat grey without an outline (Fabi, 18.12.2026).
        ground = self.hud_bg
        control_style.configure(back_style, background=ground, bordercolor=ground, lightcolor=ground, darkcolor=ground,
                                focuscolor=ground, relief="flat", padding=0, borderwidth=0, focusthickness=0)
        control_style.map(back_style, background=[], lightcolor=[], darkcolor=[], bordercolor=[],
                          relief=[("pressed", "flat")])
        square_corners(self.lookup_back)
        self._search_disc(self.lookup_back, "back", size, theme.text if show_back else muted, hover)
        back_icon = self.lookup_back.hud_icon
        self.lookup_back.configure(text="← Back" if english else "← Zurück", compound="image", image=(
            back_icon, "disabled", back_icon, "active", self.lookup_back.disc_lit))
        for button, icon, de, en in ((self.lookup_home, "home", *home_labels),
                                     (self.lookup_hide, "eye_off", "Suchleiste hier ausblenden", "Hide search on this page")):
            self._search_disc(button, icon, size, theme.text, hover)
            button.configure(text=en if english else de, compound="none", bg=ground, activebackground=ground,
                             image=button.hud_icon, highlightthickness=0, padx=0, pady=0, relief="flat",
                             overrelief="flat", bd=0, width=high - 2, height=high - 2)  # Tk on Linux adds 2
        # Direction B: round without a ring; the field shows its focus by the caret alone. The flat border keeps the
        # words off the round end. The magnifier and the entry are one field, each with its own end.
        field, sign = theme.field_color, self.lookup_search
        self.lookup_input.configure(bd=px(4), highlightthickness=0, highlightbackground=field, highlightcolor=field)
        self._set_hud_icon(sign, "lookup", size, theme.text)
        # Its corners end before the sign; the border keeps it off the words (Tk ignores padx beside a picture alone).
        sign.configure(text="Search" if english else "Suchen", compound="none", bg=field, activebackground=field,
                       highlightthickness=0, relief="flat", overrelief="flat", bd=px(6), anchor="e", padx=0, pady=0,
                       width=high // 2 + size - px(6), height=1)  # the row gives it the field's height
        for widget, ends in ((self.lookup_input, ("ne", "se")), (sign, ("nw", "sw"))):
            round_corners(widget, high // 2, field, ground, corners=ends)

    def _style_search_entry(self, entry):
        theme = self.theme
        entry.configure(bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                        selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                        font=self.ui_font(11), bd=1, relief="flat", highlightthickness=1,
                        highlightbackground=theme.field_color, highlightcolor=theme.field_color)
        if hasattr(entry, "round_again"):
            entry.round_again()
        else:
            self.round_off(entry, 8)

    def _boss_favorite(self):
        ident = self.companion.boss_id
        boss = next((row for row in self.companion.data.get("bosses", ()) if row["id"] == ident), None)
        return ("boss", ident), boss_text(boss, self.display_language)["name"] if boss else ident

    def _lookup_favorite(self):
        language = self.display_language
        category = self.lookup_category
        if self.guide_section == "boss":
            return self._boss_favorite()
        if self.lookup_entry:
            return lookup_favorite_path(self.lookup_entry), self.lookup_entry.title
        if self.lookup_campaign_result and self.lookup_choice:
            act, area = self.lookup_choice
            return ("campaign", act, area), area_label(area, language)
        if self.campaign_bonuses_open:
            return ("lookup", "campaign", CAMPAIGN_BONUS_PAGE), display_label(CAMPAIGN_BONUSES, language)
        if category == "faq" and self.lookup_subcategory in FAQ_TOPICS:
            topic = self.lookup_subcategory
            return ("lookup", "faq", topic), display_label(FAQ_TOPICS[topic][0], language)
        browser = self.lexicon
        if category == "lexicon" and browser.group != "all" and not browser.query and not browser.base:
            # One of the Lexicon's lists, not its start page.
            from poe2_lexicon_lists import group_name
            return (("lookup", "lexicon", browser.group, *filter(None, (browser.facet,))),
                    group_name(browser.group, browser.facet, language))
        if category != "all" and category in CATEGORIES:
            return ("lookup", category), page_label(category, language)
        return ("menu", "lookup"), HUD_TABS["lookup"][language == "en"]

    def inline_search(self, parent, title, initial, on_submit, *, home=None, back=None, compact=False):
        english = self.app.language == "en"
        row = tk.Frame(parent, bg=parent.cget("background"))
        row.pack(fill="x", pady=(self.layout.px(3), self.layout.px(4)))
        column = int(home is not None)
        row.columnconfigure(column, weight=1)
        if not compact:
            tk.Label(row, text=title, bg=row.cget("background"), fg=self.theme.accent,
                     anchor="w", font=self.ui_font(9, "bold")).grid(
                row=0, column=0, columnspan=column + 3, sticky="ew")
        if home is not None:
            navigation = tk.Frame(row, bg=row.cget("background"))
            navigation.grid(row=1, column=0, sticky="ns", padx=(0, self.layout.px(3)))
            button = self.small_button(navigation, "", home)
            self._style_home_button(button)
            button.pack(side="left", fill="y")
            if back is not None:
                self.back_button(self.small_button(navigation, "", back)).pack(
                    side="left", fill="y", padx=(self.layout.px(3), 0))
        field_surface = None
        if compact:
            px = self.layout.px
            # No ring in the focus either: the caret shows it, as in the search bar.
            field_surface = self.search_surface(row)
        field = GuideSearchEntry(field_surface.body if field_surface else row, width=1)
        self._style_search_entry(field)
        if compact:
            field.configure(bg=field_surface.fill, font=self.ui_font(self.search_points), highlightthickness=0, bd=0)
        field.insert(0, initial)
        if field_surface:
            field.pack(side="right", fill="x", expand=True, padx=(0, px(10)), ipady=field_surface.line)
            field_surface.grid(row=1, column=column, sticky="nsew")
        else:
            field.grid(row=1, column=column, sticky="nsew", ipady=self.layout.px(2))
        if compact:
            background = field.cget("bg")
            hint_color = mix_color(self.theme.field_color, self.theme.text, .72)
            placeholder = tk.Label(field, text=title, anchor="w", cursor="xterm", bd=0, padx=0,
                                   bg=background, fg=hint_color, font=field.cget("font"))

            def fit_placeholder(event):
                # Smaller in a narrow HUD rather than cut at the end of its field.
                fonts = [self.ui_font(points) for points in range(self.search_points, 6, -1)]
                font = next((font for font in fonts if font.measure(title) <= event.width - self.layout.px(6)), fonts[-1])
                if str(placeholder.cget("font")) != str(font):
                    placeholder.configure(font=font)

            field.bind("<Configure>", fit_placeholder, add="+")

            def sync_placeholder(event=None):
                if field.get() or field.focus_get() is field:
                    placeholder.place_forget()
                else:
                    placeholder.place(x=self.layout.px(2), rely=.5, anchor="w")

            placeholder.bind("<Button-1>", lambda _: field.focus_force())

        def submit(event=None):
            on_submit(field.get().strip())
            return "break"

        def clear(event=None):
            field.delete(0, "end")
            on_submit("")
            if compact and field.winfo_exists():
                sync_compact()
            return "break"

        field.bind("<Return>", submit)
        field.bind("<KP_Enter>", submit)
        field.bind("<Escape>", clear)
        search_label = "Search" if english else "Suchen"
        if compact:
            search = self.small_button(field_surface.body, search_label, submit)
            search.configure(bg=field_surface.fill, activebackground=field_surface.fill, highlightthickness=0, bd=0,
                             relief="flat", overrelief="flat")
            size = self._icon_pixels(15)
            self._set_hud_icon(search, "lookup", size, self.theme.text)
            search.configure(compound="none", width=size, height=size, padx=0, pady=0)
            search.pack(side="left", padx=(field_surface.lead, px(8)))
            # The way to empty the field, there while something stands in it.
            wipe = self.small_button(field_surface.body, "Clear" if english else "Leeren", clear)
            wipe.configure(bg=field_surface.fill, activebackground=field_surface.fill, highlightthickness=0, bd=0,
                           relief="flat", overrelief="flat", takefocus=False)
            self._style_market_icon_button(wipe, "close", 12)

            def sync_compact(event=None):
                sync_placeholder()
                if not field.get():
                    wipe.pack_forget()
                elif not wipe.winfo_manager():
                    wipe.pack(side="right", padx=(0, px(4)), before=field)

            for sequence in ("<FocusIn>", "<FocusOut>", "<KeyRelease>"):
                field.bind(sequence, sync_compact, add="+")
            sync_compact()
        else:
            self.small_button(row, "Clear" if english else "Leeren", clear).grid(
                row=1, column=column + 2, sticky="ns", padx=(self.layout.px(3), 0))
            self.small_button(row, search_label, submit).grid(
                row=1, column=column + 1, sticky="ns", padx=(self.layout.px(3), 0))
        return field

    def _style_home_button(self, button):
        px = self.layout.px
        size = self._icon_pixels(18)
        self._set_hud_icon(button, "home", size, self.theme.text)
        button.configure(text="Home" if self.app.language == "en" else "Startseite", compound="none", takefocus=True,
                         **self.quiet_colors(), width=size + 2 * px(6), height=size + 2 * px(3), padx=0, pady=0)

    def _submit_lookup(self, event=None):
        self._set_lookup_query(self.lookup_draft.get())
        return "break"

    def _warm_search_on_start(self, waited=0):
        """Build the search catalogue in the background SEARCH_WARMUP_DELAY_MS after the start has shown the HUD.

        The build holds the interpreter lock most of the time. Started 2 s after this window was made, it ran while
        Windows drew the first page, and the HUD stood 640 ms later (2.4 instead of 1.8 s, 20.12.2026). Without a
        finished start (SEARCH_WARMUP_START_LIMIT_MS later, or no finish_startup at all) it builds anyway.
        """
        self.search_warmup_job = None
        finished = getattr(self.app, "startup_finished_at", None)
        if finished is None:
            wait = SEARCH_WARMUP_DELAY_MS if waited < SEARCH_WARMUP_START_LIMIT_MS else 0
        else:
            wait = SEARCH_WARMUP_DELAY_MS - int(1000 * (time.monotonic() - finished))
        if wait > 0:
            self.search_warmup_job = self.window.after(wait, self._warm_search_on_start, waited + wait)
            return
        self._warm_search()
        self.search_warmup_job = self.window.after(SEARCH_WARMUP_STEP_MS, self._warm_search_pages, self.app.language)

    def _warm_search_pages(self, language, step=0):
        """Once the catalogue is there: the pages of the builds, then those of the HUD, each in a turn of its own.

        They belong to the Tk thread. Built by the first letters typed they held the HUD for about 240 ms in one piece.
        Another language ends it, the next search then builds its pages itself.
        """
        self.search_warmup_job = None
        if language != self.app.language:
            return
        if not self._warm_search().is_alive():
            if step:
                state = self.app.state
                self._runbook_search_pages(state, campaign_index(state.get("routeClues", ())),
                                           self._lookup_hotkeys(language))
                return
            if self.allows("campaign_tools"):
                self.companion.searchable_build_sections(language)
            step = 1
        self.search_warmup_job = self.window.after(SEARCH_WARMUP_STEP_MS, self._warm_search_pages, language, step)

    def _warm_search(self):
        """Start or return the background build of the search catalogue for the current language.

        The main thread never waits for this thread with join(). Garbage collection in the worker can
        release Tk images, and Tk hands that call to the main loop.
        """
        language = self.app.language
        if self.search_warmup is None or self.search_warmup[0] != language:
            def work(website=self.app.website_lexicon()):
                with BACKSTAGE.work() as pause:
                    warm_search_catalogue(language, website, pause)

            worker = Thread(target=work, name="search-warmup", daemon=True)
            worker.start()
            self.search_warmup = language, worker
        return self.search_warmup[1]

    def _queue_lookup_preview(self, *_):
        if self.lookup_preview_job is not None:
            self.window.after_cancel(self.lookup_preview_job)
            self.lookup_preview_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "all"
                and self.lookup_entry is None and self.lookup_dialog is None and not self.notes_open):
            query = self.lookup_draft.get()[:QUERY_LIMIT].strip()
            preview = query if len(query) >= 2 else ""
            if preview != self.lookup_query:
                self._warm_search()
                self.lookup_preview_job = self.window.after(220, self._preview_lookup_query)

    def _preview_lookup_query(self):
        self.lookup_preview_job = None
        if self._warm_search().is_alive():
            # Building the catalogue here would block typing for over a second. Check again shortly.
            self.lookup_preview_job = self.window.after(50, self._preview_lookup_query)
            return
        if (self.guide_section == "lookup" and self.lookup_category == "all"
                and self.lookup_entry is None and self.lookup_dialog is None and not self.notes_open):
            query = self.lookup_draft.get()[:QUERY_LIMIT].strip()
            if len(query) >= 2:
                self._remember_search_origin()
            self._set_lookup(query=query if len(query) >= 2 else "", preserve_draft=True)

    def _clear_lookup(self, event=None):
        self.lookup_draft.set("")
        if self.guide_section == "lookup" and self.lookup_query and not self.notes_open:
            self._set_lookup_query("")
        return "break"

    def reset_lookup(self):
        self.lookup_search_context = None
        self.build_from_lookup = False
        self.lookup_category, self.lookup_query, self.lookup_choice = "all", "", None
        self.lookup_entry, self.lookup_campaign_result, self.lookup_page = None, False, 0
        self.lookup_subcategory = ""
        self.lookup_faq_overview = False
        self.market_type = self.market_query = ""
        self.market_show_all = False
        self.lookup_history.clear()
        self.game_settings_filter = "", ""
        self.game_settings_expanded.clear()
        self.lexicon = LexiconBrowser(detail_overrides=self.lexicon.detail_overrides)
        self.lookup_draft.set("")

    def _lookup_home(self, tab=None):
        """The search's start page, on the given tab (faq, builds, market) or the one chosen last."""
        if tab:
            self.lookup_home_tab = tab
        self._lookup_home_state()
        if self.guide_section == "lookup":
            self.refresh_guide()
        else:
            self.select_guide_section("lookup")

    def _lookup_home_state(self):
        self.search_origin = None
        self.lookup_launch = None
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        self.route_canvas.yview_moveto(0)

    def open_build_choice(self, *, back=True):
        """The page to choose a build on. back: Back leads to where one came from, not to the search's start page."""
        origin = self._capture_search_origin() if back else None
        self._lookup_home_state()
        self.search_origin, self.lookup_category = origin, "builds"
        if self.guide_section == "lookup":
            self.refresh_guide()
        else:
            self.select_guide_section("lookup", preserve_lookup=True)

    def _lookup_state(self):
        return (self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
                self.lookup_subcategory, self.lookup_choice, self.lookup_campaign_result,
                self.market_type, self.market_query, self.market_show_all, self.lookup_search_context,
                self.lookup_faq_overview, self._lexicon_list())

    def _lexicon_list(self):
        """Which of the Lexicon's lists stands on the page, None outside the Lexicon."""
        browser = self.lexicon
        return (browser.group, browser.facet, browser.base) if self.lookup_category == "lexicon" else None

    def _remember_lookup(self):
        self.lookup_launch = None
        state = self._lookup_state()
        if not self.lookup_history or self.lookup_history[-1] != state:
            self.lookup_history.append(state)

    def _lookup_back(self):
        if not self.lookup_history:
            self._search_home()
            return
        state = self.lookup_history.pop()
        self._restore_lookup_state(state)
        left, scroll = self.campaign_page_scroll
        self.restore_route_scroll = scroll if left == state else None
        try:
            self.refresh_guide()
        finally:
            self.restore_route_scroll = None
        if left == state and scroll and self.staged_rows is None:
            # A page shown at once gets its height only now: the same spot of it again.
            self.window.after_idle(lambda: self.app.closed or self.route_canvas.yview_moveto(scroll))

    def _restore_lookup_state(self, state):
        (self.lookup_category, self.lookup_query, self.lookup_entry, self.lookup_page,
         self.lookup_subcategory, self.lookup_choice, self.lookup_campaign_result,
         self.market_type, self.market_query, self.market_show_all, self.lookup_search_context,
         self.lookup_faq_overview, lexicon) = state
        if lexicon:
            self.lexicon.group, self.lexicon.facet, self.lexicon.base = lexicon
        if self.lookup_entry and self.lookup_entry.target == GAME_SETTINGS_GUIDE:
            self.lookup_entry = game_settings_guide(self.display_language)
        self.lookup_draft.set(self.lookup_query)
        self.route_canvas.yview_moveto(0)

    def _capture_search_origin(self):
        section = self.guide_section
        tab = self.active_guide_tab
        lookup = campaign = build = atlas = boss = None
        if tab == "lookup":
            lookup = (self._lookup_state(), tuple(self.lookup_history), self.lexicon,
                      self.affix_browser, self.game_settings_filter, self.game_settings_expanded.copy())
        if section == "quest":
            campaign = (self.live_tracker_context, self.live_tracker_section,
                        self.live_tracker_compact_override, self.objective_details)
        if tab == "build":
            panel = self.companion
            build = self.app.build_id, panel.stage_id, panel.build_topic, panel.build_phases_expanded
        if tab == "endgame":
            reader = self.endgame
            fields = ("tab", "page", "details", "focus_title", "stage_index", "progression_topic",
                      "device_explore", "farm_step", "quest_index", "quest_step", "quest_jump",
                      "quest_category_state", "slot_index",
                      "build_index", "layer_index", "craft_view", "preset_index", "lower_tiers")
            atlas = self.endgame_page, tuple(self.endgame_history), {k: getattr(reader, k) for k in fields}
        if section == "boss":
            boss = self.companion.boss_id, self.boss_return_section
        return SearchOrigin(section, self.notes_open, self.endgame_mode, self.page_scroll(), lookup, campaign, build,
                            atlas, boss)

    def _open_page(self):
        """What tells one page of the HUD from another."""
        panel = self.companion
        return (self.guide_section, self._lookup_state(), self.endgame_page, self.app.build_id, panel.stage_id,
                panel.build_topic, panel.boss_id)

    def _remember_lookup_launch(self):
        if self.search_origin is None and (self.guide_section != "lookup" or self.notes_open):
            self.lookup_launch = self._capture_search_origin(), self._current_search_context()

    def _remember_search_origin(self):
        if self.search_origin is None:
            if (self.lookup_launch and self.guide_section == "lookup" and self.lookup_category == "all"
                    and not self.lookup_query and self.lookup_entry is None and not self.notes_open):
                self.search_origin, self.lookup_search_context = self.lookup_launch
            else:
                self.search_origin = self._capture_search_origin()
        self.lookup_launch = None

    def _lookup_has_subpage(self):
        return bool(self.lookup_query or self.lookup_category != "all" or self.lookup_entry is not None)

    def _tab_home_action(self):
        if self.notes_open:
            return self.close_notes
        if self.guide_section == "boss":
            return {"lookup": self._lookup_home, "endgame": self._open_endgame_home}.get(
                self.boss_return_section, self._close_boss)
        if self.guide_section == "lookup" and self._lookup_has_subpage():
            return self._lookup_home
        if self.guide_section == "build":
            if self.companion.build_topic or self.companion.build_phases_expanded:
                return self.companion._open_build_page
            if self.companion.build_browse:
                return lambda: self.companion._browse_builds("")
        if self.guide_section == "endgame" and self.endgame_page != "home":
            return self._open_endgame_home
        if self.guide_section == "quest":
            if back := self.hideout_back_action():
                return back
            if self.showing_objective_bar:
                return self._toggle_objective_details if self.objective_details else None
            default_tips = (self.view_mode != "modern" and self.live_tracker_section == "Tipps" and self.live_tracker_context
                            and (self._act_one_focus_topic() or self._town_tip_id(self.live_tracker_context[0]) is not None))
            if self.focus_mode and self.live_tracker_section and not default_tips:
                return lambda: self._toggle_tracker_section(self.live_tracker_section)
        return None

    def _search_back_action(self):
        return self._beginner_back_action() if self.beginner_view else self._default_back_action()

    def _default_back_action(self):
        if self.notes_open:
            return self.close_notes
        if self.guide_section == "boss":
            return self._boss_back
        if self.guide_section == "lookup" and (
                self.lookup_history or self._lookup_has_subpage() or self.search_origin is not None):
            return self._lookup_back
        if self.guide_section == "build" and self.build_from_lookup:
            return lambda: self.select_guide_section("lookup")
        if self.guide_section == "build" and self.companion.build_browse:
            return self.companion._browse_builds
        if self.guide_section == "endgame" and (
                self.endgame_page != "home" or self.endgame_history or self.endgame_from_lookup):
            return self._back_from_endgame
        return self._tab_home_action()

    def _search_back(self):
        if action := self._search_back_action():
            action()

    def _search_home(self):
        origin = self.search_origin
        self.search_origin = None
        self.lookup_launch = None
        if origin is None or not self.section_available(origin.section):
            if action := self._tab_home_action():
                action()
            return
        self._apply_search_origin(origin)

    def _apply_search_origin(self, origin):
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        self.endgame_mode = origin.endgame_mode and self.section_available("endgame")
        self.endgame_from_lookup = False
        if origin.lookup is not None:
            state, history, lexicon, affixes, settings_filter, expanded = origin.lookup
            if self.lookup_category_available(state[0]) and (state[2] is None or self.lookup_entry_available(state[2])):
                self.lookup_history[:] = history
                self.lexicon, self.affix_browser = lexicon, affixes
                self.game_settings_filter, self.game_settings_expanded = settings_filter, expanded
                self._restore_lookup_state(state)
        if origin.campaign is not None:
            context, heading, compact, detail = origin.campaign
            checks = self.app.checklist
            zone = self.app.state.get("progress", {}).get("currentAct", "")
            if context and context[:3] == (zone_key(zone), checks["character"], checks["runId"]):
                self.live_tracker_context = context
                self.live_tracker_section = heading
                self.live_tracker_compact_override = compact
                self.objective_details = detail
        if origin.build is not None:
            key, stage, topic, expanded = origin.build
            if key != self.app.build_id and (not key or any(b["id"] == key for b in self.companion.available_builds())):
                self.app.select_build(key)
            self.companion.build_id = key
            self.companion.stage_id, self.companion.build_topic = stage, topic
            self.companion.build_phases_expanded = expanded
        if origin.atlas is not None:
            self.endgame_page, history, fields = origin.atlas
            self.endgame_history[:] = history
            for key, value in fields.items():
                setattr(self.endgame, key, value)
            self.endgame.invalidate()
        if origin.boss is not None:
            self.companion.boss_id, self.boss_return_section = origin.boss
        self.guide_section = origin.section
        self._layout_controls()
        self._style_tabs()
        # A staged page is shown later; it takes over the stored position instead of the top.
        self.restore_route_scroll = origin.scroll
        try:
            self.refresh_guide()
        finally:
            self.restore_route_scroll = None
        self.due_scroll = (self._open_page(), origin.scroll) if self.page_due else None
        if origin.notes:
            self.toggle_notes()
        self._scroll_widget().yview_moveto(origin.scroll)

    def _page_tab_title(self):
        language = self.display_language
        english = language == "en"
        if (tool := self.tool_shown()) is not None:
            return tool.name
        if self.notes_open:
            return SEARCH_BAR_SECTIONS["notes"][english]
        section = self.guide_section
        if section == "lookup":
            if self.lookup_entry is not None:
                return self.lookup_entry.title
            if self.lookup_category == "market" and self.market_type in MARKET_TYPES:
                return display_label(MARKET_TYPES[self.market_type], language)
            if self.lookup_query:
                return f"“{self.lookup_query}”" if english else f"„{self.lookup_query}“"
            if self.campaign_bonuses_open:
                return display_label(CAMPAIGN_BONUSES, language)
            if self.lookup_category in PAGES_OF_ITS_OWN:
                return display_label(PAGES_OF_ITS_OWN[self.lookup_category], language)
            if self.lookup_category in CATEGORIES:
                return page_label(self.lookup_category, language)
        elif section == "boss":
            boss = next((boss for boss in self.companion.data.get("bosses", ())
                         if boss["id"] == self.companion.boss_id), None)
            if boss:
                return boss_text(boss, self.app.language)["name"]
        elif section == "endgame":
            if self.endgame.focus_title:
                return self.endgame.focus_title
            if self.endgame_page in ATLAS_TABS:
                return display_label(ATLAS_TABS[self.endgame_page][0], language)
        elif section == "build":
            build = self.companion.current_build()
            if build:
                return build["name"]
        elif section == "quest":
            return self.area_name or display_label(CATEGORIES["campaign"], language)
        return SEARCH_BAR_SECTIONS.get(section, ("", ""))[english]

    def _sync_page_tabs(self):
        bar = self.page_tab_bar
        if not (self.desktop_mode and not self.content_hidden and self.welcome_sample is None):
            if bar.winfo_manager():
                bar.grid_remove()
            return
        tabs = self.page_tabs
        tabs[self.page_tab_index] = tabs[self.page_tab_index]._replace(title=self._page_tab_title())
        if not bar.winfo_manager():
            bar.grid(row=1, column=0, sticky="ew", pady=(0, self.layout.px(4)))
        width = bar.winfo_width()
        signature = (tuple(tab.title for tab in tabs), self.page_tab_index, width, self.theme, self.hud_bg,
                     self.menu_surface, self.layout.dpi, self.layout.scale, self.layout.text_size,
                     self.app.font_style, self.display_language,
                     tabs[0].tool is not None)
        if signature != self.page_tab_signature:
            self.page_tab_signature = signature
            self._draw_page_tabs(width)

    def _draw_page_tabs(self, width):
        bar = self.page_tab_bar
        for child in bar.winfo_children():
            child.destroy()
        bar.configure(bg=self.hud_bg)
        px, theme = self.layout.px, self.theme
        english = self.display_language == "en"
        font, close_font = self.ui_font(10, "bold"), self.ui_font(11)
        tabs = self.page_tabs
        closable = len(tabs) > 1 or tabs[0].tool is not None
        gap = px(4)
        height = font.metrics("linespace") + px(10)
        # Direction B (Fabi, 18.12.2026): round grey tabs without a frame, the open one in the theme's blue, the
        # titles white; "+" is a round grey disc of its own. Pills like every other switch (Fabi, 22.12.2026), so the
        # words keep clear of the round ends.
        radius = height // 2
        pad = max(px(10), radius - px(1))
        tile = theme.control
        muted = mix_color(theme.text, tile, .4)
        add_width = height + gap
        close_width = close_font.measure("×") + px(4) + pad if closable else 0
        # As wide as the longest name wants: in a tab the tool's own name stands nowhere else (24.12.2026).
        named = max(font.measure(tab.title or HUD_TABS["lookup"][english]) for tab in tabs)
        wanted = min(px(340), max(px(210), named + pad + (close_width + px(8) if closable else pad) + 2))
        slot = min(wanted, max(px(56), (max(1, width) - add_width) // len(tabs) - gap))
        hints = []

        def fit(text):
            limit = max(1, slot - close_width - (pad if closable else 2 * pad) - 2)
            if font.measure(text) <= limit:
                return text
            while text and font.measure(text + "…") > limit:
                text = text[:-1]
            return text.rstrip() + "…"

        for index, tab in enumerate(tabs):
            active = index == self.page_tab_index
            fill = theme.active if active else tile
            cell = tk.Frame(bar, bg=fill, width=slot, height=height, cursor="hand2")
            cell.pack_propagate(False)
            cell.pack(side="left", padx=(0, gap))
            title = tab.title or HUD_TABS["lookup"][english]
            # Without bd=0 Windows takes four pixels of each label for an edge: the end of a shortened name was cut off.
            label = tk.Label(cell, text=fit(title), font=font, bg=fill, fg=theme.text, anchor="w", bd=0, padx=0,
                             cursor="hand2")
            if closable:
                close = tk.Label(cell, text="×", font=close_font, bg=fill, fg=muted, bd=0, padx=px(2), cursor="hand2")
                close.pack(side="right", fill="y", padx=(0, pad - px(2)))
                close.bind("<Button-1>", lambda _event, index=index: self._close_page_tab(index))
                close.bind("<Enter>", lambda _event, close=close: close.configure(fg=theme.text))
                close.bind("<Leave>", lambda _event, close=close: close.configure(fg=muted))
                hints.append((close, "Close tab" if english else "Tab schließen"))
            label.pack(side="left", fill="both", expand=True, padx=(pad, 0 if closable else pad))
            round_corners(cell, radius, fill, self.hud_bg)
            if closable:  # the corners on the right stand on the ×
                for corner in cell.round_marks[1:3]:
                    corner.bind("<Button-1>", lambda _event, index=index: self._close_page_tab(index))
            for widget in (cell, label):
                widget.bind("<Button-1>", lambda _event, index=index: self._switch_page_tab(index))
                widget.bind("<Button-2>", lambda _event, index=index: self._close_page_tab(index))
            if label.cget("text") != title:
                hints.append((label, title))
        holder = tk.Frame(bar, bg=self.hud_bg, width=height, height=height)
        holder.pack_propagate(False)
        holder.pack(side="left")
        # On a disc of its own: corners around so small a tile would cover the "+".
        add = tk.Label(holder, text="+", font=self.ui_font(12, "bold"), bg=self.hud_bg, bd=0, padx=0, pady=0,
                       compound="center", fg=theme.text if len(tabs) < PAGE_TAB_LIMIT else muted, cursor="hand2")
        add.pill = pill_image(add, height, height, tile)
        add.configure(image=add.pill)
        add.pack(fill="both", expand=True)
        for widget in (holder, add):
            widget.bind("<Button-1>", lambda _event: self._new_page_tab())
        hints.append((add, "New tab" if english else "Neuer Tab"))
        self.page_tab_hints = tuple(hints)

    def _bind_new_page_tab(self, widget, action):
        """Middle click, right click or Ctrl+click opens the target in a new tab, as in a browser."""
        def open_new(_event):
            self._open_in_new_page_tab(action)
            return "break"

        widget.bind("<Button-2>", open_new)
        widget.bind("<Button-3>", open_new)
        widget.bind("<Control-Button-1>", open_new)

    def _open_in_new_page_tab(self, action):
        if self.app.locked_mouse_passthrough:
            return
        if not self.desktop_mode or len(self.page_tabs) >= PAGE_TAB_LIMIT:
            action()
            return
        self._store_page_tab()
        # The new tab starts from the current page; its browsers must not change the stored ones.
        self.lexicon = dataclass_replace(self.lexicon)
        if self.affix_browser is not None:
            self.affix_browser = dataclass_replace(self.affix_browser)
        self.page_tabs.append(PageTab(None, None, None, ""))
        self.page_tab_index = len(self.page_tabs) - 1
        self.place_tool()
        action()
        self._sync_page_tabs()

    def _store_page_tab(self):
        self.page_tabs[self.page_tab_index] = PageTab(self._capture_search_origin(), self.search_origin,
                                                      self.lookup_launch, self._page_tab_title(), self.tool_shown())

    def _show_page_tab(self, index):
        self.page_tab_index = index
        tab = self.page_tabs[index]
        if tab.origin is None or not self.section_available(tab.origin.section):
            self._lookup_home()
        else:
            self._apply_search_origin(tab.origin)
            self.search_origin, self.lookup_launch = tab.search_origin, tab.launch
            self._lookup_controls()
        self.place_tool()
        self._sync_page_tabs()

    def _switch_page_tab(self, index):
        if self.app.locked_mouse_passthrough or index == self.page_tab_index or not 0 <= index < len(self.page_tabs):
            return
        self._store_page_tab()
        self._show_page_tab(index)

    def _new_page_tab(self):
        if self.app.locked_mouse_passthrough or len(self.page_tabs) >= PAGE_TAB_LIMIT:
            return
        self._store_page_tab()
        self.page_tabs.append(PageTab(None, None, None, ""))
        self._show_page_tab(len(self.page_tabs) - 1)
        self.lookup_input.focus_set()

    def _close_page_tab(self, index):
        tabs = self.page_tabs
        if self.app.locked_mouse_passthrough or not 0 <= index < len(tabs):
            return
        if (tool := tabs[index].tool) is not None:
            tool.on_close()
            if tool.winfo_exists():  # it asked first and stays
                return
        if len(tabs) < 2:
            return
        del tabs[index]
        if index == self.page_tab_index:
            self._show_page_tab(min(index, len(tabs) - 1))
        else:
            if index < self.page_tab_index:
                self.page_tab_index -= 1
            self._sync_page_tabs()

    def _set_lookup(self, category=None, *, subcategory=None, query=None, entry=None, page=0,
                    preserve_draft=False, market_query=None):
        if not self.section_available("lookup"):
            return
        if category is not None and not self.lookup_category_available(category):
            return
        if entry is not None and not self.lookup_entry_available(entry):
            return
        if (self.desktop_mode and category == "market" and entry is None and not query and not market_query
                and self.allows("campaign_tools")):
            # The large market has the room for prices with their history (Fabi, 23.12.2026: the rows were very wide,
            # price and history small).
            self.app.open_market_window(subcategory or None, self.market_league)
            return
        new_category = category is not None and category != self.lookup_category
        new_subcategory = subcategory is not None and subcategory != self.lookup_subcategory
        navigating = new_category or new_subcategory
        switching_faq_topic = (self.lookup_faq_overview and self.lookup_category == category == "faq"
                               and subcategory in FAQ_TOPICS and entry is None)
        opening_entry = entry is not None and entry != self.lookup_entry
        if (navigating and not switching_faq_topic) or opening_entry:
            self._remember_lookup()
        if navigating:
            self.lookup_category = category or self.lookup_category
            self.lookup_subcategory = subcategory or ""
            self.lookup_faq_overview = switching_faq_topic or (
                self.lookup_category == "faq" and not self.lookup_subcategory and entry is None)
            self.market_type = self.lookup_subcategory if self.lookup_category == "market" else ""
            self.market_query = ""
            self.market_show_all = False
        if navigating or entry is not None:
            self.lookup_query = ""
            self.lookup_draft.set("")
        if query is not None:
            self.lookup_query = query[:QUERY_LIMIT].strip()
            if not preserve_draft:
                self.lookup_draft.set(self.lookup_query)
        if market_query is not None:
            self.market_query = market_query
        self.lookup_entry = entry
        self.lexicon.variant_page = 0
        self.lookup_campaign_result = False
        self.lookup_page = page
        self.route_canvas.yview_moveto(0)
        self.refresh_guide()

    def _current_search_context(self):
        if self.notes_open:
            return ("notes", "", "")
        if self.guide_section == "quest":
            return ("campaign", zone_key(self.app.state.get("progress", {}).get("currentAct")), "")
        if self.guide_section == "boss":
            return ("boss", self.companion.boss_id, "")
        if self.guide_section == "build":
            current = getattr(self, "build_reference_context", ())
            return ("builds", *current) if len(current) == 2 else ("builds", self.app.build_id, "")
        if self.guide_section == "endgame":
            return ("atlas", self.endgame_page, "")
        if self.lookup_category == "all":
            return self.lookup_search_context
        if self.lookup_category == "lexicon":
            return ("lexicon", self.lexicon.group, "")
        if self.lookup_category == "campaign" and self.lookup_choice:
            return ("campaign", self.lookup_choice[1], "")
        return (self.lookup_category, self.lookup_subcategory, "")

    def _set_lookup_query(self, query):
        query = query[:QUERY_LIMIT].strip()
        if not query and (self.guide_section != "lookup" or self.notes_open):
            return
        if query:
            self._remember_search_origin()
        context = self._current_search_context()
        if self.lookup_dialog:
            self.lookup_dialog.destroy()
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        self.reset_lookup()
        if self.guide_section != "lookup":
            self.guide_section = "lookup"
            self._layout_controls()
        self.lookup_search_context = context if query else None
        self._set_lookup(query=query)

    def _lookup_campaign_boss(self):
        zone = str(self.app.state.get("progress", {}).get("currentAct") or "")
        bosses = self.companion.bosses_here(zone)
        return next((boss for boss in bosses if boss["id"] == self.companion.boss_id), None) or (
            bosses[0] if len(bosses) == 1 else None)

    def _lookup_menu_entries(self, language):
        english = language == "en"

        def menu(target, labels, *aliases, parent=(), content=(), scopes=(), league="", artwork=""):
            label = display_label(labels, language)
            if parent:
                label = f"{display_label(parent, language)} · {label}"
                aliases += tuple(f"{group} {name}" for group, name in zip(parent, labels))
            else:
                aliases += tuple(labels)
            return make("overlay-menu", label, target, aliases=aliases, content=content, scopes=scopes, league=league,
                        artwork=artwork)

        settings = ("Optionen", "Optionen", "Settings")
        yield menu(("settings",), settings, "Einstellungen", "Preferences")
        for page, (de, en) in SETTINGS_TABS.items():
            # The page names before the options were rebuilt still find their new pages.
            aliases = {"builds": ("Build-Einstellungen", "Build settings", "Build einfügen", "Paste a build",
                                  "Build schließen", "Close build", "Builds anzeigen", "Show builds"),
                       "groesse": ("Aussehen", "Appearance", "Zoom"),
                       "anordnung": ("Spielansicht", "In-game view", "Spielansicht & Bedienung", "HUD & Bedienung",
                                     "HUD & Controls"),
                       "tasten": ("Tastenkürzel", "Shortcuts", "Hotkeys", "Keybinds"),
                       "handeln": ("Preischeck", "Item prüfen", "Item check", "Handeln & Preise", "Trade & prices"),
                       "ohne_hud": ("Nur Preis-Check", "Price check only", "HUD verstecken", "Hide HUD", "Without HUD"),
                       # "Leveln" held all campaign pages until 20.12.2026; the name finds the first.
                       "kampagne": ("Spiel", "Gameplay", "Leveln", "Levelling"),
                       "bosse": ("Level & Speedrun",),
                       "streamen": ("Website & Clips", "Website", "OBS"),
                       "start": ("Start & Updates", "Startup & updates")}.get(page, ())
            yield menu(("settings", page), (de, de, en), *PAGES[page].name, *aliases,
                       f"Einstellungen {de}", f"Preferences {en}", parent=settings)

        for tab in ("quest", "build", "lookup"):
            de, en, _ = HUD_TABS[tab]
            target = ("home",) if tab == "lookup" else ("tab", tab)
            aliases = {"lookup": ("Runbook-Suche", "Runbook search", "Overlay-Suche", "Companion-Suche", "Companion search",
                                  "Nachschlagen Startseite"),
                       # The tab was called Kampagne until 18.12.2026; the old name still finds it.
                       "quest": ("Kampagne", "Campaign", "Aktuelles Gebiet", "Current area")}.get(tab, ())
            yield menu(target, (de, de, en), *aliases)
        yield menu(("notes",), ("Notizen", "Notizen", "Notes"), "Eigene Notizen", "My notes",
                   content=(self._read_saved_notes().text,))
        yield menu(("campaign-boss",), ("Boss-Guide zum Gebiet", "Boss-Guide zum Gebiet", "Area boss guide"),
                   "Boss-Guide", "Boss Guide", "Boss-Guides", "Boss Guides")
        yield menu(("endgame", "boss"), ("Endgame-Boss-Guide", "Endgame-Boss-Guide", "Endgame boss guide"),
                   "Atlas boss guide")

        builds, market = CATEGORIES["builds"], CATEGORIES["market"]
        choose_build = ("Build auswählen", "Build auswählen", "Choose build")
        label = choose_build if self.experience_level == "first_steps" else builds
        yield menu(("lookup", "builds"), label, "Builds durchsuchen", "Browse builds", *choose_build)
        yield menu(("lookup", "builds", "all"), ("Alle Builds", "Alle Builds", "All builds"))
        german_classes = dict(build_classes("de"))
        for key, name in build_classes("en"):
            yield menu(("lookup", "builds", key), (german_classes[key], name, name), parent=builds)
        yield menu(("import-build",), ("Build importieren", "Build importieren", "Import build"), "Build-Import", "Build import")

        yield menu(("lookup", "market"), market, "Alle Kategorien", "All categories", "Market", "Markt")
        market_aliases = {"Fragments": ("Fragmente", "Fragments"), "Delirium": ("Delirium",),
                          "Breach": ("Breach", "Riss"), "SoulCores": ("Seelenkern", "Soul Core"),
                          "Forgemarks": ("Schmiedespur", "Forgemark", "Blutspur", "Bloodmark", "Blutviole", "Bloodvial")}
        for kind, labels in MARKET_TYPES.items():
            yield menu(("lookup", "market", kind), labels, *market_aliases.get(kind, ()),
                       parent=market, scopes=MARKET_SEARCH_SCOPES[kind], league=market_category_league(kind))

        yield menu(("lookup", "tools"), ("Tools", "Tools", "Tools"), "Alle Tools", "All tools", *TOOL_WORDS,
                   artwork=LOOKUP_HOME_TAB_ART["tools"])
        yield from tool_entries(self, language)

        faq_topics = self._available_faq_topics(language)
        yield menu(("lookup", "faq"), CATEGORIES["faq"])
        for key, (names, _, _) in FAQ_TOPICS.items():
            if key in faq_topics:
                yield menu(("lookup", "faq", key), names, parent=CATEGORIES["faq"])
        yield menu(("lookup", "shortcuts"), CATEGORIES["shortcuts"])
        yield from shortcut_pages(language)
        yield menu(("lookup", "constructs"), CATEGORIES["constructs"], "Konstrukt-Maps")
        yield menu(("lookup", "campaign", CAMPAIGN_BONUS_PAGE), CAMPAIGN_BONUSES,
                   "Permanente Belohnungen", "Kampagnenbelohnungen", "Questbelohnungen", "Skillpunkte",
                   "Waffenset-Punkte", "Weapon set points", "Wille", "Spirit", "Widerstände", "Resistances",
                   "Campaign rewards", "Permanent rewards", "Quest rewards")
        yield menu(("lexicon",), ("Lexikon", "Lexikon", "Lexicon"), "Nachschlagewerk", "Glossar", "Glossary")
        yield menu(("league-lexicon",), ("Liga-Mechaniken", "Liga-Mechaniken", "League mechanics"), "Lexikon Liga", "Lexicon league")

        for page, (labels, _) in ATLAS_TABS.items():
            aliases = ("Kartenapparat", "Map Device", "Kartengerät", "Tafelplätze", "Tablet slots", "Tafeln", "Tablets",
                       "Farming", "Farming-Strategie", "Farming strategy") if page == "farm" else ()
            yield menu(("endgame", page), labels, *aliases, parent=("Atlas", "Atlas", "Atlas"))

    def _lookup_areas(self, state, index):
        language = self.app.language
        areas = CATALOG.get("areas", {})
        aliases = term_aliases(language) | term_aliases("en")  # the route has the English names
        client_ids = {zone_key(name): ident for ident, name in server.CLIENT_AREA_IDS.items()}

        def guide_lines(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, list):
                for row in value:
                    yield from guide_lines(row)
            elif isinstance(value, dict):
                for key, row in value.items():
                    if key not in {"termRefs", "accents"}:
                        yield from guide_lines(row)

        fields = ("cue", "instruction", "note", "target", "veteranText", "compactSteps", "gameplayTip",
                  "layoutSteps", "areaRewards", "campsiteTip", "mudBurrowTip")
        for act, places in index.items():
            for area, _title in campaign_rows(places, language):
                canonical = places[area]
                names = areas.get(area, {})
                term = TERM_CATALOG.get(aliases.get(term_key(canonical)), {})
                labels = term_labels(term, language)
                title = names.get(language, labels[0] if labels else canonical)
                content = []
                clues = area_clues(state, canonical)
                diagram = CATALOG.get("areaLayouts", {}).get(campaign_layout_id(CATALOG, canonical, clues), {})
                for section in diagram.get("sections", ()):
                    content.append(section["heading"])
                guide_rows = (line for section in diagram.get("sections", ()) for line in section["lines"])
                for line in chain(guide_rows, diagram.get("steps", ())):
                    content.extend(line[lang] for lang in LANGUAGES if line.get(lang))
                content.extend(guide_lines(CATALOG.get("areaNotes", {}).get(client_ids.get(area), {})))
                for clue in clues:
                    content.extend(guide_lines([clue.get(field) for field in fields]))
                    ident = clue["id"]
                    for source in ("routes", "routeEdits"):
                        content.extend(guide_lines(CATALOG.get(source, {}).get(ident, {})))
                translated_act = act.replace("Act ", "Akt ")
                yield act, area, title, (canonical, act, translated_act, *names.values(),
                                         *term.get("aliases", ()), *term.get("routeAliases", ())), content

    def _runbook_search_pages(self, state, index, hotkeys):
        """The HUD's own pages as the search reads them, kept until something in them changes."""
        language = self.app.language
        website = self.app.website_lexicon()
        builds = tuple(self.companion.available_builds())
        bosses = tuple(self.companion.data.get("bosses", ()))
        # State polling replaces the route list even when only player progress changes.
        # Reuse normalized pages until their inputs, language, or hotkeys actually change.
        key = (language, self.guide_mode, state.get("routeClues"), hotkeys, builds, bosses, website)
        cached = getattr(self, "_runbook_search_index", None)
        if cached is None or cached[0] != key:
            pages = lookup_entries(language, self._lookup_areas(state, index),
                                   {"builds": builds, "bosses": bosses}, hotkeys, self.guide_mode,
                                   website=website, search_catalogue=True)
            self._runbook_search_index = key, tuple(pages)
        return self._runbook_search_index[1]

    def _runbook_search_entries(self, state, index, hotkeys):
        language = self.app.language
        yield from self._runbook_search_pages(state, index, hotkeys)
        yield from self._lookup_menu_entries(language)
        if self.allows("campaign_tools"):
            yield from self.companion.searchable_build_sections(language)
        if self.market_listed:
            yield from self.app.market.search_entries(language, self.market_league)

    def _render_lookup(self, state, index, respec_level, market):
        language = self.app.language
        english = language == "en"
        parent = self.route_rows
        if self.campaign_book_open:
            self._render_campaign_book(parent, state, index, language)
            return
        if self.map_index_open:
            self._render_map_index(parent, language)
            return
        if self.campaign_bonuses_open:
            self._render_campaign_bonuses(parent, state, index)
            return
        if self.lookup_category == "wayfinder":
            self._render_wayfinder_detail(parent, self.lookup_subcategory, language)
            return
        if self.render_beginner_page(parent):
            return
        if market is not None:
            self._render_market(parent, market, language)
            return
        if self.lookup_category == "market":
            self._lookup_grid(self._tile_card(parent), self._market_tiles(language), shortcuts="market-categories")
            if not self.desktop_mode and self.allows("experimental"):
                px = self.layout.px
                tile = self._market_item_check_tile(language)
                surface, _ = self._lookup_shortcut_card(parent, tile, padding=(px(6), px(4)), icon_size=22, points=10)
                surface.pack(fill="x", pady=(px(5), 0))
            return
        if self.lookup_category == "lexicon":
            render_lexicon(self, parent)
            return
        if self.lookup_entry:
            entry = self.lookup_entry
            if entry.target == GAME_SETTINGS_GUIDE:
                render_game_settings(self, parent, entry)
                return
            if entry.target == "respec":
                render_respec(self, parent, respec_level)
                return
            if entry.target == "regex":
                render_regex(self, parent)
                return
            if entry.target == "affixes":
                render_affix_tool(self, parent)
                return
            if entry.target == FILTERBLADE:
                render_filterblade(self, parent)
                return
            if entry.target == "crafting-helper":
                render_craft_helper(self, parent)
                return
            if entry.target == POB_CONVERTER:
                render_pob_converter(self, parent)
                return
            if entry.category == "faq":
                self._render_faq(parent, entry, language)
                return
            if entry.category == "constructs":
                self._render_construct(parent, entry, language)
                return
            if entry.category == "tips" and entry.target not in AFFIX_TIPS:
                self._render_tip(parent, entry, language)
                return
            self.pack_message(parent, entry.title, tone="gold")
            if entry.category == "tips":
                render_affix_tip(self, parent, entry.target)
            elif entry.category == "builds":
                self.pack_message(parent, entry.target["author"], tone="muted", points=10)
                self.small_button(parent, "Open build" if english else "Build öffnen",
                                  lambda: self.app.show_build_guide(entry.target["id"])).pack(anchor="w", pady=4)
            else:
                for line in entry.details:
                    if line:
                        self.pack_message(parent, line)
                url = entry.url or (entry.target.get("url") if isinstance(entry.target, dict) else None)
                if url:
                    self.small_button(parent, "Read on buildschmiede.de" if english else "Auf buildschmiede.de lesen",
                                      lambda: webbrowser.open(url)).pack(anchor="w", pady=(4, 0))
            return
        if not self.lookup_query and self.lookup_category == "all":
            self._render_lookup_home(parent, language, state, index)
            return
        if self.lookup_category == "constructs":
            overview = construct_catalog()
            if overview and not self.lookup_query:
                title = display_label(CATEGORIES["constructs"], language)
                self.section_heading_band(parent, title, "endgame", info=overview["hinweis_" + language])
        if self.lookup_category == "builds":
            self.companion.render_build_choice(parent, self.lookup_subcategory,
                                               lambda selection: self._set_lookup("builds", subcategory=selection))
            return
        if self.lookup_category == "tools":
            render_tools_page(self, parent, language)
            return
        if self.lookup_category == "shortcuts" and not self.lookup_subcategory:
            self._lookup_grid(self._tile_card(parent), self._shortcut_tiles(language), shortcuts="shortcuts")
            return
        if (self.lookup_category, self.lookup_subcategory) == ("shortcuts", "game"):
            self._render_game_keys(parent, language)
            return
        if self.lookup_category == "faq" and (self.lookup_faq_overview or not self.lookup_subcategory):
            topic = FAQ_TOPICS.get(self.lookup_subcategory)
            selected = display_label(topic[0], language) if topic else None
            self._lookup_grid(self._tile_card(parent), self._faq_tiles(language), shortcuts="faq", selected_label=selected)
            if not self.lookup_subcategory:
                return

        global_search = self.lookup_category == "all"
        hotkeys = self._lookup_hotkeys(language)
        if global_search:
            entries = self._runbook_search_entries(state, index, hotkeys)
        elif self.lookup_category == "faq":
            entries = editorial_entries(language)
        elif self.lookup_category == "shortcuts":
            entries = shortcut_entries(language, hotkeys)
        else:
            entries = lookup_entries(language, (), {}, hotkeys, self.guide_mode, website={})
        available = (entry for entry in entries if self.lookup_entry_available(entry))
        matches = (search_entries(available, self.lookup_query, browse_scopes=True, limit=None, complete=True,
                                  context=self.lookup_search_context or ("all", "", "")) if global_search else
                   find_entries(available, "", self.lookup_category))
        if global_search:
            matches = priced_hits(matches)
        shown_first = False
        if global_search and self.beginner_view:
            # What one can do with the word and where the options have it, before the Lexicon's hits.
            taken = self.beginner_hits(parent, self.lookup_query) if self.lookup_page == 0 else set()
            shown_first = bool(self.page_parts and getattr(self.page_parts, "hit_count", 0)) and self.lookup_page == 0
            matches = [entry for entry in matches if entry.category != "overlay-menu" or entry.target not in taken]
        if self.lookup_category == "faq":
            topic = self.lookup_subcategory
            if not self.lookup_faq_overview:
                names, icon, _ = FAQ_TOPICS[topic]
                self.section_heading_band(parent, display_label(names, language), icon, art=faq_topic_art(topic))
            matches = [entry for entry in matches if entry.target["topic"] == topic]
            if topic == "basics":
                if self.lookup_page == 0:
                    self._render_faq_basics_links(parent, language)
                if not matches:
                    return
        elif self.lookup_category == "shortcuts":
            names, icon, _ = SHORTCUT_TOPICS[self.lookup_subcategory]
            self.section_heading_band(parent, display_label(names, language), icon)
            matches = [entry for entry in matches if entry.target == self.lookup_subcategory]
        supply = self._map_tip_supply() if global_search and self.lookup_page == 0 else None
        if supply:
            # A search of runes, tablets, waystones or a base also lists the maps known for them.
            render_supply_group(self, parent, supply, self.lookup_query)
        elif global_search and self.lookup_page == 0:
            # A search of a map's name shows what is known about the map first.
            supply = render_map_query_group(self, parent, self.lookup_query) is not None
        if supply and matches:
            self.pack_message(parent, "More results" if english else "Weitere Treffer", tone="muted", points=9)
        if not matches:
            if not supply and not shown_first and self.beginner_view:
                self.beginner_nothing(parent)
            elif not supply and not shown_first:
                PageParts(self, parent, language).link_row(
                    "No matches" if english else "Keine Treffer",
                    "Try a more specific name" if english else "Gib einen genaueren Namen ein",
                    self.lookup_input.focus_set, glyph="lookup", arrow=False)
            return
        values = same_named_values(matches, language) if global_search else {}
        matches = group_affixes(matches, language) if global_search else [[entry] for entry in matches]
        start = self.lookup_page * PAGE_SIZE
        end = min(start + PAGE_SIZE, len(matches))
        for entry, *more in matches[start:end]:
            tag = lookup_tag(entry, language) if global_search else ""
            if more:
                self._lookup_affix_group(parent, (entry, *more), tag, language)
                continue
            alternate = (entry.details[0] if entry.category == "build-section" else values.get(id(entry)) or
                         (lookup_alternate_title(entry, language) if global_search else ""))
            self._lookup_result_row(parent, entry, tag, alternate=alternate)
        self._fill_hit_prices()
        if len(matches) <= PAGE_SIZE:
            return
        pages = FlowRow(parent, bg=self.hud_bg)
        pages.pack(fill="x", pady=4)
        if start:
            self.small_button(pages, "Previous" if english else "Zurück", lambda: self._set_lookup(page=self.lookup_page - 1))
        if end < len(matches):
            self.small_button(pages, "Next" if english else "Weiter", lambda: self._set_lookup(page=self.lookup_page + 1))

    def _wayfinder_card(self, parent, item, title, action):
        theme, px = self.theme, self.layout.px
        # A tile in the colour of the fields: it stands on the card of the start page.
        surface = self.card_shell(parent, fill=theme.field_color, radius=px(9), inset=px(2))
        fill = surface.fill
        picture = tk.Label(surface.body, bg=fill, bd=0, padx=0, pady=0)
        ref, glyph = HUD_ICON_ART.get(item.icon, ("", item.icon))
        picture.image = disc_icon(picture, self._icon_pixels(34), art=item.art or ref or None, glyph=glyph, color=theme.text,
                                  ground=mix_color(theme.control, "#000000", .3))
        picture.configure(image=picture.image)
        picture.pack(side="left", padx=(px(7), px(8)), pady=px(6))
        arrow = tk.Label(surface.body, bg=fill, bd=0, padx=0, pady=0)
        self._set_hud_icon(arrow, "forward", self._icon_pixels(11), theme.text)
        arrow.pack(side="right", padx=(px(3), px(7)))
        labels = tk.Frame(surface.body, bg=fill, width=1)
        labels.pack(side="left", fill="x", expand=True, pady=px(5))
        button = self.small_button(labels, title, action)
        focus_edge = mix_color(theme.edge, theme.text, .25)
        button.configure(anchor="w", justify="left", width=1, bd=0, padx=0, pady=0, highlightthickness=0,
                         font=self.ui_font(11, "bold"), bg=fill, fg=theme.text,
                         activebackground=fill, activeforeground=theme.text, highlightcolor=focus_edge)
        button.pack(fill="x")
        for widget in (surface.body, picture, arrow, labels):
            widget.configure(cursor="hand2")
            widget.bind("<ButtonRelease-1>", lambda _, button=button: button.invoke())

        def fit_labels(event):
            wrap = max(1, event.width)
            # Tk breaks a word wider than that anywhere („verbesser/n“ on the narrow HUD): smaller type then.
            fonts = [self.ui_font(points, "bold") for points in (11, 10, 9)]
            fitting = next((font for font in fonts if max(map(font.measure, title.split())) <= wrap), fonts[-1])
            if str(button.cget("font")) != str(fitting):
                button.configure(font=fitting)
            if button.winfo_pixels(button.cget("wraplength")) != wrap:
                button.configure(wraplength=wrap)

        labels.bind("<Configure>", fit_labels)
        surface.activate(button, focus_color=focus_edge)
        return surface

    def section_card(self, parent, icon):
        """A round card of Design C with its heading and sign inside: dark and neutral like the tiles of the map card,
        the heading and its sign in the colour of gold sections, white since colour direction B (Fabi, 18.12.2026)."""
        heading, body = self.guide_card(parent, "gold", section_icon=icon, neutral=True)
        accent = self.guide_section_accent("gold")
        heading.configure(fg=accent, activeforeground=accent)
        self._set_hud_icon(heading, icon, self._icon_pixels(16), accent)
        return heading, body

    def _render_wayfinder_home(self, parent, language):
        px = self.layout.px
        # On the start page the questions are a round card like the sections below them (Fabi, 18.12.2026).
        heading, parent = self.section_card(parent, "learn")
        heading.configure(text=display_label(WAYFINDER_TITLE, language), cursor="arrow", takefocus=False)
        heading.lookup_home_section = parent.lookup_home_section = "wayfinder"
        grid = tk.Frame(parent, bg=parent.cget("bg"), width=1)
        grid.pack(fill="x", pady=(0, px(6)))
        grid.columnconfigure((0, 1), weight=1, uniform="wayfinder")
        for index, (ident, question) in enumerate(WAYFINDER_QUESTIONS.items()):
            row, column = divmod(index, 2)
            surface = self._wayfinder_card(
                grid, question, display_label(question.label, language),
                lambda ident=ident: self._set_lookup("wayfinder", subcategory=ident))
            surface.grid(row=row, column=column, sticky="nsew", padx=(0, px(7)) if column == 0 else 0,
                         pady=(0, px(6)))

    def _render_wayfinder_detail(self, parent, ident, language):
        px = self.layout.px
        english = language == "en"
        question = WAYFINDER_QUESTIONS.get(ident)
        if question is None:
            self._render_lookup_home(parent, language)
            return
        if not self.beginner_view:  # its Back stands beside the search
            back = self.back_button(self.small_button(parent, "", self._lookup_back))
            back.configure(text="All questions" if english else "Alle Fragen")
            back.pack(anchor="w", pady=(0, px(6)))
        self.section_heading_band(parent, display_label(question.title, language), question.icon, art=question.art)
        parts = PageParts(self, parent, language)
        intro = parts.card()
        intro.body.guide_card_color = intro.fill
        self.pack_message(intro.body, display_label(question.intro, language), padding=4)

        # Rows of the shared kind (Fabi, 22.12.2026); the ↗ says that they lead to the website.
        for tool in question.tools:
            url = wayfinder_tool_url(tool, language)
            ref, glyph = HUD_ICON_ART.get(tool.icon, ("", tool.icon))
            parts.link_row(f"{display_label(tool.title, language)} ↗", display_label(tool.description, language),
                           lambda url=url: webbrowser.open(url), glyph=glyph, art=tool.art or ref, arrow=False, points=30)
        self.small_button(parent, "Guided tour on the website ↗" if english else "Geführte Tour im Web ↗",
                          lambda: webbrowser.open(wayfinder_tour_url(ident, language))).pack(
                              anchor="w", pady=(px(4), px(2)))

    def _lookup_hotkeys(self, language):
        """The Runbook's keys as the language writes them; the search also finds the other spelling (Strg, Ctrl)."""
        english, names = language == "en", {action: label for action, (label, _) in HUD_HOTKEYS.items()}
        if not runbook_key_does_all(self.app):
            names |= {action: RUNBOOK_KEY_NAMES[action][1][0] for action in RUNBOOK_KEY_ACTIONS}
        elif not self.app.keys.get(RUNESHAPE_ACTION):
            del names[RUNESHAPE_ACTION]  # a second Runbook key only where there is one
        return [(display_hotkey(key, english) or ("Off" if english else "Aus"), ui_text(label, language),
                 (label, ui_text(label, "en"), display_hotkey(key, not english)))
                for action, label in names.items() if self.app._allows_hotkey(action)
                for key in (self.app.keys.get(action) or "",)]

    def _render_lookup_home(self, parent, language, state=None, index=None):
        px = self.layout.px
        if self.lookup_category_available("wayfinder"):
            self._render_wayfinder_home(parent, language)
        favorites = self.favorites_visible and bool(self.app.favorites)
        if favorites:
            self._render_favorites(parent, language, state, index)
        sections = (
            ("faq", "faq", self._faq_tiles),
            ("builds", "build", None),
            ("market", "market", lambda language: self._market_tiles(language, start=not self.desktop_mode)),
            ("tools", "tools", None),
        )
        # The builds have a page of their own behind the HUD's Build tab (Fabi, 26.12.2026), so they stand here only
        # while the HUD does not show that tab: the player's level lacks it or the options hide it. The tools list
        # the big windows, so they wait for the first level that has one.
        sections = [section for section in sections if self.lookup_category_available(section[0])
                    and (section[0] != "tools" or available_windows(self))
                    and (section[0] != "builds" or not self.build_tab_shown)]
        if not sections:
            return
        keys = [category for category, _, _ in sections]
        chosen = getattr(self, "lookup_home_tab", None)
        chosen = self.lookup_home_shown = chosen if chosen in keys else keys[0]
        # Variant B of the draft (Fabi, 18.12.2026, L48): a band of picture tabs like the Atlas page's, without a
        # surface of their own, the chosen one in the Buildschmiede's blue; under it only the chosen section, its
        # icons together on one card ("sonst sieht es aus wie 15 einzelne Icons").
        self._lookup_home_band(parent, sections, chosen, language)
        for category, icon, tiles in sections:
            if category != chosen:
                continue
            body = self._tile_card(parent)
            body.lookup_home_section = category
            if category == "builds":
                english = language == "en"
                choices = (
                    ("Choose build" if english else "Build auswählen", "build", GUIDE_BLUE,
                     lambda: self._set_lookup("builds")),
                    ("Import build" if english else "Build importieren", "import", BUILD_IMPORT_ACCENT, self.app.import_build),
                )
                self._lookup_grid(body, choices, shortcuts="beginner")
            elif category == "tools":
                render_tools_tab(self, body, language)
            else:
                self._lookup_grid(body, tiles(language), shortcuts=category)

    def _render_favorites(self, parent, language, state, index):
        """The starred menus and entries, in the order they were starred (opt-in, Options › Aussehen › Bedienelemente)."""
        # A round card like the sections below it (Fabi, 18.12.2026), no rule across the page.
        heading, body = self.section_card(parent, "star")
        heading.configure(text="Favorites" if language == "en" else "Favoriten", cursor="arrow", takefocus=False)
        for key, label in self.app.favorites.items():
            label = str(label)
            row, _ = self.lookup_row(body, label, lambda key=key, label=label: self._open_favorite(key, label, state, index),
                                     "star", self.theme.accent)
            self.favorite_button(row, favorite_path(key), label).grid(row=0, column=2, sticky="e")

    def _open_favorite(self, key, label, state=None, index=None):
        def enter_lookup():
            if self.guide_section != "lookup":
                self.select_guide_section("lookup")

        match favorite_path(key):
            case ("menu", "lookup"):
                self._lookup_home()
            case ("menu", "notes"):
                if not self.notes_open:
                    self.toggle_notes(search_result=True)
            case ("menu", section):
                self._activate_hud_tab(section, search_result=True)
            case ("atlas", "menu", tab):
                self.open_atlas_tab(tab, from_lookup=True)
            case ("lookup", "lexicon", group, *facet):
                from poe2_lexicon_lists import open_group
                enter_lookup()
                open_group(self, group, facet[0] if facet else "")
            case ("lookup", category, *subcategory):
                enter_lookup()
                self._set_lookup(category, subcategory=subcategory[0] if subcategory else None)
            case ("campaign", act, area):
                self._show_lookup_area((act, area))
            case ("market", category, _):
                enter_lookup()
                self._set_lookup("market", subcategory=category, market_query=label)
            case ("builds", build) if any(row.get("id") == build for row in self.companion.available_builds()):
                self.app.show_build_guide(build)
            case _:
                # Lexicon entries, bosses, tools, FAQ …: the search entry with the same favorite path
                state = self.app.state if state is None else state
                index = campaign_index(state.get("routeClues", ())) if index is None else index
                entries = self._runbook_search_entries(state, index, self._lookup_hotkeys(self.app.language))
                entry = next((entry for entry in entries if favorite_key(lookup_favorite_path(entry)) == key), None)
                if entry is not None:
                    enter_lookup()
                    self._pick_lookup(entry)
                else:
                    self._set_lookup_query(label)

    def _lookup_home_band(self, parent, sections, chosen, language):
        """The tabs of the start page in one see-through bar like the Atlas page's (Fabi, 18.12.2026): a picture
        with the section's name below, the chosen one on the theme's blue. A click on the chosen tab opens the
        section's own page; a middle click opens it in a new tab (desktop)."""
        theme, px = self.theme, self.layout.px
        band = self.card_shell(parent, radius=px(16), inset=px(3))
        band.pack(fill="x", pady=(0, px(10)))
        band.lookup_home_band = True
        inner = band.body
        tabs = []
        for column, (category, icon, _) in enumerate(sections):
            selected = category == chosen
            # Every tab in a round card of the same size, so all stand on one line; the others take the bar's
            # colour and light up under the pointer.
            fill = theme.active if selected else theme.control
            surface = self.card_shell(inner, fill=fill, border=fill, radius=px(12), inset=px(2))
            if not selected:
                surface.set_colors(fill=inner.cget("bg"), border=inner.cget("bg"))
            holder = surface.body
            label = page_label(category, language)
            tile = (label, icon, None, lambda category=category: self._choose_lookup_home_tab(category),
                    LOOKUP_HOME_TAB_ART.get(category, ""))
            # Pictures a size larger and no room under the word (Fabi, 18.12.2026).
            button = self._lookup_tile(holder, tile, padding=(0, px(3)), wrap=0, icon_size=BAND_ICON, points=11,
                                       grouped=True, stacked=True, goal=True)
            button.configure(font=self.ui_font(10, "bold" if selected else "normal"), pady=0)
            if selected:
                button.configure(activebackground=mix_color(theme.active, theme.text, .1))
            surface.activate(button)
            button.pack(fill="both", expand=True, pady=(px(3), 0))
            last = column + 1 == len(sections)
            surface.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else px(2), 0 if last else px(2)))
            inner.columnconfigure(column, weight=1)
            button.lookup_home_tab, button.lookup_home_selected = category, selected
            if self.desktop_mode:
                self._bind_new_page_tab(button, lambda category=category: self._set_lookup(category))
            tabs.append(button)
        parent.lookup_home_tabs = band.lookup_home_tabs = tabs
        self._fit_lookup_home_band(inner, tabs, language)
        return band

    def _fit_lookup_home_band(self, inner, tabs, language):
        """Up to four tabs side by side (Fabi, 22.12.2026), the pictures as large as with three. The names give way first,
        down to 8 points, then the pictures a little; a HUD narrower still shows the short names. Every step is
        smaller than the one before, so nothing shrinks while the HUD grows."""
        px = self.layout.px
        whole = [str(tab.cget("text")) for tab in tabs]
        short = [display_label(LOOKUP_HOME_TAB_SHORT[tab.lookup_home_tab], language)
                 if tab.lookup_home_tab in LOOKUP_HOME_TAB_SHORT else name for tab, name in zip(tabs, whole)]
        chrome = self._lookup_label_chrome(tabs[0], 0) + 2 * tabs[0].master.master.inset
        gaps = [px(2) * (2 if 0 < column < len(tabs) - 1 else 1) for column in range(len(tabs))]
        picture = tabs[0].hud_icon.width()
        choices = [(names, self.ui_font(points), self.ui_font(points, "bold"), round(picture * part))
                   for names, points, part in ((whole, 10, 1), (whole, 9, 1), (whole, 8, 1), (whole, 8, .9),
                                               (short, 8, .9), (short, 8, .8), (short, 7, .8), (short, 6, .6))]

        def fit(event):
            if event.width <= 1:
                return
            for names, normal, bold, size in choices:
                # The chosen name is bold: room for it in every tab, so a choice moves nothing. A short name still
                # keeps the width of its picture.
                needs = [max(self._text_width(bold, name), size) + chrome + gap for name, gap in zip(names, gaps)]
                if sum(needs) <= event.width:
                    break
            for column, (tab, name, width) in enumerate(zip(tabs, names, shared_widths(needs, event.width))):
                inner.columnconfigure(column, minsize=width)
                font = str(bold if tab.lookup_home_selected else normal)
                if str(tab.cget("font")) != font:
                    tab.configure(font=font)
                if tab.cget("text") != name:
                    tab.configure(text=name)
                if tab.hud_icon.width() != size:
                    icon, _, ink = tab.hud_icon_key
                    tab.hud_icon = self._goal_disc(tab, size, LOOKUP_HOME_TAB_ART[tab.lookup_home_tab], icon, ink)
                    tab.hud_icon_key = icon, size, ink
                    tab.configure(image=tab.hud_icon)

        for tab in tabs:
            tab.configure(width=1)  # its column gives it the width, not its name
        inner.bind("<Configure>", fit, add="+")

    def _choose_lookup_home_tab(self, category):
        """The first click shows the section below the bar; a click on the chosen tab opens its own page."""
        if category == getattr(self, "lookup_home_shown", None):
            self._set_lookup(category)
            return
        self.lookup_home_tab = category
        self.update(self.app.state, force=True)

    def _render_faq_basics_links(self, parent, language):
        guide = game_settings_guide(language)
        color = self.theme.text
        settings = "Which game settings should I use?" if language == "en" else (
            "Welche Spieleinstellungen sollte ich verwenden?")
        runbook_shortcuts = ("Which Runbook shortcuts should I know?" if language == "en"
                             else "Welche Tastenkürzel sollte ich im Runbook kennen?")
        game_shortcuts = ("Which in-game shortcuts should I know?" if language == "en"
                          else "Welche Tastenkürzel sollte ich im Spiel kennen?")
        self.lookup_row(parent, settings, lambda: self._pick_lookup(guide), "", color)
        self.lookup_row(parent, runbook_shortcuts, lambda: self._set_lookup("shortcuts", subcategory="hud"), "", color)
        self.lookup_row(parent, game_shortcuts, lambda: self._set_lookup("shortcuts", subcategory="game"), "", color)

    def _shortcut_tiles(self, language):
        return (
            (display_label(names, language), icon, tone, lambda topic=topic: self._set_lookup("shortcuts", subcategory=topic),
             "topics/runbook-brand.png" if icon == "brand" else "")
            for topic, (names, icon, tone) in SHORTCUT_TOPICS.items()
        )

    def _render_game_keys(self, parent, language):
        """All keys of the game on one page, a card for each group; those out of view follow at once (LaterRows)."""
        names, icon, _ = SHORTCUT_TOPICS["game"]
        self.section_heading_band(parent, display_label(names, language), icon)
        rows = LaterRows(self, parent)
        for group, title, entries in game_key_groups(language):
            heading, body = self.section_card(parent, KEY_GROUP_ICONS.get(group, icon))
            heading.configure(text=title, cursor="arrow", takefocus=False)
            for entry in entries:
                rows.add(body, entry)

    def _available_faq_topics(self, language):
        return {"basics"} | {entry.target["topic"] for entry in editorial_entries(language)
                             if entry.category == "faq" and self.lookup_entry_available(entry)}

    def _faq_tiles(self, language):
        topics = self._available_faq_topics(language)
        tiles = [(display_label(names, language), icon, tone,
                  lambda topic=topic: self._set_lookup("faq", subcategory=topic), faq_topic_art(topic))
                 for topic, (names, icon, tone) in FAQ_TOPICS.items() if topic in topics]
        # Where the skill points and other lasting rewards of the campaign are: one list, each row to its area.
        tiles.append((display_label(CAMPAIGN_BONUSES, language), "passive", FAQ_TOPICS["campaign"][2],
                      lambda: self._set_lookup("campaign", subcategory=CAMPAIGN_BONUS_PAGE),
                      faq_topic_art("bonuses")))
        return tiles

    def _tile_card(self, parent):
        """The borderless round card a grid of tiles stands on, as on the start page (Fabi, 22.12.2026)."""
        px = self.layout.px
        surface = self.card_shell(parent, radius=px(12), inset=px(2))
        surface.pack(fill="x", pady=(0, px(6)))
        body = tk.Frame(surface.body, bg=surface.fill)
        body.pack(fill="x", padx=px(5), pady=(px(8), px(3)))
        body.guide_card_color = surface.fill
        surface.body.guide_shell = surface
        return body

    def _lookup_grid(self, parent, tiles, *, roomy=False, shortcuts="", selected_label=None):
        px = self.layout.px
        tiles = tuple(tiles)
        if not tiles:
            return
        grouped, faq_shortcuts = bool(shortcuts), shortcuts == "faq"
        market_shortcuts = shortcuts in {"market", "market-categories"}
        market_categories = shortcuts == "market-categories"
        # On the start page the goal icons stand in their section's card, closer together (Fabi, 18.12.2026).
        carded = hasattr(parent, "lookup_home_section")
        gap = px(3 if carded else 5 if grouped else 4)
        grid = tk.Frame(parent, bg=parent.cget("bg"), width=1)
        # The FAQ rows keep their gap under the last row too (even tiles), so the grid adds none of its own.
        grid.pack(fill="x", pady=(0, px(3) if (grouped or roomy) and not faq_shortcuts else 0))
        wide = self.guide_section == "lookup" and self.desktop_mode
        # The vertical HUD is wide and low, so its tiles take as many columns as their labels allow.
        flowing = wide or self.vertical_hud
        wrap = 0 if grouped else px(220 if roomy or wide else 106)
        cells = []
        goal_buttons = []
        words = max(self.layout.scale, self.layout.text_scale)
        minimum_width = 0 if grouped else self.layout.content_px(144 * words / 100)
        extra_padding = 2 if self.desktop_mode else 0
        faq_wrap = self.layout.content_px(128 * words / 100)
        category_padding = px(5 + extra_padding)
        row_minimum = (2 * self.ui_font(10, "bold").metrics("linespace") +
                       2 * (category_padding + px(2)) + gap) if market_categories else 0

        for index, tile in enumerate(tiles):
            if grouped:
                vertical_padding = px((2 if faq_shortcuts else 3) + extra_padding)
                # A goal icon needs little side padding: its label wraps below the disc.
                padding, points = (px(2), category_padding if market_categories else vertical_padding), 10
                selected = tile[0] == selected_label
                emphasis = selected
                # Design C: the start tiles are round goal icons, their label below the disc.
                cell, button = self._lookup_shortcut_card(
                    grid, tile, padding=padding, icon_size=30 if market_categories else 22,
                    points=points, emphasis=emphasis, goal=True,
                    icon_tone=self.theme.accent if faq_shortcuts or emphasis else self.theme.text,
                )
                limit = faq_wrap if faq_shortcuts else None
                if shortcuts == "beginner":
                    focus_edge = mix_color(self.theme.edge, self.theme.text, .25)
                    cell.focus_color = focus_edge
                    button.configure(highlightcolor=focus_edge)
                if selected:
                    button.configure(fg=self.theme.accent)
                if limit is not None:
                    button.configure(wraplength=limit)
            else:
                if roomy:
                    padding, icon_size, points = (px(7), px(5 + extra_padding)), 20, 10
                else:
                    # The narrow scroll and checklist drawings occupy less of their square.
                    icon_size = 19 if tile[1] in {"quest", "checklist"} else 17
                    padding, points = (px(4), px(3 + extra_padding)), 9
                cell = button = self._lookup_tile(grid, tile, padding=padding, wrap=wrap, icon_size=icon_size,
                                                  points=points)
                limit = None if wide else wrap
            goal = str(button.cget("compound")) == "top" and grouped
            # The goal icons' labels share one size per grid, chosen below (Fabi, 18.12.2026: no mix of sizes).
            self._fit_lookup_label(button, padding[0], limit)
            if goal:
                goal_buttons.append((button, padding[0], limit))
            cells.append(cell)
            if grouped:
                # The league FAQ's topics keep room for 10 points and more: three a row where four would shrink
                # every label (Fabi, 18.12.2026: larger and even type), on the start page and on the FAQ's own.
                minimum_width = max(minimum_width, px(112 if faq_shortcuts else 62 if carded else 70))
                # Fewer in a row where a word would not fit („Endgame-Frag/mente“, 22.12.2026), or a part of it: the
                # labels keep their size.
                font = self.ui_font(GOAL_LABEL_POINTS)
                word = max((self._text_width(font, part) for word in tile[0].split() for part in word_parts(word)),
                           default=0)
                minimum_width = max(minimum_width, word + self._lookup_label_chrome(button, padding[0]) +
                                    2 * (cell.inset + 1) - gap)
            elif flowing or market_shortcuts:
                text_width = self._text_width(self.ui_font(points, "bold"), tile[0])
                if limit:
                    text_width = min(text_width, limit)
                chrome = self._lookup_label_chrome(button, padding[0]) + (px(4) if grouped else 0)
                minimum_width = max(minimum_width, text_width + chrome)

        columns = 0
        rows = 0

        def reflow(count):
            nonlocal columns, rows
            if count == columns:
                return
            for column in range(max(count, columns)):
                enabled = column < count
                grid.columnconfigure(column, weight=int(enabled), uniform="lookup" if enabled else "")
            columns = count
            row_count = (len(cells) + columns - 1) // columns
            for position, widget in enumerate(cells):
                row, column = divmod(position, columns)
                vertical_gap = ((0, gap if faq_shortcuts or row + 1 < row_count else 0) if grouped else
                                (gap if row else 0, 0) if roomy else (0, gap))
                widget.grid(row=row, column=column, sticky="nsew",
                            padx=(0, gap) if column + 1 < columns else 0, pady=vertical_gap)
            # Even rows; the goal icons hang from the top of their tiles, so the discs of a row line up.
            if faq_shortcuts or market_categories or not (grouped or roomy):
                for row in range(max(rows, row_count)):
                    enabled = row < row_count
                    grid.rowconfigure(row, weight=int(enabled), uniform="lookup" if enabled else "",
                                      minsize=row_minimum if enabled else 0)
                rows = row_count

        goals = grouped
        if (flowing or market_shortcuts or goals) and len(cells) > 2:
            # Four questions a row as in colour design B (Fabi, 18.12.2026), so their names keep a readable size.
            max_columns = 6 if self.vertical_hud else (4 if faq_shortcuts or market_shortcuts else 5) if goals else 3 if grouped else 4

            def fit(event):
                count = min(max_columns, len(cells), (event.width + gap) // (minimum_width + 2 * gap))
                reflow(max(2, count))

            grid.bind("<Configure>", fit)
        reflow(2)
        if goal_buttons:
            self._fit_goal_labels(goal_buttons)

    def _fit_goal_labels(self, entries, *, largest=GOAL_LABEL_POINTS, smallest=7):
        """One size for the labels of all goal icons (Fabi, 18.12.2026: "Build-Fragen" small beside a large
        "Kampagne"; 24.12.2026: on every page the same). A word too long for its tile takes two lines (divided);
        smaller letters only where even its parts do not fit."""
        fonts = [self.ui_font(points) for points in range(largest, smallest - 1, -1)]
        labels = [(button, str(button.cget("text"))) for button, _, _ in entries]

        def fit(_event=None):
            shown = [(button, padding, limit) for button, padding, limit in entries if button.winfo_viewable()]
            if not shown:
                return
            width = max(1, min(min(button.winfo_width() - self._lookup_label_chrome(button, padding), limit)
                               if limit is not None else button.winfo_width() - self._lookup_label_chrome(button,
                                                                                                          padding)
                               for button, padding, limit in shown))

            for chosen in fonts:
                texts = [divided(text, width, partial(self._text_width, chosen)) for _button, text in labels]
                if None not in texts:
                    break
            for (button, whole), text in zip(labels, texts):
                if button.cget("font") != str(chosen):
                    button.configure(font=chosen)
                if button.cget("text") != (text := text or whole):
                    button.configure(text=text)

        for button, _, _ in entries:
            button.bind("<Configure>", fit, add="+")
            button.bind("<Map>", fit, add="+")

    def _lookup_shortcut_card(self, parent, tile, *, padding, icon_size, points,
                              emphasis=False, icon_tone=None, stacked=False, goal=False, radius=6, new_tab=True):
        theme, px = self.theme, self.layout.px
        surface = self.card_shell(parent, border=theme.accent if emphasis else "", radius=px(radius), inset=px(2))
        if goal:
            # A goal icon has no card of its own: only the pointer lights a round field behind it. No frame, also
            # not for the chosen one (Fabi, 18.12.2026: "die Rahmen dort entfernen"); its name shows the choice.
            bg = parent.cget("bg")
            surface.set_colors(fill=bg, border=bg)
            surface.card_backdrop_color = None
        button = self._lookup_tile(surface.body, tile, padding=padding, wrap=0, icon_size=icon_size,
                                   points=points, grouped=True, icon_tone=icon_tone, stacked=stacked or goal, goal=goal,
                                   new_tab=new_tab)
        button.pack(fill="both", expand=True)
        if goal:
            # The icon hangs from the top of its tile: a one-line caption must not push it below the icons of
            # two-line captions in the same row (Fabi, 18.12.2026: Liga-FAQ, "Alle Kategorien" beside "Runes").
            surface.body.pack_configure(fill="both")
        surface.activate(button)
        return surface, button

    def _lookup_label_chrome(self, button, padding):
        if str(button.cget("compound")) == "top":
            # The icon stands above the label, so only the padding narrows it (and a pixel each side for the border).
            return 2 * padding + self.layout.px(2)
        return button.hud_icon.width() + 2 * padding + self.layout.px(6)

    def _fit_lookup_label(self, button, padding, limit, *, goal_points=None):
        space = self._lookup_label_chrome(button, padding)
        label = str(button.cget("text"))
        # A goal icon's label wraps between words: the font shrinks until its longest word fits, down to 6 points.
        # With the larger text (Fabi, 18.12.2026) that is the old 7, so "Build-Fragen" keeps to one word.
        goal_fonts = [self.ui_font(points) for points in range(goal_points, 5, -1)] if goal_points else []
        # Tk breaks a label only at spaces: "Build-Fragen" must fit as one word, else it breaks inside it.
        words = label.split()
        wraps = []

        def fit(_event):
            # Cached lookup pages have no viewport until they are mounted again.
            if not button.winfo_viewable():
                return
            available = button.winfo_width() - space
            width = max(1, min(limit, available) if limit is not None else available)
            # A new wraplength changes the label's requested width, and the grid can hand a pixel back and forth
            # between neighbouring columns: 108, 109, 108 … px without end, every update() hung (Windows suite,
            # 19.12.2026, goal icons of the search's start page). A width that only flips back to the one before
            # keeps the smaller of the two.
            if len(wraps) >= 2 and wraps[-2] == width and abs(wraps[-1] - width) <= 2:
                width = min(width, wraps[-1])
                if wraps[-1] == width:
                    width = None
            if width is not None:
                wraps.append(width)
                del wraps[:-3]
                if button.winfo_pixels(button.cget("wraplength")) != width:
                    button.configure(wraplength=width)
            else:
                width = wraps[-1]
            measure = self._text_width
            if goal_fonts:
                # Two lines at most where a slightly smaller font allows it, so "&" never stands alone.
                fitting = [font for font in goal_fonts if max(measure(font, word) for word in words) <= width]
                short = next((font for font in fitting[:3]
                              if len(tk_lines(font, label, width, lambda text, font=font: measure(font, text))) <= 2),
                             None)
                font = str(short or (fitting[0] if fitting else goal_fonts[-1]))
                if button.cget("font") != font:
                    button.configure(font=font)

        button.bind("<Configure>", fit, add="+")
        button.bind("<Map>", fit, add="+")

    def _text_width(self, font, text):
        """font.measure, remembered: a zoom or a reflow measures the same captions again and again, and every
        measure is a round trip to Tk."""
        layout = self.layout
        key = str(font), layout.dpi, layout.text_scale, layout.content_scale, text
        cache = self.__dict__.setdefault("text_widths", {})
        width = cache.get(key)
        if width is None:
            if len(cache) > 20000:
                cache.clear()
            width = cache[key] = font.measure(text)
        return width

    def _goal_disc(self, button, size, art, glyph, ink, zoom=0):
        return disc_icon(button, size, art=art, glyph=glyph, color=ink, ground=mix_color(self.theme.control, "#000000", .3),
                         zoom=zoom)

    def _lookup_tile(self, parent, tile, *, padding, wrap, icon_size, points=9, stacked=False,
                     grouped=False, icon_tone=None, new_tab=True, goal=False):
        label, icon, tone, action, *art = tile
        artwork = art[0] if art else ""
        # (picture, zoom): the picture fills its whole disc (Fabi, 18.12.2026: the campaign's scene, the Abyss).
        artwork, zoom = artwork if isinstance(artwork, tuple) else (artwork, 0)
        # A goal icon's label is plain text, as under the build guide's topics.
        font = self.ui_font(points - 1) if goal else self.ui_font(points, "bold")
        button = self.small_button(parent, label, action)
        if grouped:
            tone = self.theme.text
            surface = parent.cget("bg")
            active = self._card_surface(mix_color(self.theme.control, self.theme.text, .08))
            button.configure(bd=0, relief="flat", overrelief="flat", highlightbackground=surface)
        elif tone is None:
            control = self.theme.control
            gray = round(sum(int(control[i:i+2], 16) for i in (1, 3, 5)) / 3)
            tint = mix_color("#" + f"{gray:02x}" * 3, "#888888", .24)
            surface = self._card_surface(tint)
            button.card_backdrop_color = tint
            tone = self.theme.text
            active = self._card_surface(mix_color(tint, "#888888", .18))
            button.configure(bd=0, relief="flat", overrelief="flat", highlightbackground=surface)
        else:
            tone = self.section_color(tone)
            tint = mix_color(self.theme.control, tone, .16)
            button.card_backdrop_color = tint
            surface = self._card_surface(tint)
            active = self._card_surface(mix_color(self.theme.control, tone, .28))
            button.configure(highlightbackground=surface)
        alignment = "center" if stacked else "left"
        button.configure(compound="top" if stacked else "left", anchor="center" if stacked else "w",
                         justify=alignment, font=font, wraplength=wrap, padx=padding[0], pady=padding[1],
                         bg=surface, fg=tone, activebackground=active, activeforeground=self.theme.text)
        if goal:
            # Design C: the picture or sign sits in a dark disc; signs in gold get a gold ring.
            ink = icon_tone or tone
            size = self._icon_pixels(icon_size + 16)
            ref, fallback = HUD_ICON_ART.get(icon, ("", icon))
            # A picture given with the tile shows also where the signs are gold (the league FAQ's topics).
            art = artwork or (ref if ink != self.theme.accent else "")
            image = self._goal_disc(button, size, art or None, fallback, ink, zoom if art == artwork else 0)
            # The disc stands at the top of its cell, so every disc of a row lines up whatever its label's length.
            button.configure(image=image, pady=max(self.layout.px(2), padding[1]), anchor="n")
            button.hud_icon, button.hud_icon_key = image, (icon, size, ink)
        else:
            self._set_hud_icon(button, icon, self._icon_pixels(icon_size), icon_tone or tone, artwork=artwork)
        if new_tab and self.desktop_mode and callable(action):
            # Tiles lead to pages like result rows do, so a middle click opens them in a new tab too.
            self._bind_new_page_tab(button, action)
        return button

    def _open_league_lexicon(self):
        open_group(self, "league")

    def _render_faq(self, parent, entry, language):
        """A FAQ answer reads like a Lexicon article: a header card with the question and its topic, the
        answer as its own card in short paragraphs with glossary colors, then its Runbook target and its page
        on the web as link lists."""
        faq = entry.target
        answer = next((line for line in entry.details if line), "")
        # In-game chat commands stand out in gold, so they can be typed as shown.
        commands = {command: self.theme.accent for command in re.findall(r"(?<!\w)/[a-z]+", answer)}

        def prose(container, value, **style):
            return self.pack_message(container, value, glossary_colors=True, manual_colors=commands, **style)

        sheet = ItemSheet(self, parent, language, prose)
        topic = FAQ_TOPICS.get(faq.get("topic"))
        color = self.section_color(topic[2]) if topic else self.theme.accent
        chips = [("FAQ", self._quiet_ink(), None)]
        if topic:
            chips.append((display_label(topic[0], language), self._quiet_ink(),
                          lambda: self._set_lookup("faq", subcategory=faq["topic"], query="")))
        sheet.header(entry.title, None, None, chips, (faq["patch"], faq.get("patchStatus")))
        sheet.close_facts()
        if faq["id"] == STASH_TABS_FAQ:
            render_stash_tabs(self, parent, language)
        else:
            sheet.text_card(display_label(FACT_LABELS["answer"], language), prose_paragraphs(answer),
                            tone=color, icon=topic[1] if topic else "learn")
        # The league mechanics an answer names lead to their Lexicon articles, before its general target.
        targets = []
        guides = {row.get("slug"): row for row in league_guides().values()}
        for slug in faq.get("leagues", ()):
            if slug in guides and (action := _native_guide(self, {"kind": "league", "id": slug}, "", language)):
                targets.append((localized_text(guides[slug]["title"], language), action))
        if target := self._faq_target(faq, language):
            targets.append(target)
        if targets:
            sheet.links(display_label(RUNBOOK_ACTIONS_LABEL, language), targets)
        if url := entry.url or faq.get("url"):
            sheet.links(None, [(display_label(WEB_ENTRY_LABEL, language), url)], external=True)

    def _render_tip(self, parent, entry, language):
        """A guide's tip reads like a FAQ answer: its title in the head, the text in a card, its page on the web."""
        sheet = ItemSheet(self, parent, language,
                          lambda container, value, **style: self.pack_message(container, value, glossary_colors=True, **style))
        sheet.header(entry.title, None, None, [(display_label(CATEGORIES["tips"], language), self._quiet_ink(), None)], None)
        sheet.close_facts()
        sheet.text_card("Tip" if language == "en" else "Tipp", [line for line in entry.details if line], icon="learn")
        if entry.url:
            sheet.links(None, [(display_label(WEB_ENTRY_LABEL, language), entry.url)], external=True)

    def _quiet_ink(self):
        """The neutral colour of a chip: colours are for what is chosen, checked or dangerous (Fabi, 22.12.2026)."""
        return mix_color(self.theme.text, self.theme.control, .35)

    def _render_construct(self, parent, entry, language):
        """A Construct map reads like a FAQ answer: its boss under the title, how sure the find is, the patch and
        the day it was checked as chips. Fabi's rule: no loose status words or dates in the text."""
        boss, evidence, detail, condition, stamp = entry.details
        patch, checked = stamp.split(" · ")
        if language != "en":
            checked = ".".join(reversed(checked.split("-")))

        def prose(container, value, **style):
            return self.pack_message(container, value, glossary_colors=True, **style)

        sheet = ItemSheet(self, parent, language, prose)
        _, icon, tone = FAQ_TOPICS["mechanics"]
        color = self.section_color(tone)
        # One chip says how sure the find is and since when, green once it is confirmed (Fabi, 22.12.2026).
        sure = evidence == display_label(CONSTRUCT_STATUS["confirmed"], language)
        chips = [(display_label(CATEGORIES["constructs"], language), self._quiet_ink(),
                  lambda: self._set_lookup("constructs", query="")),
                 ((f"Checked {checked}" if language == "en" else f"Geprüft {checked}") if sure else
                  f"{evidence} · {checked}", SUCCESS if sure else self._quiet_ink(), None)]
        sheet.header(entry.title, None, None, chips, (patch, None), subtitle=boss)
        sheet.close_facts()
        sheet.text_card("What is known" if language == "en" else "Was bekannt ist", (detail, condition),
                        tone=color, icon=icon)
        sheet.links(None, [(display_label(WEB_ENTRY_LABEL, language), entry.target["url"])], external=True)

    def _faq_target(self, faq, language):
        """Title and action of the Runbook page a FAQ answer leads on to, or None."""
        english = language == "en"
        target = faq["target"]
        dependency = target["dependency"]
        anchor = target["anchor"]

        def action(callback, icon):
            callback.link_icon = (icon, "")
            return callback

        if dependency == "constructs" and self.lookup_category_available("constructs"):
            return (display_label(CATEGORIES["constructs"], language),
                    action(lambda: self._set_lookup("constructs", query=""), "endgame"))
        if dependency == "atlas" and self.lookup_category_available("atlas"):
            return ("Atlas quests" if english else "Atlas-Quests",
                    action(lambda: self.open_atlas_tab("quests", anchor, from_lookup=True), "atlas_quests"))
        if target["path"].startswith("/lexikon/") and self.lookup_category_available("lexicon"):
            if dependency == "mechanics" and anchor == "lexikon-filter":
                return ("League mechanics" if english else "Liga-Mechaniken",
                        action(lambda: self._open_league_lexicon(), "endgame"))
            slug = anchor.removeprefix("begriff-")
            terms = self.app.website_lexicon()
            term = next((t for t in terms.values() if t.get("slug") == slug), None)
            local = next(published_terms(language, {term["id"]: term}), None) if term else None
            if local:
                return local.title, action(lambda: self._pick_lookup(local), "lookup")
            return None
        if faq.get("build") and self.lookup_category_available("builds"):
            build = next((b for b in self.companion.data.get("builds", ()) if b["id"] == faq["build"]), None)
            if build:
                local = make("builds", build["name"], target=build)
                return build["name"], action(lambda: self._set_lookup("builds", query="", entry=local), "build")
            return None
        if faq["id"] == "loot-craft-sell" and self.allows("crafting"):
            title = "Crafting workbench" if english else "Crafting-Werkbank"
            return title, action(lambda: self._pick_lookup(make("tools", title, "crafting-helper")), "tools")
        if faq["id"] == "quest-bonus-refund":
            return (display_label(CAMPAIGN_BONUSES, language),
                    action(lambda: self._set_lookup("campaign", subcategory=CAMPAIGN_BONUS_PAGE), "passive"))
        if target["path"].startswith("/kampagne/"):
            # A website campaign page such as /kampagne/volcanic-warrens/ is the same area in the Runbook.
            slug = target["path"].strip("/").partition("/")[2].split("/")[0]
            area = zone_key(slug.replace("-", " "))
            if act := self._link_data()[1].get(area):
                known = area_label(area, language)
                name = area.title() if known == area else known
                return name, action(lambda: self._show_lookup_area((act, area)), "quest")
        return None

    def lookup_badge_color(self, entry, accent=None):
        if league := LEAGUE_VISUALS.get(entry.league):
            return self.section_color(league[0])
        kind = lookup_kind(entry)
        if kind == "omen":
            accent = None
        accent = accent or LOOKUP_VISUALS.get(kind, ("lookup", None))[1]
        if accent:
            return self.section_color(accent)
        muted = mix_color(self.theme.control, self.theme.text, .76)
        shade = round(sum(int(muted[i:i + 2], 16) for i in (1, 3, 5)) / 3)
        return "#" + f"{shade:02x}" * 3

    def style_lookup_badge(self, widget, color, *, tint=.13):
        """The kind of a hit or an article as a quiet round chip, the same grey for all of them (Fabi, 22.12.2026: no
        coloured plates; colour says what is chosen, checked or dangerous)."""
        theme = self.theme
        fill, ink = mix_color(theme.control, theme.text, .12), mix_color(theme.text, theme.control, .12)
        widget.card_backdrop_color = fill
        widget.configure(fg=ink, bg=fill, highlightthickness=0)
        if isinstance(widget, tk.Button):
            widget.configure(activeforeground=theme.text, activebackground=fill)
        self.round_off(widget)

    def _map_tip_supply(self):
        tips = getattr(self.app, "map_tips", None)
        if tips is None or not self.lookup_query:
            return None
        return supply_for_query(self.lookup_query) or tips.item_query(self.lookup_query)

    def _lookup_affix_group(self, parent, entries, tag, language):
        """One row for the hits of a group (group_affixes). A click unfolds an affix's families below it; on a build's
        page it opens the best phase, and the arrow unfolds the others."""
        guide = entries[0].category == "build-section"
        px, key = self.layout.px, (self.lookup_query, entries[0].target if guide else entries[0].title)
        first = self._lookup_result_row(parent, entries[0], f"{tag} · {len(entries)}×", favorite=False,
                                        alternate=entries[0].details[0] if guide else
                                        lookup_alternate_title(entries[0], language),
                                        action=None if guide else lambda: toggle())
        entries = entries[1:] if guide else entries
        families = tk.Frame(parent, bg=parent.cget("bg"))
        surface, theme = first.cget("bg"), self.theme
        arrow = self.small_button(first, "", lambda: toggle())
        arrow.configure(bg=surface, activebackground=surface, highlightthickness=0, padx=px(3), pady=0, takefocus=False)
        arrow.grid(row=0, column=2, sticky="e")
        arrow.affix_families = families
        size = self._icon_pixels(18)

        def show():
            opened = key in self.lookup_unfolded
            arrow.fold_image = fold_disc(arrow, size, opened, theme.control, theme.text)
            arrow.configure(image=arrow.fold_image)
            if not opened:
                families.pack_forget()
                return
            if not families.winfo_children():
                named = [affix_family(entry, language) for entry in entries]
                for entry, (title, kind, levels) in zip(entries, named):
                    # The levels only where two families read the same otherwise.
                    same = sum(other[:2] == (title, kind) for other in named) > 1
                    # Without a picture: the line above, which they belong to, has it.
                    self._lookup_result_row(families, entry, kind, title=title, alternate=levels if same else "", plain=True)
            families.pack(fill="x", padx=(px(16), 0), after=first.lookup_card)

        def toggle():
            self.lookup_unfolded ^= {key}
            show()
            self._refit_route()
            self._schedule_targets()

        show()

    def _lookup_result_row(self, parent, entry, tag, *, alternate="", title="", action=None, favorite=True, plain=False):
        """title and action instead of the entry's own; without favorite no star. plain leaves the picture out."""
        px = self.layout.px
        kind = lookup_kind(entry)
        area = kind
        if entry.category == "overlay-menu":
            area = "atlas" if entry.target[:1] == ("endgame",) else LOOKUP_MENU_AREAS.get(entry.target[:2], kind)
        elif entry.category == "atlas" and kind == "overlay-menu":
            area = "atlas"
        icon, accent = LOOKUP_VISUALS.get(area, ("lookup", None))
        ref, fallback_art = entry.artwork, ""
        if entry.category == "lexicon":
            art_accent, ref = lexicon_entry_visual(entry)
            if art_accent:
                accent = art_accent
        elif kind == "faq" and (topic := FAQ_TOPICS.get(entry.target["topic"])):
            # The questions show their topic's picture, as the FAQ's start tiles and the band of its page (Fabi,
            # 19.12.2026: no old line signs any more); without one the sign stays white.
            _, icon, _ = topic
            accent = self.theme.text
            art = faq_topic_art(entry.target["topic"])
            fallback_art = art[0] if isinstance(art, tuple) else art
        elif kind == "market" or (entry.category == "overlay-menu" and entry.target[:2] == ("lookup", "market")):
            market = entry.target[0] if kind == "market" else (entry.target[2:] or ("Currency",))[0]
            icon, fallback_art = MARKET_ICONS[market], f"topics/market/{market}"
        elif (kind == "atlas" and entry.target["tab"] == "crafting" and entry.favorite_ref
              and (slot := ATLAS_SLOT_ART.get(entry.favorite_ref[-1]))):
            ref = f"assets/ui/icon_{slot}.png"
        elif entry.category == "tools" and entry.target in ENTRY_TOOLS:
            ref = ENTRY_TOOLS[entry.target].picture
        color = self.lookup_badge_color(entry, accent)
        searching = self.lookup_category == "all"  # the search's hits have the larger picture, the FAQ's list has not
        size = self._icon_pixels(25 if searching else 18)
        shot = map_screenshot(f"map.{entry.target['id']}") if entry.category == "constructs" else (
            boss_screenshot(entry.target.get("row")) if entry.category == "lexicon" else None)
        if not shot and entry.category == "lexicon" and (entry.target.get("row") or {}).get("kind") == "place":
            from poe2_place_page import place_pictures
            shot = next(iter(place_pictures(entry.target["row"])), None)
        if entry.category == "constructs" and not searching and not mostly_pictured(
                map_screenshot(f"map.{row['slug']}") for row in construct_catalog()["karten"]):
            shot = None
        if kind == "builds":
            image = build_class_photo(parent, build_entry_class(entry.target), size=size)
        elif (entry.category == "overlay-menu" and entry.target[:2] == ("lookup", "builds") and len(entry.target) > 2
              and entry.target[2] != "all"):
            image = build_class_photo(parent, entry.target[2], size=size)  # "Builds · Monk" shows the Monk
        elif entry.category == "lexicon" and entry.target.get("group") in {"pools", "affixes"}:
            # An affix shows what it does, as in the crafting workbench, not the same sliders on every line. One
            # without a sign has the affixes' own picture, round as on their page: the open ring looked like an empty
            # check box, the small picture like a square one.
            line = (entry.target.get("titles") or ("", ""))[1] or entry.title
            image = mod_icon(parent, line, size) if mod_sign(line) != OTHER else disc_icon(
                parent, self._icon_pixels(36 if searching else 26), art=HUD_ICON_ART["atlas_mod_list"][0],
                zoom=ENTRY_TOOLS["affixes"].zoom)
        else:
            image = build_icon(parent, ref, size) or build_icon(parent, fallback_art, size)
        if shot:  # the map or the boss itself
            image = photo_disc(parent, shot, self._icon_pixels(36 if searching else 26))
        if plain or not searching and (entry.category in {"faq", "shortcuts", "tips"} or
                                       entry.category == "constructs" and not image):
            # The same sign on every line of one list says nothing (Fabi, 22.12.2026).
            icon, image, searching = "", None, False
        badge = " · ".join(filter(None, (tag, entry.details[0]))) if entry.category == "shortcuts" else tag
        row, _ = self.lookup_row(parent, title or entry.title, action or (lambda: self._pick_lookup(entry)), icon, color,
                                 badge=badge, image=image, subtitle=alternate, disc=36 if searching else 0)
        self._watch_hit_price(row, entry)
        # Beside both lines of the hit; its price comes between them and the star (_show_hit_price).
        rows = 2 if row.hit_subtitle is not None else 1
        effects = self.welcome_sample.accents if self.welcome_sample else self.app.card_accents
        if attributes := gem_attribute_badges(self, row, entry, tinted=effects in {"cards", "both"}):
            # The chips themselves: Tk knows the width of the frame around them only once it is laid out.
            beside = sum(chip.winfo_reqwidth() + px(2) for chip in (*attributes.winfo_children(), row.hit_badge) if chip)
            word = max(map(self.ui_font(8, "bold").measure, (title or entry.title).split()), default=0)
            if self.layout.width - self._icon_pixels(36 if searching else 26) - beside - px(56) >= word:
                attributes.grid(row=0, column=2, sticky="e", padx=(px(2), 0))  # level with the badge beside it
            else:  # below the badge where the name's longest word needs the room
                attributes.grid(row=1, column=1, sticky="e", padx=(px(4), px(2)), pady=(0, px(3)))
                if row.hit_subtitle is not None:
                    row.hit_subtitle.grid_configure(columnspan=1)
        if self.favorites_visible and favorite:
            self.favorite_button(row, lookup_favorite_path(entry), entry.title).grid(row=0, column=4, rowspan=rows, sticky="e")
        return row

    def lookup_row(self, parent, title, action, icon, color, *, badge="", image=None, subtitle="", patch=None, disc=0):
        """One search hit as a round card. badge is a short text at the right; patch, (version, status), shows the
        patch badge there instead (Fabi's B4, 18.12.2026). disc: the size of a larger picture that stands beside both
        lines, title and subtitle (Fabi, 22.12.2026). Without an icon and a picture the line has no disc."""
        px = self.layout.px
        theme = self.theme
        # Design C: each hit is a round card, its sign or picture in a dark disc; no frame (Fabi, 22.12.2026).
        fill = card_color(theme)
        shell = self.card_shell(parent, fill=fill, radius=px(12), inset=px(3))
        shell.set_colors(border="")
        shell.pack(fill="x", pady=(0, px(4)))
        surface = shell.fill
        pictured = bool(icon or image)
        size = self._icon_pixels(disc or 26) if pictured else 0
        disc = disc if pictured else 0
        picture = None
        if disc:
            picture = tk.Label(shell.body, bg=surface, bd=0, cursor="hand2")
            picture.pack(side="left", padx=(self.layout.content_px(5), 0), pady=self.layout.content_px(3))
        row = tk.Frame(shell.body, bg=surface)
        row.pack(fill="x", **({"side": "left", "expand": True} if disc else {}))
        row.lookup_card = shell
        row.columnconfigure(0, weight=1)
        button = self.small_button(row, title, action)

        title_look = partial(self._title_look, title)
        room = max(1, self.layout.width - size - px(125))
        first_font, first_text = title_look(room)
        # With its likely font from the start: a change in wrap lays the whole page out a second time.
        button.configure(anchor="w", justify="left", compound="left", bg=surface, bd=0,
                         relief="flat", overrelief="flat", highlightbackground=surface,
                         activebackground=self._card_surface(mix_color(fill, theme.text, .06)),
                         padx=self.layout.content_px(5), pady=self.layout.content_px(4),
                         wraplength=room, font=first_font, text=first_text)
        ground = mix_color(theme.control, "#000000", .3)
        if image:
            button.lookup_picture = image
            image = disc_with(button, size, image, ground=ground)
        elif pictured:
            ref, fallback = HUD_ICON_ART.get(icon, ("", icon))
            image = disc_icon(button, size, art=ref or None, glyph=fallback, color=color, ground=ground)
        beside = 0 if disc else size  # the picture inside the title's button
        (picture or button).configure(image=image or "")
        if picture is not None:
            picture.bind("<ButtonRelease-1>", lambda _event: action())
        button.hud_icon, button.hud_icon_key = image, (icon, size, color)
        button.grid(row=0, column=0, sticky="nsew")

        def wrap(event):
            width = button_text_width(button, event.width, beside)
            font, text = title_look(width)
            if (button.winfo_pixels(button.cget("wraplength")) != width or str(button.cget("font")) != str(font)
                    or button.cget("text") != text):
                button.configure(wraplength=width, font=font, text=text)

        button.bind("<Configure>", wrap)
        shell.activate(button)
        badge_label = None
        if patch:
            version, status = patch
            badge_label = patch_badge(row, version, self.display_language, base=theme.control, text=theme.text,
                                      font=self.ui_font(8, "bold"), px=px, status=status)
            badge_label.configure(cursor="hand2")
            badge_label.bind("<ButtonRelease-1>", lambda _event: action(), add="+")
            badge_label.grid(row=0, column=1, sticky="e", padx=(px(4), px(2)))
        elif badge:
            badge_font = self.ui_font(9, "bold")
            badge, wrap_width, below = self._badge_look(title, badge, size)
            badge_label = self.small_button(row, badge, action)
            self.style_lookup_badge(badge_label, color)
            badge_label.configure(takefocus=False,
                                  padx=self.layout.content_px(10), pady=px(3 if self.desktop_mode else 2),
                                  wraplength=wrap_width, font=badge_font,
                                  relief="flat", overrelief="flat", bd=0)
            if not below and badge_font.measure(badge) > wrap_width:
                # Tk can request less space than the wrap limit after a word break.
                # Reserve the text width and padding for multiline values.
                row.columnconfigure(1, minsize=wrap_width + 2 * self.layout.content_px(10) + px(6))
            if below:
                button.grid_configure(columnspan=2)
                badge_label.grid(row=2, column=0, columnspan=2, sticky="w", padx=self.layout.content_px(5), pady=(0, px(4)))
            else:
                badge_label.grid(row=0, column=1, sticky="e", padx=(px(4), px(2)))
        if subtitle:
            alternate = self.small_button(row, subtitle, action)
            alternate.configure(anchor="w", justify="left", bg=surface, bd=0, takefocus=False,
                                relief="flat", overrelief="flat", highlightbackground=surface,
                                activebackground=surface,
                                padx=beside + self.layout.content_px(5 if disc or not beside else 10), pady=0,
                                font=self.ui_font(9),
                                fg=mix_color(theme.text, theme.control, .3))
            # Under the badge too: beside it the line wrapped into a narrow column (Fabi, 18.12.2026).
            alternate.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, px(3)))

            def wrap_alternate(event):
                width = button_text_width(alternate, event.width)
                alternate.configure(wraplength=width, text=whole_words(alternate, self.ui_font(9), subtitle, width))

            alternate.bind("<Configure>", wrap_alternate)
        if self.desktop_mode:
            for widget in (picture, button, badge_label, alternate if subtitle else None):
                if widget is not None:
                    self._bind_new_page_tab(widget, action)
        row.hit_badge, row.hit_subtitle = badge_label, alternate if subtitle else None
        return row, badge_label

    def _title_look(self, title, width):
        """(font, text) of the title of a search hit in this width."""
        # Large type where the title keeps to two lines, else one size less and a third line, so that the lines of
        # a list read alike; a long word divides (word_parts). Smaller than the subtitle's 9 points only where Tk
        # would break inside a word otherwise (24.12.2026: "Kreaturen-Feuerwiderstand" stood tiny above its larger
        # subtitle).
        looks = []
        for points in (11, 10, 9, 8, 7):
            if looks and points < 9:
                break
            font = self.ui_font(points, "bold")
            if (text := divided(title, width, partial(self._text_width, font))) is not None:
                looks.append((font, text))
                if len(looks) == 2 or self._text_width(font, title) <= 1.7 * width:
                    break
        if not looks:  # no known joint: it goes on behind a hyphen, never in the middle of a word without a sign
            font = self.ui_font(9, "bold")
            looks.append((font, whole_words(self.window, font, title, width)))
        return looks[-1]

    def _badge_look(self, title, badge, size):
        """(text, wraplength, whether it stands below the title) of the badge beside that title."""
        px = self.layout.px
        badge_font = self.ui_font(9, "bold")
        # The longest word of the title goes first: the badge takes more lines rather than break it.
        word = max(map(self.ui_font(9, "bold").measure, title.split()), default=0)
        room = self.layout.width - size - word - self.layout.content_px(24) - px(40)
        # A combination ("Strg + Alt-Klick") stays on one line where it fits beside the title.
        whole = badge.replace(" + ", "\u00a0+\u00a0")
        if max(map(badge_font.measure, whole.split(" "))) <= room:
            badge = whole
        # Where even the parts of the title's words have no room beside the longest word of the badge, it stands on
        # a line of its own below (26.12.2026: "Große Armschi/enen" beside "Basisgegenstände").
        part = max((badge_font.measure(part) for word_ in title.split() for part in word_parts(word_)), default=0)
        below = max(map(badge_font.measure, badge.split(" "))) > room + word - part
        if below:
            room = self.layout.width - size - self.layout.content_px(24) - px(40)
        wrap_width = max(self.layout.content_px(100), min(badge_font.measure(badge), self.layout.content_px(150)))
        wrap_width = max(min(wrap_width, room), *map(badge_font.measure, badge.split(" ")))
        return badge, wrap_width, below

    def _open_affixes(self):
        """The affixes stand in the large Lexicon, beside the page the HUD shows. The page of its own stays for a HUD
        without that window; returns whether there is one."""
        opened = getattr(self.app, "open_lexicon_window", None)
        if opened is None:
            self.affix_browser = AffixBrowser()
            return False
        opened(place=("mods", "", None))
        return True

    def _pick_lookup(self, entry):
        if not self.lookup_entry_available(entry):
            return
        if lookup_kind(entry) == "overlay-menu":
            # The tools open beside the price check and the options (Fabi, 22.12.2026: all of them in one place).
            tool = entry.category == "tools" or entry.category == "overlay-menu" and entry.target[0] == "tool"
            if (self.app.locked_mouse_passthrough or self.app.welcome is not None
                    or not tool and (self.lookup_dialog or self.app.settings_visible())):
                return
        if entry.category == "overlay-menu":
            self._open_lookup_menu(entry.target)
        elif entry.category == "campaign":
            self._show_lookup_area(entry.target)
        elif entry.category == "boss":
            self._show_boss(entry.target)
        elif entry.category == "build-section":
            build, stage, topic = entry.target
            self.app.show_build_guide(build, stage, topic=topic)
        elif entry.category == "market":
            category, name = entry.target
            self._set_lookup("market", subcategory=category, market_query=name)
        elif entry.category == "atlas":
            if entry.target["tab"] == "home":
                self._open_endgame_home()
            else:
                self.open_atlas_tab(entry.target["tab"], entry.target.get("anchor"),
                                    page_title=entry.target.get("page_title"), from_lookup=True)
        elif entry.target == "build-planner-web":
            self.companion.open_planner_website()
        elif entry.category == "tools":
            if entry.target == "regex":
                self.app.regex_state.reset_page()
            elif entry.target == "affixes" and self._open_affixes():
                return
            elif entry.target == "crafting-helper" and getattr(self.app, "open_crafting_window", None):
                # The search hit opens the crafting workbench itself; its page stays behind with the website's.
                self.app.open_crafting_window()
            self._set_lookup("tools", query="", entry=entry)
        elif entry.category == "lexicon":
            self._set_lookup("lexicon", entry=entry)
        else:
            self._set_lookup(entry.category, entry=entry)

    def _open_lookup_menu(self, target):
        match target:
            case ("tab", tab):
                self._activate_hud_tab(tab, search_result=True)
            case ("settings", *page):
                self.app.open_settings(page=page[0] if page else None)
            case ("home",):
                self._lookup_home()
            case ("notes",):
                self.toggle_notes(search_result=True)
            case ("campaign-boss",):
                self._show_boss(self._lookup_campaign_boss())
            case ("endgame", page):
                self.open_atlas_tab(page, from_lookup=True)
            case ("lookup", category, *subcategory):
                self._set_lookup(category, subcategory=subcategory[0] if subcategory else None)
            case ("lexicon",):
                open_group(self)
            case ("league-lexicon",):
                self._open_league_lexicon()
            case ("import-build",):
                self.app.import_build()
            case ("tool", key):
                open_tool(TOOLS[key], self)
