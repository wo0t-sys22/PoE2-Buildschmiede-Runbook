"""The two lists of the price check's modifiers and the buttons that choose one, as in Exiled Exchange 2 (Fabi,
27.12.2026: "wenn wir es genau so machen fällt den leuten auch die umgewöhnung leichter von EE2").

"Pseudo" lists the totals with the lines no total counts, "Base Item" the item's own implicits, prefixes and suffixes
(poe2_item_actions_ui.TradeDialog._base_rows). In the views with tabs (poe2_price_detail) the open list also decides how
life, mana and attributes are searched: "Pseudo" by their total, "Base Item" by the lines (OwnLines)."""
import re
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

from poe2_hud_icons import hud_icon
from poe2_item_actions import (_market_roll_text, market_alone_resistances, market_covered, market_summed_parts,
                               takes_every_modifier)
from poe2_overlay_controls import round_off
from poe2_overlay_theme_art import mix_color
from poe2_search_memory import memory_of

PROPERTIES = ("map", "weapon", "defence")
ATTRIBUTES = tuple(f"pseudo.pseudo_total_{name}" for name in ("strength", "dexterity", "intelligence"))
ELEMENTAL = "pseudo.pseudo_total_elemental_resistance"
RESISTANCE_TOTALS = ELEMENTAL, "pseudo.pseudo_total_chaos_resistance"
# The totals Exiled Exchange 2 lists, in its order. The others (all resistances, a single element, all attributes in
# one) show only while they are searched.
LISTED = (*RESISTANCE_TOTALS, *ATTRIBUTES, "pseudo.pseudo_total_life",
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


def _alike(rows):
    """The attribute totals that "to all Attributes" alone gives: they stay that one line."""
    amounts = {controls.modifier.id: re.search(r"\d+", controls.modifier.text)[0] for controls in rows
               if controls.modifier.id in ATTRIBUTES}
    return ATTRIBUTES if len(amounts) == len(ATTRIBUTES) and len(set(amounts.values())) == 1 else ()


def list_totals(rows):
    """The totals that differ between the lists: life, mana and attributes. "Pseudo" searches them, "Base Item" the
    item's own lines. Resistances go by their total in both (Fabi, 30.12.2026)."""
    alike = _alike(rows)
    return [controls for controls in rows if controls.total is not None and controls.modifier.id in LISTED
            and "resistance" not in controls.modifier.id and controls.modifier.id not in alike]


def pseudo_rows(rows, seen=()):
    """The rows of the Pseudo list in its order: the item's properties, its totals, then every line none of them
    counts. What is searched always shows, and what stood in the list before (`seen`, ids). Of a total of one line and
    that line only one shows: the total, unless the line is searched. Attributes that "to all Attributes" alone gives
    stay that one line."""
    rows = [controls for controls in rows if not controls.modifier.well]
    searched = {controls.modifier.id for controls in rows if controls.checked.get()}
    alike = _alike(rows)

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


def says_more(rows, rare=True, twin=lambda controls: None):
    """Whether the item has a Pseudo list at all: a total that is searched or says more than one of its lines, on a rare
    item also a searched DPS or defence, or an implicit other bases have as a modifier (`twin`). A magic one goes by its
    modifiers (Fabi, 24.12.2026)."""
    if any((twin(controls) or "").startswith("explicit.") for controls in rows):
        return True
    return any(rare and controls.checked.get() if controls.side in ("weapon", "defence") else controls.total is not None and (
        controls.checked.get() or controls.modifier.id == ELEMENTAL or len(controls.total.sources) > 1
        or controls.total.sources[0][2] > 1) for controls in pseudo_rows(rows))


class OwnLines:
    """A price check that opens with "Base Item" and searches by the open list (Dom and Fabi, 30.12.2026): life, mana and
    attributes by their total in "Pseudo", by the item's own lines in "Base Item". A unique goes by its rolls in both.
    A view without the lists searches as "Base Item"."""
    FIRST_LIST = "base"
    # The last change of the list: (the one left, its checks, what the other list searched then).
    turned = None

    def _build_controls(self):
        super()._build_controls()
        # A choice handed over by totals, for an item that has no list of them (its other modifiers tried without).
        if self.selection and "pseudo" not in self._mod_lists():
            self._go_by("base", every=True)

    def _start_on_list(self):
        """The item comes with its totals chosen. A remembered choice opens the list it was made in."""
        self.turned = None
        if self.mod_list not in self._mod_lists():
            by_totals = any(self.selection.get(total.modifier.id) for total in list_totals(self.filter_rows))
            if self.selection and (memory := memory_of(getattr(self, "app", None))) is not None:
                listed = memory.listed(self.raw, takes_every_modifier(getattr(self.app, "prefs", None)))
                by_totals = listed == "pseudo" if listed else by_totals
            self.mod_list = "pseudo" if by_totals and "pseudo" in self._mod_lists() else self.FIRST_LIST
        self._go_by(self.mod_list, every=True)

    def _checks(self):
        """{filter: (checked, the lines a total took the place of, whether the player switched it off)}, by their ids:
        other rows may be drawn since."""
        return {controls.modifier.id: (controls.checked.get(), tuple(other.modifier.id for other in controls.replaced),
                                       controls.dropped) for controls in self.filter_rows}

    def _set_checks(self, checks):
        rows = {controls.modifier.id: controls for controls in self.filter_rows}
        for ident, (checked, replaced, dropped) in checks.items():
            if ident in rows:
                rows[ident].dropped = dropped
                rows[ident].checked.set(checked)
                rows[ident].replaced = tuple(rows[other] for other in replaced if other in rows)

    def _own_lines(self):
        return [controls for controls in self.filter_rows
                if controls.side not in self.COMPUTED and not controls.added and not controls.modifier.well]

    def _go_by(self, key, every=False):
        """Search as the list `key` does. A line chosen in one list is its total in the other; a total gives way to the
        lines it took the place of, with `every` to all it counts."""
        if self.listing.unique:
            return
        lines, totals = self._own_lines(), list_totals(self.filter_rows)
        if key == "base":
            # One without a line to search stays.
            totals = [total for total in totals
                      if total.checked.get() and any(total.takes(line.modifier.id) for line in lines)]
            for total in totals:
                total.checked.set(False)
            # All of them before the first gives back: a line two totals took the place of leaves the other one none, and
            # that one took lines nobody had chosen for its own.
            for total in totals:
                self._stood_for(total, every)
            for total in totals:
                self._release(total)
            return
        chosen = [line.modifier.id for line in lines if line.checked.get()]
        totals = [total for total in totals if not total.checked.get() and any(map(total.takes, chosen))]
        for total in totals:
            total.checked.set(True)
        for total in totals:
            self._stand_in(total)

    def _give_back(self, total, every=False):
        """The lines of an unchecked total take its place."""
        self._stood_for(total, every)
        self._release(total)

    def _stood_for(self, total, every):
        """The lines a total gives back: those it had unchecked, or `every` one it counts. No rune that was not chosen
        itself: anyone can put it in."""
        own = [line for line in self._own_lines() if total.takes(line.modifier.id)]
        lines = [line for line in own if line.side != "rune"]
        if every:
            total.replaced = tuple(lines)
        elif not total.replaced:
            total.replaced = tuple(lines or own)

    def show_mods(self, key):
        if key == self.mod_list or key not in self._mod_lists():
            return
        before = self._turn_list(self.mod_list, key)
        if not super().show_mods(key) and {ident: checked for ident, (checked, *_) in before.items()} != self.turned[2]:
            self._query_changed()

    def _turn_list(self, left, key):
        """Search as the list `key` does after the list `left`. Returns the checks before."""
        before = self._checks()
        if self.turned is not None and self.turned[0] == key and self.turned[2] == self.selected_modifiers():
            # Nothing was chosen in between: the way back finds the search it left.
            self._set_checks(self.turned[1])
        else:
            chosen = self._beyond_limit()  # by hand: that choice holds in the other list, too
            self._go_by(key)
            if key == "pseudo":
                self._sum_resistances()
            if not chosen:
                self._drop_beyond_limit()  # a line of two attributes is two totals there
        self.turned = left, before, self.selected_modifiers()
        return before

    def _sum_resistances(self):
        """Fire Resistance chosen by itself in "Base Item" is the total in "Pseudo", like life: no checked line beside an
        unchecked total that counts it (Fabi, 27.12.2026). One searched for its height stays (market_alone_resistances)."""
        if self.listing.unique:
            return
        chosen = [line.modifier.id for line in self._own_lines() if line.checked.get()]
        if set(chosen).intersection(market_alone_resistances(self.listing)):
            return
        for total in self.filter_rows:
            if (total.total is not None and total.modifier.id in RESISTANCE_TOTALS and not total.checked.get()
                    and any(map(total.takes, chosen))):
                total.checked.set(True)
                self._stand_in(total)

    def _unchosen(self):
        """Also with nothing done but opening the other list."""
        return super()._unchosen() or (
            self.turned is not None and self.turned[2] == self.selected_modifiers()
            and {ident: checked for ident, (checked, *_) in self.turned[1].items()} == self.first_checks)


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
            button.configure(padding=(px(16), px(8)) if len(titles) > 1 else (px(12), px(6)))
            if icon and len(titles) == 1:
                button.picture = hud_icon(self, icon, px(16), dialog.colors.text)
                button.configure(image=button.picture, compound="left")
            button.pack(side="left", padx=(0 if key == next(iter(titles)) else px(6), 0))

    def paint(self, shown, arrow=True):
        for key, button in self.buttons.items():
            lit = shown and key == self.chosen
            sign = f"  {'▾' if shown else '▸'}" if arrow and key == self.chosen else ""
            button.configure(text=self.titles[key] + sign, style=self.dialog._fold_style(
                lit, *((12,) if len(self.titles) > 1 else ())))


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
