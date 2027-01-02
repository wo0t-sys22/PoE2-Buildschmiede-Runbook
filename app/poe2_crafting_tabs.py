"""The four tabs of the crafting workbench, Fabi's designs A to D (22.12.2026, draft L282: "Ich will A-D haben mit
einem Umschalter für die verschiedenen Modi oben als Reiter").

"Werkbank" comes first since 23.12.2026: most players come with an item in mind. It lets one try any material, and its
expert mode lists everything the item can still get (poe2_crafting_expert). "Wunsch-Item" sets item and wish side by side
with the way between them for three budgets, "Rezepte" starts from a finished goal, for beginners, "Schritt für Schritt"
shows one craft at a time. All of them show the same item and the same wishes of the window (poe2_crafting_window) and
the same way (poe2_crafting_path).

Everything is drawn on the sheets of poe2_sheet, which the Atlas planner shares.
"""

from __future__ import annotations

import re
import time
import tkinter as tk

import poe2_crafting_engine as engine
import poe2_crafting_finish as finish
import poe2_crafting_path as crafting
from poe2_crafting_guides import GUIDES
from poe2_crafting_sockets import rune_samples
from poe2_atlas_looks import SlimScroll, fit, linespace, measure, wrap_lines
from poe2_build_import_interface_controls import RoundCard
from poe2_build_items import item_art_ref
from poe2_mod_icons import mod_icon, sign_icon
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color
from poe2_sheet import BAD, GOOD, SearchField, Sheet, Tab, split_words

BAR = "#7fa6cf"
ORBS = ("Orb of Transmutation", "Orb of Augmentation", "Regal Orb", "Orb of Alchemy", "Exalted Orb", "Chaos Orb",
        "Orb of Annulment", "Divine Orb", "Fracturing Orb")
GRADES = ("", "Greater ", "Perfect ", "Lesser ")
# Groups of the bench few items need: a heading with small pictures that opens with a click, beside each other. The
# runes open their own window, with the search and what each does on this item.
RARE_GROUPS = ("runes", "forgemarks", "catalysts", "corruption", "flux", "special")
RECIPE_FILTERS = (("all", "Alle", "All", "Alle"), ("armour", "Rüstung", "Armour", "Rüstung"),
                  ("jewellery", "Schmuck", "Jewellery", "Schmuck"), ("weapons", "Waffen", "Weapons", "Waffen"),
                  ("tricks", "Für Profis", "Advanced", "Für Profis"))
ALL_RECIPES = (*crafting.RECIPES, *GUIDES)
DIFFICULTY = {"easy": ("Einfach", "Easy", "good"), "medium": ("Mittel", "Medium", "plain"),
              "hard": ("Schwer", "Hard", "bad")}
BUDGET_NAMES = {"cheap": ("Günstig", "Cheap"), "balanced": ("Ausgewogen", "Balanced"),
                "best": ("Beste Chance", "Best chance")}
# Where a long German class name may break, so all start tiles write in one size.
KIND_JOINT = re.compile(r"^(?:Einhand|Zweihand|Lebens|Mana|Körper)(?=[a-zäöü]{4})")


# Words ------------------------------------------------------------------------------------------------------------

_RISK_WORDS = re.compile(r"^(?:Alternative mit Verlustrisiko|Verlustrisiko|Risk of loss) · ")  # a red chip says it
_SPAN = re.compile(r"(?<!\d)\(([\d.,]+)[-–—]([\d.,]+)\)")
_ROLLED = re.compile(r"(?<=\d)\((-?[\d.,]+)[-–—](-?[\d.,]+)\)")  # "91(83-97)": the value of an item and its range
_SHORTER = (
    # "to Critical Hit Chance" is another modifier than "increased", a maximum resistance another than the resistance.
    (re.compile(r"^(#%|[+−-]?[\d.,–]+(?: \([\d.,–-]+\))?%) (?:increased|erhöhte[rs]?) (?!Critical Hit Chance$)"), r"\1 "),
    (re.compile(r" (?:to maximum|zu maximale[mrn]) (?=(?:\w+ )*?(?:Resistances?\b|\w*[Ww]iderst))"), " max. "),
    (re.compile(r" (?:to maximum|zu maximale[mrn]) "), " "),
    (re.compile(r" zu allen (\w+)n$"), r" alle \1"),  # "+18% alle Elementarwiderstände"
    (re.compile(r"^([+−-]?(?:#|[\d.,–]+)(?: \([\d.,–-]+\))?%?) (?:to|zur?|zum) "), r"\1 "),
    (re.compile(r" (?:of Items found|gefundener Gegenstände)$"), ""),
    (re.compile(r"^Regeneriert (#|[\d.,–]+) (Leben|Mana) pro Sekunde$"), r"\1 \2regeneration pro Sekunde"),
)


def shorten(line):
    """A modifier's line in fewer words: "+110 to maximum Life" as "+110 Life", "30% increased Movement Speed" as
    "30% Movement Speed"; "reduced" and "more" stay, they mean something else. A range alone loses its brackets, one
    behind the value that rolled keeps them: "91 (83–97)% more Spell Damage"."""
    parts = _ROLLED.sub(r" (\1–\2)", _SPAN.sub(r"\1–\2", line)).split(" / ")
    for pattern, short in _SHORTER:
        parts = [pattern.sub(short, part) for part in parts]
    return " / ".join(parts)


def bare(line, percent=True):
    """A line without its "#": "% Evasion Rating" beside "Evasion Rating" where both exist, else without the %;
    "Adds # to # Fire Damage" and "Adds 1 to # Lightning Damage" as "Adds Fire Damage" and "Adds Lightning Damage"."""
    line = re.sub(r"(?:#|\b\d+) (?:to|bis) # ", "", line)
    line = re.sub(r"[+−-]?#(?=%)", "", line) if percent else re.sub(r"[+−-]?#% ", "", line)
    return re.sub(r"[+−-]?# ?", "", line).strip()


def percent(value, language, about=False, column=False):
    """0.264 as "26 %", 0.0263 as "2,6 %", a number that is only about right with ≈; in a column 7 stays "7,0 %"."""
    value *= 100
    text = f"{value:.0f}" if value >= 9.95 or value == 0 else "<0.1" if value < .05 else f"{value:.1f}"
    if not column:
        text = text.removesuffix(".0")
    if language != "en":
        text = text.replace(".", ",")
    return ("≈ " if about else "") + text + " %"


def tier_span(lines):
    """The values of a tier: "100–119", of two lines "10–14 / 21–25"."""
    spans = ["–".join(match.groups()) for line in lines for match in _SPAN.finditer(line)]
    return " / ".join(spans) or shorten(" / ".join(lines))


def count_text(value, language="de"):
    text = f"{value:,}"
    return text if language == "en" else text.replace(",", ".")


# Shared drawings ----------------------------------------------------------------------------------------------------

def remove_mark(sheet, y):
    """The bin that takes the item off the bench, at the left of its picture: the sockets stand at the right."""
    owner, size = sheet.owner, sheet.px(34)
    fill, _ink = sheet.tone("plain", sheet.ground)
    sheet.paint.disc(size / 2, y + size / 2, size, fill, tags=("remove",))
    sheet.paint.image(sign_icon(sheet, "trash", sheet.px(17), owner.palette.muted), size / 2, y + size / 2, tags=("remove",))
    sheet.tips["remove"] = ("", owner.text("Item entfernen", "Remove item"))
    sheet.click("remove", owner.remove_item)


def item_head(sheet, width, y, size=128, title=""):
    """The item large in the middle with its name, rarity and item level; returns the bottom."""
    owner, px, middle = sheet.owner, sheet.px, width / 2
    remove_mark(sheet, y)
    if title:
        y = sheet.words(middle, y, title, 13, "bold", align="center") + px(8)
    item = owner.item
    gone = "destroyed" in (item.get("state") or ())
    sheet.art(item_art_ref(item["base"], item["base"]), middle, y + px(size) / 2, px(size), shade=.3 if gone else 1.0)
    y = sheet.words(middle, y + px(size) + px(10), owner.base_name(item["base"]), 16, "bold", align="center", width=width,
                    limit=2) + px(8)
    chips = [] if gone else finish.defence_chips(owner, item)
    return sheet.chips(0, width, y, chips, align="center") + px(8) if chips else y


def item_facts(sheet, width, y):
    owner = sheet.owner
    return sheet.chips(0, width, y, [{"text": f"{owner.rarity_name()} · {owner.level_name()} {owner.item['level']}"},
                                     *finish.state_chips(owner, owner.item), finish.quality_chip(owner, owner.item),
                                     catalyst_chip(owner)], align="center")


def catalyst_chip(owner):
    """"20 % Leben": the quality a Breach catalyst gave the item, None without one."""
    name = owner.item.get("catalyst")
    if not name:
        return None
    from poe2_crafting_expert import TAGS

    tag, _kind = engine.catalyst(owner.db.currencies.get(name)) or ("", "")
    de, en, *_color = ("Verteidigung", "Defences") if tag == "defences" else TAGS.get(tag, ("Qualität", "Quality"))
    return {"text": f"+{engine.catalyst_quality(owner.item)} % {owner.text(de, en, en)}",
            "tip": (owner.material_name(name), owner.material_effect(name))}


def mod_rows(sheet, width, y, *, free=True, check=False, edit=False):
    """The item's modifiers with their tiers and its free places under "Präfixe" and "Suffixe"; returns the bottom. With
    `edit` a click on a tier changes it."""
    owner, px, item, db = sheet.owner, sheet.px, sheet.owner.item, sheet.owner.db
    info = engine.inspect(item, db)
    hits = [id(row) for row in crafting.reached(item, db, owner.wish_list()) if row is not None] if check else ()
    rows = {row["index"]: row for row in engine.rows(item, db)}
    limits = engine.limits(item, db) or (0, 0)
    edit, free = edit and not engine.sealed(item), free and not engine.sealed(item)
    sheet.mods = []  # (index, top, bottom) of every modifier, for a click with a material in the hand
    # Not on an item whose modifiers are partly a guess: read without headers, or a craft only said to have worked.
    sure = not (item.get("vague") or item.get("guessed"))
    whittled = finish.whittle_tips(owner, engine.whittled(item, db) if sure else None, lambda index: (
        "" if item["mods"][index].get("pendingReveal") else owner.mod_text(item["mods"][index])[0]))
    for side in ("prefix", "suffix"):
        count = info["freePrefixes" if side == "prefix" else "freeSuffixes"] or 0
        used = sum(row["side"] == side for row in item["mods"])
        if not (used or count or edit):
            continue
        most = limits[side == "suffix"]
        sheet.words(px(2), y, owner.side_name(side), 10, "bold", fill=owner.palette.muted)
        y = sheet.words(width - px(2), y, owner.text(f"{used} von {most}", f"{used} of {most}") if most else " ", 10,
                        fill=owner.palette.muted, align="right") + px(4)
        for index, row in enumerate(item["mods"]):
            if row["side"] != side:
                continue
            text, line, kind = owner.mod_text(row)
            editable = rows.get(index, {}).get("editable")
            tier = owner.tier_of(row)
            top = y
            y = sheet.slot(0, width, y, text, line=line, done=True if id(row) in hits else None, tip=kind,
                           remove=(lambda index=index: owner.remove_affix(index)) if edit and editable else None,
                           tier=f"T{tier['t']}" if tier else "",
                           pick=(lambda index=index: owner.pick_tier(index)) if edit and editable and tier else None,
                           ink=None if (factor := row.get("factor") or 1) == 1 else GOOD if factor > 1 else BAD,
                           sign=(finish.WHITTLING, whittled[index]) if index in whittled else None) + px(8)
            sheet.mods.append((index, top, y - px(8)))
        name = owner.side_name(side, one=True)
        if edit and item["rarity"] != "rare" and engine.manual_families(item, db, side):
            count = max(1, count)
        for _ in range(count if free else 0):
            y = sheet.slot(0, width, y, owner.text(f"{name} frei", f"{name} free", f"{name} frei"), free=True,
                           command=(lambda side=side: owner.pick_affix(side)) if edit else None) + px(8)
        y += px(4)
    return y


def wish_rows(sheet, width, y, *, edit=False):
    owner, px = sheet.owner, sheet.px
    wishes = owner.wish_list()
    for index, (wish, row) in enumerate(zip(wishes, crafting.reached(owner.item, owner.db, wishes))):
        text, line = owner.wish_text(wish)
        y = sheet.slot(0, width, y, text, line=line, done=row is not None, tier=owner.wish_kind(wish),
                       ink=owner.palette.text if row is not None or edit else None,
                       remove=(lambda index=index: owner.drop_wish(index)) if edit else None, most=3,
                       command=(lambda index=index: owner.pick_wish(index)) if edit else None) + px(8)
    return y


def weights_foot(sheet, width, y):
    """Where the chances come from (poe2_crafting_window.weights_text), under every item whose pool holds them."""
    line, title, note = sheet.owner.weights_text()
    if line:
        y = sheet.words(0, y, line, 8, fill=sheet.owner.palette.muted, width=width)
    if title:
        y = sheet.chips(0, width, y + sheet.px(6), [{"text": title, "tone": "dim", "tip": (title, note)}], size=9,
                        height=26)
    return y


def first_page(sheet, width, title, buttons):
    """Without an item: a question, two or three ways to one, and the classes by their pictures."""
    owner, px = sheet.owner, sheet.px
    y = sheet.words(width / 2, px(6), title, 20, "bold", align="center", width=width) + px(4)
    y = sheet.words(width / 2, y, owner.first_words(), 12, fill=owner.palette.muted, align="center",
                    width=width * .9) + px(14)
    gap = px(10)
    wide = min(px(250), (width - 2 * gap) / 3)
    x = (width - 3 * wide - 2 * gap) / 2
    for index, (label, command) in enumerate(buttons):
        sheet.button(x + index * (wide + gap), y, x + index * (wide + gap) + wide, label, command,
                     tone="plain" if index else "main", size=12, height=46)
    return kind_tiles(sheet, width, y + px(46 + 18))


def kind_tiles(sheet, width, y):
    """The classes in their groups, a tile with a picture each; one opens the list of its bases."""
    owner, px, colors = sheet.owner, sheet.px, sheet.owner.palette
    columns = max(2, int((width + px(8)) // px(132)))
    tile, high = (width - px(8) * (columns - 1)) / columns, px(118)
    for title, kinds in owner.start_kinds():
        y = sheet.words(0, y, title, 12, "bold", fill=colors.muted) + px(6)
        for index, (kind, base) in enumerate(kinds):
            left, top = (index % columns) * (tile + px(8)), y + (index // columns) * (high + px(8))
            ident = f"kind-{kind}".replace(" ", "_")
            sheet.paint.box(left, top, left + tile, top + high, px(12), mix_color(sheet.ground, colors.text, .05),
                            tags=(ident,))
            sheet.art(item_art_ref(base, base), left + tile / 2, top + px(38), px(62), tags=(ident,))
            name, font = owner.kind_label(kind), sheet.font(11, "bold")
            shown = name if measure(sheet, font, name) <= tile - px(10) else KIND_JOINT.sub(r"\g<0>- ", name)
            lines = wrap_lines(sheet, font, shown, tile - px(10))[:2]
            step = linespace(sheet, font)
            sheet.said.append(name)
            for place, line in enumerate(lines):
                sheet.create_text(round(left + tile / 2), round(top + px(92) + (place - (len(lines) - 1) / 2) * step),
                                  text=line, fill=colors.text, font=font, tags=(ident,))
            sheet.click(ident, lambda kind=kind: owner.open_kind(kind))
        y += -(-len(kinds) // columns) * (high + px(8)) + px(8)
    return y


def nothing_yet(sheet, width, title, buttons, text=""):
    """An empty tab: one question in the middle, what to press below it."""
    px, owner = sheet.px, sheet.owner
    y = max(px(40), (sheet.room or px(520)) / 2 - px(110))
    y = sheet.words(width / 2, y, title, 20, "bold", align="center", width=width * .8) + px(8)
    if text:
        y = sheet.words(width / 2, y, text, 12, fill=owner.palette.muted, align="center", width=width * .7)
    y += px(18)
    wide = min(px(320), width - px(20))
    for index, (label, command) in enumerate(buttons):
        y = sheet.button((width - wide) / 2, y, (width + wide) / 2, label, command,
                         tone="plain" if index else "main") + px(10)
    return y


# C: recipes ---------------------------------------------------------------------------------------------------------

class RecipesTab(Tab):
    def build(self):
        owner, px = self.owner, self.owner.px
        self.frame.columnconfigure(0, weight=1)
        self.frame.columnconfigure(1, minsize=px(440))
        self.frame.rowconfigure(0, weight=1)
        shell = owner.palette.shell
        self.list = SlimScroll(self.frame, shell, px, thumb=mix_color(shell, owner.palette.text, .25))
        self.list.frame.grid(row=0, column=0, sticky="nsew", padx=(px(20), px(4)), pady=px(16))
        self.cards = Sheet(self.list.body, owner, self.draw_cards, shell)
        self.cards.pack(fill="x")
        self.list.bind_wheel(self.list.canvas)
        self.list.bind_wheel(self.cards)
        self.list.canvas.bind("<Configure>", self.resized, add="+")
        self.panel(self.draw_recipe, self.draw_foot).grid(row=0, column=1, sticky="nsew", padx=(px(6), px(20)), pady=px(16))
        self.group, self.key = "all", crafting.RECIPES[0].key

    def resized(self, event):
        if event.height != self.cards.room:
            self.cards.room = event.height
            self.cards.follow()

    def refresh(self):
        self.cards.draw()
        super().refresh()

    def sheets(self):
        return [self.cards, *super().sheets()]

    def recipe(self):
        return next(recipe for recipe in ALL_RECIPES if recipe.key == self.key)

    def choose(self, key):
        self.key = key
        self.refresh()

    def filter(self, group):
        self.group = group
        shown = [recipe for recipe in ALL_RECIPES if group in ("all", recipe.group)]
        if self.key not in [recipe.key for recipe in shown]:
            self.key = shown[0].key
        self.refresh()

    def draw_cards(self, sheet, width):
        owner, px = self.owner, sheet.px
        chips = [{"text": owner.text(de, en, hybrid), "tone": "blue" if key == self.group else "plain",
                  "command": lambda key=key: self.filter(key)} for key, de, en, hybrid in RECIPE_FILTERS]
        if owner.item and owner.wish_list():
            chips.insert(0, {"text": owner.text("Weiter mit deinem Item", "Go on with your item"), "sign": "right",
                             "command": lambda: owner.set_mode("steps")})
        chips.append({"text": owner.text("Eigenes Ziel", "Own goal"), "command": owner.own_goal, "sign": "plus"})
        y = sheet.words(0, 0, owner.text("Was möchtest du craften?", "What do you want to craft?"), 17, "bold") + px(10)
        y = sheet.chips(0, width, y, chips, size=12, height=36) + px(14)
        shown = [recipe for recipe in ALL_RECIPES if self.group in ("all", recipe.group)]
        columns = 3 if width >= px(740) else 2 if width >= px(490) else 1
        gap = px(14)
        wide = (width - gap * (columns - 1)) / columns
        rows = -(-len(shown) // columns)
        # Two rows of chips where the card is too narrow for one.
        high = max(px(168 if wide >= px(270) else 206), min(px(240), ((sheet.room or 0) - y - gap * (rows - 1)) / rows))
        for index, recipe in enumerate(shown):
            left, top = (index % columns) * (wide + gap), y + (index // columns) * (high + gap)
            self.draw_card(sheet, recipe, left, top, wide, high)
        return y + rows * high + (rows - 1) * gap

    def draw_card(self, sheet, recipe, x, y, wide, high):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        chosen = recipe.key == self.key
        fill = colors.tones["selected"][0] if chosen else colors.card
        ident = f"card-{recipe.key}"
        sheet.paint.box(x, y, x + wide, y + high, px(16), fill, tags=(ident,))
        sheet.click(ident, lambda: self.choose(recipe.key))
        size = min(px(92), wide * .27)
        middle, left = y + high / 2, x + px(24) + size
        sheet.art(item_art_ref(recipe.base, recipe.base), x + px(12) + size / 2, middle, size, tags=(ident,))
        room = x + wide - px(12) - left
        title = owner.text(*recipe.title)
        font = sheet.font(13, "bold")
        lines = min(2, len(wrap_lines(sheet, font, title, room)))
        block = lines * linespace(sheet, font) * 1.1 + px(8 + 46 + 8 + 30)
        top = middle - block / 2
        top = sheet.words(left, top, title, 13, "bold", width=room, limit=2, tags=(ident,)) + px(8)
        path = owner.recipe_path(recipe)
        if path is None:
            return
        names = list(dict.fromkeys(step.names[-1] for step in path.steps if step.names))
        tile = min(px(46), (room - px(12)) / 3)
        for index, name in enumerate(names[:max(3, int(room // (tile + px(6))))]):
            at = left + index * (tile + px(6))
            sheet.paint.box(at, top, at + tile, top + tile, px(10), mix_color(fill, colors.text, .07), over=fill,
                            tags=(ident,))
            sheet.material(name, at + tile / 2, top + tile / 2, tile - px(8), tags=(ident,))
        de, en, tone = DIFFICULTY[path.difficulty]
        chips = [{"text": owner.text(de, en), "tone": tone}]
        sheet.chips(left, x + wide - px(4), top + tile + px(8), chips, over=fill, gap=5, size=10, height=28)

    def draw_recipe(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        recipe, path = self.recipe(), owner.recipe_path(self.recipe())
        size = px(76)
        sheet.art(item_art_ref(recipe.base, recipe.base), size / 2, size / 2, size)
        bottom = sheet.words(size + px(16), px(6), owner.text(*recipe.title), 16, "bold", width=width - size - px(16),
                             limit=2)
        wishes = recipe.targets(owner.db)
        y = max(size, sheet.words(size + px(16), bottom + px(2), owner.base_name(recipe.base), 11, fill=colors.muted)) + px(12)
        for wish in wishes:
            text, line = owner.wish_text(wish)
            y = sheet.slot(0, width, y, text, line=line, size=11, tier=owner.wish_kind(wish)) + px(6)
        if path is None:
            return y
        y = sheet.words(0, y + px(10), owner.text("So geht's", "How it works"), 14, "bold") + px(8)
        for index, step in enumerate(path.steps):
            y = self.draw_step(sheet, width, y, index + 1, step) + px(8)
        y += px(4)
        line, _title, _note = owner.weights_text(recipe.base)
        return sheet.words(0, y, line, 8, fill=colors.muted, width=width) if line else y

    def draw_step(self, sheet, width, y, number, step):
        """A step: its number, the materials as pictures, what to do and the chance of one try. No amounts of white
        bases: "291 Solar Amulets" helped nobody (Fabi, 23.12.2026)."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        fill = mix_color(sheet.ground, colors.text, .05)
        names = list(dict.fromkeys(step.names))
        text, chips = owner.step_line(step), owner.recipe_chips(step)
        size, gap, left = px(48), px(6), px(56)
        font = sheet.font(12)
        lines = len(wrap_lines(sheet, font, text, width - left - px(14)))
        head = size if names else 0
        body = lines * linespace(sheet, font) * 1.1
        under = left + len(names) * (size + gap) + sum(sheet.chip_size(chip, 11) + px(8) for chip in chips) > width - px(8)
        # The chips stand beside the pictures; under the text where the materials take the row.
        high = px(24) + (head + px(8) if names else 0) + body + (px(38) if chips and (under or not names) else 0)
        sheet.paint.box(0, y, width, y + high, px(12), fill)
        sheet.paint.disc(px(28), y + px(28), px(30), mix_color(fill, colors.text, .1), over=fill)
        sheet.create_text(px(28), round(y + px(28)), text=str(number), fill=colors.text, font=sheet.font(11, "bold"))
        top, x = y + px(12), left
        for index, name in enumerate(names):
            ident = f"need{len(sheet.said)}-{index}"
            sheet.material(name, x + size / 2, top + size / 2, size, tags=(ident,))
            sheet.tips[ident] = ("", owner.material_name(name))
            x += size + gap
        if chips and names and not under:
            sheet.chips(x + px(4), width - px(8), top + (size - px(30)) / 2, chips, over=fill)
        top = sheet.words(left, top + (head + px(8) if names else 0), text, 12, width=width - left - px(14))
        if chips and (under or not names):
            sheet.chips(left, width - px(8), top + px(8), chips, over=fill)
        return y + high

    def draw_foot(self, sheet, width):
        owner, px = self.owner, sheet.px
        recipe, y = self.recipe(), 0
        half = width * .51
        sheet.button(0, y, half, owner.text("Basis auf Trade", "Base on Trade"),
                     lambda: owner.open_trade(recipe.base, recipe.level), tone="plain", sign="external")
        return sheet.button(half + px(10), y, width, owner.text("Loslegen", "Start"), lambda: owner.start_recipe(recipe))


# D: item, way, wish -------------------------------------------------------------------------------------------------

class TargetTab(Tab):
    def build(self):
        px = self.owner.px
        for column, (weight, size) in enumerate(((3, 270), (6, 400), (3, 270))):
            self.frame.columnconfigure(column, weight=weight, minsize=px(size), uniform="")
        self.frame.rowconfigure(0, weight=1)
        self.panel(self.draw_item, self.draw_item_foot).grid(row=0, column=0, sticky="nsew", padx=(px(20), px(8)),
                                                             pady=px(16))
        self.middle = self.panel(self.draw_way, self.draw_foot, near=True)
        self.middle.grid(row=0, column=1, sticky="nsew", padx=px(8), pady=px(16))
        self.panel(self.draw_wish).grid(row=0, column=2, sticky="nsew", padx=(px(8), px(20)), pady=px(16))

    def refresh(self):
        self.stand_alone(self.middle, not self.owner.item)
        super().refresh()

    def draw_item(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return sheet.words(width / 2, 0, owner.text("Dein Item", "Your item"), 13, "bold", align="center",
                               fill=owner.palette.muted)
        y = item_head(sheet, width, 0, 108, owner.text("Dein Item", "Your item"))
        y = finish.lasting_rows(sheet, width, item_facts(sheet, width, y) + px(14))
        return owner.draw_unread(sheet, width, mod_rows(sheet, width, y, check=True))

    def draw_item_foot(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return 1
        y = weights_foot(sheet, width, 0) + px(10)
        return sheet.button_pair(
            y, width, (owner.text("Andere Basis", "Other base"), owner.open_bases, owner.text("Basis", "Base")),
            (owner.text("Importieren", "Import item"), owner.paste_item, "Import"))

    def draw_wish(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return sheet.words(width / 2, 0, owner.text("Dein Wunsch", "Your wish"), 13, "bold", align="center",
                               fill=owner.palette.muted)
        item, wishes = owner.item, owner.wish_list()
        y = sheet.words(width / 2, 0, owner.text("Dein Wunsch", "Your wish"), 13, "bold", align="center") + px(8)
        sheet.art(item_art_ref(item["base"], item["base"]), width / 2, y + px(54), px(108))
        done = sum(row is not None for row in crafting.reached(item, owner.db, wishes))
        title = (owner.text(f"{done} von {len(wishes)} erreicht", f"{done} of {len(wishes)} reached") if wishes
                 else owner.text("Was soll drauf?", "What should be on it?"))
        # On one line with both its ends: "What should be on it?" ran over the card's edges in the smallest window.
        points = next((size for size in range(16, 9, -1) if measure(sheet, sheet.font(size, "bold"), title) <= width), 9)
        y = sheet.words(width / 2, y + px(118), title, points, "bold", align="center") + px(52)
        y = wish_rows(sheet, width, y, edit=True)
        sides = [owner.db.family(wish["id"])["side"] for wish in wishes]
        for side, name in (("prefix", owner.text("Präfix", "Prefix", "Prefix")), ("suffix", "Suffix")):
            if sides.count(side) < 3:
                y = sheet.slot(0, width, y, owner.text(f"{name} wählen", f"Choose a {name.casefold()}", f"{name} wählen"),
                               free=True, command=lambda side=side: owner.pick_wish(side=side)) + px(8)
        return y

    def draw_way(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return first_page(sheet, width, owner.text("Welches Item willst du bauen?", "Which item do you want to build?"),
                              ((owner.text("Basis wählen", "Choose a base"), owner.open_bases),
                               (owner.text("Item importieren", "Import item"), owner.paste_item),
                               (owner.text("Rezepte ansehen", "Show recipes"), lambda: owner.set_mode("recipes"))))
        if not owner.wish_list():
            return nothing_yet(sheet, width, owner.text("Was soll drauf?", "What should be on it?"),
                               ((owner.text("Mod wählen", "Choose a modifier"), owner.pick_wish),
                                (owner.text("Rezepte ansehen", "Show recipes"), lambda: owner.set_mode("recipes"))))
        ways = owner.ways()
        path = owner.way()[1]
        # Without a price: what a way costs on average is true in the statistics only (Fabi, 26.12.2026).
        chips = [{"text": owner.text(*BUDGET_NAMES[key]), "tone": "blue" if chosen else "plain",
                  "command": lambda key=key: owner.set_budget(key)} for key, _way, chosen in ways if len(ways) > 1]
        chips.append({"text": owner.text("Materialien", "Materials"), "command": owner.toggle_materials,
                      "sign": "settings"})
        y = sheet.chips(0, width, 0, chips, align="center", size=12, height=38) + px(12)
        if facts := owner.way_facts(path):
            y = sheet.chips(0, width, y, facts, align="center") + px(12)
        if owner.materials_open:
            y = sheet.chips(0, width, y, owner.material_chips(), align="center") + px(14)
        if not path.steps and not path.left:
            return self.draw_ready(sheet, width, y)
        for index, step in enumerate(path.steps):
            y = self.draw_step(sheet, width, y, step, index == 0) + px(10)
        for wish in path.left:
            text, line = owner.wish_text(wish)
            y = sheet.slot(0, width, y + px(4), owner.text(f"Kein Weg zu: {text}", f"No way to: {text}"), line=line,
                           tier=owner.wish_kind(wish),
                           tip=owner.no_way_tip()) + px(6)
        return y

    def draw_ready(self, sheet, width, y):
        px, owner = sheet.px, self.owner
        y += px(50)
        sheet.paint.disc(width / 2, y + px(45), px(90), "#294d2b")
        sheet.paint.image(sign_icon(sheet, "check", px(54), GOOD), width / 2, y + px(45))
        return sheet.words(width / 2, y + px(108), owner.text("Alles drauf!", "All there!"), 20, "bold", align="center")

    def draw_step(self, sheet, width, y, step, first):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        fill = colors.tones["selected"][0] if first else mix_color(sheet.ground, colors.text, .05)
        size, x = px(66), px(16)
        left = x + len(step.names) * (size + px(6)) + px(10)
        room = width - left - px(14)
        chips = owner.step_chips(step)
        title = owner.step_title(step)
        font = sheet.font(13, "bold")
        lines = min(2, len(wrap_lines(sheet, font, title, room)))
        rows, used = 1, 0
        for chip in chips:
            wide = sheet.chip_size(chip) + px(8)
            if used and used + wide - px(8) > room:
                rows, used = rows + 1, 0
            used += wide
        block = lines * linespace(sheet, font) * 1.1 + px(8) + rows * px(30) + (rows - 1) * px(8)
        high = max(px(98), block + px(26))
        sheet.paint.box(0, y, width, y + high, px(14), fill)
        for index, name in enumerate(step.names):
            ident = f"step{len(sheet.said)}-{index}"
            sheet.material(name, x + index * (size + px(6)) + size / 2, y + high / 2, size, tags=(ident,))
            sheet.tips[ident] = ("", owner.material_name(name))
        top = y + (high - block) / 2
        top = sheet.words(left, top, title, 13, "bold", width=room, limit=2) + px(8)
        sheet.chips(left, left + room, top, chips, over=fill)
        return y + high

    def draw_foot(self, sheet, width, y=0):
        """The way into the guide, right below its steps (Fabi, 26.12.2026: nobody found it)."""
        owner = self.owner
        if not owner.item or not owner.wish_list():
            return y
        _key, path = owner.way()
        if not path.steps:
            return y if path.left else sheet.button(0, y, width, owner.text("Neues Item", "New item"), owner.new_item)
        return sheet.button(0, y, width, owner.text("Weiter mit der Anleitung", "Go on with the guide")
                            if owner.item.get("trail") or owner.place() else
                            owner.text("Schritt-für-Schritt-Anleitung starten", "Start the step-by-step guide"),
                            lambda: owner.set_mode("steps"), size=16, height=64, sign="right")


# A: one step at a time ------------------------------------------------------------------------------------------------

class StepsTab(Tab):
    def build(self):
        px = self.owner.px
        self.frame.columnconfigure(0, minsize=px(360))
        self.frame.columnconfigure(1, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self.panel(self.draw_item, self.draw_item_foot).grid(row=0, column=0, rowspan=2, sticky="nsew",
                                                             padx=(px(20), px(8)), pady=px(16))
        self.middle = self.panel(self.draw_step, self.draw_foot, near=True)
        self.middle.grid(row=0, column=1, sticky="nsew", padx=(px(8), px(20)), pady=(px(16), px(6)))
        rail = RoundCard(self.frame, self.owner.looks, fill=self.owner.palette.card, edge=self.owner.palette.card,
                         ground=self.owner.palette.shell, padx=16, pady=10, radius=px(16))
        rail.grid(row=1, column=1, sticky="ew", padx=(px(8), px(20)), pady=(px(6), px(16)))
        self.rail_card = rail
        self.rail = Sheet(rail.body, self.owner, self.draw_rail, self.owner.palette.card)
        self.rail.pack(fill="x")
        self.was_tight = False
        self.frame.bind("<Configure>", self.resized, add="+")

    def resized(self, _event):
        if self.was_tight != (tight := self.tight()):
            self.was_tight = tight
            for sheet in (self.rail, *reversed(self.middle.sheets)):
                sheet.follow()

    def refresh(self):
        px = self.owner.px
        self.stand_alone(self.middle, not self.owner.item)
        if not self.alone:
            # Without a way yet there is nothing on the rail: the step takes its place.
            if self.rail_parts():
                self.rail_card.grid()
                self.middle.grid(rowspan=1, pady=(px(16), px(6)))
            else:
                self.rail_card.grid_remove()
                self.middle.grid(rowspan=2, pady=px(16))
        super().refresh()
        self.rail.draw()

    def sheets(self):
        return [*super().sheets(), self.rail]

    def draw_item(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return sheet.words(width / 2, 0, owner.text("Noch kein Item", "No item yet"), 13, "bold", align="center",
                               fill=owner.palette.muted)
        y = sheet.chips(0, width, 0, [{"text": owner.text("Alle Rezepte", "All recipes"), "sign": "left",
                                       "command": lambda: owner.set_mode("recipes")}], size=12, height=32) + px(10)
        y = item_facts(sheet, width, item_head(sheet, width, y, 150)) + px(16)
        wishes = owner.wish_list()
        y = wish_rows(sheet, width, y)
        # What else came along on the way.
        hits = [id(row) for row in crafting.reached(owner.item, owner.db, wishes) if row is not None]
        others = [row for row in owner.item["mods"] if row["side"] and id(row) not in hits]
        if others and wishes:
            y = sheet.words(0, y + px(6), owner.text("Außerdem drauf", "Also on it"), 10, "bold",
                            fill=owner.palette.muted) + px(6)
        for row in others:
            text, line, kind = owner.mod_text(row)
            y = sheet.slot(0, width, y, text, line=line, size=11, tip=kind) + px(6)
        return owner.draw_unread(sheet, width, y)

    def draw_item_foot(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return 1
        y = weights_foot(sheet, width, 0) + px(10)
        return sheet.button(width * .15, y, width * .85, owner.text("Wunsch ändern", "Change the wish"),
                            lambda: owner.set_mode("target"), tone="plain", size=12, height=42)

    def draw_step(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return nothing_yet(sheet, width, owner.text("Womit fangen wir an?", "What shall we start with?"),
                               ((owner.text("Rezept wählen", "Choose a recipe"), lambda: owner.set_mode("recipes")),
                                (owner.text("Basis wählen", "Choose a base"), owner.open_bases),
                                (owner.text("Item importieren", "Import item"), owner.paste_item)), owner.first_words())
        if not owner.wish_list():
            return nothing_yet(sheet, width, owner.text("Was soll drauf?", "What should be on it?"),
                               ((owner.text("Mod wählen", "Choose a modifier"), owner.pick_wish),
                                (owner.text("Rezepte ansehen", "Show recipes"), lambda: owner.set_mode("recipes"))))
        _key, path = owner.way()
        if not path.steps and path.left:
            return nothing_yet(sheet, width, owner.text("Hier geht es nicht weiter", "This is where it ends"),
                               ((owner.text("Wunsch ändern", "Change the wish"), lambda: owner.set_mode("target")),
                                (owner.text("Neu beginnen", "Start over"), owner.restart)), owner.no_way_tip()[1])
        sheet.center = True
        if not path.steps:
            return self.draw_done(sheet, width)
        step, place = path.steps[0], owner.place()
        if not place:
            return self.draw_places(sheet, width, step)
        sheet.apart = place == "sim" and self.tight()
        # Here or in the game stays a choice, above everything it changes.
        y = sheet.chips(0, width, 0, [{"text": text, "tone": "blue" if key == place else "plain",
                                       "command": lambda key=key: owner.set_place(key)}
                                      for key, text in self.where()], align="center", size=12, height=36)
        y += px(4 if place == "game" and self.low() else 10)
        done = len(owner.item.get("trail") or ())
        count = {"text": owner.text(f"Schritt {done + 1} von {done + len(path.steps)}",
                                    f"Step {done + 1} of {done + len(path.steps)}")}
        chips = [count, *(owner.roll_chips() if place == "sim" else [owner.try_chip(step)])]
        if place == "game" and self.low():  # what to use comes first where the answers leave little room
            return self.draw_task(sheet, width, y, step, chips)
        if place == "sim" and self.low() and self.roll_room(sheet, width, y + px(32) + px(14), step) < px(72):
            return self.draw_low_roll(sheet, width, y - px(8 if self.tight() else 6), step, chips)
        y = sheet.chips(0, width, y, chips, align="center", size=12, height=32) + px(14)
        return (self.draw_roll if place == "sim" else self.draw_task)(sheet, width, y, step)

    def low(self):
        """Whether the card has little height: the writing and the buttons come before the pictures there."""
        return 1 < self.middle.body.winfo_height() < self.owner.px(420)

    def tight(self):
        """Whether the window is so low that the rail, the buttons and what the last roll brought give of their height,
        so what the step is for stays in sight. Measured at the tab, whose height none of them changes."""
        return 1 < self.frame.winfo_height() < self.owner.px(600)

    def button_height(self):
        return 44 if self.tight() else 56

    def where(self):
        owner = self.owner
        return (("sim", owner.text("Hier ausprobieren", "Try it here")),
                ("game", owner.text("Im Spiel mitcraften", "Craft along in game")))

    def draw_done(self, sheet, width):
        owner, px, middle = self.owner, sheet.px, width / 2
        y = 0
        if not self.low():
            sheet.paint.disc(middle, px(75), px(150), "#294d2b")
            sheet.paint.image(sign_icon(sheet, "check", px(88), GOOD), middle, px(75))
            y = px(168)
        y = sheet.words(middle, y, owner.text("Fertig, alles drauf!", "Done, all there!"), 24, "bold", align="center",
                        width=width)
        if owner.guide_state().get("start"):
            y = sheet.chips(0, width, y + px(10), owner.roll_chips(), align="center", size=13, height=36)
        return y

    def draw_places(self, sheet, width, step):
        """Before the first step of an item: who only tries it here is not asked what came up in the game (Fabi,
        26.12.2026, designs B and C)."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        y = sheet.words(width / 2, 0, owner.text("Wo craftest du?", "Where are you crafting?"), 20, "bold", align="center",
                        width=width) + px(14)
        gap = px(16)
        wide = min(px(400), (width - gap) / 2)
        size = max(px(76), min(px(150), (sheet.room or px(520)) - px(250), wide * .5)) // 8 * 8
        fill, disc = mix_color(sheet.ground, colors.text, .05), mix_color(sheet.ground, colors.shell, .55)
        tiles = ((owner.text("Das Runbook würfelt für dich. Kostet nichts.", "The Runbook rolls for you. It costs nothing."),
                  owner.text("Simulator starten", "Start the simulator")),
                 (owner.text("Du craftest in PoE 2, hier steht jeder Schritt.", "You craft in PoE 2, every step is shown "
                             "here."), owner.text("Anleitung starten", "Start the guide")))
        font = sheet.font(12)
        lines = max(len(wrap_lines(sheet, font, text, wide - px(28))) for text, _button in tiles)
        heads = max(len(wrap_lines(sheet, sheet.font(16, "bold"), name, wide - px(28))) for _key, name in self.where())
        head = heads * linespace(sheet, sheet.font(16, "bold")) * 1.1 + px(6)
        small = lines * linespace(sheet, font) * 1.1
        # The buttons stay in sight: a low window goes without the pictures, a very low one without the lines as well.
        room = (sheet.room or px(520)) - y
        bare = px(20) + head + px(14 + 54 + 18)
        if room < bare + small + size + px(12):
            size = 0
        told = room >= bare + small or size
        under = y + px(20) + (size + px(12) if size else 0) + head + (small if told else 0) + px(14)
        end = under + px(54) + px(18)
        for index, ((key, name), (text, button)) in enumerate(zip(self.where(), tiles)):
            left = width / 2 + (index - 1) * wide + (index - .5) * gap
            middle, ident = left + wide / 2, f"place-{key}"
            top = y + px(20) + (size + px(12) if size else 0)
            sheet.paint.box(left, y, left + wide, end, px(18), fill, tags=(ident,))
            sheet.click(ident, lambda key=key: owner.set_place(key))
            if size:
                sheet.paint.disc(middle, y + px(20) + size / 2, size, disc, over=fill, tags=(ident,))
            if size and key == "sim":
                sheet.material(owner.step_names(step)[-1], middle, y + px(20) + size / 2, size * .74, tags=(ident,))
            elif size:
                base = owner.item["base"]
                sheet.art(item_art_ref(base, base), middle, y + px(20) + size / 2, size * .74, tags=(ident,))
            top = sheet.words(middle, top, name, 16, "bold", align="center", width=wide - px(28), tags=(ident,)) + px(6)
            if told:
                sheet.words(middle, top, text, 12, fill=mix_color(colors.text, fill, .25), align="center",
                            width=wide - px(28), tags=(ident,))
            sheet.button(left + px(18), under, left + wide - px(18), button, lambda key=key: owner.set_place(key), size=14,
                         height=54)
        return end

    def step_facts(self, step, why):
        """The chips of a step: chance, price, why it comes now, and white bases on Trade where one crafts for real."""
        owner = self.owner
        chips = [*owner.step_chips(step),
                 {"text": owner.text("Warum dieser Schritt?", "Why this step?"), "tip": (owner.step_title(step), why)}]
        if anew := owner.anew_chip():
            chips.append(anew)
        if owner.item["rarity"] == "normal" and owner.place() == "game":
            chips.append({"text": owner.text("Basis auf Trade", "Base on Trade"), "sign": "external",
                          "command": lambda: owner.open_trade(owner.item["base"], owner.item["level"])})
        return chips

    def roll_room(self, sheet, width, y, step):
        """The height the simulator's writing and buttons leave to the picture. The room is the card's: whether the
        buttons lie in it or below changes nothing."""
        owner, px = self.owner, sheet.px
        headline, detail, _why = owner.step_words(step)
        room = self.middle.body.winfo_height() if self.middle.body.winfo_height() > 1 else sheet.room or px(600)
        texts = ((owner.step_title(step), 20, "bold", width - px(20)), (headline, 14, "bold", min(width - px(20), px(680))),
                 (detail, 13, "normal", min(width - px(20), px(640))))
        written = sum(len(wrap_lines(sheet, sheet.font(*look), text, wide)) * linespace(sheet, sheet.font(*look)) * 1.1
                      for text, *look, wide in texts if text)
        return room - (y + written + px(12 + 4 + 2 + 12 + 32 + 18 + 14 + self.button_height() + 14)
                       + self.said_size(sheet, width)[-1])

    def draw_low_roll(self, sheet, width, y, step, counts):
        """The simulator on a low card, built as what to use in the game there: under a picture of its own what the step
        does lay out of sight, and the edge cut through the picture or a sentence (980 × 640 at 130 %)."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        headline, detail, why = owner.step_words(step)
        title, own = owner.step_title(step), [chip for chip in owner.step_chips(step) if chip]
        size, first = self.beside(sheet, width, title, step, [*own, *counts])
        y = self.numbered(sheet, width, y, 0, title, owner.step_names(step), size, 60, first) + px(2)
        room = min(width - px(20), px(680))
        # Rather a goal in smaller letters than one that ends below the edge.
        points = 14
        while self.tight() and points > 10 and measure(sheet, sheet.font(points, "bold"), headline) > room:
            points -= 1
        for text, points, weight, fill, room in (
                (headline, points, "bold", GOOD if step.sure else colors.text, room),
                (detail, min(points, 13), "normal", mix_color(colors.text, sheet.ground, .18), min(room, px(640)))):
            if text:
                y = self.unbroken(sheet, y, linespace(sheet, sheet.font(points, weight)) * 1.1, lambda y: sheet.words(
                    width / 2, y, text, points, weight, fill, align="center", width=room)) + px(2)
        rest = [*counts[max(0, len(first) - len(own)):], *self.step_facts(step, why)[min(len(first), len(own)):]]
        return self.unbroken(sheet, y + px(8), px(32) + px(8), lambda y: sheet.chips(
            0, width, y, rest, align="center", size=12, height=32), px(8))

    def draw_roll(self, sheet, width, y, step):
        """The simulator: the material large in the middle and what it is for."""
        owner, px, colors, middle = self.owner, sheet.px, self.owner.palette, width / 2
        headline, detail, why = owner.step_words(step)
        names = owner.step_names(step)
        # As large as the writing leaves room for, down to a small one: what the roll brought and the buttons stay in
        # sight. In steps of 8: every size is a picture of its own that stays for as long as the Runbook runs.
        size = max(px(72), min(px(200), self.roll_room(sheet, width, y, step))) // 8 * 8
        ground = mix_color(sheet.ground, colors.text, .05)
        sheet.paint.disc(middle, y + size / 2, size, ground)
        sheet.material(names[-1], middle, y + size / 2, size * .74)
        # Omens stand beside the material they change.
        for index, name in enumerate(names[:-1]):
            small = size * .46
            at = middle - size / 2 - px(18) - small * (index + .5) - index * px(8)
            ident = f"omen{index}"
            sheet.paint.disc(at, y + size / 2, small, ground, tags=(ident,))
            sheet.material(name, at, y + size / 2, small * .8, tags=(ident,))
            sheet.tips[ident] = (owner.material_name(name), owner.material_effect(name))
        y = sheet.words(middle, y + size + px(12), owner.step_title(step), 20, "bold", align="center", width=width - px(20),
                        limit=2) + px(4)
        y = sheet.words(middle, y, headline, 14, "bold", GOOD if step.sure else colors.text, align="center",
                        width=min(width - px(20), px(680)))
        if detail:
            y = sheet.words(middle, y + px(2), detail, 13, fill=mix_color(colors.text, sheet.ground, .18), align="center",
                            width=min(width - px(20), px(640)))
        return sheet.chips(0, width, y + px(12), self.step_facts(step, why), align="center", size=12, height=32)

    def said_size(self, sheet, width):
        """(size of the writing, sign, room for it, its lines, their height, that of the card) of what the last roll
        brought: always at least two lines, so the button below stays under the pointer."""
        px = sheet.px
        tone, text, then = self.owner.roll_words()
        sign = {"good": "check", "bad": "close"}.get(tone, "")
        room = min(width, px(820)) - px(46 if sign else 20) - px(20)

        def lay(points):
            font, small = sheet.font(points, "bold"), sheet.font(points - 1)
            lines, more = wrap_lines(sheet, font, text, room), wrap_lines(sheet, small, then, room) if then else ()
            step, under = linespace(sheet, font) * 1.1, linespace(sheet, small) * 1.1
            return points, lines, len(more), len(lines) * step + len(more) * under, step + under

        if not self.tight():
            points, lines, _more, inner, least = lay(13)
            return points, sign, room, lines, inner, max(inner, least) + px(20)
        # Two lines in letters that fit them, and always the room of two of the larger ones.
        least = lay(11)[-1]
        points, lines, _more, inner, _least = next(
            (laid for laid in map(lay, range(11, 9, -1)) if len(laid[1]) + laid[2] <= 2), None) or lay(10)
        return points, sign, room, lines, inner, max(inner, least) + px(8)

    def draw_said(self, sheet, width, y):
        """What the last roll brought, right above the buttons and like them always in sight."""
        px = sheet.px
        tone, text, then = self.owner.roll_words()
        fill, ink = sheet.tone(tone, sheet.ground)
        points, sign, room, lines, inner, high = self.said_size(sheet, width)
        font, small = sheet.font(points, "bold"), sheet.font(points - 1)
        left, step = px(46 if sign else 20), linespace(sheet, font) * 1.1
        wide = max(max(measure(sheet, font, line) for line in lines), measure(sheet, small, then) if then else 0)
        x = (width - min(room, wide) - left - px(20)) / 2
        sheet.paint.box(x, y, width - x, y + high, px(14), fill)
        top = y + (high - inner) / 2
        if sign:
            sheet.paint.image(sign_icon(sheet, sign, px(20), ink), x + px(26), top + step / 2)
        top = sheet.words(x + left, top, text, points, "bold", ink, width=room)
        if then:
            sheet.words(x + left, top, then, points - 1, fill=ink, width=room)
        return y + high

    def numbered(self, sheet, width, y, number, text, names=(), size=16, picture=76, chips=()):
        """A numbered line in the middle, "1 [picture] Benutze im Spiel: …"; returns the bottom. 0 shows no number. `chips`
        stand below the writing, beside the picture."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        wide, font = px(picture), sheet.font(size, "bold")
        first = px(52) if number else 0
        left = first + len(names) * (wide + px(4)) + (px(10) if names else 0)
        lines = wrap_lines(sheet, font, text, width - left)
        step = linespace(sheet, font) * 1.1
        inner = len(lines) * step + (px(30) if chips else 0)
        high = max(wide if names else px(38), inner)
        broad = max(max(measure(sheet, font, line) for line in lines), self.row_size(sheet, chips))
        x, middle = (width - left - broad) / 2, y + high / 2
        if number:
            sheet.paint.disc(x + px(19), middle, px(38), mix_color(sheet.ground, colors.text, .12))
            sheet.create_text(round(x + px(19)), round(middle), text=str(number), fill=colors.text,
                              font=sheet.font(14, "bold"))
        for index, name in enumerate(names):
            ident = f"use{index}"
            sheet.material(name, x + first + index * (wide + px(4)) + wide / 2, middle, wide, tags=(ident,))
            sheet.tips[ident] = (owner.material_name(name), owner.material_effect(name))
        top = sheet.words(x + left, middle - inner / 2, text, size, "bold", width=width - left)
        sheet.chips(x + left, width, top + px(4), chips, size=10, height=26)
        return y + high

    @staticmethod
    def row_size(sheet, chips):
        """How wide small chips beside each other are."""
        return sum(sheet.chip_size(chip, 10) + sheet.px(8) for chip in chips) - (sheet.px(8) if chips else 0)

    def beside(self, sheet, width, text, step, chips=None):
        """(size of the writing, chips below it) of what to use on a low card: chance and price stand beside the picture
        and stay in sight, as long as that takes no more height than the writing alone. `chips`: others than the
        step's."""
        px, names = sheet.px, self.owner.step_names(step)
        room = width - (0 if self.owner.certain(step) else px(52)) - len(names) * px(64) - (px(10) if names else 0)
        chips = [chip for chip in (self.owner.step_chips(step) if chips is None else chips) if chip]
        while chips and self.row_size(sheet, chips) > room:
            chips.pop()

        def high(size):
            font = sheet.font(size, "bold")
            return len(wrap_lines(sheet, font, text, room)) * linespace(sheet, font) * 1.1
        size = 0
        for most in (max(px(60), high(14)), *((px(88),) if self.tight() else ())):  # a long name in large writing
            size = size or next((size for size in range(14, 9, -1) if high(size) + px(30) <= most), 0) if chips else 0
        return (size, chips) if size else (14, [])

    def draw_task(self, sheet, width, y, step, counts=()):
        """In the game: what to use there. What came of it is asked right below (draw_foot). `counts` are the chips that
        stand above it where there is room."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        if not owner.certain(step):
            sheet.below = lambda y: self.unbroken(sheet, y, px(34) + px(8), lambda y: sheet.chips(0, width, y, [{
                "text": owner.text("Item aus dem Spiel importieren", "Import the item from the game"),
                "command": owner.paste_item}], align="center", size=12, height=34), px(8))
        said = bool(owner.guide_state().get("said")) and not self.low()
        if said:
            y = self.draw_said(sheet, width, y) + px(14)
        headline, detail, why = owner.step_words(step)
        title = owner.step_title(step)
        task = (owner.text(f"Benutze im Spiel: {title}", f"Use in game: {title}") if step.names else
                owner.text("Deck den Mod im Spiel auf", "Reveal the modifier in game"))
        # "1" only where a "2" follows, the question.
        low = self.low()
        size, first = self.beside(sheet, width, task, step) if low else (16, [])
        y = self.numbered(sheet, width, y, 0 if owner.certain(step) else 1, task, owner.step_names(step), size,
                          60 if low else 76, first)
        y += px(2 if low else 8)
        # The wish itself stands on the green answer; without a question it stands here.
        if step.sure or step.status in ("prepare", "setup"):
            y = self.unbroken(sheet, y, linespace(sheet, sheet.font(14, "bold")) * 1.1, lambda y: sheet.words(
                width / 2, y, headline, 14, "bold", GOOD if step.sure else colors.text, align="center",
                width=min(width - px(20), px(680)))) + px(2)
        if detail and not (said and step.status == "setup"):  # the second time its red chip says enough
            y = self.unbroken(sheet, y, linespace(sheet, sheet.font(13)) * 1.1, lambda y: sheet.words(
                width / 2, y, detail, 13, fill=mix_color(colors.text, sheet.ground, .18), align="center",
                width=min(width - px(20), px(640))))
        return self.unbroken(sheet, y + px(10), px(32) + px(8), lambda y: sheet.chips(
            0, width, y, [*counts, *self.step_facts(step, why)[len(first):]], align="center", size=12, height=32), px(8))

    def unbroken(self, sheet, y, step, draw, gap=0):
        """The bottom of rows that `draw` puts from y on, each `step` high with the `gap` below it. On a low card its edge
        cuts through none of them: a row shows whole, or not at all until one scrolls."""
        step, there = round(step), set(sheet.find_all())
        bottom = draw(y)
        lower = sheet.room - y - max(0, (sheet.room - y + gap) // step) * step
        if self.low() and y < sheet.room < bottom and lower > 0:
            for item in set(sheet.find_all()) - there:
                sheet.move(item, 0, lower)
            bottom += lower
        return bottom

    def draw_foot(self, sheet, width, y=0):
        owner = self.owner
        if not owner.item or not owner.wish_list():
            return y
        _key, path = owner.way()
        place = owner.place()
        if not path.steps:
            return y if path.left else self.draw_end(sheet, width, y)
        if not place:
            return y
        return (self.draw_rolling if place == "sim" else self.draw_answers)(sheet, width, y, path)

    def buttons(self, sheet, width, y, buttons, height=56):
        """Buttons [(text, command, tone, own tag)] in the middle, beside each other where all of them fit in their writing."""
        px = sheet.px
        wides = [max(px(210), measure(sheet, sheet.font(14, "bold"), text) + px(56)) for text, *_ in buttons]
        if sum(wides) + px(10) * (len(buttons) - 1) <= width:
            x = (width - sum(wides) - px(10) * (len(buttons) - 1)) / 2
            for (text, command, tone, *tag), wide in zip(buttons, wides):
                bottom = sheet.button(x, y, x + wide, text, command, tone=tone, size=14, height=height, tag="".join(tag))
                x += wide + px(10)
            return bottom
        wide = min(width, max(wides))
        for text, command, tone, *tag in buttons:
            y = sheet.button((width - wide) / 2, y, (width + wide) / 2, text, command, tone=tone, size=14,
                             height=height, tag="".join(tag)) + px(8)
        return y - px(8)

    def draw_end(self, sheet, width, y):
        owner = self.owner
        copy = (owner.text("Item kopieren", "Copy item"), owner.copy_item, "main")
        new = (owner.text("Neues Item", "New item"), owner.new_item, "plain")
        if not owner.guide_state().get("start"):  # nothing was rolled here
            return self.buttons(sheet, width, y, (copy, new))
        return self.buttons(sheet, width, y, (
            (owner.text("Jetzt im Spiel craften", "Now craft it in game"), lambda: owner.set_place("game"), "main"),
            (owner.text("Nochmal würfeln", "Roll again"), owner.roll_again, "plain"), new))

    def draw_rolling(self, sheet, width, y, path):
        """The simulator's buttons; while it rolls how far it is, and how to stop it."""
        owner, step, run = self.owner, path.steps[0], self.owner.rolling
        tight, height = self.tight(), self.button_height()
        y = self.draw_said(sheet, width, y) + sheet.px(8 if tight else 14)
        if run is not None:
            rolls = count_text(run.rolls, owner.language)
            return self.buttons(sheet, width, y, (
                (owner.text(f"Würfelt … {rolls}", f"Rolling … {rolls}"), lambda: None, "dim", "rolling"),
                (owner.text("Anhalten", "Stop"), run.stop, "plain", "stop")), height)
        name = owner.material_name(step.names[-1]) if step.names else ""
        buttons = [(owner.text(f"{name} benutzen", f"Use {name}") if name else owner.text("Mod aufdecken", "Reveal it"),
                    owner.roll, "main")]
        # How often a desecrated or otherworldly modifier comes is a guess: the tries it takes would tell nothing.
        apart = step.wishes and all(crafting.wish_source(owner.db, wish) for wish in step.wishes)
        if not owner.certain(step) and step.status != "setup" and not apart:
            buttons.append((owner.text("Würfeln, bis es klappt", "Roll until it hits"), lambda: owner.roll(until=True),
                            "plain"))
        return self.buttons(sheet, width, y, buttons, height)

    def draw_answers(self, sheet, width, y, path):
        """What came of the step in the game: green and what follows, red and what follows (Fabi, 26.12.2026). At the
        bottom of a low card (y 0) the tiles are flat, with the sign beside the writing."""
        owner, px, step = self.owner, sheet.px, path.steps[0]
        onward = owner.next_words(path)
        if owner.certain(step):
            return self.buttons(sheet, width, y, ((owner.text("Erledigt, ", "Done, ") + onward[:1].lower() + onward[1:],
                                                   owner.step_done, "yes"),), height=60)
        flat = not y
        if step.status == "setup":
            return self.draw_gone(sheet, width, y, step, flat)
        question, good, bad, adapts = owner.question(step)
        y = self.numbered(sheet, width, y, 2, question, size=14 if flat else 16) + px(6 if flat else 12)
        gap = px(14)
        wide = min(px(400), (width - gap) / 2)
        answers = ((good, onward, "yes", "check", owner.step_done), (bad, adapts, "no", "close", owner.step_missed))
        above, room = px(8 if flat else 54), wide - px(48 if flat else 28)
        large, small = (12, 10) if flat else (14, 12)
        # Smaller writing rather than a third line, which would hide what to use above.
        large = next((size for size in range(large, 8, -1) if flat and all(
            len(lines := wrap_lines(sheet, sheet.font(size, "bold"), title, room)) <= 2
            and max(measure(sheet, sheet.font(size, "bold"), line) for line in lines) <= room
            for title, *_ in answers)), 9 if flat else large)
        head, foot = sheet.font(large, "bold"), sheet.font(small)
        heads = [split_words(sheet, head, title, room)[0] for title, *_ in answers]  # none runs over the edge
        inner = [len(wrap_lines(sheet, head, title, room)) * linespace(sheet, head) * 1.1 + px(0 if flat else 4)
                 + len(wrap_lines(sheet, foot, text, room)) * linespace(sheet, foot) * 1.1 for title, (_title, text, *_) in zip(heads, answers)]
        high = above + max(inner) + px(8 if flat else 16)
        for index, (title, text, tone, sign, command) in enumerate(answers):
            left = width / 2 + (index - 1) * wide + (index - .5) * gap
            fill, ink = sheet.tone(tone, sheet.ground)
            sheet.paint.box(left, y, left + wide, y + high, px(18), fill, tags=(tone,))
            sheet.paint.image(sign_icon(sheet, sign, px(22 if flat else 28), ink), left + (px(22) if flat else wide / 2),
                              y + (high / 2 if flat else px(32)), tags=(tone,))
            x, align = (left + px(40), "left") if flat else (left + wide / 2, "center")
            top = y + (above + (max(inner) - inner[index]) / 2 if flat else above)
            top = sheet.words(x, top, heads[index], large, "bold", ink, align=align, width=room, tags=(tone,))
            sheet.said[-1] = title
            sheet.words(x, top + px(0 if flat else 4), text, small, fill=ink, align=align, width=room, tags=(tone,))
            sheet.click(tone, command)
        return y + high + 1  # their lowest line of pixels, too

    def draw_gone(self, sheet, width, y, step, flat):
        """Which modifier an Orb of Annulment took: only that says whether the side the wish needs has a place now (Fabi,
        27.12.2026). Prefixes on the left, suffixes on the right."""
        owner, px = self.owner, sheet.px
        y = self.numbered(sheet, width, y, 2, owner.text("Welcher Mod ist weg?", "Which modifier is gone?"),
                          size=14 if flat else 16) + px(6 if flat else 12)
        sides = [found for side in ("prefix", "suffix") if (found := [
            index for index in step.places if step.before["mods"][index]["side"] == side])]
        gap = px(14)
        wide = min(px(400), (width - gap * (len(sides) - 1)) / len(sides))
        bottom, left = y, (width - wide * len(sides) - gap * (len(sides) - 1)) / 2
        for column, places in enumerate(sides):
            x, top = left + column * (wide + gap), y
            if not flat:
                top = sheet.words(x + px(4), top, owner.side_name(step.before["mods"][places[0]]["side"]), 10, "bold",
                                  fill=owner.palette.muted) + px(6)
            rows = [owner.mod_text(step.before["mods"][index]) for index in places]
            # On a low card rather smaller writing than a second line, which would hide what to use above.
            size = min((11, 10, 9), key=lambda size: sum(len(wrap_lines(sheet, sheet.font(size, "bold"), text, wide - px(62)))
                                                         for text, *_ in rows)) if flat else 12
            for index, (text, line, tip) in zip(places, rows):
                top = sheet.slot(x, x + wide, top, text, line=line, tip=tip, size=size,
                                 command=lambda index=index: owner.step_gone(index)) + px(4 if flat else 6)
            bottom = max(bottom, top - px(4 if flat else 6))
        return bottom + 1

    def rail_parts(self):
        """[(names, "done"/"now"/"next")]: the steps taken and those to come."""
        owner = self.owner
        trail = list(owner.item.get("trail") or ()) if owner.item else []
        steps = owner.way()[1].steps if owner.item and owner.wish_list() else []
        return [(names, "done") for names in trail] + [(owner.step_names(step), "now" if not index else "next")
                                                       for index, step in enumerate(steps)]

    def draw_rail(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        high = px(48 if self.tight() else 84)
        parts = self.rail_parts()
        if not parts:
            return high
        parts = parts[-12:]
        pitch = min(px(132), (width - px(90)) / max(1, len(parts) - 1)) if len(parts) > 1 else 0
        left = (width - pitch * (len(parts) - 1)) / 2
        line = mix_color(sheet.ground, colors.text, .12)
        sheet.create_line(left, high / 2, left + pitch * (len(parts) - 1), high / 2, fill=line, width=px(3))
        for index, (names, state) in enumerate(parts):
            x = left + index * pitch
            size = high - px(4 if state == "now" else 16 if high >= px(84) else 10)
            size = min(size, pitch * .94) if pitch else size
            fill = colors.tones["selected"][0] if state == "now" else mix_color(sheet.ground, colors.text, .06)
            ident = f"rail{index}"
            sheet.paint.disc(x, high / 2, size, fill, tags=(ident,))
            sheet.material(names[-1], x, high / 2, size * .68, shade=1.0 if state != "next" else .72, tags=(ident,))
            sheet.tips[ident] = ("", " + ".join(owner.material_name(name) for name in names))
            if state == "done":
                tick = px(24) if high >= px(84) else px(18)
                sheet.paint.disc(x + size * .34, high / 2 + size * .34, tick, "#294d2b", sheet.ground, px(2))
                sheet.paint.image(sign_icon(sheet, "check", px(14 if high >= px(84) else 10), GOOD), x + size * .34,
                                  high / 2 + size * .34)
        return high


# B: the bench ---------------------------------------------------------------------------------------------------------

class BenchTab(Tab):
    def build(self):
        px = self.owner.px
        self.frame.columnconfigure(0, weight=5, minsize=px(340))
        self.frame.columnconfigure(1, weight=4, minsize=px(290))
        self.frame.columnconfigure(2, weight=4, minsize=px(310))
        self.frame.rowconfigure(0, weight=1)
        self.materials = self.panel(self.draw_materials)
        self.materials.grid(row=0, column=0, sticky="nsew", padx=(px(20), px(8)), pady=px(16))
        self.middle = self.panel(self.draw_item, self.draw_item_foot)
        self.middle.grid(row=0, column=1, sticky="nsew", padx=px(8), pady=px(16))
        self.choice = self.panel(self.draw_choice, self.draw_foot)
        self.choice.grid(row=0, column=2, sticky="nsew", padx=(px(8), px(20)), pady=px(16))
        self.pick = None  # (family, grade)
        self.view = "mods"  # what the expert mode shows on the left: "mods" or "materials"
        self.expert = None  # its panel, built when it first shows
        # As in the game: a right click takes a material up, a click on the item uses it (wish of 23.12.2026).
        self.held = ""
        self.used = "", 0.0  # material of the button below and when it was used
        self.families = {}  # tag of a tile: its family
        self.opened, self.closed = set(), set()  # RARE_GROUPS by hand
        for sheet in (self.materials.sheet, self.middle.sheet):
            sheet.bind("<Motion>", lambda event, sheet=sheet: self.carry(sheet, event.x, event.y), add="+")
            sheet.bind("<Leave>", lambda _event, sheet=sheet: sheet.delete("held"), add="+")
            sheet.bind("<Button-3>", self.take_up)
        self.middle.sheet.instead = self.use_held
        self.owner.window.bind("<Escape>", lambda _event: self.put_down(), add="+")
        self.owner.window.bind("<ButtonRelease-1>", self.let_go, add="+")

    def take_up(self, event):
        """A right click: the material under the pointer into the hand; anywhere else the hand is empty again."""
        sheet = event.widget
        family = self.families.get(sheet.tag_at(event.x, event.y)) if sheet is self.materials.sheet else None
        if family is None:
            self.put_down()
            return
        action = self.actions().get(family)
        if family in (self.owner.item.get("omens") or ()) or action is not None and action.category == "Ritual":
            self.put_down()
            self.choose(family)  # a right click switches an Omen in the game too
            return
        if self.family_of(self.chosen()[0]) != family:
            self.choose(family)
        self.held = self.chosen()[0]
        self.refresh()
        self.carry(sheet, event.x, event.y)

    def put_down(self):
        if self.held:
            self.held = ""
            for sheet in (self.materials.sheet, self.middle.sheet):
                sheet.delete("held")
            self.refresh()

    def let_go(self, event):
        """A click anywhere but on the item empties the hand (Fabi, 24.12.2026: nobody knew how to get rid of it). The
        window hears it after the widget itself, so what was clicked still does its work."""
        if self.held and event.widget is not self.middle.sheet and self.frame.winfo_exists():
            self.put_down()

    def carry(self, sheet, x, y):
        """The material in the hand beside the pointer."""
        sheet.delete("held")
        if self.held:
            size = sheet.px(44)
            sheet.material(self.held, x + size * .55, y + size * .55, size, tags=("held",))

    def use_held(self, event):
        """A click on the item with a material in the hand; with Shift it stays there."""
        if not self.held:
            # The second click of a double click on "Item entfernen" chooses nothing on the empty bench.
            return not self.owner.item and time.monotonic() - self.owner.removed_at < .5
        if event.widget.tag_at(event.x, event.y) == "remove":
            self.held = ""
            return False
        owner, name = self.owner, self.held
        action = self.actions().get(name)
        if action is None or action.disabled or action.min_level > owner.item["level"]:
            owner.notify(action.detail if action is not None and action.disabled and action.detail else
                         owner.text(f"Braucht Gegenstandsstufe {action.min_level}.", f"Needs item level {action.min_level}.",
                                    f"Braucht Itemlevel {action.min_level}.")
                         if action is not None and not action.disabled else self.why_not(name))
            self.put_down()  # it cannot be used here: it does not stay on the pointer
            return True
        if action.targets:
            index = next((index for index, top, bottom in getattr(event.widget, "mods", ()) if top <= event.y <= bottom), None)
            if index not in action.targets:
                owner.notify(owner.text("Klick auf den Mod, der ersetzt werden soll.", "Click the modifier to replace.")
                             if index is None else owner.text("Dieser Mod lässt sich damit nicht ersetzen.",
                                                              "This modifier cannot be replaced with it."))
                return True
            action = action.at(index)
        if not event.state & 1:
            self.held = ""
        self.pick = self.family_of(name), name
        owner.run(action)
        self.carry(event.widget, event.x, event.y)
        return True

    def refresh(self):
        self.stand_alone(self.middle, not self.owner.item)
        self.lay_left()
        for panel in self.panels:
            if panel not in (self.materials, self.expert) or panel.winfo_manager():
                panel.draw()

    def lay_left(self):
        """The materials on the left, or in expert mode the list of modifiers, which takes more room."""
        px, owner = self.owner.px, self.owner
        if not owner.item:
            return
        ended = not self.sections()  # nothing to click any more: the item and what became of it take the room
        self.frame.columnconfigure(0, minsize=0 if ended else px(340))
        self.middle.grid_configure(padx=(px(20 if ended else 8), px(8)))
        if ended:
            for panel in filter(None, (self.materials, self.expert)):
                panel.grid_remove()
            self.frame.columnconfigure(0, weight=0)
            return
        mods = self.mods_shown()
        if mods and self.expert is None:
            from poe2_crafting_expert import ExpertPanel

            self.expert = ExpertPanel(self.frame, owner, self)
            self.panels.insert(1, self.expert)
        shown, hidden = (self.expert, self.materials) if mods else (self.materials, self.expert)
        if hidden is not None and hidden.winfo_manager():
            hidden.grid_remove()
        if not shown.winfo_manager():
            shown.grid(row=0, column=0, sticky="nsew", padx=(px(20), px(8)), pady=px(16))
        self.frame.columnconfigure(0, weight=8 if mods else 5)

    def expert_on(self):
        """Whether the expert mode has something to list: an item that takes no modifier any more has none."""
        return bool(self.owner.expert and self.owner.item and not engine.sealed(self.owner.item))

    def mods_shown(self):
        return self.expert_on() and self.view == "mods"

    def why_not(self, name):
        return finish.why_not(self.owner, name) or self.owner.text("Passt gerade nicht auf dieses Item.",
                                                                   "Does not fit this item right now.")

    def show(self, view):
        self.view = view
        self.refresh()
        self.choice.top()

    def draw_views(self, sheet, width):
        """Expert mode: what stands on the left; returns the bottom."""
        owner = self.owner
        return sheet.chips(0, width, 0, [
            {"text": text, "tone": "blue" if view == self.view else "plain", "command": lambda view=view: self.show(view)}
            for view, text in (("mods", owner.text("Was kann noch drauf?", "What else can it get?")),
                               ("materials", owner.text("Währung", "Materials", "Currency")))], size=12, height=36)

    def actions(self):
        return {action.name: action for action in self.owner.actions()}

    def groups(self):
        """[(title, [(family name, usable, active)])]: what this base can take, by kind."""
        return [(title, rows) for _key, title, rows in self.sections()]

    def sections(self):
        """The groups with their keys, RARE_GROUPS and "omens" among them."""
        owner, db, item = self.owner, self.owner.db, self.owner.item
        actions = self.actions()
        usable = lambda names: any(name in actions and not actions[name].disabled for name in names)
        profile = db.bases[item["base"]].get("profile")
        recipes = db.guaranteed.get(profile, {})
        quality = engine.quality_currency(db.bases[item["base"]])
        kind = db.bases[item["base"]].get("type")
        crafts = {}  # kind of craft: the materials for this class of item
        for name, record in db.crafts.items():
            if kind in record["craft"].get("classes", (kind,)):
                crafts.setdefault(record["craft"]["kind"], []).append(name)
        some = lambda *kinds: [name for each in kinds for name in crafts.get(each, ())]
        corruption = "corruption", owner.text("Verderben", "Corruption", "Corruption")
        if engine.sealed(item):
            names = [] if finish.finished(item) else some(*finish.SEALED_KINDS)
            return [(*corruption, [(name, name in actions, False) for name in names])] if names else []
        groups = [("orbs", owner.text("Sphären", "Orbs", "Orbs"),
                   [*ORBS, *some("sockets"), *([quality] if quality in db.currencies else ())])]
        for key, title, family in (("essences", owner.text("Essenzen", "Essences", "Essences"), "Essences"),
                                   ("alloys", owner.text("Legierungen", "Alloys", "Alloys"), "Expedition")):
            names = dict.fromkeys(re.sub(r"^(?:Lesser|Greater|Perfect) ", "", name) for name in recipes
                                  if (db.currencies.get(name) or {}).get("family") == family)
            groups.append((key, title, sorted(names)))
        groups.append(("desecration", owner.text("Entweihung", "Desecration", "Desecration"),
                       [name for name, action in actions.items() if action.category == "Abyss" and action.step != "reveal"]))
        active = list(item.get("omens") or ())
        groups.append(("runes", owner.text("Runen", "Runes"), rune_samples(owner)))
        groups.append(("forgemarks", owner.text("Schmiedespuren", "Forgemarks", "Forgemarks"),
                       [name for name, record in db.currencies.items() if kind in (record.get("forge") or {}).get("classes", ())
                        and (record["forge"]["kind"] != "upgrade" or item["level"] <= 35)]))
        groups.append(("catalysts", owner.text("Katalysatoren", "Catalysts", "Catalysts"),
                       sorted({name for name, action in actions.items() if action.step == "catalyst"} |
                              ({item["catalyst"]} if item.get("catalyst") else set()))))
        groups.append((*corruption, some("vaal", "infuser", *finish.SEALED_KINDS)))
        groups.append(("flux", owner.text("Flussmittel", "Fluxes", "Fluxes"), some("flux")))
        groups.append(("special", owner.text("Besonderes", "Special", "Besonderes"), some("lock", "mirror")))
        groups.append(("omens", owner.text("Omen", "Omens", "Omens"),
                       [*active, *(name for name, action in actions.items()
                                   if action.category == "Ritual" and name not in active)]))
        result = []
        for key, title, names in groups:
            rows = [(name, key == "runes" or usable(self.variants(name)) or name in active, name in active) for name in names]
            if rows:
                result.append((key, title, rows))
        return result

    def is_open(self, key, rows):
        """Whether a rare group shows its materials: opened by hand, or because it holds the chosen one."""
        if key == "runes":
            return False
        if key not in RARE_GROUPS or key in self.opened or engine.sealed(self.owner.item):
            return True
        return key not in self.closed and self.family_of(self.chosen()[0]) in [family for family, *_ in rows]

    def fold(self, key, is_open):
        (self.closed if is_open else self.opened).add(key)
        (self.opened if is_open else self.closed).discard(key)
        self.materials.draw()

    def variants(self, family):
        return [grade + family for grade in GRADES if grade + family in self.owner.db.currencies]

    def choose(self, family):
        self.held = ""
        actions = self.actions()
        if family in (self.owner.item.get("omens") or ()):
            self.owner.drop_omen(family)
            return
        if family in actions and actions[family].category == "Ritual":
            if not actions[family].disabled:
                self.owner.run(actions[family])
            else:
                self.owner.notify(actions[family].detail)
            return
        self.closed.clear()  # the group of the material taken shows again
        usable = [name for name in self.variants(family) if name in actions and not actions[name].disabled]
        self.pick = family, (usable or self.variants(family))[0]
        self.refresh()

    def choose_grade(self, name):
        self.pick = self.pick[0], name
        self.refresh()

    def chosen(self):
        """(name, action or None) of the chosen material; the first usable one at the start."""
        actions, item = self.actions(), self.owner.item
        if engine.sealed(item):  # what lies on the left is all there is
            names = [name for _key, _title, rows in self.sections() for name, *_ in rows]
            name = next((name for name in (*(self.pick or ())[1:], *actions, *names) if name in names), "")
            return name, actions.get(name)
        if self.pick and any(name in self.owner.db.currencies for name in self.pick[1:]):
            return self.pick[1], actions.get(self.pick[1])
        for name in ("Orb of Transmutation", "Orb of Augmentation", "Exalted Orb", "Regal Orb"):
            if name in actions:
                return name, actions[name]
        return "Exalted Orb", None

    def family_of(self, name):
        return next((name.removeprefix(grade) for grade in GRADES[1:] if name.startswith(grade)
                     and name.removeprefix(grade) in self.owner.db.currencies), name)

    def draw_materials(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        top = self.draw_views(sheet, width) + px(12) if self.expert_on() else 0
        self.families.clear()
        groups = self.sections() if owner.item else []
        if engine.sealed(owner.item or {}) and self.reveals():
            y = sheet.words(0, top + px(2), owner.text("Decke zuerst die Mods auf", "Reveal the modifiers first"), 14, "bold",
                            width=width) + px(6)
            return sheet.words(0, y, owner.text("Rechts wählst du jedes Mal einen von drei Mods.",
                                                "On the right you choose one of three modifiers each time."), 12,
                               fill=colors.muted, width=width)
        title = (owner.text("Jetzt aufs Item klicken", "Now click the item") if self.held else
                 owner.text("Währung anklicken", "Click a material", "Currency anklicken"))
        y = sheet.words(0, top + px(2), title, 14, "bold")
        chip = {"text": owner.text("Probieren kostet nichts", "Trying costs nothing"),
                "tip": (owner.text("Nur zum Ausprobieren", "Only for trying"),
                        owner.text("Die Werkbank würfelt mit den Mod-Pools von 1.0. An deinem Item im Spiel ändert sich "
                                   "nichts, und Zurück nimmt jeden Schritt wieder weg.",
                                   "The bench rolls with the modifier pools of 1.0. Nothing changes on your item in the "
                                   "game, and Back takes every step away again.") + "\n\n" +
                        owner.text("Wie im Spiel: Rechtsklick nimmt die Währung in die Hand, ein Klick aufs Item benutzt "
                                   "sie. Mit Umschalt bleibt sie in der Hand, ein Klick daneben legt sie weg.",
                                   "As in the game: a right click takes the currency up, a click on the item uses it. "
                                   "With Shift it stays in your hand, a click beside it puts it down.",
                                   "Wie im Spiel: Rechtsklick nimmt die Currency in die Hand, ein Klick aufs Item benutzt "
                                   "sie. Mit Shift bleibt sie in der Hand, ein Klick daneben legt sie weg."))}
        wide = sheet.chip_size(chip)
        if wide + px(200) < width:
            sheet.chip(width - wide, top + px(15), chip["text"], tip=chip["tip"])
        y += px(12)
        if not groups:
            return y
        chosen = self.family_of(self.chosen()[0])
        columns = max(4, int((width + px(8)) // px(84)))
        gap = px(8)
        tile = (width - gap * (columns - 1)) / columns
        high = min(tile, px(84))

        def tiles(rows, y):
            for index, (family, usable, active) in enumerate(rows):
                x, top = (index % columns) * (tile + gap), y + (index // columns) * (high + gap)
                ident = f"mat-{family}"
                lit = active or family == chosen
                fill = (colors.tones["selected"][0] if lit else mix_color(sheet.ground, colors.text, .06 if usable else .02))
                sheet.paint.box(x, top, x + tile, top + high, px(12), fill, tags=(ident,))
                sheet.material(family, x + tile / 2, top + high / 2, high * .74, shade=1.0 if usable else .4, tags=(ident,))
                sheet.click(ident, lambda family=family: self.choose(family))
                self.families[ident] = family
                sheet.tips[ident] = (owner.material_name(family), owner.material_effect(family))
            return y + (-(-len(rows) // columns)) * (high + gap) + px(8)

        if engine.sealed(owner.item):
            y = sheet.words(0, y - px(4), finish.locked_words(owner, owner.item) + " " + owner.text(
                "Jetzt geht nur noch das hier:", "Only these still work:"), 12, fill=colors.muted, width=width) + px(12)
            return tiles(groups[0][2], y)
        rare = [group for group in groups if group[0] in RARE_GROUPS]
        for key, name, rows in groups:
            if key == "omens" or key == groups[-1][0] and key in RARE_GROUPS:
                y = self.draw_rare(sheet, width, y, rare, tiles)
            if key not in RARE_GROUPS:
                y = tiles(rows, sheet.words(0, y, name, 11, "bold", fill=colors.muted) + px(6))
        return y

    def draw_rare(self, sheet, width, y, groups, tiles):
        """RARE_GROUPS two beside each other: a heading with the first pictures; the materials below an open one."""
        px, colors = sheet.px, self.owner.palette
        columns = 2 if width >= px(380) else 1
        gap, high = px(8), px(42)
        wide = (width - gap * (columns - 1)) / columns
        for start in range(0, len(groups), columns):
            line = groups[start:start + columns]
            for index, (key, title, rows) in enumerate(line):
                x, is_open, ident = index * (wide + gap), self.is_open(key, rows), f"group-{key}"
                fill = mix_color(sheet.ground, colors.text, .09 if is_open else .05)
                middle, right = y + high / 2, x + wide - px(18)
                sheet.paint.box(x, y, x + wide, y + high, px(12), fill, tags=(ident,))
                sheet.paint.image(sign_icon(sheet, "down" if is_open else "right", px(14), colors.muted), right, middle,
                                  tags=(ident,))
                font = sheet.font(11, "bold")
                sheet.said.append(title)
                end = sheet.create_text(round(x + px(12)), round(middle), text=title, anchor="w", fill=colors.text, font=font,
                                        tags=(ident,))
                small, left = px(26), sheet.bbox(end)[2] + px(10)
                count = max(0, min(len(rows), 4, int((right - px(12) - left) // small)))
                for place, (family, usable, _active) in enumerate(rows[:count]):
                    sheet.material(family, right - px(12) - (count - place - .5) * small, middle, small,
                                   shade=1.0 if usable else .4, tags=(ident,))
                sheet.click(ident, self.owner.pick_augment if key == "runes" else
                            lambda key=key, is_open=is_open: self.fold(key, is_open))
            y += high + gap
            shown = [group for group in line if self.is_open(group[0], group[2])]
            for _key, title, rows in shown:
                if len(shown) > 1:
                    y = sheet.words(0, y, title, 11, "bold", fill=colors.muted) + px(6)
                y = tiles(rows, y)
        return y + px(6)

    def draw_item(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return self.draw_start(sheet, width)
        item = owner.item
        y = item_head(sheet, width, px(2), 108)
        if engine.sealed(item):
            y = item_facts(sheet, width, y) + px(12)
            if "destroyed" in item["state"]:
                sheet.mods = []
                return y
        else:
            chips = [{"text": owner.rarity_name(key), "tone": "blue" if item["rarity"] == key else "plain",
                      "command": lambda key=key: owner.set_rarity(key)} for key in owner.rarities()]
            y = sheet.chips(0, width, y, chips, align="center") + px(8)
            sheet.create_window(round(width / 2), round(y + px(17)), window=owner.level_box(sheet))
            y += px(46)
            chips = [finish.lock_chip(owner, item), finish.quality_chip(owner, item), catalyst_chip(owner)]
            if any(chips):
                y = sheet.chips(0, width, y, chips, align="center") + px(8)
        finish.draw_sockets(sheet, width / 2 + px(76), px(2 + 54))
        y = mod_rows(sheet, width, finish.lasting_rows(sheet, width, y), edit=True)
        if owner.best_tiers():
            y = sheet.chips(0, width, y + px(2), [{"text": owner.text("Alle auf T1", "All to T1"),
                                                   "command": owner.raise_tiers}], align="center") + px(8)
        y = owner.draw_change(sheet, width, y)
        return owner.draw_unread(sheet, width, y)

    def draw_start(self, sheet, width):
        """The empty bench: read an item, or choose its class by the picture."""
        owner = self.owner
        return first_page(sheet, width, owner.text("Welches Item willst du craften?", "Which item do you want to craft?"),
                          ((owner.text("Item importieren", "Import item"), owner.paste_item),
                           (owner.text("Basis wählen", "Choose a base"), owner.open_bases),
                           (owner.text("Rezepte für Anfänger", "Recipes for beginners"), lambda: owner.set_mode("recipes"))))

    def draw_item_foot(self, sheet, width):
        owner, px = self.owner, sheet.px
        if not owner.item:
            return 1
        y = 0 if engine.sealed(owner.item) else weights_foot(sheet, width, 0) + px(10)
        if bench := self.actions().get(engine.REFORGE):
            y = sheet.button(0, y, width, owner.text("Umschmieden", "Reforge"), lambda: owner.run(bench)) + px(8)
        y = sheet.button(0, y, width, owner.text("Andere Basis", "Other base"), owner.open_bases, tone="plain", size=11,
                         height=38, short=owner.text("Basis", "Base")) + px(8)
        return sheet.button_pair(
            y, width, (owner.text("Neu beginnen", "Start over"), owner.restart, owner.text("Neu", "Reset")),
            (owner.text("Item entfernen", "Remove item"), owner.remove_item, owner.text("Entfernen", "Remove")))

    def reveals(self):
        return [action for action in self.owner.actions() if action.step == "reveal"]

    def draw_choice(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        if not owner.item:
            return 1
        reveals = self.reveals()
        if reveals:
            y = sheet.words(0, px(4), owner.text("Welcher Mod soll bleiben?", "Which modifier shall stay?"), 16, "bold",
                            width=width) + px(12)
            hidden = sum(bool(row.get("pendingReveal")) for row in owner.item["mods"])
            if hidden > 1:
                y = sheet.chips(0, width, y, [{"text": owner.text(f"Noch {hidden} aufzudecken", f"{hidden} left to reveal")}]) \
                    + px(12)
            for action in reveals:
                y = sheet.slot(0, width, y, shorten(owner.template(action.name)), line=action.name,
                               command=lambda action=action: owner.run(action)) + px(8)
            return y
        if self.mods_shown() and self.expert:
            return self.expert.draw_chosen(sheet, width)
        name, action = self.chosen()
        if not name:
            return self.draw_end(sheet, width)
        size = px(84)
        sheet.paint.disc(size / 2, size / 2, size, mix_color(sheet.ground, colors.text, .05))
        sheet.material(name, size / 2, size / 2, size * .74)
        y = sheet.words(size + px(14), px(12), owner.material_name(name), 16, "bold", width=width - size - px(14), limit=2)
        y = max(size, y) + px(12)
        variants = self.variants(self.family_of(name))
        if len(variants) > 1:
            chips = [{"text": owner.grade_name(each), "tone": "blue" if each == name else "plain",
                      "command": lambda each=each: self.choose_grade(each)} for each in variants]
            y = sheet.chips(0, width, y, chips) + px(10)
        used = *(action.omens if action else ()), name
        price = owner.price_text(owner.prices.of(used))
        risk = owner.risk_chip(action)
        y = sheet.chips(0, width, y, [{"text": price} if price else owner.open_price() if owner.unpriced(used) else None,
                                      risk]) + px(12)
        effect = finish.effect(owner, name, action) or (
            owner.detail(action.detail) if action and action.detail else owner.material_effect(name))
        effect = _RISK_WORDS.sub("", effect)
        effect = effect[:1].upper() + effect[1:]
        if action is None:
            y = sheet.words(0, y, self.why_not(name), 12, "bold", BAD, width=width) + px(6)
        elif action.min_level > owner.item["level"]:
            y = sheet.words(0, y, owner.text(f"Braucht Gegenstandsstufe {action.min_level}.", f"Needs item level "
                                             f"{action.min_level}.", f"Braucht Itemlevel {action.min_level}."), 12, "bold", BAD,
                            width=width) + px(6)
        if effect:
            y = sheet.words(0, y, effect, 11, fill=colors.muted, width=width, limit=5) + px(12)
        if action and action.targets:
            y = sheet.words(0, y, owner.text("Welcher Mod soll weg?", "Which modifier shall go?"), 13, "bold", width=width) \
                + px(8)
            for index in action.targets:
                text, line, tip = owner.mod_text(owner.item["mods"][index])
                y = sheet.slot(0, width, y, text, line=line, tip=tip,
                               command=lambda index=index: owner.run(action.at(index))) + px(8)
                if chips := finish.preview(owner, action.at(index)):
                    y = sheet.chips(px(12), width, y, chips, size=10, height=28) + px(12)
            return y
        if action and action.min_level <= owner.item["level"] and (chips := finish.preview(owner, action)):
            return self.draw_preview(sheet, width, y, chips)
        return self.draw_outcomes(sheet, width, y, action) if action else y

    def draw_end(self, sheet, width):
        """No material works any more: what the item is now, and the way back."""
        owner, px = self.owner, sheet.px
        names = finish.states(owner.item)
        name = names[0] if names else "corrupted"
        title, text = {
            "destroyed": (owner.text("Das Item ist weg", "The item is gone"), owner.text(
                "Die Sphäre hat es zerstört. Im Spiel gibt es dann kein Zurück.",
                "The orb destroyed it. In the game there is no way back then.",
                "Der Orb hat es zerstört. Im Spiel gibt es dann kein Zurück.")),
            "mirrored": (owner.text("Das ist die Kopie", "This is the copy"), owner.text(
                "Sie bleibt für immer so. Mit Zurück hast du wieder dein Original vor dir.",
                "It stays like this for good. Undo brings your original back.")),
        }.get(name, (finish.state_name(owner, owner.item), owner.text(
            "Das Item ist fertig. Kein Craft verändert es noch.", "The item is finished. No craft changes it any more.")))
        y = max(px(30), (sheet.room or px(400)) / 2 - px(80))
        y = sheet.words(width / 2, y, title, 18, "bold", finish.STATE_COLORS[name], align="center", width=width) + px(8)
        y = sheet.words(width / 2, y, text, 12, fill=owner.palette.muted, align="center", width=width * .9) + px(18)
        if not owner.undo or owner.undo[-1] is None:
            return y
        wide = min(px(240), width)
        return sheet.button((width - wide) / 2, y, (width + wide) / 2, owner.text("Einen Schritt zurück", "One step back"),
                            owner.undo_step, tone="plain", size=12, height=44)

    def draw_preview(self, sheet, width, y, chips):
        """Under Hinekora's Lock: what this very currency will do."""
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        size = px(30)
        sheet.material(finish.LOCK, size / 2, y + size / 2, size)
        sheet.words(size + px(8), y + px(4), owner.text("Genau das passiert", "Exactly this happens"), 12, "bold",
                    width=width - size - px(8))
        return sheet.chips(0, width, y + size + px(8), chips, size=12, height=34)

    def draw_outcomes(self, sheet, width, y, action):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        if blocks := finish.outlook(owner, action):
            for block in blocks:
                y = self.draw_title(sheet, width, y, block.title, finish.estimate_chip(owner, action))
                for text, line in block.slots:
                    y = sheet.slot(0, width, y, text, line=line, size=11) + px(8)
                most = max((share or 0 for *_, share, _bad in block.rows), default=0) or 1
                for sign, color, text, share, harmful in block.rows:
                    icon = sign_icon(sheet, sign, px(19), color) if color else mod_icon(sheet, sign, px(19))
                    y = self.draw_outcome(sheet, width, y, icon, text, share if len(block.rows) > 1 else None, most, harmful)
                y += px(8)
            chip = finish.enchantments_chip(owner, action)
            return sheet.chips(0, width, y, [chip]) + px(8) if chip else y
        kind, found, _about = owner.outcomes(action)
        if not found:
            chip = finish.level_chip(owner, action) if kind == "abyss" else finish.estimate_chip(owner, action)
            return sheet.chips(0, width, y, [chip]) if chip else y
        title = (owner.text("Was gehen kann", "What may go") if kind == "lose" else
                 owner.text("Mögliche Abgrund-Mods", "Possible Abyss modifiers", "Mögliche Abyss-Mods") if kind == "abyss" else
                 owner.text("Das kommt", "This comes") if len(found) == 1 else
                 owner.text("Was kommen kann", "What may come"))
        chip = finish.usual_chip(owner) if kind == "abyss" else finish.estimate_chip(owner, action)
        y = self.draw_title(sheet, width, y, title, chip)
        most = max((share or 0 for *_, share in found), default=0) or 1
        limit = 10
        for _side, line, share in found[:limit]:
            y = self.draw_outcome(sheet, width, y, mod_icon(sheet, line, px(19)), bare(shorten(owner.template(line))),
                                  share if len(found) > 1 else None, most, kind == "lose")
        more = len(found) - limit
        if more > 0:
            rest = "\n".join(bare(shorten(owner.template(line))) for _side, line, _share in found[limit:])
            y = sheet.chips(0, width, y + px(4), [{"text": owner.text(f"{more} weitere", f"{more} more"), "tone": "dim",
                                                   "tip": (owner.text("Außerdem möglich", "Also possible"), rest)}]) + px(8)
        return y

    def draw_title(self, sheet, width, y, title, chip=None):
        """A small heading, a quiet chip at its right end."""
        if chip:
            size = sheet.chip_size(chip, 9)
            sheet.chip(width - size, y + sheet.px(11), chip["text"], size=9, height=24, tone=chip["tone"], tip=chip["tip"])
        return sheet.words(0, y, title, 11, "bold", fill=self.owner.palette.muted) + sheet.px(6)

    def draw_outcome(self, sheet, width, y, icon, text, share, most, bad):
        """One thing that can happen, whole, its chance as a bar and a number; returns the bottom."""
        px, colors, font = sheet.px, self.owner.palette, sheet.font(11)
        room = width - px(32) - (0 if share is None else px(52) + px(62) + px(10))
        # A long word parts at its joint: "Betäubungsschwelle" ran under its bar in large writing.
        lines = wrap_lines(sheet, font, split_words(sheet, font, text, room)[0], room)
        step = round(linespace(sheet, font) * 1.1)
        high = px(34) + (len(lines) - 1) * step
        middle, right = y + high / 2, width
        sheet.paint.image(icon, px(12), middle)
        if share is not None:
            number = percent(share, self.owner.language, column=True)
            sheet.said.append(number)
            sheet.create_text(width, round(middle), text=number, anchor="e", fill=colors.text, font=sheet.font(11, "bold"))
            bar = px(62)
            right = width - px(52) - bar
            track = mix_color(sheet.ground, colors.text, .1)
            sheet.paint.box(right, middle - px(4), right + bar, middle + px(4), px(4), track)
            sheet.paint.box(right, middle - px(4), right + max(px(8), bar * share / most), middle + px(4), px(4),
                            BAD if bad else BAR, over=track)
        sheet.said.append(text)
        for index, line in enumerate(lines):
            sheet.create_text(px(32), round(middle + (index - (len(lines) - 1) / 2) * step), text=line, anchor="w",
                              fill=colors.text, font=font)
        return y + high

    def draw_foot(self, sheet, width):
        owner = self.owner
        if not owner.item or self.reveals():
            return 1
        if self.mods_shown() and self.expert:
            return self.expert.draw_foot(sheet, width)
        name, action = self.chosen()
        if action is None or action.targets or action.min_level > owner.item["level"]:
            return 1
        return sheet.button(0, 0, width, owner.text(f"{owner.material_name(name)} benutzen",
                                                    f"Use {owner.material_name(name)}"), lambda: self.use(name, action),
                            short=owner.text("Benutzen", "Use"))

    def use(self, name, action):
        """The button uses its material. After a Vaal Orb the Architect's Orb takes its place, which may destroy the
        item: the second click of a double click uses no other material than the first."""
        last, when = self.used
        now = time.monotonic()
        if last and last != name and now - when < .6:
            return
        self.used = name, now
        self.owner.run(action)


# Choosing a wish --------------------------------------------------------------------------------------------------------

class WishPicker:
    """Every modifier the base can carry in a list with signs and a search; a click chooses it, the smallest value below
    is optional. callback(group, value) gets the choice: the smallest value or the tier, None for any. `exact` puts one
    tier on the item by hand: it always has a tier, the best one at first."""

    def __init__(self, owner, groups, callback, *, side="", wish=None, exact=False):
        self.owner, self.groups, self.callback, self.side, self.exact = owner, groups, callback, side, exact
        self.group = next((group for group in groups if wish and (group.id == wish["id"] or wish["id"] in group.ids)
                           # A tier is wished of one family, whatever else says the same (make_wish).
                           and (list(group.ids) == list(wish.get("ids") or [wish["id"]])
                                or wish.get("rank") is not None and group.id == wish["id"] and group.ranks)), None)
        self.value = wish.get("value", wish.get("rank")) if wish else None
        self.query = ""
        colors, px = owner.palette, owner.px
        top = self.top = tk.Toplevel(owner.window)
        top.title(owner.text("Mod wählen", "Choose a modifier"))
        top.transient(owner.window)
        top.configure(bg=colors.shell)
        width, height = px(620), min(px(680), max(px(420), owner.window.winfo_height() - px(60)))
        x = owner.window.winfo_rootx() + max(0, (owner.window.winfo_width() - width) // 2)
        top.geometry(f"{width}x{height}+{x}+{owner.window.winfo_rooty() + px(30)}")
        frame = tk.Frame(top, bg=colors.shell, padx=px(18), pady=px(14))
        frame.pack(fill="both", expand=True)
        self.head = Sheet(frame, owner, self.draw_head, colors.shell)
        self.head.pack(fill="x")
        self.search = tk.StringVar()
        entry = SearchField(frame, owner.looks, owner.text("Mod suchen", "Search a modifier"), variable=self.search)
        entry.pack(fill="x", pady=(px(4), px(10)))
        watch(entry, self.search, lambda *_: self.find())
        self.foot = Sheet(frame, owner, self.draw_foot, colors.shell)
        self.foot.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.scroll = SlimScroll(frame, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.scroll.frame.pack(fill="both", expand=True)
        self.list = Sheet(self.scroll.body, owner, self.draw_list, colors.shell)
        self.list.pack(fill="x")
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.list)
        entry.bind("<Return>", self.enter)
        top.bind("<Escape>", lambda _event: top.destroy())
        owner.looks.dress(top, caption=colors.bar)
        entry.focus_set()

    def visible(self):
        words = self.query.casefold().split()
        found = []
        for group in self.groups:
            text = self.owner.group_text(group)
            if (not self.side or group.side == self.side) and all(word in (text + " " + group.label).casefold()
                                                                  for word in words):
                found.append((group, text))
        return found

    def find(self):
        self.query = self.search.get()
        self.list.draw()
        self.scroll.canvas.yview_moveto(0)

    def enter(self, _event=None):
        found = self.visible()
        if self.group is None and found:
            self.choose(found[0][0])
        elif self.group is not None:
            self.take()

    def set_side(self, side):
        self.side = side
        self.head.draw()
        self.find()

    def choose(self, group):
        self.group, self.value = group, group.ranks[0][0] if self.exact else None
        self.list.draw()
        self.foot.draw()

    def set_value(self, value):
        self.value = value
        self.foot.draw()

    def draw_head(self, sheet, width):
        owner, px = self.owner, sheet.px
        prefix = owner.text("Präfixe", "Prefixes", "Prefixes")
        chips = [{"text": text, "tone": "blue" if self.side == side else "plain",
                  "command": lambda side=side: self.set_side(side)}
                 for side, text in (("", owner.text("Alle", "All")), ("prefix", prefix),
                                    ("suffix", owner.text("Suffixe", "Suffixes", "Suffixes")))
                 if not (self.exact and self.side)]  # by hand it is for one free place: the other side has no lines
        used = sum(sheet.chip_size(chip) + px(8) for chip in chips) - px(8)
        sheet.words(0, 0, owner.text("Was soll drauf?", "What should be on it?"), 15, "bold")
        sheet.chips(width - used, width, px(2), chips)
        return px(38)

    def draw_list(self, sheet, width):
        px, colors, y = sheet.px, self.owner.palette, 0
        for group, text in self.visible():
            chosen = group is self.group
            fill = colors.tones["selected"][0] if chosen else colors.card
            ident = f"wish-{group.id}-{len(group.ids)}"
            sheet.said.append(text)
            sheet.paint.box(0, y, width, y + px(42), px(10), fill, tags=(ident,))
            sheet.paint.image(mod_icon(sheet, group.label, px(20)), px(26), y + px(21), tags=(ident,))
            side = "Prefix" if group.side == "prefix" else "Suffix"
            side = {"Prefix": self.owner.text("Präfix", "Prefix", "Prefix")}.get(side, side)
            chip = sheet.chip_size({"text": side}, 9)
            kind = self.owner.source_word(group.source)
            more = sheet.chip_size({"text": kind}, 9) + px(6) if kind else 0
            font = sheet.font(12, "bold")
            sheet.create_text(px(48), round(y + px(21)), text=fit(sheet, font, text, width - px(64) - chip - more), anchor="w",
                              fill=colors.text, font=font, tags=(ident,))
            sheet.chip(width - px(10) - chip, y + px(21), side, size=9, height=24, over=fill, tone="dim")
            if kind:
                sheet.chip(width - px(10) - chip - more, y + px(21), kind, size=9, height=24, over=fill, tone="dim")
            sheet.click(ident, lambda group=group: self.choose(group))
            y += px(48)
        return y

    def draw_foot(self, sheet, width):
        owner, px = self.owner, sheet.px
        if self.group is None:
            return sheet.words(0, px(4), owner.text("Klick auf einen Mod.", "Click a modifier."), 11,
                               fill=owner.palette.muted) + px(6)
        y = 0
        if self.exact:
            steps = [(rank, f"T{rank[1]} · {tier_span(lines)}") for rank, lines in self.group.ranks]
        else:
            steps = [(value, "≥ " + engine._plain(value)) for value in self.group.values[:8]]
            steps = steps or [(rank, f"T{rank}+") for rank, _lines in self.group.ranks[:8]]
        if len(steps) > 1:
            chips = [] if self.exact else [{"text": owner.text("Wert egal", "Any value"),
                                            "tone": "blue" if self.value is None else "plain",
                                            "command": lambda: self.set_value(None)}]
            chips += [{"text": text, "tone": "blue" if self.value == value else "plain",
                       "command": lambda value=value: self.set_value(value)} for value, text in steps]
            y = sheet.chips(0, width, 0, chips, size=11) + px(12)
        return sheet.button(0, y, width, owner.text("Übernehmen", "Take it"), self.take)

    def take(self):
        group, value = self.group, self.value
        self.top.destroy()
        self.callback(group, value)


class TierPicker:
    """The tiers of one modifier on the item, best first with values and item level; a click takes one."""

    def __init__(self, owner, index):
        self.owner, self.index = owner, index
        row = owner.item["mods"][index]
        self.now, self.tiers = owner.tier_of(row), sorted(owner.db.family(row["group"])["tiers"], key=lambda tier: tier["t"])
        self.title = owner.mod_text(row)[0]
        colors, px = owner.palette, owner.px
        top = self.top = tk.Toplevel(owner.window)
        top.title(owner.text("Stufe wählen", "Choose a tier"))
        top.transient(owner.window)
        top.configure(bg=colors.shell)
        width = px(440)
        height = min(px(110) + len(self.tiers) * px(48), max(px(320), owner.window.winfo_height() - px(60)))
        x = owner.window.winfo_rootx() + max(0, (owner.window.winfo_width() - width) // 2)
        top.geometry(f"{width}x{height}+{x}+{owner.window.winfo_rooty() + px(60)}")
        frame = tk.Frame(top, bg=colors.shell, padx=px(18), pady=px(14))
        frame.pack(fill="both", expand=True)
        self.scroll = SlimScroll(frame, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.scroll.frame.pack(fill="both", expand=True)
        self.list = Sheet(self.scroll.body, owner, self.draw, colors.shell)
        self.list.pack(fill="x")
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.list)
        top.bind("<Escape>", lambda _event: top.destroy())
        owner.looks.dress(top, caption=colors.bar)
        top.focus_set()

    def draw(self, sheet, width):
        owner, px, colors = self.owner, sheet.px, self.owner.palette
        y = sheet.words(0, 0, self.title, 14, "bold", width=width) + px(10)
        for tier in self.tiers:
            can, chosen = tier["ilvl"] <= owner.item["level"], self.now and tier["t"] == self.now["t"]
            ident, middle = f"tier{tier['t']}-{tier['id']}", y + px(20)
            sheet.paint.box(0, y, width, y + px(40), px(10), colors.tones["selected"][0] if chosen else colors.card,
                            tags=(ident,))
            ink, level = colors.text if can else colors.muted, f"{owner.level_name()} {tier['ilvl']}"
            values = owner.template(tier_span(tier["lines"]))
            sheet.said += [f"T{tier['t']}", values, level]
            sheet.create_text(px(14), round(middle), text=f"T{tier['t']}", anchor="w", fill=ink, font=sheet.font(12, "bold"),
                              tags=(ident,))
            small = sheet.font(10)
            sheet.create_text(round(width - px(12)), round(middle), text=level, anchor="e", fill=colors.muted, font=small,
                              tags=(ident,))
            font = sheet.font(12)
            sheet.create_text(px(58), round(middle), text=fit(sheet, font, values, width - px(80) - measure(sheet, small, level)),
                              anchor="w", fill=ink, font=font, tags=(ident,))
            if can:
                sheet.click(ident, lambda tier=tier: self.take(tier))
            y += px(46)
        return y

    def take(self, tier):
        self.top.destroy()
        self.owner.set_tier(self.index, tier)
