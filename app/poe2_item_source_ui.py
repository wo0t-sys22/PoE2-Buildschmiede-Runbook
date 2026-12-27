"""The chip "where it drops" in every price check (poe2_item_source), mixed into TradeDialog: under the item's name,
from the first moment, while the Trade search still runs. Quiet, so the price stays what one sees first; the way to
the boss waits behind its i. Without a documented place there is no chip."""

from poe2_atlas_looks import LookCanvas, fit, measure
from poe2_hud_icons import hud_icon
from poe2_item_source import chip_words, item_source, source_tip
from poe2_overlay_theme_art import mix_color

# The chip's row in the item's header, below the rows a view adds under the name.
SOURCE_ROW = 8


class SourceChip(LookCanvas):
    """A pill as wide as its words: a pin, the place bold, its map behind a dot and an i. In a narrow window the map
    stays in the tooltip and a long name ends in "…"."""

    def __init__(self, parent, *, ground, px, font, words, rest, color, on_tip, points=11, tall=27, icon=15):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.words, self.rest, self.color, self.on_tip = words, rest, color, on_tip
        self.points, self.tall, self.icon = points, tall, icon
        self.inline_links = False
        self.pill = 0
        self.shown = ()
        self.over = False
        # The canvas is as wide as the card: only its pill has the tooltip.
        self.bind("<Motion>", lambda event: self._hover(0 <= event.x < self.pill), add="+")
        self.bind("<Leave>", lambda _event: self._hover(False), add="+")

    def render(self, width):
        px, height = self.px, self.px(self.tall)
        bold, plain = self.font(self.points, "bold"), self.font(self.points)
        left, dot = px(self.icon + 15), px(self.points + 4)
        room = width - left - px(18) - dot
        words, rest = self.words, self.rest
        if rest and measure(self, bold, words) + measure(self, plain, rest) > room:
            rest = ""
        words = fit(self, bold, words, room)
        self.shown = words, rest
        middle = left + measure(self, bold, words)
        self.pill = middle + (measure(self, plain, rest) if rest else 0) + px(18) + dot
        fill, tags = mix_color(self.ground, self.color, .09), ("chip",)
        self.paint.box(0, 0, self.pill, height, height // 2, fill, tags=tags)
        self.paint.image(hud_icon(self, "pin", px(self.icon), self.color), px(8 + self.icon / 2), height / 2, tags=tags)
        self.create_text(left, height / 2, text=words, anchor="w", fill=self.color, font=bold, tags=tags)
        if rest:
            self.create_text(middle, height / 2, text=rest, anchor="w", font=plain, tags=tags, fill=self.color)
        center = self.pill - px(10) - dot / 2
        self.paint.disc(center, height / 2, dot, mix_color(fill, self.color, .16), over=fill, tags=tags)
        self.create_text(center, height / 2, text="i", fill=self.color, tags=tags,
                         font=self.font(max(7, self.points - 3), "bold"))
        self.click("chip", lambda: self.on_tip(True, now=True))
        return height

    def _hover(self, over):
        if over != self.over:
            self.over = over
            self.on_tip(over)


class SourceMixin:
    """`source_chip` is the item's SourceChip, None without a documented place."""
    # A view whose item is not to be found but uncovered (the Well of Souls) leaves the chip out.
    SHOWS_SOURCE = True
    source = source_chip = None

    def _source_chip(self, parent):
        self._hide_tip()
        self.source_chip = None
        self.source = item_source(self.listing) if self.SHOWS_SOURCE else None
        if self.source is None:
            return None
        words, rest = chip_words(self.source, self.language)
        chip = self.source_chip = SourceChip(
            parent, ground=parent.cget("bg"), px=self.px,
            font=lambda points, *style: (self.family, self.pt(points), *style),
            words=words, rest=rest, color=mix_color(self.colors.text, self.colors.muted, .45), on_tip=self._source_tip)
        chip.bind("<Destroy>", lambda _event: self._hide_tip(), add="+")
        return chip

    def _source_tip(self, over, *, now=False):
        if not over:
            self._hide_tip()
            return
        show = self._show_tip if now else self._tip_later
        show(self.source_chip, source_tip(self.source, self.language))
