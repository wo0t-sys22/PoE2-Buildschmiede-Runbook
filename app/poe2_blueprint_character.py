"""The reading view's second tab, "Dein Charakter": gear, skills and values of the phase (draft B, Fabi 22.12.2026).

Two views share the place. The gear view (draft b1) has the values on the left, the gear as the game lays it out, the
chosen item's tooltip with its ways to get it on the right, and the skills below. A click on a skill opens the skills
view (draft b2): the list, the skill among its supports, and the chosen gem.
"""

import math
import re
import tkinter as tk

from poe2_atlas_looks import SlimScroll, fit, linespace, measure, wrap_lines
from poe2_blueprint_art import disc
from poe2_blueprint_data import SENTENCE, SLOT_WEIGHT, Item, Stat, say, shorten
from poe2_blueprint_match import telling_mods
from poe2_blueprint_pieces import SHARP, PlanTab, fitting, place_sign, set_name, shown_name, slot_kind, wish
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import RoundCard
from poe2_build_import_interface_workspace import SHORT_NAMES
from poe2_build_items import _gear_data, render_item_card
from poe2_build_loadout import CHARM_SLOTS, resolve_asset, slot_label
from poe2_lexicon import GERMAN_ITEM_TYPES, is_lineage_support
from poe2_overlay_theme_art import mix_color
from poe2_sheet import ART_LIMIT, Sheet

POOLS = {"energyShield": "#75b9be", "life": "#e58a85", "mana": "#7798d1"}
RESISTS = {"fire": "#eb9778", "cold": "#8ec1ec", "lightning": "#e1c46d", "chaos": "#d6a1e9"}
COLUMNS = 1.25, .72, 1.35, .72, 1.25  # of the gear, as in the game: weapon, ring, body, ring, off hand
GEAR_WIDTH = 980  # the gear does not spread any further
CELL = 124  # the narrowest place of a skill in the strip
SUPPORT, SUPPORT_LEAST = 29, 25  # the pictures of its supports there; what finds no room is counted
SHORT_LINE = 165  # letters of the guide's words about an item or gem
LONG_ENOUGH = {False: 24, True: 60}  # letters: a gem's own text says more than "X ist ein T2-Support."
ORIGIN = "Woher?", "Where from?"
# A sentence that leans on the one before it says little by itself; one that carries on belongs to the one before.
LOOSE = re.compile(r"^(?:Nach|Danach|Dann|Damit|Bis|Dafür|Dazu|Then|After|(?:Das|That|This)(?= [a-zäöü]))\b|"
                   r"\b(?:dafür|dabei)\b")
CARRY_ON = re.compile(r"(?:Er|Sie|Es|Das|Die|It|They|This) [a-zäöü]")
# How a guide calls a place that has no class of its own to go by: German and English.
SLOT_WORDS = {"main1": ("Waffe", "Weapon"), "helm": ("Helm", "Helmet"),
              "body": ("Körperrüstung", "Brust", "Body Armour"), "gloves": ("Handschuh", "Gloves"),
              "boots": ("Stiefel", "Boots"), "amulet": ("Amulett", "Amulet"), "ring": ("Ring",),
              "belt": ("Gürtel", "Belt"), "charm": ("Charm",), "life": ("Lebensfläschchen", "Lebensflasche", "Life Flask"),
              "mana": ("Manafläschchen", "Manaflasche", "Mana Flask")}


def guide_line(texts, *names, lead=False):
    """What the guide says about something, in a sentence or two; "" where it does not name it. texts: (heading, text)
    in their order; names: groups of words, the most telling group first. A block whose heading starts with the name
    is about it as a whole. lead: only a sentence that starts with the name, so not one that merely counts it."""
    for group in names:
        words = "|".join(re.escape(name) for name in group if name)
        if not words:
            continue
        found = re.compile(rf"(?:{words})(?= [^\W\d_A-ZÄÖÜ])" if lead else
                           rf"\b(?:Beispiel)?(?:{words})(?:e|s|n|en|es)?\b", 0 if lead else re.IGNORECASE)
        for heading, text in texts:
            # Lists of bases and modifiers are no sentences.
            if text.count(" · ") + text.count("→") > 1:
                continue
            sentences = SENTENCE.split(" ".join(text.split()))
            if " · " in heading:
                if group is names[0] and re.match(words, heading):
                    return shorten(" ".join(sentences), SHORT_LINE)
                continue
            for index, line in enumerate(sentences):
                if LOOSE.search(line) or not (found.match(line) if lead else found.search(line)):
                    continue
                kept = sentences[index:index + 2]
                if len(sentences) > 2 and not CARRY_ON.match(kept[-1]):
                    kept = kept[:1]
                if len(kept := " ".join(kept)) >= LONG_ENOUGH[lead]:
                    return shorten(kept, SHORT_LINE)
    return ""


def guide_texts(phase, topic):
    """(heading, text) of what the guide writes on "craft" or "skills" in a phase."""
    blocks = [(row.get("title") or "", row.get("text") or "") for row in phase.stage.get("guideBlocks") or ()
              if row.get("topic") == topic]
    told = {text.strip() for _title, text in blocks}
    return [("", line) for line in phase.view[topic] if line.strip() not in told] + blocks


def item_line(phase, item):
    base = item.gear.get("base") or item.base or item.name
    kind = (_gear_data()["bases"].get(base) or {}).get("type") or ""
    # "Trap" is what the guides call the skills.
    kinds = () if kind == "TrapTool" else (GERMAN_ITEM_TYPES.get(kind, ""), kind)
    return guide_line(guide_texts(phase, "craft"), (item.name, item.identity), (base, item.base), kinds,
                      SLOT_WORDS.get(item.slot) or SLOT_WORDS.get(slot_kind(item.slot), ()))


def gem_line(phase, gem):
    return gem.note or guide_line(guide_texts(phase, "skills"), (gem.name, short_name(gem.name)), lead=True)


def short_name(name):
    """"Kelari, the Tainted Sands" -> "Kelari"."""
    return name.split(", ")[0]


def gem_record(gem, language):
    asset = resolve_asset(gem.kind, {"id": gem.id}, language)
    return (asset.record if asset else None) or {}


def clamp(value, low, high):
    return max(low, min(value, high))


class CharacterTab(PlanTab):
    def build(self):
        self.mode, self.origins = "gear", {}  # what stands behind the "Woher?" of a place
        self.slot, self.weapon_set = "body", 1
        self.skill, self.gem = None, None  # (gem id, weapon set) of a skill; a support's id, "" for the skill itself
        self.pages = {name: tk.Frame(self.frame, bg=self.owner.palette.shell) for name in ("gear", "skills")}
        self.build_gear(self.pages["gear"])
        self.build_skills(self.pages["skills"])
        self.show_page("gear")

    def show_page(self, mode):
        self.mode = mode
        for name, page in self.pages.items():
            if name == mode:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()

    def sheets(self):
        return [*super().sheets(), self.strip]

    def refresh(self):
        """Keeps the chosen place and skill over the phases, as far as the phase has them."""
        self.origins.clear()
        items, skills = self.phase.items, self.phase.skills
        if not self.set_two:
            self.weapon_set = 1
        if self.slot not in items:
            self.slot = max(items, key=lambda slot: SLOT_WEIGHT.get(slot, 0), default="body")
        if skills and self.current is None:
            self.choose_skill(self.lead, draw=False)
        elif skills and self.gem and self.chosen_gem.id != self.gem:
            self.gem = self.first_gem(self.current)
        self.draw()

    def draw(self):
        if self.mode == "gear":
            self.values.draw()
            self.doll.draw()
            self.strip.draw()
            self.show_item()
        else:
            for panel in (self.list, self.orbit, self.card):
                panel.draw()

    def reveal(self, section, target=None, tree_scope=None):
        if section == "craft":
            if target is not None and target not in self.phase.items:
                return False
            self.show_page("gear")
            self.choose_slot(target or self.slot)
            return True
        if section == "skills" and self.phase.skills:
            place = (self.lead, None) if target is None else self.find_gem(target)
            if place is None:
                return False
            self.open_skill(*place)
            return True
        return False

    @staticmethod
    def place(widget, x, y, width, height):
        box = {"x": round(x), "y": round(y), "width": max(1, round(width)), "height": max(1, round(height))}
        known = widget.place_info()
        if not known or any(int(known[key]) != value for key, value in box.items()):
            widget.place(**box)

    # The gear view -----------------------------------------------------------------------------------------------

    def build_gear(self, page):
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        self.values = self.panel(self.draw_values, parent=page)
        self.doll = self.panel(self.draw_doll, parent=page)
        self.note = self.panel(self.draw_note, foot=self.draw_note_foot, parent=page)
        self.note_foot = self.note.sheets[-1]
        self.rail = RoundCard(page, owner.looks, fill=colors.card, edge=colors.card, ground=colors.shell, padx=8,
                              pady=10, radius=px(16))
        self.strip = Sheet(self.rail.body, owner, self.draw_strip, colors.card)
        self.strip.pack(fill="both", expand=True)
        self.tip = SlimScroll(page, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.tip_card, self.tip_item, self.tip_fits = None, None, True
        self.right = None  # x, width and height of the column with the tooltip
        self.needed, self.brief = None, False  # the tooltip's height, and whether the card below hides its words
        page.bind("<Configure>", self.place_gear)
        self.tip.canvas.bind("<Configure>", self.fit_tip, add="+")
        self.tip.body.bind("<Configure>", self.place_item, add="+")
        for sheet in self.note.sheets:
            sheet.bind("<Configure>", self.place_item, add="+")

    def place_gear(self, _event=None):
        """The columns and the strip take their share of the window; the gear gets what is left."""
        page, px = self.pages["gear"], self.owner.px
        width, height = page.winfo_width(), page.winfo_height()
        if width <= 1:
            return
        gap = px(16)
        low = clamp(height * .245, px(150), px(196))
        high = height - low - gap
        left, right = clamp(width * .2, px(184), px(290)), clamp(width * .3, px(280), px(440))
        self.place(self.values, 0, 0, left, high)
        self.place(self.doll, left + gap, 0, width - left - right - 2 * gap, high)
        self.place(self.rail, 0, height - low, width, low)
        if self.right != (width - right, right, high):
            self.right, self.needed = (width - right, right, high), None
        self.place_item()
        if self.strip.room != round(low - 2 * px(10)):
            self.strip.room = round(low - 2 * px(10))
            self.strip.follow()

    def place_item(self, _event=None):
        """The item's tooltip at its own height; the card with the ways to get it fills the column below. Next to a long
        tooltip the card keeps its words behind an i, and what is longer still scrolls."""
        if self.right is None:
            return
        px, (x, width, height) = self.owner.px, self.right
        if self.tip_card is None:
            self.tip.frame.place_forget()
            self.place(self.note, x, 0, width, height)
            return
        gap, needed = px(16), self.tip.body.winfo_reqheight()
        if needed != self.needed:  # its lines have found their width
            self.needed = needed
            self.draw_note_card(False)
        if needed > height - gap - self.note_height() and not self.brief:
            self.draw_note_card(True)
        room = max(height - gap - self.note_height(), min(height * .36, needed))
        room = min(room, height - gap - self.foot_height())  # the buttons never leave the card
        shown = min(needed, room)
        self.place(self.tip.frame, x, 0, width, shown)
        self.place(self.note, x, shown + gap, width, height - gap - shown)
        if (needed <= room) != self.tip_fits:
            self.tip_fits = needed <= room
            self.fit_tip()

    def foot_height(self):
        """The card below the tooltip without its words."""
        return int(self.note_foot["height"]) + self.owner.px(38)

    def note_height(self):
        return int(self.note.sheet["height"]) + self.foot_height()

    def draw_note_card(self, brief):
        self.brief = brief
        self.note.draw()

    def fit_tip(self, _event=None):
        """The tooltip takes the whole column; only while it scrolls it leaves the bar its gutter."""
        gutter = 0 if self.tip_fits else self.owner.px(10)
        self.tip.canvas.itemconfigure(self.tip.slot, width=max(1, self.tip.canvas.winfo_width() - gutter))

    @property
    def item(self):
        return self.phase.items.get(self.slot)

    @property
    def set_two(self):
        return any(slot in self.phase.items for slot in ("main2", "off2"))

    def choose_slot(self, slot):
        self.slot = slot
        if slot_kind(slot) in ("main", "off"):
            self.weapon_set = int(slot[-1])
        self.draw()

    def choose_set(self, weapon_set):
        self.weapon_set, kind = weapon_set, slot_kind(self.slot)
        if kind in ("main", "off"):
            self.slot = f"{kind}{weapon_set}" if f"{kind}{weapon_set}" in self.phase.items else f"main{weapon_set}"
        self.draw()

    def draw_values(self, sheet, width):
        owner, colors, px, phase = self.owner, self.owner.palette, self.owner.px, self.phase
        pools = [stat for stat in phase.stats(*POOLS, weapon_set=self.weapon_set) if stat.value > 1]
        # The larger pool leads; the others stand below it.
        pools.sort(key=lambda stat: (stat.key == "mana", -stat.value))
        known = {stat.key: stat for stat in phase.stats(*RESISTS, weapon_set=self.weapon_set)}
        # A resistance nothing gives is 0, and that is worth seeing.
        resists = [known.get(key) or Stat(key, "", 0, "0%", "partial") for key in RESISTS] if known or pools else []
        rest = pools[1:]
        name, half = phase.ascendancy or phase.class_name, width / 2
        labels = [say(owner.language, *SHORT_NAMES[stat.key], SHORT_NAMES[stat.key][1]) for stat in resists]

        def line(*font):
            return round(linespace(sheet, sheet.font(*font)) * 1.1)

        # A ring's name stands beside it, in a narrow card below it.
        size = min(fitting(sheet, label, 12, 8, half - px(74))[0] for label in labels or [""])
        beside = size > 10
        if not beside:
            size = min(fitting(sheet, label, 11, 8, half - px(6))[0] for label in labels)
        font, tall = sheet.font(size, "bold"), px(58) if beside else px(54) + line(size, "bold")
        # The picture takes what the values leave, the rings stand at the card's foot.
        low = max(0, tall * ((len(resists) + 1) // 2) - px(8))
        below = low + px(6) + (line(12) + px(16)) * bool(name) + sum(
            line(points, "bold") + line(11) + px(3) for points, there in ((25, pools), (19, rest)) if there)
        room, middle, y = sheet.room or px(480), width / 2, 0
        size = clamp(room - below, px(68), min(width - px(16), px(218)))
        spare = max(0, room - below - size)
        if picture := disc(sheet, phase.art, size, zoom=1.12):
            sheet.paint.image(picture, middle, size / 2)
            y = size + px(8)
        if name:
            y = sheet.words(middle, y, name, 12, fill=colors.muted, align="center", width=width) + px(8)
        y += spare / 3
        if pools:
            y = self.draw_pool(sheet, pools[0], middle, y, width, 25) + px(6)
        for index, stat in enumerate(rest):
            part = width / len(rest)
            bottom = self.draw_pool(sheet, stat, part * (index + .5), y, part, 19) + px(6)
            y = bottom if index == len(rest) - 1 else y
        if pools or resists:
            text = owner.text("Gerechnet aus Level, Passivbaum und Ausrüstung dieser Phase. Einzelne Boni kennt die "
                              "Rechnung noch nicht, im Spiel können die Werte etwas abweichen.",
                              "Worked out from the level, passive tree and gear of this phase. A few bonuses are not "
                              "covered yet, so the values in the game can differ a little.")
            if any(stat.before_penalty for stat in resists):
                text += owner.text(" Bei den Widerständen fehlt noch der Abzug aus der Kampagne.",
                                   " The resistances do not include the campaign penalty yet.")
            sheet.info(width - px(10), px(10), sheet.ground, tip=(owner.text("Diese Werte", "These values"), text))
        y = max(y + px(6), sheet.room - low)
        for index, (stat, label) in enumerate(zip(resists, labels)):
            left, top = half * (index % 2), y + tall * (index // 2)
            if beside:
                self.draw_resist(sheet, stat, label, font, left + px(27), top, px(50), (left + px(60), top + px(25)),
                                 "w")
            else:
                middle = left + half / 2
                self.draw_resist(sheet, stat, label, font, middle, top, px(44), (middle, top + px(46)), "n")
        return y + low

    def draw_pool(self, sheet, stat, middle, y, width, size):
        size, _lines = fitting(sheet, stat.text, size, 12, width)
        y = sheet.words(middle, y, stat.text, size, "bold", align="center")
        size, _lines = fitting(sheet, stat.label, 11, 8, width - self.owner.px(4), weight="normal")
        return sheet.words(middle, y - self.owner.px(3), stat.label, size, fill=POOLS[stat.key], align="center",
                           width=width, limit=1)

    def draw_resist(self, sheet, stat, label, font, x, y, size, place, anchor):
        """A ring around the middle x from y downwards, and its name at a place."""
        colors, px, color = self.owner.palette, self.owner.px, RESISTS[stat.key]
        middle, share = y + size / 2, clamp(stat.value / (stat.cap or 75), 0, 1)
        sheet.paint.ring(x, middle, size, px(5), ((0, share, color),) if share else (),
                         track=mix_color(sheet.ground, colors.text, .1))
        number = stat.text.rstrip("%")
        sheet.create_text(round(x), round(middle), text=number, fill=colors.text, font=sheet.font(11, "bold"))
        sheet.create_text(round(place[0]), round(place[1]), text=label, fill=color, font=font, anchor=anchor)
        sheet.said += [number, label]

    def places(self):
        """The slots that are shown beside those every character has."""
        return self.phase.items

    def more_places(self):
        """What the last row of the places ends with (the editor's + for another jewel socket)."""
        return ()

    def flasks(self):
        items = self.places()
        return ("flask1", "flask2") if "flask1" in items or "flask2" in items else ("lifeFlask", "manaFlask")

    def charms(self):
        """The charms the phase has, and as many free places as make three."""
        items = self.phase.items
        found = [slot for slot in (f"charm{index}" for index in range(1, CHARM_SLOTS + 1)) if slot in items]
        free = [slot for slot in ("charm1", "charm2", "charm3") if slot not in found][:max(0, 3 - len(found))]
        return sorted(found + free)

    def draw_doll(self, sheet, width):
        """The places as in the game: weapon, body and off hand high, the small ones between them, the flasks below."""
        px = self.owner.px
        total, gap = max(sheet.room, px(330)), px(10)
        wide = min(width, px(GEAR_WIDTH))
        unit = (wide - 4 * gap) / sum(COLUMNS)
        columns, x = [], (width - wide) / 2
        for share in COLUMNS:
            columns.append((x, x + share * unit))
            x += share * unit + gap
        life, mana = self.flasks()
        rows = [[life, *self.charms(), mana]]
        if jewels := [slot for slot in (*self.places(), *self.more_places()) if slot not in SLOT_WEIGHT
                      and slot not in rows[0]]:
            rows += [jewels[at:at + 8] for at in range(0, len(jewels), 8)]
        height = total - gap * (2 + len(rows))
        small, low, top = min(px(78), height * .16), height * .21, height * .235
        y1 = top + gap  # the body's upper and lower edge, then the gloves, belt and boots
        y2 = y1 + height - small * len(rows) - low - top
        y3 = y2 + gap
        side = (columns[1][1] - columns[1][0]) * 1.15  # of the rings and the amulet
        for slot, column, upper, lower in (
                (f"main{self.weapon_set}", 0, 0, y2), (f"off{self.weapon_set}", 4, 0, y2), ("helm", 2, 0, top),
                ("body", 2, y1, y2), ("amulet", 3, max(0, top - side), top), ("ring1", 1, max(y1, y2 - side), y2),
                ("ring2", 3, max(y1, y2 - side), y2), ("gloves", 0, y3, y3 + low), ("belt", 2, y3, y3 + low),
                ("boots", 4, y3, y3 + low)):
            self.draw_place(sheet, slot, *columns[column], upper, lower)
        y = y3 + low + gap
        for row in rows:
            part = (wide - gap * (len(row) - 1)) / len(row)
            for index, slot in enumerate(row):
                left = columns[0][0] + index * (part + gap)
                self.draw_place(sheet, slot, left, left + part, y, y + small)
            y += small + gap
        if self.set_two:
            self.draw_sets(sheet, *columns[1])
        return y - gap

    def draw_place(self, sheet, slot, x0, x1, y0, y1):
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        item, tag = self.phase.items.get(slot), f"slot:{slot}"
        fill = colors.tones["selected"][0] if slot == self.slot else colors.field
        sheet.paint.box(x0, y0, x1, y1, px(12), fill, tags=(tag,))
        width, height, x, middle = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
        size = min(width * .9, height * .84, px(176))
        if item and item.icon:
            sheet.art(item.icon, x, middle, size, tags=(tag,))
        else:
            # Without a picture an item shows the sign of its place, and its name where there is room for it.
            size, named = min(size, px(52)), item is not None and height > px(110) and width > px(70)
            middle -= px(12) if named else 0
            place_sign(sheet, slot, x, middle, size, fill, shade=1 if item else .4, tags=(tag,))
            if named:
                sheet.words(x, middle + size / 2 + px(6), shown_name(item), 10, "bold", align="center",
                            width=width - px(12), limit=2, tags=(tag,))
        sheet.click(tag, lambda: self.choose_slot(slot))
        label = slot_label(slot, owner.language)
        sheet.tips[tag] = (shown_name(item), label) if item else (label, owner.text("Noch frei", "Still empty"))

    def draw_sets(self, sheet, x0, x1):
        """The two weapon sets, beside the weapon."""
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        size = min(px(38), (x1 - x0 - px(8)) / 2)
        middle, y = (x0 + x1) / 2, px(4) + size / 2
        sheet.paint.box(middle - size - px(4), 0, middle + size + px(4), size + px(8), size / 2 + px(4), colors.rail)
        for number, roman in ((1, "I"), (2, "II")):
            x, tag, on = middle + size * (number - 1.5), f"set:{number}", number == self.weapon_set
            fill = colors.tones["selected"][0] if on else colors.rail
            sheet.paint.disc(x, y, size, fill, over=colors.rail, tags=(tag,))
            sheet.create_text(round(x), round(y), text=roman, fill=colors.text if on else colors.muted,
                              font=sheet.font(12, "bold"), tags=(tag,))
            sheet.said.append(roman)
            sheet.click(tag, lambda number=number: self.choose_set(number))
            sheet.tips[tag] = "", set_name(owner, roman)

    def show_item(self):
        """The tooltip in the game's look, made again only for another item."""
        item, owner = self.item, self.owner
        if item is not self.tip_item:
            old, self.tip_item, self.tip_card = self.tip_card, item, None
            if item is not None:
                self.tip_card = render_item_card(self.tip.body, item.card, owner.theme, px=owner.px, font=owner.font,
                                                 language=owner.language, app=owner.app, icon_size=72)
                self.tip_card.pack(fill="x")
                self.tip.bind_wheel(self.tip.canvas)
                self.tip.bind_wheel(self.tip_card)
                self.tip.canvas.yview_moveto(0)
            if old is not None:
                old.destroy()
        self.draw_note_card(False)
        self.note.top()
        self.place_item()

    def draw_note(self, sheet, width):
        """What the guide says about the item, else what it wants on it; below the level it needs and its origin."""
        owner, colors, px, item = self.owner, self.owner.palette, self.owner.px, self.item
        left, wide, y = px(4), width - px(8), 0
        if item is None:
            y = sheet.words(left, 0, slot_label(self.slot, owner.language), 15, "bold", width=wide)
            return sheet.words(left, y + px(4), owner.text("Hier ist noch nichts eingetragen.",
                                                           "Nothing planned here yet."), 12, fill=colors.muted,
                               width=wide)
        line, wishes = item_line(self.phase, item), [wish(text) for text in item.priorities[:5]]
        if not wishes and item.rarity != "unique":
            wishes = list(dict.fromkeys(mod.text for mod in telling_mods(self.phase, item)))[:3]
        look, chips = owner.text("Darauf achten", "Look for"), []
        if self.brief and (line or wishes):
            chips.append({"text": owner.text("Vom Guide", "From the guide") if line else look,
                          "tip": (shown_name(item), line or "\n".join(wishes))})
        elif line:
            y = sheet.words(left, 0, line, 13, width=wide) + px(12)
        elif wishes:
            y = sheet.words(left, 0, look, 12, "bold") + px(8)
            y = sheet.chips(px(2), width - px(2), y, [{"text": text} for text in wishes]) + px(12)
        if item.level and not item.requires:  # else it stands in the tooltip
            chips.append({"text": owner.text(f"ab Level {item.level}", f"from level {item.level}")})
        if tip := self.item_origin(item):
            chips.append({"text": self.owner.text(*ORIGIN), "tip": tip})
        return sheet.chips(px(2), width - px(2), y, chips) if chips else max(0, y - px(12))

    def item_origin(self, item):
        """Where a unique drops, or from which item level the base does; None where nobody has written it down."""
        from poe2_item_actions import trade_item
        from poe2_item_source import item_source, source_tip

        if item.slot not in self.origins:
            listing = trade_item(item.gear)
            source = item_source(listing) if hasattr(listing, "filters") else None
            self.origins[item.slot] = source_tip(source, self.owner.language)[1] if source else ""
        text = self.origins[item.slot]
        return (shown_name(item), text) if text else None

    def draw_note_foot(self, sheet, width):
        owner, px, item = self.owner, self.owner.px, self.item
        if item is None:
            return sheet.button(0, 0, width, owner.text("Item wählen", "Choose an item"), self.swap_item, tone="plain",
                                height=42)
        y = sheet.button(0, 0, width, owner.text("Auf Trade suchen", "Search on Trade"),
                         lambda: owner.open_trade(item), sign="external") + px(10)
        pair = [(owner.text("Item tauschen", "Swap item"), self.swap_item)]
        if item.rarity != "unique":  # nobody crafts a unique
            pair.insert(0, (owner.text("Selbst craften", "Craft it"), lambda: owner.craft(owner.phase, item.slot)))
        part = (width - px(10) * (len(pair) - 1)) / len(pair)
        size = min(fitting(sheet, text, 12, 9, part - px(28))[0] for text, _command in pair)
        for index, (text, command) in enumerate(pair):
            left = index * (part + px(10))
            bottom = sheet.button(left, y, left + part, text, command, tone="plain", size=size, height=42)
        return bottom

    def swap_item(self):
        self.owner.edit("craft", self.slot)

    def draw_strip(self, sheet, width):
        """The skills with their supports; a click opens the skills view there."""
        owner, colors, px, skills = self.owner, self.owner.palette, self.owner.px, self.phase.skills
        room = sheet.room or px(160)
        if not skills:
            half = min(width, px(300)) / 2
            sheet.button(width / 2 - half, room / 2 - px(23), width / 2 + half,
                         owner.text("Fertigkeiten eintragen", "Add skills"),
                         lambda: owner.edit("skills"), tone="plain", height=46)
            return room
        # In a narrow window the last place counts the skills that do not fit.
        most = max(3, int(width // px(CELL)))
        shown = skills if len(skills) <= most else skills[:most - 1]
        places = len(shown) + (len(shown) < len(skills))
        cell = min(width / places, px(230))
        x = (width - cell * places) / 2
        names = [short_name(skill.name) for skill in shown]
        room_for = lambda texts, size, least: min(  # noqa: E731
            fitting(sheet, text, size, least, cell - px(8))[0] for text in texts)
        points = room_for(names, 12, 11)
        if points < 12:  # in two lines
            points = room_for([word for name in names for word in name.split()], 11, 10)
        font = sheet.font(points, "bold")
        names = [self.two_lines(sheet, font, name, cell - px(8)) for name in names]
        step, lines = linespace(sheet, font), max(map(len, names))
        row = min(max(3, *(len(skill.sockets) for skill in shown)), int((cell - px(6)) // (px(SUPPORT_LEAST) + px(3))))
        small = min(px(SUPPORT), (cell - px(6)) / row - px(3))
        size = clamp(room - lines * step - small - px(14), px(44), min(px(92), cell - px(8)))
        top = max(0, (room - size - lines * step - small - px(14)) / 2)
        for index, (skill, name) in enumerate(zip(shown, names)):
            self.draw_skill(sheet, index, skill, name, (x + cell * (index + .5), top, cell, size, small, row), font,
                            top + size + px(6) + lines * step + px(6) + small / 2)
        if places > len(shown):
            middle, text = x + cell * (len(shown) + .5), f"+{len(skills) - len(shown)}"
            sheet.paint.disc(middle, top + size / 2, size, colors.field, tags=("more",))
            sheet.create_text(round(middle), round(top + size / 2), text=text, fill=colors.text,
                              font=sheet.font(15, "bold"), tags=("more",))
            sheet.said.append(text)
            sheet.click("more", lambda: self.open_skill(len(shown)))
        return room

    def draw_skill(self, sheet, index, skill, name, place, font, under):
        """A skill of the strip: its picture, its name and its supports in a row."""
        colors, px, (middle, top, cell, size, small, row) = self.owner.palette, self.owner.px, place
        tag, shade, ink = f"skill:{index}", *((1, colors.text) if skill.enabled else (.45, colors.muted))
        sheet.create_rectangle(round(middle - cell / 2), 0, round(middle + cell / 2), round(under + small / 2), width=0,
                               fill=sheet.ground, tags=(tag,))
        sheet.paint.icon(skill.gem.icon, middle, top + size / 2, size, ground=colors.field, shade=shade, tags=(tag,))
        for number, line in enumerate(name):
            sheet.create_text(round(middle), round(top + size + px(6) + linespace(sheet, font) * (number + .5)),
                              text=line, font=font, fill=ink, tags=(tag,))
        sheet.said.append(short_name(skill.name))
        sheet.click(tag, lambda: self.open_skill(index))
        sheet.tips[tag] = self.gem_tip(skill.gem, skill)
        if not skill.sockets:
            text = self.owner.text("ohne Unterstützungen", "no supports", "ohne Supports")
            if measure(sheet, sheet.font(9), text) > cell - px(4):
                text = self.owner.text("ohne", "none")
            sheet.said.append(text)
            small_font = sheet.font(fitting(sheet, text, 10, 9, cell - px(4), weight="normal")[0])
            sheet.create_text(round(middle), round(under), text=fit(sheet, small_font, text, cell - px(4)),
                              fill=colors.muted, font=small_font, tags=(tag,))
        shown = skill.sockets if len(skill.sockets) <= row else skill.sockets[:row - 1]
        places = len(shown) + (len(shown) < len(skill.sockets))
        left = middle - (places - 1) * (small + px(3)) / 2
        for number, gem in enumerate(shown):
            mark = f"support:{index}:{number}"
            sheet.paint.icon(gem.icon, left + number * (small + px(3)), under, small, shade=shade, tags=(mark,))
            sheet.click(mark, lambda gem=gem: self.open_skill(index, gem.id))
            sheet.tips[mark] = self.gem_tip(gem)
        if places > len(shown):
            text, others, mark = f"+{len(skill.sockets) - len(shown)}", skill.sockets[len(shown):], f"others:{index}"
            sheet.create_text(round(left + len(shown) * (small + px(3))), round(under), text=text, fill=ink,
                              font=sheet.font(11, "bold"), tags=(mark,))
            sheet.said.append(text)
            sheet.click(mark, lambda: self.open_skill(index, others[0].id))
            sheet.tips[mark] = skill.name, "\n".join(gem.name for gem in others)

    @staticmethod
    def two_lines(sheet, font, text, width):
        lines = wrap_lines(sheet, font, text, width)
        lines = lines if len(lines) < 3 else [lines[0], " ".join(lines[1:])]
        return [fit(sheet, font, line, width) for line in lines]

    def gem_tip(self, gem, skill=None):
        text = shorten(gem.text) if gem.text else ""
        if skill is not None and not skill.enabled:
            text = "\n".join(filter(None, (self.owner.text("In dieser Phase ausgeschaltet.", "Off in this phase."),
                                           text)))
        return (gem.name, text) if text else ("", gem.name)

    # The skills view ---------------------------------------------------------------------------------------------

    def build_skills(self, page):
        self.list = self.panel(self.draw_list, parent=page)
        self.orbit = self.panel(self.draw_orbit, parent=page, ground=self.owner.palette.shell)
        self.card = self.panel(self.draw_gem, foot=self.draw_gem_foot, parent=page)
        page.bind("<Configure>", self.place_skills)

    def place_skills(self, _event=None):
        page, px = self.pages["skills"], self.owner.px
        width, height, gap = page.winfo_width(), page.winfo_height(), px(8)
        if width <= 1:
            return
        left, right = clamp(width * .22, px(200), px(330)), clamp(width * .27, px(250), px(390))
        self.place(self.list, 0, 0, left, height)
        self.place(self.orbit, left + gap, 0, width - left - right - 2 * gap, height)
        self.place(self.card, width - right, 0, right, height)

    @property
    def current(self):
        """The index of the chosen skill, None where the phase does not have it."""
        keys = [(skill.id, skill.weapon_set) for skill in self.phase.skills]
        if self.skill in keys:
            return keys.index(self.skill)
        return next((index for index, key in enumerate(keys) if self.skill and key[0] == self.skill[0]), None)

    @property
    def lead(self):
        return next((index for index, skill in enumerate(self.phase.skills) if skill.main), 0)

    @property
    def chosen_gem(self):
        skill = self.phase.skills[self.current]
        return next((gem for gem in skill.sockets if gem.id == self.gem), skill.gem)

    def first_gem(self, index):
        """The support to begin with: a rare Lineage one, else the first; "" is the skill itself."""
        supports = self.phase.skills[index].supports
        rare = (gem.id for gem in supports if is_lineage_support(gem_record(gem, self.owner.language)))
        return next(rare, supports[0].id if supports else "")

    def find_gem(self, ident):
        """(index, support) of a gem by its ID, also by the website's."""
        names = {ident, *(asset.id for kind in ("skill", "support")
                          if (asset := resolve_asset(kind, {"id": ident}, "en")))}
        skills = self.phase.skills
        for index, skill in enumerate(skills):
            if skill.id in names:
                return index, None
        return next(((index, gem.id) for index, skill in enumerate(skills) for gem in skill.sockets
                     if gem.id in names), None)

    def choose_skill(self, index, gem=None, draw=True):
        skill = self.phase.skills[index]
        self.skill, self.gem = (skill.id, skill.weapon_set), self.first_gem(index) if gem is None else gem
        if draw:
            self.draw()
            self.orbit.top()
            self.card.top()

    def choose_gem(self, ident):
        self.gem = ident
        self.draw()
        self.card.top()

    def choose_socket(self, index):
        """A socket of the open skill, None for the skill itself."""
        self.choose_gem("" if index is None else self.phase.skills[self.current].sockets[index].id)

    def open_skill(self, index, gem=None):
        self.owner.hint.hide()
        self.show_page("skills")
        self.choose_skill(index, gem)

    def back(self):
        self.owner.hint.hide()
        self.show_page("gear")
        self.draw()

    def list_head(self, sheet):
        """The way back to the gear above the skills; returns where they start."""
        owner, px = self.owner, self.owner.px
        sheet.chip(0, px(18), "‹  " + owner.text("Ausrüstung", "Gear", "Gear"), size=12, height=36,
                   command=self.back)
        return px(50)

    @staticmethod
    def filled(skill):
        """How many of its sockets hold something."""
        return len(skill.sockets)

    def draw_list(self, sheet, width):
        owner, colors, px, skills = self.owner, self.owner.palette, self.owner.px, self.phase.skills
        y = self.list_head(sheet)
        y = sheet.words(px(6), y, owner.text("Deine Fertigkeiten", "Your skills"), 14, "bold", width=width) + px(8)
        gap = px(4)
        row = clamp(((sheet.room or px(600)) - y) / max(1, len(skills)) - gap, px(44), px(70))
        for index, skill in enumerate(skills):
            tag, fill = f"skill:{index}", colors.tones["selected"][0] if index == self.current else sheet.ground
            sheet.paint.box(0, y, width, y + row, px(13), fill, tags=(tag,))
            size, middle, count = row - px(12), y + row / 2, self.filled(skill)
            self.draw_gem_art(sheet, skill.gem, px(8) + size / 2, middle, size, skill.enabled, tags=(tag,))
            room, name = width - px(20) - size - (px(34) if count else px(10)), short_name(skill.name)
            font = sheet.font(12, "bold")
            if len(wrap_lines(sheet, font, name, room)) > 2 or measure(sheet, font, max(name.split(), key=len)) > room:
                font = sheet.font(10, "bold")
            lines, step = self.two_lines(sheet, font, name, room), linespace(sheet, font)
            for number, line in enumerate(lines):
                sheet.create_text(round(size + px(20)), round(middle + (number - (len(lines) - 1) / 2) * step),
                                  text=line, anchor="w", font=font, tags=(tag,),
                                  fill=colors.text if skill.enabled else colors.muted)
            sheet.said.append(name)
            if count:
                sheet.create_text(round(width - px(14)), round(middle), text=str(count), anchor="e", fill=colors.muted,
                                  font=sheet.font(12), tags=(tag,))
            sheet.click(tag, lambda index=index: self.choose_skill(index))
            y += row + gap
        return y - gap

    @staticmethod
    def draw_gem_art(sheet, gem, x, y, size, enabled=True, tags=()):
        """A skill's square picture as a disc; a support's has its own shape."""
        sheet.paint.image(build_icon(sheet, gem.icon, round(size), shade=1 if enabled else .45, limit=ART_LIMIT,
                                     circle=gem.kind == "skill"), x, y, tags=tags)

    def draw_orbit(self, sheet, width):
        """The skill in the middle, its supports around it."""
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        middle = width / 2
        if self.current is None:
            return sheet.words(middle, px(40), owner.text(
                "Für diese Phase sind noch keine Fertigkeiten eingetragen.", "No skills planned for this phase yet.",
                "Für diese Phase sind noch keine Skills eingetragen."), 13, fill=colors.muted, align="center",
                               width=width)
        skill, chosen = self.phase.skills[self.current], self.chosen_gem
        y = self.draw_title(sheet, skill, width) + px(14)
        gems = skill.sockets
        turns = [math.tau * index / len(gems) for index in range(len(gems))]
        up, down = (max([sign * math.cos(turn) for turn in turns], default=0) for sign in (1, -1))
        across = max([abs(math.sin(turn)) for turn in turns], default=0)
        for points in (12, 11, 10):  # smaller letters only where the names do not fit beside each other
            font = sheet.font(points, "bold")
            step, needs = linespace(sheet, font), [self.least_width(sheet, font, gem.name) for gem in gems]
            names = 2 * step + px(10)  # of the lowest supports, in two lines
            # A support's disc is half the round's radius, the skill's own two thirds of it.
            radius = (max(sheet.room - y, px(330)) - names) / (max(up + .25, .34) + max(down + .25, .34))
            if across > .01:
                radius = min(radius, (width / 2 - px(4)) / (across + .25))
                radius = min(radius, *((width - need) / 2 / abs(math.sin(turn)) for need, turn in zip(needs, turns)
                                       if abs(math.sin(turn)) > .01))
            radius = min(radius, px(255) if gems else px(190))
            rooms = self.name_rooms(turns, needs, radius, width)
            if all(need <= room for need, room in zip(needs, rooms)):
                break
        core = min(radius * .68, SHARP / .77)
        size = min(radius * .5, core * .74)
        above, below = max(up * radius + size / 2, core / 2), max(down * radius + size / 2, core / 2) + names
        centre = y + above + max(0, (sheet.room - y - above - below) / 2)
        spots = [(middle + radius * math.sin(turn), centre - radius * math.cos(turn)) for turn in turns]
        for spot in spots:
            sheet.create_line(round(middle), round(centre), *map(round, spot), width=max(2, px(5)),
                              fill=mix_color(sheet.ground, colors.text, .14))
        blue = colors.tones["selected"][0]
        sheet.paint.disc(middle, centre, core, blue if chosen is skill.gem else colors.field, tags=("core",))
        self.draw_gem_art(sheet, skill.gem, middle, centre, core * .77, skill.enabled, tags=("core",))
        sheet.click("core", lambda: self.choose_socket(None))
        for index, (gem, (x, spot)) in enumerate(zip(gems, spots)):
            tag, lines = f"support:{index}", self.two_lines(sheet, font, gem.name, rooms[index])
            broad, top = max(measure(sheet, font, line) for line in lines) / 2 + px(6), spot + size / 2 + px(6)
            # The name lies on the line to the middle.
            sheet.create_rectangle(round(x - broad), round(top - px(2)), round(x + broad),
                                   round(top + step * len(lines) + px(2)), fill=sheet.ground, width=0, tags=(tag,))
            sheet.paint.disc(x, spot, size, blue if gem is chosen else colors.field, tags=(tag,))
            self.draw_gem_art(sheet, gem, x, spot, size * .74, tags=(tag,))
            for number, line in enumerate(lines):
                sheet.create_text(round(x), round(top + step * (number + .5)), text=line, font=font, fill=colors.text,
                                  tags=(tag,))
            sheet.said.append(gem.name)
            sheet.click(tag, lambda index=index: self.choose_socket(index))
        if not gems:
            sheet.words(middle, centre + core / 2 + px(10), owner.text(
                "ohne Unterstützungen", "no supports", "ohne Supports"), 12, fill=colors.muted, align="center")
        return centre + below

    @staticmethod
    def least_width(sheet, font, name):
        """How narrow a name can stand in two lines."""
        words = name.split()
        return min((max(measure(sheet, font, " ".join(part)) for part in (words[:at], words[at:]))
                    for at in range(1, len(words) + 1)), default=0)

    def name_rooms(self, turns, needs, radius, width):
        """The width each support's name has: up to the edge, and beside the one at the same height that shares the
        row with it, a long name more than a short one."""
        px, rooms = self.owner.px, []
        for index, (turn, need) in enumerate(zip(turns, needs)):
            room = min(px(170), 2 * (width / 2 - radius * abs(math.sin(turn))))
            if abs(math.sin(turn)) > .01:
                shared = 2 * (2 * radius * abs(math.sin(turn)) - px(8))
                room = min(room, need + (shared - need - needs[-index]) / 2)
            rooms.append(room)
        return rooms

    def draw_title(self, sheet, skill, width):
        owner, colors, px, middle = self.owner, self.owner.palette, self.owner.px, width / 2
        y = sheet.words(middle, 0, skill.name, 21, "bold", align="center", width=width, limit=2)
        if skill.gem.text:
            y = sheet.words(middle, y + px(2), shorten(skill.gem.text, 130), 12, align="center", limit=3,
                            fill=mix_color(colors.text, sheet.ground, .12), width=min(width, px(620)))
        chips = [{"text": skill.gem.level_text}] if skill.gem.level_text else []
        if skill.weapon_set in ("I", "II"):
            chips.append({"text": set_name(owner, skill.weapon_set)})
        if not skill.enabled:
            chips.append({"text": owner.text("Ausgeschaltet", "Off"), "tone": "dim"})
        chips += [{"text": owner.text(f"Von {name}", f"From {name}")} for name in skill.granted[:1]]
        return sheet.chips(0, width, y + px(10), chips, align="center") if chips else y

    def draw_gem(self, sheet, width):
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        if self.current is None:
            return 0
        gem = self.chosen_gem
        record, middle, size = gem_record(gem, owner.language), width / 2, min(px(150), width * .5, SHARP / .7)
        sheet.paint.disc(middle, size / 2, size, colors.field)
        self.draw_gem_art(sheet, gem, middle, size / 2, size * .7)
        y = sheet.words(middle, size + px(14), gem.name, 18, "bold", align="center", width=width, limit=3) + px(10)
        chips = []
        if is_lineage_support(record):
            chips.append({"text": owner.text("Abstammungs-Unterstützung", "Lineage Support", "Lineage Support")})
        if gem.kind == "support" and record.get("globalLimit") == 1:
            chips.append({"text": owner.text("nur 1× im Build", "only 1 per build")})
        if gem.kind == "skill" and gem.quality:
            chips.append({"text": owner.text("Qualität", "Quality", "Quality") + f" {gem.quality} %"})
        if chips:
            y = sheet.chips(0, width, y, chips, align="center") + px(14)
        # The guide's own words first, else what the gem does.
        if text := gem_line(self.phase, gem) or (shorten(gem.text, SHORT_LINE) if gem.text else ""):
            y = sheet.words(middle, y, text, 13, align="center", width=width - px(6)) + px(14)
        if tip := self.origin(gem, record):
            y = sheet.chips(0, width, y, [{"text": owner.text(*ORIGIN), "tip": tip}], align="center")
        return y

    def origin(self, gem, record):
        """How to come by a support: a Lineage Support's bosses, the uncut gem of its tier for any other."""
        from poe2_item_source import Source, source_tip, support_places

        if gem.kind != "support":
            return None
        if is_lineage_support(record):
            places = support_places(gem.id)
            return (gem.name, source_tip(Source(places), self.owner.language)[1]) if places else None
        if type(tier := record.get("tier")) is not int or tier < 1:
            return None
        return gem.name, self.owner.text(
            f"Per Rechtsklick aus einer Ungeschnittenen Unterstützungsgemme (Stufe {tier}).",
            f"Right-click an Uncut Support Gem (Level {tier}) to engrave it.",
            f"Per Rechtsklick aus einer Uncut Support Gem (Level {tier}).")

    def draw_gem_foot(self, sheet, width):
        owner, px, y = self.owner, self.owner.px, 0
        if self.current is None:
            return sheet.button(0, 0, width, owner.text("Fertigkeiten eintragen", "Add skills"),
                                lambda: owner.edit("skills"), tone="plain", height=46)
        gem = self.chosen_gem
        if is_lineage_support(gem_record(gem, owner.language)):
            y = sheet.button(0, 0, width, owner.text("Auf Trade suchen", "Search on Trade"),
                             lambda: owner.open_trade(self.gem_item(gem)), sign="external") + px(10)
        text = (owner.text("Unterstützung tauschen", "Swap support", "Support tauschen") if gem.kind == "support" else
                owner.text("Fertigkeit tauschen", "Swap skill"))
        return sheet.button(0, y, width, text, lambda: self.swap_gem(gem), tone="plain", size=12, height=42)

    @staticmethod
    def gem_item(gem):
        """The gem as trade_link reads an item: by its English name."""
        name = resolve_asset(gem.kind, {"id": gem.id}, "en").name
        return Item("gem", "", gem.name, "", "gem", gem.icon,
                    gear={"base": name, "sourceName": name, "sourceText": f"Rarity: Gem\n{name}"})

    def swap_gem(self, gem):
        """The editor's skills page with this gem chosen."""
        self.owner.edit("skills")
        self.owner.editor.open_guide_target("gem", gem.id)
