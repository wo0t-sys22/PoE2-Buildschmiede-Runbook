"""The page of the Runbook search behind the crafting workbench, the former Crafting helper: it leads there.

The search hit opens the workbench itself (`poe2_lookup_view._pick_lookup`); this page stays beside it with the
workbench and the website's workbench. The old pickers for item type, base, level and state were taken out on
18.12.2026: the workbench does all of that with the 1.0 modifier pools.
"""

from dataclasses import dataclass
import logging
import webbrowser

from poe2_language import pair_text


TITLE = ("Crafting-Werkbank", "Crafting workbench")


@dataclass
class CraftingHelperState:
    """Kept for the HUD, which holds one per session; the page itself has nothing to remember."""


def render_craft_helper(window, parent):
    _CraftingView(window, parent).draw()


class _CraftingView:
    def __init__(self, window, parent):
        self.window = window
        self.parent = parent
        self.language = window.app.language

    def text(self, german, english):
        return pair_text(german, english, self.language)

    def draw(self):
        from poe2_build_choice_ui import PageParts
        from poe2_tools import tool_band

        window = self.window
        tool_band(window, self.parent, "crafting", self.text(*TITLE), self.text(
            "In der Werkbank wählst du eine Basis, setzt Seltenheit und Mods oder übernimmst ein Item aus dem Spiel "
            "(Strg+C) und probierst Orbs und Omens aus. Sie schlägt dir Schritte zu deinem Wunschaffix vor.",
            "In the workbench you choose a base, set rarity and modifiers or take an item from the game (Ctrl+C) and "
            "try orbs and omens. It suggests steps towards your wanted modifier."))
        parts = PageParts(window, self.parent, self.language)
        card = parts.card()
        card.body.guide_card_color = card.fill
        window.pack_message(card.body, self.text("Basis wählen, Mods setzen, Orbs und Omens ausprobieren.",
                                                 "Choose a base, set modifiers, try orbs and omens."), points=11, padding=4)
        opener = getattr(window.app, "open_crafting_window", None)
        if opener is not None:
            parts.main_button(card, self.text("Crafting-Werkbank öffnen", "Open crafting workbench"), opener)
        parts.pill(card.body, self.text("Crafting-Werkbank im Web ↗", "Crafting workbench on the web ↗"),
                   self.open_website).pack(fill="x", padx=window.layout.px(5), pady=(0, window.layout.px(5)))

    def open_website(self):
        from poe2_item_actions import crafter_page

        try:
            webbrowser.open(crafter_page(self.language))
        except (OSError, webbrowser.Error):
            logging.exception("Crafting-Werkbank der Website konnte nicht geöffnet werden.")
