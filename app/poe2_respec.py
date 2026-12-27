"""Gold costs and the inline calculator used by the HUD."""

import tkinter as tk

from poe2_build_art import build_icon
from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import mix_color
from poe2_r18_features import bundled, localized


RESPEC = bundled("poe2_respec.json")
# What one point costs, above the total: passive tree, ascendancy.
POINTS = {"de": ("Passivpunkt", "Aszendenzpunkt"), "hybrid": ("Passive-Punkt", "Ascendancy-Punkt"),
          "en": ("Passive point", "Ascendancy point")}


def respec_cost(level, passive, ascendancy):
    per_passive = RESPEC["goldPerLevel"][level - 1]
    per_ascendancy = per_passive * RESPEC["ascendancyMultiplier"]
    return per_passive, per_ascendancy, passive * per_passive + ascendancy * per_ascendancy


def render_respec(window, parent, level):
    from poe2_hideout_view import MARKET_ART
    from poe2_tools import tool_band

    language = window.app.language
    english = language == "en"
    theme = window.theme
    px = window.layout.px
    fields = RESPEC["fields"]
    overrides = window.app.respec_values
    values = {field["id"]: overrides.get(field["id"], level if field["id"] == "level" else field["default"])
              for field in fields}

    title = localized(RESPEC["title"], language)
    tool_band(window, parent, "respec", title)
    # Everything on one round card (Fabi, 22.12.2026).
    card = window.card_shell(parent, radius=px(12), inset=px(4))
    card.pack(fill="x", pady=(0, px(6)))
    bg = card.fill
    controls = FlowRow(card.body, bg=bg, gap=px(6), distribute=True)
    controls.pack(fill="x", padx=px(4), pady=(px(3), px(6)))

    total_text = tk.StringVar(parent)
    rate_texts = tk.StringVar(parent), tk.StringVar(parent)

    def refresh():
        passive, ascendancy, total = (f"{amount:,}" for amount in respec_cost(**values))
        if not english:
            passive, ascendancy, total = (amount.replace(",", ".") for amount in (passive, ascendancy, total))
        total_text.set(f"{total} ")
        for text, name, amount in zip(rate_texts, POINTS[language], (passive, ascendancy)):
            text.set(f"{name}  {amount}")

    for field in fields:
        key, low, high = field["id"], field["min"], field["max"]
        caption = localized(field["label"], language)
        cell = tk.Frame(controls, bg=bg)
        tk.Label(cell, text=caption, bg=bg, fg=theme.text, font=window.ui_font(9),
                 anchor="w", padx=0).pack(fill="x")
        row = tk.Frame(cell, bg=bg)
        row.pack(fill="x")
        number = tk.StringVar(cell, str(values[key]))

        def set_value(value, key=key, low=low, high=high, number=number):
            value = max(low, min(high, int(value)))
            values[key] = overrides[key] = value
            number.set(str(value))
            refresh()

        def edit(key=key, low=low, high=high, caption=caption, set_value=set_value, cell=cell):
            def valid(value):
                return value.isascii() and value.isdecimal() and len(value) <= len(str(high)) and low <= int(value) <= high

            def apply(value):
                set_value(value)
                if not cell.winfo_exists():
                    window.refresh_guide()

            window._open_input_dialog(f"{caption} ({low}–{high})", str(values[key]), apply,
                                      "Apply" if english else "Übernehmen", validate=valid, width=18)

        window.small_button(row, "−", lambda key=key, change=set_value: change(values[key] - 1)).pack(side="left")
        window.small_button(row, "+", lambda key=key, change=set_value: change(values[key] + 1)).pack(side="right")
        button = window.small_button(row, "", edit)
        button.configure(textvariable=number, width=3, **window.quiet_colors())
        button.pack(side="left", fill="x", expand=True)

    def price(parent, text, size, **options):
        """A sum of gold: its number with the picture behind it, as every price."""
        label = tk.Label(parent, textvariable=text, compound="right", fg=theme.text, bd=0, **options)
        label.image = build_icon(label, MARKET_ART, window._icon_pixels(size))
        label.configure(image=label.image)
        return label

    result = tk.Frame(card.body, bg=bg)
    result.pack(fill="x", padx=px(4), pady=(0, px(4)))
    tk.Label(result, text="Total" if english else "Gesamt", bg=bg, fg=mix_color(theme.text, theme.control, .3),
             font=window.ui_font(10), bd=0, padx=0).pack(side="left", padx=(0, px(8)))
    price(result, total_text, 24, bg=bg, font=window.title_font(15, "bold"), padx=0).pack(side="left")
    rates = FlowRow(card.body, bg=bg, gap=px(6))
    rates.pack(fill="x", padx=px(4), pady=(0, px(4)))
    for text in rate_texts:
        chip = price(rates, text, 16, bg=theme.field_color, font=window.ui_font(10, "bold"), padx=px(10), pady=px(3))
        window.round_off(chip)
    refresh()
