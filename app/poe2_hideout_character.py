"""The hideout's block "Mein Charakter" (Fabi's choice "C mit A und B", 25.12.2026), in the place of "Mein Build".

The start page says what got better or worse since the import before (the first time: ascendancy, level and main
skills), shows the four resistances as filled balls, what costs next to nothing, and at most three items worth
replacing. Behind it stand the gear as the game lays it out with each modifier's tier, the skills and all values. The
build guide's tasks and news keep a line of their own as long as a guide is chosen.

What is shown comes from poe2_character (CharacterStore, Sheet); nothing is judged here. The character is the Blueprint
planner's: an import at either place holds for both. The clipboard is read only on a click, and only a click opens the
trade site, in the browser. The first Sheet of a session loads the crafting data, so a thread works it out.

Sizes are the draft's pixels (Doku/Entwurf-Mein-Charakter), unit() brings them to the screen.
"""

from __future__ import annotations

from datetime import datetime, timezone
from functools import partial
import logging
import math
import re
import threading
from time import monotonic
import tkinter as tk
import webbrowser

from poe2_atlas_looks import GLUE, SAND_TEXT, LookCanvas, fit, linespace, measure, wrap_money
from poe2_blueprint_art import disc as portrait_disc, picture as portrait
from poe2_blueprint_character import POOLS, RESISTS
from poe2_blueprint_data import BlueprintData, BlueprintProgress, say
from poe2_blueprint_match import group_of
from poe2_blueprint_pieces import PLACE_SIGNS, shown_name, slot_kind
from poe2_build_art import _png_rows, build_icon, item_art_ref
from poe2_build_loadout_ui import GEAR_EXAMPLES, GEAR_SILHOUETTES
from poe2_character import HISTORY_FILE, CharacterStore, NoCharacter, search_link
from poe2_hud_cards import _recent, _tk_photo, drawn_card, fit_font, round_corners, unit
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
from poe2_round_art import _clamp, _photo_rgb, _rgb, hard_edges, round_check

NINJA_URL = "https://poe.ninja/poe2/builds"
CHANGES, CHEAP, NEW_ITEMS = 3, 3, 6  # how many lines and pictures the start page has at most
AGAIN = 3  # seconds until a character's file that another program holds is tried once more
NOTICE = 12  # seconds a message about an import stays
GOOD_INK, BAD_INK, WARN_INK = "#a6cf9c", "#f0927c", "#e6c27a"
GAIN, LOSS, TRACK = "#8fbf86", "#c4614f", "#33373d"
CHIP_GOOD, CHIP_OK, CHIP_WEAK = ("#263d29", "#c4e8bb"), ("#453a22", "#ecd9a4"), ("#4a2723", "#ffc4b4")
# The state of a place: its fill, the legend's colour and the dot on the chosen one.
FILLS = {"good": ("#24372a", "#3f6a48", "#8fbf86"), "ok": ("#453a22", "#8a7238", "#d9b767"),
         "weak": ("#4a2723", "#96463a", "#e0705a")}
# For who cannot tell red from green: teal, ochre and plum.
FILLS_AID = {"good": ("#1d3f47", "#3f8798", "#80cbff"), "ok": ("#453a22", "#9c8038", "#d9b767"),
             "weak": ("#50284a", "#a04f94", "#e59ad8")}
BARS = {"good": "#8fbf86", "ok": "#d9b767", "weak": "#e08a72"}
BARS_AID = {"good": "#80cbff", "ok": "#d9b767", "weak": "#e59ad8"}
MARK = "#f4f2ee"
CHOSEN = {"#213245": "#2f5075"}  # the theme's blue is too dark behind an item
RESIST_NAMES = {"fire": ("Feuer", "Fire"), "cold": ("Kälte", "Cold"), "lightning": ("Blitz", "Lightning"),
         "chaos": ("Chaos", "Chaos")}  # the hybrid view takes the English one
# The doll as the game lays it out: (column, row, columns, rows).
COLUMNS, ROWS, DOLL_GAP = (1, .78, 1.1, .78, 1), (84, 62, 59, 78), 7
DOLL = {"main": (0, 0, 1, 3), "helm": (2, 0, 1, 1), "amulet": (3, 0, 1, 1), "off": (4, 0, 1, 3),
        "ring1": (1, 1, 1, 1), "body": (2, 1, 1, 2), "ring2": (3, 1, 1, 1), "gloves": (0, 3, 2, 1),
        "belt": (2, 3, 1, 1), "boots": (3, 3, 2, 1)}
CHEAP_ART = {"socket": "Iron Rune", "anoint": "Concentrated Liquid Isolation"}

TEXT = {
    "missing": ("Dein Charakter fehlt noch", "Your character is still missing"),
    "held": ("Dein Charakter ist gerade nicht erreichbar", "Your character is out of reach right now"),
    "unreadable": ("Dein Charakter ist nicht lesbar", "Your character cannot be read"),
    "missing_hint": ("Code auf poe.ninja oder in Path of Building kopieren, dann hier klicken.",
                     "Copy the code on poe.ninja or in Path of Building, then click here."),
    "import": ("Kopierten Code importieren", "Import copied code"),
    "again": ("Neu importieren", "Import again"),
    "pob": ("Aus Path of Building", "From Path of Building"),
    "pob_way": ("In Path of Building 2: Import/Export Build › Generate › Copy. Danach hier auf den Knopf klicken.",
                "In Path of Building 2: Import/Export Build › Generate › Copy. Then click the button here."),
    "ninja_way": ("Auf poe.ninja deinen Charakter suchen und dort den Code für Path of Building kopieren.",
                  "Find your character on poe.ninja and copy the code for Path of Building there."),
    "broken": ("Dein gespeicherter Charakter ist nicht mehr lesbar. Importiere ihn einfach neu.",
               "Your saved character cannot be read any more. Just import it again."),
    "locked": ("Dein gespeicherter Charakter lässt sich gerade nicht öffnen. Versuch es gleich noch einmal.",
               "Your saved character cannot be opened right now. Try again in a moment."),
    "failed": ("Dieser Charakter lässt sich nicht auswerten. Importiere ihn noch einmal.",
               "This character cannot be evaluated. Import it again."),
    "unsaved": ("Dein Charakter konnte nicht gespeichert werden. Versuch es gleich noch einmal.",
                "Your character could not be saved. Try again in a moment."),
    "nothing": ("Kopiere zuerst deinen Code und klicke dann noch einmal.", "Copy your code first, then click again."),
    "no_code": ("Das ist kein Charakter-Code. Kopiere ihn auf poe.ninja oder in Path of Building und klicke noch "
                "einmal.", "This is no character code. Copy it on poe.ninja or in Path of Building and click again."),
    "same": ("Das ist derselbe Stand wie beim letzten Import. Kopiere zuerst den neuen Code.",
             "This is the same as at the last import. Copy the new code first."),
    "no_code_short": ("Das ist kein Charakter-Code", "This is no character code"),
    "nothing_short": ("Noch kein Code kopiert", "No code copied yet"),
    "same_short": ("Derselbe Stand wie beim letzten Import", "Same as at the last import"),
    "help": ("Hilfe", "Help"),
    "loading": ("Wird ausgewertet …", "Working it out …"),
    "resists": ("Widerstände", "Resistances", "Resistances"),
    "all_values": ("Alle Werte", "All values"),
    "values": ("Werte", "Values"),
    "short_of": ("{count} fehlen", "{count} missing"),
    "above": ("{count} über Limit", "{count} above cap", "{count} über Cap"),
    "unsure": ("unvollständig", "incomplete"),
    "unsure_parts": ("unvoll-\nständig", "incom-\nplete"),
    "unsure_tip": ("Ein Teil davon steht nicht im Code. Im Spiel kann der Wert anders sein.",
                   "Part of it is not in the code. The value in the game may differ."),
    "immune": ("immun", "immune"),
    "cap_tip": ("{value} von höchstens {cap}", "{value} of at most {cap}"),
    "cheap": ("Fast geschenkt", "Almost free"),
    "now": ("sofort", "right away"),
    "more": ("{count} weitere", "{count} more"),
    "next": ("Das lohnt sich als Nächstes", "Worth it next"),
    "by_guide": ("Nach deinem Guide: {phase}", "By your guide: {phase}"),
    "by_guide_alone": ("Nach deinem Guide", "By your guide"),
    "find": ("Suchen", "Search"),
    "find_better": ("Besseres suchen", "Find better"),
    "find_one": ("Passendes suchen", "Find one"),
    "craft": ("Crafting", "Crafting"),
    "no_trade": ("Dafür gibt es noch keine Trade-Suche.", "There is no trade search for this yet."),
    "no_browser": ("Der Browser konnte nicht geöffnet werden.", "Could not open the browser."),
    "all_good": ("Gerade fällt nichts auf", "Nothing stands out right now"),
    "all_good_more": ("Kein Item ist deutlich schwächer als der Rest, und nichts Günstiges ist offen.",
                      "No item is clearly weaker than the rest, and nothing cheap is left to do."),
    "gear": ("Ausrüstung", "Gear"),
    "skills": ("Fertigkeiten", "Skills", "Skills"),
    "no_skills": ("In diesem Code fehlen die Fertigkeiten. Kopiere ihn aus Path of Building, dann stehen sie hier.",
                  "The skills are missing from this code. Copy it from Path of Building and they show here.",
                  "In diesem Code fehlen die Skills. Kopiere ihn aus Path of Building, dann stehen sie hier."),
    "strong": ("stark", "strong"), "better": ("geht besser", "could be better"),
    "poor": ("schwach", "weak"),
    "chip_good": ("Stark", "Strong"), "chip_ok": ("Geht besser", "Could be better"), "chip_weak": ("Schwach", "Weak"),
    "chip_unique": ("Einzigartig", "Unique", "Unique"), "chip_empty": ("Leer", "Empty"),
    "mods": ("{count} von {room} Mods", "{count} of {room} modifiers"),
    "tier_tip": ("Stufe {tier} von {tiers}", "Tier {tier} of {tiers}", "Tier {tier} von {tiers}"),
    "reach_tip": ("Stufe {tier} von {tiers}, für dein Level geht bis Stufe {reach}.",
                  "Tier {tier} of {tiers}, your level allows up to tier {reach}.",
                  "Tier {tier} von {tiers}, für dein Level geht bis Tier {reach}."),
    "filler_tip": ("Zählt hier weniger, dein Build lebt nicht davon.", "Counts less here, your build does not live on it."),
    "looking": ("Danach wird gesucht", "What it looks for"),
    "fractured": ("brüchig", "fractured", "fractured"),
    "some_of": ("Dazu mindestens {count} davon:", "And at least {count} of these:"),
    "new": ("Neu", "New"),
    "forget": ("Charakter entfernen", "Remove character"),
    "forget_ask": ("Deinen importierten Charakter von diesem Gerät entfernen?",
                   "Remove the character you imported from this device?"),
    "remove": ("Entfernen", "Remove"),
    "guide_now": ("Jetzt: {task}", "Now: {task}"),
    "guide_done": ("Alle Aufgaben dieser Phase sind abgehakt.", "All tasks of this phase are checked off."),
    "guide_one": ("1 Neuerung in dieser Phase", "1 thing new in this phase"),
    "guide_news": ("{count} Neuerungen in dieser Phase", "{count} things new in this phase"),
    "guide_open": ("Build-Guide öffnen", "Open the build guide"),
    "guide_unused": ("Für dein Level ist gerade keine Phase gewählt.", "No phase is chosen for your level right now."),
    "for_character": ("Für deinen Charakter", "For your character"),
}
# What to do about a cheap thing, in the order of its count: one, several. The rest keeps the Sheet's own title.
CHEAP_TITLES = {
    "socket": (("Rune einsetzen", "Socket a rune"), ("{count} Runen einsetzen", "Socket {count} runes")),
    "addsocket": (("Fassung hinzufügen", "Add a socket", "Socket hinzufügen"),
                  ("{count} Fassungen hinzufügen", "Add {count} sockets", "{count} Sockets hinzufügen")),
    "quality": (("Qualität auf 20 %", "Quality up to 20%", "Quality auf 20 %"),) * 2,
    "anoint": (("Amulett salben", "Anoint the amulet", "Amulet salben"),) * 2,
}
NO_ANOINT = ("Noch keine Salbung drauf", "No anointment on it yet", "Noch kein Anoint drauf")
# The parts of a guide for English readers, where its author named the phase in German alone.
ENGLISH_PARTS = {**{f"act{number}": f"Act {number}" for number in range(1, 7)}, "early": "Early maps", "mid": "Mid maps",
                 "end": "Late maps"}
AT_ONCE = ("points", "socket", "addsocket", "quality", "anoint")


def small(slot):
    """A flask, charm or jewel: it stands below the gear."""
    return group_of(slot) in ("flask", "charm", "jewel")


def text(key, language, **values):
    return say(language, *TEXT[key]).format(**values)


def own_phase(ident):
    """Whether the player added a phase in the planner: only there it has such an id."""
    return bool(re.fullmatch(r"[0-9a-f]{32}", str(ident or "")))


def phase_name(name, language, *, names=None, section="", level=None, own=False):
    """A guide's phase as its author named it; for English readers by its part or level where it has no English name. One
    the player named keeps its name."""
    if language != "en" or own and name and not (names or {}).get("en"):
        return name
    return (names or {}).get("en") or ENGLISH_PARTS.get(section) or (f"from level {level}" if level else "")


def first_sentence(words):
    """The beginning of a message, for one line; "PoE 1" stays together."""
    return re.split(r"(?<=[.!?])\s+", words, maxsplit=1)[0].rstrip(".").replace("PoE ", f"PoE{GLUE}")


def short_name(key, language):
    """A resistance in one word."""
    return say(language, *RESIST_NAMES[key], RESIST_NAMES[key][1])


def ago(at, language, now=None):
    """When something was, in a few words: "vor 2 Min."."""
    if at is None:
        return ""
    now = now or datetime.now(timezone.utc)
    minutes = max(0, int((now - at).total_seconds() // 60))
    if minutes < 1:
        return say(language, "gerade eben", "just now")
    if minutes < 60:
        return say(language, f"vor {minutes} Min.", f"{minutes} min ago")
    if minutes < 24 * 60:
        return say(language, f"vor {minutes // 60} Std.", f"{minutes // 60} h ago")
    days = max(1, (now.astimezone().date() - at.astimezone().date()).days)
    return say(language, "gestern" if days == 1 else f"vor {days} Tagen", "yesterday" if days == 1 else
               f"{days} days ago")


def verdict(changes, before, imported, language):
    """The page's first line after another import: "Seit gestern stärker". Only what counts for certain decides."""
    ways = {change.better for change in changes if change.complete and change.better is not None}
    days = max(0, (imported.astimezone().date() - before.astimezone().date()).days) if before and imported else 0
    since = say(language, "Seit vorhin" if not days else "Seit gestern" if days == 1 else f"Seit {days} Tagen",
                "since earlier" if not days else "since yesterday" if days == 1 else f"in the last {days} days")
    how = {frozenset({True}): ("stärker", "Stronger"), frozenset({False}): ("schwächer", "Weaker")}.get(
        frozenset(ways), ("verändert", "Changed"))
    return say(language, f"{since} {how[0]}", f"{how[1]} {since}")


# Pictures ------------------------------------------------------------------------------------------------------------

def _kept(master, key, make, limit=48):
    """make()'s picture, kept at the root while it is one of the last `limit` in use."""
    cache = master._root().__dict__.setdefault("_character_art", {})
    if (found := cache.pop(key, None)) is None:
        found = make()
    cache[key] = found
    while len(cache) > limit:
        cache.pop(next(iter(cache)))
    return found


def ball(master, size, share, color, empty):
    """A glass ball filled from its bottom to `share` with a colour, lit from the upper left."""
    size = max(8, round(size))

    def make():
        radius, level = size / 2, size * (1 - max(0.0, min(1.0, share)))
        full, rest = _rgb(mix_color(empty, color, .82)), _rgb(empty)
        shine = mix_color(color, "#ffffff", .35)
        surface, rows = _rgb(shine), []
        for y in range(size):
            row = bytearray(size * 4)
            wet = _clamp(y + 1 - level)
            # The liquid's surface catches a little light.
            line = 0 if share >= 1 or share <= 0 else max(0.0, 1 - abs(y + .5 - level) / max(1.0, size * .022)) * .55
            base = [rest[i] + (full[i] - rest[i]) * wet for i in range(3)]
            base = [base[i] + (surface[i] - base[i]) * line for i in range(3)]
            for x in range(size):
                far = math.hypot(x + .5 - radius, y + .5 - radius)
                cover = _clamp(radius - far)
                if not cover:
                    continue
                if hard_edges():
                    cover = 1 if cover >= .5 else 0
                dark = 1 - .47 * max(0.0, far / size / .707 - .48) / .52
                light = .24 * max(0.0, 1 - math.hypot((x + .5) / size - .34, (y + .5) / size - .26) / .416)
                spot = x * 4
                for i in range(3):
                    value = base[i] * dark
                    row[spot + i] = min(255, round(value + (255 - value) * light))
                row[spot + 3] = round(255 * cover)
            rows.append(bytes(row))
        return tk.PhotoImage(master=master._root(), format="png", data=_png_rows(rows, size, 6))

    return _kept(master, ("ball", size, round(share, 2), color, empty, hard_edges()), make)


def scene(master, name, width, height, radius, ground):
    """The ascendancy's picture at the right end of a card, running into its colour; None without one."""
    width, height = max(1, round(width)), max(1, round(height))

    def make():
        side = max(width, round(height * 1.57))
        source = portrait(master, name, side, side, zoom=1.12, focus=(.5, .44))
        if source is None:
            return None
        rgb, base = _photo_rgb(source, side, side), _rgb(ground)
        # In less room than its own the picture keeps its middle and fades out towards the words.
        left, top, fade = (side - width) // 2, round((side - height) * .35), width * .6 if width < side else 0
        middle_x, middle_y, reach = side / 2, side / 2, side / 2
        pixels = bytearray(b"\xff") * (width * height * 4)
        for y in range(height):
            for x in range(width):
                far = math.hypot(x + left + .5 - middle_x, y + top + .5 - middle_y) / reach
                shown = 1 if far <= .55 else max(0.0, (.98 - far) / .43)
                if x < fade:
                    shown *= (x / fade) ** 1.6
                at, spot = ((y + top) * side + x + left) * 3, (y * width + x) * 4
                for i in range(3):
                    pixels[spot + i] = round(base[i] + (rgb[at + i] - base[i]) * shown)
        return _tk_photo(master, round_corners(pixels, width, height, radius), width, height)

    return _recent(master, "hud-cover", ("character", name, width, height, radius, ground, hard_edges()), make)


def closeup(master, ref, side):
    """The upper part of a long thin item, such as a wand or a staff, as large as a square tile takes it; None for
    every other shape, which fits as it is."""
    left, top, right, bottom = item_extent(master, ref)
    across, down = right - left, bottom - top
    if not across or down / across < 2.3:
        return None
    side = round(side)

    def make():
        # Not wider than half the tile: a wand stays a wand.
        size = round(min(side * .5 / across, 1.75 * side / down, 224))
        photo = build_icon(master, ref, size, limit=224)
        if photo is None:
            return None
        width, height = photo.width(), photo.height()
        x0, x1 = round(left * width), max(round(left * width) + 1, round(right * width))
        y0 = round(top * height)
        found = tk.PhotoImage(master=master._root(), width=x1 - x0, height=min(side, round(bottom * height) - y0))
        found.tk.call(found, "copy", photo, "-from", x0, y0, x1, y0 + found.height(), "-to", 0, 0)
        return found

    return _kept(master, ("closeup", ref, side), make)


def item_extent(master, ref):
    """(left, top, right, bottom) of what is painted in an item's square picture, as shares of it."""
    def make():
        size = 40
        photo = build_icon(master, ref, size)
        if photo is None:
            return 0, 0, 1, 1
        seen = [(x, y) for y in range(photo.height()) for x in range(photo.width()) if not photo.transparency_get(x, y)]
        if not seen:
            return 0, 0, 1, 1
        across, down = [x for x, _ in seen], [y for _, y in seen]
        return (min(across) / photo.width(), min(down) / photo.height(), (max(across) + 1) / photo.width(),
                (max(down) + 1) / photo.height())

    return _kept(master, ("extent", ref), make, 200)


# Cards ---------------------------------------------------------------------------------------------------------------

class Card(LookCanvas):
    """A card drawn on one canvas, as high as what it holds. content(left, top, right) draws it and returns the bottom.
    details holds ((x0, y0, x1, y1), (title, text)) for the tooltips."""

    RADIUS, PAD, TOP = 18, 16, 14

    def __init__(self, view, parent, page):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.page, self.language, self.details = view, page, page.language, []
        # Its own: the page has the next character's before the cards of the last one are gone.
        self.sheet = page.sheet
        self.fill = drawn_card(view)
        self.quiet = mix_color(view.theme.text, self.fill, .36)
        self.field = view.theme.field_color
        self.tile = mix_color(self.field, "#ffffff", .16)  # behind the small pictures of the lists
        self.aid = getattr(view.theme, "red_green_aid", False)
        view.app.term_tips.register(self)

    def u(self, length):
        return unit(self.view, length)

    def say(self, key, **values):
        return text(key, self.language, **values)

    def render(self, width):
        self.details.clear()
        height = self.content(self.u(self.PAD), self.u(self.TOP), width - self.u(self.PAD)) + self.u(self.TOP)
        self.paint.box(0, 0, width, height, self.u(self.RADIUS), self.fill, tags=("card",))
        self.tag_lower("card")
        return height

    def content(self, left, top, right):  # pragma: no cover - every card has its own
        return top

    def detail_at_point(self, x, y):
        for index, ((x0, y0, x1, y1), tip) in enumerate(self.details):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return (str(self), index), (*tip, None)
        return None

    # Words

    def lay(self, words, points, room, weight="normal", limit=0):
        """(lines, font, height) of a text within room; what stands beyond `limit` lines ends with "…"."""
        room = max(1, room)
        font = fit_font(self, self.view.ui_font, points, words, room, weight)
        lines = [line for part in str(words).split("\n") for line in wrap_money(self, font, part, room)]
        if limit and len(lines) > limit:
            lines = [*lines[:limit - 1], " ".join(lines[limit - 1:])]
        lines = [fit(self, font, line, room) for line in lines]
        return lines, font, len(lines) * linespace(self, font)

    def put(self, x, y, laid, fill=None, *, align="left", tags=()):
        """Draws laid text; x is its left, middle or right edge. Returns the bottom."""
        lines, font, _height = laid
        for line in lines:
            self.create_text(round(x), round(y), text=line, font=font, fill=fill or self.view.theme.text, tags=tags,
                             anchor={"left": "nw", "center": "n", "right": "ne"}[align])
            y += linespace(self, font)
        return y

    def words(self, x, y, words, points, room, weight="normal", fill=None, *, limit=0, align="left", tags=()):
        return self.put(x, y, self.lay(words, points, room, weight, limit), fill, align=align, tags=tags)

    def title(self, x, y, words, right):
        return self.words(x, y, words, 12, right - x, "bold") + self.u(8)

    # Shapes

    def pill_size(self, label, points=10, pad=13):
        font = self.view.ui_font(points, "bold")
        return round(measure(self, font, label) + 2 * self.u(pad)), round(linespace(self, font) + 2 * self.u(6))

    def pill(self, x, y, label, fill, ink, tag, command=None, *, points=10, pad=13, room=None):
        """A round button or chip with its left upper corner at x, y; returns its width and height."""
        width, height = self.pill_size(label, points, pad)
        font = self.view.ui_font(points, "bold")
        if room and width > room:
            width, label = round(room), fit(self, font, label, room - 2 * self.u(pad * .7))
        self.paint.box(x, y, x + width, y + height, height / 2, fill, over=self.fill, tags=(tag,))
        self.create_text(round(x + width / 2), round(y + height / 2), text=label, font=font, fill=ink, tags=(tag,))
        if command:
            self.click(tag, command)
        return width, height

    def pills(self, x, y, right, pills):
        """Pills one after the other, in as many rows as they need: (label, fill, ink, tag, command). Returns the
        bottom."""
        left, height = x, 0
        for label, fill, ink, tag, command in pills:
            width, tall = self.pill_size(label)
            if left > x and left + width > right:
                left, y = x, y + tall + self.u(7)
            width, height = self.pill(left, y, label, fill, ink, tag, command, room=right - x)
            left += width + self.u(8)
        return y + height

    def bar(self, x0, y, x1, height, parts):
        """A round track with coloured parts (from, to, colour) as shares."""
        self.paint.box(x0, y, x1, y + height, height / 2, mix_color(self.fill, "#ffffff", .11), over=self.fill)
        for start, end, color in parts:
            start, end = max(0.0, start), min(1.0, end)
            if end <= start:
                continue
            left, right = x0 + (x1 - x0) * start, x0 + (x1 - x0) * end
            if not start:
                right = max(right, left + height)
            if start:  # it goes on from the part before: straight at its left, round at its right
                right = max(right, left + height / 2)
                self.paint.box(left - height / 2 if right - left < height else left, y, right, y + height, height / 2,
                               color, over=mix_color(self.fill, "#ffffff", .11))
                self.create_rectangle(round(left), round(y), round(min(right, left + height / 2)), round(y + height),
                                      fill=color, width=0)
            else:
                self.paint.box(left, y, right, y + height, height / 2, color, over=mix_color(self.fill, "#ffffff", .11))

    # Pictures

    def art(self, ref, x, y, size, *, circle=False, tags=(), limit=224):
        photo = build_icon(self, ref, round(size), circle=circle, limit=limit) if ref else None
        if photo is not None:
            self.paint.image(photo, x, y, tags=tags)
        return photo is not None

    def place_sign(self, slot, x, y, size, over, *, tags=()):
        """The sign of a place in the gear, for one without an item."""
        kind = slot_kind(slot)
        if kind in PLACE_SIGNS:
            self.paint.image(sign_icon(self, PLACE_SIGNS[kind], max(6, round(size)), mix_color(over, "#ffffff", .42)),
                             x, y, tags=tags)
            return
        shape = GEAR_SILHOUETTES.get(slot) or GEAR_SILHOUETTES.get(kind)
        ref = f"assets/ui/icon_{shape}.png" if shape else item_art_ref(GEAR_EXAMPLES.get(kind, ""))
        size *= .6
        self.filling(ref, x - size, y - size, x + size, y + size, shade=.6 if shape else .85, tags=tags)

    def item(self, item, slot, x0, y0, x1, y1, over, *, tags=(), close=False):
        """An item as large as its box takes it, whatever empty margin its picture has. close: of a long thin one only
        its upper part, for a small tile."""
        middle_x, middle_y, width, height = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
        if not item or not item.icon:
            self.place_sign(slot, middle_x, middle_y, min(width, height) * .62, over, tags=tags)
            return
        if close and (photo := closeup(self, item.icon, min(width, height))) is not None:
            self.paint.image(photo, middle_x, middle_y, tags=tags)
            return
        self.filling(item.icon, x0, y0, x1, y1, tags=tags)

    def filling(self, ref, x0, y0, x1, y1, *, shade=1.0, tags=()):
        """A picture as large as the box takes what is painted in it."""
        if not ref:
            return
        left, top, right, bottom = item_extent(self, ref)
        width, height = x1 - x0, y1 - y0
        size = min(width / max(.05, right - left), height / max(.05, bottom - top), 1.9 * min(width, height), 224)
        photo = build_icon(self, ref, round(size), shade=shade, limit=224)
        if photo is not None:
            self.paint.image(photo, (x0 + x1) / 2 + size * (.5 - (left + right) / 2),
                             (y0 + y1) / 2 + size * (.5 - (top + bottom) / 2), tags=tags)

    def picture_row(self, left, y, right, draw, title, detail, *, chip=None, tag="", command=None, tip=None, lines=2,
                    tile=True, side=46, heads=2):
        """A line of a list: a picture drawn by draw(x0, y0, x1, y1, tags), a bold title, what to know about it and a
        chip (label, fill, ink, command) at its right, below the words where there is no room. Returns the bottom."""
        u, side, gap = self.u, self.u(side), self.u(12)
        start, tags = left + side + gap, (tag,) if tag else ()
        chip_width, chip_height = self.pill_size(chip[0], 9.5, 12) if chip else (0, 0)
        room = right - start - (chip_width + u(10) if chip else 0)
        below = bool(chip and detail) and room < u(150)
        if below:
            room = right - start
        head = self.lay(title, 11, room, "bold", heads)
        more = self.lay(detail, 10, room, limit=lines) if detail else ((), None, 0)
        words = head[2] + more[2] + (chip_height + u(6) if below else 0)
        height, apart = max(side, words, 0 if below else chip_height), u(5)
        top = y + apart
        if command:
            self.create_rectangle(round(left - u(8)), round(y), round(right + u(8)), round(top + height + apart),
                                  fill=self.fill, width=0, tags=tags)
            self.click(tag, command)
        middle = top + height / 2
        inset = u(3) if tile else 0
        if tile:  # dark items are hard to see on the card itself
            self.paint.box(left, middle - side / 2, left + side, middle + side / 2, u(11), self.tile, over=self.fill,
                           tags=tags)
        draw(left + inset, middle - side / 2 + inset, left + side - inset, middle + side / 2 - inset, tags)
        line = self.put(start, middle - words / 2, head, tags=tags)
        if detail:
            line = self.put(start, line, more, self.quiet, tags=tags)
        if chip:
            label, fill, ink, action = chip
            x, spot = (start, line + u(6)) if below else (right - chip_width, middle - chip_height / 2)
            self.pill(x, spot, label, fill, ink, f"{tag}:chip" if action else tag, action, points=9.5, pad=12)
        if tip:
            self.details.append(((left, y, right, top + height), tip))
        return top + height + apart

    def chevron(self, right, y, tags):
        font = self.view.ui_font(14, "bold")
        self.create_text(round(right), round(y), text="›", font=font, fill=self.quiet, anchor="e", tags=tags)


class Welcome(Card):
    """No character yet: the one button that takes the copied code, and where the code is found."""

    PAD, TOP = 20, 22

    def content(self, left, top, right):
        u, page, middle, room = self.u, self.page, (left + right) / 2, right - left
        side = min(u(128), room)
        if picture := portrait_disc(self, page.face, side, zoom=1.25):
            self.paint.image(picture, middle, top + side / 2)
        y = top + side + u(12)
        title = "missing" if not page.failed else "held" if page.failed == "locked" else "unreadable"
        y = self.words(middle, y, self.say(title), 16, room, "bold", align="center") + u(6)
        if message := page.message:
            y = self.message(left, y + u(4), right, message) + u(14)
        else:
            y = self.words(middle, y, self.say("missing_hint"), 10.5, room, fill=self.quiet, align="center") + u(16)
        y = self.main(middle, y, room) + u(14)
        y = self.sources(middle, y, room)
        if page.explained:
            y = self.words(middle, y + u(12), self.say("ninja_way"), 10, room, fill=self.quiet, align="center")
            y = self.words(middle, y + u(6), self.say("pob_way"), 10, room, fill=self.quiet, align="center")
        return y

    def message(self, left, y, right, words):
        fill, ink = CHIP_WEAK if not self.aid else (FILLS_AID["weak"][0], "#f4d3ee")
        laid = self.lay(words, 10.5, right - left - 2 * self.u(14))
        bottom = y + laid[2] + 2 * self.u(10)
        self.paint.box(left, y, right, bottom, self.u(14), fill, over=self.fill)
        self.put(left + self.u(14), y + self.u(10), laid, ink)
        return bottom

    def main(self, middle, y, room):
        """The sand button, on two lines where one is too short."""
        u, label = self.u, self.say("import")
        laid = self.lay(label, 12, room - 2 * u(24), "bold")
        width = min(room, max(measure(self, laid[1], line) for line in laid[0]) + 2 * u(26))
        height = laid[2] + 2 * u(12)
        theme = self.view.theme
        self.paint.box(middle - width / 2, y, middle + width / 2, y + height, min(height / 2, u(26)),
                       theme.primary_color, over=self.fill, tags=("import",))
        self.put(middle, y + u(12), laid, SAND_TEXT, align="center", tags=("import",))
        self.click("import", self.page.import_copied)
        return y + height

    def sources(self, middle, y, room):
        pills = (("poe.ninja ↗", "ninja", self.page.open_ninja), (self.say("pob"), "pob", self.page.explain))
        sizes = [self.pill_size(label, 9.5) for label, _tag, _action in pills]
        gap, ink = self.u(8), self.view.theme.text
        whole = sum(width for width, _height in sizes) + gap
        if whole <= room:
            x = middle - whole / 2
            for (label, tag, action), (width, height) in zip(pills, sizes):
                self.pill(x, y, label, self.chosen(tag), ink, tag, action, points=9.5)
                x += width + gap
            return y + height
        for (label, tag, action), (width, height) in zip(pills, sizes):
            self.pill(middle - min(width, room) / 2, y, label, self.chosen(tag), ink, tag, action, points=9.5, room=room)
            y += height + gap
        return y - gap

    def chosen(self, tag):
        return self.view.theme.active if tag == "pob" and self.page.explained else self.field


class Notice(Welcome):
    """What an import came to while a character is there, such as a wrong code: one line that goes by itself. "Hilfe"
    opens the whole of it with the ways to a code."""

    PAD, TOP = 16, 10

    def quiet_on(self, fill):
        """Another ground for the card; its quiet words follow."""
        self.quiet = mix_color(self.view.theme.text, fill, .2)
        return fill

    def content(self, left, top, right):
        u, page, (words, sources) = self.u, self.page, self.page.notice
        if words != self.say("same"):  # something went wrong
            self.fill = self.quiet_on(CHIP_WEAK[0] if not self.aid else FILLS_AID["weak"][0])
        key = next((key for key in ("no_code", "nothing", "same") if words == self.say(key)), "")
        ground, size = mix_color(self.fill, "#ffffff", .12), u(26)
        end = right - size
        label = self.say("help")
        width, height = self.pill_size(label, 9.5, 11)
        helps = sources and not page.explained
        start = end - u(8) - width if helps else end
        brief = words if not helps else self.say(f"{key}_short") if key else first_sentence(words)
        laid = self.lay(brief, 10.5, start - left - u(8), "bold")
        whole = max(size, laid[2], height if helps else 0)
        self.put(left, top + (whole - laid[2]) / 2, laid)
        if helps:
            self.pill(start, top + (whole - height) / 2, label, ground, self.view.theme.text, "help", page.explain,
                      points=9.5, pad=11)
        across, down = right - size / 2, top + (whole if helps else size) / 2
        self.paint.disc(across, down, size, ground, over=self.fill, tags=("close",))
        self.create_text(round(across), round(down), text="×", font=self.view.ui_font(12, "bold"),
                         fill=self.view.theme.text, tags=("close",))
        self.click("close", page.drop_notice)
        y = top + whole
        if sources and page.explained:
            y = self.sources((left + right) / 2, y + u(10), right - left)
            y = self.words(left, y + u(10), self.say("ninja_way"), 10, right - left, fill=self.quiet)
            y = self.words(left, y + u(6), self.say("pob_way"), 10, right - left, fill=self.quiet)
        return y

    def chosen(self, _tag):
        return mix_color(self.fill, "#ffffff", .12)


class Portrait(Card):
    """The first import: ascendancy, level and the main skills beside the picture (draft A)."""

    def render(self, width):
        self.details.clear()
        u, sheet = self.u, self.sheet
        left, room = u(18), width - 2 * u(18)
        skills = sheet.skills[:max(1, int((room + u(7)) // (u(42) + u(7))))][:4]
        title = self.lay(sheet.title or "Path of Exile 2", 17, room * (.62 if width > u(330) else 1), "bold")
        across = min(width, u(172) * 1.57)
        if width <= u(400):  # the picture stands beside the name, not below it
            across = min(across, width * .56)
        words = self.page.level_line()
        if left + measure(self, self.view.ui_font(10.5), words) > width - across * .8:  # its soft edge may lie below
            words = words.replace(" · ", "\n")
        line = self.lay(words, 10.5, room * (.62 if width > u(330) else 1))
        needed = u(16) + title[2] + u(2) + line[2] + (u(20) + u(42) if skills else 0) + u(16)
        height = round(max(u(172), needed))
        self.paint.box(0, 0, width, height, u(self.RADIUS), self.fill, tags=("card",))
        across = min(width, height * 1.57)
        if width <= u(400):
            across = min(across, width * .56)
        if picture := scene(self, sheet.art, across, height, round(u(self.RADIUS)), self.fill):
            self.paint.image(picture, width, 0, "ne")
        y = self.put(left, u(16), title)
        self.put(left, y + u(2), line, self.quiet, tags=("age",))
        for index, skill in enumerate(skills):
            x, middle = left + u(21) + index * u(49), height - u(16) - u(21)
            self.paint.disc(x, middle, u(42), mix_color(self.fill, "#000000", .4), over=self.fill, tags=("skills",))
            self.art(skill.gem.icon, x, middle, u(42), circle=True, tags=("skills",))
            self.details.append(((x - u(21), middle - u(21), x + u(21), middle + u(21)), (skill.name, "")))
        if skills:
            self.click("skills", partial(self.page.show, "skills"))
        return height


class Changes(Card):
    """Another import: what got better or worse since the one before (draft C)."""

    def content(self, left, top, right):
        u, page, sheet = self.u, self.page, self.sheet
        side = u(42)
        if picture := portrait_disc(self, sheet.art, side, zoom=1.25):
            self.paint.image(picture, left + side / 2, top + side / 2)
            start = left + side + u(12)
        else:
            start = left
        head = self.lay(verdict(sheet.changes, sheet.before.seen, sheet.imported, self.language), 14, right - start,
                        "bold")
        line = self.lay(page.level_line(), 10.5, right - start)
        middle = top + max(side, head[2] + line[2]) / 2
        y = self.put(start, middle - (head[2] + line[2]) / 2, head)
        self.put(start, y, line, self.quiet, tags=("age",))
        y = top + max(side, head[2] + line[2]) + u(6)
        rows = [change for change in sheet.changes if change.kind in ("resist", "value") and change.complete][:CHANGES]
        if rows:
            y = self.bars(left, y, right, rows)
        fresh = [change for change in sheet.changes if change.kind in ("item", "skill") and change.icon][:NEW_ITEMS]
        if fresh:
            y = self.fresh(left, y + u(4), right, fresh)
        return y

    def bars(self, left, y, right, rows):
        u, room = self.u, right - left
        font, bold = self.view.ui_font(10.5), self.view.ui_font(10.5, "bold")
        labels = [short_name(row.key, self.language) if row.kind == "resist" else row.label for row in rows]
        values = [self.gain(row) for row in rows]
        label_room = min(room * .4, max(measure(self, font, label) for label in labels))
        value_room = max(measure(self, bold, value) for value in values)
        bar_room = room - label_room - value_room - 2 * u(10)
        apart = bar_room < u(60)  # too narrow for one line: the bar stands below its words
        good, bad = (BARS_AID["good"], BARS_AID["weak"]) if self.aid else (GOOD_INK, BAD_INK)
        gain, loss = (BARS_AID["good"], BARS_AID["weak"]) if self.aid else (GAIN, LOSS)
        for row, label, value in zip(rows, labels, values):
            laid = self.lay(label, 10.5, room - value_room - u(10) if apart else label_room, limit=2)
            height, thick = max(laid[2], linespace(self, bold)), max(4, round(u(10)))
            y += u(3)
            self.put(left, y + (height - laid[2]) / 2, laid)
            self.create_text(round(right), round(y + height / 2), text=value, font=bold, anchor="e",
                             fill=good if row.better else bad)
            color = RESISTS.get(row.key) or POOLS.get(row.key) or mix_color(self.view.theme.text, self.fill, .3)
            full = 100 if row.kind == "resist" else 1.35 * max(row.was, row.now, 1)
            low, high = sorted((max(0, row.was) / full, max(0, row.now) / full))
            x0, x1, spot = ((left, right, y + height + u(3)) if apart else
                            (left + label_room + u(10), right - value_room - u(10), y + (height - thick) / 2))
            self.bar(x0, spot, x1, thick, ((0, low, color), (low, high, gain if row.better else loss)))
            y += height + (thick + u(4) if apart else 0) + u(3)
        return y

    def gain(self, row):
        """"+610" of a value, "33 → 52 %" of a resistance."""
        if row.kind == "resist":
            return f"{row.before.rstrip(' %')} → {row.after}".replace("-", "−")
        amount = f"{abs(round(row.now - row.was)):,}"
        return ("+" if row.better else "−") + (amount if self.language == "en" else amount.replace(",", "."))

    def fresh(self, left, y, right, rows):
        u, side = self.u, self.u(34)
        label = self.lay(self.say("new"), 10.5, u(90))
        width = max(measure(self, label[1], line) for line in label[0])
        self.put(left, y + (side - label[2]) / 2, label, self.quiet)
        x = left + width + u(12)
        for change in rows:
            if x + side > right:
                break
            slot = change.key if change.kind == "item" else ""
            tag = f"new:{change.key}"
            self.paint.box(x, y, x + side, y + side, u(10), self.tile, over=self.fill, tags=(tag,))
            if slot:
                inset, item = u(2), self.sheet.items.get(slot)
                self.item(item, slot, x + inset, y + inset, x + side - inset, y + side - inset, self.tile, tags=(tag,),
                          close=True)
            else:
                self.art(change.icon, x + side / 2, y + side / 2, side - u(6), circle=True, tags=(tag,))
            if len(rows) == 1:  # one alone has room for its name
                name = self.lay(shown_name(item) if slot and item else change.after, 10.5, right - x - side - u(10),
                                "bold", 1)
                self.put(x + side + u(10), y + (side - name[2]) / 2, name, tags=(tag,))
            self.click(tag, partial(self.page.open_slot, slot) if slot in self.sheet.places else
                       partial(self.page.show, "gear" if slot else "skills"))
            self.details.append(((x, y, x + side, y + side), (change.after, change.label)))
            x += side + u(7)
        return y + side


class Resists(Card):
    """The four resistances as balls, filled up to their cap (draft A). tiles: with the other values below."""

    def __init__(self, view, parent, page, *, tiles=False):
        super().__init__(view, parent, page)
        self.tiles = tiles

    def content(self, left, top, right):
        u, sheet = self.u, self.sheet
        if not self.tiles:
            # Without a title: the balls say what they are. The whole card leads to all values.
            bottom = self.balls(left, top, right - u(14))
            self.chevron(right, (top + bottom) / 2, ("values",))
            for tag in ("values", "card"):
                self.click(tag, partial(self.page.show, "values"))
            return bottom
        y = self.title(left, top, self.say("resists"), right) + u(2)
        y = self.balls(left, y, right)
        if sheet.values:
            y = self.numbers(left, y + u(14), right)
        return y

    def balls(self, left, y, right):
        u, sheet, theme = self.u, self.sheet, self.view.theme
        rows = sheet.resists
        if not rows:
            return self.words(left, y, self.say("unsure"), 10.5, right - left, fill=self.quiet)
        cell = (right - left) / len(rows)
        size = round(min(u(82 if self.tiles else 64), cell - u(8)))
        bottom, notes = y, [self.note(row) for row in rows]
        # The largest writing with which the lines of neighbouring balls stay apart. A long word goes on below behind
        # its hyphen where the ball is too narrow for it (26.12.2026: "unvollstän…").
        def largest(lines):
            return next((points for points in (9.5, 9, 8.5, 8) if all(measure(
                self, self.view.ui_font(points, "bold"), line) <= cell - u(8) for line in lines)), None)

        small = largest([note for note, _ink in notes])
        if small is None:
            notes = [(self.say("unsure_parts") if note == self.say("unsure") else note, ink) for note, ink in notes]
            small = largest([word for note, _ink in notes for word in note.split()]) or 7.5
        for index, row in enumerate(rows):
            middle, color = left + cell * (index + .5), RESISTS[row.key]
            if not row.complete:
                color = mix_color(color, "#8b8f95", .62)
            share = 1 if row.immune else max(0, row.value) / max(1, row.cap)
            tags = () if self.tiles else ("values",)
            self.paint.image(ball(self, size, share, color, mix_color(self.field, "#000000", .12)), middle, y + size / 2,
                             tags=tags)
            shown = self.say("immune") if row.immune else str(row.value).replace("-", "−")
            points = 11 if row.immune else 16 if self.tiles else 15
            font = self.view.ui_font(points, "bold")
            if measure(self, font, shown) > size * .84:
                font = fit_font(self, self.view.ui_font, points, shown, size * .84)
            for x, z in ((1, 1), (0, 2), (-1, 1), (0, 1), (1, 0), (-1, 0), (0, -1)):
                self.create_text(round(middle) + x, round(y + size / 2) + z, text=shown, font=font, fill="#1d1f23",
                                 tags=tags)
            self.create_text(round(middle), round(y + size / 2), text=shown, font=font, fill="#f4f2ee", tags=tags)
            low = self.words(middle, y + size + u(4), short_name(row.key, self.language), 10.5, cell - u(4),
                             align="center", tags=tags)
            note, ink = notes[index]
            if note:
                low = self.words(middle, low, note, small, cell - u(2), "bold", ink, align="center", tags=tags)
            bottom = max(bottom, low)
            tip = self.say("cap_tip", value=row.text, cap=self.percent(row.cap))
            if not row.complete:
                tip = self.say("unsure_tip")
            self.details.append(((middle - cell / 2, y, middle + cell / 2, low),
                                 (row.label, self.say("immune") if row.immune else tip)))
        return bottom

    def percent(self, value):
        return f"{value}%" if self.language == "en" else f"{value} %"

    def note(self, row):
        """What stands below a ball: how much is missing, never for a value that is not certain."""
        if row.immune:
            return "", None
        if not row.complete:
            return self.say("unsure"), self.quiet
        if row.missing:
            bad = BARS_AID["weak"] if self.aid else BAD_INK
            return self.say("short_of", count=row.missing), WARN_INK if row.key == "chaos" else bad
        if self.tiles and row.over:
            return self.say("above", count=row.over), self.quiet
        return "", None

    def numbers(self, left, y, right):
        u, rows = self.u, self.sheet.values
        gap = u(8)
        across = 3 if right - left >= u(330) else 2
        width = (right - left - (across - 1) * gap) / across
        for first in range(0, len(rows), across):
            part, height = [], 0
            for row in rows[first:first + across]:
                number = self.lay(row.text, 15, width - u(12), "bold")
                label = self.lay(row.label, 10, width - u(12), limit=2)
                note = self.lay(self.say("unsure"), 9, width - u(12), limit=1) if not row.complete else None
                part.append((row, number, label, note))
                height = max(height, number[2] + label[2] + (note[2] if note else 0) + 2 * u(9))
            for index, (row, number, label, note) in enumerate(part):
                x = left + index * (width + gap)
                self.paint.box(x, y, x + width, y + height, u(14), self.field, over=self.fill)
                color = POOLS.get(row.key) or self.view.theme.text
                if not row.complete:
                    color = mix_color(color, "#8b8f95", .6)
                line = self.put(x + width / 2, y + u(9), number, color, align="center")
                line = self.put(x + width / 2, line, label, mix_color(self.view.theme.text, self.field, .36),
                                align="center")
                if note:
                    self.put(x + width / 2, line, note, mix_color(self.view.theme.text, self.field, .36), align="center")
                    self.details.append(((x, y, x + width, y + height), (row.label, self.say("unsure_tip"))))
            y += height + gap
        return y - gap


class CheapCard(Card):
    """"Fast geschenkt": what costs next to nothing, one line for each kind; where it is stands in the chip or, for
    more than two places, in the tooltip."""

    SIDE = 34

    def content(self, left, top, right):
        page, theme, u = self.page, self.view.theme, self.u
        rows = self.sheet.cheap
        shown = rows if page.more else rows[:CHEAP]
        room = 0
        if len(shown) < len(rows):
            label = self.say("more", count=len(rows) - len(shown))
            width, height = self.pill_size(label, 9.5, 11)
            room = width + u(10)
        head = self.lay(self.say("cheap"), 12, right - left - room, "bold")
        self.put(left, top, head)
        if room:
            self.pill(right - width, top + (head[2] - height) / 2, label, self.field, theme.text, "more", page.show_more,
                      points=9.5, pad=11)
        y = top + head[2] + u(3)
        good = CHIP_GOOD if not self.aid else (FILLS_AID["good"][0], "#cfe9f2")
        for index, row in enumerate(shown):
            title, detail = page.cheap_words(row)
            chip = self.where(row, title, right - left)
            y = self.picture_row(left, y, right, partial(self.draw_cheap, row), title, "",
                                 chip=(chip, *(good if row.kind in AT_ONCE else (self.field, theme.text)), None)
                                 if chip else None,
                                 tag=f"cheap:{index}", command=page.cheap_action(row), tip=(title, detail),
                                 side=self.SIDE)
        return y - u(2)

    def where(self, row, title, room):
        """The chip's words, as long as they fit beside the title: the places, else that it can be done right away."""
        room -= self.u(self.SIDE) + self.u(12) + self.u(10) + measure(self, self.view.ui_font(11, "bold"), title)
        for label in (row.short, self.say("now") if row.kind in AT_ONCE else ""):
            if label and self.pill_size(label, 9.5, 12)[0] <= room:
                return label
        return ""

    def draw_cheap(self, row, x0, y0, x1, y1, tags):
        x, y, size = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0
        from poe2_hideout_view import currency_art

        name = row.currency or CHEAP_ART.get(row.kind, "")
        ref = item_art_ref(row.detail.split(", ")[0]) if row.kind == "flask" else currency_art(name) if name else ""
        if ref:
            self.filling(ref, x0, y0, x1, y1, tags=tags)
            return
        if row.places:
            item = self.sheet.items.get(row.places[0])
            if item and item.icon:
                self.item(item, row.places[0], x0, y0, x1, y1, self.tile, tags=tags, close=True)
                return
            self.place_sign(row.places[0], x, y, size * .7, self.tile, tags=tags)
            return
        self.paint.image(sign_icon(self, "spark", round(size * .7), "#9fc4e8"), x, y, tags=tags)


class NextCard(Card):
    """"Das lohnt sich als Nächstes": at most three items, each with its search or, without trade, the workbench."""

    def content(self, left, top, right):
        page, sheet, theme = self.page, self.sheet, self.view.theme
        y = self.words(left, top, self.say("next"), 12, right - left, "bold")
        if sheet.guide:
            data, index = sheet.guide
            phase = data.phases[index]
            name = phase_name(phase.title, self.language, names=phase.plan.get("names"), section=phase.section,
                              level=phase.level, own=own_phase(phase.id))
            y = self.words(left, y, self.say("by_guide", phase=name) if name else self.say("by_guide_alone"), 10,
                           right - left, fill=self.quiet)
        y += self.u(4)
        for index, row in enumerate(sheet.next):
            label, action = page.way(row, short=True)
            y = self.picture_row(left, y, right, partial(self.draw_item, row), row.title, row.detail,
                                 chip=(label, theme.active, "#ffffff", action) if action else None, tag=f"next:{index}",
                                 command=partial(page.open_slot, row.slot), tip=page.wish_tip(row), lines=0, heads=4)
        return y

    def draw_item(self, row, x0, y0, x1, y1, tags):
        self.item(row.own, row.slot, x0, y0, x1, y1, self.tile, tags=tags, close=True)


class AllGood(Card):
    def content(self, left, top, right):
        def draw(x0, y0, x1, y1, tags):
            self.paint.image(round_check(self, round(x1 - x0), True, "#2c5a35", "#bdf0c6"), (x0 + x1) / 2, (y0 + y1) / 2)
        return self.picture_row(left, top - self.u(7), right, draw, self.say("all_good"), self.say("all_good_more"),
                                lines=4, tile=False) - self.u(7)


class Loading(Card):
    def content(self, left, top, right):
        return self.words(left, top, self.say("loading"), 11, right - left, fill=self.quiet)


class GuideLine(Card):
    """The chosen build guide in one line; it leads to the tasks and news of the phase."""

    def content(self, left, top, right):
        page, u = self.page, self.u
        name, line, art, command = page.guide_line()

        def draw(x0, y0, x1, y1, tags):
            if not self.art(art, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, circle=True, tags=tags):
                self.paint.image(sign_icon(self, "bookmark", round((x1 - x0) * .7), "#9fc4e8"), (x0 + x1) / 2, (y0 + y1) / 2,
                                 tags=tags)
        bottom = self.picture_row(left, top - u(7), right - u(20), draw, name, line, tag="guide", command=command,
                                  tip=(name, line), tile=not art) - u(7)
        self.chevron(right, (top + bottom) / 2, ("guide",))
        return bottom


class Doll(Card):
    """The gear as the game lays it out, each place in the colour of its modifiers (draft B)."""

    def content(self, left, top, right):
        u, page, sheet = self.u, self.page, self.sheet
        side = u(46)
        start = left
        if picture := portrait_disc(self, sheet.art, side, zoom=1.25):
            self.paint.image(picture, left + side / 2, top + side / 2)
            start = left + side + u(12)
        head, line = self.lay(sheet.title, 14, right - start, "bold"), self.lay(page.level_line(), 10.5, right - start)
        whole = max(side, head[2] + line[2])
        self.put(start, self.put(start, top + (whole - head[2] - line[2]) / 2, head), line, self.quiet, tags=("age",))
        y = top + whole + u(13)
        gap = u(DOLL_GAP)
        scale = max(.8, min(1.2, (right - left) / u(396)))
        part = (right - left - 4 * gap) / sum(COLUMNS)
        across, down = [left], [y]
        for share in COLUMNS:
            across.append(across[-1] + share * part + gap)
        for row in ROWS:
            down.append(down[-1] + u(row) * scale + gap)
        for kind, (column, row, columns, rows) in DOLL.items():
            slot = sheet.hand(f"{kind}{page.weapon_set}") if kind in ("main", "off") else kind
            self.place(slot, across[column], down[row], across[column + columns] - gap, down[row + rows] - gap)
        if page.two_sets:
            self.sets(across[1], down[0], across[2] - gap, down[1] - gap)
        y = down[-1]
        others = [slot for slot in sheet.places if small(slot)]
        if others:
            count = max(4, min(len(others), 7))
            width = (right - left - (count - 1) * gap) / count
            for first in range(0, len(others), count):
                for index, slot in enumerate(others[first:first + count]):
                    x = left + index * (width + gap)
                    self.place(slot, x, y, x + width, y + u(56) * scale)
                y += u(56) * scale + gap
        return self.legend(left, y + u(4), right)

    def place(self, slot, x0, y0, x1, y1):
        u, page = self.u, self.page
        rating, chosen = self.sheet.places.get(slot), slot == page.slot
        fills = FILLS_AID if self.aid else FILLS
        state = rating.state if rating else ""
        if state == "empty" and not small(slot):
            state = "weak"
        fill = fills[state][0] if state in fills else self.field
        if chosen:
            fill = CHOSEN.get(self.view.theme.active) or mix_color(self.view.theme.active, "#ffffff", .16)
        tag = f"slot:{slot}"
        self.paint.box(x0, y0, x1, y1, u(13), fill, over=self.fill, tags=(tag,))
        inner_x, inner_y = max(u(5), (x1 - x0) * .1), u(7)
        if rating is None or rating.item is None:
            self.place_sign(slot, (x0 + x1) / 2, (y0 + y1) / 2, min(x1 - x0, y1 - y0) * .5, fill, tags=(tag,))
        else:
            self.item(rating.item, slot, x0 + inner_x, y0 + inner_y, x1 - inner_x, y1 - inner_y, fill, tags=(tag,))
        if chosen and state in fills:
            self.paint.disc(x1 - u(12), y0 + u(12), u(11), fills[state][2], over=fill, tags=(tag,))
        if page.marked and slot in page.marked[1]:  # what the clicked line of "Fast geschenkt" is about
            self.paint.disc(x0 + u(12), y0 + u(12), u(11), MARK, over=fill, tags=(tag, "marked"))
        if rating is not None:
            self.click(tag, partial(page.choose, slot))
            name = shown_name(rating.item) if rating.item else self.say("chip_empty")
            self.details.append(((x0, y0, x1, y1), (rating.label, name)))

    def sets(self, x0, y0, x1, y1):
        """Weapon set I or II, in the free place beside the weapon."""
        u, theme = self.u, self.view.theme
        size = min(u(30), (y1 - y0 - u(6)) / 2)
        for index, label in enumerate(("I", "II"), 1):
            on, tag = index == self.page.weapon_set, f"set:{index}"
            y = (y0 + y1) / 2 + (-1 if index == 1 else 1) * (size / 2 + u(3))
            self.paint.disc((x0 + x1) / 2, y, size, theme.active if on else self.field, over=self.fill, tags=(tag,))
            self.create_text(round((x0 + x1) / 2), round(y), text=label, font=self.view.ui_font(9.5, "bold"),
                             fill=theme.text if on else self.quiet, tags=(tag,))
            self.click(tag, partial(self.page.choose_set, index))

    def legend(self, left, y, right):
        u, font = self.u, self.view.ui_font(9.5)
        fills, x, tall = FILLS_AID if self.aid else FILLS, left, linespace(self, font)
        for state, key in (("good", "strong"), ("ok", "better"), ("weak", "poor")):
            label = self.say(key)
            width = u(17) + measure(self, font, label)
            if x > left and x + width > right:
                x, y = left, y + tall + u(3)
            self.paint.box(x, y + (tall - u(11)) / 2, x + u(11), y + (tall + u(11)) / 2, u(4), fills[state][1],
                           over=self.fill)
            self.create_text(round(x + u(17)), round(y), text=label, font=font, fill=self.quiet, anchor="nw")
            x += width + u(14)
        if self.page.marked:
            y += tall + u(4)
            self.paint.disc(left + u(5.5), y + tall / 2, u(11), MARK, over=self.fill)
            self.create_text(round(left + u(17)), round(y), anchor="nw", font=self.view.ui_font(9.5, "bold"),
                             text=fit(self, self.view.ui_font(9.5, "bold"), self.page.marked[0], right - left - u(17)),
                             fill=self.view.theme.text, tags=("mark",))
        return y + tall


class ItemCard(Card):
    """The chosen place: its item with each modifier's tier, and the ways to a better one."""

    def content(self, left, top, right):
        u, page, theme = self.u, self.page, self.view.theme
        rating = self.sheet.places.get(page.slot)
        if rating is None:
            return top
        item, state = rating.item, rating.state
        chips = {"good": CHIP_GOOD, "ok": CHIP_OK, "weak": CHIP_WEAK, "empty": CHIP_WEAK}
        if self.aid:
            chips = {**{key: (fill[0], "#eceae6") for key, fill in FILLS_AID.items()},
                     "empty": (FILLS_AID["weak"][0], "#eceae6")}
        chip = None
        if state != "open":
            chip = (self.say(f"chip_{state}"), *chips.get(state, (self.field, theme.text)), None)
        line = rating.label
        if state in ("good", "ok", "weak") and rating.mods and group_of(page.slot) not in ("flask", "charm"):
            line += " · " + self.say("mods", count=rating.count, room=rating.room)
        y = self.picture_row(left, top - u(5), right, lambda x0, y0, x1, y1, tags: self.item(
            item, page.slot, x0, y0, x1, y1, self.tile, tags=tags, close=True),
            shown_name(item) if item else rating.label, line if item else rating.reason, chip=chip, tag="item", lines=3)
        if flaws := self.sheet.flaws(page.slot):
            y = self.flaws(left, y + u(2), right, flaws) + u(3)
        y = self.mods(left, y + u(2), right, rating)
        remark = self.remark(rating)
        if remark:
            y = self.words(left, y + u(3), remark, 10, right - left, fill=self.quiet) + u(3)
        upgrade = page.upgrade(page.slot)
        if upgrade is not None and self.sheet.recommends(page.slot):  # the same as "Das lohnt sich als Nächstes"
            y = self.words(left, y + u(3), upgrade.title, 10.5, right - left, "bold")
            if upgrade.detail:
                y = self.words(left, y, upgrade.detail, 10, right - left, fill=self.quiet)
            y += u(3)
        if trade_off := self.sheet.trade_off(page.slot):
            before = y + u(5)
            y = self.pills(left, before, right, [(trade_off[0], self.field, self.quiet, "trade_off", None)])
            self.details.append(((left, before, min(right, left + self.pill_size(trade_off[0])[0]), y), trade_off))
            y += u(3)
        pills = []
        for index, (label, action) in enumerate(page.ways(upgrade, empty=item is None)):
            pills.append((label, theme.active if not index else self.field, "#ffffff" if not index else theme.text,
                          f"way:{index}", action))
        if pills:
            before = y + u(8)
            y = self.pills(left, before, right, pills)
            if tip := page.wish_tip(upgrade):
                self.details.append(((left, before, left + self.pill_size(pills[0][0])[0], y), tip))
        return y

    def flaws(self, left, y, right, flaws):
        """What is left to do on the item, as chips; the anointment leads to its window."""
        ink = CHIP_OK[1] if not self.aid else "#eceae6"
        fill = CHIP_OK[0] if not self.aid else FILLS_AID["ok"][0]
        anoint = self.page.view.app.open_anoint_window if self.page.slot == "amulet" else None
        return self.pills(left, y, right, [(words, fill, ink, f"flaw:{index}",
                                            anoint if index == len(flaws) - 1 else None)
                                           for index, words in enumerate(flaws)])

    def remark(self, rating):
        """The one sentence worth reading below the bars."""
        if rating.item is None or not rating.reasons:
            return ""
        if not rating.mods or rating.state in ("unique", "open") or small(rating.slot):
            return rating.reason
        return rating.reasons[-1] if rating.free and sum(rating.free) or len(rating.reasons) > 1 else ""

    def mods(self, left, y, right, rating):
        u, colors = self.u, BARS_AID if self.aid else BARS
        rated = any(row.tier for row in rating.mods)
        bar = min(u(92), (right - left) * .27) if rated else 0
        room = right - left - (bar + u(10) if rated else 0)
        for row in rating.mods:
            laid = self.lay(row.text + (f" ({self.say('fractured')})" if row.fractured else ""), 10.5, room)
            y += u(3)
            self.put(left, y, laid)
            if row.tier:
                color = colors["good" if row.quality >= .7 else "ok" if row.quality >= .45 else "weak"]
                thick = max(4, round(u(9)))
                self.bar(right - bar, y + (laid[2] - thick) / 2, right, thick, ((0, max(.06, row.share), color),))
                tip = self.say("reach_tip" if row.reach > 1 else "tier_tip", tier=row.tier, tiers=row.tiers,
                               reach=row.reach)
                if row.filler:
                    tip = f"{tip.rstrip('.')}. {self.say('filler_tip')}"
                self.details.append(((left, y, right, y + laid[2]), (row.text, tip)))
            y += laid[2] + u(3)
        for mod in rating.others:
            y = self.words(left, y + u(3), mod.text, 10, right - left, fill=self.quiet) + u(3)
        return y


class SkillsCard(Card):
    def content(self, left, top, right):
        u, sheet = self.u, self.sheet
        y = self.title(left, top, self.say("skills"), right) - u(4)
        if not sheet.skills:
            return self.words(left, y + u(4), self.say("no_skills"), 10.5, right - left, fill=self.quiet)
        side, small, gap = u(44), u(28), u(5)
        for skill in sheet.skills:
            start = left + side + u(12)
            head = self.lay(skill.name, 11, right - start, "bold", 2)
            level = self.lay(skill.gem.level_text, 10, right - start) if skill.gem.level_text else ((), None, 0)
            across = max(1, int((right - start + gap) // (small + gap)))
            lines = math.ceil(len(skill.supports) / across)
            words = head[2] + level[2] + (lines * (small + gap) + u(2) if lines else 0)
            height, y = max(side, words), y + u(7)
            self.paint.disc(left + side / 2, y + side / 2, side, mix_color(self.fill, "#000000", .4), over=self.fill)
            self.art(skill.gem.icon, left + side / 2, y + side / 2, side, circle=True)
            self.details.append(((left, y, left + side, y + side), (skill.name, skill.gem.text)))
            spot = self.put(start, y if lines else y + (height - words) / 2, head)
            if level[1]:
                spot = self.put(start, spot, level, self.quiet)
            for index, gem in enumerate(skill.supports):
                row, column = divmod(index, across)
                x, z = start + column * (small + gap) + small / 2, spot + u(4) + row * (small + gap) + small / 2
                self.paint.disc(x, z, small, self.field, over=self.fill)
                self.art(gem.icon, x, z, small - u(2), circle=True)
                self.details.append(((x - small / 2, z - small / 2, x + small / 2, z + small / 2), (gem.name, gem.text)))
            y += height + u(7)
        return y - u(4)


def same_kind(phase, character):
    """Whether a guide's phase is meant for the character: another class or ascendancy wants other things."""
    ways = {setup.ascendancy for setup in (phase, character)} - {""}
    return phase.class_name == character.class_name and len(ways) < 2


# The page ------------------------------------------------------------------------------------------------------------

def stamp(path):
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


class CharacterPage:
    """What the block shows, kept by the GuideWindow while the page is drawn anew. screen: "start", "gear", "skills",
    "values" or "guide"; notice: (words, whether the ways to a code go with it)."""

    def __init__(self, view):
        self.view = view
        self.store = CharacterStore(BlueprintProgress(view.app.build_import_store.directory.parent))
        self.entry = self.job = self.facts = self.asked = None
        self.found = {}  # the last Sheet by what it was worked out from
        self.failed, self.again_at, self.news = None, 0.0, {}
        self.known = None, ""  # the character's file and its ascendancy
        self.cards = []
        self.age = ""
        self.reset()

    def reset(self):
        self.screen, self.notice, self.more, self.explained = "start", None, False, False
        self.slot, self.weapon_set, self.again_at = "", 1, 0.0
        self.marked = None  # (words, places) of the line of "Fast geschenkt" that led to the gear

    @property
    def language(self):
        return self.view.app.language

    # What there is ---------------------------------------------------------------------------------------------------

    @property
    def stamp(self):
        path = self.store.progress.character_path
        return stamp(path), stamp(path.with_name(HISTORY_FILE))

    @property
    def there(self):
        """Whether a character is saved."""
        return self.stamp[0] is not None

    @property
    def art(self):
        """The name of the character's picture, "" without one."""
        mark = self.stamp[0]
        if mark is None:
            return ""
        if self.known[0] != mark:
            plan = self.store.plan()
            if plan is None:  # held by another program for the moment
                return self.known[1]
            self.known = mark, plan.get("ascendancy") or plan.get("className") or ""
        return self.known[1]

    @property
    def face(self):
        """Whose picture asks for the import: the class of the chosen guide, else the Witch."""
        from poe2_companion_ui import build_entry_class

        build = (self.facts or {}).get("build")
        return (build_entry_class(build) if build else "") or "Witch"

    def guide(self):
        """(key, phase id) of the guide in use, None without one."""
        from poe2_hideout_view import guide_in_use

        facts = self.facts or {}
        build, stage = facts.get("build"), facts.get("stage")
        if build is None or not guide_in_use(build, stage, facts["level"], facts["endgame"]):
            return None
        return build["id"], stage["id"], facts["level"]

    def basis(self):
        """What the Sheet rests on."""
        return self.stamp, self.language, self.guide()

    @property
    def sheet(self):
        return self.found.get("sheet")

    def key(self, facts):
        """The page's part of the HUD's content key; starts working out a new character on the way."""
        self.facts = facts
        if (entry := self.view._hideout_entry()) != self.entry:
            self.entry = entry
            self.reset()
        self.ask()
        if self.sheet and ago(self.sheet.imported, self.language) != self.age:
            for card in self.cards:
                if card.winfo_exists() and card.find_withtag("age"):
                    card.draw()
        ready = self.found.get("basis") == self.basis()
        return self.screen, self.basis(), ready, self.failed, self.notice, self.more, self.explained, self.guide_state()

    def guide_state(self):
        """What the guide's line says, for the content key."""
        facts = self.facts
        return bool(facts["build"]) and self.guide_line()[:2]

    # Working it out --------------------------------------------------------------------------------------------------

    def ask(self):
        """Works the character out in a thread where that has not been done yet."""
        if self.job is not None:
            return  # one at a time; wait() asks again for what has changed since
        basis = self.basis()
        if basis[0][0] is None:
            self.found.clear()
            self.failed = None
            return
        if self.found.get("basis") == basis or monotonic() < self.again_at:
            return
        self.asked = basis
        plan = self.guide_plan()
        box = {}

        def work():
            try:
                box["sheet"] = self.work_out(basis, plan)
            except Exception:  # noqa: BLE001 - a character nobody foresaw must not take the hideout with it
                logging.exception("Der Charakter lässt sich nicht auswerten.")
            box["done"] = True

        threading.Thread(target=work, name="character-sheet", daemon=True).start()
        self.job = self.later(40, self.wait, basis, box)

    def later(self, milliseconds, action, *values):
        """Runs action in a while. The root holds it: the HUD's window may be gone by then, which each action checks."""
        return self.view.app.root.after(milliseconds, action, *values)

    def wait(self, basis, box):
        """Takes over what the thread has worked out. While it did, another character, language or phase may have come:
        then the old one stays on the page until that is ready as well."""
        if not self.view.window.winfo_exists():
            self.job = None
            return
        if not box.get("done"):
            self.job = self.later(40, self.wait, basis, box)
            return
        self.job = self.asked = None
        if basis != self.basis():
            self.ask()
            if self.job is None:  # the character is gone
                self.view.update(self.view.app.state)
            return
        sheet, trouble = box.get("sheet"), self.store.trouble
        if sheet is not None:
            self.found, self.failed, self.again_at = {"basis": basis, "sheet": sheet}, None, 0.0
            self.check_slot()
        elif trouble == "locked":  # another program holds the file for a moment: no result, only a break
            self.failed, self.again_at = trouble, monotonic() + AGAIN
            self.later(round(AGAIN * 1000) + 50, self.try_again)
        else:
            self.failed, self.found = trouble or "failed", {"basis": basis}
        self.view.update(self.view.app.state)

    def try_again(self):
        if self.view.window.winfo_exists() and self.failed == "locked":
            self.again_at = 0.0
            self.ask()

    @property
    def message(self):
        """What the page without a readable character says: what the last import came to, else what is wrong."""
        return self.notice[0] if self.notice else text(self.failed, self.language) if self.failed else ""

    def tell(self, words, sources=False):
        """A message about an import; it goes by itself unless its help is open."""
        self.notice = notice = words, sources

        def gone():
            if self.notice is notice and self.view.window.winfo_exists():
                if self.explained:
                    self.later(NOTICE * 1000, gone)
                else:
                    self.drop_notice()

        self.later(NOTICE * 1000, gone)

    def drop_notice(self):
        self.notice, self.explained = None, False
        self.refresh()

    def guide_plan(self):
        if self.guide() is None:
            return None
        key, app = self.guide()[0], self.view.app
        return app.build_import_store.plans.get(key) or getattr(app, "bundled_plans", {}).get(key)

    def work_out(self, basis, plan):
        language, guide = basis[1], None
        if plan:
            key, phase, level = basis[2]
            data = BlueprintData(plan, key=key, language=language)
            index = data.index_of(phase)
            guide = data, index if index is not None else data.phase_at(level)
        sheet = self.store.sheet(language)
        if sheet is not None and guide and same_kind(guide[0].phases[guide[1]], sheet.character):
            sheet = self.store.sheet(language, guide=guide)
        if sheet is not None:
            for name in ("title", "resists", "values", "changes", "places", "cheap", "next", "skills"):
                getattr(sheet, name)
        return sheet

    # The player's clicks ---------------------------------------------------------------------------------------------

    def refresh(self, top=False):
        view = self.view
        if top:
            view.restore_route_scroll = 0
        try:
            view.update(view.app.state, force=True)
        finally:
            if top:
                view.restore_route_scroll = None

    def show(self, screen, marked=None):
        self.screen, self.notice, self.explained, self.marked = screen, None, False, marked
        if screen == "gear":
            self.check_slot()
        self.refresh(top=True)

    def back(self):
        self.show("start")

    def show_more(self):
        self.more = True
        self.refresh()

    def explain(self):
        self.explained = not self.explained
        self.refresh()

    def open_ninja(self):
        self.browse(NINJA_URL)

    def browse(self, url):
        try:
            if webbrowser.open(url):
                return
        except webbrowser.Error:
            pass
        self.view.flash(text("no_browser", self.language))

    def import_copied(self):
        """The one place that reads the clipboard, on the player's click."""
        try:
            code = self.view.window.clipboard_get()
        except tk.TclError:
            code = ""
        self.explained, self.notice = False, None
        try:
            taken = self.store.import_code(code)
        except NoCharacter as error:
            self.tell(say(self.language, *error.texts), True)
        except OSError:
            logging.exception("Der Charakter konnte nicht gespeichert werden.")
            self.tell(text("unsaved", self.language))
        except (ValueError, KeyError, TypeError, IndexError) as error:
            self.tell(self.problem(code, error), True)
        else:
            self.screen, self.more, self.slot, self.weapon_set = "start", False, "", 1
            self.marked, self.again_at = None, 0.0
            if taken.kind == "same":
                self.tell(text("same", self.language), True)
            self.tell_planner(taken.plan)
        self.refresh(top=True)

    def problem(self, code, error):
        """Why the copied text is no character, in words of this page; a code that is damaged keeps the import's own."""
        from poe2_build_import_interface import copied_code, import_problem

        if not code.strip():
            return text("nothing", self.language)
        return say(self.language, *import_problem("text", code, error)) if copied_code(code) else \
            text("no_code", self.language)

    def tell_planner(self, plan):
        """An open Blueprint planner shows the same character."""
        planner = getattr(self.view.app, "build_import_interface", None)
        if planner is not None and planner.window.winfo_exists() and hasattr(planner, "take_character"):
            planner.take_character(plan)

    def forget(self):
        language = self.language
        if not self.view.app.ask(text("forget", language), text("forget_ask", language), accept=text("remove", language),
                                 danger=True):
            return
        self.store.forget()
        self.tell_planner(None)
        self.reset()
        self.refresh(top=True)

    # The gear --------------------------------------------------------------------------------------------------------

    @property
    def two_sets(self):
        return self.sheet.two_sets

    def check_slot(self):
        """A place to begin with: the first item worth replacing, else the weapon."""
        places = self.sheet.places if self.sheet else {}
        if self.slot in places or not places:
            return
        self.slot = next((row.slot for row in self.sheet.next if row.slot in places), next(iter(places)))
        self.follow_set()

    def follow_set(self):
        if slot_kind(self.slot) in ("main", "off"):
            self.weapon_set = 2 if self.slot.endswith("2") else 1

    def open_slot(self, slot, marked=None):
        self.slot = slot
        self.follow_set()
        self.show("gear", marked)

    def choose(self, slot):
        """Another place on the doll: only its two cards are drawn again, the page stays."""
        self.slot = slot
        for card in self.cards:
            if card.winfo_exists():
                card.draw()

    def choose_set(self, number):
        self.weapon_set = number
        kind = slot_kind(self.slot)
        if kind in ("main", "off"):
            places = self.sheet.places
            self.slot = next((slot for each in (kind, "main", "off")
                              if (slot := self.sheet.hand(f"{each}{number}")) in places), self.slot)
        self.choose(self.slot)

    def upgrade(self, slot):
        try:
            return self.sheet.upgrade(slot)
        except (KeyError, TypeError, ValueError, AttributeError):
            logging.exception("Für den Platz %s gibt es keine Suche.", slot)
            return None

    @property
    def trade(self):
        return not (self.facts or {}).get("ssf")

    def ways(self, upgrade, *, empty=False, short=False):
        """((label, action), …) to a better item: the search first, without trade only the workbench."""
        found = []
        if upgrade is None:
            return found
        if self.trade and upgrade.gear:
            key = "find" if short else "find_one" if empty else "find_better"
            found.append((text(key, self.language), partial(self.search, upgrade)))
        if upgrade.craft:
            found.append((text("craft", self.language), partial(self.craft, upgrade)))
        return found

    def way(self, upgrade, *, short=False):
        ways = self.ways(upgrade, short=short)
        return ways[0] if ways else ("", None)

    def wish_tip(self, upgrade):
        """What the search looks for, as a tooltip."""
        if upgrade is None or not upgrade.wishes:
            return None
        loose = upgrade.loose
        lines = [wish.text for wish in upgrade.wishes if wish not in loose]
        if loose:
            lines += [text("some_of", self.language, count=len(loose) - 1), *(wish.text for wish in loose)]
        return text("looking", self.language), "\n".join(lines)

    def search(self, upgrade):
        from poe2_device_strip import trade_league

        app = self.view.app
        url = search_link(upgrade, trade_league(app), app)
        if url:
            self.browse(url)
        else:
            self.view.flash(text("no_trade", self.language))

    def craft(self, upgrade):
        app = self.view.app
        app.open_crafting_window()
        app.crafting_window.take_goal(*upgrade.craft, source=None if upgrade.goal else TEXT["for_character"][:2])

    def cheap_action(self, row):
        if row.kind == "anoint":
            return self.view.app.open_anoint_window
        if row.places and row.places[0] in self.sheet.places:
            return partial(self.open_slot, row.places[0], (self.cheap_words(row)[0], row.places))
        return None

    def cheap_words(self, row):
        """(title, detail) of a line of "Fast geschenkt"."""
        titles = CHEAP_TITLES.get(row.kind)
        title = say(self.language, *titles[row.count > 1]).format(count=row.count) if titles else row.title
        return title, say(self.language, *NO_ANOINT) if row.kind == "anoint" else row.detail

    # The words -------------------------------------------------------------------------------------------------------

    def level_line(self):
        """"Lich · Level 90 → 92 · vor 2 Min."; the first line names the ascendancy where the title does not."""
        sheet = self.sheet
        self.age = ago(sheet.imported, self.language)
        old = sheet.older.level if sheet.older and self.screen == "start" and sheet.changes else None
        level = f"Level {old} → {sheet.level}" if old and sheet.level and old != sheet.level else \
            f"Level {sheet.level}" if sheet.level else ""
        name = sheet.title if self.screen == "start" and sheet.changes else ""
        return " · ".join(filter(None, (name, level, self.age)))

    def guide_line(self):
        """(name, line, picture, command) of the guide's line on the page."""
        from poe2_build_editorial import plain_guide_text, stage_view
        from poe2_companion_ui import build_class_ref, build_entry_class

        view, facts, language = self.view, self.facts, self.language
        build, stage = facts["build"], facts["stage"]
        class_key = build_entry_class(build)
        art = build_class_ref(class_key) if class_key else ""
        name = str(build.get("name") or "Build-Guide")
        if not facts["offered"]:
            if self.guide() is None:
                return name, text("guide_unused", language), art, view._open_hideout_build
            own = own_phase(stage.get("id"))
            phase = phase_name(str(stage.get("name") or own and stage.get("label") or ""), language,
                               names=stage.get("names"), section=stage.get("guide_section") or "",
                               level=None if stage.get("manual_phase") else stage.get("min_level"), own=own)
            return name, phase or text("guide_open", language), art, view._open_hideout_build
        try:
            tasks = view._hideout_tasks(build, stage, stage_view(stage, language, keep_references=True), language)
        except (AttributeError, KeyError, TypeError, ValueError):
            logging.exception("Die Aufgaben des Build-Guides sind nicht lesbar.")
            tasks = []
        checks = view.app.checklist["checked"] if view.app.checklist_enabled else {}
        left = next((words for words, task in tasks if not checks.get(task)), None)
        if left:
            line = text("guide_now", language, task=plain_guide_text(left))
        elif tasks:
            line = text("guide_done", language)
        elif count := self.news_count(build, stage):
            line = text("guide_one" if count == 1 else "guide_news", language, count=count)
        else:  # nothing of the phase to show here
            return name, text("guide_open", language), art, view._open_hideout_build
        return name, line, art, partial(self.show, "guide")

    def news_count(self, build, stage):
        """How much is new in the guide's phase, kept: the line is asked for with every update of the HUD."""
        key = id(build), stage["id"], self.language
        if key not in self.news:
            self.news = {key: len(self.view._hideout_news(build, stage, self.language))}
        return self.news[key]


def render_character(view, parent, language, facts):
    """Draws the block with the page's cards."""
    page, px = view.character_page, view.layout.px
    page.facts, page.cards = facts, []
    page.ask()
    ready = page.there and page.sheet is not None and not page.failed
    if page.screen == "guide" and not facts["offered"] or page.screen != "guide" and not ready:
        page.screen = "start"
    if page.screen != "start":
        back = view.back_button(view.small_button(parent, "", page.back), 10)
        back.pack(anchor="w", pady=(0, px(6)))
        parent.hideout_back = back
        if page.screen == "guide":
            view._hideout_line(parent, page.guide_line()[0], points=12, font=view.ui_font(12, "bold"))
            view._hideout_build_check(parent, language, facts)
            return
    body = view._hideout_card(parent, "build", language)
    body.character_page = page

    def add(kind, where, **options):
        card = kind(view, where, page, **options)
        card.pack(fill="x", pady=(0, round(unit(view, 10))))
        page.cards.append(card)
        return card

    if not ready:
        if page.there and not page.failed:
            add(Loading, body)
        else:
            add(Welcome, body)
        if facts["build"] is not None:
            add(GuideLine, body)
        return
    left, right = view._hideout_columns(body)
    sheet = page.sheet
    again = text("again", language), page.import_copied
    gear, skills, values = ((text(key, language), partial(page.show, key)) for key in ("gear", "skills", "values"))
    if page.notice:
        add(Notice, left)
    if page.screen == "gear":
        page.check_slot()
        add(Doll, left)
        add(ItemCard, right)
        view._hideout_buttons(body, (again, skills))
        return
    if page.screen == "skills":
        add(SkillsCard, body if left is body else left)
        view._hideout_buttons(body, (again, gear, values))
        return
    if page.screen == "values":
        add(Resists, left, tiles=True)
        view._hideout_buttons(body, (again, gear))
        view.hideout_pill(left, text("forget", language), page.forget).pack(anchor="w")
        return
    add(Changes if sheet.changes and sheet.before else Portrait, left)
    add(Resists, left)
    if sheet.cheap:
        add(CheapCard, right)
    if sheet.next:
        add(NextCard, right)
    if not sheet.cheap and not sheet.next:
        add(AllGood, right)
    if facts["build"] is not None:
        add(GuideLine, right)
    view._hideout_buttons(body, (again, gear))
