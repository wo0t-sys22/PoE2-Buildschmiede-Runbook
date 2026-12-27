"""Link list (Design C): the targets of an article as round pills in a row that wraps.

The pills are grey like every button that is not chosen. Those within the Runbook carry their sign in a disc and end in
›, web pills end in ↗. Each row keeps a
real button with the plain title, so keyboard focus, invoke() and caption lookups stay unchanged.
"""

import tkinter as tk
from urllib.parse import urlsplit

from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import mix_color
from poe2_round_art import PILL_RADIUS, disc_icon

ICON_SIZE = 20
WEB_ICONS = {"buildschmiede.de": "brand", "www.buildschmiede.de": "brand"}


def web_icon(url):
    """Our own pages carry the brand mark, reference sites a neutral book."""
    return WEB_ICONS.get(urlsplit(url or "").hostname or "", "book")


class LinkList:
    def __init__(self, window, parent, *, external=False, stacked=False):
        self.window = window
        self.external = external
        px = window.layout.px
        self.fill = parent.cget("bg")
        # stacked: one link under the other, each as wide as its name (Fabi, 18.12.2026: the map page's web links
        # beside the map index).
        self.stacked = stacked
        self.surface = tk.Frame(parent, bg=self.fill) if stacked else FlowRow(parent, bg=self.fill, gap=px(5))
        self.rows = []

    # The lexicon packs, hides and checks its link rows like any other container.
    def pack(self, **options):
        self.surface.pack(**options)
        return self

    def pack_forget(self):
        self.surface.pack_forget()

    def winfo_manager(self):
        return self.surface.winfo_manager()

    def add(self, title, action, *, icon="", art="", subtitle=""):
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        # A button like every other: the quiet grey of a field, without a frame (Fabi, 22.12.2026).
        rest = theme.button_color
        muted = mix_color(theme.text, rest, .38)
        ink = theme.text
        pill = window.card_shell(self.surface, bg=self.fill, fill=rest, border="",
                                 radius=px(PILL_RADIUS + 2), inset=px(1), border_inset=0)
        fill = pill.fill
        row = tk.Frame(pill.body, bg=fill, cursor="hand2")
        row.pack(fill="x")
        # As in the words of every other web button: white and right behind them.
        glyph = tk.Label(row, text="↗" if self.external else "›", bg=fill, fg=theme.text,
                         font=window.ui_font(9 if self.external else 12, "bold"), bd=0, padx=0, pady=0, cursor="hand2")
        glyph.pack(side="right", padx=(0, px(9)))
        picture = None
        if not self.external and (icon or art):
            picture = tk.Label(row, bg=fill, bd=0, padx=0, pady=0, cursor="hand2")
            from poe2_overlay_base import HUD_ICON_ART  # the base imports the lexicon, which imports this
            ref, fallback = HUD_ICON_ART.get(icon or "lookup", ("", icon or "lookup"))
            image = disc_icon(picture, window._icon_pixels(ICON_SIZE), art=art or ref or None, glyph=fallback,
                              color=theme.accent, ground=mix_color(theme.control, "#000000", .3))
            picture.configure(image=image)
            picture.icon = image
            picture.pack(side="left", padx=(px(4), 0), pady=px(2))
        texts = tk.Frame(row, bg=fill, cursor="hand2")
        texts.pack(side="left", fill="x", expand=True, padx=(px(8), px(3)) if self.external else 0)
        button = window.small_button(texts, title, action)
        button.configure(anchor="w", justify="left", bd=0, relief="flat", overrelief="flat",
                         padx=px(1) if self.external else px(6 if picture else 9), pady=px(3), highlightthickness=0,
                         font=window.ui_font(9, "bold"), wraplength=max(1, window.layout.width - px(90)),
                         bg=fill, fg=ink, activebackground=window._card_surface(mix_color(rest, theme.text, .08)),
                         activeforeground=ink)
        button.pack(fill="x")
        parts = [row, glyph, texts] + ([picture] if picture else [])
        if subtitle:
            note = tk.Label(texts, text=subtitle, anchor="w", justify="left", bg=fill, fg=muted,
                            font=window.ui_font(8), bd=0, padx=px(9), pady=0, cursor="hand2",
                            wraplength=max(1, window.layout.width - px(90)))
            note.pack(fill="x", pady=(0, px(3)))
            parts.append(note)
            button.link_subtitle = note
        button.link_row, button.link_glyph, button.link_pill = row, glyph, pill
        for part in parts:
            part.bind("<ButtonRelease-1>", lambda _event: button.invoke(), add="+")
        pill.activate(button)
        if self.stacked:
            pill.pack(anchor="w", pady=(0 if not self.rows else px(4), 0))
        self.rows.append(button)
        return button

