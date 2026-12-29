"""What the Item-Finder's window shows: the start page, the rail of bases, the modifiers and the price.

Fabi's draft of 28.12.2026 (Doku/Entwurf-Item-Finder), measured at 100 %: every number here is a pixel of it, u() makes
it one of the screen. Blue is only what is chosen, sand only the one main button, nothing has a frame, and everything
under the pointer says what a click does. The window (poe2_item_finder_window) holds the search and the clicks.
"""

from functools import partial

from poe2_build_art import build_icon
from poe2_hud_icons import SHAPES, circle, svg_path
from poe2_item_finder import (CORRUPTED, MAGIC, NORMAL, PREFIX, RARITY_NAMES, SIDES, SUFFIX, TOTAL_NAMES, UNITS, WEIGHTED, base_tip,
                              entry_tip, number_text, price_limit, template_tip)
from poe2_item_finder_art import (ART_GAP, FEW, HEAD_SIZE, KIND_SIZE, PLACES, START_ART, START_COLUMNS, START_EDGE,
                                  START_GAP, START_ROWS, fitted, fitted_ref, in_rows, shape_of, side_by_side)
from poe2_money import money_art

SHAPES.update({
    "aim": (*circle(12, 12, 6.6), *svg_path("M12 1.8V7.4M12 16.6V22.2M1.8 12H7.4M16.6 12H22.2")),
    "tickbox": svg_path("M6 3.5H18A2.5 2.5 0 0 1 20.5 6V18A2.5 2.5 0 0 1 18 20.5H6A2.5 2.5 0 0 1 3.5 18V6A2.5 2.5 0 0 1 6 3.5Z"),
    "unfold": svg_path("M6 5l7 7-7 7M12.5 5l7 7-7 7"), "fold": svg_path("M18 5l-7 7 7 7M11.5 5l-7 7 7 7"),
})
# The question above the open tiles: German, Hybrid, English.
QUESTIONS = {
    "weapon": ("Welche Waffe?", "Welche Weapon?", "Which weapon?"),
    "offhand": ("Welche Nebenhand?", "Welche Off-hand?", "Which off-hand?"),
    "helmet": ("Welcher Helm?", "Welcher Helmet?", "Which helmet?"),
    "body-armour": ("Welche Körperrüstung?", "Welche Body Armour?", "Which body armour?"),
    "gloves": ("Welche Handschuhe?", "Welche Gloves?", "Which gloves?"),
    "boots": ("Welche Stiefel?", "Welche Boots?", "Which boots?"),
    "ring": ("Welcher Ring?", "Welcher Ring?", "Which ring?"),
    "amulet": ("Welches Amulett?", "Welches Amulet?", "Which amulet?"),
    "belt": ("Welcher Gürtel?", "Welcher Belt?", "Which belt?"),
    "jewel": ("Welches Juwel?", "Welches Jewel?", "Which jewel?"),
    "charm": ("Welche Phiole?", "Welcher Charm?", "Which charm?"),
    "flask": ("Welches Fläschchen?", "Welche Flask?", "Which flask?"),
}
MENU = 268  # the width of the menu of templates
RARITY_ROW = 46  # what the row with Rare, Magic and Normal takes above the columns
# What a base without modifiers is chosen by, beside "Egal": the least numbers one click asks for.
CHOICES = {"level": (75, 80, 82), "sockets": (1, 2, 3), "quality": (10, 20)}
# The best mods of flasks and charms need one level more than those of the gear.
FLASK_LEVELS = 75, 80, 83


class FinderView:
    """The drawing half of ItemFinder, and of the small one in the price check (poe2_item_finder_mini)."""
    # What the small one has smaller: where a row's sign and name stand, and the column's head with its "+ Mod".
    ROW_SIGN, SIGN_SIZE, ROW_TEXT = 25, 21, 46
    HEAD_WORDS, HEAD_NOTE = 18, True  # HEAD_NOTE: "muss drauf sein" beside the name of the side
    ADD_HIGH, ADD_PAD = 32, 14
    CHIP_HIGH, CHIP_GAP, CHIP_NUMBER, CHIP_CROSS = 32, 6, 34, 28  # height, air between the words, least width of the number
    CHIP_BEFORE = 12  # the least writing that still has its "ab"
    CROSS_SIGN = 14
    COIN_ART, COIN_WORDS = 32, (15, 14, 13)
    GO_WORDS, GO_SIGN = (17, 16, 15, 14), 19

    def u(self, value):
        return value * self.looks.scale

    def tracks(self, start, end, shares, gap):
        """[(start, end), ...] of columns or rows that share the room."""
        gap = self.u(gap)
        room, found = end - start - gap * (len(shares) - 1), []
        for share in shares:
            size = room * share / sum(shares)
            found.append((start, start + size))
            start += size + gap
        return found

    # Pieces -----------------------------------------------------------------------------------------------------------

    def base_picture(self, name, x, y, wide, high, quick=False):
        """The picture of a base, in the middle of its place."""
        photo, right, down = fitted(self.board, self.data, name, wide, high, quick)
        self.board.image(photo, x + right, y + down)

    def pictures(self, names, x, y, wide, high):
        """One base, or those that stand for any, each in a place of its own. Laid over each other they looked like one
        thing (Fabi, 28.12.2026: "zusammengemerged … ineinander geschoben")."""
        names = (names,) if isinstance(names, str) else names
        places = side_by_side([shape_of(self.data, name) for name in names], wide, high, self.u(6))
        for name, (right, down, each, tall) in zip(names, places):
            self.base_picture(name, x + right, y + down, each, tall)

    def coin(self, unit, x, y, size):
        photo, right, down = fitted_ref(self.board, money_art(UNITS[unit]), self.u(size), self.u(size))
        self.board.image(photo, x + right, y + down)

    def pill(self, key, x, y, pieces, command, tip, *, high=32, pad=14, end="left", fill=None, lit=None, wide=None,
             size=14):
        """A round button: pieces (text, colour, heavy) and signs (name, size, colour) side by side. x is its left end,
        with end="right" its right one. Returns (left, right)."""
        board, u = self.board, self.u
        room = [u(piece[1]) if len(piece) == 3 and isinstance(piece[1], (int, float)) else board.wide(piece[0], size, piece[2])
                for piece in pieces]
        width = max(sum(room) + u(8) * (len(pieces) - 1) + 2 * u(pad), wide or 0)
        left = x if end == "left" else x - width
        box = left, y - u(high) / 2, left + width, y + u(high) / 2
        ground = (lit or self.colors.lit) if board.is_hot(key) else fill or self.colors.field
        board.box(*box, high / 2, ground)
        at = left + (width - sum(room) - u(8) * (len(pieces) - 1)) / 2
        for piece, space in zip(pieces, room):
            if len(piece) == 3 and isinstance(piece[1], (int, float)):
                board.sign(piece[0], at + space / 2, y, piece[1], piece[2])
            else:
                board.words(at, y, piece[0], size, piece[1], piece[2])
            at += space + u(8)
        board.spot(box, key, command, tip)
        return left, left + width

    def pill_width(self, texts, signs=0, pad=14, size=14):
        """The room pill() takes for these texts and one sign of 14 pixels each."""
        return (sum(self.board.wide(text, size, heavy) for text, heavy in texts) + self.u(14) * signs
                + self.u(8) * (len(texts) + signs - 1) + 2 * self.u(pad))

    def round_button(self, key, box, sign, command, tip, size=15):
        board, high = self.board, (box[3] - box[1]) / self.u(1)
        board.box(*box, high / 2, self.colors.lit if board.is_hot(key) else self.colors.field)
        board.sign(sign, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, size, self.colors.text)
        board.spot(box, key, command, tip)

    # The page ---------------------------------------------------------------------------------------------------------

    def draw(self, width=None, height=None):
        """The whole page at the canvas's size."""
        board = self.board
        width, height = width or board.winfo_width(), height or board.winfo_height()
        if width <= 1 or height <= 1:
            width, height = self.drawn or (0, 0)
            if not width:
                return
        self.drawn, self.fields_at = (width, height), {}
        board.begin()
        if self.search is None:
            self.draw_start(width, height)
        else:
            self.draw_search(width, height)
        board.done()
        self.place_fields()

    def draw_start(self, width, height):
        board, u = self.board, self.u
        top, bottom, right = u(16), height - u(18), width - u(18)
        left = right - u(300)
        board.part("title", lambda: board.words(u(18), u(32), self.say(
            "Klick an, was du suchst", "Click what you are looking for"), 24, self.colors.text, True))
        columns = self.tracks(u(18), left - u(16), START_COLUMNS, START_GAP)
        rows = self.tracks(u(64), bottom, START_ROWS, START_GAP)
        for slot, index, column, row, span in PLACES:
            if slot in self.data.slots:
                box = columns[column][0], rows[row][0], columns[column][1], rows[row + span - 1][1]
                board.part(f"slot:{slot}:{index}", partial(self.draw_slot, box, slot, index))
        self.draw_saved(left, top, right, bottom)

    def draw_slot(self, box, slot, index):
        board, u, key = self.board, self.u, f"slot:{slot}:{index}"
        left, top, right, bottom = box
        board.box(*box, 16, self.colors.lit if board.is_hot(key) else self.colors.card)
        rows, edge = START_ART[slot][index], [u(value) for value in START_EDGE]
        x, y = (left + edge[0] + right - edge[2]) / 2, (top + edge[1] + bottom - edge[3]) / 2
        places = in_rows([[shape_of(self.data, name) for name in names] for names in rows],
                         right - left - edge[0] - edge[2], bottom - top - edge[1] - edge[3], u(ART_GAP))
        for name, (across, down, wide, high) in zip((name for names in rows for name in names), places):
            self.base_picture(name, x + across, y + down, wide, high, quick=True)
        label, size = board.lines(self.data.name(self.data.slots[slot], self.language), right - left - u(12), (16, 15, 14),
                                  True, 1)
        board.words((left + right) / 2, bottom - u(25), label[0], size, self.colors.text, True, "center")
        ready = any(self.data.rail[entry].get("templates") for entry in self.data.slots[slot]["rail"][:1])
        board.spot(box, key, partial(self.open, slot), lambda: (
            self.data.name(self.data.slots[slot], self.language),
            self.say("Klick: Suche öffnen. Gute Mods stehen schon drin, du kannst alles ändern.",
                     "Click: open the search. Good mods are already in it, you can change everything.") if ready else
            self.say("Klick: Suche öffnen. Die Mods wählst du selbst.",
                     "Click: open the search. You pick the mods yourself.")))

    def draw_saved(self, left, top, right, bottom):
        board, u, colors = self.board, self.u, self.colors

        def panel():
            board.box(left, top, right, bottom, 18, colors.card)
            board.words(left + u(22), top + u(33), self.say("Gemerkt", "Saved"), 20, colors.text, True)
            if not self.saved_rows:
                lines, size = board.lines(self.say("Noch nichts gemerkt.", "Nothing saved yet."), u(250), (15, 14), False)
                board.block(left + u(22), top + u(76), lines, size, colors.text)
                lines, size = board.lines(self.say("Mit „Merken“ legst du eine Suche hier ab.",
                                                   "“Save” puts a search here."), u(256), (14, 13), False)
                board.block(left + u(22), top + u(98) + u(9) * (len(lines) - 1), lines, size, colors.muted)
        board.part("saved", panel)
        area, count = (top + u(58), bottom - u(14)), len(self.saved_rows)
        shown = max(1, int((area[1] - area[0] + u(10)) // u(128)))
        high = (area[1] - area[0] + u(10)) / shown - u(10)
        first = self.first("saved", shown, count)
        titles = [search.title(self.language) for _record, search in self.saved_rows]
        for place in range(first, min(count, first + shown)):
            y = area[0] + (place - first) * (high + u(10))
            box = left + u(14), y, right - u(14), y + high
            board.part(f"saved:{place}", partial(self.draw_card, box, place, titles.count(titles[place]) > 1))
        board.part("saved-bar", lambda: board.thumb(right - u(10), *area, shown, first, count))
        board.lanes.append(((left, top, right, bottom), partial(self.scroll, "saved", shown, count)))

    CARD_STEPS = {"template": 23, "asked": 17, "price": 23}  # the height of a line below the name of a saved search

    def draw_card(self, box, place, twice):
        """A saved search. twice: another one has the same name, so it says its template as well."""
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        record, search = self.saved_rows[place]
        key, drop = f"saved:{place}", f"forget:{place}"
        ground = colors.lit if board.is_hot(key) else colors.field
        board.box(*box, 14, ground)
        middle, room = (top + bottom) / 2, right - left - u(92 + 36)
        self.pictures(search.exact_base or search.record["art"], left + u(46), middle, u(66), min(u(96), bottom - top - u(20)))
        lines, size = board.lines(search.title(self.language), room, (15.5, 14.5, 13.5), True)
        limited = bool(search.unit and search.most)
        named = [("template", search.template_name(self.language))] * bool(twice and search.template and not search.plain)
        price = [("price", "")] * (limited or search.snipe)
        rows = self.asked_rows(search, room, bottom - top - u(8) - u(19) * len(lines) - u(23) * len(named + price))
        more = [*named, *(("asked", row) for row in rows), *price]
        height = u(19) * len(lines) + sum(u(self.CARD_STEPS[kind]) for kind, _text in more)
        y = middle - height / 2 + u(9.5) * len(lines)
        board.block(left + u(92), y, lines, size, colors.text, True)
        y += u(9.5) * len(lines) + u(13)
        for kind, text in more:
            if kind != "price":
                name, small = board.lines(text, room, (14, 13) if kind == "template" else (13, 12), False, 1)
                board.words(left + u(92), y, name[0], small, colors.muted)
            else:
                at = left + u(92)
                if search.snipe:
                    board.sign("aim", at + u(9), y, 17, colors.muted)
                    at += u(26)
                if limited:
                    at += board.words(at, y, f"{self.say('bis', 'up to')} {search.most}", 15, colors.muted) + u(8)
                    self.coin(search.unit, at + u(9), y, 19)
            y += u(self.CARD_STEPS[kind])
        board.spot(box, key, partial(self.reopen, search), partial(self.saved_tip, search))
        cross = right - u(36), middle - u(18), right - u(4), middle + u(18)
        self.cross(drop, cross, ground, partial(self.forget, record),
                   lambda: (self.say("Entfernen", "Remove"),
                            self.say("Klick: Diese Suche nicht mehr merken.", "Click: no longer keep this search.")))

    def asked_words(self, search):
        """The rarity of a saved search where it is not the usual one, and what it wants of the item itself."""
        return [self.word(RARITY_NAMES[search.rarity])] * (search.rarity != search.rarities[0]) + search.asked(self.language)

    def asked_rows(self, search, room, high):
        """asked_words in rows that fit into the card; the tooltip has what is left out."""
        rows = []
        for word in self.asked_words(search):
            joined = f"{rows[-1]}, {word}" if rows else word
            if rows and self.board.wide(joined, 13) > room:
                rows.append(word)
            else:
                rows[-1:] = [joined]
        most = max(1, int(high // self.u(self.CARD_STEPS["asked"])))
        return rows if len(rows) <= most else [*rows[:most - 1], rows[most - 1] + " …"]

    def cross(self, key, box, ground, command, tip, color=None):
        """The small × of a row."""
        board, x, y = self.board, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        hot = board.is_hot(key)
        if hot:
            board.disc(x, y, 24, self.colors.press, over=ground)
        board.sign("close", x, y, self.CROSS_SIGN, self.colors.text if hot else color or self.colors.muted)
        board.spot(box, key, command, tip)

    def draw_search(self, width, height):
        u, board = self.u, self.board
        top, bottom, right = u(16), height - u(18), width - u(18)
        self.slim = self.open_left or self.choosing
        if self.slim:
            left = u(466) + max(0, width - u(1180)) * .4
            if self.adding is not None:
                self.draw_offers(u(18), top, u(18) + left, bottom)
            else:
                self.draw_tiles(u(18), top, u(18) + left, bottom)
            self.draw_main(u(34) + left, top, right, bottom)
        else:
            self.draw_rail(u(18), top, bottom)
            self.draw_main(u(120), top, right - u(296 + 16), bottom)
            if self.adding is not None:
                self.draw_offers(right - u(296), top, right, bottom)
            else:
                self.draw_side(right - u(296), top, right, bottom)
        if self.menu:
            self.draw_menu(width, height)

    # The left: rail and tiles -----------------------------------------------------------------------------------------

    def draw_rail(self, left, top, bottom):
        """The narrow list of bases: whole tiles only, the wheel moves it by one."""
        board, u, entries = self.board, self.u, self.data.slots[self.slot]["rail"]
        board.part("back", lambda: self.round_button(
            "back", (left, top, left + u(39), top + u(38)), "left", self.back, self.back_tip))
        board.part("fold", lambda: self.round_button(
            "fold", (left + u(47), top, left + u(86), top + u(38)), "unfold", self.toggle_left, lambda: (
                self.say("Liste ausklappen", "Open the list"),
                self.say("Zeigt links alle zur Auswahl, groß und mit Namen.", "Shows all of them at the left, large and named."))))
        area, gap, count = (top + u(48), bottom), u(8), len(entries)
        shown = min(count, max(1, int((area[1] - area[0] + gap) // u(85))))
        high = min(u(146), (area[1] - area[0] + gap) / shown - gap)
        first = self.first("rail", shown, count, entries.index(self.search.entry))
        for place in range(first, first + shown):
            y = area[0] + (place - first) * (high + gap)
            board.part(f"rail:{entries[place]}", partial(
                self.draw_rail_tile, (left, y, left + u(86), y + high), entries[place]))
        board.part("rail-bar", lambda: board.thumb(left + u(91), *area, shown, first, count))
        board.lanes.append(((0, top, left + u(100), bottom), partial(self.scroll, "rail", shown, count)))

    def draw_rail_tile(self, box, entry):
        board, u, colors, record, key = self.board, self.u, self.colors, self.data.rail[entry], f"rail:{entry}"
        left, top, right, bottom = box
        chosen, hot = entry == self.search.entry, board.is_hot(key)
        board.box(*box, 14, (colors.chosen_lit if hot else colors.chosen) if chosen else colors.lit if hot else colors.card)
        label, size = board.lines(self.data.name(record, self.language, "label"), right - left - u(5), (13, 12.5, 12, 11.5, 11, 10.5),
                                  True)
        text = u(16.5 * len(label))
        board.block((left + right) / 2, bottom - u(6) - u(7.5) * len(label), label, size,
                    colors.text if chosen else colors.quiet, True, "center")
        art = record["art"] if isinstance(record["art"], str) else record["art"][:2]
        room = bottom - top - text - u(24 if bottom - top >= u(100) else 10 if len(label) < 2 else 5)
        self.pictures(art, (left + right) / 2, top + (bottom - top - text) / 2 + u(1), u(66 if isinstance(art, str) else 76), room)
        board.spot(box, key, partial(self.pick_entry, entry), partial(entry_tip, self.data, entry, self.language))

    def draw_tiles(self, left, top, right, bottom):
        """The open left side: every kind or base with its full name, or the bases of the chosen kind."""
        board, u, colors = self.board, self.u, self.colors
        if self.choosing:
            question = self.say("Welche Basis?", "Which base?")
        else:
            question = self.word(QUESTIONS.get(self.slot, ("Was genau?", "Was genau?", "Which one?")))

        def head():
            self.round_button("back", (left, top, left + u(36), top + u(36)), "left",
                              self.stop_choosing if self.choosing else self.back, self.back_tip)
            board.words(left + u(50), top + u(18), question, 22, colors.text, True)
            if not self.choosing:
                self.round_button("fold", (right - u(36), top, right, top + u(36)), "fold", self.toggle_left, lambda: (
                    self.say("Liste einklappen", "Fold the list"),
                    self.say("Macht die Auswahl links schmal und den Mods Platz.", "Makes the choice at the left narrow, "
                             "with more room for the mods.")))
        board.part("tiles", head)
        area = top + u(52), bottom
        if self.choosing:
            self.draw_bases(left, right, area)
            return
        entries = self.data.slots[self.slot]["rail"]
        if len(entries) <= FEW:
            rows = max(3, (len(entries) + 1) // 2)
            columns, places = self.tracks(left, right, (1, 1), 12), self.tracks(*area, (1,) * rows, 12)
            for index, entry in enumerate(entries):
                (x0, x1), (y0, y1) = columns[index % 2], places[index // 2]
                if index % 2 == 0 and index + 1 == len(entries) and index:
                    x1 = right
                board.part(f"tile:{entry}", partial(self.draw_kind, (x0, y0, x1, y1), entry))
            return
        # "Any" is as wide as two.
        any_first = isinstance(self.data.rail[entries[0]]["art"], list)
        self.grid(f"tiles:{self.slot}", left, right, area, 3, 2 if any_first else 1, len(entries),
                  entries.index(self.search.entry), lambda index, box: (f"tile:{entries[index]}", partial(
                      self.draw_entry, box, entries[index])))

    def grid(self, name, left, right, area, across, lead, count, chosen, tile):
        """Tiles in rows of `across`, the first as wide as `lead`; the wheel moves them by a row. tile(index, box):
        (name of the part, what draws it)."""
        board, u, gap = self.board, self.u, self.u(10)
        rows = -(-(count + lead - 1) // across)
        shown = max(1, int((area[1] - area[0] + gap) // u(118)))
        high = (area[1] - area[0] + gap) / shown - gap
        if rows > shown:
            right -= u(14)
        place = chosen + lead - 1 if chosen else 0
        first = self.first(name, shown, rows, place // across)
        columns = self.tracks(left, right, (1,) * across, 10)
        for row in range(first, min(rows, first + shown)):
            y = area[0] + (row - first) * (high + gap)
            for column in range(across):
                index = row * across + column - (lead - 1)
                if row == 0 and column < lead:
                    if column:
                        continue
                    index = 0
                if index >= count:
                    continue
                end = columns[lead - 1][1] if index == 0 else columns[column][1]
                board.part(*tile(index, (columns[column][0], y, end, y + high)))
        board.part("tiles-bar", lambda: board.thumb(right + u(9), *area, shown, first, rows))
        board.lanes.append(((0, area[0] - u(60), right + u(15), area[1] + u(10)), partial(self.scroll, name, shown, rows)))

    def tile(self, key, box, chosen, names, title, below, command, tip, spread=False):
        """One tile of the grid: the picture above its name; spread: three pictures beside it."""
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        hot = board.is_hot(key)
        board.box(*box, 14, (colors.chosen_lit if hot else colors.chosen) if chosen else colors.lit if hot else colors.card)
        soft = colors.chosen_sub if chosen else colors.muted
        middle = (top + bottom) / 2
        if spread:
            wide = (right - left) * .56
            for place, name in enumerate(names[:3]):
                self.base_picture(name, left + u(10) + wide * (place + .5) / 3, middle, wide / 3 - u(8), u(68))
            at, room = left + wide + u(18), right - left - wide - u(26)
            lines, size = board.lines(title, room, (17, 16, 15), True, 1)
            board.words(at, middle - u(10), lines[0], size, colors.text, True)
            lines, size = board.lines(below, room, (14, 13, 12), False, 1)
            board.words(at, middle + u(10), lines[0], size, soft)
        else:
            room = right - left - u(10)
            (name, size), step = board.lines(title, room, (14, 13.5, 13, 12.5, 12), True), u(17)
            if name[-1].endswith("…") or name[0].endswith("…"):  # "Runengeschmiedete Kommandanten-Panzerhandschuhe"
                (name, size), step = board.lines(title, room, (12.5, 12), True, 3), u(15.5)
            note, small = board.lines(below, room, (13, 12.5, 12, 11.5), False) if below else ([], 13)
            text = step * len(name) + u(17 if len(note) < 2 else 15) * len(note)
            art = bottom - top - text - u(20)
            self.pictures(names, (left + right) / 2, top + u(10) + art / 2, min(room, u(84)), min(art, u(74)))
            y = bottom - u(8) - text
            board.block((left + right) / 2, y + step / 2 * len(name), name, size, colors.text, True, "center")
            if note:
                board.block((left + right) / 2, bottom - u(8) - u(7.5 if len(note) > 1 else 8.5) * len(note), note, small, soft,
                            False, "center")
        board.spot(box, key, command, tip)

    def draw_entry(self, box, entry):
        record, language = self.data.rail[entry], self.language
        base = record.get("base")
        if isinstance(record["art"], list):
            title, below = self.data.name(record, language, "label"), self.all_bases(len(self.data.slots[self.slot]["rail"]) - 1)
        else:
            title = self.data.name(record, language, "title")
            below = self.data.name(self.data.bases[base], language, "note") if base and self.data.bases[base].get("note") else ""
        self.tile(f"tile:{entry}", box, entry == self.search.entry, record["art"], title, below, partial(self.pick_entry, entry),
                  partial(entry_tip, self.data, entry, language), isinstance(record["art"], list))

    def all_bases(self, count):
        return self.say(f"Alle {count} Basen", f"All {count} bases")

    def draw_kind(self, box, entry):
        """A large tile: a kind of armour or shield, a flask."""
        board, u, colors, record, key = self.board, self.u, self.colors, self.data.rail[entry], f"tile:{entry}"
        left, top, right, bottom = box
        chosen, hot = entry == self.search.entry, board.is_hot(key)
        board.box(*box, 16, (colors.chosen_lit if hot else colors.chosen) if chosen else colors.lit if hot else colors.card)
        self.pictures(record["art"], (left + right) / 2, (top + u(12) + bottom - u(40)) / 2, u(KIND_SIZE[0]),
                      min(u(KIND_SIZE[1]), bottom - top - u(52)))
        title = self.data.name(record, self.language, "wide" if record.get("wide") else "title")
        label, size = board.lines(title, right - left - u(16), (16, 15, 14, 13), True, 1)
        board.words((left + right) / 2, bottom - u(25), label[0], size, colors.text, True, "center")
        board.spot(box, key, partial(self.pick_entry, entry), partial(entry_tip, self.data, entry, self.language))

    def draw_bases(self, left, right, area):
        names, language = self.search.record["bases"], self.language

        def tile(index, box):
            if not index:
                return "base:", partial(self.tile, "base:", box, not self.search.base, names[:3], self.say("Egal", "Any"),
                                        self.all_bases(len(names)), partial(self.pick_base, ""), lambda: (
                                            self.say("Egal", "Any"), self.say(
                                                "Klick: Welche Basis es ist, spielt keine Rolle.",
                                                "Click: any base will do.")), True)
            name = names[index - 1]
            level = self.data.bases[name].get("level") or 0
            return f"base:{name}", partial(
                self.tile, f"base:{name}", box, name == self.search.base, name, self.data.name(self.data.bases[name], language),
                self.say(f"ab Level {level}", f"from level {level}") if level > 1 else self.say("ab Level 1", "from level 1"),
                partial(self.pick_base, name), partial(base_tip, self.data, name, language))
        chosen = names.index(self.search.base) + 1 if self.search.base else 0
        # The German names are longer ("Runengeschmiedete …"): fewer beside each other.
        across = 3 if language == "de" else 4
        self.grid(f"bases:{self.search.entry}", left, right, area, across, across - 1, len(names) + 1, chosen, tile)

    # The middle: base, template, modifiers ------------------------------------------------------------------------------

    def draw_main(self, left, top, right, bottom):
        board, u, colors, search, slim = self.board, self.u, self.colors, self.search, self.slim
        inner = left + u(20), right - u(20)
        board.part("main", lambda: board.box(left, top, right, bottom, 18, colors.card))
        actions = []

        def buttons():
            actions.append(self.draw_actions(inner[1], top + u(34)))
        board.part("actions", buttons)

        def title():
            self.pictures(search.exact_base or search.record["art"], left + u(58), top + u(58), *map(u, HEAD_SIZE))
            room = actions[0] - u(16) - left - u(114)
            lines, size = board.lines(search.title(self.language), room, (24, 22, 20, 19, 18, 17), True, 1)
            if self.board.wide(search.title(self.language), 17, True) > room:
                lines, size = board.lines(search.title(self.language), room, (17, 16, 15, 14), True)
            board.block(left + u(114), top + u(39), lines, size, colors.text, True)
        board.part("title", title)
        self.draw_pills(left + u(114), inner[1], top + u(76.7))
        self.draw_rarities(*inner, top + u(130))
        below = top + u(RARITY_ROW)  # top stays: the parts draw themselves again
        if search.plain:
            self.draw_wishes(*inner, below + u(128))
            if slim:
                self.draw_foot(*inner, bottom)
            return
        head, rows = below + u(126 if slim else 128), below + u(150 if slim else 152)
        end = bottom - u(196) if slim else bottom - u(20)
        gap = u(18 if slim else 20)
        middle = (inner[0] + inner[1]) / 2
        for side, x0, x1 in ((PREFIX, inner[0], middle - gap / 2), (SUFFIX, middle + gap / 2, inner[1])):
            self.draw_column(side, x0, x1, head, rows, end, u(38 if slim else 42))
        if slim:
            self.draw_foot(inner[0], inner[1], bottom)

    def draw_actions(self, right, y):
        """"Mods leeren" and "Merken"; returns their left end."""
        board, u, colors, search = self.board, self.u, self.colors, self.search
        names, saved = (self.say("Merken", "Save"), self.say("Gemerkt", "Saved")), self.is_saved()
        wide = max(self.pill_width([(name, True)], 1) for name in names)
        left, _ = self.pill("save", right, y, [("check" if saved else "bookmark", 14, colors.text),
                                              (names[saved], colors.text, True)],
                            self.toggle_saved, lambda: (names[saved], self.say(
                                "Diese Suche liegt auf der Startseite. Klick: wieder entfernen.",
                                "This search is on the start page. Click: remove it.") if saved else self.say(
                                "Klick: Legt die ganze Suche auf die Startseite, zum schnellen Wiederöffnen.",
                                "Click: puts the whole search on the start page, to open it again quickly.")),
                            end="right", wide=wide)
        if search.plain:
            return left
        text, filled = self.say("Mods leeren", "Clear mods"), any(search.picks(side) for side in SIDES)
        width = board.wide(text, 14, True)
        x = left - u(20) - width
        hot = board.is_hot("clear")
        board.words(x, y, text, 14, colors.text if hot else colors.muted if filled else colors.dim, True)
        board.spot((x - u(6), y - u(16), x + width + u(6), y + u(16)), "clear", self.clear if filled else None, lambda: (
            text, self.say("Klick: Nimmt alle gewählten Mods heraus. „Ohne“ und der Preis bleiben.",
                           "Click: takes out every chosen mod. “Without” and the price stay.") if filled else
            self.say("Es ist kein Mod gewählt.", "No mod is chosen.")))
        return x

    def draw_pills(self, left, right, y):
        """Base, template and the totals in one row."""
        board, u, colors, search, record = self.board, self.u, self.colors, self.search, self.search.record
        x, templates, totals = left, record.get("templates") or (), search.totals
        if search.plain:
            templates = totals = ()
        text = self.say("Andere Basis", "Other base") if search.base else self.say("Basis egal", "Any base")
        choice, label = len(record.get("bases") or ()) > 1, self.say("Vorlage", "Template")
        name = search.template_name(self.language) or self.say("wählen", "pick one")
        # Too much for the row: the word "Vorlage" goes first, then some of the air, then the letters get smaller, the share
        # says "ab 80 %" only and the totals lose their "ab".
        for named, whole, pad, gap, size in (
                (True, True, 14, 8, 14), (False, True, 14, 8, 14), (False, True, 11, 6, 14), (False, True, 11, 6, 13),
                (False, True, 10, 5, 12), (False, False, 10, 5, 12), (False, False, 10, 5, 11.5), (False, False, 9, 4, 11)):
            chips = [(f"total:{key}", partial(self.draw_total, key, least), self.total_width(key, least, pad, size))
                     for key, least in totals]
            if search.share is not None and not search.plain:
                chips.insert(0, ("share", partial(self.draw_share, whole), self.share_width(whole, pad, size)))
            full = sum(wide for _name, _draw, wide in chips) + u(gap) * (len(chips) - 1)
            full += self.pill_width([(text, True)], 1, pad, size) + u(gap) if choice else 0
            full += self.pill_width([*[(label, False)] * named, (name, True)], 1, pad, size) + u(gap) if templates else 0
            if full <= right - left:
                break
        room = right - left - full
        if choice:
            board.part("base", lambda x=x: self.pill(
                "base", x, y, [(text, colors.text, True), ("right", 14, colors.text)], self.choose_base,
                lambda: (text, self.say("Klick: Zeigt alle Basen, zum Festlegen oder für „Egal“.",
                                        "Click: shows all bases, to pick one or leave it open."))
                , fill=colors.lit if self.choosing else None, pad=pad, size=size))
            x += self.pill_width([(text, True)], 1, pad, size) + u(gap)
        if templates:
            shown = name if room >= 0 else board.lines(name, board.wide(name, size, True) + room, (size,), True, 1)[0][0]
            place, words = x, [(label, colors.muted, False)] * named
            self.menu_at = place, y + u(22)
            board.part("template", lambda: self.pill(
                "template", place, y, [*words, (shown, colors.text, True), ("down", 14, colors.text)],
                self.toggle_menu, partial(self.menu_tip, name), fill=colors.lit if self.menu else None, pad=pad, size=size))
            x += self.pill_width([*[(label, False)] * named, (shown, True)], 1, pad, size) + u(gap)
        elif not search.plain and not any(search.picks(side) for side in SIDES):
            place = x
            board.part("template", lambda: board.words(place + u(4), y, board.lines(self.say(
                "Mit „+ Mod“ nimmst du dazu, was drauf sein soll.", "Add what should be on it with “+ Mod”."),
                right - place - u(4), (14, 13, 12), False, 1)[0][0], 14, colors.muted))
        for name, draw, wide in chips:
            board.part(name, partial(draw, x, y, wide, pad, size))
            x += wide + u(gap)

    def total_parts(self, key, least):
        german, english = TOTAL_NAMES.get(key, (key, key))
        name = {"ar": "AR", "ev": "EV", "es": "ES", "dps": "DPS", "pdps": "pDPS"}.get(key) or (
            self.say("Krit", "Crit") if key == "crit" else german if self.language == "de" else english)
        return self.say("ab", "from"), number_text(least, self.language) + ("%" if key == "crit" else ""), name

    def total_width(self, key, least, pad, size):
        return self.chip_width(self.total_parts(key, least), pad, size)

    def draw_total(self, key, least, x, y, wide, pad, size):
        """The chip of a total: what the whole item has to reach."""
        self.draw_chip(f"total:{key}", ("total", key), self.total_parts(key, least), x, y, wide, pad, size,
                       partial(self.search.total_tip, key, self.language), partial(self.drop_total, key),
                       self.say("Klick: Dieser Gesamtwert ist egal.", "Click: this total does not matter."))

    def share_parts(self, whole=True):
        """"ab 80 % deines Items", or without the last words where the row is short."""
        number = number_text(self.search.share or 0, self.language) + self.say(" %", "%")
        return self.say("ab", "from"), number, self.say("deines Items", "of your item") if whole else ""

    def share_width(self, whole, pad, size):
        return self.chip_width(self.share_parts(whole), pad, max(size, self.CHIP_BEFORE))

    def draw_share(self, whole, x, y, wide, pad, size):
        """The chip that compares every listing with the player's own item; it only counts with Weighted Sum."""
        self.draw_chip("share", ("share",), self.share_parts(whole), x, y, wide, pad, max(size, self.CHIP_BEFORE),
                       partial(self.search.share_tip, self.language), self.drop_share,
                       self.say("Klick: Wie stark dein Item ist, spielt keine Rolle.",
                                "Click: how strong your item is does not matter."), self.search.kind != WEIGHTED)

    def chip_width(self, parts, pad, size):
        """The room of draw_chip(): (words before the number, the number, words behind it)."""
        board, u = self.board, self.u
        before, number, name = parts
        width = max(board.wide(number, size, True), u(self.CHIP_NUMBER)) + u(pad + self.CHIP_CROSS)
        width += board.wide(name, size) + u(self.CHIP_GAP) if name else 0
        return width + (board.wide(before, size) + u(self.CHIP_GAP) if size >= self.CHIP_BEFORE else 0)

    def draw_chip(self, spot, what, parts, x, y, wide, pad, size, tip, drop, drop_text, dim=False, high=None):
        """A chip with a number: a click changes it, the × switches it off."""
        board, u, colors, half = self.board, self.u, self.colors, (high or self.CHIP_HIGH) / 2
        before, number, name = parts
        ground, soft = colors.lit if board.is_hot(spot) else colors.field, colors.dim if dim else colors.muted
        box = x, y - u(half), x + wide, y + u(half)
        board.box(*box, half, ground)
        at = x + u(pad)
        if size >= self.CHIP_BEFORE:
            at += board.words(at, y, before, size, soft) + u(self.CHIP_GAP)
        room, field = max(board.wide(number, size, True), u(self.CHIP_NUMBER)), 0
        if self.editing == what:
            field = max(room + u(6), u(38))  # four digits, also where the number had less
            self.fields_at["edit"] = at - u(3), y - u(half - 3), field, u(2 * half - 6), size, colors.dark
        else:
            board.words(at + room / 2, y, number, size, colors.dim if dim else colors.text, True, "center")
        at += room + u(self.CHIP_GAP)
        if name and field <= room + u(3 + self.CHIP_GAP):
            board.words(at, y, name, size, soft)
        board.spot(box, spot, partial(self.edit, *what), tip)
        head, _, key = spot.partition(":")
        self.cross(f"{head}-off{':' * bool(key)}{key}", (x + wide - u(27), y - u(half), x + wide - u(3), y + u(half)), ground, drop,
                   lambda: (self.say("Abschalten", "Switch off"), drop_text))

    # Rare, Magic or Normal, and what a white base is chosen by

    def draw_rarities(self, left, right, y):
        """What the item is, and at the right its least item level."""
        board, u, search = self.board, self.u, self.search
        names = [self.word(RARITY_NAMES[rarity]) for rarity in search.rarities]
        wide = max(board.wide(name, 14, True) for name in names) + u(36)
        for place, (rarity, name) in enumerate(zip(search.rarities, names)):
            x, key = left + place * (wide + u(6)), f"rarity:{rarity}"
            board.part(key, partial(self.draw_choice, key, (x, y - u(17), x + wide, y + u(17)), name, 14, rarity == search.rarity,
                                    partial(self.pick_rarity, rarity), partial(self.rarity_tip, rarity)))
        if not search.plain:
            board.part("level", partial(self.draw_level, right, y))

    def draw_choice(self, key, box, text, size, on, command, tip):
        """One of several buttons of which one is chosen."""
        board, u, colors, hot = self.board, self.u, self.colors, self.board.is_hot(key)
        board.box(*box, 12, (colors.chosen_lit if hot else colors.chosen) if on else colors.lit if hot else colors.field)
        shown, size = board.lines(text, box[2] - box[0] - u(10), (size, size - 1, size - 2, size - 3), True, 1)
        board.words((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, shown[0], size, colors.text, True, "center")
        board.spot(box, key, command, tip)

    def rarity_tip(self, rarity):
        name = self.word(RARITY_NAMES[rarity])
        if rarity == NORMAL:
            return name, self.say("Klick: Eine weiße Basis ohne Mods, zum Craften.", "Click: a white base without mods, to craft on.")
        prefixes, suffixes = (1, 1) if rarity == MAGIC else self.data.caps(self.search.entry, self.search.base)
        return name, self.say(
            f"Klick: Höchstens {prefixes} {'Präfix' if prefixes == 1 else 'Präfixe'} und {suffixes} "
            f"{'Suffix' if suffixes == 1 else 'Suffixe'}.",
            f"Click: at most {prefixes} prefix{'es' * (prefixes > 1)} and {suffixes} suffix{'es' * (suffixes > 1)}.")

    def draw_level(self, right, y):
        """The least item level as a chip at the right end of the row."""
        level, colors = self.search.level, self.colors
        if level is None and self.editing != ("level",):
            self.pill("level", right, y, [(self.say("Gegenstandsstufe egal", "Any item level"), colors.text, True)],
                      partial(self.edit, "level"), self.level_tip, end="right", high=34)
            return
        parts = self.say("ab", "from"), str(level or ""), self.say("Gegenstandsstufe", "item level")
        wide = self.chip_width(parts, 14, 14)
        self.draw_chip("level", ("level",), parts, right - wide, y, wide, 14, 14, self.level_tip, partial(self.ask, "level", None),
                       self.say("Klick: Die Gegenstandsstufe ist egal.", "Click: the item level does not matter."), high=34)

    def level_tip(self):
        title, text = self.search.level_tip(self.search.level, self.language)
        return title, text + "\n" + self.say("Klick: Zahl eintippen.", "Click: type a number.")

    def draw_wishes(self, left, right, top):
        """A white base: a row for the item level, the rune sockets and the quality."""
        board, u, search = self.board, self.u, self.search
        names = {"level": self.say("Gegenstandsstufe", "Item level")}
        if search.most_sockets:
            names["sockets"] = self.say("Runenplätze", "Rune sockets")
        if search.refined:
            names["quality"] = self.say("Qualität", "Quality")
        columns = self.tracks(left + u(150), right, (1,) * 5, 8)
        for place, (what, name) in enumerate(names.items()):
            y = top + u(24 + 64 * place)
            board.part(f"{what}-name", partial(self.draw_wish_name, what, name, left, y))
            choices = FLASK_LEVELS if what == "level" and search.slot in ("flask", "charm") else CHOICES[what]
            choices = [least for least in choices if what != "sockets" or least <= search.most_sockets]
            asked = search.least_sockets if what == "sockets" else getattr(search, what)
            for (x0, x1), least in zip(columns, (None, *choices)):
                key = f"{what}:{least or 0}"
                text = self.say("Egal", "Any") if least is None else self.wish_text(what, least)
                board.part(key, partial(self.draw_choice, key, (x0, y - u(23), x1, y + u(23)), text, 15, (asked or None) == least,
                                        partial(self.ask, what, least), partial(self.wish_tip, what, least)))
            if what != "sockets":
                board.part(f"{what}-own", partial(self.draw_own_wish, what, (columns[len(choices) + 1][0], y - u(23), right, y + u(23)),
                                                  asked if asked not in (None, *choices) else None))

    def draw_wish_name(self, what, name, left, y):
        board, u = self.board, self.u
        shown, size = board.lines(name, u(144), (17, 16, 15, 14, 13), True, 1)
        width = board.words(left, y, shown[0], size, self.colors.text, True)
        board.spot((left, y - u(14), left + width, y + u(14)), f"{what}-name", None, partial(self.wish_tip, what, None, False))

    def wish_text(self, what, least):
        """"ab 82", "ab 20 %"."""
        return self.say(f"ab {least}" + " %" * (what == "quality"), f"{least}" + "%" * (what == "quality") + "+")

    def wish_tip(self, what, least, click=True):
        """click: it is a button, not only the name of the row."""
        say, search = self.say, self.search
        if what == "level":
            title, text = search.level_tip(least, self.language)
            lines, act = [text], say(f"Klick: Nur Basen ab {least}.", f"Click: only bases from {least} on.")
        elif what == "sockets":
            title, lines = say("Runenplätze", "Rune sockets"), [say("Belegte und freie zählen gleich.", "Used and free ones count alike.")]
            if least and least == search.most_sockets:
                lines.append(self.word((f"{least} hat nur eine außergewöhnliche Basis.", f"{least} hat nur eine Exceptional Base.",
                                        f"Only an Exceptional base has {least}.") if search.uncorrupted else (
                    f"{least} hat nur eine außergewöhnliche oder verderbte Basis.",
                    f"{least} hat nur eine Exceptional oder Corrupted Base.", f"Only an Exceptional or a corrupted base has {least}.")))
            act = say(f"Klick: Nur Basen mit mindestens {least}.", f"Click: only bases with at least {least}.")
        else:
            title, lines = say("Qualität", "Quality"), [say("Bessere Qualität hebt die Grundwerte.", "More quality raises the base's own values.")]
            act = say(f"Klick: Nur Basen mit mindestens {least} %.", f"Click: only bases with at least {least}%.")
        if least and what != "level":
            title += f" {self.wish_text(what, least)}"
        if click:
            lines.append(act if least else say("Klick: Jede ist recht.", "Click: any will do."))
        return title, "\n".join(lines)

    def draw_own_wish(self, what, box, own):
        """The field for another number than those beside it. own: such a number."""
        board, u, colors, key = self.board, self.u, self.colors, f"{what}-own"
        left, top, right, bottom = box
        y, hot = (top + bottom) / 2, board.is_hot(key)
        if self.editing == (what,):
            board.box(*box, 12, colors.dark)
            self.fields_at["edit"] = left + u(10), y - u(14), right - left - u(20), u(28), 15, colors.dark
        elif own:
            board.box(*box, 12, colors.chosen_lit if hot else colors.chosen)
            board.words((left + right) / 2, y, self.wish_text(what, own), 15, colors.text, True, "center")
        else:
            board.box(*box, 12, colors.dark)
            shown, size = board.lines(self.say("eigene Zahl", "your number"), right - left - u(18), (14, 13, 12, 11), False, 1)
            board.words(left + u(12), y, shown[0], size, colors.text if hot else colors.muted)
        board.spot(box, key, partial(self.edit, what), lambda: (
            self.wish_tip(what, own, False)[0], self.say("Klick: eine andere Zahl eintippen.", "Click: type another number.")))

    # The columns

    def lines_of(self, side):
        """What stands in the column from top to bottom: the ids of the modifiers, None for the line that counts. While
        the pointer is in the column a row stays where it was (hold)."""
        picks = [pick.mod for pick in self.search.rows(side)]
        if side in self.held:
            kept = [mod for mod in self.held[side] if mod is None or mod in picks]
            return [*kept, *(mod for mod in picks if mod not in kept)]
        musts = len(self.search.musts(side))
        return [*picks[:musts], *((None,) if len(picks) > musts else ()), *picks[musts:]]

    def draw_column(self, side, left, right, head, top, bottom, high):
        board, u, colors, search = self.board, self.u, self.colors, self.search
        gap, lines = u(6), self.lines_of(side)
        board.zones[side] = left, head - u(20), right + u(9), bottom + u(6)
        board.part(f"{side}-head", partial(self.draw_column_head, side, left, right, head))
        if not lines:
            # Weighted Sum has nothing to add up yet: said once, not only in the tooltip of the main button.
            empty = side == PREFIX and search.note(self.language) or self.say("Noch kein Mod gewählt", "No mod chosen yet")
            words, size = board.lines(empty, right - left - u(4), (14, 13, 12), False)
            board.part(f"{side}-none", lambda: board.block(left + u(2), top + high / 2, words, size, colors.muted))
        shown = max(1, int((bottom - top + gap + 1) // (high + gap)))
        first = self.first(side, shown, len(lines))
        for place, mod in enumerate(lines[first:first + shown]):
            box = left, top + place * (high + gap), right, top + place * (high + gap) + high
            if mod is None:
                board.part(f"{side}-count", partial(self.draw_count, side, box))
            else:
                board.part(f"{side}:{mod}", partial(self.draw_row, side, mod, box))
        board.part(f"{side}-bar", lambda: board.thumb(
            right + u(3), top, top + min(shown, len(lines)) * (high + gap) - gap, shown, first, len(lines)))
        board.lanes.append((board.zones[side], partial(self.scroll, side, shown, len(lines))))

    def side_name(self, side):
        return self.say("Präfix", "Prefix") if side == PREFIX else self.say("Suffix", "Suffix")

    def draw_column_head(self, side, left, right, y):
        board, u, colors, search = self.board, self.u, self.colors, self.search
        name, room = self.side_name(side), search.room(side)
        width = board.words(left, y, name, self.HEAD_WORDS, colors.text, True)
        board.spot((left, y - u(14), left + width, y + u(14)), f"{side}-name", None, lambda: (
            name, self.say(f"Auf dieses Item passen höchstens {room} davon.", f"No more than {room} of them fit on this item.")))
        key = f"add:{side}"
        start, _ = self.pill(key, right, y, [("plus", 14, colors.text), ("Mod", colors.text, True)], partial(self.add_to, side),
                             lambda: (self.say("Mod dazunehmen", "Add a mod"),
                                      self.say("Klick: Zeigt alle Mods, die es hier gibt.", "Click: shows every mod there is here.")),
                             end="right", fill=colors.lit if self.adding == side else None, high=self.ADD_HIGH, pad=self.ADD_PAD)
        x = left + width + u(9)
        if gone := self.lost.get(side):
            self.lost_chip(side, x, y, start - u(8) - x, gone)
        elif self.HEAD_NOTE and search.musts(side):
            text = self.say("muss drauf sein", "has to be there")
            shown, size = board.lines(text, start - u(6) - x, (14, 13, 12), False, 1)
            board.words(x, y + u(.6), shown[0], size, colors.muted)

    def lost_chip(self, side, x, y, room, gone):
        """A quiet note where modifiers did not come along to another base."""
        board, u, colors = self.board, self.u, self.colors
        text, short = self.lost_words(len(gone))
        fits = board.wide(text, 11) <= room - u(20)
        shown, size = board.lines(text if fits else short, room - u(20), (13, 12, 11), False, 1)
        wide = board.wide(shown[0], size) + u(20)
        box = x, y - u(12), x + wide, y + u(12)
        board.box(*box, 12, colors.field)
        board.words(x + u(10), y, shown[0], size, colors.text)
        board.spot(box, f"lost:{side}", None, lambda: (text, self.lost_text(gone)))

    def lost_words(self, count):
        """(what the note says, the same where there is less room)."""
        text = self.say(f"{count} {'passt' if count == 1 else 'passen'} hier nicht", f"{count} not possible")
        return text, text

    def lost_text(self, gone):
        return self.search.lost_text(gone, self.language)

    def draw_count(self, side, box):
        """"dazu mindestens [− 1 +] von diesen 4"."""
        board, u, colors, search = self.board, self.u, self.colors, self.search
        left, top, right, bottom = box
        y, musts, others = (top + bottom) / 2, len(search.musts(side)), len(search.possible(side))
        tip = partial(search.need_tip, side, self.language)
        if not search.rest(side):
            return
        if not search.limit(side):
            text = self.say(f"{musts} Muss, mehr passt nicht drauf", f"{musts} must-haves, no more fit") if search.full(side) \
                else self.say("Passt nicht neben dein Muss", "Does not fit beside your must-have")
            shown, size = board.lines(text, right - left - u(4), (14, 13, 12), False, 1)
            board.words(left + u(2), y, shown[0], size, colors.muted)
            board.spot(box, f"need:{side}", None, tip)
            return
        need, limit = search.need(side), search.limit(side)
        # The words fit what stands above the line, so − and + stay below the pointer until it leaves the column.
        before = self.say("dazu mindestens", "plus at least") if self.lines_of(side)[0] is not None else \
            self.say("mindestens", "at least")
        after = self.say(f"von diesen {others}", f"of these {others}")
        size = next((size for size in (14, 13.5, 13, 12.5, 12)
                     if board.wide(before, size) + board.wide(after, size) + u(84 + 22) <= right - left), 11.5)
        x = left + u(2) + board.words(left + u(2), y, before, size, colors.muted) + u(9)
        ends = x, x + u(84)
        board.box(ends[0], y - u(16), ends[1], y + u(16), 16, colors.step)
        for sign, at, change, free in (("minus", ends[0] + u(16), -1, need > 0), ("plus", ends[1] - u(16), 1, need < limit)):
            key = f"{sign}:{side}"
            if board.is_hot(key):
                board.disc(at, y, 28, colors.press, over=colors.step)
            board.sign(sign, at, y, 14, colors.text if free else colors.dim)
            board.spot((at - u(16), y - u(16), at + u(16), y + u(16)), key, partial(self.step, side, change) if free else None,
                       partial(search.need_tip, side, self.language, change))
        board.words((ends[0] + ends[1]) / 2, y, str(need), 15, colors.text, True, "center")
        board.spot((ends[0] + u(32), y - u(16), ends[1] - u(32), y + u(16)), f"need:{side}", None, tip)
        board.words(ends[1] + u(9), y, after, size, colors.muted)

    def must_size(self):
        """(width of the switch "Muss", of its text): the same in every state, so nothing moves."""
        text = self.board.wide(self.say("Muss", "Must"), 12.5, True)
        return text + self.u(28 if self.slim else 36), text

    def draw_row(self, side, mod, box):
        """A chosen modifier: its sign and name, the least roll, the switch "Muss" and the ×."""
        board, u, colors, search = self.board, self.u, self.colors, self.search
        left, top, right, bottom = box
        y, pick = (top + bottom) / 2, search.pick(side, mod)
        key, switch, drop = f"row:{side}:{mod}", f"must:{side}:{mod}", f"drop:{side}:{mod}"
        dim = not search.searched(side, mod)
        if pick.must:
            ground, ink, soft = colors.chosen_lit if board.is_hot(key) else colors.chosen, colors.text, colors.chosen_sub
        else:
            ground = colors.lit if board.is_hot(key) else colors.sunk if dim else colors.field
            ink, soft = (colors.dim, colors.dim) if dim else (colors.text, colors.muted)
        board.box(*box, 11, ground)
        self.mod_sign(mod, left + u(self.ROW_SIGN), y, dim)
        wide, text = self.must_size()
        end = right - u(28) - wide
        can_edit = search.adjustable(mod)
        room, least = end - u(8), search.least_text(side, mod, self.language)
        if self.editing == ("least", side, mod):
            field = room - u(66), y - u(14), room, y + u(14)
            board.box(*field, 8, colors.dark)
            before = board.words(field[0] + u(9), y, self.say("ab", "from"), 13, colors.muted)
            self.fields_at["edit"] = field[0] + u(9) + before + u(4), y - u(12), u(66 - 9 - 4 - 5) - before, u(24), 14, colors.dark
            room, least = field[0] - u(6), ""
        name, size, place = board.beside(self.data.mod_name(mod, self.language), room - left - u(self.ROW_TEXT),
                                         board.wide(least, 13) + u(8) if least else 0)
        rows = board.block(left + u(self.ROW_TEXT), y, name, size, ink, True)
        if least:
            board.words(room, y if place is None else rows[place], least, 13, soft, anchor="e")
        board.spot(box, key, partial(self.edit, "least", side, mod) if can_edit else None,
                   partial(search.mod_tip, side, mod, self.language))
        self.draw_must(switch, (end, y - u(12), end + wide, y + u(12)), text, side, mod, pick.must, ground)
        self.cross(drop, (right - u(28), top, right, bottom), ground, partial(self.remove, side, mod), lambda: (
            self.say("Entfernen", "Remove"), self.say("Klick: Dieser Mod wird nicht mehr gesucht.",
                                                      "Click: this mod is no longer searched.")),
                   colors.chosen_sub if pick.must else None)

    def draw_must(self, key, box, text, side, mod, on, ground):
        """The switch: light with a tick on a must, else a dark pill with an empty box in the tick's place, dimmed where a
        must cannot be."""
        board, u, colors = self.board, self.u, self.colors
        locked, hot, y = bool(self.search.obstacle(side, mod)), board.is_hot(key), (box[1] + box[3]) / 2
        fill = (colors.bright if hot else colors.text) if on else colors.press if hot else colors.step_lit if ground != \
            colors.sunk else colors.step
        board.box(*box, 12, fill, over=ground)
        ink = colors.chosen if on else colors.dim if locked else colors.text if hot else colors.muted
        start = (box[0] + box[2] - text) / 2
        if on:
            board.sign("check", start - u(2), y, 13, ink)
        else:
            board.sign("tickbox", start - u(3), y, 13, ink)
        board.words(start + u(8), y, self.say("Muss", "Must"), 12.5, ink, True)
        board.spot((box[0] - u(3), box[1] - u(6), box[2], box[3] + u(6)), key, None if locked else partial(self.toggle_must, side, mod),
                   partial(self.search.must_tip, side, mod, self.language))

    def mod_sign(self, mod, x, y, dim=False):
        sign, color = ("drop", self.colors.no_text) if mod == CORRUPTED else self.sign_of(self.data.mods[mod])
        self.board.sign(sign, x, y, self.SIGN_SIZE, self.shade(color) if dim else color)

    # Adding a modifier --------------------------------------------------------------------------------------------------

    def draw_offers(self, left, top, right, bottom):
        """The list of "+ Mod" with its search field."""
        board, u, colors, side = self.board, self.u, self.colors, self.adding
        inner = left + u(20), right - u(20)
        title = f"{self.side_name(side)} {self.say('dazu', 'to add')}" if side else self.say(
            "Darf nicht drauf sein", "Must not be there")

        def panel():
            board.box(left, top, right, bottom, 18, colors.card)
            shown, size = board.lines(title, inner[1] - inner[0] - u(40), (18, 17, 16, 15), True, 1)
            board.words(inner[0], top + u(35), shown[0], size, colors.text, True)
            self.round_button("close-list", (inner[1] - u(32), top + u(18), inner[1], top + u(50)), "close", self.close_list, lambda: (
                self.say("Schließen", "Close"), self.say("Klick: zurück. Deine Mods bleiben, wie sie sind.",
                                                         "Click: back. Your mods stay as they are.")), 13)
            field = inner[0], top + u(60), inner[1], top + u(96)
            board.box(*field, 18, colors.dark)
            board.sign("lookup", field[0] + u(24), top + u(78), 16, colors.muted)
            self.fields_at["find"] = field[0] + u(44), top + u(65), field[2] - field[0] - u(44 + 16), u(26), 15, colors.dark
        board.part("offers", panel)
        offers, area, high, gap = self.offers(), (top + u(108), bottom - u(16)), u(42), u(6)
        shown = max(1, int((area[1] - area[0] + gap) // (high + gap)))
        first = self.first("offers", shown, len(offers))
        for place, mod in enumerate(offers[first:first + shown]):
            y = area[0] + place * (high + gap)
            board.part(f"offer:{mod}", partial(self.draw_offer, (inner[0], y, inner[1], y + high), side, mod))
        if not offers:
            text = (self.say("Schon dabei", "Already chosen") if self.search.has_already(side, self.find_text.get())
                    else self.say("Nichts gefunden", "Nothing found"))
            board.part("offers-none", lambda: board.words(inner[0] + u(2), area[0] + high / 2, text, 14, colors.muted))
        board.part("offers-bar", lambda: board.thumb(
            right - u(12), area[0], area[0] + shown * (high + gap) - gap, shown, first, len(offers)))
        board.lanes.append(((left, top, right, bottom), partial(self.scroll, "offers", shown, len(offers))))

    def draw_offer(self, box, side, mod):
        board, u, colors, key = self.board, self.u, self.colors, f"offer:{mod}"
        left, top, right, bottom = box
        y, hot = (top + bottom) / 2, board.is_hot(key)
        board.box(*box, 11, colors.lit if hot else colors.field)
        self.mod_sign(mod, left + u(25), y)
        name, size = board.lines(self.search.ban_name(mod, self.language), right - left - u(46 + 36), (14.5, 14, 13.5, 13, 12.5, 12), True)
        board.block(left + u(46), y, name, size, colors.text, True)
        board.sign("plus", right - u(20), y, 14, colors.text if hot else colors.muted)
        board.spot(box, key, partial(self.take, side, mod), partial(self.search.mod_tip, side, mod, self.language))

    # The right: price, "Ohne", Snipe Mode ---------------------------------------------------------------------------------

    def draw_side(self, left, top, right, bottom):
        board, u, colors = self.board, self.u, self.colors
        inner = left + u(20), right - u(20)

        def panel():
            board.box(left, top, right, bottom, 18, colors.card)
            board.words(inner[0], top + u(35), self.say("Preis", "Price"), 18, colors.text, True)
        board.part("side", panel)
        self.draw_coins(self.tracks(*inner, (1,) * 4, 8), top + u(58), u(46))
        board.part("price", partial(self.draw_price, inner[0], top + u(112), inner[1], top + u(158)))
        self.draw_without(inner[0], inner[1], top + u(196), bottom - u(90 if self.search.plain else 166))
        if not self.search.plain:
            board.part("snipe", partial(self.draw_snipe, (inner[0], bottom - u(152), inner[1], bottom - u(86)), 16))
        board.part("go", partial(self.draw_go, (inner[0], bottom - u(74), inner[1], bottom - u(18))))

    def draw_foot(self, left, right, bottom):
        """The same in rows below the modifiers, where the left side is open."""
        board, u, colors = self.board, self.u, self.colors
        y = bottom - u(168)
        x = left + max(u(70), u(14) + max(board.wide(text, 18, True) for text in (
            self.say("Ohne", "Without"), self.say("Preis", "Price"))))
        board.part("side", lambda: (board.words(left, bottom - u(114), self.say("Preis", "Price"), 18, colors.text, True),
                                    self.without_name(left, y)))
        self.draw_chips(x, right, y)
        ends = right - u(150)
        self.draw_coins(self.tracks(x, ends - u(8), (1,) * 4, 8), bottom - u(136), u(44))
        board.part("price", partial(self.draw_price, ends, bottom - u(136), right, bottom - u(92)))
        middle = (left + right) / 2
        if not self.search.plain:
            board.part("snipe", partial(self.draw_snipe, (left, bottom - u(74), middle - u(9), bottom - u(20)), 27))
        board.part("go", partial(self.draw_go, (middle + u(9), bottom - u(74), right, bottom - u(20))))

    def draw_coins(self, columns, top, high):
        for unit, (left, right) in zip(("", *UNITS), columns):
            self.board.part(f"coin:{unit}", partial(self.draw_coin, unit, (left, top, right, top + high)))

    def draw_coin(self, unit, box):
        board, u, colors, key = self.board, self.u, self.colors, f"coin:{unit}"
        chosen, hot = self.search.unit == unit, board.is_hot(key)
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        board.box(*box, 12, (colors.chosen_lit if hot else colors.chosen) if chosen else colors.lit if hot else colors.field)
        if unit:
            self.coin(unit, x, y, self.COIN_ART)
        else:
            text, size = board.lines(self.say("Egal", "Any"), box[2] - box[0] - u(6), self.COIN_WORDS, True, 1)
            board.words(x, y, text[0], size, colors.text, True, "center")
        board.spot(box, key, partial(self.pick_unit, unit), lambda: (
            (UNITS[unit], self.say("Klick: Dein Höchstpreis zählt in dieser Währung.",
                                   "Click: your highest price counts in this currency.")) if unit else
            (self.say("Egal", "Any"), self.say("Klick: Der Preis spielt keine Rolle.", "Click: the price does not matter."))))

    def draw_price(self, left, top, right, bottom):
        board, u, colors = self.board, self.u, self.colors
        y = (top + bottom) / 2
        board.box(left, top, right, bottom, 12, colors.dark)
        width = board.words(left + u(16), y, self.say("bis", "up to"), 15, colors.muted)
        at = left + u(16) + width + u(9)
        end = self.price_note(self.price_state(), right - u(12), y)
        self.fields_at["price"] = at, y - u(15), end - at, u(30), 19, colors.dark
        board.spot((left, top, right, bottom), "price", self.type_price, self.price_tip)

    def price_note(self, state, end, y):
        """What stands at the end of the price field; returns where the number ends."""
        board, u, colors = self.board, self.u, self.colors
        if state == "alone":
            # Only listings in this currency come up: that has to be seen, not only read in a tooltip.
            self.coin(self.search.unit, end - u(11), y, 22)
            text = self.say("nur", "only")
            wide = board.wide(text, 13)
            board.words(end - u(28) - wide, y, text, 13, colors.muted)
            end -= u(34) + wide
        elif state == "wrong":
            text = self.say("keine Zahl", "no number")
            wide = board.wide(text, 13)
            board.words(end - wide, y, text, 13, colors.no_text)
            end -= wide + u(6)
        return end

    def price_state(self):
        """"alone": without Buildschmiede's prices the limit holds for this one currency; "wrong": no number."""
        search = self.search
        if not search.unit or not search.most:
            return ""
        try:
            return "alone" if "option" in price_limit(search.unit, search.most, self.rates) else ""
        except ValueError:
            return "wrong"

    def without_name(self, left, y):
        board, u = self.board, self.u
        width = board.words(left, y, self.say("Ohne", "Without"), 18, self.colors.text, True)
        board.spot((left, y - u(14), left + width, y + u(14)), "without", None, self.without_tip)
        return left + width

    def without_button(self, x, y, end="left"):
        colors = self.colors
        if self.search.plain and self.search.uncorrupted:
            return x, x  # nothing else can be left out of a base without modifiers
        return self.pill("add:", x, y, [("plus", 14, colors.text), ("Mod", colors.text, True)], partial(self.add_to, ""), self.without_tip,
                         end=end, fill=colors.lit if self.adding == "" else None)

    def without_tip(self):
        return self.say("Ohne", "Without"), self.say("Mods, die nicht drauf sein dürfen. Klick auf „+ Mod“: einen aussuchen.",
                                                     "Mods that must not be there. Click “+ Mod” to pick one.")

    def draw_without(self, left, right, top, bottom):
        """"Ohne" as rows below the price."""
        board, u, mods = self.board, self.u, self.search.bans

        def head():
            end = self.without_name(left, top + u(16))
            start, _ = self.without_button(right, top + u(16), "right")
            if gone := self.lost.get(""):
                self.lost_chip("", end + u(8), top + u(16), start - end - u(14), gone)
        board.part("without", head)
        area, high, gap = (top + u(40), bottom), u(42), u(6)
        shown = max(1, int((area[1] - area[0] + gap) // (high + gap)))
        first = self.first("without", shown, len(mods))
        for place, mod in enumerate(mods[first:first + shown]):
            y = area[0] + place * (high + gap)
            board.part(f"no:{mod}", partial(self.draw_no, mod, (left, y, right, y + high)))
        board.part("without-bar", lambda: board.thumb(right + u(7), area[0], area[0] + shown * (high + gap) - gap, shown, first, len(mods)))
        board.lanes.append(((left, top, right, bottom), partial(self.scroll, "without", shown, len(mods))))

    def draw_no(self, mod, box):
        """A modifier that must not be there, in red."""
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        y = (top + bottom) / 2
        board.box(*box, 11, colors.no)
        self.mod_sign(mod, left + u(25), y)
        name, size = board.lines(self.search.ban_name(mod, self.language), right - left - u(46 + 32), (14.5, 14, 13.5, 13, 12.5, 12), True)
        board.block(left + u(46), y, name, size, colors.no_text, True)
        board.spot(box, f"no:{mod}", None, partial(self.search.mod_tip, "", mod, self.language))
        self.cross(f"yes:{mod}", (right - u(30), top, right, bottom), colors.no, partial(self.allow, mod), self.allow_tip, colors.no_mark)

    def allow_tip(self):
        return self.say("Wieder erlauben", "Allow again"), self.say("Klick: Der Mod darf wieder drauf sein.",
                                                                    "Click: the mod may be there again.")

    def draw_chips(self, left, right, y):
        """"Ohne" as chips in one row; what does not fit there follows with the wheel."""
        board, u, colors, mods = self.board, self.u, self.colors, self.search.bans
        button = self.pill_width([("Mod", True)], 1)
        widths = [min(board.wide(self.search.ban_name(mod, self.language), 14, True) + u(40 + 32), right - left - button - u(60))
                  for mod in mods]
        first = min(self.scrolled.get("without", 0), max(0, len(mods) - 1))
        room, shown = right - left - button - u(8), first
        x = left
        while shown < len(mods) and x + widths[shown] + (u(50) if shown + 1 < len(mods) or first else 0) <= left + room:
            x += widths[shown] + u(8)
            shown += 1
        shown = max(shown, min(first + 1, len(mods)))
        x = left
        for place in range(first, shown):
            board.part(f"no:{mods[place]}", partial(self.draw_no_chip, mods[place], (x, y - u(18), x + widths[place], y + u(18))))
            x += widths[place] + u(8)
        if hidden := [mod for place, mod in enumerate(mods) if not first <= place < shown]:
            board.part("no-more", lambda x=x: self.pill("no-more", x, y, [(f"+{len(hidden)}", colors.text, True)], partial(
                self.turn_chips, len(mods)), lambda: ("\n".join(self.search.ban_name(mod, self.language) for mod in hidden),
                                                      self.say("Auch die sind ausgeschlossen. Klick: weiter.",
                                                               "These are left out as well. Click: go on.")), pad=10))
            x += self.pill_width([(f"+{len(hidden)}", True)], 0, 10) + u(8)
        place = x

        def button_part():
            _, end = self.without_button(place, y)
            if gone := self.lost.get(""):
                self.lost_chip("", end + u(8), y, right - end - u(8), gone)
        board.part("without", button_part)

    def draw_no_chip(self, mod, box):
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        y = (top + bottom) / 2
        board.box(*box, 11, colors.no)
        self.mod_sign(mod, left + u(22), y)
        name, size = board.lines(self.search.ban_name(mod, self.language), right - left - u(40 + 30), (14, 13, 12), True, 1)
        board.words(left + u(40), y, name[0], size, colors.no_text, True)
        board.spot(box, f"no:{mod}", None, partial(self.search.mod_tip, "", mod, self.language))
        self.cross(f"yes:{mod}", (right - u(30), top, right, bottom), colors.no, partial(self.allow, mod), self.allow_tip, colors.no_mark)

    def draw_snipe(self, box, radius):
        """The switch of Snipe Mode; on and without a price limit it asks for one, quietly."""
        board, u, colors, on = self.board, self.u, self.colors, self.search.snipe
        left, top, right, bottom = box
        y, hot = (top + bottom) / 2, board.is_hot("snipe")
        board.box(*box, radius, (colors.chosen_lit if hot else colors.chosen) if on else colors.lit if hot else colors.field)
        board.sign("aim", left + u(29), y, 22, colors.text if on else colors.quiet)
        ends = right - u(16)
        board.words(left + u(52), y - u(8.5), "Snipe Mode", 15, colors.text, True)
        if on and not (self.search.unit and self.search.most):
            text = self.say("Setz eine Preisgrenze", "Set a price limit")
        elif self.slim:
            text = self.say("Nur Top-Items, jeder Mod gut", "Top items only, every mod good")
        else:
            text = self.say("Jeder Mod gut", "Every mod good")
        shown, size = board.lines(text, ends - u(42 + 8) - left - u(52), (13, 12.5, 12, 11.5), False, 1)
        board.words(left + u(52), y + u(9), shown[0], size, colors.chosen_sub if on else colors.muted)
        track = ends - u(42), y - u(12), ends, y + u(12)
        board.box(*track, 12, colors.text if on else colors.off, over=None)
        board.disc(ends - u(12) if on else ends - u(30), y, 18, colors.chosen if on else colors.knob, over=colors.text if on else colors.off)
        board.spot(box, "snipe", self.toggle_snipe, self.snipe_tip)

    def draw_go(self, box):
        """The one main button."""
        board, u, colors = self.board, self.u, self.colors
        left, top, right, bottom = box
        y, text = (top + bottom) / 2, self.say("Angebote zeigen", "Show listings")
        board.box(*box, (bottom - top) / 2 / u(1), colors.sand_lit if board.is_hot("go") else colors.sand)
        shown, size = board.lines(text, right - left - u(70), self.GO_WORDS, True, 1)
        width = board.wide(shown[0], size, True)
        x = (left + right - width - u(12 + self.GO_SIGN)) / 2
        board.words(x, y, shown[0], size, colors.sand_text, True)
        board.sign("external", x + width + u(12 + self.GO_SIGN / 2), y, self.GO_SIGN, colors.sand_text)
        board.spot(box, "go", self.show_listings, self.go_tip)

    # The menu of templates --------------------------------------------------------------------------------------------------

    def draw_menu(self, width, height):
        """What the entry's items are made for; it scrolls where there are many."""
        board, u, colors = self.board, self.u, self.colors
        names = self.search.record.get("templates") or ()
        left, top = self.menu_at
        shown = max(1, min(len(names), int((height - u(18) - top - u(16)) // u(40))))
        texts = max(board.wide(self.template_word(name), 14.5, True) for name in names)
        wide = max(u(MENU), texts + u(28 + 16) + (u(12) if len(names) > shown else 0))
        left = min(left, width - u(18) - wide)
        box = left, top, left + wide, top + shown * u(40) + u(16)

        def ground():
            board.spot((0, 0, width, height), "menu-away", self.close_menu, quiet=True)
            board.box(*box, 16, colors.menu)
            board.spot(box, "menu-ground")
        board.part("menu", ground)
        first = self.first("menu", shown, len(names), names.index(self.search.template) if self.search.template in names else 0)
        end = box[2] - u(8) - (u(10) if len(names) > shown else 0)
        for place, name in enumerate(names[first:first + shown]):
            y = top + u(8) + place * u(40)
            board.part(f"menu:{name}", partial(self.draw_template, name, (left + u(8), y, end, y + u(40))))
        board.part("menu-bar", lambda: board.thumb(box[2] - u(11), top + u(12), box[3] - u(12), shown, first, len(names)))
        board.lanes.append(((0, 0, width, height), partial(self.scroll, "menu", shown, len(names))))

    def draw_template(self, name, box):
        board, u, colors, key = self.board, self.u, self.colors, f"menu:{name}"
        chosen = name == self.search.template
        if chosen or board.is_hot(key):
            board.box(*box, 10, colors.chosen if chosen else colors.menu_lit)
        board.words(box[0] + u(13), (box[1] + box[3]) / 2, self.template_word(name), 14.5, colors.text, True)
        board.spot(box, key, partial(self.pick_template, name), lambda: template_tip(self.data, name, self.search.entry, self.language))

    def template_word(self, name):
        return self.data.name(self.data.template(name, self.search.entry), self.language)

    # Tooltips with more to say ------------------------------------------------------------------------------------------------

    def back_tip(self):
        if self.choosing:
            return self.say("Zurück", "Back"), self.say("Klick: zurück zur Auswahl davor. Die Basis bleibt, wie sie ist.",
                                                        "Click: back to the choice before. The base stays as it is.")
        return self.say("Zurück", "Back"), self.say("Klick: zur Startseite, ein anderes Item suchen.",
                                                    "Click: to the start page, to search another item.")

    def menu_tip(self, name):
        return self.say("Vorlage", "Template") + f": {name}", self.say(
            "Fertige Auswahl guter Mods. Klick: eine andere nehmen. Sie ersetzt nur die Mods.",
            "A ready choice of good mods. Click: take another one. It replaces the mods only.")

    def kind_tip(self, kind):
        if kind == WEIGHTED:
            return "Weighted Sum", self.say(
                "Gibt jedem passenden Item Punkte: je besser die Rolls deiner Mods, desto mehr. „Sum“ unter einem Angebot zeigt dort "
                "die Besten zuerst. Dafür musst du auf der Trade-Seite angemeldet sein.",
                "Gives every matching item points: the better the rolls of your mods, the more. “Sum” below a listing shows the best "
                "first there. You have to be logged in on the Trade site for this.")
        return self.say("Klassische Suche", "Classic search"), self.say(
            "Zeigt alle Items, die zu deiner Auswahl passen. Das billigste steht oben.",
            "Shows every item that matches your choice. The cheapest one is on top.")

    def price_tip(self):
        text = self.search.price_text(self.rates, self.language)
        return self.say("Höchstpreis", "Highest price"), text or self.say(
            "So viel darf es höchstens kosten. Leer: jeder Preis.", "It may cost no more than this. Empty: any price.")

    def snipe_tip(self):
        lines = [self.say("Nur Top-Items, da kommt selten etwas. Schalte auf der Trade-Seite „Activate Live Search“ ein, dann meldet sie "
                          "sich mit einem Ton.",
                          "Top items only, they are rare. Press “Activate Live Search” on the Trade site, it plays a sound when one "
                          "turns up.")]
        if self.search.snipe:
            lines.append(self.say("Klick: aus, deine vorigen Werte kommen zurück.", "Click: off, your former values come back."))
        return "Snipe Mode", "\n".join(lines)

    def go_tip(self):
        where = self.say("Öffnet die Suche in deinem Browser, damit die Live-Suche weiterläuft.",
                         "Opens the search in your browser, so that the live search keeps running.") if self.search.snipe else self.say(
            "Öffnet die Suche auf der Trade-Seite. Gekauft wird erst dort, von dir.",
            "Opens the search on the Trade site. Buying happens there, by you.")
        return self.say("Angebote zeigen", "Show listings"), "\n".join(
            line for line in (where, self.search.note(self.language)) if line)

    def saved_tip(self, search):
        """A saved search in words, to tell it from another one."""
        lines = [", ".join(asked)] if (asked := self.asked_words(search)) else []
        for side in () if search.plain else SIDES:
            if musts := [self.data.mod_name(pick.mod, self.language) for pick in search.musts(side)]:
                lines.append(f"{self.say('Muss', 'Must')}: {', '.join(musts)}")
            if need := search.need(side):
                others = ", ".join(self.data.mod_name(pick.mod, self.language) for pick in search.rest(side))
                lines.append(self.say(f"Mindestens {need} von: {others}", f"At least {need} of: {others}"))
        if search.share is not None and search.kind == WEIGHTED and not search.plain:
            lines.append(self.say(f"Ab {number_text(search.share, self.language)} % deines Items",
                                  f"From {number_text(search.share, self.language)}% of your item"))
        if search.bans:
            lines.append(f"{self.say('Ohne', 'Without')}: {', '.join(search.ban_name(mod, self.language) for mod in search.bans)}")
        lines.append(self.say("Klick: öffnen.", "Click: open."))
        name = "" if search.plain else search.template_name(self.language)
        return f"{search.title(self.language)}{' · ' + name if name else ''}", "\n".join(lines)

