"""The two overview pages of the campaign in the HUD: the permanent bonuses and the campaign book (Fabi, 23.12.2026:
"Permanente Boni unter Nachschlagen sieht sehr wild aus").

Permanent bonuses: on top what is collected so far, below a card per act. A row shows the bonus itself with area and
boss; the way there unfolds with a click, together with the area's picture, what to bring and what to choose from.
Campaign book: the acts as round chips and every area as its picture, which also heads the area's page.

Both are drawn with the pieces of the Farm page (poe2_farm_steps.StepCanvas), so the pages of the HUD look alike:
grey surfaces without frames, blue only for what is chosen, sand for the one main button, green for done. What the
pages show comes from poe2_campaign_bonuses, their names and ticks are those of the guide.
"""

from __future__ import annotations

import logging
import tkinter as tk
from collections import OrderedDict

from poe2_atlas_looks import TEXT_LIGHT, linespace, measure
from poe2_campaign_art import area_picture
from poe2_campaign_bonuses import (CAMPAIGN_BONUSES, MORE, POINTS, SAME, SPIRIT, act_label, area_signs, bonus_page,
                                   detail_steps, text)
from poe2_campaign_modern import draw_at
from poe2_earlier_runs import DELETE, EARLIER_RUNS, OPEN_AGAIN, TIPS as RUN_TIPS
from poe2_farm_steps import (BODY, DONE, DONE_TEXT, LACK, LACK_TEXT, LEAD, NUMBER, NUMBER_TEXT, SMALL, STEP_POINTS,
                             TICK, TICK_TEXT, TITLE, Label, StepCanvas, Tile, text as farm_text)
from poe2_hud_cards import _draw_cover, drawn_card, muted, photo_pixels, view_width
from poe2_language import CATALOG, display_label, pair_text
from poe2_overlay_base import area_clues, campaign_layout_id, campaign_rows, zone_key
from poe2_overlay_theme_art import mix_color

BOOK_TITLE = ("Kampagnenbuch", "Kampagnenbuch", "Campaign book")
HERE = ("Du bist hier", "Du bist hier", "You are here")
HERE_SHORT = ("Hier", "Hier", "Here")  # on a narrow tile beside its bonus
# The picture of a kind of bonus: ("art", reference) or ("sign", name, colour).
KIND_LOOKS = {
    POINTS: ("art", "topics/book-of-specialisation.webp"), SPIRIT: ("sign", "spark", "#d5bb79"),
    "life": ("sign", "heart", "#e58a85"), "mana": ("sign", "drop", "#7ea6e6"), "fire": ("sign", "flame", "#f0a062"),
    "cold": ("sign", "mod_snow", "#8ec1ec"), "lightning": ("sign", "bolt", "#efd06a"),
    "charm": ("art", "assets/items/stone-charm.webp"), "ascendancy": ("art", "campaign/icon/ascendancy"),
}
DARK = "#101215"  # what a picture's lower part runs into, below the words on it
SIGN_GROUND = "#30353d"  # the disc of a bonus on an area's picture: light enough for a dark item on a dark cave
COVERS = 160  # pictures kept: the areas of two acts at two widths of the HUD
FIRST_COVERS, NEXT_COVERS = 8, 2  # tiles filled before the page shows, then at a time
TOLD_MS = 1800  # how long a short word stands in the book, as in the HUD (GuideWindow.flash)
# Areas of an act that share one loading screen show another part of it each: (middle x, y, share of its width).
PARTS_OF_ART = ((.5, .5, 1), (.27, .45, .5), (.73, .45, .5), (.5, .62, .5), (.3, .7, .42), (.72, .72, .42),
                (.5, .3, .42), (.2, .3, .36), (.8, .28, .36), (.38, .52, .34), (.62, .55, .34), (.2, .62, .3),
                (.82, .6, .3), (.42, .78, .3), (.6, .2, .3))


def current_act(state, index):
    """The act the player is in, None outside the campaign."""
    live_zone = zone_key(state.get("progress", {}).get("currentAct"))
    return next((act for act, areas in index.items() if live_zone in areas), None)


def section_of(state, name):
    return campaign_layout_id(CATALOG, name, area_clues(state, name)) or ""


def cover(master, ident, width, height, radius, focus=(.5, .5, 1), fade=0, ground=DARK):
    """The picture of an area (the ID of its section) cut to width × height, None without one. Kept per Tk root: more
    of them than a page of single pictures keeps (poe2_hud_cards.KEPT)."""
    path = area_picture(ident)
    if path is None:
        return None
    root = master._root()
    key = path.name, round(width), round(height), round(radius), focus, round(fade), ground
    kept = root.__dict__.setdefault("_campaign_covers", OrderedDict())
    if key not in kept:
        photo = photo_pixels(root, ("png", str(path)), lambda: tk.PhotoImage(master=root, file=str(path)))
        if photo is None:
            return None
        try:
            kept[key] = _draw_cover(root, photo, *key[1:4], focus, (ground, fade) if fade else None, None)
        except (tk.TclError, ValueError) as error:
            logging.warning("Gebietsbild %s konnte nicht gezeichnet werden: %s", path.name, error)
            return None
        if len(kept) > COVERS:
            kept.popitem(last=False)
    kept.move_to_end(key)
    return kept[key]


class BookCanvas(StepCanvas):
    """A page of the campaign, drawn in one piece at the width of the HUD."""

    def __init__(self, view, parent, on):
        super().__init__(parent, ground=parent.cget("bg"), card=drawn_card(view), text=view.theme.text,
                         muted=muted(view), px=view.layout.px,
                         font=lambda size, weight="normal": view.ui_font(size + STEP_POINTS, weight), on=on,
                         chosen=view.theme.pick_color)
        self.view, self.language = view, view.display_language
        self.detail_at_point = self.tip_at
        view.app.term_tips.register(self)

    def show(self):
        draw_at(self, max(2, self.winfo_width() if self.winfo_width() > 1 else view_width(self.view)))

    def render(self, width):
        self.read_zoom()
        self.tips.clear()
        self.surfaces.clear()
        height = self.page(width)
        self.tag_lower("ground")
        return height

    def page(self, width):  # pragma: no cover - every page has its own
        return 0

    def card_box(self, width, top, bottom):
        self.surface(0, top, width, bottom, tags=("ground",))
        return bottom

    def tall(self, *lines):
        """The height of lines of text: (font, number of lines)."""
        return sum(linespace(self, font) * count for font, count in lines)

    def kind_picture(self, kind, x, y, size, *, art="", dim=False, tags=()):
        look = KIND_LOOKS.get(kind) or (("art", art) if art else ("sign", "spark", "#d9dbe0"))
        if look[0] == "art":
            self.picture(look[1], x, y, size, tags=tags, shade=.45 if dim else 1.0,
                         circle=look[1].startswith("campaign/"))
        else:
            color = mix_color(look[2], self.raw, .55) if dim else look[2]
            self.sign(look[1], x, y, size * .84, color, tags)

    def tick(self, x, y, size, done, over, tag="", act=None, tile=None):
        """The round tick: green once done, else a quiet disc to click."""
        tags = (tag,) if tag else ()
        self.paint.disc(x, y, size, TICK if done else self.lift(over, .1), over=over, tags=tags)
        ink = TICK_TEXT if done else mix_color(self.lift(over, .1), "#ffffff", .22)
        self.sign("farm_check", x, y, size * .62, ink, tags)
        if act:
            self.act(tag, *act)
        if tile:
            self.tile((x - size / 2, y - size / 2, x + size / 2, y + size / 2), tag or "tick", tile)


# The permanent bonuses -----------------------------------------------------------------------------------------------
class BonusPage(BookCanvas):
    def __init__(self, view, parent, state, index):
        super().__init__(view, parent, {"act": self.fold, "row": self.unfold, "tick": self.toggle, "area": self.go})
        self.state, self.index = state, index
        self.current = current_act(state, index)
        self.tickable = bool(view.app.checklist_enabled) and not view.welcome_sample
        self.spots = {}  # a row's ID -> its top
        self.read()

    # What it shows ---------------------------------------------------------------------------------------------------
    @property
    def chosen_fold(self):
        """(act, row) the player unfolded, as long as the character stays in the act: (None, "") at first."""
        kept = getattr(self.view, "bonus_fold", None)
        return kept[1:] if kept and kept[0] == self.current else (None, "")

    def read(self):
        act, self.row = self.chosen_fold
        self.data = bonus_page(self.state, self.index, self.language, self.view.app.checklist["checked"], self.current,
                               act=act)

    def refresh(self, state, index):
        """Another tick, here or in the game's log: the same page with its new state."""
        self.state, self.index = state, index
        self.read()
        self.show()

    def _choose(self, act, row):
        self.view.bonus_fold = self.current, act, row
        self.read()

    def fold(self, act):
        shown = next(entry for entry in self.data["acts"] if entry["act"] == act)
        self._choose("" if shown["open"] else act, "")
        self.show()

    def unfold(self, ident):
        """The way to a bonus; the row clicked stays under the pointer when one above it folds."""
        row = next(row for row in self.data["rows"] if row["id"] == ident)
        before = self.spots.get(ident, 0)
        self._choose(row["act"], "" if self.row == ident else ident)
        self.show()
        moved, scroll = self.spots.get(ident, 0) - before, self.view.route_canvas
        if moved:
            top = scroll.canvasy(0) + moved

            def follow():
                if scroll.winfo_exists() and (box := scroll.bbox("all")):
                    scroll.yview_moveto(max(0, top) / max(1, box[3] - box[1]))
            scroll.after_idle(follow)

    def toggle(self, ident, done):
        """Ticks a bonus or a part of it in the run's checklist, with the IDs the area pages use: also the other
        area's row for the same thing, so that both pages say the same."""
        app = self.view.app
        ticks = [check for check in (ident, *SAME.get(ident, ()))
                 if check == ident or bool(app.checklist["checked"].get(check)) != done]
        if all([app.check_item(check, done) for check in ticks]):
            self.view.update(app.state)

    def go(self, act, area):
        self.view._show_lookup_area((act, area))

    # Drawing ---------------------------------------------------------------------------------------------------------
    def page(self, width):
        self.spots.clear()
        gap, y = self.px(6), self._sum(width, 0)
        for entry in self.data["acts"]:
            y = self._act(width, y + gap, entry)
        return y

    def _sum(self, width, y):
        """What the run has so far: points and Spirit large, below them life, mana, resistances and the charm slot,
        then the bonuses no number adds up."""
        px, data = self.px, self.data
        x0, x1, gap, at = px(10), width - px(10), px(5), y + px(10)
        count = Label(text("of", self.language, done=data["done"], total=data["total"]))
        chip = self.label_width(count)
        title = display_label(CAMPAIGN_BONUSES, self.language)
        font, lines = self.fitted(title, x1 - x0 - chip - self.rem(20) - px(18), (LEAD, 18.4, TITLE, SMALL))
        tall = max(self.rem(24), len(lines) * linespace(self, font))
        self.write(x0, at + (tall - len(lines) * linespace(self, font)) / 2, lines, font, TEXT_LIGHT, tags=("title",))
        colors = {"fill": DONE, "ink": DONE_TEXT} if data["done"] == data["total"] else {}
        self.label(x1 - self.rem(20) - px(7) - chip, at + tall / 2, count, self.card, **colors)
        self.info(x1 - self.rem(20), at + tall / 2, self.card,
                  Tile(title, rows=(("text", text("intro", self.language)),)), "bonus-intro")
        at += tall + px(8)
        big = [entry for entry in data["sums"] if entry["kind"] in (POINTS, SPIRIT)]
        more = [entry for entry in data["sums"] if entry["kind"] == MORE]
        small = [entry for entry in data["sums"] if entry not in big and entry not in more]
        if big:
            at = self._sum_big(x0, x1, at, self.rem(54), big) + gap
        least = self.face(12, "bold")
        wanted = max((measure(self, least, entry["value"]) for entry in small), default=0) + px(21) + px(6) + 2 * px(5)
        columns = 3 if 3 * wanted + 2 * gap <= x1 - x0 else 2
        cell = (x1 - x0 - gap * (columns - 1)) / columns
        for number, entry in enumerate(small):
            row, column = divmod(number, columns)
            self._sum_small(x0 + column * (cell + gap), at + row * (self.rem(32) + gap), cell, self.rem(32), entry)
        at += -(-len(small) // columns) * (self.rem(32) + gap)
        for entry in more:
            at = self._sum_more(x0, x1, at, entry) + gap
        return self.card_box(width, y, at - gap + px(10))

    def _sum_field(self, x, y, wide, tall, entry):
        self.paint.box(x, y, x + wide, y + tall, self.px(12), self.field, over=self.card)
        rows = tuple(row for key, names in (("done", entry["have"]), ("todo", entry["lack"])) if names
                     for row in (("text", text(key, self.language)), ("chips", tuple(Label(name) for name in names))))
        self.tile((x, y, x + wide, y + tall), f"sum:{entry['kind']}", Tile(entry["name"], rows=rows))
        return TEXT_LIGHT if entry["got"] else self.muted

    def _sum_big(self, x0, x1, y, tall, entries):
        """Points and Spirit beside each other, as wide as their words need, in the same letters; below each other in
        a narrow HUD. Returns the bottom."""
        px, gap, icon = self.px, self.px(5), self.px(32)
        aside = px(8) + icon + px(7) + px(6)
        for number, name in ((LEAD, SMALL), (18, SMALL), (18, 14), (TITLE, 13)):
            bold, small = self.face(number, "bold"), self.face(name)
            wants = [aside + max(measure(self, bold, entry["value"]), measure(self, small, entry["name"]))
                     for entry in entries]
            rest = x1 - x0 - gap * (len(entries) - 1) - sum(wants)
            if rest >= 0:
                break
        else:
            if len(entries) > 1:
                for entry in entries:
                    y = self._sum_big(x0, x1, y, tall, [entry]) + gap
                return y - gap
        x, top = x0, y + (tall - self.tall((bold, 1), (small, 1))) / 2
        for entry, wanted in zip(entries, wants):
            wide = wanted + rest / len(entries)
            ink = self._sum_field(x, y, wide, tall, entry)
            self.kind_picture(entry["kind"], x + px(8) + icon / 2, y + tall / 2, icon, dim=not entry["got"])
            left = x + px(8) + icon + px(7)
            self.create_text(left, top, text=entry["value"], anchor="nw", fill=ink, font=bold)
            self.create_text(left, top + linespace(self, bold), text=entry["name"], anchor="nw", font=small,
                             fill=self.side if entry["got"] else self.muted)
            x += wide + gap
        return y + tall

    def _sum_small(self, x, y, wide, tall, entry):
        px, ink = self.px, self._sum_field(x, y, wide, tall, entry)
        icon = px(21)
        room = wide - icon - px(6) - 2 * px(5)
        font, _lines = self.fitted(entry["value"], room, (TITLE, SMALL, 14, 13, 12))
        used = icon + px(6) + measure(self, font, entry["value"])
        left = x + (wide - used) / 2
        self.kind_picture(entry["kind"], left + icon / 2, y + tall / 2, icon, dim=not entry["got"])
        self.create_text(left + icon + px(6), y + tall / 2, text=entry["value"], anchor="w", fill=ink, font=font)

    def _sum_more(self, x0, x1, y, entry):
        """The bonuses no number adds up, each as its picture: bright once collected, its name at the pointer."""
        px, bold = self.px, self.face(TITLE, "bold")
        icon, step, start = px(23), px(29), x0 + px(10) + measure(self, bold, entry["value"]) + px(7)
        room = x1 - px(5) - step * len(entry["rows"]) - px(6) - start
        name = next((font for size in (SMALL, 14, 13, 12)
                     if measure(self, font := self.face(size), entry["name"]) <= room), None)
        # In a narrow HUD the name stands above the pictures.
        head = 0 if name else self.rem(24)
        name = name or self.face(SMALL)
        tall = self.rem(36) + head
        ink, middle = self._sum_field(x0, y, x1 - x0, tall, entry), y + (head or tall) / 2 + (px(3) if head else 0)
        self.create_text(x0 + px(10), middle, text=entry["value"], anchor="w", fill=ink, font=bold)
        self.create_text(start, middle, text=entry["name"], anchor="w", font=name,
                         fill=self.side if entry["got"] else self.muted)
        left = x0 + px(6) if head else x1 - px(5) - step * len(entry["rows"])
        middle = y + head + (tall - head) / 2
        for number, row in enumerate(entry["rows"]):
            x, done = left + step * number + step / 2, row["status"] == "done"
            self.kind_picture(row["kind"], x, middle, icon, art=row["art"], dim=not done)
            self.tile((x - step / 2, middle - step / 2, x + step / 2, middle + step / 2), f"more:{row['id']}",
                      Tile(row["title"], row["place"],
                           rows=(("chips", (Label(text("done" if done else "todo", self.language)),)),)))
        return y + tall

    def _act(self, width, y, entry):
        """An act: its name with how many are collected, folded with the pictures of its bonuses, open with a row for
        each."""
        px, tag = self.px, f"act:{entry['act'].removeprefix('Act ')}"
        x0, x1, head = px(10), width - px(10), self.rem(44)
        middle, font = y + head / 2, self.face(LEAD, "bold")
        whole = entry["done"] == len(entry["rows"])
        self.create_text(x0 + px(2), middle, text=entry["label"], anchor="w", fill=TEXT_LIGHT, font=font, tags=(tag,))
        x = x0 + px(2) + measure(self, font, entry["label"]) + px(9)
        count = Label(text("of", self.language, done=entry["done"], total=len(entry["rows"])))
        lack = entry["missed"]
        missed = Label(text("missed" if lack == 1 else "missed_many", self.language, count=lack)) if lack else None
        colors = {"fill": DONE, "ink": DONE_TEXT} if whole else {}
        x = self.label(x, middle, count, self.card, tags=(tag,), **colors) + px(5)
        sign = self.rem(15)
        self.sign("farm_up" if entry["open"] else "farm_down", x1 - sign / 2 - px(2), middle, sign, self.side, (tag,))
        room = x1 - sign - px(10) - x
        if missed and self.label_width(missed) <= room:
            x = self.label(x, middle, missed, self.card, fill=LACK, ink=LACK_TEXT, tags=(tag,)) + px(5)
            room = x1 - sign - px(10) - x
        icon, step = px(19), px(23)
        if not entry["open"] and step * len(entry["rows"]) <= room:
            left = x1 - sign - px(12) - step * len(entry["rows"])
            for number, row in enumerate(entry["rows"]):
                self.kind_picture(row["kind"], left + step * number + step / 2, middle, icon, art=row["art"],
                                  dim=row["status"] == "done", tags=(tag,))
        bottom = y + head
        if entry["open"]:
            for number, row in enumerate(entry["rows"]):
                bottom = self._row(px(6), width - px(6), bottom + (px(5) if number else 0), row)
            bottom += px(6)
        self.act(tag, "act", entry["act"])
        # The whole head takes the click, also between its words.
        self.paint.box(0, y, width, y + head, px(14), self.card, tags=(tag, "head"))
        self.tag_lower("head")
        return self.card_box(width, y, bottom)

    def _row(self, x0, x1, y, row):
        """A bonus: its picture, what it gives, below that small where. The tick at the right; a click anywhere else
        unfolds the way."""
        px, tag, done = self.px, f"bonus:{row['id']}", row["status"] == "done"
        shown = self.row == row["id"]
        self.spots[row["id"]] = y
        disc, mark = px(38), self.rem(27)
        left, right = x0 + px(7) + disc + px(9), x1 - px(8) - mark - px(6)
        small = self.face(SMALL)
        title, lines = self.fitted(row["title"], right - left, (TITLE, 16, SMALL))
        place = " · ".join(part for part in (row["place"], row["source"]) if part)
        if measure(self, small, place) > right - left and row["source"]:
            below = [*self.wrap(small, row["place"], right - left), *self.wrap(small, row["source"], right - left)]
        else:
            below = self.wrap(small, place, right - left)
        tall = max(self.rem(54), self.tall((title, len(lines)), (small, len(below))) + 2 * px(7))
        middle = y + tall / 2
        fill = self.chosen if shown else self.field
        bottom = self._way(x0, x1, y + tall, row) if shown else y + tall
        if shown:
            self.paint.box(x0, y, x1, bottom, px(12), self.field, over=self.card, tags=("open",))
            self.tag_lower("open")
        self.paint.box(x0, y, x1, y + tall, px(12), fill, over=self.field if shown else self.card, tags=(tag,))
        self.paint.disc(x0 + px(7) + disc / 2, middle, disc, mix_color(fill, "#000000", .3), over=fill, tags=(tag,))
        self.kind_picture(row["kind"], x0 + px(7) + disc / 2, middle, px(29) if row["kind"] in KIND_LOOKS else disc,
                          art=row["art"], dim=done and not shown, tags=(tag,))
        at = middle - self.tall((title, len(lines)), (small, len(below))) / 2
        at = self.write(left, at, lines, title, self.muted if done and not shown else TEXT_LIGHT, tags=(tag,))
        self.write(left, at, below, small, self.muted if done and not shown else self.side, tags=(tag,))
        self.act(tag, "row", row["id"])
        self._tick(x1 - px(8) - mark / 2, middle, mark, row["id"], done, fill)
        return bottom

    def _tick(self, x, y, size, ident, done, over, *, own=True):
        """own: the tick is that of the row itself, else it only follows the bonus the part belongs to."""
        self.tick(x, y, size, done, over, f"tick:{ident}", ("tick", ident, not done) if self.tickable and own else None,
                  Tile(text("done" if done else "todo", self.language)))

    def _way(self, x0, x1, y, row):
        """Below a chosen row: the area's picture, what to bring, the way in steps, what to choose from, the tick and
        the way to the area's page."""
        px, field = self.px, self.field
        x0, x1, y = x0 + px(8), x1 - px(8), y + px(8)
        y = self._scene(x0, x1, y, row) + px(9)
        small, bold = self.face(SMALL), self.face(BODY, "bold")
        steps, whole = self._steps(row)
        if row["parts"]:
            y = self._caption(x0, y, text("bring", self.language))
            for part in row["parts"]:
                y = self._part(x0, x1, y, part, whole, row["status"] == "done") + px(5)
            y += px(4)
        number, size = self.face(13, "bold"), self.rem(20)
        later = Label(text("hand_in", self.language)) if row["hand_in"] and not whole else None
        if len(steps) == 1:  # no number for a single step
            left = x0 + px(2) + measure(self, small, steps[0]) + px(9)
            if later and left + self._hint_width(later) <= x1:
                self._hint(left, y + linespace(self, small) / 2, later, row["hand_in"], f"hand:{row['id']}")
                later = None
            y = self.write(x0 + px(2), y, self.wrap(small, steps[0], x1 - x0 - px(4)), small, TEXT_LIGHT) + px(5)
            steps = ()
        for position, step in enumerate(steps, 1):
            lines = self.wrap(small, step, x1 - x0 - size - px(9))
            middle = y + max(size, linespace(self, small)) / 2
            self.paint.disc(x0 + size / 2, middle, size, NUMBER, over=field)
            self.create_text(round(x0 + size / 2), round(middle), text=str(position), fill=NUMBER_TEXT, font=number)
            y = max(self.write(x0 + size + px(9), middle - linespace(self, small) / 2, lines, small, TEXT_LIGHT),
                    y + size) + px(5)
        if later:
            self._hint(x0, y + self.rem(22) / 2, later, row["hand_in"], f"hand:{row['id']}")
            y += self.rem(22) + px(5)
        if row["choices"] and not whole:  # the detailed sentences name them already
            y += px(4)
            if row["change"]:
                chip, words = Label(text("change", self.language)), text("choose", self.language)
                left = x0 + px(2) + measure(self, self.face(SMALL, "bold"), words) + px(9)
                if beside := left + self._hint_width(chip) <= x1:
                    middle = y + linespace(self, self.face(SMALL, "bold")) / 2
                    self._hint(left, middle, chip, row["change"], f"change:{row['id']}")
            y = self._caption(x0, y, text("choose", self.language)) + (px(2) if row["change"] else 0)
            if row["change"] and not beside:
                self._hint(x0, y + self.rem(22) / 2, chip, row["change"], f"change:{row['id']}")
                y += self.rem(22) + px(5)
            for who, words in row["choices"]:
                name = measure(self, bold, who) + px(8) if who else 0
                lines = self.wrap(small, words, x1 - x0 - 2 * px(10) - name)
                tall = len(lines) * linespace(self, small) + 2 * px(5)
                self.paint.box(x0, y, x1, y + tall, px(10), self.field2, over=field)
                if who:
                    self.create_text(x0 + px(10), y + px(5), text=who, anchor="nw", fill=TEXT_LIGHT, font=bold)
                self.write(x0 + px(10) + name, y + px(5), lines, small, TEXT_LIGHT)
                y += tall + px(5)
        done, buttons = row["status"] == "done", []
        if self.tickable:
            buttons.append({"label": farm_text("ticked" if done else "tick", self.language), "tag": f"main:{row['id']}",
                            "act": ("tick", row["id"], not done), "kind": "done" if done else "main",
                            **({"lead": "farm_check"} if done else {})})
        buttons.append({"label": text("open", self.language), "tag": f"area:{row['id']}",
                        "act": ("area", row["act"], row["area"]), "trail": "farm_right"})
        return self.buttons(x0, x1, y + px(5), buttons, field) + px(9)

    def _steps(self, row):
        """The way in the words of the player's detail level, as on the area's page, and whether these are the
        detailed ones."""
        view = self.view
        mode = ("veteran" if view.default_focus_compact else "basis") if view.focus_mode else view.guide_mode
        return (detail_steps(row["detail"]), True) if mode == "basis" else (row["steps"], False)

    def _hint_width(self, chip):
        return self.label_width(chip) + self.px(5) + self.rem(20)

    def _hint(self, x, middle, chip, sentence, key):
        """A few words in a chip, the guide's whole sentence behind the i beside it."""
        x = self.label(x, middle, chip, self.field) + self.px(5)
        self.info(x, middle, self.field, Tile(chip.text, rows=(("text", sentence),)), key)

    def _caption(self, x, y, words):
        font = self.face(SMALL, "bold")
        self.create_text(x + self.px(2), y, text=words, anchor="nw", fill=self.side, font=font)
        return y + linespace(self, font) + self.px(4)

    def _scene(self, x0, x1, y, row):
        """The area's picture with who gives the bonus on it; a click opens the area's page."""
        px, tag, tall = self.px, f"scene:{row['id']}", self.px(104)
        picture = cover(self, section_of(self.state, row["name"]), x1 - x0, tall, px(10), fade=px(70))
        if picture is None:
            return y - px(9)
        self.paint.image(picture, x0, y, "nw", (tag,))
        left, disc = x0 + px(9), px(46)
        if row["art"]:
            self.paint.disc(left + disc / 2, y + tall - px(8) - disc / 2, disc, DARK, over=DARK, tags=(tag,))
            self.picture(row["art"], left + disc / 2, y + tall - px(8) - disc / 2, disc - 2 * px(2), circle=True,
                         tags=(tag,))
            left += disc + px(9)
        small, room = self.face(SMALL), x1 - px(8) - left
        font, lines = self.fitted(row["source"] or row["place"], room, (TITLE, SMALL))
        below = self.wrap(small, row["place"], room) if row["source"] else []
        at = y + tall - px(9) - self.tall((font, len(lines)), (small, len(below)))
        at = self.write(left, at, lines, font, TEXT_LIGHT, tags=(tag,))
        self.write(left, at, below, small, "#d5d7da", tags=(tag,))
        self.act(tag, "area", row["act"], row["area"])
        return y + tall

    def _part(self, x0, x1, y, part, whole, collected):
        """Something to bring for the bonus, found in another area, with its own tick; with the bonus collected it is
        done with it. whole: in the guide's detailed words."""
        px, tag, done = self.px, f"part:{part['id']}", part["status"] == "done"
        disc, mark, small, bold = px(34), self.rem(26), self.face(SMALL), self.face(BODY, "bold")
        left, right = x0 + px(6) + disc + px(9), x1 - px(8) - mark - px(8)
        name = self.wrap(bold, part["title"], right - left)
        where = [" · ".join((part["place"], *part["steps"][:1]))]
        if whole or measure(self, small, where[0]) > right - left:
            where = [part["place"], part["detail"] if whole else part["steps"][0]]
        place = [line for words in where for line in self.wrap(small, words, right - left)]
        tall = max(self.rem(46), self.tall((bold, len(name)), (small, len(place))) + 2 * px(5))
        self.paint.box(x0, y, x1, y + tall, px(10), self.field2, over=self.field, tags=(tag,))
        self.paint.disc(x0 + px(6) + disc / 2, y + tall / 2, disc, DARK, over=self.field2, tags=(tag,))
        self.picture(part["art"], x0 + px(6) + disc / 2, y + tall / 2, disc - 2 * px(2), circle=True, tags=(tag,),
                     shade=.5 if done else 1.0)
        at = y + (tall - self.tall((bold, len(name)), (small, len(place)))) / 2
        at = self.write(left, at, name, bold, self.muted if done else TEXT_LIGHT, tags=(tag,))
        self.write(left, at, place, small, self.muted if done else self.side, tags=(tag,))
        self.act(tag, "area", part["act"], part["area"])
        self._tick(x1 - px(8) - mark / 2, y + tall / 2, mark, part["id"], done, self.field2, own=not collected)
        return y + tall


# The campaign book ---------------------------------------------------------------------------------------------------
class AreaBook(BookCanvas):
    """The acts as chips and the areas of the chosen one as pictures, two or more beside each other."""

    def __init__(self, view, parent, state, index, act):
        super().__init__(view, parent, {"act": self.choose, "area": self.go, "runs": self.fold_runs,
                                        "pick": view.app.choose_earlier_run, "open_run": self.open_run,
                                        "delete_run": self.delete_run})
        self.state, self.index, self.act_shown = state, index, act
        self.runs = self.read_runs()
        self.filled = set()  # (area, width) of the pictures shown: they come back at once when the page is drawn anew
        self.here = zone_key(state.get("progress", {}).get("currentAct"))
        self.read()
        self.waiting, self.timer, self.told = [], None, None
        self.bind("<Destroy>", self._stop, add="+")
        self.bind("<Destroy>", self._told, add="+")

    def read(self):
        page = bonus_page(self.state, self.index, self.language, self.view.app.checklist["checked"], None, act="")
        bonuses, areas = area_signs(page["rows"]), self.index[self.act_shown]
        self.tiles, used = [], {}
        for area, name in campaign_rows(areas, self.language):
            ident = section_of(self.state, areas[area])
            path = area_picture(ident)
            number = used[path] = used.get(path, -1) + 1
            self.tiles.append({"area": area, "name": name, "ident": ident,
                               "bonuses": bonuses.get((self.act_shown, area), ()),
                               "focus": PARTS_OF_ART[number % len(PARTS_OF_ART)]})

    def refresh(self, state, index):
        """Another tick or another run: the same page at the same place with its new state."""
        self.state, self.index = state, index
        self.read()
        self.show_runs()

    def choose(self, act):
        self.view.lookup_choice = act, ""
        self.view.route_canvas.yview_moveto(0)
        self.view.refresh_guide()

    def go(self, area):
        self.view._show_lookup_area((self.act_shown, area))

    # The earlier runs ------------------------------------------------------------------------------------------------
    def read_runs(self):
        return [] if self.view.welcome_sample else self.view.app.earlier_runs()

    def show_runs(self):
        """Another choice or another list, here or in the options: the same page with it."""
        self.runs = self.read_runs()
        self.show()

    def fold_runs(self):
        self.view.book_runs_open = not self.view.book_runs_open
        self.show_runs()

    def run_shown(self, ident):
        return next((run for run in self.runs if run.id == ident), None)

    def open_run(self, ident):
        self.view.app.open_earlier_run(self.run_shown(ident), parent=self.view.window)

    def delete_run(self, ident):
        self.view.app.delete_earlier_run(self.run_shown(ident), parent=self.view.window)

    def tell(self, message):
        """A short word over the page's name, in a scrolled page at the bottom of what shows, between the names and the
        buttons of the runs. The HUD's own line (GuideWindow.flash) would push the book down and let it jump back."""
        px, x, line = self.px, self.px(10), linespace(self, self.face(LEAD, "bold"))
        self._told()
        font, lines = self.fitted(message, self.drawn_width - 2 * x - 2 * px(12), (SMALL, 11, 10))
        high = self.tall((font, len(lines)))
        tall, wide = max(self.rem(26), high + 2 * px(4)), max(measure(self, font, words) for words in lines) + 2 * px(12)
        y, fill, view = x + (line - tall) / 2, self.field2, self.view.route_canvas
        if (top := view.winfo_rooty() - self.winfo_rooty()) <= y:
            self.itemconfigure("title", state="hidden")
        else:
            x, y, fill = (self.drawn_width - wide) / 2, top + view.winfo_height() - tall - px(8), self.field3
        self.paint.box(x, y, x + wide, y + tall, tall // 2, fill, over=self.card, tags=("told",))
        self.write(x + px(12), y + (tall - high) / 2, lines, font, TEXT_LIGHT, tags=("told",))
        self.told = self.after(TOLD_MS, self._told)

    def _told(self, event=None):
        if self.told is not None:
            self.after_cancel(self.told)
            self.told = None
        if event is None:
            self.delete("told")
            self.itemconfigure("title", state="normal")

    def _runs_button(self, x0, x1, y, title):
        """At the right of the page's name, in a narrow HUD below it. Returns where the acts start: in the same place as
        without the button, as long as it leaves them the room."""
        px, words = self.px, pair_text(*EARLIER_RUNS, self.language)
        spec = {"label": words, "tag": "runs", "act": ("runs",), "size": SMALL, "height": 26,
                "trail": "farm_up" if self.view.book_runs_open else "farm_down",
                "tile": Tile(words, rows=(("text", pair_text(*RUN_TIPS["runs"], self.language)),))}
        wide, tall, line = self.button_width(spec, 12), self.rem(26), linespace(self, title)
        name = measure(self, title, display_label(BOOK_TITLE, self.language))
        if name + px(12) + wide <= x1 - x0:
            self.button(x1 - wide, x1, y + (line - tall) / 2, spec, self.card)
            return y + max(line + px(8), (line + tall) / 2 + px(5))
        return self.button(x0, min(x1, x0 + wide), y + line + px(6), spec, self.card) + px(8)

    def _runs_list(self, x0, x1, y):
        """A row for each earlier run, the chosen one with what can be done to it."""
        px, chosen = self.px, self.view.app.chosen_run(self.runs)
        for run in self.runs:
            y = self._run(x0, x1, y, run, run == chosen) + px(5)
        return y - px(5)

    def _run(self, x0, x1, y, run, chosen):
        px, tag, high = self.px, f"run:{run.id}", self.rem(42)
        fill, font = self.chosen if chosen else self.field, self.face(BODY, "bold" if chosen else "normal")
        left, right = x0 + px(14), x1 - px(8)
        specs = [] if not chosen else [
            {"label": pair_text(*label, self.language), "tag": f"{name}:{run.id}", "act": (name, run.id), "size": SMALL,
             "height": 28, "kind": kind,
             "tile": Tile(pair_text(*label, self.language),
                          rows=(("text", pair_text(*RUN_TIPS[tip], self.language)),))}
            for label, name, tip, kind in ((OPEN_AGAIN, "open_run", "open", "main"),
                                           (DELETE, "delete_run", "delete", "plain"))]
        widths = [self.button_width(spec, 13) for spec in specs]
        taken = sum(widths) + px(6) * len(widths)
        beside = measure(self, font, run.name) + taken <= right - left
        lines = [run.name] if beside else self.wrap(font, run.name, x1 - px(14) - left)
        head = max(high, self.tall((font, len(lines))) + 2 * px(8))
        bottom = y + head
        if specs and not beside:
            bottom = self.buttons(x0 + px(8), right, y + head - px(3), specs, fill) + px(8)
        self.paint.box(x0, y, x1, bottom, px(12), fill, over=self.card, tags=(tag, "run"))
        self.tag_lower("run")
        self.write(left, y + (head - self.tall((font, len(lines)))) / 2, lines, font,
                   TEXT_LIGHT if chosen else self.side, tags=(tag,))
        if not chosen:
            self.act(tag, "pick", run.id)
        self.tips.insert(0, (x0, y, x1, bottom, tag, run.name, run.when, None, Tile(run.name, rows=(("text", run.when),))))
        if beside:
            x = right - taken + px(6)
            for spec, width in zip(specs, widths):
                self.button(x, x + width, y + (head - self.rem(28)) / 2, spec, fill)
                x += width + px(6)
        return bottom

    def page(self, width):
        px, gap = self.px, self.px(6)
        y = self._acts(width, 0) + gap
        columns = max(2, round(width / px(190)))
        cell, font = (width - gap * (columns - 1)) / columns, self.face(BODY, "bold")
        self.waiting = []
        for start in range(0, len(self.tiles), columns):
            row = [(tile, self.wrap(font, tile["name"], round(cell) - 2 * px(9)))
                   for tile in self.tiles[start:start + columns]]
            tall = max(px(78), self.rem(66), max(len(lines) for _tile, lines in row) * linespace(self, font) + px(34))
            for column, (tile, lines) in enumerate(row):
                self._tile(round(column * (cell + gap)), y, round(cell), tall, tile, lines, font,
                           at_once=start + column < FIRST_COVERS or (tile["area"], round(cell)) in self.filled)
            y += tall + gap
        self._later()
        return y - gap

    def _acts(self, width, y):
        px, gap = self.px, self.px(5)
        x0, x1, at = px(10), width - px(10), y + px(10)
        title = self.face(LEAD, "bold")
        self.create_text(x0, at, text=display_label(BOOK_TITLE, self.language), anchor="nw", fill=TEXT_LIGHT,
                         font=title, tags=("title",))
        at = self._runs_button(x0, x1, at, title) if self.runs else at + linespace(self, title) + px(8)
        acts = tuple(self.index)
        labels = [act_label(act, self.language) for act in acts]
        for columns, size in ((len(acts), BODY), (len(acts), 14), (3, BODY)):
            font, cell = self.face(size, "bold"), (x1 - x0 - gap * (columns - 1)) / columns
            if max(measure(self, font, label) for label in labels) + 2 * px(4) <= cell:
                break
        tall = self.rem(33)
        for number, (act, label) in enumerate(zip(acts, labels)):
            row, column = divmod(number, columns)
            left, top, tag = x0 + column * (cell + gap), at + row * (tall + gap), f"act:{act.removeprefix('Act ')}"
            chosen = act == self.act_shown
            self.paint.box(left, top, left + cell, top + tall, tall // 2, self.chosen if chosen else self.field2,
                           over=self.card, tags=(tag,))
            self.create_text(round(left + cell / 2), round(top + tall / 2), text=label, font=font, tags=(tag,),
                             fill=TEXT_LIGHT if chosen else self.side)
            self.act(tag, "act", act)
        at += -(-len(acts) // columns) * (tall + gap) - gap + px(10)
        if self.runs and self.view.book_runs_open:
            at = self._runs_list(x0, x1, at) + px(10)
        return self.card_box(width, y, at)

    def _tile(self, x, y, wide, tall, tile, lines, font, at_once):
        px, tag = self.px, f"area:{tile['area']}"
        self.paint.box(x, y, x + wide, y + tall, px(12), self.field, tags=(tag,))
        words = len(lines) * linespace(self, font)
        spot = x, y, wide, tall, tile, words + px(34)
        if at_once:
            self._fill(*spot)
        else:
            self.waiting.append(spot)
        self.write(x + px(9), y + tall - px(7) - words, lines, font, TEXT_LIGHT, tags=(tag, "words"))
        disc = px(27)
        if tile["area"] == self.here:
            here = Label(display_label(HERE, self.language))
            if px(6) + self.label_width(here) + len(tile["bonuses"]) * (disc + px(4)) + px(6) > wide:
                here = Label(display_label(HERE_SHORT, self.language))
            self.label(x + px(6), y + px(6) + self.rem(22) / 2, here, DARK, fill=self.chosen, ink=TEXT_LIGHT,
                       tags=(tag, "words"))
        for number, row in enumerate(tile["bonuses"]):
            left, middle = x + wide - px(6) - disc / 2 - number * (disc + px(4)), y + px(6) + disc / 2
            done = row["status"] == "done"
            self.paint.disc(left, middle, disc, TICK if done else SIGN_GROUND, over=DARK, tags=(tag, "words"))
            if done:
                self.sign("farm_check", left, middle, px(17), TICK_TEXT, (tag, "words"))
            else:
                self.kind_picture(row["kind"], left, middle, px(22), art=row["art"], tags=(tag, "words"))
            self.tile((left - disc / 2, middle - disc / 2, left + disc / 2, middle + disc / 2), f"bonus:{row['id']}",
                      Tile(row["title"], row["note"]))
        self.act(tag, "area", tile["area"])

    def _fill(self, x, y, wide, tall, tile, fade):
        picture = cover(self, tile["ident"], wide, tall, self.px(12), tile["focus"], fade, self.raw)
        self.paint.image(picture, x, y, "nw", (f"area:{tile['area']}", "photo"))
        self.filled.add((tile["area"], wide))

    def _later(self):
        """The pictures further down come in after the page shows: all of an act at once take a quarter second."""
        self._stop()
        if self.waiting:
            self.timer = self.after(15, self._next)

    def _next(self):
        self.timer = None
        for _ in range(NEXT_COVERS):
            if self.waiting:
                self._fill(*self.waiting.pop(0))
        self.tag_raise("words")
        self._later()

    def _stop(self, _event=None):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None


class AreaHead(BookCanvas):
    """The head of an area's page from the book or the search: its picture with its name and act."""

    def __init__(self, view, parent, ident, name, act, here):
        super().__init__(view, parent, {})
        self.ident, self.name, self.act_shown, self.here = ident, name, act, here

    def page(self, width):
        px, small = self.px, self.face(SMALL)
        font, lines = self.fitted(self.name, width - 2 * px(12), (LEAD, 18, TITLE))
        below = [act_label(self.act_shown, self.language)] if self.act_shown else []
        words = self.tall((font, len(lines)), (small, len(below)))
        tall = max(px(112), words + px(50))
        picture = cover(self, self.ident, width, tall, px(14), fade=words + px(44), ground=self.raw)
        self.paint.image(picture, 0, 0, "nw", ("photo",))
        at = self.write(px(12), tall - px(10) - words, lines, font, TEXT_LIGHT, tags=("title",))
        self.write(px(12), at, below, small, "#d5d7da")
        if self.here:
            self.label(px(8), px(8) + self.rem(22) / 2, Label(display_label(HERE, self.language)), DARK,
                       fill=self.chosen, ink=TEXT_LIGHT)
        return tall


# The pages of the HUD ------------------------------------------------------------------------------------------------
def render_area_head(view, parent, state, zone, name, act):
    """The picture of an area above its page in the lookup; False without one and where the page starts with a
    screenshot of its own (the Well of Souls)."""
    ident = section_of(state, zone)
    if not ident or area_picture(ident) is None or view._area_shot(zone, area_clues(state, zone)):
        return False
    here = zone_key(zone) == zone_key(state.get("progress", {}).get("currentAct"))
    head = parent.area_head = AreaHead(view, parent, ident, name, act, here)
    head.pack(fill="x", pady=(0, view.layout.px(6)))
    head.show()
    return True


def render_bonuses(view, parent, state, index):
    """Every permanent bonus of the campaign on one page."""
    page = BonusPage(view, parent, state, index)
    if not page.data["rows"]:
        page.destroy()
        view.pack_message(parent, display_label(CAMPAIGN_BONUSES, view.display_language), tone="gold")
        view.pack_message(parent, text("none", view.display_language))
        return None
    parent.campaign_page = page
    page.pack(fill="x")
    page.show()
    return page


def render_book(view, parent, state, index):
    """The areas of the campaign by act; the act chosen last, else the one the player is in."""
    acts = tuple(index)
    active = view.lookup_choice[0] if view.lookup_choice else current_act(state, index)
    page = parent.campaign_page = AreaBook(view, parent, state, index, active if active in index else acts[0])
    page.pack(fill="x")
    page.show()
    return page
