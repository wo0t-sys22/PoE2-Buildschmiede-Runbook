"""A long list of the HUD's search hits: the rows in view stand at once, the others follow right after.

The page with the keys of the game drew all of its 68 rows before it showed (370 instead of 110 ms, 31.12.2026). Each row
out of view first keeps its place as an empty frame of the height it will have, so the page is as long as in the end:
nothing moves while the rows come, and the scroll bar and any place on the page are right from the start."""

import tkinter as tk

from poe2_overlay_base import ROUTE_STAGE_POLL_MS

# Rows added in one turn: out of view, so that the HUD never stands still; in view, so that nobody waits for them.
BATCH, SEEN_BATCH = 2, 6
# A row lays itself out over a few turns; its frame waits for that, once all rows are there no longer than this many
# looks, one every ROUTE_STAGE_POLL_MS.
SETTLE_LOOKS = 25


class LaterRows:
    def __init__(self, view, page):
        self.view, self.page = view, page
        # What the tallest HUD can show of the page; one kept further down needs its rows there, and in a HUD that was
        # never on screen no row has a width yet.
        self.room = (float("inf") if view.drawn_scroll or view._route_width() <= 1 else
                     max(view.window.winfo_height(), view.layout.height, view.height_limit())
                     - max(0, view.route.winfo_rooty() - view.window.winfo_rooty()))
        self.gauge = None  # (title, badge, star): what the heights are measured with
        self.waiting, self.settling = [], []
        self.width = self.job = None

    def add(self, parent, entry):
        """The next row of the list, in this card."""
        view = self.view
        if self.room > 0:
            row = view._lookup_result_row(parent, entry, "")
            # Its title has its likely line breaks already (lookup_row); the headings of the cards are left out.
            self.room -= self._around(row, max(self._title(row).winfo_reqheight(), row.hit_badge.winfo_reqheight()))
            if self.gauge is None:
                self.first = row
            return
        if self.gauge is None:
            self._start()
        # With its height from the start: one that came later laid out the whole page again.
        slot = tk.Frame(parent, bg=parent.cget("bg"), height=self._height(entry))
        slot.pack(fill="x")
        slot.pack_propagate(False)
        self.waiting.append((slot, entry))

    @staticmethod
    def _title(row):
        return row.grid_slaves(row=0, column=0)[0]

    def _around(self, row, height):
        """The height of a row with these contents, the gap below it included."""
        return height + 2 * row.lookup_card.inset + self.view.layout.px(4)

    def _start(self):
        def like(widget):
            return tk.Button(self.page, **{name: widget.cget(name) for name in widget.keys()})

        star = self.first.grid_slaves(row=0, column=4)
        self.gauge = like(self._title(self.first)), like(self.first.hit_badge), star[0] if star else None
        self.width = self._row_width()
        # The width of every row; should another one come while the page arranges itself, the heights follow it.
        self.first.bind("<Configure>", self._fit, add="+")
        self.page.bind("<Destroy>", self._stop, add="+")
        self.job = self.view.window.after(1, self._more)

    def _row_width(self):
        """The width a row will have on the page."""
        width, widget = self.view._route_width(), self.first
        while widget is not self.page:
            gap = widget.pack_info()["padx"]
            width -= sum(gap) if isinstance(gap, tuple) else 2 * gap
            widget = widget.nametowidget(widget.winfo_parent())
            width -= 2 * sum(widget.winfo_pixels(widget.cget(name)) for name in ("padx", "bd", "highlightthickness")
                             if name != "padx" or isinstance(widget, tk.Frame))
        return max(1, width)

    def _stop(self, event):
        if event.widget is self.page and self.job is not None:
            self.view.window.after_cancel(self.job)
            self.job = None

    def _fit(self, event):
        if event.width > 1 and event.width != self.width:
            self.width = event.width
            for slot, entry in self.waiting:
                slot.configure(height=self._height(entry))

    def _height(self, entry):
        """How high lookup_row makes the row of this entry."""
        view, px = self.view, self.view.layout.px
        title, badge, star = self.gauge
        text, wrap, below = view._badge_look(entry.title, entry.details[0], 0)
        badge.configure(text=text, wraplength=wrap)
        width = self.width - (star.winfo_reqwidth() if star else 0)
        if not below:
            beside = badge.winfo_reqwidth() + px(4) + px(2)
            if view.ui_font(9, "bold").measure(text) > wrap:
                beside = max(beside, wrap + 2 * view.layout.content_px(10) + px(6))
            width -= beside
        width = max(1, width - 2 * sum(title.winfo_pixels(title.cget(name))
                                       for name in ("padx", "bd", "highlightthickness")) - 2)
        font, text = view._title_look(entry.title, width)
        title.configure(font=font, text=text, wraplength=width)
        heights = [title.winfo_reqheight(), star.winfo_reqheight() if star else 0]
        height = max(heights) + badge.winfo_reqheight() + px(4) if below else max(*heights, badge.winfo_reqheight())
        return self._around(self.first, height)

    def _more(self):
        self.job = None
        view = self.view
        if not self.page.winfo_exists() or view.route_rows is not self.page:
            return
        if view.staged_rows is not None or view.shown_rows is not self.page:
            # The page still arranges itself out of sight: rows added there would only hold it back.
            self.job = view.window.after(ROUTE_STAGE_POLL_MS, self._more)
            return
        self._settle()
        top = view.route_canvas.winfo_rooty()
        bottom = top + view.route_canvas.winfo_height()
        seen = [place for place in self.waiting
                if place[0].winfo_rooty() < bottom and place[0].winfo_rooty() + place[0].winfo_height() > top]
        taken = seen[:SEEN_BATCH] or self.waiting[:BATCH]
        self.waiting = [place for place in self.waiting if place not in taken]
        for slot, entry in taken:
            self.settling.append((slot, view._lookup_result_row(slot, entry, "").lookup_card, 0))
        if seen or not self.waiting:
            view._schedule_targets()
        if self.waiting or self.settling:
            self.job = view.window.after(1 if self.waiting else ROUTE_STAGE_POLL_MS, self._more)

    def _settle(self):
        """A row that stands in its place gives it its height from now on, whatever the HUD's width becomes."""
        gap, left = self.view.layout.px(4), []
        for slot, card, looks in self.settling:
            if looks >= SETTLE_LOOKS or card.winfo_reqheight() + gap == slot.winfo_height():
                slot.pack_propagate(True)
            else:
                left.append((slot, card, looks + (not self.waiting)))
        self.settling = left
