"""The campaign page of the HUD: route rows, boss links, objective bar, live tracker, town tips, and campaign book."""

from __future__ import annotations

import re
import tkinter as tk
import webbrowser

import server

from poe2_build_choice_ui import PageParts
from poe2_focus_route import (
    FIRST_RUNE, FIRST_TWO_RUNES, SMITHING_TOOLS, act_one_beginner_tip, act_one_focus_area, focus_zone_key,
    red_vale_first_two_runes_done,
)
from poe2_language import CATALOG, area_label, boss_text, display_label, guide_edit, ui_text
from poe2_lexicon import web_url
from poe2_lexicon_ui import render_lexicon
from poe2_lookup_view import tk_lines
from poe2_map_tips_ui import TIP_HUBS, area_banner, map_screenshot, mostly_pictured, render_hub_tip
from poe2_overlay_lookup import atlas_map_entry, search_text
from poe2_places import place_here
from poe2_overlay_base import (
    BOSS_KINDS, BOSS_MARKER, CAMPAIGN_ACTS, GOLD, GUIDE_BLUE, HUD_ICON_ART, INFO, LAYOUT_KINDS,
    LIVE_TRACKER_FEEDBACK_MS, MUTED,
    OBJECTIVE_INSET, ROLE_COLORS, ROUTE_STAGE_POLL_MS, SUCCESS, TRACKER_TOPICS, VERTICAL_SHELL_PADDING, area_clues,
    campaign_focus_xp_tip, campaign_layout_id, next_objective, quest_clues, reward_key, zone_key,
)
from poe2_overlay_controls import FlowRow, GuideSearchEntry, detail_action, detail_variant, round_corners, watch
from poe2_overlay_layout import VERTICAL_HUD_MIN_HEIGHT
from poe2_overlay_theme_art import mix_color
from poe2_r18_features import AREA_TERM_ALIASES, TERM_CATALOG, hub_kind, hud_check_id, item_spans
from poe2_regex import ACT_ONE_BOOTS_PRESET, preset_profile, search_query
from poe2_regex_ui import copy_regex
from poe2_round_art import PILL_RADIUS, RoundPill, art_pill, as_font, disc_icon, photo_disc
from poe2_second_character import for_second_character
from poe2_shared_content import campaign_section_rows, sections_for_mode


LINK_LINES = 2  # a link of the footer with more lines beside the book's pill stands above it
# The endgame's counterpart of the campaign book: every Atlas map of the lexicon, in groups, with a filter field
# (Fabi, 18.12.2026). The book's button at the foot of the area page opens it while the character is in a map.
MAP_INDEX = "maps"
MAP_INDEX_GROUPS = (
    ("map", ("Maps", "Maps", "Maps"), INFO),
    ("unique", ("Einzigartige Maps", "Unique Maps", "Unique maps"), "#efb287"),
    ("citadel", ("Zitadellen", "Citadels", "Citadels"), GOLD),
    ("pinnacle", ("Pinnacle-Arenen", "Pinnacle-Arenen", "Pinnacle arenas"), BOSS_MARKER),
    ("mission", ("Missionen & Burgen", "Missionen & Castles", "Missions & castles"), INFO),
    ("island", ("Expeditions-Inseln", "Expedition-Inseln", "Expedition islands"), INFO),
    ("place", ("Weitere Orte", "Weitere Orte", "Other places"), INFO),
    ("content", ("Map-Inhalte", "Map-Inhalte", "Map content"), INFO),
)
# The families of the map lexicon (tools/build_map_lexicon.py) and the group each stands in.
MAP_INDEX_FAMILIES = {"mission": "mission", "castle": "mission", "island": "island"}
# The index builds the rows that fill the HUD at once and the rest in batches of this many once the page shows: all
# 124 maps at once took half a second and more before the page appeared (Fabi, 19.12.2026: "lädt sehr langsam").
MAP_INDEX_BATCH = 12


def fold_card_body(body, closed):
    """Hide or show the body of a section card in place. It goes back where it was packed, with its padding."""
    if closed:
        if body.winfo_manager() != "pack":
            return
        siblings = body.master.pack_slaves()
        place = siblings.index(body) + 1
        info = {key: value for key, value in body.pack_info().items() if key != "in"}
        if place < len(siblings):
            info["before"] = siblings[place]
        body.fold_pack = info
        body.pack_forget()
    elif not body.winfo_manager() and getattr(body, "fold_pack", None) is not None:
        before = body.fold_pack.get("before")
        info = body.fold_pack if before is None or before.winfo_manager() == "pack" else {
            key: value for key, value in body.fold_pack.items() if key != "before"}
        body.pack(**info)


class CampaignViewMixin:
    """Methods of GuideWindow, kept apart to keep the HUD module readable."""

    @staticmethod
    def _town_tip_id(zone, matches=()):
        towns = CATALOG.get("townTips", {})
        ident = next((clue["id"] for clue in matches if clue["id"] in towns), None)
        if ident is not None:
            return ident
        key = zone_key(zone)
        default = key if hub_kind(zone) in {"town", "clearfell", "ziggurat"} else None
        return next((ident for ident, town in towns.items() if key in town["zones"]), default)

    def _town_tips_closed(self, town_id):
        return town_id in self.app.prefs.get("collapsed_town_tips", ())

    def _remember_town_tips(self, town_id, closed):
        collapsed = set(self.app.prefs.get("collapsed_town_tips", ()))
        if closed:
            collapsed.add(town_id)
        else:
            collapsed.discard(town_id)
        self.app.save_preferences(collapsed_town_tips=sorted(collapsed))

    def _campaign_context_tips_visible(self):
        return (not self.welcome_sample and self.app.campaign_context_tips_enabled
                and "Tipps" not in self.app.prefs.get("hidden_sections", ()))

    def _campaign_context(self, zone, view):
        if not view or not self._campaign_context_tips_visible():
            return "", False
        ident = act_one_beginner_tip(zone, view, self.focus_confirmations, checked=self.app.checklist["checked"])
        return ident, view.smithing_hand_in_available

    def _pack_campaign_context(self, parent, ident, smithing):
        language = self.display_language
        if ident:
            row = CATALOG["beginnerFocusTips"][ident]
            self.pack_message(parent, row[language], tone="muted", points=10, **self.editor_markup(row))
        if smithing:
            label = "Tools handed to Renly" if language == "en" else "Schmiedewerkzeuge bei Renly abgegeben"
            action = self.small_button(parent, label, lambda: self._confirm_live_tracker_step(SMITHING_TOOLS))
            action.pack(anchor="w", pady=(self.layout.px(3), 0))

    def _copy_campaign_boots_regex(self):
        language = self.display_language
        query = search_query(preset_profile(ACT_ONE_BOOTS_PRESET), "de" if language == "de" else "en")
        copy_regex(self, query, language, feedback="Copied." if language == "en" else "Kopiert.")

    def _campaign_boots_copy_row(self, parent):
        px = self.layout.px
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.copy_button = self.small_button(row, "", self._copy_campaign_boots_regex)
        row.copy_button.pack(side="left", padx=(0, px(6)))
        row.paste_hint = tk.Label(row, anchor="w", justify="left", width=1, padx=0, pady=0,
                                  bd=0, highlightthickness=0)
        row.paste_hint.pack(side="left", fill="x", expand=True)
        row.paste_hint.bind("<Configure>", lambda event: row.paste_hint.configure(wraplength=event.width))
        return row

    def _style_campaign_boots_copy_row(self, row):
        english = self.display_language == "en"
        surface = row.master.cget("bg")
        row.configure(bg=surface)
        row.copy_button.configure(text="Copy regex" if english else "Regex kopieren",
                                  font=self.ui_font(9, "bold"), **self._button_colors())
        hint = "Paste into Renly's shop search." if english else "Bei Renly ins Suchfeld einfügen."
        row.paste_hint.configure(text=hint, bg=surface, fg=self.section_color(MUTED), font=self.ui_font(10))

    def place_here(self, zone):
        """The lexicon id of the endgame place the character is in, such as Atziri's Temple, while the page shows
        that area; None elsewhere and for a Lexicon without it."""
        location = server.get_location_status()
        place = place_here(location)
        if not place or zone_key(location.get("zone")) != zone_key(zone) or place not in self.app.website_lexicon():
            return None
        return place

    def _atlas_map_here(self, zone):
        """The location, when the campaign page shows the Atlas map or the endgame place the character is in."""
        if self.guide_section != "quest" or not (getattr(self.app, "in_endgame_map", False) or self.place_here(zone)):
            return None
        location = server.get_location_status()
        return location if zone and zone_key(location.get("zone")) == zone_key(zone) else None

    def _render_atlas_map(self, parent, zone, area_id):
        language = self.app.language
        ident = self.place_here(zone) or atlas_map_entry(self.app.website_lexicon(), zone, area_id)
        entry = self.app.term_tips.build_lexicon_entry(("term", ident)) if ident else None
        if entry is None:
            missing = ("Zu dieser Map gibt es noch keinen Lexikon-Eintrag.",
                       "Zu dieser Map gibt es noch keinen Lexikon-Eintrag.", "There is no glossary entry for this map yet.")
            self.pack_message(parent, display_label(missing, language), tone="muted", points=10)
            return
        # In the map its card shows the tips and asks what the player noticed, right under its values.
        render_lexicon(self, parent, entry=entry, pick=self._open_map_link, map_report=True)

    def _map_tip_hub(self, zone):
        """The key of the hideout or town the character stands in once in the endgame; None in other areas and
        False where the page shows no live area (another page, a looked-up area)."""
        if self.guide_section != "quest" or self.campaign_book_open:
            return False
        status = server.get_location_status()
        if status.get("status") not in ("detected", "last_log_entry") or zone_key(status.get("zone", "")) != zone_key(zone):
            return False
        hub = hub_kind(zone)
        if hub not in TIP_HUBS:
            return None
        if hub != "ziggurat" and (status.get("character_level") or 0) < 65 and not getattr(self, "endgame_mode", False):
            return None
        return zone_key(zone)

    def _open_map_link(self, entry):
        """A boss of the map card opens in the search, like a link; Back leads to the area again (Fabi, 18.12.2026:
        it led to the search)."""
        if not self.lookup_entry_available(entry):
            return
        from_area = self.guide_section != "lookup"
        if from_area:
            self.search_origin = self._capture_search_origin()
            self.reset_lookup()
        self.guide_section = "lookup"
        self._style_tabs()
        self._set_lookup("lexicon", query="", entry=entry)
        if from_area:
            self.lookup_history.clear()

    def _render_area_banner(self, parent, zone, matches):
        """A screenshot of the area across the top of its page, like a map's (Fabi, 19.12.2026: the Well of Souls);
        in Intelligent only where the card of the current goal is hidden, which otherwise carries it faint behind
        (_area_shot); nothing for an area without one."""
        ident = campaign_layout_id(CATALOG, zone, matches)
        return area_banner(self, parent, ident) if ident else None

    def _area_shot(self, zone, matches):
        """The path of the area's first screenshot, None without one."""
        from poe2_map_tips_ui import area_screenshots

        ident = campaign_layout_id(CATALOG, zone, matches)
        shots = area_screenshots(ident) if ident else ()
        return shots[0] if shots else None

    def _route_rows(self, matches, bosses, goal, zone, *, tracker_sections=None, tracker_heading="", mode=None,
                    tracker_copy=None, tracker_action=None, tracker_view=None, town_view=None):
        mode = mode or self.guide_mode
        short = mode == "veteran"
        parent = self.route_rows
        language = self.app.language
        self.link_skip = {("area", zone_key(zone))}  # the page itself needs no link
        if tracker_sections is None and (hub := self._map_tip_hub(zone)) is not False:
            # Now and then a tip about a map in the hideout or town (variant 3 of the map tips).
            render_hub_tip(self, parent, hub)
        if town_view:
            self._render_now_card(town_view, matches, zone, bosses)
        if tracker_sections is None and self.hideout_here(zone):
            # The hideout shows one block for what one plays instead of the old tips and checklist (Fabi's choice
            # on L25, 18.12.2026): the next map, the build check or the market report.
            self.render_hideout(parent)
            self.render_town_tips = self.finish_sections = lambda: None
            self.structured_guide, self.integrated_tasks = True, set()
            return
        goal_clue = next((clue for clue in matches if clue.get("cue") == goal), None) if goal else None
        translations = CATALOG.get("routes", {})
        matches = [{**clue, **translations.get(clue["id"], {}).get(language, {})} for clue in matches]
        colors = self.route_term_colors(bosses)
        diagrams = CATALOG.get("areaLayouts", {})
        diagram_id = campaign_layout_id(CATALOG, zone, matches)
        diagram = diagrams.get(diagram_id, {})
        self.structured_guide = bool(diagram_id)
        self.integrated_tasks = set(diagram.get("removedChecks", {}).get(mode, ()))
        zone_id = matches[0]["id"] if matches else zone_key(zone)
        town_id = self._town_tip_id(zone, matches)
        town = CATALOG.get("townTips", {}).get(town_id)
        checked = self.app.checklist["checked"]
        groups = []
        hidden = self.app.prefs.get("hidden_sections", [])
        removed_tips = "Tipps" in diagram.get("removedHeadings", {}).get(mode, ())
        focus_details = tracker_sections is not None and self.focus_mode
        book = self.campaign_book_open
        checklist_enabled = book or self.app.checklist_enabled and (
            not focus_details or self.app.prefs.get("focus_detail_checklist") is True)
        visible = tracker_sections is None
        current_heading = ""
        context = (self.guide_section, zone_id, self.app.checklist.get("character"), self.app.checklist.get("runId"))
        if getattr(self, "review_context", None) != context:
            self.review_context = context
            self.review_sections = set()
            self.folded_sections = set()
            if diagram.get("sharedSections"):
                self.folded_sections.update(s["heading"] for s,meta in sections_for_mode(diagram,mode) if meta.get("collapsed"))
            self.town_tip_index = -1
            self.review_completed = False
        hide_completed = checklist_enabled and not book and self.app.prefs.get("checklist_hide_completed", False)
        fold_completed = checklist_enabled and not book and self.app.prefs.get("checklist_fold_completed", True)
        show_completion = checklist_enabled and tracker_sections is None and (book or not self.focus_mode)

        folds = {}  # section -> (button, body, closed) of the cards finish_sections made foldable

        def toggle_section(ident):
            button, body, closed = folds[ident]
            if ident == "Tipps" and town_id is not None:
                self._remember_town_tips(town_id, not closed)
            elif closed:
                self.folded_sections.discard(ident)
                self.review_sections.add(ident)
            else:
                self.review_sections.discard(ident)
                self.folded_sections.add(ident)
            if not (body.winfo_exists() and button.winfo_exists()):
                self.update(self.app.state, force=True)
                return
            # Only this card opens or closes: rebuilding the page took 140 ms and 49 new widgets per click (Qt
            # prototype report, 19.12.2026). The page keeps its scroll position; its new height reaches the HUD
            # through the <Configure> of route_rows (_refit_route).
            folds[ident] = button, body, not closed
            fold_card_body(body, not closed)
            button.section_caret.show_fold(not closed)
            self._schedule_targets()

        def route_message(value, *, heading=False, task=None, boss_ref=None, section_label=None, **options):
            nonlocal visible, current_heading
            step_id = task or ""
            if task:
                self.integrated_tasks.add(task)
            if task == FIRST_TWO_RUNES and not checked.get(task) and red_vale_first_two_runes_done(checked):
                task = FIRST_RUNE
                self.integrated_tasks.add(task)
            if heading:
                current_heading = value
                category = "Quest" if value == "Questbelohnungen" else value
                if tracker_sections is None:
                    visible = category == "Checkliste" or category not in hidden
                    if town_view and category == "Layout":
                        visible = False
                else:
                    tracker_sections[value] = options.get("tone", "gold")
                    visible = value == tracker_heading
                if not visible:
                    return
                ident = value
                close = (self._toggle_objective_details if self.showing_objective_bar
                         and self.objective_details and self.objective_return is None else None)
                icon = TRACKER_TOPICS[value][2] if value in TRACKER_TOPICS else "checkbox"
                # Design C also for the detail under the tiles of the smart view (Fabi, 18.12.2026: it still showed
                # the old card with its rule and the bar at the side).
                tone = options.get("tone", "gold")
                if value == "Tipps" and tone in ("gold", "gameplay_title"):
                    # Tips in the green of success, as in Kachel proposal 1 (Fabi, 18.12.2026).
                    tone = "success"
                button, body = self.guide_card(parent, tone, header_action=tracker_action,
                                               prominent_action=tracker_action is not None,
                                               header_status=show_completion, close_action=close,
                                               section_icon=icon, collapsible=tracker_sections is None)
                if close:
                    self.objective_return = button.section_close
                groups.append((ident, section_label or ui_text(value, language), button, body, []))
                return
            if tracker_copy is not None and current_heading and value.strip():
                copy = value if language == "hybrid" else ui_text(value, language)
                tracker_copy.setdefault(current_heading, []).append(("text", copy))
            if not visible:
                return
            container = groups[-1][3] if groups else parent
            if task and checklist_enabled and groups:
                groups[-1][4].append(task)
            if value.startswith("Optional") and options.get("marker"):
                options["tone"] = "optional"
            font = self.title_font(13, "bold") if heading else self.ui_font(11)
            if language != "hybrid":
                value = ui_text(value, language)
                if not heading:
                    options.setdefault("term_colors", colors)
                    options.setdefault("body_color", self.theme.text)
            marker = ""
            boss_step = CATALOG.get("bossSteps", {}).get(step_id, {})
            boss_id = boss_ref or (step_id.removeprefix("boss:") if step_id.startswith("boss:") else boss_step.get("id"))
            if boss_id and boss_step.get("mode", mode) == mode:
                marker, shade = "⚔ BOSS", BOSS_MARKER
            elif step_id.endswith("-waypoint") or re.match(
                    r"^(?:(?:aktiviere den|activate(?: the)?) )?(?:wegpunkt|waypoint|waystone)\b", value, re.I):
                marker, shade = "◆", INFO
            if marker:
                value = marker + " · " + value if marker != "◆" else marker + "  " + value
                options.pop("marker", None)
                if self.app.card_accents in {"headings", "both"}:
                    options["manual_colors"] = {**(options.get("manual_colors") or {}), marker: shade}
            section_id, section_tasks = (groups[-1][0], groups[-1][4]) if groups else (None, [])

            def checked_row(done):
                if done and all(key == task or checked.get(key) for key in section_tasks):
                    self.review_sections.discard(section_id)

            self.pack_task(container, value, task if checklist_enabled else None,
                           on_checked=checked_row, font=font, **options)

        def route_image(image):
            if tracker_copy is not None and current_heading:
                tracker_copy.setdefault(current_heading, []).append(("image", image))
            if visible:
                self._layout_image(groups[-1][3] if groups else parent, image)

        def finish_sections():
            if tracker_sections is not None:
                for _, title, button, _, _ in groups:
                    button.configure(text=title, state="disabled", takefocus=False, cursor="arrow",
                                     disabledforeground=button.cget("fg"))
                return
            has_completed = False
            for ident, title, button, body, tasks in groups:
                complete = bool(tasks) and all(checked.get(key) for key in tasks)
                if ident == "Tipps" and town_id is not None:
                    closed = self._town_tips_closed(town_id)
                else:
                    has_completed |= complete
                    if not complete:
                        self.review_sections.discard(ident)
                    auto_closed = fold_completed and complete and not self.review_completed and ident not in self.review_sections
                    closed = ident in self.folded_sections or auto_closed
                    if hide_completed and complete and not self.review_completed:
                        getattr(body.master, "guide_shell", body.master).pack_forget()
                        continue
                folds[ident] = button, body, closed
                button.configure(text=title, command=lambda i=ident: toggle_section(i))
                button.section_caret.show_fold(closed)
                if complete and show_completion:
                    button.section_status.configure(text="✓ Done" if language == "en" else "✓ Erledigt")
                    button.section_status.pack(side="right", before=button,
                                               padx=(self.layout.px(4), self.layout.px(3)))
                if closed:
                    fold_card_body(body, True)
            if hide_completed and (has_completed or self.review_completed):
                labels = ("Erledigte ausblenden", "Hide completed") if self.review_completed else (
                    "Erledigte anzeigen", "Show completed")
                def toggle_review():
                    self.review_completed = not self.review_completed
                    self.update(self.app.state, force=True)
                self.small_button(parent, labels[language == "en"], toggle_review).pack(anchor="w", pady=(4, 0))

        def route_field(clue, field, *, prefix="", task=None, **options):
            original = clue.get(field) or ""
            edit = guide_edit("routeEdits", clue["id"], field)
            route_message(prefix + edit.get(language, original), task=task or hud_check_id("route-field", clue["id"], field),
                          **self.editor_markup(edit), **options)

        def render_town_tips():
            if not town or removed_tips:
                return
            route_message("Tipps", tone="gameplay_title", heading=True)
            pool = CATALOG["townTipPool"]
            if tracker_copy is not None:
                for tip_id in (*town["defaults"], *town["more"]):
                    route_message(pool[tip_id][mode][language])
                return
            if not visible:
                return
            def town_tip(tip_id):
                tip = pool[tip_id]
                line = tip[mode]
                faq = tip.get("faqLink")
                faq_link = (faq["labels"][language], faq["id"]) if faq else None
                route_message(line[language], task=hud_check_id("town-tip", tip_id), tone="gameplay_title", marker=True,
                              body_color=self.theme.text, term_colors=colors, faq_link=faq_link, **self.editor_markup(line))
                if tip_id == "a1-movement-boots" and self._campaign_context_tips_visible():
                    row = self._campaign_boots_copy_row(groups[-1][3])
                    self._style_campaign_boots_copy_row(row)
                    row.pack(fill="x", padx=self.layout.px(4), pady=(self.layout.px(2), self.layout.px(4)))
            for tip_id in town["defaults"]:
                town_tip(tip_id)
            if focus_details or town_view:
                tip_id, smithing = self._campaign_context(zone, town_view or tracker_view)
                self._pack_campaign_context(groups[-1][3], tip_id, smithing)
            extras = town["more"]
            if not extras:
                return
            if checklist_enabled:
                groups[-1][4].extend(hud_check_id("town-tip", tip_id) for tip_id in extras)
            index = self.town_tip_index
            if index >= 0:
                # A chip with room above it instead of a line and a coloured heading (Fabi, 22.12.2026).
                parent = groups[-1][3]
                PageParts(self, parent, language).chip(parent, ui_text("Zusatz-Tipp", language)).pack(
                    anchor="w", padx=self.layout.px(4), pady=(self.layout.px(10), self.layout.px(2)))
                town_tip(extras[index])
            label = "Weitere Tipps" if index < 0 else "Nächster Tipp" if index < len(extras) - 1 else "Zusatz-Tipp schließen"
            def next_tip():
                self.town_tip_index = index + 1 if index < len(extras) - 1 else -1
                self.update(self.app.state, force=True)
            self.small_button(groups[-1][3], ui_text(label, language), next_tip).pack(anchor="w", padx=4, pady=4)

        self.render_town_tips = render_town_tips
        self.finish_sections = finish_sections
        self.section_row = route_message
        if tracker_sections is None and not matches and (location := self._atlas_map_here(zone)):
            # In an Atlas map the page shows the map's lexicon card: description, stats and boss. Its tiles stand
            # right on the page, without a "Map" section around them: the head tile already names the map (Fabi,
            # 18.12.2026).
            if "Map" not in hidden:
                self._render_atlas_map(parent, zone, location.get("area_id", ""))
            return
        if not matches and hub_kind(zone) == "town" and not town:
            if tracker_sections is None and not town_view:
                self.pack_task(parent, ui_text("Prüfe im Questlog, mit wem du im Lager sprechen sollst und in welches Gebiet es weitergeht.", language),
                               hud_check_id("town-questlog", zone_key(zone)))
            return
        colors.update({name: ROLE_COLORS[TERM_CATALOG[ident]["role"]]
                       for name, ident in AREA_TERM_ALIASES.get(diagram_id, {}).items()})
        if tracker_sections is None and not town_view and diagram_id:
            area_banner(self, parent, diagram_id)
        if "sections" in diagram:
            second_character = getattr(self.app, "second_character", False)
            for section, meta, lines in campaign_section_rows(diagram, mode):
                if second_character:
                    lines = for_second_character(lines)
                image = (meta.get("image") or {}).get("asset","").split("/")[-1] if meta else (section.get("image") if not short else None)
                if lines or image or (diagram.get("template") and meta):
                    route_message(section["heading"], tone=meta.get("tone",section["tone"]), heading=True,
                                  section_label=meta.get("title",{}).get(language))
                    untracked = 0
                    for line in lines:
                        task = line.get("checkId")
                        paragraph = line.get("kind") == "paragraph"
                        if not task and not paragraph:
                            task = hud_check_id("area", diagram_id, section["heading"], untracked)
                            untracked += 1
                        route_message(line[language], task=task, boss_ref=line.get("bossId"), tone=meta.get("tone",section["tone"]), marker=not paragraph,
                                      body_color=self.theme.text, term_colors=colors,
                                      **self.editor_markup(line))
                    if image:
                        route_image(image)
            if tracker_sections is None and diagram_id in {"a2-well", "a2-abyssal-depths"}:
                label = display_label(("Abgrund im Lexikon", "Abyss im Lexikon", "Abyss in the glossary"), language)
                target = "website.abyss"
                if self.lookup_category_available("lexicon") and target in self.app.website_lexicon():
                    action = lambda: self.open_link(("term", target))
                else:
                    url = web_url(language, "begriff-abyss", thema="league")
                    action = lambda: webbrowser.open(url)
                self.small_button(parent, label, action).pack(anchor="w", pady=4)
            if tracker_sections is None and bosses:
                self._boss_guide_title()
                for boss in bosses:
                    self._boss_link(boss)
            return
        if diagram and diagram.get("landmarks"):
            def landmark_line(line, **options):
                route_message(line[language], body_color=self.theme.text, term_colors=colors,
                              **self.editor_markup(line), **options)

            if short:
                route_message("Layout", tone="info", heading=True)
                landmark_line(diagram["compact"], task="route:" + diagram_id, tone="info", marker=True)
                for index, stop in enumerate(diagram["landmarks"]):
                    landmark_line(stop["compact"], task=stop.get("checkId") or hud_check_id("landmark", diagram_id, index),
                                  tone="info", marker=True)
            else:
                route_message("Layout", tone="info", heading=True)
                landmark_line(diagram["text"], task="route:" + diagram_id, tone="info", marker=True)
                for index, stop in enumerate(diagram["landmarks"]):
                    landmark_line(stop["body"], task=stop.get("checkId") or hud_check_id("landmark", diagram_id, index),
                                  tone="info", marker=True)
                route_image(diagram["image"])
            route_message("Optionale Ziele", tone="optional", heading=True)
            for index, stop in enumerate(diagram["optionalStops"]):
                landmark_line(stop["compact" if short else "body"],
                              task=stop.get("checkId") or hud_check_id("landmark-optional", diagram_id, index),
                              tone="optional", marker=True)
            if tracker_sections is None:
                for boss in bosses:
                    self._boss_link(boss)
            return
        if short:
            compact_groups = {}
            if diagram:
                compact_groups["Layout"] = [(diagram["compact"][language], hud_check_id("layout", diagram_id), "info", colors, {})]
            terms = colors
            for clue in matches:
                kind = clue.get("kind", "")
                tone = "quest"
                if kind in LAYOUT_KINDS or kind == "Fortschritt":
                    tone = "info"
                elif "permanent" in kind.lower():
                    tone = "success"
                elif kind in BOSS_KINDS:
                    tone = "gold"
                steps = clue.get("compactSteps")
                entry = "compact" if steps is None else "compactSteps"
                colors = terms
                if steps is None:
                    steps = [" → ".join(dict.fromkeys(filter(None, (clue.get("cue"), clue.get("target")))))]
                    cue = clue.get("cue")
                    if cue:
                        colors = {**terms, cue: {"info": INFO, "quest": GUIDE_BLUE, "success": SUCCESS, "gold": GOLD}[tone]}
                step_tasks = {
                    "a1-riverbank": (None, None, "route:a1-riverbank", "boss:miller"),
                    "a1-clearfell-exit": ("run:clearfell-waypoint", "run:clearfell-campsite", None),
                    "a1-clearfell-beira": ("run:beira-reward",),
                }.get(clue["id"], ())
                for index, step in enumerate(steps):
                    if step:
                        task = step_tasks[index] if index < len(step_tasks) else None
                        heading = "Layout" if tone == "info" else "Quest"
                        if step.startswith("WASD"):
                            heading = "Settings / Gameplay"
                        elif task == "run:clearfell-campsite" or kind == "Optionaler Loot":
                            heading = "Optionale Ziele"
                        elif tone == "success":
                            heading = "Permanenter Bonus"
                        elif task == "route:a1-riverbank":
                            heading = "Questbelohnungen"
                        path = (entry,) if entry == "compact" else (entry, index)
                        edit = guide_edit("routeEdits", clue["id"], *path)
                        compact_groups.setdefault(heading, []).append(
                            (edit.get(language, step), task or hud_check_id("route-field", clue["id"], *path),
                             tone, colors, self.editor_markup(edit)))
            if not matches and goal:
                compact_groups.setdefault("Quest", []).append((goal, hud_check_id("goal", zone_id, goal), "quest", colors, {}))
            heading_tones = {"Layout": "info", "Optionale Ziele": "optional", "Permanenter Bonus": "success",
                             "Settings / Gameplay": "gameplay_title"}
            for heading, rows in compact_groups.items():
                route_message(heading, heading=True, tone=heading_tones.get(heading, "quest"))
                for step, task, tone, terms, markup in rows:
                    route_message(step, task=task, tone=tone, marker=True, body_color=self.theme.text,
                                  term_colors=terms, **markup)
            if tracker_sections is None:
                for boss in bosses:
                    self._boss_link(boss)
            return

        exit_clue = next((clue for clue in matches if clue["id"] == "a1-clearfell-exit"), None)
        if exit_clue:
            route_message("Layout", tone="info", heading=True)
            route_field(exit_clue, "instruction", task="run:clearfell-waypoint",
                          tone="info", marker=True, highlight=("The Mud Burrow", "The Grelwood"))

            for clue in matches:
                if clue.get("id") == "a1-clearfell-beira":
                    route_message("Permanenter Bonus", tone="success", heading=True)
                    route_field(clue, "instruction", task="run:beira-reward", tone="gold", marker=True, highlight="Beira of the Rotten Pack")
            route_message("Optionale Ziele", tone="optional", heading=True)
            route_field(exit_clue, "campsiteTip", task="run:clearfell-campsite", tone="optional", marker=True, body_color=self.theme.text, term_colors=colors)
            if tracker_sections is None:
                self._route_boss_links(bosses, set(), route_message)
            return

        gameplay = [clue for clue in matches if clue.get("gameplayTip")]
        if gameplay:
            route_message("Settings / Gameplay", tone="gameplay_title", heading=True)
            for clue in gameplay:
                route_field(clue, "gameplayTip", tone="gameplay", marker=True)
        quests = quest_clues(matches)
        layouts = [clue for clue in matches if clue.get("kind") in LAYOUT_KINDS]
        if not layouts and quests and quests[0].get("kind") == "Fortschritt":
            layouts = quests[:1]
        if layouts or diagram:
            route_message("Layout", tone="info", heading=True)
        if diagram and (visible or tracker_copy is not None):
            route_message(diagram["text"][language], tone="info", marker=True,
                          task=hud_check_id("layout", diagram_id),
                          highlight=("Red Vale", "Roten Tal", "äußeren Ecken", "outer corner"))
            route_image(diagram["image"])
        for clue in layouts:
            field = "instruction" if clue.get("instruction") else "cue"
            route_field(clue, field, tone="info", marker=True, highlight=clue.get("highlight"))
            if clue.get("status") == "test":
                route_message("Je nach Kartenlayout", tone="muted")
        riverbank = any(clue.get("id") == "a1-riverbank" for clue in matches)
        if riverbank:
            route_message("Questbelohnungen", tone="quest", heading=True)
            route_message("Waffe und erster Gem", task="route:a1-riverbank", tone="quest", marker=True, body_color=self.theme.text, term_colors=colors)
            quests = [clue for clue in quests if clue.get("id") != "a1-riverbank"]
        elif goal or quests:
            route_message("Quest", tone="quest", heading=True)
        if goal and not riverbank:
            edit = guide_edit("routeEdits", goal_clue["id"], "cue") if goal_clue else {}
            task = (hud_check_id("route-field", goal_clue["id"], "cue") if goal_clue else
                    hud_check_id("goal", zone_id, goal))
            localized_goal = translations.get(goal_clue["id"], {}).get(language, {}).get("cue", goal) if goal_clue else goal
            route_message(edit.get(language, localized_goal), task=task, tone="quest", marker=True,
                          **self.editor_markup(edit))
        rewards = set()
        for clue in quests:
            permanent = "permanent" in clue.get("kind", "").lower()
            tone = "success" if permanent else "text"
            cue = clue.get("cue", "")
            instruction = clue.get("instruction") or cue
            if cue and cue != goal:
                route_field(clue, "cue", tone="success" if permanent else "quest")
            if clue not in layouts and instruction != goal:
                route_field(clue, "instruction" if clue.get("instruction") else "cue",
                            tone=tone, marker=True, highlight=clue.get("highlight"))
            target = clue.get("target") or ""
            reward = permanent or any(item_spans(target)) or clue.get("kind") == "Optionaler Loot"
            if target and (reward or clue not in layouts):
                prefix = ""
                if reward:
                    rewards.add(reward_key(target))
                    prefix = "Spätere Belohnung · " if clue.get("kind") == "Permanenter Bonus vorbereitet" else "Belohnung · "
                route_field(clue, "target", prefix=prefix, tone="success" if permanent else "muted")
        if tracker_sections is None:
            if not (goal or quests or bosses or layouts):
                self.pack_message(parent, "Starte PoE2 und betrete ein Gebiet.", tone="muted")
            self._route_boss_links(bosses, rewards, route_message)

    def _route_boss_links(self, bosses, rewards, route_message):
        manor_footer_shown = False
        for boss in bosses:
            if boss.get("id") in {"candlemass", "geonor"} and manor_footer_shown:
                pass
            elif boss.get("id") in {"miller", "beira", "rust-king", "ervig", "lachlann", "asinia", "draven", "crowbell", "executioner", "candlemass", "geonor", "king-mists"}:
                self._boss_guide_title()
                manor_footer_shown = boss.get("id") in {"candlemass", "geonor"}
            elif boss.get("reward") and reward_key(boss["reward"]) not in rewards:
                language = self.app.language
                label = {"drop": "Beute", "quest": "Questbelohnung", "nearby": "In der Nähe",
                         "progress": "Fortschritt"}.get(boss.get("rewardKind"), "Belohnung")
                localized = boss_text(boss, language)
                edit = guide_edit("bossEdits", boss["id"], "rewardText")
                route_message(ui_text(label, language) + " · " + edit.get(language, localized.get("rewardText") or localized["reward"]), tone="muted",
                              task=hud_check_id("boss-reward", boss["id"]),
                              **self.editor_markup(edit))
            self._boss_link(boss)

    def _boss_guide_title(self):
        if self.guide_section == "lookup":
            return  # an area's page from the book: the row below names itself
        font = self.ui_font(11)
        title = ui_text("↓ Detaillierter Boss-Guide", self.app.language)
        # The footer already separates the links from the route; the title lines up with the campaign book.
        tk.Label(self.route_links, text=title, font=font, bg=self.hud_bg, fg=self.theme.text,
                 justify="left").pack(anchor="w", pady=(self.layout.px(4), 0))

    def _boss_link(self, boss):
        label = boss_text(boss, self.app.language)["name"]
        if self.guide_section == "lookup":
            # Below the picture of an area from the book: the boss with its picture as one row that leads on.
            from poe2_campaign_art import station_art

            art = station_art({"ref": f"boss:{boss['id']}", "icon": "boss"})
            PageParts(self, self.route_links, self.display_language).link_row(
                label, display_label(("Boss-Guide", "Boss-Guide", "Boss guide"), self.display_language),
                lambda: self._show_boss(boss), art=art, glyph="boss")
            return
        px, control = self.layout.px, self.theme.control
        tone = self.section_color(BOSS_MARKER)
        # Design C: a boss guide is a round tile like the topic tiles above it, its sign in a dark disc
        # (Fabi, 18.12.2026: the small "⚔ BOSS" capsule still looked like the old HUD).
        fill = mix_color(control, tone, .12)
        shell = self.card_shell(self.route_links, fill=fill, border=fill, radius=px(PILL_RADIUS + 3), inset=px(1),
                                border_inset=0)
        button = self.small_button(shell.body, "Boss · " + label, lambda: self._show_boss(boss))
        button.configure(fg=tone, activeforeground=tone, bg=shell.fill, font=self.ui_font(10, "bold"),
                         activebackground=self._card_surface(mix_color(control, tone, .22)), compound="left",
                         anchor="w", padx=px(8), pady=px(4), highlightthickness=0, bd=0, relief="flat",
                         overrelief="flat")
        _, glyph = HUD_ICON_ART.get("boss", ("", "boss"))
        image = disc_icon(button, self._icon_pixels(22), glyph=glyph, color=tone,
                          ground=mix_color(control, "#000000", .3), edge=mix_color(control, tone, .55))
        button.configure(image=image)
        button.hud_icon, button.hud_icon_key = image, None
        button.pack(fill="both", expand=True)
        button.guide_surface = shell
        # The route's fit wraps a long name beside the book's pill (_refit_route); the sign and the padding stay free.
        shell.link_button, shell.link_inset = button, self._icon_pixels(22) + 3 * px(8)
        shell.activate(button, focus_color=tone)
        shell.pack(anchor="w", pady=(px(4), 0))

    def _show_area_boss(self, bosses, check_id):
        ident = (check_id or "").removeprefix("boss:")
        boss = next((boss for boss in bosses if boss["id"] == ident), bosses[0])
        self._show_boss(boss)

    def _show_boss(self, boss, *, automatic=False):
        self.app.auto_campaign_boss = boss["id"] if automatic else ""
        if self.guide_section != "boss":
            self.boss_return_section = self.guide_section
            if self.boss_return_section == "lookup":
                self.lookup_draft.set("")
        self.companion.boss_id = boss["id"]
        if self.guide_section == "boss":
            self.refresh_guide()
        else:
            self.select_guide_section("boss")

    def _boss_back(self):
        if not self.companion.boss_view.back():
            self._close_boss()

    def _close_boss(self):
        section = self.boss_return_section
        if not self.section_available(section):
            section = "quest"
        elif section == "lookup":
            self.lookup_draft.set(self.lookup_query)
        self.select_guide_section(section)

    def show_boss_area(self, boss):
        if not self.section_available("lookup") or boss["act"] not in CAMPAIGN_ACTS:
            return
        self._show_lookup_area((boss["act"], zone_key(boss["zone"])))

    def _show_lookup_area(self, choice):
        if self.guide_section != "lookup":
            self.guide_section = "lookup"
            self.reset_lookup()
        if self.lookup_category == "campaign" and not self.lookup_campaign_result:
            # The way back leads to the same spot of the book or the bonuses.
            self.campaign_page_scroll = self._lookup_state(), self.route_canvas.yview()[0]
        self._remember_lookup()
        self.lookup_category = "campaign"
        self.lookup_choice = choice
        self.lookup_campaign_result = True
        self.lookup_entry = None
        self.lookup_query = ""
        self.lookup_draft.set("")
        self.refresh_guide()

    @property
    def map_index_mode(self):
        """In an endgame map or the hideout the book at the foot of the area page lists the Atlas maps, not the
        campaign areas (Fabi, 18.12.2026: the hideout switches to the map index by itself, too)."""
        status = server.get_location_status()
        if getattr(self.app, "in_endgame_map", False) or place_here(status):
            return True
        return (status.get("status") in ("detected", "last_log_entry")
                and hub_kind(status.get("zone", "")) == "hideout")

    @property
    def map_index_open(self):
        return self.guide_section == "lookup" and self.lookup_category == "campaign" and self.lookup_subcategory == MAP_INDEX

    def _open_campaign_book(self):
        if not self.campaign_book_enabled or self.guide_section != "quest":
            return
        self._open_area_book(MAP_INDEX if self.map_index_mode else "book")

    def open_map_index(self):
        """The map index also outside a map: the hideout's buttons open it (Fabi's L25, 18.12.2026)."""
        if self.guide_section == "quest":
            self._open_area_book(MAP_INDEX)

    def _open_area_book(self, page):
        self.search_origin = self._capture_search_origin()
        self.reset_lookup()
        self.lookup_category, self.lookup_subcategory = "campaign", page
        # The index opens on the group of the map the character is in, without an old filter.
        self.map_index_query, self.map_index_group = "", None
        self.book_runs_open = False  # the earlier runs in the book start folded
        self.route_canvas.yview_moveto(0)
        self.select_guide_section("lookup", preserve_lookup=True)

    def _sync_route_footer(self):
        footer = self.route_footer
        footer.configure(bg=self.hud_bg)
        visible = not (self.content_hidden or self.notes_open or self.showing_atlas)
        # The modern page has the book among its pills.
        show_book = (visible and self.campaign_book_enabled and self.guide_section == "quest"
                     and self.modern_page is None)
        show_links = visible and self.route.winfo_manager() and bool(self.route_links.winfo_children())
        px = self.layout.px
        button = self.campaign_book_button
        if show_book:
            maps = self.map_index_mode
            theme = self.theme
            english = self.display_language == "en"
            label = ("Map index" if english else "Map-Verzeichnis") if maps else (
                "Campaign book" if english else "Kampagnenbuch")
            # A round grey pill with its sign, the Waystone's picture for the map index, the book for the campaign,
            # as high as the hideout's buttons beside it (hideout_pill).
            ref, glyph = HUD_ICON_ART["atlas_waystone"] if maps else HUD_ICON_ART.get("book", ("", "book"))
            fill = theme.button_color
            art_pill(button, label, self.ui_font(10, "bold"), ref or (glyph, theme.text), fill,
                     mix_color(fill, theme.text, .12), padx=px(10), pady=px(6))
            button.configure(fg=theme.text, activeforeground=theme.text)
            button.hud_icon_key = None
            placement = {"before": self.route_links} if self.route_links.winfo_manager() else {}
            button.pack(side="right", anchor="n", pady=(px(4), 0), **placement)
        else:
            button.pack_forget()
        if show_links:
            self._place_route_links()
            if not getattr(footer, "links_watch", False):
                footer.bind("<Configure>", lambda _event: self.route_links.winfo_manager() and
                            self._place_route_links(), add="+")
                footer.links_watch = True
        else:
            self.route_links.pack_forget()
        if not (show_links or show_book):
            footer.pack_forget()
        else:
            # The second-monitor window is taller than its content: the footer follows the route there.
            side = "top" if self.desktop_mode else "bottom"
            if footer.winfo_manager():
                slaves = self.body.pack_slaves()
                if footer.pack_info()["side"] != side or (
                        self.desktop_mode and self.route in slaves and slaves.index(footer) < slaves.index(self.route)):
                    footer.pack_forget()
            if not footer.winfo_manager():
                if self.desktop_mode:
                    anchor = next((widget for widget in (self.route_scroll, self.route)
                                   if widget.winfo_manager() == "pack"), None)
                    footer.pack(side="top", fill="x", **({"after": anchor} if anchor else {}))
                else:
                    siblings = self.body.pack_slaves()
                    footer.pack(side="bottom", fill="x", **({"before": siblings[0]} if siblings else {}))
                self._refit_route()

    def _route_links_crowded(self):
        """The links do not fit beside the book's pill: the hideout's buttons (Fabi, 18.12.2026: a squeezed
        "Build-Guide öffnen" lost its round ends), a map's web links, or the boss guide's button and heading, where a
        word stood there letter by letter or the text as a narrow column of five lines (26.12.2026)."""
        book = self.campaign_book_button
        children = self.route_links.winfo_children()
        if not children or not book.winfo_manager():
            return False
        px = self.layout.px
        width = self.route_footer.winfo_width()
        if width <= 1:
            width = self.route_canvas.winfo_width()
        needed = sum(button.winfo_reqwidth() + px(6) for row in children if getattr(row, "hideout_actions", False)
                     for button in row.winfo_children())
        for child in children:
            if getattr(child, "map_web_links", False):
                needed = max(needed, child.winfo_reqwidth() - px(2))  # beside the index as long as nothing is cut
            elif (button := getattr(child, "link_button", child)).winfo_class() in {"Label", "Button"}:
                words = str(button.cget("text")).split()
                font, inset = as_font(button, button.cget("font")), getattr(child, "link_inset", 0) + px(16)
                needed = max(needed, inset + max(map(font.measure, words), default=0))
                room = width - book.winfo_reqwidth() - inset
                if len(tk_lines(font, " ".join(words), room)) > LINK_LINES:
                    return True
        return needed + book.winfo_reqwidth() + px(2) > width

    def _place_route_links(self):
        """Beside the book's pill, or in a row of their own above it when they do not fit there."""
        links, book = self.route_links, self.campaign_book_button
        stacked = self._route_links_crowded()
        side = "top" if stacked else "left"
        if links.winfo_manager() == "pack" and links.pack_info()["side"] == side:
            # The footer's sync packs the book's pill before the links again: on their own row the links must come
            # first, else they only get the room left beside the pill (Fabi, 18.12.2026: still squeezed).
            slaves = self.route_footer.pack_slaves()
            if not stacked or book not in slaves or slaves.index(links) < slaves.index(book):
                return
        placement = {}
        if book.winfo_manager():
            placement = {"before": book} if stacked else {"after": book}
        links.pack(side=side, fill="x", expand=not stacked, **placement)

    def _campaign_book_height(self):
        if not self.campaign_book_button.winfo_manager() or self.content_hidden:
            return 0
        return self.campaign_book_button.winfo_reqheight() + self.layout.px(4)

    def _render_campaign_book(self, parent, state, index, language):
        if not index:
            self.pack_message(parent, "Campaign book" if language == "en" else "Kampagnenbuch", tone="gold")
            self.pack_message(parent, "No campaign areas available." if language == "en" else "Keine Kampagnengebiete verfügbar.")
            return
        from poe2_campaign_book import render_book

        render_book(self, parent, state, index)

    def _render_area_head(self, parent, state, zone, name):
        """The area's picture with its name above the page the book or the search opened (Fabi, 23.12.2026)."""
        from poe2_campaign_book import render_area_head

        return render_area_head(self, parent, state, zone, name, (self.lookup_choice or ("",))[0])

    def _map_index_rows(self, language):
        """(group, id, title, regions, search words) of every Atlas map and map content of the lexicon, by title. An
        island shows its rumour instead of a region, the only thing the Atlas tells of it; a content what it does."""
        kinds = {kind for kind, *_ in MAP_INDEX_GROUPS}
        rows = []
        for entry in self.app.website_lexicon().values():
            kind = MAP_INDEX_FAMILIES.get(entry.get("family")) or entry.get("kind")
            if entry.get("section") not in ("maps", "map-content") or kind not in kinds:
                continue
            titles = entry.get("title") or {}
            title = titles.get(language) or titles.get("en") or entry["id"]
            facts = {str((fact.get("label") or {}).get("en", "")).casefold(): fact.get("value") or {}
                     for fact in entry.get("facts") or ()}
            rumour = facts.get("rumour") or {}
            regions = (rumour or next((value for label, value in facts.items() if "region" in label), {})
                       or (entry.get("summary") if kind == "content" else {}) or {})
            if kind == "place":  # no region: what kind of place it is
                regions = dict(zip(("de", "hybrid", "en"), entry["topicLabel"]))
            names = " ".join(str(name) for name in (*titles.values(), *(entry.get("aliases") or ()), *regions.values(),
                                                 *rumour.values())
                             if name)
            place = regions.get(language) or regions.get("en") or ""
            if place and rumour:
                place = f"“{place}”" if language == "en" else f"„{place}“"
            rows.append((kind, entry["id"], title, place, search_text(names)))
        return sorted(rows, key=lambda row: search_text(row[2]))

    def _open_map_index_entry(self, ident):
        entry = self.app.term_tips.build_lexicon_entry(("term", ident))
        if entry is not None:
            self._open_map_link(entry)

    def _render_map_index(self, parent, language):
        """Every Atlas map, like the campaign book lists the areas: a group to choose, a field that filters all
        groups by name or region, and a row per map that opens its map card. The map the character is in says so."""
        english = language == "en"
        px, theme = self.layout.px, self.theme
        self.section_heading_band(parent, "Map index" if english else "Map-Verzeichnis", "atlas_waystone")
        rows = self._map_index_rows(language)
        if not rows:
            self.pack_message(parent, "No Atlas maps available." if english else "Keine Atlas-Maps verfügbar.")
            return
        here = None
        if self.map_index_mode:
            location = server.get_location_status()
            here = atlas_map_entry(self.app.website_lexicon(), location.get("zone"), location.get("area_id") or "",
                                   location.get("area_level"))
        groups = [group for group in MAP_INDEX_GROUPS if any(row[0] == group[0] for row in rows)]
        kinds = [kind for kind, *_ in groups]
        if getattr(self, "map_index_group", None) not in kinds:
            self.map_index_group = next((row[0] for row in rows if row[1] == here), kinds[0])

        query = tk.StringVar(parent, getattr(self, "map_index_query", ""))
        field_surface = self.search_surface(parent)
        field_surface.pack(fill="x", pady=(0, px(6)))
        field = GuideSearchEntry(field_surface.body, width=1, textvariable=query)
        self._style_search_entry(field)
        field.configure(bg=field_surface.fill, font=self.ui_font(self.search_points), highlightthickness=0, bd=0)
        sign = tk.Label(field_surface.body, bg=field_surface.fill, bd=0, padx=0, pady=0, cursor="xterm")
        self._set_hud_icon(sign, "lookup", self._icon_pixels(15), theme.text)
        sign.bind("<Button-1>", lambda _: field.focus_force())
        sign.pack(side="left", padx=(field_surface.lead, px(8)))
        field.pack(side="left", fill="x", expand=True, padx=(0, px(10)), ipady=field_surface.line)
        hint = tk.Label(field, text="Find a map or region" if english else "Map oder Region suchen", anchor="w",
                        cursor="xterm", bd=0, padx=0, bg=field.cget("bg"),
                        fg=mix_color(theme.field_color, theme.text, .72), font=field.cget("font"))
        hint.bind("<Button-1>", lambda _: field.focus_force())

        def sync_hint(_event=None):
            if query.get() or field.focus_get() is field:
                hint.place_forget()
            else:
                hint.place(x=0, rely=.5, anchor="w")

        field.bind("<FocusIn>", sync_hint, add="+")
        field.bind("<FocusOut>", sync_hint, add="+")
        sync_hint()
        labels = tuple(f"{display_label(label, language)} ({sum(row[0] == kind for row in rows)})"
                       for kind, label, _ in groups)
        results = tk.Frame(parent, bg=parent.cget("bg"))

        # The groups as round chips, the chosen one blue, instead of a list to open (Fabi, 22.12.2026).
        picker = FlowRow(parent, bg=parent.cget("bg"), gap=px(5))
        picker.pack(fill="x", pady=(0, px(6)))

        def choose(kind):
            self.map_index_group = kind
            mark()
            show()

        def mark():
            for kind, pill in parent.map_index_groups.items():
                pill.set(selected=kind == self.map_index_group)

        parent.map_index_groups = {kind: RoundPill(self, picker, text, lambda kind=kind: choose(kind), toggle=True, points=10)
                                   for kind, text in zip(kinds, labels)}
        mark()
        results.pack(fill="x")
        names = {kind: display_label(label, language) for kind, label, _ in groups}
        # The rows stand one below the other: the click areas and card shades look only at those in view.
        results.stacked_rows = True
        # Enough rows to fill the tallest HUD come at once (a card is at least its icon and a little room high).
        tallest = max(self.window.winfo_height(), self.layout.height, self.height_limit())
        first = -(-tallest // (self._icon_pixels(26) + px(20))) + 2
        pending = {"cards": [], "job": None, "photos": False}

        def stop():
            if pending["job"] is not None:
                self.window.after_cancel(pending["job"])
                pending["job"] = None

        def add(count):
            cards, pending["cards"] = pending["cards"][:count], pending["cards"][count:]
            size = self._icon_pixels(26)
            for ident, title, badge, subtitle in cards:
                # A map shows its own screenshot; the same Waystone on every line said nothing (Fabi, 22.12.2026).
                shot = map_screenshot(ident) if pending["photos"] else None
                if pending["photos"] and ident.startswith("place."):
                    from poe2_place_page import place_pictures  # its cards reach the overlay's base
                    shot = next(iter(place_pictures(self.app.website_lexicon()[ident])), None)
                image = photo_disc(results, shot, size) if shot else None
                if image is None and ident.startswith("content."):  # what the Atlas puts on a map has the game's own icon
                    image = disc_icon(results, size, art=self.app.website_lexicon()[ident].get("imageLocal"),
                                      ground=mix_color(theme.control, "#000000", .3), fill_share=.84)
                self.lookup_row(results, title, lambda ident=ident: self._open_map_index_entry(ident), "", theme.text,
                                badge=badge, subtitle=subtitle, image=image)

        def more():
            pending["job"] = None
            if not results.winfo_exists():
                return
            if self.staged_rows is not None or self.shown_rows is not parent:
                # The page still arranges itself out of sight: rows added there would only hold it back.
                pending["job"] = self.window.after(ROUTE_STAGE_POLL_MS, more)
                return
            add(MAP_INDEX_BATCH)
            if pending["cards"]:
                pending["job"] = self.window.after(1, more)

        results.bind("<Destroy>", lambda event: stop() if event.widget is results else None, add="+")

        def show():
            stop()
            for child in results.winfo_children():
                child.destroy()
            wanted = search_text(query.get())
            found = ([row for row in rows if all(word in row[4] for word in wanted.split())] if wanted
                     else [row for row in rows if row[0] == self.map_index_group])
            # The map the character is in stands first.
            found.sort(key=lambda row: row[1] != here)
            if not found:
                self.pack_message(results, "No map matches." if english else "Keine Map passt dazu.", tone="muted")
            # A search lists every group: the row then names its group where no region does.
            pending["cards"] = [(ident, title,
                                 ("You are here" if english else "Du bist hier") if ident == here else "",
                                 region or (names[kind] if wanted else ""))
                                for kind, ident, title, region, _ in found]
            # A place that is no map always has a picture: its own or the game's loading screen of its kind.
            pending["photos"] = mostly_pictured(row[1].startswith("place.") or map_screenshot(row[1]) for row in found)
            # A page shown further down (a kept or stored position) needs its rows down there at once.
            add(len(found) if self.restore_route_scroll or self.route_canvas.yview()[0] > 0 else first)
            if pending["cards"]:
                pending["job"] = self.window.after(1, more)
            results.map_index_rows = tuple(row[1] for row in found)

        def changed(*_):
            self.map_index_query = query.get()
            sync_hint()
            show()

        watch(field, query, changed)
        parent.map_index_field, parent.map_index_results = field, results
        show()

    def _render_campaign_bonuses(self, parent, state, index):
        """Every permanent bonus of the campaign on one page, by act, with what the run has collected so far."""
        from poe2_campaign_book import render_bonuses

        render_bonuses(self, parent, state, index)

    def _sync_objective_bar(self):
        show = self.showing_objective_bar
        layout = self.layout
        switching_mode = self.vertical_hud != layout.top_bar
        switching_edge = layout.top_bar_edge != self.app.top_bar_edge
        redraw = switching_mode or (self.vertical_hud and switching_edge) or (
            self.vertical_hud and bool(self.objective_bar.winfo_manager()) != (show and not self.content_hidden))
        redraw |= bool(self.vertical_reader_close.winfo_manager()) != self.showing_vertical_reader_close
        if not self.showing_vertical_reader_close:
            # A page expanded with the header button opens compact again next time.
            self.reader_expanded = self.app.vertical_page_height == "expanded"
        if switching_edge:
            layout.set_top_bar_edge(self.app.top_bar_edge)
        if layout.has_geometry and switching_mode:
            layout.set_top_bar(self.vertical_hud, layout.px(VERTICAL_HUD_MIN_HEIGHT))
            self._sync_shell_anchor()
            if not self.vertical_hud and self.content_hidden:
                self.expanded_height = layout.expanded_height
            self._layout_controls()
        if switching_mode or switching_edge:
            self._place_hud_rows()
        if show:
            self._hide_atlas_controls()
            self.endgame.pack_forget()
            if not self.notes_open and self.objective_details:
                if not self.route.winfo_manager():
                    self.route.pack(fill="x")
            elif self.route.winfo_manager():
                for widget in (self.route, self.route_scroll):
                    widget.pack_forget()
                self.last_content = None
            if self.telemetry.winfo_manager():
                self.telemetry.grid_remove()
        elif not self.route.winfo_manager() and not self.endgame.winfo_manager() and not self.notes_open:
            self.objective_bar.place_forget()
            self.route.pack(fill="x")
            self.last_content = None
        if not show:
            self.objective_bar.place_forget()
            self.objective_actions.place_forget()
        self._sync_route_footer()
        if redraw and self.header.winfo_ismapped():
            self._draw_header()

    def _toggle_objective_details(self):
        if self._act_one_focus_topic() and self.live_tracker_section:
            self._toggle_tracker_section(self.live_tracker_section)
            return
        self.objective_details = False
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _show_objective_topic(self, heading):
        if self.notes_open:
            self.close_notes(restore_collapse=False)
        if heading == "Boss-Guide":
            zone = self.app.state.get("progress", {}).get("currentAct", "")
            if bosses := self.companion.bosses_here(zone):
                self._show_area_boss(bosses, self.objective_check)
            return
        if self._act_one_focus_topic() and heading in self.objective_topics:
            self._toggle_tracker_section(heading)
            return
        detail = heading if heading in self.objective_topics else True
        self.objective_details = False if self.objective_details == detail else detail
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _confirm_objective(self):
        if not self.objective_check:
            return
        if self.focus_mode or self.objective_town_view:
            self._confirm_live_tracker_step(self.objective_check)
        elif self.app.check_item(self.objective_check, True, live_tracker=True):
            self.refresh_guide()

    def _undo_objective(self):
        if self.objective_previous_check:
            self._restore_live_tracker_step(self.objective_previous_check)

    def _act_one_focus_topic(self):
        return (self.focus_mode and self.live_tracker_context
                and act_one_focus_area(self.live_tracker_context[0]))

    def _choose_focus_alternate(self, token):
        if token:
            self.live_tracker_alternate = token
            self.refresh_guide()

    def _objective_step(self, state, zone, view):
        if view:
            return view.current, view.check_id
        language = self.display_language
        checks = self.app.checklist["checked"]
        matches = area_clues(state, zone)
        diagram_id = campaign_layout_id(CATALOG, zone, matches)
        diagram = CATALOG.get("areaLayouts", {}).get(diagram_id, {})
        if diagram.get("sections"):
            for section, _, lines in campaign_section_rows(diagram, "veteran"):
                if section["heading"] in {"Layout", "Quest", "Questbelohnungen", "Permanenter Bonus"}:
                    for line in lines:
                        task = line.get("checkId")
                        if line.get(language) and task and not checks.get(task):
                            return line[language], task
        else:
            bosses = self.companion.bosses_here(zone)
            text = next_objective(state.get("progress", {}), matches, bosses, checks)
            clue = next((item for item in matches if item.get("cue") == text), None)
            if clue:
                localized = CATALOG.get("routes", {}).get(clue["id"], {}).get(language, {}).get("cue", text)
                return guide_edit("routeEdits", clue["id"], "cue").get(language, localized), None
            if text:
                return ui_text(text, language), None
        if not zone:
            return ui_text("Starte PoE2 und betrete ein Gebiet.", language), None
        return ("Open the area guide." if language == "en" else "Öffne die Route für den Gebietsführer."), None

    def _render_objective_bar(self, state, zone, view, *, town_view=False):
        text, self.objective_check = self._objective_step(state, zone, view)
        self.objective_town_view = town_view
        self.objective_previous_check = self._focus_undo_id(view) if self.focus_mode or town_view else None
        english = self.display_language == "en"
        px = self.layout.px
        surface = self.card_surface
        self.objective_bar.configure(bg=surface, padx=px(OBJECTIVE_INSET), pady=px(2))
        self.objective_text.configure(text=text, bg=surface, fg=self.theme.text)
        self._update_objective_level(state, surface)
        matches = area_clues(state, zone)
        xp_tip = campaign_focus_xp_tip(CATALOG, zone, matches, view.check_id, self.display_language) if view else ""
        if xp_tip:
            self.objective_xp_tip.configure(text=xp_tip, bg=surface, fg=self.section_color(MUTED),
                                             font=self.ui_font(10))
            self.objective_xp_tip.grid(row=2, column=0, sticky="ew")
        else:
            self.objective_xp_tip.grid_remove()
        detail = self.objective_focus_detail
        self.objective_alternate_token = view.alternate if view and self.focus_mode else None
        self.objective_catch_up = self._catch_up(view, zone) if self.focus_mode else None
        if view and act_one_focus_area(zone) and (view.following or view.note):
            key = (view.following, view.note, view.note_kind, self.display_language, surface, self.app.font_style, self.theme,
                   self.layout.dpi, self.layout.scale, self.layout.text_size, self.color_intensity,
                   self.app.tooltips_enabled)
            if key != self.objective_focus_detail_key:
                for child in detail.winfo_children():
                    child.destroy()
                detail.configure(bg=surface)
                detail.guide_card_color = surface
                self._pack_focus_detail(detail, view, self.route_term_colors(()))
                self.objective_focus_detail_key = key
            detail.grid(row=3, column=0, columnspan=2, sticky="ew")
        else:
            detail.grid_remove()
        bosses = self.companion.bosses_here(zone)
        goal = next_objective(state.get("progress", {}), matches, bosses, self.app.checklist["checked"])
        key = (zone, matches, bosses, bool(goal), self.display_language, self.guide_mode)
        if key != self.objective_topics_key:
            self.objective_topics = self._render_tracker_sections(matches, bosses, goal, zone, heading="")
            if bosses:
                self.objective_topics["Boss-Guide"] = "danger"
            self.objective_topics_key = key
        if isinstance(self.objective_details, str) and self.objective_details not in self.objective_topics:
            if self._act_one_focus_topic():
                self.live_tracker_section = ""
            self.objective_details = False
            self._sync_objective_bar()
        self._style_objective_actions(english)
        self._draw_header()
        self._fit_objective_bar()
        self._schedule_targets()

    def _style_objective_actions(self, english):
        px, theme = self.layout.px, self.theme
        actions = []
        if self.objective_check:
            actions.append((self.objective_done, "Done" if english else "Erledigt", "checkbox", theme.text))
        if self.objective_previous_check:
            actions.append((self.objective_undo, "Undo step" if english else "Schritt zurück", "refresh", theme.text))
        if self.objective_catch_up is not None:
            actions.append((self.objective_ahead, "Already done?" if english else "Quest schon erledigt?", "checkbox",
                            theme.text))
        if self.objective_alternate_token:
            actions.append((self.objective_alternate, "Other task" if english else "Andere Aufgabe", "refresh", theme.text))
        topics = {"Layout": "info", **self.objective_topics}
        for heading, tone in topics.items():
            if heading in self.objective_topic_buttons:
                de, en, icon = TRACKER_TOPICS[heading]
                actions.append((self.objective_topic_buttons[heading], en if english else de, icon,
                                self.guide_section_accent(tone)))
        width = self.objective_actions.winfo_width()
        points = 10 if width >= px(420) else min(10, round(1100 / self.layout.text_scale))
        font = self.ui_font(points, "bold")
        icon_size = min(self._icon_pixels(15), px(18))
        # Round grey pills (Fabi, 22.12.2026): room beside the words for the whole round end, no frame, the section's
        # colour only in its sign, the open one in the theme's blue.
        pady = px(2)
        height = max(font.metrics("linespace"), icon_size) + 2 * pady
        gap = px(4)
        # The pictures of the round ends cover what stands below them: in large writing the last letter was cut.
        ends = height // 2

        def tiles(inner):
            return [font.measure(label) + icon_size + inner + 2 * max(inner, ends) + gap for _, label, _, _ in actions]

        # Sign and words rather stand closer than in another line.
        for columns, padding in ((columns, inner) for columns in range(len(actions), 0, -1)
                                 for inner in range(px(9), px(3) - 1, -1)):
            tile_widths = tiles(padding)
            column_widths = [max(tile_widths[column::columns]) for column in range(columns)]
            if sum(column_widths) <= width:
                break
        active = {button for button, *_ in actions}
        for button in self.objective_actions.winfo_children():
            if button not in active:
                button.grid_remove()
        for column in range(len(self.objective_actions.winfo_children())):
            self.objective_actions.columnconfigure(column, weight=int(column < columns),
                                                   minsize=column_widths[column] if column < columns else 0)
        for index, (button, label, icon, ink) in enumerate(actions):
            selected = (button is self.objective_route and self.objective_details is True
                        or button is self.objective_topic_buttons.get(self.objective_details))
            tint = theme.active if selected else theme.button_color
            lit = mix_color(tint, theme.text, .12)
            button.guide_backdrop_color = tint
            button.configure(text=label, font=font, compound="left", anchor="center", padx=padding, pady=pady,
                             fg=theme.text, activeforeground=theme.text, bg=tint, activebackground=lit, bd=0,
                             highlightthickness=0, relief="flat", overrelief="flat")
            self._set_hud_icon(button, icon, icon_size, ink)
            round_corners(button, height // 2, tint, button.master.cget("bg"), lit=lit)
            row, column = divmod(index, columns)
            button.grid(row=row, column=column, sticky="ew", padx=(0, gap if column + 1 < columns else 0),
                        pady=(gap if row else 0, 0))

    def _fit_objective_bar(self, event=None):
        if self.objective_fit_job is None and self.layout.top_bar and not self.app.closed:
            self.objective_fit_job = self.window.after_idle(self._apply_objective_fit)

    def _apply_objective_fit(self):
        self.objective_fit_job = None
        if not self.layout.top_bar or not self.header.winfo_viewable():
            return
        if self.header.winfo_width() != self.shell.winfo_width():
            self.header.grid_configure(sticky="ew")
        px = self.layout.px
        if self.content_hidden or not self.showing_objective_bar:
            row_height = self._objective_header_rail_height() + px(2)
            self._size_objective_header(row_height)
            return
        self._style_objective_actions(self.display_language == "en")
        self._update_objective_level(self.app.state, self.card_surface)
        points = 12 if self.objective_bar.winfo_width() >= px(420) else min(11, round(1180 / self.layout.text_scale))
        font = self.ui_font(points, "bold")
        if self.objective_text.cget("font") != str(font):
            self.objective_text.configure(font=font)
        wrap = max(1, self.objective_bar.winfo_width() - 2 * px(OBJECTIVE_INSET))
        if self.objective_text.winfo_pixels(self.objective_text.cget("wraplength")) != wrap:
            self.objective_text.configure(wraplength=wrap)
            self.objective_xp_tip.configure(wraplength=wrap)
        self._size_objective_header(self.objective_bar.winfo_reqheight())

    def _size_objective_header(self, row_height):
        px = self.layout.px
        actions_height = self.objective_actions.winfo_reqheight() if self.showing_objective_bar and not self.content_hidden else 0
        layout = self.layout
        padding = 2 * px(VERTICAL_SHELL_PADDING)
        search_height = self.lookup_bar.winfo_reqheight() + px(3) if self.lookup_bar.winfo_manager() == "grid" else 0
        book_height = self._campaign_book_height()
        lower_metrics = (self.telemetry.winfo_reqheight()
                         if self.vertical_hud_at_bottom and self.telemetry.winfo_manager() else 0)
        changed_minimum = False
        if not self.content_hidden:
            rail_height = self._objective_header_rail_height()
            if self.navigation.winfo_manager() == "place":
                rail_height = max(rail_height, self.navigation.winfo_reqheight())
            natural_height = max(rail_height, row_height + actions_height) + padding + search_height + book_height
            changed_minimum = natural_height != layout.top_bar_content_height
            layout.top_bar_content_height = natural_height
            row_height = max(row_height, layout.top_bar_height - actions_height - padding - search_height - book_height)
        header_height = row_height + actions_height
        self.header_menu.place_configure(height=header_height)
        has_visibility = self.quick_visibility.winfo_manager() == "place"
        top_height = header_height // 2 if has_visibility else header_height
        self.quick_settings.place_configure(height=top_height)
        if has_visibility:
            self.quick_visibility.place_configure(y=top_height, height=header_height - top_height)
        if self.speedrun_clock.winfo_manager() == "place":
            clock_height = self.speedrun_clock.winfo_reqheight()
            clock_gap = px(2)
            title_height = self.area_title.winfo_reqheight()
            title_center = (header_height - clock_height - clock_gap) // 2
            self.area_title.place_configure(y=title_center)
            self.speedrun_clock.place_configure(y=title_center + (title_height + 1) // 2 + clock_gap)
        else:
            self.area_title.place_configure(y=header_height // 2)
        if not self.content_hidden and self.showing_objective_bar:
            self.objective_bar.place_configure(y=actions_height if self.vertical_hud_at_bottom else 0, height=row_height)
            self.objective_actions.place_configure(y=0 if self.vertical_hud_at_bottom else row_height)
        if self.navigation.winfo_manager() == "place":
            self.navigation.place_configure(y=0, height=header_height)
        if int(self.header.cget("height")) != header_height:
            self.header.configure(height=header_height)
        height = header_height + padding + search_height + lower_metrics + book_height
        # The tip of the website takes a row of its own as well: with it the campaign book's button had 6 pixels left.
        for line in (self.feedback, self.guide_update_bar):
            if line.winfo_manager():
                height += line.winfo_reqheight() + 3
        if self.notes_open and not self.content_hidden:
            # The notes grow with their text up to the room the top bar leaves, then they scroll.
            room = min(layout.top_bar_available_height(), self.height_limit()) - height
            height += max(px(170), min(self._notes_height(), room))
        elif not self.content_hidden and (self.objective_details or not self.showing_objective_bar):
            height = max(layout.height, min(layout.top_bar_available_height(), height + self._objective_detail_space()))
            self._refit_route()
        if self.content_hidden:
            self.layout.collapsed_height = height
        if height != self.layout.height:
            self.layout.place(self.layout.x, self.layout.y, self.layout.width, height)
        if changed_minimum and self.app.settings_open() and hasattr(self.app.settings, "sync_hud_dimensions"):
            self.app.settings.sync_hud_dimensions()

    def _objective_detail_space(self):
        return self.route_scroll.winfo_reqheight() + self.layout.px(34)

    def _objective_header_rail_height(self):
        visibility_height = self.quick_visibility.winfo_reqheight() if self.quick_visibility.winfo_manager() else 0
        settings_height = self.quick_settings.winfo_reqheight()
        rail_height = 2 * max(settings_height, visibility_height) if visibility_height else settings_height
        title_height = self.area_title.winfo_reqheight()
        if self.speedrun_clock.winfo_manager() == "place":
            title_height += self.speedrun_clock.winfo_reqheight() + self.layout.px(2)
        bar = self.header_bar
        bar_height = bar.winfo_reqheight() + self.layout.px(4) if bar is not None and bar.winfo_manager() == "place" else 0
        return max(rail_height, title_height, bar_height)

    def _toggle_tracker_section(self, heading):
        closed = self.live_tracker_section == heading
        if heading == "Tipps" and self.live_tracker_context:
            town_id = self._town_tip_id(self.live_tracker_context[0])
            if town_id is not None:
                self._remember_town_tips(town_id, closed)
        self.live_tracker_section = "" if closed else heading
        self.live_tracker_compact_override = None
        self.refresh_guide()

    def _tracker_detail_action(self, compact):
        return detail_action(compact, self.display_language, lambda: self._toggle_tracker_detail(compact))

    def _toggle_tracker_detail(self, compact):
        self.live_tracker_compact_override = not compact
        self.update(self.app.state)

    def _render_tracker_sections(self, matches, bosses, goal, zone, *, heading=None, view=None):
        heading = self.live_tracker_section if heading is None else heading
        compact_text, detailed_text = {}, {}
        compact_sections, detailed_sections = {}, {}
        for mode, sections, copy in (("veteran", compact_sections, compact_text),
                                     ("basis", detailed_sections, detailed_text)):
            self._route_rows(matches, bosses, goal, zone, tracker_sections=sections, mode=mode, tracker_copy=copy)
            self.render_town_tips()
        self.tracker_texts = detailed_text | compact_text
        sections = compact_sections | {key: tone for key, tone in detailed_sections.items()
                                       if key not in compact_sections}
        if heading in sections:
            default_compact = self.default_focus_compact if self.focus_mode else self.guide_mode == "veteran"
            if self.live_tracker_compact_override is not None:
                default_compact = self.live_tracker_compact_override
            compact, can_switch = detail_variant(compact_text.get(heading), detailed_text.get(heading),
                                                 default_compact=default_compact, overrides={}, key=heading)
            action = self._tracker_detail_action(compact) if can_switch else None
            self._route_rows(matches, bosses, goal, zone, tracker_sections={}, tracker_heading=heading,
                             mode="veteran" if compact else "basis", tracker_action=action, tracker_view=view)
            self.render_town_tips()
            self.finish_sections()
        return sections

    def _clear_live_tracker_feedback(self):
        if self.live_tracker_feedback_job is not None:
            self.window.after_cancel(self.live_tracker_feedback_job)
            self.live_tracker_feedback_job = None
        if self.live_tracker_feedback_check is not None:
            self.live_tracker_feedback_check = None
            self.live_tracker_feedback.set("")

    def _confirm_live_tracker_step(self, check_id):
        if not self.app.check_item(check_id, True, live_tracker=True):
            return

        def expire():
            self.live_tracker_feedback_job = None
            self._clear_live_tracker_feedback()
            if self.modern_page is not None:
                self.modern_page.show_pills()

        self._clear_live_tracker_feedback()
        self.focus_confirmations.append(check_id)
        if self.focus_confirmation_context and act_one_focus_area(self.focus_confirmation_context[0]):
            history = self.focus_run_history.setdefault(self.focus_confirmation_context[1:], {})
            history.pop(check_id, None)
            history[check_id] = self.app.state.get("progress", {}).get("currentAct", "")
        self.live_tracker_feedback_check = check_id
        self.refresh_guide()
        if self.live_tracker_feedback_check is not None:
            self.live_tracker_feedback_job = self.window.after(LIVE_TRACKER_FEEDBACK_MS, expire)

    def _catch_up(self, view, zone=None):
        """The forgotten ticks between the shown step and the next one of this area (poe2_campaign_catchup)."""
        zone = zone or self.live_tracker_context and self.live_tracker_context[0]
        if not view or not zone or self.welcome_sample:
            return None
        from poe2_campaign_catchup import catch_up

        location = server.get_location_status()
        visited = location.get("recent_zones", ()) if focus_zone_key(location.get("zone")) == focus_zone_key(zone) else ()
        return catch_up(zone, self.app.checklist["checked"], self.display_language, visited)

    def _apply_catch_up(self, found):
        """Ticks them all; the way back to the last task opens them together again."""
        checks = [check for check in found.checks if self.app.check_item(check, True, live_tracker=True)]
        if not checks:
            return
        self._clear_live_tracker_feedback()
        self.focus_confirmations.append(checks[-1])
        self.focus_jumps[checks[-1]] = tuple(checks[:-1])
        self.live_tracker_alternate = None
        self.refresh_guide()
        count = len(checks)
        self.flash(f"{count} earlier {'task' if count == 1 else 'tasks'} ticked" if self.display_language == "en" else
                   f"{count} frühere {'Aufgabe' if count == 1 else 'Aufgaben'} abgehakt")

    def _restore_live_tracker_step(self, check_id):
        for earlier in self.focus_jumps.pop(check_id, ()):
            self.app.check_item(earlier, False, live_tracker=True)
        context = self.focus_confirmation_context
        previous_area = self.focus_run_history.get(context[1:], {}).get(check_id) if context else None
        different_area = previous_area and focus_zone_key(previous_area) != context[0]
        if self.app.check_item(check_id, False, live_tracker=True):
            if context and context[0] == "hunting grounds" and not different_area:
                self.live_tracker_alternate = check_id
            self._clear_live_tracker_feedback()
            self.refresh_guide()
            if different_area:
                area = area_label(previous_area, self.display_language)
                self.flash(f"Task reopened · {area}" if self.display_language == "en"
                           else f"Aufgabe wieder offen · {area}")

    def _focus_undo_id(self, view):
        if self.focus_confirmations:
            return self.focus_confirmations[-1]
        context = self.focus_confirmation_context
        if view and context and act_one_focus_area(context[0]):
            if history := self.focus_run_history.get(context[1:]):
                return next(reversed(history))
        return view.previous_check_id if view else None
