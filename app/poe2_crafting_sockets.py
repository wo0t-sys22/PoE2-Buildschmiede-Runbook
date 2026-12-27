"""Choosing an augment for a socket of the item on the crafting workbench: runes, soul cores, idols (24.12.2026).

Which ones fit is the engine's word (augment_choices), their effect is the one for the item's class.
"""

from __future__ import annotations

import tkinter as tk

import poe2_crafting_engine as engine
from poe2_atlas_looks import SlimScroll, linespace, wrap_lines
from poe2_build_items import _items
from poe2_crafting_finish import augment_name, augment_words
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color
from poe2_sheet import SearchField, Sheet

FAMILIES = (("Runes", "Runen", "Runes"), ("Soul Cores", "Seelenkerne", "Soul Cores"), ("Idols", "Götzen", "Idols"),
            ("Legacy", "Aldurs Vermächtnis", "Aldur's Legacy"), ("", "Andere", "Other"))


def family_of(name):
    """The catalogue's family; the runes with the effect of an old unique ("Legacy of …") stand on their own."""
    if name.startswith("Legacy of "):
        return "Legacy"
    family = (_items().get(name) or {}).get("currencyFamily")
    return family if family in ("Soul Cores", "Idols") else "Runes" if family == "Runes" or "Rune" in name else ""


def socket_action(owner):
    """The craft that adds a socket to the item, None where it takes no more."""
    crafts = owner.db.crafts
    return next((action for action in owner.actions() if not action.disabled and
                 (crafts.get(action.name) or {}).get("craft", {}).get("kind") == "sockets"), None)


def place_for(owner, index=None):
    """(the item with the socket, its index) for an augment: the one asked for, else the first empty one, a new one or
    the first that takes another. None where the item takes none."""
    item, db = owner.item, owner.db
    held, bound = engine.augments(item, db), db.augments.get("bound", ())
    if index is None:
        index = next((place for place, name in enumerate(held) if not name), None)
    if index is None or index >= len(held):
        if action := socket_action(owner):
            return action.apply(owner.rng), len(held)
        index = next((place for place, name in enumerate(held) if name not in bound), None)
    if index is None or not engine.augment_choices(item, db, index):
        return None
    return item, index


SAMPLES = ("Iron Rune", "Glacial Rune", "Desert Rune", "Storm Rune")


def rune_samples(owner):
    """A few of the runes the item takes, for the pictures on their group; none where it takes none."""
    place = place_for(owner)
    if place is None:
        return []
    fit = engine.augment_choices(place[0], owner.db, place[1])
    return [name for name in SAMPLES if name in fit] or list(fit)[:4]


class AugmentPicker:
    """The augments that fit the item with their effect on it; a click puts one in."""

    def __init__(self, owner, item, index):
        """item: the owner's item, with a socket more where that is still to come."""
        self.owner, self.index, self.family, self.query = owner, index, "all", ""
        held, order = engine.augments(item, owner.db)[index], [key for key, *_ in FAMILIES]
        self.rows = sorted(((family_of(name), name, augment_name(owner, name), augment_words(owner, name, effects))
                            for name, effects in engine.augment_choices(item, owner.db, index).items() if name != held),
                           key=lambda row: (order.index(row[0]), row[2].casefold()))
        colors, px = owner.palette, owner.px
        top = self.top = tk.Toplevel(owner.window)
        top.title(owner.text("Fassung füllen", "Fill the socket", "Socket füllen"))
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
        entry = SearchField(frame, owner.looks, owner.text("Name oder Wirkung suchen", "Search a name or an effect"),
                            variable=self.search)
        entry.pack(fill="x", pady=(px(4), px(10)))
        watch(entry, self.search, lambda *_: self.find())
        self.scroll = SlimScroll(frame, colors.shell, px, thumb=mix_color(colors.shell, colors.text, .25))
        self.scroll.frame.pack(fill="both", expand=True)
        self.list = Sheet(self.scroll.body, owner, self.draw_list, colors.shell)
        self.list.pack(fill="x")
        self.scroll.bind_wheel(self.scroll.canvas)
        self.scroll.bind_wheel(self.list)
        top.bind("<Escape>", lambda _event: top.destroy())
        owner.looks.dress(top, caption=colors.bar)
        entry.focus_set()

    def visible(self):
        words = self.query.casefold().split()
        return [row for row in self.rows if self.family in ("all", row[0])
                and all(word in f"{row[1]} {row[2]} {row[3]}".casefold() for word in words)]

    def find(self):
        self.query = self.search.get()
        self.list.draw()
        self.scroll.canvas.yview_moveto(0)

    def show(self, family):
        self.family = family
        self.head.draw()
        self.find()

    def draw_head(self, sheet, width):
        owner, px = self.owner, sheet.px
        y = sheet.words(0, 0, owner.text("Was kommt in die Fassung?", "What goes in the socket?",
                                         "Was kommt in den Socket?"), 15, "bold") + px(8)
        there = {row[0] for row in self.rows}
        names = [("all", owner.text("Alle", "All")), *((key, owner.text(de, en, en)) for key, de, en in FAMILIES if key in there)]
        return sheet.chips(0, width, y, [{"text": text, "tone": "blue" if self.family == key else "plain",
                                          "command": lambda key=key: self.show(key)} for key, text in names],
                           size=10, gap=5) + px(6)

    def draw_list(self, sheet, width):
        px, colors, y = sheet.px, self.owner.palette, 0
        name_font, font = sheet.font(12, "bold"), sheet.font(10)
        step, name_step = linespace(sheet, font), linespace(sheet, name_font)
        for place, (_family, name, shown, effects) in enumerate(self.visible()):
            ident = f"augment{place}"
            sheet.said += [shown, effects]
            lines = [part for line in effects.split("\n") for part in wrap_lines(sheet, font, line, width - px(84))]
            block = name_step + len(lines) * step
            high = max(px(58), px(16) + block)
            sheet.paint.box(0, y, width, y + high, px(10), colors.card, tags=(ident,))
            sheet.material(name, px(34), y + high / 2, px(44), tags=(ident,))
            top = y + (high - block) / 2
            sheet.create_text(px(68), round(top + name_step / 2), text=shown, anchor="w", fill=colors.text, font=name_font,
                              tags=(ident,))
            top += name_step
            for line in lines:
                sheet.create_text(px(68), round(top + step / 2), text=line, anchor="w", fill=colors.muted, font=font,
                                  tags=(ident,))
                top += step
            sheet.click(ident, lambda name=name: self.take(name))
            y += high + px(6)
        return y or sheet.words(0, px(4), self.owner.text("Nichts gefunden.", "Nothing found."), 11, fill=colors.muted)

    def take(self, name):
        self.top.destroy()
        self.owner.put_augment(self.index, name)
