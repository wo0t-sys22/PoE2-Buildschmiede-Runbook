"""The Lexicon's article in the HUD (night run 23.12.2026): a calm page instead of a stack of framed boxes.

On top one card with the picture, the name, what it is as a chip and the patch it was checked with; below that the two or
three lines that matter, its values as chips and its market price with the currency's picture. Then the tip for playing,
where it comes from, and folded what 1.0 changed and the whole game text. Related entries close the page as tiles with
their pictures. The website's Lexicon (Fabi's choice of 22.12.2026) speaks the same language.

The article (poe2_lexicon_ui._render_article) hands its pieces to a sheet in the order it finds them; LexiconSheet puts
each into its place on the page (PLACES), so the order on screen does not depend on the kind of entry. FAQ answers and
the cards of the Atlas maps keep the plain ItemSheet.
"""

from contextlib import contextmanager
import tkinter as tk
from urllib.parse import urlsplit
import webbrowser

from poe2_build_art import build_icon
from poe2_hud_cards import activate_card, card, column, fit_font, muted, steady_width, unit
from poe2_hud_icons import hud_icon
from poe2_item_sheet import BAR_GAP, BLOCK_GAP, FACT_LABELS, PRACTICE_LABEL, PRICE_LABEL, ItemSheet, sentences
from poe2_language import display_label
from poe2_overlay_controls import FlowRow
from poe2_overlay_lookup import lookup_kind
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import arrow_disc, as_font, disc_icon, pill_button, pill_image

# The parts of the page from top to bottom.
PLACES = ("head", "body", "practice", "source", "folds", "related", "links")
# An item says where to find it before its modifiers.
ITEM_PLACES = ("head", "source", "body", "practice", "folds", "related", "links")
NEVER = "#e8907f"  # what one must not do
ART_SIZE = 82  # the picture beside the name, in the draft's pixels
TILE_ART = 44  # the picture of a related entry
LEAD_LIMIT = 210  # about three lines at the HUD's usual width
LEAD_LEAST = 120  # less than this only introduces ("Supports Skills that hit."): the next sentence belongs to it
SHORT_FACT = 30  # a value up to here is a chip, a longer one a line of its own
WEB_ROW = 4  # more web pages than this wait in a fold
TILE_WIDTH = 188  # a related entry needs this much; the HUD's 432 pixels hold two beside each other
WHOLE_TEXT = {"nodes": ("Voller Spieltext", "Voller Spieltext", "Full game text"),
              "items": ("Voller Spieltext", "Voller Spieltext", "Full game text"),
              None: ("Ganzer Text", "Ganzer Text", "Full text")}
OPEN_LARGE = ("Groß öffnen", "Groß öffnen", "Open large")  # the word of the HUD's market page
WEB_PAGES = ("Webseiten", "Webseiten", "Web pages")
MARKET_LABEL = ("Marktpreis", "Marktpreis", "Market price")
TRADE_LABEL = ("Preis", "Preis", "Price")
TO_TRADE = ("Auf Trade suchen ↗", "Auf Trade suchen ↗", "Search on Trade ↗")
TO_MARKET = ("Markt ›", "Markt ›", "Market ›")
# What the entry is, in the singular: the chip below its name (the lists carry the plural, poe2_overlay_lookup).
KIND_LABELS = {
    "skill": ("Fertigkeit", "Skill Gem", "Skill gem"),
    "support": ("Unterstützungsgemme", "Support Gem", "Support gem"),
    "lineage": ("Abstammungs-Unterstützung", "Lineage Support", "Lineage support"),
    "small": ("Kleine passive Fertigkeit", "Small Passive", "Small passive"),
    "notable": ("Bedeutende passive Fertigkeit", "Notable", "Notable"),
    "keystone": ("Schlüsselfertigkeit", "Keystone", "Keystone"),
    "socket": ("Juwelensockel", "Jewel Socket", "Jewel socket"),
    "base": ("Basisgegenstand", "Base", "Base item"),
    "unique": ("Einzigartiger Gegenstand", "Unique", "Unique"),
    "waystone": ("Wegstein", "Waystone", "Waystone"),
    "tablet": ("Tafel", "Tablet", "Tablet"),
    "league": ("Liga-Mechanik", "Liga-Mechanik", "League mechanic"),
    "mechanics": ("Spielmechanik", "Spielmechanik", "Game mechanic"),
    "mods": ("Affix", "Affix", "Affix"),
}


def kind_label(kind, tag, language):
    """The chip that says what an entry is; tag, the name of its list, where a single entry has no other name."""
    return display_label(KIND_LABELS[kind], language) if kind in KIND_LABELS else tag


def entry_sign(entry):
    """The sign of an entry without a picture of its own: what kind of thing it is, never a mere magnifier."""
    from poe2_overlay_base import LOOKUP_VISUALS  # the base imports the lexicon, which imports this
    row, kind = entry.target.get("row") or {}, lookup_kind(entry)
    if entry.target["group"] == "terms" and row.get("section") == "maps":
        return "boss" if row.get("kind") == "boss" else "atlas_waystone"
    return "book" if kind in {"terms", "mechanics"} else LOOKUP_VISUALS.get(kind, ("book", None))[0]


def entry_picture(entry):
    """(master, size) -> the round screenshot of a boss or a map, or None for an entry that is neither."""
    row = entry.target.get("row") or {}
    if entry.target["group"] != "terms":
        return None
    from poe2_map_tips_ui import boss_picture, map_screenshot
    from poe2_round_art import photo_disc
    if row.get("kind") == "boss":
        return lambda master, size: boss_picture(master, row, size)
    if row.get("kind") == "place":
        from poe2_place_page import place_pictures
        shot = next(iter(place_pictures(row)), None)
    else:
        shot = map_screenshot(row.get("id")) if row.get("section") == "maps" else None
    return (lambda master, size: photo_disc(master, shot, size)) if shot else None


def lead_text(text, limit=LEAD_LIMIT, least=LEAD_LEAST):
    """(the first sentences of a text, whether that is all of it): as many as fit the limit, at least one, and beyond
    the limit while they say less than `least` letters: a gem's first sentence often only names the skills it supports.
    No sentence is changed or cut; the rest stands in the fold with the whole text."""
    text = (text or "").strip()
    if len(text) <= limit * 1.15:
        return text, True
    lead = ""
    for sentence in sentences(text.replace("\n", " ")):
        joined = f"{lead} {sentence}" if lead else sentence
        if len(joined) > limit and len(lead) >= min(least, limit):
            break
        lead = joined
    return lead, len(lead) >= len(" ".join(text.split()))


def large_way(window):
    """What opens the article or the list of this page in the large window (poe2_lexicon_window); None where the page
    stands in that window already, and for players whose HUD has no large windows."""
    app = window.app
    if getattr(window, "large_lexicon", False) or not hasattr(app, "open_lexicon_window") or not window.allows("campaign_tools"):
        return None

    def open_large():
        if not app.locked_mouse_passthrough:
            browser = window.lexicon
            app.open_lexicon_window(window.lookup_entry, (browser.group, browser.facet, browser.base))
    return open_large


class ValueChip(tk.Canvas):
    """A round chip of a quiet caption and a bold value: "Stufe 64". With an action it lights up and ends in ›."""

    def __init__(self, window, parent, caption, value, *, ink=None, action=None, points=10):
        ground = parent.cget("bg")
        super().__init__(parent, bg=ground, bd=0, highlightthickness=0, width=1, height=1, takefocus=False)
        theme, self.px = window.theme, window.layout.px
        self.caption, self.value, self.action = caption, value + (" ›" if action else ""), action
        self.quiet = as_font(self, window.ui_font(points))
        self.loud = as_font(self, window.ui_font(points, "bold"))
        self.ink, self.dim = ink or theme.text, mix_color(theme.text, ground, .4)
        self.fills = mix_color(ground, theme.text, .075), mix_color(ground, theme.text, .15)
        self.lit, self.size = False, None
        if action:
            self.configure(cursor="hand2")
            self.bind("<Enter>", lambda _event: self._light(True))
            self.bind("<Leave>", lambda _event: self._light(False))
            self.bind("<ButtonRelease-1>", lambda _event: action())
            self.invoke = action  # in the game the HUD hands a click only to controls with invoke()
        self.fit_font()

    def _light(self, lit):
        self.lit = lit
        self.itemconfigure("pill", image=self.pills[lit])

    def fit_font(self):
        """Draws the chip for its fonts' size; True if that changed (FlowRow lays the row out again then)."""
        px = self.px
        gap = px(5) if self.caption and self.value else 0
        first, second = self.quiet.measure(self.caption), self.loud.measure(self.value)
        size = first + gap + second + 2 * px(10), self.loud.metrics("linespace") + 2 * px(4)
        if size == self.size:
            return False
        self.size = size
        width, height = size
        self.delete("all")
        self.pills = tuple(pill_image(self, width, height, fill) for fill in self.fills)
        self.create_image(0, 0, anchor="nw", image=self.pills[self.lit], tags="pill")
        x = px(10)
        if self.caption:
            self.create_text(x, height / 2, anchor="w", text=self.caption, font=self.quiet, fill=self.dim)
        self.create_text(x + first + gap, height / 2, anchor="w", text=self.value, font=self.loud, fill=self.ink)
        self.configure(width=width, height=height)
        return True


class _PriceDoor:
    """The button beside the market price: "Preis prüfen" while there is none, the way to the market's list once it
    stands there. The HUD (_show_hit_price) puts a search hit's badge away when its price arrives; here that swaps
    the button."""

    def __init__(self, sheet, row, action):
        self.sheet, self.row, self.action = sheet, row, action
        self.button = None
        self.show(display_label(PRICE_LABEL, sheet.language) + " ›", 3)

    def show(self, label, place):
        if self.button is not None:
            self.button.destroy()
        self.button = self.sheet.quiet_button(self.row, label, self.action)
        self.button.grid(row=0, column=place, sticky="e")
        self.button.fact_key = "market"

    def grid_remove(self):
        self.show(display_label(TO_MARKET, self.sheet.language), 4)


class LexiconSheet(ItemSheet):
    """The pieces of one article in their places. The names of ItemSheet's marks (sheet_title, sheet_heading,
    fact_key, link_glyph …) stay, so the checks of an article read both sheets alike."""

    calm = True  # _render_article lays its pieces out for this sheet

    def __init__(self, window, parent, language, prose, into=None, *, group=None):
        super().__init__(window, parent, language, prose, into)
        self.group = group
        self.ground = card_color(window.theme)
        self.places = {}
        for name in ITEM_PLACES if group == "items" else PLACES:
            place = self.places[name] = tk.Frame(parent, bg=parent.cget("bg"), bd=0, highlightthickness=0)
            place.pack(fill="x")
        self.whole_text = ""
        self.open_body = parent  # the body of the section being written

    # Pieces -----------------------------------------------------------------------------------------------------
    def _card(self, place="body", *, pad=7):
        """A round card without a frame in one of the page's places."""
        window = self.window
        surface = card(window, self.places[place], fill=self.ground, pad=pad)
        surface.pack(fill="x", pady=(0, window.layout.px(6)))
        return surface

    def quiet_button(self, parent, label, action, *, points=9):
        """A small grey pill that does something: blue is only for what is chosen."""
        window, px = self.window, self.window.layout.px
        ground, ink = parent.cget("bg"), window.theme.text
        button = window.small_button(parent, label, action)
        button.configure(fg=ink, activeforeground=ink, font=window.ui_font(points, "bold"))
        return pill_button(button, mix_color(ground, ink, .1), hover=mix_color(ground, ink, .18), padx=px(10),
                           pady=px(4))

    def _explain(self, chip, phrase):
        """A chip whose words name a term of the glossary shows it on hover, as the words did in the text."""
        tips = self.window.app.term_tips
        if phrase and (found := tips.term_entries(phrase)):
            start, end, _ = found[0]
            chip.term_at_point = lambda _x, _y, word=phrase[start:end]: word
            tips.register(chip)
        return chip

    def _heading(self, parent, text, *, points=11):
        window = self.window
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=window.theme.text, anchor="w", justify="left",
                        font=window.ui_font(points, "bold"), bd=0, padx=0, pady=0)

    # The top card -----------------------------------------------------------------------------------------------
    def header(self, title, ref, accent, chips, patch=None, subtitle=None, picture=None, art_scale=1.0, badges=None):
        """Picture and name beside each other, below the name what it is and the patch; the lines, chips and the
        price that follow have their rows in this card. badges(parent) adds round badges of the caller, such as a
        gem's attributes."""
        window, theme = self.window, self.window.theme
        px = window.layout.px
        surface = self._card("head")
        surface.pack_configure(pady=(max(0, px(BLOCK_GAP) - px(BAR_GAP)), px(6)))
        fill = surface.fill
        top = column(surface.body)
        top.pack(fill="x", padx=(px(3), 0))
        slot = tk.Frame(top, bg=fill, bd=0, highlightthickness=0)
        size = unit(window, round(ART_SIZE * art_scale))
        image = picture(slot, size) if picture else None
        if image is None and ref and build_icon(slot, ref, size):
            image = disc_icon(slot, size, art=ref, ground=mix_color(fill, "#000000", .3), fill_share=.84)
        if image is not None:
            art = tk.Label(slot, image=image, bg=fill, bd=0)
            art.icon = image
            art.pack()
            slot.pack(side="left", anchor="n", padx=(0, px(10)))
        else:
            slot.destroy()
            slot = None
        texts = column(top)
        texts.pack(side="left", fill="x", expand=True)
        name = self._heading(texts, title)
        name.configure(font=window.title_font(16, "bold"))
        name.pack(fill="x")
        other = None
        if subtitle:
            other = tk.Label(texts, text=subtitle, anchor="w", justify="left", bg=fill, fg=muted(window, fill),
                             font=window.ui_font(10), bd=0, padx=0, pady=0)
            other.pack(fill="x", pady=(px(1), 0))
            surface.sheet_subtitle = other

        def wrap(event):
            width = max(1, event.width)
            if name.winfo_pixels(name.cget("wraplength")) != width:
                name.configure(wraplength=width, font=fit_font(name, window.title_font, 16, title, width))
                if other is not None:
                    other.configure(wraplength=width)
            for chip in row.winfo_children():
                if shrink := getattr(chip, "shrink", None):
                    shrink(width)

        texts.bind("<Configure>", wrap)
        row = FlowRow(texts, bg=fill, gap=px(5))
        row.guide_card_color = fill
        row.pack(fill="x", pady=(px(6), 0))
        for label, _color, action in chips:
            # Grey for every kind: a colour of its own per kind made lists and pages restless.
            self._chip(row, label, mix_color(theme.text, fill, .12), action, plain=True)
        if badges is not None:
            badges(row)
        if patch:
            window.patch_badge(row, patch[0], pady=(0, 0), status=patch[1], pack=False)
        surface.sheet_title, surface.sheet_chips, surface.sheet_art = name, row, slot
        self.header_card = surface
        # The rows below the name, each only on the page once it has something to show.
        self.lead, self.lines = column(surface.body), column(surface.body)
        self.values = FlowRow(surface.body, bg=fill, gap=px(6))
        self.values.guide_card_color = fill
        self.tag_row = FlowRow(surface.body, bg=fill, gap=px(4))
        self.tag_row.guide_card_color = fill
        self.price_row = column(surface.body)
        self.facts = self.lines
        return surface

    def _show_row(self, row):
        """Packs a row of the top card once it has something to show, in the rows' own order."""
        if row.winfo_manager():
            return
        px = self.window.layout.px
        rows = (self.lead, self.values, self.tag_row, self.lines, self.price_row)
        later = [other for other in rows[rows.index(row) + 1:] if other.winfo_manager()]
        # The prose brings its own small margin; everything else starts where its text starts.
        row.pack(fill="x", padx=0 if row in (self.lead, self.lines) else px(3), pady=(px(8), 0),
                 **({"before": later[0]} if later else {}))

    def close_facts(self):
        """Every row shows only what it got; nothing to take away."""

    def lead_lines(self, paragraphs, *, points=11):
        """The lines that matter most, right under the name."""
        shown = [self.prose(self.lead, paragraph, points=points) for paragraph in paragraphs if paragraph]
        if shown:
            self._show_row(self.lead)
        return shown

    def chips(self, values):
        """[(caption, value, ink, action)] as chips under the lines."""
        made = [ValueChip(self.window, self.values, caption, value, ink=ink, action=action)
                for caption, value, ink, action in values if caption or value]
        for chip in made:
            self._explain(chip, chip.caption or chip.value)
        if made:
            self._show_row(self.values)
        return made

    @contextmanager
    def main(self):
        """What the article writes inside stands under the name, such as the lines of a passive."""
        with self.into(self.lead):
            yield self.lead
        if self.lead.winfo_children():
            self._show_row(self.lead)

    def tags(self, labels):
        """The kinds an entry belongs to, [(label, ink)], as small quiet chips under its values."""
        dim = mix_color(self.window.theme.text, self.ground, .3)
        for label, ink in labels:
            self._explain(self._chip(self.tag_row, label, ink or dim, plain=True), label)
        if labels:
            self._show_row(self.tag_row)

    def fact(self, key, value, action=None, *, label=None):
        """One fact of the entry in the shape its kind has here: the effect as the lines under the name, where to find
        it as a card of its own, a short value as a chip, a longer one as a line with its caption."""
        if not value or self.facts is None:
            return None
        caption = display_label(FACT_LABELS[key], self.language) if label is None else label
        if key == "source":
            surface, body = self._section_card(caption, place="source")
            for paragraph in value.split("\n\n"):
                self.prose(body, paragraph, points=11)
            body.fact_key = key
            return body
        if key in {"effect", "meaning", "overview", "answer"} and label is None:
            lead, whole = lead_text(value)
            self.lead_lines(lead.split("\n\n") if whole else (lead,))
            self.lead.fact_key = key
            if not whole:
                self.whole_text = value
            return self.lead
        if action or len(value) <= SHORT_FACT and "\n" not in value:
            chip = self.chips(((caption, value, None, action),))[0]
            chip.fact_key = key
            return chip
        px = self.window.layout.px
        cell = column(self.lines)
        cell.pack(fill="x", pady=(0, px(4)))
        head = tk.Label(cell, text=caption, bg=cell.cget("bg"), fg=muted(self.window, self.ground), anchor="w",
                        font=self.window.ui_font(9, "bold"), bd=0, padx=px(4), pady=0)
        head.pack(anchor="w")
        for paragraph in value.split("\n\n"):
            self.prose(cell, paragraph, points=11)
        cell.fact_key, cell.fact_label = key, head
        self._show_row(self.lines)
        return cell

    def fact_chips(self, caption, chips):
        """A caption with round chips behind it in one flowing row, such as a boss's resistances."""
        if not chips or self.facts is None:
            return []
        px, fill = self.window.layout.px, self.lines.cget("bg")
        flow = FlowRow(self.lines, bg=fill, gap=px(5))
        flow.guide_card_color = fill
        flow.pack(fill="x", pady=(0, px(4)))
        flow.fact_label = tk.Label(flow, text=caption, bg=fill, fg=muted(self.window, self.ground),
                                   font=self.window.ui_font(9, "bold"), bd=0, padx=px(4), pady=px(2))
        made = [self._chip(flow, text, color, action, *art) for text, color, action, *art in chips]
        self._show_row(self.lines)
        return made

    def _price_line(self, caption):
        """A caption at the left of the price row, room for the price and its button at the right."""
        window, ground = self.window, self.price_row.cget("bg")
        row = tk.Frame(self.price_row, bg=ground)
        row.columnconfigure(0, weight=1)
        row.pack(fill="x")
        tk.Label(row, text=display_label(caption, self.language), bg=ground, fg=muted(window, ground),
                 font=window.ui_font(10), bd=0, padx=0, pady=0).grid(row=0, column=0, sticky="w")
        self._show_row(self.price_row)
        return row

    def trade(self, action):
        """The way to the price of something the market does not list: the trade site, in the browser."""
        row = self._price_line(TRADE_LABEL)
        button = self.quiet_button(row, display_label(TO_TRADE, self.language), action)
        button.grid(row=0, column=1, sticky="e")
        button.fact_key = "trade"
        return row

    def price(self, entry, action):
        """What it costs on the market, with the currency's picture: a click on the price shows its history, the
        button beside it the market's list. Until a price is there the button alone leads to it."""
        from poe2_market import priced_hits  # the market reads the lexicon's entries
        row = self._price_line(MARKET_LABEL)
        row.hit_quote = row.hit_pill = row.hit_subtitle = None
        row.hit_badge = _PriceDoor(self, row, action)
        priced = priced_hits([entry])[0]
        if priced.price:
            self.window._watch_hit_price(row, priced)
        return row

    # Cards below it ----------------------------------------------------------------------------------------------
    def _section_card(self, heading, *, tone="gold", icon=None, toggle=None, compact=False, badge=None,
                      place="body"):
        """A card with a white heading; toggle puts the compact switch at its end, badge a status beside it."""
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        surface = self._card(place)
        fill = surface.fill
        head = column(surface.body)
        head.pack(fill="x", padx=px(3), pady=(0, px(3)))
        if icon:
            mark = tk.Label(head, bg=fill, bd=0)
            window._set_hud_icon(mark, icon, window._icon_pixels(17), mix_color(theme.text, fill, .25))
            mark.pack(side="left", padx=(0, px(6)))
        title = self._heading(head, heading)
        if toggle:
            label, callback = toggle
            switch = self.quiet_button(head, label, callback)
            switch.icon = switch.pill_images[0]
            switch.pack(side="right")
            surface.sheet_switch = switch
        if badge:
            label, accent = badge
            tag = self._chip(head, label, accent, plain=True)
            tag.pack_configure(side="right", padx=(0, px(6) if toggle else 0))
            surface.sheet_badge = tag
        # Last, so a long heading takes a second line instead of cutting the switch.
        title.pack(side="left", fill="x", expand=True, padx=(0, px(6)))
        title.bind("<Configure>", lambda event: title.configure(wraplength=max(1, event.width)))
        body = column(surface.body)
        body.pack(fill="x")
        surface.sheet_heading, surface.sheet_body = title, body
        return surface, body

    @contextmanager
    def section(self, heading, *, tone="gold", icon=None, toggle=None, compact=False, place=None, fold=False,
                chips=(), opened=False):
        """A card whose content the article writes with its own helpers; one that stays empty goes again. fold shows
        only its heading, with chips that say what waits in it, until a click."""
        if fold:
            surface, body = self._fold_card(heading, chips, place or "folds", opened)
        else:
            surface, body = self._section_card(heading, tone=tone, icon=icon, toggle=toggle, compact=compact,
                                               place=place or "body")
        outer, self.open_body = self.open_body, body
        with self.into(body):
            yield surface
        self.open_body = outer
        if not body.winfo_children():
            surface.destroy()

    def _fold_card(self, heading, chips, place, opened):
        """A closed card: heading, chips and a round arrow; its body waits below. LexiconBrowser.folds keeps which
        ones are open while the page is drawn anew."""
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        surface = self._card(place)
        fill = surface.fill
        head = column(surface.body)
        head.pack(fill="x", padx=px(3))
        size = window._icon_pixels(22)
        arrow = tk.Label(head, bg=fill, bd=0, cursor="hand2")
        arrow.pack(side="right", padx=(px(6), 0))
        texts = column(head)
        texts.pack(side="left", fill="x", expand=True)
        title = window.small_button(texts, heading, lambda: toggle())
        title.configure(bg=fill, fg=theme.text, activeforeground=theme.text, bd=0, highlightthickness=0, padx=0,
                        pady=0, anchor="w", justify="left", font=window.ui_font(11, "bold"), relief="flat",
                        overrelief="flat")
        title.pack(fill="x")
        texts.bind("<Configure>", lambda event: title.configure(wraplength=max(1, event.width)))
        if chips:
            row = FlowRow(texts, bg=fill, gap=px(5))
            row.guide_card_color = fill
            row.pack(fill="x", pady=(px(4), 0))
            for label in chips:
                self._chip(row, label, mix_color(theme.text, fill, .25), plain=True)
        body = column(surface.body)
        folds, key = window.lexicon.folds, (self.header_card.sheet_title.cget("text"), heading)
        ground = mix_color(fill, theme.text, .1)

        def draw(opened):
            image = arrow_disc(arrow, size, -1 if opened else 1, ground, ground, theme.text)
            arrow.configure(image=image)
            arrow.image, title.fold_open = image, opened
            if opened:
                body.pack(fill="x", pady=(px(6), 0))
            else:
                body.pack_forget()

        def toggle():
            folds[key] = not body.winfo_manager()
            draw(folds[key])
            window._refit_route()
            window._schedule_targets()

        draw(folds.get(key, opened))
        activate_card(window, surface, title)
        surface.fold_button, surface.fold_body = title, body
        surface.sheet_heading, surface.sheet_body = title, body
        return surface, body

    def practice(self, paragraphs, toggle=None, *, compact=False, review=False):
        paragraphs = [paragraph for paragraph in paragraphs if paragraph]
        if not paragraphs:
            return None
        badge = None
        if review:
            from poe2_overlay_controls import PATCH_ACCENT, PATCH_STATUS
            badge = (PATCH_STATUS["review"].get(self.language, PATCH_STATUS["review"]["en"]), PATCH_ACCENT["review"])
        surface, body = self._section_card(display_label(PRACTICE_LABEL, self.language), icon="learn", toggle=toggle,
                                           compact=compact, badge=badge, place="practice")
        for paragraph in paragraphs:
            self.prose(body, paragraph, points=11)
        surface.sheet_practice = surface.sheet_heading
        return surface

    def changes(self, heading, note, changes):
        """What a patch changed, folded: the kind of each change as a chip before its text. changes is
        [(kind, text)]."""
        kinds = list(dict.fromkeys(kind for kind, _ in changes if kind))
        with self.section(heading, fold=True, chips=kinds) as surface:
            body, px = surface.sheet_body, self.window.layout.px
            if note:
                self.prose(body, note, tone="muted", points=10)
            shown = kinds[0] if len(kinds) == 1 else ""
            for kind, value in changes:
                if kind and kind != shown:
                    row = column(body)
                    row.pack(fill="x", padx=px(4), pady=(px(3), 0))
                    self._chip(row, kind, mix_color(self.window.theme.text, self.ground, .25), plain=True)
                    shown = kind
                self.prose(body, value, points=11)

    def steps(self, captions, never=""):
        """The steps of an encounter under each other, each with its number; last what never to do, with a "!"."""
        window, px, body = self.window, self.window.layout.px, self.open_body
        fill, ink = body.cget("bg"), window.theme.text
        size = unit(window, 22)
        holder = column(body)
        holder.pack(fill="x", padx=px(2), pady=(px(2), px(5)))
        rows = [(str(number), caption, mix_color(fill, ink, .12)) for number, caption in enumerate(captions, 1)]
        for sign, caption, disc in rows + ([("!", never, mix_color(fill, NEVER, .35))] if never else []):
            line = column(holder)
            line.pack(fill="x", pady=(0, px(4)))
            plate = pill_image(line, size, size, disc)
            mark = tk.Label(line, text=sign, image=plate, compound="center", bg=fill, fg=ink, bd=0, padx=0, pady=0,
                            font=window.ui_font(9, "bold"))
            mark.pill = plate
            mark.pack(side="left", padx=(0, px(8)))
            words = tk.Label(line, text=caption, bg=fill, fg=ink, anchor="w", justify="left", bd=0, padx=0, pady=0,
                             font=window.ui_font(11))
            words.pack(side="left", fill="x", expand=True)
            words.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width)))
        return holder

    @contextmanager
    def variant(self, name, chips, tags):
        """One tier of an affix: what it does, written by the article, and below it name, level and kinds as chips."""
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        parent = self.open_body
        shell = card(window, parent, fill=theme.field_color, pad=6)
        shell.pack(fill="x", pady=(0, px(5)))
        with self.into(shell.body):
            yield shell
        row = FlowRow(shell.body, bg=shell.fill, gap=px(4))
        row.guide_card_color = shell.fill
        row.pack(fill="x", padx=px(4), pady=(px(3), 0))
        dim = mix_color(theme.text, shell.fill, .3)
        # The three forms of a name ("Ultramarinblauer / Ultramarinblaue / …") as a chip each where one chip for all of
        # them is wider than the card and lost both ends (26.12.2026).
        whole = window.ui_font(9, "bold").measure(name) <= window.layout.width - px(70)
        for part in (name,) if whole else name.split(" / "):
            if part:
                self._chip(row, part, theme.text, plain=True)
        for label in chips:
            if label:
                self._chip(row, label, dim, plain=True)
        for label, ink in tags:
            self._chip(row, label, ink or dim, plain=True)

    def slots(self, names, note=""):
        """The gear an effect goes into, as chips above its lines; note, a quiet one behind them."""
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        row = FlowRow(self.open_body, bg=self.open_body.cget("bg"), gap=px(4))
        row.guide_card_color = row.cget("bg")
        row.pack(fill="x", padx=px(3), pady=(px(4), px(1)))
        for name in names:
            self._chip(row, name, theme.text, plain=True)
        if note:
            self._chip(row, note, mix_color(theme.text, self.ground, .4), plain=True)
        return row

    def game_lines(self, heading, lines):
        """What the game's own card of a gem lists: short values ("Mana: 8") as chips, the rest as lines in a card."""
        chips, rest = [], []
        for line in lines:
            caption, separator, value = line.strip().partition(": ")
            if separator and value and len(line) <= SHORT_FACT:
                chips.append((caption, value, None, None))
            elif line.strip():
                rest.append(line.strip())
        self.chips(chips)
        if rest:
            _, body = self._section_card(heading)
            for line in rest:
                self.prose(body, line, points=11)

    def full_text(self):
        """The whole text where the top card shows only its first sentences."""
        if self.whole_text:
            heading = WHOLE_TEXT.get(self.group, WHOLE_TEXT[None])
            with self.section(display_label(heading, self.language), fold=True) as surface:
                for paragraph in self.whole_text.split("\n"):
                    if paragraph.strip():
                        self.prose(surface.sheet_body, paragraph.strip(), points=11)

    # Tiles that lead on ------------------------------------------------------------------------------------------
    def tiles(self, heading, rows, *, place="related"):
        """Related entries as tiles with their pictures, two beside each other in the HUD. A row is a dict: title and
        action, and as it has them subtitle, art, icon, preview (the hover card)."""
        rows = list(rows)
        if not rows:
            return None
        window, px = self.window, self.window.layout.px
        surface, body = self._section_card(heading, place=place)
        grid = tk.Frame(body, bg=surface.fill)
        grid.pack(fill="x", pady=(px(3), 0))
        cells = [self._tile(grid, row) for row in rows]
        gap, least = px(6), unit(window, TILE_WIDTH)
        shown = 0

        def lay(columns):
            nonlocal shown
            columns = max(1, min(columns, len(cells)))
            if columns == shown:
                return
            for index in range(max(columns, shown)):
                on = index < columns
                grid.columnconfigure(index, weight=int(on), uniform="tile" if on else "")
            shown = columns
            for index, cell in enumerate(cells):
                line, across = divmod(index, columns)
                cell.grid(row=line, column=across, sticky="nsew", padx=(gap if across else 0, 0),
                          pady=(gap if line else 0, 0))

        grid.bind("<Configure>", lambda event: lay((event.width + gap) // (least + gap)))
        lay(2)
        surface.sheet_tiles = cells
        return surface

    def _tile(self, parent, row):
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        fill = theme.field_color
        shell = card(window, parent, fill=fill, pad=5)
        surface, body = shell.fill, shell.body
        size = unit(window, TILE_ART)
        art, icon = row.get("art") or "", row.get("icon") or ""
        if art or icon:
            from poe2_overlay_base import HUD_ICON_ART
            ref, glyph = HUD_ICON_ART.get(icon, ("", icon)) if icon else ("", "book")
            picture = row.get("picture")
            image = picture(body, size) if picture else None
            image = image or disc_icon(body, size, art=art or ref or None, glyph=glyph,
                                       color=mix_color(theme.text, fill, .2), ground=mix_color(fill, "#000000", .32),
                                       fill_share=.84 if art or ref else .56)
            mark = tk.Label(body, image=image, bg=surface, bd=0)
            mark.icon = image
            mark.pack(side="left", padx=(0, px(7)))
        glyph = tk.Label(body, text="›", bg=surface, fg=mix_color(theme.text, fill, .5),
                         font=window.ui_font(12, "bold"), bd=0, padx=0, pady=0)
        glyph.pack(side="right", padx=(px(4), px(2)))
        texts = column(body)
        texts.pack(side="left", fill="x", expand=True)
        title = row["title"]
        button = window.small_button(texts, title, row["action"])
        button.configure(font=window.ui_font(10, "bold"), bg=surface, fg=theme.text, anchor="w", justify="left", bd=0,
                         highlightthickness=0, padx=0, pady=0, relief="flat", overrelief="flat",
                         activeforeground=theme.text)
        button.pack(fill="x")
        labels = [(button, title, 10, "bold")]
        if subtitle := row.get("subtitle"):
            note = tk.Label(texts, text=subtitle, bg=surface, fg=muted(window, fill), anchor="w", justify="left",
                            font=window.ui_font(9), bd=0, padx=0, pady=0)
            note.pack(fill="x")
            labels.append((note, subtitle, 9, "normal"))
            button.link_subtitle = note

        steady = steady_width()

        def wrap(event):
            width = steady(event.width)
            for label, words, points, weight in labels:
                if label.winfo_pixels(label.cget("wraplength")) != width:
                    label.configure(wraplength=width, font=fit_font(label, window.ui_font, points, words, width, weight))

        texts.bind("<Configure>", wrap)
        activate_card(window, shell, button)
        button.link_row, button.link_glyph, button.link_pill = body, glyph, shell
        if preview := row.get("preview"):
            button.detail_at_point = lambda x, y: (preview[0], preview)
            window.app.term_tips.register(button)
        return shell

    def links(self, heading, rows, *, external=False, stacked=False, parent=None):
        """Runbook targets as tiles; web pages as small grey pills in one row at the page's end."""
        rows = list(rows)
        if not rows:
            return None
        if not external:
            tiles = []
            for title, action in rows:
                icon, art = getattr(action, "link_icon", ("", ""))
                tiles.append({"title": title, "action": action, "icon": icon or "lookup", "art": art})
            return self.tiles(heading, tiles)
        if len(rows) > WEB_ROW:
            # The entry's own page stays in sight; many sources beside it would be a wall of pills.
            from poe2_lexicon_ui import WEB_ENTRY_LABEL  # it imports this module for an article
            if rows[0][0] == display_label(WEB_ENTRY_LABEL, self.language):
                self.pages(self.places["links"], rows[:1])
                rows = rows[1:]
            with self.section(display_label(WEB_PAGES, self.language), place="links", fold=True,
                              chips=(str(len(rows)),)) as surface:
                self.pages(surface.sheet_body, rows)
            return surface
        return self.pages(self.places["links"], rows)

    def pages(self, parent, rows):
        """Web pages, [(title, address)], as small pills in a row; the arrow says that the browser opens. At the page's
        end the way to the large window stands beside them."""
        window, theme, px = self.window, self.window.theme, self.window.layout.px
        fill = parent.cget("bg")
        plate = self.ground if parent is self.places["links"] else mix_color(self.ground, theme.text, .08)
        row = FlowRow(parent, bg=fill, gap=px(6))
        row.pack(fill="x", pady=(px(2), px(6)))
        ways = [(title, lambda url=url: webbrowser.open(url), "↗") for title, url in rows
                if urlsplit(url).scheme == "https"]
        if parent is self.places["links"] and (large := large_way(window)):
            ways.append((display_label(OPEN_LARGE, self.language), large, ""))
        for title, action, arrow in ways:
            pill = window.card_shell(row, bg=fill, fill=plate, radius=px(14), inset=px(2), border_inset=0)
            pill.set_colors(border="")
            surface = pill.fill
            ink = mix_color(theme.text, self.ground, .45)
            glyph = tk.Label(pill.body, text=arrow, bg=surface, fg=ink, font=window.ui_font(9, "bold"), bd=0, padx=0,
                             pady=0)
            if not arrow:
                glyph.icon = hud_icon(glyph, "expand", window._icon_pixels(11), ink)
                glyph.configure(image=glyph.icon)
            glyph.pack(side="right", padx=(0, px(8)))
            button = window.small_button(pill.body, title, action)
            button.configure(bg=surface, fg=mix_color(theme.text, self.ground, .12), activeforeground=theme.text, bd=0,
                             highlightthickness=0, padx=px(8), pady=px(2), font=window.ui_font(9, "bold"),
                             relief="flat", overrelief="flat")
            button.pack(side="left")
            activate_card(window, pill, button)
            button.link_row, button.link_glyph, button.link_pill = pill.body, glyph, pill
        return row
