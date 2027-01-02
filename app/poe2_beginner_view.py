"""The HUD of "Ich bin neu in PoE 2" (Fabi, 22.12.2026, L304, draft C of Doku/Entwurf-Einsteiger-Modus): one search row
and three questions instead of the tabs. The area page says the next step alone; a click into the search shows everything
at a glance, with switches for what starts switched off; what one types finds things to do, options and the Lexicon.
The words are in poe2_beginner, the parts of the pages in poe2_build_choice_ui. The vertical HUD keeps its icon bar."""

from __future__ import annotations

import tkinter as tk
from functools import partial
from pathlib import Path
from tkinter import ttk

from plattform import IS_WINDOWS
from poe2_build_art import item_art_ref
from poe2_build_choice_ui import LEVELS, PageParts, build_picture, guide_title, spaced
from poe2_beginner import (ACTIONS, CHECK_ITEM, SWITCHED, TILES, find_actions, find_option_pages, find_switched)
from poe2_experience import EXTRAS
from poe2_hideout_view import MARKET_ART, currency_art
from poe2_hotkeys import HIDEOUT_ACTION, display_hotkey, price_key
from poe2_hud_icons import hud_icon
from poe2_language import display_label
from poe2_overlay_base import HUD_ICON_ART, SUCCESS
from poe2_overlay_controls import FlowRow, RoundedSurface, set_command, smooth_image, square_corners
from poe2_overlay_lookup import make
from poe2_overlay_theme_art import mix_color
from poe2_round_art import RoundPill, check_box_image, disc_icon, photo_disc
from poe2_settings_catalog import PAGES, SETTINGS_TABS
from poe2_settings_rules import LEVEL_NEEDS, blocked, still_counts
from poe2_ssf import ssf_mode
from poe2_wayfinder import WAYFINDER_QUESTIONS

# The pages of the search that only this HUD has, beside the ones every level knows.
PAGES_OF_ITS_OWN = {"worth": ("Was ist das wert?", "Was ist das wert?", "What is it worth?"), "help": ACTIONS["help"].names}
SEARCH_PLACEHOLDER = ("Runbook durchsuchen", "Suchen"), ("Search Runbook", "Search")  # outside the beginner's view
PLACEHOLDER = (("Was suchst du?", "Suchen"), ("What are you looking for?", "Search"))  # whole and for a narrow HUD
# (two lines in German, two lines in English) of each question.
QUESTIONS = {
    "area": (("Wo muss", "ich hin?"), ("Where do", "I go?")),
    "build": (("Welcher", "Build passt?"), ("Which build", "fits me?")),
    "open": (("Mein", "Build"), ("My", "build")),
    "worth": (("Was ist", "das wert?"), ("What is", "it worth?")),
}
QUESTION_GAP = 7  # between a question's picture and its words
AREA_ART = "topics/area-jungle-ruins.webp"
TEXT = {
    "back": ("Zurück", "Back"),
    "all": ("Alles auf einen Blick", "Everything at a glance"),
    "off": ("Noch ausgeschaltet", "Not turned on yet"),
    "on": ("Eingeschaltet", "Turned on"),
    "nothing": ("Nichts gefunden", "Nothing found"),
    "switches": ("Ein Klick auf die Zeile öffnet es einmal. Der Schalter zeigt es immer.",
                 "Click the line to open it once. The switch keeps it visible."),
    "now": ("Jetzt", "Now"),
    "done": ("Erledigt", "Done"),
    "undo": ("Letzte Aufgabe", "Last task"),
    "other": ("Andere Aufgabe", "Other task"),
    "more": ("Mehr zum Gebiet", "More about this area"),
    "more_note": ("Route, Tipps, Bossguide", "Route, tips, boss guide"),
    "options": ("Optionen", "Settings"),
    "set_key": ("Taste wählen", "Choose a key"),
    "change": ("Wechseln", "Change"),
    "close": ("Schließen", "Close"),
    "phase": ("Phase wählen", "Choose a phase"),
    "hide": ("{} ausschalten", "Turn off {}"),
}


# The round pictures of the overview's tiles (Fabi, 25.12.2026): one of the packs, or a photo of the Runbook.
TILE_ART = {"builds": HUD_ICON_ART["market_uncut"][0], "bosses": Path("bosses") / "vorrik-the-infernal-engineer.png",
            "skills": HUD_ICON_ART["filter_skill"][0], "items": item_art_ref("Layered Vest"),
            "endgame": "topics/waystones.webp", "tools": "topics/reforging-hammer.png",
            "help": "topics/runbook-brand.png", "options": "topics/atlas-tree-button.png"}


def tile_picture(master, key, size, color, ground):
    art = TILE_ART[key]
    if isinstance(art, Path):
        if (photo := photo_disc(master, Path(__file__).with_name("images") / art, size)) is not None:
            return photo
        art = None
    return disc_icon(master, size, art=art, glyph=ACTIONS[key].glyph, color=color, ground=ground)


def _spread(column, columns, gap):
    """The room beside a tile of an even row: every column gets the same share, so all tiles are equally wide."""
    return gap * column // columns, gap - gap * (column + 1) // columns


class Parts(PageParts):
    """The parts with more air and larger pictures: these pages hold little."""

    def card(self, parent=None):
        shell = super().card(parent)
        shell.set_inset(self.px(7), exact=True)
        return shell

    def link_row(self, *args, points=33, **options):
        return super().link_row(*args, points=points, **options)


def _wrapped(label):
    label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width)), add="+")
    return label


class Question:
    """One of the three questions: a round pill with a picture and two short lines, blue while its page is open."""

    def __init__(self, bar, name, lines, art, action):
        self.name, self.lines, self.art, self.window = name, lines, art, bar.window
        theme, px = self.window.theme, self.window.layout.px
        self.shell = RoundedSurface(bar.row, bg=self.window.hud_bg, fill=theme.control, border="", radius=px(27),
                                    border_inset=0)
        self.shell.set_inset(px(8), exact=True)
        self.button = tk.Button(self.shell.body, text="\n".join(lines), command=action, bd=0, relief="flat",
                                overrelief="flat", highlightthickness=0, highlightcolor=theme.text, padx=0, pady=0,
                                fg=theme.text, activeforeground=theme.text, width=1, takefocus=True, cursor="hand2")
        self.button.pack(fill="both", expand=True)
        self.shell.activate(self.button)
        self.window._rest_button(self.button)
        self.chosen = None
        self.choose(False)

    def choose(self, chosen):
        if chosen == self.chosen:
            return
        self.chosen = chosen
        theme = self.window.theme
        # Solid, unlike the cards: a see-through button would let the click through to the game.
        fill = theme.active if chosen else theme.control
        self.shell.set_colors(fill=fill)
        self.button.configure(bg=fill, activebackground=mix_color(fill, theme.text, .07))

    def draw(self, font, size):
        """The lines in the given type beside a picture of `size` pixels, alone in the middle without one."""
        theme, px = self.window.theme, self.window.layout.px
        if size:
            ref, zoom = self.art if isinstance(self.art, tuple) else (self.art, 0)
            disc = disc_icon(self.button, min(108, size), art=ref or None, glyph="build", color=theme.text,
                             ground=mix_color(theme.control, "#000000", .3), zoom=zoom)
            self.button.image = spaced(self.button, disc, px(QUESTION_GAP))
        self.button.configure(font=font, image=self.button.image if size else "", compound="left" if size else "none",
                              anchor="w" if size else "center", justify="left" if size else "center", width=1)


class QuestionBar:
    """The three questions side by side and, below them, a tile for every function that was switched on."""

    def __init__(self, window):
        self.window = window
        self.frame = tk.Frame(window.shell, bg=window.hud_bg)
        self.row = self.tiles = self.key = None
        self.questions, self.extras, self.layout = {}, {}, None

    def sync(self):
        window = self.window
        if not window.questions_shown:
            if self.frame.winfo_manager():
                self.frame.grid_remove()
            return
        key = (window.questions_key(), window.theme, window.hud_bg, window.app.font_style, window.layout.dpi,
               window.layout.scale, window.layout.text_size, window.layout.content_scale, window.display_language)
        fresh = key != self.key
        if fresh:
            self.key = key
            self._build()
        chosen = window.chosen_question
        for name, question in self.questions.items():
            question.choose(name == chosen)
        if fresh or not self.frame.winfo_manager():
            self.frame.grid(row=3, column=0, sticky="ew", pady=(0, window.layout.px(2)))

    def _build(self):
        window, px = self.window, self.window.layout.px
        for child in self.frame.winfo_children():
            child.destroy()
        self.frame.configure(bg=window.hud_bg)
        self.questions, self.extras, self.layout = {}, {}, None
        self.row = tk.Frame(self.frame, bg=window.hud_bg)
        self.row.pack(fill="x", pady=(0, px(6)))
        for name, lines, art, action in window.question_rows():
            question = self.questions[name] = Question(self, name, lines, art, action)
            column = len(self.questions) - 1
            self.row.columnconfigure(column, weight=1, uniform="questions")
        for column, question in enumerate(self.questions.values()):
            question.shell.grid(row=0, column=column, sticky="nsew", padx=_spread(column, len(self.questions), px(6)))
        self.row.bind("<Configure>", self._fit)
        shown = window.shown_extras()
        if shown:
            self._extras(shown)

    def _fit(self, event):
        """The largest type that keeps every line whole, with the pictures as long as they leave it 9 points."""
        window, px = self.window, self.window.layout.px
        count = len(self.questions)
        if event.width <= 1 or not count:
            return
        room = (event.width - px(6) * (count - 1)) // count - 2 * px(8) - 4
        # Of every question, so the type stays as it is when a build opens.
        lines = [line for texts in QUESTIONS.values() for line in texts[window.display_language == "en"]]
        size = min(108, window._icon_pixels(32))
        fonts = [window.ui_font(points, "bold") for points in (11, 10, 9, 8, 7)]
        fitting = [(font, picture) for picture, types in ((size, fonts[:3]), (0, fonts)) for font in types
                   if max(map(font.measure, lines)) + (picture + px(QUESTION_GAP) if picture else 0) <= room]
        layout = fitting[0] if fitting else (fonts[-1], 0)
        if layout != self.layout:
            self.layout = layout
            for question in self.questions.values():
                question.draw(*layout)

    def _extras(self, names):
        window, px, theme = self.window, self.window.layout.px, self.window.theme
        self.tiles = tk.Frame(self.frame, bg=window.hud_bg)
        self.tiles.pack(fill="x", pady=(0, px(6)))
        parts = PageParts(window, self.tiles, window.display_language)
        size, needs = window._icon_pixels(16), []
        for name in names:
            title = display_label(SWITCHED[name].names, window.display_language)
            shell = RoundedSurface(self.tiles, bg=window.hud_bg, fill=theme.control, border="", radius=px(14),
                                   border_inset=0)
            shell.set_inset(px(5), exact=True)
            off = tk.Button(shell.body, text=window.beginner_text("hide").format(title), bg=theme.control,
                            activebackground=mix_color(theme.control, theme.text, .07), bd=0, relief="flat",
                            overrelief="flat", highlightthickness=0, padx=0, pady=0, cursor="hand2",
                            command=lambda name=name: window.app.set_beginner_extra(name, False))
            window._set_hud_icon(off, "close", round(size * .8), theme.text)
            off.pack(side="right", fill="y", ipadx=px(5))
            sign = tk.Label(shell.body, bg=theme.control, bd=0, padx=0, pady=0)
            window._set_hud_icon(sign, SWITCHED[name].glyph, size, theme.text)
            sign.pack(side="left", padx=(px(6), px(8)))
            texts = tk.Frame(shell.body, bg=theme.control)
            texts.pack(side="left", fill="x", expand=True, pady=px(7))
            button = parts.name_button(texts, title, lambda name=name: window.open_extra(name), (11, 10, 9), 1)
            button.configure(activebackground=mix_color(theme.control, theme.text, .07))
            shell.activate(button)
            sign.bind("<ButtonRelease-1>", lambda _event, button=button: button.invoke())
            shell.open_button, shell.off_button = button, off
            for part in (button, off):
                window._rest_button(part)
            self.extras[name] = shell
            needs.append(window.ui_font(9, "bold").measure(title) + 2 * size + px(44))
        placed = []

        def fit(event):
            """Side by side as many as their names have room for."""
            columns = next((count for count in range(len(needs), 0, -1)
                            if max(needs) <= (event.width - px(6) * (count - 1)) // count), 1)
            if placed == [columns]:
                return
            placed[:] = [columns]
            for column in range(len(needs)):
                used = column < columns
                self.tiles.columnconfigure(column, weight=int(used), uniform="extras" if used else "")
            for index, shell in enumerate(self.extras.values()):
                row, column = divmod(index, columns)
                shell.grid(row=row, column=column, sticky="ew", padx=_spread(column, columns, px(6)),
                           pady=(px(6) if row else 0, 0))

        self.tiles.bind("<Configure>", fit)


class BeginnerViewMixin:
    """Methods of GuideWindow for the profile first_steps."""

    def _build_beginner(self):
        self.question_bar = QuestionBar(self)
        self.search_shell = self.back_shell = None  # the round shells of the search row, made on first use
        self.beginner_row = False  # the search row wears them now
        self.beginner_more = False  # the whole area page is open
        self.page_parts = None  # what the page now shown was made of
        for widget in (self.lookup_input, self.lookup_placeholder):
            widget.bind("<ButtonPress-1>", self._search_pressed, add="+")
        self.lookup_input.bind("<KeyPress>", self._search_typed, add="+")
        self.lookup_input.bind("<Configure>", self._fit_placeholder, add="+")

    @property
    def beginner_view(self):
        """The search row and the three questions stand instead of the tabs. The vertical HUD keeps its icon bar."""
        return self.experience_level == "first_steps" and not self.vertical_hud

    def beginner_text(self, key):
        return TEXT[key][self.display_language == "en"]

    # What shows ............................................................................................................

    @property
    def overview_open(self):
        """The search without a word in it: everything at a glance."""
        return (self.guide_section == "lookup" and self.lookup_category == "all" and not self.lookup_query
                and self.lookup_entry is None and not self.lookup_campaign_result)

    @property
    def chosen_question(self):
        if self.notes_open:
            return ""
        section = self.guide_section
        if section == "lookup":
            return {"builds": "build", "worth": "worth"}.get(self.lookup_category, "")
        return {"quest": "area", "build": "build"}.get(section, "")

    @property
    def questions_shown(self):
        """The questions leave while the search is open: what one looks for has the room then."""
        if not self.beginner_view or self.content_hidden or self.companion.boss_view.bare:
            return False
        return bool(self.welcome_sample) or bool(self.chosen_question)

    @property
    def quiet_area(self):
        """The area page shows the next step alone."""
        return (self.beginner_view and self.view_mode == "focus" and not self.beginner_more
                and self.live_tracker_context is not None)

    def shown_extras(self):
        """The functions that stand as tiles below the questions."""
        if self.welcome_sample:
            return ()
        return (*(name for name in EXTRAS if self.app.beginner_extra_on(name)),
                *(("endgame",) if self.app.hud_tab_on("endgame") else ()))

    def questions_key(self):
        """What the questions and the tiles below them are made from."""
        build = None if self.welcome_sample else self.companion.current_build()
        return (self.shown_extras(), build and build["id"], self._shows_question("build"), self._shows_question("quest"))

    def _shows_question(self, name):
        """The switches of the options count here as well; an open build always has its question."""
        return (bool(self.welcome_sample) or self.app.hud_tab_on(name)
                or name == "build" and self.companion.current_build() is not None)

    def beginner_key(self):
        """What these pages show beside the search's own state: a change draws them again."""
        if not self.beginner_view:
            return None
        return (self.questions_key(), self.quiet_area, self.beginner_more,
                None if self.welcome_sample else (price_key(self.app), ssf_mode(self.app.prefs)))

    def question_rows(self):
        """(name, lines, picture, action) of the questions this HUD shows."""
        english = self.display_language == "en"
        build = None if self.welcome_sample else self.companion.current_build()
        if self._shows_question("quest"):
            yield "area", QUESTIONS["area"][english], (AREA_ART, 1.3), lambda: self._activate_hud_tab("quest")
        if self._shows_question("build"):
            art = build and build_picture(build)
            yield ("build", QUESTIONS["open" if build else "build"][english],
                   (art, 1) if art else currency_art("Uncut Support Gem"), self.open_build_question)
        yield "worth", QUESTIONS["worth"][english], MARKET_ART, lambda: self.open_page("worth", back=False)

    # The search row ........................................................................................................

    def _beginner_controls(self):
        """The search row and the questions, instead of the search bar of the other levels."""
        bar, px, theme = self.lookup_bar, self.layout.px, self.theme
        self.question_bar.sync()
        if self.content_hidden or self.companion.boss_view.bare:
            bar.grid_remove()
            self._undock_header_bar(bar)
            return
        back = self._search_back_action() is not None and not self.welcome_sample
        if self.lookup_input.focus_get() is self.lookup_input and not (
                self.guide_section == "lookup" and self.lookup_category == "all"):
            self.window.focus_set()  # what one types belongs to the game again
        style = ("beginner", back, self.display_language,
                 self.app.font_style, theme, self.hud_bg, self.layout.dpi, self.layout.scale, self.layout.text_size,
                 self.layout.content_scale)
        if style == self.lookup_bar_style and bar.winfo_manager():
            return
        self.lookup_bar_style = style
        self._undock_header_bar(bar)
        bar.configure(bg=self.hud_bg)
        bar.rowconfigure(0, minsize=0)
        bar.columnconfigure((0, 1, 4), minsize=0)
        self._wear_shells()
        self.back_shell.grid_configure(padx=(0, px(8)))
        self.search_sign.pack_configure(padx=(px(9), px(10)))
        for button in (self.lookup_home, self.lookup_search, self.lookup_hide, self.lookup_favorite):
            if button is not None:
                button.grid_remove()
        font = self.ui_font(self.search_points)
        radius = self.search_height() // 2
        inset = -(-3 * radius // 10)
        for shell, fill in ((self.search_shell, theme.field_color), (self.back_shell, theme.control)):
            shell.radius = radius
            shell.set_colors(bg=self.hud_bg, fill=fill)
            shell.set_inset(inset, exact=True)
        line = max(0, radius - inset - font.metrics("linespace") // 2 - 1)  # both rows reach the height of the shell
        ink = mix_color(theme.text, theme.field_color, .27)
        self._set_hud_icon(self.search_sign, "lookup", self._icon_pixels(15), ink)
        self.search_sign.configure(bg=theme.field_color)
        self._style_search_entry(self.lookup_input)
        self.lookup_input.configure(font=font, bg=theme.field_color, bd=0, highlightthickness=0)
        square_corners(self.lookup_input)
        self.lookup_input.pack_configure(ipady=line)
        self.lookup_placeholder.configure(bg=theme.field_color, fg=ink, font=font)
        self._fit_placeholder()
        self._sync_lookup_placeholder()
        self._style_back(theme.control, line)
        if back:
            self.back_shell.grid()
        else:
            self.back_shell.grid_remove()
        bar.grid(row=2, column=0, sticky="ew", pady=(px(6), px(6)))
        if self.welcome_sample:
            # The welcome's preview answers no click and no key.
            self.lookup_input.configure(state="disabled", disabledbackground=theme.field_color, cursor="arrow")
            self.lookup_placeholder.configure(cursor="arrow")
            for widget in (self.lookup_input, self.lookup_placeholder):
                widget.bindtags((str(self.window), "all"))

    def _fit_placeholder(self, event=None):
        """The question in the search field, where there is too little room the one word."""
        width = event.width if event else self.lookup_input.winfo_width()
        whole, short = (PLACEHOLDER if self.beginner_view else SEARCH_PLACEHOLDER)[self.display_language == "en"]
        # The bar's field ends in a half circle that covers what stands there.
        rim = 2 * self.layout.px(3) if self.beginner_view else self.layout.px(4) + self.search_height() // 2
        fits = width <= 1 or self.ui_font(self.search_points).measure(whole) + rim <= width
        text = whole if fits else short
        if self.lookup_placeholder.cget("text") != text:
            self.lookup_placeholder.configure(text=text)

    def _style_back(self, fill, line):
        px, theme = self.layout.px, self.theme
        button, name = self.lookup_back, self.lookup_back.cget("style")
        hover = mix_color(fill, theme.text, .07)
        style = ttk.Style(button)
        style.configure(name, background=fill, foreground=theme.text, bordercolor=fill, lightcolor=fill, darkcolor=fill,
                        focuscolor=fill, relief="flat", font=self.ui_font(10, "bold"), padding=(px(6), 0),
                        borderwidth=0, focusthickness=0)
        style.map(name, background=[("pressed", hover), ("active", hover)], bordercolor=[("active", hover)],
                  lightcolor=[], darkcolor=[], foreground=[], relief=[("pressed", "flat")])
        button.hud_icon = spaced(button, hud_icon(button, "back", self._icon_pixels(12), theme.text), px(6))
        button.hud_icon_key = None  # the search bar of the other levels draws its own again
        button.configure(text=self.beginner_text("back"), compound="left", image=button.hud_icon, state="normal",
                         cursor="hand2", takefocus=True)
        set_command(button, self._search_back)
        square_corners(button)

    def _wear_shells(self):
        """Puts the search field and Back into their round shells."""
        if self.beginner_row:
            return
        self.beginner_row = True
        bar, theme, px = self.lookup_bar, self.theme, self.layout.px
        if self.search_shell is None:
            self.back_shell, self.search_shell = (
                RoundedSurface(bar, bg=self.hud_bg, fill=fill, border="", radius=px(21), border_inset=0)
                for fill in (theme.control, theme.field_color))
            self.search_sign = tk.Label(self.search_shell.body, bg=theme.field_color, bd=0, padx=0, pady=0, cursor="xterm")
            self.search_sign.pack(side="left")
            for widget in (self.search_shell, self.search_sign):
                widget.bind("<ButtonPress-1>", self._search_sign_pressed, add="+")
            self.search_sign.invoke = self._search_sign_pressed  # the click areas over the game ask for it
            self.back_shell.bind("<ButtonRelease-1>", lambda _event: self.lookup_back.invoke())
            self.back_shell.configure(cursor="hand2")
        self.back_shell.grid(row=0, column=0, sticky="ns")
        self.search_shell.grid(row=0, column=3, sticky="nsew")
        for widget, shell in ((self.lookup_input, self.search_shell), (self.lookup_back, self.back_shell)):
            widget.grid_forget()
            widget.pack(in_=shell.body, side="left", fill="both", expand=True)
            widget.lift()

    def _drop_shells(self):
        """Another level or the vertical HUD: the search bar stands as they know it."""
        self.question_bar.sync()
        if not self.beginner_row:
            return
        self.beginner_row, self.lookup_bar_style = False, None
        for shell in (self.back_shell, self.search_shell):
            shell.grid_remove()
        for widget, column, options in ((self.lookup_back, 0, {"sticky": "nsew", "padx": (0, self.layout.px(4))}),
                                        (self.lookup_input, 3, {"sticky": "nsew"})):
            widget.pack_forget()
            widget.grid(in_=self.lookup_bar, row=0, column=column, **options)
        for button in (self.lookup_home, self.lookup_search):
            button.grid()

    def _search_sign_pressed(self, _event=None):
        if not self.welcome_sample:
            self._search_pressed()
            self.lookup_input.focus_force()

    def _search_pressed(self, _event=None):
        """A click into the search field shows everything at a glance, unless its hits stand there already."""
        if self.beginner_view and not self.welcome_sample and not (
                self.guide_section == "lookup" and self.lookup_category == "all" and self.lookup_entry is None
                and not self.notes_open):
            self.open_overview()

    def _search_typed(self, event):
        if event.char and event.char.isprintable():
            self._search_pressed()

    # Ways ..................................................................................................................

    def _beginner_back_action(self):
        """What Back does, None where the page is one of the first ones."""
        if self.notes_open:
            return self.close_notes
        section = self.guide_section
        if section == "quest":
            if self.beginner_more and self.view_mode == "focus" and self.live_tracker_context is not None:
                return self.toggle_area_page
            return None if self.quiet_area else self._default_back_action()
        if section == "lookup":
            own = (self.lookup_category in ("worth", "builds") and not self.lookup_subcategory
                   and not self.lookup_history and self.search_origin is None)
            return None if own else self._default_back_action() or self._leave_search
        if section == "build" and not (self.companion.build_topic or self.companion.build_phases_expanded
                                       or self.companion.build_browse) and not self.lookup_query:
            return None
        # Without tabs every other page has its way back.
        return self._default_back_action() or (self._leave_search if section in ("boss", "endgame") else None)

    def _leave_search(self):
        self._activate_hud_tab("quest")

    def _page_origin(self):
        """Where Back leads from a page that opens now: the page one is on, or its own way back within the search."""
        if self.guide_section == "lookup" and not self.notes_open and self.lookup_category not in ("worth", "builds"):
            return self.search_origin
        return self._capture_search_origin()

    def open_overview(self):
        """Everything at a glance; Back leads to where the player was."""
        self.open_page("all")

    def open_page(self, category, subcategory="", *, back=True, query=""):
        """A page of the search. From the overview and the hits it opens as one of theirs, so Back leads there."""
        if (back and category != "all" and self.guide_section == "lookup" and self.lookup_category == "all"
                and not self.notes_open):
            self._set_lookup(category, subcategory=subcategory)
            return
        origin = self._page_origin() if back else None
        self._lookup_home_state()
        self.search_origin, self.lookup_category, self.lookup_subcategory = origin, category, subcategory
        self.market_type = subcategory if category == "market" else ""
        self._show_search()

    def _show_search(self):
        if self.guide_section == "lookup":
            self.refresh_guide()
        else:
            self.select_guide_section("lookup", preserve_lookup=True)

    def open_build_question(self):
        """The build that is open, else the page to choose one on. Another click goes back to its first page."""
        if self.guide_section == "build" and not self.notes_open:
            self.companion.build_browse.clear()
            self.companion._open_build_page()
        elif self.section_available("build"):
            self._activate_hud_tab("build")
        else:
            self.open_page("builds", back=False)

    def open_group(self, scope, names):
        """The Lexicon's hits of one kind: the overview comes back after them."""
        self._remember_lookup()
        self._set_lookup(query="#" + display_label(names, self.display_language))

    def open_extra(self, name):
        """A function of the overview, also one that is switched off: this once."""
        if self.app.locked_mouse_passthrough:
            return
        if name == "market":
            self.open_page("market")
        elif name == "crafting":
            self.app.open_crafting_window()
        else:
            self.open_atlas_tab("home", from_lookup=self.guide_section == "lookup")

    def open_item_check(self):
        if not self.app.locked_mouse_passthrough:
            self._open_market_item_check()

    def toggle_area_page(self):
        """The area's whole page and back to the next step alone."""
        self.beginner_more = not self.beginner_more
        self.route_canvas.yview_moveto(0)
        self.refresh_guide()

    def run_action(self, key):
        """What a tile of the overview and a hit of the search do."""
        if self.app.locked_mouse_passthrough or self.app.welcome is not None:
            return
        match key:
            case "area":
                self._activate_hud_tab("quest")
            case "builds":
                if self.section_available("build"):
                    self._activate_hud_tab("build")
                else:
                    self.open_page("builds")
            case "import":
                self.app.import_build()
            case "bosses" | "skills" | "items":
                self.open_group(key, ACTIONS[key].names)
            case "endgame":
                self.open_extra("endgame")
            case "tools" | "help":
                self.open_page(key)
            case "price":
                self.open_item_check()
            case "valuable":
                self._set_lookup("tips", entry=make("tips", display_label(ACTIONS[key].names, self.display_language),
                                                    "itemGuide"))
            case "options":
                self.app.open_settings()
            case "features":
                self.app.open_settings(page="start")
            case "hotkeys":
                self._set_lookup("shortcuts", subcategory="game")

    # Parts .................................................................................................................

    def _parts(self, parent):
        self.page_parts = Parts(self, parent, self.display_language)
        return self.page_parts

    def _page_heading(self, parts, card, text, *ends):
        """A card's title, with a sign or a chip at its right."""
        px = self.layout.px
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x", padx=px(6), pady=(px(4), px(5)))
        for make_end in ends:
            make_end(row).pack(side="right", padx=(px(6), 0))
        title = tk.Label(row, text=text, bg=card.fill, fg=self.theme.text, font=self.ui_font(11, "bold"), bd=0, padx=0,
                         pady=0, anchor="w", justify="left", width=1)
        title.pack(side="left", fill="x", expand=True)
        _wrapped(title)
        return row

    def _info(self, parts, row, hint):
        """An i in a small disc: its words stand in its hint."""
        label = parts.chip(row, "i")
        label.configure(cursor="question_arrow")
        parts.hinted.append((label, lambda: hint))
        return label

    def _switch(self, parts, row, name, on):
        """The switch of a function, as in the options."""
        theme, px, ground = self.theme, self.layout.px, row.cget("bg")
        track = (getattr(theme, "signal_color", None) or mix_color(theme.active, theme.selection_color, .5) if on else
                 mix_color(theme.field_color, theme.text, .08))
        knob = theme.text if on else mix_color(theme.text, theme.field_color, .45)
        image = smooth_image(row, "switch", px(36), px(20), track, knob, ground, on)
        title = display_label(SWITCHED[name].names, self.display_language)
        button = tk.Button(row, text=title, image=image, bg=ground, activebackground=ground, bd=0, relief="flat",
                           overrelief="flat", highlightthickness=0, padx=0, pady=0, cursor="hand2",
                           command=lambda: self.app.set_beginner_extra(name, not on))
        button.switch_on, button.extra = on, name
        return button

    def _switched_rows(self, parts, names, heading, info):
        """A card with functions and their switches."""
        if not names:
            return
        card = parts.card()
        self._page_heading(parts, card, self.beginner_text(heading), *(
            (lambda row: self._info(parts, row, self.beginner_text("switches")),) if info else ()))
        for name in names:
            action, on = SWITCHED[name], self.app.beginner_extra_on(name)
            row = parts.link_row(display_label(action.names, self.display_language),
                                 display_label(action.note, self.display_language), lambda name=name: self.open_extra(name),
                                 glyph=action.glyph, art=MARKET_ART if name == "market" else action.art, arrow=False,
                                 ends=(lambda end, name=name, on=on: self._switch(parts, end, name, on),), card=card)
            row.extra = name

    def _switched_card(self, parts, names=EXTRAS, *, info=False):
        """What is off, and in a card of its own what was switched on. info: the i that says what a click does."""
        for heading, on in (("off", False), ("on", True)):
            self._switched_rows(parts, [name for name in names if self.app.beginner_extra_on(name) == on], heading, info)

    def _price_row(self, parts):
        """The price of an item: the key it is asked with, or the way to choose one."""
        english = self.display_language == "en"
        action = CHECK_ITEM if ssf_mode(self.app.prefs) else ACTIONS["price"]
        key = display_hotkey(price_key(self.app), english)

        def end(row):
            if key:
                return parts.chip(row, key)
            return RoundPill(self, row, self.beginner_text("set_key"), lambda: self.app.open_settings(page="handeln"),
                             toggle=True)

        return parts.link_row(display_label(action.names, self.display_language),
                              display_label(action.note, self.display_language), self.open_item_check,
                              glyph=action.glyph, arrow=False, ends=(end,))

    def _action_row(self, parts, key):
        if key == "price":
            return self._price_row(parts)
        action = ACTIONS[key]
        # What opens the options says so, like the hits that lead there.
        ends = (lambda row: parts.chip(row, self.beginner_text("options")),) if key == "features" else ()
        return parts.link_row(display_label(action.names, self.display_language),
                              display_label(action.note, self.display_language), lambda: self.run_action(key),
                              glyph=action.glyph, art=action.art, arrow=not ends, ends=ends)

    # Pages .................................................................................................................

    def render_beginner_page(self, parent):
        """The overview and the pages of its own; False for every other page of the search."""
        if not self.beginner_view:
            return False
        if self.overview_open:
            self._render_overview(parent)
        elif self.lookup_category == "worth":
            parts = self._parts(parent)
            self._price_row(parts)
            self._action_row(parts, "valuable")
            self._switched_card(parts, ("market",))
        elif self.lookup_category == "help":
            self._render_help(parent)
        else:
            return False
        return True

    def _render_overview(self, parent):
        parts, px, theme = self._parts(parent), self.layout.px, self.theme
        card = parts.card()
        self._page_heading(parts, card, self.beginner_text("all"))
        grid = tk.Frame(card.body, bg=card.fill)
        grid.pack(fill="x", padx=px(4), pady=(0, px(3)))
        size, tiles = self._icon_pixels(30), []
        for key in TILES:
            fill = theme.field_color
            shell = RoundedSurface(grid, bg=card.fill, fill=fill, border="", radius=px(14), border_inset=0)
            shell.set_inset(px(5), exact=True)
            button = tk.Button(shell.body, text=display_label(ACTIONS[key].names, self.display_language), compound="top",
                               command=lambda key=key: self.run_action(key), bg=fill, fg=theme.text, width=1, bd=0,
                               activebackground=mix_color(fill, theme.text, .07), activeforeground=theme.text, padx=0,
                               relief="flat", overrelief="flat", highlightthickness=0, highlightcolor=theme.text,
                               pady=px(3), cursor="hand2")
            button.image = tile_picture(button, key, size, theme.text, mix_color(fill, "#000000", .35))
            button.configure(image=button.image)
            button.pack(fill="x")
            shell.activate(button)
            button.overview_tile = key
            tiles.append((shell, button))
        from poe2_lookup_view import GOAL_LABEL_POINTS, divided  # imports this module

        fonts, gap, shown = [self.ui_font(points, "bold") for points in range(GOAL_LABEL_POINTS, 6, -1)], px(6), []
        names = [str(button.cget("text")) for _, button in tiles]

        def fit(event):
            """Four in a row as long as the names fit, a long one in two lines (24.12.2026: down to 8 points before);
            else two with the picture beside the name: above it the four rows pushed the switches below off the page
            on a screen of 1080 lines (26.12.2026)."""
            for columns, font, beside in ((4, fonts[0], False), (2, fonts[0], True), *((2, font, False) for font in fonts)):
                room = (event.width - gap * (columns - 1)) // columns - 2 * px(5) - 4
                if beside:
                    room -= max(button.image.width() for _, button in tiles) + 3 * px(5)
                texts = [divided(name, room, partial(self._text_width, font)) for name in names]
                if None not in texts:
                    break
            if shown == [columns, font, beside, texts]:
                return
            shown[:] = columns, font, beside, texts
            place = ({"compound": "left", "anchor": "w", "justify": "left", "padx": px(5)} if beside else
                     {"compound": "top", "anchor": "center", "justify": "center", "padx": 0})
            for column in range(4):
                used = column < columns
                grid.columnconfigure(column, weight=int(used), uniform="tiles" if used else "")
            for index, (shell, button) in enumerate(tiles):
                row, column = divmod(index, columns)
                button.configure(font=font, text=texts[index] or names[index], **place)
                shell.grid(row=row, column=column, sticky="nsew", padx=_spread(column, columns, gap), pady=(0, gap))

        grid.bind("<Configure>", fit)
        self._price_row(parts)
        self._switched_card(parts, info=True)

    def _render_help(self, parent):
        """The questions of the Wegweiser and the answers of the FAQ."""
        parts, language = self._parts(parent), self.display_language
        for ident, question in WAYFINDER_QUESTIONS.items():
            parts.link_row(display_label(question.label, language), display_label(question.title, language),
                           lambda ident=ident: self._set_lookup("wayfinder", subcategory=ident), glyph=question.icon,
                           art=question.art)
        for title, glyph, _tone, action, art in self._faq_tiles(language):
            ref, zoom = art if isinstance(art, tuple) else (art, 0)
            parts.link_row(title, "", action, glyph=glyph, art=ref, zoom=zoom)

    def beginner_hits(self, parent, query):
        """The search's first hits: what one can do, the options and what is still switched off. The targets of the
        Runbook's own menu entries they stand for come back, so nothing shows twice."""
        parts = self._parts(parent)
        if query.lstrip().startswith(("#", "!")):
            return set()  # a filter of the Lexicon
        actions, switched = find_actions(query), find_switched(query)
        pages = find_option_pages(query, self._option_shows, loose=not (actions or switched))
        covered = {"price": {("tool", "price-check")}, "builds": {("lookup", "builds"), ("tab", "build")},
                   "import": {("import-build",)}, "area": {("tab", "quest")}, "tools": {("lookup", "tools")},
                   "endgame": {("tab", "endgame"), ("endgame", "home")}, "options": {("settings",)},
                   "features": {("settings", "start")}, "help": {("lookup", "faq")},
                   "hotkeys": {("lookup", "shortcuts", "game")}}
        taken = set().union(*(covered.get(key, ()) for key in actions))
        for key in actions:
            self._action_row(parts, key)
        for page, names in pages:
            if ("settings", page) in taken:
                continue
            taken.add(("settings", page))
            title, english = SETTINGS_TABS[page], self.display_language == "en"
            row = parts.link_row(title[english], (names or PAGES[page].lead)[english] if names else "",
                                 lambda page=page: self.app.open_settings(page=page), glyph="settings", arrow=False,
                                 ends=(lambda end: parts.chip(end, self.beginner_text("options")),))
            row.option_page = page
        if switched:
            self._switched_card(parts, switched)
            taken |= {("tool", "market")} if "market" in switched else set()
        parts.hit_count = len(actions) + len(pages) + len(switched)
        return taken

    def beginner_nothing(self, parent):
        """No hit at all: one row that leads back to everything there is."""
        self._parts(parent).link_row(self.beginner_text("nothing"), self.beginner_text("all"), self.open_overview,
                                     glyph="lookup")

    def _option_shows(self, option):
        """Whether the options have the row for this player (the dialog's needs_met) and it does something here."""
        if option.id == "tab:lookup":  # the search row always stands
            return False
        if option.id == "checklist_runs" and not self.app.earlier_runs():
            return False
        if option.id == "well" and blocked("well", self.app):  # Linux: the key does not read the Well of Souls
            return False
        for need in option.needs:
            if need in LEVEL_NEEDS and still_counts(option.id, self.app):
                continue
            if need == "not_beginner" or need in ("appimage", "ssf_card"):
                return False
            if need == "mirror":
                met = self.app.can_mirror_background
            elif need == "hideout_key":
                met = self.app._allows_hotkey(HIDEOUT_ACTION)
            elif need == "trade_panel":
                met = IS_WINDOWS
            else:
                met = self.app.allows(need)
            if not met:
                return False
        return True

    # The area ..............................................................................................................

    def _render_quiet_area(self, view, matches, bosses, zone):
        """The next step large, and one row that leads to everything else about the area."""
        parts, px, theme = self._parts(self.route_rows), self.layout.px, self.theme
        sample = bool(self.welcome_sample)
        card = parts.card()
        head = self._page_heading(parts, card, self.beginner_text("now"))
        feedback = tk.Label(head, textvariable=self.live_tracker_feedback, bg=card.fill, fg=self.section_color(SUCCESS),
                            font=self.ui_font(9, "bold"), padx=0, pady=0)
        feedback.place(relx=1, rely=.5, anchor="e")
        colors = self.route_term_colors(bosses)
        text = tk.Frame(card.body, bg=card.fill)
        text.guide_card_color = card.fill
        text.pack(fill="x", padx=px(2))
        self.pack_message(text, view.current, font=self.ui_font(14, "bold"), points=14, term_colors=colors)
        previous = self._focus_undo_id(view)
        if view.check_id or previous or view.alternate:
            row = FlowRow(card.body, bg=card.fill, gap=px(6))
            row.pack(fill="x", padx=px(6), pady=(px(6), px(5)))
            pills = []
            if view.check_id:
                box = mix_color(theme.text, theme.control, .2)
                picture = check_box_image(row, px(16), box, mix_color(theme.control, theme.text, .08))
                pills.append(parts.pill(row, self.beginner_text("done"),
                                        lambda: self._confirm_live_tracker_step(view.check_id), picture=picture))
            if previous:
                pills.append(parts.pill(row, self.beginner_text("undo"),
                                        lambda: self._restore_live_tracker_step(previous), glyph="undo"))
            if view.alternate:
                pills.append(parts.pill(row, self.beginner_text("other"),
                                        lambda: self._choose_focus_alternate(view.alternate), glyph="switch"))
            for pill in pills:
                self._rest_button(pill.button)
        more = parts.link_row(self.beginner_text("more"), self.beginner_text("more_note"),
                              (lambda: None) if sample else self.toggle_area_page, glyph="detailed")
        self._rest_button(more.button)

    # The build .............................................................................................................

    def render_beginner_build(self, parent, build):
        """The open build's head: its name, and to change or close it in words."""
        parts, px = self._parts(parent), self.layout.px
        card = parts.card()
        store = self.app.build_import_store.plans
        title = build["name"] if build["id"] in store and build["id"] not in self.app.bundled_plans else guide_title(build)[1]
        holder = tk.Frame(card.body, bg=card.fill)
        holder.pack(fill="x", padx=px(6), pady=(px(4), px(5)))
        name = parts.name_button(holder, title, lambda: self.companion._open_build_page("overview"), (13, 12, 11), 2)
        parts.hinted.append((name, lambda: build["name"] if name.cget("text").replace("\n", " ") != build["name"] else None))
        row = FlowRow(card.body, bg=card.fill, gap=px(6))
        row.pack(fill="x", padx=px(6), pady=(px(3), px(4)))
        change = parts.pill(row, self.beginner_text("change"), self.companion._choose_another_build, glyph="switch")
        close = parts.pill(row, self.beginner_text("close"), self.app.close_build_guide, glyph="close")
        self.companion.build_close_button = close.button
        change.button.build_change = True

    def beginner_now_card(self, parent, phase):
        """The card of the open build's next step. Its phase stands at the right as short as it says something, whole
        in the hint; a click lists the others."""
        parts, english = Parts(self, parent, self.display_language), self.display_language == "en"
        place = next((part for part in phase.split(" · ") if LEVELS.search(part)), phase)
        if len(place) > 18:
            place = place[:17].rstrip() + "…"

        def pill(row):
            button = RoundPill(self, row, place, self.companion._toggle_build_phases, toggle=True)
            self.page_parts.hinted.append((button, lambda: f"{phase}\n{self.beginner_text('phase')}"))
            return button

        card = parts.card()
        self._page_heading(parts, card, "Now" if english else "Jetzt", pill)
        text = tk.Frame(card.body, bg=card.fill)
        text.guide_card_color, text.guide_now_tone = card.fill, "build"
        text.pack(fill="x", padx=self.layout.px(2))
        return text

    def beginner_topics(self, parent, topics):
        """The main topics of the open build as tiles: (name, picture, sign, action) each."""
        px, theme = self.layout.px, self.theme
        row, gap, tiles = tk.Frame(parent, bg=self.hud_bg), px(6), []
        row.pack(fill="x", pady=(0, px(6)))
        if not topics:
            return []
        size = min(108, self._icon_pixels(36))
        for name, artwork, glyph, action in topics:
            shell = RoundedSurface(row, bg=self.hud_bg, fill=theme.control, border="", radius=px(14), border_inset=0)
            shell.set_inset(px(4), exact=True)
            button = tk.Button(shell.body, text=name, command=action, compound="top", bg=theme.control, fg=theme.text,
                               activebackground=mix_color(theme.control, theme.text, .07), activeforeground=theme.text,
                               width=1, bd=0, relief="flat", overrelief="flat", highlightthickness=0, padx=0, pady=px(3),
                               highlightcolor=theme.text, cursor="hand2")
            button.hud_icon = disc_icon(button, size, art=artwork or None, color=theme.text,
                                        glyph=HUD_ICON_ART.get(glyph, ("", glyph))[1],
                                        ground=mix_color(theme.control, "#000000", .3))
            button.configure(image=button.hud_icon)
            button.pack(fill="both", expand=True)
            shell.activate(button)
            tiles.append((shell, button))
        fonts, shown = [self.ui_font(points, "bold") for points in (10, 9, 8, 7)], []
        names = [name for name, *_ in topics]

        def fit(event):
            """All in one row, else three in a row."""
            choices = [(columns, font) for columns, types in ((len(tiles), fonts[:3]), (3, fonts)) for font in types]
            columns, font = next(((columns, font) for columns, font in choices if max(map(font.measure, names))
                                  <= (event.width - gap * (columns - 1)) // columns - 2 * px(4) - 4), (2, fonts[-1]))
            if shown == [columns, font]:
                return
            shown[:] = columns, font
            for column in range(len(tiles)):
                used = column < columns
                row.columnconfigure(column, weight=int(used), uniform="topics" if used else "")
            for index, (shell, button) in enumerate(tiles):
                line, column = divmod(index, columns)
                button.configure(font=font)
                shell.grid(row=line, column=column, sticky="nsew", padx=_spread(column, columns, gap),
                           pady=(gap if line else 0, 0))

        row.bind("<Configure>", fit)
        return [button for _, button in tiles]

    def beginner_hints(self):
        """(widget, hint) of these pages for the pointer."""
        if not self.beginner_view:
            return
        if self.page_parts is not None:
            yield from self.page_parts.hints()
        for shell in self.question_bar.extras.values():
            if shell.winfo_exists():
                yield shell.off_button, shell.off_button.cget("text")
