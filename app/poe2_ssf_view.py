"""The crafting card of the price check, Fabi's design B "Mods zuerst" (Lagebericht L188, 22.12.2026): behind the switch
"Preis | Crafting" of every price check (poe2_price_modes) and in SSF mode instead of a price.

The item's modifiers stand first, prefixes beside suffixes, each with side and tier ("P1", "S3") in the colour of its
worth, a fractured or desecrated one written in its own colour (Fabi, 28.12.2026), and the free places below; a normal
base shows what it can roll. Then one card says what to do next: the orb, how often it brings a good modifier, a button
into the crafting workbench. A unique or Lineage Support shows the way to its boss, a unique without a documented place
how well its values rolled ("Wie gut die Werte gerollt sind"). poe2_ssf reads all of it from the copied text; nothing
here asks GGG's Trade.

Drawn on one canvas with the workbench's pieces (poe2_sheet.Sheet) and in its words: more than a few words wait
behind an i, a price shows its currency's picture.
"""

import re
import tkinter as tk

import poe2_crafting_engine as engine
import poe2_crafting_path as crafting
from poe2_atlas_looks import fit, linespace, measure, wrap_lines
from poe2_build_items import item_art_ref
from poe2_crafting_finish import WHITTLING, whittle_tips
from poe2_crafting_import import ImportProblem, read_item
from poe2_crafting_tabs import percent, shorten, weights_foot
from poe2_crafting_window import KINDS, CraftingWindow
from poe2_hud_icons import hud_icon
from poe2_item_source import Source, place_lines, place_title, source_tip
from poe2_mod_icons import mod_icon, sign_icon
from poe2_money import money_art
from poe2_overlay_theme_art import mix_color
from poe2_sheet import Hint, Sheet
from poe2_well_of_souls import veiled_side

# Fill and writing of a tier's tile by the modifier's worth (draft B), and of a free place.
TILES = {"strong": ("#20301f", "#a9d79a"), "useful": ("#213245", "#b9d3ec"), "weak": ("#2b2f35", "#aeb4bb"),
         "free": ("#37291b", "#e8b983")}
WORTH = {"strong": ("Stark: Den suchen fast alle Builds.", "Strong: nearly every build looks for it."),
         "useful": ("Brauchbar: Den kannst du behalten.", "Useful: worth keeping."),
         "weak": ("Schwach: Der bringt den meisten Builds wenig.", "Weak: it does little for most builds.")}
# The game's colours of these modifiers, as TradeDialog.FRACTURED and DESECRATED.
COLORED = {"fractured": "#e4c782", "desecrated": "#b8d77d"}
GEM_NAME = "#5fc4bd"  # a gem's name in the game's colour, as in the draft; the others by rarity
TWO_COLUMNS = 480  # logical pixels from which prefixes and suffixes stand side by side
HEAD_ICON = 44  # the item's picture, as behind "Preis"
TILE, TILE_GAP, ICON, ROW, SIGN = 30, 8, 16, 32, 24  # a row's tile, its picture, its least height, the omen's picture
MOST_GOALS = 5  # the rest of a base's goals waits behind an i
GOOD_ROLL, FAIR_ROLL = .75, .4  # how far up its range a unique's value is green or blue
WAYS = 3  # places of one item the card spells out
# The last parts of German compounds a narrow column may put on a line of their own.
WORD_TAILS = ("geschwindigkeit", "wiederherstellung", "regeneration", "genauigkeit", "widerstand", "widerständen",
              "widerstände", "schwelle", "rückgewinnung", "effektivität", "wahrscheinlichkeit", "schaden",
              "gegenständen", "gegenstände")


def roll_grade(quality):
    return "strong" if quality >= GOOD_ROLL else "useful" if quality >= FAIR_ROLL else "weak"


def hyphened(sheet, font, text, room):
    """`text` with a hyphen before the last part of each word wider than the room, where wrap_lines may break it:
    "Bewegungs-geschwindigkeit"."""
    words = []
    for word in text.split(" "):
        if measure(sheet, font, word) > room:
            tail = next((tail for tail in WORD_TAILS if word.rfind(tail) > 2), "")
            if tail:
                cut = word.rfind(tail)
                word = f"{word[:cut]}-{word[cut:]}"
        words.append(word)
    return " ".join(words)


def ordered_goals(goals):
    """A base's goals as one looks for them: movement speed and life first, a weapon's own damage before the added one,
    the plain lines before those that share their place with a second value."""
    return sorted(goals, key=lambda goal: (len(goal.lines) > 1, "Movement Speed" not in goal.name,
                                           "Maximum Life" not in goal.name, "Physical Damage (%)" not in goal.name,
                                           goal.name.startswith("Adds"), goal.name))


class CraftWords:
    """What the card says of an item's modifiers, without a window: the rows behind "Preis" show the omens too
    (poe2_price_modes)."""
    # The workbench's words, so both say the same of an item.
    line, template, text = CraftingWindow.line, CraftingWindow.template, CraftingWindow.text
    base_name, material_name = CraftingWindow.base_name, CraftingWindow.material_name

    def __init__(self, language, card):
        self.language, self.card, self.db = language, card, engine.bench()

    @staticmethod
    def place_word(entry):
        """"P1" or "S3": the side of a modifier or a goal and its tier."""
        return f"{entry.side[0].upper()}{entry.tier}"

    def mod_row(self, mod):
        kind = self.text(*KINDS[mod.kind]) if mod.kind in KINDS else ""
        lines = [self.line(line) for line in mod.lines]
        # A fractured or desecrated one has its colour, named below the cards (legend); the tooltip says the word.
        words = re.sub(r"( [Dd]amage) to Attacks$", r"\1", " / ".join(map(shorten, lines)))
        facts = [f"T{mod.tier} {self.text('von', 'of')} {mod.tiers}" + (f" · {kind}" if kind else ""),
                 self.text(*WORTH[mod.grade])]
        return {"tile": self.place_word(mod), "text": words + (f" ({kind})" if kind and mod.kind not in COLORED else ""),
                "grade": mod.grade, "line": " / ".join(mod.lines), "dim": mod.grade == "weak",
                "ink": COLORED.get(mod.kind),
                "tip": ("\n".join(lines), "\n".join(facts))}

    def mod_texts(self):
        """{place: the modifier as its row shows it}."""
        return {mod.place: self.mod_row(mod)["text"] for mod in self.card.mods}

    def omens(self):
        """{place: tip} of the modifiers an Omen of Whittling would take."""
        texts = self.mod_texts() if self.card.whittled else {}
        return whittle_tips(self, self.card.whittled, lambda place: texts.get(place, ""))


class CraftCard(CraftWords):
    """Draws dialog.craft (poe2_ssf.Card) into `parent`; the owner its Sheet asks for colours, fonts and words."""
    rarity_name, level_name = CraftingWindow.rarity_name, CraftingWindow.level_name
    weights_text, detail = CraftingWindow.weights_text, CraftingWindow.detail
    material_effect = CraftingWindow.material_effect

    def __init__(self, dialog, parent):
        super().__init__(dialog.language, dialog.craft)
        self.dialog, self.palette = dialog, dialog.colors
        self.window, self.app, self.px, self.looks = dialog.window, dialog.app, dialog.px, dialog.looks
        # What the workbench's words ask of its own item.
        self.item = {"base": self.card.base.key, "rarity": self.card.rarity} if self.card and self.card.base else None
        self.hint = Hint(self)
        self.sheet = Sheet(parent, self, self.render, self.palette.shell)
        self.sheet.TEXT_SIGN = SIGN
        self.sheet.bind("<Destroy>", lambda _event: self._closed(), add="+")
        self.sheet.pack(fill="x")

    def _closed(self):
        try:
            self.hint.hide()
        except tk.TclError:  # the window took its hint and timer along
            pass

    def font(self, size=10, weight="normal"):
        return (self.dialog.heading_family if size >= 13 else self.dialog.family, self.dialog.pt(size), weight)

    # Pieces ---------------------------------------------------------------------------------------------------

    def box(self, sheet, x0, y0, x1, y1, tag):
        """The card behind what already stands in its place."""
        sheet.paint.box(x0, y0, x1, y1, self.px(12), self.palette.card, tags=(tag,))
        sheet.tag_lower(tag)

    def tile_width(self, sheet, text):
        return max(self.px(TILE), measure(sheet, self.font(9, "bold"), text) + self.px(12))

    def tile(self, sheet, x, middle, text, grade, *, sign="", tags=()):
        """The small tile in front of a row, "P1", "72 %", a number or a sign; returns its right edge."""
        px, font = self.px, self.font(9, "bold")
        fill, ink = TILES[grade]
        width, half = self.tile_width(sheet, text), max(px(10.5), (linespace(sheet, font) + px(3)) / 2)
        sheet.paint.box(x, middle - half, x + width, middle + half, px(6), fill, over=self.palette.card, tags=tags)
        if sign:
            sheet.paint.image(sign_icon(sheet, sign, px(13), ink), x + width / 2, middle, tags=tags)
        else:
            sheet.create_text(round(x + width / 2), round(middle), text=text, fill=ink, font=font, tags=tags)
        return x + width

    def row(self, sheet, x0, x1, y, tile, text, grade, *, line="", sign="", tip=None, dim=False, ink=None, size=10,
            weight="normal", omen=None):
        """A tile, the modifier's sign and its text over at most three lines, with `omen` the picture of the Omen of
        Whittling behind it and this tip; returns the bottom."""
        px, card = self.px, self.palette.card
        ident = f"row{len(sheet.said)}"
        sheet.said.append(f"{tile} {text}".strip())
        tags, font = (ident,), self.font(size, weight)
        left = x0 + self.tile_width(sheet, tile) + px(TILE_GAP) + (px(ICON + 7) if line else 0)
        if omen:
            lines = sheet.signed_lines(font, hyphened(sheet, font, text, x1 - left - px(sheet.TEXT_SIGN)), x1 - left)
            right = x1 - px(sheet.TEXT_SIGN)
        else:
            lines, right = wrap_lines(sheet, font, hyphened(sheet, font, text, x1 - left), x1 - left), x1
        if len(lines) > 3:
            lines = [*lines[:2], " ".join(lines[2:])]
        lines = [fit(sheet, font, line, (x1 if line is not lines[-1] else right) - left) for line in lines]
        step = round(linespace(sheet, font) * 1.05)
        bottom = y + max(px(ROW), step * len(lines) + px(8))
        middle = (y + bottom) / 2
        self.tile(sheet, x0, middle, tile, grade, sign=sign, tags=tags)
        ink = ink or (mix_color(self.palette.text, card, .42) if dim else self.palette.text)
        if line:
            sheet.paint.image(mod_icon(sheet, line, px(ICON)), left - px(7 + ICON / 2), middle, tags=tags)
        top = middle - step * (len(lines) - 1) / 2
        for index, each in enumerate(lines):
            sheet.create_text(round(left), round(top + index * step), text=each, anchor="w", fill=ink, font=font,
                              tags=tags)
        if tip:
            sheet.tips[ident] = tip
        if omen:
            sheet.text_sign(left + measure(sheet, font, lines[-1]), top + (len(lines) - 1) * step, WHITTLING, omen,
                            card)
        return bottom

    def caption(self, sheet, x, y, text):
        return sheet.words(x, y, text, 10, "bold", fill=self.palette.muted) + self.px(3)

    # The card -------------------------------------------------------------------------------------------------

    def render(self, sheet, width):
        y, card = self.head(sheet, width) + self.px(10), self.card
        if card is not None and card.kind == "craft":
            y = self.mods(sheet, width, y)
            y = self.next_craft(sheet, width, y)
            if card.steps and card.steps[0].chance and not card.steps[0].lines:
                y = weights_foot(sheet, width, y + self.px(8))
            return y
        if card is not None and card.places:
            return self.way(sheet, width, y)
        if card is not None and card.rolls:
            return self.rolls(sheet, width, y)
        return self.nothing(sheet, width, y)

    def head(self, sheet, width):
        """The item's picture, its name and one quiet line on what it is, as behind "Preis"; a normal base also says how
        far its item level carries."""
        px, dialog, card = self.px, self.dialog, self.card
        shown = dialog.card
        # Without a picture (a base new in the client) the name starts at the edge, not beside an empty tile.
        art = self.art()
        size, left = (px(HEAD_ICON), px(3 + HEAD_ICON + 12)) if art else (0, px(3))
        if art:
            sheet.art(art, px(3) + size / 2, size / 2, size)
        title = (shown.title or shown.base if shown else "") or (card.name if card else "")
        if card is not None and card.kind == "gem" and self.language != "de":
            title = card.name  # a German copy of the gem goes by its English name, as in the price
        elif card is not None and card.kind == "craft":
            title = dialog._item_title() or title  # the same name as behind "Preis": the base (beta feedback, 24.12.2026)
        color = GEM_NAME if card is not None and card.kind == "gem" else dialog._title_color()
        words, tip = self.head_line(title)
        chips, font = self.head_chips(), self.font(10)
        tall = round(linespace(sheet, self.font(13, "bold")) * 1.1) + round(linespace(sheet, font) * 1.1)
        y = sheet.words(left, max(0, (size - tall) / 2), title, 13, "bold", fill=color, width=width - left, limit=2)
        if words:
            room = width - left - (px(20) if tip else 0)
            lines = wrap_lines(sheet, font, words, room)
            before, y = y, sheet.words(left, y, words, 10, fill=self.palette.muted, width=room)
            if tip:
                sheet.tips["head_tip"] = tip
                sheet.paint.image(hud_icon(sheet, "info", px(13), self.palette.muted),
                                  left + measure(sheet, font, lines[-1]) + px(11), y - (y - before) / len(lines) / 2,
                                  tags=("head_tip",))
        if chips:
            y = sheet.chips(left, width, y + px(5), chips, size=10, height=24, gap=6)
        return max(size, y)

    def art(self):
        """The item's picture; a Lineage Support's comes from the Lexicon, a currency's from the market."""
        shown, card = self.dialog.card, self.card
        if shown is not None and shown.icon:
            return shown.icon
        if card is None:
            return ""
        if card.kind == "gem":
            from poe2_lexicon import catalogue

            return next((row.get("icon") for row in catalogue()["supports"].values() if row.get("name") == card.name), "")
        return money_art(card.name) or item_art_ref(card.name, card.name)

    def head_line(self, title):
        """("Grim Band · Rare · Itemlevel 80", the tip behind its i) of the quiet line."""
        card, shown = self.card, self.dialog.card
        if card is None:
            return "", None
        if card.kind == "gem":
            return self.text("Abstammungs-Unterstützung", "Lineage Support", "Lineage Support"), None
        base = shown.base if shown is not None and shown.base != title else ""
        if card.kind == "unique":
            return " · ".join(filter(None, (self.text("Einzigartig", "Unique", "Unique"), base))), None
        if card.kind != "craft":
            return "", None
        # The name of a rare item, as the game writes it above the base.
        name = shown.title if shown is not None and shown.title and shown.title != title else ""
        tip = source_tip(Source(level=card.base.drop_level), self.language) if card.base.drop_level > 1 else None
        return " · ".join(filter(None, (name or base, self.rarity_name(), f"{self.level_name()} {card.base.level}"))), tip

    def head_chips(self):
        """What to know before a craft: how far a normal base carries, and that an item is only good for salvage."""
        card = self.card
        if card is None or card.kind != "craft":
            return []
        chips = self.base_chips() if card.rarity == "normal" else []
        if card.salvage:
            bench = self.text("Verwertungsbank", "Salvage Bench", "Salvage Bench")
            chips.append({"text": self.text("Zum Zerlegen", "For salvage"), "tip": (bench, self.text(
                "Darauf ist nichts, was sich zu behalten lohnt. Wegen Sockel oder Qualität gibt dir die "
                f"{bench} noch Material dafür.",
                "Nothing on it is worth keeping. For its sockets or quality the Salvage Bench still gives material."))})
        return chips

    def base_chips(self):
        """Whether the base and its item level reach the best tiers."""
        base, level, chips = self.card.base, self.level_name(), []
        if base.verdict == "top":
            chips.append({"text": self.text("Alle Top-Mods möglich", "Every top mod possible"), "tone": "good",
                          "sign": "check"})
        if base.missing:
            top = max(goal.top_level for goal in base.missing)
            missing = "\n".join(f"{shorten(self.goal_line(goal))}: T1 {self.text('ab', 'from')} {level} {goal.top_level}"
                                for goal in ordered_goals(base.missing))
            chips.append({"text": self.text(f"Alle T1 erst ab {level} {top}", f"All T1 only from {level.lower()} {top}"),
                          "tip": (self.text("Das bremst diese Basis", "What holds this base back"), missing)})
        if base.better:
            name = self.base_name(base.better)
            chips.append({"text": self.text(f"Besser: {name}", f"Better: {name}"), "tip": (name, self.text(
                f"Gleiche Mods, höchste Verteidigung dieser Art. Droppt ab {level} {base.better_level}.",
                f"Same modifiers, the highest defences of its kind. Drops from {level.lower()} {base.better_level}."))})
        return chips

    def goal_line(self, goal):
        return self.template(" / ".join(goal.lines))

    # ---- modifiers

    def sides(self):
        """[(caption, [row arguments], [(side and tier, line) behind the i])] of prefixes and suffixes."""
        card, found = self.card, []
        names = {"prefix": self.text("Präfix", "Prefix", "Prefix"), "suffix": "Suffix"}
        goals = () if card.mods else ordered_goals(card.base.goals)
        omens = self.omens()
        for index, side in enumerate(("prefix", "suffix")):
            if card.mods:
                rows = [{**self.mod_row(mod), "omen": omens.get(mod.place)} for mod in card.mods if mod.side == side]
                rows += [{"tile": "+", "text": self.text("frei", "free"), "grade": "free",
                          "ink": TILES["free"][1]}] * (card.free[index] if card.free else 0)
                found.append((names[side], rows, []))
                continue
            own = [goal for goal in goals if goal.side == side]
            found.append((self.text(f"Kann als {names[side]}", f"Can roll as {names[side].lower()}"),
                          [self.goal_row(goal) for goal in own[:MOST_GOALS]],
                          [(self.place_word(goal), shorten(self.goal_line(goal))) for goal in own[MOST_GOALS:]]))
        return found

    def goal_row(self, goal):
        level = self.level_name()
        facts = self.text(f"Das höchste Tier, das diese Basis mit ihrer {level} erreicht.",
                          "The highest tier this base reaches at its item level.",
                          f"Das höchste Tier, das diese Base mit ihrem {level} erreicht.")
        if goal.tier > 1:
            facts += self.text(f"\nT1 ab {level} {goal.top_level}.", f"\nT1 from item level {goal.top_level}.")
        return {"tile": self.place_word(goal), "text": shorten(self.goal_line(goal)), "grade": "strong",
                "line": " / ".join(goal.lines), "tip": (self.goal_line(goal).replace(" / ", "\n"), facts)}

    def mods(self, sheet, width, y):
        """Prefixes and suffixes side by side as two cards of one height, one below the other in a narrow view;
        returns where the next card starts."""
        px, gap = self.px, self.px(9)
        sides = [side for side in self.sides() if side[1]]
        if not sides:
            return y
        beside = width >= px(TWO_COLUMNS) and len(sides) > 1
        column = (width - gap) / 2 if beside else width
        boxes, top = [], y
        for index, (caption, rows, more) in enumerate(sides):
            x0 = index * (column + gap) if beside else 0
            left, right = x0 + px(11), x0 + column - px(8)
            bottom = self.caption(sheet, left, top + px(9), caption)
            for row in rows:
                bottom = self.row(sheet, left, right, bottom, **row)
            if more:
                bottom = sheet.chips(left, right, bottom + px(4), [{
                    "text": self.text(f"{len(more)} weitere", f"{len(more)} more"), "tone": "dim",
                    "tip": (caption, "\n".join(f"{place} {text}" for place, text in more))}],
                    size=9, height=24, over=self.palette.card)
            bottom += px(7)
            boxes.append((x0, top, x0 + column, bottom))
            if not beside:
                top = bottom + gap
        bottom = max(box[3] for box in boxes)
        for index, (x0, y0, x1, y1) in enumerate(boxes):
            self.box(sheet, x0, y0, x1, bottom if beside else y1, f"side{index}")
        return self.legend(sheet, px(3), bottom + px(6)) + gap

    def legend(self, sheet, x, y):
        """What the colours of the lines above mean, only those that are there; returns the bottom."""
        px, font = self.px, self.font(9)
        kinds = [kind for kind in COLORED if any(mod.kind == kind for mod in self.card.mods)]
        if not kinds:
            return y - px(6)
        tall = linespace(sheet, font)
        for kind in kinds:
            words = self.text(*KINDS[kind]).capitalize()
            sheet.said.append(words)
            sheet.create_rectangle(x, y + tall / 2 - px(5), x + px(10), y + tall / 2 + px(5), fill=COLORED[kind], width=0)
            sheet.create_text(x + px(15), y + tall / 2, text=words, anchor="w", font=font, fill=self.palette.muted)
            x += px(15) + measure(sheet, font, words) + px(14)
        return y + tall

    # ---- the next craft

    def advice(self):
        """(material, sign, title, chips, tip) of the lower card."""
        card = self.card
        if card.state == "open":
            step = card.steps[0]
            return step.names[0], "", self.material_name(step.names[0]), self.step_chips(step), None
        if card.state == "unidentified":
            return "Scroll of Wisdom", "", self.text("Erst identifizieren", "Identify it first"), [], None
        if card.state == "frozen":
            return "", "close", self.text("Lässt sich nicht mehr craften", "Can no longer be crafted"), [], None
        if card.state == "done":
            title = self.text("Fertig", "Finished")
            return "", "check", title, [], (title, self.text(
                "Jeder Platz ist belegt, und mindestens die Hälfte der Mods ist gut. Ein weiterer Orb nähme dir eher "
                "einen davon weg.", "Every place is taken and at least half of the modifiers are good. Another orb "
                "would sooner take one of them away."))
        if any(veiled_side(line) for line in card.unread):
            well = self.text("Brunnen der Seelen", "Well of Souls", "Well of Souls")
            taken = card.whittled.taken if card.whittled else ()
            whittle = ""
            if len(taken) == 1 and taken[0] not in {mod.place for mod in card.mods}:
                # It has no row of its own to carry the omen's picture.
                orbs = f"{self.material_name('Chaos Orb')} + {self.material_name(WHITTLING)}"
                whittle = "\n" + self.text(f"{orbs} würde diesen verborgenen Mod ersetzen.",
                                           f"{orbs} would replace this hidden modifier.")
            return "", "spark", well, [], (well, self.text(
                "Das Item verbirgt noch einen entweihten Mod. Decke ihn zuerst auf, dann steht fest, welche Plätze "
                "frei sind.", "The item still hides a desecrated modifier. Reveal it first, then it is clear which "
                "places are free.", "Das Item verbirgt noch einen Desecrated Modifier. Decke ihn zuerst auf, dann "
                "steht fest, welche Plätze frei sind.") + whittle)
        unread = "\n".join(self.line(line) for line in card.unread)
        return "", "mod_ring", self.text("Nicht jeder Mod erkannt", "Not every mod recognized"), [], (
            self.text("Kein Rat ohne sichere Plätze", "No advice without certain places"), self.text(
                "Das Runbook weiß nicht sicher, welche Plätze frei sind, und rät deshalb zu keinem Craft.",
                "The Runbook does not know for certain which places are free, so it suggests no craft.")
            + (f"\n\n{unread}" if unread else ""))

    def share(self, chance, about=False):
        """"85 %", or "44–68 %" where the orb may add a prefix or a suffix."""
        low, high = (percent(value, self.language) for value in chance)
        return ("≈ " if about else "") + (high if low == high else f"{low.removesuffix(' %')}–{high}")

    def step_chips(self, step):
        chips = []
        if step.lines:
            chips.append({"text": shorten(self.template(" / ".join(step.lines))), "tone": "good", "sign": "check"})
        elif step.chance:
            share = self.share(step.chance, step.about)
            chips.append({"text": self.text(f"{share} guter Mod", f"{share} good mod"),
                          "tone": "good" if step.chance[1] >= .5 else "plain", "tip": self.chance_tip(step)})
        else:
            _, title, note = self.weights_text()
            chips.append({"text": self.text("Chance unbekannt", "Chance unknown"), "tone": "dim",
                          **({"tip": (title, note)} if title else {})})
        if step.risk:
            risk = percent(step.risk, self.language)
            chips.append({"text": self.text(f"{risk} Verlust", f"{risk} loss"), "tone": "bad", "tip": (
                self.text("Verlustrisiko", "Risk of loss"), self.text(
                    f"In {risk} der Fälle entfernt der Orb einen Mod, den du behalten willst.",
                    f"In {risk} of all cases the orb removes a modifier worth keeping."))})
        if price := self.price(step.names):
            chips.append({"text": price})
        return chips

    def chance_tip(self, step):
        first = self.text("Gut heißt: ein Mod, den die Karte grün oder blau zeigt.",
                          "Good means a modifier the card shows in green or blue.")
        if step.strong and step.strong != step.chance:
            share = self.share(step.strong, step.about)
            first += self.text(f" Ein grüner kommt in {share}.", f" A green one comes in {share}.")
        parts = [first]
        if len(step.sides) > 1 and step.chance[0] != step.chance[1]:
            parts.append(self.text("Eine Spanne, weil ein Präfix oder ein Suffix kommen kann.",
                                   "A span, because a prefix or a suffix may come.",
                                   "Eine Spanne, weil ein Prefix oder ein Suffix kommen kann."))
        others = [f"{self.material_name(other.names[0])}: {self.share(other.chance, other.about)}"
                  for other in self.card.steps[1:] if other.chance]
        if others:
            parts.append("\n".join(others))
        return self.text("So oft kommt ein guter Mod", "How often a good mod comes"), "\n\n".join(parts)

    def price(self, names):
        """What the craft costs, "" in SSF mode and while the market has not answered."""
        market = getattr(self.app, "market", None)
        if self.dialog.SSF or market is None or not getattr(self.app, "website_enabled", True):
            return ""
        from poe2_item_actions import trade_league_name

        try:
            state = market.get("Currency", online=True, league=trade_league_name(self.dialog.league.get()))
        except (OSError, ValueError):
            return ""
        prices = crafting.Prices([getattr(state, "snapshot", None)])
        price = prices.of(names)
        return prices.label(price, self.language) if price else ""

    def next_craft(self, sheet, width, y):
        """The orb large in a disc, its name, its odds, and the way into the workbench."""
        px, card = self.px, self.palette.card
        picture, sign, title, chips, tip = self.advice()
        size, pad, top, gap = px(64), px(12), y, px(8)
        middle = y + pad + size / 2
        sheet.paint.disc(pad + size / 2, middle, size, mix_color(card, self.palette.text, .05), over=card)
        if picture and money_art(picture):
            sheet.material(picture, pad + size / 2, middle, px(52))
        else:
            tone = TILES["strong" if sign == "check" else "weak"][1]
            sheet.paint.image(sign_icon(sheet, sign or "spark", px(30), tone), pad + size / 2, middle)
        left, right, bold = pad + size + px(14), width - pad, self.font(14, "bold")
        info = px(30) if tip else 0
        used = sum(sheet.chip_size(chip, 10) for chip in chips) + gap * max(0, len(chips) - 1)
        beside = bool(chips) and left + measure(sheet, bold, title) + info + px(16) + used <= right
        room = right - left - info - (used + px(16) if beside else 0)
        lines = wrap_lines(sheet, bold, title, room)
        # The words stand in the disc's middle; the chips beside the name, below it where the line is too short.
        # A state that asks for no craft (finished, corrupted, not sure) is no "next craft".
        caption = self.text("Nächster Craft", "Next craft") if self.card.state in ("open", "unidentified") else ""
        block = len(lines) * round(linespace(sheet, bold) * 1.1)
        if caption:
            block += round(linespace(sheet, self.font(10, "bold")) * 1.1) + px(2)
        if chips and not beside:
            block += px(32)
        line = max(y + pad, middle - block / 2)
        if caption:
            line = sheet.words(left, line, caption, 10, "bold", fill=self.palette.muted) + px(2)
        bottom = sheet.words(left, line, title, 14, "bold", width=room)
        if tip:
            end = left + max(measure(sheet, bold, each) for each in lines)
            sheet.info(end + px(18), (line + bottom) / 2, card, tip=tip)
        if beside:
            sheet.chips(right - used, right + 1, middle - px(13), chips, size=10, height=26, over=card)
        elif chips:
            bottom = sheet.chips(left, right, bottom + px(6), chips, size=10, height=26, over=card)
        y = max(top + 2 * pad + size, bottom + pad)
        if self.can_open_workbench():
            y = sheet.button(pad, y, width - pad, self.text("In der Werkbank öffnen", "Open in the workbench"),
                             self.open_workbench, size=11, height=34) + pad
        self.box(sheet, 0, top, width, y, "next")
        return y

    def can_open_workbench(self):
        """Not for a corrupted or mirrored item: no craft works on it any more."""
        return self.card.state != "frozen" and callable(getattr(self.app, "open_crafting_window", None))

    def open_workbench(self):
        """The item as copied on the crafting workbench: its base, rarity, level and modifiers with tier and roll. One
        that just came from there lies there still, with its wishes and steps."""
        try:
            result = read_item(self.dialog.raw, self.db)
        except ImportProblem:
            return
        if (changed := getattr(self.dialog, "whatif", None)) is not None:
            # The way back shows what differs from the item in the game.
            result.seen, result.raw = result.raw, changed.origin.raw
        self.app.open_crafting_window()
        bench = getattr(self.app, "crafting_window", None)
        if bench is not None and not bench.holds(self.dialog.raw):
            bench.take_item(result, back=not self.dialog.SSF)
        self.dialog.close(to_game=False)  # it would lie over the workbench (Fabi, 24.12.2026)

    # ---- uniques and Lineage Supports

    def way(self, sheet, width, y):
        """"So kommst du hin": the keys, the map and the boss as numbered steps; another place follows below."""
        px, card, top = self.px, self.palette.card, y
        left, right = px(16), width - px(14)
        y = self.caption(sheet, left, y + px(12), self.text("So kommst du hin", "How to get there"))
        for index, place in enumerate(self.card.places[:WAYS]):
            if index:
                y = self.caption(sheet, left, y + px(6), self.text("oder", "or"))
            number = 0
            if place.access:
                number += 1
                y = self.keys(sheet, left, right, y, number, place.access)
            if place.map:
                number += 1
                y = self.row(sheet, left, right, y, str(number), place.map[self.language], "weak", size=12) + px(8)
            title, before = place_title(place, self.language), y
            y = self.row(sheet, left, right - px(30), y, "", title, "strong", sign="check", size=12, weight="bold")
            if place.hint or place.anywhere:
                words = place_lines(place, self.language)
                start = px(TILE + TILE_GAP)
                end = left + start + min(measure(sheet, self.font(12, "bold"), title), right - left - start - px(30))
                sheet.info(end + px(20), (before + y) / 2, card, tip=(title, words[-1]))
            y += px(8)
        y += px(6)
        self.box(sheet, 0, top, width, y, "way")
        return y

    def keys(self, sheet, left, right, y, number, access):
        """The step "Zugang" with a picture of every key; a key without one by its name."""
        px, size = self.px, self.px(46)
        middle, font = y + size / 2, self.font(12)
        word = self.text("Zugang", "Access")
        sheet.said.append(f"{number} {word}")
        x = self.tile(sheet, left, middle, str(number), "weak") + px(TILE_GAP)
        sheet.create_text(round(x), round(middle), text=word, anchor="w", fill=self.palette.text, font=font)
        x += measure(sheet, font, word) + px(14)
        for english, german in access:
            name = german if self.language == "de" else english
            pictured = bool(money_art(english))
            wide = size if pictured else sheet.chip_size({"text": name})
            if x + wide > right:
                x, y, middle = left + px(TILE + TILE_GAP), y + size + px(4), middle + size + px(4)
            if not pictured:
                x = sheet.chip(x, middle, name, over=self.palette.card) + px(8)
                continue
            ident = f"key{len(sheet.said)}"
            sheet.said.append(name)
            sheet.material(english, x + size / 2, middle, size, tags=(ident,))
            sheet.tips[ident] = (name, "")
            x += size + px(6)
        return y + size + px(8)

    def rolls(self, sheet, width, y):
        """A unique nobody knows a place of: each value with how far up its range it rolled."""
        px, card, top = self.px, self.palette.card, y
        left, right, bar = px(16), width - px(16), px(130) if width >= px(TWO_COLUMNS) else px(76)
        y = self.caption(sheet, left, y + px(12), self.text("So gut sind die Werte gerollt", "How well the values rolled"))
        for rolled in self.card.rolls:
            quality, before = rolled.roll.quality, y
            grade, text = roll_grade(quality), self.line(rolled.line)
            low, high = (f"{value:g}" if self.language == "en" else f"{value:g}".replace(".", ",")
                         for value in (rolled.roll.low, rolled.roll.high))
            y = self.row(sheet, left, right - bar - px(12), y, percent(quality, self.language), shorten(text), grade,
                         line=rolled.line, dim=grade == "weak",
                         tip=(text, self.text(f"Möglich sind {low} bis {high}.", f"It can roll {low} to {high}.")))
            middle, start = (before + y) / 2, right - bar
            track = mix_color(card, self.palette.text, .12)
            sheet.paint.box(start, middle - px(4), right, middle + px(4), px(4), track, over=card)
            if quality > 0:
                sheet.paint.box(start, middle - px(4), max(start + px(8), start + bar * quality), middle + px(4), px(4),
                                TILES[grade][1], over=track)
            y += px(4)
        y += px(9)
        self.box(sheet, 0, top, width, y, "rolls")
        return y

    def nothing(self, sheet, width, y):
        """Neither place nor roll: what a currency does, else that there is nothing to say yet."""
        px, top, kind = self.px, y, self.card.kind if self.card is not None else ""
        words = self.material_effect(self.card.name) if kind == "other" else ""
        if kind in ("unique", "gem"):
            words = self.text("Noch kein bestätigter Fundort.", "No confirmed place yet.")
        words = words or self.text("Dafür gibt es hier noch keinen Tipp.", "There is no tip for this yet.")
        y = sheet.words(px(16), y + px(14), words, 11, width=width - px(32)) + px(14)
        self.box(sheet, 0, top, width, y, "nothing")
        return y
