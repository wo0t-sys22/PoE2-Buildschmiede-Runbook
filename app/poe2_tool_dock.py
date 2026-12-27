"""The large tools inside the window of the second monitor (Fabi, 23.12.2026: "Im Zweitmonitor-Modus sollten die großen
Tools direkt in diesem Fenster aufgehen, per Rechtsklick in einem neuen Tab"; windows of their own are for the HUD).

A tool builds its window with tool_window(app). Beside the HUD that is a toplevel; on the second monitor it is a
ToolDock, a frame that answers to what the tools ask of their window and lies over the page of a tab below the HUD's
main buttons. DockTabs is the HUD's side of it. A tool exists once: it is in one tab at a time.
"""

from __future__ import annotations

from contextlib import contextmanager
import tkinter as tk

_docks: dict[str, str] = {}  # path of a dock -> path of the window it lies in
_build = tk.BaseWidget.__init__


def _built(self, *args, **options):
    """Tk gives every widget the bindings of its toplevel. Inside a dock those are the dock's: Escape or the wheel in
    a tool must not reach the HUD around it, and the tool's own keys must reach the tool."""
    _build(self, *args, **options)
    for dock, window in _docks.items():
        if self._w.startswith(dock + "."):
            tags = self.bindtags()
            if window in tags:
                self.bindtags(tuple(dock if tag == window else tag for tag in tags))
            break


tk.BaseWidget.__init__ = _built


def tool_window(app):
    """What a large tool is drawn in."""
    guide = getattr(app, "current", None)
    if getattr(app, "second_monitor_mode", False) and hasattr(guide, "show_tool"):
        return ToolDock(guide)
    return tk.Toplevel(app.root)


def is_docked(window):
    return getattr(window, "docked", False)


class ToolDock(tk.Frame):
    docked = True

    def __init__(self, guide):
        super().__init__(guide.window, bd=0, highlightthickness=0, bg=guide.hud_bg)
        self.guide, self.name, self.least, self.on_close = guide, "", (1, 1), self.destroy
        self.path = str(self)
        self.bindtags((self.path, "Frame", "all"))
        _docks[self.path] = str(guide.window)

    def destroy(self):
        _docks.pop(self.path, None)
        super().destroy()
        self.guide.tool_gone(self)

    # What a tool asks of its window ------------------------------------------------------------------------------

    def title(self, text=None):
        if text is None:
            return self.name
        self.name = text.split(" · ", 1)[-1]  # the brand is the HUD's own
        self.guide.tool_renamed()

    def protocol(self, name=None, work=None):
        if name == "WM_DELETE_WINDOW" and work is not None:
            self.on_close = work

    def geometry(self, size=None):
        return f"{self.winfo_width()}x{self.winfo_height()}+{self.winfo_rootx()}+{self.winfo_rooty()}"

    def minsize(self, width=None, height=None):
        if width is None:
            return self.least
        self.least = width, height

    def state(self, new=None):
        return "normal" if self.guide.tool_shown() is self else "withdrawn"

    def attributes(self, *_options):
        return 0

    def _nothing(self, *_args, **_options):
        """The place on the screen and the edge are the HUD's."""

    withdraw = iconify = resizable = transient = lower = iconphoto = overrideredirect = _nothing
    wm_attributes, wm_title, wm_geometry, wm_state = attributes, title, geometry, state

    def lift(self, *_above):
        self.guide.show_tool(self)

    deiconify = tkraise = lift

    def focus_force(self):
        self.focus_set()


class DockTabs:
    """The HUD's part (GuideWindow): which tool lies over the open tab."""
    tool_job = None  # what waits for the end of a closed tool
    page_due = False  # the page below a tool, or one with several changes to come, is behind what it should show
    held_back = False
    due_scroll = None  # (which page, its scroll position) of a page that waits, from the tab one came back to
    docks_quiet = False  # while a tool is built anew in another look: it takes its old tab, it does not come forward

    def tool_shown(self):
        return self.page_tabs[self.page_tab_index].tool

    def page_covered(self):
        """True while a tool lies over the page: nobody sees it, so it is drawn when the tool goes (GuideWindow.update).
        Going from one tool's tab to another's drew the page below each time (24.12.2026)."""
        return self.desktop_mode and not self.content_hidden and self.tool_shown() is not None

    @contextmanager
    def drawn_once(self):
        """Several changes of the page and one drawing of it at the end."""
        if self.held_back:
            yield
            return
        self.held_back = True
        try:
            yield
        finally:
            self.held_back = False
        if self.page_due:
            self.draw_due()

    def draw_due(self):
        """The page as it should be by now, where it stood."""
        self.restore_route_scroll = scroll = self.waiting_scroll()
        try:
            self.update(self.app.state)
        finally:
            self.restore_route_scroll = None
        if scroll is not None and not self.page_due:
            self._scroll_widget().yview_moveto(scroll)

    def waiting_scroll(self):
        """Where the page that waits is to stand; None for any other page than the one its tab was left with: a page
        opened meanwhile starts at its top."""
        page, scroll = self.due_scroll or (None, None)
        return scroll if self.page_due and page == self._open_page() else None

    def page_scroll(self):
        """Where the page stands, or is to stand while it waits."""
        scroll = self.waiting_scroll()
        return self._scroll_widget().yview()[0] if scroll is None else scroll

    def _set_tool(self, index, dock):
        self.page_tabs[index] = self.page_tabs[index]._replace(tool=dock)

    def show_tool(self, dock):
        if self.docks_quiet or self.tool_shown() is dock:
            return
        there = next((index for index, tab in enumerate(self.page_tabs) if tab.tool is dock), None)
        if there is None:
            self._set_tool(self.page_tab_index, dock)
        else:
            fresh = self.page_tab_index
            if self.page_tabs[fresh].origin is None and fresh == len(self.page_tabs) - 1 and fresh != there:
                del self.page_tabs[fresh]  # "in a new tab", but the tool already has one
            else:
                self._store_page_tab()
            self._show_page_tab(there)
        self._make_room(dock)
        self.place_tool()
        self._sync_page_tabs()

    def leave_tool(self):
        """A page of the HUD in place of the tool; the tool keeps what it shows for the next time."""
        if self.tool_shown() is not None:
            self._set_tool(self.page_tab_index, None)
            self.place_tool()
            self._sync_page_tabs()

    def tool_renamed(self):
        if not self.docks_quiet and self.tool_shown() is not None:
            self._sync_page_tabs()

    def tool_gone(self, dock):
        """Runs in the middle of the tool's end, so nothing is drawn yet."""
        found = [index for index, tab in enumerate(self.page_tabs) if tab.tool is dock]
        for index in found:
            self._set_tool(index, None)
        if found and self.tool_job is None:
            self.tool_job = self.app.root.after_idle(self._after_tool)

    def _after_tool(self):
        self.tool_job = None
        if not self.app.closed and self.window.winfo_exists():
            self.place_tool()
            self._sync_page_tabs()

    def swap_tool(self, old, new):
        for index, tab in enumerate(self.page_tabs):
            if tab.tool is old:
                self._set_tool(index, new)
        self.place_tool()

    def _tool_top(self):
        """The room below the tabs and the main buttons."""
        parts = [part for part in (self.header, self.page_tab_bar, self.navigation) if part.winfo_ismapped()]
        return max((part.winfo_y() + part.winfo_height() for part in parts), default=0) + self.layout.px(6)

    def place_tool(self):
        shown = None if self.content_hidden else self.tool_shown()
        if shown is None and self.page_due and not self.held_back:
            self.draw_due()
        for child in self.window.winfo_children():
            if is_docked(child) and child is not shown and child.winfo_manager():
                child.place_forget()
        if shown is not None:
            top = self._tool_top()
            spot = str(top)
            if shown.winfo_manager() != "place" or shown.place_info().get("y") != spot:
                shown.place(in_=self.shell, x=0, y=top, relwidth=1, relheight=1, height=-top)
                tk.Misc.tkraise(shown)

    def _make_room(self, dock):
        """A window smaller than the tool needs grows to its least size, as far as its monitor allows."""
        window, layout = self.window, self.layout
        if window.state() != "normal":
            return
        width, height = window.winfo_width(), window.winfo_height()
        wide, high = max(width, dock.least[0]), max(height, dock.least[1] + self._tool_top())
        left, top, right, bottom = layout._work_area(layout.x, layout.y, width, height)
        wide, high = min(wide, max(width, right - left)), min(high, max(height, bottom - top - layout.px(34)))
        if (wide, high) != (width, height):
            layout.capture_desktop_geometry()
            x, y = max(left, min(layout.x, right - wide)), max(top, min(layout.y, bottom - high))
            layout.place(x, y, wide, high)
