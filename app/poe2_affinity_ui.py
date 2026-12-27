"""Pop-up: build your own Pale Sovereign's Demand and search it on the Trade.

Fabi's choice of 19.12.2026 (L135): three big tabs, as the item filter's window has them. Against the flood of 59 chips
each tab took one of the drafts of 20.12.2026 (Doku/Entwurf-Runenbuch-Sovereign; Fabi: "Suchen bekommt A, frei wählen
bekommt B und nach Ausrüstung bekommt C"):
  Frei wählen      B: three finished jewels with their price to start from, a click sets them; the open place then
                   shows only the affinities with the same tag ("Alle 59 zeigen" brings the rest), its bonuses below
  Nach Ausrüstung  C: step 1 the tag the own gear carries, in four groups; step 2 per tier only that tag's affinities
                   (never more than 6 Moderate), each with the bonus that tells it apart
  Suchen           A: every place a dropdown (▾); below, the open place's list with a filter over name, tag and bonus,
                   by tag, about a dozen lines and the rest by scrolling
Every tab sets the same three places. The footer shows the price of that choice, the number in bold text colour with
the currency's picture behind it (Brunnen der Seelen, round 3), and opens the Trade search.

The lexicon card of the jewel opens it ("Selbst zusammenstellen", an affinity chip). Data: app/poe2_affinities.json;
the Trade lists every affinity as a stat of its own, searched without a value (poe2_affinities.search_payload).
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import font as tkfont
import webbrowser

from poe2_affinities import (TIER_WORDS, AffinityPrices, affinity_data, affinity_rows, effect_line, matches,
                             search_payload, short_name, tag_label, unique_affinities)
from poe2_build_art import item_art_ref
from poe2_hud_icons import hud_icon
from poe2_item_filter_ui import _Looks
from poe2_language import display_label
from poe2_overlay_controls import watch
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon, pill_image

JEWEL = "Pale Sovereign's Demand"
WIDTH = 460  # logical pixels, as the item filter's pop-up
PRICE_DELAY = 700  # ms after the last change before the price is asked
PRICE_POLL = 400
PRICE_ICON = 22
EXAMPLE_ICON = 18
LIST_LINES = 13  # lines the open list of "Suchen" shows (draft A: "gut ein Dutzend"), the rest by scrolling
TABS = ("pick", "gear", "search")
WHEEL = ("<MouseWheel>", "<Button-4>", "<Button-5>")
ALL = "*all"  # the key of the pill "Alle 59 zeigen" among the affinity chips
# Draft B: finished jewels to start from; their prices are asked with the pop-up's and hold an hour as every price.
EXAMPLES = (("Energy Shield", ("Moderate Aegis Affinity", "Greater Aegis Affinity")),
            ("Minion", ("Moderate Horde Affinity", "Greater Leadership Affinity")),
            ("Life", ("Moderate Vitae Affinity", "Greater Vitae Affinity")))
# Draft C: the tags in four groups. They only sort the tags; one new in the data goes into the last group.
GEAR_GROUPS = (("defence", ("Life", "Mana", "Armour", "Evasion", "Energy Shield")),
               ("damage", ("Fire", "Cold", "Lightning", "Chaos", "Physical")),
               ("style", ("Attack", "Caster", "Minion", "Critical", "Speed")),
               ("more", ("Resistance", "Aura", "Ailment", "Curse")))
TEXT = {
    # The function in the brand line on top (Fabi, 20.12.2026); affinities are a game word, English in hybrid.
    "brand": ("Affinitäten", "Affinities", "Affinities"),
    "tab_pick": ("Frei wählen", "Frei wählen", "Pick"),
    "tab_gear": ("Nach Ausrüstung", "Nach Ausrüstung", "By gear"),
    "tab_search": ("Suchen", "Suchen", "Search"),
    "jewel": ("Juwel", "Jewel", "Jewel"),
    "any": ("Beliebig", "Beliebig", "Any"),
    "examples": ("Beispiele zum Start", "Beispiele zum Start", "Examples to start from"),
    "same": ("{tier} für Items mit {tag}", "{tier} für Items mit {tag}", "{tier} for items with {tag}"),
    "same_more": ("Weitere {tier} für Items mit {tag}", "Weitere {tier} für Items mit {tag}",
                  "More {tier} for items with {tag}"),
    "own": ("{tier} selbst wählen", "{tier} selbst wählen", "Pick {tier} yourself"),
    "all": ("Alle {n} zeigen  ›", "Alle {n} zeigen  ›", "Show all {n}  ›"),
    "fewer": ("Weniger zeigen", "Weniger zeigen", "Show fewer"),
    "gear": ("Was trägt deine Ausrüstung?", "Was trägt dein Gear?", "What does your gear carry?"),
    "gear_done": ("Ausrüstung", "Gear", "Gear"),
    "change": ("ändern", "ändern", "change"),
    "step2": ("Affinitäten für Items mit {tag}", "Affinitäten für Items mit {tag}", "Affinities for items with {tag}"),
    "one": ("1 passt", "1 passt", "1 fits"),
    "many": ("{n} zur Wahl", "{n} zur Wahl", "{n} to choose"),
    "maybe": ("nicht auf jedem Juwel", "nicht auf jedem Jewel", "not on every jewel"),
    "group_defence": ("Verteidigung", "Defences", "Defences"),
    "group_damage": ("Schaden", "Damage", "Damage"),
    "group_style": ("Spielweise", "Spielweise", "Play style"),
    "group_more": ("Mehr", "Mehr", "More"),
    "items": ("Items mit {tag}", "Items mit {tag}", "Items with {tag}"),
    "filter": ("Filtern: Name, Tag oder Bonus", "Filtern: Name, Tag oder Bonus", "Filter: name, tag or bonus"),
    "nothing": ("Keine Affinität passt", "Keine Affinität passt", "No affinity matches"),
    "price": ("Preis", "Preis", "Price"),
    "no_listing": ("kein Angebot", "kein Angebot", "no listing"),
    "no_price": ("kein Preis", "kein Preis", "no price"),
    "trade": ("Auf Trade suchen", "Auf Trade suchen", "Search on trade"),
}


def say(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def tag_word(tag, language):
    """A tag in the shown language: the German client keyword in German, the English one in Hybrid and English."""
    return tag_label({"tag": tag}, language)


def example_sets():
    """((tag, affinities), …) of the examples to start from (draft B) that the data has, in their order."""
    by_name = {row["name"]: row for row in affinity_rows()}
    found = []
    for tag, names in EXAMPLES:
        rows = tuple(by_name.get(name) for name in names)
        if all(rows):
            found.append((tag, rows))
    return tuple(found)


def gear_groups():
    """((group, tags), …): the data's tags in the four groups of draft C; a tag the groups lack goes into the last."""
    tags = list(affinity_data().get("tags", {}))
    groups = [(key, [tag for tag in members if tag in tags]) for key, members in GEAR_GROUPS]
    grouped = {tag for _, members in groups for tag in members}
    groups[-1][1].extend(tag for tag in tags if tag not in grouped)
    return tuple((key, tuple(members)) for key, members in groups if members)


def distinct_line(row, siblings, language):
    """The first bonus of the affinity that no other one of its tag and tier has: what tells it apart (draft C)."""
    others = {effect["en"] for sibling in siblings if sibling is not row for effect in sibling["effects"]}
    effect = next((effect for effect in row["effects"] if effect["en"] not in others), row["effects"][0])
    return effect_line(effect, language)


def jewel_names(name, language):
    """(title, "Diamant · Juwel") of the unique in the HUD's language: German client names in German, else English."""
    base = affinity_data().get("uniques", {}).get(name, {}).get("base", "")
    title, base_name = name, base
    if language == "de":
        try:
            from poe2_lexicon import base_items, catalogue

            record = next((row for row in catalogue()["items"]
                           if row.get("kind") == "unique" and row.get("name") == name), {})
            title = record.get("de") or name
            base_name = base_items().get(base, {}).get("de") or base
        except Exception:  # noqa: BLE001 - the English names stand in
            logging.debug("Affinitäten: deutsche Namen fehlen.", exc_info=True)
    return title, " · ".join(part for part in (base_name, say("jewel", language)) if part)


def prices_of(app):
    """The app's one AffinityPrices, made on first use."""
    found = getattr(app, "affinity_prices", None)
    if found is None:
        found = AffinityPrices()
        app.affinity_prices = found
    return found


def trade_rates(app):
    """(league, rates) of the price check's Trade league: the currency prices, as the Runebook reads them."""
    from poe2_device_strip import trade_league
    from poe2_market import market_exchange_rates

    league = trade_league(app)
    market = getattr(app, "market", None)
    rates = {}
    if market is not None:
        try:
            state = market.get("Currency", online=True, league=league, current=True)
            rates = market_exchange_rates(state.snapshot, league)
        except (OSError, ValueError, AttributeError):
            rates = {}
    return league, rates


class AffinityPopup(_Looks):
    """Beside the HUD: the jewel, three big tabs, the three places, the price and the Trade search."""

    def __init__(self, app, unique=JEWEL, *, choose=None):
        self.app, self.unique = app, unique
        guide = app.current
        self.guide = guide
        self.language = getattr(app, "language", None) or "hybrid"
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.setup_looks(window, guide.theme, family, max(1.0, guide.layout.px(100) / 100))
        window.configure(bg=self.colors.shell)
        tiers = unique_affinities(unique)
        self.tiers = {tier: rows for tier, _, rows in tiers}
        # A tier the jewel grants "(0-1)" times (Greater): not every jewel has one.
        self.maybe = {tier for tier, info, _ in tiers if str(info.get("granted", "1")).startswith("0")}
        self.rows = {row["id"]: row for rows in self.tiers.values() for row in rows}
        self.chosen = dict.fromkeys(self.tiers)
        self.tab = "pick"
        self.open_tier = next(iter(self.tiers), None)
        self.show_all = False  # "Frei wählen": every affinity of the open place, not only those with its tag
        self.tag, self.gear_step = None, 1  # "Nach Ausrüstung": the gear's tag and the step shown
        self.keep = []  # pictures of the drawn widgets
        self.icons = {}  # HUD glyphs, made once per pop-up
        self.price_job = self.poll_job = None
        self.footer_shown = None
        self.example_cards, self.example_prices = {}, {}
        self.list_scroll = self.list_view = self.hits_shown = None
        self.list_rows = {}
        self.query = tk.StringVar(master=window)
        watch(window, self.query, lambda *_: self.fill_results())
        self.entry = self.results = self.placeholder = None
        self.build()
        if choose in self.rows:
            self.choose(choose, toggle=False, ask=False)
        self.refresh()
        self.place()
        self.ask_price()
        window.bind("<Escape>", lambda _event: self.close())
        window.bind("<Destroy>", self._destroyed, add="+")
        for sequence in WHEEL:
            window.bind(sequence, self.wheel, add="+")

    # ---------------------------------------------------------------------------------------- words and state

    def t(self, key, **values):
        return say(key, self.language, **values)

    def chosen_ids(self):
        return [row["trade"] for row in self.chosen.values() if row]

    def choose(self, ident, *, toggle=True, ask=True):
        """Sets the affinity on the place of its tier; chosen again it leaves it (toggle)."""
        row = self.rows.get(ident)
        if row is None:
            return
        tier = row["tier"]
        self.chosen[tier] = None if toggle and self.chosen[tier] is row else row
        self.open_tier = tier
        self.show_all = False
        if ask:
            self.refresh(keep_entry=True)
            self.ask_price()

    def clear_place(self, tier):
        """"Beliebig" in a place's list: the place takes any affinity again."""
        self.chosen[tier] = None
        self.refresh(keep_entry=True)
        self.ask_price()

    def example_on(self, rows):
        """True while the jewel is exactly this example."""
        return ({tier: row["id"] for tier, row in self.chosen.items() if row}
                == {row["tier"]: row["id"] for row in rows})

    def choose_example(self, rows):
        """An example sets its places and frees the others; chosen again, every place is free. The Moderate opens."""
        same = self.example_on(rows)
        for tier in self.chosen:
            self.chosen[tier] = None
        if not same:
            for row in rows:
                if row["tier"] in self.chosen:
                    self.chosen[row["tier"]] = row
        if "moderate" in self.tiers:
            self.open_tier = "moderate"
        self.show_all = False
        self.refresh()
        self.ask_price()

    def show_tab(self, tab):
        self.tab = tab
        self.refresh()
        if tab == "search" and self.entry is not None:
            self.entry.focus_set()
        if tab == "pick":
            self.ask_price()  # the examples' prices

    def open_place(self, tier):
        """A place's tile opens its affinities: on "Frei wählen" those with its tag, on "Suchen" its list."""
        self.open_tier = tier
        self.show_all = False
        if self.tab == "gear":
            self.tab = "pick"
        self.refresh()
        if self.tab == "search" and self.entry is not None:
            self.entry.focus_set()

    def toggle_all(self):
        self.show_all = not self.show_all
        self.refresh()

    def pick_chip(self, key):
        if key == ALL:
            self.toggle_all()
        else:
            self.choose(key)

    def pick_tag(self, tag):
        """Step 1 of "Nach Ausrüstung": the gear's tag; step 2 shows its affinities."""
        self.tag, self.gear_step = tag, 2
        self.refresh()

    def change_gear(self):
        self.gear_step = 1
        self.refresh()

    def tag_of(self, tier):
        """The tag "Frei wählen" shows for a place: of its own affinity, else of the Moderate, else of another."""
        order = sorted(self.chosen, key=lambda name: (name != tier, name != "moderate"))
        return next((self.chosen[name]["tag"] for name in order if self.chosen[name]), None)

    def hit_counts(self):
        """{tier: number of hits} of the filter's words; {} without words."""
        needle = self.query.get().strip()
        if not needle:
            return {}
        return {tier: sum(matches(row, needle, self.language) is not None for row in rows)
                for tier, rows in self.tiers.items()}

    # ---------------------------------------------------------------------------------------- layout

    def build(self):
        px, colors = self.px, self.colors
        self.shell = tk.Frame(self.window, bg=colors.shell)
        self.shell.pack(fill="both", expand=True, padx=px(14), pady=(px(14), px(12)))
        self.head = tk.Frame(self.shell, bg=colors.shell)
        self.head.pack(fill="x")
        self.fill_head()
        self.tabs = tk.Frame(self.shell, bg=colors.shell)
        self.tabs.pack(fill="x", pady=(px(12), 0))
        # Examples and places are packed by arrange(): each tab shows what its draft has.
        self.examples = tk.Frame(self.shell, bg=colors.shell)
        for column in range(len(example_sets())):
            self.examples.columnconfigure(column, weight=1, uniform="examples")
        self.places = tk.Frame(self.shell, bg=colors.shell)
        for column in range(len(self.tiers)):
            self.places.columnconfigure(column, weight=1, uniform="places")
        self.footer = tk.Frame(self.shell, bg=colors.shell)
        self.footer.pack(fill="x", side="bottom", pady=(px(12), 0))
        self.page = tk.Frame(self.shell, bg=colors.shell)
        self.page.pack(fill="both", expand=True, pady=(px(10), 0))

    def arrange(self):
        """The examples only on "Frei wählen"; the places on every tab but "Nach Ausrüstung", whose step 2 ticks
        them itself (draft C)."""
        px = self.px
        self.examples.pack_forget()
        self.places.pack_forget()
        above = self.tabs
        if self.tab == "pick" and example_sets():
            self.examples.pack(fill="x", pady=(px(10), 0), after=above)
            above = self.examples
        if self.tab != "gear":
            self.places.pack(fill="x", pady=(px(10), 0), after=above)

    def refresh(self, *, keep_entry=False):
        self.fill_tabs()
        self.arrange()
        self.fill_examples()
        self.fill_places()
        if keep_entry and self.tab == "search" and self.entry is not None and self.entry.winfo_exists():
            self.fill_results()
        else:
            self.fill_page()
        self.fill_footer()
        self.fit()

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

    def fill_head(self):
        """The jewel like an Atlas map: its picture in the round disc, the name bold, the base below; ✕ at the right."""
        px, colors = self.px, self.colors
        card = self.card(self.head, padx=12, pady=10)
        card.pack(fill="x")
        # The brand on top, the cross beside it: the stream names the tool (Fabi, 20.12.2026).
        top = tk.Frame(card.body, bg=card.body.cget("bg"))
        top.pack(fill="x", pady=(0, px(10)))
        close = self.label(top, "✕", color=colors.muted, points=13, side="right")
        close.configure(cursor="hand2")
        close.bind("<Button-1>", lambda _event: self.close())
        self.close_button = close
        self.brand(top, self.t("brand"), points=12, icon=32, side="left")
        row = tk.Frame(card.body, bg=card.body.cget("bg"))
        row.pack(fill="x")
        art = item_art_ref(self.unique)
        image = disc_icon(self.window, px(52), art=art or None, glyph=None if art else "inventory",
                          color=colors.text)
        self.keep.append(image)
        tk.Label(row, image=image, bg=row.cget("bg"), bd=0).pack(side="left", padx=(0, px(12)))
        words = tk.Frame(row, bg=row.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        title, subtitle = jewel_names(self.unique, self.language)
        self.label(words, title, points=14, weight="bold", fill="x", wrap=WIDTH - 140)
        self.label(words, subtitle, color=colors.muted, points=10, fill="x", pady=(px(2), 0))

    def fill_tabs(self):
        """Three big tabs, as the item filter's window has two."""
        self.clear(self.tabs)
        self.tab_pills = {}
        for tab in TABS:
            pill = self.pill(self.tabs, self.t("tab_" + tab), lambda tab=tab: self.show_tab(tab),
                             tone="selected" if tab == self.tab else "plain", size=11, padx=12, pady=5)
            pill.pack(side="left", padx=(0, self.px(6)))
            self.tab_pills[tab] = pill

    def fill_places(self):
        """The jewel's three places as tiles: the tier above, the chosen affinity bold below (or "Beliebig"); the open
        one stands in the blue of the chosen. On "Suchen" each is a dropdown (▾) and, while the filter has words,
        shows its number of hits as a chip. "Nach Ausrüstung" has none (draft C)."""
        px, colors = self.px, self.colors
        self.clear(self.places)
        self.place_tiles = {}
        listing = self.tab == "search"
        self.hits_shown = self.hit_counts() if listing else None
        if self.tab == "gear":
            return
        selected = self.looks.palette.tones["selected"][0]
        for column, tier in enumerate(self.tiers):
            row = self.chosen[tier]
            lit = tier == self.open_tier
            card = self.card(self.places, fill=selected if lit else colors.card, padx=10, pady=7)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else px(3), 0))
            surface = card.body.cget("bg")
            top = tk.Frame(card.body, bg=surface)
            top.pack(fill="x")
            self.label(top, TIER_WORDS[tier], color=colors.muted, points=10, weight="bold", side="left")
            if self.hits_shown:
                self.chip(top, str(self.hits_shown.get(tier, 0))).pack(side="right")
            line = tk.Frame(card.body, bg=surface)
            line.pack(fill="x")
            name = short_name(row) if row else self.t("any")
            self.label(line, name, color=colors.text if row else colors.muted, points=11,
                       weight="bold" if row else "normal", side="left")
            if listing:
                caret = self.looks.glyph("caret", colors.text if lit else colors.muted)
                tk.Label(line, image=caret, bg=surface, bd=0).pack(side="right")
            self._clickable(card, lambda tier=tier: self.open_place(tier))
            card.surface = surface
            self.place_tiles[tier] = card

    def fill_page(self):
        self.clear(self.page)
        self.entry = self.results = self.list_scroll = None
        getattr(self, "page_" + self.tab)(self.page)

    # ---------------------------------------------------------------------------------------- tab 1: pick freely (B)

    def example_key(self, rows):
        return AffinityPrices.key(self.unique, [row["trade"] for row in rows])

    def fill_examples(self):
        """Draft B, "Beispiele zum Start": three finished jewels as tiles, the tag bold, its affinities below and the
        price of exactly that jewel; a click sets it, the chosen one stands in blue."""
        px, colors = self.px, self.colors
        self.clear(self.examples)
        self.example_cards, self.example_prices = {}, {}
        if self.tab != "pick":
            return
        examples = example_sets()
        self.label(self.examples, self.t("examples"), color=colors.muted, points=10, weight="bold").grid(
            row=0, column=0, columnspan=len(examples), sticky="w", pady=(0, px(4)))
        selected = self.looks.palette.tones["selected"][0]
        # A long name ("Greater Leadership") wraps instead of being cut; the prices stand at the cards' foot in line.
        wrap = (WIDTH - 28 - 4 * (len(examples) - 1)) // max(1, len(examples)) - 22
        for column, (tag, rows) in enumerate(examples):
            card = self.card(self.examples, fill=selected if self.example_on(rows) else colors.card, padx=10, pady=8)
            card.grid(row=1, column=column, sticky="nsew", padx=(0 if column == 0 else px(4), 0))
            if self.online():
                price = tk.Frame(card.body, bg=card.body.cget("bg"))
                price.pack(side="bottom", anchor="w", pady=(px(4), 0))
                self.example_prices[self.example_key(rows)] = [price, False, card]
            self.label(card.body, tag_word(tag, self.language), points=11, weight="bold", wrap=wrap, fill="x")
            for row in rows:
                self.label(card.body, f"{TIER_WORDS[row['tier']]} {short_name(row)}", color=colors.muted, points=10,
                           wrap=wrap, fill="x")
            self._clickable(card, lambda rows=rows: self.choose_example(rows))
            self.example_cards[tag] = card
        self.update_example_prices()

    def update_example_prices(self):
        """Draws an example's price anew only when it changed."""
        for key, entry in self.example_prices.items():
            frame, shown, card = entry
            if not frame.winfo_exists():
                continue
            state = self.price_state(key)
            mark = state[:2] if state else None
            if shown is not False and mark == shown:
                continue
            entry[1] = mark
            self.clear(frame)
            self.price_into(frame, state, points=11, icon=EXAMPLE_ICON)
            for child in frame.winfo_children():
                self._clickable(child, card.invoke)

    def page_pick(self, parent):
        """Draft B: the open place's affinities with the tag of its own or the jewel's other choice as round chips,
        the chosen one in blue, "Alle 59 zeigen" for the rest; its bonuses below. Without a choice yet only the
        pill to show them all: the examples above are the start."""
        px, colors = self.px, self.colors
        tier = self.open_tier
        rows = self.tiers.get(tier, ())
        chosen = self.chosen.get(tier)
        tag = self.tag_of(tier)
        tier_word = TIER_WORDS.get(tier, tier)
        if self.show_all or tag is None:
            shown = rows if self.show_all else ()
            heading = self.t("own", tier=tier_word)
        else:
            shown = [row for row in rows if row["tag"] == tag]
            heading = self.t("same_more" if chosen else "same", tier=tier_word, tag=tag_word(tag, self.language))
        self.label(parent, heading, color=colors.muted, points=10, weight="bold", fill="x", pady=(0, px(4)))
        entries = [(row["id"], short_name(row)) for row in shown]
        if self.show_all:
            entries.append((ALL, self.t("fewer")))
        elif len(shown) < len(rows):
            entries.append((ALL, self.t("all", n=len(rows))))
        chips = []
        self.flow(parent, entries, {chosen["id"]} if chosen else set(), self.pick_chip, width=WIDTH - 28, size=10,
                  into=chips).pack(fill="x")
        self.chips = [(key, pill) for key, pill in chips if key != ALL]
        self.all_pill = dict(chips).get(ALL)
        if chosen:
            self.bonuses(parent, chosen).pack(fill="x", pady=(px(8), 0))

    # ---------------------------------------------------------------------------------------- tab 2: by gear (C)

    def page_gear(self, parent):
        """Draft C, step by step: first the tag the own gear carries, then per tier only its affinities."""
        self.tag_chips, self.gear_tiles, self.change_card = [], {}, None
        if self.tag is None or self.gear_step == 1:
            self.gear_tags(parent)
        else:
            self.gear_chosen_tag(parent)
            self.gear_affinities(parent)

    def step_title(self, parent, number, text, *, done=False):
        px, colors = self.px, self.colors
        line = tk.Frame(parent, bg=parent.cget("bg"))
        line.pack(fill="x")
        self.number_disc(line, number).pack(side="left", padx=(0, px(8)))
        self.label(line, text, color=colors.muted if done else colors.text, points=10 if done else 11, weight="bold",
                   side="left")
        return line

    def gear_tags(self, parent):
        """Step 1: "Was trägt deine Ausrüstung?", the tags as chips in four groups (Abwehr, Schaden, Spielweise,
        Mehr); the last chosen one in blue."""
        px, colors = self.px, self.colors
        card = self.card(parent, padx=12, pady=10)
        card.pack(fill="x")
        self.step_title(card.body, 1, self.t("gear"))
        for group, tags in gear_groups():
            block = tk.Frame(card.body, bg=card.body.cget("bg"))
            block.pack(fill="x", pady=(px(8), 0))
            self.label(block, self.t("group_" + group), color=colors.muted, points=10, weight="bold", fill="x",
                       pady=(0, px(2)))
            entries = [(tag, tag_word(tag, self.language)) for tag in tags]
            self.flow(block, entries, {self.tag} if self.tag else set(), self.pick_tag, width=WIDTH - 60, size=10,
                      into=self.tag_chips).pack(fill="x")

    def gear_chosen_tag(self, parent):
        """Step 1 done: one line with the gear's tag; "ändern" (the whole line) goes back to step 1."""
        px, colors = self.px, self.colors
        card = self.card(parent, padx=12, pady=8)
        card.pack(fill="x")
        line = self.step_title(card.body, 1, self.t("gear_done"), done=True)
        self.label(line, tag_word(self.tag, self.language), points=11, weight="bold", side="left", padx=(px(10), 0))
        self.label(line, self.t("change"), color=colors.muted, points=10, side="right")
        self._clickable(card, self.change_gear)
        self.change_card = card

    def gear_affinities(self, parent):
        """Step 2: per tier the affinities of the gear's tag as tiles to tick (a Moderate tag has at most 6), each
        with the bonus that tells it apart; how many there are as a chip beside the tier. A place's choice with
        another tag stays visible there, its tag as a chip."""
        px, colors = self.px, self.colors
        card = self.card(parent, padx=12, pady=10)
        card.pack(fill="x", pady=(px(8), 0))
        self.step_title(card.body, 2, self.t("step2", tag=tag_word(self.tag, self.language)))
        selected = self.looks.palette.tones["selected"][0]
        for tier, rows in self.tiers.items():
            group = [row for row in rows if row["tag"] == self.tag]
            head = tk.Frame(card.body, bg=card.body.cget("bg"))
            head.pack(fill="x", pady=(px(10), px(3)))
            self.label(head, TIER_WORDS[tier], points=11, weight="bold", side="left")
            if tier in self.maybe:
                note = self.t("maybe")
            else:
                note = self.t("one") if len(group) == 1 else self.t("many", n=len(group))
            self.chip(head, note).pack(side="left", padx=(px(8), 0))
            other = self.chosen[tier]
            for row in group + ([other] if other is not None and other not in group else []):
                on = other is row
                tile = self.card(card.body, fill=selected if on else colors.field, padx=10, pady=6)
                tile.pack(fill="x", pady=px(2))
                top = tk.Frame(tile.body, bg=tile.body.cget("bg"))
                top.pack(fill="x")
                box = self.hud_glyph("checked" if on else "checkbox", 16, colors.accent if on else colors.muted)
                tk.Label(top, image=box, bg=top.cget("bg"), bd=0).pack(side="left", anchor="n", padx=(0, px(8)),
                                                                      pady=(px(3), 0))
                words = tk.Frame(top, bg=top.cget("bg"))
                words.pack(side="left", fill="x", expand=True)
                name = tk.Frame(words, bg=words.cget("bg"))
                name.pack(fill="x")
                self.label(name, short_name(row), points=11, weight="bold", side="left")
                if row["tag"] != self.tag:
                    self.chip(name, tag_label(row, self.language)).pack(side="right")
                siblings = [sibling for sibling in rows if sibling["tag"] == row["tag"]]
                self.label(words, distinct_line(row, siblings, self.language),
                           color=colors.text if on else colors.muted, points=10, wrap=WIDTH - 120, fill="x")
                self._clickable(tile, lambda ident=row["id"]: self.choose(ident))
                self.gear_tiles[row["id"]] = tile

    # ---------------------------------------------------------------------------------------- tab 3: search (A)

    def page_search(self, parent):
        """Draft A: under the places the open place's list with a filter field over name, tag and bonus."""
        px, colors = self.px, self.colors
        box = self.card(parent, padx=8, pady=8)
        box.pack(fill="x")
        field = self.card(box.body, fill=colors.field, padx=10, pady=6)
        field.pack(fill="x", pady=(0, px(6)))
        tk.Label(field.body, image=self.hud_glyph("lookup", 16, colors.muted), bg=field.body.cget("bg"),
                 bd=0).pack(side="left", padx=(0, px(8)))
        self.entry = entry = tk.Entry(field.body, textvariable=self.query, bg=field.body.cget("bg"), fg=colors.text,
                                      insertbackground=colors.text, relief="flat", bd=0, highlightthickness=0,
                                      font=self.font(11))
        entry.pack(side="left", fill="x", expand=True)
        self.placeholder = self.label(field.body, self.t("filter"), color=colors.muted, points=11)
        self.placeholder.bind("<Button-1>", lambda _event: entry.focus_set())
        self.results = tk.Frame(box.body, bg=box.body.cget("bg"))
        self.results.pack(fill="x")
        self.list_view = None
        self.fill_results()

    def list_lines(self):
        """[(kind, value, line)] of the open place's list: "Beliebig" first, then per tag (in the data's order) its
        heading with the count and its affinities. With words in the filter only the hits, each with the bonus that
        matched ("" when name or tag did)."""
        rows = self.tiers.get(self.open_tier, ())
        needle = self.query.get().strip()
        lines = [] if needle else [("any", None, "")]
        for tag in affinity_data().get("tags", {}):
            group = []
            for row in rows:
                if row["tag"] != tag:
                    continue
                line = matches(row, needle, self.language) if needle else ""
                if line is not None:
                    group.append(("row", row, line))
            if group:
                lines.append(("head", (tag, len(group)), ""))
                lines += group
        return lines

    def fill_results(self):
        """The open place's list in a column that scrolls: LIST_LINES lines show, the chosen one among them; a new
        choice keeps the place where the list stood."""
        if self.results is None or not self.results.winfo_exists():
            return
        px, colors = self.px, self.colors
        query = self.query.get()
        if self.placeholder is not None and self.placeholder.winfo_exists():
            if query:
                self.placeholder.place_forget()
            else:
                self.placeholder.place(in_=self.entry, x=0, rely=.5, anchor="w")
        if self.hit_counts() != (self.hits_shown or {}):
            self.fill_places()
        view = (self.open_tier, query.strip())
        top = None
        if self.list_view == view and self.list_scroll is not None and self.list_scroll.canvas.winfo_exists():
            top = self.list_scroll.canvas.yview()[0]
        self.list_view = view
        self.clear(self.results)
        self.list_rows, self.list_scroll = {}, None
        lines = self.list_lines()
        if not any(kind == "row" for kind, _, _ in lines):
            self.label(self.results, self.t("nothing"), color=colors.muted, points=10, fill="x", padx=(px(10), 0),
                       pady=px(4))
            self.fit()
            return
        from poe2_atlas_looks import SlimScroll

        surface = self.results.cget("bg")
        scroll = self.list_scroll = SlimScroll(self.results, surface, px, thumb=mix_color(colors.line, colors.text, .2))
        scroll.frame.pack(fill="x")
        built = [self.list_line(scroll.body, *line) for line in lines]
        self.window.update_idletasks()
        heights = [widget.winfo_reqheight() + pad for widget, pad in built]
        total = sum(heights)
        scroll.canvas.configure(height=sum(heights[:LIST_LINES]), scrollregion=(0, 0, 1, total))
        if top is None:
            chosen = self.chosen.get(self.open_tier)
            at = next((index for index, (kind, value, _) in enumerate(lines)
                       if kind in ("row", "any") and value is chosen), 0)
            start = max(0, min(at - LIST_LINES // 2, len(lines) - LIST_LINES))
            while start > 0 and lines[start][0] != "head":  # the list starts at a tag's heading
                start -= 1
            top = sum(heights[:start]) / total if total else 0.0
        scroll.canvas.yview_moveto(top)
        self.fit()

    def list_line(self, parent, kind, value, line):
        """One line of the open list; (widget, its vertical padding). The chosen line stands in blue with a tick, the
        others light up under the pointer."""
        px, colors = self.px, self.colors
        if kind == "head":
            tag, count = value
            pad = (px(7), px(2))
            widget = self.label(parent, f"{tag_word(tag, self.language)}  ·  {count}", color=colors.muted, points=10,
                                weight="bold", fill="x", padx=(px(10), 0), pady=pad)
            return widget, sum(pad)
        tier = self.open_tier
        on = self.chosen.get(tier) is value
        if on:
            row = self.card(parent, fill=self.looks.palette.tones["selected"][0], padx=10, pady=4)
            body = row.body
        else:
            row = body = tk.Frame(parent, bg=parent.cget("bg"), padx=px(10), pady=px(4))
        row.pack(fill="x", pady=px(1))
        top = tk.Frame(body, bg=body.cget("bg"))
        top.pack(fill="x")
        text = short_name(value) if kind == "row" else self.t("any")
        self.label(top, text, color=colors.text if kind == "row" or on else colors.muted, points=11,
                   weight="bold" if on else "normal", side="left")
        if on:
            tk.Label(top, image=self.hud_glyph("checked", 16, colors.accent), bg=top.cget("bg"), bd=0).pack(
                side="right")
        if line:
            self.label(body, line, color=colors.text if on else colors.muted, points=10, wrap=WIDTH - 90, fill="x")
        if kind == "row":
            self._clickable(row, lambda ident=value["id"]: self.choose(ident, toggle=False))
        else:
            self._clickable(row, lambda: self.clear_place(tier))
        if not on:
            self._hover(row)
        self.list_rows[value["id"] if kind == "row" else "any"] = row
        return row, 2 * px(1)

    def wheel(self, event):
        """The wheel scrolls the open list under the pointer: one binding on the window serves every line."""
        scroll = self.list_scroll
        if scroll is None or not scroll.frame.winfo_exists():
            return None
        name, path = str(event.widget), str(scroll.frame)
        if name == path or name.startswith(path + "."):
            return scroll._scroll(event)
        return None

    # ---------------------------------------------------------------------------------------- shared pieces

    def _clickable(self, card, action):
        def bind(widget):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _event: action(), add="+")
            for child in widget.winfo_children():
                bind(child)
        bind(card)
        card.invoke = action

    def _hover(self, frame):
        """A plain line lights up a little under the pointer."""
        rest = frame.cget("bg")
        lit = mix_color(rest, self.colors.text, .06)
        widgets = [frame]
        for widget in widgets:
            widgets.extend(widget.winfo_children())

        def paint(color):
            for widget in widgets:
                if widget.winfo_exists():
                    widget.configure(bg=color)
        for widget in widgets:
            widget.bind("<Enter>", lambda _event: paint(lit), add="+")
            widget.bind("<Leave>", lambda _event: paint(rest), add="+")

    def hud_glyph(self, kind, size, color):
        """A HUD glyph, made once per pop-up: lists drawn anew on each click need no new pictures."""
        key = (kind, size, color)
        if key not in self.icons:
            self.icons[key] = hud_icon(self.window, kind, self.px(size), color)
        return self.icons[key]

    def chip(self, parent, text, *, points=10):
        """A quiet chip for a short fact: neutral surface and muted text (Fabi, 20.12.2026: facts as chips, not as
        loose text)."""
        px, colors = self.px, self.colors
        surface = parent.cget("bg")
        spec = self.font(points)
        width = int(self.window.tk.call("font", "measure", spec, text)) + 2 * px(8)
        height = int(self.window.tk.call("font", "metrics", spec, "-linespace")) + px(4)
        image = pill_image(parent, width, height, mix_color(surface, colors.text, .09))
        label = tk.Label(parent, text=text, image=image, compound="center", bg=surface, fg=colors.muted, font=spec,
                         bd=0, padx=0, pady=0, highlightthickness=0)
        label.image = image
        return label

    def number_disc(self, parent, value):
        size = self.px(20)
        surface = parent.cget("bg")
        canvas = tk.Canvas(parent, width=size, height=size, bg=surface, highlightthickness=0, bd=0)
        canvas.create_oval(1, 1, size - 1, size - 1, fill=mix_color(surface, self.colors.text, .14), width=0)
        canvas.create_text(size / 2, size / 2, text=str(value), fill=self.colors.text, font=self.font(9, "bold"))
        return canvas

    def bonuses(self, parent, row, *, wrap=WIDTH - 90, framed=True):
        """The affinity's bonuses, each with the number of items with a matching modifier in a small disc."""
        px = self.px
        if framed:
            box = self.card(parent, fill=self.colors.field, padx=10, pady=8)
            holder = box.body
        else:
            box = holder = tk.Frame(parent, bg=parent.cget("bg"))
        surface = holder.cget("bg")
        self.label(holder, self.t("items", tag=tag_label(row, self.language)), color=self.colors.muted, points=9,
                   weight="bold", fill="x", pady=(0, px(4)))
        for effect in row["effects"]:
            line = tk.Frame(holder, bg=surface)
            line.pack(fill="x", pady=px(1))
            self.number_disc(line, effect["items"]).pack(side="left", anchor="n", padx=(0, px(8)))
            self.label(line, effect_line(effect, self.language), points=10, wrap=wrap, side="left", fill="x",
                       expand=True)
        return box

    # ---------------------------------------------------------------------------------------- price and Trade

    def price_key(self):
        return AffinityPrices.key(self.unique, self.chosen_ids())

    def price_state(self, key=None):
        return prices_of(self.app).price(key or self.price_key())

    def online(self):
        return getattr(self.app, "website_enabled", True) is True

    def wanted_keys(self):
        """The prices the pop-up shows: the choice's first, on "Frei wählen" the examples' after it."""
        keys = [self.price_key()]
        if self.tab == "pick":
            keys += [self.example_key(rows) for _, rows in example_sets()]
        return list(dict.fromkeys(keys))

    def price_into(self, frame, state, *, points=13, icon=PRICE_ICON):
        """A price: the number bold in text colour with the currency's picture behind it (no currency word), "…"
        while it is asked, muted words without one. Returns its label."""
        px, colors = self.px, self.colors
        if state is None or state[0] == "wait":
            return self.label(frame, "…", points=points, weight="bold", side="left")
        if state[0] == "ok":
            from poe2_price_summary import price_text, shown_quote

            # As the HUD writes prices (Fabi, 20.12.2026): whole Exalted and Chaos Orbs, one decimal in any other,
            # in the currency whose number lies within a tenth of the price.
            quote = shown_quote(state[2]) if state[2] is not None else None
            label = self.label(frame, "… ", points=points, weight="bold", side="left")
            if quote:
                from poe2_money import show_money

                show_money(label, price_text(quote.value, self.language, quote.unit), quote.unit, px(icon), space=True,
                           language=self.language)
                self.keep.append(label.image)
            return label
        word = "no_listing" if state[0] == "none" else "no_price"
        return self.label(frame, self.t(word), color=colors.muted, points=10, side="left")

    def fill_footer(self):
        """The price at the left, the number bold in text colour with the currency behind it; the Trade at the right."""
        px, colors = self.px, self.colors
        self.clear(self.footer)
        self.trade_button = self.pill(self.footer, self.t("trade"), self.open_trade, tone="primary", size=11,
                                      padx=14, pady=5)
        self.trade_button.pack(side="right")
        self.footer_shown = None
        if not self.online():
            return
        price = tk.Frame(self.footer, bg=colors.shell)
        price.pack(side="left", pady=(px(4), 0))
        state = self.price_state()
        self.footer_shown = (self.price_key(), state[:2] if state else None)
        self.label(price, self.t("price"), color=colors.muted, points=10, side="left", padx=(0, px(6)))
        self.price_label = self.price_into(price, state)

    def show_prices(self):
        """Draws the prices anew where they changed: the footer's and the examples'."""
        if self.online():
            state = self.price_state()
            if self.footer_shown != (self.price_key(), state[:2] if state else None):
                self.fill_footer()
        self.update_example_prices()

    def ask_price(self):
        """The prices a moment after the last click, through the price check's limits: the choice's, on "Frei
        wählen" also the examples' (they hold an hour like every price)."""
        if not self.online():
            return
        if self.price_job is not None:
            self.window.after_cancel(self.price_job)
        self.price_job = self.window.after(PRICE_DELAY, self._ask_now)

    def _ask_now(self):
        self.price_job = None
        if not self.window.winfo_exists():
            return
        league, rates = trade_rates(self.app)
        prices = prices_of(self.app)
        asked = False
        for key in self.wanted_keys():
            if not rates:
                if prices.price(key) is None:
                    prices.settle(key, ("off",))
            elif prices.ask(key, league, rates):
                asked = True
        if asked:
            self._poll()
        else:
            self.show_prices()

    def _poll(self):
        if self.poll_job is not None:
            self.window.after_cancel(self.poll_job)
        self.poll_job = None
        if not self.window.winfo_exists():
            return
        prices = prices_of(self.app)
        if any((state := prices.price(key)) is not None and state[0] == "wait" for key in self.wanted_keys()):
            self.poll_job = self.window.after(PRICE_POLL, self._poll)
        self.show_prices()

    def trade_url(self):
        from poe2_device_strip import trade_league
        from poe2_item_actions import market_trade_url

        return market_trade_url(trade_league(self.app), search_payload(self.unique, self.chosen_ids()))

    def open_trade(self):
        try:
            url = self.trade_url()
        except ValueError:
            logging.warning("Affinitäten: keine Trade-Liga.", exc_info=True)
            return
        from poe2_trade_site import trade_site_url

        webbrowser.open(trade_site_url(url, self.app))

    # ---------------------------------------------------------------------------------------- window

    def fit(self):
        """As tall as the content, at most the work area; the footer stays visible."""
        window = self.window
        if not window.winfo_exists() or not window.winfo_viewable():
            return
        window.update_idletasks()
        x, y = window.winfo_x(), window.winfo_y()
        area = self.area((x, y))
        height = min(self.shell.winfo_reqheight() + self.px(26), area[3] - area[1] - self.px(16))
        y = min(y, area[3] - height - self.px(8))
        window.geometry(f"{self.px(WIDTH)}x{height}+{x}+{max(area[1], y)}")

    def area(self, point):
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "work_area"):
            try:
                found = native.work_area(point=point)
                if found:
                    return found
            except (OSError, tk.TclError):
                pass
        return 0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight()

    def place(self):
        """Beside the HUD, on the side with room; topmost, taking clicks and the keyboard (the search field)."""
        window, px = self.window, self.px
        hud = self.guide.window
        window.update_idletasks()
        hud_x, hud_y, hud_width = hud.winfo_rootx(), hud.winfo_rooty(), hud.winfo_width()
        left, top, right, bottom = self.area((hud_x, hud_y))
        width = px(WIDTH)
        height = min(self.shell.winfo_reqheight() + px(26), bottom - top - px(16))
        x = hud_x - width - px(10)
        if x < left:
            x = min(hud_x + hud_width + px(10), right - width)
        y = min(max(top, hud_y), bottom - height - px(8))
        window.geometry(f"{width}x{height}+{max(left, x)}+{max(top, y)}")
        window.deiconify()
        window.lift()
        window.attributes("-topmost", True)
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                window.update_idletasks()
                native.set_click_mode(window, False)
            except (OSError, tk.TclError):
                logging.debug("Affinitäten: Pop-up nimmt keine Klicks.", exc_info=True)
        track = getattr(self.app, "track_price_window", None)
        if callable(track):
            track(window)
        window.focus_force()

    def lift(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self):
        for job in (self.price_job, self.poll_job):
            if job is not None:
                try:
                    self.window.after_cancel(job)
                except tk.TclError:
                    pass
        if self.window.winfo_exists():
            self.window.destroy()

    def _destroyed(self, event):
        # Also when Escape or the controller closes the window directly (close_price_window), or its HUD goes.
        if event.widget is not self.window:
            return
        for job in (self.price_job, self.poll_job):
            if job is not None:
                self.window.after_cancel(job)
        self.price_job = self.poll_job = None
        if getattr(self.app, "affinity_popup", None) is self:
            self.app.affinity_popup = None  # the closed pop-up and its pictures go now, not at the next one


def open_popup(app, unique=JEWEL, choose=None):
    """The pop-up for the unique; an open one takes the affinity and comes to the front."""
    popup = getattr(app, "affinity_popup", None)
    if popup is not None and popup.window.winfo_exists() and popup.unique == unique:
        if choose:
            popup.tab = "pick"
            popup.choose(choose, toggle=False)
        popup.lift()
        return popup
    if popup is not None:
        popup.close()
    popup = AffinityPopup(app, unique, choose=choose)
    app.affinity_popup = popup
    return popup
