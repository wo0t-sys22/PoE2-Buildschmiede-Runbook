"""How a price check opens (Fabi, 26.12.2026: "noch schneller … quasi instant zumindest das Fenster halt").

LeadMixin: the window is on screen with the brand line, the tabs and the item's picture and name before the rest is
built. They stand on a cover (`lead`) over the page; below it the check is built as ever, then the window takes its
height once and the cover goes: what it showed stands in the same place.
SpareWindow: the empty window of the chosen view, built hidden while nothing happens, waits for the next item.
Backstage: what is read in the background after the start steps aside while a check opens."""

from contextlib import contextmanager
import logging
from _tkinter import DONT_WAIT, IDLE_EVENTS, WINDOW_EVENTS
import sys
from threading import Lock
from time import monotonic, sleep
import tkinter as tk

from plattform import IS_WINDOWS
from poe2_price_modes import second_mode

# How long paint_now goes on at most while there is still something to draw. Windows takes 30 to 65 ms for a window just
# shown, on a fully loaded PC up to 230: stopped at 30 or 120 ms it came up without the item's name (27.12.2026).
PAINT_LIMIT = .3 if IS_WINDOWS else .12


class Backstage:
    """The threads that read tables ahead (warm_item_check, warm_search_catalogue), and a price check opening meanwhile:
    side by side each slowed the other, and a check 1 s after the start took 2.3 s (31.12.2026). Between two of its
    steps such a thread waits until the check stands; it never waits for a check for good."""
    # Seconds: how long one opening holds the threads at most, how long they leave the finished window to its listings,
    # and how long a thread waits in all before it goes on beside any check.
    LIMIT, ANSWER, PATIENCE = 3, 1, 8
    # A Tk call gives up Python's lock and gets it back from a busy thread only after this long (5 ms by default).
    # On Windows, below 1 ms, that takes twice the processor time of these threads (4.6 instead of 2.2 s, once after the
    # start) and keeps the HUD fluent: a tick of 4 ms came every 4.5 instead of 15.5 ms. 1 ms was no better than 5 ms.
    SWITCH = .0005

    def __init__(self):
        self.lock = Lock()
        self.working, self.clear_at, self.interval = 0, 0, None

    @contextmanager
    def work(self):
        """Around the work of such a thread; yields what it calls between two steps."""
        patience = self.PATIENCE

        def step_aside():
            nonlocal patience
            while patience > 0 and (wait := min(self.clear_at - monotonic(), patience, .05)) > 0:
                sleep(wait)
                patience -= wait
        with self.lock:
            self.working += 1
            if self.working == 1:
                self.interval = sys.getswitchinterval()
                sys.setswitchinterval(self.SWITCH)
        try:
            yield step_aside
        finally:
            with self.lock:
                self.working -= 1
                if not self.working:
                    sys.setswitchinterval(self.interval)

    @contextmanager
    def opening(self):
        self.clear_at = monotonic() + self.LIMIT
        try:
            yield
        finally:
            self.clear_at = monotonic() + self.ANSWER


BACKSTAGE = Backstage()


def paint_now(window, quiet=1, limit=PAINT_LIMIT):
    """Draws what the window holds without a round of the event loop: only what windows ask for and what waits for
    idle runs, no timer, for `limit` seconds at most. Through once the screen had nothing more to say `quiet` times in
    a row."""
    window.update_idletasks()
    until, silent = monotonic() + limit, 0
    while silent < quiet and monotonic() < until and window.winfo_exists():
        if silent:
            sleep(.002)
        # A question to the screen: whatever it had to say to the window by now (its size, what to draw) comes along.
        window.winfo_pointerxy()
        silent += 1
        while window.tk.dooneevent(WINDOW_EVENTS | IDLE_EVENTS | DONT_WAIT) and monotonic() < until:
            silent = 0


class LeadMixin:
    # A view with the item at the top of a page of its own. The small ones, the market price and the Well of Souls are
    # placed by what they hold and open complete.
    LEADS = False
    lead = None
    # A cover made ahead (lay_out_ahead).
    cover = None
    # The window came up with the cover: land() gives it its first height.
    lead_opens = False
    # The cover goes: the window takes the height a new one opens with (_opening_height).
    landing = False
    # The page is lower than the window that came up for it, and its listings are on their way: it takes its height
    # with them, in one step (landed_fit).
    fits_later = False
    # The top the window opened at; it stays there as the content grows (_centered_top).
    open_top = None
    # When the cover stood on screen, for the measurements.
    led_at = None

    def _height_key(self):
        return self.VIEW, self.zoom, self.writing

    def _known_landing(self):
        """The height the last check of this session had in this view, None before the first."""
        spare = spare_of(self.app)
        return spare.heights.get(self._height_key()) if spare is not None else None

    def _keep_landing(self):
        if (spare := spare_of(self.app)) is not None:
            spare.heights[self._height_key()] = self.content.winfo_reqheight()

    def _lead(self):
        """Shows what is known of the item at once, over the page that is about to be built."""
        if not self.LEADS or self.lead is not None or self.listing is None or not self.raw:
            return
        window, known = self.window, self._known_landing()
        self.lead_opens = not window.winfo_ismapped()
        if self.lead_opens and known is None:
            self.lead_opens = False
            return  # its height is anyone's guess: it opens complete
        # Neither the window's own growth nor a fit before the page is built (land).
        self.fit_paused += 1
        self.fitting = True
        (self.lead, switch, card), self.cover = self.cover or self._make_cover(), None
        self.craft = self._read_craft()
        self._begin_mode()
        if self._has_switch():
            switch.show(self.mode, second_mode(self.craft))
        else:
            switch.pack_forget()
        if self.mode == "price":
            self._take_rarity()
            self._item_header(card.body, tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        else:
            card.pack_forget()
        self.lead.lift()
        if self.lead_opens:
            owner = self.parent.winfo_toplevel()
            kept, area, width = self._opening_width(owner)
            _, top, _, bottom = area
            height = min(max(self._least_height(), self._opening_height(known)),
                         max(1, bottom - top - self.px(52)))
            self._open_window(kept, area, width, height)
            self.open_top = self.centered_at[1]
            if self.TAKES_FOCUS:
                self.focus_on_show = window, bool(self.guide)
            self._reveal()
        # Linux: the window manager frames and moves a window just shown and has parts of it drawn a moment later.
        paint_now(window, quiet=3 if self.lead_opens and not IS_WINDOWS else 1)
        self.led_at = monotonic()

    def lay_out_ahead(self):
        """The hidden window takes its width and lays out its empty page, and the screen makes the windows of its
        parts: work the next item then does not wait for."""
        window = self.window
        self.change_item.pack(side="right", before=self.brand)
        _kept, _area, width = self._opening_width(self.parent.winfo_toplevel())
        window.geometry(f"{width}x{self._least_height()}")
        self._fit_brand()
        if self.LEADS:
            self.cover = self._make_cover()
        window.update_idletasks()
        waiting = [window]
        while waiting:
            widget = waiting.pop()
            waiting.extend(child for child in widget.winfo_children() if not isinstance(child, tk.Toplevel))
            widget.winfo_id()

    def _make_cover(self):
        """(the cover, its tabs, the card for the item), as the page will start."""
        px = self.px
        cover = tk.Frame(self.content, bg=self.shell, padx=px(12), pady=px(12))
        switch = self._new_switch(cover)
        switch.pack(fill="x", pady=(0, px(10)))
        card = self._card(self._cover_page(cover))
        # Over the page and the foot, whose buttons may still be the last item's.
        cover.place(in_=self.viewport, x=0, y=0, relwidth=1, relheight=1, height=px(200))
        return cover, switch, card

    def _cover_page(self, cover):
        """Where on the page the item's card stands."""
        return cover

    def land(self):
        """The page stands: the window takes its height, and the cover goes."""
        lead, self.lead = self.lead, None
        if lead is None:
            return
        self.fit_paused -= 1
        self.fitting = False
        fits, self.fit_pending = self.fit_pending or self.lead_opens, False
        window = self.window
        if not window.winfo_exists():
            return
        if self.fit_job is not None:
            window.after_cancel(self.fit_job)
            self.fit_job = None
        self.landing = self.lead_opens
        self.fits_later = self.landing and self.request_job is not None
        try:
            if fits:
                self._fit_to_content()
            else:
                self._settle()
                self._fit_height()
            # The content takes the window's new size below the cover.
            self._settle()
            if window.winfo_exists():
                if self.landing and not self.fits_later:
                    self._keep_landing()
                paint_now(window)
        finally:
            self.landing = self.lead_opens = False
            if window.winfo_exists():
                lead.destroy()
                # What the cover hid is drawn at once, not a round of the event loop later.
                paint_now(window)

    @contextmanager
    def landed_fit(self):
        """Around what the answer of the first search changes: the window's one change of size (fits_later)."""
        waited, self.fits_later = self.fits_later, False
        if not waited or self.centered_at is None:  # the player gave it a size or place of their own
            yield
            return
        self.fit_paused += 1
        try:
            yield
        finally:
            self.fit_paused -= 1
            self.fit_pending = False
            if self.window.winfo_exists():
                self.landing = True
                try:
                    self._fit_to_content()
                finally:
                    self.landing = False
                self._keep_landing()


class SpareWindow:
    """One hidden window of the chosen view, ready for the item copied next. It never shows without one: withdrawn it
    is in no task switcher, no taskbar and no stream, and takes nothing from the game."""
    # After a check closed, and after the start (behind the tables of _warm_item_check), in ms.
    WAIT, START_WAIT = 400, 4000
    # Tables still being read in the background: it asks again after this many ms.
    WORK_WAIT = 200

    def __init__(self, app):
        self.app = app
        self.dialog = self.style = self.job = None
        # {(view, zoom, writing): height} of the last check in each: the next one comes up as tall.
        self.heights = {}
        # The views gone through once (rehearse).
        self.rehearsed = set()

    @staticmethod
    def _style(app, parent, theme, language, px):
        """All a window built ahead has drawn into it; another one now and it is thrown away."""
        from poe2_item_actions_ui import _family, check_scale

        return (parent, theme, language, px(100), px(1000), *check_scale(app), _family(app),
                _family(app, heading=True))

    def _place(self):
        """(kind, parent, theme, language, px) of the check a copied item would open now, None where none is due."""
        from poe2_item_actions_ui import ssf_mode
        from poe2_price_views import view_class

        app = self.app
        guide = getattr(app, "current", None)
        window = getattr(guide, "window", None)
        if app.closed or window is None or not window.winfo_exists() or app.price_windows or ssf_mode(app.prefs):
            return None
        return view_class(app, None, small=True), window, guide.theme, guide.display_language, guide.layout.px

    def prepare(self, wait=WAIT):
        """Has a window ready once `wait` ms passed."""
        if self.job is None and not self.app.closed:
            self.job = self.app.root.after(wait, self._build)

    def _build(self):
        from poe2_item_actions_ui import check_scale

        self.job = None
        if BACKSTAGE.working:
            # Built now it would read the same tables itself, and the HUD would stand still that long.
            self.prepare(self.WORK_WAIT)
            return
        place = self._place()
        if place is None:
            return
        kind, parent, theme, language, px = place
        style = self._style(self.app, parent, theme, language, px)
        if self.dialog is not None and self.dialog.window.winfo_exists() and type(self.dialog) is kind \
                and self.style == style:
            return
        self.drop()
        try:
            rehearsal = kind, *check_scale(self.app)
            if rehearsal not in self.rehearsed:
                self.rehearsed.add(rehearsal)
                self._new(*place).rehearse()
            self.dialog, self.style = self._new(*place), style
            self.dialog.lay_out_ahead()
        except Exception:
            # The check itself builds its window then, and says what is wrong.
            logging.warning("Preis-Check: Fenster konnte nicht vorgebaut werden.", exc_info=True)
            self.drop()

    def _new(self, kind, parent, theme, language, px):
        return kind(parent, None, theme, language, px, self.app, None, spare=True)

    def take(self, kind, parent, theme, language, px):
        """The window built ahead for this very check, or None."""
        dialog = self.dialog
        if dialog is None:
            return None
        if not dialog.window.winfo_exists() or self.style != self._style(self.app, parent, theme, language, px):
            self.drop()
            return None
        if type(dialog) is not kind:
            return None  # an item with a view of its own; the next one takes it
        self.dialog = self.style = None
        return dialog

    def drop(self):
        dialog, self.dialog, self.style = self.dialog, None, None
        if dialog is not None and dialog.window.winfo_exists():
            dialog.window.destroy()

    def close(self):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None
        self.drop()


def spare_of(app):
    spare = getattr(app, "price_spare", None)
    return spare if isinstance(spare, SpareWindow) else None
