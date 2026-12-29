"""Closing a window by a click beside it, the option "Beim Klick daneben schließen" (Fabi, 27.12.2026: for the
runeshape book, Ritual, the Well of Souls and the others as well).

A price check that holds the keyboard sees it go (TradeDialog._focus_left). Every other window over the game leaves the
keyboard with the game and has to look at the mouse: whether a button is down and where, nothing else."""
import tkinter as tk

from poe2_trade_panel import on_panel

CLOSE_PREF = "item_check_close_on_leave"
# How often the mouse is looked at (ms), a click lasts longer; while the option is off, how often it is asked for.
TICK, REST = 30, 500
# A window's own frame counts as the window (pixels).
FRAME = 8


def closes_beside(app):
    return (getattr(app, "prefs", None) or {}).get(CLOSE_PREF, False) is True


def on_runbook(window, point):
    """Whether a window of the Runbook lies under the point: the HUD, a price check, a menu, a tooltip. Where it lets
    clicks through to the game (Linux: click_region), it does not count."""
    try:
        found = window.winfo_containing(*point)
        if found is None:
            return False
        top = found.winfo_toplevel()
        if (region := getattr(top, "click_region", None)) is None:
            return True
        x, y = point[0] - top.winfo_rootx(), point[1] - top.winfo_rooty()
        return any(left <= x < right and above <= y < below for left, above, right, below in region)
    except (KeyError, tk.TclError):
        return True


class ClickBeside:
    """Watches the mouse while `window` is open and calls `leave` at a click beside it."""

    def __init__(self, window, app, leave, *, caption=0):
        self.window, self.app, self.leave, self.caption = window, app, leave, caption
        self.native = getattr(app, "native", None)
        self.held, self.job = True, None  # the click that opened the window is none beside it
        if all(callable(getattr(self.native, name, None)) for name in ("pointer", "mouse_button_held")):
            window.bind("<Destroy>", self._gone, add="+")
            self._look()

    def _gone(self, event):
        if event.widget is self.window and self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None

    def _look(self):
        self.job = None
        watching = closes_beside(self.app)
        if watching:
            before, self.held = self.held, bool(self.native.mouse_button_held())
            if self.held and not before and self.beside(self.native.pointer()):
                self.leave()
                if not self.window.winfo_exists():
                    return
        else:
            self.held = True
        self.job = self.window.after(TICK if watching else REST, self._look)

    def beside(self, point):
        if point is None or not self.window.winfo_viewable():
            return False
        x, y = point[0] - self.window.winfo_rootx(), point[1] - self.window.winfo_rooty()
        inside = (-FRAME <= x < self.window.winfo_width() + FRAME
                  and -FRAME - self.caption <= y < self.window.winfo_height() + FRAME)
        return not inside and not on_runbook(self.window, point) and not on_panel(self.app, point)
