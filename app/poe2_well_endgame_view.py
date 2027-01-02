"""The endgame page at the Well of Souls (see poe2_well_endgame), a mixin of the GuideWindow.

Built as Fabi chose it on L124/L130 (19.12.2026): one page for the hub and the Atlas Well alike, a head tile like a
map's with the area's screenshot faint behind it and the Atlas quest as a link, the Well helper as a tip that the
crossed-out eye hides for good, the market with its stand in the title line, every price bold in the text colour
with the picture of its currency behind it, Vessel of Kulemak as a closed bar at the foot.
"""
from __future__ import annotations

import tkinter as tk

from poe2_area_backdrop import backdrop
from poe2_overlay_base import MUTED, zone_key
from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon
from poe2_well_endgame import (BONE_KINDS, BONES, HEART_ART, OMENS, WELL, divine_rates, heart_prices, market_values,
                               price_parts, say, stand, well_in_endgame)

ABYSS = "Abyss"
KULEMAK = ("term", "boss.vessel-of-kulemak")
QUEST = "atlas-abyss"
TIP = "well.helper"
# Prices a size larger than the running text (Fabi, 19.12.2026: the Heart's "1" and "4" everywhere); the currency's
# picture about as high as the type, a little smaller in the narrow bone tiles.
POINTS, ICON, ICON_TIGHT = 11, 22, 20


class WellEndgameMixin:
    """The endgame page of the Well of Souls and the tips one can hide."""

    well_campaign_pick = None

    # Tips one can hide for good (Fabi, 19.12.2026: "vielleicht sogar doch für überall") ------------------------

    def tip_hidden(self, tip):
        hidden = self.app.prefs.get("hidden_tips")
        return isinstance(hidden, list) and tip in hidden

    def hide_tip(self, tip):
        hidden = self.app.prefs.get("hidden_tips")
        hidden = [item for item in hidden if isinstance(item, str)] if isinstance(hidden, list) else []
        if tip not in hidden:
            self.app.save_preferences(hidden_tips=[*hidden, tip])
        self.refresh_guide()

    def tip_eye(self, card, tip):
        """The crossed-out eye at the right of a tip card's heading: a click hides the tip for good; the options
        bring every hidden tip back. Its hint shows like the HUD buttons' (hud_hover_actions)."""
        head = card.sheet_heading.master
        eye = tk.Label(head, bg=head.cget("bg"), bd=0, cursor="hand2")
        self._set_hud_icon(eye, "eye_off", self._icon_pixels(16), MUTED)
        badge = getattr(card, "sheet_badge", None)
        eye.pack(side="right", padx=(self.layout.px(8), 0), **({"before": badge} if badge is not None else {}))
        # invoke() makes it a click target of the HUD in the game (ClickTargets): a bare label lets the click
        # through to the game (Fabi, 19.12.2026: "kann das Ausblenden-Icon nicht drücken").
        eye.invoke = lambda: self.hide_tip(tip)
        eye.bind("<ButtonRelease-1>", lambda _event: eye.invoke())
        self.page_hints = [hint for hint in getattr(self, "page_hints", ()) if hint[0].winfo_exists()]
        self.page_hints.append((eye, say("hide_tip", self.app.language)))
        card.hide_tip = eye
        return eye

    # Whether the page shows -----------------------------------------------------------------------------------

    def _well_visit(self, status):
        return zone_key(status.get("zone") or ""), status.get("last_log_time") or ""

    def well_endgame_here(self, zone):
        """Whether the area page shows the Well's endgame page: the character stands at the Well in the endgame and
        has not asked for the campaign page on this visit."""
        import server

        if self.guide_section != "quest" or self.campaign_book_open or zone_key(zone) != WELL:
            return False
        status = server.get_location_status()
        if status.get("status") not in ("detected", "last_log_entry") or zone_key(status.get("zone") or "") != WELL:
            return False
        if self.well_campaign_pick is not None and self.well_campaign_pick == self._well_visit(status):
            return False
        progress = self.app.state.get("progress", {}) if isinstance(self.app.state, dict) else {}
        try:
            last_level = int(progress.get("level") or 0)
        except (TypeError, ValueError):
            last_level = 0
        return well_in_endgame(status, last_level, bool(getattr(self, "endgame_mode", False)))

    def _well_market(self):
        """(snapshot, status) of the Abyss market: status loading, offline or ready."""
        from poe2_market import market_active_league, own_market_league

        market = self.app.market
        leagues = market.get_leagues(online=True)
        active = market_active_league(leagues)
        own = own_market_league(self.app.prefs.get("item_trade_league"), leagues)
        state = market.get(ABYSS, online=True, league=own or (active.id if active else ""), current=not own)
        loading = state.status == "loading" or (state.snapshot is None and market.leagues_pending)
        if loading and getattr(self, "well_poll_job", None) is None and self.window.winfo_ismapped() \
                and not self.content_hidden:
            self.well_poll_job = self.window.after(400, self._poll_well)
        if state.snapshot is None:
            return None, "loading" if loading else "offline"
        return state.snapshot, "ready"

    def _poll_well(self):
        self.well_poll_job = None
        if self.guide_section == "quest" and self.window.winfo_ismapped() and not self.content_hidden:
            self.update(self.app.state)

    def well_endgame_key(self, zone):
        """What the page shows, for the GuideWindow's content key: None away from the Well's endgame."""
        if not self.well_endgame_here(zone):
            return None
        snapshot, status = self._well_market()
        return (status, snapshot.timestamp if snapshot else 0, self.tip_hidden(TIP), tuple(heart_prices().items()))

    # The page ---------------------------------------------------------------------------------------------------

    def render_well_endgame(self, parent):
        from poe2_map_tips_ui import _sheet

        language = self.app.language
        # Like the hideout's block: no campaign sections, checklist or town tips under the page.
        self.render_town_tips = self.finish_sections = lambda: None
        self.structured_guide, self.integrated_tasks = True, set()
        self.page_hints = []
        page = tk.Frame(parent, bg=parent.cget("bg"))
        page.pack(fill="x")
        page.well_endgame = True
        parent.well_page = page
        self._well_head(page, language)
        if not self.tip_hidden(TIP):
            self._well_helper(_sheet(self, page), language)
        self._well_market_block(page, language)
        self._well_kulemak(page)
        px = self.layout.px
        from poe2_map_tips_ui import round_pill

        foot = FlowRow(page, bg=page.cget("bg"), gap=px(6))
        foot.pack(fill="x", pady=(px(4), 0))
        # First steps has no market in its search.
        page.well_prices = (round_pill(self, foot, say("prices", language), self._open_well_prices, MUTED)
                            if self.lookup_category_available("market") else None)
        page.well_campaign = round_pill(self, foot, say("campaign", language), self._show_well_campaign, MUTED)
        return page

    def _well_head(self, page, language):
        """Name, picture and tags like a map's card (lexicon_ui: header with a subtitle, no chips), the area's
        screenshot faint behind it; the Atlas quest as a link below, where its pill stands on plain grey."""
        from poe2_map_tips_ui import _sheet, area_screenshots

        sheet = _sheet(self, page)
        header = sheet.header(say("title", language), "atlas/abyss.webp", self.theme.accent, [],
                              subtitle=say("tags", language), art_scale=1.08)
        page.well_head = header
        sheet.facts_below()
        sheet.fact("well", say("quest_name", language), lambda: self.open_atlas_tab("quests", QUEST),
                   label=say("quest", language))
        shots = area_screenshots("a2-well")
        if shots:
            backdrop(self, header, shots[0])
        return header

    def _well_key(self):
        """The key that reads the Well's offers as the player set it."""
        from poe2_well_reader import read_key

        return read_key(self.app)

    def _well_helper(self, sheet, language):
        from poe2_map_tips_ui import round_pill
        from poe2_well_reader import check_key

        key = self._well_key()
        card, body = sheet._section_card(say("helper", language), tone="gold", icon="market_abyss",
                                         badge=("Endgame", self.theme.accent))
        self.tip_eye(card, TIP)
        if getattr(self.app.native, "well_reading", True) is False:
            by_hand = check_key(self.app) or ("Runbook key" if language == "en" else "Runbook-Taste")
            self.pack_message(body, say("helper_by_hand", language, hotkey=by_hand), points=10)
            return card
        self.pack_message(body, say("helper_text", language, hotkey=key), points=10)
        px = self.layout.px
        row = FlowRow(body, bg=body.cget("bg"), gap=px(6))
        row.guide_card_color = body.cget("bg")
        row.pack(fill="x", padx=px(4), pady=(px(6), px(2)))
        card.read_offers = round_pill(self, row, say("helper_pill", language, hotkey=key),
                                      self.app.read_runeshape_book, self.theme.accent, primary=True)
        return card

    # The market -------------------------------------------------------------------------------------------------

    def _well_amount(self, parent, value, rate, surface, *, points=POINTS, icon=ICON):
        """A price bold in the text colour with its currency's picture behind it (Fabi, 19.12.2026), as the hideout's
        market writes its prices."""
        number, unit = price_parts(value, rate, self.app.language)
        label = self.hideout_amount(parent, number, unit, surface, points=points, icon=icon)
        label.well_price = (number, unit)
        return label

    def _well_disc(self, parent, art, size, surface):
        image = disc_icon(parent, self._hideout_icon(size), art=art or None, glyph="currency", color=self.theme.text,
                          ground=mix_color(self.theme.control, "#000000", .35))
        label = tk.Label(parent, image=image, bg=surface, bd=0)
        label.image = image
        return label

    def _well_tile(self, parent):
        px = self.layout.px
        shell, inner, surface = self._hideout_surface(parent, 12)
        shell.pack(fill="x", pady=(0, px(4)))
        row = tk.Frame(inner, bg=surface)
        row.pack(fill="x", padx=px(4), pady=px(3))
        return row, surface

    def _well_market_block(self, page, language):
        from poe2_hideout_view import currency_art

        px, theme = self.layout.px, self.theme
        snapshot, status = self._well_market()
        title = tk.Frame(page, bg=page.cget("bg"))
        title.pack(fill="x", padx=px(2), pady=(px(4), px(3)))
        tk.Label(title, text=say("market", language), bg=page.cget("bg"), fg=theme.text,
                 font=self.ui_font(11, "bold"), bd=0, padx=0, pady=0).pack(side="left")
        page.well_stand = tk.Label(title, text=stand(snapshot.timestamp if snapshot else 0, language),
                                   bg=page.cget("bg"), fg=MUTED, font=self.ui_font(9), bd=0, padx=0, pady=0)
        page.well_stand.pack(side="right", anchor="s")
        # Exalted and Chaos Orbs per Divine Orb: below one Divine a price reads in Chaos Orbs from one on (Fabi,
        # 19.12.2026).
        rate = divine_rates(snapshot)
        values = market_values(snapshot)
        page.well_values = values
        self._well_heart(page, language, rate)
        if snapshot is None:
            self.notice_card(page, say("loading" if status == "loading" else "offline", language))
            return
        # The omens as whole lines like the Heart, the price at the right in the name's line (Fabi's choice a in round
        # 5 of the draft, 20.12.2026).
        for name in OMENS:
            if name not in values:
                continue
            row, surface = self._well_tile(page)
            self._well_disc(row, currency_art(name), 30, surface).pack(side="left", padx=(0, px(8)))
            self._well_amount(row, values[name], rate, surface).pack(side="right", padx=(px(6), px(2)))
            words = tk.Frame(row, bg=surface)
            words.pack(side="left", fill="x", expand=True)
            self.hideout_text(words, say(name, language), points=11, bold=True,
                              colors={say(name, language): theme.text})
        self._well_bones(page, language, values, rate)

    def _well_heart(self, page, language, rate):
        """The Heart as one line: its picture, its name, at the right its price identified and unidentified. In the
        narrow HUD, where they left "Herz des Abgrunds" no room for its words, the prices stand below it, a line each."""
        px, theme = self.layout.px, self.theme
        prices = heart_prices()
        page.well_heart = prices
        if not prices:
            return None
        row, surface = self._well_tile(page)
        self._well_disc(row, HEART_ART, 30, surface).pack(side="left", padx=(0, px(8)))
        grid = tk.Frame(row, bg=surface)
        cells = [(tk.Label(grid, text=say(state, language), bg=surface, fg=MUTED, font=self.ui_font(9, "bold"), bd=0,
                           padx=0, pady=0), self._well_amount(grid, prices[state], rate, surface))
                 for state in ("identified", "unidentified") if state in prices]
        words = tk.Frame(row, bg=surface)
        name = self.ui_font(11, "bold")
        need = (max(map(name.measure, say("heart", language).split())) + px(6) + px(2) + px(12) * (len(cells) - 1)
                + sum(max(widget.winfo_reqwidth() for widget in cell) for cell in cells))
        shown = None

        def arrange(width):
            nonlocal shown
            below = width - self._hideout_icon(30) - px(8) - px(4) < need
            if below == shown:
                return
            shown = below
            for number, (caption, amount) in enumerate(cells):
                gap = (px(12) if number and not below else 0, 0)
                caption.grid(row=number if below else 0, column=0 if below else number, sticky="w" if below else "e",
                             padx=(px(4), 0) if below else gap)
                amount.grid(row=number if below else 1, column=1 if below else number, sticky="e", padx=gap)
            grid.columnconfigure(1, weight=int(below))
            words.pack_forget()
            grid.pack(side="bottom" if below else "right", fill="x" if below else "none", padx=(0 if below else px(6), px(2)))
            words.pack(side="left", fill="x", expand=True)

        arrange(self.layout.width - px(32))
        row.bind("<Configure>", lambda event: arrange(event.width))
        self.hideout_text(words, say("heart", language), points=11, bold=True,
                          colors={say("heart", language): theme.text})
        return row

    def _well_bones(self, page, language, values, rate):
        """The bones as two tiles side by side, Preserved left and Ancient right, a line each with its picture, its
        name and its price."""
        from poe2_hideout_view import currency_art

        px, theme = self.layout.px, self.theme
        kinds = [kind for kind in BONE_KINDS if any(f"{kind} {bone}" in values for bone in BONES)]
        if not kinds:
            return None
        grid = tk.Frame(page, bg=page.cget("bg"))
        grid.pack(fill="x", pady=(0, px(4)))
        grid.columnconfigure((0, 1), weight=1, uniform="well_bones")
        for index, kind in enumerate(kinds):
            shell, inner, surface = self._hideout_surface(grid, 12)
            shell.grid(row=0, column=index, sticky="nsew", padx=(px(4) if index else 0, 0))
            box = tk.Frame(inner, bg=surface)
            box.pack(fill="x", padx=px(4), pady=px(4))
            tk.Label(box, text=say(kind, language), bg=surface, fg=MUTED, font=self.ui_font(9, "bold"), bd=0, padx=0,
                     pady=0, anchor="w").pack(fill="x", pady=(0, px(2)))
            for bone in BONES:
                name = f"{kind} {bone}"
                if name not in values:
                    continue
                line = tk.Frame(box, bg=surface)
                line.pack(fill="x", pady=(px(2), 0))
                self._well_disc(line, currency_art(name), 20, surface).pack(side="left", padx=(0, px(4)))
                self._well_amount(line, values[name], rate, surface, icon=ICON_TIGHT).pack(side="right",
                                                                                          padx=(px(2), 0))
                tk.Label(line, text=say(bone, language), bg=surface, fg=theme.text, font=self.ui_font(10), bd=0,
                         padx=0, pady=0, anchor="w").pack(side="left", fill="x", expand=True)
        page.well_bones = grid
        return grid

    # The foot ---------------------------------------------------------------------------------------------------

    def _well_kulemak(self, page):
        """Vessel of Kulemak as a closed bar, always (Fabi, 19.12.2026: "so minimal invasiv")."""
        from poe2_map_tips_ui import _sheet, boss_bar

        entry = self.app.term_tips.build_lexicon_entry(KULEMAK)
        if entry is None:
            return None
        page.well_boss = boss_bar(self, _sheet(self, page), entry, self.app.language,
                                  lambda: self._open_map_link(entry))
        return page.well_boss

    def _open_well_prices(self):
        """The Abyss prices in the search, like the app's market key; Back leads to the Well again."""
        self._remember_lookup_launch()
        self.select_guide_section("lookup")
        self._set_lookup("market", subcategory=ABYSS)

    def _show_well_campaign(self):
        """The campaign's page of the Well on this visit; the next visit shows the endgame page again."""
        import server

        self.well_campaign_pick = self._well_visit(server.get_location_status())
        self.refresh_guide()


__all__ = ["WellEndgameMixin"]
