"""The Well of Souls tile of the price check: what a hidden desecrated modifier can become, to pick from.

Fabi, 26.12.2026: the list stood among the item's own prefixes and explained nothing. It is a tile of its own in a dark
abyss green now, above the modifiers. Its rows are picked like every other modifier of the window: a tick, the whole row
takes the click, blue once picked. The modifiers that usually count on the item's class come first, the others wait
behind "Alle 10 anzeigen". Each names the values of the best tier the item level reaches and the chance to be among the
three offers; its i opens the tiers.
"""

from dataclasses import replace
import re
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from poe2_build_import_interface_controls import RoundCard
from poe2_crafting_tabs import bare, shorten
from poe2_item_actions import WELL_MARK, market_trade_bounds, summed_stat
from poe2_overlay_controls import round_off
from poe2_overlay_theme_art import mix_color
from poe2_stat_words import StatCaption, has_stat_word
from poe2_well_of_souls import tier_color, tier_low, tier_summary, tier_table, veiled_sides, well_pool

# The dark green mixed into the ground of the look; the writing on it takes the desecrated modifiers' own green
# (TradeDialog.DESECRATED).
ABYSS = "#2c5a38"
ABYSS_SHARE = .4
# Rows before "show all": the recommended ones, or the likeliest where none is recommended.
RECOMMENDED, LIKELIEST = 6, 5
# From this many modifiers on, the whole list has a search field.
SEARCH_FROM = 13
SHARE_OF = re.compile(r"#%(?= (?:of|des|der) )")


def abyss_ground(panel):
    return mix_color(panel, ABYSS, ABYSS_SHARE)


def hidden_name(dialog, side, count=1):
    """"verborgener Prefix", "2 verborgene Prefixes": the hidden modifier in the words of the player's language."""
    prefix = side == "prefix"
    if count == 1:
        return dialog.terms("verborgenes Präfix" if prefix else "verborgenes Suffix",
                            "verborgener Prefix" if prefix else "verborgener Suffix",
                            "hidden prefix" if prefix else "hidden suffix")
    return dialog.terms("verborgene Präfixe" if prefix else "verborgene Suffixe",
                        "verborgene Prefixes" if prefix else "verborgene Suffixes",
                        "hidden prefixes" if prefix else "hidden suffixes")


def pool_names(pool):
    """{entry id: name}: "Fire Resistance", its values stand beside it. "% Evasion Rating" only beside a flat "Evasion
    Rating", and a share of something keeps a place for its number: "Leech X% of Physical Attack Damage as Life"."""
    lines = [SHARE_OF.sub("X%", shorten(entry["label"])) for entry in pool]
    names = [bare(line, percent=False) for line in lines]
    names = [name if names.count(name) == 1 else bare(line) for name, line in zip(names, lines)]
    return {entry["group"]: name[:1].upper() + name[1:] for entry, name in zip(pool, names)}


class WellTile:
    """The tile of one hidden side. `searchable` are the entries a search can ask for, in the order they are shown;
    `rows` the drawn ones by entry id."""

    def __init__(self, dialog, parent, side, *, ground, pady):
        self.dialog, self.side = dialog, side
        self.count = veiled_sides(dialog.listing).count(side)
        self.pool = well_pool(dialog.listing, side, dialog.language)
        searchable = [entry for entry in self.pool if entry["trade"]]
        wanted = [entry for entry in searchable if entry.get("desirable")][:RECOMMENDED]
        self.recommends = bool(wanted)
        self.top = wanted or searchable[:LIKELIEST]
        self.rest = [entry for entry in searchable if entry not in self.top]
        self.silent = [entry for entry in self.pool if not entry["trade"]]
        if len(self.rest) == 1 and not self.silent:
            # One more row takes no more room than the button that would show it.
            self.top, self.rest = self.top + self.rest, []
        self.searchable = self.top + self.rest
        self.chances = any(entry["chance"] is not None for entry in self.pool)
        self.every = False
        self.rows, self.heads = {}, {}
        self.picked, self.shown = (), None
        self.query = tk.StringVar(dialog.window)
        self.names = pool_names(self.pool)
        px = dialog.px
        self.fill = abyss_ground(dialog.panel)
        self.card = RoundCard(parent, dialog.looks, fill=self.fill, edge=self.fill, ground=ground, padx=14, pady=12)
        self.card.pack(fill="x", pady=pady)
        self._head(self.card.body)
        if not self.pool:
            return
        self.list = tk.Frame(self.card.body, bg=self.fill)
        self.list.pack(fill="x", pady=(px(6), 0))
        self.field = None
        self.more = None
        if self.rest or self.silent:
            rest, lit = self._chip_ground(self.fill), mix_color(self.fill, dialog.colors.text, .18)
            self.more = tk.Label(self.card.body, bg=rest, fg=dialog.colors.text, bd=0, padx=px(12), pady=px(4),
                                 font=(dialog.family, dialog.pt(10), "bold"), cursor="hand2")
            round_off(self.more, px(13))
            self.more.bind("<Button-1>", lambda _event: self.show_every(not self.every))
            for event, colour in (("<Enter>", lit), ("<Leave>", rest)):
                self.more.bind(event, lambda _event, colour=colour: (self.more.configure(bg=colour),
                                                                     self.more.round_again()), add="+")
            self.more.pack(anchor="w", pady=(px(8), 0))
        dialog._watch(self.query, self.arrange)
        self.arrange()

    # ---- what the tile says

    def _head(self, body):
        dialog, px = self.dialog, self.dialog.px
        head = tk.Frame(body, bg=self.fill)
        head.pack(fill="x")
        well = dialog.terms("Brunnen der Seelen", "Well of Souls", "Well of Souls")
        # Packed before the title: in a narrow window the title breaks, the count and the i keep their room.
        self.dot = None
        beside = tk.Frame(head, bg=self.fill)
        beside.pack(side="right", anchor="n", padx=(px(10), 0))
        if self.pool:
            self.dot = dialog._info_dot(beside, (well, self._explanation()))
            self.dot.pack(side="right", pady=px(2))
        self.counter = tk.Label(beside, bg=dialog.active, fg=dialog.colors.text, bd=0, padx=px(10), pady=px(1),
                                font=(dialog.family, dialog.pt(10), "bold"))
        round_off(self.counter, px(11))
        self.title = dialog._label(head, f"{well}: {self.count} {hidden_name(dialog, self.side, self.count)}",
                                   color=dialog.DESECRATED, points=12, bold=True)
        self.title.pack(side="left", fill="x", expand=True)
        dialog._wrap(self.title)
        if self.pool:
            text = dialog.text("Tippe an, welche Mods du nehmen würdest. Die Suche findet dann Items mit mindestens einem "
                               "davon.", "Tap the modifiers you would take. The search then finds items with at least one "
                               "of them.")
        else:
            text = dialog.text("Welche Mods auf dieser Base möglich sind, ist nicht bekannt.",
                               "Which modifiers this base can get is not known.")
        lead = self.lead = dialog._label(body, text, points=10)
        lead.pack(fill="x", pady=(px(3), 0))
        dialog._wrap(lead)

    def _explanation(self):
        dialog = self.dialog
        lines = [dialog.terms("Der Brunnen bietet dir 3 Mods aus dieser Liste an, einen davon nimmst du.",
                              "Der Well of Souls bietet dir 3 Mods aus dieser Liste an, einen davon nimmst du.",
                              "The well offers you 3 modifiers of this list, you take one of them.")]
        if self.chances:
            lines.append(dialog.text("Chance: So oft ist der Mod unter den dreien, mit einem normalen Knochen und ohne "
                                     "Omen.", "Chance: how often the modifier is among the three, with an ordinary bone "
                                     "and no omen."))
        lines.append(dialog.terms("Die Werte sind die der besten Stufe, die mit deiner Gegenstandsstufe geht.",
                                  "Die Werte sind die der besten Stufe, die mit deinem Itemlevel geht.",
                                  "The values are those of the best tier your item level allows."))
        if self.recommends:
            lines.append(dialog.text("Empfohlen: Mods, die auf dieser Itemklasse meist zählen.",
                                     "Recommended: modifiers that usually count on this item class."))
        return "\n".join(lines)

    def _top_heading(self):
        dialog = self.dialog
        if self.recommends:
            return dialog.text("Empfohlen", "Recommended")
        if self.chances:
            return dialog.text("Am wahrscheinlichsten", "Likeliest")
        return dialog.text("Mögliche Mods", "Possible modifiers")

    def _heading(self, key, text, *, chance=False):
        """The name of a group of rows, once; the first one names the column on the right as well."""
        if key not in self.heads:
            dialog, px = self.dialog, self.dialog.px
            head = self.heads[key] = tk.Frame(self.list, bg=self.fill)
            quiet = mix_color(self.fill, dialog.colors.text, .66)
            label = dialog._label(head, text, color=quiet, points=9, bold=True)
            head.chance = dialog._label(head, dialog.text("Chance", "Chance"), color=quiet, points=9, bold=True)
            head.chance.pack(side="right", anchor="s", padx=(px(8), px(8)))
            label.pack(side="left", fill="x", expand=True, padx=(px(8), 0))
            dialog._wrap(label)
        head = self.heads[key]
        if chance and self.chances:
            head.chance.pack(side="right", anchor="s", padx=(self.dialog.px(8), self.dialog.px(8)))
        else:
            head.chance.pack_forget()
        return head

    # ---- which rows show

    def show_every(self, every):
        self.every = every
        if not every and self.query.get():
            self.query.set("")
        self.arrange()
        self.dialog._fit_to_content()

    def _matches(self, entry):
        words = self.query.get().casefold().split()
        extra = " empfohlen recommended wichtig key" if entry.get("desirable") else ""
        return all(word in f"{entry['search']} {self.names[entry['group']].casefold()}{extra}" for word in words)

    def arrange(self, *_):
        """The rows in their groups: the first ones, what else was picked, and with "show all" the others."""
        if not self.pool or not self.list.winfo_exists():
            return
        dialog, px = self.dialog, self.dialog.px
        if self.every and self.field is None and len(self.pool) >= SEARCH_FROM:
            self._search_field()
        for child in self.list.pack_slaves():
            child.pack_forget()
        if self.field is not None and self.every:
            self.field.pack(fill="x", pady=(px(2), px(4)))
        picked = {id(entry) for entry in self._picked_entries()}
        groups = (("top", self._top_heading(), self.top),
                  ("rest", dialog.text("Weitere", "Others") if self.every else dialog.text("Auch gewählt", "Also picked"),
                   [entry for entry in self.rest if self.every or id(entry) in picked]),
                  ("silent", dialog.text("Können auch kommen, lassen sich hier aber nicht auswählen",
                                         "Can come up too, but cannot be picked here"),
                   self.silent if self.every else ()))
        first = True
        for key, title, entries in groups:
            entries = [entry for entry in entries if self._matches(entry)]
            if not entries:
                continue
            if key == "rest" and key in self.heads:
                self.heads[key].pack_slaves()[-1].configure(text=title)
            self._heading(key, title, chance=first).pack(fill="x", pady=(px(2) if first else px(8), px(1)))
            first = False
            for entry in entries:
                self._row(entry).holder.pack(fill="x", pady=(px(2), 0))
        if first:
            nothing = self.heads.get("none")
            if nothing is None:
                nothing = self.heads["none"] = dialog._label(self.list, "", points=10)
            nothing.configure(text=dialog.text(f"Kein Mod mit „{self.query.get().strip()}“ in dieser Liste.",
                                               f"No modifier with “{self.query.get().strip()}” in this list."))
            nothing.pack(fill="x", padx=(px(8), 0), pady=px(4))
        if self.more is not None:
            self.more.configure(text=dialog.text("Weniger anzeigen  ▴", "Show fewer  ▴") if self.every else
                                dialog.text(f"Alle {len(self.pool)} anzeigen  ▾", f"Show all {len(self.pool)}  ▾"))

    def _search_field(self):
        dialog, px = self.dialog, self.dialog.px
        self.field = tk.Frame(self.list, bg=self.fill)
        dialog._label(self.field, dialog.text("Mod suchen", "Find a modifier"), points=10).pack(
            side="left", padx=(px(8), px(8)))
        self.entry = dialog._entry(self.field, self.query, width=20)
        self.entry.pack(side="left", fill="x", expand=True)

    # ---- a row

    def _value(self, entry):
        """"bis 140–159", with the % of its line; a modifier of one fixed value names that alone."""
        _, value, _, _ = tier_summary(entry)
        if not value or len(entry["tiers"]) == 1 and "#" not in entry["label"]:
            return ""  # the name says it: "+1 to Level of all Melee Skills"
        if len(entry["tiers"][0]["lines"]) == 1 and "#%" in entry["label"]:
            value += "%" if self.dialog.language == "en" else " %"
        if len(entry["tiers"]) == 1:
            return value
        return self.dialog.text(f"bis {value}", f"up to {value}")

    def _row(self, entry):
        if (row := self.rows.get(entry["group"])) is not None:
            return row
        dialog, px, ground = self.dialog, self.dialog.px, self.fill
        colors, searchable = dialog.colors, bool(entry["trade"])
        name = self.names[entry["group"]]
        holder = tk.Frame(self.list, bg=ground)
        frame = tk.Frame(holder, bg=ground)
        frame.pack(fill="x")
        frame.columnconfigure(1, weight=1)
        if self.chances:
            frame.columnconfigure(4, minsize=self._chance_room())
        checked = tk.BooleanVar(dialog.window, value=False)
        row = self.rows[entry["group"]] = SimpleNamespace(
            entry=entry, holder=holder, frame=frame, checked=checked, box=None, chip=None, chance=None, picked=False,
            controls=None, table=None, every=False, cells=[])
        ink = colors.text if searchable else mix_color(ground, colors.text, .66)
        if searchable:
            row.box = ttk.Checkbutton(frame, variable=checked, command=lambda: self.toggle(entry), takefocus=False,
                                      style=dialog._check(ground, gap=False, tinted=True), cursor="hand2")
            row.box.grid(row=0, column=0, sticky="w", padx=(px(8), 0), pady=px(4))
        else:
            frame.columnconfigure(0, minsize=px(8))
        font = (dialog.family, dialog.pt(10), "normal")
        row.caption = (StatCaption(frame, name, font=font, fg=ink, bg=ground) if searchable and has_stat_word(name)
                       else dialog._label(frame, name, color=ink))
        row.caption.grid(row=0, column=1, sticky="ew", padx=(px(9) if searchable else 0, px(8)), pady=px(5))
        dialog._wrap(row.caption)
        if value := self._value(entry):
            row.chip = tk.Label(frame, text=value, bd=0, padx=px(9), pady=px(1), fg=ink, bg=self._chip_ground(ground),
                                font=(dialog.family, dialog.pt(9), "bold"))
            round_off(row.chip, px(10))
            row.chip.grid(row=0, column=2, sticky="e", pady=px(4))
        row.dot = dialog._info_dot(frame, (name, self._tier_tip(entry)))
        row.dot.configure(cursor="hand2")
        row.dot.bind("<Button-1>", lambda _event: self.toggle_tiers(row))
        row.dot.grid(row=0, column=3, padx=(px(7), px(8)), pady=px(4))
        if self.chances:
            row.chance = dialog._label(frame, self._share(entry["chance"]), color=ink, points=10)
            row.chance.configure(anchor="e")
            row.chance.grid(row=0, column=4, sticky="e", padx=(0, px(8)))
        round_off(frame, px(9))
        if searchable:
            for widget in (frame, row.caption, row.chip, row.chance):
                if widget is not None:
                    widget.configure(cursor="hand2")
                    widget.bind("<Button-1>", lambda _event: self.toggle(entry))
        return row

    def _chance_room(self):
        """The column of the chances, as wide as its name and its widest entry: all rows line up."""
        if getattr(self, "chance_room", None) is None:
            from tkinter import font as tkfont

            dialog = self.dialog
            small = tkfont.Font(root=dialog.window, font=(dialog.family, dialog.pt(9), "bold"))
            plain = tkfont.Font(root=dialog.window, font=(dialog.family, dialog.pt(10)))
            self.chance_room = dialog.px(8) + max(small.measure(dialog.text("Chance", "Chance")),
                                                  *(plain.measure(self._share(entry["chance"])) for entry in self.pool))
        return self.chance_room

    def _chip_ground(self, ground):
        return mix_color(ground, self.dialog.colors.text, .1)

    def _share(self, share):
        """A chance: "41 %", "<1 %", "unbekannt" where the game's data names no weight."""
        dialog = self.dialog
        if share is None:
            return dialog.text("unbekannt", "unknown")
        return dialog._share(share)

    def _tier_tip(self, entry):
        dialog, count = self.dialog, len(entry["tiers"])
        lines = [dialog.text("Eine Stufe. Ein Klick zeigt sie genauer.", "One tier. A click shows it in detail.")
                 if count == 1 else
                 dialog.text(f"{count} Stufen möglich. Ein Klick zeigt alle.",
                             f"{count} tiers possible. A click shows them all.")]
        if entry["desecrated"]:
            lines.append(dialog.terms("Gibt es nur durch Entweihen.", "Gibt es nur durch Desecration.",
                                      "Comes from desecration only."))
        return "\n".join(lines)

    # ---- picking

    def _control(self, entry):
        """The search row of a picked entry, None before its first pick."""
        ident = entry["trade"].id if entry["trade"] else None
        return next((controls for controls in self.dialog.filter_rows if ident and controls.modifier.well
                     and controls.modifier.id.removesuffix(WELL_MARK) == ident), None)

    def _picked_entries(self):
        return [entry for entry in self.searchable
                if (controls := self._control(entry)) is not None and controls.checked.get()]

    def toggle(self, entry):
        """A click on a row: into the search, or out of it again."""
        dialog, controls = self.dialog, self._control(entry)
        if controls is not None and controls.checked.get():
            dialog._remove_affix(controls)
            return
        if controls is not None:
            dialog._add_affix(controls.side, controls.modifier)
            return
        trade = replace(entry["trade"], well=self.side)
        if any(controls.modifier.id == trade.id for controls in dialog.filter_rows):
            trade = replace(trade, id=trade.id + WELL_MARK)
        dialog._add_affix(self.side.capitalize(), trade)

    def least(self, controls):
        """The least value a pick is searched with, None for any. Where the item shows the stat already, the Trade adds
        both up: the pick asks for the own value and what the modifier brings at least."""
        ident = controls.modifier.id.removesuffix(WELL_MARK)
        entry = next((entry for entry in self.searchable if entry["trade"].id == ident), None)
        value = self._own_value(ident)
        return None if value is None or entry is None else round(value + tier_low(entry), 1)

    def _own_value(self, ident):
        """What the item's own lines of a stat give together, a fractured one as well; None without one."""
        values = [market_trade_bounds(controls.modifier, 0)[0] for controls in self.dialog.filter_rows
                  if not controls.added and summed_stat(controls.modifier.id) == summed_stat(ident)]
        values = [value for value in values if value is not None]
        return sum(values) if values else None

    def take(self, controls):
        """The search row of a pick lives in its line of the list: which values the search takes. False for a
        modifier the list does not hold."""
        ident = controls.modifier.id.removesuffix(WELL_MARK)
        entry = next((entry for entry in self.searchable if entry["trade"].id == ident), None)
        if entry is None or not self.card.winfo_exists():
            return False
        dialog, px, row = self.dialog, self.dialog.px, self._row(entry)
        blue, value = dialog.active, self._own_value(ident)
        named = (dialog.text("Gesuchter Wert", "Value searched") if value is None else
                 dialog.text(f"Zusammen mit deinen {dialog._number(value)}",
                             f"Together with your {dialog._number(value)}"))
        tile = controls.holder = controls.tile = tk.Frame(row.frame, bg=blue)
        tile.columnconfigure(5, weight=1)
        dialog._label(tile, named, points=9,
                      color=mix_color(blue, dialog.colors.text, .72)).grid(row=0, column=0, sticky="w")
        controls.bounds, controls.inputs, controls.lock = None, [], None
        controls.details = dialog._button(tile, "", lambda: dialog._toggle_bounds(controls))
        controls.details.configure(width=0, image=dialog._caret(), compound="right", padding=(px(8), px(2)))
        controls.details.grid(row=0, column=1, sticky="w", padx=(px(8), 0))
        row.controls = controls
        return True

    def refresh(self):
        """After every change of the search: the picked rows blue and ticked, their number beside the title."""
        if not self.pool or not self.card.winfo_exists():
            return
        dialog, px = self.dialog, self.dialog.px
        picked = self._picked_entries()
        groups = tuple(entry["group"] for entry in picked)
        if groups != self.picked:
            self.picked = groups
            self.arrange()
            if groups:
                self.counter.configure(text=dialog.text(f"{len(groups)} gewählt", f"{len(groups)} picked"))
                self.counter.pack(side="right", padx=(0, px(10)))
            else:
                self.counter.pack_forget()
        for group, row in self.rows.items():
            if row.box is not None:
                self._paint(row, group in groups)

    def _paint(self, row, picked):
        dialog, px = self.dialog, self.dialog.px
        row.checked.set(picked)
        holder = row.controls.holder if row.controls is not None else None
        if holder is not None and holder.winfo_exists():
            if picked:
                holder.grid(row=1, column=1, columnspan=4, sticky="ew", padx=(px(9), px(8)), pady=(0, px(7)))
            else:
                holder.grid_remove()
        else:
            row.controls = None
        if picked == row.picked:
            return
        row.picked = picked
        ground = dialog.active if picked else self.fill
        for widget in (row.frame, row.caption, row.dot, row.chance):
            if widget is not None:
                widget.configure(bg=ground)
        row.box.configure(style=dialog._check(ground, gap=False, tinted=True))
        row.frame.round_again()
        if row.chip is not None:
            row.chip.configure(bg=self._chip_ground(ground))
            row.chip.round_again()

    # ---- the tiers of a modifier

    def toggle_tiers(self, row):
        """The i: every tier with its values, item level and share, below the row."""
        self.dialog._hide_tip()
        if row.table is not None and row.table.winfo_manager():
            row.table.pack_forget()
        else:
            if row.table is None:
                row.table = tk.Frame(row.holder, bg=self.fill)
                row.table.columnconfigure(4, weight=1)
                self._draw_tiers(row)
            row.table.pack(fill="x", padx=(self.dialog.px(33), 0), pady=(self.dialog.px(5), self.dialog.px(7)))
        self.dialog._fit_to_content()

    def _draw_tiers(self, row):
        """As in the draft Fabi picked (17.12.2026): a ruled table with the tier's colour as a strip before each row,
        the share as a short bar, and the tiers above the item level dimmed and struck through."""
        dialog, px, table, ground = self.dialog, self.dialog.px, row.table, self.fill
        for child in table.winfo_children():
            child.destroy()
        text = dialog.theme.text
        muted = mix_color(ground, text, .66)
        rule, head_rule = mix_color(ground, text, .08), mix_color(ground, text, .16)
        dim, dim_strip = mix_color(ground, text, .42), mix_color(ground, text, .2)
        pad = (px(6), px(10))
        heads = (dialog.text("Stufe", "Tier"), dialog.text("Wert", "Value"),
                 dialog.terms("ab Gegenstandsstufe", "ab Itemlevel", "From item level"), dialog.text("Anteil", "Share"))
        row.cells = [[]]
        for column, head in enumerate(heads, start=1):
            label = dialog._label(table, head, color=muted, points=9, bold=True)
            label.grid(row=0, column=column, sticky="w", padx=pad, pady=(0, px(3)))
            row.cells[0].append(label)
        tk.Frame(table, bg=head_rule, height=1).grid(row=1, column=0, columnspan=5, sticky="ew")
        for number, line in enumerate(tier_table(row.entry, every=row.every)):
            at, locked = 2 + number * 2, line["locked"]
            color = tier_color(line["t"])
            strip = tk.Frame(table, bg=dim_strip if locked else color, width=px(3))
            strip.grid(row=at, column=0, sticky="ns")
            share = "–" if line["share"] is None and locked else "?" if line["share"] is None else dialog._share(
                line["share"])
            level = f"{line['ilvl']} · {dialog.text('zu hoch', 'too high')}" if locked else line["ilvl"]
            cells = [dialog._label(table, line["label"], color=dim if locked else color, points=9, bold=not locked),
                     dialog._label(table, line["value"], color=dim if locked else None, points=9),
                     dialog._label(table, level, color=dim if locked else None, points=9)]
            holder = tk.Frame(table, bg=ground)
            if line["share"] is not None and not locked:
                # The bar grows with the share: 12 % a short stub, all of it about four times as long.
                height = px(6)
                width = max(height, round(px(8) + px(72) * line["share"]))
                bar = tk.Canvas(holder, width=width, height=height, bg=ground, bd=0, highlightthickness=0)
                bar.create_line(height / 2, height / 2, width - height / 2, height / 2, width=height,
                                capstyle="round", fill=mix_color(ground, color, .82))
                bar.pack(side="left", padx=(0, px(5)))
            percent = dialog._label(holder, share, color=dim if locked else muted, points=9)
            percent.pack(side="left")
            cells.append(percent)
            for column, cell in enumerate(cells[:3], start=1):
                cell.grid(row=at, column=column, sticky="w", padx=pad, pady=px(3))
            holder.grid(row=at, column=4, sticky="w", padx=pad, pady=px(3))
            if locked:
                for cell in cells:
                    cell.configure(font=(dialog.family, dialog.pt(9), "overstrike"))
            tk.Frame(table, bg=rule, height=1).grid(row=at + 1, column=0, columnspan=5, sticky="ew")
            row.cells.append(cells)
            if len(line["tiers"]) > 1 and not locked:
                # The weak tiers share a row; a click lists each.
                for widget in (strip, holder, *holder.winfo_children(), *cells):
                    widget.configure(cursor="hand2")
                    widget.bind("<Button-1>", lambda _event: self._every_tier(row))

    def _every_tier(self, row):
        row.every = True
        self._draw_tiers(row)
        self.dialog._fit_to_content()
