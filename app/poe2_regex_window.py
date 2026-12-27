"""The search text tool as its own large window, beside the HUD's page and never in its place (Fabi, 23.12.2026, L316:
"Großes Fenster: B"; for every large window L286).

Above stand the kinds of items and the templates to fold out, as on the website, below them the sentence in large letters,
then the choice for its open part beside a stash of example items that
light up as in the game, at the foot the text with its button. The drawing is poe2_regex_board's, shared with the HUD.
"""

import tkinter as tk

from poe2_build_import_interface_controls import PlanLooks, RoundCard
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_language import display_label
from poe2_overlay_controls import bind_own, brand_title, watch
from poe2_overlay_layout import text_share
from poe2_regex_board import HINTS, Board, names
import poe2_regex_sentence as logic
from poe2_sheet import HeadBar, Hint, KeptPlace, Panel, SearchField, Sheet
from poe2_tool_dock import tool_window

TITLE = "Regex-Tool", "Regex-Tool", "Regex Tool"
SAID = 2600  # ms a message stands
STASH_WIDTH = 440
MENU_WIDTH = 980


class RegexWindow(KeptPlace):
    """app: the Runbook."""
    place_key = "regex_window"
    first_size, least_size = (1500, 950), (1080, 700)
    entry_type = tk.Entry

    def __init__(self, app):
        self.app, self.jobs = app, {}
        self.load_place()
        self.window = tool_window(app)
        self.query = tk.StringVar(self.window)
        self.hint = Hint(self)
        self.board = Board(self, app.regex_state, large=True)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.dress()
        self.place()
        self.build()
        self.window.bind("<Escape>", self.escape)
        self.window.bind("<Button-1>", self.pressed, add="+")
        for sequence in ("<Control-f>", "<Control-F>"):
            self.window.bind(sequence, self.to_search)
        bind_own(self.window, "<Configure>", lambda: self.run("place", 600, self.remember_place))
        # Also when the window goes without close(), with the Runbook: a job left behind would call a deleted command.
        bind_own(self.window, "<Destroy>", self.gone)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # Helpers --------------------------------------------------------------------------------------------------

    def font(self, size=10, weight="normal"):
        return self.family, self.looks.pt(max(1, round(size))), weight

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

    def flash(self, text):
        self.hint.hide()
        self.hint.show(text, "", self.window.winfo_rootx() + self.px(40), self.foot.winfo_rooty() - self.px(70))
        self.run("said", SAID, self.hint.hide)

    def gone(self):
        self.stop()
        self.hint.hide()
        self.board.close()

    def close(self):
        self.remember_place()
        self.window.destroy()
        if getattr(self.app, "regex_window", None) is self:
            self.app.regex_window = None

    # Layout -----------------------------------------------------------------------------------------------------

    def style_key(self):
        return self.app.language, repr(self.app.theme), chrome_family(self.app), chrome_family(self.app, heading=True), \
            text_share(self.app)

    def dress(self):
        """Language, colours and fonts of the Runbook as they are now."""
        app = self.app
        self.styled, self.language = self.style_key(), app.language
        self.palette, self.family = plan_palette(schmiedeplan_theme(app.theme)), chrome_family(app)
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, self.family, scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        self.px = self.looks.px
        self.window.title(brand_title(display_label(TITLE, self.language)))
        self.window.configure(bg=self.palette.shell)

    def restyle(self):
        """Follows another language, theme or font; the search and its open part stay."""
        if not self.window.winfo_exists() or self.styled == self.style_key():
            return
        self.hint.hide()
        self.stop()
        self.content.destroy()
        self.board.sheets, self.board.entry, self.board.on_part = {}, None, None
        self.dress()
        self.build()
        self.looks.dress(self.window, caption=self.palette.bar)

    def build(self):
        board, colors, px = self.board, self.palette, self.px
        content = self.content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        bar = HeadBar(content, self, display_label(TITLE, self.language), alone=True)
        self.brand, self.close_mark = bar.brand, bar.close_mark

        kinds = tk.Frame(content, bg=colors.shell, padx=px(26))
        kinds.pack(fill="x", pady=(px(16), px(14)))
        self.kinds = board.sheets["kinds"] = Sheet(kinds, self, board.kinds, colors.shell)
        self.kinds.pack(fill="x")

        card = RoundCard(content, self.looks, fill=colors.card, edge=colors.card, ground=colors.shell, padx=28, pady=22,
                         radius=px(18))
        card.pack(fill="x", padx=px(26))
        board.sheets["sentence"] = Sheet(card.body, self, board.sentence, colors.card)
        board.sheets["sentence"].pack(fill="x")

        foot = tk.Frame(content, bg=colors.bar, padx=px(26), pady=px(18))
        foot.pack(side="bottom", fill="x")
        self.foot = board.sheets["foot"] = Sheet(foot, self, board.foot, colors.bar)
        self.foot.pack(fill="x")

        stage = tk.Frame(content, bg=colors.shell)
        stage.pack(fill="both", expand=True, padx=px(26), pady=px(16))
        stage.grid_propagate(False)  # its columns ask for one pixel: Tk would not lay them out anew at another width
        stage.rowconfigure(0, weight=1)
        stage.columnconfigure(0, weight=1)
        stage.columnconfigure(1, minsize=px(STASH_WIDTH))
        self.pick = Panel(stage, self, board.picker)
        self.pick.grid(row=0, column=0, sticky="nsew")
        board.sheets["picker"] = self.pick.sheet
        self.build_head()
        self.side = Panel(stage, self, board.stash)
        self.side.grid(row=0, column=1, sticky="nsew", padx=(px(16), 0))
        board.sheets["stash"] = self.side.sheet
        # The templates lie over the sentence; the frame around them keeps a little distance to what is below.
        self.menu = tk.Frame(content, bg=colors.shell, padx=px(8), pady=px(8))
        board.sheets["ready"] = Sheet(self.menu, self, self.draw_menu, colors.shell)
        board.sheets["ready"].pack(fill="x")
        self.shown = None
        board.on_part = self.follow
        self.follow()

    def build_head(self):
        """The question above the choice, beside it the field that narrows the modifiers; both stay when it scrolls."""
        board, colors, px = self.board, self.palette, self.px
        head = tk.Frame(self.pick.body, bg=colors.card, height=px(46))
        head.pack_propagate(False)
        head.pack(side="top", fill="x", padx=px(10), pady=(px(2), px(12)), before=self.pick.scroll.frame)
        place = self.search_card = tk.Frame(head, bg=colors.card, width=px(400), height=px(42))
        place.pack_propagate(False)
        head.bind("<Configure>", lambda event: place.configure(width=min(px(400), round(event.width * .52))))
        entry = self.search = SearchField(place, self.looks, "", variable=self.query,
                                          on_clear=lambda: self.query.set(""))
        entry.pack(fill="both", expand=True)
        self.head = board.sheets["head"] = Sheet(head, self, board.title, colors.card)
        self.head.pack(side="left", fill="x", expand=True, pady=px(6))
        watch(entry, self.query, self.typed)
        self.typed()

    def draw_menu(self, sheet, width):
        """The templates on their round card; nothing while they are folded in."""
        if not self.board.menu:
            return 1
        pad, ground = self.px(12), sheet.ground
        sheet.ground = self.palette.card
        try:
            height = self.board.templates(sheet, width - 2 * pad) + 2 * pad
        finally:
            sheet.ground = ground
        sheet.move("all", pad, pad)
        sheet.paint.box(0, 0, width, height, self.px(18), self.palette.card, over=ground, tags=("card",))
        sheet.tag_lower("card")
        return height

    def place_menu(self):
        """The templates below their button, at the right edge of the row."""
        menu, px = self.menu, self.px
        if not self.board.menu:
            menu.place_forget()
            return
        room = self.content.winfo_width() - 2 * px(26) + 2 * px(8)
        menu.place(relx=1, x=-px(18), anchor="ne", width=min(room, px(MENU_WIDTH)),
                   y=self.kinds.winfo_rooty() - self.content.winfo_rooty() + self.kinds.winfo_reqheight() - px(1))
        menu.lift()

    def pressed(self, event):
        """A click beside the templates folds them in; the row above them has its own say."""
        widget = str(event.widget)
        if self.board.menu and widget != str(self.kinds) and not widget.startswith(str(self.menu)):
            self.board.fold()

    # The search field ---------------------------------------------------------------------------------------------

    def typed(self, *_):
        words = self.query.get()
        if words.strip() != self.board.query:
            self.board.query = words.strip()
            self.board.whole = set()
            self.board.draw("picker")
            self.pick.top()

    def follow(self):
        """Another part of the sentence: the field shows only above the modifiers, empty, and the choice starts at its
        top."""
        board = self.board
        self.place_menu()
        if not board.query and self.query.get():
            self.query.set("")
        self.search.set_words(names(HINTS[logic.category(board.search)], self.language))
        listing = not board.heading()[1]
        if listing and not self.search_card.winfo_manager():
            self.search_card.pack(side="right", before=self.head)
        elif not listing:
            self.search_card.pack_forget()
        if self.shown != board.part:
            self.shown = board.part
            self.pick.top()

    def to_search(self, _event=None):
        if self.board.heading()[1]:
            self.board.open("want")
        self.search.focus_set()
        return "break"

    def escape(self, _event=None):
        if self.board.menu:
            self.board.fold()
        elif self.query.get():
            self.query.set("")
        elif self.board.heading()[1]:
            self.board.open("want")
        else:
            self.close()
        return "break"
