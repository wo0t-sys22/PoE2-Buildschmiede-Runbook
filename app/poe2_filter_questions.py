"""Tab "Drei Fragen" of the item filter window (Fabi's choice C, 22.12.2026, the one that opens first): where the
player plays, what they wear and how much they want to see, with the loot beside it as the game would show it. All
answers live in the Plan (poe2_filter_state)."""

from __future__ import annotations

from poe2_atlas_looks import fit, linespace, measure
from poe2_filter_ground import FilterTab
from poe2_filter_state import AMOUNT_NAMES, PLACE_NAMES, class_words, item_art, sample_base, words
from poe2_item_filter_build import AMOUNTS, OFFHAND_CLASSES, PLACES
from poe2_item_filter_rules import DEFENCES, JEWELLERY_CLASSES, WEAPON_CLASSES, defence_label
from poe2_overlay_theme_art import mix_color

TEXT = {
    "place": ("Wo spielst du?", "Wo spielst du?", "Where do you play?"),
    "gear": ("Was trägst du?", "Was trägst du?", "What do you wear?"),
    "amount": ("Wie viel willst du sehen?", "Wie viel willst du sehen?", "How much do you want to see?"),
    "from_build": ("Aus deinem Build übernommen", "Aus deinem Build übernommen", "Taken from your build"),
    "take_build": ("Aus deinem Build holen", "Aus deinem Build holen", "Take it from your build"),
    "currency_only": ("Zählt bei „Nur Währung“ nicht", "Zählt bei „Nur Currency“ nicht", "Unused for “Currency only”"),
    "jewellery": ("Schmuck", "Schmuck", "Jewellery"),
    "weapons": ("Waffen", "Waffen", "Weapons"),
    "offhand": ("Nebenhand", "Offhand", "Off-hand"),
    "armour": ("Rüstung", "Armour", "Armour"),
    "all": ("Alles", "Alles", "Everything"),
    "more": ("+ Mehr", "+ Mehr", "+ More"),
    "others": ("+ {count} weitere", "+ {count} weitere", "+ {count} more"),
    "choose": ("+ Auswählen", "+ Auswählen", "+ Choose"),
    "clear": ("Alles abwählen", "Alles abwählen", "Clear all"),
    "done": ("Fertig", "Fertig", "Done"),
    "loot": ("So liegt deine Beute", "So liegt deine Beute", "How your loot lies"),
    "new_loot": ("Neue Beute", "Neue Beute", "New loot"),
}
PLACE_ART = {"campaign": "Orb of Transmutation", "early": "Waystone", "late": "Divine Orb", "currency": "Chaos Orb"}
GEAR_ART = {"jewellery": "Sapphire Ring", "more": "Fanatic Greathammer", "all": "Slipstrike Vest"}
FILLED, TRACK, STOP, KNOB = "#3d6288", "#2b2f35", "#59616b", "#f0ede7"
COLUMNS, PICKER_COLUMNS = 4, 6
LYING = 6  # drops on the ground at least
SMALLEST, TILE_EDGE = 9, 14  # a tile's smallest letters, and the room beside them
READABLE = 11  # letters of the gear worn: below it fewer tiles share the row
# Heights in logical pixels: a window of 1280 x 800 shows all three questions without scrolling.
TILE = (101, 114, 190)  # least, comfortable and largest
PLACE_LEAST = 88  # the places' tiles where the page scrolls: one line of words, so the slider's stops stay in sight
PICTURE = 40  # a tile's picture at least: narrow tiles in a tab write smaller before it shrinks to a dot
SLIDER = (150, 168, 210)  # the third card gives way first


class QuestionsTab(FilterTab):
    def build(self):
        self.choosing = False  # the gear stands open to choose from
        px = self.owner.px
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=830, uniform="half")
        self.frame.columnconfigure(1, weight=602, uniform="half")
        self.left = self.page(self.content)
        self.left.frame.grid(row=0, column=0, sticky="nsew", padx=(0, px(4)))  # the page keeps a gutter of its own
        self.loot = self.ground(head=self.head)
        self.loot.least = LYING  # whatever the player answers, the loot has to show it
        self.loot.grid(row=0, column=1, sticky="nsew")
        sheet = self.left.sheet
        sheet.bind("<B1-Motion>", self.slide, add="+")
        sheet.bind("<ButtonRelease-1>", lambda _event: self.state.settle(), add="+")
        self.stops = {}  # amount: x, while the slider shows

    def head(self):
        return ({"text": self.w(TEXT["loot"])},
                {"text": self.w(TEXT["new_loot"]), "sign": "refresh", "side": "right", "command": self.state.new_loot})

    # Pieces ---------------------------------------------------------------------------------------------------

    def card(self, sheet, y, width, height, number, title):
        """The card of a question with its number and words; returns the top of what goes in it."""
        px, colors = self.owner.px, self.owner.palette
        sheet.paint.box(0, y, width, y + height, px(18), colors.card, over=colors.shell)
        middle = y + px(32)
        left = px(20)
        if number:
            sheet.paint.disc(px(36), middle, px(32), mix_color(colors.card, colors.text, .12), over=colors.card)
            sheet.create_text(px(36), round(middle), text=str(number), fill=colors.text, font=self.owner.font(12, "bold"))
            left = px(64)
        font = self.owner.font(15, "bold")
        sheet.said.append(title)
        sheet.create_text(left, round(middle), text=title, anchor="w", fill=colors.text, font=font)
        return y + px(62)

    def letters(self, sheet, labels, wide, height, size=14):
        """(size, lines) all tiles of a row share: the largest letters that fit each of them, and as many lines as the
        longest label takes, so the pictures stand at one height and keep PICTURE."""
        px = self.owner.px
        while True:
            size = min(self.lettered(sheet, label, wide - px(TILE_EDGE), size)[0] for label in labels)
            lines = max(len(self.lettered(sheet, label, wide - px(TILE_EDGE), size)[1]) for label in labels)
            room = height - self.line_height(sheet, size, lines) - px(26)
            if room >= px(PICTURE) or size <= SMALLEST:
                return size, lines
            size -= 1

    def line_height(self, sheet, size, lines):
        return round(linespace(sheet, self.owner.font(size, "bold")) * (1 if lines == 1 else 1.1)) * lines

    def tile(self, sheet, box, art, label, *, chosen=False, ghost=False, dim=False, command=None, size=14, rows=1):
        """A picture with its words; blue when chosen, in softer writing when it leads to more. size and rows: the
        letters its whole row writes in and the lines they take (letters)."""
        px, colors = self.owner.px, self.owner.palette
        x0, y0, x1, y1 = box
        tag = f"tile{len(sheet.said)}"
        fill = colors.tones["selected"][0] if chosen else colors.field
        sheet.paint.box(x0, y0, x1, y1, px(16), fill, over=colors.card, tags=(tag,))
        size, lines = self.lettered(sheet, label, x1 - x0 - px(TILE_EDGE), size)
        line = self.line_height(sheet, size, max(rows, len(lines)))
        height = y1 - y0
        picture = min(px(104), height - line - px(26), x1 - x0 - px(16))
        gap = min(px(12), (height - picture - line) / 4)
        top = y0 + (height - picture - gap - line) / 2
        shade = .35 if ghost else .5 if dim else 1.0
        sheet.art(art, (x0 + x1) / 2, top + picture / 2, picture, shade=shade, tags=(tag,))
        ink = colors.muted if ghost or dim else colors.text
        y = top + picture + gap
        for part in lines:
            y = sheet.words((x0 + x1) / 2, y, part, size, "bold", ink, align="center", tags=(tag,))
        sheet.said[-len(lines):] = [label]
        if command:
            sheet.click(tag, command)

    def lettered(self, sheet, label, room, size, least=SMALLEST):
        """(size, lines) of a tile's words: the largest letters that fit in one line or, broken after a slash, a hyphen
        or at a space, in two; at the smallest size a word still too wide loses its end."""
        halves = [(label[:place].rstrip(), label[place:].lstrip()) for place in range(1, len(label))
                  if label[place - 1] in "/-" or label[place] == " "]
        while True:
            font = self.owner.font(size, "bold")
            if measure(sheet, font, label) <= room:
                return size, [label]
            wide = [(max(measure(sheet, font, half) for half in pair), pair) for pair in halves]
            if wide and min(wide)[0] <= room:
                return size, list(min(wide)[1])
            if size <= least:
                return size, [fit(sheet, font, part, room) for part in (min(wide)[1] if wide else (label,))]
            size -= 1

    def row(self, sheet, y, width, height, tiles, columns, gap=12, size=14, **options):
        """Tiles in rows of `columns`; returns the bottom."""
        px = self.owner.px
        left, gap = px(20), px(gap)
        wide = (width - 2 * left - gap * (columns - 1)) / columns
        size, rows = self.letters(sheet, [tile["label"] for tile in tiles], wide, height, size)
        for index, tile in enumerate(tiles):
            line, column = divmod(index, columns)
            x0, y0 = left + column * (wide + gap), y + line * (height + gap)
            self.tile(sheet, (x0, y0, x0 + wide, y0 + height), size=size, rows=rows, **options, **tile)
        lines = -(-len(tiles) // columns)
        return y + lines * height + (lines - 1) * gap

    # The three questions --------------------------------------------------------------------------------------

    def content(self, sheet, width):
        self.stops = {}
        if self.choosing:
            return self.picker(sheet, width)
        px, plan, language = self.owner.px, self.state.plan, self.owner.language
        gap, frame = px(14), px(62) + px(18)
        spare = sheet.room - 2 * gap - 2 * frame
        slider = max(px(SLIDER[0]), min(px(SLIDER[1]), spare - 2 * px(TILE[1])))
        tall = max(px(TILE[0]), min(px(TILE[2]), (spare - slider) / 2))
        place_tall = tall if (spare - slider) / 2 >= px(TILE[0]) else px(PLACE_LEAST)
        y = self.card(sheet, 0, width, frame + place_tall, 1, self.w(TEXT["place"]))
        self.row(sheet, y, width, place_tall, [
            {"art": item_art(PLACE_ART[place]), "label": words(PLACE_NAMES[place], language),
             "chosen": place == plan.place, "command": lambda place=place: self.state.set_place(place)}
            for place in PLACES], COLUMNS)
        top = frame + place_tall + gap
        y = self.card(sheet, top, width, frame + tall, 2, self.w(TEXT["gear"]))
        self.build_chip(sheet, top + px(32), width - px(20))
        tiles, columns = self.gear_tiles(sheet, width)
        self.row(sheet, y, width, tall, tiles, columns, dim=plan.place == "currency")
        top += frame + tall + gap
        slider = max(slider, min(sheet.room - top, px(SLIDER[2])))
        y = self.card(sheet, top, width, slider, 3, self.w(TEXT["amount"]))
        self.slider(sheet, y, top + slider, width)
        return top + slider

    def build_chip(self, sheet, middle, right):
        """Where the gear came from, or the way to the player's build."""
        plan, gear = self.state.plan, self.state.build_gear()
        if plan.place == "currency":
            chip = {"text": self.w(TEXT["currency_only"]), "tone": "dim"}
        elif plan.from_build:
            chip = {"text": self.w(TEXT["from_build"]), "tone": "good", "tip": ("", plan.from_build)}
        elif gear:
            chip = {"text": self.w(TEXT["take_build"]), "command": self.state.take_build, "tip": ("", gear[0])}
        else:
            return
        left = right - sheet.chip_size(chip, 12)
        sheet.chip(left, middle, chip.pop("text"), size=12, height=36, over=self.owner.palette.card, **chip)

    def gear_tiles(self, sheet, width):
        """What is worn, as many of it as have readable names beside each other, and the way to the rest; and the
        columns they share: long names get wider tiles."""
        plan, language = self.state.plan, self.owner.language
        chosen = [{"art": item_art(sample_base(klass)), "label": class_words(klass, language)} for klass in plan.weapons]
        chosen += [{"art": item_art(sample_base(key)), "label": defence_label(key, language)} for key in plan.defences]
        if set(plan.jewellery) == set(JEWELLERY_CLASSES):
            chosen.append({"art": item_art(GEAR_ART["jewellery"]), "label": self.w(TEXT["jewellery"])})
        else:
            chosen += [{"art": item_art(sample_base(klass)), "label": class_words(klass, language)}
                       for klass in plan.jewellery]
        more, columns = self.w(TEXT["more"] if chosen else TEXT["choose"]), COLUMNS
        if not chosen:
            chosen = [{"art": item_art(GEAR_ART["all"]), "label": self.w(TEXT["all"])}]
        else:
            px = self.owner.px
            for columns in range(max(COLUMNS, min(5, len(chosen)) + 1), 1, -1):
                shown = chosen[:columns - 1]
                wide = (width - 2 * px(20) - px(12) * (columns - 1)) / columns
                if all(self.lettered(sheet, tile["label"], wide - px(TILE_EDGE), 14)[0] >= READABLE for tile in shown):
                    break
            if len(shown) < len(chosen):
                more = self.w(TEXT["others"], count=len(chosen) - len(shown))
            chosen = shown
        tiles = [{**tile, "chosen": True, "command": self.open_picker} for tile in chosen]
        tiles.append({"art": item_art(GEAR_ART["more"]), "label": more, "ghost": True, "command": self.open_picker})
        return tiles, columns

    def slider(self, sheet, top, bottom, width):
        px, colors, plan = self.owner.px, self.owner.palette, self.state.plan
        chosen, language = AMOUNTS.index(plan.amount), self.owner.language
        side = px(72)
        step = (width - 2 * side) / (len(AMOUNTS) - 1)
        line = top + (bottom - top) * .3
        for index, amount in enumerate(AMOUNTS):
            x = side + index * step
            self.stops[amount] = x
            tag = f"stop:{amount}"
            # The whole stretch around a stop takes the click, not only its dot.
            sheet.create_rectangle(max(px(4), x - step / 2), top, min(width - px(4), x + step / 2), bottom - px(18),
                                   fill=colors.card, width=0, tags=(tag,))
            sheet.click(tag, lambda amount=amount: self.choose_amount(amount))
        thick = px(12)
        first, last, knob = side, side + step * (len(AMOUNTS) - 1), side + step * chosen
        sheet.paint.box(first - thick / 2, line - thick / 2, last + thick / 2, line + thick / 2, thick / 2, TRACK,
                        over=colors.card)
        if chosen:
            sheet.paint.box(first - thick / 2, line - thick / 2, knob, line + thick / 2, thick / 2, FILLED,
                            over=colors.card)
        for index, amount in enumerate(AMOUNTS):
            x = self.stops[amount]
            if index != chosen:
                sheet.paint.disc(x, line, px(10), STOP if index > chosen else mix_color(FILLED, "#ffffff", .3),
                                 over=TRACK if index > chosen else FILLED)
            sheet.words(x, line + px(28), words(AMOUNT_NAMES[amount], language), 13,
                        "bold" if index == chosen else "normal", colors.text if index == chosen else colors.muted,
                        align="center")
        sheet.paint.disc(knob, line, px(38), KNOB, over=FILLED if chosen else TRACK)

    def choose_amount(self, amount):
        self.state.change(lambda plan: setattr(plan, "amount", amount), key="amount")

    def slide(self, event):
        """The knob follows the pointer from stop to stop."""
        pressed = self.left.sheet.pressed or ""
        if pressed.startswith("stop:") and self.stops:
            nearest = min(self.stops, key=lambda amount: abs(self.stops[amount] - event.x))
            if nearest != self.state.plan.amount:
                self.choose_amount(nearest)

    # What the player wears ------------------------------------------------------------------------------------

    def open_picker(self):
        self.choosing = True
        self.left.draw()
        self.left.top()

    def close_picker(self):
        self.choosing = False
        self.left.draw()
        self.left.top()

    def picker(self, sheet, width):
        """All weapons, armour types and jewellery; blue is worn."""
        px, colors, plan, language = self.owner.px, self.owner.palette, self.state.plan, self.owner.language
        groups = (("weapons", "weapons", WEAPON_CLASSES), ("offhand", "weapons", OFFHAND_CLASSES),
                  ("armour", "defences", DEFENCES), ("jewellery", "jewellery", JEWELLERY_CLASSES))
        tall, gap = px(108), px(10)
        labels = {key: defence_label(key, language) if field == "defences" else class_words(key, language)
                  for _title, field, keys in groups for key in keys}
        columns = [self.columns(sheet, width, [labels[key] for key in keys], gap) for _title, _field, keys in groups]
        rows = [-(-len(keys) // count) for (_title, _field, keys), count in zip(groups, columns)]
        height = px(62) + sum(px(34) + count * (tall + gap) + px(6) for count in rows) + px(12)
        y = self.card(sheet, 0, width, max(height, sheet.room), 2, self.w(TEXT["gear"]))
        right, middle = width - px(20), px(32)
        done = {"text": self.w(TEXT["done"]), "tone": "blue", "command": self.close_picker, "sign": "check"}
        left = right - sheet.chip_size(done, 12)
        sheet.chip(left, middle, done.pop("text"), size=12, height=38, over=colors.card, **done)
        if plan.weapons or plan.defences or plan.jewellery:
            clear = self.w(TEXT["clear"])
            sheet.chip(left - px(8) - sheet.chip_size({"text": clear}, 12), middle, clear, size=12, height=38,
                       over=colors.card, command=self.clear_gear)
        for (title, field, keys), count in zip(groups, columns):
            sheet.words(px(20), y, self.w(TEXT[title]), 12, "bold", colors.muted)
            worn = getattr(plan, field)
            y = self.row(sheet, y + px(34), width, tall, [
                {"art": item_art(sample_base(key)), "chosen": key in worn,
                 "label": labels[key],
                 "command": lambda field=field, key=key: self.toggle_gear(field, key)} for key in keys],
                count, gap=10, size=11) + px(16)
        return max(y, sheet.room)

    def columns(self, sheet, width, labels, gap):
        """As many tiles in a row as the longest name leaves room for."""
        px = self.owner.px
        for count in range(PICKER_COLUMNS, 2, -1):
            room = (width - 2 * px(20) - gap * (count - 1)) / count - px(TILE_EDGE)
            if all(self.lettered(sheet, label, room, SMALLEST + 1)[0] > SMALLEST for label in labels):
                return count
        return 2

    def toggle_gear(self, field, key):
        def edit(plan):
            worn = getattr(plan, field)
            setattr(plan, field, tuple(old for old in worn if old != key) if key in worn else (*worn, key))
            plan.from_build = ""

        self.state.change(edit)

    def clear_gear(self):
        def edit(plan):
            plan.weapons = plan.defences = plan.jewellery = ()
            plan.from_build = ""

        self.state.change(edit)

    def changed(self, what):
        # The questions follow the answers at once, the loot when it is built.
        if what in ("plan", "show"):
            self.left.draw()
        if what in ("loot", "show"):
            self.show_loot(self.loot)
