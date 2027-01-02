"""GGG's Trade site beside the price check (Fabi, 27.12.2026: "B", the panel at the side): the Runbook's side of
poe2_browser_window's TRADE.

Like FilterBlade's page the site runs in a process of its own, in a window without a frame that the Runbook places
directly below the price window in the order of the windows: right of it, at its height, left of it where the right has
no room. It goes where the price check goes and rests with it. The player logs in there once; the Runbook reads neither
the page nor its cookies, and presses nothing on it. Only where the player wants it in the stream does the window's picture
go to the OBS page, unread (hud_stream.TRADE_PREF).

One panel serves every price check. Linux and a Windows without the engine open the player's own browser instead."""

import logging
import sys
import tkinter as tk

from poe2_browser_window import TRADE, Browser, trade_address
from poe2_price_switch import newest_window
from poe2_trade_site import trade_site_url

WIDTH_PREF = "trade_panel_width"
WIDE, LEAST, GAP = 600, 360, 6  # logical pixels
POLL_MS, WAIT_MS = 100, 25
IDLE_MS = 10 * 60 * 1000  # the engine's processes end that long after the last price check with the panel


def beside(price, area, wide, least, usual, gap, keep=None):
    """(x, y, width, height, side) of the panel beside the window `price` (x, y, width, height) on the monitor `area`
    (left, top, right, bottom); side: 1 right of it, 0 left. Right while the usual width fits there, else left, else
    where there is more room; None where neither side has `least`. keep: the side it must stay on, whatever the room."""
    x, y, width, height = price
    room = {1: area[2] - (x + width + gap), 0: x - gap - area[0]}
    enough = min(wide, usual)
    side = keep if keep is not None else next((side for side in (1, 0) if room[side] >= enough),
                                              1 if room[1] >= room[0] else 0)
    if room[side] < least and keep is None:
        return None
    wide = max(least, min(wide, room[side]))
    return x + width + gap if side else x - gap - wide, y, wide, height, side


class TradePanel:
    def __init__(self, app):
        self.app, self.native = app, app.native
        self.browser = Browser(app.directory, app.native, TRADE)
        self.window = self.px = self.elsewhere = None  # the price check it stands beside, its scale, the way without us
        self.docked = self.handle = self.side = None  # the language it was docked in; the window itself; which side
        self.large = self.stood = self.failed = False
        self.searches = None  # the process whose window shows the site's search, no login and no account page
        self.wide = None  # logical pixels while the player drags the edge
        self.job = self.idle = None

    # What a price check asks ------------------------------------------------------------------------------------------

    def open(self, window, px, address, elsewhere):
        """The page beside the price check `window`; one already there shows the new page. False where there is no such
        window. elsewhere(): opens the page in the player's browser, should the engine turn out to be missing."""
        if sys.platform != "win32" or self.failed or not trade_address(address):
            return False
        stands = self.docked and window is self.window
        self._attach(window, px)
        self.elsewhere = elsewhere
        language = self.app.language
        if self.large and self.browser.running():
            shown = self.browser.go(language, address)
        else:
            self.large = False
            spot = self.spot() or (self.spot(self.side) if stands else None)
            if spot is None or not self.browser.open_beside(language, address, spot):
                self._put_away()  # one that still stands beside another place would stay there without a price check
                self._forget()
                return False
            self.docked, self.handle, self.side, shown = language, None, spot[4], True
        self._soon(WAIT_MS)
        return shown

    def contains(self, x, y):
        """Whether the panel, or its large window, lies at that point of the screen."""
        return self._ours("window_pid_at", (x, y))

    def in_front(self):
        """Whether it has the keyboard."""
        return self._ours("front_pid")

    def on_stream(self):
        """(handle, the price check it lies directly below) while one sees it; None for the price check: the large
        window, in front of the game and below everything of the Runbook's. None while there is nothing to see, or a
        page that is not for others."""
        self._hear()  # a login must not wait for the next round
        if self.searches is None or self.searches is not self.browser.process:
            return None
        if self.docked and self.handle and self.window is not None:
            return self.handle, self.window
        if self.large and self.in_front():
            return self.native.foreground_window(), None
        return None

    def _ours(self, name, *values):
        find = getattr(self.native, name, None)
        return self.browser.running() and callable(find) and find(*values) == self.browser.process.pid

    # Its place --------------------------------------------------------------------------------------------------------

    def _attach(self, window, px):
        if self.idle is not None:
            self.app.root.after_cancel(self.idle)
            self.idle = None
        self.px = px
        if window is self.window:
            return
        self.window = window
        if getattr(window, "trade_panel_bound", False):
            return
        window.trade_panel_bound = True
        window.bind("<Configure>", self._moved, add="+")
        window.bind("<Unmap>", self._hidden, add="+")
        window.bind("<Destroy>", self._destroyed, add="+")

    def _width(self):
        saved = (getattr(self.app, "prefs", None) or {}).get(WIDTH_PREF)
        width = self.wide or (saved if type(saved) in (int, float) and LEAST <= saved <= 4000 else WIDE)
        return max(LEAST, width)

    def spot(self, keep=None):
        """Where it belongs now, None while the price check does not show or has no room beside it."""
        window = self.window
        try:
            if window is None or not window.winfo_viewable():
                return None
            # Where the window really is: Tk hears of a move only later. Its frame is wider than what one sees of it.
            rect = self.native.positioned_at(self.native.hwnd(window))
            if not rect:
                return None
            edge = max(0, min(window.winfo_rootx() - window.winfo_x(), self.px(20)))
        except tk.TclError:
            return None
        x, y, width, height = rect
        area = self.native.work_area(rect=(x, y, x + width, y + height)) or (0, 0, 1920, 1040)
        return beside((x + edge, y, width - 2 * edge, height - edge), area, self.px(self._width()), self.px(LEAST),
                      self.px(WIDE), self.px(GAP), keep)

    def sync(self):
        """The window as the price check needs it now, ten times a second while its process lives."""
        self._cancel()
        if getattr(self.app, "closed", False):
            return
        self._hear()
        if not self.browser.running():
            # Its own × in the large window, or no engine at all.
            if self.docked and not self.stood:
                self._fail()
            self._forget()
            return
        if self.window is not None and not self.large:
            self._stand()
        self._soon(WAIT_MS if self.docked and not self.handle else POLL_MS)

    def _stand(self):
        if self.handle and not self.native.is_window(self.handle):
            self.handle = None
        # A place it once had it keeps: moved to the monitor's edge the price check does not lose the page.
        spot = self.spot() or self.spot(self.side)
        if spot is None:
            self._put_away()
        elif self.docked != self.app.language or spot[4] != self.side:
            self.docked, self.handle, self.side = self.app.language, None, spot[4]
            self.browser.dock(self.app.language, spot)
        elif self.handle:
            self.native.place_below(self.handle, self.window, spot[:4])

    def _put_away(self):
        if self.docked:
            self.docked = self.handle = None
            self.browser.away(self.app.language)

    def _hear(self):
        for word, *values in self.browser.heard():
            if word == "search":
                self.searches = self.browser.process if values[0] == "1" else None
            elif word == "docked" and self.docked:
                self.handle, self.stood = int(values[0]), True
            elif word == "wide" and self.docked:
                spot = self._pulled(int(values[0]))
                if spot is not None and self.handle:
                    self.native.place_below(self.handle, self.window, spot[:4])
            elif word == "wide-done" and self.wide:
                self._save_width()
            elif word == "large":
                self.docked, self.handle, self.large = None, None, True
            elif word == "small":
                self.large = False
                if self.spot() is None:
                    self.browser.small(self.app.language)
                    self.large = True  # a window of its own still, only smaller
            elif word == "closed":
                self.close()
            elif word == "failed":
                self._fail()

    def _pulled(self, width):
        """The edge pulled to `width` pixels: never past the monitor, never to the other side."""
        self.wide = max(LEAST, round(width * 1000 / self.px(1000)))
        spot = self.spot(self.side)
        if spot is not None:
            self.wide = round(spot[2] * 1000 / self.px(1000))
        return spot

    def _save_width(self):
        width, self.wide = self.wide, None
        try:
            self.app.save_preferences(**{WIDTH_PREF: width})
        except OSError:
            logging.warning("Trade-Seite: Breite nicht gespeichert.", exc_info=True)

    # Going ------------------------------------------------------------------------------------------------------------

    def close(self):
        """Its ×: the price check stays and takes the keyboard back."""
        window = self.window
        if self.in_front() and window is not None and window.winfo_exists() and window.winfo_viewable():
            window.focus_force()
        self._put_away()
        self._forget()

    def _forget(self):
        self.window = self.docked = self.handle = self.side = self.wide = None
        if not self.browser.running():
            self.large = self.stood = False
        elif not self.large and self.idle is None:
            self.idle = self.app.root.after(IDLE_MS, self._rest)

    def _rest(self):
        self.idle = None
        self._cancel()
        self.stood = False
        self.browser.close_soon()

    def _fail(self):
        self.failed = True
        self.docked = self.handle = None
        logging.warning("Trade-Seite: kein Fenster möglich, der Browser des Spielers öffnet sie.")
        work, self.elsewhere = self.elsewhere, None
        if work is not None:
            work()

    def end(self):
        """The Runbook closes."""
        self._cancel()
        if self.idle is not None:
            self.app.root.after_cancel(self.idle)
            self.idle = None
        self.browser.close()

    def _cancel(self):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None

    def _soon(self, wait=0):
        self._cancel()
        self.job = self.app.root.after(wait, self.sync) if wait else self.app.root.after_idle(self.sync)

    def _moved(self, event):
        if event.widget is self.window and self.docked:
            self._soon()

    def _hidden(self, event):
        # At once: the price check is off the screen before Tk is idle again.
        if event.widget is self.window and self.docked:
            self._put_away()

    def _destroyed(self, event):
        if event.widget is not self.window:
            return
        # The same check in another view stands in its place: the page stays.
        following = getattr(self.window, "successor", None) and newest_window(self.window.successor)
        if following is not None and following.winfo_exists():
            self._attach(following, self.px)
            self._soon()
            return
        self._put_away()
        self._forget()


# For the price check --------------------------------------------------------------------------------------------------

def _known(app):
    """The app's panel if it ever opened one."""
    panel = getattr(app, "__dict__", {}).get("trade_panel")
    return panel if isinstance(panel, TradePanel) else None


def open_beside(dialog, uri):
    """A link to the Trade site opens beside the price check `dialog`. False: any other link, or no such window here."""
    app = dialog.app
    address = trade_site_url(uri, app)
    if sys.platform != "win32" or not trade_address(address) or not hasattr(app, "directory"):
        return False
    panel = _known(app)
    if panel is None:
        panel = app.trade_panel = TradePanel(app)
    return panel.open(dialog.window, dialog.px, address, lambda: dialog._open_browser(uri))


def on_stream(app):
    """TradePanel.on_stream of the app's panel, None without one."""
    panel = _known(app)
    return panel.on_stream() if panel is not None else None


def panel_in_front(app):
    """The player is on the Trade site: a price check that lost the keyboard to it stays open."""
    panel = _known(app)
    return panel is not None and panel.in_front()


def on_panel(app, point):
    """A click at `point` is one on the Trade site, none beside the price check."""
    panel = _known(app)
    return panel is not None and panel.contains(*point)
