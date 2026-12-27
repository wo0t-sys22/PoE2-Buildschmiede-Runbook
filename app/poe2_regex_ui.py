"""The search text tool in the HUD: the kinds of items, the sentence, the choice for its open part below it and, always
in sight at the HUD's foot, the text with its button (draft B, L316). The drawing is poe2_regex_board's, shared with the
large window."""

from functools import partial
import tkinter as tk

from poe2_build_import_interface_workspace import plan_palette
from poe2_hud_cards import drawn_card, unit
from poe2_mod_icons import sign_icon
from poe2_overlay_controls import GuideSearchEntry
from poe2_regex_board import Board, RegexState  # noqa: F401 - RegexState is the app's
from poe2_sheet import Hint, Sheet


def copy_regex(window, result, language, *, feedback=None):
    english = language == "en"
    try:
        window.window.clipboard_clear()
        window.window.clipboard_append(result)
    except tk.TclError:
        window.flash("Could not copy." if english else "Kopieren fehlgeschlagen.")
    else:
        window.flash(feedback or ("Search copied. Paste into the in-game search box with Ctrl+F." if english
                                  else "Suchtext kopiert. Im Spiel mit Strg+F einfügen."))


class CardSheet(Sheet):
    """A sheet that is a round card of the HUD: its content keeps an edge, the card lies behind it."""

    def __init__(self, parent, owner, content, edge):
        super().__init__(parent, owner, content, drawn_card(owner.view))
        self.edge = edge
        self.configure(bg=owner.view.hud_bg)

    def render(self, width):
        edge = self.px(self.edge)
        height = super().render(width - 2 * edge) + 2 * edge
        self.move("all", edge, edge)
        self.paint.box(0, 0, width, height, self.px(14), self.ground, over=self.owner.view.hud_bg, tags=("card",))
        self.tag_lower("card")
        return height


class HudRegex:
    """The page's owner of its sheets: the HUD's colours, letters and lengths."""
    entry_type = GuideSearchEntry

    def __init__(self, view, parent):
        self.view, self.app, self.window = view, view.app, view.window
        self.language, self.palette, self.flash = view.app.language, plan_palette(view.theme), view.flash
        self.px, self.font, self.hint = partial(unit, view), view.ui_font, Hint(self)
        state = view.app.regex_state
        # A page drawn anew (another width, language or theme) goes on where the last one stood.
        before = next((board for board in state.boards if not board.large), None)
        self.board = board = Board(self, state)
        if before is not None:
            board.part, board.query, board.whole = before.part, before.query, before.whole
            before.close()
        self.head(parent)
        kinds = board.sheets["kinds"] = Sheet(parent, self, board.kinds, view.hud_bg)
        kinds.pack(fill="x", pady=(self.px(2), 0))
        edge = board.size["edge"]
        for name, content in (("sentence", board.sentence), ("picker", board.picker)):
            sheet = board.sheets[name] = CardSheet(parent, self, content, edge)
            sheet.pack(fill="x", pady=(0, self.px(7)))
        foot = board.sheets["foot"] = Sheet(view.route_links, self, board.foot, view.hud_bg)
        foot.pack(fill="x", expand=True)
        board.on_part = self.follow
        board.sheets["sentence"].bind("<Destroy>", lambda _event: self.closed(), add="+")

    def head(self, parent):
        """The field that finds a modifier, beside it the way to the large window."""
        view, board, px = self.view, self.board, self.px
        row = tk.Frame(parent, bg=view.hud_bg)
        row.pack(fill="x")
        self.large = self.large_way()
        if self.large:
            size = view.search_height()
            sheet = board.sheets["large"] = Sheet(row, self, self.draw_large, view.hud_bg)
            sheet.configure(width=size)
            sheet.pack(side="right", padx=(px(6), 0))
        field = tk.Frame(row, bg=view.hud_bg)
        field.pack(side="left", fill="x", expand=True)
        self.field = view.inline_search(field, board.say("Mod suchen", "Find a modifier"), board.query, self.find, compact=True)
        self.field.bind("<KeyRelease>", lambda _event: self.find(self.field.get().strip()), add="+")

    def large_way(self):
        app = self.app
        if not hasattr(app, "open_regex_window") or not self.view.allows("campaign_tools"):
            return None
        return lambda: None if app.locked_mouse_passthrough else app.open_regex_window()

    def draw_large(self, sheet, _width):
        size = self.view.search_height()
        sheet.paint.disc(size / 2, size / 2, size, self.view.theme.button_color, tags=("large",))
        sheet.paint.image(sign_icon(sheet, "expand", self.px(18), self.palette.text), size / 2, size / 2, tags=("large",))
        sheet.click("large", self.large)
        sheet.tips["large"] = "", self.board.say("Groß öffnen", "Open large")
        return size

    def find(self, words):
        """Typing leads to the modifiers it fits, whatever part was open."""
        board = self.board
        if words == board.query:
            return
        listing = board.listing
        board.query = words
        if not listing:
            board.part = "want"
        board.draw(*(("picker",) if listing else ()))

    def follow(self):
        """Another part of the sentence empties the search field."""
        if not self.board.query and self.field.winfo_exists() and self.field.get():
            self.field.delete(0, "end")
            self.field.event_generate("<KeyRelease>")

    def closed(self):
        self.board.close()
        try:
            self.hint.hide()
        except tk.TclError:  # the window took its hint and timer along
            pass


def render_regex(window, parent):
    return HudRegex(window, parent)
