"""The crafting workbench as its own window with four tabs over one item and one list of wishes (Fabi, 22.12.2026:
"Ich will A-D haben mit einem Umschalter für die verschiedenen Modi oben als Reiter").

"Werkbank", "Wunsch-Item", "Rezepte" and "Schritt für Schritt" are drawn by poe2_crafting_tabs; this window keeps what
they share: item, wishes, budget, the way there (poe2_crafting_path), prices, undo and the list of bases, which opens
as a drawer on the left. The rules are those of the website's workbench (poe2_crafting_engine); every step rolls with
the catalogue weights and can be undone.
"""

import json
import math
import random
import re
import time
import tkinter as tk
import webbrowser
from tkinter import ttk
import tkinter.font  # noqa: F401  (chip widths)
from urllib.parse import quote, urlencode

from poe2_build_art import build_icon
from poe2_build_import_interface_controls import Notice, PlanLooks, Pill, RoundCard
from poe2_build_import_interface_inventory import _ScrollColumn
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_build_items import _display_line, _items, display_lines, item_art_ref
from poe2_build_values_ui import STAT_COLORS
import poe2_crafting_engine as engine
import poe2_crafting_finish as finish
from poe2_crafting_guides import Guide
from poe2_crafting_export import item_text
from poe2_crafting_import import ImportProblem, read_item
from poe2_crafting_recheck import recheck, veiled
from poe2_language import pair_text
import poe2_crafting_path as crafting
import poe2_crafting_play as play
from poe2_crafting_tabs import (ALL_RECIPES, BenchTab, RecipesTab, StepsTab, TargetTab, TierPicker,
                                WishPicker, bare, count_text, percent, shorten)
from poe2_overlay_controls import FlowRow, bind_own, brand_title, watch
from poe2_overlay_layout import text_share
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image
from poe2_sheet import HeadBar, Hint, ModeTrack, SearchField
from poe2_ssf import ssf_mode
from poe2_tool_dock import tool_window

# The groups follow the trade site: shields, bucklers, foci and quivers (slot "off") are armour.
SLOT_GROUPS = (
    ("weapons", "Waffen", "Weapons", ("main",)),
    ("armour", "Rüstung", "Armour", ("helm", "body", "gloves", "boots", "off")),
    ("jewellery", "Schmuck", "Jewellery", ("ring", "amulet", "belt")),
    ("jewels", "Juwelen", "Jewels", ("jewel",)),
    ("other", "Sonstiges", "Other", ()),
)
TYPE_LABELS = engine.TYPE_LABELS
SEARCH_DELAY = 160  # ms after the last keystroke before the base list follows the search
AT_ONCE = .02  # seconds a long sum takes in one piece before the window goes on
ART_AT_ONCE = 10  # so many pictures of the list of bases are read before the window answers again
AUTO_OPEN = 60  # a search with at most this many hits opens their classes by itself
# Exactly these attributes, one choice at a time: a pure INT chest is another thing than a DEX/INT one (feedback of
# 23.12.2026: "wanted INT, got DEX/INT").
ATTRIBUTES = (("str",), ("dex",), ("int",), ("str", "dex"), ("str", "int"), ("dex", "int"), ("str", "dex", "int"))
CATEGORY_LABELS = {
    "Currency": ("Sphären", "Orbs", "Orbs"), "Essences": ("Essenzen", "Essences", "Essences"),
    "Abyss": ("Entweihung", "Desecration", "Desecration"), "Ritual": ("Omen", "Omens", "Omens"),
    "Expedition": ("Legierungen", "Alloys", "Alloys"),
    "premium": ("Größere, Perfekte und Teures", "Greater, Perfect and expensive", "Greater, Perfect und Teures"),
}
MODES = (("bench", "Werkbank", "Workbench", BenchTab), ("target", "Wunsch-Item", "Dream item", TargetTab),
         ("recipes", "Rezepte", "Recipes", RecipesTab))
# A recipe's way step by step is the other page of the recipes tab (Fabi, 23.12.2026).
VIEWS = (*MODES, ("steps", "Schritt für Schritt", "Step by step", StepsTab))
EXPERT_KEY = "crafting_expert"  # the settings keep whether the expert mode is on
RARITIES = {"normal": ("Normal", "Normal"), "magic": ("Magisch", "Magic", "Magic"), "rare": ("Selten", "Rare", "Rare")}
KINDS = {"crafted": ("angefertigt", "crafted", "crafted"), "fractured": ("brüchig", "fractured", "fractured"),
         "desecrated": ("entweiht", "desecrated", "desecrated")}
# The marks of the Conquerors league on an item, by engine.mark_name: the client's names (KeywordPopups, German client).
MARKS = {"Forgemark": "Schmiedespur", "Greater Forgemark": "Größere Schmiedespur",
         "Perfect Forgemark": "Perfekte Schmiedespur", "Upgrading Forgemark": "Aufwertende Schmiedespur",
         "Bloodmark": "Blutspur"}
MARKET_WAIT, MARKET_TRIES = 700, 45  # ms between looks at prices still on their way, and how many
ROLL_WAIT, ROLL_LOOK, ROLL_SHOW = .04, 30, 250  # seconds a roll may hold the window, ms between looks and pictures of it
PLACEHOLDER = 97531
# What stands in for a number through the translation: a tier's range, or the "#" of a desired affix without its tier
# ("+# to maximum Life" stayed English in the German view, L112).
# Lines an item has as a flat number and as a percentage: there the % must stay to tell them apart.
FLAT_TOO = ("increased Armour", "increased Evasion Rating", "increased Energy Shield", "increased Physical Damage",
            "increased maximum Life", "increased maximum Mana", "increased maximum Energy Shield",
            "increased Accuracy Rating", "increased Spirit")
HELD = re.compile(f"(?:{engine.RANGE.pattern})|#", engine.RANGE.flags)


def _base_group(base):
    slot = base.get("slot")
    for key, _, _, slots in SLOT_GROUPS:
        if slot in slots:
            return key
    return "other"


class BaseEntry:
    """A base in the list: its name, the name shown, its class, group, drop level, attributes and search words."""

    __slots__ = ("name", "shown", "kind", "group", "level", "attrs", "words")

    def __init__(self, name, shown, kind, group, level, attrs, words):
        self.name, self.shown, self.kind, self.group = name, shown, kind, group
        self.level, self.attrs, self.words = level, attrs, words


def _pair_hover(button, chip):
    """The chip at a row's end lights up with its row and passes clicks on; chip.rest and chip.lit name its styles."""
    button.bind("<Enter>", lambda _e: chip.configure(style=chip.lit), add="+")
    button.bind("<Leave>", lambda _e: chip.configure(style=chip.rest), add="+")
    chip.bind("<Enter>", lambda _e: (button.state(["active"]), chip.configure(style=chip.lit)))
    chip.bind("<Leave>", lambda _e: (button.state(["!active"]), chip.configure(style=chip.rest)))
    chip.bind("<ButtonRelease-1>", lambda _e: button.invoke())


class BaseRow:
    """A base drawn on its class's canvas: the ids of its surface, picture, name, level chip and the chip's
    number, and the picture itself, which Tk forgets otherwise."""

    __slots__ = ("name", "top", "surface", "picture", "label", "chip", "level", "art")

    def __init__(self, name, top, surface, picture, label, chip, level):
        self.name, self.top, self.surface, self.picture = name, top, surface, picture
        self.label, self.chip, self.level, self.art = label, chip, level, None


class BaseSection:
    """A class of bases (Daggers, Boots, …) that opens on a click. Its rows are drawn on one canvas the first time
    they show: on Windows a widget per row costs about 4 ms, a drawn row a few canvas items. Filtering redraws the
    canvas, choosing a base only repaints the two rows that change, the pointer lights the row under it."""

    def __init__(self, owner, kind, names):
        self.owner, self.kind, self.names = owner, kind, names
        colors, px = owner.palette, owner.px
        self.frame = tk.Frame(owner.base_list.body, bg=colors.rail)
        self.head = ttk.Button(self.frame, style=owner.section_style(), cursor="hand2", takefocus=False,
                               command=lambda: owner.toggle_section(kind))
        self.head.pack(fill="x", pady=(px(4), px(1)))
        # ttk labels: a tk.Label with its own font costs about a millisecond each under Linux (Xft).
        rest, lit = colors.tones["section"][0], colors.tones["section"][3]
        self.count = ttk.Label(self.head, compound="center", cursor="hand2", style=owner.chip_style(rest))
        self.count.place(relx=1, x=-px(8), rely=.5, anchor="e")
        self.count.rest, self.count.lit, self.fill = owner.chip_style(rest), owner.chip_style(lit), rest
        _pair_hover(self.head, self.count)
        self.box = tk.Canvas(self.frame, bg=colors.rail, highlightthickness=0, bd=0, width=1, height=1,
                             cursor="hand2", takefocus=False)
        self.box.bind("<Configure>", self.resized)
        self.box.bind("<Motion>", lambda event: self.hover(self.row_at(event.y)))
        self.box.bind("<Leave>", lambda _event: self.hover(None))
        self.box.bind("<ButtonRelease-1>", self.click)
        self.rows, self.shown, self.matches, self.open, self.total = {}, [], list(names), False, None
        self.bare = []  # bases whose picture is still to come
        self.width, self.lit = 0, None
        owner.base_list.bind_wheel(self.frame)

    def update(self, names, open_):
        owner = self.owner
        self.matches = names
        total = len(names)
        if total != self.total or open_ != self.open:
            self.total = total
            self.head.configure(text=("▾ " if open_ else "▸ ") + owner.kind_label(self.kind))
            fill = mix_color(self.fill, owner.palette.text, .1)
            self.count.configure(text=str(total), image=owner.chip_image(str(total), fill))
        self.open = open_
        if not open_:
            if self.box.winfo_manager():
                self.box.pack_forget()
            return
        if names != self.shown or not self.rows:
            self.draw(names)
        if not self.box.winfo_manager():
            self.box.pack(fill="x", pady=(0, owner.row_gap))

    def draw(self, names, width=None):
        owner, box = self.owner, self.box
        box.delete("all")
        self.rows, self.lit, self.shown = {}, None, list(names)
        # The canvas fills the list's width; before it shows, the list itself tells that width.
        self.width = width or (box.winfo_width() if box.winfo_ismapped() else 0) \
            or owner.base_list.canvas.winfo_width()
        if self.width <= 1:
            self.width = owner.px(260)
        for index, name in enumerate(names):
            self.rows[name] = owner.draw_row(box, name, index * owner.row_pitch, self.width)
        box.configure(height=max(1, len(names) * owner.row_pitch - owner.row_gap))
        self.bare = list(names)
        self.draw_art()

    def draw_art(self):
        """The pictures of the bases, a handful at a time: a new one takes a few milliseconds to read."""
        now, self.bare = self.bare[:ART_AT_ONCE], self.bare[ART_AT_ONCE:]
        for name in now:
            row = self.rows[name]
            row.art = build_icon(self.box, item_art_ref(name, name), self.owner.row_art)
            if row.art:
                self.box.itemconfigure(row.picture, image=row.art)
        if self.bare:
            self.owner.when_idle(f"art-{self.kind}", self.draw_art)

    def resized(self, event):
        if event.width > 1 and event.width != self.width and self.shown:
            self.draw(self.shown, event.width)

    def row_at(self, y):
        pitch = self.owner.row_pitch
        index = y // pitch if y >= 0 else -1
        if 0 <= index < len(self.shown) and y - index * pitch < self.owner.row_height:
            return self.shown[index]
        return None

    def hover(self, name):
        if name == self.lit:
            return
        previous, self.lit = self.lit, name
        for each in (previous, name):
            if each in self.rows:
                self.paint(each)

    def paint(self, name):
        self.owner.paint_row(self.box, self.rows[name], self.width, lit=name == self.lit)

    def click(self, event):
        # The release counts where it happens: a press dragged off the list chooses nothing.
        name = self.row_at(event.y) if 0 <= event.x < self.width else None
        if name:
            self.owner.choose_base(name)

    # What a row shows, for tests and checks.
    def text_of(self, name):
        return self.box.itemcget(self.rows[name].label, "text")

    def level_of(self, name):
        return self.box.itemcget(self.rows[name].level, "text")

    def surface_of(self, name):
        return self.box.itemcget(self.rows[name].surface, "image")


class CraftingWindow:
    # (item text, item) that last went to the price check from here.
    sent = None

    def __init__(self, app):
        self.app = app
        self.language = app.language
        self.db = engine.bench()
        self.rng = random.Random()
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        colors = self.palette
        # Design C: STR, DEX and INT wear their attribute colours, chosen on a tint of it; two together the mix.
        stats = {key: STAT_COLORS.get(stat, colors.accent)
                 for key, stat in (("str", "strength"), ("dex", "dexterity"), ("int", "intelligence"))}
        for keys in ATTRIBUTES:
            key, tint = "/".join(keys), stats[keys[0]]
            for index, other in enumerate(keys[1:], 2):
                tint = mix_color(tint, stats[other], 1 / index)
            chosen = mix_color(colors.card, tint, .34)
            colors.tones[f"attr-{key}"] = (colors.field, colors.field, tint, mix_color(colors.field, tint, .16))
            colors.tones[f"attr-{key}-on"] = (chosen, chosen, mix_color(tint, "#ffffff", .3),
                                              mix_color(colors.card, tint, .42))
        # A class heading in the base list: flat on the rail, lit under the pointer.
        colors.tones["section"] = (colors.rail, colors.rail, colors.muted, mix_color(colors.rail, colors.text, .07))
        self.row_styles = {}
        self.chip_fonts, self.chip_images = {}, {}
        self.sections = {}
        self.search_job = None
        self.marked = None
        self.jobs = set()
        self.picker = None  # (base, open WishPicker)
        self.window = tool_window(app)
        self.hint = Hint(self)
        self.window.title(brand_title(self.text("Crafting-Werkbank", "Crafting workbench")))
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None),
                                  zoom=text_share(app))
        self.px = self.looks.px
        self.family = chrome_family(app)
        width = min(self.window.winfo_screenwidth() - 40, self.px(1400))
        height = min(self.window.winfo_screenheight() - 80, self.px(900))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(980)), min(height, self.px(640)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        bind_own(self.window, "<Destroy>", self.stop)  # also when it goes without close()
        state = getattr(app, "crafting_bench_state", None) or {}
        self.item = state.get("item")
        self.wishes = state.get("wishes", {})
        self.plans = state.get("plans", {})
        self.mode = state.get("mode")
        if self.mode not in [key for key, *_ in VIEWS]:
            self.mode = "bench"
        self.under_way = self.mode == "steps"  # the page the recipes tab was left on
        self.expert = bool((getattr(app, "prefs", None) or {}).get(EXPERT_KEY, state.get("expert")))
        self.budget = state.get("budget", "balanced")
        self.misses = dict(state.get("misses", {}))  # base: white bases that missed the first step
        self.group = state.get("group", "armour")
        self.attributes = set(state.get("attributes", ()))
        self.undo, self.redo = list(state.get("undo", ())), list(state.get("redo", ()))
        self.entries, self.kinds = self.build_index()
        # The classes the user opened; with a base already chosen its class starts open.
        self.expanded = set(state.get("expanded", ()))
        if "expanded" not in state and self.item and self.item["base"] in self.entries:
            self.expanded.add(self.entries[self.item["base"]].kind)
        self.collapsed = set()
        self.materials_open = False
        self.rolling = None  # the simulator's rolls under way (poe2_crafting_play.Run)
        self.prices, self.market_tries = crafting.Prices(), 0
        self.paths, self.recipes, self.waiting = {}, {}, {}
        self.guide = None  # (Guide, its planning) that next_recipe is at
        self.starts = list(state.get("starts", ()))  # recipes started: (item, wishes of its base before, the recipe's)
        # What "Item entfernen" took away, for Undo while this window is open; remember() leaves it out.
        self.removed, self.removed_at = None, 0.0
        self.groups_of, self.choice_of, self.outcome_of = {}, None, {}
        self.level_boxes = {}
        self.last_change = None
        self.raised = None  # (item, best_tiers of it)
        self.unread = []  # lines of a copied item the workbench could not place
        self.row_font = self.font(11)
        self.row_metrics()
        self.build()
        self.fill_bases()
        self.load_prices()
        self.refresh()
        self.seen_clip = self.clipboard()
        # Only now: Tk runs events while it waits for another program's clipboard, and came_back needs the text above.
        self.window.bind("<FocusIn>", self.came_back, add="+")
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # ------------------------------------------------------------------ helpers

    def text(self, de, en, hybrid=None):
        if self.language == "en":
            return en
        if self.language == "hybrid" and hybrid is not None:
            return hybrid
        return pair_text(de, en, self.language)

    def label(self, labels):
        return self.text(*labels)

    def font(self, size=10, weight="normal"):
        return (self.family, self.looks.pt(size), weight)

    def material_name(self, name):
        if name == engine.REFORGE:
            return self.text("Umschiedewerkbank", name, name)
        record = self.db.currencies.get(name) or {}
        return record.get("de") or name if self.language == "de" else name

    def base_name(self, name):
        """The name a base has in 1.0: the data keys bases by their 0.5 name and keeps the new one in name10."""
        if self.language != "de":
            return (self.db.bases.get(name) or {}).get("name10") or name
        return (_items().get(name) or {}).get("de") or name

    def kind_label(self, kind):
        de, en = TYPE_LABELS.get(kind, (kind, kind))
        return self.text(de, en, en)

    def line(self, text):
        return _display_line(text, self.language)

    def short_line(self, text):
        """An English line, ranges and all, short and in the view's language."""
        return shorten(self.template(text))

    def template(self, text):
        """A tier line with its ranges (or "#"), translated: they stand in as numbers through the translation."""
        ranges = []

        def hold(match):
            ranges.append(match.group(0))
            return str(PLACEHOLDER + len(ranges) - 1)

        held = HELD.sub(hold, text)
        translated = " / ".join(map(self.line, held.split(" / ")))  # a modifier of two lines
        for index, value in enumerate(ranges):
            translated = translated.replace(str(PLACEHOLDER + index), value, 1)
        return translated

    def wish_text(self, wish):
        """(short text in the view's language, English line for its sign) of a wish: "≥ 25 % Movement Speed"."""
        labels = {" / ".join(crafting.generic(line) for line in family["tiers"][0]["lines"])
                  for ident in wish.get("ids") or [wish["id"]] if (family := self.db.family(ident))}
        if len(labels) > 1:
            line, text = crafting.ANY_RESISTANCE, self.any_resistance("#% ")
        else:
            line = next(iter(labels), "")
            text = shorten(self.template(line))
        if wish.get("value") is not None:
            value = "≥ " + engine._plain(wish["value"])
            text = re.sub(r"[+−-]?#(%?)", lambda match: value + match.group(1), text, count=1)
        else:
            text = bare(text, percent=any(line.endswith(flat) for flat in FLAT_TOO))
        if wish.get("rank"):
            text += f" · T{wish['rank']}" + ("+" if wish.get("minimum") else "")
        return text, line

    def source_word(self, source):
        """"Entweiht" or "Jenseitig" for a wish that only such a modifier fulfils, else ""."""
        return {"Desecrated Modifiers": self.text("Entweiht", "Desecrated", "Desecrated"),
                "Otherworldly": self.text("Jenseitig", "Otherworldly", "Otherworldly")}.get(source, "")

    def wish_kind(self, wish):
        return self.source_word(crafting.wish_source(self.db, wish))

    def any_resistance(self, before=""):
        return before + self.text("Feuer-, Kälte- oder Blitzwiderstand", "Fire, Cold or Lightning Resistance",
                                  "Fire, Cold oder Lightning Resistance")

    def group_text(self, group):
        """How the list of wishes writes a modifier; "% Evasion Rating" beside "Evasion Rating"."""
        if group.label == crafting.ANY_RESISTANCE:
            return self.any_resistance("% ")
        return bare(shorten(self.template(group.label)))

    def mod_text(self, row):
        """(short text, English line for its sign, (whole line, its tier and kind) for the pointer) of a modifier."""
        kind = self.text(*KINDS[row["kind"]]) if row["kind"] in KINDS else ""
        if row.get("pendingReveal"):
            text = self.text("Unenthüllter Mod", "Unrevealed modifier")
            return text, "", (text, self.text("Wird am Brunnen der Seelen aufgedeckt.", "Revealed at the Well of Souls.",
                                              "Wird am Well of Souls aufgedeckt."))
        lines = engine.row_lines(row, self.db)
        if row["kind"] == "forged":
            name = engine.mark_name(row)
            text = self.text(MARKS[name], name, name)
            if row["group"]:
                text = shorten(self.line(lines[0])) + f" ({text})"
            return text, lines[0] if row["group"] else "", (text, self.text(
                "Wird an der Umschiedewerkbank zu einem brüchigen Mod.", "Becomes a fractured modifier at the Reforging "
                "Bench.", "Wird an der Reforging Bench zu einem fractured Mod."))
        if engine.enhanced(row, self.item, self.db):
            lines = engine.enhance(lines, engine.catalyst_quality(self.item))
        tier = self.tier_of(row)
        facts = [f"T{tier['t']} · {self.level_name()} {tier['ilvl']}" if tier else "",
                 self.side_name(row["side"], one=True) if row["side"] else "", kind,
                 f"× {row['factor']:.2f}".replace(".", "." if self.language == "en" else ",") if row.get("factor") else ""]
        shown = display_lines(lines, self.language)
        text = " / ".join(map(shorten, shown)) + (f" ({kind})" if kind else "")
        return text, " / ".join(lines), ("\n".join(shown), " · ".join(filter(None, facts)))

    def side_name(self, side, one=False):
        if side == "prefix":
            return self.text("Präfix", "Prefix", "Prefix") if one else self.text("Präfixe", "Prefixes", "Prefixes")
        return "Suffix" if one else self.text("Suffixe", "Suffixes", "Suffixes")

    def tier_of(self, row):
        return self.db.tier(row["group"], row["tier"], row.get("t")) if row.get("group") else None

    def rarity_name(self, key=None):
        return self.text(*RARITIES[key or self.item["rarity"]])

    def level_name(self):
        return self.text("Gegenstandsstufe", "Item level", "Itemlevel")

    def rarities(self):
        magic_only = self.db.bases[self.item["base"]].get("rarity") == "magic"
        return [key for key in RARITIES if key != "rare" or not magic_only]

    def grade_name(self, name):
        return next((self.text(*names) for grade, names in (
            ("Lesser ", ("Geringere", "Lesser", "Lesser")), ("Greater ", ("Größere", "Greater", "Greater")),
            ("Perfect ", ("Perfekte", "Perfect", "Perfect"))) if name.startswith(grade)), "Normal")

    def material_effect(self, name):
        if name == engine.REFORGE:
            return self.text("Macht aus jeder Spur auf dem Item einen brüchigen Mod aus seinem normalen Pool.",
                             "Turns every mark on the item into a fractured modifier of its normal pool.",
                             "Macht aus jeder Mark auf dem Item einen fractured Mod aus seinem normalen Pool.")
        if self.item and (words := finish.effect(self, name)):
            return words
        record = self.db.currencies.get(name) or {}
        return self.detail(" ".join(engine._record_text(record, self.language).split()))

    def detail(self, text):
        return re.sub(r"[+]?\(?[\d.]+(?:—|–|-)[\d.]+\)?[^·/]*", lambda m: self.template(m.group(0)), text) \
            if self.language == "de" else text

    def first_words(self):
        return self.text("Eigenes Item: im Spiel mit der Maus darauf, Strg+C, dann hier importieren.",
                         "Your own item: point at it in the game, press Ctrl+C, then import it here.")

    def key(self):
        return self.item["base"] if self.item else ""

    def plan(self):
        plan = self.plans.get(self.key())
        if plan is None:
            plan = self.plans[self.key()] = engine.Plan()
        return plan

    def remember(self):
        self.app.crafting_bench_state = {"item": self.item, "wishes": self.wishes, "plans": self.plans,
                                         "mode": self.mode, "expert": self.expert, "budget": self.budget, "misses": self.misses,
                                         "group": self.group, "attributes": sorted(self.attributes),
                                         "expanded": sorted(self.expanded),
                                         "undo": self.undo[-50:], "redo": self.redo[-50:], "starts": self.starts}

    def stop(self):
        """Calls off what still waits: its command goes with the window."""
        if self.rolling:
            self.rolling.stop()
            self.rolling = None
        if self.search_job:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        for job in self.jobs:
            self.window.after_cancel(job)
        self.jobs.clear()
        self.hint.hide()  # the tip still to come as well

    def close(self):
        self.stop()
        self.remember()
        self.window.destroy()

    def later(self, delay, work):
        """Runs work after a pause; the window's end calls off what still waits."""
        def run():
            self.jobs.discard(job)
            work()

        job = self.window.after(delay, run)
        self.jobs.add(job)

    def notify(self, text):
        self.notice.show_beside(self.brand, text, right=self.px(20), seconds=5)

    def error_text(self, code):
        return {
            "level": self.text("Gib eine ganze Gegenstandsstufe von 1 bis 100 ein.",
                               "Enter a whole item level from 1 to 100.", "Gib ein ganzes Itemlevel von 1 bis 100 ein."),
            "tier-level": self.text("Die gewählten Affixe erfordern eine höhere Gegenstandsstufe.",
                                    "The selected affixes require a higher item level.",
                                    "Die gewählten Affixe erfordern ein höheres Itemlevel."),
            "capacity": self.text("Auf dieser Affixseite ist kein Platz mehr frei.",
                                  "No slot is free on this affix side."),
            "magic-cap": self.text("Ein magisches Item trägt höchstens einen Präfix und einen Suffix. Entferne zuerst "
                                   "Mods.", "A magic item holds at most one prefix and one suffix. Remove modifiers "
                                   "first.", "Ein magic Item trägt höchstens einen Prefix und einen Suffix. Entferne "
                                   "zuerst Mods."),
            "group": self.text("Diese Modgruppe liegt schon auf dem Item.", "This modifier group is already on the item."),
            "rarity": self.text("Die Seltenheit passt nicht zu diesem Craft.", "The rarity does not allow this craft."),
            "pool": self.text("Kein passender Mod im Pool.", "No eligible modifier in the pool."),
        }.get(code, self.text("Dieser Craft ist im aktuellen Itemzustand nicht möglich.",
                              "This craft is not possible in the current item state."))

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px = self.palette, self.px
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        # The brand in place of the window's name (Fabi, 20.12.2026): icon, "Buildschmiede Runbook", sand dot, name.
        bar = HeadBar(content, self, self.text("Crafting-Werkbank", "Crafting workbench"), alone=True)
        self.brand, self.close_mark = bar.brand, bar.close_mark
        head = tk.Frame(content, bg=colors.shell, padx=px(20))
        head.pack(fill="x", pady=(px(12), 0))
        self.track = ModeTrack(head, self, [(key, self.text(de, en)) for key, de, en, _tab in MODES],
                               self.pick_tab)
        self.track.frame.grid(row=0, column=0, sticky="w")
        head.columnconfigure(0, weight=1)
        self.mode_pills = self.track.pills
        self.tools = tk.Frame(head, bg=colors.shell)
        head.bind("<Configure>", lambda event: self.lay_tools(event.width))
        self.redo_pill = Pill(self.tools, self.text("Vor", "Redo"), self.redo_step, looks=self.looks, ground=colors.shell)
        self.redo_pill.pack(side="right")
        self.undo_pill = Pill(self.tools, self.text("Zurück", "Undo"), self.undo_step, looks=self.looks, ground=colors.shell)
        self.undo_pill.pack(side="right", padx=(0, px(4)))
        # An item copied in the game (Ctrl+C, best Ctrl+Alt+C) as the starting point; Ctrl+V does the same.
        Pill(self.tools, self.text("Item importieren", "Import item"), self.paste_item, looks=self.looks,
             ground=colors.shell).pack(side="right", padx=(0, px(12)))
        # The way back out (Fabi, 24.12.2026): the item as the game would copy it, for Path of Building; Ctrl+C as well.
        self.copy_pill = Pill(self.tools, self.text("Item kopieren", "Copy item"), self.copy_item, looks=self.looks,
                              ground=colors.shell)
        self.copy_pill.pack(side="right", padx=(0, px(4)))
        self.base_pill = Pill(self.tools, self.text("Basis wählen", "Choose a base"), self.toggle_bases,
                              looks=self.looks, ground=colors.shell)
        self.base_pill.pack(side="right", padx=(0, px(4)))
        self.expert_pill = Pill(self.tools, self.text("Expertenmodus", "Expert mode"), self.toggle_expert,
                                looks=self.looks, ground=colors.shell, tone="selected" if self.expert else "plain")
        self.expert_pill.pack(side="right", padx=(0, px(4)))
        # Back to the price check, or there for the first time (Fabi, 28.12.2026): what is it worth now?
        self.check_pill = Pill(self.tools, self.text("Preis prüfen", "Check price"), self.check_price, looks=self.looks,
                               ground=colors.shell)
        if not ssf_mode(getattr(self.app, "prefs", None)):
            self.check_pill.pack(side="right", padx=(0, px(12)))
        self.lay_tools(0)
        for sequence in ("<Control-v>", "<Control-V>"):
            self.window.bind(sequence, self.paste_shortcut)
        for sequence in ("<Control-c>", "<Control-C>"):
            self.window.bind(sequence, self.copy_shortcut)
        self.window.bind("<Escape>", lambda _event: self.close_bases())
        self.stage = tk.Frame(content, bg=colors.shell)
        self.stage.pack(fill="both", expand=True)
        self.stage.columnconfigure(0, weight=1)
        self.stage.rowconfigure(0, weight=1)
        self.tabs = {}
        self.build_bases(self.stage)

    def lay_tools(self, width):
        """The buttons beside the tabs, or below them where the window is too narrow for both."""
        px, needed = self.px, self.track.frame.winfo_reqwidth() + self.tools.winfo_reqwidth()
        beside = needed + px(52) <= width
        self.tools.grid(row=0 if beside else 1, column=1 if beside else 0, sticky="e", pady=0 if beside else (px(8), 0))

    def tab(self, mode=None):
        """A tab, built when it first shows."""
        mode = mode or self.mode
        if mode not in self.tabs:
            self.tabs[mode] = next(tab for key, _de, _en, tab in VIEWS if key == mode)(self, self.stage)
        return self.tabs[mode]

    def build_bases(self, parent):
        colors, px = self.palette, self.px
        # A drawer over the tab: the list of bases is only needed for a moment.
        self.drawer = tk.Frame(parent, bg=colors.shell)
        card = RoundCard(self.drawer, self.looks, fill=colors.rail, ground=colors.shell)
        card.pack(fill="both", expand=True)
        rail = card.body
        self.bases_open = False
        head = tk.Frame(rail, bg=colors.rail)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Basis wählen", "Choose a base"), bg=colors.rail, fg=colors.text,
                 font=self.font(14, "bold"), anchor="w").pack(side="left")
        Pill(head, self.text("Schließen", "Close"), self.close_bases, looks=self.looks, ground=colors.rail,
             size=10).pack(side="right")
        self.search = tk.StringVar()
        entry = SearchField(rail, self.looks, self.text("Basis suchen", "Search a base"), variable=self.search)
        entry.pack(fill="x", pady=(px(6), px(6)))
        # Typing only restarts a short timer; the list follows once the keys rest, Enter at once.
        watch(entry, self.search, lambda *_: self.schedule_search())
        entry.bind("<Return>", lambda _e: self.flush_search())
        groups = FlowRow(rail, bg=colors.rail, gap=px(5))
        groups.pack(fill="x", pady=(0, px(6)))
        self.group_pills = {}
        for key, de, en, _ in SLOT_GROUPS:
            self.group_pills[key] = Pill(groups, self.text(de, en), lambda key=key: self.set_group(key),
                                         looks=self.looks, size=11, ground=colors.rail, padx=9, pady=3)
        attributes = FlowRow(rail, bg=colors.rail, gap=px(5))
        attributes.pack(fill="x", pady=(0, px(6)))
        self.attribute_pills = {}
        for keys in ATTRIBUTES:
            key = "/".join(keys)
            self.attribute_pills[keys] = Pill(attributes, key.upper(), lambda keys=keys: self.toggle_attribute(keys),
                                              looks=self.looks, size=11, ground=colors.rail, padx=9, pady=3,
                                              tone=f"attr-{key}")
        self.base_list = _ScrollColumn(rail, colors.rail)
        self.base_list.frame.pack(fill="both", expand=True)
        self.slim_scrollbar(self.base_list, colors.rail)
        self.no_bases = tk.Label(self.base_list.body, text=self.text("Keine passende Basis gefunden.",
                                                                     "No matching base found."),
                                 bg=colors.rail, fg=colors.muted, font=self.font(11), anchor="w")
        # The wheel scrolls the list over its empty end too; sections and rows bind themselves when built.
        self.base_list.bind_wheel(self.base_list.canvas)

    def slim_scrollbar(self, column, ground):
        """Design C: the slim, round scrollbar of the planner instead of the platform's."""
        for bar in column.frame.grid_slaves(column=1):
            bar.configure(style=self.looks.scrollbar(ground))
            column.frame.columnconfigure(1, minsize=bar.winfo_reqwidth())

    def row_metrics(self):
        """Size of the picture, height, gap and pitch of a drawn base row."""
        font = tk.font.Font(root=self.window, font=self.row_font)
        _, border = self.looks.image(self.palette.rail, self.palette.rail, self.palette.rail)
        self.row_art = self.px(34)
        self.row_height = max(font.metrics("linespace") + 2 * self.px(4), self.row_art + 2 * self.px(3), 2 * border)
        self.row_gap = self.px(3)
        self.row_pitch = self.row_height + self.row_gap

    def row_image(self, tone, lit, width):
        """The round surface of a base row at the list's width: the nine-slice picture of the row buttons, with its
        straight middle repeated by Tk (photo copy -to tiles the source)."""
        key = ("row", tone, lit, width)
        image = self.chip_images.get(key)
        if image is None:
            colors = self.palette
            fill, edge, _, light = colors.tones[tone]
            if lit:
                fill, edge = light, light if edge == fill else edge
            source, border = self.looks.image(fill, edge, colors.rail)
            image = self.chip_images[key] = tk.PhotoImage(master=self.window, width=width, height=self.row_height)
            size_x, size_y = source.width(), source.height()
            columns = ((0, border, 0, border), (border, size_x - border, border, width - border),
                       (size_x - border, size_x, width - border, width))
            rows = ((0, border, 0, border), (border, size_y - border, border, self.row_height - border),
                    (size_y - border, size_y, self.row_height - border, self.row_height))
            for sx0, sx1, dx0, dx1 in columns:
                for sy0, sy1, dy0, dy1 in rows:
                    if dx1 > dx0 and dy1 > dy0:
                        image.tk.call(image, "copy", source, "-from", sx0, sy0, sx1, sy1, "-to", dx0, dy0, dx1, dy1)
        return image

    def draw_row(self, canvas, name, top, width):
        """A base as a round row on its class's canvas: the picture and the name on the left, the drop level as a
        chip at the end."""
        colors, px = self.palette, self.px
        entry = self.entries[name]
        tone = "selected" if self.item and self.item["base"] == name else "plain"
        fill, _, ink, _ = colors.tones[tone]
        middle = top + self.row_height // 2
        surface = canvas.create_image(0, top, anchor="nw", image=self.row_image(tone, False, width))
        picture = canvas.create_image(px(8) + self.row_art // 2, middle)
        label = canvas.create_text(px(16) + self.row_art, middle, anchor="w", text=entry.shown, fill=ink, font=self.row_font)
        text = str(entry.level)
        image = self.chip_image(text, mix_color(fill, colors.text, .1))
        right = width - px(8)
        chip = canvas.create_image(right, middle, anchor="e", image=image)
        level = canvas.create_text(right - image.width() // 2, middle, text=text, fill=colors.muted,
                                   font=self.font(8, "bold"))
        # A long name stops short of the chip.
        limit = right - image.width() - px(6)
        box = canvas.bbox(label)
        for size in (10, 9):
            if box and box[2] > limit:
                canvas.itemconfigure(label, font=self.font(size))
                box = canvas.bbox(label)
        if box and box[2] > limit:
            shown = entry.shown
            while shown and (box := canvas.bbox(label)) and box[2] > limit:
                shown = shown[:-1]
                canvas.itemconfigure(label, text=shown.rstrip() + "…")
        return BaseRow(name, top, surface, picture, label, chip, level)

    def paint_row(self, canvas, row, width, lit=False):
        colors = self.palette
        tone = "selected" if self.item and self.item["base"] == row.name else "plain"
        fill, _, ink, _ = colors.tones[tone]
        canvas.itemconfigure(row.surface, image=self.row_image(tone, lit, width))
        canvas.itemconfigure(row.label, fill=ink)
        canvas.itemconfigure(row.chip, image=self.chip_image(canvas.itemcget(row.level, "text"),
                                                            mix_color(fill, colors.text, .1)))

    def section_style(self):
        if "section" not in self.row_styles:
            name = "Head." + self.looks.button("section", self.palette.rail, size=11)
            self.looks.style.configure(name, anchor="w", padding=(self.px(6), self.px(3), self.px(40), self.px(3)))
            self.row_styles["section"] = name
        return self.row_styles["section"]

    def chip_image(self, text, fill, size=8):
        """The capsule behind a chip's text, kept per text and colour: measuring text is slow under Linux (Xft)."""
        key = (text, fill, size)
        image = self.chip_images.get(key)
        if image is None:
            measure = self.chip_fonts.get(size)
            if measure is None:
                measure = self.chip_fonts[size] = tk.font.Font(root=self.window, font=self.font(size, "bold"))
            image = self.chip_images[key] = pill_image(self.window, measure.measure(text) + 2 * self.px(6),
                                                       measure.metrics("linespace") + self.px(3), fill)
        return image

    def chip_style(self, ground, ink=None, size=8):
        """The style of a chip's label on a ground; the capsule itself is the label's picture."""
        ink = ink or self.palette.muted
        key = ("chip", ground, ink, size)
        if key not in self.row_styles:
            name = f"Chip{len(self.row_styles)}.{self.looks.prefix}.TLabel"
            self.looks.style.configure(name, font=self.font(size, "bold"), background=ground, foreground=ink,
                                       padding=0, borderwidth=0)
            self.row_styles[key] = name
        return self.row_styles[key]

    # ------------------------------------------------------------------ state changes

    def pick_tab(self, mode):
        """A tab's pill. The recipes come back on the page they were left on, a second click shows all of them."""
        if mode == "recipes" and self.mode != "steps" and self.under_way and self.item:
            mode = "steps"
        self.set_mode(mode)

    def set_mode(self, mode):
        self.mode = mode if any(mode == key for key, *_ in VIEWS) else "bench"
        self.close_bases()
        self.refresh()

    def open_bases(self):
        self.bases_open = True
        # As wide as the long names of the runeforged bases need it in the writing chosen (Review 26.12.2026).
        self.drawer.place(x=0, y=0, relheight=1, width=min(self.px(460) * max(1, self.looks.zoom),
                                                           self.window.winfo_width() - self.px(40)))
        self.drawer.lift()
        self.base_pill.set_tone("selected")

    def close_bases(self):
        self.bases_open = False
        self.drawer.place_forget()
        self.base_pill.set_tone("plain")

    def open_kind(self, kind):
        """The list of bases at one class, from its picture on the empty bench."""
        self.attributes = set()
        self.expanded, self.collapsed = {kind}, set()
        self.search.set("")
        self.group = self.entries[self.kinds[kind][0]].group
        self.fill_bases()
        self.open_bases()
        self.window.update_idletasks()
        whole = self.base_list.body.winfo_reqheight()
        self.base_list.canvas.yview_moveto(self.sections[kind].frame.winfo_y() / whole if whole else 0)

    def start_kinds(self):
        """[(group, [(class, a base with its picture)])] for the empty bench."""
        found = []
        for key, de, en, _slots in SLOT_GROUPS:
            kinds = [(kind, next((name for name in self.kinds[kind] if item_art_ref(name, name)), self.kinds[kind][0]))
                     for kind in self.kinds_of(key)
                     if any(self.db.bases[name].get("craftable") is not False for name in self.kinds[kind])]
            if kinds:
                found.append((self.text(de, en), kinds))
        return found

    def toggle_expert(self):
        """"Was kann noch drauf?" beside the item: off at first, it is much at once for a beginner (Fabi, 23.12.2026)."""
        self.expert = not self.expert
        self.expert_pill.set_tone("selected" if self.expert else "plain")
        save = getattr(self.app, "save_preferences", None)
        if save is not None:
            save(**{EXPERT_KEY: self.expert})
        self.tab("bench").view = "mods"
        if self.expert:
            self.set_mode("bench")
        else:
            self.refresh()

    def toggle_bases(self):
        (self.close_bases if self.bases_open else self.open_bases)()

    def own_goal(self):
        """"Eigenes Ziel": the dream item without a recipe, starting with its base."""
        self.set_mode("target")
        if not self.item:
            self.open_bases()

    def set_budget(self, key):
        self.budget = key
        self.refresh()

    def toggle_materials(self):
        self.materials_open = not self.materials_open
        self.refresh()

    def flip(self, key):
        plan = self.plan()
        plan.enabled = [k for k in plan.enabled if k != key] if key in plan.enabled else [*plan.enabled, key]
        self.refresh()

    def set_group(self, key):
        self.group = key
        if self.search.get().strip():
            # A group pill leaves the search: the list then shows the group the user picked.
            self.search.set("")
        self.fill_bases()

    def toggle_attribute(self, keys):
        self.attributes = set() if self.attributes == set(keys) else set(keys)
        self.fill_bases()

    def toggle_section(self, kind):
        section = self.sections[kind]
        if section.open:
            self.expanded.discard(kind)
            self.collapsed.add(kind)
        else:
            self.expanded.add(kind)
            self.collapsed.discard(kind)
        section.update(section.matches, not section.open)
        self.remember()

    def schedule_search(self):
        if self.search_job:
            self.window.after_cancel(self.search_job)
        self.search_job = self.window.after(SEARCH_DELAY, self.fill_bases)

    def flush_search(self):
        """Shows the search's result now instead of after the typing pause."""
        if self.search_job:
            self.fill_bases()

    def change(self, item, note="", unread=(), fresh=False, rolled=False):
        """A new state of the item; a fresh one starts over, so nothing shows as gained or lost. What the simulator
        counted and said holds for the item it `rolled`: one changed on the bench keeps only the item of the start."""
        if item is None:
            return
        if not rolled and (item.get("guide") or {}).get("rolls"):
            item = {**item, "guide": {key: item["guide"][key] for key in ("place", "start")}}
        self.drop_offer()
        self.undo.append(self.item)
        self.redo.clear()
        self.last_change = None if fresh else (self.item, item)
        self.item = item
        self.unread = list(unread)
        self.refresh()
        if note:
            self.notify(note)

    def undo_step(self):
        self.drop_offer()
        if self.item is None and not self.undo and self.removed:
            self.put_back()
            return
        self.unread = []
        self.close_picker()  # the wishes may be others now
        if self.undo:
            for item, before, _wishes in self.starts:
                if item is self.item:  # the recipe's start: the own wishes come back with the own item
                    self.wishes[item["base"]] = before
            self.redo.append(self.item)
            self.item = self.undo.pop()
            self.last_change = None
            self.refresh()

    def redo_step(self):
        self.drop_offer()
        self.unread = []
        self.close_picker()
        if self.redo:
            self.undo.append(self.item)
            self.item = self.redo.pop()
            for item, _before, wishes in self.starts:
                if item is self.item:
                    self.wishes[item["base"]] = wishes
            self.last_change = None
            self.refresh()

    def restart(self, ask=False):
        """A new white base; `ask`: a new item, for which the guide asks again where one crafts."""
        if self.item:
            self.misses.pop(self.key(), None)
            guide = {"guide": self.guide_state()} if self.place() and not ask else {}
            self.change({**engine.new_item(self.item["base"], self.item["level"], self.db), **guide}, fresh=True)

    def remove_item(self):
        """The empty bench again (Fabi, 26.12.2026: "ich will dieses Item jetzt nicht mehr hier sehen"): the item goes
        with its history, its wishes and the materials chosen for its way. Other bases keep their wishes. Undo brings
        all of it back until the window closes."""
        if not self.item:
            return
        key = self.key()
        self.close_picker()
        self.removed = {
            "attributes": {name: getattr(self, name) for name in ("item", "undo", "redo", "starts", "budget", "unread",
                                                                  "materials_open", "under_way", "removed")},
            "of_base": [(kept, key, kept.pop(key)) for kept in (self.wishes, self.plans, self.misses) if key in kept]}
        self.item, self.last_change, self.unread = None, None, []
        self.undo, self.redo, self.starts = [], [], []
        self.budget, self.materials_open, self.under_way = "balanced", False, False
        self.close_bases()
        self.refresh()
        self.removed_at = time.monotonic()
        self.notice.show_offer(self.brand, self.text("Item entfernt", "Item removed"), self.text("Rückgängig", "Undo"),
                               self.undo_step, right=self.px(20), seconds=8)

    def put_back(self):
        """Undo of remove_item."""
        removed = self.removed
        for name, value in removed["attributes"].items():
            setattr(self, name, value)
        for kept, key, value in removed["of_base"]:
            kept[key] = value
        self.refresh()

    def drop_offer(self):
        """"Rückgängig" beside "Item entfernt" speaks of the last step only."""
        if self.notice.offer is not None:
            self.notice.hide()

    def new_item(self):
        """After a finished item: the next one starts at the recipes."""
        self.restart(ask=True)
        self.set_mode("recipes")

    def choose_base(self, name):
        level = self.item["level"] if self.item else 82
        level = max(level, self.db.bases[name].get("dropLevel") or 1)
        self.close_bases()
        if self.mode == "recipes":
            self.mode = "bench"
        self.change(engine.new_item(name, level, self.db), fresh=True)

    def take_goal(self, base, level, wishes=(), *, source=None):
        """A build guide's slot on the workbench (Fabi, 18.12.2026): its base as a normal item at the phase's level, the
        families of its stat priorities as wishes and "Wunsch-Item" open. False for a base the data lacks. source names
        where the goal comes from, (German, English); without it that is the guide."""
        if base not in self.db.bases:
            self.notify(self.text("Diese Basis kennt die Werkbank noch nicht.", "The workbench does not know this base yet."))
            return False
        level = max(int(level or 1), self.db.bases[base].get("dropLevel") or 1)
        entry = self.entries.get(base)
        if entry and entry.group != self.group and not self.search.get().strip():
            self.set_group(entry.group)
        if entry and entry.kind in self.sections and not self.sections[entry.kind].open:
            self.toggle_section(entry.kind)
        self.mode = "target"
        self.close_bases()
        source, name = self.text(*(source or ("Aus dem Build-Guide", "From the build guide"))), self.base_name(base)
        self.change(engine.new_item(base, level, self.db), f"{source}: {name}")
        listed = self.wishes.setdefault(self.key(), [])
        reasons, dropped = [], []
        groups = [group for group in self.groups() if group.label != crafting.ANY_RESISTANCE]
        for ident in wishes:
            if not ident or not self.db.family(ident):
                continue
            # The modifier whatever puts it there: rolled or by an essence.
            group = next((group for group in groups if ident in group.ids), None)
            wish = crafting.make_wish(group) if group else {"id": ident}
            if any(other["id"] == wish["id"] for other in listed):
                continue
            # A guide can name more than one item holds: no way leads there (feedback 25.12.2026).
            if reason := self.wish_refusal(wish, listed):
                reasons.append(reason)
                dropped.append(self.wish_text(wish)[0])
            else:
                listed.append(wish)
        self.refresh()
        if dropped:
            self.notify(" ".join((*dict.fromkeys(reasons), self.text("Nicht übernommen: ", "Left out: ")
                                  + ", ".join(dropped) + ".")))
        return True

    def paste_item(self):
        """The item in the clipboard, as the game copies it, becomes the item on the workbench: base, rarity, item level
        and its modifiers with tier and roll. Lines it cannot place stay listed under the item."""
        text = self.seen_clip = self.clipboard()
        try:
            result = read_item(text, self.db, self.language)
        except ImportProblem as problem:
            self.notify(self.import_text(str(problem)))
            return
        self.take_item(result)

    def take_item(self, result, back=False):
        """back: it came from the price check, and the note says how to get back there."""
        # On an item not read for certain nothing says which modifier an Omen of Whittling takes.
        item = {**result.item, **({} if result.exact else {"vague": True})}
        if raw := getattr(result, "raw", ""):
            item["source"] = raw
            if result.seen:
                item["seen"] = result.seen
        self.close_bases()
        # On the way in the game: a step that came good stays on the rail below, a miss leaves it the next one.
        if self.mode == "steps" and self.place() == "game" and self.item["base"] == item["base"]:
            item["guide"], item["trail"] = {"place": "game"}, list(self.item.get("trail", ()))
            steps = self.way()[1].steps if self.wish_list() and self.crafted_on(item) else ()
            if steps:
                rules = self.game_rules()
                rolled = rules.judge(steps[0], item)
                if rolled.hit or rolled.opened or rules.count(item) > rules.count(self.item):  # another wish came: a step as well
                    item["trail"].append(self.step_names(steps[0]))
                elif rolled.wrong and rolled.gone:
                    item["guide"]["said"] = self.said_of(rolled, "side")
        # The list shows the pasted base: its group, its class open.
        entry = self.entries.get(item["base"])
        if entry and entry.group != self.group and not self.search.get().strip():
            self.set_group(entry.group)
        if entry and entry.kind in self.sections and not self.sections[entry.kind].open:
            self.toggle_section(entry.kind)
        if self.mode == "recipes":
            self.mode = "bench"
        rarity = {"normal": "normal", "magic": self.text("magisch", "magic", "magic"),
                  "rare": self.text("selten", "rare", "rare")}[item["rarity"]]
        count, state = len(item["mods"]), finish.state_name(self, item)
        state = f", {state if self.language == 'hybrid' else state.casefold()}" if state else ""
        way = self.text(". Zurück geht es mit „Preis prüfen“.", ". “Check price” takes you back.") if back else ""
        self.change(item, self.text(f"Übernommen: {self.base_name(item['base'])}, {rarity}{state}, "
                                    f"{count} {'Mod' if count == 1 else 'Mods'}",
                                    f"Taken over: {self.base_name(item['base'])}, {rarity}{state}, "
                                    f"{count} modifier{'' if count == 1 else 's'}") + way, unread=result.unread)

    def crafted_on(self, item):
        """Whether the item read shows a craft since the last look at it: not the same item read once more, nor the one
        the answers of the guide already counted: they only guessed which modifier came."""
        if self.item.get("guessed"):
            return (self.item["rarity"], len(self.item["mods"])) != (item["rarity"], len(item["mods"]))
        before, now = (sorted([row["group"], row["tier"], row.get("t"), row["rolls"]] for row in each["mods"])
                       for each in (self.item, item))
        return self.item["rarity"] != item["rarity"] or before != now

    def clipboard(self):
        try:
            return self.window.clipboard_get()
        except tk.TclError:
            return ""

    def came_back(self, event):
        if event.widget is self.window:
            self.later(120, self.look_at_clipboard)

    def look_at_clipboard(self):
        """"Schritt für Schritt": the item copied in the game after a craft shows as soon as the window has the focus
        again. Only the same base counts, and Back takes it away. The simulator's item stays its own."""
        text = self.clipboard()
        if not text or text == self.seen_clip:  # empty, or another program holds it: the text read last still counts
            return
        self.seen_clip = text
        if self.mode != "steps" or not self.item or not self.wish_list() or self.place() == "sim":
            return
        try:
            result = read_item(text, self.db, self.language)
        except ImportProblem:
            return
        if result.item["base"] == self.item["base"]:
            self.take_item(result)

    def paste_shortcut(self, event):
        # Ctrl+V in a text field pastes there as always.
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text)):
            return None
        self.paste_item()
        return "break"

    def copyable(self):
        return bool(self.item) and "destroyed" not in (self.item.get("state") or ())

    def copy_item(self):
        """The item of the workbench into the clipboard, as if copied in the game."""
        if not self.copyable():
            return
        text = item_text(self.item, self.db)
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(text)
        except tk.TclError:  # another program holds the clipboard
            self.notify(self.text("Die Zwischenablage ist gerade belegt. Versuch es noch einmal.",
                                  "The clipboard is in use right now. Try again."))
            return
        self.seen_clip = text  # its own item is none to take over
        self.notify(self.text("Item kopiert. In Path of Building mit Strg+V einfügen.",
                              "Item copied. Paste it into Path of Building with Ctrl+V."))

    def check_price(self):
        """The item as it lies here in the price check: one copied in the game as that item with what changed on it, so
        "Original" there leads back to its listings."""
        guide = getattr(self.app, "current", None)
        if not self.copyable() or guide is None:
            return
        change = recheck(self.item, self.db)
        self.sent = change.raw, self.item
        if change.changed and not veiled(change.raw) and not veiled(change.source):
            guide._open_market_item_check(change.source, change=change)
        else:
            guide._open_market_item_check(change.raw)

    def holds(self, raw):
        """Whether the item of this text is the one that went to the price check from here and lies here still."""
        return self.sent is not None and self.sent[0] == raw and self.sent[1] is self.item

    def copy_shortcut(self, event):
        # Ctrl+C in a text field copies its words as always.
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text)):
            return None
        self.copy_item()
        return "break"

    def import_text(self, code):
        return {
            "empty": self.text("In der Zwischenablage ist kein Item. Fahre im Spiel über das Item und drücke Strg+C "
                               "(besser Strg+Alt+C), dann hier einfügen.",
                               "There is no item in the clipboard. Hover the item in the game and press Ctrl+C (better "
                               "Ctrl+Alt+C), then paste it here."),
            "unique": self.text("Uniques lassen sich nicht craften.", "Uniques cannot be crafted."),
            "base": self.text("Diese Basis kennt die Werkbank nicht.", "The workbench does not know this base."),
        }.get(code, self.text("Dieses Item lässt sich in der Werkbank nicht craften.",
                              "This item cannot be crafted in the workbench."))

    def set_rarity(self, value):
        """Manual crafting from an item one already has: the rarity is set by hand."""
        if not self.item or value == self.item["rarity"]:
            return
        try:
            self.change(engine.manual_set_rarity(self.item, self.db, value))
        except engine.CraftError as error:
            code = str(error)
            self.notify(self.error_text("magic-cap" if code == "capacity" and value == "magic" else code))

    def set_level(self, value):
        try:
            level = int(value)
            self.change(engine.set_level(self.item, self.db, level))
        except ValueError:
            self.notify(self.error_text("level"))
            self.refresh()
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            self.refresh()

    def run(self, action):
        try:
            result = action.apply(self.rng)
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            return
        self.change(result)

    # ------------------------------------------------------------------ rendering

    def refresh(self):
        if self.picker and self.picker[0] != self.key():
            self.close_picker()  # its modifiers are another base's
        if self.rolling and self.rolling.key != self.rolling_key():
            self.rolling.stop()  # another item, wish or budget: what it brings no longer counts
            self.rolling = None
        if self.mode in ("recipes", "steps"):
            self.under_way = self.mode == "steps"
        self.track.show("recipes" if self.mode == "steps" else self.mode)
        for pill in (self.copy_pill, self.check_pill):
            pill.button.state(["!disabled"] if self.copyable() else ["disabled"])
        self.undo_pill.button.state(["!disabled"] if self.undo or not self.item and self.removed else ["disabled"])
        self.redo_pill.button.state(["!disabled"] if self.redo else ["disabled"])
        self.mark_selection()
        self.hint.hide()
        tab = self.tab()
        for each in self.tabs.values():
            if each is not tab:
                each.frame.grid_remove()
        tab.frame.grid(row=0, column=0, sticky="nsew")
        if self.bases_open:
            self.drawer.lift()
        tab.refresh()
        self.remember()

    def build_index(self):
        """Every released base by its class: the list groups bases by the class in the data, never by their name,
        and a search finds a base by its name (0.5, 1.0 and German) and by its class."""
        entries, kinds = {}, {}
        items = _items()
        for name, base in self.db.bases.items():
            if base.get("release", "released") != "released" or base.get("hidden"):
                continue
            kind = base.get("type") or ""
            de, en = TYPE_LABELS.get(kind, (kind, kind))
            words = (name, base.get("name10"), (items.get(name) or {}).get("de"), kind, de, en)
            entries[name] = BaseEntry(name, self.base_name(name), kind, _base_group(base), base.get("dropLevel") or 0,
                                      frozenset(base.get("attrs") or ()),
                                      " ".join(word.casefold() for word in words if word))
            kinds.setdefault(kind, []).append(name)
        for names in kinds.values():
            names.sort(key=lambda name: (entries[name].level, entries[name].shown.casefold()))
        return entries, kinds

    def kinds_of(self, group=None):
        """The classes of a group (or of every group) in group order, then alphabetically as shown."""
        order = [key for key, *_ in SLOT_GROUPS]
        kinds = [kind for kind in self.kinds
                 if group is None or self.entries[self.kinds[kind][0]].group == group]
        return sorted(kinds, key=lambda kind: (order.index(self.entries[self.kinds[kind][0]].group),
                                                self.kind_label(kind).casefold()))

    def fill_bases(self):
        """Shows the classes of the chosen group, or of every group while searching, with the bases that pass the
        search and the attribute filter. Closed classes build no rows; open ones reuse the rows they built."""
        if self.search_job:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        words = self.search.get().casefold().split()
        if words != getattr(self, "last_words", None):
            self.collapsed.clear()
            self.last_words = words
        for key, pill in self.group_pills.items():
            pill.set_tone("selected" if key == self.group and not words else "plain")
        for keys, pill in self.attribute_pills.items():
            pill.set_tone(f"attr-{'/'.join(keys)}" + ("-on" if self.attributes == set(keys) else ""))
        plan = []
        for kind in self.kinds_of(None if words else self.group):
            names = [name for name in self.kinds[kind]
                     if (not self.attributes or self.attributes == self.entries[name].attrs)
                     and all(word in self.entries[name].words for word in words)]
            if names:
                plan.append((kind, names))
        auto = bool(words) and sum(len(names) for _, names in plan) <= AUTO_OPEN
        for section in self.sections.values():
            if section.frame.winfo_manager():
                section.frame.pack_forget()
        if self.no_bases.winfo_manager():
            self.no_bases.pack_forget()
        for kind, names in plan:
            section = self.sections.get(kind)
            if section is None:
                section = self.sections[kind] = BaseSection(self, kind, self.kinds[kind])
            section.update(names, kind in self.expanded or (auto and kind not in self.collapsed))
            section.frame.pack(fill="x")
        if not plan:
            self.no_bases.pack(fill="x", pady=(self.px(6), 0))
        self.base_list.canvas.yview_moveto(0)

    def mark_selection(self):
        """Repaints the row of the base that was chosen before and the row of the base chosen now."""
        current = self.item["base"] if self.item else None
        if current == self.marked:
            return
        for name in (self.marked, current):
            entry = self.entries.get(name) if name else None
            section = self.sections.get(entry.kind) if entry else None
            if section and name in section.rows:
                section.paint(name)
        self.marked = current

    # ------------------------------------------------------------------ what the tabs show

    def draw_unread(self, sheet, width, y):
        """The lines of a copied item the workbench could not place, behind a chip under the item."""
        if not self.unread:
            return y
        count = len(self.unread)
        why = self.text("Diese Zeilen passen zu keinem Mod dieser Basis. Mit Strg+Alt+C kopiert erkennt die Werkbank jeden "
                        "Mod einzeln; beim einfachen Strg+C zählt das Spiel gleiche Werte zusammen.",
                        "These lines fit no modifier of this base. Copied with Ctrl+Alt+C, the workbench reads every "
                        "modifier on its own; a plain Ctrl+C sums equal values.")
        return sheet.chips(0, width, y + self.px(6), [{
            "text": self.text(f"{count} {'Zeile' if count == 1 else 'Zeilen'} nicht erkannt",
                              f"{count} line{'' if count == 1 else 's'} not recognised"),
            "tone": "bad", "tip": ("\n".join(self.unread), why)}])

    def draw_change(self, sheet, width, y):
        """What the last craft did."""
        before, after = self.last_change or (None, None)
        if not before or not after or before["base"] != after["base"]:
            return y
        chips = finish.changes(self, before, after)
        return sheet.chips(0, width, y + self.px(6), chips, size=10, height=28) if chips else y

    def level_box(self, sheet):
        """− and + around the item level; the number itself stays editable."""
        box = self.level_boxes.get(sheet)
        if box is None:
            ground = sheet.ground
            frame = tk.Frame(sheet, bg=ground)
            tk.Label(frame, text=self.level_name(), bg=ground, fg=self.palette.muted, font=self.font(11)).pack(side="left")
            level = tk.StringVar()
            Pill(frame, "−", lambda: self.set_level(self.item["level"] - 1), looks=self.looks, ground=ground, padx=3,
                 pady=0).pack(side="left", padx=(self.px(8), self.px(3)))
            spin = ttk.Entry(frame, width=3, textvariable=level, justify="center", style=self.looks.entry(ground),
                             font=self.font(12, "bold"))
            spin.pack(side="left")
            Pill(frame, "+", lambda: self.set_level(self.item["level"] + 1), looks=self.looks, ground=ground, padx=3,
                 pady=0).pack(side="left", padx=(self.px(3), 0))
            spin.bind("<Return>", lambda _event: self.set_level(level.get()))
            spin.bind("<FocusOut>", lambda _event: self.item and level.get() != str(self.item["level"])
                      and self.set_level(level.get()))
            box = self.level_boxes[sheet] = frame, level
        box[1].set(str(self.item["level"]))
        return box[0]

    def weights_text(self, name=None):
        """(attribution, title, explanation) of the chances on a base. GGG publishes no modifier weights and the game
        files hold none; the workbench uses the community's estimates as PoE2DB shows them for 1.0
        (tools/import_poe2db_weights.py). Modifiers without an estimate, mostly new in 1.0, roll with a placeholder and
        count in no chance.

        The estimates are under CC BY-NC-SA 3.0 (Fabi's decision, 18.12.2026: they stay, with this attribution
        wherever they show; DRITTANBIETER.md)."""
        profile = self.db.bases[name or self.item["base"]].get("profile")
        state = self.db.weights.get(profile)
        line = "" if state == "unknown" else self.text(
            "Gewichte: PoE2DB (poe2db.tw), Schätzungen von Krakenbul (Prohibited Library), CC BY-NC-SA 3.0, von uns "
            "aufbereitet.",
            "Weights: PoE2DB (poe2db.tw), estimates by Krakenbul (Prohibited Library), CC BY-NC-SA 3.0, adapted by us.")
        if state not in ("partial", "unknown"):
            return line, "", ""
        if state == "unknown":
            return line, self.text("Noch keine Gewichte", "No weights yet"), self.text(
                "GGG veröffentlicht keine Mod-Gewichte, und in den Spieldateien stehen sie nicht. Die Werkbank nutzt "
                "Schätzungen der Community (PoE2DB), und für diese Basis gibt es noch keine. Craften geht trotzdem: "
                "Jeder Mod rollt hier gleich wahrscheinlich, deshalb zeigt die Werkbank keine Prozent-Chancen.",
                "GGG publishes no modifier weights, and the game files hold none. The workbench uses the community's "
                "estimates (PoE2DB), and there are none for this base yet. Crafting works all the same: every "
                "modifier rolls alike here, so the workbench shows no percent chances.")
        missing = sum(1 for ident in self.db.profiles.get(profile, ())
                      if (family := self.db.family(ident)) and family["source"] == "Base"
                      and any(not tier.get("rollWeight") for tier in family["tiers"]))
        return line, self.text(f"{missing} {'Mod' if missing == 1 else 'Mods'} ohne Gewicht",
                               f"{missing} modifier{'' if missing == 1 else 's'} without a weight"), self.text(
            "Die Chancen beruhen auf Schätzungen der Community (PoE2DB, Prohibited Library), denn GGG veröffentlicht "
            "keine Gewichte. Für diese Mods, meist neu in 1.0, gibt es noch keine Schätzung: Sie rollen hier nur selten, "
            "und eine Chance, die von ihnen abhängt, zeigt die Werkbank nicht.",
            "The chances rest on community estimates (PoE2DB, Prohibited Library), as GGG publishes no weights. These "
            "modifiers, mostly new in 1.0, have no estimate yet: they rarely roll here, and the workbench shows no "
            "chance that depends on them.")

    # Prices ---------------------------------------------------------------------------------------------------

    def load_prices(self):
        """The market's prices as loaded now; what is still on its way is looked at again a moment later."""
        market = getattr(self.app, "market", None)
        if market is None:
            return
        from poe2_device_strip import trade_league

        # The item check's league, as "Basis auf Trade" opens. The website has no prices for a private one: then those
        # of the league it shows itself.
        for options in ({"league": trade_league(self.app)}, {"current": True}):
            prices, waiting = self.market_prices(market, **options)
            if prices or waiting:
                break
        if prices.values != self.prices.values:
            self.prices = prices
            self.paths.clear()
            self.recipes.clear()
            self.guide = None
            if self.tabs:
                self.refresh()
        self.market_tries += 1
        if waiting and self.market_tries < MARKET_TRIES:
            self.later(MARKET_WAIT, self.load_prices)

    def market_prices(self, market, **options):
        """(prices of a league, whether some are still on their way)"""
        online = getattr(self.app, "website_enabled", True) is True
        snapshots, waiting = [], False
        for category in crafting.MARKETS:
            try:
                state = market.get(category, online=online, **options)
            except (OSError, ValueError):
                continue
            waiting = waiting or state.status == "loading"
            snapshots.append(state.snapshot)
        return crafting.Prices(snapshots), waiting

    def price_text(self, exalted):
        return self.prices.label(exalted, self.language) if exalted else ""

    def unpriced(self, names):
        """Whether the market has no price for one of the materials, while it has for others."""
        return bool(self.prices) and self.prices.of(names) is None

    def open_price(self):
        title = self.text("Preis offen", "Price open")
        return {"text": title, "tone": "dim", "tip": (title, self.text(
            "Der Markt hat dafür gerade keinen Preis.", "The market has no price for it right now."))}

    # The way --------------------------------------------------------------------------------------------------

    def wish_list(self):
        return self.wishes.setdefault(self.key(), []) if self.item else []

    def groups(self):
        """The modifiers one can wish for on this base at this item level."""
        key = self.item["base"], self.item["level"]
        if key not in self.groups_of:
            self.groups_of = {key: crafting.wish_groups(self.item, self.db)}
        return self.groups_of[key]

    def path_key(self, budget, item=None):
        return self.way_key(item or self.item, self.wish_list(), self.plan().enabled, budget)

    @staticmethod
    def way_key(item, wishes, enabled, budget):
        item = {key: value for key, value in item.items() if key not in ("trail", "guessed", "vague", "guide")}
        return json.dumps((item, wishes, sorted(enabled), budget), sort_keys=True, default=str)

    def path(self, budget):
        key = self.path_key(budget)
        if key not in self.paths:
            if len(self.paths) > 60:
                self.paths.clear()
            self.paths[key] = crafting.find_path(self.plain(self.item), self.db, self.wish_list(), budget, self.prices,
                                                 self.plan())
        return self.paths[key]

    def ways(self):
        """[(budget, way, chosen)] of the budgets, those with the same steps as one and always under the same name, so
        that no button changes its name on a click. Ways not worked out yet follow a moment later."""
        missing = [budget for budget in crafting.BUDGETS
                   if budget != self.budget and self.path_key(budget) not in self.paths]
        if missing:
            self.when_idle("ways", lambda: self.item and (self.path(missing[0]), self.tab().refresh()))
        else:
            ways = crafting.settled({budget: self.path(budget) for budget in crafting.BUDGETS})
            self.paths.update((self.path_key(budget), way) for budget, way in ways.items())
        found = {}
        for budget in crafting.BUDGETS:
            if budget in missing:
                continue
            way = self.path(budget)
            same = tuple(step.names for step in way.steps)
            name, shown, chosen = found.get(same, (budget, way, False))
            if budget == self.budget:
                shown, chosen = way, True
            found[same] = "balanced" if budget == "balanced" else name, shown, chosen
        return sorted(found.values(), key=lambda entry: crafting.BUDGETS.index(entry[0]))

    def way(self):
        return self.budget, self.path(self.budget)

    def when_idle(self, kind, work):
        """Longer sums one at a time, so that the window keeps answering; of a kind only the last one asked for."""
        def run():
            task = self.waiting.pop(next(iter(self.waiting)))
            if self.waiting:
                self.later(5, run)
            task()

        if not self.waiting:
            self.later(5, run)
        self.waiting[kind] = work

    def recipe_path(self, recipe):
        """The way of a recipe, None until it is worked out."""
        if recipe.key not in self.recipes:
            self.when_idle("recipes", lambda: self.next_recipe(AT_ONCE))
            return None
        return self.recipes[recipe.key]

    def next_recipe(self, seconds=math.inf):
        """Works out the next recipe; a guide that takes longer than that goes on when the window is idle again: the
        three hundred items behind the double fracture held it for half a second (24.12.2026)."""
        recipe = next((each for each in ALL_RECIPES if each.key not in self.recipes), None)
        if recipe is None:
            return
        if isinstance(recipe, Guide):
            if self.guide is None or self.guide[0] is not recipe:
                self.guide = recipe, recipe.planning(self.db, self.prices)
            path, end = None, time.perf_counter() + seconds
            while path is None:
                if time.perf_counter() > end:
                    self.when_idle("recipes", lambda: self.next_recipe(AT_ONCE))
                    return
                path = next(self.guide[1])
            self.guide = None
        else:
            path = crafting.find_path(recipe.item(self.db), self.db, recipe.targets(self.db), "balanced", self.prices)
        self.recipes[recipe.key] = path
        if self.mode == "recipes":
            self.tab().refresh()

    def start_recipe(self, recipe):
        item, wishes = recipe.item(self.db), [dict(wish) for wish in recipe.targets(self.db)]
        self.starts = [*self.starts[-9:], (item, self.wishes.get(item["base"], []), wishes)]
        self.wishes[item["base"]] = wishes
        self.misses.pop(item["base"], None)
        # The way finder does not know a guide's craft: its item goes on the bench to try it there.
        self.budget, self.mode = "balanced", "bench" if isinstance(recipe, Guide) else "steps"
        self.close_bases()
        self.close_picker()
        self.change(item, fresh=True)
        if isinstance(recipe, Guide):
            # The first material lies ready beside the item.
            path, tab = self.recipes.get(recipe.key), self.tab()
            if name := next((step.names[0] for step in path.steps if step.names), "") if path else "":
                tab.pick = tab.family_of(name), name
                tab.refresh()

    def material_chips(self):
        enabled = self.plan().enabled
        return [{"text": self.text(*CATEGORY_LABELS[key]), "tone": "blue" if key in enabled else "dim",
                 "command": lambda key=key: self.flip(key)} for key in engine.CATEGORIES]

    def no_way_tip(self):
        if engine.sealed(self.item):
            return (finish.locked_words(self, self.item),
                    self.text("Normale Währungen gehen nicht mehr. Nimm eine frische Basis oder geh einen Schritt zurück.",
                              "Normal currency no longer works. Take a fresh base or go a step back.",
                              "Normale Currency geht nicht mehr. Nimm eine frische Basis oder geh einen Schritt zurück."))
        title = self.text("Kein Weg gefunden", "No way found")
        for wish in self.way()[1].left if self.wish_list() else ():
            why, what = engine.never(self.item, self.db, wish)
            goal = self.wish_text(wish)[0]
            if why == "level":
                return title, self.text(
                    f"„{goal}“ gibt es erst ab Gegenstandsstufe {what}, dein Item hat {self.item['level']}.",
                    f"“{goal}” needs item level {what}, your item has {self.item['level']}.",
                    f"„{goal}“ gibt es erst ab Itemlevel {what}, dein Item hat {self.item['level']}.")
            if why == "fractured":
                name = self.mod_text(what)[0]
                return title, self.text(f"{name} geht nicht mehr weg und lässt „{goal}“ nicht zu. Nimm eine andere Basis.",
                                        f"{name} can no longer go and rules out “{goal}”. Take another base.")
        return (title,
                self.text("Mit den erlaubten Materialien kommt dieser Mod nicht mehr auf das Item. Unter Materialien lässt "
                          "sich mehr erlauben, sonst hilft eine frische Basis.",
                          "The allowed materials cannot put this modifier on the item any more. Allow more under "
                          "Materials, or take a fresh base."))

    def way_facts(self, path):
        """The chips above a way: how likely it works on an item one already has. No average cost and no difficulty:
        "232 Divine" for four plain modifiers helps nobody (Fabi, 26.12.2026)."""
        chips = []
        if not path.fresh and path.chance is not None and path.chance < 1:
            chips.append({"text": self.text(f"klappt zu {percent(path.chance, self.language)}",
                                            f"works in {percent(path.chance, self.language)}")})
        return chips

    # Steps ----------------------------------------------------------------------------------------------------

    def step_names(self, step):
        """Its materials; revealing a modifier takes none, there the bone that hid it stands for the step."""
        hidden = (row.get("currency") for row in step.before["mods"] if row.get("pendingReveal")) if not step.names else ()
        return step.names or (next(filter(None, hidden), "Preserved Rib"),)

    def step_title(self, step):
        if not step.names:
            return self.text("Mod aufdecken", "Reveal the modifier")
        return " + ".join(self.material_name(name) for name in self.step_names(step))

    def step_goal(self, step):
        """What the step is for, in words: "mindestens 25 % Movement Speed"."""
        texts = dict.fromkeys(self.wish_text(wish)[0].replace("≥", self.text("mindestens", "at least"))
                              for wish in step.wishes)
        return self.text(" oder ", " or ").join(texts)

    def wish_names(self, wishes):
        """Wishes without their values, for a sentence: "maximales Leben oder Feuerwiderstand"."""
        return self.text(" oder ", " or ").join(dict.fromkeys(
            self.wish_text({key: value for key, value in wish.items() if key not in ("value", "rank")})[0] for wish in wishes))

    def obstacle(self, item, wishes):
        """(wish, the modifiers in its way, whether its side is full as well) of the first wish without a place."""
        for wish in wishes:
            if (found := engine.obstacle(item, self.db, wish, self.plan().enabled)) and (found[0] or found[1]):
                return wish, *found
        return None

    def free_place(self, side):
        """"ein freies Präfix"."""
        return (self.text("ein freies Präfix", "a free prefix", "ein freies Prefix") if side == "prefix" else
                self.text("ein freies Suffix", "a free suffix"))

    def lacking(self, item, wishes):
        """What a wish still needs before it can come: "Maximales Leben braucht ein freies Präfix."."""
        if not (found := self.obstacle(item, wishes)):
            return ""
        wish, going, full = found
        name = self.wish_names([wish])
        name = name[:1].upper() + name[1:]
        if full:
            place = self.free_place(self.db.family(wish["id"])["side"])
            return self.text(f"{name} braucht {place}.", f"{name} needs {place}.")
        gone = self.mod_text(going[0])[0]
        return self.text(f"{name} kommt erst, wenn {gone} weg ist.", f"{name} can only come once {gone} is gone.")

    def risked(self, step):
        """The best modifier the step may take, in words; "" where none of worth can go."""
        return self.mod_text(step.at_risk[0])[0] if step.at_risk and len(step.places) > 1 else ""

    def step_chips(self, step):
        if step.status == "prepare" or step.status == "setup" and step.chance is None:
            chips = []
        elif step.sure:
            # Certain is the new modifier, not that every wished one stays.
            chips = [{"text": self.text("100 % sicher", "100 % certain") if step.safe == 1 else
                      self.text("Mod kommt sicher", "Modifier is certain"), "tone": "good"}]
        elif step.chance is not None:
            chips = [{"text": percent(step.chance, self.language, step.about) + self.text(" Chance", " chance")}]
        else:
            title = self.text("Chance offen", "Chance open")
            chips = [{"text": title, "tone": "dim", "tip": (title, self.text(
                "Für diesen Mod gibt es noch kein Gewicht der Community. Eine Zahl wäre geraten.",
                "The community has no weight for this modifier yet. A number would be a guess."))}]
        if price := self.price_text(step.price):
            chips.append({"text": price})
        elif self.unpriced(step.names):
            chips.append(self.open_price())
        if step.at_risk and len(step.places) > 1:
            title = self.text("Kann gute Mods treffen", "May hit good modifiers")
            chips.append({"text": title, "tone": "bad", "tip": (title, "\n".join(self.mod_text(row)[0] for row in step.at_risk))})
        elif step.risk and step.status != "setup":
            chips.append({"text": self.text("Kann Mods entfernen", "May remove modifiers"), "tone": "bad"})
        return chips

    def anew_chip(self):
        """That a new white base would cost less than this item, None where it is worth going on with."""
        budget, path = self.way()
        if not self.prices or not crafting.better_anew(path, self.plain(self.item), self.db, self.wish_list(), budget,
                                                       self.prices, self.plan()):
            return None
        title = self.text("Neue Basis wäre günstiger", "A new base would be cheaper")
        return {"text": title, "tone": "dim", "tip": (title, self.text(
            "Mit einer frischen weißen Basis kommst du für weniger ans Ziel als mit diesem Item.",
            "A fresh white base gets you there for less than this item."))}

    def try_chip(self, step):
        """How often the step goes: on new white bases, or on the free places of the item. The simulator counts its own."""
        if step.sure or step.status in ("prepare", "setup"):
            return None
        if not step.tries:
            misses = self.misses.get(self.key(), 0)
            if misses and self.place() != "sim":
                return {"text": self.text(f"Basis Nummer {misses + 1}", f"Base number {misses + 1}")}
            return None
        if step.tries > 1:
            return {"text": self.text(f"{step.tries} Versuche frei", f"{step.tries} tries left")}
        return None

    def rarity_after(self, step):
        return {"magic": self.text("magisch", "magic", "magic"), "rare": self.text("selten", "rare", "rare")}.get(
            step.after["rarity"], "")

    def step_words(self, step):
        """(what it is for, what happens otherwise, why it comes now) of a step."""
        goal, kind, name = self.step_goal(step), step.action.step, self.material_name(self.step_names(step)[-1])
        if not step.names:
            return (self.text(f"Ziel: {goal}", f"Goal: {goal}") if step.wishes else
                    self.text("Dein Item hat einen verborgenen Mod.", "Your item has a hidden modifier."),
                    self.text("Du wählst einen von drei Mods. Einer muss bleiben.",
                              "You choose one of three modifiers. One of them has to stay."),
                    self.text("Aufdecken kostet nichts, und danach steht fest, was noch fehlt.",
                              "Revealing costs nothing, and then it is clear what is still missing."))
        if step.status == "prepare" and kind == "exalt":
            return (self.text("Füllt einen freien Platz.", "Fills a free place."),
                    self.text("Welcher Mod kommt, ist egal.", "Which modifier comes does not matter."),
                    self.text("Das nächste Material nimmt dafür einen zufälligen Mod. Ohne diesen hier träfe es sicher "
                              "einen, den du behalten willst.",
                              "The next material takes a random modifier in return. Without this one it would surely hit "
                              "one you want to keep."))
        if step.status == "prepare":
            rarity = self.rarity_after(step)
            return (self.text(f"Macht dein Item {rarity}.", f"Makes your item {rarity}."),
                    self.text("Dabei kommt ein zufälliger Mod dazu.", "It adds one random modifier."),
                    self.text("Das nächste Material braucht diese Seltenheit. Darum erst dieser Schritt.",
                              "The next material needs this rarity, so this step comes first."))
        if step.status == "setup":
            return self.setup_words(step)
        risked = self.risked(step)
        if step.sure:
            # An alloy goes on a rare item and takes a random modifier; an essence makes a magic one rare.
            if step.risk and kind in ("guaranteed", "essence"):
                kind = "essence"
            elif kind == "guaranteed" and step.before["rarity"] == "rare":
                kind = ""
            detail = {
                "guaranteed": self.text("Dein Item wird selten, alle Mods bleiben.",
                                        "Your item becomes rare and keeps its modifiers.",
                                        "Dein Item wird rare, alle Mods bleiben."),
                "essence": self.text("Dafür verschwindet ein anderer Mod.", "Another modifier goes in return.")
                if step.safe == 1 else self.text("Dafür verschwindet ein zufälliger Mod, vielleicht auch einer, den du "
                                                 "behalten willst.",
                                                 "A random modifier goes in return, perhaps one you want to keep."),
                "reveal": self.text("Wähle beim Aufdecken genau diesen Mod.", "Choose this very modifier when you reveal."),
            }.get(kind, "")
            why = {
                "guaranteed": self.text(f"{name} bringt genau diesen Mod, ganz ohne Glück, und macht das Item gleich "
                                        "selten. Danach sind wieder Plätze frei.",
                                        f"{name} brings this very modifier without any luck and makes the item rare. "
                                        "After that there is room again.",
                                        f"{name} bringt genau diesen Mod, ganz ohne Glück, und macht das Item gleich "
                                        "rare. Danach sind wieder Plätze frei."),
            }.get(kind, self.text("Dieser Mod kommt so ohne Glück auf dein Item.",
                                  "This way the modifier comes without any luck."))
            goal = goal[:1].upper() + goal[1:]
            return self.text(f"{goal} kommt sicher drauf.", f"{goal} is certain."), detail, why
        detail = {
            # What follows a miss stands on the red answer, or in what the simulator says of its roll.
            "transmute": "", "augment": "",
            "regal": self.text("Dein Item wird selten, alle Mods bleiben.",
                               "Your item becomes rare and keeps its modifiers.",
                               "Dein Item wird rare, alle Mods bleiben."),
            "exalt": self.text("Alles andere bleibt. Ein Fehlversuch kostet einen freien Platz.",
                               "Everything else stays. A miss takes one free place."),
            "chaos": self.text(f"Dafür geht {self.mod_text(step.before['mods'][step.places[0]])[0]}.",
                               f"In return {self.mod_text(step.before['mods'][step.places[0]])[0]} goes.")
            if len(step.places) == 1 else self.text(f"Ein zufälliger Mod geht dafür, auch {risked} ist möglich.",
                                                    f"A random modifier goes for it, even {risked} is possible.")
            if risked else self.text("Ein zufälliger Mod geht dafür. Es kann auch ein guter sein.",
                               "A random modifier goes for it, perhaps a good one."),
            "bone": self.text("Der verborgene Mod wird gleich mit aufgedeckt, der beste von dreien bleibt.",
                              "The hidden modifier is revealed right away, and the best of three stays.")
            if self.place() == "sim" else self.text("Danach am Brunnen der Seelen aufdecken und einen von drei Mods wählen.",
                              "Reveal it at the Well of Souls and choose one of three modifiers.",
                              "Danach am Well of Souls aufdecken und einen von drei Mods wählen."),
            "divine": self.text("Würfelt alle Werte neu. Sie können auch sinken.",
                                "Rerolls every value. They may also go down."),
        }.get(kind, self.material_effect(self.step_names(step)[-1]))
        if kind == "bone":
            if engine.ECHO in step.names:
                detail += self.text(" Passt keiner, würfelst du die drei einmal neu.",
                                    " If none fits, you reroll the three once.")
            if step.risk:
                detail = self.text(f"Dafür geht ein zufälliger Mod, auch {risked} ist möglich. ",
                                   f"A random modifier goes for it, even {risked} is possible. ") + detail if risked else \
                    self.text("Dafür geht ein zufälliger Mod. ", "A random modifier goes for it. ") + detail
        if step.room and kind == "chaos":
            place = self.free_place(self.db.family(step.room[0]["id"])["side"])
            return self.text(f"Ziel: {goal}", f"Goal: {goal}"), detail, self.text(
                f"Trifft es nicht, ist danach oft {place} da. Das kostet weniger als eine Sphäre der Annullierung.",
                f"Even a miss often leaves {place}. That costs less than an Orb of Annulment.",
                f"Trifft es nicht, ist danach oft {place} da. Das kostet weniger als ein Orb of Annulment.")
        why = {
            "bone": self.text("Dein Item hat keinen entweihten Mod. Hier hast du drei Mods zur Wahl statt einem, das erhöht "
                              "deine Chance.",
                              "Your item has no desecrated modifier. Here you choose from three modifiers instead of "
                              "getting one, which raises your chance.",
                              "Dein Item hat keinen desecrated Mod. Hier hast du drei Mods zur Wahl statt einem, das erhöht "
                              "deine Chance."),
            "transmute": self.text("Der schwerste Mod kommt zuerst, solange ein Versuch fast nichts kostet: Geht er "
                                   "daneben, ist nur eine weiße Basis weg.",
                                   "The hardest modifier comes first, while a try costs next to nothing: a miss only "
                                   "loses a white base."),
            "augment": self.text("Ein magisches Item hat Platz für einen Präfix und einen Suffix. Die zweite Seite füllst "
                                 "du jetzt, solange es billig ist.",
                                 "A magic item holds one prefix and one suffix. You fill the second side now, while it is "
                                 "cheap.",
                                 "Ein magic Item hat Platz für einen Prefix und einen Suffix. Die zweite Seite füllst du "
                                 "jetzt, solange es billig ist."),
            "regal": self.text("Damit wird das Item selten und bekommt mehr Platz. Der neue Mod kann schon der richtige "
                               "sein.", "It makes the item rare with more room. The new modifier may already be the right "
                               "one.", "Damit wird das Item rare und bekommt mehr Platz. Der neue Mod kann schon der "
                               "richtige sein."),
            "exalt": self.text("Das Item hat noch freie Plätze. Hier füllst du sie, ohne etwas zu verlieren.",
                               "The item still has free places. Here you fill them without losing anything."),
        }.get(kind, self.text("Von allen Materialien, die jetzt passen, ist das für dein Budget der beste Weg.",
                              "Of all materials that fit now this is the best way for your budget."))
        return self.text(f"Ziel: {goal}", f"Goal: {goal}"), detail, why

    def setup_words(self, step):
        """step_words of a craft that makes room: for which side, what may go instead and what would be safer."""
        found, rows = self.obstacle(step.before, step.room), [step.before["mods"][index] for index in step.places]
        if not found:
            return (self.text("Macht Platz für deinen Wunsch.", "Makes room for your wish."),
                    self.text("Welcher Mod geht, ist Zufall.", "Which modifier goes is chance."),
                    self.text("Ein Mod muss gehen, bevor der richtige kommen kann.",
                              "One modifier has to go before the right one can come."))
        wish, going, full = found
        name, side = self.wish_names([wish]), self.db.family(wish["id"])["side"]
        blocked = self.mod_text(going[0])[0] if going else ""
        if full:
            place = self.free_place(side)
            goal = self.text(f"Schafft {place} für {name}.", f"Makes {place} for {name}.")
            why = self.text(f"Alle {self.side_name(side)} sind belegt. Erst wenn eins geht, hat {name} Platz.",
                            f"All {self.side_name(side).lower()} are taken. Once one goes there is room for {name}.")
        else:
            goal = self.text(f"Macht den Weg frei für {name}.", f"Clears the way for {name}.")
            why = (self.text("Ein Item trägt nur einen entweihten Mod. ", "An item holds only one desecrated modifier. ",
                             "Ein Item trägt nur einen desecrated Mod. ") if going[0]["kind"] == "desecrated" else
                   self.text("Ein Item trägt nur einen angefertigten Mod. ", "An item holds only one crafted modifier. ",
                             "Ein Item trägt nur einen crafted Mod. ") if going[0]["kind"] == "crafted" else "")
            why += self.text(f"Erst wenn {blocked} weg ist, kann {name} kommen.", f"Only once {blocked} is gone can {name} come.")
        if step.safer:
            names = " + ".join(self.material_name(each) for each in step.safer)
            why += self.text(f" Sicherer, aber teurer: {names}.", f" Safer, but dearer: {names}.")
        if len(rows) == 1:
            detail = self.text(f"Weg kommt {self.mod_text(rows[0])[0]}.", f"{self.mod_text(rows[0])[0]} goes.")
        elif risked := self.risked(step):
            detail = self.text(f"Welcher Mod geht, ist Zufall. Es kann auch {risked} treffen.",
                               f"Which modifier goes is chance. It may also hit {risked}.")
        else:
            detail = self.text("Welcher Mod geht, ist Zufall.", "Which modifier goes is chance.")
        return goal, detail, why

    def recipe_chips(self, step):
        """What a step of a recipe says beside its materials: the chance of one try and its price."""
        chance = step.chance
        if not hasattr(step, "action"):  # a guide's (poe2_crafting_guides)
            chips = [{"text": percent(chance, self.language) + self.text(" Chance", " chance")}] if chance and chance < 1 else []
        else:
            chips = [chip for chip in self.step_chips(step)[:1]
                     if step.status != "prepare" and (step.status != "setup" or step.chance is not None)]
        if step.names and (price := self.price_text(step.price)):
            chips.append({"text": price, "tip": (self.text("Preis pro Versuch", "Price of one try"), self.price_age())})
        elif step.names and self.unpriced(step.names):
            chips.append(self.open_price())
        return chips

    def price_age(self):
        when = time.strftime("%d.%m. %H:%M", time.localtime(self.prices.timestamp)) if self.prices.timestamp else "–"
        return self.text(f"Preise vom {when}.", f"Prices of {when}.")

    def step_line(self, step):
        """A step as a line of a recipe; its chance stands beside it (recipe_chips)."""
        if not hasattr(step, "action"):
            return self.text(*step.text)
        goal, name = self.step_goal(step), self.step_title(step)
        if step.status == "prepare" and step.action.step == "exalt":
            return self.text(f"{name} füllt einen freien Platz.", f"{name} fills a free place.")
        if step.status == "prepare":
            rarity = self.rarity_after(step)
            return self.text(f"{name} macht das Item {rarity}.", f"{name} makes the item {rarity}.")
        if step.status == "setup":
            if (found := self.obstacle(step.before, step.room)) and found[2]:
                place = self.free_place(self.db.family(found[0]["id"])["side"])
                return self.text(f"{name} schafft {place}.", f"{name} makes {place}.")
            return self.text(f"{name} macht Platz.", f"{name} makes room.")
        if step.sure:
            return self.text(f"{name}: {goal} kommt sicher.", f"{name}: {goal} for certain.")
        if not step.tries:
            return self.text(f"{name} auf weiße Basen, bis {goal} kommt.", f"{name} on white bases until {goal} comes.")
        if step.tries > 1:
            return self.text(f"{name}: {goal}, {step.tries} Versuche.", f"{name}: {goal}, {step.tries} tries.")
        return f"{name}: {goal}."

    # The guide: here or in the game (Fabi, 26.12.2026: "was soll geklappt haben? Wo kann ich jetzt drücken?") -------

    def guide_state(self):
        """What the guide keeps on the item, so Back and a new item take it along: `place` "sim" or "game"; in the
        simulator from the first roll on also the item it `start`ed with, its `rolls`, `bases` and `used` materials and
        what it `said`."""
        return (self.item or {}).get("guide") or {}

    def place(self):
        return self.guide_state().get("place", "")

    @staticmethod
    def plain(item):
        return {key: value for key, value in item.items() if key != "guide"}

    def set_place(self, place):
        """"Hier ausprobieren" or "Im Spiel mitcraften". Back in the game lies the item the simulator started with."""
        guide = self.guide_state()
        if self.item and place != guide.get("place"):
            self.begin(guide.get("start") or self.item, place)

    def begin(self, item, place):
        self.change({**self.plain(item), "guide": {"place": place}}, fresh=True)

    def roll_again(self):
        """The simulator from its start once more."""
        self.begin(self.guide_state()["start"], "sim")

    def game_rules(self):
        """The simulator's rules for a step made in the game (play.Game.judge)."""
        return play.Game(self.item, self.db, self.wish_list(), self.prices, None, enabled=self.plan().enabled)

    def said_of(self, rolled, kind):
        """What a craft brought, for roll_words."""
        return {"kind": kind, "rolls": 1, "gained": rolled.gained, "gone": rolled.gone, "hit": rolled.hit,
                "fresh": rolled.fresh, "wishes": list(self.wish_list()), "missing": rolled.missing,
                "room": list(rolled.step.room)}

    def rolling_key(self):
        return id(self.item), self.path_key(self.budget) if self.item else ""

    def roll(self, until=False):
        """Uses the material of the next step here, once or until it hit. The dice fall beside the window, which goes on
        answering; a result counts only for the item, the wishes and the budget it was rolled for."""
        if self.rolling or not self.item or not self.way()[1].steps:
            return
        wishes, plan, budget, prices, known = (list(self.wish_list()), engine.Plan(), self.budget, self.prices,
                                               dict(self.paths))
        plan.enabled = list(self.plan().enabled)

        def way(item):
            key = self.way_key(item, wishes, plan.enabled, budget)
            if key not in known:
                known[key] = crafting.find_path(item, self.db, wishes, budget, prices, plan)
            return known[key]

        item = {key: value for key, value in self.item.items() if key not in ("guide", "trail", "guessed")}
        game = play.Game(item, self.db, wishes, prices, way, random.Random(self.rng.random()), plan.enabled)
        run = self.rolling = play.Run(game, item, self.item.get("trail", ()), until)
        run.key, run.way, run.prices, run.shown = self.rolling_key(), way, prices, time.monotonic()
        run.start()
        run.wait(ROLL_WAIT)
        self.look_at_rolls(run)

    def look_at_rolls(self, run):
        if run is not self.rolling:
            return
        if not run.done:
            if time.monotonic() - run.shown > ROLL_SHOW / 1000 and self.mode == "steps":
                run.shown = time.monotonic()
                self.tab().middle.draw()
            self.later(ROLL_LOOK, lambda: self.look_at_rolls(run))
            return
        self.rolling = None
        if run.key == self.rolling_key():
            self.take_rolls(run)

    def take_rolls(self, run):
        played, guide = run.played, self.guide_state()
        if played is None:
            self.refresh()
            self.notify(self.text("Das ließ sich gerade nicht würfeln. Versuch es noch einmal.",
                                  "That could not be rolled right now. Try again."))
            return
        last, used = played.last, dict(guide.get("used") or {})
        for name, count in played.used.items():
            used[name] = used.get(name, 0) + count
        kind = ("open" if run.until and not played.reached and played.rolls > 1 else
                "prepare" if last.step.status == "prepare" else
                ("full" if last.lost else "setup" if last.hit else "side") if last.step.status == "setup" else
                "opened" if last.opened else
                "hit" if last.hit and not last.lost else "also" if last.also else "lost" if last.lost else "missed")
        said = {**self.said_of(last, kind), "rolls": played.rolls}
        if run.prices is self.prices:  # the market's may have come meanwhile: then the way is worked out with them
            self.paths[self.path_key(self.budget, played.item)] = run.way(played.item)
        self.change({**played.item, "trail": played.trail, "guide": {
            "start": self.plain(self.item), **guide, "rolls": guide.get("rolls", 0) + played.rolls,
            "bases": guide.get("bases", 0) + played.bases, "used": used, "said": said}}, rolled=True)

    def roll_words(self):
        """(tone, what the last roll brought, what follows) of the simulator."""
        said = self.guide_state().get("said")
        if self.rolling:
            return ("plain", self.text("Das Runbook würfelt, bis es klappt.", "The Runbook rolls until it hits.")
                    if self.rolling.until else self.text("Das Runbook würfelt.", "The Runbook rolls."), "")
        if not said or said["wishes"] != self.wish_list():  # hit or missed was meant for the wishes of then
            return "plain", self.text("Drück auf den Knopf, das Runbook würfelt für dich.",
                                      "Press the button and the Runbook rolls for you."), ""
        names = {key: " + ".join(self.mod_text(row)[0] for row in said[key]) for key in ("gained", "gone", "missing")}
        came, went, rolls = names["gained"] or self.text("nichts Neues", "nothing new"), names["gone"], count_text(said["rolls"], self.language)
        good = self.text(f"Ein guter Mod ging: {names['missing']}.", f"A good modifier went: {names['missing']}.")
        then = (self.text("Eine neue weiße Basis liegt bereit.", "A new white base is ready.") if said["fresh"] else
                self.text("Der Weg ist angepasst.", "The way has adapted."))
        kind = said["kind"]
        if kind == "open":
            return "bad", self.text(f"Nach {rolls} Würfen noch nicht getroffen.", f"Not hit after {rolls} rolls."), self.text(
                "Würfel einfach weiter.", "Just keep rolling.")
        if kind == "prepare":
            return "plain", self.text(f"Dabei kam: {came}", f"It added: {came}"), ""
        if kind == "setup":
            return "good", self.text(f"Platz ist frei, weg ist: {went}", f"There is room now, gone: {went}"), ""
        if kind == "side":
            # Fabi, 27.12.2026: no green while the side the wish needs is still full.
            side = said["gone"][0]["side"]
            return "plain", (self.text(f"Weg ist {went}, ein Präfix.", f"{went} went, a prefix.", f"Weg ist {went}, ein Prefix.")
                             if side == "prefix" else self.text(f"Weg ist {went}, ein Suffix.", f"{went} went, a suffix.")
                             ), self.lacking(self.item, said.get("room") or ())
        if kind == "full":
            return "bad", good, then
        if kind == "hit":
            return "good", (self.text(f"Getroffen: {came}", f"Hit: {came}") if said["rolls"] == 1 else
                            self.text(f"Nach {rolls} Würfen getroffen: {came}", f"Hit after {rolls} rolls: {came}")), ""
        if kind == "also":
            return "good", self.text(f"Auch gut, {came} steht ebenfalls auf deinem Wunsch.",
                                     f"Good as well: {came} is on your wish list, too."), ""
        if kind == "lost" and said["hit"]:
            return "bad", self.text(f"{came} ist drauf, dafür ging: {went}.", f"{came} is on, but this went: {went}."), then
        missed = self.text(f"Daneben, es kam: {came}.", f"Missed, it was: {came}.")
        if kind == "opened":
            return "plain", missed, self.text("Dafür ist jetzt Platz für deinen Wunsch.", "But now there is room for your wish.")
        if kind == "lost":
            missed = f"{missed} {good}" if said["gained"] else good
        return "bad", missed, then

    def roll_chips(self):
        """How often the simulator rolled, on how many bases, and what it would have cost."""
        guide = self.guide_state()
        rolls, bases, used = guide.get("rolls", 0), guide.get("bases", 0), guide.get("used") or {}
        if not rolls:
            return []
        chips = [{"text": self.text(f"{count_text(rolls, self.language)} {'Wurf' if rolls == 1 else 'Würfe'}",
                                    f"{count_text(rolls, self.language)} roll{'' if rolls == 1 else 's'}")}]
        if bases:
            chips.append({"text": self.text(f"{count_text(bases + 1, self.language)} Basen", f"{count_text(bases + 1, self.language)} bases")})
        prices = [self.prices.of((name,)) for name in used]
        if self.prices and None in prices:
            chips.append(self.open_price())
        elif self.prices and (price := self.price_text(sum(map(lambda each, count: each * count, prices, used.values())))):
            chips.append({"text": self.text("bisher ≈ ", "so far ≈ ") + price})
        return chips

    def question(self, step):
        """(what the guide asks after a step in the game, the good answer, the bad one, what follows the bad one)."""
        adapts = self.text("Der Weg passt sich an", "The way adapts")
        if step.sure:
            return (self.text("Sind deine anderen Mods noch da?", "Are your other modifiers still there?"),
                    self.text("Ja, alle noch da", "Yes, all there"), self.text("Nein, einer fehlt", "No, one is gone"), adapts)
        goal = self.step_goal(step)
        if not step.tries:
            adapts = self.text("Nimm die nächste weiße Basis", "Take the next white base")
        elif step.safe < 1:
            adapts = self.text("Oder ein guter Mod ist weg. Der Weg passt sich an",
                               "Or a good modifier is gone. The way adapts")
        return (self.text("Was ist im Spiel draufgekommen?", "What did you get in game?"), goal[:1].upper() + goal[1:],
                self.text("Etwas anderes", "Something else"), adapts)

    @staticmethod
    def certain(step):
        """Whether nothing can go wrong with a step, so there is nothing to ask."""
        if step.status == "setup":
            return len(step.places) == 1 and step.safe == 1
        return step.sure and step.safe == 1 or step.status == "prepare"

    def next_words(self, path):
        """What follows the good answer: "Weiter zu Schritt 3"."""
        number = len(self.item.get("trail") or ()) + 2
        if len(path.steps) == 1 and not path.left:
            return self.text("Dein Item ist fertig", "Your item is done")
        return self.text(f"Weiter zu Schritt {number}", f"On to step {number}")

    def advance(self, item, step=None, guessed=True, said=None):
        """On with the item of a step in the game; the step stands on the rail once it is done."""
        guide = {"guide": {"place": self.place(), **({"said": said} if said else {})}} if self.place() else {}
        trail = [*self.item.get("trail", ()), *([self.step_names(step)] if step else ())]
        self.change({**item, "trail": trail, "guessed": guessed, **guide})

    def step_done(self):
        """The step hit: its modifier is on the item. The rolled value only stands in until the item is read."""
        self.notice.hide()
        steps = self.way()[1].steps
        if steps:
            self.advance(steps[0].after, steps[0])

    def step_gone(self, index):
        """The answer to "Welcher Mod ist weg?": the modifier at this place of the item."""
        self.notice.hide()  # what the try before said no longer holds
        steps = self.way()[1].steps
        if not steps:
            return
        step, guessed = steps[0], bool(self.item.get("guessed"))
        rolled = self.game_rules().judge(step, engine.remove({**self.plain(self.item), "omens": []}, self.db, index))
        if rolled.hit:
            self.advance(rolled.came, step, guessed)
        elif rolled.wrong:
            self.advance(rolled.came, None, guessed, self.said_of(rolled, "side"))
            if self.tab().low():  # no room for it above the step
                self.notify(" ".join(self.roll_words()[1:]))
        elif not self.start_again(rolled.came):
            self.advance(rolled.came, None, guessed)
            self.notify(self.text("Der Weg ist angepasst.", "The way has adapted."))

    def start_again(self, item):
        """Whether a new white base costs less than going on with an item that missed; then the guide starts over."""
        on, fresh = (crafting.find_path(each, self.db, self.wish_list(), self.budget, self.prices, self.plan())
                     for each in (item, engine.new_item(self.item["base"], self.item["level"], self.db)))
        if fresh.left or crafting.worth_saving(on, fresh, self.prices, crafting.treasure(item, self.db)):
            return False
        self.restart()
        self.notify(self.text("Lieber eine neue weiße Basis: Das kostet weniger als dieses Item zu retten.",
                              "Better a new white base: that costs less than saving this item."))
        return True

    def step_missed(self):
        """The step missed: a white base is simply the next one; otherwise some other modifier took the place."""
        steps = self.way()[1].steps
        if not steps:
            return
        step, wishes = steps[0], self.wish_list()
        if not step.tries:
            self.misses[self.key()] = self.misses.get(self.key(), 0) + 1
            self.refresh()
            return
        before = sum(row is not None for row in crafting.reached(self.item, self.db, wishes))
        for _ in range(80):
            try:
                draft = step.action.apply(self.rng)
                reveals = [action for action in engine.choices(draft, self.db, "en") if action.step == "reveal"]
                if reveals:
                    draft = self.rng.choice(reveals).apply(self.rng)
            except engine.CraftError:
                continue
            if sum(row is not None for row in crafting.reached(draft, self.db, wishes)) <= before:
                draft = {**draft, "omens": []}
                if not self.start_again(draft):
                    self.advance(draft)
                    self.notify(self.text("Ein Beispiel-Mod steht jetzt drauf. Mit „Item importieren“ stimmt es genau.",
                                          "An example modifier is on it now. Import the item to have it exact."))
                return
        self.paste_item()

    # The bench ------------------------------------------------------------------------------------------------

    def actions(self):
        if self.choice_of is None or self.choice_of[0] is not self.item:
            self.choice_of = self.item, engine.choices(self.item, self.db, self.language)
            self.outcome_of = {}
        return self.choice_of[1]

    def outcomes(self, action):
        if action.name not in self.outcome_of:
            self.outcome_of[action.name] = crafting.outcomes(self.item, self.db, action)
        return self.outcome_of[action.name]

    def drop_omen(self, name):
        self.change({**self.item, "omens": [omen for omen in self.item["omens"] if omen != name]})

    def pick_augment(self, index=None):
        """What goes in a socket of the item; without an index in the next free one, a new one where none is."""
        from poe2_crafting_sockets import AugmentPicker, place_for

        self.close_picker()
        if place := place_for(self, index):
            self.picker = self.key(), AugmentPicker(self, *place)

    def put_augment(self, index, name):
        """The augment into its socket; one the item does not have yet comes with the orb that adds it, a step of its
        own for Back."""
        from poe2_crafting_sockets import socket_action

        if index >= engine.socket_count(self.item, self.db) and (action := socket_action(self)):
            self.run(action)
        try:
            self.change(engine.set_augment(self.item, self.db, index, name))
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))

    def risk_chip(self, action):
        if action is None:
            return None
        if chip := finish.risk(self, action):
            return chip
        if action.step == "divine":
            return {"text": self.text("Werte können sinken", "Values may go down"), "tone": "bad"}
        if action.step in ("annul", "chaos") or action.removals or action.removes_existing \
                or action.step == "alchemy" and self.item["mods"]:
            return {"text": self.text("Kann Mods entfernen", "May remove modifiers"), "tone": "bad"}
        if action.targets:
            return {"text": self.text("Du wählst, welcher Mod geht", "You choose which modifier goes"), "tone": "plain"}
        return {"text": self.text("Nichts geht verloren", "Nothing is lost"), "tone": "good"}

    def remove_affix(self, index):
        try:
            self.change(engine.manual_remove(self.item, self.db, index))
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))

    def set_tier(self, index, tier):
        try:
            self.change(engine.set_mod(self.item, self.db, self.item["mods"][index]["group"], tier["id"], tier["t"],
                                       index=index))
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))

    def pick_tier(self, index):
        """Another tier for a modifier that is on the item."""
        self.close_picker()
        self.picker = self.key(), TierPicker(self, index)

    def best_tiers(self):
        """The item with every modifier at the best tier its level allows; None when there is nothing to raise."""
        if self.raised is None or self.raised[0] is not self.item:
            item = self.item
            for row in engine.rows(self.item, self.db):
                now = self.tier_of(row) if row["editable"] and row["side"] else None
                tiers = [tier for tier in self.db.family(row["group"])["tiers"] if tier["ilvl"] <= item["level"]] if now else ()
                best = min(tiers, key=lambda tier: tier["t"], default=None)
                if best is None or best["t"] >= now["t"]:
                    continue
                try:
                    item = engine.set_mod(item, self.db, row["group"], best["id"], best["t"], index=row["index"])
                except engine.CraftError:
                    continue
            self.raised = self.item, None if item is self.item else item
        return self.raised[1]

    def raise_tiers(self):
        item = self.best_tiers()
        if item is None:
            return
        self.change(item)
        low = sum(1 for row in item["mods"] if row["side"] and (tier := self.tier_of(row))
                  and tier["t"] > min(each["t"] for each in self.db.family(row["group"])["tiers"]))
        if low:
            self.notify(self.text(f"{'Ein Mod braucht' if low == 1 else f'{low} Mods brauchen'} für T1 eine höhere "
                                  "Gegenstandsstufe.",
                                  f"{'One modifier needs' if low == 1 else f'{low} modifiers need'} a higher item level "
                                  "for T1.",
                                  f"{'Ein Mod braucht' if low == 1 else f'{low} Mods brauchen'} für T1 ein höheres "
                                  "Itemlevel."))

    def pick_affix(self, side):
        """A modifier by hand on the bench: every modifier of the side with its tiers."""
        # A normal item offers both sides too: adding the modifier raises the rarity it needs.
        families = engine.manual_families(self.item, self.db, side)
        if not families:
            self.notify(self.error_text("capacity"))
            return
        groups = [crafting.WishGroup(entry["id"], (entry["id"],), side,
                                     " / ".join(crafting.generic(line) for line in entry["tiers"][0]["lines"]), (),
                                     tuple(((tier["id"], tier["t"]), tuple(tier["lines"])) for tier in entry["tiers"]), 0)
                  for entry in families]

        def add(group, tier):
            try:
                self.change(engine.manual_add(self.item, self.db, group.id, *tier))
            except engine.CraftError as error:
                self.notify(self.error_text(str(error)))

        self.open_picker(groups, add, side=side, exact=True)

    def open_picker(self, *args, **options):
        """One picker at a time, for the base it was opened on."""
        self.close_picker()
        self.picker = self.key(), WishPicker(self, *args, **options)

    def close_picker(self):
        if self.picker and self.picker[1].top.winfo_exists():
            self.picker[1].top.destroy()
        self.picker = None

    # Wishes ---------------------------------------------------------------------------------------------------

    def add_wish(self, group, value=None):
        """A wish from the expert mode's list."""
        if self.take_wish(group, value):
            self.notify(self.text("Steht jetzt im Wunsch-Item.", "Now in your dream item."))

    def wish_refusal(self, wish, others, before=None):
        """Why the item cannot hold a wish beside the others, "" when it can: its base's own limit of the side (a jewel
        holds two, a flask one, a Dusk Ring four prefixes) and modifiers that exclude each other (feedback 25.12.2026).
        `before` is the wish it replaces: another value of the same modifier always goes."""
        if before and (before["id"], before.get("ids")) == (wish["id"], wish.get("ids")):
            return ""

        def side_of(entry):
            return (self.db.family(entry["id"]) or {}).get("side")

        side = side_of(wish)
        if side in engine.SIDES and not (before and side_of(before) == side):
            limits = engine.limits(self.item, self.db, "rare") or engine.limits(self.item, self.db, "magic") or [3, 3]
            most = limits[engine.SIDES.index(side)]
            if sum(side_of(other) == side for other in others) >= most:
                name, places = self.base_name(self.item["base"]), self.side_name(side, one=most == 1)
                return self.text(f"{name}: höchstens {most} {places}.", f"{name}: no more than {most} {places.lower()}.",
                                 f"{name}: höchstens {most} {places}.")
        if other := crafting.wish_clash(wish, others, self.db):
            text = self.wish_text(other)[0]
            return self.text(f"Geht nicht zusammen mit „{text}“.", f"Does not go together with “{text}”.")
        return ""

    def take_wish(self, group, value=None, index=None):
        """A new wish, or another one for the wish at an index; whether it went on the list."""
        wishes = self.wish_list()
        wish = crafting.make_wish(group, value=value) if group.values else crafting.make_wish(group, rank=value)
        others = [other for place, other in enumerate(wishes) if place != index]
        if group.label != crafting.ANY_RESISTANCE and any(other["id"] == wish["id"] and other.get("ids") == wish.get("ids")
                                                          for other in others):
            self.notify(self.text("Dieser Mod steht schon auf deiner Liste.", "This modifier is already on your list."))
            return False
        if reason := self.wish_refusal(wish, others, wishes[index] if index is not None else None):
            self.notify(reason)
            return False
        if index is None:
            wishes.append(wish)
        else:
            wishes[index] = wish
        self.refresh()
        return True

    def drop_wish(self, index):
        wishes = self.wish_list()
        if 0 <= index < len(wishes):
            self.close_picker()  # it may stand on this wish or one that moves up
            del wishes[index]
            self.refresh()

    def pick_wish(self, index=None, side=""):
        """Chooses a new wish, or another one for the wish at an index."""
        wishes = self.wish_list()

        self.open_picker(self.groups(), lambda group, value: self.take_wish(group, value, index), side=side, wish=wishes[index] if index is not None else None)

    def open_trade(self, base, level):
        """The trade site with white bases of this kind from an item level up."""
        from poe2_device_strip import trade_league
        from poe2_item_actions import TRADE_SITE, market_trade_type
        from poe2_trade_site import trade_site_url

        query = {"query": {"status": {"option": "securable"}, "type": market_trade_type(base),
                           "stats": [{"type": "and", "filters": []}],
                           "filters": {"type_filters": {"filters": {"rarity": {"option": "normal"}, "ilvl": {"min": level}}}}},
                 "sort": {"price": "asc"}}
        url = (f"{TRADE_SITE}/{quote(trade_league(self.app), safe='')}?"
               f"{urlencode({'q': json.dumps(query, separators=(',', ':'))})}")
        webbrowser.open(trade_site_url(url, self.app))
