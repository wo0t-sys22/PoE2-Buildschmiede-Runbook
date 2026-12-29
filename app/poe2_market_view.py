"""The market page of the HUD: leagues, categories, price lists, and links into the Lexicon."""

from __future__ import annotations

from dataclasses import replace
import tkinter as tk
import webbrowser
from datetime import datetime
from time import time
from urllib.parse import quote

from poe2_build_art import build_icon
from poe2_farm_steps import whole_words
from poe2_language import display_label
from poe2_market import (
    CHAOS, FALLBACK_LEAGUES, MARKET_ICONS, PAGE_SIZE as MARKET_PAGE_SIZE, MARKET_TYPES, MARKET_UNITS, SHORT_NAMES,
    MarketLeague, MarketState, format_price, hit_price, market_active_league, market_art, market_league_matrix,
    market_league_options, market_quote, market_request, market_rows, market_unit_art, market_url,
)
from poe2_market_history_ui import open_market_history, render_row_trend, row_series
from poe2_money import money_label, show_money
from poe2_overlay_controls import FlowRow
from poe2_overlay_lookup import QUERY_LIMIT, catalogue_entries, lexicon_terms_and_items, search_text
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import PILL_RADIUS, arrow_disc, disc_icon, pill_image, solid

HIT_PRICE_POLL_MS = 120


def league_title(leagues, chosen):
    """(name, "SC" or "HC") of a league the market offers (market_league_options); ("", "SC") without one."""
    return next(((name, mode) for name, *options in market_league_matrix(leagues)
                 for mode, option in zip(("SC", "HC"), options)
                 if option is not None and option.id == chosen), ("", "SC"))


class MarketViewMixin:
    """Methods of GuideWindow, kept apart to keep the HUD module readable."""

    def _open_market_item_check(self, item_text=None, *, missed=False, change=None):
        """missed: the key in game copied no item, and "Item prüfen" says so; change: the item comes back from the
        crafting workbench (open_trade_dialog)."""
        from poe2_item_actions_ui import open_trade_dialog
        from poe2_map_tips_ui import remember_waystone

        if item_text:
            # A copied Waystone tells the map card the tier of the next map (Fabi, 18.12.2026).
            remember_waystone(self.app, item_text)
        open_trade_dialog(self.window, self.theme, self.display_language, self.layout.px, self.app,
                          item_text=item_text, missed=missed, change=change)

    def _market_item_check_tile(self, language):
        return ("Check item" if language == "en" else "Item prüfen", "lookup", None, self._open_market_item_check)

    def _market_tiles(self, language, *, start=False):
        # The start page shows every category, so it needs no "Alle Kategorien" tile (Fabi, 18.12.2026, L48).
        for market in MARKET_TYPES:
            label = display_label(SHORT_NAMES.get(market, MARKET_TYPES[market]), language)
            yield (label, MARKET_ICONS[market], None,
                   lambda market=market: self._set_lookup("market", subcategory=market),
                   f"topics/market/{market}")
        if not start and self.desktop_mode and self.allows("endgame"):
            yield self._market_item_check_tile(language)

    def _market_view(self, *, online, refresh=False):
        leagues = self.app.market.get_leagues(online=online, refresh=refresh)
        league_options = market_league_options(leagues)
        available = {league.id for league in league_options}
        # Standard chosen only because the list lacked the current league gives way once that league arrives.
        if self.market_league not in available or getattr(self, "market_league_auto", False) and "" in available:
            self.market_league = league_options[0].id
            self.market_league_auto = bool(self.market_league)
        league_id, current = market_request(leagues, self.market_league)
        state = self.app.market.get(self.market_type, online=online, league=league_id, current=current,
                                    refresh=refresh, unit=self.market_unit)
        if current and not leagues and state.snapshot and state.snapshot.league_id:
            observed = MarketLeague(state.snapshot.league_id, state.snapshot.league_id)
            if market_active_league((observed,)) is None:
                status = "loading" if self.app.market.leagues_pending or state.status == "loading" else "unavailable"
                state = MarketState(None, status)
            elif observed.id != FALLBACK_LEAGUES[0].id:
                league_options = market_league_options((observed,))
        if state.snapshot is not None:
            # The website's price history of the last 48 hours; the list shows its prices without waiting for it.
            history, history_loading = self.app.market.get_history(self.market_type, state.snapshot, online=online,
                                                                   refresh=refresh)
            if history is not None or history_loading:
                state = replace(state, history=history, history_loading=history_loading)
        if ((state.status == "loading" or state.history_loading or self.app.market.leagues_pending)
                and self.market_poll_job is None
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.market_poll_job = self.window.after(80, self._poll_market)
        return state, league_options, "" if current else league_id

    def _market_switch_only(self, key):
        """Whether the market page on screen differs from the next one only in league or price currency."""
        previous = self.last_content
        if previous is None or len(previous) != len(key) or key[:-1] != previous[:-1]:
            return False
        before, after = previous[-1], key[-1]
        if before is None or after is None:
            return False
        # (league options and source league, online, category, league, unit, query, show all)
        return before[0][0] == after[0][0] and before[1:3] == after[1:3] and before[5:] == after[5:]

    def _poll_market(self):
        self.market_poll_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "market" and self.market_type
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.update(self.app.state)

    def _watch_hit_price(self, row, entry):
        """Remember a search hit with a market price (poe2_market.priced_hits) for _fill_hit_prices."""
        if entry.price and self.lookup_category_available("market"):
            row.hit_quote = row.hit_pill = None
            page = self.route_rows
            page.hit_prices = (*getattr(page, "hit_prices", ()), (row, *entry.price))

    def _fill_hit_prices(self):
        """Show the loaded prices beside the search hits (Fabi, 22.12.2026). MarketStore reads and asks in threads of
        its own: the hits show at once, and a price that is still on its way joins its row without a new page."""
        if self.hit_price_job is not None:
            self.window.after_cancel(self.hit_price_job)
            self.hit_price_job = None
        page = self.route_rows
        waiting = [hit for hit in getattr(page, "hit_prices", ()) if hit[0].winfo_exists()]
        if not waiting:
            return
        market, states, changed = self.app.market, {}, False
        online = self.app.website_enabled and not self.content_hidden and self.window.winfo_ismapped()
        leagues = market.get_leagues(online=online)
        chosen = "" if self.market_league_auto else self.market_league
        league, current = market_request(leagues, chosen)
        options = market_league_options(leagues)
        chosen = chosen if chosen in {option.id for option in options} else options[0].id
        name, mode = league_title(options, chosen)
        # Another league than the running one's Softcore stands on the price, not only in its hint.
        mark = "" if not chosen else " ".join(filter(None, (mode if mode == "HC" else "",
                                                            name if name == "Standard" else "")))
        loading = market.leagues_pending

        def snapshot_of(category):
            nonlocal loading
            state = states.get(category)
            if state is None:
                state = states[category] = market.get(category, online=online, league=league, current=current, unit=CHAOS)
                loading = loading or state.status == "loading"
            snapshot = state.snapshot
            if snapshot is None or state.status == "loading" and snapshot.rate(CHAOS) is None:
                return None  # without the Chaos rate 21 Chaos Orbs would read as 300 Exalted Orbs for a moment
            if current and not leagues and market_active_league(
                    (MarketLeague(snapshot.league_id, snapshot.league_id),)) is None:
                return None  # saved prices of an earlier league (_market_view)
            return snapshot

        for row, key, categories in waiting:
            for category in categories:
                snapshot = snapshot_of(category)
                quote = market_quote(snapshot, category, key)
                if quote is not None or states[category].status == "loading":
                    break  # the next category only once this one has no price
            title = f"{mode} {name if chosen or leagues else snapshot.league or name}" if quote is not None else ""
            if quote is not None and (quote, title) != row.hit_quote:
                self._show_hit_price(row, quote, snapshot, title, mark)
                changed = True
        if loading:
            self.hit_price_job = self.window.after(HIT_PRICE_POLL_MS, self._fill_hit_prices)
        if changed:
            page.hover_actions = tuple((row.hit_pill, row.hit_hint) for row, *_ in waiting if row.hit_pill is not None)
            if page is self.shown_rows:
                self._refit_route()
                self._schedule_targets()

    def _show_hit_price(self, row, quote, snapshot, league, mark):
        """The price of a search hit as a pill at the right of its row, in the place of the kind's badge. league, "SC
        Standard", stands in its hint; mark, "HC" or "Standard", before the price where it is not the usual one."""
        px, theme, language = self.layout.px, self.theme, self.app.language
        if row.hit_pill is not None:
            row.hit_pill.market_surface.destroy()
        *before, (number, currency) = hit_price(quote, language)
        size, font = self._icon_pixels(16), self.ui_font(10, "bold")
        pill = self._market_choice(row, "", lambda: self._open_hit_history(quote, snapshot))
        surface = pill.market_surface
        # The label's own padding is the gap between a number and its picture as well: the same in both amounts.
        show_money(pill, number, currency, size, padx=px(4))
        pill.configure(font=font, pady=px(2), activebackground=mix_color(theme.field_color, theme.text, .1))
        pill.pack_configure(ipadx=px(3 if before else 5))
        if mark:
            self._market_league_chip(surface, mark, pill).pack_configure(padx=(px(6), 0))
        for amount, unit in before:
            worth = money_label(surface.body, amount, unit, size=size, font=font, fg=theme.text, bg=surface.fill,
                                padx=px(4))
            sign = tk.Label(surface.body, text="=", font=font, fg=mix_color(theme.text, theme.field_color, .45),
                            bg=surface.fill, bd=0, padx=0, pady=0)
            for label in (worth, sign):
                label.configure(cursor="hand2")
                label.pack(side="left", padx=(px(5 if label is worth else 2), 0))
                label.bind("<ButtonRelease-1>", lambda _event: pill.invoke())
        if row.hit_badge is not None:
            row.hit_badge.grid_remove()
            row.columnconfigure(1, minsize=0)
        # Behind the attributes of a gem (column 2), so that the prices of all hits end on one line.
        surface.grid(row=0, column=3, rowspan=2 if row.hit_subtitle is not None else 1, sticky="e", padx=(px(4), px(3)))
        english = language == "en"
        stand = datetime.fromtimestamp(quote.timestamp).strftime("%m-%d %H:%M" if english else "%d.%m. %H:%M")
        row.hit_quote, row.hit_pill = (quote, league), pill
        row.hit_hint = f"Price of {stand} · {league} · click for its history" if english else (
            f"Preis vom {stand} · {league} · Klicken für den Verlauf")

    def _open_hit_history(self, quote, snapshot):
        """The price history of a search hit: a tap on its price, as on the graph of the market page."""
        if self.app.locked_mouse_passthrough:
            return None
        history, _ = self.app.market.get_history(quote.category, snapshot, online=self.app.website_enabled)
        item, unit, price = quote.row, quote.unit, quote.value
        divine = next((row for row in snapshot.rows if row.name == "Divine Orb" and not row.variant), None)
        if len(hit_price(quote, "en")) > 1 and divine is not None:
            # "304 [Exalted] = 1 [Divine]" turns the rate around, so its history does too: "<1" all along said nothing.
            item, unit, price = divine, quote.row.name, snapshot.quote(divine, quote.row.name)
        return open_market_history(self, item, quote.category, snapshot.league_id or snapshot.league, unit, history,
                                   price, anchor=self.window.winfo_pointerxy())

    def _style_market_icon_button(self, button, icon, size=17):
        px = self.layout.px
        size = self._icon_pixels(size)
        self._set_hud_icon(button, icon, size, self.theme.accent)
        button.configure(compound="none", width=size + 2 * px(3), height=size + 2 * px(3), padx=0, pady=0)

    def _open_market_window(self):
        if not self.app.locked_mouse_passthrough:
            self.app.open_market_window(self.market_type, self.market_league)

    def _market_panel(self, parent):
        px, theme = self.layout.px, self.theme
        panel = self.card_shell(parent, fill=card_color(theme), radius=px(12), inset=px(5))
        panel.set_colors(border="")
        return panel

    def _color_market_choice(self, surface, selected):
        """Colour direction B (Fabi, 18.12.2026): no frame, the chosen pill in the theme's active colour, any other in
        the colour of the fields. Both stay solid in a see-through HUD, like its buttons and the search field."""
        surface.card_backdrop_color = self.theme.active if selected else self.theme.field_color
        surface.set_colors(fill=surface.card_backdrop_color, border="")

    def _market_choice(self, parent, label, action, selected=False):
        theme, px = self.theme, self.layout.px
        # Design C: league and currency choices are round pills.
        surface = self.card_shell(parent, radius=px(PILL_RADIUS + 2), inset=px(2))
        self._color_market_choice(surface, selected)
        button = self.small_button(surface.body, label, action)
        button.configure(bg=surface.fill, fg=theme.text, activebackground=surface.fill,
                         activeforeground=theme.accent, highlightthickness=0, padx=px(4), pady=px(3),
                         bd=0, relief="flat", overrelief="flat")
        button.pack(side="right", fill="both", expand=True)
        surface.activate(button)
        button.market_surface = surface
        return button

    def _select_market_choice(self, button, selected):
        surface = button.market_surface
        self._color_market_choice(surface, selected)
        if button.cget("bg") != surface.fill:
            button.configure(bg=surface.fill, activebackground=surface.fill)

    def _market_league_chip(self, tile, mode, button):
        """The round SC or HC before a league's name; a click on it is a click on the league. A search hit's price
        names an unusual league the same way ("HC", "Standard", "HC Standard")."""
        px, font = self.layout.px, self.ui_font(8, "bold")
        # A round chip: its capsule is a picture behind the text.
        pill = pill_image(tile.body, font.measure(mode) + 2 * px(5), font.metrics("linespace") + 2 * px(1),
                          mix_color(self.theme.field_color, self.theme.text, .14))
        chip = tk.Label(tile.body, text=mode, image=pill, compound="center", bg=tile.fill, fg=self.theme.text,
                        font=font, padx=0, pady=0, bd=0, cursor="hand2")
        chip.pill = pill
        chip.pack(side="left", padx=(px(3), 0))
        chip.bind("<ButtonRelease-1>", lambda _: button.invoke())
        return chip

    def _market_league_controls(self, parent, leagues, language, on_select):
        theme, px = self.theme, self.layout.px
        panel = self._market_panel(parent)
        panel.pack(fill="x", pady=(0, px(5)))
        group = tk.Frame(panel.body, bg=panel.fill)
        columns = market_league_matrix(leagues)
        heading = "League" if language == "en" else "Liga"
        label = tk.Label(panel.body, text=heading, bg=panel.fill, fg=theme.text, font=self.ui_font(9, "bold"), anchor="w")
        label.grid(row=0, column=0, sticky="nw", padx=(px(3), px(7)), pady=px(4))
        group.grid(row=0, column=1, sticky="ew")
        panel.body.columnconfigure(1, weight=1)
        fonts = (self.ui_font(9), self.ui_font(8))
        cell_width = 0
        tiles = {}
        for column, (name, softcore, hardcore) in enumerate(columns):
            group.columnconfigure(column, weight=1, uniform="market-leagues")
            widths = tuple(font.measure(name) for font in fonts)

            def fit_label(event, widths=widths):
                available = max(1, event.width - px(8))
                fitting = next((font for font, width in zip(fonts, widths) if width <= available), None)
                font = fitting or fonts[-1]
                wrap = 0 if fitting else available
                current = event.widget.winfo_pixels(event.widget.cget("wraplength"))
                if current != wrap or str(event.widget.cget("font")) != str(font):
                    event.widget.configure(wraplength=wrap, font=font)

            for row, (mode, option) in enumerate((("SC", softcore), ("HC", hardcore))):
                if option is None:
                    continue
                button = self._market_choice(group, name, lambda ident=option.id: on_select(ident),
                                             option.id == self.market_league)
                tiles[option.id] = button
                button.configure(width=1, font=fonts[0], anchor="w", justify="left")
                button.bind("<Configure>", fit_label)
                tile = button.market_surface
                badge = self._market_league_chip(tile, mode, button)
                tile.grid(row=row, column=column, sticky="nsew", padx=px(2), pady=px(2))
                cell_width = max(cell_width, widths[0] + badge.winfo_reqwidth() + px(3) + 2 * (px(2) + px(4) + tile.inset))

        inline_width = len(columns) * cell_width + label.winfo_reqwidth() + px(10)
        stacked = False

        def place_label(width):
            nonlocal stacked
            narrow = width < inline_width
            if stacked != narrow:
                stacked = narrow
                panel.body.columnconfigure(1, weight=int(not narrow))
                panel.body.columnconfigure(0, weight=int(narrow))
                group.grid_configure(row=int(narrow), column=int(not narrow))

        panel.body.bind("<Configure>", lambda event: place_label(event.width))
        place_label(self.route_canvas.winfo_width() - 2 * panel.inset)
        return tiles

    def _render_market(self, parent, market, language):
        state, leagues, source_league = market
        english = language == "en"
        px, theme = self.layout.px, self.theme

        # Three rows above the prices (Fabi, 22.12.2026): the league; search, all items and the price stand; the
        # exchange rates, which are the choice of the price's currency as well.
        leagues_open = False
        # The page is built anew for "All items", a search or a new list of leagues: an open choice stays open.
        reopen = getattr(self.shown_rows, "market_leagues_open", None) == self.market_type
        league_controls = {}
        stand = ""

        def select_league(league):
            self.market_league, self.market_league_auto = league, False
            self.lookup_page = 0
            toggle_leagues(False)
            self.update(self.app.state)

        def select_unit(unit):
            self.market_unit = unit
            self.update(self.app.state)

        def sync_prices():
            self._market_view(online=self.app.website_enabled, refresh=True)
            self.update(self.app.state)

        def toggle_all_prices():
            self.market_show_all = not self.market_show_all
            self._set_lookup(page=0)

        def fold_leagues(opened):
            nonlocal leagues_open
            leagues_open = opened
            parent.market_leagues_open = self.market_type if opened else None
            if leagues_open:
                if not league_controls:
                    league_controls.update(self._market_league_controls(league_area, leagues, language, select_league))
                league_area.pack(fill="x", after=head)
            else:
                league_area.pack_forget()
            show_league()

        def toggle_leagues(opened=None):
            fold_leagues(not leagues_open if opened is None else opened)
            self._refit_route()
            self._schedule_targets()

        choices = tk.Frame(parent, bg=self.hud_bg)
        choices.pack(fill="x", pady=(px(2), px(6)))
        # A card like the head of every other page, the league's pill at its end (Fabi, 22.12.2026).
        head = self.card_shell(choices, radius=px(12), inset=px(3))
        head.pack(fill="x", pady=(0, px(5)))
        heading = head.body
        heading.columnconfigure(0, weight=1)
        category_art = f"topics/market/{self.market_type}"
        name_of_type = display_label(MARKET_TYPES[self.market_type], language)
        title = tk.Label(heading, text=name_of_type,
                         bg=head.fill, fg=theme.text, compound="left", padx=px(4), anchor="w")
        # The picture gives way first where the HUD is narrow.
        title.pictures = tuple(disc_icon(title, self._icon_pixels(size), art=category_art,
                                         glyph=MARKET_ICONS[self.market_type], color=theme.text,
                                         ground=mix_color(theme.control, "#000000", .3)) for size in (28, 20))
        title.configure(image=title.pictures[0])
        title.grid(row=0, column=0, sticky="w")
        league_area = tk.Frame(choices, bg=self.hud_bg)
        league_button = self._market_choice(heading, "", toggle_leagues)
        league_button.configure(compound="right", padx=px(3), pady=px(3))
        league_button.pack_configure(ipadx=px(3))
        league_button.market_surface.grid(row=0, column=1, sticky="e", padx=(px(6), 0))
        league_button.chip = None

        def show_league():
            """The chosen league in its pill, the chevron up while the choice below is open."""
            league_button.league, mode = league_title(leagues, self.market_league)
            surface = league_button.market_surface
            if league_button.chip is None or league_button.chip.cget("text") != mode:
                if league_button.chip is not None:
                    league_button.chip.destroy()
                league_button.chip = self._market_league_chip(surface, mode, league_button)
                league_button.chip.pack_configure(padx=(px(6), 0))
            ground = solid(surface.fill) or theme.field_color
            league_button.chevron = arrow_disc(league_button, self._icon_pixels(13), -1 if leagues_open else 1,
                                               ground, ground, theme.text)
            league_button.configure(image=league_button.chevron)
            place_league(heading.winfo_width() if heading.winfo_width() > 1 else self.route_canvas.winfo_width())

        def place_league(width):
            """Beside the title, in smaller letters where they need it, then by its first word or the beginning of it,
            last by its chip alone; the hint has the whole name. "Standard" goes below the title instead."""
            surface, league = league_button.market_surface, league_button.league
            sizes = (13, 9), (13, 8), (12, 8), (11, 8), (10, 8)
            first, _, more = league.partition(" ")
            looks = [(league, points) for points in sizes]
            title.configure(text=name_of_type, wraplength=0)
            if more:
                looks += [(first + "…", points) for points in sizes]
                looks += [(first[:end] + "…", sizes[-1]) for end in range(len(first) - 1, 3, -1)]
                looks += [(name, points) for name in (first[:4] + "…", "") for points in ((10, 8), (9, 8))]
            for name, points in (*looks, looks[0]):
                if league_button.cget("text") != name:
                    league_button.configure(text=name)
                title.configure(image=title.pictures[points[0] < 13], padx=px(4 if points[0] == 13 else 2))
                for widget, size in zip((title, league_button), points):
                    font = self.ui_font(size, "bold")
                    if str(widget.cget("font")) != str(font):
                        widget.configure(font=font)
                room = width - (title.winfo_reqwidth() + league_button.winfo_reqwidth() + 2 * px(3) + px(6)
                                + league_button.chip.winfo_reqwidth() + px(6) + 2 * surface.inset)
                if room >= 0:
                    break
            below = width > 1 and room < 0
            if below:  # the title has the row for itself and goes on in a second line where that is not enough
                room = width - title.pictures[0].width() - 4 * px(4)
                title.configure(wraplength=room, justify="left",
                                text=whole_words(title, title.cget("font"), name_of_type, room))
            if int(surface.grid_info()["row"]) != int(below):
                surface.grid_configure(row=int(below), column=0 if below else 1, sticky="w" if below else "e",
                                       padx=0 if below else (px(6), 0), pady=(px(3), 0) if below else 0)

        heading.bind("<Configure>", lambda event: place_league(event.width))

        def filter_prices(query):
            self.market_query = query[:QUERY_LIMIT]
            self._set_lookup(page=0)

        filter_bar = tk.Frame(choices, bg=self.hud_bg)
        filter_bar.pack(fill="x")
        pill_room = dict(side="right", fill="y", padx=(px(6), 0), pady=(px(3), px(4)))
        # The same market as a large window of its own (poe2_market_window); this page stays as it is. Beside the search:
        # the title's row belongs to the name of the league.
        large = self._market_choice(filter_bar, "Open large" if english else "Groß öffnen", self._open_market_window)
        self._style_market_icon_button(large, "expand", 13)
        large.market_surface.pack(**pill_room)
        sync_button = self._market_choice(filter_bar, "", sync_prices)
        self._set_hud_icon(sync_button, "refresh", self._icon_pixels(14), theme.text)
        sync_button.configure(compound="left", padx=px(4),
                              disabledforeground=mix_color(theme.text, theme.field_color, .45))
        sync_button.pack_configure(ipadx=px(4))
        sync_button.market_surface.pack(**pill_room)
        all_button = None
        if not self.market_query:  # a search goes through all items anyway
            all_button = self._market_choice(filter_bar, "All" if english else "Alle", toggle_all_prices,
                                             self.market_show_all)
            all_button.configure(padx=px(9))
            all_button.market_surface.pack(**pill_room)
        for button in filter(None, (large, sync_button, all_button)):
            button.configure(pady=0)  # as high as the search field beside them
        search_panel = tk.Frame(filter_bar, bg=self.hud_bg)
        search_panel.pack(side="left", fill="x", expand=True)
        self.inline_search(search_panel, "Search items" if english else "Item suchen", self.market_query,
                           filter_prices, compact=True)

        units = tk.Frame(choices, bg=self.hud_bg, width=1)
        units.pack(fill="x")
        names = {
            "Divine Orb": ("Göttlich", "Divine"),
            "Exalted Orb": ("Erhaben", "Exalted"),
            "Chaos Orb": ("Chaos", "Chaos"),
            "Orb of Annulment": ("Annullierung", "Annulment"),
        }
        unit_tiles = {}
        unit_fonts = [self.ui_font(points, "bold") for points in (11, 10, 9, 8, 7)]
        unit_icon_size = self._icon_pixels(18)
        gap = px(6)
        for column, unit in enumerate(MARKET_UNITS):
            button = self._market_choice(units, "", lambda unit=unit: select_unit(unit), unit == self.market_unit)
            self._set_hud_icon(button, "market_currency", unit_icon_size, theme.accent, artwork=market_unit_art(unit))
            button.configure(compound="right", padx=px(1), pady=px(3))
            button.market_unit = unit
            units.columnconfigure(column, weight=1, uniform="market-units")
            button.market_surface.grid(row=0, column=column, sticky="nsew",
                                       padx=(0, gap if column < len(MARKET_UNITS) - 1 else 0))
            unit_tiles[unit] = button

        def fit_units(width):
            """The largest figures that leave all four currencies their room."""
            tile = next(iter(unit_tiles.values())).market_surface
            room = width // len(unit_tiles) - gap - 2 * (tile.inset + px(1)) - unit_icon_size - 4
            texts = [str(button.cget("text")) for button in unit_tiles.values()]
            font = next((font for font in unit_fonts if max(map(font.measure, texts)) <= room), unit_fonts[-1])
            for button in unit_tiles.values():
                if str(button.cget("font")) != str(font):
                    button.configure(font=font)

        units.bind("<Configure>", lambda event: fit_units(event.width))
        unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))

        def show_stand(state):
            """The time of the prices beside the sign for new ones, and the exchange rates: what one of the most
            valuable currency, today a Divine Orb, is worth in the others. Of one Exalted Orb, the rest would read
            "<0,1"."""
            nonlocal stand
            snapshot, moment = state.snapshot, ""
            rates = {}
            stand = "Sync now" if english else "Jetzt synchronisieren"
            if not self.app.website_enabled:
                stand = "Reload cache" if english else "Cache neu laden"
            if snapshot is not None:
                basis = max((unit for unit in MARKET_UNITS if snapshot.rate(unit)), key=snapshot.rate, default=None)
                rates = {basis: 1, **dict(snapshot.reference_rates(basis))} if basis else {}
                updated = datetime.fromtimestamp(snapshot.timestamp)
                today = abs(time() - snapshot.timestamp) < 24 * 3600
                moment = updated.strftime("%H:%M" if today else "%m-%d" if english else "%d.%m.")
                hourly = "Hourly price data" if english else "Stündliche Preisdaten"
                cached = state.status == "cached" or not self.app.website_enabled
                stand = " · ".join(filter(None, (
                    ("Price data " if english else "Preisstand ") + updated.strftime(
                        "%Y-%m-%d · %H:%M" if english else "%d.%m.%Y · %H:%M"),
                    hourly if self.app.website_enabled else "", "Cache" if cached else "", stand)))
            if sync_button.cget("text") != moment:
                sync_button.configure(text=moment)
            for unit, button in unit_tiles.items():
                number = format_price(rates[unit], language, unit) + " " if unit in rates else ""
                if button.cget("text") != number:
                    button.configure(text=number)
            fit_units(units.winfo_width() if units.winfo_width() > 1 else self.route_canvas.winfo_width())

        def hints():
            # A currency shows only its sign beside its rate; its name is the hover hint, as in the price check's
            # "Preis in" (Fabi, 20.12.2026: no currency word beside its picture).
            yield league_button, f"{league_button.league} · " + ("choose the league" if english else "Liga wählen")
            if all_button is not None:
                every = ("Show all items", "Show the popular items") if english else (
                    "Alle Items zeigen", "Wichtige Items zeigen")
                yield all_button, every[self.market_show_all]
            yield sync_button, stand
            yield large, "Open large" if english else "Groß öffnen"
            for unit, button in unit_tiles.items():
                yield button, names[unit][language != "de"]

        fold_leagues(reopen)
        results, displayed, pending = None, None, None

        def update_results(next_state, *, force=False):
            nonlocal results, displayed, pending
            loading = next_state.status == "loading"
            button_state = "disabled" if loading else "normal"
            if sync_button["state"] != button_state:
                sync_button.configure(state=button_state)
            snapshot = next_state.snapshot
            if loading and snapshot is not None and snapshot.rate(self.market_unit) is not None:
                cached = displayed is not None and displayed.status == "cached" and displayed.snapshot == snapshot
                next_state = replace(next_state, status="cached" if cached else "ready")
            if not force and next_state == (pending[1] if pending else displayed):
                return False
            if pending is not None:
                # A newer price list replaces the one still being arranged.
                staged = self.frame_stage[0] if self.frame_stage else None
                self._retire_route_frame(self._cancel_frame_stage() if staged is pending[0] else pending[0])
                pending = None
                if not force and next_state == displayed:
                    return False
            show_stand(next_state)
            updated = tk.Frame(parent, bg=self.hud_bg)
            self._render_market_results(updated, next_state, language, unit_image, source_league)

            def show():
                nonlocal results, displayed, pending
                pending = None
                if updated.winfo_manager() == "place":
                    updated.place_forget()
                parent.hover_actions = (*hints(), *getattr(updated, "hover_actions", ()))
                updated.pack(fill="x")
                if results is not None:
                    self._retire_route_frame(results)
                results, displayed = updated, next_state

            if (results is not None and self._menu_layout_delay() and parent is self.shown_rows
                    and parent.winfo_ismapped()):
                # Keep the current prices in view until the new list is arranged.
                pending = updated, next_state
                self._stage_frame(updated, show)
            else:
                show()
            return True

        def retarget(next_market):
            nonlocal unit_image, source_league
            next_state, _, source_league = next_market
            for unit, button in unit_tiles.items():
                self._select_market_choice(button, unit == self.market_unit)
            for ident, button in league_controls.items():
                self._select_market_choice(button, ident == self.market_league)
            show_league()
            show_stand(next_state)
            unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))
            if self.market_render_job is not None:
                self.window.after_cancel(self.market_render_job)
                self.market_render_job = None

            def render():
                self.market_render_job = None
                if parent is self.route_rows:
                    # Prices are converted into the selected currency even for an unchanged snapshot.
                    update_results(next_state, force=True)

            if self._menu_layout_delay():
                # Tk paints the selected tile in the same idle round, before the new price list keeps it busy.
                self.market_render_job = self.window.after_idle(render)
            else:
                render()

        parent.update_market_results = update_results
        parent.retarget_market = retarget
        update_results(state)

    def _render_market_results(self, parent, state, language, unit_image, source_league):
        english = language == "en"
        px, theme = self.layout.px, self.theme
        snapshot = state.snapshot

        def wrap_label(event, inset=0):
            width = max(1, event.width - 2 * inset)
            if event.widget.winfo_pixels(event.widget["wraplength"]) != width:
                event.widget.configure(wraplength=width)

        if snapshot is None and state.status == "loading":
            panel = self._market_panel(parent)
            panel.pack(fill="x", pady=(px(4), 0))
            label = ("Loading market prices…" if english else "Marktpreise werden geladen…") if self.app.website_enabled else (
                "Loading cached prices…" if english else "Preis-Cache wird geladen…")
            message = tk.Label(panel.body, text=label, bg=panel.fill, fg=theme.text, font=self.ui_font(10),
                               anchor="w", justify="left", width=1, padx=px(3), pady=px(5))
            message.pack(fill="x")
            message.bind("<Configure>", lambda event: wrap_label(event, px(3)))
            return

        if snapshot is not None and snapshot.rate(self.market_unit) is None:
            if state.status == "loading":
                text = "Loading exchange rate." if english else "Umrechnungskurs wird geladen."
            else:
                text = "Exchange rate unavailable." if english else "Umrechnungskurs nicht verfügbar."
            self.notice_card(parent, text)
        detail = ""
        if not self.app.website_enabled and snapshot is None:
            status = "Website content is disabled in Settings." if english else "Website-Inhalte sind in den Optionen deaktiviert."
        elif state.status == "unavailable":
            status = ("Market prices for this league are currently unavailable" if english else
                      "Marktpreise für diese Liga sind derzeit nicht verfügbar")
            # Why the last request failed, so a player can tell it (Sadred, 20.12.2026: only "nicht verfügbar").
            detail = f"{state.problem[english]}." if state.problem else ""
        elif snapshot is not None and not snapshot.rows:
            status = "No exchange prices for this league." if english else "Für diese Liga liegen keine Marktpreise vor."
        else:
            status = ""
        if status:
            self.notice_card(parent, status, detail)
        rows = market_rows(self.market_type, snapshot, self.market_query, show_all=self.market_show_all)
        if not rows and (self.market_query or not status):  # without prices the card above says why
            message = ("No matching items." if english else "Keine passenden Items.") if self.market_query else (
                "No items in this category." if english else "Keine Items in dieser Kategorie.")
            self.notice_card(parent, message)
        pages = max(1, (len(rows) + MARKET_PAGE_SIZE - 1) // MARKET_PAGE_SIZE)
        page = min(self.lookup_page, pages - 1)
        start = page * MARKET_PAGE_SIZE
        page_rows = rows[start:start + MARKET_PAGE_SIZE]
        history = state.history
        trends = {item.id: row_series(history, item.id, self.market_unit) for item in page_rows} if history else {}
        # A graph column only when one row of the page has a line, then for every row so the prices stay aligned.
        show_trends = any(len(series) >= 2 for series in trends.values())
        trend_actions, amounts = [], []
        lexicon_links = self.lookup_category_available("lexicon")
        list_frame = tk.Frame(parent, bg=parent.cget("bg"))
        if page_rows:
            list_frame.pack(fill="x")
        for index, item in enumerate(page_rows):
            # Design C: every price is a round card of its own.
            quotes = self.card_shell(list_frame, fill=card_color(theme), radius=px(12), inset=px(3))
            quotes.set_colors(border="")
            quotes.pack(fill="x", pady=(0, px(4)))
            row = tk.Frame(quotes.body, bg=quotes.fill)
            row.pack(fill="x", pady=px(1))
            row.market_card = quotes
            label = item.label(language)
            if self.favorites_visible:
                self.favorite_button(row, ("market", self.market_type, item.id), label).pack(side="left")
            quote = snapshot.quote(item, self.market_unit) if snapshot else None
            price = format_price(quote, language, self.market_unit)
            # The price closes the row on the right; the graph of the last 48 hours stands to the left of it.
            amount = tk.Label(row, text=price, font=self.ui_font(10, "bold"), bg=quotes.fill, fg=theme.text,
                              image=unit_image if quote is not None else "", compound="right", padx=px(4), anchor="e")
            amount.pack(side="right", padx=(px(4), px(1)))
            amounts.append(amount)
            if show_trends:
                chart, hint = render_row_trend(
                    self, row, item, trends.get(item.id, ()), quotes.fill, language,
                    lambda item=item, quote=quote: self._open_market_history(item, quote, history),
                    unit=self.market_unit, dot=False)
                if hint:
                    trend_actions.append((chart, hint))
            artwork = tk.Label(row, bg=quotes.fill, bd=0)
            icon_size = self._icon_pixels(24)
            # The item's picture sits in a dark disc.
            ground = mix_color(theme.control, "#000000", .3)
            artwork.image = disc_icon(artwork, self._icon_pixels(30), art=market_art(item), ground=ground) \
                if build_icon(artwork, market_art(item), icon_size) else None
            if artwork.image:
                artwork.configure(image=artwork.image)
            else:
                fallback = MARKET_ICONS[self.market_type]
                artwork.image = disc_icon(artwork, self._icon_pixels(30), art=f"topics/market/{self.market_type}",
                                          glyph=fallback, color=theme.text, ground=ground)
                artwork.configure(image=artwork.image)
            artwork.pack(side="left", padx=(px(2), px(4)))
            if lexicon_links:
                self._market_name_link(row, label, item, quotes.fill)
            else:
                name = tk.Label(row, text=label, font=self.ui_font(10), bg=quotes.fill, fg=theme.text,
                                anchor="w", justify="left", width=1)
                name.pack(side="left", fill="x", expand=True)
                name.bind("<Configure>", wrap_label)
        # The graphs stand one below the other, whatever the length of the prices.
        widest = max((amount.winfo_reqwidth() for amount in amounts), default=0) if show_trends else 0
        for amount in amounts if widest else ():
            amount.pack_configure(padx=(px(4) + widest - amount.winfo_reqwidth(), px(1)))
        parent.hover_actions = tuple(trend_actions)
        footer = FlowRow(parent, bg=self.hud_bg, gap=px(4))
        footer.pack(fill="x", pady=(px(4), 0))
        if page:
            self.small_button(footer, "‹", lambda: self._set_lookup(page=page - 1))
        if pages > 1:
            tk.Label(footer, text=f"{page + 1} / {pages}", bg=self.hud_bg, fg=theme.text, font=self.ui_font(9))
        if page + 1 < pages:
            self.small_button(footer, "›", lambda: self._set_lookup(page=page + 1))
        source = "On the web ↗" if english else "Im Web ↗"
        self.small_button(footer, source, lambda: webbrowser.open(
            market_url(language, self.market_type, source_league)))

    def _open_market_history(self, item, price, history):
        """The detail window of an item's price history, beside the HUD at the height of the pointer."""
        if self.app.locked_mouse_passthrough:
            return None
        league = history.league_id if history is not None else self.market_league
        return open_market_history(self, item, self.market_type, league, self.market_unit, history, price,
                                   anchor=self.window.winfo_pointerxy())

    def _market_name_link(self, row, label, item, fill):
        """The item name opens its lexicon entry: no marker, it turns gold and underlined under the pointer."""
        px = self.layout.px
        cell = tk.Frame(row, bg=fill, width=1)
        cell.pack(side="left", fill="x", expand=True)
        # Smaller where a word is wider than its room: Tk breaks it anywhere ("Aufwertungssphär/e", 22.12.2026).
        fonts = [(self.ui_font(points), self.ui_font(points, underline=True)) for points in (10, 9, 8)]
        plain, hover = fonts[0]
        name = tk.Label(cell, text=label, font=plain, bg=fill, fg=self.theme.text,
                        anchor="w", justify="left", wraplength=px(160), cursor="hand2")
        name.pack(side="left")

        def fit(event):
            # The label's own edge counts as well, else a name a pixel too long is cut instead of wrapped.
            edge = name.winfo_pixels(name["bd"]) + name.winfo_pixels(name["padx"])
            nonlocal plain, hover
            width = max(1, event.width - 2 * edge)
            plain, hover = next((pair for pair in fonts if all(
                pair[0].measure(word) <= width for word in label.split())), fonts[-1])
            if name.winfo_pixels(name["wraplength"]) != width or str(name["font"]) != str(plain):
                name.configure(wraplength=width, font=plain)

        cell.bind("<Configure>", fit)
        # invoke makes the name an area of its own in the game, too: there its clicks went to the game.
        name.invoke = lambda: self._open_market_lexicon(item)
        name.bind("<Button-1>", lambda _event: name.invoke())
        name.bind("<Enter>", lambda _event: name.configure(fg=self.theme.accent, font=hover))
        name.bind("<Leave>", lambda _event: name.configure(fg=self.theme.text, font=plain))
        if self.desktop_mode:
            self._bind_new_page_tab(name, lambda: self._open_market_lexicon(item))

    def _market_lexicon_entry(self, item):
        language = self.app.language
        key = search_text(item.name)
        _, items = lexicon_terms_and_items(language, self.app.website_lexicon())
        entry = next((entry for entry in items if search_text(entry.target["row"]["name"]) == key), None)
        if entry is None:
            entry = next((entry for entry in catalogue_entries(language, "nodes")
                          if entry.target["facet"] == "support" and search_text(entry.target["row"]["name"]) == key), None)
        return entry

    def _open_market_lexicon(self, item):
        if self.app.locked_mouse_passthrough:
            return
        entry = self._market_lexicon_entry(item)
        if entry is not None:
            self._set_lookup("lexicon", entry=entry)
