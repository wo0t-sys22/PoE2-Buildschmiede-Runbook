"""The word of a modifier that says what it is about, in that stat's colour (Fabi's choice B, 21.12.2026: "die Affixe
färben nach Feuer, Cold, Leben usw."): "+38% zu Feuerwiderstand", "+128 to maximum Life".

stat_words() splits a line into words and colours the stat's word; StatCaption draws them like a wrapping tk.Label
(text, fg, wraplength, cget/configure), so a row of the price check keeps its layout and only gains the colour.
"""
from __future__ import annotations

import tkinter as tk

from poe2_overlay_theme_art import mix_color

# The colours of the build values window (poe2_build_values_ui.STAT_COLORS), so a stat looks alike in both.
STAT_COLORS = {"fire": "#eb9778", "cold": "#8ec1ec", "lightning": "#e1c46d", "chaos": "#d6a1e9", "life": "#ce7775",
               "mana": "#7798d1", "energyShield": "#75b9be", "spirit": "#d5bb79", "strength": "#e69588",
               "dexterity": "#9bc68c", "intelligence": "#97b9e8", "physical": "#d3c7b5"}
# German stat words start compounds ("Feuerwiderstand", "Lebensregeneration", "physischen").
GERMAN_STARTS = (("feuer", "fire"), ("kälte", "cold"), ("blitz", "lightning"), ("chaos", "chaos"),
                 ("leben", "life"), ("mana", "mana"), ("energieschild", "energyShield"), ("geist", "spirit"),
                 ("stärke", "strength"), ("geschick", "dexterity"), ("intelligenz", "intelligence"),
                 ("physisch", "physical"))
# English stat words stand alone: "Fire" yes, "Fires 2 additional Projectiles" no.
ENGLISH_WORDS = {"fire": "fire", "cold": "cold", "lightning": "lightning", "chaos": "chaos", "life": "life",
                 "mana": "mana", "spirit": "spirit", "strength": "strength", "dexterity": "dexterity",
                 "intelligence": "intelligence", "physical": "physical"}
LEADING, TRAILING = "(+[„\"'", ")],.;:!?“\"'%"
# How far a stat's colour fades toward the ground on a muted line ("in Σ enthalten").
MUTED_SHARE = .4


def _kind(core):
    folded = core.casefold()
    if folded in ENGLISH_WORDS:
        return ENGLISH_WORDS[folded]
    return next((kind for start, kind in GERMAN_STARTS if folded.startswith(start)), None)


def stat_words(text):
    """[[(part, kind or None), …] per word, with "\\n" as a word of its own]: the stat's word is coloured without the
    punctuation around it, "Energy Shield" as one."""
    words = []
    for number, line in enumerate(str(text).split("\n")):
        if number:
            words.append("\n")
        tokens = line.split()
        cores = [token.strip(LEADING + TRAILING).casefold() for token in tokens]
        for index, token in enumerate(tokens):
            lead = len(token) - len(token.lstrip(LEADING))
            core = token[lead:].rstrip(TRAILING)
            tail = token[lead + len(core):]
            kind = _kind(core) if core else None
            # "Energy Shield" is one stat in two words.
            if (cores[index] == "energy" and cores[index + 1:index + 2] == ["shield"]
                    or cores[index] == "shield" and index and cores[index - 1] == "energy"):
                kind = "energyShield"
            if kind is None:
                words.append([(token, None)])
                continue
            words.append([(part, part_kind) for part, part_kind in ((token[:lead], None), (core, kind), (tail, None))
                          if part])
    return words


def has_stat_word(text):
    return any(kind for word in stat_words(text) if word != "\n" for _, kind in word)


class StatCaption(tk.Canvas):
    """A wrapping line of text with its stat word coloured; answers like the tk.Label it stands in for."""

    def __init__(self, parent, text, *, font, fg, bg, colors=STAT_COLORS):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=1, height=1, takefocus=0)
        self._text, self._font, self._fg, self._normal, self._colors = str(text), font, fg, fg, colors
        self._wrap = 0
        self._words = stat_words(self._text)
        self._sizes = {}
        self._drawn = None
        self._draw()

    # tk.Label's options the rows use ---------------------------------------------------------------------------
    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
            cnf = None
        redraw = False
        for key in ("fg", "foreground"):
            if key in kw:
                self._fg = kw.pop(key)
                redraw = True
        if "wraplength" in kw:
            wrap = self.winfo_pixels(kw.pop("wraplength"))
            redraw = redraw or wrap != self._wrap
            self._wrap = wrap
        if "text" in kw:
            self._text = str(kw.pop("text"))
            self._words = stat_words(self._text)
            redraw = True
        if "font" in kw:
            self._font = kw.pop("font")
            self._sizes = {}
            redraw = True
        for key in ("justify", "anchor", "padx", "pady", "image", "compound"):
            kw.pop(key, None)
        result = super().configure(cnf, **kw) if (cnf or kw) else None
        if redraw:
            self._draw()
        return result

    config = configure

    def cget(self, key):
        if key in ("fg", "foreground"):
            return self._fg
        if key == "text":
            return self._text
        if key == "wraplength":
            return self._wrap
        if key == "font":
            return self._font
        if key in ("image", "compound", "justify", "anchor"):
            return ""
        return super().cget(key)

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    # Drawing ---------------------------------------------------------------------------------------------------
    def _measure(self, text):
        size = self._sizes.get(text)
        if size is None:
            size = self._sizes[text] = int(self.tk.call("font", "measure", self._font, "-displayof", self, text))
        return size

    def _ink(self, kind):
        if kind is None or kind not in self._colors:
            return self._fg
        color = self._colors[kind]
        return color if self._fg == self._normal else mix_color(color, self.cget("bg"), MUTED_SHARE)

    def _cut(self, word):
        """(what of the word fits a line, the rest), after its last hyphen there if it has one; None when nothing is
        left to cut."""
        letters = [(letter, kind) for part, kind in word for letter in part]
        whole = "".join(letter for letter, _ in letters)
        fits = next((end for end in range(len(whole) - 1, 0, -1) if self._measure(whole[:end]) <= self._wrap), 1)
        end = whole.rfind("-", 1, fits) + 1 or fits
        if not 0 < end < len(whole):
            return None

        def joined(row):
            parts = []
            for letter, kind in row:
                if parts and parts[-1][1] == kind:
                    parts[-1] = parts[-1][0] + letter, kind
                else:
                    parts.append((letter, kind))
            return tuple(parts)
        return joined(letters[:end]), joined(letters[end:])

    def _draw(self):
        line_height = int(self.tk.call("font", "metrics", self._font, "-displayof", self, "-linespace"))
        space = self._measure(" ")
        lines, x, widest = [[]], 0, 0
        for word in self._words:
            if word == "\n":
                lines.append([])
                x = 0
                continue
            width = sum(self._measure(part) for part, _ in word)
            while 0 < self._wrap < width and (cut := self._cut(word)):
                # Longer than a whole line ("Lebenswiederherstellungs-Rate" in a narrow window): it breaks inside.
                if lines[-1]:
                    lines.append([])
                lines[-1].append((0, cut[0]))
                lines.append([])
                x, word = 0, cut[1]
                widest = max(widest, sum(self._measure(part) for part, _ in cut[0]))
                width = sum(self._measure(part) for part, _ in word)
            if lines[-1] and self._wrap > 0 and x + space + width > self._wrap:
                lines.append([])
                x = 0
            if lines[-1]:
                x += space
            lines[-1].append((x, word))
            x += width
            widest = max(widest, x)
        state = (self._text, self._fg, self._wrap, str(self._font), tuple(len(line) for line in lines))
        if state == self._drawn:
            return
        self._drawn = state
        self.delete("all")
        for row, line in enumerate(lines):
            y = row * line_height
            for x, word in line:
                for part, kind in word:
                    self.create_text(x, y, text=part, anchor="nw", font=self._font, fill=self._ink(kind))
                    x += self._measure(part)
        super().configure(width=max(1, widest), height=max(1, len(lines)) * line_height)
