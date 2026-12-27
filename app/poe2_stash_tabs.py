"""Stash tab recommendations for the FAQ "stash-tabs": short tiles after the website's stash guide."""

import tkinter as tk
from typing import NamedTuple

from poe2_build_pages_ui import info_mark
from poe2_language import display_label

STASH_TABS_FAQ = "stash-tabs"
Labels = tuple[str, str, str]


class StashTab(NamedTuple):
    name: Labels
    icon: str
    art: str
    text: Labels


class StashGroup(NamedTuple):
    title: Labels
    intro: Labels
    tabs: tuple[StashTab, ...]


STASH_LEAD: Labels = (
    "Die vier normalen Fächer reichen für den Anfang. Kauf erst, wenn dich etwas bremst, ungefähr in dieser Reihenfolge.",
    "Die vier normalen Tabs reichen für den Anfang. Kauf erst, wenn dich etwas bremst, ungefähr in dieser Reihenfolge.",
    "The four regular tabs are enough to start. Buy more once something slows you down, roughly in this order.",
)

# Order and advice follow the website's "Welche Fächer würde ich kaufen?" (stash-guide-update.php).
# Icons are the league and market art the Runbook already uses for market categories. The merchant tile uses the HUD market scales.
STASH_GROUPS: tuple[StashGroup, ...] = (
    StashGroup(("Die ersten Käufe", "Die ersten Käufe", "Your first buys"), ("", "", ""), (
        StashTab(("Währungsfach", "Currency Tab", "Currency Tab"), "currency", "topics/market/Currency", (
            "Dein erster Kauf. Hält große Stapel Kugeln und Splitter, schon ab der Kampagne.",
            "Dein erster Kauf. Hält große Stacks Orbs und Shards, schon ab der Kampagne.",
            "Your first buy. Holds large stacks of orbs and shards from the campaign on.")),
        StashTab(("Kartenfach", "Map Tab", "Map Tab"), "atlas_progression", "topics/waystones.webp", (
            "Sobald du regelmäßig im Atlas spielst. Sortiert deine Wegsteine nach Stufe.",
            "Sobald du regelmäßig im Atlas spielst. Sortiert deine Waystones nach Tier.",
            "Once you map regularly. Sorts your Waystones by tier.")),
        StashTab(("Händlerfach", "Merchant’s Tab", "Merchant’s Tab"), "market", "", (
            "Wenn du Ausrüstung über Ange verkaufst, auch während du offline bist. In SSF brauchst du es nicht.",
            "Wenn du Gear über Ange verkaufst, auch während du offline bist. In SSF brauchst du den Tab nicht.",
            "If you sell gear through Ange, even while you are offline. Skip it in SSF.")),
        StashTab(("Fragmentfach", "Fragment Tab", "Fragment Tab"), "endgame", "topics/market/Fragments", (
            "Wenn Tafeln, Splitter und Prüfungszugänge deine normalen Fächer füllen.",
            "Wenn Tablets, Splinters und Trial-Zugänge deine normalen Tabs füllen.",
            "Once Tablets, splinters and Trial keys fill your regular tabs.")),
        StashTab(("Quad-Fach", "Quad Tab", "Quad Tab"), "inventory", "topics/strongbox.webp", (
            "Sammelfach, wenn du erst nach mehreren Maps sortierst. Sonst reicht ein normales Fach.",
            "Dump Tab, wenn du erst nach mehreren Maps sortierst. Sonst reicht ein normaler Tab.",
            "A dump tab if you sort after several maps. Otherwise a regular tab will do.")),
    )),
    StashGroup(("Liga- und Spezialfächer", "Liga- und Spezial-Tabs", "League and special tabs"), (
        "Erst kaufen, wenn genau dieses Material deine Truhe füllt. Bis dahin reicht ein normales Fach.",
        "Erst kaufen, wenn genau das Zeug deinen Stash füllt. Bis dahin reicht ein normaler Tab.",
        "Buy these once that specific loot fills your stash. Until then a regular tab does the job."), (
        StashTab(("Essenzfach", "Essence Tab", "Essence Tab"), "currency", "topics/market/Essences", (
            "Für Essenzen, die du zum gezielten Herstellen von Ausrüstung sammelst.",
            "Für Essences, die du zum gezielten Craften sammelst.",
            "For Essences you save up for targeted crafting.")),
        StashTab(("Ritualfach", "Ritual Tab", "Ritual Tab"), "ritual", "topics/market/Ritual", (
            "Für Omen und anderes aus Ritualen, wenn du Omen zum Herstellen hortest.",
            "Für Omens und Ritual-Loot, wenn du Omens fürs Craften hortest.",
            "For Omens and other Ritual loot you stockpile for crafting.")),
        StashTab(("Deliriumfach", "Delirium Tab", "Delirium Tab"), "currency", "topics/market/Delirium", (
            "Für Flüssige Emotionen und anderes aus dem Delirium, wenn du es farmst.",
            "Für Liquid Emotions und Delirium-Loot, wenn du Delirium farmst.",
            "For Liquid Emotions and other Delirium loot once you farm it.")),
        StashTab(("Abgrundfach", "Abyss Tab", "Abyss Tab"), "currency", "topics/market/Abyss", (
            "Für Knochen und anderes aus dem Abgrund, wenn du ihn regelmäßig spielst.",
            "Für Bones und Abyss-Loot, wenn du Abyss regelmäßig spielst.",
            "For bones and other Abyss loot once you run Abyss regularly.")),
        StashTab(("Rissfach", "Breach Tab", "Breach Tab"), "currency", "topics/market/Breach", (
            "Für Katalysatoren und Splitter aus Rissen, wenn du Risse farmst.",
            "Für Catalysts und Splinters, wenn du Breach farmst.",
            "For Catalysts and splinters once you farm Breach.")),
        StashTab(("Expeditionsfach", "Expedition Tab", "Expedition Tab"), "currency", "topics/market/Expedition", (
            "Für Artefakte und Logbücher, wenn du Expeditionen farmst.",
            "Für Artifacts und Logbooks, wenn du Expedition farmst.",
            "For Artifacts and Logbooks once you farm Expedition.")),
        StashTab(("Runen und Seelenkerne", "Socketable Tab", "Socketable Tab"), "currency", "topics/market/Runes", (
            "Für Runen und Seelenkerne. Kaufst du sie bei Bedarf am Währungsmarkt, brauchst du es kaum.",
            "Für Runes und Soul Cores. Kaufst du sie bei Bedarf über die Currency Exchange, brauchst du den Tab kaum.",
            "For Runes and Soul Cores. Rarely needed if you buy them on the Currency Exchange.")),
        StashTab(("Gemmenfach", "Gem Tab", "Gem Tab"), "gem", "topics/market/UncutGems", (
            "Für viele Gemmen auf einmal, wenn du ständig Gemmen für mehrere Builds sammelst.",
            "Für viele Gems auf einmal, wenn du ständig Gems für mehrere Builds sammelst.",
            "For lots of gems, if you keep collecting gems for several builds.")),
    )),
)


def render_stash_tabs(window, parent, language):
    """Lead, then one heading and a grid of info tiles per group: two columns, one where the longest word of all
    tiles does not fit („Expeditionsfach“ on the narrowest HUD)."""
    px = window.layout.px
    gap = px(7)
    word = max(font.measure(part) for tab in (tab for group in STASH_GROUPS for tab in group.tabs)
               for font, texts in ((window.ui_font(11, "bold"), tab.name), (window.ui_font(10), tab.text))
               for part in display_label(texts, language).split())

    def arrange(grid, columns):
        grid.stash_columns = columns
        grid.columnconfigure(1, weight=columns - 1, uniform="stash" if columns == 2 else "")
        for index, card in enumerate(grid.winfo_children()):
            row, column = divmod(index, columns)
            # Each column takes its half of the gap: both tiles are equally wide.
            sides = ((0, gap - gap // 2), (gap // 2, 0))[column] if columns == 2 else 0
            card.grid(row=row, column=column, sticky="nsew", padx=sides, pady=(0, px(6)))

    def flow(event):
        card = event.widget.winfo_children()[0]
        room = event.width // 2 - (gap - gap // 2) - card.labels_left - px(7) - card.inset
        columns = 2 if room >= word else 1
        if columns != event.widget.stash_columns:
            arrange(event.widget, columns)

    def card():
        surface = window.card_shell(parent, radius=px(12), inset=px(3))
        surface.pack(fill="x", pady=(0, px(6)))
        surface.body.guide_card_color = surface.fill
        return surface

    window.pack_message(card().body, display_label(STASH_LEAD, language), plain=True, padding=4)
    for group in STASH_GROUPS:
        # One card a group, its tiles in the grey of a field; what the group is good for behind an i (Fabi, 22.12.2026).
        surface = card()
        title = display_label(group.title, language)
        head = tk.Frame(surface.body, bg=surface.fill)
        head.pack(fill="x", padx=px(6), pady=(px(3), px(4)))
        if intro := display_label(group.intro, language):
            info_mark(window, head, title, intro).pack(side="right", padx=(px(6), 0))
        name = tk.Label(head, text=title, anchor="w", justify="left", bg=surface.fill, fg=window.theme.text,
                        font=window.ui_font(12, "bold"), bd=0, padx=0, pady=0, width=1)
        name.pack(side="left", fill="x", expand=True)
        name.bind("<Configure>", lambda event, name=name: name.configure(wraplength=max(1, event.width)))
        grid = tk.Frame(surface.body, bg=surface.fill, width=1)
        grid.pack(fill="x", padx=px(4), pady=(0, px(1)))
        grid.columnconfigure(0, weight=1, uniform="stash")
        for tab in group.tabs:
            _stash_card(window, grid, tab, language)
        arrange(grid, 2)
        grid.bind("<Configure>", flow)


def _stash_card(window, parent, tab, language):
    theme, px = window.theme, window.layout.px
    surface = window.card_shell(parent, fill=theme.field_color, radius=px(9), inset=px(2))
    surface.body.pack_configure(expand=False)  # both tiles of a row begin at the same height
    fill = surface.fill
    picture = tk.Label(surface.body, bg=fill, bd=0, padx=0, pady=0)
    window._set_hud_icon(picture, tab.icon, window._icon_pixels(34), theme.accent, artwork=tab.art)
    picture.pack(side="left", anchor="n", padx=(px(7), px(8)), pady=px(7))
    labels = tk.Frame(surface.body, bg=fill, width=1)
    labels.pack(side="left", fill="both", expand=True, pady=px(6), padx=(0, px(7)))
    title = tk.Label(labels, text=display_label(tab.name, language), width=1, anchor="w", justify="left",
                     bg=fill, fg=theme.text, font=window.ui_font(11, "bold"), bd=0, padx=0, pady=0)
    title.pack(fill="x")
    text = tk.Label(labels, text=display_label(tab.text, language), width=1, anchor="w", justify="left",
                    bg=fill, fg=theme.text, font=window.ui_font(10), bd=0, padx=0, pady=0)
    text.pack(fill="x", pady=(px(2), 0))
    surface.stash_title, surface.stash_text = title, text
    # Where the labels begin: the edge, the picture and the gaps beside it.
    surface.labels_left = surface.inset + picture.winfo_reqwidth() + px(7) + px(8)

    def fit(event):
        wrap = max(1, event.width)
        for widget in (title, text):
            if widget.winfo_pixels(widget.cget("wraplength")) != wrap:
                widget.configure(wraplength=wrap)

    labels.bind("<Configure>", fit)
    return surface
