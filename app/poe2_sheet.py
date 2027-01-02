"""The building blocks of the Runbook's large tool windows: the crafting workbench (poe2_crafting_window) and the Atlas
planner (poe2_atlas_planner). Fabi, 22.12.2026: the workbench's four tabs are the measure for every large window.

A window owns tabs (Tab), a tab lays out cards (Panel), and a card's Sheet draws its content on a canvas in colour
direction B: grey ground, dark blue only for what is chosen, sand only for the one main button, no frames, large
pictures, prices with the currency's picture, extra words only behind an i (Hint).

The owner of these pieces is the window's class: it has window, palette (PlanPalette), looks (PlanLooks), px, font(size,
weight) and hint.
"""

from __future__ import annotations

import re
import time
import tkinter as tk
from tkinter import font as tkfont, ttk

from plattform import place_window, window_origin
from poe2_atlas_looks import SAND, SAND_TEXT, LookCanvas, SlimScroll, draw_money, fit, fit_money, linespace, measure, \
    measure_money, wrap_lines, wrap_money
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import Pill, RoundCard, ground_of
from poe2_mod_icons import mod_icon, sign_icon
from poe2_money import money_art
from poe2_overlay_controls import BrandTitle, brand_sand, title_close, watch
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image
from poe2_tool_dock import is_docked

GOOD, GOOD_FILL = "#a9d98f", "#1f3420"
BAD, BAD_FILL = "#f0a596", "#3a2421"
DONE_FILL = "#294d2b"  # the disc below a tick
YES_FILL, NO_FILL = "#2c6a34", "#8a2f28"  # the two answers to a question, in white writing (as on the website)
ART_LIMIT = 420  # the leading picture on a 4K screen; the art pack holds 96 pixels
TIP_DELAY = 160
REST = 120  # ms a window keeps its size before what lies in it follows
CHIP_KEYS = ("tone", "size", "command", "tip", "sign", "art", "color", "strike")


class Hint:
    """The small window behind an i: a title and a few words beside the pointer, or a card with a picture, value tiles
    and chips (`card`: art, where, why, tiles [(text, chosen)], lead, chips [text], more), what omens take from the item
    (`card`: omens, foot), or an item as the game shows it (`card`: item, marks {line: wanted})."""

    def __init__(self, owner):
        self.owner, self.window, self.shown, self.job = owner, None, None, None

    def later(self, key, title, text, x, y, card=None):
        if key == self.shown:
            return
        self.hide()
        self.shown = key
        self.job = self.owner.window.after(TIP_DELAY, lambda: self.show(title, text, x, y, card))

    def show(self, title, text, x, y, card=None):
        self.job = None
        owner, px = self.owner, self.owner.px
        ground = mix_color(owner.palette.card, owner.palette.text, .12)
        window = self.window = tk.Toplevel(owner.window)
        window.withdraw()
        window.overrideredirect(True)
        window.configure(bg=ground, padx=px(14), pady=px(10))
        try:
            window.attributes("-topmost", True)
        except tk.TclError:
            pass
        if card is not None and card.get("item"):
            from poe2_build_items import render_item_card

            window.configure(padx=0, pady=0)
            marks = {line: (GOOD, GOOD_FILL) if wanted else (BAD, BAD_FILL) for line, wanted in card["marks"].items()}
            sheet = render_item_card(window, card["item"], None, px=px, font=owner.font, marks=marks)
            width = px(340)
            window.columnconfigure(0, minsize=width)
        elif card is not None:
            sheet = Sheet(window, owner, lambda sheet, width: self._card(sheet, width, title, text, card), ground)
            width = px(400)
        else:
            sheet = Sheet(window, owner, lambda sheet, width: self._plain(sheet, width, title, text), ground)
            lines = [(title, owner.font(11, "bold")), *((line, owner.font(10)) for line in text.split("\n"))]
            width = min(px(340), max(measure_money(sheet, font, line) for line, font in lines) + px(2))
        if isinstance(sheet, Sheet):
            sheet.show(width)
            sheet.configure(width=width)
        sheet.grid(sticky="ew")
        window.update_idletasks()
        self._place(window, int(x) + px(14), int(y) + px(18))
        if card is not None and card.get("item"):  # its lines wrap once the window has its width
            sheet.bind("<Configure>", lambda _event, x=int(x) + px(14), y=int(y) + px(18): self._place(window, x, y), add="+")
        window.deiconify()
        window.lift()

    def _place(self, window, x, y):
        owner, px = self.owner, self.owner.px
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        below, pointer = y, (x - px(14), y - px(18))
        # Inside the window, whichever monitor it stands on.
        if x + width > owner.window.winfo_rootx() + owner.window.winfo_width():
            # Not over its left edge either: beside the screen's edge the words would be cut off.
            x = max(owner.window.winfo_rootx(), x - width - px(28))
        if y + height > owner.window.winfo_rooty() + owner.window.winfo_height():
            y -= height + px(36)
        y = max(owner.window.winfo_rooty(), y)
        if x <= pointer[0] < x + width and y <= pointer[1] < y + height:
            # Too high for the room above the pointer: under it the hint would close itself. It stands out of the window
            # then, below the pointer, or beside it where the pointer's monitor ends.
            look = getattr(getattr(getattr(owner, "app", None), "native", None), "work_area", None)
            left, top, right, bottom = look and look(point=pointer) or (
                0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
            x, y = max(left, min(x, right - width)), below
            if y + height > bottom:
                y = max(top, bottom - height)
                x = pointer[0] - width - px(14)
                if x < left:
                    x = pointer[0] + px(14)
        window.geometry(f"+{x}+{y}")

    def _plain(self, sheet, width, title, text):
        """A title and a few words, prices with the currency's picture; returns the bottom."""
        ink = mix_color(self.owner.palette.text, sheet.ground, .15)
        y = sheet.words(0, 0, title, 11, "bold", width=width) + sheet.px(3) if title else 0
        for line in text.split("\n") if text else ():
            y = sheet.words(0, y, line, 10, fill=ink, width=width)
        return y

    def _card(self, sheet, width, title, text, card):
        """The card's content on its sheet; returns the bottom."""
        if card.get("omens"):
            from poe2_crafting_finish import draw_omens

            return draw_omens(sheet, width, card)
        px, colors = sheet.px, self.owner.palette
        size, left = px(46), 0
        if card.get("art"):
            sheet.paint.disc(size / 2, size / 2, size, mix_color(sheet.ground, colors.text, .06))
            sheet.paint.image(build_icon(sheet, card["art"], size, circle=True, limit=ART_LIMIT), size / 2, size / 2)
            left = size + px(12)
        y = sheet.words(left, 0, title, 14, "bold", width=width - left)
        if card.get("where"):
            y = sheet.words(left, y, card["where"], 11, fill=colors.muted, width=width - left)
        y = max(y, size if left else 0) + px(8)
        if text:
            y = sheet.words(0, y, text, 12, width=width) + px(8)
        for line, chosen in card.get("tiles", ()):
            fill, pad = (colors.tones["selected"][0] if chosen else mix_color(sheet.ground, colors.text, .07)), px(11)
            bottom = sheet.words(pad, y + px(8), line, 12, width=width - 2 * pad, tags=("words",)) + px(8)
            sheet.paint.box(0, y, width, bottom, px(10), fill, tags=("tile",))
            sheet.tag_raise("words")
            y = bottom + px(7)
        if card.get("lead"):
            y = sheet.words(0, y + px(2), card["lead"], 12, width=width) + px(6)
        if card.get("chips"):
            y = sheet.chips(0, width, y, [{"text": each, "tone": "good"} for each in card["chips"]], size=11) + px(8)
        if card.get("more"):
            y = sheet.words(0, y, card["more"], 11, fill=colors.muted, width=width) + px(8)
        return y - px(6)

    def hide(self):
        self.shown = None
        if self.job:
            self.owner.window.after_cancel(self.job)
            self.job = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


class RoundHint(Hint):
    """The Hint with the corners of the menus, where the system rounds them."""

    def show(self, title, text, x, y, card=None):
        super().show(title, text, x, y, card)
        native = self.owner.looks.native
        if native is not None and hasattr(native, "style_popup"):
            native.style_popup(self.window, border=str(self.window.cget("bg")))


def window_rests(widget):
    """False while the window around a widget is being dragged larger or smaller, up to REST ms after its last size."""
    window, now = widget.winfo_toplevel(), time.monotonic()
    size, (last, since) = (window.winfo_width(), window.winfo_height()), window.__dict__.get("_rested", (None, 0))
    if size != last:
        # Its first size is none one drags, nor is one it gets before it shows.
        since = now if last and window.winfo_viewable() else 0
        window._rested = size, since
    return now - since > REST / 1000


class Sheet(LookCanvas):
    """A canvas one method draws: content(sheet, width) returns the height. `room` is the height that shows, for what
    stands in the middle or at the bottom of its card."""

    def __init__(self, parent, owner, content, ground):
        super().__init__(parent, ground=ground, px=owner.px, font=owner.font)
        self.owner, self.content, self.room = owner, content, 0
        self.tips = {}  # tag: (title, text) or (title, text, card)
        self.said = []  # the texts drawn, for tests and checks
        self.instead = None  # a click it answers with True does nothing else (a material in the hand)
        self.rest_job = None
        self.on_hold = None  # called instead of drawing, while the window opens one part after the other
        self.bind("<Leave>", lambda _event: owner.hint.hide(), add="+")
        self.bind("<Destroy>", lambda _event: self._followed(), add="+")

    def _configured(self, event):
        if event.width != self.drawn_width:
            self.follow()

    def follow(self):
        """Draws at its new width or room: at once, but only when it rests while the window is dragged. Every size on
        the way drew everything, once for the width and once for the height (night run 24.12.2026)."""
        if self.on_hold is not None:
            self.on_hold()
            return
        if window_rests(self) or self.drawn_width is None:
            self.draw()
            return
        self._followed()
        self.rest_job = self.after(REST, self.draw)

    def _followed(self):
        if self.rest_job is not None:
            self.after_cancel(self.rest_job)
            self.rest_job = None

    def draw(self):
        self._followed()
        if self.on_hold is None:
            super().draw()

    def render(self, width):
        self.tips.clear()
        self.said.clear()
        return max(1, round(self.content(self, width) or 1))

    def show(self, width):
        """Draws at a width without a window on the screen."""
        self.drawn_width = width
        self.paint.reset()
        self.commands.clear()
        self.configure(height=self.render(width))

    def _motion(self, event, tags=None):
        tags = self.tags_at(event.x, event.y) if tags is None else tags
        super()._motion(event, tags)
        for tag in tags:
            if tag in self.tips:
                title, text, *card = self.tips[tag]
                self.owner.hint.later((self, tag), title, text, event.x_root, event.y_root, *card)
                return
        self.owner.hint.hide()

    def _release_at(self, event):
        self.owner.hint.hide()
        if self.instead is not None and self.instead(event):
            self.pressed = None
            return
        super()._release_at(event)

    # Pieces ---------------------------------------------------------------------------------------------------

    def words(self, x, y, text, size=12, weight="normal", fill=None, *, align="left", width=None, limit=0, tags=()):
        """Text in lines from y downwards; returns the bottom."""
        self.said.append(text)
        font = self.font(size, weight)
        fill = fill or self.owner.palette.text
        lines = wrap_money(self, font, text, width) if width else [text]
        while width and size > 9 and max(measure_money(self, font, line) for line in lines) > width:
            # One word alone is wider, a long name in large writing.
            size -= 1
            font = self.font(size, weight)
            lines = wrap_money(self, font, text, width)
        if width and max(measure_money(self, font, line) for line in lines) > width:
            # "Umwandlungssphäre" in the smallest writing too: it parts at its joint, no letter goes over the edge.
            lines = wrap_money(self, font, split_words(self, font, text, width)[0], width)
        if limit and len(lines) > limit:
            lines = [*lines[:limit - 1], fit_money(self, font, " ".join(lines[limit - 1:]), width)]
        step = round(linespace(self, font) * 1.1)
        anchor = {"left": "w", "center": "center", "right": "e"}[align]
        for line in lines:
            draw_money(self, x, y + step / 2, line, font, fill, anchor=anchor, tags=tags)
            y += step
        return y

    def art(self, ref, x, y, size, *, shade=1.0, tags=()):
        return self.paint.image(build_icon(self, ref, round(size), shade=shade, limit=ART_LIMIT) if ref else None,
                                x, y, tags=tags)

    def material(self, name, x, y, size, *, shade=1.0, tags=()):
        return self.art(money_art(name), x, y, size, shade=shade, tags=tags)

    def tone(self, tone, over):
        colors = self.owner.palette
        return {"plain": (mix_color(over, colors.text, .07), mix_color(colors.text, over, .08)),
                "dim": (mix_color(over, colors.text, .04), colors.muted), "good": (GOOD_FILL, GOOD),
                "bad": (BAD_FILL, BAD), "blue": (colors.tones["selected"][0], colors.text),
                "main": (SAND, SAND_TEXT), "yes": (YES_FILL, "#ffffff"), "no": (NO_FILL, "#ffffff")}[tone]

    def chip_font(self, chip, size):
        return (*self.font(size)[:2], "overstrike") if chip.get("strike") else self.font(size, "bold")

    def chip_size(self, chip, size=11):
        px, text = self.px, chip["text"]
        width = measure_money(self, self.chip_font(chip, size), text) + 2 * px(12)
        if chip.get("tip"):
            width += px(24)
        if chip.get("sign"):
            width += px(22)
        if chip.get("art"):
            width += px(22)
        return width

    def chip(self, x, middle, text, *, tone="plain", size=11, command=None, tip=None, sign="", over=None, height=30,
             art="", color="", strike=False):
        """A round chip from x at the middle line; returns its right edge. A tip puts an i at its end, art a small
        picture at its start; color is the ink of a chip in a colour of its own, such as a mechanic's."""
        px, over = self.px, over or self.ground
        fill, ink = self.tone(tone, over)
        if color:
            fill, ink = mix_color(over, color, .17), color
        chip = {"text": text, "tip": tip, "sign": sign, "art": art, "strike": strike}
        width = self.chip_size(chip, size)
        ident = f"chip{len(self.said)}"
        self.said.append(text)
        high = px(height)
        self.paint.box(x, middle - high / 2, x + width, middle + high / 2, high / 2, fill, over=over, tags=(ident,))
        left = x + px(12)
        if sign:
            self.paint.image(sign_icon(self, sign, px(15), ink), left + px(7), middle, tags=(ident,))
            left += px(22)
        if art:
            small = min(high - px(6), px(26))
            self.paint.image(build_icon(self, art, small, circle=True, limit=124), x + px(4) + small / 2, middle,
                             tags=(ident,))
            left += px(22)
        draw_money(self, left, middle, text, self.chip_font(chip, size), ink, tags=(ident,))
        if tip:
            self.info(x + width - px(16), middle, fill, tags=(ident,))
            self.tips[ident] = tip
        if command:
            self.click(ident, command)
        return x + width

    def info(self, x, middle, over, *, tags=(), tip=None):
        """The small i, with its own tip where it stands alone."""
        colors = self.owner.palette
        if tip:
            ident = f"info{len(self.tips)}"
            tags = (*tags, ident)
            self.tips[ident] = tip
        fill = mix_color(over, colors.text, .12)
        self.paint.disc(x, middle, self.px(18), fill, over=over, tags=tags)
        self.create_text(round(x), round(middle), text="i", fill=mix_color(colors.text, over, .15),
                         font=("Georgia", 9, "bold italic"), tags=tags)

    def chips(self, x0, x1, y, chips, *, align="left", size=11, height=30, gap=8, over=None):
        """Chips in rows between x0 and x1; returns the bottom. One too long for a row gets smaller letters, and only
        then loses its end."""
        px, rows, row, used = self.px, [], [], 0
        for chip in filter(None, chips):
            chip = {**chip, "size": size}
            while (width := self.chip_size(chip, chip["size"])) > x1 - x0 and chip["size"] > 8:
                chip["size"] -= 1
            if width > x1 - x0:
                font = self.chip_font(chip, chip["size"])
                room = x1 - x0 - (width - measure_money(self, font, chip["text"]))
                chip["text"] = fit_money(self, font, chip["text"], room)
                width = self.chip_size(chip, chip["size"])
            if row and used + px(gap) + width > x1 - x0:
                rows.append((row, used))
                row, used = [], 0
            used += (px(gap) if row else 0) + width
            row.append((chip, width))
        if row:
            rows.append((row, used))
        for row, used in rows:
            x = x0 if align == "left" else x0 + (x1 - x0 - used) / 2
            for chip, width in row:
                self.chip(x, y + px(height) / 2, chip["text"], height=height, over=over,
                          **{key: chip[key] for key in CHIP_KEYS if key in chip})
                x += width + px(gap)
            y += px(height) + px(gap)
        return y - px(gap) if rows else y

    def button(self, x0, y, x1, text, command, *, tone="main", size=13, height=50, sign="", tag="", short=""):
        """A large round button; returns the bottom. With a `tag` of its own a press on it never ends on another button
        that took its place meanwhile. `short` stands on it where the text runs over in the smallest writing too (Fabi,
        01.01.2027); the tip then says the whole text, and the same where it fits."""
        px = self.px
        fill, ink = self.tone(tone, self.ground)
        ident, bottom = tag or f"button{len(self.said)}", y + px(height)
        self.said.append(text)
        self.paint.box(x0, y, x1, bottom, px(height) / 2, fill, tags=(ident,))
        room = x1 - x0 - px(28) - (px(26) if sign else 0)
        shown, points = self.wording(text, short, size, room)
        font = self.font(points, "bold")
        shown = fit(self, font, shown, room)
        if short or shown != text:
            self.tips[ident] = "", text
        width = measure_money(self, font, shown)
        middle = (x0 + x1) / 2
        if sign:
            self.paint.image(sign_icon(self, sign, px(18), ink), middle + width / 2 + px(5), (y + bottom) / 2,
                             tags=(ident,))
            middle -= px(13)
        self.create_text(round(middle), round((y + bottom) / 2), text=shown, fill=ink, font=font, tags=(ident,))
        self.click(ident, command)
        return bottom

    def wording(self, text, short, size, room):
        """(what stands on a button, its points): the short text only where the long one runs over in 9 points too."""
        for shown in (text, short) if short else (text,):
            points = size
            while points > 9 and measure_money(self, self.font(points, "bold"), shown) > room:
                points -= 1
            if measure_money(self, self.font(points, "bold"), shown) <= room:
                break
        return shown, points

    def button_pair(self, y, width, *buttons, size=11, height=38):
        """Two quiet buttons side by side, each (text, command, short text). Where one says it short both are written in
        one size: "Entfernen" stood larger than "Neu beginnen" beside it. Returns the bottom."""
        px = self.px
        half = (width - px(8)) / 2
        said = [(text, *self.wording(text, short, size, half - px(28))) for text, _command, short in buttons]
        if any(shown != text for text, shown, _points in said):
            size = min(points for _text, _shown, points in said)
        for x, (text, command, short) in zip((0, half + px(8)), buttons):
            bottom = self.button(x, y, x + half, text, command, tone="plain", size=size, height=height, short=short)
        return bottom

    def badge(self, right, middle, text, over, command, width):
        """A small "T2" that ends at `right`; with a command a button with a caret."""
        px, colors = self.px, self.owner.palette
        ident = f"badge{len(self.said)}"
        self.said.append(text)
        fill, ink = self.tone("plain" if command else "dim", over)
        self.paint.box(right - width, middle - px(14), right, middle + px(14), px(14), fill, over=over, tags=(ident,))
        self.create_text(round(right - width + px(9)), round(middle), text=text, anchor="w", fill=ink,
                         font=self.font(10, "bold"), tags=(ident,))
        if command:
            self.paint.image(sign_icon(self, "down", px(12), colors.muted), right - px(13), middle, tags=(ident,))
            self.click(ident, command)

    def mark(self, x, y, done, over):
        """The tick of a modifier that is there, an open ring for one still missing."""
        px = self.px
        if done:
            self.paint.disc(x, y, px(24), "#294d2b", over=over)
            self.paint.image(sign_icon(self, "check", px(15), GOOD), x, y)
        else:
            self.paint.disc(x, y, px(24), over, mix_color(over, self.owner.palette.text, .3), max(1, px(2)), over=over)

    TEXT_SIGN = 36  # what the picture behind a modifier's text takes, with its gap

    def signed_lines(self, font, text, room):
        """The lines of a text with a picture behind its last one."""
        lines = wrap_lines(self, font, text, room)
        if measure(self, font, lines[-1]) + self.px(self.TEXT_SIGN) > room:
            lines = wrap_lines(self, font, text, room - self.px(self.TEXT_SIGN))
        return lines

    def text_sign(self, x, middle, name, tip, over):
        """The small picture of a currency behind the text that ends at x, with a tip of its own. It lies on a lighter
        disc: an omen is so dark that it would be lost on a card."""
        size = self.px(self.TEXT_SIGN - 8)
        ident, x = f"sign{len(self.tips)}", x + self.px(self.TEXT_SIGN) - size / 2
        self.paint.disc(x, middle, size, mix_color(over, self.owner.palette.text, .16), over=over, tags=(ident,))
        art = money_art(name)
        self.paint.image(build_icon(self, art, size, zoom=1.25) if art else None, x, middle, tags=(ident,))
        self.tips[ident] = tip

    def slot(self, x0, x1, y, text, *, line="", done=None, free=False, command=None, remove=None, tip=None, size=12,
             ink=None, tier="", pick=None, sign=None, most=2):
        """A modifier or a free place as a row; returns the bottom. `line` is its English text for the sign, `tier` its
        "T2" at the right, a button where `pick` changes it, `sign` a currency's picture behind the text and its tip, `most`
        how many lines the text may take."""
        px, colors = self.px, self.owner.palette
        fill = mix_color(self.ground, colors.text, .05)
        ident = f"slot{len(self.said)}"
        self.said.append(text)
        tags = (ident,)
        badge = self.chip_size({"text": tier, "sign": "down" if pick else ""}, 10) - px(8) + px(6) if tier else 0
        room = x1 - x0 - px(50) - (px(38) if done is not None else px(12)) - (px(28) if remove else 0) - badge
        # A single long word ("Bewegungsgeschwindigkeit") gets smaller letters rather than running under the mark.
        weight, full, wordy = "normal" if free else "bold", size, room - px(self.TEXT_SIGN) if sign else room
        while True:
            font = self.font(size, weight)
            wide = max((measure(self, font, word) for word in text.split()), default=0) > wordy
            if size <= 9 or not wide:
                break
            size -= 1
        if wide:  # large writing in a narrow card: the word goes on in the next line
            for size in range(max(9, full - 2), 8, -1):
                font = self.font(size, weight)
                split, clean = split_words(self, font, text, wordy)
                if clean:
                    break
            text, most = split, len(split)
        if sign:
            # A line more rather than less text beside the picture.
            whole, most, room = self.signed_lines(font, text, room), max(3, most), room - px(self.TEXT_SIGN)
        else:
            whole = wrap_lines(self, font, text, room)
        lines = whole[:most]
        if len(whole) > most:
            lines[-1] = fit(self, font, lines[-1] + " …", room)
        step = linespace(self, font)
        bottom = y + max(px(42), step * len(lines) + px(16))
        middle = (y + bottom) / 2
        if free:
            # A place to fill that a click opens has the grey of a field, one that only shows is darker than the card.
            fill = colors.field if command else mix_color(self.ground, colors.shell, .55)
        self.paint.box(x0, y, x1, bottom, px(10), fill, tags=tags)
        over = fill
        icon = (sign_icon(self, "plus" if command else "mod_ring", px(18), colors.muted) if free
                else mod_icon(self, line or text, px(20)))
        self.paint.image(icon, x0 + px(26), middle, tags=tags)
        ink = ink or (colors.muted if free or done is False else colors.text)
        top = middle - step * (len(lines) - 1) / 2
        for index, each in enumerate(lines):
            self.create_text(round(x0 + px(48)), round(top + index * step), text=each, anchor="w", fill=ink, font=font,
                             tags=tags)
        if sign:
            self.text_sign(x0 + px(48) + measure(self, font, lines[-1]), top + (len(lines) - 1) * step, *sign,
                           over)
        right = x1 - px(12)
        if remove:
            cross = f"cross{len(self.said)}"
            self.paint.disc(right - px(10), middle, px(22), over, over=over, tags=(cross,))
            self.paint.image(sign_icon(self, "close", px(14), colors.muted), right - px(10), middle, tags=(cross,))
            self.click(cross, remove)
            right -= px(30)
        if done is not None:
            self.mark(right - px(12), middle, done, over)
            right -= px(30)
        if tier:
            self.badge(right, middle, tier, over, pick, badge - px(6))
        if command:
            self.click(ident, command)
        if tip:
            self.tips[ident] = tip
        return bottom


class KeptPlace:
    """A large window that opens where it stood last time (Market, Lexicon). The class names its place in the settings
    (place_key); kept_choices are what it keeps beside it."""
    place_key = ""
    first_size, least_size = (1500, 900), (1040, 640)

    def kept_choices(self):
        return {}

    def load_place(self):
        saved = (getattr(self.app, "prefs", None) or {}).get(self.place_key)
        self.saved = saved if isinstance(saved, dict) else {}

    def place(self):
        """Where it stood and as large as it was last time, on a screen that is there now; else in the middle."""
        window, px = self.window, self.px
        if is_docked(window):
            window.minsize(*map(px, self.least_size))
            return
        screen = 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()
        width, height = min(screen[2] - 40, px(self.first_size[0])), min(screen[3] - 80, px(self.first_size[1]))
        least_width, least_height = map(px, self.least_size)
        window.minsize(min(width, least_width), min(height, least_height))
        spot = self.saved.get("place")
        if isinstance(spot, list) and len(spot) == 4 and all(type(value) is int for value in spot):
            x, y, wide, high = spot
            area = None
            native = getattr(self.app, "native", None)
            if native is not None and hasattr(native, "work_area"):
                try:
                    area = native.work_area(rect=(x, y, x + max(1, wide), y + max(1, high)))
                except (OSError, TypeError, ValueError):
                    area = None
            left, top, right, bottom = area or screen
            width = max(min(width, least_width), min(wide, right - left))
            height = max(min(height, least_height), min(high, bottom - top))
            x, y = max(left, min(x, right - width)), max(top, min(y, bottom - height))
        else:
            x, y = (screen[2] - width) // 2, max(0, (screen[3] - height - 34) // 2)
        place_window(window, x, y, width, height)
        if self.saved.get("zoomed") is True:
            try:
                window.state("zoomed")
            except tk.TclError:  # X11 knows it as an attribute
                window.attributes("-zoomed", True)

    def remember_place(self):
        """Keeps size, place and choices in the Runbook's settings; a maximised window keeps the size below it."""
        window, save = self.window, getattr(self.app, "save_preferences", None)
        kept = {**self.saved, **self.kept_choices()}
        if window.winfo_viewable() and not is_docked(window):
            zoomed = window.state() == "zoomed"
            if not zoomed and window.tk.call("tk", "windowingsystem") == "x11":
                zoomed = bool(window.attributes("-zoomed"))
            kept["zoomed"] = zoomed
            if not zoomed:
                kept["place"] = [*map(int, window_origin(window)), window.winfo_width(), window.winfo_height()]
        if kept != self.saved and save is not None:
            self.saved = kept
            save(**{self.place_key: kept})


# Where a long German word may part: "Bewegungs-geschwindig-keit", "Fertigkeits-effektdauer"; the most common one on
# an item also at its syllables, for large writing in the smallest window.
_JOINTS = (re.compile(r"(?<=ungs|eits|ions|täts)(?=\w{4})"),
           # The names of bases: "Kettenpanzer-handschuhe", also the client's own "RunengeschmiedeterAbgrund-Kürass".
           re.compile(r"(?<=\w{4})(?=handschuh|schienen|schild|schwert|langschwert|langdolch|zertrümmer)|(?<=[a-zß])(?=[A-ZÄÖÜ])"),
           # Modifiers: "Elementar-widerstände", "Lebens-regeneration".
           re.compile(r"(?<=\w{4})(?=widerst[aä]nd|wiederher|fertigkeit|anforderung|infusion|regeneration)"),
           re.compile(r"(?<=\w{4})(?=[kh]eit)|(?<=Bewe)(?=gungs)|(?<=schwin)(?=digkeit)"))


def split_words(widget, font, text, room):
    """(the text with a hyphen in every word wider than room, whether all of them part at a joint and not just where
    the room ends)."""
    clean = True

    def part(word):
        nonlocal clean
        if measure(widget, font, word) <= room or len(word) < 4:
            return [word]
        ends = [end for end in range(2, len(word) - 1) if measure(widget, font, word[:end] + "-") <= room] or [2]
        end = next((match.start() for joint in _JOINTS for match in reversed([*joint.finditer(word)])
                    if match.start() in ends), 0)
        clean, end = clean and bool(end), end or ends[-1]
        return [word[:end] + "-", *part(word[end:])]
    text = " ".join("".join(each for piece in re.split(r"(?<=-)", word) for each in part(piece)) for word in text.split())
    return text, clean


class Panel(RoundCard):
    """A card that fills its place: a sheet that scrolls where it is too long, and a foot that stays at the bottom.
    ground: the window's own colour for a part of it that lies on no card.
    near: the foot stands right below the content while both fit, and only stays at the bottom when they do not. Such
    a foot is called with the y it starts at and returns its bottom, that y when it has nothing to show; a content
    that sets sheet.center stands in the middle of the card, its foot with it. What it leaves in sheet.below, called with
    a y like the foot, comes below the foot where that stands inside, and ends the content where it stays at the bottom.
    sheet.apart keeps the foot at the bottom even where both fit, so its buttons stay under the pointer."""

    def __init__(self, parent, owner, content, foot=None, ground=None, near=False):
        colors, px = owner.palette, owner.px
        fill = ground or colors.card
        super().__init__(parent, owner.looks, fill=fill, edge=fill, ground=colors.shell, padx=8, pady=14, radius=px(16))
        self.sheets, self.inside = [], False
        if near:
            self.content, self.foot = content, foot
            content, foot = self.whole, lambda sheet, width: 1 if self.inside else self.foot(sheet, width, 0)
        if foot:
            sheet = Sheet(self.body, owner, foot, fill)
            sheet.pack(side="bottom", fill="x", padx=px(10), pady=(px(10), 0))
            self.sheets.append(sheet)
        self.scroll = SlimScroll(self.body, fill, px, thumb=mix_color(fill, colors.text, .25))
        self.scroll.frame.pack(fill="both", expand=True, padx=(px(10), 0))
        self.sheet = Sheet(self.scroll.body, owner, content, fill)
        self.sheet.pack(fill="x")
        self.sheets.insert(0, self.sheet)
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.sheet)
        self.scroll.canvas.bind("<Configure>", self.resized, add="+")

    def whole(self, sheet, width):
        """The content and, where there is room, the foot below it."""
        px, before, sheet.center, sheet.below, sheet.apart = sheet.px, self.inside, False, None, False
        bottom, room, self.inside = self.content(sheet, width), self.body.winfo_height() - sheet.px(10) - 1, False
        drawn, commands, tips, said = set(sheet.find_all()), dict(sheet.commands), dict(sheet.tips), len(sheet.said)
        end = self.foot(sheet, width, top := bottom + px(18))
        if sheet.below and top < end:
            end = sheet.below(end + px(12))
        if top < end <= room and not sheet.apart:
            bottom, self.inside = end, True
        else:
            for item in set(sheet.find_all()) - drawn:
                sheet.delete(item)
            for kept, those in ((sheet.commands, commands), (sheet.tips, tips)):
                kept.clear()
                kept.update(those)
            del sheet.said[said:]
            if sheet.below:
                bottom = sheet.below(bottom + px(12))
        spare = (room if self.inside else sheet.room) - bottom
        if sheet.center and spare > 1:
            sheet.move("all", 0, spare // 2)
            bottom += spare // 2
        if self.inside != before:
            self.sheets[-1].draw()
        return bottom

    def resized(self, event):
        if event.height != self.sheet.room:
            self.sheet.room = event.height
            self.sheet.follow()

    def draw(self):
        for sheet in self.sheets:
            sheet.draw()
        if self.scroll.canvas.canvasy(0) >= self.sheet.winfo_reqheight():
            self.top()  # scrolled below what is left of it, the card would stay empty

    def top(self):
        self.scroll.canvas.yview_moveto(0)


class Tab:
    """One mode of a window: built when it first shows, drawn again whenever what it shows changes."""

    def __init__(self, owner, parent):
        self.owner = owner
        self.frame = tk.Frame(parent, bg=owner.palette.shell)
        self.panels = []
        self.alone = False
        self.build()

    def panel(self, content, foot=None, parent=None, ground=None, near=False):
        panel = Panel(parent or self.frame, self.owner, content, foot, ground, near)
        self.panels.append(panel)
        return panel

    def build(self):  # pragma: no cover - every tab has its own
        raise NotImplementedError

    def refresh(self):
        for panel in self.panels:
            panel.draw()

    def stand_alone(self, card, alone):
        """While the cards beside it have nothing to show, a card takes the whole tab (23.12.2026: "Womit fangen wir
        an?" stood between empty cards)."""
        if alone == self.alone:
            return
        self.alone = alone
        if alone:
            self.places = {child: child.grid_info() for child in self.frame.grid_slaves()}
            columns, rows = self.frame.grid_size()
            for child in self.places:
                child.grid_remove()
            card.grid(row=0, column=0, columnspan=columns, rowspan=rows, padx=self.owner.px(20), pady=self.owner.px(16))
        else:
            for child, place in self.places.items():
                child.grid(**place)

    def sheets(self):
        return [sheet for panel in self.panels for sheet in panel.sheets]

    def said(self, width=420):
        """Every text of the tab, drawn at a width: for tests and checks."""
        found = []
        for sheet in self.sheets():
            sheet.show(width)
            found.extend(sheet.said)
        return found


class HeadBar(tk.Frame):
    """The line on top of a large window, the same in all of them (24.12.2026; the crafting workbench is the measure):
    the brand with the tool's name at the left, at the right end the X where Windows' title bar is gone
    (poe2_overlay_controls.title_close). In a tab of the second monitor the tab names the tool, so the line stands
    there without the brand, and with nothing else in it (`alone`) not at all."""

    def __init__(self, parent, owner, name, *, theme=None, alone=False):
        colors, px = owner.palette, owner.px
        super().__init__(parent, bg=colors.bar, padx=px(20), pady=px(6))
        self.docked = is_docked(owner.window)
        if not (self.docked and alone):
            self.pack(fill="x")
        tk.Frame(self, bg=colors.bar, width=1, height=px(42)).pack(side="left")  # as high with buttons as without
        self.brand = BrandTitle(self, name, px=px, family=owner.family, heading_family=owner.looks.heading_family,
                                text=colors.text, sand=brand_sand(theme or owner.app.theme))
        self.brand.rowconfigure(0, weight=1)  # the writing in the middle of its picture
        if not self.docked:
            self.brand.pack(side="left")
        self.close_mark = title_close(owner.window, self, self.brand, looks=owner.looks, points=10, pady=5)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(12), 0))


class SearchField(ttk.Entry):
    """The one search field of the large windows (24.12.2026: they had five heights and two shapes): the magnifier at
    its left, in grey what one can type as long as it is empty. words: the text, or some from long to short for a
    narrow field. on_clear: a cross at its end empties it while something stands there; key: the hint "Strg+F" there
    while nothing does."""

    def __init__(self, parent, looks, words, *, variable=None, ground=None, on_clear=None, key=""):
        self.looks, self.font = looks, (looks.family, looks.pt(12), "normal")
        self.query = tk.StringVar(parent) if variable is None else variable
        super().__init__(parent, textvariable=self.query, width=1, font=self.font,
                         style=looks.search(ground or ground_of(parent), ends=on_clear is not None))
        colors = looks.palette
        self.hint = tk.Label(self, bg=colors.field, fg=colors.muted, font=self.font, bd=0, padx=0, pady=0,
                             cursor="xterm")
        self.hint.bind("<Button-1>", lambda _event: self.focus_set())
        self.cross = None
        if on_clear is not None:
            self.cross = tk.Label(self, image=sign_icon(self, "close", looks.px(17), colors.muted), bg=colors.field,
                                  bd=0, cursor="hand2")
            self.cross.bind("<ButtonRelease-1>", lambda _event: on_clear())
        self.key, self.key_room = None, 0
        if key:
            small = tkfont.Font(root=self, font=(looks.family, looks.pt(9), "bold"))
            self.key_room = small.measure(key) + looks.px(14)
            self.key = tk.Label(self, text=key, bg=colors.field, fg=colors.muted, font=small, bd=0, padx=0, pady=0,
                                compound="center", cursor="xterm", image=pill_image(
                                    self, self.key_room, small.metrics("linespace") + looks.px(4), colors.shell))
            self.key.bind("<Button-1>", lambda _event: self.focus_set())
            self.key.font = small  # Tk drops a named font nothing holds
        self.set_words(words)
        self.bind("<Configure>", lambda event: self.fit_words(event.width), add="+")
        watch(self, self.query, self.follow)
        self.follow()

    def focus_search(self, _event=None):
        self.focus_set()
        self.selection_range(0, "end")
        return "break"

    def set_words(self, words):
        self.words = (words,) if isinstance(words, str) else tuple(words)
        self.fit_words(self.winfo_width())

    def fit_words(self, width):
        room = width - self.looks.px(44 + 3 + 16) - (self.key_room + self.looks.px(8) if self.key else 0)
        text = self.words[0] if width <= 1 else next(
            (each for each in self.words if measure(self, self.font, each) <= room), None)
        text = fit(self, self.font, self.words[-1], max(1, room)) if text is None else text
        if text != self.hint.cget("text"):
            self.hint.configure(text=text)

    def follow(self, *_):
        px, written = self.looks.px, bool(self.query.get())
        for part, there, place in ((self.hint, not written, {"x": px(44 + 3), "anchor": "w"}),  # beside the caret
                                   (self.cross, written, {"relx": 1, "x": -px(14), "anchor": "e"}),
                                   (self.key, not written, {"relx": 1, "x": -px(14), "anchor": "e"})):
            if part is not None:
                part.place(rely=.5, **place) if there else part.place_forget()


class ModeTrack:
    """The tabs of a large window as pills in a round track: modes [(key, label)], on_pick(key). `ground`: what the track
    stands on, the window's page unless named."""

    def __init__(self, parent, owner, modes, on_pick, *, ground=None):
        colors, looks = owner.palette, owner.looks
        self.frame = RoundCard(parent, looks, fill=colors.rail, ground=ground or colors.shell, padx=4, pady=4,
                               radius=looks.px(14))
        self.pills = {}
        for key, label in modes:
            pill = Pill(self.frame.body, label, lambda key=key: on_pick(key), looks=looks, size=12, ground=colors.rail,
                        tone="page", padx=16, pady=5)
            pill.pack(side="left", padx=(looks.px(3) if self.pills else 0, 0))
            self.pills[key] = pill

    def show(self, mode):
        for key, pill in self.pills.items():
            pill.set_tone("selected" if key == mode else "page")
