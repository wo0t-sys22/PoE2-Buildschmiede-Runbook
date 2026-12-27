"""FilterBlade as a page of the HUD (Fabi, 27.12.2026: "direkt im Runbook geht es nicht oder?"): the Runbook's side of
poe2_browser_window while it has no frame of its own.

The engine runs in the window's process, so its picture cannot be a widget. The page leaves a hole in the see-through HUD
(the colour key), and the window lies directly below the HUD at that place: whatever the HUD opens stays above it, and
every click into the hole reaches the browser. The window goes where the HUD goes and rests while the page does not show.

Without a see-through HUD (second monitor), while the HUD is hidden or lets every click through, and for the first steps,
FilterBlade has its own window.
"""

from __future__ import annotations

import tkinter as tk

from poe2_browser_window import GROUND, WORDS
from poe2_language import display_label
from poe2_overlay_base import TRANSPARENT
from poe2_overlay_lookup import make

FILTERBLADE = "filterblade"  # the target of the page's entry
HEIGHT = 640  # logical pixels the page asks the HUD for; it takes what the HUD's height leaves
POLL_MS, WAIT_MS = 100, 25
OWN_WINDOW = ("FilterBlade öffnen", "FilterBlade öffnen", "Open FilterBlade")


def page_open(guide):
    entry = guide.lookup_entry
    return (entry is not None and entry.target == FILTERBLADE and guide.guide_section == "lookup"
            and not guide.notes_open)


def render_filterblade(guide, parent):
    """What lies below the hole: the height the page asks for, and the way to the window where it has no hole."""
    room = tk.Frame(parent, bg=guide.hud_bg, height=guide.layout.px(HEIGHT))
    room.pack(fill="x")
    room.pack_propagate(False)
    room.button = guide.small_button(room, display_label(OWN_WINDOW, guide.app.language), guide.app.show_item_filter_window)
    guide.route_rows.filter_room = room
    page = guide.app.browser_page
    _offer(guide, page is None or not page.possible())


def _offer(guide, window):
    """The button stands only where there is no hole: below it, it would still answer the clicks on the locked HUD."""
    room = getattr(guide.route_rows, "filter_room", None)
    if room is None or not room.winfo_exists() or window == bool(room.button.winfo_manager()):
        return
    if window:
        room.button.pack(anchor="w", pady=guide.layout.px(4))
    else:
        room.button.pack_forget()


class BrowserPage:
    def __init__(self, app, browser):
        self.app, self.browser, self.native = app, browser, browser.native
        self.guide = self.hole = None  # the HUD window whose page it is, and the hole in it
        self.docked = None  # the language the window was docked in, None while it is not
        self.handle = None  # the window itself, once it stands without its frame
        self.large = False  # it is a large window of its own
        self.gone = False  # it ended while its page was open: not started again before the page was left
        self.job = self.soon = None

    # Opening and leaving ----------------------------------------------------------------------------------------------

    def possible(self):
        """Whether the HUD can show the page now."""
        app, guide = self.app, self.app.current
        return bool(app.color_key and app.hud_visible and guide is not None
                    and not guide.desktop_mode and not app.locked_mouse_passthrough
                    and guide.lookup_entry_available(self.entry()))

    def entry(self):
        return make("tools", display_label(WORDS["title"], self.app.language), FILTERBLADE)

    def window(self, word):
        """ "show" or "toggle": the window of its own, no longer the page's."""
        self.docked = self.handle = None
        getattr(self.browser, word)(self.app.language)
        self.schedule()  # hears its button from now on

    def open(self):
        guide = self.app.current
        if guide.content_hidden:
            guide.toggle_content()
        if page_open(guide):
            return
        elsewhere = guide.guide_section != "lookup" or guide.notes_open
        if elsewhere:
            # Back leads to where the player was, not to the search's start page.
            guide._remember_search_origin()
            if guide.notes_open:
                guide.close_notes(restore_collapse=False)
            guide.reset_lookup()
            guide.guide_section = "lookup"
            guide._layout_controls()
            guide._style_tabs()
        guide._set_lookup("tools", entry=self.entry())
        if elsewhere:
            guide.lookup_history.clear()

    def leave(self):
        guide = self.app.current
        if guide is not None and page_open(guide):
            guide._search_back()
        self.sync()

    # The window below the hole ----------------------------------------------------------------------------------------

    def schedule(self):
        if self.soon is None and not self.app.closed:
            self.soon = self.app.root.after_idle(self.sync)

    def spot(self):
        """(x, y, width, height) of the hole on the screen, None while the page does not show."""
        guide, hole = self.guide, self.hole
        if hole is None or not hole.winfo_viewable() or hole.winfo_width() <= 1 or hole.winfo_height() <= 1:
            return None
        # Where the window really is: Tk hears of a move only later.
        rect = self.native.positioned_at(self.native.hwnd(guide.window))
        if not rect:
            return None
        return (rect[0] + hole.winfo_rootx() - guide.window.winfo_rootx(),
                rect[1] + hole.winfo_rooty() - guide.window.winfo_rooty(), hole.winfo_width(), hole.winfo_height())

    def _cut(self, guide):
        """The hole over the page of `guide`, None: no hole."""
        if self.guide is not guide and self.hole is not None:
            if self.hole.winfo_exists():
                self.hole.destroy()
            self.hole = None
            if self.guide.click_targets:
                self.guide.click_targets.schedule()  # it closes there again
        self.guide = guide
        if guide is None:
            return
        if self.hole is None:
            self.hole = tk.Frame(guide.body, bd=0, highlightthickness=0)
            self.hole.place(in_=guide.route, x=0, y=0, relwidth=1, relheight=1)
            self.hole.bind("<Configure>", lambda _event: self.schedule())
        # See-through only while the window lies below it: never a look at the game in between.
        colour = TRANSPARENT if self.handle else GROUND
        if self.hole.cget("bg") != colour:
            self.hole.configure(bg=colour)
            if guide.click_targets:
                guide.click_targets.schedule()
        tk.Misc.tkraise(self.hole)

    def sync(self):
        """The window as the HUD's page needs it now. Runs after every change of the HUD and, while the process lives,
        ten times a second: a click brings the window forward, another program changes the order."""
        for job in (self.soon, self.job):
            if job is not None:
                self.app.root.after_cancel(job)
        self.soon = self.job = None
        if self.app.closed:
            return
        self._hear()
        guide = self.app.current
        shows = guide is not None and page_open(guide)
        self.gone = self.gone and shows
        possible = shows and self.possible()
        if shows:
            _offer(guide, not possible)
        self._cut(guide if possible and not self.gone and not guide.content_hidden else None)
        if self.native is not None:
            self.native.note_game()
        if self.handle and not self.native.is_window(self.handle):
            self.handle = None
        spot = self.spot()
        if spot is None:
            self._put_away()
        elif self.docked != self.app.language:
            self.docked, self.handle, self.large = self.app.language, None, False
            self.browser.dock(self.app.language, spot)
        elif self.handle:
            self.native.place_below(self.handle, guide.window, spot)
        if self.docked and not self.browser.running():
            # No engine (the page is open in the player's own browser by now), or it was ended.
            self.docked, self.handle, self.gone = None, None, True
            self._cut(None)
            guide._search_back()
        if self.browser.running():
            self.job = self.app.root.after(WAIT_MS if self.docked and not self.handle else POLL_MS, self.sync)

    def follow(self):
        """The HUD is being dragged."""
        if self.handle and (spot := self.spot()):
            self.native.place_below(self.handle, self.guide.window, spot)

    def _put_away(self):
        if self.docked:
            self.docked = self.handle = None
            self.native.return_to_game(companion=True)
            self.browser.away(self.app.language)

    def _hear(self):
        for word, *values in self.browser.heard():
            if word == "docked" and self.docked:
                self.handle, self.large = int(values[0]), False
            elif word == "large":
                self.docked, self.handle, self.large = None, None, True
                if page_open(self.app.current):
                    self.app.current._search_back()
            elif word == "small":
                if self.possible():
                    self.open()
                else:
                    self.large = False
                    self.browser.small(self.app.language)

    def close(self):
        for job in (self.soon, self.job):
            if job is not None:
                self.app.root.after_cancel(job)
        self.soon = self.job = self.handle = None
