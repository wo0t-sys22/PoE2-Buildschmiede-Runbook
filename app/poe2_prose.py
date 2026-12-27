"""Running text in the HUD's term look outside the guide's own canvas (Fabi, 19.12.2026: "die ganze Farbe,
Formatierung … verloren gegangen … überall"): the plain glossary tooltip, the Verdict's sentence and the Well
helper's offers and tip.

Fabi's choice B of three proposals (L144, Doku/Entwurf-Formatierung):
- A glossary term reads in its colour as in the HUD's search texts (pack_message with glossary colours): a league
  mechanic in its league's accent (Breach the pink #e1a0e4 of the website's --league-accent), any other term in its
  role's colour (LEXICON_ROLE_COLORS). A modifier term keeps the text's ink: the game's mod blue is no text colour.
  A term with a picture shows it small before the word, once per text, as the build texts do.
- Numbers are bold in the text's ink. A price is the price style of the Well page and the hideout market (cd75a84,
  e9becae word_icons): the bold number and the currency's picture behind it, without the currency's name. A picture
  and its word never stand side by side.
"""

from __future__ import annotations

import re
import tkinter as tk
from dataclasses import dataclass, field
from functools import lru_cache
from tkinter import font as tkfont

from poe2_build_art import build_icon
from poe2_money import money_spans

# Terms of these roles keep the text's ink: the whole line of a modifier is one, and its blue is the game's.
PLAIN_ROLES = frozenset({"mod", "normal", "gameplay"})
NUMBER = r"[+-]?\d+(?:[.,]\d+)?(?:\s?[–-]\s?\d+(?:[.,]\d+)?)?%?"
NUMBERS = re.compile(rf"(?<![\w.,]){NUMBER}(?![\w])")
GAP = 3  # pixels between a picture and its word or number


@dataclass
class Paragraph:
    """One line of the text as written, with its coloured or bold parts (start, end, colour or None, bold) and
    the pictures before a position and behind one."""
    text: str
    marks: list = field(default_factory=list)
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)


# Terms ---------------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _league_slugs():
    from poe2_lexicon import league_guides

    try:
        return {ident: row.get("slug") for ident, row in league_guides().items()}
    except (OSError, ValueError, KeyError):
        return {}


def _league_visual(record):
    from poe2_lexicon_ui import LEAGUE_VISUALS

    return LEAGUE_VISUALS.get(_league_slugs().get((record or {}).get("id")))


def term_color(record, *, plain=PLAIN_ROLES):
    """The colour of a glossary record as the HUD's texts show it, None for the text's own ink."""
    from poe2_overlay_base import LEXICON_ROLE_COLORS

    visual = _league_visual(record)
    if visual:
        return visual[0]
    role = (record or {}).get("role")
    return None if role in plain else LEXICON_ROLE_COLORS.get(role)


def term_art(record):
    """The record's own picture; a league mechanic (Abyss, Breach, Delirium …) without one shows its Atlas picture,
    as the search's texts do."""
    from poe2_atlas_looks import TREE_ART
    from poe2_lexicon_ui import league_visual
    from poe2_term_tooltip import tooltip_art_ref

    try:
        ref = tooltip_art_ref(record or {})
    except (KeyError, TypeError, ValueError):
        ref = ""
    if ref:
        return ref
    slug = _league_slugs().get((record or {}).get("id"))
    return TREE_ART.get(slug) or league_visual(slug)[1] or ""


@lru_cache(maxsize=4)
def _bundled_terms(language):
    from poe2_lexicon import merge_published_lexicon
    from poe2_term_tooltip import tooltip_terms

    lexicon = merge_published_lexicon(None)
    index, exact = tooltip_terms(lexicon, language, include_ids=True)
    return lexicon, index, exact


_LIVE = {}


def term_finder(app, language):
    """text -> [(start, end, glossary record)] for a view outside the HUD: the HUD's tooltips where the app has them,
    else the lexicon the Runbook ships."""
    tips = getattr(app, "term_tips", None)
    if tips is not None and getattr(app, "language", language) == language:
        return lambda text: tips.term_entries(text)
    try:
        lexicon = app.website_lexicon() if hasattr(app, "website_lexicon") else None
    except Exception:  # noqa: BLE001 - a view keeps plain words rather than failing
        lexicon = None
    if lexicon:
        key = (id(lexicon), language)
        if key not in _LIVE:
            from poe2_term_tooltip import tooltip_terms

            _LIVE.clear()
            _LIVE[key] = (lexicon, *tooltip_terms(lexicon, language, include_ids=True))
        lexicon, index, exact = _LIVE[key]
    else:
        lexicon, index, exact = _bundled_terms(language)

    def find(text):
        from poe2_r18_features import term_key
        from poe2_term_tooltip import tooltip_spans

        return [(start, end, lexicon[index[term_key(text[start:end])][2]])
                for start, end in tooltip_spans(text, index, exact)]
    return find


# Prices --------------------------------------------------------------------------------------------------------


def unit_art(english):
    """The market's picture of a price currency by its English name (poe2_money, the one table of price words)."""
    from poe2_money import money_art

    return money_art(english)


# Building the paragraphs ---------------------------------------------------------------------------------------


def _currency(record):
    return bool(record) and (record.get("role") == "currency" or record.get("currencyId")
                             or str(record.get("imageLocal") or "").startswith("currency/"))


def prose(text, find=None, *, seen=(), inks=None):
    """The lines of `text` in the term look. find(text) -> [(start, end, record)] names the glossary terms; `seen`
    pictures are shown elsewhere already (the tooltip's title); `inks` {role: colour} overrides a role's colour (the
    Well's offers: a modifier's words in the colour of its desecration)."""
    shown = set(seen)
    return [_paragraph(line, find, shown, inks or {}) for line in str(text or "").split("\n")]


def _paragraph(value, find, shown, inks):
    from poe2_overlay_base import LEXICON_ROLE_COLORS

    marks, before, after, taken, drop = [], {}, {}, [], []

    def free(start, end):
        return all(end <= left or start >= right for left, right in taken)

    def price(number, word, art):
        """The bold number with the currency's picture behind it; the currency's name gives way to the picture."""
        marks.append((*number, None, True))
        after[number[1]] = art
        drop.append((number[1], word[1]))
        taken.append((number[0], word[1]))

    # The words of a price's currency as poe2_money finds them, whole names ("2 Divine Orbs") included.
    for first, last, left, right, currency in money_spans(value, full=True):
        art = unit_art(currency)
        if art:
            price((first, last), (left, right), art)
        else:
            marks.extend(((first, last, None, True), (left, right, LEXICON_ROLE_COLORS.get("currency"), False)))
            taken.append((first, right))
    for start, end, record in (find(value) if find else ()):
        if not free(start, end):
            continue
        art = term_art(record)
        number = re.search(rf"({NUMBER})\s+$", value[:start]) if _currency(record) else None
        if art and number and free(number.start(1), number.end(1)):
            # "1 Orb of Augmentation" is a price as well.
            price(number.span(1), (start, end), art)
            continue
        ink = inks.get((record or {}).get("role")) or term_color(record)
        if ink:
            marks.append((start, end, ink, False))
        if art and art not in shown:
            before[start] = art
            shown.add(art)
        taken.append((start, end))
    for found in NUMBERS.finditer(value):
        if free(*found.span()):
            marks.append((*found.span(), None, True))
            taken.append(found.span())
    if drop:
        value, marks, before, after = _without(value, drop, marks, before, after)
    return Paragraph(value, sorted(marks), before, after)


def _without(value, drop, marks, before, after):
    """The text without the dropped ranges (a price's currency name), positions moved along."""
    def moved(position):
        return position - sum(min(end, position) - start for start, end in drop if start < position)

    kept, cursor = [], 0
    for start, end in sorted(drop):
        kept.append(value[cursor:start])
        cursor = end
    kept.append(value[cursor:])
    marks = [(moved(start), moved(end), ink, bold) for start, end, ink, bold in marks if moved(end) > moved(start)]
    return ("".join(kept), marks, {moved(key): ref for key, ref in before.items()},
            {moved(key): ref for key, ref in after.items()})


# The widget ----------------------------------------------------------------------------------------------------


_WIDTH_LIMIT = 8000  # widths kept per font, at most about 2 MB; then the font starts over


class _Face:
    """A font of the labels and what Tk measured with it once. Under X11 each `font measure` or `font metrics` takes
    up to 1 ms, and switching the item in the price check redrew its texts 16 times with about 500 measures
    (night run 22.12.2026, L263). The font is a fixed description (`actual`) nobody configures, so its sizes
    stay what Tk measured."""

    __slots__ = ("font", "_metrics", "_widths")

    def __init__(self, font):
        self.font = font
        self._metrics = None
        self._widths = {}

    def metrics(self, option):
        if self._metrics is None:
            self._metrics = self.font.metrics()
        return self._metrics[option]

    def measure(self, text):
        width = self._widths.get(text)
        if width is None:
            if len(self._widths) > _WIDTH_LIMIT:
                self._widths.clear()
            width = self._widths[text] = self.font.measure(text)
        return width


class ProseLabel(tk.Canvas):
    """A label for running text in the term look: what a tk.Label offers to its callers (text, fg, bg, font,
    wraplength, cget and configure; cget("text") is the text as written), drawn word by word on a canvas with
    coloured and bold parts and small pictures. `markup(text) -> [Paragraph]` makes the parts; without it the text
    stays plain."""

    OWN = ("text", "fg", "foreground", "font", "wraplength", "justify", "anchor", "padx", "pady", "markup")

    def __init__(self, master, *, text="", fg=None, font=None, wraplength=0, markup=None, bg=None, **options):
        for key in ("justify", "anchor", "padx", "pady", "foreground"):
            options.pop(key, None)
        options.setdefault("bd", 0)
        options.setdefault("highlightthickness", 0)
        super().__init__(master, width=1, height=1, bg=bg or master.cget("bg"), **options)
        self._own = {"text": str(text or ""), "fg": fg or "#ffffff", "font": font or "TkDefaultFont",
                     "wraplength": wraplength, "markup": markup, "justify": "left", "anchor": "w", "padx": 0,
                     "pady": 0}
        self._fonts = {}
        self._images = {}
        self.paragraphs = []
        self._redraw()

    # tk.Label's options -------------------------------------------------------------------------------------

    def configure(self, cnf=None, **options):
        if isinstance(cnf, str):
            if cnf in self.OWN:
                return (cnf, cnf, cnf, "", self.cget(cnf))
            return super().configure(cnf)
        if isinstance(cnf, dict):
            options = {**cnf, **options}
        own = {("fg" if key == "foreground" else key): options.pop(key) for key in list(options) if key in self.OWN}
        if options:
            super().configure(**options)
        if own:
            changed = any(self._own.get(key) != value for key, value in own.items())
            self._own.update(own)
            if changed:
                self._redraw()
        return None

    config = configure

    def cget(self, key):
        key = "fg" if key == "foreground" else key
        if key in self._own:
            return self._own[key]
        return super().cget(key)

    def __getitem__(self, key):
        return self.cget(key)

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    # Drawing --------------------------------------------------------------------------------------------------

    def _font(self, bold):
        spec = self._own["font"]
        key = (str(spec), bold)
        if key not in self._fonts:
            # A font described as a tuple is the same on every label of this Tk root: made and measured once for
            # all of them. A named font or a Font object may change; such a label keeps its own as before.
            shared = self._root().__dict__.setdefault("_prose_faces", {}) if isinstance(spec, tuple) else None
            face = shared.get(key) if shared is not None else None
            if face is None:
                actual = tkfont.Font(root=self, font=spec).actual()
                if bold:
                    actual["weight"] = "bold"
                face = _Face(tkfont.Font(root=self, **actual))
                if shared is not None:
                    shared[key] = face
            self._fonts[key] = face
        return self._fonts[key]

    def _picture(self, ref, size):
        key = (ref, size)
        if key not in self._images:
            self._images[key] = build_icon(self, ref, size)
        return self._images[key]

    def _redraw(self):
        text = self._own["text"]
        markup = self._own["markup"]
        try:
            self.paragraphs = markup(text) if markup and text else [Paragraph(line) for line in text.split("\n")]
        except Exception:  # noqa: BLE001 - a text without its colours beats an empty one
            import logging

            logging.exception("Fließtext ohne Formatierung.")
            self.paragraphs = [Paragraph(line) for line in text.split("\n")]
        self.delete("all")
        if not text:
            super().configure(width=1, height=1)
            return
        regular, strong = self._font(False), self._font(True)
        line_height = regular.metrics("linespace")
        size = max(8, regular.metrics("ascent"))
        space = regular.measure(" ")
        limit = int(self._own["wraplength"] or 0)
        ink = self._own["fg"]
        y, widest = 0, 1
        for paragraph in self.paragraphs:
            x, value = 0, paragraph.text
            for word in re.finditer(r"\S+", value):
                parts = self._parts(paragraph, *word.span(), ink, regular, strong, size)
                width = sum(face.measure(value[left:right]) + (lead.width() + GAP if lead else 0)
                            + (tail.width() + GAP if tail else 0) for left, right, _, face, lead, tail in parts)
                if limit and x > 0 and x + width > limit:
                    x = 0
                    y += line_height
                for left, right, color, face, lead, tail in parts:
                    if lead:
                        self.create_image(x, y + line_height / 2, image=lead, anchor="w")
                        x += lead.width() + GAP
                    self.create_text(x, y, text=value[left:right], fill=color, font=face.font, anchor="nw")
                    x += face.measure(value[left:right])
                    if tail:
                        x += GAP
                        self.create_image(x, y + line_height / 2, image=tail, anchor="w")
                        x += tail.width()
                widest = max(widest, x)
                x += space
            y += line_height
        super().configure(width=min(widest, limit) if limit else widest, height=max(1, y))

    def _parts(self, paragraph, start, end, ink, regular, strong, size):
        """(start, end, colour, font, picture before, picture behind) of each part of the word start:end."""
        cuts = {start, end}
        for left, right, _, _ in paragraph.marks:
            if left < end and right > start:
                cuts.update((max(left, start), min(right, end)))
        # A price's picture behind its number stands inside the word "1." as well.
        cuts.update(key for key in (*paragraph.before, *paragraph.after) if start < key < end)
        edges = sorted(cuts)
        parts = []
        for left, right in zip(edges, edges[1:]):
            mark = next((m for m in paragraph.marks if m[0] < right and m[1] > left), None)
            lead = self._picture(paragraph.before[left], size) if left in paragraph.before else None
            tail = self._picture(paragraph.after[right], size) if right in paragraph.after else None
            parts.append((left, right, mark[2] if mark and mark[2] else ink,
                          strong if mark and mark[3] else regular, lead, tail))
        return parts


def prose_label(parent, app, language, *, seen=(), inks=None, **options):
    """A ProseLabel whose words take the term look of the app's glossary in `language`."""
    find = term_finder(app, language)
    text = options.pop("text", "")
    label = ProseLabel(parent, **options)
    label.configure(markup=lambda value: prose(value, find, seen=seen, inks=inks), text=text)
    return label


__all__ = ["Paragraph", "ProseLabel", "prose", "prose_label", "term_art", "term_color", "term_finder"]
