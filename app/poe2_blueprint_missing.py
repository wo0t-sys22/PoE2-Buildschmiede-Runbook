"""The reading view's third tab, "Was fehlt dir noch?": the player's own character against the phase (draft C, Fabi
22.12.2026).

On the left stands every place of the build with its item: it fits, there is a better one, or it is missing. On the
right the one that brings the most right now (or the one that was clicked), with what the player has and what the build
needs, and the ways to it: the trade site, the workbench, "Hab ich". Below it wait the next ones. The rules are in
poe2_blueprint_match; this module only draws them.
"""

from __future__ import annotations

import logging
import tkinter as tk

from poe2_atlas_looks import linespace, measure, wrap_money
from poe2_blueprint_art import disc
from poe2_blueprint_match import REACHED, all_items, compare, place_for, read_copy, with_goal, with_item
from poe2_blueprint_pieces import PlanTab, code_chip, cut_words, fitting, item_art, pill, shown_name
from poe2_build_import_interface import new_plan
from poe2_hud_icons import SHAPES, svg_path
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_sheet import GOOD, Sheet

SIDE, SIDE_LEAST = 560, 380  # the card with the places
GAP = 18
COLUMNS = 4
TILE, TILE_LEAST, ART = 134, 64, 98
DISC, DISC_LEAST = 176, 84
DISC_FINE = 124  # below that a line goes behind the chip instead
ROWS, ROWS_LEAST = 5, 3  # so many lines of an item; the others stand behind a chip
NEXT = 3  # waiting upgrades below the first
LOW = 600  # a tab lower than that keeps its room for the first upgrade
FILL_GOOD, FILL_HAVE = "#a9d79a", "#5b626b"
WARN = "#e8b983"
# The badge of a state: its disc, its ink and its sign.
BADGES = {"fits": ("#2c4a2a", "#b9e7a9", "check"), "better": ("#4b3520", "#f0c08a", "up"),
          "missing": ("#3a3f46", "#d9dce0", "plus")}
SHAPES.setdefault("up", svg_path("M12 19.5V5M5.4 11.6L12 5L18.6 11.6"))


class MissingTab(PlanTab):
    """Without a character of its own, owner.data.character is None: owner.import_character() asks for one."""

    def build(self):
        colors, px = self.owner.palette, self.owner.px
        self.slot = None  # the place that shows; None shows the first upgrade
        self.wish = ""  # the place the player clicked: a pasted item goes there, else to the first open one
        self.match = self.compared = self.seen = None
        self.low, self.job = False, None
        self.crowded = set()  # where the comparison needs the room of the waiting ones: size, phase and place
        self.undo = None  # (the character before "Hab ich", the one after it, the item's name)
        self.side = tk.Frame(self.frame, bg=colors.shell, width=px(SIDE))
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        self.places = self.panel(self.draw_places, self.draw_ways, parent=self.side)
        self.places.pack(fill="both", expand=True)
        self.right = tk.Frame(self.frame, bg=colors.shell)
        self.right.pack(side="left", fill="both", expand=True, padx=(px(GAP), 0))
        self.others = Sheet(self.right, self.owner, self.draw_others, colors.shell)
        self.detail = self.panel(self.draw_detail, self.draw_buttons, parent=self.right)
        self.detail.pack(fill="both", expand=True)
        self.frame.bind("<Configure>", self.resized, add="+")
        self.frame.bind("<Destroy>", self.stop, add="+")

    def stop(self, _event):
        if self.job:
            self.frame.after_cancel(self.job)
            self.job = None

    def resized(self, event):
        px = self.owner.px
        width = max(px(SIDE_LEAST), min(px(SIDE), round(event.width * .4)))
        if int(self.side["width"]) != width:
            self.side.configure(width=width)
        if self.low != (event.height < px(LOW)):
            self.low = not self.low
            self.show_others()

    # What it shows -----------------------------------------------------------------------------------------------

    @property
    def character(self):
        return self.owner.data.character

    def refresh(self):
        compared = self.owner.data, self.owner.phase
        if self.compared != compared:  # a click on a place needs no new comparison
            self.compared, self.match = compared, compare(self.phase, self.character)
        seen = self.owner.phase, self.character is None
        if self.seen != seen:
            self.seen, self.slot, self.wish = seen, None, ""
        if self.undo and self.owner.character_plan is not self.undo[1]:
            self.undo = None  # the character has changed since
        self.show_others()
        super().refresh()

    @property
    def spot(self):
        return self.frame.winfo_width(), self.frame.winfo_height(), self.owner.phase, self.place and self.place.slot

    def make_room(self):
        """The waiting ones go while the comparison above them does not fit."""
        if self.frame.winfo_exists() and self.others.winfo_manager():
            self.crowded.add(self.spot)
            self.show_others()

    def show_others(self):
        if self.waiting and not self.low and self.spot not in self.crowded:
            self.others.pack(side="bottom", fill="x", pady=(self.owner.px(16), 0), before=self.detail)
            self.others.draw()
        else:
            self.others.pack_forget()

    def sheets(self):
        return [*super().sheets(), self.others]

    @property
    def place(self):
        """The Place on the right, None without a character or when everything fits."""
        if self.match is None:
            return None
        return self.match.place(self.slot) or next(iter(self.match.upgrades), None)

    @property
    def waiting(self):
        """The most useful upgrades beside the one that is shown."""
        shown = self.place
        return [place for place in self.match.upgrades if place is not shown][:NEXT] if self.match else []

    def choose(self, slot, wish=True):
        """Shows a place; wish: because the player clicked on it."""
        self.slot, self.wish = slot, slot if wish else ""
        self.refresh()
        self.detail.top()

    # What it does ------------------------------------------------------------------------------------------------

    def keep(self, plan):
        """The changed character, saved and compared anew; False when it could not be saved."""
        owner = self.owner
        try:
            owner.progress.save_character(plan)
        except (OSError, ValueError):
            logging.exception("Der eigene Charakter konnte nicht gespeichert werden.")
            owner.notify(owner.text("Dein Charakter konnte nicht gespeichert werden.",
                                    "Your character could not be saved."))
            return False
        owner.take_character(plan)
        return True

    def have_it(self):
        """"Hab ich": the build's item counts as worn, and the next upgrade takes its place."""
        owner, place = self.owner, self.place
        before, after, name = owner.character_plan, with_goal(owner.character_plan, place), shown_name(place.goal)
        self.slot, self.wish, self.undo = None, "", (before, after, name)
        if self.keep(after):
            owner.notify(owner.text(f"{name} zählt jetzt als deins.", f"{name} counts as yours now."))

    def take_back(self):
        before, self.undo = self.undo[0], None
        self.keep(before)

    def paste_item(self):
        """The item copied in the game takes its place on the character."""
        owner = self.owner
        try:
            raw = owner.window.clipboard_get()
        except tk.TclError:
            raw = ""
        gear = read_copy(raw)
        if gear is None:
            owner.notify(f"{owner.text('In der Zwischenablage ist kein Item.', 'There is no item in the clipboard.')} "
                         f"{self.copy_words()}")
            return
        if owner.character_plan is None and owner.progress.character_trouble == "locked" \
                and (plan := owner.progress.character()) is not None:
            owner.take_character(plan)  # its file was locked when the window opened
        # The upgrade the tab shows by itself; after an item was read in, its place shows and has had its turn.
        shown = self.place.slot if self.place and not self.slot else ""
        slot = place_for(gear, self.match, self.wish, shown)
        plan = owner.character_plan or {**new_plan(owner.text("Dein Charakter", "Your character")),
                                        "className": self.phase.raw.get("className") or ""}
        if not self.keep(with_item(plan, slot, gear)):
            return
        place = next((place for place in self.match.places if place.own and place.own_slot == slot), None)
        if place:
            self.choose(place.slot, wish=False)
        name = shown_name(place.own) if place else gear["base"]
        owner.notify(owner.text(f"{name} ist importiert.", f"{name} has been imported."))

    def copy_words(self):
        return self.owner.text("Fahre im Spiel mit der Maus über das Item, drücke Strg+C und klicke dann hier.",
                               "Point at the item in the game, press Ctrl+C, then click here.")

    # The places ----------------------------------------------------------------------------------------------------

    def draw_places(self, sheet, width):
        px, match = sheet.px, self.match
        entries = match.places if match else tuple(all_items(self.phase).values())
        y = self.draw_count(sheet, width, len(entries)) + px(18)
        if not entries:
            return y
        gap, rows = px(12 if width >= px(400) else 8), -(-len(entries) // COLUMNS)
        wide = (width - (COLUMNS - 1) * gap) / COLUMNS
        # As high as the card has room for, so that all places show at once.
        spare = (sheet.room - y + gap) / rows - gap if sheet.room else px(TILE)
        tall = max(px(TILE_LEAST), min(px(TILE), spare))
        shown = self.place
        for index, entry in enumerate(entries):
            x, top = index % COLUMNS * (wide + gap), y + index // COLUMNS * (tall + gap)
            box = round(x), round(top), round(x + wide), round(top + tall)
            if match:
                self.tile(sheet, box, entry.goal, entry.state, entry is shown)
            else:
                self.tile(sheet, box, entry)
        return y + rows * (tall + gap) - gap

    def draw_count(self, sheet, width, count):
        """The ring with how much fits, and the same in words; returns the bottom."""
        owner, px, colors, match = self.owner, sheet.px, self.owner.palette, self.match
        size = px(104 if width >= px(400) else 84)
        middle, fits = size / 2, match.count("fits") if match else 0
        sheet.paint.ring(middle, middle, size, size * .096, [(0, fits / count, FILL_GOOD)] if fits else [],
                         track=mix_color(sheet.ground, colors.text, .09))
        number = str(fits if match else count)
        sheet.said.append(number)
        sheet.create_text(round(middle), round(middle), text=number, fill=colors.text, font=sheet.font(21, "bold"))
        left, who = size + px(22 if width >= px(400) else 14), None
        room = width - left
        if match:
            title, better, missing = owner.text(f"{fits} von {count} passen", f"{fits} of {count} fit"), \
                match.count("better"), match.count("missing")
            line = ", ".join(filter(None, (
                better and owner.text(f"{better} {'geht' if better == 1 else 'gehen'} besser",
                                      f"{better} could be better"),
                missing and owner.text(f"{missing} {'fehlt' if missing == 1 else 'fehlen'} noch",
                                       f"{missing} missing")))) or owner.text("Es fehlt nichts.", "Nothing is missing.")
            who = self.who()
        else:
            title = owner.text(f"{count} Items will der Build", f"The build wants {count} items")
            line = owner.text("Und was davon hast du?", "Which of them do you have?")
        points, _lines = fitting(sheet, title, 20, 13, room)
        small, _lines = fitting(sheet, line, 13, 10, room, weight="normal")
        high = (linespace(sheet, sheet.font(points, "bold")) + linespace(sheet, sheet.font(small))) * 1.1
        y = max(0, middle - (high + (px(38) if who else 0)) / 2)
        y = sheet.words(left, y, title, points, "bold", width=room, limit=2)
        y = sheet.words(left, y, line, small, fill=colors.muted, width=room, limit=2)
        if who:
            y = sheet.chips(left, width, y + px(8), [who])
        return max(size, y)

    def who(self):
        """The chip that names the character, with what the comparison knows and does not know."""
        own, owner = self.character, self.owner
        name = own.name or own.ascendancy or own.class_name or owner.text("Dein Charakter", "Your character")
        return {"text": ", ".join(filter(None, (name, f"Level {own.level}" if own.level else ""))), "tone": "dim",
                "tip": (owner.text("So vergleicht das Runbook", "How the Runbook compares"), owner.text(
                    "Es kennt dein Gear vom letzten Import. „Passt“ heißt: Der wichtigste Wert stimmt und zwei "
                    "Drittel der wichtigen Werte sind da, ab 80 % vom Wert im Guide.",
                    "It knows your gear from the last import. “Fits” means: the most important value is "
                    "right and two thirds of the important values are there, from 80% of the guide's value."))}

    def tile(self, sheet, box, item, state=None, chosen=False):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        x0, y0, x1, y1 = box
        ident = f"place:{item.slot}"
        fill = colors.tones["selected"][0] if chosen else colors.field
        sheet.paint.box(*box, px(14), fill, tags=(ident,))
        size = min(px(ART), y1 - y0 - px(16), x1 - x0 - px(20))
        item_art(sheet, item, (x0 + x1) / 2, (y0 + y1) / 2, size, fill, shade=.5 if state == "missing" else 1,
                 tags=(ident,))
        words = {"fits": owner.text("passt", "fits"), "better": owner.text("geht besser", "could be better"),
                 "missing": owner.text("fehlt", "missing")}
        sheet.tips[ident] = shown_name(item), " · ".join(filter(None, (item.label, words.get(state))))
        if state is None:
            return
        ground, ink, sign = BADGES[state]
        size = px(28 if x1 - x0 >= px(100) else 22)
        x, y = x1 - size * .78, y0 + size * .78
        sheet.paint.disc(x, y, size, ground, over=fill, tags=(ident,))
        sheet.paint.image(sign_icon(sheet, sign, round(size * .6), ink), x, y, tags=(ident,))
        sheet.click(ident, lambda slot=item.slot: self.choose(slot))

    def draw_ways(self, sheet, width):
        """The foot of the places: what the badges mean, and the ways to tell the Runbook what one wears."""
        owner, px = self.owner, sheet.px
        if self.match is None:
            return 1
        y = sheet.chips(0, width, 0, [
            {"text": owner.text("passt", "fits"), "tone": "good", "sign": "check"},
            {"text": owner.text("geht besser", "could be better"), "color": WARN, "sign": "up"},
            {"text": owner.text("fehlt", "missing"), "sign": "plus"}], height=34) + px(12)
        half = (width - px(10)) / 2
        pill(sheet, 0, y, half, owner.text("Item einfügen", "Paste an item"), self.paste_item)
        return pill(sheet, half + px(10), y, width, owner.text("Neu importieren", "Import again"),
                    owner.import_character)

    # The upgrade ---------------------------------------------------------------------------------------------------

    def draw_detail(self, sheet, width):
        if self.match is None:
            return self.draw_invitation(sheet, width)
        if self.place is None:
            return self.draw_done(sheet, width)
        px, place = sheet.px, self.place
        y = self.draw_top(sheet, width, place) + px(12)
        names = linespace(sheet, sheet.font(15, "bold")) + linespace(sheet, sheet.font(13)) + px(26)
        # The base has its name above already.
        lines = tuple(line for line in place.lines if line.key != "base") or place.lines
        # The pictures take what the rows leave them; the last rows give way before the pictures get small.
        for count in range(min(ROWS, len(lines)), -1, -1):
            shown, warnings = lines[:count], self.warnings(place, lines[count:])
            columns = self.columns(sheet, width, shown)
            rows = [self.row_height(sheet, columns, line) for line in shown]
            below = names + sum(rows) + px(7) * len(rows) + self.chips_height(sheet, width, warnings)
            size = min(px(DISC), sheet.room - y - below) if sheet.room else px(DISC)
            if count <= ROWS_LEAST or size >= px(DISC_FINE):
                break
        y = self.draw_change(sheet, width, y, min(max(px(DISC_LEAST), size), width * .32), place) + names
        for line, tall in zip(shown, rows):
            self.draw_row(sheet, width, y, tall, line, columns)
            y += tall + px(7)
        if warnings:
            y = sheet.chips(0, width, y + px(6), warnings, height=34)
        if sheet.room and y > sheet.room and self.others.winfo_manager() and not self.job:
            self.job = self.frame.after_idle(self.run_job)
        return y

    def run_job(self):
        self.job = None
        self.make_room()

    @staticmethod
    def chips_height(sheet, width, chips):
        """The room Sheet.chips needs for the warnings, with the gap above them."""
        rows, used, px = 1 if chips else 0, 0, sheet.px
        for chip in chips:
            wide = min(width, sheet.chip_size(chip))
            if used and used + px(8) + wide > width:
                rows, used = rows + 1, 0
            used += wide + (px(8) if used else 0)
        return px(6) + rows * px(34 + 8) if rows else 0

    def draw_top(self, sheet, width, place):
        """What it is on the left, why it stands here on the right; returns the bottom."""
        owner, px, ranked = self.owner, sheet.px, self.match.upgrades
        first = bool(ranked) and place is ranked[0]
        why = None
        if place.state == "fits":
            chips = [{"text": f"{place.label} · {owner.text('passt', 'fits')}", "tone": "good", "sign": "check"}]
        else:
            chips = [{"text": place.label if not first else owner.text("Dein nächstes Ziel", "Your next goal")
                      if place.early else owner.text("Bringt dir jetzt am meisten", "Helps you the most now")}]
            rank = ranked.index(place) + 1
            why = {"text": owner.text("Warum zuerst?", "Why first?") if first else
                   owner.text(f"Rang {rank} von {len(ranked)}", f"Rank {rank} of {len(ranked)}"),
                   "tip": (place.label, "\n".join(place.why()))}
        if self.undo:
            chips.append({"text": owner.text("Rückgängig", "Undo"), "command": self.take_back, "tip": (
                self.undo[2], owner.text("Zählt dann wieder nicht als deins.", "It no longer counts as yours then."))})
        side = sheet.chip_size(why) if why else 0
        if why:
            sheet.chip(width - side, px(17), why["text"], tip=why["tip"], height=34)
        return sheet.chips(0, width - side - px(12), 0, chips, height=34)

    def draw_change(self, sheet, width, y, size, place):
        """What the player has and what the build needs as two large pictures, y is their top; returns their bottom."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        middle = y + size / 2
        for part, item, ground, line in ((.23, place.own, colors.field, owner.text("hast du", "you have")),
                                         (.77, place.goal, colors.tones["selected"][0],
                                          owner.text("braucht der Build", "the build needs"))):
            x, shade, tags = width * part, 1, (f"item:{part}",) if item else ("paste",)
            if item is not None:
                sheet.tips[tags[0]] = shown_name(item), "\n".join((*item.properties, *(mod.text for mod in item.mods)))
            if item is None and place.blocked_by is not None:
                item, shade, tags, line = place.blocked_by, .5, (), owner.text("belegt diesen Platz", "fills this slot")
            sheet.paint.disc(x, middle, size, ground, tags=tags)
            if item is not None:
                item_art(sheet, item, x, middle, size * .78, ground, shade=shade, tags=tags)
            else:
                sheet.paint.image(sign_icon(sheet, "plus", round(size * .3), colors.muted), x, middle, tags=tags)
            if tags:
                sheet.click("paste", self.paste_item)
                sheet.tips["paste"] = owner.text("Item einfügen", "Paste an item"), self.copy_words()
            name = shown_name(item) if item else owner.text("Noch nichts", "Nothing yet")
            room = width * .44
            points, _lines = fitting(sheet, name, 15, 11, room)
            ink = item.color if item and item.rarity in ("unique", "relic") else colors.text
            low = sheet.words(x, y + size + px(8), name, points, "bold", ink, align="center", width=room, limit=1)
            sheet.words(x, low, line, 13, fill=colors.muted, align="center", width=room, limit=1)
        self.arrow(sheet, width / 2, middle, px(44), px(4))
        return y + size

    def warnings(self, place, rest):
        """What to know before the change, and the lines that found no room, as chips."""
        owner, chips = self.owner, []
        if place.state != "fits":
            if place.early:
                chips.append({"text": owner.text(f"tragbar ab Level {place.goal.level}",
                                                 f"wearable from level {place.goal.level}"), "color": WARN})
            if place.other_kind:
                chips.append({"text": place.kind_text, "color": WARN})
            if place.gives_up is not None:
                name = shown_name(place.gives_up)
                chips.append({"text": owner.text(f"{name} fällt weg", f"{name} has to go"), "color": WARN, "tip": (
                    name, owner.text("Der Build spielt hier eine Zweihandwaffe. Daneben ist kein Platz.",
                                     "The build uses a two-handed weapon here. There is no room beside it."))})
            if place.losses:
                first, *others = place.losses
                amount = f"{first.text(owner.language).lstrip('+')} {first.label}"
                chips.append({"text": owner.text(f"Verlust: {amount}", f"You lose {amount}"), "color": WARN,
                              "tip": self.loss_tip(place.losses[:1])})
                if others:
                    chips.append({"text": owner.text("1 weiterer Verlust" if len(others) == 1 else
                                                     f"{len(others)} weitere Verluste", f"{len(others)} more losses"
                                                     if len(others) > 1 else "1 more loss"),
                                  "color": WARN, "tip": self.loss_tip(others)})
        if rest:
            chips.append({"text": owner.text("1 weiterer Wert" if len(rest) == 1 else f"{len(rest)} weitere Werte",
                                             f"{len(rest)} more"), "tone": "dim", "tip": (
                owner.text("Das will der Build auch", "The build wants this as well"),
                "\n".join(f"{line.need_text} {line.label}".strip() for line in rest))})
        return chips

    def loss_tip(self, losses):
        """What the own item has and the build's has not, line by line as the item says it."""
        lines = dict.fromkeys(line for loss in losses
                              for line in (loss.line or f"{loss.text(self.owner.language)} {loss.label}").split("\n"))
        return self.owner.text("Auf deinem jetzigen Item", "On your current item"), "\n".join(lines)

    # Its lines: the label, what one has with its bar, what the build needs with its own ---------------------------

    @staticmethod
    def columns(sheet, width, lines):
        """(left edge and width of the label, end of the own value, width of a bar, end of the build's value)."""
        px, pad, font = sheet.px, sheet.px(16), sheet.font(13, "bold")
        have, need = (max([px(30), *(measure(sheet, font, text) for text in texts)]) for texts in (
            [line.have_text or "0" for line in lines], [line.need_text for line in lines]))
        inner = width - 2 * pad - have - need - 3 * px(12) - px(34)
        # Long names shorten the bars before they break into two lines.
        named = max([0, *(measure(sheet, font, line.label) + 2 for line in lines)])
        bar = min(px(200), max(px(84 if width >= px(640) else 56), inner * .12, (inner - named) / 2))
        label = inner - 2 * bar
        first = pad + label + px(12) + have
        return pad, label, first, bar, first + px(12) + bar + px(34) + need

    def row_height(self, sheet, columns, line):
        size, count = fitting(sheet, line.label, 13, 10, columns[1], 2)
        return max(sheet.px(46), linespace(sheet, sheet.font(size, "bold")) * count * 1.1 + sheet.px(12))

    def draw_row(self, sheet, width, y, tall, line, columns):
        px, colors = sheet.px, self.owner.palette
        pad, label, first, bar, second = columns
        fill, middle = mix_color(sheet.ground, colors.text, .045), y + tall / 2
        sheet.paint.box(0, y, width, y + tall, px(12), fill)
        size, count = fitting(sheet, line.label, 13, 10, label, 2)
        step = round(linespace(sheet, sheet.font(size, "bold")) * 1.1)
        sheet.words(pad, middle - step * count / 2, line.label, size, "bold", width=label, limit=2)
        ink, font = colors.text if line.met else colors.muted, sheet.font(13, "bold")
        there = line.need is None  # it is there or not: a tick instead of a bar
        have = line.have_text or ("" if there else "0")
        for x, text, color, share, tint in (
                (first, have, ink, line.share, FILL_GOOD if line.met else FILL_HAVE),
                (second, line.need_text, GOOD, 1, FILL_GOOD)):
            if text:
                sheet.said.append(text)
                sheet.create_text(round(x), round(middle), text=text, anchor="e", fill=color, font=font)
            start = x + px(12)
            if there:
                sheet.mark(start + px(12), middle, share >= REACHED, fill)
                continue
            track = mix_color(fill, colors.text, .07)
            sheet.paint.box(start, middle - px(5), start + bar, middle + px(5), px(5), track, over=fill)
            if share > 0:
                sheet.paint.box(start, middle - px(5), start + max(px(10), bar * share), middle + px(5), px(5), tint,
                                over=fill)
        if there and line.state == "part":
            owner = self.owner
            sheet.info(first + px(12) + px(24) + px(20), middle, fill, tip=(
                owner.text("Dein Wert ist niedrig", "Your roll is low"),
                owner.text("Der Guide nennt keine Zahl.", "The guide names no number.") + (
                    owner.text(f" Üblich ist auf diesem Level etwa {line.usual}.",
                               f" Around {line.usual} is usual at this level.") if line.usual else "")))
        self.arrow(sheet, first + px(12) + bar + px(17), middle, px(13), max(1, px(2)), fill)

    def arrow(self, sheet, x, middle, length, stroke, over=None):
        ink = mix_color(over or sheet.ground, self.owner.palette.text, .32)
        head, end = length * .27, x + length / 2
        sheet.create_line(x - length / 2, middle, end, middle, fill=ink, width=stroke, capstyle="round")
        sheet.create_line(end - head, middle - head, end, middle, end - head, middle + head, fill=ink, width=stroke,
                          capstyle="round", joinstyle="round")

    # The ways to it ----------------------------------------------------------------------------------------------

    def draw_buttons(self, sheet, width):
        owner, place = self.owner, self.place
        if place is None or place.state == "fits" and not self.match.upgrades:
            return 1
        if place.state == "fits":
            return sheet.button(0, 0, width, owner.text("Zum nächsten Upgrade", "To the next upgrade"),
                                lambda: self.choose(None), size=15, height=58)
        more = [(owner.text("Hab ich", "Got it"), self.have_it)]
        if owner.data.bench(owner.phase, place.slot):
            more.insert(0, (owner.text("Selbst craften", "Craft it"), lambda: owner.craft(owner.phase, place.slot)))
        return self.button_row(sheet, 0, width, 0, (owner.text("Auf Trade suchen", "Search on Trade"),
                                                    lambda: owner.open_trade(place.goal)), more, "external")

    def button_row(self, sheet, x0, x1, y, main, more, sign=""):
        """The sand button and the plain ones beside it: smaller, then below it where they do not fit; returns the
        bottom."""
        px, gap = sheet.px, sheet.px(12)
        for size, pad, height in ((15, 26, 58), (13, 18, 48), (12, 14, 48)):
            font = sheet.font(size, "bold")
            wide = [measure(sheet, font, text) + 2 * px(pad) for text, _command in more]
            edge = x1 - sum(wide) - gap * len(wide)
            beside = edge - x0 >= measure(sheet, font, main[0]) + 2 * px(pad) + (px(26) if sign else 0)
            if beside:
                break
        sheet.button(x0, y, edge if beside else x1, *main, size=size, height=height, sign=sign)
        x = edge + gap
        if not beside:
            x, y = x0, y + px(height + 10)
            wide = [(x1 - x0 - gap * (len(more) - 1)) / len(more)] * len(more)
        for (text, command), room in zip(more, wide):
            pill(sheet, x, y, x + room, text, command, size=size, height=height)
            x += room + gap
        return y + px(height)

    def draw_others(self, sheet, width):
        """The next upgrades side by side below the first."""
        if not self.waiting:
            return 1
        px, fill, gap = sheet.px, self.owner.palette.card, sheet.px(14)
        wide, tall = (width - gap * (NEXT - 1)) / NEXT, px(104)
        # All in the same letters; what is too long for its card stands whole behind the pointer.
        art = min(px(84), wide * .3)
        room = wide - art - px(36)
        names, gains = [shown_name(place.goal) for place in self.waiting], [place.gain for place in self.waiting]
        points = min(fitting(sheet, name, 14, 12, room)[0] for name in names)
        size = min(fitting(sheet, gain, 12, 11, room, 2)[0] for gain in gains)
        count = lambda text, points: len(wrap_money(sheet, sheet.font(points, "bold"), text, room))  # noqa: E731
        if max(count(name, points) + count(gain, size) for name, gain in zip(names, gains)) > 3:
            points, size = min(points, 13), 11  # so a card has room for four lines
        for index, place in enumerate(self.waiting):
            x0, ident = index * (wide + gap), f"next:{place.slot}"
            tags = (ident,)
            sheet.paint.box(x0, 0, x0 + wide, tall, px(16), fill, tags=tags)
            item_art(sheet, place.goal, x0 + px(12) + art / 2, tall / 2, art, fill,
                     shade=.6 if place.own is None else 1, tags=tags)
            left, name = x0 + art + px(24), names[index]
            low = min(3, count(place.gain, size))
            top = 1 if low > 2 or points > 12 else min(2, count(name, points))
            high = linespace(sheet, sheet.font(points, "bold")) * top + linespace(sheet, sheet.font(size, "bold")) * low
            y = cut_words(sheet, left, tall / 2 - high * .55, name, points, room, top, "bold", tags=tags)
            cut_words(sheet, left, y, place.gain, size, room, low, "bold", GOOD, tags=tags)
            sheet.tips[ident] = f"{place.label}: {name}", "\n".join(filter(None, (place.gain, "", *place.why())))
            sheet.click(ident, lambda slot=place.slot: self.choose(slot))
        return tall

    # Without a character, and when nothing is missing --------------------------------------------------------------

    def draw_invitation(self, sheet, width):
        """What the tab is good for and the two ways to tell it what one wears."""
        owner, art = self.owner, self.phase.raw.get("className") or self.phase.art
        chips = [code_chip(owner),
                 {"text": owner.text("Wie kopiere ich ein Item?", "How do I copy an item?"), "tip": (
                     owner.text("Einzelne Items", "Single items"), self.copy_words())}]
        return self.message(sheet, width, art, owner.text("Was fehlt deinem Charakter?",
                                                          "What does your character lack?"),
                            owner.text("Einmal einfügen, dann siehst du je Platz, was passt und was nicht.",
                                       "Paste it once, then you see for each slot what fits and what does not."),
                            (owner.text("Charakter einfügen", "Paste your character"), owner.import_character),
                            [(owner.text("Nur ein Item", "Just one item"), self.paste_item)], chips)

    def draw_done(self, sheet, width):
        """Nothing left to do in this phase."""
        owner, after = self.owner, self.owner.data.following(self.owner.phase)
        undo = [{"text": owner.text("Rückgängig", "Undo"), "command": self.take_back}] if self.undo else []
        return self.message(sheet, width, "", owner.text("Alles passt", "Everything fits"),
                            owner.text("Dein Charakter trägt, was der Build in dieser Phase will.",
                                       "Your character wears what the build wants in this phase."),
                            None if after is None else (owner.text("Nächste Phase ansehen", "See the next phase"),
                                                        lambda: owner.select_phase(after)), [], undo)

    def message(self, sheet, width, art, title, line, main, more, chips):
        """The picture of a class (a tick without one), two lines and buttons in the middle of the card; returns the
        bottom."""
        px, colors = sheet.px, self.owner.palette
        room = min(width, px(620))
        x0, middle = (width - room) / 2, width / 2
        # Where the line and the chips break, the picture gives way.
        rest = px(118 if room == px(620) else 190) + (px(76) if main else 0) + (px(34) if chips else 0)
        size = max(px(84), min(px(170 if art else 150), sheet.room - rest)) if sheet.room else px(150)
        y = max(0, (sheet.room - size - rest) / 2)
        green, ink, sign = BADGES["fits"]
        photo = disc(sheet, art, size - px(24)) if art else sign_icon(sheet, sign, round(size * .5), ink)
        sheet.paint.disc(middle, y + size / 2, size, colors.field if art else green)
        if photo is not None:
            sheet.paint.image(photo, middle, y + size / 2)
        y = sheet.words(middle, y + size + px(18), title, 21, "bold", align="center", width=room, limit=2) + px(4)
        y = sheet.words(middle, y, line, 13, fill=mix_color(colors.text, sheet.ground, .15), align="center", width=room,
                        limit=3) + px(18)
        if main:
            y = self.button_row(sheet, x0, x0 + room, y, main, more) + px(18)
        return sheet.chips(x0, x0 + room, y, chips, align="center", height=34)
