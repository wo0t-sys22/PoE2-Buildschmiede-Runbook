"""The Item-Finder as a large window: pick the item and its kind, get good modifiers, open the Trade site (Fabi, 28.12.2026).

"Der Finder muss sich selbst erklären können": every part says on its own what a click does, the switch "Muss" stands in
every row, and the i in the head shows the three steps. The search and its words are poe2_item_finder's, the drawing is
poe2_item_finder_view's. The window sends nothing to GGG: "Angebote zeigen" opens the Trade site with the search.
"""

from functools import partial
import tkinter as tk
from tkinter import ttk
import webbrowser

from poe2_atlas_looks import linespace
from poe2_build_import_interface_controls import Notice, Pill, PlanLooks
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_item_finder import (CLASSIC, SAVED_PREF, SIDES, WEIGHTED, finder_data, forgotten, is_saved, open_slot, pack, remembered,
                              saved_searches)
from poe2_item_finder_board import Board
from poe2_item_finder_desk import FinderDesk, heavy_writing
from poe2_item_finder_view import FinderView
from poe2_language import display_label
from poe2_mod_icons import mod_sign, sign_icon
from poe2_overlay_controls import bind_own, brand_title
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc
from poe2_sheet import REST, HeadBar, KeptPlace, ModeTrack, RoundHint, window_rests
from poe2_tool_dock import is_docked, tool_window
from poe2_trade_panel import open_beside
from poe2_trade_site import trade_site_url

TITLE = "Item-Finder", "Item-Finder", "Item Finder"
SCALE_STEP = .02  # a docked window that changes less keeps its size of writing
LEAST_SCALE = .6


class FinderHint(RoundHint):
    """The tooltip of the window; with card {"steps": rows} "So geht's"."""

    def _card(self, sheet, width, title, text, card):
        if "steps" not in card:
            return super()._card(sheet, width, title, text, card)
        px, colors = sheet.px, self.owner.colors
        y = sheet.words(0, 0, title, 14, "bold") + px(10)
        for number, (name, line, rows) in enumerate(card["steps"], 1):
            sheet.paint.disc(px(13), y + px(13), px(26), mix_color(sheet.ground, colors.text, .12), over=sheet.ground)
            sheet.words(px(13), y + px(3), str(number), 11, "bold", align="center")
            y = sheet.words(px(38), y + px(2), name, 12, "bold", width=width - px(38)) + px(1)
            if line:
                y = sheet.words(px(38), y, line, 10.5, fill=mix_color(colors.text, sheet.ground, .2), width=width - px(38))
            for fill, ink, sign, color, left, right in rows:
                y += px(5)
                high = px(32)
                sheet.paint.box(px(38), y, width, y + high, px(9), fill, over=sheet.ground)
                sheet.paint.image(sign_icon(sheet, sign, px(17), color), px(56), y + high / 2)
                for place, words, size, weight, align in ((px(74), left, 10.5, "bold", "left"),
                                                          (width - px(11), right, 10, "normal", "right")):
                    sheet.words(place, y + (high - sheet_line(sheet, size, weight)) / 2, words, size, weight, fill=ink, align=align)
                y += high
            y += px(12)
        return y - px(12)


def sheet_line(sheet, size, weight):
    """The height Sheet.words gives a line."""
    return round(linespace(sheet, sheet.font(size, weight)) * 1.1)


class ItemFinder(KeptPlace, FinderDesk, FinderView):
    """app: the Runbook."""
    place_key = "item_finder_window"
    first_size, least_size = (1180, 740), (1180, 700)

    def __init__(self, app):
        self.app = app
        self.load_place()
        self.data = finder_data()
        self.kind = self.own_kind = WEIGHTED if self.saved.get("kind") == WEIGHTED else CLASSIC
        self.slot = ""
        self.open_left = self.saved.get("open") is True  # the bases as large tiles instead of the narrow list
        self.choosing = self.menu = False  # the bases of a kind, the templates
        self.slim, self.menu_at = False, (0, 0)
        self.window = tool_window(app)
        self.window.withdraw()  # it comes with its first page
        self.set_out(self.window)  # without a search: the start page
        self.hint = FinderHint(self)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh_saved()
        self.dress()
        self.place()
        self.build()
        self.window.bind("<Escape>", self.escape)
        for sequence in ("<Control-f>", "<Control-F>"):
            self.window.bind(sequence, self.focus_find)
        for sequence in ("<Control-v>", "<Control-V>"):
            self.window.bind(sequence, self.paste_shortcut)
        bind_own(self.window, "<Configure>", self.moved)
        bind_own(self.window, "<Destroy>", self.gone)
        self.window.update_idletasks()
        self.window.deiconify()
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)
        self.run("prices", 1, self.load_rates)

    # Helpers --------------------------------------------------------------------------------------------------------------

    def font(self, size=10, weight="normal"):
        """The same in points at 100 %, for the building blocks of the large windows."""
        return self.family, -max(8, round(size * 4 / 3 * self.scale)), weight

    def gone(self):
        self.stop()
        self.hint.hide()

    def close(self):
        self.remember_place()
        self.window.destroy()
        if getattr(self.app, "item_finder", None) is self:
            self.app.item_finder = None

    def kept_choices(self):
        return {"open": self.open_left, "kind": self.own_kind}  # not the kind of a search that was opened

    def escape(self, _event=None):
        """Closes what is open on the page, then the search, then the window."""
        self.hint.hide()
        if self.editing:
            self.end_edit(keep=False)
        elif self.menu:
            self.close_menu()
        elif self.adding is not None and self.search is not None:
            self.close_list()
        elif self.choosing and self.search is not None:
            self.stop_choosing()
        elif self.search is not None:
            self.back()
        else:
            self.close()
        return "break"

    # Looks ------------------------------------------------------------------------------------------------------------------

    def style_key(self):
        return self.app.language, repr(self.app.theme), chrome_family(self.app), chrome_family(self.app, heading=True), \
            text_share(self.app)

    def wanted_scale(self):
        """How large the page is: as the options say, but no larger than it fits on the screen or into its tab."""
        window = self.window
        dots = max(1.0, window.winfo_fpixels("1i") / 96)
        wanted = dots * text_share(self.app)
        if is_docked(window):
            place = window.guide.window
            width, height = window.winfo_width(), window.winfo_height()
            if width <= 1 or height <= 1:
                width, height = place.winfo_width(), place.winfo_height() - round(140 * dots)
            wide, high = self.least_size[0], self.least_size[1] - 54
        else:
            native, area = getattr(self.app, "native", None), None
            if native is not None and hasattr(native, "work_area"):
                try:
                    area = native.work_area(point=self.saved_corner())
                except (OSError, TypeError, ValueError):
                    area = None
            left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
            width, height = right - left - 16, bottom - top - 16
            wide, high = self.first_size
        if width <= 1 or height <= 1:
            return dots, wanted
        return dots, max(LEAST_SCALE, min(wanted, width / wide, height / high))

    def saved_corner(self):
        spot = self.saved.get("place")
        if isinstance(spot, list) and len(spot) == 4 and all(type(value) is int for value in spot):
            return spot[0] + spot[2] // 2, spot[1] + spot[3] // 2
        return self.app.root.winfo_rootx() + 1, self.app.root.winfo_rooty() + 1

    def dress(self):
        """Language, colours and fonts of the Runbook as they are now."""
        app = self.app
        self.styled, self.language = self.style_key(), app.language
        self.palette, self.family = plan_palette(schmiedeplan_theme(app.theme)), chrome_family(app)
        dots, self.scale = self.wanted_scale()
        self.looks = PlanLooks.of(self.window, self.palette, self.family, self.scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=round(self.scale / dots, 3))
        self.px, self.inks = self.looks.px, {}
        self.heavy = heavy_writing(self.window, self.family)
        self.colors = self.shades()
        self.window.title(brand_title(display_label(TITLE, self.language)))
        self.window.configure(bg=self.palette.shell)

    def restyle(self):
        """Follows another language, theme or size of the writing; the search stays."""
        if self.window.winfo_exists() and self.styled != self.style_key():
            self.rebuild()

    def rebuild(self):
        self.hint.hide()
        self.leave_field()
        self.stop("size", "fit")
        self.content.destroy()
        self.drawn = None
        self.dress()
        self.build()
        if self.scale and not is_docked(self.window):
            self.window.minsize(*(min(self.px(least), now) for least, now in zip(self.least_size, (
                self.window.winfo_width(), self.window.winfo_height()))))
        self.looks.dress(self.window, caption=self.palette.bar)

    def moved(self):
        self.run("place", 600, self.remember_place)
        if is_docked(self.window):
            self.run("fit", 150, self.fit)

    def fit(self):
        """A tab of the second monitor has the size the HUD gives it: the page follows."""
        if abs(self.wanted_scale()[1] / self.scale - 1) > SCALE_STEP:
            self.rebuild()

    def build(self):
        colors, px = self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        bar = self.bar = HeadBar(content, self, display_label(TITLE, self.language))
        self.brand, self.close_mark = bar.brand, bar.close_mark
        if self.close_mark is not None:
            self.explain(self.close_mark, "close", lambda: (self.say("Schließen", "Close"), self.say(
                "Klick: Der Item-Finder geht zu. Gemerktes bleibt.", "Click: closes the Item-Finder. What you saved stays.")))
        self.track = ModeTrack(bar, self, ((CLASSIC, self.say("Klassische Suche", "Classic search")), (WEIGHTED, "Weighted Sum")),
                               self.set_kind, ground=colors.bar)
        self.track.frame.pack(side="right")
        for kind, pill in self.track.pills.items():
            self.explain(pill.button, f"kind:{kind}", partial(self.kind_tip, kind))
        self.track.show(self.kind)
        size = px(30)
        self.info = tk.Label(bar, image=disc(bar, size, colors.field), text="i", compound="center", bg=colors.bar, fg=colors.text,
                             font=("Georgia", -round(size * .55), "bold italic"), bd=0, padx=0, pady=0, cursor="question_arrow")
        self.info.picture = self.info.cget("image")
        self.info.pack(side="right", padx=(0, px(12)))
        self.explain(self.info, "how", self.how)
        # On both pages, as in the crafting window.
        self.importer = Pill(bar, self.say("Item importieren", "Import item"), self.import_item, looks=self.looks, size=12,
                             padx=14, pady=5, ground=colors.bar)
        self.importer.pack(side="right", padx=(0, px(12)))
        self.explain(self.importer.button, "import", self.import_tip)
        self.notice = Notice(content, self.looks)
        self.board = Board(content, self, colors.shell)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Configure>", self.sized)
        self.build_fields()
        self.show_price()

    def sized(self, event):
        if (event.width, event.height) == self.drawn:
            return
        if self.drawn is None or window_rests(self.board):
            self.stop("size")
            self.draw(event.width, event.height)
        else:
            self.run("size", REST, self.draw)

    # "So geht's" ------------------------------------------------------------------------------------------------------------

    def how(self):
        colors, name = self.colors, partial(self.example)
        rows = ((colors.chosen, colors.text, *name("life"), self.say("Muss drauf sein", "Has to be there")),
                (colors.press, colors.text, *name("fire"), self.say("Zählt mit", "Counts along")),
                (colors.no, colors.no_text, *name("accuracy"), self.say("Darf nicht drauf sein", "Must not be there")))
        return self.say("So geht’s", "How it works"), "", {"steps": (
            (self.say("Item und Art wählen", "Pick the item and its kind"),
             self.say("Gute Mods stehen dann schon drin.", "Good mods are already in it then."), ()),
            (self.say("Mods anpassen", "Adjust the mods"), self.say(
                "Der Schalter „Muss“ in jeder Zeile macht einen Mod zur Pflicht.",
                "The switch “Must” in every row makes a mod required."), rows),
            (self.say("Preis setzen", "Set the price"),
             self.say("„Angebote zeigen“ öffnet dann die Trade-Seite.", "“Show listings” then opens the Trade site."), ()))}

    def example(self, kind):
        """(sign, its colour, name) of a modifier everyone knows."""
        words = {"life": "# to maximum Life", "fire": "#% to Fire Resistance", "accuracy": "# to Accuracy Rating"}[kind]
        for mod, record in self.data.mods.items():
            if record["lines"]["en"][0].lstrip("+") == words:
                return (*self.sign_of(record), self.data.mod_name(mod, self.language))
        return (*mod_sign(words), words.lstrip("#% to"))

    def turn_chips(self, count):
        """The next "Ohne" of a row too short for all of them, the first after the last."""
        self.scrolled["without"] = (self.scrolled.get("without", 0) + 1) % count
        self.draw()

    # The page: which one ------------------------------------------------------------------------------------------------------------

    def refresh_saved(self):
        self.saved_rows = saved_searches(self.data, self.app.prefs)

    def show(self, search, slot, lost=None):
        """A search in the window, from the start page. lost: {side: what of an item no modifier stands for}."""
        self.slot, self.choosing, self.menu, self.adding, self.editing = slot, False, False, None, None
        self.scrolled, self.held, self.lost = {}, {}, lost or {}
        self.search = search
        self.show_price()
        self.draw()

    def open(self, slot):
        self.show(open_slot(self.data, slot, self.kind), slot)

    def reopen(self, search, lost=None):
        """A saved search, or the one of an item, from its price check or imported: with the league it has now."""
        self.leave_field()
        self.hint.hide()
        self.notice.hide()  # what the last import said is no word about this search
        self.league, self.tries = None, 0
        self.load_rates()
        self.kind = search.kind
        self.track.show(self.kind)
        slot = search.slot
        if slot not in self.data.slots or search.entry not in self.data.slots[slot]["rail"]:
            slot = next(name for name, row in self.data.slots.items() if search.entry in row["rail"])
        self.show(search, slot, lost)

    # An item from the game

    def import_item(self):
        """The item in the clipboard as a search, as its price check hands it over. Without one the page stays as it is."""
        from poe2_item_finder_import import NoSearch, copied_search

        self.hint.hide()
        try:
            text = self.window.clipboard_get()
        except tk.TclError:  # empty, or a picture
            text = ""
        try:
            own = copied_search(self.app, text)
        except NoSearch as problem:
            self.notify(self.import_problem(str(problem)))
            return
        search = own.search
        if search.plain or not any(search.picks(side) for side in SIDES):  # nothing to compare by
            search = search.with_kind(self.own_kind)
        self.reopen(search, own.lost)

    def paste_shortcut(self, event):
        # Ctrl+V in a text field pastes there as always.
        if isinstance(event.widget, (tk.Entry, ttk.Entry)):
            return None
        self.import_item()
        return "break"

    def notify(self, text):
        """Right below the button that was clicked, for a few seconds. Its tooltip waits until the pointer comes again."""
        px, button = self.px, self.importer
        self.hint.shown = "import"
        self.notice.label.configure(wraplength=px(320))
        self.notice.show(text, 6)
        self.notice.card.place(relx=0, rely=0, anchor="n", x=button.winfo_x() + button.winfo_width() // 2,
                               y=self.bar.winfo_height() + px(2))

    def import_tip(self):
        return self.say("Item importieren", "Import item"), self.say(
            "Fahre im Spiel über ein Item und drücke Strg+C. Dann klick hier oder drücke Strg+V.\n"
            "Seine Mods stehen dann als Suche da, wie aus dem Preis-Check. Gemerktes bleibt.",
            "Hover an item in the game and press Ctrl+C. Then click here or press Ctrl+V.\n"
            "Its mods are a search then, as from the price check. What you saved stays.")

    def import_problem(self, code):
        if code == "empty":
            return self.say("In der Zwischenablage ist kein Item. Fahre im Spiel über das Item, drücke Strg+C und klick dann hier.",
                            "There is no item in the clipboard. Hover the item in the game, press Ctrl+C, then click here.")
        if code == "unique":
            return self.say("Uniques sucht der Item-Finder nicht. Was es wert ist, zeigt der Preis-Check.",
                            "The Item-Finder does not look for uniques. The price check shows what it is worth.")
        return self.say("Dieses Item kennt der Item-Finder nicht. Was er kennt, zeigt seine Startseite.",
                        "The Item-Finder does not know this item. Its start page shows what it knows.")

    def back(self):
        """The start page."""
        self.leave_field()
        self.search, self.held, self.zone = None, {}, None
        self.menu = self.choosing = False
        self.adding = None
        self.scrolled = {}
        self.refresh_saved()
        self.show_price()
        self.board.focus_set()
        self.draw()

    def set_kind(self, kind):
        self.hint.hide()
        self.leave_field()
        self.kind = self.own_kind = kind
        self.track.show(kind)
        self.run("place", 600, self.remember_place)
        if self.search is not None:
            self.change(self.search.with_kind(kind), self.lost)

    def toggle_left(self):
        self.open_left = not self.open_left
        for name in [name for name in self.scrolled if name.startswith(("rail", "tiles"))]:
            del self.scrolled[name]
        self.run("place", 600, self.remember_place)
        self.draw()

    def pick_entry(self, entry):
        old = self.search
        search, gone = old.switch(entry)
        self.held = {}
        for side in SIDES:
            self.scrolled.pop(side, None)
        self.change(search, self.by_side(old, gone))

    def choose_base(self):
        if self.choosing:
            self.stop_choosing()
            return
        self.choosing, self.adding = True, None
        self.scrolled.pop(f"bases:{self.search.entry}", None)
        self.draw()

    def stop_choosing(self):
        self.choosing = False
        self.draw()

    def pick_base(self, base):
        old = self.search
        search = old.with_base(base)
        self.choosing, self.held = False, {}
        self.change(search, self.by_side(old, search.gone_since(old)))

    # Templates, saving

    def toggle_menu(self):
        self.menu = not self.menu
        self.scrolled.pop("menu", None)
        self.draw()

    def close_menu(self):
        self.menu = False
        self.draw()

    def pick_template(self, name):
        self.menu, self.held = False, {}
        for side in SIDES:
            self.scrolled.pop(side, None)
        self.change(self.search.with_template(name))

    def clear(self):
        self.held = {}
        self.change(self.search.cleared())

    def is_saved(self):
        return is_saved(self.app.prefs, self.search)

    def _save(self, records):
        self.app.save_preferences(**{SAVED_PREF: records})
        self.refresh_saved()
        self.draw()

    def toggle_saved(self):
        self._save(forgotten(self.app.prefs, pack(self.search)) if self.is_saved() else remembered(self.app.prefs, self.search))

    def forget(self, record):
        self._save(forgotten(self.app.prefs, record))

    # Modifiers

    def allow(self, mod):
        self.change(self.search.include(mod))

    def toggle_snipe(self):
        self.held = {}
        self.change(self.search.with_snipe(not self.search.snipe))

    # The Trade site --------------------------------------------------------------------------------------------------------------------

    def market(self):
        from poe2_affinity_ui import trade_rates

        return trade_rates(self.app)

    def saved_league(self):
        from poe2_device_strip import trade_league

        return trade_league(self.app)

    def open_page(self, address):
        """Beside the window; with Snipe Mode in the player's own browser, where its live search can run for hours."""
        if self.search.snipe or not open_beside(self, address):
            self._open_browser(address)

    def _open_browser(self, uri):
        try:
            return webbrowser.open(trade_site_url(uri, self.app))
        except webbrowser.Error:
            return False

