"""Another view of the same check (Fabi, 26.12.2026: a small, quiet menu "wo man die Ansicht auch noch im Price-Check-
Fenster" chooses), mixed into TradeDialog, so every view has it.

The menu stands in the quiet line under the brand, beside the league: "Ansicht Verdikt ▾". It opens on a click, never by
the mouse passing over it and never by the wheel. A choice is the option "Ansicht" of the settings, saved for the next
checks as well, and the open check goes on in the other view: the same item, modifiers, filters and listings.

What a view hands on is its whole search (`_handed_state`), row by row, not only which modifiers are chosen: a wider
tolerance or another base would otherwise be gone, and the search the new view sends would be another one. A search
still on its way (`flight`) is joined, not sent again.
"""

import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_build_import_interface_controls import PlanMenu
from poe2_overlay_theme_art import mix_color
from poe2_ssf import ssf_mode
from poe2_well_of_souls import veiled_sides

VIEW_PREF = "item_check_view"
# Views with a place of their own: what they show says nothing about where the next view belongs.
OWN_PLACE = ("sidebar", "toast")
# The old window waits this long (ms) for the new one to show before it goes, and at most this often.
OVERLAP, OVERLAP_TRIES = 40, 25


class ViewSwitchMixin:
    """`handed` is the search another view hands on, taken once as the rows are built; `flight` the search on its way."""
    handed = None
    # True while handed values are written into the fields: they are no change by the player.
    restoring = False
    flight = joined = None
    # Where the check stood before a view with a place of its own took over, and the view it was switched from.
    home = switched_from = None
    # A small window handed a search shows once its listings stand (_finish_show).
    show_waits = False
    # This window gives way to the next view: nothing in it closes, searches or takes the focus any more.
    retired = False
    give_job = None
    view_link = None
    # {modifier: (checked, replaced, dropped)} from before "Alle Mods", None while it is not on. Every view hands it on.
    every_saved = None
    every_seen = "base", (), None  # (list, what it had shown, its `turned`) as every modifier was checked

    # ---- the whole search, to hand on

    def _search_state(self):
        """The search as it stands, field by field."""
        ranges = {key: tuple(variable.get() for variable in variables)
                  for filters in (self.level_filters, self.trait_filters) for key, variables in filters.items()}
        rows = tuple(SimpleNamespace(
            modifier=row.modifier, side=row.side, added=row.added, checked=row.checked.get(),
            tolerance=row.tolerance.get(), bounds=(row.minimum.get(), row.maximum.get()), saved=row.saved_bounds,
            manual=row.manual_bounds, roll=row.roll, replaced=tuple(other.modifier.id for other in row.replaced),
            dropped=row.dropped)
            for row in self.filter_rows)
        return SimpleNamespace(
            rows=rows, ranges=ranges, tolerance=self.tolerance.get(), way=self.tolerance_way,
            loosened=self.loosened, base=self.base_choice.get(),
            rarity=self.rarity.get(), availability=self.availability.get(), listed=self.listed.get(),
            states={key: checked.get() for key, checked in self.state_filters.items()},
            open_sides={side: checked.get() for side, checked in self.open_filters.items()},
            corruptions=self.both_corruptions.get(), currency=self.currency,
            prices=(self.price_minimum.get(), self.price_maximum.get()), order=self.price_order.get(),
            free_slots=self.show_empty.get(), groups=(dict(self.group_shown), dict(self.group_checked)),
            mod_list=self.mod_list,
            pseudo_tab=self.pseudo_tab,
            league=self.league.get(), league_touched=self.league_touched)

    def _restore_search(self):
        """Write a handed search into the rows just built, before any of them is drawn."""
        state, self.handed = self.handed, None
        if state is None:
            return
        self.restoring = True
        try:
            for variable, value in ((self.tolerance, state.tolerance), (self.base_choice, state.base),
                                    (self.rarity, state.rarity), (self.availability, state.availability),
                                    (self.listed, state.listed), (self.both_corruptions, state.corruptions),
                                    (self.price_minimum, state.prices[0]), (self.price_maximum, state.prices[1]),
                                    (self.price_order, state.order), (self.show_empty, state.free_slots)):
                variable.set(value)
            self.tolerance_way, self.loosened = state.way, state.loosened
            self.currency, self.league_touched = state.currency, state.league_touched
            if self.league.get() != state.league:
                self.league.set(state.league)
            for key, values in state.ranges.items():
                for variable, value in zip(self.level_filters.get(key) or self.trait_filters.get(key) or (), values):
                    variable.set(value)
            for key, checked in state.states.items():
                if key in self.state_filters:
                    self.state_filters[key].set(checked)
            for side, checked in state.open_sides.items():
                if side in self.open_filters:
                    self.open_filters[side].set(checked)
            rows = {row.modifier.id: row for row in self.filter_rows}
            kept = [(self._restored_row(entry, rows), entry) for entry in state.rows]
            for row, entry in kept:
                if row is not None:
                    row.replaced = tuple(rows[ident] for ident in entry.replaced if ident in rows)
        finally:
            self.restoring = False

    def _restored_row(self, entry, rows):
        """The row of a handed one with its values, one added from the affix database made anew."""
        row = rows.get(entry.modifier.id)
        if row is None:
            if not entry.added:
                return None
            row = rows[entry.modifier.id] = self._new_controls(entry.modifier, side=entry.side, added=True)
        # The text as well: a view may name a defence at 20 % quality, and its bounds follow that value.
        row.modifier = entry.modifier
        row.updating = True
        try:
            row.checked.set(entry.checked)
            row.tolerance.set(entry.tolerance)
            row.minimum.set(entry.bounds[0])
            row.maximum.set(entry.bounds[1])
        finally:
            row.updating = False
        row.saved_bounds, row.manual_bounds, row.roll = entry.saved, entry.manual, entry.roll
        row.dropped = entry.dropped
        return row

    def _handed_state(self):
        """The search and how far it has come, for a view that goes on with it."""
        state = self._search_state()
        running = self.request_job is not None and self.flight is not None and self.flight_of == self.generation
        message = self.message.cget("text")
        state.found = self.handover()
        state.flight = self.flight if running else None
        state.auto = getattr(self, "auto_job", None) is not None
        # A search the check starts by itself has not started yet: the league list, a market price, the crafting card.
        state.due = self.open_search_waits or self.market_job is not None or self.waiting_search is not None
        state.waiting = self.waiting_search
        state.searched = getattr(self, "searched", self.trade_searched)
        state.message = "" if message == self._initial_message() else message
        state.mode, state.whatif, state.logged = self.mode, self.whatif, getattr(self, "_logged", None)
        state.home = state.switched_from = None
        state.every, state.every_seen = self.every_saved, self.every_seen
        state.turned = getattr(self, "turned", None)
        return state

    def _original_state(self):
        """What the detailed view opened beside a what-if goes on with: the item as it is, with its listings."""
        origin = self.whatif.origin
        state = origin.state
        for name in ("flight", "waiting", "whatif", "logged", "home", "switched_from", "every", "turned"):
            setattr(state, name, None)
        state.found = SimpleNamespace(criteria=origin.found_with, offers=tuple(offer for offer, _, _ in origin.offers),
                                      rates=origin.rates, cursor=None) if origin.found_with is not None else None
        state.auto, state.mode, state.message = False, self.mode, ""
        # Without listings of its own the original is searched, as before.
        state.due, state.searched = state.found is None, state.found is not None
        return state

    # ---- going on with it

    def _take_state(self, state):
        """Before the window is built: what the view this one replaces was at."""
        self.handed = state
        if state is None:
            return
        self.mode, self.mode_begun = state.mode, True
        self.group_shown, self.group_checked = map(dict, state.groups)
        self.mod_list, self.pseudo_tab = state.mod_list, state.pseudo_tab
        self.home, self.switched_from = state.home, state.switched_from
        if state.whatif is not None:
            self.whatif = state.whatif
        if state.logged is not None:
            self._logged = state.logged

    def take_on(self, state):
        """Go on where the view before stood: its listings, its running search, or the search it was about to start.
        Nothing is asked at GGG that the view before would not have asked."""
        self.turned = state.turned  # the other list finds the search it left (OwnLines)
        if state.every is not None:
            self.every_saved, self.every_seen = state.every, state.every_seen
            self._every_handed()
        if state.waiting is not None and self.mode == "craft":
            self.waiting_search = state.waiting
        elif state.found is not None and self._take_over(state.found):
            if state.message:
                self._status(state.message)
            self._usual_market()
            if state.flight is not None:
                self._join(state.flight)  # "Weitere Angebote anzeigen" on its way
        elif state.flight is not None:
            self._usual_market()
            self._join(state.flight)
        elif state.due:
            self.search_on_open(state.waiting.handover if state.waiting is not None else None)
        elif state.auto:
            self._search_offers(reason="Filter geändert, Ansicht sucht selbst")
        else:
            if hasattr(self, "searched"):
                self.searched = state.searched
            if self.market_quote is None and self.market_job is None:
                self._check_market(tries=self.MARKET_WAIT)
            if self.market_quote is None:
                if state.message:
                    self._status(state.message)
                self._offers_changed()
        self._finish_show()

    def _every_handed(self):
        """The choice before "Alle Mods" came along: a view without that button hands it on."""

    def _usual_market(self):
        """poe.ninja's price of a unique, if it is at hand."""
        if self.listing.unique and self.market_quote is None and self.market_job is None:
            self._check_market(tries=self.MARKET_WAIT)

    def _join(self, flight):
        """Wait for a search another view sent, as if this one had."""
        self.joined = flight
        try:
            self._search_offers(flight.cursor, flight.reason)
        finally:
            self.joined = None

    def _finish_show(self):
        if self.show_waits:
            self.show_waits = False
            self._show(self.parent.winfo_toplevel())

    # ---- the menu

    def _offers_views(self):
        """Whether the menu stands here: a copied item in a view of the options. Not in SSF mode, at the Well of Souls,
        for currency or an item still to be uncovered: they have a view of their own, whatever is chosen."""
        from poe2_price_views import VIEWS

        prefs = getattr(self.app, "prefs", None)
        return (self.VIEW in VIEWS and type(self) is VIEWS[self.VIEW][0] and bool(self.raw)
                and self.listing is not None and not veiled_sides(self.listing)
                and callable(getattr(self.app, "save_preferences", None)) and not ssf_mode(prefs))

    def _view_name(self, key=None):
        from poe2_price_views import view_choices

        return next((name for each, name, _ in view_choices(self.language) if each == (key or self.VIEW)), "")

    def _build_view_link(self, parent):
        """The menu's quiet word beside the league, a little lighter under the mouse."""
        quiet, lit = self.colors.muted, mix_color(self.colors.muted, self.colors.text, .6)
        link = self.view_link = self._label(parent, color=quiet, points=9)
        link.configure(cursor="hand2", takefocus=True)
        link.bind("<Enter>", lambda _event: link.configure(fg=lit))
        link.bind("<Leave>", lambda _event: link.configure(fg=quiet))
        for sequence in ("<Button-1>", "<Return>", "<space>"):
            link.bind(sequence, self._open_views)

    def _paint_view_link(self):
        """Shown while the item has views to choose from, as long as the line has room for its words."""
        link = self.view_link
        if link is None or not link.winfo_exists():
            return
        if not self._offers_views():
            link.pack_forget()
            return
        name, font = self._view_name(), tkfont.Font(font=link.cget("font"))
        image = self.brand.image
        room = self.brand_room - (image.width() + self.px(9) if image is not None else 0) - self.px(14)
        room -= self.league_dot.winfo_reqwidth() + self.px(5) + self.league_link.winfo_reqwidth()
        words = (f"{self.text('Ansicht', 'View')} {name} ▾", f"{name} ▾", "▾")
        text = next((each for each in words if font.measure(each) <= room), words[-1])
        if link.cget("text") != text:
            link.configure(text=text)
        if not link.winfo_manager():
            link.pack(side="left", padx=(self.px(14), 0))

    def _views_menu(self):
        from poe2_price_views import view_choices

        menu = PlanMenu(self.window, self.looks)
        choices = view_choices(self.language)
        for key, name, _description in choices:
            menu.add_command(label=name, command=lambda key=key: self._pick_view(key))
        menu.current = next((index for index, (key, *_) in enumerate(choices) if key == self.VIEW), None)
        return menu

    def _open_views(self, _event=None):
        self._hide_tip()
        link, menu = self.view_link, self._views_menu()
        self.views_menu = menu
        menu.tk_popup(link.winfo_rootx(), link.winfo_rooty() + link.winfo_height() + self.px(4))
        return "break"

    def _pick_view(self, key):
        """The view for this check and the next ones, as in the options."""
        prefs = getattr(self.app, "prefs", None) or {}
        if prefs.get(VIEW_PREF) != key:
            self.app.save_preferences(**{VIEW_PREF: key})
        return self.window if key == self.VIEW else self._switch_view(key)

    # ---- one window for the other

    def _switch_view(self, key):
        """The same check in another view, in this window's place. The new window shows complete before this one
        goes, so nothing flickers."""
        from poe2_price_views import VIEWS

        if self.retired or not self.window.winfo_exists():
            return None
        if getattr(self, "trial", None) is not None:
            self._back_to_original()
        if self.whatif is not None and key == "toast":
            # The notice has no room to say that the item is changed.
            self._whatif_original()
        state = self._handed_state()
        # A view beside the mouse or at the edge keeps in mind where the window was.
        state.home = self.home if self.VIEW in OWN_PLACE else self._spot()
        state.switched_from = self.VIEW
        self._retire()
        dialog = VIEWS[key][0](self.parent, self.listing, self.theme, self.language, self.plain_px, self.app, self.card,
                               guide=self.guide, gear=self.gear, checked=True, raw=self.raw, state=state)
        dialog.take_on(state)
        # Whoever opened this window finds the one in its place (open_trade_dialog).
        self.window.successor = dialog.window
        self.give_job = self.window.after(OVERLAP, lambda: self._give_way(dialog))
        return dialog.window

    def _spot(self):
        """Where the window's content stands, None before it shows. Its frame is measured on the way, for the window
        that takes the place (_place_content)."""
        self._frame_insets()
        if self.centered_at is not None:
            return tuple(self.centered_at)
        if not self.window.winfo_ismapped():
            return self.home
        return self.window.winfo_rootx(), self.window.winfo_rooty()

    def _retire(self):
        """Nothing happens in this window any more while the next one is built."""
        self.retired = True
        self._close_preview()
        self._hide_tip()
        self._stop_jobs()

    def _stop_jobs(self):
        for name in ("league_job", "request_job", "market_job", "limit_job", "leave_job", "hover_job", "rest_job",
                     "view_job", "auto_job", "timer_job", "restyle_job"):
            job = getattr(self, name, None)
            if job is not None:
                self.window.after_cancel(job)
                setattr(self, name, None)

    def _give_way(self, dialog, tries=OVERLAP_TRIES):
        """The old window goes once the new one is on screen and has the keyboard the menu was used with."""
        self.give_job = None
        window = dialog.window
        if window.winfo_exists() and not window.winfo_viewable() and tries:
            self.give_job = self.window.after(OVERLAP, lambda: self._give_way(dialog, tries - 1))
            return
        if self.TAKES_FOCUS and dialog.TAKES_FOCUS and window.winfo_exists():
            window.focus_force()
        self.window.destroy()
        if self.TAKES_FOCUS and not dialog.TAKES_FOCUS and callable(
                back := getattr(self.app, "price_keyboard_back", None)):
            back()  # the notice takes no keyboard: the game gets it back now, not once the notice has gone


def newest_window(window):
    """The window a price check stands in now, after its view was switched any number of times."""
    while isinstance(window, tk.Misc) and not window.winfo_exists() and getattr(window, "successor", None) is not None:
        window = window.successor
    return window
