"""The switch "Preis | Crafting" of the price check (Fabi, 22.12.2026, L188: "der Umschalter soll auch im Preis Check ohne
SSF Modus möglich sein"), mixed into TradeDialog, so every view has it.

"Preis" is the view as it is, "Crafting" puts the crafting card (poe2_ssf_view) in its place: nothing is searched twice,
a search that still runs goes on and its price waits behind the switch. An item without anything to craft or to find
(currency, a map) has no switch. A window opens with the price, or with the card of what one can craft where the option
"Preis-Check beginnt mit" says so (feedback on the 2.3 beta, 24.12.2026); while it stays open on "Crafting" the next item shows
its card at once and asks GGG's Trade only when one switches back. In SSF mode (SsfView) the card stands alone.
"""

import tkinter as tk
from types import SimpleNamespace

from poe2_atlas_looks import LookCanvas, measure
from poe2_build_art import build_icon
from poe2_hud_icons import hud_icon
from poe2_item_actions import market_trade_filters, trade_item
from poe2_money import money_art
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image
from poe2_trade_interest import EXPLICIT_GROUPS

MODES = (("price", "Preis", "Price", "market"), ("craft", "Crafting", "Crafting", "tools"))
FIRST_PREF = "item_check_first"
FIRST_MODES = {key: (german, english) for key, german, english, _sign in MODES}


def first_mode(prefs):
    """What the price check shows first, "price" or "craft"."""
    mode = prefs.get(FIRST_PREF)
    return mode if isinstance(mode, str) and mode in FIRST_MODES else "price"


def second_mode(card):
    """What the card behind the switch holds: a unique, a gem or a base without crafting never says "Crafting"
    (Fabi, 23.12.2026: "Ein Unique kann man ja nicht craften")."""
    if card is None or card.kind == "craft":
        return MODES[1][1:]
    if card.rolls:
        return ("Rolls & Fundort", "Rolls & source", "star") if card.places else ("Rolls", "Rolls", "star")
    return "Fundort", "Where it drops", "quest"


class ModeSwitch(LookCanvas):
    """Two halves over the whole width: the chosen one dark blue with bold writing, the other quiet."""
    TALL, POINTS, ICON = 36, 12, 17

    def __init__(self, parent, *, ground, track, chosen, text, muted, px, font, language, on_pick):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(self.TALL))
        self.track, self.chosen_fill, self.text_color, self.muted = track, chosen, text, muted
        self.language, self.on_pick, self.mode = language, on_pick, "price"
        self.second = MODES[1][1:]
        self.inline_links = False

    def show(self, mode, second=None):
        second = second or self.second
        if (mode, second) != (self.mode, self.second):
            self.mode, self.second = mode, second
            self.draw()

    def render(self, width):
        px, height = self.px, self.px(self.TALL)
        self.paint.box(0, 0, width, height, height // 2, self.track)
        for index, (key, german, english, sign) in enumerate((MODES[0], (MODES[1][0], *self.second))):
            x0, x1, on = width * index / 2, width * (index + 1) / 2, key == self.mode
            tag, ink = f"mode_{key}", self.text_color if on else self.muted
            if on:
                self.paint.box(x0, 0, x1, height, height // 2, self.chosen_fill, over=self.track, tags=(tag,))
            else:
                self.create_rectangle(round(x0), 0, round(x1), height, outline="", fill="", tags=(tag,))
            text, font = english if self.language == "en" else german, self.font(self.POINTS, "bold" if on else "normal")
            left = (x0 + x1 - measure(self, font, text) - px(self.ICON + 8)) / 2
            self.paint.image(hud_icon(self, sign, px(self.ICON), ink), left + px(self.ICON) / 2, height / 2, tags=(tag,))
            self.create_text(round(left + px(self.ICON + 8)), height / 2, text=text, anchor="w", fill=ink, font=font,
                             tags=(tag,))
            self.click(tag, lambda key=key: self.on_pick(key))
        return height


class ModeMixin:
    """`mode` is "price" or "craft", `craft` the item's card (poe2_ssf.Card) or None, `craft_card` the drawn one."""
    # A view that is one line, or whose item is still to be uncovered, has no switch.
    SHOWS_MODES = True
    # The view of SSF mode: the card alone, no price and no switch.
    SSF = False
    mode = "price"
    craft = craft_card = craft_box = mode_switch = None
    omen_rows = {}  # _whittle_rows of the item shown
    # A search held back while the card shows: SimpleNamespace(handover).
    waiting_search = None
    # (item text, its card) of _read_craft: the cover and the page behind it ask for the same one.
    craft_read = None
    footer_away = False
    # Whether an item has shown yet: the option counts for the first, then the tab one is on.
    mode_begun = False

    def _read_craft(self):
        """The card of the item as copied (or changed by "Was wäre wenn"); None where it has nothing to say."""
        if not self.raw or not (self.SHOWS_MODES or self.SSF):
            return None
        known = getattr(self, "craft_read", None)
        if known is None or known[0] != self.raw:
            known = self.craft_read = self.raw, ModeMixin._craft_of_item(self)
        return known[1]

    def _craft_of_item(self):
        from poe2_crafting_engine import CraftError
        from poe2_ssf import read

        try:
            card = read(self.raw)
        except (CraftError, KeyError, IndexError, TypeError, ValueError):
            return None  # the price still shows
        if card is None or self.SSF:
            return card
        return card if card.kind == "craft" or card.places or card.rolls else None

    def _whittle_rows(self):
        """{filter id: tip} of the rows behind "Preis" that show the picture of an Omen of Whittling: the modifiers its
        Chaos Orb would replace, with the tip of the crafting card (Fabi, 26.12.2026). By their place in the copied
        text: the item with that modifier alone names its rows, whatever the language. A hybrid has its picture once,
        on its first row."""
        card, rows = self.craft, {}
        if card is None or card.kind != "craft" or card.whittled is None:
            return rows
        from poe2_price_whatif import changed_raw
        from poe2_ssf_view import CraftWords

        words, affixes = CraftWords(self.language, card), self._whatif_affixes()
        texts = words.mod_texts()
        for place, tip in words.omens().items():
            affix = next((affix for affix in affixes if affix.start < card.lines[place] < affix.start + affix.count),
                         None)
            if affix is None or place not in texts:
                continue  # still hidden: it has no row of its own
            others = frozenset(other.key for other in affixes) - {affix.key}
            gear = self._copied_gear(changed_raw(self.raw, self.listing, affixes, others))
            alone = trade_item(gear) if gear else None
            own = {row.id for row in market_trade_filters(alone)
                   if row.id.partition(".")[0] in EXPLICIT_GROUPS} if alone else ()
            row = next((row for row in self.item_rows if row.id in own), None)
            if row is None:
                continue
            rows.setdefault(row.id, tip)
        return rows

    def _omen_sign(self, parent, tip, press, points=10):
        """The small picture of the Omen of Whittling behind a row's text, as high as a line of it: on a lighter disc as
        on the crafting card (Sheet.text_sign). A click is one on the row."""
        from poe2_crafting_finish import WHITTLING

        ground = parent.cget("bg")
        size = int(self.window.tk.call("font", "metrics", (self.family, self.pt(points), "normal"), "-linespace"))
        sign = tk.Canvas(parent, width=size, height=size, bg=ground, highlightthickness=0, bd=0, cursor="hand2")
        sign.create_image(0, 0, anchor="nw", image=pill_image(sign, size, size, mix_color(ground, self.colors.text, .16)))
        art = money_art(WHITTLING)
        sign.picture = build_icon(sign, art, size, zoom=1.25) if art else None
        if sign.picture is not None:
            sign.create_image(size // 2, size // 2, image=sign.picture)
        sign.bind("<Button-1>", lambda _event: press())
        sign.bind("<Enter>", lambda _event: self._tip_later(sign, tip))
        sign.bind("<Leave>", lambda _event: self._hide_tip())
        return sign

    def _modes_render(self):
        """The item changed: the switch and the place for its card; called once its price view is built."""
        self.waiting_search, self.footer_away = None, False
        self._drop_craft_card()
        self._begin_mode()
        if self._has_switch():
            self._show_switch()
        elif self.mode_switch is not None:
            self.mode_switch.pack_forget()
        self._show_mode()

    def _begin_mode(self):
        if not self.mode_begun and self.raw:
            self.mode_begun = True
            if self.craft is not None and self.craft.kind == "craft" and not self.SSF:
                self.mode = first_mode(getattr(self.app, "prefs", None) or {})
        if self.craft is None and not self.SSF:
            self.mode = "price"

    def _has_switch(self):
        return self.craft is not None and not self.SSF

    def _new_switch(self, parent):
        colors = self.colors
        switch = ModeSwitch(
            parent, ground=colors.shell, track=colors.card, chosen=self.active, text=colors.text,
            muted=mix_color(colors.muted, colors.text, .3), px=self.px, language=self.language, on_pick=self.set_mode,
            font=lambda points, *style: (self.family, self.pt(points), *style))
        switch.show(self.mode, second_mode(self.craft))
        return switch

    def _show_switch(self):
        px = self.px
        if self.mode_switch is None:
            self.mode_switch = self._new_switch(self.body)
        if not self.mode_switch.winfo_manager():
            self.mode_switch.pack(fill="x", before=self.body.pack_slaves()[0], pady=(0, px(10)))
        self.mode_switch.show(self.mode, second_mode(self.craft))

    def set_mode(self, mode):
        """Price or crafting card of the same item; a search held back starts with the price."""
        if mode == self.mode or self.SSF or (mode == "craft" and self.craft is None):
            return
        self.mode = mode
        self._close_preview()
        self._hide_tip()
        with self._one_fit():
            self.mode_switch.show(mode)
            self._show_mode()
            self._fit_mode()
        self.canvas.yview_moveto(0)
        waiting, self.waiting_search = self.waiting_search, None
        if mode == "price" and waiting is not None:
            self.search_on_open(waiting.handover)

    def _fit_mode(self):
        """The window takes the height of what it shows now; a view with a height of its own keeps it."""
        self._fit_to_content()

    def _show_mode(self):
        if self.mode == "craft":
            if self.actions.winfo_manager():
                self.actions.pack_forget()
                self.footer_away = True
            if self.craft_box is None:
                self._show_craft_card()
            # No key press may reach a button behind the card.
            focus = self.window.focus_get()
            if focus is not None and str(focus).startswith(f"{self.form}."):
                self.window.focus_set()
            self.form.pack_forget()
            return
        if not self.form.winfo_manager():
            self.form.pack(fill="x")
        self._drop_craft_card()
        if self.footer_away:
            self.footer_away = False
            self.actions.pack(side="bottom", fill="x", before=self.viewport)

    def _show_craft_card(self):
        from poe2_ssf_view import CraftCard

        self.craft_box = tk.Frame(self.pages, bg=self.colors.shell)
        self.craft_box.pack(fill="x")
        self.craft_card = CraftCard(self, self.craft_box)
        # Drawn at the width it gets, so the window knows its height before it shows.
        width = self.body.winfo_width()
        if width <= 1:
            width = self._usual_width() - 2
        self.craft_card.sheet.show(width - 2 * self.body.winfo_pixels(self.body.cget("padx")))

    def _drop_craft_card(self):
        if self.craft_box is not None:
            self.craft_box.destroy()
            self.craft_box = self.craft_card = None

    def _search_held(self, handover):
        """True while the card shows: the search waits until one looks at the price."""
        if self.mode != "craft":
            return False
        self.waiting_search = SimpleNamespace(handover=handover)
        return True
