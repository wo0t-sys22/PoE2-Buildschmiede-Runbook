"""The two lists of the price check's modifiers and the buttons that choose one, as in Exiled Exchange 2 (Fabi,
27.12.2026: "wenn wir es genau so machen fällt den leuten auch die umgewöhnung leichter von EE2").

"Pseudo" lists the totals with the lines no total counts, "Base Item" the item's own implicits, prefixes and suffixes
(poe2_item_actions_ui.TradeDialog._base_rows). Both show the same search: a box checked in one is checked in the other."""
import re
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from poe2_hud_icons import hud_icon
from poe2_item_actions import _market_roll_text, market_covered, market_summed_parts
from poe2_overlay_controls import round_off
from poe2_overlay_theme_art import mix_color

PROPERTIES = ("map", "weapon", "defence")
ATTRIBUTES = tuple(f"pseudo.pseudo_total_{name}" for name in ("strength", "dexterity", "intelligence"))
ELEMENTAL = "pseudo.pseudo_total_elemental_resistance"
# The totals Exiled Exchange 2 lists, in its order. The others (all resistances, a single element, all attributes in
# one) show only while they are searched.
LISTED = (ELEMENTAL, "pseudo.pseudo_total_chaos_resistance", *ATTRIBUTES, "pseudo.pseudo_total_life",
          "pseudo.pseudo_total_mana")
SECTIONS = (*PROPERTIES, "pseudo", "enchant", "implicit", "Prefix", "Suffix", "other", "rune")
# "Tier 1" as there, whatever the theme's own accent is.
GOLD, ON_GOLD = "#e8c34a", "#1d1710"


def covered_lines(rows, chosen=None):
    """Filter ids of the lines the `chosen` totals, DPS and defences stand in for, by default the checked ones: each
    what it counts alone, the pseudo totals also what they count together (market_covered)."""
    chosen = [controls for controls in rows if controls.checked.get()] if chosen is None else chosen
    return {ident for controls in chosen if controls.total is None for ident in controls.covers} | market_covered(
        controls.total for controls in chosen if controls.total is not None)


def _place(controls):
    ident = controls.modifier.id
    side = "enchant" if ident.startswith("enchant.") else controls.side if controls.side in SECTIONS else "other"
    return SECTIONS.index(side), LISTED.index(ident) if ident in LISTED else 0


def pseudo_rows(rows, seen=()):
    """The rows of the Pseudo list in its order: the item's properties, its totals, then every line none of them
    counts. What is searched always shows, and what stood in the list before (`seen`, ids). Of a total of one line and
    that line only one shows: the total, unless the line is searched. Attributes that "to all Attributes" alone gives
    stay that one line."""
    rows = [controls for controls in rows if not controls.modifier.well]
    searched = {controls.modifier.id for controls in rows if controls.checked.get()}
    amounts = {controls.modifier.id: re.search(r"\d+", controls.modifier.text)[0] for controls in rows
               if controls.modifier.id in ATTRIBUTES}
    alike = ATTRIBUTES if len(amounts) == len(ATTRIBUTES) and len(set(amounts.values())) == 1 else ()

    def listed(controls):
        ident, total = controls.modifier.id, controls.total
        if ident in searched or ident in seen:
            return True
        alone = len(total.sources) == 1 and total.sources[0][2] == 1
        return ident in LISTED and ident not in alike and not (alone and searched.intersection(controls.covers))

    named = [controls for controls in rows if controls.side in PROPERTIES
             or controls.total is not None and listed(controls)]
    counted = covered_lines(rows, named)
    shown = [controls for controls in rows if controls in named or controls.total is None and (
        controls.modifier.id in searched or controls.modifier.id in seen or controls.modifier.id not in counted)]
    return sorted(shown, key=_place)


def says_more(rows, rare=True):
    """Whether the item has a Pseudo list at all: a total that is searched or says more than one of its lines, on a rare
    item also a searched DPS or defence. A magic one goes by its modifiers (Fabi, 24.12.2026)."""
    return any(rare and controls.checked.get() if controls.side in ("weapon", "defence") else controls.total is not None and (
        controls.checked.get() or controls.modifier.id == ELEMENTAL or len(controls.total.sources) > 1
        or controls.total.sources[0][2] > 1) for controls in pseudo_rows(rows))


class TitleButtons(tk.Frame):
    """The title of a card as a button, or one for each of its lists: the open one is lit and folds the card, another
    shows its list."""

    def __init__(self, dialog, parent, titles, chosen, press, icon=None):
        super().__init__(parent, bg=dialog.panel)
        px = dialog.px
        self.dialog, self.titles, self.chosen, self.buttons = dialog, titles, chosen, {}
        for key in titles:
            button = self.buttons[key] = ttk.Button(self, command=lambda key=key: press(key), cursor="hand2",
                                                    takefocus=False)
            button.configure(padding=(px(12), px(6)))
            if icon and len(titles) == 1:
                button.picture = hud_icon(self, icon, px(16), dialog.colors.text)
                button.configure(image=button.picture, compound="left")
            button.pack(side="left", padx=(0 if key == next(iter(titles)) else px(6), 0))

    def paint(self, shown, arrow=True):
        for key, button in self.buttons.items():
            lit = shown and key == self.chosen
            sign = f"  {'▾' if shown else '▸'}" if arrow and key == self.chosen else ""
            button.configure(text=self.titles[key] + sign, style=self.dialog._fold_style(lit))


class PseudoList(tk.Frame):
    """The rows as Exiled Exchange 2 draws them: box, text, the least and the most as fields to write in, below the
    text what it is and its tiers. The padlock stays."""

    def __init__(self, dialog, card):
        super().__init__(card.body, bg=card.body.cget("bg"))
        self.dialog, self.ground, self.rows = dialog, card.body.cget("bg"), []
        self.draw(self._wanted())

    def _wanted(self):
        """No row leaves while the list is open: unchecking a box must not take the row from under the pointer."""
        rows = pseudo_rows(self.dialog.filter_rows, self.dialog.pseudo_seen)
        self.dialog.pseudo_seen.update(controls.modifier.id for controls in rows)
        return rows

    def draw(self, wanted):
        for child in self.winfo_children():
            child.destroy()
        self.rows = [self._row(controls, not index) for index, controls in enumerate(wanted)]
        self.refresh()

    def sync(self):
        """A row that is searched but not in sight comes in, one the item no longer has goes."""
        wanted = self._wanted()
        if wanted != [row.controls for row in self.rows]:
            self.draw(wanted)
        else:
            self.refresh()

    def refresh(self):
        for row in self.rows:
            controls = row.controls
            checked, locked = controls.checked.get(), controls.saved_bounds is not None
            for field in row.fields:
                field.configure(state="disabled" if locked else "normal")
                if field.get():
                    field.hint.place_forget()
                elif not field.hint.winfo_manager():
                    field.hint.place(relx=.5, rely=.5, anchor="center")
            if row.lock is not None:
                self.dialog._paint_lock(row.lock, locked, checked)

    # ---- one row

    def _row(self, controls, first):
        dialog, px, ground, modifier = self.dialog, self.dialog.px, self.ground, controls.modifier
        if not first:
            tk.Frame(self, bg=mix_color(ground, dialog.colors.text, .12), height=1).pack(fill="x")
        tile = tk.Frame(self, bg=ground)
        tile.pack(fill="x", pady=px(5))
        tile.columnconfigure(1, weight=1)
        toggle = ttk.Checkbutton(tile, variable=controls.checked, style=dialog._check(ground, gap=False, tinted=True),
                                 command=lambda: self._clicked(controls), cursor="hand2", takefocus=False)
        toggle.grid(row=0, column=0, sticky="nw", padx=(0, px(8)), pady=px(2))
        shown = (dialog._row_text(modifier) if controls.side in dialog.COMPUTED
                 else dialog._line_text(_market_roll_text(modifier.text)))
        caption = dialog._row_caption(tile, modifier, shown, SimpleNamespace(points=dialog.MAIN_POINTS, main=True))
        caption.grid(row=0, column=1, sticky="ew")
        dialog._wrap(caption)
        caption.configure(cursor="hand2")
        caption.bind("<Button-1>", lambda _event: toggle.invoke())
        row = SimpleNamespace(controls=controls, tile=tile, toggle=toggle, caption=caption, fields=(), lock=None,
                              tags=self._tags(controls, tile, toggle.invoke))
        if "|" not in modifier.id and re.search(r"\d", shown):
            row.fields = tuple(self._field(tile, controls, variable, hint, column) for column, (variable, hint)
                               in enumerate(((controls.minimum, "min"), (controls.maximum, "max")), 2))
            if controls.roll is not None:
                row.lock = dialog._button(tile, "", lambda: dialog._toggle_lock(controls))
                row.lock.configure(padding=(px(9), px(4)))
                row.lock.grid(row=0, column=4, sticky="ne", padx=(px(4), 0))
        if controls.added:
            remove = dialog._button(tile, "", lambda: dialog._remove_affix(controls))
            remove.image = hud_icon(remove, "close", px(12), dialog.colors.text)
            remove.configure(image=remove.image, padding=(px(6), px(4)))
            remove.grid(row=0, column=5, sticky="ne", padx=(px(4), 0))
        return row

    def _clicked(self, controls):
        """A total switched off here is off, as in Exiled Exchange 2: its lines stay out of the search. They stand in
        the other list, whose totals give them back."""
        if not controls.checked.get():
            controls.replaced = ()
        self.dialog._checked_changed(controls)

    def _field(self, tile, controls, variable, hint, column):
        """A bound to write in, "min" or "max" in it while it is empty. A click into one takes its row into the
        search."""
        dialog, px = self.dialog, self.dialog.px
        field = dialog._entry(tile, variable, width=5)
        field.configure(justify="center")
        field.hint = tk.Label(field, text=hint, bg=dialog.field, fg=dialog.colors.muted, bd=0, padx=0, pady=0,
                              font=(dialog.family, dialog.pt(9)), cursor="xterm")

        def begin(_event=None):
            if not controls.checked.get():
                controls.checked.set(True)
                dialog._checked_changed(controls)
            if field.winfo_exists():
                field.focus_set()

        field.hint.bind("<Button-1>", begin)
        field.bind("<Button-1>", begin, add="+")
        field.grid(row=0, column=column, sticky="ne", padx=(px(6 if column == 2 else 3), 0))
        return field

    def _tags(self, controls, tile, press):
        """What the row is, "Pseudo × 2" or "Explizit", and the tier of each line in it. An item's property needs no
        word, as in Exiled Exchange 2."""
        dialog, px, row = self.dialog, self.dialog.px, controls.modifier
        muted, line = dialog.colors.muted, tk.Frame(tile, bg=self.ground)
        parts, tags = market_summed_parts(dialog.listing), []
        if controls.side not in PROPERTIES:
            word, color = self._word(controls)
            count = len(controls.total.sources) if controls.total else len(parts.get(row.id, ())) or 1
            tags.append(dialog._tag(line, word if count == 1 else f"{word} × {count}", color, on_click=press, points=8))
            if controls.total or count > 1:
                self._sum_tip(tags[0], controls, parts)
        for tier in self._tiers(controls, parts):
            tags.append(self._tier(line, tier, press))
        if row.id in dialog.key_rows:
            tags.append(dialog._tag(line, "TOP", dialog.theme.accent, on_click=press, points=8))
        if dialog._whatif_new(controls):
            tags.append(dialog._tag(line, dialog.text("neu", "new"), dialog.theme.accent, on_click=press, points=8))
        if row.against:
            lines = " · ".join(map(dialog._line_text, row.against))
            tags.append(dialog._tag(line, dialog.text("nicht gesucht: ", "not searched: ") + lines, muted,
                                    on_click=press, points=8))
        if not controls.added and controls.side not in dialog.COMPUTED and (omen := dialog.omen_rows.get(row.id)):
            tags.append(dialog._omen_sign(line, omen, press, points=dialog.MAIN_POINTS))
        for index, tag in enumerate(tags):
            tag.pack(side="left", padx=(px(5) if index else 0, 0))
        if tags:
            line.grid(row=1, column=1, columnspan=4, sticky="w", pady=(px(3), 0))
        return tags

    def _word(self, controls):
        dialog, muted = self.dialog, self.dialog.colors.muted
        if controls.total:
            return "Pseudo", muted
        if source := dialog._row_source(controls.modifier, controls.side):
            return source
        group = controls.modifier.id.partition(".")[0]
        return dialog.terms(*{"implicit": ("Implizit", "Implicit", "Implicit"),
                              "enchant": ("Verzauberung", "Enchant", "Enchant")}.get(
                                  group, ("Explizit", "Explicit", "Explicit"))), muted

    def _tiers(self, controls, parts):
        """The tiers of the lines the row counts, also of one it shares with another total, in their order; none where
        the item does not say one."""
        dialog, row = self.dialog, controls.modifier
        if controls.added:
            return [controls.tier] if type(controls.tier) is int else []
        found = []
        for ident in controls.counts if controls.side in dialog.COMPUTED else (row.id,):
            found.extend([tier for _section, tier, _line in parts[ident]] if ident in parts
                         else [dialog.affix_details.get(ident, ("other", ""))[1]])
        return [tier for tier in found if type(tier) is int or tier in ("corrupted", "sanctified")]

    def _tier(self, line, tier, press):
        """"Tier 1" in gold as there, every other tier quiet."""
        dialog = self.dialog
        if type(tier) is not int:
            return dialog._tag(line, *dialog._tier_text(tier), on_click=press, points=8)
        if tier > 1:
            return dialog._tag(line, f"Tier {tier}", dialog.theme.text, on_click=press, points=8)
        tag = tk.Label(line, text="Tier 1", bg=GOLD, fg=ON_GOLD, bd=0, padx=dialog.px(9),
                       pady=0, font=(dialog.family, dialog.pt(8), "bold"), cursor="hand2")
        tag.bind("<Button-1>", lambda _event: press())
        return round_off(tag, dialog.px(9))

    def _sum_of(self, controls, parts):
        """(title, text) over "Pseudo × 2": the lines it sums."""
        dialog = self.dialog
        lines = ([(f"{factor} × " if factor > 1 else "") + dialog._line_text(text)
                  for _group, text, factor in controls.total.sources] if controls.total
                 else [dialog._line_text(text) for _section, _tier, text in parts[controls.modifier.id]])
        return dialog.text("Summe aus", "Sum of"), "\n".join(lines)

    def _sum_tip(self, tag, controls, parts):
        dialog, tip = self.dialog, self._sum_of(controls, parts)
        tag.bind("<Enter>", lambda _event: dialog._tip_later(tag, tip), add="+")
        tag.bind("<Leave>", lambda _event: dialog._hide_tip(), add="+")
