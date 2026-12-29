"""The Well of Souls helper: the price check of an item whose desecrated modifier is still hidden, opened while the
game's log puts the player in the Well of Souls (Fabi, 18.12.2026).

The well offers three modifiers in its own window. The player enters them here (a modifier of the pool, its tier,
+), or a later reading of the screen fills them (`fill_offers`, `read_offers`), and the view says which one is
worth most: the Verdict tries each as it tries a free affix (poe2_price_verdict.well_picks, rule 8) and estimates
the listings. What does not count at the well waits in folds: the pool, the verdict of the item as it is with its
search, the listings and the refined search.

The look is Fabi's choice 3 of 18.12.2026 ("Brunnen der Seelen"): each offer with a round letter, its tier and range
as chips, a bar for where the read value lies in its tier, the price and "Beste Wahl" on the recommended one, in the
order the game shows them, one below the other. Then his choice C of the same evening, to tell the offers from the
rest: the tip stands in the item's card, the offers together in one block, and the rest are pills of a "Mehr" row,
each opening its card below. Opened by Alt+R alone the helper shows a made-up item of the class the offers name
(`guessed`) until the item itself is checked.
"""

import re
import tkinter as tk
from types import SimpleNamespace

import poe2_crafting_engine as engine
from poe2_build_import_interface_controls import Pill, RoundCard
from poe2_crafting_tabs import bare, shorten
from poe2_item_actions import trade_item
from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import mix_color
from poe2_price_verdict import TOTAL_NAMES, well_picks
from poe2_price_views import STATUS_TONES, FoldedSale, _Fold
from poe2_prose import prose_label
from poe2_round_art import as_font, disc, fit_pill, pill_image
from poe2_well_advice import advise, unique_notes, well_tip
from poe2_well_reader import check_key, fresh_reading, read_key, read_well, remember_well_item
from poe2_well_of_souls import (NOTE, POOL_SECTIONS, RANGE, SHOWN, WellChoices, breach_possible, offer_lines,
                                pool_section, taken_raw, tier_color, tier_summary, tier_table, veiled_sides, well_pool,
                                well_steps)

# Calmer than the gold of the detailed view's pool (Fabi, 18.12.2026): a slate blue for the well, the tier colours
# toned down towards the card.
WELL_COLOR = "#9aa9c9"
# The Breach desecration's pink: the switch and its modifiers in the pool.
BREACH_COLOR = "#d88ac4"
CALM_TIERS = .62
LETTERS = "ABC"
# The likeliest modifiers the pool shows first; "show all" and the search field add the others (an amulet's pool
# has 42 of 13 widgets each, which made every click on the window wait for Tk, 18.12.2026).
POOL_ROWS = 12
# "er hebt den Ausweichwert": the article of each total in German (TOTAL_NAMES).
ARTICLES = {"Rüstung": "die", "Ausweichwert": "den", "Energieschild": "den", "DPS": "die", "Leben": "das",
            "Elementarwiderstand": "den"}
# Fabi's colours (direction B, 18.12.2026): muted sand only for the one recommendation, its text dark.
SAND, SAND_TEXT = "#b9a482", "#1d1607"
# The round letter of an offer, the bar of its value in the tier and the most classes the chips offer.
LETTER_DISC, ROLL_BAR, MOST_GUESSES = 38, 72, 8


def rolled_numbers(template, text):
    """The numbers in place of the template's ranges where the text has the template's wording ("(40—60)% increased
    …" and "53% increased …" → ["53"]), fixed numbers ("… past 10 seconds") as they are; None where it has not."""
    parts = RANGE.split(template)
    # RANGE has two groups: every third part is text, the ranges lie between.
    fixed = [" ".join(part.split()).replace(" %", "%") for part in parts[::3]]
    pattern = r"\s*([+-]?\d+(?:[.,]\d+)?)\s*".join(r"\s*".join(re.escape(word) for word in piece.split(" "))
                                                    for piece in fixed)
    found = re.fullmatch(pattern, text.strip(), re.IGNORECASE)
    return list(found.groups()) if found else None


class _SectionFold(_Fold):
    """A part of the helper behind its pill in the "Mehr" row: its card shows while it is open, the caption in the
    card closes it again (Fabi's choice C, 18.12.2026)."""

    def refresh(self):
        super().refresh()
        self.dialog._draw_more()


class WellView(FoldedSale):
    """Verdict at the Well of Souls: the three offers in focus, the rest folded away."""
    VIEW = "well"
    LEADS = False
    WIDTH = 600
    # Beside the game's Well of Souls it stays as small as its step.
    BASE_HEIGHT = 0
    # The hidden modifier is a Breach desecration (pink): its own modifiers join the pool. Set by hand until an
    # item copy shows which one it is (Fabi, 18.12.2026).
    breach = False
    # The game's Well of Souls window is a panel at the left edge of the game, about 0.6 of its height wide (Fabi's
    # screenshot, 18.12.2026: 0 to 650 of 1189 pixels); the helper opens right beside it.
    GAME_PANEL = .6
    # A made-up item of the class the offers name (Alt+R without an item check): no prices, no search.
    guessed = False
    # The item is in hand and its hidden modifier the question: no chip saying where it drops, no crafting card.
    SHOWS_SOURCE = SHOWS_MODES = False
    # The item changes at the well: its searches are of what it may become.
    REMEMBERS = False
    KEEPS_PLACE = False

    def __init__(self, *args, **options):
        # The offers of the item's hidden side (WellChoices), the item as copied, and the Verdict's view of each offer.
        self.well = None
        self.well_listing = self.well_raw = None
        self.picks = ()
        # A running estimate: SimpleNamespace(queue, current, original, total, error); the estimates by offer.
        self.estimate = None
        self.estimates = {}
        self.estimate_rates = None
        self.estimate_error = ""
        self.pool_rows = []
        self.pool_open = True
        self.was_full = False
        # Where the item stands (WellSteps) and the hidden side the player chose instead of the first one.
        self.steps = None
        self.side_choice = None
        super().__init__(*args, **options)
        # Hybrid: German sentences, the game's English names (Fabi, 19.12.2026: the well's words in hybrid too).
        # The brand line names the helper as the game names the place (Fabi's "Desecration Helper").
        self._set_function(self.terms("Brunnen der Seelen", "Well of Souls", "Well of Souls"))

    # ---- the item and its offers

    def _build_controls(self):
        if self.estimate is None and self.listing is not None and self.listing is not self.well_listing:
            self.breach = False
            self.side_choice = None
            self._prepare_well()
        super()._build_controls()

    def _show(self, owner):
        # The screen's height says how wide the game's Well of Souls window is (_opening_left).
        self.opening_area = self._work_area(owner)
        super()._show(owner)

    def _opening_left(self, left, right, width):
        """Right beside the game's Well of Souls window at the left edge of the game: centred, the helper covered the
        right end of its offers; at the right edge of the screen it stood too far away, over the inventory (Fabi,
        18.12.2026). A screen too narrow for both puts it as far right as it fits."""
        _, top, _, bottom = getattr(self, "opening_area", None) or (left, 0, right, 0)
        beside = left + round((bottom - top) * self.GAME_PANEL) + self.px(12)
        return max(left, min(beside, right - width - self._frame_insets()[0] - self.px(16)))

    def _prepare_well(self):
        self.steps = well_steps(self.listing)
        sides = self.steps.hidden
        # The well reveals the first hidden modifier of the item; the player (or a reading) may name the other side.
        side = self.side_choice if self.side_choice in sides else sides[0] if sides else ""
        self.well = WellChoices(side, well_pool(self.listing, side, self.language, breach=self.breach) if side else ())
        self.well_listing, self.well_raw = self.listing, self.raw
        reading = fresh_reading(self.app)
        self.guessed = bool(reading is not None and self.raw and reading.guess == self.raw)
        if not self.guessed:
            # Alt+R in the well reads its three offers into this helper, or one opened again for this item.
            remember_well_item(self.app, self.raw)
        self.picks, self.estimates, self.estimate_error = (), {}, ""
        self.pool_open, self.was_full = True, False
        if reading is not None and (self.guessed or reading.item is None) and self.well.outlook:
            # Alt+R read the offers before this item was checked: they are this item's, once.
            if self.well.fill(read_well(self.well, reading.lines)) and not self.guessed:
                reading.item = self.raw
            self.picks = well_picks(self.listing, self.raw, tuple(self.well.offers))
            self.was_full = self.well.full
            self.pool_open = not self.was_full

    def fill_offers(self, readings):
        """The three offers from a reading of the game's window: (modifier id, tier, value range) each, tier or range
        may be None. Returns the offers taken."""
        taken = self.well.fill(readings) if self.well else ()
        self._well_changed()
        return taken

    def read_offers(self, lines):
        """The offers from the modifier lines the screen shows, "+72 to Evasion Rating" in either language."""
        if self.well is None:
            return ()
        return self.fill_offers([found for line in lines if (found := self.well.read_line(line))])

    def other_sides(self):
        """The other hidden sides of the item, which the well may reveal instead."""
        sides = self.steps.hidden if self.steps else ()
        return tuple(side for side in dict.fromkeys(sides) if self.well is not None and side != self.well.side)

    def choose_side(self, side):
        """Shows the pool and offers of another hidden side: the well revealed a suffix where the item's first hidden
        modifier is a prefix (Heart of the Well: two of each)."""
        if self.estimate is not None or self.steps is None or side not in self.steps.hidden:
            return
        self.side_choice = side
        self._prepare_well()
        self.picks, self.estimates = (), {}
        if hasattr(self, "pool_box") and self.pool_box.winfo_exists():
            self._clear(self.pool_box)
            self._compose_pool(self.pool_box)
            self._redraw_head()
        self._well_changed()

    def take_offer(self, offer):
        """The player took this offer at the well ("Genommen"): the item as it is now, with the offer in place of
        its hidden modifier, and the next hidden one waits for its three offers. The same as Alt+E over the item in
        the well once the game placed it."""
        if self.estimate is not None or self.guessed or offer not in tuple(self.well.offers if self.well else ()):
            return
        self.side_choice = None
        self.load_item_text(taken_raw(self.well_raw, offer, german=self._german_lines(offer)))
        # The next step's content is shorter than the offers and their tip: the window follows it down instead of
        # keeping an empty band (night run 19.12.2026: a German Heart's window stayed 500 pixels too tall).
        if self.window.winfo_exists():
            self._fit_to_content()

    def _german_lines(self, offer):
        """The offer's German lines for a German copy the helper shows in another language, else None."""
        if self.language == "de" or not (self.well_raw or "").lstrip().startswith("Gegenstandsklasse"):
            return None
        return offer_lines(self.well_listing, offer, "de", breach=self.breach)

    def _elsewhere(self, raw, listing):
        """A pasted item that still hides a modifier stays here; any other goes to the view the options name."""
        if veiled_sides(listing):
            return False
        from poe2_item_actions_ui import open_trade_dialog

        parent, theme, language, px, app = self.parent, self.theme, self.language, self.plain_px, self.app
        self.window.destroy()
        open_trade_dialog(parent, theme, language, px, app, item_text=raw)
        return True

    def _item_changed(self):
        super()._item_changed()
        self.estimate = None

    def _restyle_waits(self):
        # An estimate swaps the item for each offer and brings it back at its end.
        return super()._restyle_waits() or self.estimate is not None

    def _compact_footer(self):
        """The actions only. How many of the item's modifiers the search takes says "Suche verfeinern" ("1 von 3
        Mods"): beside four buttons "1 / 3 Mods gewählt" did not fit the well's narrower window in German and slid
        under "Ausführlich" (VM, 19.12.2026)."""
        footer = self._footer(trade="Trade ↗", crafter="Crafter ↗", count=False)
        self._detailed_button(footer).pack(side="right", padx=(0, self.px(8)))
        return footer

    def _search_on_open(self):
        """Nothing searches by itself: the offers are not known yet, the card says what to do. "Verkaufen" holds the
        start button for the item as it is, also after the league check's note (Fabi, 18.12.2026: after a start of
        the Runbook "Liga wird geprüft …" stayed and the button never came)."""
        self._status(self._initial_message())
        self._show_start()

    # ---- layout

    def _compose(self):
        """The item with its side, the estimate's button and the tip; the offers in one block as the game lists
        them; then "Mehr:" with a pill each for the pool, the item as it is, its listings and the refined search,
        whose cards open below (Fabi's choice C, 18.12.2026)."""
        self.folds = []
        self.section_cards, self.more_state = None, None
        px = self.px
        item = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        self._compose_head(item.body)
        self.well_lead = self._label(item.body, "", color=self.colors.text, points=self.BODY)
        self._wrap(self.well_lead)
        self.advice_box = tk.Frame(item.body, bg=self.panel)
        self.advice_box.pack(fill="x")
        self.pick_box = tk.Frame(self.form, bg=self.colors.shell)
        self.pick_box.pack(fill="x")
        self.more_row = FlowRow(self.form, bg=self.colors.shell, gap=px(6))
        self.more_row.pack(fill="x", pady=(0, px(10)))
        self.part_box = tk.Frame(self.form, bg=self.colors.shell)
        self.part_box.pack(fill="x")
        self.pool_card = self._card(self.part_box)
        self.well_box = self.pool_card.body
        self.pool_bar = tk.Frame(self.well_box, bg=self.panel)
        self.pool_bar.pack(fill="x")
        self.pool_box = tk.Frame(self.well_box, bg=self.panel)
        self.pool_box.pack(fill="x")
        self._compose_pool(self.pool_box)
        self.upgrades = ()
        folds = []
        for caption, summary, build, eager in (
                (("Verkaufen", "Sell"), self._sale_summary, self._compose_well_sale, True),
                (self._offers_fold_caption, self._offers_fold_summary,
                 lambda body: self._offer_panel(body, title="", prices=False), True),
                (("Suche verfeinern", "Refine search"), self._refine_summary, self._build_refine, False)):
            card = self._card(self.part_box)
            fold = _SectionFold(self, card.body, caption, summary, build, eager=eager, pady=(0, 0))
            fold.card = card
            fold.note.configure(anchor="e", justify="right")
            folds.append(fold)
        self.sale_fold, self.offer_fold, self.refine = folds
        self.section_cards = [self.pool_card] + [fold.card for fold in folds]
        self._compact_footer()
        if self.guessed:
            # A made-up item has nothing to sell or search: only the offers and the pool.
            self.actions.pack_forget()
        self._offers_changed()
        self._draw_well()
        self._draw_more()

    def _item_header(self, parent, **options):
        if not self.guessed:
            return super()._item_header(parent, **options)
        px, colors = self.px, self.colors
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(6)))
        heading = self.title_label = self._label(hero, self.terms("Item im Brunnen", "Item im Well of Souls",
                                                                  "Item in the well"))
        heading.configure(font=(self.heading_family, self.pt(self.ITEM_POINTS), "bold"))
        heading.pack(fill="x")
        key = check_key(self.app)
        note = self._label(hero, self.text(
            f"Aus den Angeboten erkannt. Für Preise: Maus über das Item, {key or 'Runbook-Taste'}.",
            f"Named by the offers. For prices: mouse over the item, {key or 'Runbook key'}."),
            color=colors.muted, points=self.SMALL + 1)
        note.pack(fill="x", pady=(px(2), 0))
        self._wrap(note)
        return hero

    def _guess_chips(self, parent):
        """The classes the offers fit, the shown one in the chosen blue: a click shows another one's pool."""
        px, colors = self.px, self.colors
        reading = getattr(self.app, "well_reading", None)
        for kind, raw, _ in getattr(reading, "guesses", ())[:MOST_GUESSES]:
            label = engine.TYPE_LABELS.get(kind, (kind, kind))[self.language == "en"]
            picked = raw == self.raw
            chip = self._well_chip(parent, label, self.active if picked else mix_color(self.panel, colors.text, .1),
                                   colors.text, bold=picked)
            chip.pack(side="left", padx=(0, px(6)), pady=(0, px(2)))
            if not picked:
                chip.configure(cursor="hand2")
                chip.bind("<Button-1>", lambda _, raw=raw: self._guess_kind(raw))

    def _guess_kind(self, raw):
        """Another class the offers fit: the helper shows its pool with the same offers."""
        reading = getattr(self.app, "well_reading", None)
        if reading is None or self.estimate is not None:
            return
        reading.guess = raw
        self.load_item_text(raw)

    def _compose_head(self, parent):
        """The hidden side, the pink switch and the estimate's button under the item."""
        px, colors = self.px, self.colors
        guesses = getattr(getattr(self.app, "well_reading", None), "guesses", ()) if self.guessed else ()
        if len(guesses) > 2:
            # Many classes fit (three resistances): their chips get a row of their own.
            row = tk.Frame(parent, bg=self.panel)
            row.pack(fill="x", pady=(0, px(2)))
            self._guess_chips(row)
        head = tk.Frame(parent, bg=self.panel)
        head.pack(fill="x", pady=(0, px(4)))
        if 0 < len(guesses) <= 2:
            self._guess_chips(head)
        side = self.well.side if self.well else ""
        self.side_chip = self._side_chip(head) if side else None
        self._revealed_lines(parent)
        self.breach_switch = None
        if side and breach_possible(self.well_listing):
            mark = "☑" if self.breach else "☐"
            switch = self.breach_switch = tk.Label(
                head, text=f"{mark} {self.text('rosa (Breach)', 'pink (Breach)')}", bg=self.panel,
                fg=BREACH_COLOR if self.breach else colors.muted, bd=0, cursor="hand2",
                font=(self.family, self.pt(self.SMALL), "bold"))
            switch.pack(side="left", padx=(px(12), 0))
            switch.bind("<Button-1>", lambda _: self._toggle_breach())
        self.estimate_box = tk.Frame(head, bg=self.panel)
        self.estimate_box.pack(side="right")

    def _revealed_lines(self, parent):
        """What the well revealed before, under the item: the next tip builds on it."""
        self.revealed_box = box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x")
        steps = self.steps
        if steps is None or not steps.revealed or self.guessed:
            return
        px, colors = self.px, self.colors
        self._label(box, self.text("Schon aufgedeckt:", "Revealed already:"), color=colors.muted,
                    points=self.SMALL).pack(fill="x", pady=(px(2), 0))
        for _, entry, line in steps.revealed:
            text = self._revealed_text(entry, line)
            label = self._label(box, f"✓ {text}", color=colors.text, points=self.SMALL)
            label.pack(fill="x", padx=(px(6), 0))
            self._wrap(label)

    def _revealed_text(self, entry, line):
        """A revealed modifier in the shown language with its rolled values: the pool entry's wording (German client
        text in German, the English one else) with the numbers the item's line has in place of its ranges, the
        decimal mark of the shown language. The item's line where its wording is not the entry's (a rare's
        "(desecrated)" line has no entry)."""
        clean = " ".join(RANGE.sub("", NOTE.sub("", line)).split()).replace(" %", "%")
        if not entry:
            return clean
        wording = entry.get("de") if self.language == "de" else entry.get("lines")
        if not wording or len(wording) != 1:
            return clean
        numbers = next((found for source in (entry.get("lines"), entry.get("de")) if source and len(source) == 1
                        and (found := rolled_numbers(source[0], clean)) is not None), None)
        if numbers is None or len(numbers) != len(RANGE.findall(wording[0])):
            return clean
        mark = (".", ",") if self.language == "de" else (",", ".")
        values = iter(number.replace(*mark) for number in numbers)
        return RANGE.sub(lambda _: next(values), wording[0])

    def _side_chip(self, head, before=None):
        """The hidden side the offers are for; for an item of several hidden modifiers its progress, "Mod 2 von 4"
        (Heart of the Well hides four, each revealed with three offers of its own, Fabi 19.12.2026). With both sides
        still hidden a click shows the other one's pool."""
        side = self.well.side
        name = self.terms("Entweihtes Präfix" if side == "prefix" else "Entweihtes Suffix",
                          "Desecrated Prefix" if side == "prefix" else "Desecrated Suffix",
                          "Desecrated prefix" if side == "prefix" else "Desecrated suffix")
        steps = self.steps
        if steps is not None and steps.several and not self.guessed:
            name = self.text(f"Mod {steps.number} von {steps.total} · {name}",
                             f"Modifier {steps.number} of {steps.total} · {name}")
        others = self.other_sides()
        if others:
            name += "  ⇄"
        chip = self._well_chip(head, name, mix_color(self.panel, self.colors.text, .1), self.colors.text)
        chip.pack(side="left", **({"before": before} if before is not None else {}))
        if others:
            chip.configure(cursor="hand2")
            chip.bind("<Button-1>", lambda _, side=others[0]: self.choose_side(side))
        return chip

    def _redraw_head(self):
        """The side chip again after the side changed, in its place."""
        chip = getattr(self, "side_chip", None)
        if chip is None or not chip.winfo_exists():
            return
        head = chip.master
        slaves = head.pack_slaves()
        index = slaves.index(chip) if chip in slaves else len(slaves)
        following = slaves[index + 1] if index + 1 < len(slaves) else None
        chip.destroy()
        self.side_chip = self._side_chip(head, before=following)

    def _well_chip(self, parent, text, fill, ink, *, bold=True, points=None, padx=8, pady=2):
        """A round chip of Design C: a capsule picture behind a plain label's text."""
        font = (self.family, self.pt(points or self.SMALL - 1), "bold" if bold else "normal")
        chip = tk.Label(parent, text=text, compound="center", padx=0, pady=0, font=font, bd=0, bg=parent.cget("bg"),
                        fg=ink, highlightthickness=0)

        def paint(width, height):
            chip.pill = pill_image(chip, max(width, height), height, fill)
            chip.configure(image=chip.pill)

        fit_pill(chip, as_font(chip, font), self.px(padx), self.px(pady), paint)
        return chip

    # ---- the "Mehr" row

    def _more_sections(self):
        """(caption, open, toggle, card) of each part behind a pill: the pool while the item has one, the rest only
        for an item of its own."""
        sections = []
        if self.well is not None and self.well.outlook:
            count = len(self.well.outlook)
            sections.append((self.text(f"Mögliche Mods ({count})", f"Possible modifiers ({count})"), self.pool_open,
                             self._toggle_pool, self.pool_card))
        if not self.guessed:
            for fold in (self.sale_fold, self.offer_fold, self.refine):
                caption = fold.caption() if callable(fold.caption) else self.text(*fold.caption)
                sections.append((caption, fold.shown, lambda fold=fold: self._toggle_more(fold), fold.card))
        return sections

    def _draw_more(self):
        """The pills, an open part's in the chosen blue, and the cards of the open parts in their order."""
        row = getattr(self, "more_row", None)
        if self.section_cards is None or row is None or not row.winfo_exists():
            return
        sections = self._more_sections()
        state = tuple((caption, shown) for caption, shown, _, _ in sections)
        if state == self.more_state:
            return
        self.more_state = state
        px, colors = self.px, self.colors
        self._clear(row)
        if sections:
            self._label(row, self.text("Mehr:", "More:"), color=colors.muted, points=self.SMALL)
        for caption, shown, toggle, _ in sections:
            pill = self._well_chip(row, caption, self.active if shown else colors.card, colors.text, bold=shown,
                                   points=self.SMALL, padx=12, pady=5)
            pill.configure(cursor="hand2")
            pill.bind("<Button-1>", lambda _, toggle=toggle: toggle())
        row.reflow()
        for card in self.section_cards:
            card.pack_forget()
        for _, shown, _, card in sections:
            if shown:
                card.pack(fill="x", pady=(0, px(10)))
        self.part_box.configure(height=1)

    def _toggle_more(self, fold):
        fold.toggle()
        self._fit_to_content()

    def _compose_well_sale(self, body):
        """The verdict of the item as it is, with its search folded below."""
        self._compose_sale(body)
        self._search_fold(body)

    def _sale_summary(self):
        found = self.assessment
        if self.estimate is not None or found is None:
            return self.text("das Item, wie es jetzt ist", "the item as it is now")
        label = self.text(*self.CONFIDENCE[found.level][0])
        return f"{self._range_text(found)} · {label}"

    def _draw_well(self):
        """The lead, the offers, the tip and whether the pool shows: everything the offers change."""
        if self.well is None or not getattr(self, "pick_box", None) or not self.pick_box.winfo_exists():
            return
        count, key = len(self.well.offers), read_key(self.app)
        if not self.well.outlook:
            lead = self.terms("Für dieses Item kennt das Runbook die Mods des Brunnens nicht.",
                              "Für dieses Item kennt das Runbook die Mods des Well of Souls nicht.",
                              "The Runbook does not know the well's modifiers for this item.")
        elif count == 0 and self._unique_pool():
            # A unique's modifiers have one tier each: a click enters them.
            lead = self.terms(f"Der Brunnen bietet dir 3 Mods an. Nach „Enthüllen“ liest {key} sie ein. Sonst klicke "
                              "sie unten an.",
                              f"Der Well of Souls bietet dir 3 Mods an. Nach „Reveal“ liest {key} sie ein. Sonst "
                              "klicke sie unten an.",
                              f"The well offers you 3 modifiers. After \"Reveal\" {key} reads them. Else click them "
                              "below.")
        elif count == 0:
            lead = self.terms(f"Der Brunnen bietet dir 3 Mods an. Nach „Enthüllen“ liest {key} sie ein. Sonst klicke "
                              "sie unten an: Mod, dann die Stufe, die der Brunnen zeigt.",
                              f"Der Well of Souls bietet dir 3 Mods an. Nach „Reveal“ liest {key} sie ein. Sonst "
                              "klicke sie unten an: Mod, dann die Stufe, die der Well of Souls zeigt.",
                              f"The well offers you 3 modifiers. After \"Reveal\" {key} reads them. Else click them "
                              "below: the modifier, then the tier the well shows.")
        elif count < SHOWN:
            missing = SHOWN - count
            mods = f"{missing} Mod{'s' if missing > 1 else ''}"
            lead = self.terms(f"Noch {mods} aus dem Angebot des Brunnens eintragen.",
                              f"Noch {mods} aus dem Angebot des Well of Souls eintragen.",
                              f"Enter {missing} more modifier{'s' if missing > 1 else ''} the well offers.")
        else:
            lead = ""
        self.well_lead.configure(text=lead)
        if lead:
            self.well_lead.pack(fill="x", pady=(self.px(6), 0), before=self.advice_box)
        else:
            self.well_lead.pack_forget()
        self._draw_picks()
        self._draw_advice()
        self._draw_estimate_button()
        self._draw_pool_bar()
        for state in self.pool_rows:
            self._mark_pool_row(state)

    # ---- the chosen offers

    def _unique_pool(self):
        """The English name of the unique whose own pool the offers come from (Heart of the Well), else ""."""
        outlook = self.well.outlook if self.well else ()
        return outlook[0].get("unique", "") if outlook else ""

    def _advice(self, picks=None):
        """poe2_well_advice.advise for the picks: listings once searched, else the item's make-up and the tiers."""
        picks = self._estimated_picks() if picks is None else picks
        return advise(self.well_listing, picks, self.well.outlook if self.well else (), self.estimate_rates)

    def _best(self):
        """The pick the tip recommends with "Beste Wahl"; None while no pick is clearly ahead."""
        advice = self._advice()
        return advice.best if advice.clear else None

    def _estimated_picks(self):
        return tuple(SimpleNamespace(offer=pick.offer, upgrade=pick.upgrade, interest=pick.interest,
                                     estimate=self.estimates.get(pick.offer)) for pick in self.picks)

    def _draw_picks(self):
        """The offers together in one block "Der Brunnen bietet", one below the other as the game lists them; the
        recommended one in the chosen blue with "Beste Wahl". Once one is in, the open places
        show as quiet rows (Fabi's choice C, 18.12.2026)."""
        box = self.pick_box
        self._clear(box)
        if not self.picks:
            return
        px, colors = self.px, self.colors
        best = self._best() if len(self.picks) > 1 else None
        running = self.estimate.current.offer if self.estimate is not None and self.estimate.current else None
        chosen = self.active
        unique = bool(self._unique_pool())
        more_hidden = (self.steps is not None and len(self.steps.hidden) > 1 and not self.guessed
                       and self.estimate is None)
        block = RoundCard(box, self.looks, fill=colors.card, ground=colors.shell, padx=8, pady=8)
        block.pack(fill="x", pady=(0, px(10)))
        head = tk.Frame(block.body, bg=colors.card)
        head.pack(fill="x", padx=px(8), pady=(px(3), px(7)))
        self._label(head, self.terms("Der Brunnen bietet", "Der Well of Souls bietet", "The well offers"),
                    color=colors.text, points=self.BODY,
                    bold=True).pack(side="left")
        self._label(head, self.text(f"{len(self.picks)} von {SHOWN}", f"{len(self.picks)} of {SHOWN}"),
                    color=colors.muted, points=self.SMALL).pack(side="right")
        for index in range(SHOWN):
            if index:
                self._gap(block.body, 4)
            pick = self.picks[index] if index < len(self.picks) else None
            if pick is None:
                self._empty_row(block.body, index)
                continue
            offer = pick.offer
            picked = index == best
            fill = chosen if picked else colors.card
            if picked:
                card = RoundCard(block.body, self.looks, fill=fill, edge=fill, ground=colors.card, padx=10, pady=9,
                                 radius=px(11))
                card.pack(fill="x", pady=px(2))
                body = card.body
            else:
                body = tk.Frame(block.body, bg=fill)
                body.pack(fill="x", padx=px(10), pady=px(10))
            body.columnconfigure(1, weight=1)
            self._letter(body, index, mix_color(fill, colors.text, .14)).grid(row=0, column=0, rowspan=2,
                                                                            sticky="w", padx=(0, px(12)))
            # The modifier in the term look of the HUD: its words in the colour of its desecration, its numbers bold
            # (Fabi's choice B, L144, 19.12.2026).
            line = prose_label(body, self.app, self.language, text=self._offer_text(offer), bg=fill, fg=colors.text,
                               font=(self.family, self.pt(self.BODY)), inks={"mod": self._offer_ink(offer)})
            line.grid(row=0, column=1, sticky="ew")
            self._wrap(line)
            chips = tk.Frame(body, bg=fill)
            chips.grid(row=1, column=1, sticky="w", pady=(px(5), 0))
            soft = mix_color(fill, colors.text, .1)
            first = True
            if not unique:
                # A unique's modifier has one tier: its range says all.
                self._well_chip(chips, f"T{offer.tier}", soft, self._calm(offer.tier)).pack(side="left")
                first = False
            for place, span in self._spans(offer):
                self._well_chip(chips, span, soft, colors.text, bold=False).pack(
                    side="left", padx=(0 if first else px(5) if place == 0 else px(10), 0))
                first = False
                if bar := self._roll_bar(chips, offer, fill, place):
                    bar.pack(side="left", padx=(px(8), 0))
            if picked:
                sand = getattr(self.theme, "primary", "") or SAND
                self._well_chip(chips, self.text("Beste Wahl", "Best pick"), sand, SAND_TEXT).pack(
                    side="left", padx=(px(8), 0))
            if more_hidden:
                # More hidden modifiers wait: the one taken here is the next tip's base.
                taken = self._well_chip(chips, self.text("Genommen", "Taken"), mix_color(fill, colors.text, .16),
                                        colors.text, bold=False)
                taken.configure(cursor="hand2")
                taken.pack(side="left", padx=(px(8), 0))
                taken.bind("<Button-1>", lambda _, offer=offer: self.take_offer(offer))
            worth = self._pick_worth(pick, running)
            if worth:
                known = pick.offer in self.estimates and self.estimates[pick.offer] is not None
                prose_label(body, self.app, self.language, text=worth, bg=fill,
                            fg=colors.text if known else colors.muted,
                            font=(self.family, self.pt(self.BODY + 2 if known else self.SMALL),
                                  "bold" if known else "normal")
                            ).grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(10), 0))
            remove = tk.Label(body, text="✕", bg=fill, fg=colors.muted, bd=0, cursor="hand2",
                              font=(self.family, self.pt(self.SMALL)))
            remove.grid(row=0, column=3, sticky="ne", padx=(px(10), 0))
            remove.bind("<Button-1>", lambda _, offer=offer: self._remove_offer(offer))

    @staticmethod
    def _clear(box):
        """Empties a box: Tk keeps the size of a frame whose last packed child goes, which left a gap in its place."""
        for child in box.winfo_children():
            child.destroy()
        box.configure(height=1)

    def _empty_row(self, parent, index):
        px, colors = self.px, self.colors
        row = tk.Frame(parent, bg=colors.card)
        row.pack(fill="x", padx=px(10), pady=px(8))
        self._letter(row, index, mix_color(colors.card, colors.text, .06), ink=colors.muted).pack(side="left")
        self._label(row, self.text("Noch offen", "Still open"), color=colors.muted,
                    points=self.BODY).pack(side="left", padx=(px(12), 0))

    def _letter(self, parent, index, fill, ink=None):
        """The offer's letter in a round disc, as large as the item's icons elsewhere."""
        size = self.px(LETTER_DISC)
        image = disc(parent, size, fill)
        letter = tk.Label(parent, text=LETTERS[index], image=image, compound="center", bd=0, padx=0, pady=0,
                          bg=parent.cget("bg"), fg=ink or self.colors.text,
                          font=(self.family, self.pt(self.BODY + 2), "bold"))
        letter.image = image
        return letter

    @staticmethod
    def _offer_ink(offer):
        """The colour of an offer's modifier words: a desecrated modifier's green as the Verdict's chips show it, a
        Breach desecration's pink."""
        from poe2_price_views import CHIP_COLORS

        return BREACH_COLOR if str(getattr(offer, "group", "")).startswith("breach:") else CHIP_COLORS["desecrated"]

    def _offer_text(self, offer):
        """The offer's lines, the read value in place of the tier's range where a reading gave it."""
        lines = [line.replace("—", "–") for line in offer.lines]
        rolled = list(offer.rolled)
        if rolled and sum(len(RANGE.findall(line)) for line in lines) == len(rolled):
            lines = [RANGE.sub(lambda _: self._number(rolled.pop(0)), line) for line in lines]
        return " / ".join(lines)

    def _spans(self, offer):
        """[(place among the modifier's numbers, "41–53")] of the tier's ranges: two for "Adds 7 to 13 Fire Damage"."""
        return [(place, f"{self._number(low)}–{self._number(high)}")
                for place, (low, high) in enumerate(zip(offer.low, offer.high)) if low != high]

    def _roll_bar(self, parent, offer, fill, place):
        """Where the read value lies in its range: a short capsule, filled in the tier's colour."""
        if len(offer.rolled) != len(offer.low) or offer.high[place] <= offer.low[place]:
            return None
        px = self.px
        width, height = px(ROLL_BAR), max(4, px(6))
        share = min(1.0, max(0.0, (offer.rolled[place] - offer.low[place])
                             / (offer.high[place] - offer.low[place])))
        bar = tk.Canvas(parent, width=width, height=height, bg=fill, bd=0, highlightthickness=0)
        bar.track = pill_image(bar, width, height, mix_color(fill, self.colors.text, .14))
        bar.create_image(0, 0, image=bar.track, anchor="nw")
        if share > 0:
            bar.value = pill_image(bar, max(height, round(width * share)), height, self._calm(offer.tier))
            bar.create_image(0, 0, image=bar.value, anchor="nw")
        return bar

    def _calm(self, tier):
        return mix_color(self.colors.card, tier_color(tier), CALM_TIERS + .2)

    def _pick_worth(self, pick, running):
        if pick.offer == running:
            return "…"
        if pick.offer not in self.estimates:
            return ""
        found = self.estimates[pick.offer]
        if found is None:
            return self.text("keine Angebote", "no listings")
        return f"≈ {self._range_text(found)}"

    def _remove_offer(self, offer):
        if self.estimate is not None:
            return
        self.well.remove(offer)
        self._well_changed()

    def _well_changed(self):
        """The offers changed: the Verdict's view of each and the tip. The estimate waits for its button: each offer
        is one search at GGG (Fabi, 18.12.2026)."""
        self.picks = well_picks(self.well_listing, self.well_raw, tuple(self.well.offers)) if self.well else ()
        offers = {pick.offer for pick in self.picks}
        self.estimates = {offer: found for offer, found in self.estimates.items() if offer in offers}
        full = self.well is not None and self.well.full
        if full != self.was_full:
            # With all three offers in the pool folds away; a removed offer brings it back for the next one.
            self.was_full, self.pool_open = full, not full
            if self.pool_open and not self.pool_built:
                self._build_pool(self.pool_box)
        self.estimate_error = ""
        self._draw_well()
        self._fit_to_content()

    # ---- the tip

    def _draw_advice(self):
        """The tip at the foot of the item's card, under a rule: "Beste Wahl" with the offer's letter and its
        estimate in one line (Fabi's choice C, 18.12.2026), the reason as a quiet chip beside the letter, at most one
        short line below and the rest behind an i (Fabi's choice, variant 2, 20.12.2026: „Die Zeile hier ist immer
        noch Mist. Wer soll das bitte verstehen?“)."""
        box = self.advice_box
        self._hide_tip()
        self._clear(box)
        head, chip, text, worth, best, tip = self._advice_parts() if self.picks else ("", "", "", "", False, None)
        self.advice_tip = tip
        if not head or (len(self.picks) == 1 and not text and not chip and not (tip and tip[1])
                        and self.estimate is None and not self.estimate_error):
            # One offer without a reason: the lead already says what is missing.
            return
        px, colors = self.px, self.colors
        body = box
        self._gap(body, 18)
        line = tk.Frame(body, bg=self.panel)
        line.pack(fill="x")
        if best:
            sand = getattr(self.theme, "primary", "") or SAND
            self._well_chip(line, self.text("Beste Wahl", "Best pick"), sand, SAND_TEXT, points=self.SMALL,
                            padx=10, pady=3).pack(side="left", padx=(0, px(10)))
        self.advice_head = self._label(line, head, color=colors.text, points=self.VERDICT, bold=True)
        self.advice_head.pack(side="left")
        self.advice_chip = None
        if chip:
            # Quiet: the neutral tint of the cards, not a colour of its own (Fabi, 20.12.2026: Chips statt Freitext).
            self.advice_chip = self._well_chip(line, chip, mix_color(self.panel, colors.text, .1), colors.text,
                                               bold=False, points=self.SMALL, padx=9, pady=3)
            self.advice_chip.pack(side="left", padx=(px(10), 0))
        self.advice_dot = None
        if tip and tip[1]:
            self.advice_dot = self._info_dot(line, tip)
            self.advice_dot.pack(side="right", padx=(px(6), 0))
        known = worth.startswith("≈")
        self.advice_worth = prose_label(line, self.app, self.language, text=worth, bg=self.panel,
                                        fg=colors.text if known else colors.muted,
                                        font=(self.family, self.pt(self.BODY + 2 if known else self.SMALL),
                                              "bold" if known else "normal"))
        self.advice_worth.pack(side="right")
        self.advice_text = prose_label(body, self.app, self.language, text=text, bg=self.panel,
                                       fg=mix_color(self.panel, colors.text, .8),
                                       font=(self.family, self.pt(self.BODY)))
        if text:
            self.advice_text.pack(fill="x", pady=(px(3), 0))
            self._wrap(self.advice_text)
        run = self.estimate
        if run is not None:
            done = run.total - len(run.queue) - (1 if run.current else 0)
            current = LETTERS[next((index for index, pick in enumerate(self.picks)
                                    if run.current and pick.offer == run.current.offer), 0)]
            self._label(body, self.text(f"Schätze Option {current} … ({done + 1} von {run.total})",
                                        f"Estimating option {current} … ({done + 1} of {run.total})"),
                        color=colors.muted, points=self.SMALL).pack(fill="x", pady=(px(6), 0))
            return
        if self.estimate_error:
            note = self._label(body, self.estimate_error, color=STATUS_TONES["open"], points=self.SMALL)
            note.pack(fill="x", pady=(px(6), 0))
            self._wrap(note)

    def _draw_estimate_button(self):
        """"Preise schätzen" beside the item, naming its searches; a made-up item has no prices."""
        box = getattr(self, "estimate_box", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        if self.guessed or self.estimate is not None:
            return
        missing = [pick for pick in self.picks if pick.upgrade is not None and pick.offer not in self.estimates]
        if not missing:
            return
        count = len(missing)
        label = self.text(f"Preise schätzen ({count} Suche{'n' if count > 1 else ''})",
                          f"Estimate prices ({count} search{'es' if count > 1 else ''})")
        # The Buildschmiede blue of the main buttons, as "Angebote suchen".
        tone = "trade-search" if "trade-search" in self.looks.palette.tones else "primary"
        self.estimate_button = Pill(box, label, self._estimate, looks=self.looks, tone=tone, size=self.SMALL,
                                    padx=12, pady=3, ground=self.panel)
        self.estimate_button.pack(side="right")

    def _advice_parts(self):
        """(bold line, chip, line, worth, recommended, (tooltip title, text)) of the tip. Once searched the listings
        decide: the bold line is the letter beside "Beste Wahl" with its estimate, the line names the others'.
        Before, the item's make-up, the tiers and the rule of thumb of what counts on the class do
        (poe2_well_advice.well_tip): the reason as a chip, one short line, the rest behind the i; an offer not
        clearly ahead is only "Eher B" (Fabi, 19.12.2026: no reason without data behind it)."""
        picks = self._estimated_picks()
        advice = self._advice(picks)
        if advice.best is None:
            return "", "", "", "", False, None
        best = advice.best
        pick = picks[best]
        name = LETTERS[best]
        notes = {index: [raised] for index, other in enumerate(picks) if (raised := self._raised(other))}
        unique = unique_notes(self.steps, self.well.side, self.well.outlook, [other.offer for other in picks],
                              self.language) if len(picks) == SHOWN else ()
        tip = well_tip(advice, picks, self.well.outlook, LETTERS, self.language, guessed=self.guessed, notes=notes,
                       unique=unique)
        behind = (tip.title, tip.body)
        if len(picks) == 1:
            return tip.head, tip.chip, tip.line, "", False, behind
        known = [index for index, other in enumerate(picks) if other.offer in self.estimates]
        if advice.by_listings and pick.estimate is not None:
            others = [self._other_worth(LETTERS[index], picks[index].estimate) for index in known if index != best]
            joined = self._join(others)
            text = f"{joined[0].upper()}{joined[1:]}." if joined else ""
            if pick.estimate.level == "unsure":
                text += self.text(f" Für {name} gibt es aber nur wenige vergleichbare Angebote.",
                                  f" There are only a few comparable listings for {name}, though.")
            # The listings decided: no chip of the item's make-up beside the price, its facts behind the i.
            title = self.text(f"Warum {name}?", f"Why {name}?")
            lead = self.text(f"Die Schätzung nach vergleichbaren Angeboten nennt {name} am höchsten.",
                             f"The estimate from comparable listings puts {name} highest.")
            return name, "", text.strip(), f"≈ {self._range_text(pick.estimate)}", True, (title, f"{lead}\n\n"
                                                                                            f"{tip.body}".strip())
        line = tip.line
        if known:
            line = self.text("Für keine Option gibt es vergleichbare Angebote.", "No option has comparable listings.")
        # A made-up item: its header already says how the prices come (Fabi's screenshot, 18.12.2026: twice).
        return (tip.head, tip.chip, line, self.text("vermutlich", "likely") if advice.clear else "", advice.clear,
                behind)

    def _other_worth(self, letter, found):
        """"mit A etwa 20–25 Erhabene", "für C keine Angebote": what another offer brings, for the tip's sentence."""
        if found is None:
            return self.text(f"für {letter} keine Angebote", f"no listings for {letter}")
        return self.text(f"mit {letter} etwa {self._range_text(found)}", f"with {letter} about {self._range_text(found)}")

    def _raised(self, pick):
        """"hebt den Ausweichwert von 155 auf etwa 186": the total the offer raises on the item, where the Verdict
        counts one (not for a made-up item)."""
        if pick.upgrade is None or not pick.upgrade.changes or self.guessed:
            return ""
        key, before, after = pick.upgrade.changes[0]
        name = TOTAL_NAMES[key][self.language != "de"]
        article = ARTICLES.get(name, "")
        return self.text(f"hebt {article} {name} von {self._number(before)} auf etwa "
                         f"{self._number(after)}".replace("  ", " "),
                         f"raises {name} from {self._number(before)} to about {self._number(after)}")

    def _join(self, parts):
        if len(parts) < 2:
            return "".join(parts)
        return ", ".join(parts[:-1]) + self.text(" und ", " and ") + parts[-1]

    # ---- the pool

    def _draw_pool_bar(self):
        """The pool's fold: its caption with the number of modifiers, what the % means while it is open."""
        bar = self.pool_bar
        for child in bar.winfo_children():
            child.destroy()
        if self.well is None or not self.well.outlook:
            self.pool_box.pack_forget()
            self._draw_more()
            return
        count = len(self.well.outlook)
        caption = self.text(f"Mögliche Mods ({count})", f"Possible modifiers ({count})")
        button = tk.Label(bar, text=f"{caption}  {'▾' if self.pool_open else '▸'}", bg=self.panel,
                          fg=self.colors.text, bd=0, cursor="hand2",
                          font=(self.family, self.pt(self.FOLD_POINTS), "bold"))
        button.pack(side="left")
        button.bind("<Button-1>", lambda _: self._toggle_pool())
        if not self.pool_open:
            note = self.text("nach Gruppen", "by kind")
        elif self._unique_pool():
            # The client keeps only 0 or 1 as weights: how often each comes is not known (tools/import_well_uniques.py).
            note = self.text("Wie oft ein Mod kommt, verrät der Client nicht", "The client does not say how often each "
                                                                              "comes")
        else:
            note = self.text("% = Chance, unter den 3 Angeboten zu sein", "% = chance to be among the 3 offers")
        # Beside the title as far as it fits, else in two lines (German at 130 % cut it off).
        label = self._label(bar, note, color=self.colors.muted, points=self.FOLD_NOTE_POINTS)
        label.configure(anchor="e", justify="right")
        label.pack(side="left", fill="x", expand=True, padx=(self.px(10), 0))
        self._wrap(label)
        if self.pool_open:
            self.pool_box.pack(fill="x", after=self.pool_bar)
        else:
            self.pool_box.pack_forget()
        self._draw_more()

    def _toggle_breach(self):
        """A pink hidden modifier: the Breach desecration's own modifiers join the pool, or leave it again. The
        offers already entered stay where the new pool has them."""
        kept = list(self.well.offers) if self.well else []
        self.breach = not self.breach
        self._prepare_well()
        for offer in kept:
            self.well.add(offer.group, offer.tier, tier_id=offer.tier_id)
        switch = self.breach_switch
        if switch is not None and switch.winfo_exists():
            mark = "☑" if self.breach else "☐"
            switch.configure(text=f"{mark} {self.text('rosa (Breach)', 'pink (Breach)')}",
                             fg=BREACH_COLOR if self.breach else self.colors.muted)
        for child in self.pool_box.winfo_children():
            child.destroy()
        self._compose_pool(self.pool_box)
        self._well_changed()

    def _toggle_pool(self):
        self.pool_open = not self.pool_open
        if self.pool_open and not self.pool_built:
            self._build_pool(self.pool_box)
        self._draw_pool_bar()
        self._fit_to_content()

    def _compose_pool(self, parent):
        """The pool is built once it shows: each search of the estimate builds the window anew, its pool folded."""
        # The pool shows in sections of POOL_SECTIONS, folded until opened (Fabi, 18.12.2026: the groups first, not
        # the flat list); "the likeliest only" lists the POOL_ROWS likeliest instead. {key: header}, open keys.
        self.pool_rows, self.pool_states, self.pool_built, self.pool_all = [], {}, False, True
        self.pool_headers, self.pool_sections_open = {}, set()
        if self.pool_open:
            self._build_pool(parent)

    def _build_pool(self, parent):
        px, colors = self.px, self.colors
        self.pool_built = True
        if self.well is None or not self.well.outlook:
            return
        search = tk.Frame(parent, bg=self.panel)
        search.pack(fill="x", pady=(px(6), px(2)))
        self._label(search, self.text("Mod suchen", "Find a modifier"), color=colors.muted,
                    points=9).pack(side="left", padx=(0, px(6)))
        self.pool_query = tk.StringVar(self.window)
        self.pool_field = self._entry(search, self.pool_query, width=28)
        self.pool_field.pack(side="left", fill="x", expand=True)
        self.pool_list = tk.Frame(parent, bg=self.panel)
        self.pool_list.pack(fill="x")
        self.pool_more = tk.Label(parent, text="", bg=self.panel, fg=self.colors.text, bd=0, anchor="w", cursor="hand2",
                                  font=(self.family, self.pt(9), "bold"))
        self.pool_more.bind("<Button-1>", lambda _: self._show_all_pool(not self.pool_all))
        self._watch(self.pool_query, lambda *_: self._show_pool_rows())
        self._show_pool_rows()

    def _show_pool_rows(self):
        """The likeliest modifiers, every one in sections on request, or those the typed words find."""
        px = self.px
        words = self.pool_query.get().casefold().split()
        found = [entry for entry in self.well.outlook
                 if all(word in entry["search"] + (" begehrt sought after desirable" if entry.get("desirable") else "")
                        for word in words)]
        for state in self.pool_rows:
            state.line.pack_forget()
        for header in self.pool_headers.values():
            header.frame.pack_forget()
        if words or not self.pool_all:
            shown = found if words else found[:POOL_ROWS]
            for entry in shown:
                self._pool_state(entry).line.pack(fill="x", pady=(px(5), 0))
            more = None if words or len(found) <= len(shown) else self.text(
                f"Alle {len(found)} Mods nach Gruppen zeigen  ▾", f"Show all {len(found)} modifiers by kind  ▾")
        else:
            sections = {}
            for entry in found:
                sections.setdefault(pool_section(entry), []).append(entry)
            order = [key for key, *_ in POOL_SECTIONS]
            # The section with the likeliest modifier first.
            for key in sorted(sections, key=lambda key: (sections[key][0]["chance"] is None,
                                                         -(sections[key][0]["chance"] or 0), order.index(key))):
                header = self._pool_header(key, sections[key])
                header.frame.pack(fill="x", pady=(px(8), 0))
                if key in self.pool_sections_open:
                    for entry in sections[key]:
                        self._pool_state(entry).line.pack(fill="x", pady=(px(5), 0), padx=(px(12), 0))
            # A unique's pool has no weights to rank by (Heart of the Well): its first rows are the first by name.
            more = (self.text(f"Nur die ersten {POOL_ROWS} zeigen  ▴", f"Show the first {POOL_ROWS} only  ▴")
                    if self._unique_pool() else
                    self.text(f"Nur die {POOL_ROWS} wahrscheinlichsten zeigen  ▴",
                              f"Show the {POOL_ROWS} likeliest only  ▴"))
        if more:
            self.pool_more.configure(text=more)
            self.pool_more.pack(fill="x", pady=(px(8), 0))
        else:
            self.pool_more.pack_forget()

    def _pool_header(self, key, entries):
        """The folded caption of one section: its name, how many modifiers it holds and the likeliest one's chance."""
        header = self.pool_headers.get(key)
        if header is None:
            px, colors = self.px, self.colors
            names = next(names for known, *names in POOL_SECTIONS if known == key)
            frame = tk.Frame(self.pool_list, bg=self.panel, cursor="hand2")
            caption = tk.Label(frame, text="", bg=self.panel, fg=colors.text, bd=0, cursor="hand2",
                               font=(self.family, self.pt(10), "bold"))
            caption.pack(side="left")
            detail = tk.Label(frame, text="", bg=self.panel, fg=colors.muted, bd=0, cursor="hand2",
                              font=(self.family, self.pt(9)))
            detail.pack(side="left", padx=(px(6), 0))
            for widget in (frame, caption, detail):
                widget.bind("<Button-1>", lambda _, key=key: self._toggle_section(key))
            header = self.pool_headers[key] = SimpleNamespace(frame=frame, caption=caption, detail=detail,
                                                              name=self.terms(*names))
        opened = key in self.pool_sections_open
        header.caption.configure(text=f"{'▾' if opened else '▸'}  {header.name}")
        count = len(entries)
        parts = [self.text(f"{count} Mod{'s' if count > 1 else ''}", f"{count} modifier{'s' if count > 1 else ''}")]
        chance = entries[0]["chance"]
        if chance is not None:
            share = "<1" if chance < .005 else f"{chance * 100:.0f}"
            parts.append(self.text(f"bis {share} %", f"up to {share}%"))
        header.detail.configure(text=" · ".join(parts))
        return header

    def _toggle_section(self, key):
        self.pool_sections_open ^= {key}
        self._show_pool_rows()
        self._fit_to_content()

    def _show_all_pool(self, every=True):
        self.pool_all = every
        self._show_pool_rows()
        self._fit_to_content()

    def _pool_state(self, entry):
        state = self.pool_states.get(entry["group"])
        if state is None:
            state = self.pool_states[entry["group"]] = self._pool_row(self.pool_list, entry)
            self.pool_rows.append(state)
            self._mark_pool_row(state)
        return state

    def _pool_row(self, parent, entry):
        """One modifier of the pool: the whole row opens its tiers, a click on a tier enters it as an offer."""
        px, colors = self.px, self.colors
        line = tk.Frame(parent, bg=self.panel, cursor="hand2")
        line.columnconfigure(1, weight=1)
        chance = entry["chance"]
        share = "?" if chance is None else "<1" if chance < .005 else f"{chance * 100:.0f}"
        unit = "" if chance is None else " %" if self.language != "en" else "%"
        percent = tk.Label(line, text=share + unit, anchor="w", bg=self.panel, fg=colors.muted, bd=0, width=5,
                           font=(self.family, self.pt(9), "bold"), cursor="hand2")
        percent.grid(row=0, column=0, sticky="nw")
        title = tk.Label(line, text=bare(shorten(entry["label"])), anchor="w", justify="left", bg=self.panel,
                         fg=colors.text, bd=0,
                         font=(self.family, self.pt(10)), cursor="hand2")
        title.grid(row=0, column=1, sticky="ew", padx=(px(4), 0))
        self._wrap(title)
        folded = tk.Frame(line, bg=self.panel, cursor="hand2")
        folded.grid(row=1, column=1, sticky="ew", padx=(px(4), 0))
        best, value, count, weakest = tier_summary(entry)
        parts = [("▸", colors.muted, False)]
        if entry.get("breach"):
            parts.append((self.text("rosa (Breach) ·", "pink (Breach) ·"), BREACH_COLOR, True))
        if entry.get("desirable"):
            parts.append((self.text("begehrt ·", "sought after ·"), CHIP_TEAL, False))
        parts += [(self.text("beste Stufe", "best tier"), colors.muted, False),
                  (f"{best} {value}".rstrip(), self._calm(entry["tiers"][0]["t"]), True)]
        if count > 1:
            parts.append((self.text(f"· {count} Stufen bis {weakest}", f"· {count} tiers down to {weakest}"),
                          colors.muted, False))
        labels = []
        for text, color, bold in parts:
            label = tk.Label(folded, text=text, bg=self.panel, fg=color, bd=0, cursor="hand2",
                             font=(self.family, self.pt(9), "bold" if bold else "normal"))
            label.pack(side="left", padx=(0, px(4)))
            labels.append(label)
        tag = tk.Label(folded, text="", bg=self.panel, fg=WELL_COLOR, bd=0, font=(self.family, self.pt(9), "bold"))
        state = SimpleNamespace(entry=entry, line=line, caret=labels[0], tag=tag, folded=folded, tier=None,
                                tier_id=None, every=False, rows=[], hint=None, drawn=None)
        add = Pill(line, "+", lambda: self._take_tier(state), looks=self.looks, tone="plain", size=9, padx=8,
                   pady=1, ground=self.panel)
        add.grid(row=0, column=2, rowspan=2, sticky="ne", padx=(px(6), 0))
        state.add = add
        state.table = tk.Frame(line, bg=self.panel)
        state.hint = tk.Label(line, text="", bg=self.panel, fg=WELL_COLOR, bd=0, anchor="w",
                              font=(self.family, self.pt(9)))
        for widget in (line, percent, title, folded, *labels):
            widget.bind("<Button-1>", lambda _: self._toggle_tiers(state))
        return state

    def _toggle_tiers(self, state, shown=None):
        shown = not state.table.winfo_manager() if shown is None else shown
        if shown:
            # The table stays built while the window lives: opening it again only marks the picked tier.
            if state.drawn != state.every:
                self._draw_tiers(state)
            else:
                self._mark_tiers(state)
            px = self.px
            state.table.grid(row=2, column=0, columnspan=3, sticky="ew", padx=(px(30), 0), pady=(px(4), px(2)))
            state.caret.configure(text="▾")
        else:
            state.table.grid_forget()
            state.hint.grid_forget()
            state.caret.configure(text="▸")

    def _draw_tiers(self, state):
        """The tier table of one modifier: a click on a tier enters the modifier at that tier. A tier picked first and
        "+" after left it open whether the tick had taken it over already (Fabi, 18.12.2026)."""
        table = state.table
        for child in table.winfo_children():
            child.destroy()
        px, colors = self.px, self.colors
        text = self.theme.text
        dim = mix_color(self.panel, text, .34)
        widths = (7, 13, 14 if self.language != "de" else 19)  # "ab Gegenstandsstufe"
        tk.Label(table, text=self.terms("Klick auf die Stufe, die der Brunnen zeigt: Sie wird eingetragen.",
                                        "Klick auf die Stufe, die der Well of Souls zeigt: Sie wird eingetragen.",
                                        "Click the tier the well shows: it is entered."),
                 bg=self.panel, fg=WELL_COLOR, bd=0, anchor="w", font=(self.family, self.pt(9))).pack(fill="x",
                                                                                           pady=(0, px(3)))
        head = tk.Frame(table, bg=self.panel)
        head.pack(fill="x")
        tk.Frame(head, bg=self.panel, width=px(3)).pack(side="left", fill="y")
        for label, width in zip((self.text("Stufe", "Tier"), self.text("Wert", "Value"),
                                 self.text("ab Gegenstandsstufe", "From item level"), self.text("Anteil", "Share")),
                                (*widths, 0)):
            tk.Label(head, text=label, bg=self.panel, fg=colors.muted, bd=0, anchor="w", width=width or None,
                     font=(self.family, self.pt(9))).pack(side="left", padx=(px(6), 0))
        tk.Frame(table, bg=mix_color(self.panel, text, .16), height=1).pack(fill="x", pady=(px(2), 0))
        state.rows, state.drawn = [], state.every
        for row in tier_table(state.entry, every=state.every):
            locked = row["locked"]
            grouped = len(row["tiers"]) > 1 and not locked
            # One modifier can have two tiers of one number (two families of the same wording): the id tells them apart.
            ident = row["tiers"][0].get("id") if not grouped else None
            picked = not locked and not grouped and (ident == state.tier_id if state.tier_id else row["t"] == state.tier)
            ground = mix_color(self.panel, WELL_COLOR, .16) if picked else self.panel
            frame = tk.Frame(table, bg=ground, cursor="" if locked else "hand2")
            frame.pack(fill="x")
            color = self._calm(row["t"])
            tk.Frame(frame, bg=mix_color(self.panel, text, .2) if locked else color, width=px(3)).pack(
                side="left", fill="y")
            share = ("–" if row["share"] is None and locked else "?" if row["share"] is None
                     else self._share(row["share"]))
            level = f"{row['ilvl']} · {self.text('zu hoch', 'too high')}" if locked else row["ilvl"]
            cells = []
            for value, width, bold in ((row["label"], widths[0], not locked), (row["value"], widths[1], False),
                                       (level, widths[2], False), (share, 0, False)):
                style = "overstrike" if locked else "bold" if bold else "normal"
                cell = tk.Label(frame, text=value, bg=ground, fg=dim if locked else (color if bold else text), bd=0,
                                anchor="w", width=width or None, font=(self.family, self.pt(9), style),
                                cursor="" if locked else "hand2")
                cell.pack(side="left", padx=(px(6), 0), pady=px(3))
                cells.append(cell)
            check = tk.Label(frame, text="✓", bg=ground, fg=STATUS_TONES["ok"], bd=0,
                             font=(self.family, self.pt(9), "bold"))
            if picked:
                check.pack(side="right", padx=(0, px(6)))
            state.rows.append(SimpleNamespace(row=row, frame=frame, cells=cells, check=check, ident=ident,
                                              locked=locked, grouped=grouped))
            if locked:
                continue
            for widget in (frame, *frame.winfo_children()):
                if grouped:
                    widget.bind("<Button-1>", lambda _: self._every_tier(state))
                else:
                    widget.bind("<Button-1>", lambda _, tier=row["t"], ident=ident: self._pick_tier(
                        state, tier, take=True, tier_id=ident))

    def _mark_tiers(self, state):
        """The picked tier highlighted in place: rebuilding the table cost a click a quarter of a second."""
        for item in state.rows:
            if not item.frame.winfo_exists():
                return
            picked = (not item.locked and not item.grouped
                      and (item.ident == state.tier_id if state.tier_id else item.row["t"] == state.tier))
            ground = mix_color(self.panel, WELL_COLOR, .16) if picked else self.panel
            for widget in (item.frame, *item.cells, item.check):
                widget.configure(bg=ground)
            if picked and not item.check.winfo_manager():
                item.check.pack(side="right", padx=(0, self.px(6)))
            elif not picked and item.check.winfo_manager():
                item.check.pack_forget()

    def _every_tier(self, state):
        state.every = True
        self._draw_tiers(state)

    def _pick_tier(self, state, tier, *, take=False, tier_id=None):
        state.tier, state.tier_id = tier, tier_id
        state.hint.grid_forget()
        self._mark_tiers(state)
        self._mark_pool_row(state)
        if take:
            self._take_tier(state)

    def _take_tier(self, state):
        """+ enters the modifier as one of the offers: at its only reachable tier, else at the tier picked; without
        one it opens the table, whose click enters the tier."""
        if self.estimate is not None or self.well is None:
            return
        if state.tier is None:
            reachable = [row for row in tier_table(state.entry, every=True) if not row["locked"]]
            if len(reachable) == 1:
                state.tier, state.tier_id = reachable[0]["t"], reachable[0]["tiers"][0].get("id")
            else:
                self._toggle_tiers(state, shown=True)
                self._pool_hint(state, self.terms(
                    "Welche Stufe zeigt der Brunnen? Ein Klick auf sie trägt den Mod ein.",
                    "Welche Stufe zeigt der Well of Souls? Ein Klick auf sie trägt den Mod ein.",
                    "Which tier does the well show? A click on it enters the modifier."))
                return
        offer = self.well.add(state.entry["group"], state.tier, tier_id=state.tier_id)
        if offer is None:
            # Not entered: no tick may say otherwise.
            state.tier = state.tier_id = None
            self._mark_tiers(state)
            self._pool_hint(state, self.text("Schon 3 Mods eingetragen: entferne erst einen.",
                                             "3 modifiers are entered already: remove one first."))
            return
        self._toggle_tiers(state, shown=False)
        self._well_changed()

    def _pool_hint(self, state, text):
        state.hint.configure(text=text)
        state.hint.grid(row=3, column=1, columnspan=2, sticky="w", padx=(self.px(4), 0), pady=(self.px(2), 0))

    def _mark_pool_row(self, state):
        """A modifier already entered shows its letter and tier, its + a tick."""
        if not state.add.winfo_exists():
            return
        chosen = next(((index, offer) for index, offer in enumerate(self.well.offers)
                       if offer.group == state.entry["group"]), None) if self.well else None
        state.add.button.configure(text="✓" if chosen else "+")
        if chosen is None:
            state.tag.pack_forget()
        else:
            index, offer = chosen
            state.tag.configure(text=self.text(f"· eingetragen als Option {LETTERS[index]}, T{offer.tier}",
                                               f"· entered as option {LETTERS[index]}, T{offer.tier}"))
            state.tag.pack(side="left")

    # ---- the estimate: each offer searched as the item would be with it

    def _estimate(self):
        if self.estimate is not None or self.request_job is not None or not self.picks or self.guessed:
            return
        if not getattr(self.app, "website_enabled", True):
            self.estimate_error = self.text("Die Preise brauchen die Website-Inhalte (Optionen).",
                                            "The prices need website content (settings).")
            self._draw_advice()
            self._draw_estimate_button()
            return
        queue = [pick for pick in self.picks if pick.upgrade is not None and pick.offer not in self.estimates]
        if not queue:
            return
        original = SimpleNamespace(raw=self.raw, gear=self.gear, listing=self.listing, card=self.card,
                                   offers=list(self.offers), rates=self.offer_rates, searched=self.searched,
                                   selection=self.selected_modifiers(), tolerance=self._tolerance_now())
        self.estimate = SimpleNamespace(queue=queue, current=None, original=original, total=len(queue), error="")
        self.estimate_error = ""
        self._estimate_next()

    def _estimate_next(self):
        run = self.estimate
        if run is None or not self.window.winfo_exists():
            return
        if not run.queue:
            self._estimate_done()
            return
        pick = run.queue.pop(0)
        gear = self._copied_gear(pick.upgrade.raw)
        listing = trade_item(gear) if gear else None
        if listing is None:
            self.estimates[pick.offer] = None
            self._estimate_next()
            return
        run.current = pick
        self._swap_item(pick.upgrade.raw, gear, listing, {}, run.original.tolerance)
        self._search_offers(reason=f"Brunnen-Schätzung Option {LETTERS[self.picks.index(pick)]}"
                            if pick in self.picks else "Brunnen-Schätzung")
        if self.estimate is run and self.request_job is None:
            # The search did not start (league, website, filters): its message says why.
            run.error = self.message.cget("text") or self.text("Die Suche konnte nicht starten.",
                                                                "The search could not start.")
            self._estimate_done()

    def _publish_offers(self, page, levels=({}, {}), status="securable"):
        published = super()._publish_offers(page, levels, status)
        run = self.estimate
        if run is not None and run.current is not None:
            self.estimates[run.current.offer] = self.assessment
            self.estimate_rates = self.offer_rates or self.estimate_rates
            run.current = None
            self.window.after_idle(self._estimate_next)
        return published

    def _offer_error(self, code, wait=None):
        super()._offer_error(code, wait)
        run = self.estimate
        if run is not None:
            run.error = self.message.cget("text")
            self._estimate_done()

    def _estimate_done(self):
        """Back to the item as copied, with the listings it had: no request."""
        run, self.estimate = self.estimate, None
        if run is None:
            return
        self.estimate_error = run.error
        original = run.original
        self._swap_item(original.raw, original.gear, original.listing, original.selection, original.tolerance)
        self.offer_rates = original.rates
        for offer, gear, card in original.offers:
            self.seen_offers.add(offer.id)
            self.offers.append((offer, gear, card))
            self._draw_offer(offer, gear, card, "securable")
        if original.offers:
            self.searched = True
            self.answered = self.generation
        self._status("")
        self._offers_changed()
        self._draw_well()


CHIP_TEAL = "#8bc7c4"


# An English item with a hidden desecrated prefix, as the game copies it at the Well of Souls; the German one is
# poe2_item_actions_ui.WARM_GERMAN_ITEM (a hidden suffix).
WARM_VEILED_ITEM = """Item Class: Rings
Rarity: Rare
Doom Spiral
Gold Ring
--------
Requires: Level 60
--------
Item Level: 80
--------
+12% to Rarity of Items found (implicit)
--------
Desecrated Prefix
+32% to Lightning Resistance
+28% to Cold Resistance"""


def warm_well(language):
    """Read what the Well of Souls helper reads the first time it opens, ahead of the first visit, as
    warm_item_check does for the price check (L262, night run 22.12.2026: after that warm-up the first helper still
    took 184 ms to open, each one after it 94 ms). Importing this module brings in the price views the helper builds
    on; an item's steps and the pool of each hidden side are its own tables. Touches no widget: it may run off the
    Tk thread."""
    import poe2_price_recipes  # noqa: F401 - the Verdict's suggestions, read when it first draws
    from poe2_item_actions_ui import WARM_GERMAN_ITEM, TradeDialog

    for raw in (WARM_GERMAN_ITEM, WARM_VEILED_ITEM):
        gear = TradeDialog._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if listing is None:
            continue
        steps = well_steps(listing)
        breach_possible(listing)
        for side in steps.hidden:
            WellChoices(side, well_pool(listing, side, language))
