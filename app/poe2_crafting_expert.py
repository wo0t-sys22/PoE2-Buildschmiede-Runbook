"""The workbench's expert mode: "Was kann noch drauf?" beside the item (feedback of 23.12.2026).

Every modifier of the base stands in a list by side and source with its best tier and the chance of the next orb. The
one chosen shows its tiers and what brings it on the right, with price, chance and risk; a button puts it on the item.
poe2_crafting_catalogue counts, BenchTab (poe2_crafting_tabs) owns the cards.
"""

from __future__ import annotations

import tkinter as tk

import poe2_crafting_catalogue as catalogue
import poe2_crafting_engine as engine
import poe2_crafting_path as crafting
from poe2_atlas_looks import fit, linespace, measure, wrap_lines
from poe2_crafting_tabs import bare, percent, shorten, tier_span
from poe2_mod_icons import mod_icon, sign_icon
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color
from poe2_sheet import Panel, SearchField, Sheet

SOURCES = {
    "Base": ("Normale Mods", "Base modifiers", "Normale Mods"),
    "Desecrated Modifiers": ("Entweiht", "Desecrated", "Desecrated"),
    "Essence": ("Essenzen", "Essences", "Essences"),
    "Perfect Essence / Alloy": ("Perfekte Essenzen und Legierungen", "Perfect Essences and Alloys",
                                "Perfect Essences und Alloys"),
    "Liquid Emotions": ("Flüssige Emotionen", "Liquid Emotions", "Liquid Emotions"),
    "Otherworldly": ("Jenseitig", "Otherworldly", "Otherworldly"),
    "Conquerors": ("Conquerors · Bloodforged",) * 3,
    "The Genesis Tree Caster": ("Genesis Tree · Caster",) * 3,
    "The Genesis Tree Minion": ("Genesis Tree · Minion",) * 3,
}
ORDER = list(SOURCES)
# The game's tags over a modifier; those of bosses and leagues are none a player looks for.
TAGS = {
    "life": ("Leben", "Life", "#e58a85"), "mana": ("Mana", "Mana", "#7ea6e6"),
    "energy_shield": ("Energieschild", "Energy Shield", "#8fc7dd"), "armour": ("Rüstung", "Armour", "#c9b48e"),
    "evasion": ("Ausweichen", "Evasion", "#a9cf93"), "resistance": ("Widerstand", "Resistance", "#d9dbe0"),
    "attribute": ("Attribut", "Attribute", "#a7d99b"), "critical": ("Kritisch", "Critical", "#e6d27a"),
    "attack": ("Angriff", "Attack", "#e0a878"), "caster": ("Zauber", "Caster", "#b9a7e8"),
    "speed": ("Tempo", "Speed", "#e0c193"), "physical": ("Physisch", "Physical", "#d9b38c"),
    "fire": ("Feuer", "Fire", "#f0a062"), "cold": ("Kälte", "Cold", "#8ec1ec"),
    "lightning": ("Blitz", "Lightning", "#efd06a"), "chaos": ("Chaos", "Chaos", "#c79ae6"),
    "minion": ("Kreaturen", "Minion", "#c3c98a"), "ailment": ("Beschwerden", "Ailment", "#cfa6b8"),
    "gem": ("Gemme", "Gem", "#8fd0c4"), "curse": ("Fluch", "Curse", "#b68fd6"), "charm": ("Phiole", "Charm", "#c9b48e"),
}


class ExpertPanel(Panel):
    """The list on the left: search, tags and two columns of modifiers."""

    def __init__(self, parent, owner, tab):
        self.owner, self.tab = owner, tab
        self.query, self.tag, self.open = "", "", None  # open: the key of the chosen entry
        self.rank = None  # the tier chosen with it, None for any
        self.closed, self.opened = set(), set()  # (side, source) by hand
        self.all_ways = False
        self.item = self.listed = None
        self.found_ways, self.texts = {}, {}
        super().__init__(parent, owner, self.draw_list)
        px, ground = owner.px, self.sheet.ground
        self.head = Sheet(self.body, owner, self.draw_head, ground)
        self.head.pack(before=self.scroll.frame, fill="x", padx=px(10))
        self.search = tk.StringVar(self.body)
        self.entry = SearchField(self.body, owner.looks, owner.text(
            "Mod suchen, z. B. Krit", "Search a modifier, e.g. crit", "Mod suchen, z. B. crit"), variable=self.search,
            ground=ground)
        self.entry.pack(before=self.scroll.frame, fill="x", padx=px(10), pady=px(8))
        watch(self.entry, self.search, lambda *_: self.find())
        self.sheets = [self.head, *self.sheets]

    # What it shows ----------------------------------------------------------------------------------------------

    def shown(self):
        return self.tab.mods_shown()

    def look(self):
        """The catalogue of the item, counted once."""
        if self.item is not self.owner.item:
            self.item, self.found_ways = self.owner.item, {}
            self.listed = catalogue.catalogue(self.item, self.owner.db)
            if self.chosen() is None:
                self.open = self.rank = None
        return self.listed

    def chosen(self):
        return next((entry for entry in self.listed.entries if entry.key == self.open), None) if self.listed else None

    def name(self, entry):
        """How the list writes it, and what the search finds it by."""
        if entry.label not in self.texts:
            owner = self.owner
            whole = owner.template(entry.label)
            tags = " ".join(" ".join(TAGS[tag][:2]) for tag in entry.tags if tag in TAGS)
            text = bare(shorten(whole)) or whole
            self.texts[entry.label] = text, f"{text} {whole} {entry.label} {tags}".casefold()
        return self.texts[entry.label]

    def tag_name(self, tag):
        return TAGS[tag][0 if self.owner.language == "de" else 1]

    def ways(self, entry):
        key = entry.key, self.rank
        if key not in self.found_ways:
            owner = self.owner
            self.found_ways[key] = catalogue.ways_to(
                owner.item, owner.db, catalogue.wish_of(entry, self.group(entry), self.rank), owner.prices)
        return self.found_ways[key]

    def group(self, entry):
        """The window's wish for the same modifier."""
        source = entry.source if entry.source in crafting.APART else ""
        return next((group for group in self.owner.groups() if (group.side, group.label, group.source)
                     == (entry.side, entry.label, source)), None) if entry.source in crafting.WISH_SOURCES else None

    def find(self):
        self.query, self.open = self.search.get(), None
        self.redraw()
        self.top()

    def redraw(self):
        for sheet in (self.head, self.sheet):
            sheet.draw()
        self.tab.choice.draw()

    def choose(self, entry):
        self.open, self.rank, self.all_ways = (None if entry.key == self.open else entry.key), None, False
        self.redraw()
        self.tab.choice.top()

    def set_rank(self, rank):
        self.rank = rank
        self.tab.choice.draw()

    def set_tag(self, tag):
        self.tag, self.open = "" if tag == self.tag else tag, None
        self.redraw()
        self.top()

    def fold(self, key, is_open):
        (self.closed if is_open else self.opened).add(key)
        (self.opened if is_open else self.closed).discard(key)
        self.sheet.draw()

    # Drawing the list ---------------------------------------------------------------------------------------------

    def draw_head(self, sheet, width):
        if not self.shown():
            return 1
        owner, px = self.owner, sheet.px
        y = self.tab.draw_views(sheet, width)
        found = self.look()
        if not found.step:
            return y
        orb = owner.material_name(catalogue.ORB_OF[found.step])
        if any(entry.share is not None for entry in found.entries):
            chip = {"text": owner.text(f"Chance mit 1× {orb}", f"Chance with 1× {orb}")}
        else:
            chip = {"text": owner.text("Chancen offen", "Chances open"), "tone": "dim", "tip": (
                owner.text("Chancen offen", "Chances open"),
                owner.text("Für diese Itemklasse kennt die Community noch zu wenige Gewichte. Eine Prozentzahl wäre "
                           "geraten, deshalb steht hier keine.", "The community knows too few weights for this item class "
                           "yet. A percentage would be a guess, so none is shown."))}
        return sheet.chips(0, width, y + px(8), [chip], size=10, height=26)

    def draw_tags(self, sheet, width, found):
        chips = [{"text": self.tag_name(tag), "tone": "blue" if tag == self.tag else "plain",
                  "command": lambda tag=tag: self.set_tag(tag)}
                 for tag in TAGS if any(tag in entry.tags for entry in found.entries)]
        return sheet.chips(0, width, 0, chips, size=10, height=26, gap=5)

    def draw_list(self, sheet, width):
        if not self.shown():
            return 1
        px, found = sheet.px, self.look()
        words = self.query.casefold().split()
        hits = [entry for entry in found.entries if (not self.tag or self.tag in entry.tags)
                and all(word in self.name(entry)[1] for word in words)]
        gap, y = px(12), self.draw_tags(sheet, width, found) + px(10)
        if width >= px(480):
            wide = (width - gap) / 2
            return max(self.draw_side(sheet, 0, wide, y, "prefix", hits),
                       self.draw_side(sheet, wide + gap, width, y, "suffix", hits))
        return self.draw_side(sheet, 0, width, self.draw_side(sheet, 0, width, y, "prefix", hits) + gap, "suffix", hits)

    def draw_side(self, sheet, x0, x1, y, side, hits):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        sheet.words(x0, y + px(3), owner.side_name(side), 13, "bold")
        free = self.listed.free[side]
        chip = {"text": owner.text("Platz frei", "Room left"), "tone": "good"} if free else {
            "text": owner.text("Voll", "Full"), "tip": (
                owner.text("Kein Platz frei", "No room left"),
                owner.text("Die Prozente zeigen, wie oft jeder Mod käme, wenn auf dieser Seite wieder ein Platz frei wäre.",
                           "The percentages show how often each modifier would come if this side had room again."))}
        sheet.chip(x1 - sheet.chip_size(chip, 9), y + px(14), chip["text"], size=9, height=24,
                   tone=chip.get("tone", "dim"), tip=chip.get("tip"))
        y += px(34)
        mine = [entry for entry in hits if entry.side == side]
        sources = sorted(dict.fromkeys(entry.source for entry in mine),
                         key=lambda source: ORDER.index(source) if source in ORDER else 99)
        filtered = bool(self.tag or self.query.strip())
        for source in sources:
            rows, key = [entry for entry in mine if entry.source == source], (side, source)
            is_open = key not in self.closed if filtered or source == "Base" else key in self.opened
            ident = f"src-{side}-{source}".replace(" ", "_")
            sheet.paint.box(x0, y, x1, y + px(34), px(10), mix_color(sheet.ground, colors.text, .05), tags=(ident,))
            name = owner.text(*SOURCES[source]) if source in SOURCES else owner.material_name(source)
            font, count = sheet.font(11, "bold"), str(len(rows))
            room = x1 - x0 - px(76)
            shown = fit(sheet, font, name, room)
            sheet.said.append(name)
            sheet.create_text(round(x0 + px(12)), round(y + px(17)), text=shown, anchor="w", fill=colors.text, font=font,
                              tags=(ident,))
            sheet.create_text(round(x1 - px(36)), round(y + px(17)), text=count, anchor="e", fill=colors.muted, font=font,
                              tags=(ident,))
            sheet.paint.image(sign_icon(sheet, "down" if is_open else "right", px(14), colors.muted), x1 - px(18),
                              y + px(17), tags=(ident,))
            sheet.click(ident, lambda key=key, is_open=is_open: self.fold(key, is_open))
            y += px(38)
            if is_open:
                for entry in rows:
                    y = self.draw_row(sheet, x0, x1, y, entry) + px(4)
                y += px(4)
        if not mine:
            y = sheet.words(x0, y, owner.text("Nichts gefunden.", "Nothing found."), 11, fill=colors.muted) + px(6)
        return y

    def draw_row(self, sheet, x0, x1, y, entry):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        text = self.name(entry)[0]
        chosen, best = entry.key == self.open, entry.best
        dark = entry.blocked or best is None
        fill = colors.tones["selected"][0] if chosen else mix_color(sheet.ground, colors.text, .03)
        ident = f"mod{len(sheet.said)}"
        sheet.said.append(text)
        tier = f"T{best.t}" if best else owner.text(f"ab {entry.tiers[-1].level}", f"from {entry.tiers[-1].level}")
        share = "" if entry.share is None else percent(entry.share, owner.language, column=True)
        sheet.said.append(f"{tier} {share}".strip())
        right = x1 - px(12)
        font, small, tiny = sheet.font(11, "bold"), sheet.font(10, "bold"), sheet.font(9)
        # In a narrow column the tier stands below the chance.
        stacked = x1 - x0 < px(330)
        room = right - px(54 + (0 if stacked else 34) + 8) - (x0 + px(36))
        lines = wrap_lines(sheet, font, text, room)
        if lines[0] == "%" and measure(sheet, font, f"% {lines[1]}") <= room + px(10):
            lines[:2] = [f"% {lines[1]}"]
        if len(lines) > 3:
            lines = [*lines[:2], fit(sheet, font, lines[2] + " …", room)]
        tags = [tag for tag in entry.tags if tag in TAGS and self.tag_name(tag) != text][:3]
        step, low = linespace(sheet, font), linespace(sheet, tiny)
        high = max(px(44 if stacked else 36), step * len(lines) + (low if tags else 0) + px(12))
        middle = y + high / 2
        sheet.paint.box(x0, y, x1, y + high, px(9), fill, tags=(ident,))
        sheet.paint.image(mod_icon(sheet, entry.label, px(17)), x0 + px(19), middle, tags=(ident,))
        ink = colors.muted if dark else colors.text
        top = middle - (step * len(lines) + (low if tags else 0)) / 2
        for line in lines:
            sheet.create_text(round(x0 + px(36)), round(top + step / 2), text=line, anchor="w", fill=ink, font=font,
                              tags=(ident,))
            top += step
        x = x0 + px(36)
        for tag in tags:
            item = sheet.create_text(round(x), round(top + low / 2), text=self.tag_name(tag), anchor="w",
                                     fill=mix_color(TAGS[tag][2], sheet.ground, .5) if dark else TAGS[tag][2], font=tiny,
                                     tags=(ident,))
            x = sheet.bbox(item)[2] + px(6)
        sheet.create_text(round(right - (0 if stacked else px(54))), round(middle + (px(9) if stacked else 0)), text=tier,
                          anchor="e", fill=colors.muted, font=small, tags=(ident,))
        middle -= px(9) if stacked else 0
        if entry.there:
            sheet.paint.image(sign_icon(sheet, "check", px(15), "#9ed29a"), right - px(8), middle, tags=(ident,))
        else:
            sheet.create_text(round(right), round(middle), text=share or "–", anchor="e", fill=ink, font=font,
                              tags=(ident,))
        sheet.click(ident, lambda: self.choose(entry))
        top_tier = best or entry.tiers[-1]
        sheet.tips[ident] = (owner.template(" / ".join(top_tier.lines)),
                             f"T{top_tier.t} · {owner.level_name()} {top_tier.level}")
        return y + high

    # The chosen modifier, on the right ----------------------------------------------------------------------------

    def draw_chosen(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        self.look()
        entry = self.chosen()
        if entry is None:
            y = max(px(30), (sheet.room or px(400)) / 2 - px(60))
            y = sheet.words(width / 2, y, owner.text("Welchen Mod willst du?", "Which modifier do you want?"), 16, "bold",
                            align="center", width=width) + px(8)
            return sheet.words(width / 2, y, owner.text(
                "Klick links einen an. Hier steht dann, womit er auf dein Item kommt und zu welcher Chance.",
                "Click one on the left. Here you then see what puts it on your item and how likely."), 11,
                fill=colors.muted, align="center", width=width * .9)
        size = px(56)
        sheet.paint.disc(size / 2, size / 2, size, mix_color(sheet.ground, colors.text, .05))
        sheet.paint.image(mod_icon(sheet, entry.label, px(30)), size / 2, size / 2)
        y = sheet.words(size + px(14), px(4), self.name(entry)[0], 15, "bold", width=width - size - px(14), limit=3)
        y = sheet.words(size + px(14), y + px(2), f"{owner.side_name(entry.side, one=True)} · "
                        + (owner.text(*SOURCES[entry.source]) if entry.source in SOURCES
                           else owner.material_name(entry.source)), 10, fill=colors.muted, width=width - size - px(14))
        y = max(size, y) + px(12)
        tiers = list({tier.t: tier for tier in reversed(entry.tiers)}.values())[::-1]
        chips = [] if len(tiers) < 2 else [{"text": owner.text("Stufe egal", "Any tier"),
                                            "tone": "blue" if self.rank is None else "plain",
                                            "command": lambda: self.set_rank(None)}]
        for tier in tiers:
            more = (percent(tier.share, owner.language) if tier.share is not None else
                    "" if tier.allowed else owner.text(f"ab {owner.level_name()} {tier.level}",
                                                       f"from item level {tier.level}"))
            chips.append({"text": " · ".join(filter(None, (f"T{tier.t}", owner.template(tier_span(tier.lines)), more))),
                          "tone": "dim" if not tier.allowed else "blue" if tier.t == self.rank else "plain",
                          "command": (lambda rank=tier.t: self.set_rank(rank)) if tier.allowed else None})
        y = sheet.chips(0, width, y, chips, size=10, height=28, gap=6) + px(14)
        y = sheet.words(0, y, owner.text("Damit kommt er drauf", "This brings it"), 12, "bold") + px(8)
        ways = self.ways(entry) if not entry.blocked or entry.there else []
        ways = [] if entry.there else ways
        if not ways:
            y = sheet.words(0, y, self.why_not(entry), 11, fill=colors.muted, width=width) + px(8)
        for way in ways if self.all_ways else ways[:5]:
            y = self.draw_way(sheet, width, y, way) + px(6)
        chips = []
        if len(ways) > 5 and not self.all_ways:
            chips.append({"text": owner.text(f"{len(ways) - 5} weitere", f"{len(ways) - 5} more"), "tone": "dim",
                          "command": self.more})
        if self.group(entry):
            chips.append({"text": owner.text("Als Wunsch merken", "Add to the wish"), "sign": "plus",
                          "command": lambda: self.wish(entry)})
        return sheet.chips(0, width, y + px(6), chips) if chips else y

    def more(self):
        self.all_ways = True
        self.tab.choice.draw()

    def why_not(self, entry):
        owner = self.owner
        if entry.there:
            return owner.text("Dieser Mod liegt schon auf dem Item.", "This modifier is already on the item.")
        if entry.blocked:
            return owner.text("Ein Mod dieser Art liegt schon auf dem Item. Entferne ihn zuerst.",
                              "A modifier of this kind is already on the item. Remove it first.")
        if entry.source in owner.db.currencies:
            name = owner.material_name(entry.source)
            return owner.text(f"Kommt nur, wenn {name} im Sockel steckt.", f"Only rolls while {name} is socketed.")
        if entry.source == "Conquerors":
            return owner.text("Kommt durch eine Blutspur der Conquerors-Liga, die an der Umschiedewerkbank umgeschmiedet "
                              "wird.", "Comes from a Bloodmark of the Conquerors league, reforged at the Reforging Bench.",
                              "Kommt durch eine Bloodmark der Conquerors-Liga, die an der Reforging Bench umgeschmiedet "
                              "wird.")
        if entry.source.startswith("The Genesis Tree"):
            return owner.text("Kommt nur auf Items vom Genesisbaum.", "Only on items from the Genesis Tree.",
                              "Kommt nur auf Items vom Genesis Tree.")
        return owner.text("Gerade bringt kein Material diesen Mod auf das Item. Prüf Seltenheit, freie Plätze und "
                          "Gegenstandsstufe.", "No material brings this modifier right now. Check rarity, free places and item "
                          "level.")

    def draw_way(self, sheet, width, y, way):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        fill = mix_color(sheet.ground, colors.text, .05)
        names = " + ".join(map(owner.material_name, way.names))
        sheet.said.append(names)
        tile = px(36)
        left = px(10) + tile * len(way.names) + px(8)
        font = sheet.font(11, "bold")
        lines = wrap_lines(sheet, font, names, width - left - px(8))[:3]
        step = linespace(sheet, font)
        if way.status == "setup":
            sure = {"text": owner.text("Macht Platz", "Makes room") + (
                f": {percent(way.chance, owner.language)}" if way.chance is not None and way.chance < 1 else "")}
        elif way.status in ("desecrate", "echo"):
            sure = {"text": owner.text("1 von 3 zur Wahl", "One of 3 choices") + (
                f": {percent(way.chance, owner.language, True)}" if way.chance else "")}
        elif way.chance == 1:
            sure = {"text": owner.text("100 % sicher", "100 % certain"), "tone": "good"}
        elif way.chance is not None:
            sure = {"text": percent(way.chance, owner.language, way.about)}
        else:
            sure = {"text": owner.text("Chance offen", "Chance open"), "tone": "dim"}
        price = owner.price_text(way.price)
        chips = [sure, {"text": price} if price else owner.open_price() if owner.unpriced(way.names) else None,
                 {"text": owner.text("Kann Mods entfernen", "May remove modifiers"), "tone": "bad"}
                 if way.risk and way.status != "setup" else None]
        rows, used = 1, 0
        for chip in filter(None, chips):
            wide = sheet.chip_size(chip, 10) + px(5)
            if used and used + wide - px(5) > width - left - px(8):
                rows, used = rows + 1, 0
            used += wide
        high = px(9) + step * len(lines) + px(5) + rows * px(26) + (rows - 1) * px(5) + px(9)
        sheet.paint.box(0, y, width, y + high, px(10), fill)
        for index, name in enumerate(way.names):
            sheet.material(name, px(10) + tile * (index + .5), y + high / 2, tile - px(2))
        top = y + px(9)
        for line in lines:
            sheet.create_text(round(left), round(top + step / 2), text=line, anchor="w", fill=colors.text, font=font)
            top += step
        sheet.chips(left, width - px(8), top + px(5), chips, size=10, height=26, gap=5, over=fill)
        return y + high

    def draw_foot(self, sheet, width):
        entry = self.chosen()
        if entry is None or not (self.place(entry)):
            return 1
        return sheet.button(0, 0, width, self.owner.text("Auf das Item legen", "Put it on the item"),
                            lambda: self.put(entry))

    # What it does ---------------------------------------------------------------------------------------------------

    def place(self, entry):
        """The item with the modifier on it by hand at the chosen tier or its best one; None where it cannot go."""
        owner = self.owner
        tier = next((tier for tier in entry.tiers if tier.allowed and self.rank in (None, tier.t)), None)
        if tier is None:
            return None
        index = next((place for place, row in enumerate(owner.item["mods"]) if row["group"] in entry.ids), None)
        try:
            if index is not None:
                if owner.item["mods"][index].get("t") == tier.t:
                    return None
                return engine.set_mod(owner.item, owner.db, tier.family, tier.id, tier.t, index=index)
            return engine.manual_add(owner.item, owner.db, tier.family, tier.id, tier.t)
        except engine.CraftError:
            return None

    def put(self, entry):
        item = self.place(entry)
        if item:
            self.owner.change(item)

    def wish(self, entry):
        group = self.group(entry)
        tier = next((tier for tier in entry.tiers if tier.t == self.rank), None) if self.rank else None
        bounds = engine.target_range({"lines": list(tier.lines)}) if tier and group.values else None
        self.owner.add_wish(group, bounds[0] if bounds else None if group.values else self.rank)
