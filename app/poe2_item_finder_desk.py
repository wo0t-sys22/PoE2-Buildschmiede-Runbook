"""The clicks and fields the Item-Finder and the small one in the price check share: both hold one Search (poe2_item_finder) in
self.search, draw it with FinderView on a Board, and every click puts another Search in its place.

What each window has of its own: market() gives (league, what currencies are worth there), saved_league() the league where the
market knows none yet, open_page(address) shows the Trade site.
"""

import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_atlas_looks import SAND_TEXT
from poe2_item_finder import ASKED, SIDES, number_text, read_number
from poe2_item_finder_board import WHEEL
from poe2_language import display_label, pair_text
from poe2_mod_icons import SIGNS, mod_sign
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color

MARKET_WAIT, MARKET_TRIES = 700, 45  # ms between looks at prices still on their way, and how many
PRICE_LETTERS = 12
ALL = 10_000  # scrolled so far: to the end


def heavy_writing(window, family):
    """(family, weight) of the writing that stands out: Segoe UI's Semibold where the system has one."""
    root, semi = window._root(), f"{family} Semibold"
    if "_font_families" not in root.__dict__:
        root._font_families = frozenset(tkfont.families(root))
    return (semi, "normal") if semi in root._font_families else (family, "bold")


class FinderDesk:
    """Goes before FinderView; the window has app, data, window, board, hint, palette, colors, family, heavy, inks and px."""

    def set_out(self, window):
        """Before anything is drawn: nothing open, nothing typed."""
        self.jobs = {}
        self.search = None
        self.adding = None  # the side whose list of modifiers is open, "" for "Ohne"
        self.editing = self.just_left = None  # ("least", side, id), ("total", key) or ("share",) whose number is being typed
        self.offered = None  # the number the field came with although the search has none there
        self.scrolled, self.held, self.lost, self.zone = {}, {}, {}, None
        self.league, self.rates, self.tries = "", {}, 0
        self.drawn, self.fields_at = None, {}
        self.find_text, self.price_text, self.edit_text = (tk.StringVar(window) for _ in range(3))
        self.filling = False

    # Helpers --------------------------------------------------------------------------------------------------------

    def say(self, german, english):
        return pair_text(german, english, self.language)

    def word(self, labels):
        return display_label(labels, self.language)

    def ink(self, size, heavy=False):
        """The writing of the page, in its pixels at 100 %."""
        key = size, heavy
        if key not in self.inks:
            family, weight = (self.heavy if heavy else (self.family, "normal"))
            self.inks[key] = family, -max(7, round(self.u(size))), weight
        return self.inks[key]

    def run(self, name, delay, work):
        """Runs work after a pause, in place of what waits under that name; the window's end calls all of it off."""
        self.stop(name)

        def begin():
            self.jobs.pop(name, None)
            work()

        self.jobs[name] = self.window.after(delay, begin)

    def stop(self, *names):
        for name in names or tuple(self.jobs):
            if name in self.jobs:
                self.window.after_cancel(self.jobs.pop(name))

    # Looks ----------------------------------------------------------------------------------------------------------

    def shades(self):
        """The page's colours out of the theme's: blue only for what is chosen, sand only for the main button."""
        shell, card, field, text, mix = self.palette.shell, self.palette.card, self.palette.field, self.palette.text, mix_color
        chosen, sand = self.palette.tones["selected"][0], self.palette.tones["primary"][0]
        no, no_text = "#3a2422", "#e9b9b1"
        return SimpleNamespace(
            shell=shell, card=card, field=field, text=text, lit=mix(field, text, .075), quiet=mix(text, card, .15),
            muted=mix(text, shell, .35), dim=mix(text, card, .62), dark=mix(shell, "#000000", .16), step=mix(field, text, .035),
            step_lit=card, press=mix(field, text, .17), sunk=mix(card, field, .45), bright="#ffffff", menu=mix(field, text, .075),
            menu_lit=mix(field, text, .16), thumb=mix(field, text, .19), chosen=chosen, chosen_lit=mix(chosen, text, .08),
            chosen_sub=mix(text, chosen, .2), no=no, no_text=no_text, no_mark=mix(no_text, no, .15), off=mix(field, text, .12),
            knob=mix(text, card, .25), sand=sand, sand_lit=mix(sand, "#ffffff", .1), sand_text=SAND_TEXT)

    def shade(self, color):
        """A sign's colour in a row that is not searched."""
        return mix_color(color, self.colors.sunk, .6)

    def sign_of(self, record):
        sign, color = mod_sign(record["lines"]["en"][0])
        if record["sign"] != sign:
            sign = record["sign"]
            color = next((color for _keys, name, color in SIGNS if name == sign), "#b9bcc2")
        return sign, color

    # Fields ---------------------------------------------------------------------------------------------------------

    def build_fields(self):
        """The fields for the price, for finding a modifier and for the number of a row or a chip."""
        self.price_field = self.field(self.price_text, self.price_tip)
        self.find_field = self.field(self.find_text, lambda: (
            self.say("Mod suchen", "Search a mod"), self.say("Ein Wort genügt, etwa „Leben“ oder „Resistance“.",
                                                             "A word is enough, such as “life” or “resistance”.")))
        self.edit_field = self.field(self.edit_text, lambda: (
            self.say("Mindestwert", "Least value"), self.say("Enter übernimmt die Zahl, leer heißt egal.",
                                                             "Enter takes the number, empty means any.")))
        for sequence in ("<Return>", "<KP_Enter>"):
            self.edit_field.bind(sequence, lambda _event: self.end_edit(entered=True) or "break")
            self.price_field.bind(sequence, lambda _event: self.board.focus_set() or "break")
        self.edit_field.bind("<FocusOut>", lambda _event: self.end_edit())
        watch(self.price_field, self.price_text, self.priced)
        watch(self.find_field, self.find_text, lambda *_: self.run("find", 40, self.found))
        for sequence in WHEEL:
            for widget in (self.board, self.price_field, self.find_field, self.edit_field):
                widget.bind(sequence, self.board.wheel)

    def field(self, variable, tip):
        """A field that lies on the page where the page has its place for it (fields_at)."""
        entry = tk.Entry(self.board, textvariable=variable, bd=0, highlightthickness=0, relief="flat", width=1,
                         fg=self.colors.text, insertbackground=self.colors.text, selectbackground=self.colors.chosen,
                         selectforeground=self.colors.text, insertwidth=max(1, self.px(1.4)))
        entry.spot = None
        self.explain(entry, str(entry), tip)
        return entry

    def explain(self, widget, key, tip):
        """The tooltip of a part that is a widget of its own."""
        def over(event):
            if key != self.hint.shown:
                title, text, *card = tip()
                self.hint.later(key, title, text, event.x_root, event.y_root, *card)
        for sequence in ("<Enter>", "<Motion>"):
            widget.bind(sequence, over, add="+")
        for sequence in ("<Leave>", "<ButtonPress-1>", "<Key>"):
            widget.bind(sequence, lambda _event: self.hint.hide(), add="+")

    def place_fields(self):
        for name, entry in (("price", self.price_field), ("find", self.find_field), ("edit", self.edit_field)):
            spot = self.fields_at.get(name)
            if spot is None:
                if entry.spot is not None:
                    entry.place_forget()
            elif spot != entry.spot:
                x, y, width, height, size, ground = spot
                entry.configure(font=self.ink(size, name != "find"), bg=ground, justify="center" if name == "edit" and
                                self.editing and self.editing[0] != "least" else "left")
                entry.place(x=round(x), y=round(y), width=max(1, round(width)), height=max(1, round(height)))
            entry.spot = spot
        color = self.colors.no_text if self.search and self.price_state() == "wrong" else self.colors.text if self.search and \
            self.search.unit else self.colors.dim
        if self.price_field.cget("fg") != color:
            self.price_field.configure(fg=color)

    # Prices ---------------------------------------------------------------------------------------------------------

    def load_rates(self):
        """What currencies are worth, for a limit over all of them; looked at again while the market still loads."""
        league, rates = self.market()
        if (league, rates) != (self.league, self.rates):
            before = self.price_state() if self.search else ""
            self.league, self.rates = league, rates
            if self.search and self.price_state() != before:
                self.draw()
        self.tries += 1
        if not rates and self.tries < MARKET_TRIES and getattr(self.app, "market", None) is not None:
            self.run("prices", MARKET_WAIT, self.load_rates)

    def show_price(self):
        """The search's price in its field."""
        self.filling = True
        try:
            self.price_text.set(self.search.most if self.search else "")
        finally:
            self.filling = False

    def priced(self, *_):
        """Something else stands in the price field: a number without a currency is one of Exalted Orbs."""
        if self.filling or self.search is None:
            return
        text = self.price_text.get()
        if len(text) > PRICE_LETTERS:
            self.price_text.set(text[:PRICE_LETTERS])
            return
        self.search = self.search.with_price(self.search.unit or ("exalted" if text.strip() else ""), text)
        self.draw()

    def type_price(self):
        self.price_field.focus_set()
        self.price_field.icursor("end")

    def pick_unit(self, unit):
        self.change(self.search.with_price(unit), self.lost)
        if unit and not self.search.most:
            self.type_price()

    # Scrolling and the pointer --------------------------------------------------------------------------------------

    def first(self, name, shown, count, place=None):
        """The first row a list shows; the first time so far down that `place` is seen."""
        if name not in self.scrolled and place is not None:
            self.scrolled[name] = 0 if place < shown else place - shown + 1 + (shown > 2 and place + 1 < count)
        self.scrolled[name] = first = max(0, min(self.scrolled.get(name, 0), count - shown))
        return first

    def scroll(self, name, shown, count, turn):
        before = self.scrolled.get(name, 0)
        self.scrolled[name] = max(0, min(before + turn, count - shown))
        if self.scrolled[name] != before:
            self.leave_field()
            self.draw()

    def pointer_in(self, zone):
        """The pointer has gone to another column (None: to none): what waited there is put in order."""
        self.zone = zone
        if any(side != zone for side in self.held):
            self.held = {side: lines for side, lines in self.held.items() if side == zone}
            if self.search is not None:
                self.draw()

    # Modifiers ------------------------------------------------------------------------------------------------------

    def change(self, search, lost=None):
        """Another state of the search. lost: {side: modifiers that did not come along}."""
        self.search, self.lost = search, lost or {}
        self.draw()

    @staticmethod
    def by_side(old, gone):
        """{side: those modifiers of the old search the new one does not have}."""
        found = {}
        for mod in gone:
            side = next((side for side in SIDES if old.pick(side, mod)), "")
            found.setdefault(side, []).append(mod)
        return {side: tuple(mods) for side, mods in found.items()}

    def hold(self, side):
        """While the pointer is in the column no row jumps away from below it."""
        if self.zone == side and side not in self.held:
            self.held[side] = self.lines_of(side)

    def toggle_must(self, side, mod):
        self.hold(side)
        self.change(self.search.toggle_must(side, mod))

    def remove(self, side, mod):
        self.hold(side)
        self.change(self.search.remove(side, mod))

    def step(self, side, turn):
        self.change(self.search.step(side, turn))

    def drop_total(self, key):
        self.change(self.search.set_total(key, None))

    def drop_share(self):
        self.change(self.search.with_share(None))

    def pick_rarity(self, rarity):
        """Rare, Magic or Normal. A white base has no modifiers to add."""
        self.held = {}
        for side in SIDES:
            self.scrolled.pop(side, None)
        search = self.search.with_rarity(rarity)
        if search.plain and self.adding:
            self.adding = None
        self.change(search)

    def ask(self, what, least):
        """The least item level, rune sockets or quality; None for any."""
        self.change(getattr(self.search, f"with_{what}")(least), self.lost)

    def add_to(self, side):
        """The list of "+ Mod" for a side, "" for "Ohne"; the same button closes it."""
        if self.adding == side:
            self.close_list()
            return
        self.adding, self.choosing = side, False
        self.scrolled.pop("offers", None)
        self.find_text.set("")
        self.draw()
        self.find_field.focus_set()

    def close_list(self):
        self.adding = None
        self.board.focus_set()
        self.draw()

    def focus_find(self, _event=None):
        if self.adding is not None:
            self.find_field.focus_set()
            self.find_field.selection_range(0, "end")
        return "break"

    def offers(self):
        return self.search.offers(self.adding, self.find_text.get())

    def found(self):
        if self.adding is not None and self.search is not None:
            self.scrolled.pop("offers", None)
            self.draw()

    def take(self, side, mod):
        """A modifier out of the list; the list stays open for the next one."""
        self.scrolled[side or "without"] = ALL
        if self.search.plain:
            self.adding = None  # "Corrupted" was all the list had for a base without modifiers
        self.change(self.search.add(side, mod) if side else self.search.exclude(mod))

    # Numbers --------------------------------------------------------------------------------------------------------

    def edit(self, *what):
        """The number of a row, a total, the share or one of ASKED becomes a field. A row without one is offered the own
        item's."""
        if what == self.just_left:  # the click that ended it
            self.just_left = None
            return
        self.end_edit()
        self.offered = None
        if what[0] == "least":
            text = self.search.least_typed(what[1], what[2], self.language)
            if not text and (own := self.search.own_typed(what[2], self.language)):
                text = self.offered = own
        elif what[0] in ASKED:
            text = str(getattr(self.search, what[0]) or "")
        else:
            text = number_text(self.search.share if what[0] == "share" else dict(self.search.totals)[what[1]], self.language)
        self.edit_text.set(text)
        self.editing = what
        self.draw()
        self.edit_field.focus_set()
        self.edit_field.selection_range(0, "end")
        self.edit_field.icursor("end")

    def end_edit(self, keep=True, entered=False):
        """The field goes; what stands in it counts where it is a number. entered: with the Enter key. The number offered
        counts only then: a row one has merely looked at gets no least roll by the click beside it."""
        what, self.editing = self.editing, None
        if what is None:
            return
        search = self.search
        if self.offered is not None and self.edit_text.get() == self.offered and not entered:
            keep = False
        if keep and search is not None:
            try:
                number = read_number(self.edit_text.get())
            except ValueError:
                pass
            else:
                if what[0] == "total":
                    search = search.set_total(what[1], number)
                elif what[0] == "share":
                    search = search.with_share(number)
                elif what[0] in ASKED:
                    search = getattr(search, f"with_{what[0]}")(number)
                elif search.pick(what[1], what[2]) is not None:
                    search = search.set_least(what[1], what[2], number)
        self.search = search
        self.draw()
        self.board.focus_set()

    def leave_field(self):
        """Before a click on the page."""
        self.just_left = self.editing
        self.end_edit()
        self.board.focus_set()

    # The Trade site -------------------------------------------------------------------------------------------------

    def show_listings(self):
        """Opens the search on the Trade site. The Runbook itself asks GGG for nothing."""
        self.leave_field()
        try:
            address = self.search.url(self.league or self.saved_league(), self.rates)
        except ValueError:
            self.type_price()  # the only thing one can type wrong
            return
        self.open_page(address)
