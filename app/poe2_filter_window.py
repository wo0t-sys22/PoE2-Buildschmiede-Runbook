"""The item filter window (Fabi's choice, 22.12.2026: "Reiter: A, C, D · Start: C · Farben: Wie FilterBlade").

On top the switch between two filters: "Selber bauen" is the player's own one, answered with three questions, by
clicking loot or by price; "FilterBlade anpassen" is the FilterBlade filter with the player's rules on top, as the
pop-up in game (poe2_item_filter_ui, Alt+F) makes them. While poe2_filter_state.OWN_FILTER is off there is only the second
one and no switch. Beside it the search that also takes a wish ("Bows weg") and a
step back; at the bottom the filter's name, the three steps into the game and the one main button.

What the tabs share lives in poe2_filter_state, the loot they show in poe2_filter_ground; each tab is a module of its
own: poe2_filter_questions (C), poe2_filter_loot (A, in both modes), poe2_filter_prices (D). The pages "Was dein Filter
zeigt" and "Deine Änderungen" are poe2_item_filter_ui.FilterPages, the hits of the search and the last page
poe2_filter_steps.
"""

from __future__ import annotations

import logging
import tkinter as tk

import poe2_filter_state
from poe2_atlas_looks import SELECT, fit_middle, measure
from poe2_build_import_interface_controls import Notice, Pill, PlanLooks, PlanMenu, PlanPrompt, RoundCard
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_filter_ground import STONE, draw_label, label_size
from poe2_filter_loot import LootTab
from poe2_filter_prices import PricesTab
from poe2_filter_questions import QuestionsTab
from poe2_filter_state import FilterState, base_words, words
from poe2_filter_steps import DonePage, EmptyPage, HitsPage
from poe2_item_filter_ui import NOTE_FILL, NOTE_INK, text as filter_text, trouble_words
from poe2_mod_icons import sign_icon
from poe2_overlay_controls import brand_title, watch
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color
from poe2_sheet import GOOD, GOOD_FILL, HeadBar, Hint, ModeTrack, SearchField, Sheet
from poe2_tool_dock import tool_window

ASIDE = True  # build beside the Tk thread; tests take every build at once
SEARCH_PAUSE = 150  # ms after the last key before the hits show
MODES = (("build", ("Selber bauen", "Selber bauen", "Build your own")),
         ("adjust", ("FilterBlade anpassen", "FilterBlade anpassen", "Adjust FilterBlade")))
PAGES = {"build": (("questions", ("Drei Fragen", "Drei Fragen", "Three questions")),
                   ("loot", ("Beute anklicken", "Beute anklicken", "Click the loot")),
                   ("prices", ("Nach Preis", "Nach Preis", "By price"))),
         "adjust": (("loot", ("Beute anklicken", "Beute anklicken", "Click the loot")),
                    ("filter", ("Was dein Filter zeigt", "Was dein Filter zeigt", "What your filter shows")),
                    ("changes", ("Deine Änderungen", "Deine Änderungen", "Your changes")))}
TABS = {"questions": QuestionsTab, "loot": LootTab, "prices": PricesTab, "hits": HitsPage, "done": DonePage,
        "empty": EmptyPage}
TEXT = {
    "title": ("Itemfilter", "Itemfilter", "Item filter"),
    "search": ("Suchen oder sagen: Bögen weg", "Suchen oder sagen: Bows weg", "Search or say: hide bows"),
    "search_short": ("Suchen", "Suchen", "Search"),
    "undo": ("Zurück", "Zurück", "Undo"),
    "colors": ("Farben: {name}", "Farben: {name}", "Colours: {name}"),
    "reach_some": ("Färbt hier nur einen Teil", "Färbt hier nur einen Teil", "Colours only a part here"),
    "reach_some_hint": ("Viele Blöcke dieses Filters haben keinen Stil von FilterBlade. Sie behalten ihre Farben.",
                        "Viele Blöcke dieses Filters haben keinen Stil von FilterBlade. Sie behalten ihre Farben.",
                        "Many blocks of this filter have no FilterBlade style. They keep their colours."),
    "reach_none": ("Färbt hier fast nichts", "Färbt hier fast nichts", "Colours almost nothing here"),
    "reach_none_hint": ("Dieser Filter nutzt keine Stile von FilterBlade. Er behält seine Farben, nur deine eigenen "
                        "Regeln bekommen neue.",
                        "Dieser Filter nutzt keine Stile von FilterBlade. Er behält seine Farben, nur deine eigenen "
                        "Regeln bekommen neue.",
                        "This filter uses no FilterBlade styles. It keeps its colours, only your own rules get new "
                        "ones."),
    "save": ("Speichern", "Speichern", "Save"),
    "choose": ("Im Spiel einmal auswählen", "Im Spiel einmal auswählen", "Choose it once in game"),
    "then": ("Danach reicht", "Danach reicht", "After that just"),
    "reload": ("Neu laden", "Neu laden", "Reload"),
    "use": ("Im Spiel benutzen", "Im Spiel benutzen", "Use in game"),
    "base": ("Darauf baut er auf", "Darauf baut er auf", "What it is based on"),
    "own": ("Ohne FilterBlade", "Ohne FilterBlade", "Without FilterBlade"),
    "rename": ("Umbenennen …", "Umbenennen …", "Rename …"),
    "rename_title": ("Wie soll dein Filter heißen?", "Wie soll dein Filter heißen?", "What should your filter be called?"),
    "ok": ("Übernehmen", "Übernehmen", "Apply"),
    "cancel": ("Abbrechen", "Abbrechen", "Cancel"),
    "none": ("Kein Filter", "Kein Filter", "No filter"),
    "saved_reload": ("„{name}“ ist gespeichert. Im Spiel nur noch neu laden.",
                     "„{name}“ ist gespeichert. Im Spiel nur noch neu laden.",
                     "“{name}” is saved. Just reload it in game."),
    "failed": ("Speichern ging nicht: {error}", "Speichern ging nicht: {error}", "Could not save: {error}"),
    "no_folder": ("Der Spielordner „Path of Exile 2“ fehlt. Starte das Spiel einmal.",
                  "Der Spielordner „Path of Exile 2“ fehlt. Starte das Spiel einmal.",
                  "The game folder “Path of Exile 2” is missing. Start the game once."),
    "folder_chip": ("Spielordner fehlt: Starte das Spiel einmal", "Spielordner fehlt: Starte das Spiel einmal",
                    "Game folder missing: start the game once"),
    # A file of the player that cannot be read (poe2_item_filter_rules.load_saved).
    "broken_answers": ("Deine Antworten waren nicht lesbar. Die alte Datei heißt jetzt „{file}“.",
                       "Deine Antworten waren nicht lesbar. Die alte Datei heißt jetzt „{file}“.",
                       "Your answers could not be read. The old file is now called “{file}”."),
    "broken_rules": ("Deine Änderungen an FilterBlade waren nicht lesbar. Die alte Datei heißt jetzt „{file}“.",
                     "Deine Änderungen an FilterBlade waren nicht lesbar. Die alte Datei heißt jetzt „{file}“.",
                     "Your changes to FilterBlade could not be read. The old file is now called “{file}”."),
    "locked": ("Deine Einstellungen sind gerade gesperrt, Änderungen werden nicht gespeichert. Schließ das Fenster "
               "und öffne es neu.",
               "Deine Einstellungen sind gerade gesperrt, Änderungen werden nicht gespeichert. Schließ das Fenster "
               "und öffne es neu.",
               "Your settings are locked right now, changes are not saved. Close the window and open it again."),
    "done": ("Dein Filter ist fertig", "Dein Filter ist fertig", "Your filter is ready"),
    "untouched": ("Dein FilterBlade-Filter bleibt, wie er ist", "Dein FilterBlade-Filter bleibt, wie er ist",
                  "Your FilterBlade filter stays as it is"),
    "kept": ("Das Original ist gesichert", "Das Original ist gesichert", "The original is backed up"),
    "back": ("Weiter bauen", "Weiter bauen", "Keep building"),
}


class FilterWindow:
    """See the module text. Other modules reach it as ItemFilter.window: window (the toplevel), refresh, close."""

    def __init__(self, owner):
        self.owner, self.app = owner, owner.app
        app = self.app
        self.language = owner.language
        self.drawn_for = (owner.language, getattr(app, "window_look", None))  # ItemFilter.open_window compares it
        self.theme = getattr(app, "theme", None) or app.current.theme
        colors = self.palette = plan_palette(schmiedeplan_theme(self.theme))
        # Before PlanLooks.of: it knows a palette by its values and would hand out the looks of one without these.
        lift = mix_color(colors.shell, colors.text, .09)
        colors.tones["quiet"] = (lift, lift, colors.text, mix_color(colors.shell, colors.text, .16))
        colors.tones["spent"] = (colors.bar, colors.bar, colors.disabled, colors.bar)
        self.window = window = tool_window(app)
        window.withdraw()
        window.title(brand_title(self.t("title")))
        self.scale = max(1.0, window.winfo_fpixels("1i") / 96)
        self.family = chrome_family(app) if hasattr(app, "theme_font") else "Segoe UI"
        heading = chrome_family(app, heading=True) if hasattr(app, "theme_font") else self.family
        self.looks = PlanLooks.of(window, self.palette, self.family, self.scale, heading_family=heading,
                                  native=getattr(app, "native", None), zoom=text_share(app))
        px = self.px = self.looks.px
        self.hint = Hint(self)
        width = min(window.winfo_screenwidth() - 40, px(1500))
        height = min(window.winfo_screenheight() - 80, px(980))
        x = (window.winfo_screenwidth() - width) // 2
        y = max(0, (window.winfo_screenheight() - height - 34) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.minsize(min(width, px(1080)), min(height, px(680)))
        window.configure(bg=colors.shell)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Destroy>", self._destroyed, add="+")
        self.query, self.search_job = "", None  # while the search holds something, its hits take the stage
        self.page = {"build": "questions", "adjust": "loot"}  # the page of each mode
        self.done = False  # the last page: what to do in the game
        self.tabs, self.pages, self.shown, self.colors_card = {}, None, None, None
        self.state = FilterState(owner, changed=self.changed, later=app.root.after if ASIDE else None)
        self.build()
        self.state.start()
        self.show()
        window.deiconify()
        window.lift()
        window.focus_force()
        try:
            self.looks.dress(window, caption=colors.bar)
        except tk.TclError:
            pass
        self.tell_trouble()

    def t(self, key, **values):
        return words(TEXT[key], self.language).format(**values)

    def font(self, size, weight="normal"):
        return (self.family, self.looks.pt(size), weight)

    def tell_trouble(self):
        """Say once which file of the player could not be read, and where it lies now."""
        state, layer, news = self.state, self.owner.layer, []
        if "locked" in (state.trouble, layer.trouble):
            news.append(self.t("locked"))
        if state.trouble == "broken":
            news.append(self.t("broken_answers", file=state.aside))
            state.trouble = ""
        if layer.trouble == "broken":
            news.append(self.t("broken_rules", file=layer.aside))
            layer.trouble = ""
        if news:
            self.notice.show("\n".join(news), seconds=15)

    # ---------------------------------------------------------------------------------------- layout

    def build(self):
        colors, px = self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        # Above the bottom line, so mostly on the cards of a page.
        self.notice = Notice(content, self.looks, ground=colors.card, size=13, bottom=98)
        # What the stream shows of the window names the tool; on Windows the brand line is its title bar.
        bar = self.bar = HeadBar(content, self, self.t("title"), theme=self.theme)
        self.brand, self.close_mark = bar.brand, bar.close_mark
        self.name = tk.Label(self.brand.detail, bg=colors.bar, fg=colors.muted, font=self.font(11), bd=0, padx=0, pady=0)
        self.name.pack(side="left")
        self.modes = None
        if poe2_filter_state.OWN_FILTER:
            self.modes = ModeTrack(bar, self, [(key, words(names, self.language)) for key, names in MODES],
                                   self.set_mode, ground=colors.bar)
            self.modes.frame.pack(side="left", padx=(0 if bar.docked else px(22), px(14)))
        else:  # as long as Fabi still tries the filter, the window says so
            note = self.note = RoundCard(content, self.looks, fill=NOTE_FILL, edge=NOTE_FILL, ground=colors.shell,
                                         padx=14, pady=7)
            note.pack(fill="x", padx=px(24), pady=(px(12), 0))
            for key, ink, weight in (("experimental", NOTE_INK, "bold"), ("experimental_hint", colors.text, "normal")):
                tk.Label(note.body, text=filter_text(key, self.language), bg=NOTE_FILL, fg=ink,
                         font=self.font(12, weight), bd=0).pack(side="left", padx=(0, px(12)))
        self.undo_pill = Pill(bar, self.t("undo"), self.undo, looks=self.looks, size=12, ground=colors.bar,
                              tone="spent", padx=14, pady=6)
        self.undo_pill.pack(side="right", padx=(px(14), 0))
        self.build_search(bar)
        bar.bind("<Configure>", lambda _event: self.fit_bar(), add="+")
        head = self.head = tk.Frame(content, bg=colors.shell, padx=px(24))
        head.pack(fill="x", pady=(px(14), 0))
        self.tracks = {mode: ModeTrack(head, self, [(key, words(names, self.language)) for key, names in pages],
                                       self.show_page) for mode, pages in PAGES.items()}
        self.colors_pill = Pill(head, "▾", self.open_colors, looks=self.looks, size=12, ground=colors.shell,
                                tone="quiet", padx=14, pady=6)
        self.back_pill = Pill(head, self.t("back"), self.keep_building, looks=self.looks, size=12, ground=colors.shell,
                              tone="quiet", padx=14, pady=6)
        self.done_title = tk.Label(head, text=self.t("done"), bg=colors.shell, fg=colors.text,
                                   font=self.font(17, "bold"), bd=0)
        self.done_note = Sheet(head, self, self.draw_note, colors.shell)
        self.done_note.configure(height=px(42), width=px(8) + max(self.done_note.chip_size(
            {"text": self.t(key), "sign": "check"}, 12) for key in ("untouched", "kept")))
        self.footer = Sheet(content, self, self.draw_footer, colors.shell)
        self.footer.pack(side="bottom", fill="x", padx=px(24))
        self.stage = tk.Frame(content, bg=colors.shell, padx=px(24), pady=px(14))
        self.stage.pack(fill="both", expand=True)
        for name in ("<Control-z>", "<Control-Z>"):
            self.window.bind(name, self._undo_key, add="+")

    def build_search(self, bar):
        """The example in the field, or one word where a small window leaves no room for it; Ctrl+F leads there,
        Escape and the cross end the search."""
        field = self.search_field = SearchField(
            bar, self.looks, (self.t("search"), self.t("search_short")), on_clear=self.end_search,
            key="Ctrl+F" if self.language == "en" else "Strg+F")
        self.show_search()
        watch(field, field.query, lambda *_: self.search_later())
        field.bind("<Escape>", lambda _event: self.end_search(), add="+")
        for name in ("<Control-f>", "<Control-F>"):
            self.window.bind(name, lambda _event: self.search_field.focus_search())

    def show_search(self):
        beside = self.px(22) if self.modes is None and not self.bar.docked else 0
        self.search_field.pack(side="left", fill="x", expand=True, padx=(beside, 0))

    def fit_bar(self):
        """The brand in one line where the search beside it keeps its example, else smaller or in two."""
        bar, px = self.bar, self.px
        if bar.docked or bar.winfo_width() <= 1:
            return
        others = sum(part.winfo_reqwidth() for part in (self.modes and self.modes.frame, self.undo_pill,
                                                     self.close_mark) if part)
        self.brand.fit(bar.winfo_width() - others - px(40 + 22 + 14 + 14 + 12) - px(330))

    # ---------------------------------------------------------------------------------------- what shows

    def tab(self, key):
        """A page of the stage, made when it first shows."""
        if key not in self.tabs:
            self.tabs[key] = TABS[key](self, self.stage)
        return self.tabs[key]

    def filter_pages(self):
        """The two pages over the FilterBlade filter and the hits of the search there."""
        if self.pages is None:
            from poe2_item_filter_ui import FilterPages

            self.pages = FilterPages(self, self.stage)
        return self.pages

    def nothing_there(self):
        """Whether there is no FilterBlade filter to adjust; changes the player made earlier still show where all of them
        are gone. Where only the game has none of them chosen, the changes belong to the one before."""
        return self.state.mode == "adjust" and self.state.source() is None and (
            self.to_choose() or not (self.page["adjust"] == "changes" and self.owner.layer.rules))

    def to_choose(self):
        """Whether there are filters, but the game has none of them chosen (poe2_item_filter_rules.no_choice)."""
        return self.owner.why not in ("", "no_filter")

    def current(self):
        """What the stage holds: a FilterTab or the FilterPages."""
        mode = self.state.mode
        if self.done:
            return self.tab("done")
        if self.nothing_there():
            return self.tab("empty")
        if self.query:
            return self.tab("hits") if mode == "build" else self.filter_pages()
        page = self.page[mode]
        return self.filter_pages() if page in ("filter", "changes") else self.tab(page)

    def show(self):
        """Bring the right page on the stage and mark it above."""
        self.close_colors()
        view = self.current()
        if view is not self.shown:
            if self.shown is not None:
                self.shown.frame.pack_forget()
            self.shown = view
            view.frame.pack(fill="both", expand=True)
        if view is self.pages:
            page = self.page["adjust"]
            view.tab = page if page in ("filter", "changes") else view.tab
            view.show()
        else:
            view.changed("show")
        self.draw_head()
        if self.done or self.nothing_there():  # the cards say what the bottom line says, or there is nothing to use
            self.footer.pack_forget()
        elif not self.footer.winfo_manager():
            self.footer.pack(side="bottom", fill="x", padx=self.px(24), before=self.stage)
        self.footer.draw()

    def draw_head(self):
        """The marks above the stage: mode, page, colours, the step back."""
        mode, px = self.state.mode, self.px
        self.show_name()
        if self.modes is not None:
            self.modes.show(mode)
        changes = self.modes.pills["adjust"] if self.modes is not None else self.tracks["adjust"].pills["changes"]
        changes.set_count(len(self.owner.layer.rules))
        for widget in (*(track.frame for track in self.tracks.values()), self.colors_pill, self.back_pill,
                       self.done_title, self.done_note):
            widget.pack_forget()
        if self.done:
            self.done_title.pack(side="left")
            if self.state.source() is not None:
                self.done_note.pack(side="left", padx=(px(18), 0))
            self.back_pill.pack(side="right")
        elif not self.nothing_there() or self.owner.layer.rules and not self.to_choose():
            self.tracks[mode].show("" if self.query else self.page[mode])
            self.tracks[mode].frame.pack(side="left")
            chosen = self.state.palettes()[self.state.palette]
            self.colors_pill.button.configure(text=self.t("colors", name=words(chosen.names, self.language)))
            if mode == "build" or self.state.source() is not None:  # else there is nothing to colour
                self.colors_pill.pack(side="right")
        if self.nothing_there():
            self.search_field.pack_forget()
        elif not self.search_field.winfo_manager():
            self.show_search()
        tone = "quiet" if self.done or self.state.can_undo() else "spent"
        self.undo_pill.set_tone(tone)
        self.undo_pill.button.configure(image=sign_icon(self.window, "undo", px(17), self.palette.tones[tone][2]),
                                        compound="left")

    def show_name(self):
        """The whole name of the filter below the brand, as in the pop-up."""
        source = self.state.source() if self.state.mode == "adjust" else None
        if source is not None:
            self.name.configure(text=fit_middle(self.name, self.font(11), source.name, self.px(560)))
        self.brand.show_detail(source is not None)

    def draw_note(self, sheet, _width):
        note = self.t("kept" if self.state.in_place else "untouched")
        sheet.chip(0, self.px(21), note, tone="good", sign="check", size=12, height=36)
        return self.px(42)

    def changed(self, what):
        """The state says what is new (poe2_filter_state)."""
        if self.shown is None or not self.window.winfo_exists() or self.shown is not self.current():
            return  # the mode changes: show() brings the page of the other one, this one cannot draw it
        if self.shown is not self.pages:
            self.shown.changed(what)
        if what != "pick":
            self.draw_head()
            self.footer.draw()

    def refresh(self):
        """The game folder, the player's rules or the build may be new: read and draw again."""
        self.state.worn = None
        self.state.refresh()
        self.show()

    def set_mode(self, mode):
        self.done = False
        self.clear_search()
        self.state.set_mode(mode)
        self.show()

    def show_page(self, key):
        """Lead to a page of either mode: "questions", "loot", "prices", "filter" or "changes"."""
        self.done = False
        self.clear_search()
        if key in ("filter", "changes"):
            self.state.set_mode("adjust")
        elif key in ("questions", "prices"):
            self.state.set_mode("build")
        self.page[self.state.mode] = key
        self.show()

    def undo(self):
        """One step back in the filter at hand; from the last page back to building, where the player sees it."""
        if self.done:
            self.keep_building()
            return
        try:
            if not self.state.undo():
                return
        except (OSError, ValueError) as error:
            self.say_trouble(error)
        if self.shown is self.pages and self.pages is not None:
            self.pages.show()

    def _undo_key(self, _event):
        if not isinstance(self.window.focus_get(), tk.Entry):
            self.undo()

    # ---------------------------------------------------------------------------------------- the search

    def search_later(self):
        """The hits follow the typing after a short pause, so a word typed fast builds its cards once."""
        if self.search_job is not None:
            self.window.after_cancel(self.search_job)
        self.search_job = self.window.after(SEARCH_PAUSE, self.run_search)

    def run_search(self):
        self.search_job = None
        query = self.search_field.query.get().strip()
        if query == self.query:
            return
        self.query, self.done = query, False
        self.show()

    def clear_search(self):
        if self.search_field.query.get():
            self.search_field.query.set("")
        if self.search_job is not None:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        self.query = ""

    def end_search(self):
        shown = bool(self.query)
        self.clear_search()
        if shown:
            self.show()

    # ---------------------------------------------------------------------------------------- the bottom line

    def draw_footer(self, sheet, width):
        """The filter's name, the steps into the game and the main button."""
        px, colors, state = self.px, self.palette, self.state
        middle = px(36)
        font = self.font(12, "bold")
        name = fit_middle(sheet, font, state.file_name() or self.t("none"), width * .22 - px(50))
        wide = measure(sheet, font, name) + px(56)
        fill = mix_color(colors.shell, colors.text, .09)
        sheet.said.append(name)
        sheet.paint.box(0, middle - px(23), wide, middle + px(23), px(23), fill, tags=("menu",))
        sheet.create_text(px(20), middle, text=name, anchor="w", fill=colors.text, font=font, tags=("menu",))
        sheet.paint.image(self.looks.glyph("caret", colors.text), wide - px(23), middle, tags=("menu",))
        sheet.click("menu", self.open_menu)
        use = self.t("use")
        button = measure(sheet, self.font(15, "bold"), use) + px(64)
        sheet.button(width - button, middle - px(29), width, use, self.use, size=15, height=58)
        self.draw_steps(sheet, wide + px(28), width - button - px(24), middle)
        return px(80)

    def draw_steps(self, sheet, left, right, middle):
        px, colors, state = self.px, self.palette, self.state
        if self.owner.folder() is None:  # no step leads anywhere without it
            chip = {"text": self.t("folder_chip"), "tone": "bad"}
            size = next((size for size in (13, 12, 11, 10) if sheet.chip_size(chip, size) <= right - left), 9)
            sheet.chip(left, middle, chip["text"], tone="bad", size=size, height=40)
            return
        saved = state.saved()
        steps = [(self.t("save"), "", saved), (self.t("choose"), "", saved and state.in_game()),
                 (self.t("then"), self.t("reload"), False)]
        disc, gap = px(32), px(10)

        def length(size, line, room):
            font = self.font(size)
            return sum(disc + gap + measure(sheet, font, text) + (px(32) + measure(sheet, font, more) if more else 0)
                       for text, more, _done in steps) + (len(steps) - 1) * (line + 2 * room)

        # In a narrow tab first the steps move together, then their letters get smaller; a step left out would leave
        # the player without the way to the finished filter.
        sizes = [(size, px(line), px(room)) for line, room in ((26, 12), (12, 6)) for size in (12, 11, 10)]
        sizes += [(9, px(12), px(6)), (9, px(6), px(3))]
        size, line, room = next((found for found in sizes if length(*found) <= right - left), sizes[-1])
        while steps and length(size, line, room) > right - left:
            steps.pop()
        font, x = self.font(size), left
        ink = mix_color(colors.text, colors.shell, .12)
        for index, (text, more, done) in enumerate(steps):
            if index:
                sheet.create_rectangle(round(x + room), middle - 1, round(x + room + line), middle + 1, width=0,
                                       fill=mix_color(colors.shell, colors.text, .15))
                x += line + 2 * room
            sheet.paint.disc(x + disc / 2, middle, disc, GOOD_FILL if done else colors.field)
            if done:
                sheet.paint.image(sign_icon(sheet, "check", px(18), GOOD), x + disc / 2, middle)
            else:
                sheet.create_text(round(x + disc / 2), middle, text=str(index + 1), fill=colors.text,
                                  font=self.font(12, "bold"))
            x += disc + gap
            sheet.said.append(text)
            sheet.create_text(round(x), middle, text=text, anchor="w", fill=ink, font=font)
            x += measure(sheet, font, text)
            if more:
                sheet.said.append(more)
                sheet.paint.image(sign_icon(sheet, "refresh", px(19), colors.text), x + px(16), middle)
                sheet.create_text(round(x + px(32)), middle, text=more, anchor="w", fill=ink, font=font)
                x += px(32) + measure(sheet, font, more)

    def menu(self):
        """What the filter goes over, and its name."""
        menu, state = PlanMenu(self.footer, self.looks, size=12), self.state
        source = state.source()
        if state.mode == "build":
            menu.add_command(label=self.t("rename"), command=self.rename)
            menu.add_separator()
        menu.add_command(label=self.t("base"), state="disabled")
        for each in state.sources:
            if each.runbook:
                continue
            if source is not None and each.key == source.key:
                menu.current = len(menu.entries)
            menu.add_command(label=("✓  " if menu.current == len(menu.entries) else "     ") + each.name
                             + (" (online)" if each.online else ""), command=lambda each=each: self.choose_source(each))
        if state.mode == "build":
            if source is None:
                menu.current = len(menu.entries)
            menu.add_command(label=("✓  " if source is None else "     ") + self.t("own"),
                             command=lambda: state.choose_source("own"))
        return menu

    def open_menu(self, at=None):
        """The menu above its pill at the bottom, or below it where the screen has no room above. at: the point below a
        button elsewhere."""
        menu, px = self.menu(), self.px
        if at is not None:
            menu.post(*at)
            if menu.popup is not None:
                menu.follow(self.window, at[0] - self.window.winfo_rootx(), at[1] - self.window.winfo_rooty())
            return
        x, y = self.footer.winfo_rootx(), self.footer.winfo_rooty() + px(10)
        menu.post(x, y + px(52))
        popup = menu.popup
        if popup is not None:
            top = self.window
            above = y - popup.winfo_reqheight()
            if above >= top.winfo_vrooty():
                popup.geometry(f"+{x}+{above}")
                menu.follow(top, x - top.winfo_rootx(), above - top.winfo_rooty())

    def choose_source(self, source):
        if self.state.mode == "build":
            self.state.choose_source(source.key)
            return
        self.filter_pages().choose_source(source)
        self.refresh()

    def rename(self):
        prompt = PlanPrompt(self.window, self.looks, self.t("rename_title"), fields=(("", self.state.plan.name),),
                            accept=self.t("ok"), cancel=self.t("cancel"))
        if prompt.result:
            self.state.rename(prompt.result[0])

    def use(self):
        """The main button: write the filter beside the FilterBlade one and say what to do in the game."""
        try:
            self.state.write()
        except FileNotFoundError:
            self.notice.show(self.t("no_folder") if self.owner.folder() is None else self.t("none"))
            return
        except (OSError, ValueError) as error:
            logging.exception("Itemfilter: Speichern fehlgeschlagen.")
            self.say_trouble(error)
            return
        self.clear_search()
        if self.state.in_game():  # the player knows the way: only the reload is left
            self.show()
            self.notice.show(self.t("saved_reload", name=self.state.file_name()), seconds=6)
            return
        self.done = True
        self.show()

    def keep_building(self):
        self.done = False
        self.show()

    # ---------------------------------------------------------------------------------------- colours

    def open_colors(self):
        """The colour sets with labels as they lie in the game; a second click closes them."""
        if self.colors_card is not None:
            self.close_colors()
            return
        px, colors = self.px, self.palette
        ground = mix_color(colors.shell, colors.text, .06)
        card = self.colors_card = RoundCard(self.content, self.looks, fill=ground, edge=ground, ground=colors.shell,
                                            padx=16, pady=16, radius=px(18))
        sheet = self.colors_sheet = Sheet(card.body, self, self.draw_colors, ground)
        sheet.pack(fill="both", expand=True)
        width = px(660 if len(self.state.palettes()) == 4 else 968)
        sheet.show(width - 2 * px(16))
        card.place(relx=1, x=-px(24), y=self.head.winfo_y() + self.head.winfo_height() + px(8), anchor="ne", width=width)
        card.tk.call("raise", card._w)

    def close_colors(self):
        if self.colors_card is not None:
            self.colors_card.destroy()
            self.colors_card = self.colors_sheet = None

    def draw_colors(self, sheet, width):
        """Two by two, or the three sets alone in one row where no FilterBlade filter lies below."""
        px, colors, state = self.px, self.palette, self.state
        gap, tall = px(12), px(248)
        palettes, reach = state.palettes(), state.palette_reach()
        columns = 2 if len(palettes) == 4 else len(palettes)
        wide = (width - (columns - 1) * gap) / columns
        for index, (key, palette) in enumerate(palettes.items()):
            x, y = (index % columns) * (wide + gap), (index // columns) * (tall + gap)
            tag = f"palette:{key}"
            fill = SELECT if key == state.palette else colors.field
            sheet.paint.box(x, y, x + wide, y + tall, px(16), fill, tags=(tag,))
            sheet.paint.box(x + px(8), y + px(8), x + wide - px(8), y + tall - px(46), px(12), STONE, over=fill,
                            tags=(tag,))
            row = y + px(20)
            for name, label in state.palette_labels(key):
                text = base_words(name, self.language)
                draw_label(sheet, px, x + wide / 2, row, text, label, tags=(tag,))
                row += label_size(sheet, px, text, label.size)[1] + px(10)
            sheet.words(x + wide / 2, y + tall - px(38), words(palette.names, self.language), 13, "bold",
                        align="center", width=wide - px(20), limit=1, tags=(tag,))
            if key and reach != "all":
                sheet.info(x + wide - px(22), y + tall - px(23), fill, tags=(tag,),
                           tip=(self.t(f"reach_{reach}"), self.t(f"reach_{reach}_hint")))
            sheet.click(tag, lambda key=key: self.choose_colors(key))
        rows = -(-len(palettes) // columns)
        return rows * tall + (rows - 1) * gap

    def say_trouble(self, error):
        self.notice.show(self.t("failed", error=trouble_words(error, self.language)))

    def choose_colors(self, key):
        self.close_colors()
        try:
            self.state.set_palette(key)
        except (OSError, ValueError) as error:
            self.say_trouble(error)
        if self.shown is self.pages and self.pages is not None:
            self.pages.show()

    # ---------------------------------------------------------------------------------------- the end

    def _destroyed(self, event):
        if event.widget is self.window:
            self.stop_search()
            self.hint.hide()
            self.state.close()

    def stop_search(self):
        if self.search_job is not None:
            self.window.after_cancel(self.search_job)
            self.search_job = None

    def close(self):
        self.notice.hide()
        self.hint.hide()
        self.stop_search()
        self.state.close()
        self.window.destroy()
