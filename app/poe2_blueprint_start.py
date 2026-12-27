"""The Blueprint planner's first page: paste a build, paste the own character, or go on with a saved build or a guide
(draft C2, Fabi 22.12.2026)."""

from __future__ import annotations

from dataclasses import dataclass

from poe2_atlas_looks import linespace, wrap_money
from poe2_blueprint_art import disc, picture
from poe2_blueprint_data import BlueprintData
from poe2_blueprint_pieces import PlanTab, code_chip, cut_words, fitting, pill, pill_width
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color

BAR_FILL = "#7fa3c7"
BUILD_ART, CHARACTER_ART = "Disciple of Varashta", "Sorceress"  # until there is a build and a character
TILE_WIDTH, TILE_HEIGHT = 340, 220


@dataclass(frozen=True)
class Entry:
    """A build as a tile."""
    key: str
    name: str
    line: str
    art: str
    chips: tuple
    share: float | None
    opened: str
    own: bool


class StartTab(PlanTab):
    def build(self):
        self.rows, self.shown = None, self.builds()
        self.page = self.panel(self.draw, ground=self.owner.palette.shell)
        self.page.pack(fill="both", expand=True)

    def refresh(self):
        self.rows = None
        self.shown = self.builds()
        super().refresh()

    def builds(self):
        """What the tiles depend on outside this window: a build the HUD imports, updates or changes to."""
        owner = self.owner
        return owner.hud_key, [(key, id(plan)) for plans in (owner.store.plans, getattr(
            owner.app, "bundled_plans", {})) for key, plan in plans.items()]

    @property
    def outdated(self):
        return self.builds() != self.shown

    # What it shows -----------------------------------------------------------------------------------------------

    def entries(self):
        """Own builds and guides, the ones opened last first."""
        if self.rows is None:
            store = self.owner.store
            plans = [*((key, plan, True) for key, plan in store.plans.items()),
                     *((key, plan, False) for key, plan in getattr(self.owner.app, "bundled_plans", {}).items())]
            self.rows = [self.entry(key, plan, own) for key, plan, own in plans]
            self.rows.sort(key=lambda row: row.name.casefold())
            self.rows.sort(key=lambda row: (row.key == self.owner.hud_key, row.opened), reverse=True)
        return self.rows

    def entry(self, key, plan, own):
        owner = self.owner
        data = BlueprintData(plan, key=key, language=owner.language)
        steps = [stop.phases[0] for stop in data.stops if not stop.variants]
        index = data.index_of(owner.progress.phase(key))
        chips, share = [], None
        if key == owner.hud_key:
            chips.append({"text": owner.text("Läuft im HUD", "Running in the HUD"), "tone": "good"})
        if index in steps and len(steps) > 1:
            place = steps.index(index) + 1
            share = place / len(steps)
            text = owner.text(f"Phase {place} von {len(steps)}", f"Phase {place} of {len(steps)}")
            chips.append({"text": ", ".join(filter(None, (text, data.phases[index].level_text)))})
        elif data.level_text:
            chips.append({"text": data.level_text})
        return Entry(key, data.name or owner.text("Ohne Namen", "Unnamed"),
                     " · ".join(filter(None, (data.ascendancy, data.author))), data.art, tuple(chips), share,
                     owner.progress.opened(key), own)

    # Drawing -----------------------------------------------------------------------------------------------------

    def draw(self, sheet, width):
        px, gap = sheet.px, sheet.px(20)
        low = 0 < sheet.room < px(760)
        half = (width - gap) / 2
        cards = self.build_card(), self.character_card()
        # Both cards in the same letters, as large as the longer texts allow.
        sizes = [min(fitting(sheet, card[part], size, least, half - px(48), weight=weight)[0] for card in cards)
                 for part, size, least, weight in (("title", 22, 17, "bold"), ("line", 13, 12, "normal"))]
        height = max(self.card(sheet, left, left + half, low, card, sizes)
                     for left, card in zip((0, half + gap), cards)) + px(22)
        for left, card in zip((0, half + gap), cards):
            sheet.paint.box(left, 0, left + half, height, px(18), card["fill"], tags=("ground",))
        sheet.tag_lower("ground")
        y = height + px(18 if low else 26)
        played = [row for row in self.entries() if row.own or row.opened]
        guides = [row for row in self.entries() if row not in played]
        blank = True
        for title, rows in ((self.owner.text("Weiterspielen", "Keep playing"), played),
                            (self.owner.text("Guides", "Guides"), guides)):
            if not rows:
                continue
            last = rows is guides or not guides
            y = sheet.words(px(2), y, title, 16, "bold") + px(14)
            y = self.tiles(sheet, width, y, [*rows, None] if last else rows) + px(26)
            blank = blank and not last
        if blank:
            y = self.tiles(sheet, width, y, [None]) + px(26)
        return y - px(20)

    def build_card(self):
        owner = self.owner
        art = next((row.art for row in self.entries() if row.art), "") or BUILD_ART
        return {"fill": owner.palette.card, "art": art, "tone": "main",
                "title": owner.text("Welchen Build willst du spielen?", "Which build do you want to play?"),
                "line": owner.text("Kopieren, einfügen, fertig. Das Runbook erkennt selbst, was es ist.",
                                   "Copy, paste, done. The Runbook recognises what it is."),
                "button": owner.text("Build einfügen", "Paste a build"), "command": owner.paste_build,
                "chips": [{"text": owner.text("PoB2-Code", "PoB2 code")},
                          {"text": "Blueprint-Link" if owner.language != "en" else "Blueprint link"},
                          {"text": owner.text("Datei", "File")}]}

    def character_card(self):
        owner, own = self.owner, self.owner.character
        card = {"fill": owner.palette.card, "tone": "plain", "command": owner.import_character}
        if own is None:
            return {**card, "art": CHARACTER_ART, "title": owner.text("Und dein Charakter?", "And your character?"),
                    "line": owner.text("Dann siehst du sofort, was dir noch fehlt.",
                                       "Then you see at once what you still need."),
                    "button": owner.text("Charakter einfügen", "Paste your character"),
                    "chips": [{"text": owner.text("freiwillig", "optional")}, code_chip(owner)]}
        chips = [{"text": f"Level {own.level}"}] if own.level else []
        return {**card, "art": own.art or CHARACTER_ART, "title": own.name or own.ascendancy or own.class_name,
                "line": owner.text("Dein Charakter wird mit dem Build verglichen.",
                                   "Your character is compared with the build."),
                "button": owner.text("Neu importieren", "Import again"),
                "chips": [*chips, {"text": owner.text("Entfernen", "Remove"), "command": owner.forget_character}]}

    def card(self, sheet, x0, x1, low, card, sizes):
        """One of the two cards without its ground; returns the bottom."""
        px, fill, middle = sheet.px, card["fill"], (x0 + x1) / 2
        ink = self.owner.palette.text
        size, y = px(104 if low else 150), px(20)
        sheet.paint.disc(middle, y + size / 2, size, mix_color(fill, ink, .06), over=fill)
        sheet.paint.image(disc(sheet, card["art"], size - px(24)), middle, y + size / 2)
        y += size + px(12)
        room = x1 - x0 - px(48)
        y = sheet.words(middle, y, card["title"], sizes[0], "bold", ink, align="center", width=room, limit=2) + px(6)
        y = sheet.words(middle, y, card["line"], sizes[1], "normal", mix_color(ink, fill, .12), align="center",
                        width=room, limit=2) + px(14)
        half = min(room, pill_width(sheet, card["button"], 15) + px(16)) / 2
        y = pill(sheet, middle - half, y, middle + half, card["button"], card["command"], over=fill, tone=card["tone"],
                 height=50, size=15) + px(16)
        return sheet.chips(x0 + px(20), x1 - px(20), y, card["chips"], align="center", height=34, over=fill)

    def tiles(self, sheet, width, y, rows):
        """Builds as tiles from y downwards, None for the blank plan; returns the bottom."""
        px, gap = sheet.px, sheet.px(20)
        columns = max(2, min(4, int((width + gap) // (px(TILE_WIDTH) + gap))))
        columns = min(columns, max(len(rows), 3 if width > 3 * px(TILE_WIDTH) else 2))
        wide, high = (width - (columns - 1) * gap) / columns, px(TILE_HEIGHT)
        if len(self.entries()) < columns:
            # One row takes what the window has left.
            high = max(high, min(px(332), sheet.room - y - px(6)))
        for index, row in enumerate(rows):
            x = (index % columns) * (wide + gap)
            top = y + index // columns * (high + gap)
            self.tile(sheet, round(x), round(top), round(x + wide), round(top + high), row)
        return y + -(-len(rows) // columns) * (high + gap) - gap

    def tile(self, sheet, x0, y0, x1, y1, row):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        ident, radius = f"tile{len(sheet.said)}", px(18)
        tags, fill = (ident,), colors.card
        sheet.paint.box(x0, y0, x1, y1, radius, fill, tags=tags)
        side = round(min(px(190), (x1 - x0) * .36))
        dark = mix_color(fill, colors.text, .05)
        photo = picture(sheet, row.art, side, y1 - y0, corners=(radius, 0, 0, radius)) if row and row.art else None
        if photo is not None:
            sheet.paint.image(photo, x0, y0, "nw", tags)
        else:
            sheet.paint.box(x0, y0, x0 + side, y1, radius, dark, tags=tags)
            sheet.create_rectangle(x0 + radius, y0, x0 + side, y1, fill=dark, width=0, tags=tags)
            sheet.paint.image(sign_icon(sheet, "plus" if row is None else "mod_ring", px(44), colors.muted),
                              x0 + side / 2, (y0 + y1) / 2, tags=tags)
        left, room = x0 + side + px(18), x1 - x0 - side - px(36)
        if row is None:
            name = owner.text("Leerer Plan", "Blank plan")
            line = owner.text("Selbst zusammenstellen", "Build it yourself")
            chips, share = ({"text": owner.text("für Fortgeschrittene", "for advanced players")},), None
        else:
            name, line, chips, share = row.name, row.line, row.chips, row.share
        bottom = y1 - px(18)
        for chip in reversed(chips):
            sheet.chips(left, left + room, bottom - px(30), [chip], over=fill)
            bottom -= px(38)
        # The name takes the lines the chips leave, a little smaller before it gets cut.
        rest, step = bottom - (px(20) if share is not None else 0) - y0 - px(18), linespace(sheet, sheet.font(12)) * 1.1
        for size in (15, 14, 13):
            font = sheet.font(size, "bold")
            lines = max(1, int((rest - (step + px(4) if line else 0)) // (linespace(sheet, font) * 1.1)))
            if len(wrap_money(sheet, font, name, room)) <= lines:
                break
        if row is not None:
            sheet.tips[ident] = name, line
        y = cut_words(sheet, left, y0 + px(18), name, size, room, lines, "bold", tags=tags) + px(4)
        if line:
            left_over = max(1, min(2, int((y0 + px(18) + rest - y) // step)))
            cut_words(sheet, left, y, line, 12, room, left_over, fill=colors.muted, tags=tags)
        if share is not None:
            bottom -= px(4)
            track = mix_color(fill, colors.text, .09)
            sheet.paint.box(left, bottom - px(10), left + room, bottom, px(5), track, over=fill, tags=tags)
            sheet.paint.box(left, bottom - px(10), left + max(px(10), room * share), bottom, px(5), BAR_FILL, over=fill,
                            tags=tags)
        sheet.click(ident, owner.new if row is None else lambda key=row.key: owner.open_plan(key))
