"""The price check without an item (Fabi, 25.12.2026): a scene of the game that says how an item gets here, and the
market's categories with their pictures. One opens the market window at its prices."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

from poe2_atlas_looks import smooth_edges, wrap_lines
from poe2_hotkeys import display_hotkey, price_key
from poe2_language import display_label
from poe2_market import MARKET_START_TYPES, MARKET_TYPES, SHORT_NAMES
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon, draw_box, photo_banner
from poe2_settings_tiles import SCENE_INK, SCENE_SHADE, SCENES, CanvasButton, margins
from poe2_ssf import ssf_mode

KINDS = (*MARKET_START_TYPES, "Abyss")
COLUMNS = 5
# The scene's height by the screen's, before the zoom: what stands below it shall fit the window without scrolling.
SCENE_HEIGHTS = ((720, 196), (600, 130))


class ItemScene(tk.Canvas):
    """The scene with the two lines on it; it is scaled again once the window rests."""

    def __init__(self, view, height):
        self.view, self.job, self.keep, self.drawn, self.high = view, None, [], 0, height
        super().__init__(view.body, bg=view.colors.shell, bd=0, highlightthickness=0, width=1, height=view.px(height))
        self.bind("<Configure>", self._resized)

    def _resized(self, event):
        if event.width == self.drawn or event.width <= 1:
            return
        if self.job is not None:
            self.after_cancel(self.job)
        self.job = self.after(40 if self.drawn else 0, self.draw)

    def destroy(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        super().destroy()

    def draw(self):
        self.job = None
        view, px, colors = self.view, self.view.px, self.view.colors
        width, height, pad = self.winfo_width(), px(self.high), px(16)
        self.drawn = width
        self.delete("all")
        with smooth_edges():
            self.keep = draw_box(self, 0, 0, width, height, px(14), colors.card)
            scene = photo_banner(self, SCENES["price"][0], width, height - px(14), radius=px(14),
                                 fade=(colors.card, px(96)))
            if scene is not None:
                self.keep.append(scene)
                self.create_image(0, 0, anchor="nw", image=scene)
            key = price_key(view.app)
            line, bold = height - px(26), (view.family, view.pt(10), "bold")
            x = pad
            if key:
                words = display_hotkey(key, view.language == "en")
                wide = tkfont.Font(root=self, font=bold).measure(words) + px(22)
                self.keep += draw_box(self, x, line - px(13), x + wide, line + px(13), px(13), colors.field)
                self.create_text(x + wide / 2, line, text=words, fill=colors.text, font=bold)
                x += wide + px(10)
                rest = view.text("drücken, während die Maus darauf steht", "with the mouse on it")
            else:
                rest = view.text("Die Taste dafür wählst du unter Optionen → Preis-Check.",
                                 "Choose the key for it in Options → Price Check.")
            self.write(x, line, "w", rest, (view.family, view.pt(10)))
        self.write(pad, line - px(17), "sw", view.text("Zeig im Spiel auf ein Item", "Point at an item in the game"),
                   (view.family, view.pt(16), "bold"))

    def write(self, x, y, anchor, words, font):
        for step, fill in ((1, SCENE_SHADE), (0, SCENE_INK)):
            self.create_text(x + step, y + step, anchor=anchor, text=words, fill=fill, font=font)


class KindTile(CanvasButton):
    def __init__(self, parent, view, kind):
        super().__init__(parent, lambda: view.app.open_market_window(kind))
        self.view, self.kind, self.ground = view, kind, view.colors.shell
        self.configure(bg=self.ground, height=view.px(92))
        self.name = display_label(SHORT_NAMES.get(kind, MARKET_TYPES[kind]), view.language)

    def draw(self, _event=None):
        view, px, colors = self.view, self.view.px, self.view.colors
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 1:
            return
        self.delete("all")
        fill = mix_color(colors.card, colors.text, .07) if self.lit else colors.card
        with smooth_edges():
            self.keep = draw_box(self, 0, 0, width, height, px(12), fill)
            self.keep.append(disc_icon(self, px(46), art=f"topics/market/{self.kind}", glyph="market", color=colors.text,
                                       ground=mix_color(fill, "#000000", .35)))
            self.create_image(width // 2, px(32), image=self.keep[-1])
        for points in (9, 8, 7):
            font = view.family, view.pt(points), "bold"
            measured = tkfont.Font(root=self, font=font)
            if all(measured.measure(word) <= width - px(8) for word in self.name.split()):
                break
        lines = wrap_lines(self, font, self.name, width - px(8))[:2]
        self.create_text(width // 2, px(72), text="\n".join(lines), justify="center", fill=colors.text, font=font)


def show_start(view):
    """What stands in the window until an item comes; returns the frames that leave with it."""
    px, app = view.px, view.app
    _, top, _, bottom = view._work_area(view.window)
    high = next((high for room, high in SCENE_HEIGHTS if bottom - top >= px(room)), 0)
    parts = [ItemScene(view, high)] if high else []
    for scene in parts:
        scene.pack(fill="x", pady=(0, px(10)))
    guide = getattr(app, "current", None)
    if (ssf_mode(getattr(app, "prefs", None)) or not hasattr(app, "open_market_window")
            or not getattr(app, "website_enabled", True) or not getattr(guide, "market_listed", False)):
        return parts
    market = tk.Frame(view.body, bg=view.colors.shell)
    view._label(market, view.text("Marktpreise", "Market prices"), bold=True).pack(anchor="w", pady=(px(2), px(6)))
    grid = tk.Frame(market, bg=view.colors.shell)
    grid.pack(fill="x")
    for column in range(COLUMNS):
        grid.columnconfigure(column, weight=1, uniform="kinds")
    for index, kind in enumerate(KINDS):
        row, column = divmod(index, COLUMNS)
        KindTile(grid, view, kind).grid(row=row, column=column, sticky="ew", pady=(0, px(8)),
                                        padx=margins(column, COLUMNS, px(8)))
    market.pack(fill="x")
    return [*parts, market]
