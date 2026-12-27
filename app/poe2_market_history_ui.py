"""Price history in the HUD's price list: the 48-hour graph of a row and the detail window behind it."""

from __future__ import annotations

from datetime import datetime
import tkinter as tk

from plattform import place_window
from poe2_build_art import build_icon
from poe2_language import display_label
from poe2_market import MARKET_TYPES, format_price, market_art, market_unit_art
from poe2_market_history import (
    HISTORY_RANGES, HOUR, ROW_HOURS, format_change, history_series, series_stats,
    trend_direction,
)
from poe2_money import money_art
from poe2_overlay_base import DANGER, MUTED, SUCCESS
from poe2_overlay_controls import BrandTitle, RoundBar, brand_sand, brand_title, round_corners, round_off, title_close
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image


UNIT_LABELS = {
    "Divine Orb": ("Göttlich", "Divine"),
    "Exalted Orb": ("Erhaben", "Exalted"),
    "Chaos Orb": ("Chaos", "Chaos"),
    "Orb of Annulment": ("Annullierung", "Annulment"),
}


def trend_color(guide, direction):
    return guide.section_color(SUCCESS if direction > 0 else DANGER if direction < 0 else MUTED)


def row_series(history, ident, unit):
    """The last 48 hours of an item up to the newest price stand of its category."""
    if history is None or not history.newest:
        return ()
    end = history.newest
    return history_series(history.points(ident), unit, end - ROW_HOURS * HOUR, end)


def draw_line(canvas, series, start, end, box, color, ground, *, width=1, dot=2, low=None, high=None):
    """A price line over the time range in box (left, top, right, bottom), with a soft area beneath it and a dot
    at its newest price. Returns the coordinates of each point."""
    left, top, right, bottom = box
    if low is None:
        low = min(value for _, value in series)
        high = max(value for _, value in series)
    span = max(1, end - start)
    points = []
    for moment, value in series:
        x = left + (moment - start) / span * (right - left)
        y = (top + bottom) / 2 if high == low else top + (high - value) / (high - low) * (bottom - top)
        points.append((x, y))
    if len(points) < 2:
        return points
    coords = [value for point in points for value in point]
    canvas.create_polygon(points[0][0], bottom, *coords, points[-1][0], bottom,
                          fill=mix_color(color, ground, .8), outline="", tags="price_area")
    canvas.create_line(*coords, fill=color, width=width, capstyle="round", joinstyle="round", tags="price_trend")
    x, y = points[-1]
    if dot:
        canvas.create_oval(x - dot, y - dot, x + dot, y + dot, fill=color, outline="", tags="price_last")
    return points


def render_row_trend(guide, row, item, series, ground, language, open_detail, *, unit, size=(58, 22), side="right",
                     dot=True):
    """The 48-hour graph left of a row's price, or of `size` at `side` elsewhere (the price check's market price).
    `unit` is the currency of `series`. Returns (canvas, hover hint)."""
    px = guide.layout.px
    width, height = px(size[0]), px(size[1])
    chart = tk.Canvas(row, width=width, height=height, bd=0, highlightthickness=0, bg=ground)
    chart.pack(side=side, padx=(px(6), 0) if side == "right" else (0, px(10)))
    english = language == "en"
    if len(series) < 2:
        return chart, ""
    chart.configure(cursor="hand2")
    stats = series_stats(series)
    color = trend_color(guide, trend_direction(stats))
    # From the first stand on, as on the website: a history shorter than 48 hours fills the graph instead of
    # sitting at its right edge.
    draw_line(chart, series, series[0][0], series[-1][0], (px(3), px(2), width - px(3), height - px(2)), color, ground,
              width=max(1.0, px(15) / 10), dot=max(1.5, px(2)) if dot else 0)
    # The HUD's click layer calls invoke() when the HUD lets clicks through to the game.
    chart.invoke = open_detail
    chart.bind("<ButtonRelease-1>", lambda _event: open_detail())
    label = "Price history 48h" if english else "Preisverlauf 48h"
    action = "click for details" if english else "Klicken für Details"
    return chart, f"{label}: {format_change(stats, unit, language)} · {action}"


class MarketHistoryWindow:
    """Detail window of one item's price history: ranges from one hour to two weeks, hover values and key figures."""

    CHART = (520, 230)
    PADDING = (10, 64, 12, 26)  # left, right (price labels), top, bottom (time labels)

    def __init__(self, guide):
        self.guide = guide
        self.app = guide.app
        self.theme = guide.theme
        px = self.px = guide.layout.px
        self.hours = ROW_HOURS
        self.item = self.category = self.source = self.league = self.unit = None
        self.current = None
        self.batch = None
        self.poll_job = None
        self.points = []
        self.series = ()
        theme = self.theme
        self.ground = mix_color(theme.control, theme.panel, .22)
        window = self.window = tk.Toplevel(guide.window, bg=theme.panel, padx=px(14), pady=px(12))
        window.withdraw()
        if guide.window.winfo_viewable():
            window.transient(guide.window)
        # The HUD stays above the game; the window has to appear in front of it.
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.bind("<Escape>", lambda _event: self.close())
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Destroy>", self._destroyed, add="+")

        # The brand on top (Fabi, 20.12.2026): icon, "Buildschmiede Runbook", sand dot, "Preisverlauf".
        top = tk.Frame(window, bg=theme.panel)
        top.pack(fill="x", pady=(0, px(10)))
        self.brand = BrandTitle(top, self.text("Preisverlauf", "Price history"), px=px, text=theme.text,
                                sand=brand_sand(theme), font=guide.ui_font, points=12, icon=32)
        self.brand.pack(side="left")
        # Windows: the brand line is the title bar, its X at the right end in the look of the range pills.
        self.close_mark = title_close(window, top, self.brand, family=self.brand.family, px=px, points=9, pady=5,
                                      tone=(self.ground, theme.text, mix_color(self.ground, theme.text, .08)))
        if self.close_mark is not None:
            self.close_mark.pack(side="right", anchor="n")
        head = tk.Frame(window, bg=theme.panel)
        head.pack(fill="x")
        self.artwork = tk.Label(head, bg=theme.panel, bd=0)
        self.artwork.pack(side="left", padx=(0, px(8)))
        titles = tk.Frame(head, bg=theme.panel)
        titles.pack(side="left", fill="x", expand=True)
        self.title = tk.Label(titles, bg=theme.panel, fg=theme.accent, font=guide.ui_font(13, "bold"), anchor="w")
        self.title.pack(fill="x")
        self.subtitle = tk.Label(titles, bg=theme.panel, fg=mix_color(theme.text, theme.panel, .25),
                                 font=guide.ui_font(9), anchor="w")
        self.subtitle.pack(fill="x")
        self.price = tk.Label(head, bg=theme.panel, fg=theme.text, font=guide.ui_font(13, "bold"),
                              compound="right", padx=px(2))
        self.price.pack(side="right", anchor="n")

        # Design C: the ranges are one round segment bar; colour direction B (Fabi, 18.12.2026): without a frame,
        # the chosen range a solid pill in the theme's blue (the edged pill looked blurry).
        ranges = self.ranges = RoundBar(window, bg=theme.panel, fill=self.ground, border=self.ground, radius=px(18))
        ranges.pack(fill="x", pady=(px(10), px(6)))
        self.range_buttons = {}
        for column, (hours, german, english) in enumerate(HISTORY_RANGES):
            button = tk.Button(ranges, command=lambda hours=hours: self.select_range(hours), cursor="hand2",
                               font=guide.ui_font(9, "bold"), bd=0, relief="flat", overrelief="flat",
                               highlightthickness=0, padx=0, pady=0, compound="center", bg=self.ground,
                               activebackground=self.ground)
            button.range_labels = (german, english)
            button.pill_images = ()
            button.bind("<Enter>", lambda _e, b=button: b.pill_images and b.configure(image=b.pill_images[1]),
                        add="+")
            button.bind("<Leave>", lambda _e, b=button: b.pill_images and b.configure(image=b.pill_images[0]),
                        add="+")
            # The outer ranges keep clear of the bar's round ends.
            button.grid(row=0, column=column, pady=px(3), padx=(px(12) if column == 0 else 0,
                                                                px(12) if column == len(HISTORY_RANGES) - 1 else 0))
            ranges.columnconfigure(column, weight=1, uniform="history-ranges")
            self.range_buttons[hours] = button

        width, height = (px(value) for value in self.CHART)
        self.chart = tk.Canvas(window, width=width, height=height, bg=self.ground, bd=0,
                               highlightthickness=0, cursor="crosshair")
        round_corners(self.chart, px(8), self.ground, theme.panel)  # short of the first date at the bottom left
        self.chart.pack(fill="x")
        self.chart.bind("<Motion>", self._hover)
        self.chart.bind("<Leave>", lambda _event: self.chart.delete("hover"))

        facts = tk.Frame(window, bg=theme.panel)
        facts.pack(fill="x", pady=(px(8), 0))
        self.facts = {}
        for row, keys in enumerate((("start", "last", "change"), ("low", "high"))):
            for column, key in enumerate(keys):
                # Each value as a round chip of its own (Fabi, 22.12.2026: no loose lines of text).
                cell = tk.Frame(facts, bg=self.ground, padx=px(12), pady=px(3))
                round_off(cell, px(12))
                cell.grid(row=row, column=column, sticky="w", padx=(0, px(6)), pady=(0, px(6)))
                name = tk.Label(cell, bg=self.ground, fg=mix_color(theme.text, theme.panel, .3),
                                font=guide.ui_font(9), anchor="w", bd=0, pady=0)
                name.pack(side="left")
                value = tk.Label(cell, bg=self.ground, fg=theme.text, font=guide.ui_font(10, "bold"), anchor="w", bd=0,
                                 pady=0)
                value.pack(side="left", padx=(px(4), 0))
                self.facts[key] = (name, value)
        self.note = tk.Label(window, bg=theme.panel, fg=mix_color(theme.text, theme.panel, .35),
                             font=guide.ui_font(8), anchor="w", justify="left")
        self.note.pack(fill="x", pady=(px(2), 0))

    @property
    def english(self):
        return self.guide.display_language == "en"

    def text(self, german, english):
        return english if self.english else german

    def exists(self):
        try:
            return bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def show(self, item, category, league, unit, batch, price=None, anchor=None):
        """Show an item. batch is the category's 48-hour history that the price list already holds, price the
        item's price in the list."""
        first = not self.window.winfo_ismapped()
        self.item, self.category, self.league, self.unit, self.batch = item, category, league, unit, batch
        self.current = price
        self.source = batch.source(item.id) if batch is not None else category
        english = self.english
        language = self.guide.display_language
        label = item.label(language)
        self.window.title(brand_title(self.text("Preisverlauf", "Price history"), label))
        self.title.configure(text=label)
        self.artwork.image = build_icon(self.artwork, market_art(item), self.guide._icon_pixels(32))
        self.artwork.configure(image=self.artwork.image or "")
        category_name = display_label(MARKET_TYPES[category], language)
        # "… · Preis in [Exalted]": the currency as its sign, not its name (Fabi, 20.12.2026); the name without one.
        self.subtitle_image = build_icon(self.subtitle, market_unit_art(unit), self.guide._icon_pixels(14))
        unit_name = "" if self.subtitle_image else UNIT_LABELS[unit][english]
        price_in = f"{self.text('Preis in', 'Price in')} {unit_name}"
        self.subtitle.configure(text=" · ".join((category_name, league, price_in)),
                                image=self.subtitle_image or "", compound="right" if self.subtitle_image else "none")
        self.unit_image = build_icon(self.price, market_unit_art(unit), self.guide._icon_pixels(18))
        for hours, button in self.range_buttons.items():
            button.configure(text=button.range_labels[english])
        self.refresh()
        if first:
            self._place(anchor)
            self.window.deiconify()
            native = getattr(self.app, "native", None)
            if native is not None and hasattr(native, "style_dialog"):
                self.window.update_idletasks()
                native.style_dialog(self.window, palette=(self.theme.edge, self.theme.panel, self.theme.text))
        self.window.lift()

    def select_range(self, hours):
        self.hours = hours
        self.refresh()

    def _detail(self):
        if self.item is None:
            return None, False
        return self.app.market.get_history_detail(self.source, self.league, self.item.id,
                                                  online=self.app.website_enabled)

    def refresh(self):
        if self.poll_job is not None:
            self.window.after_cancel(self.poll_job)
            self.poll_job = None
        detail, loading = self._detail()
        history = detail if detail is not None and detail.points(self.item.id) else None
        if history is None and self.hours <= ROW_HOURS:
            history = self.batch
        series = ()
        if history is not None and history.newest:
            points = history.points(self.item.id)
            end = max((point.timestamp for point in points), default=0) if history is detail else history.newest
            if end:
                series = history_series(points, self.unit, end - self.hours * HOUR, end)
        self.series = series
        self._paint_ranges()
        self._draw(series, loading)
        self._fill_facts(series, loading, history is not None)
        if loading:
            self.poll_job = self.window.after(150, self.refresh)

    def _paint_ranges(self):
        theme = self.theme
        from tkinter import font as tkfont
        px = self.px
        for hours, button in self.range_buttons.items():
            selected = hours == self.hours
            font = tkfont.nametofont(str(button.cget("font")), root=button)
            width = font.measure(str(button.cget("text"))) + 2 * px(13)
            height = font.metrics("linespace") + 2 * px(5)
            if selected:
                fill, lit = theme.active, mix_color(theme.active, theme.text, .1)
            else:
                fill, lit = self.ground, mix_color(self.ground, theme.text, .08)
            button.pill_images = (pill_image(button, width, height, fill), pill_image(button, width, height, lit))
            button.configure(image=button.pill_images[0], fg=theme.text, activeforeground=theme.text)

    def _times(self, moment):
        if self.hours <= 12:
            return datetime.fromtimestamp(moment).strftime("%H:%M")
        return datetime.fromtimestamp(moment).strftime("%b %d %H:%M" if self.english else "%d.%m. %H:%M")

    def _plot_box(self):
        px = self.px
        width = self.chart.winfo_width() if self.chart.winfo_width() > 1 else int(self.chart.cget("width"))
        height = self.chart.winfo_height() if self.chart.winfo_height() > 1 else int(self.chart.cget("height"))
        left, right, top, bottom = (px(value) for value in self.PADDING)
        return left, top, width - right, height - bottom

    def _draw(self, series, loading):
        chart, theme, px = self.chart, self.theme, self.px
        chart.delete("all")
        self.points = []
        left, top, right, bottom = box = self._plot_box()
        muted = mix_color(theme.text, self.ground, .45)
        grid = mix_color(theme.edge, self.ground, .45)
        if len(series) < 2:
            if loading:
                message = self.text("Preisverlauf wird geladen …", "Loading price history …")
            elif not self.app.website_enabled:
                message = self.text("Website-Inhalte sind in den Optionen deaktiviert.",
                                    "Website content is disabled in Settings.")
            elif self.batch is None or not self.batch.items:
                message = self.text("Für diese Liga liegt noch kein Preisverlauf vor.",
                                    "There is no price history for this league yet.")
            else:
                message = self.text("Zu wenige Preisstände für diesen Zeitraum.", "Too few prices for this range.")
            chart.create_text((left + right) / 2, (top + bottom) / 2, text=message, fill=muted,
                              font=self.guide.ui_font(10), tags="message")
            return
        # The range's start, or the first stand while the history is still shorter than the range.
        start, end = series[0][0], series[-1][0]
        low = min(value for _, value in series)
        high = max(value for _, value in series)
        pad = (high - low) * .08 or abs(high) * .05 or 1
        low, high = max(0, low - pad), high + pad
        said = None
        for step in range(4):
            value = high - (high - low) * step / 3
            y = top + (bottom - top) * step / 3
            chart.create_line(left, y, right, y, fill=grid, dash=(2, 3) if step not in (0, 3) else ())
            # As the price list writes prices (Fabi, 20.12.2026): a line that reads like the one above stays bare.
            if (text := self._price(value)) != said:
                chart.create_text(right + px(6), y, text=text, fill=muted, anchor="w", font=self.guide.ui_font(8),
                                  tags="axis")
            said = text
        for share, anchor in ((0, "w"), (.5, "center"), (1, "e")):
            chart.create_text(left + (right - left) * share, bottom + px(13), text=self._times(start + (end - start) * share),
                              fill=muted, anchor=anchor, font=self.guide.ui_font(8), tags="axis")
        stats = series_stats(series)
        color = trend_color(self.guide, trend_direction(stats))
        self.points = draw_line(chart, series, start, end, box, color, self.ground,
                                width=max(1.5, px(2)), dot=max(2, px(3)), low=low, high=high)
        self.line_color = color

    def _price(self, value):
        """A price of the history in its currency, as the price list writes it: whole Exalted and Chaos Orbs, one
        decimal in any other, "<1" and "<0,1" below (Fabi, 20.12.2026: "0,569" had too many decimals)."""
        return format_price(value, "en" if self.english else "de", self.unit)

    def _hover(self, event):
        chart, theme, px = self.chart, self.theme, self.px
        chart.delete("hover")
        if len(self.points) < 2:
            return
        index = min(range(len(self.points)), key=lambda position: abs(self.points[position][0] - event.x))
        x, y = self.points[index]
        moment, value = self.series[index]
        left, top, right, bottom = self._plot_box()
        chart.create_line(x, top, x, bottom, fill=mix_color(theme.text, self.ground, .55), tags="hover")
        radius = max(3, px(4))
        chart.create_oval(x - radius, y - radius, x + radius, y + radius, outline=self.line_color,
                          fill=self.ground, width=max(1, px(2)), tags="hover")
        stamp = datetime.fromtimestamp(moment).strftime("%b %d %H:%M" if self.english else "%d.%m. %H:%M")
        caption = chart.create_text(0, 0, text=f"{stamp}  ·  {self._price(value)}",
                                    fill=theme.text, anchor="nw", font=self.guide.ui_font(9, "bold"),
                                    tags=("hover", "hover_value"))
        x0, y0, x1, y1 = chart.bbox(caption)
        width, height = x1 - x0, y1 - y0
        # The price with its currency's picture behind it, as everywhere (poe2_money; Fabi, 22.12.2026).
        pictures = self.__dict__.setdefault("hover_images", {})
        key = self.unit, self.guide._icon_pixels(14)  # the size follows the HUD's zoom
        if key not in pictures:
            pictures[key] = build_icon(chart, money_art(self.unit), key[1])
        picture = pictures[key]
        text_width = width
        if picture:
            width += px(3) + picture.width()
        place_x = min(max(left, x + px(8)), right - width) if x + px(8) + width <= right else max(left, x - px(8) - width)
        place_y = top + px(2) if y > top + height + px(12) else bottom - height - px(4)
        chart.coords(caption, place_x, place_y)
        if picture:
            chart.create_image(place_x + text_width + px(3), place_y + height / 2, image=picture, anchor="w",
                               tags=("hover", "hover_unit"))
        pad = px(4)
        box = chart.create_rectangle(place_x - pad, place_y - pad // 2, place_x + width + pad, place_y + height + pad // 2,
                                     fill=theme.panel, outline=mix_color(theme.edge, theme.text, .2), tags="hover")
        chart.tag_lower(box, caption)

    def _fill_facts(self, series, loading, known):
        english = self.english
        stats = series_stats(series)
        names = {"start": ("Start", "Start"), "last": ("Aktuell", "Now"), "change": ("Änderung", "Change"),
                 "low": ("Tief", "Low"), "high": ("Hoch", "High")}
        stamp = "%b %d %H:%M" if english else "%d.%m. %H:%M"
        values = {key: "—" for key in names}
        color = self.theme.text
        if stats is not None:
            price = self._price
            values.update(
                start=price(stats.first), last=price(stats.last),
                change=format_change(stats, self.unit, "en" if english else "de"),
                low=f"{price(stats.low[1])} · {datetime.fromtimestamp(stats.low[0]).strftime(stamp)}",
                high=f"{price(stats.high[1])} · {datetime.fromtimestamp(stats.high[0]).strftime(stamp)}",
            )
            color = trend_color(self.guide, trend_direction(stats))
        for key, (name, value) in self.facts.items():
            name.configure(text=names[key][english])
            value.configure(text=values[key], fg=color if key == "change" else self.theme.text)
        price = format_price(self.current, "en" if english else "de", self.unit)
        self.price.configure(text=price, image=self.unit_image if self.current is not None and self.unit_image else "")
        note = self.text("Stündliche Preise von poe.ninja, gesammelt von buildschmiede.de.",
                         "Hourly prices from poe.ninja, collected by buildschmiede.de.")
        if loading and self.hours > ROW_HOURS:
            note += self.text(" Zwei Wochen werden geladen …", " Loading two weeks …")
        elif not loading and self.hours > ROW_HOURS and not known and self.app.website_enabled:
            note += self.text(" Ältere Preise sind gerade nicht erreichbar.", " Older prices are not available right now.")
        self.note.configure(text=note)

    def _place(self, anchor):
        """Beside the HUD, on the side with room, at the height of the clicked graph."""
        window, hud, px = self.window, self.guide.window, self.px
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        hx, hy, hw, hh = hud.winfo_rootx(), hud.winfo_rooty(), hud.winfo_width(), hud.winfo_height()
        native = getattr(self.app, "native", None)
        work = native.work_area(rect=(hx, hy, hx + hw, hy + hh)) if native is not None else None
        left, top, right, bottom = work or (0, 0, hud.winfo_screenwidth(), hud.winfo_screenheight())
        gap = px(12)
        ax, ay = anchor or (hx + hw // 2, hy + hh // 3)
        if hx - gap - width >= left:
            x = hx - gap - width
        elif hx + hw + gap + width <= right:
            x = hx + hw + gap
        else:
            x = ax - width // 2
        x = max(left, min(x, right - width))
        y = max(top, min(ay - height // 3, bottom - height - px(40)))
        place_window(window, x, y)

    def close(self):
        if self.exists():
            self.window.destroy()

    def _destroyed(self, event):
        if event.widget is self.window and self.poll_job is not None:
            try:
                self.window.after_cancel(self.poll_job)
            except tk.TclError:
                pass
            self.poll_job = None


def open_market_history(guide, item, category, league, unit, batch, price=None, anchor=None):
    """Open the detail window for an item, or show the item in the one already open."""
    window = getattr(guide, "market_history_window", None)
    if window is None or not window.exists():
        window = guide.market_history_window = MarketHistoryWindow(guide)
    window.show(item, category, league, unit, batch, price, anchor)
    return window
