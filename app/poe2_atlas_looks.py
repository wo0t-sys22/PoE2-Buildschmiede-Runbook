"""The drawn pieces of the Atlas pages, the HUD's and the planner's: smooth edges on canvases, colours and letters.

The round shapes are RGBA pictures made here; Tk 8.6 blends their alpha into whatever lies below. Rounded boxes are
four such corners and plain rectangles, so they stay cheap at any size. The art comes from the Runbook's packs
(poe2_build_art). Every widget draws itself again at its width and sets its own height.

Edges (Fabi, 18.12.2026: "die Linien müssen schärfer werden, mehr 4K"): on the Windows HUD poe2_round_art draws every
edge without half tones, because a half tone over the colour key stays on screen as a dark fringe. The Painter keeps
the half tones wherever a shape lies on a colour of its own (a card, a bar, a disc), and a shape that lies on the
colour key itself gets a dark halo one pixel wider below it: its smooth edge blends into the halo, and only the halo's
hard edge meets the key.
"""

from __future__ import annotations

import re
import tkinter as tk
import tkinter.font as tkfont
from contextlib import contextmanager

from poe2_atlas_tree import GOAL_BY_KEY
from poe2_build_art import build_icon
from poe2_money import money_art, money_parts as _money_parts, money_spans as _money_spans
from poe2_overlay_theme_art import mix_color
from poe2_round_art import corner, disc, hard_edges, hold_font, ring, set_hard_edges

# Colours of Fabi's choice (18.12.2026, Doku/Entwurf-Farben: direction B with the website's blue): grey is the
# ground, dark blue only for what is chosen, muted sand only for the main button, icons and headings light. Gold is
# never a surface, an edge or a ring.
SAND, SAND_TEXT = "#b9a482", "#1d1607"  # the main button only
SELECT, SELECT_LINE = "#213245", "#354a60"  # a chosen tab, tile or pick
ICON_LIGHT, TEXT_LIGHT = "#d6d9de", "#f0ede7"
GOLD_TEXT = SAND_TEXT  # dark glyphs on a light badge
# The art and colour of each sub-tree: the league colours of the Lexicon, light grey for the Atlas tree.
# The Atlas tree as the game's own Atlas button (AtlasButtonMain from the client, as the reader's "Atlas Tree" tab).
TREE_ART = {"atlas": "topics/atlas-tree-button.png", "breach": "topics/breach.webp", "delirium": "atlas/delirium.webp",
            "ritual": "topics/ritual.webp", "expedition": "atlas/expedition.webp", "abyss": "atlas/abyss.webp",
            "temple": "atlas/atziris-temple.webp"}
TREE_COLORS = {"atlas": ICON_LIGHT, "breach": "#e1a0e4", "delirium": "#b9aff6", "ritual": "#f09baa",
               "expedition": "#edc482", "abyss": "#b8d77d", "temple": "#f6a08a"}
ATLAS_GOAL_COLORS = {"currency": "#edc482", "runes": "#8bd4dd", "bases": "#efb287", "levelling": "#abd889",
                     "waystones": "#ebecef", "tablets": "#c5b49b", "essences": "#83caee",
                     "bosses": "#e39a8c", "spirits": "#9fd8a4"}
EXPLORE_COLOR = "#c9c3b6"
# Mechanics of a farm setup beside the trees, for the planner (layout B) and the HUD's Farm tab (card C), Fabi's choice
# of 20.12.2026: a chip in the mechanic's colour. Irradiated amber is a proposal still to check in game; the masters
# keep colours of their own.
MECHANIC_COLORS = {**TREE_COLORS, "irradiated": "#eab04f", "doryani": "#e5877f", "hilda": "#8bb8ef",
                   "jado": "#e5c779",
                   # Rogue Exiles warm, the city maps a cool stone grey (planner layout B, 20.12.2026).
                   "exile": "#e39b7b", "city": "#aebfd2"}
STATUS_COLORS = {"ok": "#8fc27a", "change": "#e3a84c", "open": "#e27a69", "free": "#6d6a63"}
DISC = "#1b1d21"
COLOR_KEY = "#010101"  # TRANSPARENT of the HUD, the Windows colour key
HALO = "#0e0f11"  # below a shape that lies on the colour key
# Verdict levels of a rating: weak, fair, good, specialised.
LEVEL_COLORS = ("#e27a69", "#d9a441", "#8fb8de", "#8fc27a")


def mechanic_chip(key, surface):
    """(fill, text colour) of a mechanic's chip: 17 % of its colour on the card's surface, the text in the colour."""
    color = MECHANIC_COLORS.get(key, EXPLORE_COLOR)
    return mix_color(surface, color, .17), color


def goal_color(key):
    goal = GOAL_BY_KEY.get(key)
    if goal is None:
        return EXPLORE_COLOR
    return ATLAS_GOAL_COLORS.get(key) or TREE_COLORS.get(goal.tree, EXPLORE_COLOR)


# Text -----------------------------------------------------------------------------------------------------------
def _font_object(widget, font):
    """A font tuple as a Font to measure with, kept per Tk root (each test and window has its own)."""
    if hasattr(font, "measure"):
        return font
    root = widget._root()
    fonts = root.__dict__.setdefault("_atlas_fonts", {})
    key = str(font)
    if key not in fonts:
        if isinstance(font, tuple) and len(font) > 1 and font[1] < 0:
            # tkinter resolves a described font to points; a size in pixels then measures up to 5 % off its text.
            style = " ".join(font[2:]).split()
            fonts[key] = tkfont.Font(root=root, family=font[0], size=font[1], overstrike="overstrike" in style,
                                     underline="underline" in style, weight="bold" if "bold" in style else "normal",
                                     slant="italic" if "italic" in style else "roman")
        else:
            fonts[key] = tkfont.Font(root=root, font=font)
        hold_font(root, fonts[key])
    return fonts[key]


_MEASURE_LIMIT = 8000  # widths kept per Tk root, at most about 2 MB; then the cache starts over


def _measures(widget, font):
    """Widths and line heights measured with a font tuple, kept per Tk root like the fonts: under X11 each Tk measure
    takes about 1 ms, and a strategy in the Atlas planner measured over 200 texts (night run 21.12.2026). A Font
    object can change its size, so only described fonts are kept."""
    if hasattr(font, "measure"):
        return None
    cache = widget._root().__dict__.setdefault("_atlas_measures", {})
    if len(cache) > _MEASURE_LIMIT:
        cache.clear()
    return cache


def measure(widget, font, text):
    cache = _measures(widget, font)
    if cache is None or not isinstance(text, str):
        return _font_object(widget, font).measure(text)
    key = (str(font), text)
    width = cache.get(key)
    if width is None:
        width = cache[key] = _font_object(widget, font).measure(text)
    return width


def linespace(widget, font):
    cache = _measures(widget, font)
    if cache is None:
        return _font_object(widget, font).metrics("linespace")
    key = (str(font), None)
    height = cache.get(key)
    if height is None:
        height = cache[key] = _font_object(widget, font).metrics("linespace")
    return height


# The words of a text, a level with its number as one: no line ends with "(Stufe" and starts the next with "1)".
WORDS = re.compile(r"\S*(?:[Ss]tufe|[Ll]evel|Etage|[Ff]loor|Akt|Act|[Tt]ier) (?=\d)\S+|\S+")


GLUE = "\u2060"  # holds a number and its unit on one line (wrap_money)


def wrap_lines(widget, font, text, width):
    """The text in lines no wider than width, broken at spaces and after hyphens (Tk breaks only at spaces); a
    single word wider than width stays whole, a level and its number (WORDS) part only where one line is too short."""
    words = []  # (whether it belongs to the piece before it, piece): "Kälte- oder" keeps its space
    for word in (part for unit in WORDS.findall(text)
                 for part in (unit.split() if " " in unit and measure(widget, font, unit) > width else (unit,))):
        parts = word.split("-")
        pieces = [*(part + "-" for part in parts[:-1]), *filter(None, parts[-1:])]
        words.extend((bool(index), piece) for index, piece in enumerate(pieces))
    lines, line = [], ""
    for glued, word in words:
        joined = f"{line}{'' if not line or glued else ' '}{word}"
        # wrap_money's glue is drawn as a space: Windows measures it as nothing, and the line stood over the edge.
        if line and measure(widget, font, joined.replace(GLUE, " ")) > width:
            lines.append(line)
            line = word
        else:
            line = joined
    if line:
        lines.append(line)
    return lines


def fit(widget, font, text, width):
    """The text cut with … to fit a width."""
    if measure(widget, font, text) <= width:
        return text
    while text and measure(widget, font, text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def fit_middle(widget, font, text, width):
    """The text cut with … before its end: a name's last words, or its bracket, tell it from the others."""
    if measure(widget, font, text) <= width:
        return text
    bracket = len(text) - text.rfind("(") if text.endswith(")") else 0
    for kept in range(len(text) - 1, 1, -1):
        end = bracket if 0 < bracket <= kept * 2 // 3 else kept // 2
        cut = text[:kept - end].rstrip() + "…" + text[len(text) - end:].lstrip()
        if measure(widget, font, cut) <= width:
            return cut
    return "…"


# Prices: the currency's picture instead of its word (Fabi, again 22.12.2026: "Chaos soll wieder das Icon bekommen und
# zwar nach wie vor immer und überall"; AGENTS.md). The views keep the word ("≈ 3.2 Chaos je Tablet"), the canvases
# draw the picture where a unit stands after its number: "≈ 3.2 [Chaos Orb] je Tablet". Which words are prices and
# their pictures: poe2_money, the one table for the whole Runbook.


def money_parts(text):
    """The text in pieces (words, currency) as poe2_money.money_parts finds its prices, a picture's currency or None
    with the words; without the space before a picture, which keeps its own room (money_icon)."""
    parts = _money_parts(text)
    cut = [(words[:-1] if unit is None and words.endswith(" ") and index + 1 < len(parts) and parts[index + 1][1]
            else words, unit) for index, (words, unit) in enumerate(parts)]
    return [part for part in cut if part[0] or part[1]]


def wrap_money(widget, font, text, width):
    """wrap_lines for a text with prices: a price's number and its currency stay on one line, the picture in place
    of the word measured like the word; so do a number and its percent sign."""
    glued = text
    for _first, last, left, _right, _currency in reversed(_money_spans(text)):
        if left > last:
            glued = glued[:last] + GLUE + glued[left:]
    glued = re.sub(r"(?<=\d) %", GLUE + "%", glued)
    return [line.replace(GLUE, " ") for line in wrap_lines(widget, font, glued, width)]


def money_icon(widget, font):
    """The size of a currency's picture in a line of the font, and the room beside it."""
    size = round(linespace(widget, font) * 1.05)
    return size, max(1, round(size / 7))


def measure_money(widget, font, text):
    """The width of a text with the units of its prices as pictures."""
    parts = money_parts(text)
    if all(unit is None for _words, unit in parts):
        return measure(widget, font, text)
    size, room = money_icon(widget, font)
    return sum(measure(widget, font, words) if unit is None else size + 2 * room for words, unit in parts)


def fit_money(widget, font, text, width):
    """The text whole where it fits with its pictures, else cut with … (fit)."""
    if measure_money(widget, font, text) <= width:
        return text
    units = [(left, right) for _first, _last, left, right, _currency in _money_spans(text)]
    end = len(text)
    while end and measure_money(widget, font, text[:end] + "…") > width:
        end -= 1
        end = next((left for left, right in units if left < end < right), end)  # never half a currency's word
    return text[:end].rstrip() + "…"


def draw_money(canvas, x, y, text, font, fill, *, anchor="w", tags=()):
    """Draws a text like create_text, the units of its prices as the currencies' pictures (canvas.paint keeps
    them); anchor as create_text's. Returns the right edge."""
    parts = money_parts(text)
    if all(unit is None for _words, unit in parts):
        item = canvas.create_text(x, y, text=text, anchor=anchor, fill=fill, font=font, tags=tags)
        box = canvas.bbox(item)
        return box[2] if box else x
    width, line = measure_money(canvas, font, text), linespace(canvas, font)
    size, room = money_icon(canvas, font)
    left = x if anchor in ("w", "nw", "sw") else x - width if anchor in ("e", "ne", "se") else x - width / 2
    middle = y + line / 2 if anchor in ("n", "nw", "ne") else y - line / 2 if anchor in ("s", "sw", "se") else y
    for words, unit in parts:
        if unit is None:
            canvas.create_text(left, middle, text=words, anchor="w", fill=fill, font=font, tags=tags)
            left += measure(canvas, font, words)
        else:
            canvas.paint.image(build_icon(canvas, money_art(unit), size), left + room + size / 2, middle, tags=tags)
            left += size + 2 * room
    return left


# Drawing --------------------------------------------------------------------------------------------------------
def _is_key(color):
    return isinstance(color, str) and color.lower() == COLOR_KEY


def _hard(paint, *args, **values):
    """A picture with hard edges inside smooth_edges: the halo, whose edge meets the colour key."""
    hard = hard_edges()
    set_hard_edges(True)
    try:
        return paint(*args, **values)
    finally:
        set_hard_edges(hard)


@contextmanager
def smooth_edges():
    """Pictures made inside keep their half tones, also on the Windows HUD (see the module text)."""
    hard = hard_edges()
    if hard:
        set_hard_edges(False)
    try:
        yield
    finally:
        if hard:
            set_hard_edges(True)


class Painter:
    """Draws the shapes on one canvas and keeps their pictures alive.

    over names the colour a shape lies on; without it the shape lies on the canvas's ground. On the colour key a
    shape gets the halo of the module text, on any other colour it keeps its smooth edge.
    """

    def __init__(self, canvas):
        self.canvas = canvas
        self.keep = []

    def reset(self):
        self.canvas.delete("all")
        self.keep.clear()

    def keyed(self, over=None):
        """True when a shape's edge would meet the colour key of the Windows HUD."""
        over = self.canvas.ground if over is None else over
        return hard_edges() and _is_key(over)

    @contextmanager
    def _edges(self, over, *colors):
        """Smooth edges for a shape, with the halo below it where it lies on the colour key. A shape that is itself
        painted in the key colour (a body seen through, a cut-out ring) keeps the hard edges: a half tone of the key
        would stay on screen as a dark fringe, the halo would fill what should be seen through."""
        if hard_edges() and any(_is_key(color) for color in colors):
            yield False
            return
        halo = self.keyed(over)
        with smooth_edges():
            yield halo

    def image(self, photo, x, y, anchor="center", tags=()):
        if photo is None:
            return None
        self.keep.append(photo)
        return self.canvas.create_image(round(x), round(y), image=photo, anchor=anchor, tags=tags)

    def disc(self, x, y, size, fill, edge=None, width=1, *, over=None, tags=()):
        """A disc centred at x, y, smooth at its edge."""
        size = round(size)
        with self._edges(over, fill, edge) as halo:
            if halo:
                self.image(_hard(disc, self.canvas, size + 2, HALO), x, y, tags=tags)
            return self.image(disc(self.canvas, size, fill, edge, width), x, y, tags=tags)

    def ring(self, x, y, size, stroke, parts, *, track=None, gap=0.0, over=None, tags=()):
        """A ring of parts (start, end, colour) centred at x, y, smooth at its edges."""
        size = round(size)
        with self._edges(over, track, *(color for *_, color in parts)) as halo:
            if halo:
                self.image(_hard(ring, self.canvas, size + 2, stroke + 2, (), track=HALO), x, y, tags=tags)
            return self.image(ring(self.canvas, size, stroke, parts, track=track, gap=gap), x, y, tags=tags)

    def box(self, x0, y0, x1, y1, radius, fill, edge=None, width=1, *, over=None, tags=()):
        """A rounded box from pixel x0, y0 up to x1, y1."""
        x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
        with self._edges(over, fill, edge) as halo:
            if halo:
                # The halo one pixel wider at every side; its own corners stay hard on the key.
                _hard(self._box, x0 - 1, y0 - 1, x1 + 1, y1 + 1, radius + 1, HALO, None, 1, tags)
            self._box(x0, y0, x1, y1, radius, fill, edge, width, tags)

    def _box(self, x0, y0, x1, y1, radius, fill, edge, width, tags):
        canvas = self.canvas
        radius = max(1, min(round(radius), (x1 - x0) // 2, (y1 - y0) // 2))
        for which, x, y in (("nw", x0, y0), ("ne", x1, y0), ("sw", x0, y1), ("se", x1, y1)):
            self.image(corner(canvas, radius, fill, edge, width, which), x, y, which, tags)
        canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, width=0, tags=tags)
        canvas.create_rectangle(x0, y0 + radius, x0 + radius, y1 - radius, fill=fill, width=0, tags=tags)
        canvas.create_rectangle(x1 - radius, y0 + radius, x1, y1 - radius, fill=fill, width=0, tags=tags)
        if edge:
            for strip in ((x0 + radius, y0, x1 - radius, y0 + width), (x0 + radius, y1 - width, x1 - radius, y1),
                          (x0, y0 + radius, x0 + width, y1 - radius), (x1 - width, y0 + radius, x1, y1 - radius)):
                canvas.create_rectangle(*strip, fill=edge, width=0, tags=tags)

    def icon(self, ref, x, y, size, *, ground=DISC, edge=None, width=1, shade=1.0, over=None, tags=()):
        """Art in a dark disc, centred at x, y."""
        size = round(size)
        self.disc(x, y, size, ground, edge, width, over=over, tags=tags)
        inner = size - 2 * max(width, 1) - max(2, size // 9)
        self.image(build_icon(self.canvas, ref, inner, shade=shade, circle=True) if ref else None, x, y, tags=tags)

    def badge(self, x, y, size, fill, glyph, font, color=GOLD_TEXT, ground=None, *, over=None, tags=()):
        """A small disc with a glyph, such as the ✓ of the chosen goal; ground draws a ring of the surface around."""
        if ground:
            self.disc(x, y, size, fill, ground, max(1, round(size / 9)), over=over, tags=tags)
        else:
            self.disc(x, y, size, fill, over=over, tags=tags)
        self.canvas.create_text(round(x), round(y), text=glyph, fill=color, font=font, tags=tags)


class LookCanvas(tk.Canvas):
    """A canvas that draws itself at its width and keeps its height to what it drew."""

    def __init__(self, parent, *, ground, px, font, height=1):
        # width=1: Tk asks 10 cm for a canvas, at 150 % more than a narrow HUD has; the row then ran past the
        # reader's right edge and was cut (Fabi, 18.12.). The rows stretch to their place, pills set their own width.
        super().__init__(parent, bg=ground, width=1, height=height, highlightthickness=0, bd=0)
        self.ground, self.px, self.font = ground, px, font
        self.paint = Painter(self)
        self.drawn_width = None
        self.commands = {}  # tag -> what a click on it does
        self.pressed = None
        self.bind("<Configure>", self._configured)
        self.bind("<ButtonPress-1>", self._press_at)
        self.bind("<ButtonRelease-1>", self._release_at)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _event: self.configure(cursor=""))
        # The HUD in click-through mode takes input only on these boxes and hands the click on (as for inline links).
        self.inline_links = True

    def _configured(self, event):
        if event.width != self.drawn_width:
            self.draw()

    def draw(self):
        # A late <Configure> or timer may still reach a canvas its page has taken down.
        width = self.winfo_width() if self.winfo_exists() else 0
        if width <= 1:
            return
        self.drawn_width = width
        self.paint.reset()
        self.commands.clear()
        height = self.render(width)
        if height and int(self["height"]) != round(height):
            self.configure(height=round(height))

    def render(self, width):  # pragma: no cover - every widget has its own
        return 0

    def click(self, tag, command):
        self.commands[tag] = command

    def press(self, tag):
        """What a click on the tag does, also without a pointer."""
        self.commands[tag]()

    @property
    def link_boxes(self):
        boxes = []
        for tag in self.commands:
            box = self.bbox(tag)
            if box:
                boxes.append((*box, tag))
        return boxes

    def tag_at(self, x, y):
        for item in reversed(self.find_overlapping(x, y, x + 1, y + 1)):
            for tag in self.gettags(item):
                if tag in self.commands:
                    return tag
        return None

    def tags_at(self, x, y):
        """The tags of all that lies there, the uppermost first: a large canvas is searched once per movement."""
        return [tag for item in reversed(self.find_overlapping(x, y, x + 1, y + 1)) for tag in self.gettags(item)]

    def _motion(self, event, tags=None):
        tags = self.tags_at(event.x, event.y) if tags is None else tags
        cursor = "hand2" if any(tag in self.commands for tag in tags) else ""
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    def _press_at(self, event):
        self.pressed = self.tag_at(event.x, event.y)
        if self.pressed:
            self.hold(self.pressed)

    def _release_at(self, event):
        pressed, self.pressed = self.pressed, None
        if self.let_go():
            return
        tag = self.tag_at(event.x, event.y)
        # A click handed on by the HUD comes without its press.
        if tag and pressed in (None, tag):
            self.commands[tag]()

    def hold(self, tag):
        """A press on a tag; widgets that repeat while held start here."""

    def let_go(self):
        """True when the release ended a hold that has already acted."""
        return False


class PointsRow(LookCanvas):
    """The points one has in the shown sub-tree: − value / most +, 0 and All."""

    def __init__(self, parent, *, ground, control, line, text, muted, px, font, on_step, on_all, label, all_label,
                 big=False, on_none=None):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(64 if big else 34))
        self.control, self.line, self.text_color, self.muted = control, line, text, muted
        self.on_step, self.on_all, self.on_none = on_step, on_all, on_none
        self.label, self.all_label, self.big = label, all_label, big
        self.value, self.most = 0, 0
        self.pending, self.repeat_job = 0, None
        self.steps = {}

    def show(self, value, most, label=None):
        self.value, self.most = value, most
        self.pending = 0
        if label:
            self.label = label
        self.draw()

    def shown(self):
        return max(0, min(self.most, self.value + self.pending))

    def needed(self):
        """The width of the small row without a label."""
        texts = ((9, "bold", self.all_label), (9, "normal", f"/ {self.most}"), (14, "bold", str(self.most)))
        none = measure(self, self.font(9, "bold"), "0") + self.px(26) if self.on_none else 0
        return sum(measure(self, self.font(size, weight), text) for size, weight, text in texts) + self.px(88) + none

    def _round(self, x, y, glyph, tag, step):
        size = self.px(24 if self.big else 22)
        self.paint.disc(x, y, size, self.control, self.line, tags=(tag,))
        self.create_text(x, y - self.px(1), text=glyph, fill=self.text_color, font=self.font(11, "bold"),
                         tags=(tag,))
        # One click is one point; held, the value runs on and the page hears the sum on release.
        self.commands[tag] = lambda: self.on_step(step)
        self.steps[tag] = step

    def hold(self, tag):
        step = self.steps.get(tag)
        if step is None:
            return
        self._step(step)
        self.repeat_job = self.after(400, self._repeat, step)

    def _repeat(self, step):
        self._step(step)
        self.repeat_job = self.after(60, self._repeat, step)

    def _step(self, step):
        self.pending += step
        self.pending = self.shown() - self.value
        self.draw()

    def let_go(self):
        held = self.repeat_job is not None
        if held:
            self.after_cancel(self.repeat_job)
            self.repeat_job = None
        step, self.pending = self.pending, 0
        if step:
            self.on_step(step)
        return held

    def render(self, width):
        px = self.px
        pill_font = self.font(9, "bold")
        pill_width = measure(self, pill_font, self.all_label) + px(20)
        if self.big:
            height = px(64)
            self.create_text(0, px(4), text=self.label, anchor="nw", fill=self.muted, font=self.font(9))
            middle = px(40)
            self._round(px(12), middle, "−", "minus", -1)
            value_font = self.font(20, "bold")
            x = px(30)
            self.create_text(x, middle, text=str(self.shown()), anchor="w", fill=self.text_color, font=value_font)
            x += measure(self, value_font, str(self.shown())) + px(4)
            self.create_text(x, middle + px(3), text=f"/ {self.most}", anchor="w", fill=self.muted,
                             font=self.font(9))
            x += measure(self, self.font(9), f"/ {self.most}") + px(16)
            self._round(x, middle, "+", "plus", 1)
        else:
            height = px(34)
            middle = height / 2
            self.create_text(0, middle, text=self.label, anchor="w", fill=self.muted, font=self.font(9))
            value_font = self.font(14, "bold")
            none_width = measure(self, pill_font, "0") + px(20) if self.on_none else 0
            right = width - pill_width - px(10) - (none_width + px(6) if none_width else 0)
            self._round(right - px(11), middle, "+", "plus", 1)
            most = f"/ {self.most}"
            x = right - px(26) - measure(self, self.font(9), most)
            self.create_text(x, middle + px(2), text=most, anchor="w", fill=self.muted, font=self.font(9))
            x -= px(3) + measure(self, value_font, str(self.shown()))
            self.create_text(x, middle, text=str(self.shown()), anchor="w", fill=self.text_color, font=value_font)
            self._round(x - px(16), middle, "−", "minus", -1)
        top = middle - px(12)
        if self.on_none and not self.big:
            end = width - pill_width - px(6)
            self.paint.box(end - none_width, top, end, top + px(24), px(12), self.control, self.line, tags=("none",))
            self.create_text(end - none_width / 2, middle, text="0", fill=self.text_color, font=pill_font,
                             tags=("none",))
            self.click("none", self.on_none)
        self.paint.box(width - pill_width, top, width, top + px(24), px(12), self.control, self.line, tags=("all",))
        self.create_text(width - pill_width / 2, middle, text=self.all_label, fill=self.text_color, font=pill_font,
                         tags=("all",))
        self.click("all", self.on_all)
        return height


SHORT_NAME = 100  # px: the room a goal card keeps for the goal's name beside the planner's button


class TabletCard(LookCanvas):
    """A tablet of the Map Device in our words, under the strip after a click (Fabi, 18.12.2026: the hover shows the
    game's card, a click our description, as the node card of the Atlas tree): its picture, name, slot and uses, every
    modifier with the side it rolls on, the ones the goal wants framed in the website's blue with ★ when not all of
    them count, why, what it costs and what is missing. × or a click on the tablet again closes it."""

    def __init__(self, parent, *, ground, card, line, text, muted, px, font, on_close, tone=ICON_LIGHT,
                 danger=STATUS_COLORS["open"]):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(120))
        self.card, self.line, self.text_color, self.muted = card, line, text, muted
        self.on_close, self.tone, self.danger = on_close, tone, danger
        self.content = None

    def show(self, content):
        """content: slot, name, subtitle, icon, rows [(starred, side, line)], notes [(text, plain|status|danger)]."""
        self.content = content
        self.draw()

    def render(self, width):
        px, paint, content = self.px, self.paint, self.content
        if content is None:
            return 1
        pad, icon, close = px(14), px(40), px(20)
        paint.icon(content["icon"], pad + icon / 2, pad + icon / 2, icon, edge=mix_color(DISC, self.tone, .6),
                   width=px(2), over=self.card)
        paint.disc(width - pad - close / 2, pad + close / 2, close, mix_color(self.card, "#ffffff", .05), self.line,
                   over=self.card, tags=("close",))
        self.create_text(width - pad - close / 2, pad + close / 2 - px(1), text="×", fill=self.text_color,
                         font=self.font(10, "bold"), tags=("close",))
        self.click("close", self.on_close)
        left = pad + icon + px(10)
        room = width - left - pad - close - px(6)
        title = self.create_text(left, pad + px(1), text=content["name"], anchor="nw", width=room,
                                 fill=self.text_color, font=self.font(11, "bold"))
        y = self.bbox(title)[3]
        if content.get("subtitle"):
            sub = self.create_text(left, y + px(1), text=content["subtitle"], anchor="nw", width=room,
                                   fill=self.muted, font=self.font(9))
            y = self.bbox(sub)[3]
        y = max(y, pad + icon) + px(10)
        small, tiny = self.font(9), self.font(8, "bold")
        for index, (starred, side, line) in enumerate(content["rows"]):
            tag = f"mod:{index}"
            chip = measure(self, tiny, side) + px(12)
            text_left = pad + px(10) + chip + px(8)
            text_right = width - pad - px(10) - (px(16) if starred else 0)
            label = self.create_text(text_left, y + px(8), text=line, anchor="nw", width=text_right - text_left,
                                     fill=self.text_color, font=small, tags=(tag,))
            bottom = self.bbox(label)[3] + px(8)
            fill = SELECT if starred else mix_color(self.card, "#ffffff", .03)
            edge = SELECT_LINE if starred else mix_color(self.card, "#ffffff", .08)
            paint.box(pad, y, width - pad, bottom, px(7), fill, edge, over=self.card, tags=(tag, f"{tag}:box"))
            self.tag_lower(f"{tag}:box")
            # The side's chip centred on the modifier's first line.
            middle = y + px(8) + linespace(self, small) / 2
            paint.box(pad + px(10), middle - px(8.5), pad + px(10) + chip, middle + px(8.5), px(8),
                      mix_color(fill, "#ffffff", .08), over=fill, tags=(tag,))
            self.create_text(pad + px(10) + chip / 2, middle, text=side, fill=self.muted, font=tiny, tags=(tag,))
            if starred:
                self.create_text(width - pad - px(10), (y + bottom) / 2, text="★", anchor="e", fill=TEXT_LIGHT,
                                 font=self.font(10, "bold"), tags=(tag,))
            self.tag_raise(label)
            y = bottom + px(6)
        colors = {"plain": self.text_color, "status": self.muted, "danger": self.danger}
        for value, role in content["notes"]:
            if len(money_parts(value)) > 1:
                # A price with its currency's picture (Fabi, 22.12.2026), a long note in lines that keep a price's
                # number and picture together.
                for line in wrap_money(self, small, value, width - 2 * pad):
                    draw_money(self, pad, y + px(2), line, small, colors.get(role, self.text_color), anchor="nw")
                    y += linespace(self, small)
                y += px(2) + px(4)
                continue
            note = self.create_text(pad, y + px(2), text=value, anchor="nw", width=width - 2 * pad,
                                    fill=colors.get(role, self.text_color), font=small)
            y = self.bbox(note)[3] + px(4)
        bottom = y - px(6) + pad
        self.paint.box(0, 0, width, bottom, px(10), self.card, self.line, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom


class PillButton(LookCanvas):
    """A round-ended button as wide as its text; primary is filled in muted sand, the one main button."""

    def __init__(self, parent, label, command, *, ground, fill, line, text, px, font, primary=False, size=9,
                 tall=26):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.label, self.command = label, command
        self.fill, self.line, self.text_color, self.primary, self.size = fill, line, text, primary, size
        self.tall = tall
        self.configure(width=measure(self, font(size, "bold"), label) + px(tall - 2))

    def render(self, width):
        px = self.px
        height = px(self.tall)
        fill = SAND if self.primary else self.fill
        self.paint.box(0, 0, width, height, height // 2, fill, None if self.primary else self.line, tags=("pill",))
        self.create_text(width / 2, height / 2, text=self.label, fill=SAND_TEXT if self.primary else self.text_color,
                         font=self.font(self.size, "bold"), tags=("pill",))
        self.click("pill", self.command)
        return height

    def invoke(self):
        self.command()


class SlimScroll:
    """A column that scrolls with the wheel and shows a thin rounded bar on its right edge only while there is more
    to see; the bar floats over a small gutter, so the content does not move when it comes or goes."""

    def __init__(self, parent, color, px, thumb="#5d5546"):
        self.px, self.thumb = px, thumb
        self.frame = tk.Frame(parent, bg=color)
        self.canvas = tk.Canvas(self.frame, bg=color, highlightthickness=0, bd=0, width=1, height=1,
                                yscrollincrement=px(24))
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=color)
        self.slot = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.bar = tk.Canvas(self.frame, bg=color, highlightthickness=0, bd=0, width=px(6), height=1)
        self.canvas.configure(yscrollcommand=self._show)
        self.canvas.bind("<Configure>", self._fit)
        self.body.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bar.bind("<ButtonPress-1>", self._grab)
        self.bar.bind("<B1-Motion>", self._drag)
        # Placed for the first time the bar has no height yet: drawn again once it does.
        self.bar.bind("<Configure>", lambda _event: self._show(*self.shown))
        self.grab = None
        self.shown, self.span = (0.0, 1.0), (0, 0)

    def _fit(self, event):
        self.canvas.itemconfigure(self.slot, width=max(1, event.width - self.px(10)))

    def _show(self, first, last):
        first, last = float(first), float(last)
        self.shown = first, last
        if first <= 0 and last >= 1:
            self.bar.place_forget()
            return
        self.bar.place(relx=1, rely=0, relheight=1, anchor="ne")
        self.bar.delete("all")
        height = max(1, self.bar.winfo_height())
        width = self.px(4)
        top, bottom = first * height, last * height
        least = min(self.px(28), height)               # a long page keeps a bar one can grab
        if bottom - top < least:
            top = first / (1 - last + first) * (height - least)
            bottom = top + least
        self.span = top, bottom
        middle = self.px(6) / 2
        self.bar.create_line(middle, top + width / 2 + 1, middle, max(top + width, bottom - width / 2 - 1),
                             width=width, fill=self.thumb, capstyle="round")

    def _grab(self, event):
        height = max(1, self.bar.winfo_height())
        first, last = self.shown
        if not self.span[0] <= event.y <= self.span[1]:
            # A click on the track jumps there.
            self.canvas.yview_moveto(max(0.0, event.y / height - (last - first) / 2))
            first, last = self.shown
        self.grab = event.y, first

    def _drag(self, event):
        if self.grab is None:
            return
        start, first = self.grab
        self.canvas.yview_moveto(max(0.0, first + (event.y - start) / max(1, self.bar.winfo_height())))

    def bind_wheel(self, widget):
        if not getattr(widget, "_slim_wheel_bound", False):
            for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(name, self._scroll, add="+")
            widget._slim_wheel_bound = True
        for child in widget.winfo_children():
            self.bind_wheel(child)

    def _scroll(self, event):
        if self.shown == (0.0, 1.0) or (self.shown[0] <= 0 and self.shown[1] >= 1):
            return None
        direction = -1 if event.num == 4 or (event.num != 5 and event.delta > 0) else 1
        self.canvas.yview_scroll(direction * 2, "units")
        return "break"
