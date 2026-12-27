"""The tiers of a modifier on the item's base as a bar in the price check's Min/Max card.

Dom wished the price check to know from the crafting helper's rules how high a modifier can go on the item at all, so
a beginner needs no knowledge of what to enter; Fabi chose the tier bar (choice A, 21.12.2026). The tiers come from
`poe2_item_actions.market_tier_ladder`: worst left, best right, each with its roll range and the item level it needs.
The search's span lies in the chosen blue, the item's own roll is a sand line, tiers the item's level does not reach
are hatched and name the level they need. A click on a reachable tier searches from its start.
"""
from decimal import Decimal, InvalidOperation

from poe2_atlas_looks import LookCanvas, measure


def ladder_number(value, language):
    """A tier bound as the price check writes it: "7,9" in German, "7.9" in English, no trailing zeros."""
    text = f"{Decimal(value).normalize():f}"
    return text.replace(".", ",") if language != "en" else text


def tier_span(step, language):
    """"36–40", or "35" for a tier of one value."""
    low, high = ladder_number(step.low, language), ladder_number(step.high, language)
    return low if low == high else f"{low}–{high}"


def bound_value(text):
    """A typed Min or Max as a number, None when empty or no number."""
    text = (text or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def reachable(ladder, level):
    """The tiers an item of `level` can roll, best first; every tier where the level is unknown."""
    return tuple(step for step in ladder if not level or step.level <= level)


class TierLadder(LookCanvas):
    """One segment per tier: the range inside, the tier and, for a locked one, its item level below."""

    BAR, CAPTION, MARK = 30, 16, 4

    def __init__(self, parent, ladder, *, ground, px, family, colors, language, level, roll, own, on_pick, pt=int):
        super().__init__(parent, ground=ground, px=px, font=lambda points, *style: (family, pt(points), *style),
                         height=px(self.BAR + self.CAPTION + self.MARK))
        self.steps = tuple(reversed(ladder))  # worst left
        self.colors, self.language, self.level, self.roll, self.own = colors, language, level, roll, own
        self.on_pick = on_pick
        self.span = (None, None)
        self.active = True
        self.inline_links = False

    def show(self, lower, upper, active=True):
        """The search's bounds as typed (None for open) and whether the row is in the search at all."""
        span = (bound_value(lower), bound_value(upper))
        if (span, active) != (self.span, self.active):
            self.span, self.active = span, active
            self.draw()

    def locked(self, step):
        return bool(self.level) and step.level > self.level

    def searched(self, step):
        if not self.active:
            return False
        lower, upper = self.span
        if lower is None and upper is None:
            return False
        return (lower is None or step.high >= lower) and (upper is None or step.low <= upper)

    def label(self, text, room, points=8, bold=False):
        """`text`, else the first of its shorter forms that fits `room` pixels, else nothing."""
        font = self.font(points, *(("bold",) if bold else ()))
        for option in (text if isinstance(text, tuple) else (text,)):
            if measure(self, font, option) <= room:
                return option, font
        return "", font

    def render(self, width):
        px, colors = self.px, self.colors
        count = len(self.steps)
        gap = px(3)
        top, bar = px(self.MARK), px(self.BAR)
        bottom = top + bar
        segment = (width - gap * (count - 1)) / max(1, count)
        german = self.language != "en"
        for index, step in enumerate(self.steps):
            x0 = index * (segment + gap)
            x1 = x0 + segment
            tag = f"tier{step.tier}"
            locked = self.locked(step)
            if locked:
                fill, ink = colors["locked"], colors["faint"]
            elif self.searched(step):
                fill, ink = colors["chosen"], colors["chosen_text"]
            else:
                fill, ink = colors["tier"], colors["text"]
            self.paint.box(x0, top, x1, bottom, px(5), fill, tags=(tag,))
            if locked:
                self._hatch(x0, top, x1, bottom, colors["hatch"], tag)
            text, font = self.label(tier_span(step, self.language), segment - px(6))
            if text:
                self.create_text((x0 + x1) / 2, top + bar / 2, text=text, fill=ink, font=font, tags=(tag,))
            own = step.tier == self.own
            if locked:
                need = (f"ab Lvl {step.level}" if german else f"ilvl {step.level}", f"Lvl {step.level}",
                        str(step.level))
                caption, font = self.label(need, segment)
                color = colors["faint"]
            else:
                tier = f"T{step.tier}"
                caption, font = self.label((f"{tier} · {'deins' if german else 'yours'}", tier) if own else tier,
                                           segment, bold=own)
                color = colors["text"] if own else colors["muted"]
            if caption:
                self.create_text((x0 + x1) / 2, bottom + px(3), text=caption, anchor="n", fill=color, font=font,
                                 tags=(tag,))
            if not locked:
                self.click(tag, lambda step=step: self.on_pick(step))
            if own and self.roll is not None:
                spread = step.high - step.low
                share = float((Decimal(str(self.roll)) - step.low) / spread) if spread else .5
                x = x0 + px(4) + (segment - px(8)) * min(1.0, max(0.0, share))
                # Two ticks into the bar from above and below, so the range in its middle stays readable.
                for y0, y1 in ((0, top + px(7)), (bottom - px(7), bottom + px(2))):
                    self.create_rectangle(x - px(1.5), y0, x + px(1.5), y1, width=0, fill=colors["roll"],
                                          tags=(tag, "roll"))
        return top + bar + px(self.CAPTION)

    def _hatch(self, x0, y0, x1, y1, color, tag):
        """Diagonal lines across a locked tier, clipped to it."""
        height, step = y1 - y0, self.px(6)
        start = x0 - height
        while start < x1:
            ax, ay, bx, by = start, y1, start + height, y0
            if ax < x0:
                ay -= x0 - ax
                ax = x0
            if bx > x1:
                by += bx - x1
                bx = x1
            if bx > ax:
                self.create_line(ax, ay, bx, by, fill=color, width=1, tags=(tag,))
            start += step
