"""Prices with the currency's picture, never its word: "17 [Chaos Orb]", not "17 Chaos" or "≈ 1.7 Chaos je Map"
(Fabi, mehrfach bis 22.12.2026: "Chaos soll … das Icon bekommen und zwar nach wie vor immer und überall";
AGENTS.md). The one place that knows the words the Runbook writes behind a price, finds them in a text and puts the
currency's picture in their place. Every view shows its prices through it:

- show_money / money_label: one amount in a label, the number with the currency's picture behind it (the hideout's
  market, the price check's listings, the market's rates, the Runebook, the stash value).
- money_text: a label of running text whose prices show their pictures ("Angebote ab 10 [Exalted]"); it takes
  text= and configure(text=) like a tk.Label.
- money_into_text: the same in a tk.Text once its words are written (the Atlas and Farm panels).
- money_spans: where the words of the prices stand in a text, for the canvases that draw their words themselves
  (pack_message in the guide, poe2_prose in the price check, the Atlas canvases).

Data keeps the words ("5.5 Chaos" from poe2_tablets.price_label, "1,5 Div" in the price rules' sentences): the
pictures come in where the text is drawn. The word stays only where Tk can draw no picture: a window title, the text
of a plain tooltip, the Trade's search. tests/test_currency_icons.py keeps new code from writing a price's word
anywhere else."""

from __future__ import annotations

import re
import tkinter as tk
from functools import lru_cache

CHAOS, EXALTED, DIVINE, ANNULMENT = "Chaos Orb", "Exalted Orb", "Divine Orb", "Orb of Annulment"

# The short words the Runbook writes behind a price's number, in every language: poe2_tablets.price_parts ("Chaos",
# "Ex"), the price rules' and the Well's sentences (poe2_price_rules.SHORT: "Div", "Chaos", "Ex"), the price check's
# short names (poe2_price_summary.SHORT_UNITS) and the unit switches' names ("Göttlich", "Erhaben").
WORDS = {"Chaos": CHAOS, "Ex": EXALTED, "Exalted": EXALTED, "Erhabene": EXALTED, "Erhaben": EXALTED,
         "Div": DIVINE, "Divine": DIVINE, "Göttliche": DIVINE, "Göttlich": DIVINE,
         "Annulment": ANNULMENT, "Annullierung": ANNULMENT}

# A number as prices write it: "17", "1,4", "1.7", "1.234", "10–14", "<1", "<0,1"; never a share ("13% Chaos").
NUMBER = r"<?\d+(?:[.,]\d+)*(?:\s?[–-]\s?\d+(?:[.,]\d+)*)?"
# Words behind "Chaos" that make it a damage type or a name, not a price: "29 Chaos Damage", "+13% Chaos Res",
# "gain 2 Chaos Surges" (Spire of Ire).
NOT_MONEY = (r"(?![ \u00a0]+(?:[Dd]amage|[Ss]chaden|[Rr]es(?:istances?)?\b|[Ww]iderst|DoT\b|[Dd]ot\b|[Ss]pells?\b|"
             r"[Ss]kills?\b|[Ii]noculation|[Ii]nfusion|[Ss]pire|[Ss]urges?\b|[Bb]olts?\b|[Bb]lessings?\b|"
             r"[Ss]plitter|[Ss]hards?\b|[Oo]rbs?\b|Sphären?\b))")


def _currency_names():
    """{full name: currency} of the market's price currencies, English and German, one and more."""
    try:
        from poe2_market import MARKET_UNITS
    except ImportError:  # pragma: no cover - the market ships with every build
        MARKET_UNITS = {}
    names = {}
    for english, german in MARKET_UNITS.items():
        plural = english.replace("Orb", "Orbs", 1)
        german_plural = german.replace("sphäre", "sphären").replace("Sphäre", "Sphären")
        for name in (english, plural, german, german_plural):
            names[name] = english
    return names


@lru_cache(maxsize=2)
def unit_words(full=False):
    """{word: English currency} of the words a price's unit can be written as. `full` adds the currencies' whole
    names ("Divine Orbs", "Chaossphäre"): the price check's sentences name them so, the guide's texts name rewards so
    ("gibt 3 Erhabene Sphären"), which stay words."""
    return {**WORDS, **(_currency_names() if full else {})}


@lru_cache(maxsize=2)
def _pattern(full):
    units = "|".join(map(re.escape, sorted(unit_words(full), key=len, reverse=True)))
    after = rf"(?P<unit>{units})(?![\w-]){NOT_MONEY}"
    return re.compile(rf"(?<![\w.,])(?:(?P<number>{NUMBER})(?!\s?%)[ \u00a0]*|(?P<per>je|per|pro)[ \u00a0]+){after}")


def money_spans(text, *, full=False):
    """[(number start, number end, unit start, unit end, currency)] of every price in `text` whose unit is written as
    a word: "≈ 1.7 Chaos je Map", "77 Stück je Erhabene" (the number then stands before "je": none, its span empty
    at "je"'s end). Damage types ("29 Chaos Damage") and shares ("13% Chaos") are no prices."""
    found = []
    for match in _pattern(bool(full)).finditer(str(text or "")):
        number = match.span("number") if match.group("number") else (match.end("per"), match.end("per"))
        found.append((*number, *match.span("unit"), unit_words(bool(full))[match.group("unit")]))
    return found


def money_parts(text, *, full=False):
    """The text in pieces (words, currency): a price's unit as ("", currency) where its currency has a picture,
    everything else as (words, None) with the space before the unit kept ("≈ 1.7 ", CHAOS, " je Map")."""
    text = str(text or "")
    parts, start = [], 0
    for _first, _last, left, right, currency in money_spans(text, full=full):
        if not money_art(currency):
            continue
        parts.append((text[start:left], None))
        parts.append(("", currency))
        start = right
    parts.append((text[start:], None))
    return [part for part in parts if part[0] or part[1]]


@lru_cache(maxsize=32)
def money_art(currency):
    """The market's picture of a currency by its English name ("Chaos Orb") or a word of WORDS, "" without one."""
    currency = WORDS.get(currency, currency)
    try:
        from poe2_market import market_unit_art
        return market_unit_art(currency) or ""
    except (AttributeError, ImportError, KeyError, OSError, TypeError, ValueError):
        return ""


def money_word(currency, language="de"):
    """The short word of a currency, for the one case without its picture: "Chaos", "Ex", "Div"."""
    from poe2_price_rules import SHORT

    currency = WORDS.get(currency, currency)
    return SHORT.get(currency) or (_short_name(currency, language) if currency else "")


def _short_name(currency, language):
    from poe2_price_summary import unit_label

    return unit_label(currency, language)


# Labels -----------------------------------------------------------------------------------------------------------


def show_money(label, number, currency, size, *, space=False, padx=None, language="de"):
    """Puts a price into a tk.Label: the number, the currency's picture behind it (compound right); its short word
    only where the currency has no picture. `size` the picture's pixels, `space` a space between number and picture,
    `padx` the label's own padding beside them. Keeps the picture on the label (label.image) and the price
    (label.money = (number, currency))."""
    from poe2_build_art import build_icon

    number = str(number)
    image = build_icon(label, money_art(currency), size) if currency else None
    extra = {"padx": padx} if padx is not None else {}
    if image:
        label.configure(text=number + " " if space else number, image=image, compound="right", **extra)
    else:
        word = money_word(currency, language) if currency else ""
        label.configure(text=f"{number} {word}".strip(), image="", compound="none", **extra)
    label.image = image
    label.money = (number, currency)
    return label


def money_label(parent, number, currency, *, size, font=None, fg=None, bg=None, space=False, padx=None,
                language="de", **options):
    """A new tk.Label with a price (show_money): the number in `font`, the currency's picture behind it."""
    options.setdefault("bd", 0)
    options.setdefault("pady", 0)
    label = tk.Label(parent, bg=bg or parent.cget("bg"), fg=fg or "#ffffff", padx=0,
                     **({"font": font} if font else {}), **options)
    return show_money(label, number, currency, size, space=space, padx=padx, language=language)


def money_markup(text, *, full=False):
    """The lines of `text` as poe2_prose paragraphs with each price's unit as its picture: no colours, no bold."""
    from poe2_prose import Paragraph

    paragraphs = []
    for line in str(text or "").split("\n"):
        drop, after = [], {}
        for first, last, left, right, currency in money_spans(line, full=full):
            art = money_art(currency)
            if art:
                drop.append((last, right))
                after[last] = art
        if not drop:
            paragraphs.append(Paragraph(line))
            continue
        kept, cursor, moved = [], 0, {}
        for start, end in drop:
            kept.append(line[cursor:start])
            moved[start] = sum(len(part) for part in kept)
            cursor = end
        kept.append(line[cursor:])
        paragraphs.append(Paragraph("".join(kept), [], {}, {moved[key]: art for key, art in after.items()}))
    return paragraphs


def money_text(parent, text="", *, full=False, **options):
    """A label for running text whose prices show the currency's picture instead of its word, with what a tk.Label
    offers its callers (text, fg, bg, font, wraplength, cget and configure): poe2_prose.ProseLabel."""
    from poe2_prose import ProseLabel

    return ProseLabel(parent, text=text, markup=lambda value: money_markup(value, full=full), **options)


# tk.Text ----------------------------------------------------------------------------------------------------------


def money_into_text(widget, start, end="end-1c", *, full=False):
    """Puts the currency's picture in place of each price's unit word between `start` and `end` of a tk.Text, once
    its words, colours and tags are written; the picture as high as the line's font, the word's tags on it. The
    pictures stay on the widget (widget.money_images). Returns how many it put in."""
    from tkinter import font as tkfont

    from poe2_build_art import build_icon

    origin = widget.index(start)
    spans = [span for span in money_spans(widget.get(origin, end), full=full) if money_art(span[4])]
    images = widget.__dict__.setdefault("money_images", {})
    heights = {}  # measured anew: the HUD's zoom changes a font under its name
    for _first, _last, left, right, currency in reversed(spans):
        first, last = f"{origin}+{left}c", f"{origin}+{right}c"
        tags = widget.tag_names(first)
        face = next((font for font in (widget.tag_cget(tag, "font") for tag in reversed(tags)) if font),
                    widget.cget("font"))
        if str(face) not in heights:
            try:
                heights[str(face)] = max(10, round(tkfont.Font(root=widget, font=face).metrics("linespace") * .95))
            except (tk.TclError, TypeError, ValueError):
                heights[str(face)] = 16
        size = heights[str(face)]
        image = images.get((currency, size))
        if image is None:
            image = images[(currency, size)] = build_icon(widget, money_art(currency), size)
        if not image:
            continue
        widget.delete(first, last)
        widget.image_create(first, image=image, align="center", padx=max(1, size // 10))
        for tag in tags:
            widget.tag_add(tag, first)
    return len(spans)


__all__ = ["CHAOS", "DIVINE", "EXALTED", "WORDS", "money_art", "money_into_text", "money_label", "money_markup",
           "money_parts", "money_spans", "money_text", "money_word", "show_money", "unit_words"]
