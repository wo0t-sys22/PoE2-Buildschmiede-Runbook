"""The rewards of the Runeshape Combinations book ("Runenform-Kombinationen") and their prices.

The book lists what each Remnant recipe gives: currency such as "1x Thaumaturgic Flux (Level 19)", Kalguuran gems
("Skill Level 20: Verisium Manifestations", "Support: Scouring Flame") and Verisium ("Verisium Pile"). With the book
open the player presses the hotkey; the Runbook reads the game picture (no input to the game, GGG's rule of one
action per key press counts only those) and prices each row it recognises: currency from the market prices, a gem from one Trade search per gem and level (poe.ninja
lists no Kalguuran gems), kept an hour. Without a reading (Linux without a picture of the game or Tesseract) the
overview lists what the book can give, by value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import lru_cache
from itertools import chain
import logging
from queue import SimpleQueue
from statistics import median
import re
import threading
from time import monotonic, sleep
from types import SimpleNamespace

from poe2_lexicon import catalogue, lexicon_item_available
from poe2_market import QUOTE_UNITS, MarketQuote, market_item_key, market_quote, readable_unit
from poe2_overlay_lookup import search_text


# The Kalguuran gems: base items with the tag "runeforged" in the 1.0 client (Spieldaten 1.0.0.5.2, BaseItemTypes),
# without their ascendancy copies, by their Lexicon catalogue keys. Names in both languages come from the catalogue.
KALGUURAN_SKILLS = (
    "VerisiumManifestationPlayer", "PoweredByVerisiumPlayer", "MetaRemnantsOfKalguurPlayer", "GrimPillarsPlayer",
    "BitterDeadPlayer", "LeylinesPlayer", "FrostflameNovaPlayer", "HollowShellPlayer", "RefutationPlayer",
    "CurseOfRepulsionPlayer", "TriskelionCascadePlayer", "SkyfallPlayer", "DetonateLivingPlayer",
    "AnimusExchangePlayer", "EternalMarchPlayer", "WardboundMinionsPlayer", "FragmentsOfThePastPlayer",
    "ConductiveRunesPlayer", "MetaAnimusSplintersPlayer", "RunicReprievePlayer", "VoltaicBarrierPlayer",
    "ExplosiveTransmutationPlayer", "RainOfBladesPlayer",
)
KALGUURAN_SUPPORTS = (
    "SupportScouringFlamePlayer", "SupportRuneforgedBladesPlayer", "SupportConcussiveRunesPlayer",
    "SupportRunicInfusionPlayer", "SupportOlrothsHubrisPlayer", "SupportRunicExtractionPlayer",
    "SupportFistOfKalguurPlayer", "SupportHealingRunesPlayer", "SupportOlrothsConvictionPlayer",
)
# The highest level of a Kalguuran gem the book offers; "Skill: …" without a level gives the gem at level 1.
GEM_LEVEL_MAX = 20
# The book's flux and its Verisium, by English name.
FLUX = "Thaumaturgic Flux"
VERISIUM = "Verisium"

# How close a read line must come to a name (difflib ratio). OCR mistakes cost a letter or two; any other text on
# screen (chat, labels) differs by whole words.
MATCH_CUTOFF = .84
# Of the names within the cutoff the nearest few count, and only one the OCR's slips explain (_slips_only): at most one
# letter in WORD_SLIPS of each word, one in JOINED_SLIPS where the OCR split or joined words. A name a whole word
# apart is another item: "Ancient Rune of Extraction" came within the cutoff of "… of Detonation" and took its price
# (Fabi's book, 20.12.2026).
CLOSE_NAMES = 3
WORD_SLIPS = 4
JOINED_SLIPS = 10
# The markets the book's currency rows come from: runes, currency, Verisium with its flux, the Sagas. Their names join
# the Lexicon's (item_names): the Lexicon lacked three runes of 1.0 the market prices (Ancient Rune of Blades, of
# Extraction, of Mechanism; Fabi's book of 20.12.2026 showed no price beside Blades).
BOOK_MARKETS = ("Runes", "Currency", "Verisium", "Expedition")
# Words of a gem row's caption before the colon, in both client languages.
SKILL_WORDS = {"skill", "fertigkeit", "fertigkeiten", "fertigkeitsgemme", "gem", "gemme"}
SUPPORT_WORDS = {"support", "unterstutzung", "unterstutzungsgemme", "unterstutzungen"}
PILE_WORDS = {"pile", "haufen", "stapel", "berg"}
# "1x ", which the OCR may read as "Ix ", "lx " or "|x ", and "10x ", read as "lox " (Fabi's 4K book of 20.12.2026: the
# row "10x Chaos Orb" was no reward, its column lost the row).
_COUNT = re.compile(r"^\W*([0-9ilo|]{1,3})\s*[x×]\s+", re.I)
# A count that was not read is a word of at most this many characters before the name, mostly with its x: "$x", "ax",
# "?x" (the Linux reader's for one it is unsure of), "ty".
UNREAD_COUNT = 4
_LEVEL = re.compile(r"\(?\b(?:level|stufe|lvl|lv)\.?\s*([0-9ilo|]{1,2})\b\)?", re.I)
_LEVEL_WORD = re.compile(r"\b(?:level|stufe|lvl|lv)\b", re.I)
_DIGITS = str.maketrans("ilo|IO", "110110")
# Names hold no digits: a 1 or 0 the OCR read in a name is an l or o ("Grim Pi11ars").
_LETTERS = str.maketrans("10", "lo")


@dataclass(frozen=True)
class BookLine:
    """One line of text the OCR read, with its box (x, y, width, height) on screen."""
    text: str
    box: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass(frozen=True)
class BookReward:
    """A reward row of the book. kind: "item" (market price), "skill" or "support" (Trade search), "verisium", or
    "other": a row of the book the Runbook cannot price, such as "Unique Jewellery" (which item it gives is not
    known), named by its text. counted: the row writes its count, "1x Regal Orb" as well as "3x Exalted Orb". unsure:
    it writes one that was not read (`count` stays 1): the column shows "?×", its worth is not known (best_row). shown:
    the row's name as the book writes it, in the game client's language (book_name). market: the market category of
    an item only the market's names knew (item_names), "" for the Lexicon's."""
    kind: str
    name: str
    level: int | None = None
    count: int = 1
    line: BookLine | None = None
    counted: bool = False
    shown: str = field(default="", compare=False)
    market: str = field(default="", compare=False)
    unsure: bool = False

    @property
    def gem(self):
        return self.kind in ("skill", "support")

    def book_name(self):
        """The row's name as the book writes it, without its count (Fabi, 20.12.2026: each row of the column names its
        row, so a column that slipped still reads right): the name the OCR matched in the client's language, a level
        as the book words it ("Thaumaturgic Flux (Level 19)", "Grim Pillars (Level 20)"), else the text read."""
        return self.shown or self.name

    def market_key(self):
        """(category, key) of the market price, None for gems and items the market does not list."""
        if self.kind == "verisium":
            return market_item_key(VERISIUM)
        if self.kind != "item":
            return None
        found = market_item_key(self.name, self.level)
        if found is None and self.market:
            # An item the Lexicon lacks: its row in the market that knew it.
            return self.market, search_text(self.name if self.level is None else f"{self.name} (Level {self.level})")
        return found

    def label(self, language):
        if self.kind == "other":
            return self.name
        name = _german_names().get(self.name, self.name) if language == "de" else self.name
        if self.kind == "item" and self.level is not None:
            name = f"{name} ({'Stufe' if language == 'de' else 'Level'} {self.level})"
        if self.kind == "verisium":
            return "Verisium-Haufen" if language == "de" else "Verisium Pile"
        prefix = "?× " if self.unsure else f"{self.count}× " if self.kind == "item" and self.count > 1 else ""
        return prefix + name


def _number(text):
    digits = text.translate(_DIGITS)
    return int(digits) if digits.isdigit() else None


@lru_cache(maxsize=1)
def _gem_index():
    """search key of each gem name, English and German -> (English name, "skill" or "support", the name as written)."""
    data = catalogue()
    index = {}
    for kind, rows in (("skill", data["skills"]), ("support", data["supports"])):
        for row in rows.values():
            name = row.get("name")
            if not name:
                continue
            for label in (name, row.get("de")):
                if label:
                    index.setdefault(search_text(label), (name, kind, label))
    return index


@lru_cache(maxsize=1)
def _item_index():
    """search key of each currency name without its level, English and German -> (English name without level, the
    name as written without level, "": market_item_key finds its market)."""
    index = {}
    for item in catalogue()["items"]:
        if item.get("kind") != "currency" or not lexicon_item_available(item) or not item.get("name"):
            continue
        english = _without_level(item["name"])
        for label in (item["name"], item.get("de")):
            if label:
                index.setdefault(search_text(_without_level(label)), (english, _without_level(label), ""))
    return index


def item_names(snapshots=None):
    """The names a row of the book may give, as indexes like _item_index in the order they count: the Lexicon's,
    then those of the market rows in `snapshots` ({category: snapshot}) the Lexicon lacks, with their category. The
    Lexicon's stays as it is (no copy of its 2,600 names for each reading)."""
    lexicon = _item_index()
    market = {}
    for category, snapshot in (snapshots or {}).items():
        for row in snapshot.rows if snapshot is not None else ():
            if row.variant:
                continue
            english = _without_level(row.name)
            for label in (row.name, row.name_de):
                if label and (key := search_text(_without_level(label))) not in lexicon:
                    market.setdefault(key, (english, _without_level(label), category))
    return (lexicon, market) if market else (lexicon,)


@lru_cache(maxsize=1)
def _german_names():
    names = {}
    data = catalogue()
    for rows in (data["skills"].values(), data["supports"].values()):
        for row in rows:
            if row.get("name") and row.get("de"):
                names.setdefault(row["name"], row["de"])
    for item in data["items"]:
        if item.get("kind") == "currency" and item.get("name") and item.get("de"):
            names.setdefault(_without_level(item["name"]), _without_level(item["de"]))
    return names


def _without_level(name):
    return re.sub(r"\s*\((?:Level|Stufe) \d+\)\s*$", "", name).strip()


def _closest(key, *indexes):
    """The entry of the name `key` reads as, in the first of `indexes` that has it; None for any other text."""
    key = key.translate(_LETTERS)
    if not key or len(key) < 4:
        return None
    match = key if any(key in index for index in indexes) else next(
        (name for name in get_close_matches(key, chain(*indexes), n=CLOSE_NAMES, cutoff=MATCH_CUTOFF)
         if _slips_only(key, name)), None)
    return next((index[match] for index in indexes if match in index), None) if match else None


def _edits(text, other):
    """Letters to change, add or drop to turn `text` into `other` (Levenshtein)."""
    row = list(range(len(other) + 1))
    for index, letter in enumerate(text, 1):
        before, row[0] = row[0], index
        for place, wanted in enumerate(other, 1):
            before, row[place] = row[place], min(row[place] + 1, row[place - 1] + 1, before + (letter != wanted))
    return row[-1]


def _slips_only(read, name):
    """Whether the search key `read` differs from `name` only as the OCR misreads: a letter in WORD_SLIPS of each word
    ("Ancicnt Rune of Bladcs"), one in JOINED_SLIPS of the letters where it split or joined words ("Runeof"), never a
    whole word ("Extraction" for "Detonation")."""
    words, wanted = read.split(), name.split()
    if len(words) == len(wanted):
        return all(_edits(word, target) <= max(1, len(target) // WORD_SLIPS) for word, target in zip(words, wanted))
    joined = "".join(wanted)
    return _edits("".join(words), joined) <= max(1, len(joined) // JOINED_SLIPS)


def _level_word(match):
    """How the book words a level it wrote: "Stufe" in the German client, else "Level"."""
    return "Stufe" if "stufe" in match[0].casefold() else "Level"


def _counted(text):
    """(count, the text after it, whether the row writes a count) of a row's text: "3x Exalted Orb" -> 3; "0x", a
    count misread, -> 0."""
    if counted := _COUNT.match(text):
        return _number(counted[1]), text[counted.end():].strip(), True
    return 1, text, False


def _uncounted_item(text, names):
    """(the entry of the item named by a text without a readable count, None for another text; whether a count that was
    not read stands before the name): "$x Chaos Orb"."""
    key = search_text(text)
    found = _closest(key, *names)
    first, _, rest = text.partition(" ")
    if rest and len(first) <= UNREAD_COUNT and not any(key.translate(_LETTERS) in index for index in names):
        named = _closest(search_text(rest), *names)
        # Another short word before a name is other text ("43 Gold"), unless the name was read with it.
        if named and (named == found or first[-1] in "xX×"):
            return named, True
    return found, False


def read_reward(line, names=None):
    """The reward a line of the book names, or None for any other text. names: the items it may name (item_names),
    the Lexicon's without."""
    text = line.text.replace(";", ":").strip()
    caption, colon, rest = text.partition(":")
    if colon:
        words = set(search_text(caption).split())
        gem = _closest(search_text(rest), _gem_index())
        if gem and (words & (SKILL_WORDS | SUPPORT_WORDS) or len(words) <= 3):
            name, kind, shown = gem
            if words & SUPPORT_WORDS:
                kind = "support"
            level = _LEVEL.search(caption)
            number = _number(level[1]) if level else None
            if number is not None and not 1 <= number <= GEM_LEVEL_MAX:
                number = None
            if kind == "skill" and number is None and _LEVEL_WORD.search(caption):
                return None  # its level was not read: the price of level 1 would be another gem's
            if kind == "skill" and number:
                shown = f"{shown} ({_level_word(level)} {number})"
            # Support gems have no level; a skill row without one gives the gem at level 1.
            return BookReward(kind, name, number or (None if kind == "support" else 1), line=line, shown=shown)
    count, text, counted = _counted(text)
    words = search_text(text).split()
    if VERISIUM.casefold() in words and PILE_WORDS & set(words) and len(words) <= 4:
        return BookReward("verisium", VERISIUM, line=line, shown=text.removeprefix("?x "))
    level = None
    if match := _LEVEL.search(text):
        level = _number(match[1])
        text = text[:match.start()] + text[match.end():]
    names = names or item_names()
    found, unread = (_closest(search_text(text), *names), not count) if counted else _uncounted_item(text, names)
    if not found:
        return None
    name, shown, market = found
    if level is not None:
        shown = f"{shown} ({_level_word(match)} {level})"
    return BookReward("item", name, level, count or 1, line=line, counted=counted or unread, shown=shown, market=market,
                      unsure=unread)


def book_area(rewards):
    """(x, y, width, height) on screen around the book's rows that were read."""
    boxes = [reward.line.box for reward in rewards]
    left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
    right, bottom = max(box[0] + box[2] for box in boxes), max(box[1] + box[3] for box in boxes)
    return left, top, right - left, bottom - top


# The game draws the book the same way each time (Fabi, 19.12.2026): a reading of it finds its rows at the same place.
# Two readings put the rows at the same place when they differ by at most half a row and their row distances by at
# most this share. The rows themselves need not stand on one grid: a row with its combination's pictures above it is
# taller (Fabi, 20.12.2026), the column follows each row where it was read.
GRID_PITCH_TOLERANCE = .1


@dataclass(frozen=True)
class BookGrid:
    """Where the book's rows sit on screen, to tell whether two readings found the book at the same place: the right
    edge they are set flush to, the centre of the first row and the mean distance from one row to the next."""
    right: float
    origin: float
    pitch: float

    def matches(self, other):
        """Whether `other` puts the rows at the same place, within half a row."""
        half = self.pitch / 2
        return (abs(self.right - other.right) <= half and abs(self.origin - other.origin) <= half
                and abs(self.pitch - other.pitch) <= self.pitch * GRID_PITCH_TOLERANCE)

    def offset(self, other):
        """(right, down) in pixels from this grid to `other`."""
        return other.right - self.right, other.origin - self.origin


def book_grid(rewards):
    """The grid of the rows that were read; None for fewer than two rows on separate lines."""
    boxes = [reward.line.box for reward in rewards if reward.line is not None and reward.line.box[3] > 0]
    if len(boxes) < 2:
        return None
    height = median(box[3] for box in boxes)
    centres = sorted(box[1] + box[3] / 2 for box in boxes)
    # Rows the OCR missed leave a gap of two or more rows; two lines of one row none.
    gaps = [after - before for before, after in zip(centres, centres[1:]) if after - before > height / 2]
    if not gaps:
        return None
    step = median(gaps)
    pitch = sum(gaps) / sum(max(1, round(gap / step)) for gap in gaps)
    origin = median(centre - round((centre - centres[0]) / pitch) * pitch for centre in centres)
    return BookGrid(median(box[0] + box[2] for box in boxes), origin, pitch)


# The price column beside the book, variant C of the draft (Fabi, 20.12.2026): one column at the book's edge, each row
# at the height of its row in the game, the best row green. Its sizes are shares of the distance between two rows of a
# full book, measured on Fabi's picture (rows COLUMN_PITCH px apart): a row of the column 64 px high (the chips before
# 40), the price 35 px, its currency's picture 52 px (twice the 26 before).
COLUMN_PITCH = 83
COLUMN_SIZES = {
    "row": 64, "price": 35, "unit": 52, "small": 21, "head": 48, "title": 23, "close": 20,
    # Count and name of each row as the book writes them (Fabi, 20.12.2026), a long name cut at `names` with "…".
    "name": 22, "names": 200,
    # The panel: its rows `inset` from its edge, their content `pad` from theirs, `space` between count, name and
    # price; `gap` under the title, `foot` under the last row; the lines between rows end `line` from the edge.
    "inset": 6, "pad": 12, "space": 8, "gap": 5, "foot": 8, "radius": 16, "cell_radius": 12, "line": 16,
    # The least width: the draft's 214 px.
    "width": 214,
}
# Without a grid (a single row read) the rows' distance from the height of the OCR's line (Fabi's book: 95 of 38).
PITCH_PER_LINE = 2.5
PITCH_RANGE = (30, 240)
# The least sizes on a small screen, in pixels.
COLUMN_LEAST = {"price": 12, "small": 10, "name": 10, "names": 80, "title": 11, "close": 10, "unit": 16, "row": 22}
# Letters that reach below the line: a line with one of them is about DESCENDER_SHARE as high as one without (Fabi's
# 4K book: "Verisium Pile" 30 px, "Skill Level 20: Powered by Verisium" 36 px). The share errs low: the column
# rather comes out a little smaller than larger than at a full book.
DESCENDERS = frozenset("gjpqy(),;")
DESCENDER_SHARE = 1.2


def book_pitch(rewards, grid=None):
    """The distance between two of the book's rows on screen: the grid's (the rows' own without one), else from the
    height of the lines read."""
    grid = grid or book_grid(rewards)
    if grid is not None:
        pitch = grid.pitch
    else:
        heights = [reward.line.box[3] for reward in rewards if reward.line is not None and reward.line.box[3] > 0]
        pitch = PITCH_PER_LINE * median(heights) if heights else COLUMN_PITCH
    return min(PITCH_RANGE[1], max(PITCH_RANGE[0], pitch))


def writing_pitch(rewards):
    """The distance of a full book's rows at the size of the book's writing, None without a line read: PITCH_PER_LINE
    times the highest line, a line without descenders counted DESCENDER_SHARE higher."""
    heights = [box[3] * (1 if DESCENDERS & set(reward.line.text) else DESCENDER_SHARE) for reward in rewards
               if reward.line is not None and (box := reward.line.box)[3] > 0]
    return PITCH_PER_LINE * max(heights) if heights else None


def size_pitch(rewards, grid=None):
    """The row distance the column takes its sizes from: the book's (book_pitch), at most that of a full book at the
    size of its writing (writing_pitch). Fabi, 20.12.2026: two rows with their combination's pictures above them
    stand 162 px apart, where a full book's stand 95, and the column's title, prices and pictures grew with them. Its
    rows keep the book's own distance."""
    pitch = book_pitch(rewards, grid)
    writing = writing_pitch(rewards)
    if writing is not None:
        pitch = min(pitch, max(PITCH_RANGE[0], writing))
    return pitch


def column_sizes(pitch):
    """The column's sizes in pixels at the row distance `pitch` (size_pitch), as COLUMN_SIZES at COLUMN_PITCH."""
    return SimpleNamespace(**{name: max(COLUMN_LEAST.get(name, 1), round(pitch * value / COLUMN_PITCH))
                              for name, value in COLUMN_SIZES.items()})


def row_centre(reward):
    """The height of the row's line on screen."""
    box = reward.line.box
    return box[1] + box[3] / 2


# The rows of Fabi's book of 20.12.2026 (4K): a short row's line stands 95 px below the one before, a tall row's (the
# combination's pictures above it) 162 px, a short row's below a tall one 85 px. A line nearer than ROW_NEAR of a short
# row's distance to a row belongs to it (a second line of the row, a tooltip over it); one up to ROW_REACH rows above
# the first row or below the last is the book's next row, a tall one too, two rows apart it is not.
ROW_NEAR = .75
ROW_REACH = 1.85
# A gap between two rows read holds rows the OCR missed only where it is within MISSED_FIT of a whole number of short
# rows: two rows (190 px) hold one. A tall row (1.7 rows) or a tall one beside a missed one (2.7) holds none the column
# could place: where the missed row stood is not known, and a dash there stood beside the wrong row of the book.
MISSED_FIT = .2
# A distance between two rows read within SHORT_ROW_FIT of a full book's at the size of its writing (writing_pitch: 93
# to 102 px at 95 on Fabi's books, too rough to tell 1.7 rows from 2) is a short row's. Only where the row above came
# a short row's distance from the one above it too, the row above is short: the 85 px from a tall row's line to a
# short one's would make a tall row (162 px) two rows with one missed between.
SHORT_ROW_FIT = (.8, 1.2)


def row_pitch(rewards):
    """The distance between two short rows of the book, as the rows read show it, else that of a full book at the size
    of its writing (writing_pitch); COLUMN_PITCH without a line read."""
    writing = writing_pitch(rewards)
    if writing is None:
        return COLUMN_PITCH
    lined = [reward for reward in rewards if reward.line is not None and reward.line.box[3] > 0]
    height = median(reward.line.box[3] for reward in lined)
    centres = sorted(row_centre(reward) for reward in lined)
    gaps = [below - above for above, below in zip(centres, centres[1:]) if below - above > height / 2]

    def short(gap):
        return SHORT_ROW_FIT[0] * writing <= gap <= SHORT_ROW_FIT[1] * writing

    found = [gap for before, gap in zip(gaps, gaps[1:]) if short(before) and short(gap)]
    return max(PITCH_RANGE[0], median(found) if found else writing)


def missed_rows(centres, pitch):
    """Heights of the rows the OCR missed between rows read at `centres` (rows `pitch` apart): evenly in a gap of two or
    more whole rows, none in any other (MISSED_FIT)."""
    rows = sorted(set(round(centre, 1) for centre in centres))
    missed = []
    for above, below in zip(rows, rows[1:]):
        share = (below - above) / pitch
        count = round(share)
        if count >= 2 and abs(share - count) <= MISSED_FIT:
            missed += [above + (below - above) * step / count for step in range(1, count)]
    return missed


def column_lines(centres):
    """Heights of the lines between the column's rows: halfway between two neighbours."""
    rows = sorted(set(round(centre, 1) for centre in centres))
    return [(above + below) / 2 for above, below in zip(rows, rows[1:])]


# Where the column stands (Fabi, 20.12.2026: "in 4 von 4 Fällen nicht an der richtigen Position"). His four pictures
# showed every row of the column about a row above its row of the book: the column had been moved by its title, and the
# shift kept for later books ([87, -94]) moved every row 94 px up. The rows' heights are the book's and nothing else's:
# the player moves the column sideways only (column_place), and after it shows each row is measured against its row of
# the book (row_drift). Beside the book the column starts COLUMN_GAP lines of the book's writing right of its rows.
COLUMN_GAP = 2.6
# A row of the column may stand this many pixels off its row of the book (rounding) before it counts as misplaced.
ROW_DRIFT = 3


def column_rows(rewards):
    """[(height on screen, reward)] of the column's rows, top to bottom: each of the book's rows where it was read, a row
    the OCR missed between two read a dash (kind "other", no name; missed_rows)."""
    rows = sorted(((row_centre(reward), reward) for reward in rewards), key=lambda row: row[0])
    rows += [(centre, BookReward("other", "")) for centre in missed_rows([centre for centre, _ in rows],
                                                                         row_pitch(rewards))]
    return sorted(rows, key=lambda row: row[0])


def column_frame(centres, sizes, monitor=None):
    """(top, height, title below) of the column's window on screen: the title above the first row, a narrow foot under
    the last. A row at height `centre` stands `centre - top` from the window's top edge. Where the title above would
    leave the `monitor` (left, top, right, bottom) and fits below, it stands under the last row, a foot above the first:
    the rows stay at the book's (Fabi, 20.12.2026, 15:45: a book high on the screen, the window held at its top edge,
    "Spalte steht +82 px neben den Buchzeilen am Bildschirmrand")."""
    first, last = min(centres), max(centres)
    top = round(first - sizes.row / 2 - sizes.gap - sizes.head)
    if monitor and top < monitor[1]:
        below = round(first - sizes.row / 2 - sizes.foot)
        bottom = round(last + sizes.row / 2 + sizes.gap + sizes.head)
        if bottom <= monitor[3]:
            return below, bottom - below, True
    return top, round(last + sizes.row / 2 + sizes.foot) - top, False


def column_left(rewards, grid=None, least=16):
    """(x of the column's left edge, x of the book's rows' right edge) on screen: COLUMN_GAP lines of the book's
    writing right of its rows, past its frame and scroll bar. least: the smallest line height counted (pixels)."""
    boxes = [reward.line.box for reward in rewards if reward.line is not None]
    right = round(grid.right) if grid else max(box[0] + box[2] for box in boxes)
    line = max(least, round(median(box[3] for box in boxes)))
    return right + round(COLUMN_GAP * line), right


def column_layout(rewards, grid=None, least=16, monitor=None):
    """Where the column stands beside the book, without Tk: its rows (column_rows) with their `centres` and
    `rewards`, its `sizes` (column_sizes; a row never reaches into the next), the window's `top` and `height` with the
    title above the rows or, at the top of the `monitor` (left, top, right, bottom), `below` them (column_frame), where
    its rows' layer starts in it (`layer`, the layer `layer_height` high) and the middle of its title line (`head`), its
    `left` edge and the book's rows' right `edge` (column_left). least: the smallest line height counted, in pixels."""
    rows = column_rows(rewards)
    centres = [centre for centre, _ in rows]
    sizes = column_sizes(size_pitch(rewards, grid))
    nearest = min((below - above for above, below in zip(centres, centres[1:])), default=sizes.row)
    sizes.row = max(min(sizes.row, round(nearest) - 2), min(sizes.row, sizes.name + 6))
    top, height, below = column_frame(centres, sizes, monitor)
    left, edge = column_left(rewards, grid, least)
    if below:
        layer, layer_height, head = 0, height - sizes.head, height - round(sizes.head / 2)
    else:
        layer, layer_height, head = sizes.head, height - sizes.head - sizes.foot, round(sizes.head / 2)
    return SimpleNamespace(centres=centres, rewards=[reward for _, reward in rows], sizes=sizes, top=top,
                           height=height, below=below, layer=layer, layer_height=layer_height, head=head, left=left,
                           edge=edge)


def column_place(left, top, width, right=0, work=None):
    """(x, y) of the column's window. x: `left` moved `right` pixels as the player moved it, whole on the `work` area
    (left, top, right, bottom) of the book's monitor. y: always `top`, so each row stands at its row of the book; at the
    monitor's top the title went below the rows (column_frame), never the rows off the book's."""
    x = left + right
    if work:
        x = max(work[0], min(x, work[2] - width))
    return x, top


def row_drift(book, column):
    """How far each row of the column stands below its row of the book (negative: above), in pixels: `book` the heights
    the book's rows were read at, `column` those the column's rows stand at on screen, in the same order."""
    return [seen - wanted for wanted, seen in zip(book, column)]


# Two pictures of a book that stood still put its rows at the same place: within ROW_SETTLED of a short row's distance
# (6 px at 4K, the OCR's boxes on the half-size picture vary by 2), at least ROW_SETTLED_LEAST pixels. A picture of the
# book while it still moved, or scrolled, differs by more; the reading takes pictures until two in a row agree.
ROW_SETTLED = .06
ROW_SETTLED_LEAST = 3


def _right_edge(rewards):
    """The x the rows read end at, as their median: the book sets them flush right."""
    return median(reward.line.box[0] + reward.line.box[2] for reward in rewards)


def _same_row(one, other):
    """Whether two rows read may be the same row of the book: the same count and item; a row the Runbook cannot price
    reads differently each time, a count it did not read may be any."""
    return "other" in (one.kind, other.kind) or ((one.kind, one.name, one.level) == (other.kind, other.name, other.level)
                                                 and (one.count == other.count or one.unsure or other.unsure))


def _twin(row, rows):
    """The row of `rows` that is `row` in another reading: the nearest that may be the same row (_same_row)."""
    return min((other for other in rows if _same_row(row, other)),
               key=lambda other: abs(row_centre(other) - row_centre(row)), default=None)


def same_rows(first, second):
    """Whether two readings put the book's rows at the same place: the same right edge, and every row of the reading
    with fewer rows at a row of the other with the same name, each within ROW_SETTLED of a row apart. A tooltip over some
    rows hides them from one picture; the rows both read still agree. Rows that scrolled by a whole row have new names."""
    first = [reward for reward in first if reward.line is not None and reward.line.box[3] > 0]
    second = [reward for reward in second if reward.line is not None and reward.line.box[3] > 0]
    if not first or not second:
        return False
    tolerance = max(ROW_SETTLED_LEAST, ROW_SETTLED * row_pitch(first))
    if abs(_right_edge(first) - _right_edge(second)) > tolerance:
        return False
    fewer, more = sorted((first, second), key=len)
    for row in fewer:
        twin = _twin(row, more)
        if twin is None or abs(row_centre(twin) - row_centre(row)) > tolerance:
            return False
    return True


def reading_offset(first, second):
    """(right, down) in pixels from one reading's rows to another's, for the log: the right edges' and the rows'
    heights' (each row of `second` from the same row of `first`, _twin), as medians."""
    first = [reward for reward in first if reward.line is not None]
    second = [reward for reward in second if reward.line is not None]
    if not first or not second:
        return 0, 0
    right = _right_edge(second) - _right_edge(first)
    downs = [row_centre(row) - row_centre(twin) for row in second if (twin := _twin(row, first)) is not None]
    return right, median(downs) if downs else 0


# A press shows the column once, at a place two pictures agree on (Fabi, 20.12.2026, 15:46: "dazwischen ist es noch hin
# und her gesprungen": each picture that put the rows elsewhere moved the column there). settled_reading decides after
# each picture, plausible_reading after the last one a press may take.


def settled_reading(readings, known=None):
    """The index of the reading of `readings` (a press's readings with the book so far, oldest first) to show, or
    None while no two agree: the newest agrees with the one before (same_rows; of the two the one with more rows), or
    with `known`, the reading last settled at this game window (the newest: it shows the book as it is now)."""
    if len(readings) >= 2 and same_rows(readings[-2], readings[-1]):
        return len(readings) - 1 if len(readings[-1]) >= len(readings[-2]) else len(readings) - 2
    if readings and known and same_rows(known, readings[-1]):
        return len(readings) - 1
    return None


def plausible_reading(readings):
    """(index, why) of the reading to show once a press has taken its pictures and none settled (settled_reading; one
    that agreed with the reading last settled at this game window would have): one that more other readings of the
    press agree with than with any other ("twice"), else the one nearest the others ("middle": the median of its rows'
    offsets to theirs). Of equals the one with the lowest lines wins (a box the OCR read at a slant is higher than its
    line: Fabi's video of 20.12.2026, 15:46, 30 px upright, up to 96 px at -9.2°), then the one with more rows, then the
    newest. Never simply the last: it is no likelier than any other."""
    if not readings:
        return None

    def low(index):
        heights = [reward.line.box[3] for reward in readings[index] if reward.line is not None]
        return -median(heights) if heights else 0

    agree = [sum(same_rows(reading, other) for place, other in enumerate(readings) if place != index)
             for index, reading in enumerate(readings)]
    if max(agree):
        return max(range(len(readings)),
                   key=lambda index: (agree[index], low(index), len(readings[index]), index)), "twice"

    def spread(index):
        offsets = [reading_offset(readings[index], other) for place, other in enumerate(readings) if place != index]
        return -median(abs(right) + abs(down) for right, down in offsets) if offsets else 0

    return max(range(len(readings)),
               key=lambda index: (spread(index), low(index), len(readings[index]), index)), "middle"


def shorten(text, width, measure, mark="…"):
    """`text` to at most `width` pixels (measure(text) gives its width). A long name loses its first words, "…" in
    their place: the words that tell rows apart stand at the end (a player's rune book of 20.12.2026 read six times
    "Ancient Rune of…"). So "…Rune of Blades", "…Robust Rune", "…Klingen", and a level at the end stays whole:
    "…Flux (Level 19)". A rest starts with a capital: "of Blades", "der Klingen" lose their small word too. Where
    not even the last word fits, the name is cut at its end: "Thaumaturgi…"."""
    if measure(text) <= width:
        return text
    base, end = text, ""
    if (found := re.search(r"\s+\([^()]*\)$", text)) and found.start() > 0:
        base, end = text[:found.start()], " " + found[0].strip()
    words = base.split()
    for start in range(1, len(words)):
        rest = " ".join(words[start:])
        if rest[:1].isupper() and measure(mark + rest + end) <= width:
            return mark + rest + end
    if end and measure(mark + end) > width:
        base, end = text, ""
    while base and measure(base.rstrip() + mark + end) > width:
        base = base[:-1]
    return base.rstrip() + mark + end


def row_worth(reward, quote, gem_state=None):
    """What a row gives, in Divine Orbs: a stack all its pieces, a gem its Trade price. None for Verisium (a pile of
    unknown size) and rows without a price."""
    if reward.kind == "item" and quote is not None:
        return quote.priced_in("Divine Orb").value * reward.count
    if reward.gem and gem_state and gem_state[0] == "ok":
        return gem_state[2].priced_in("Divine Orb").value
    return None


# The largest count seen in a book ("10x Chaos Orb").
MOST_COUNT = 10


def best_row(rewards, quotes, gem_states):
    """The index of the most valuable row (green in the column), None without a price, or where a row whose count was
    not read could be worth more than it with MOST_COUNT pieces."""
    worth = {index: value for index, reward in enumerate(rewards)
             if (value := row_worth(reward, quotes.get(index), gem_states.get(index))) is not None}
    best = max(worth, key=worth.get, default=None)
    if any(rewards[index].unsure and index != best and value * MOST_COUNT > worth[best]
           for index, value in worth.items()):
        return None
    return best


# The column names every price in one currency (Fabi, 20.12.2026: a row with several pictures of currency confused):
# one picture repeats down the column and the rows compare at a glance. A row that would read PANEL_UNIT_MAX or more
# in it ("300" Exalted Orbs for a gem worth a Divine Orb) reads in its own currency instead.
PANEL_UNIT_MAX = 100


def row_quote(reward, quote, gem_state=None):
    """The price of one piece of a row: its market price, a gem's Trade price; None without one."""
    if reward.gem:
        return gem_state[2] if gem_state and gem_state[0] == "ok" else None
    return quote


def piece_values(reward, quote):
    """{currency: value} of one piece of the row in each currency of QUOTE_UNITS its price has a rate for. The item
    itself is worth one of its own, which the market leaves out (an Exalted Orb, one Exalted Orb)."""
    if quote is None:
        return {}
    values = {unit: value for unit, value in quote.values if unit in QUOTE_UNITS} or {quote.unit: quote.value}
    if reward.kind == "item" and reward.name in QUOTE_UNITS:
        values[reward.name] = 1.0
    return values


def column_unit(rewards, quotes, gem_states):
    """The column's currency: the one most of its rows read best in, a piece each (readable_unit); a tie goes to the
    best row's, else to the more valuable currency. None without a price."""
    units = {}
    for index, reward in enumerate(rewards):
        values = piece_values(reward, row_quote(reward, quotes.get(index), gem_states.get(index)))
        if values:
            units[index] = readable_unit(values)
    if not units:
        return None
    counts = {unit: list(units.values()).count(unit) for unit in set(units.values())}
    most = max(counts.values())
    tied = sorted((unit for unit in counts if counts[unit] == most),
                  key=lambda unit: QUOTE_UNITS.index(unit) if unit in QUOTE_UNITS else len(QUOTE_UNITS))
    best = units.get(best_row(rewards, quotes, gem_states))
    return best if best in tied else tied[0]


def column_price(reward, quote, unit):
    """(value, currency) of one piece of the row in the column's currency `unit`, or in its own where it has no rate
    for it or would read PANEL_UNIT_MAX or more in it; None without a price."""
    values = piece_values(reward, quote)
    if not values:
        return None
    if unit in values and values[unit] < PANEL_UNIT_MAX:
        return values[unit], unit
    own = readable_unit(values)
    return values[own], own


def read_book(lines, snapshots=None):
    """The rows of the book among the lines the OCR read on screen, top to bottom: each reward it recognises, and the
    rows beside them it cannot price (other_rows). A line counts as a row of the book only beside the others: the book
    sets its rows flush right, so a stray match elsewhere on screen stays out. snapshots: {category: snapshot} of the
    BOOK_MARKETS as loaded, whose names join the Lexicon's (item_names; loaded only for a picture with text)."""
    lines = tuple(lines)
    names = item_names(snapshots) if lines else ()
    rewards, rest = [], []
    for line in lines:
        if reward := read_reward(line, names):
            rewards.append(reward)
        else:
            rest.append(line)
    boxed = [reward for reward in rewards if reward.line.box[2] > 0]
    if len(boxed) >= 2:
        right = median(box[0] + box[2] for box in (reward.line.box for reward in boxed))
        height = median(reward.line.box[3] for reward in boxed) or 1
        rewards = [reward for reward in rewards if not reward.line.box[2]
                   or abs(reward.line.box[0] + reward.line.box[2] - right) <= 2 * height]
    return sorted((*rewards, *other_rows(rewards, rest)), key=lambda reward: reward.line.box[1])


# The book writes black on pale paper (143 to 184 of 255), a tooltip and most loot light on black (48 at most). Some item
# filters give valuable loot a bright label too (130 to 248), but that ends right above and below the name, where the
# paper goes on (80 to 152). Measured on two books and 229 pictures of Fabi's maps, 29.12.2026.
PAPER, PAPER_BESIDE = 110, 70
FLUSH_EDGE = .5  # how far a row's right edge may be off the others', in heights: .12 at most in the books read so far


def certain_book(rewards, ground):
    """Whether read_book's rows are the book's for sure, and not the tooltip of the item under the mouse ("Orb of
    Alchemy", a merchant's price "1x Exalted Orb") or stacks on the ground ("3x Regal Orb"): on paper two rows flush
    right of each other, or one with paper above and below it too. ground: how bright it is behind a box (left, top,
    width, height)."""
    rows = [reward for reward in rewards if (reward.counted and not reward.unsure or reward.kind not in ("item", "other"))
            and ground(reward.line.box) >= PAPER]
    edges = sorted(reward.line.box[0] + reward.line.box[2] for reward in rows)
    if len(rows) > 1 and min(right - left for left, right in zip(edges, edges[1:])) <= FLUSH_EDGE * median(
            reward.line.box[3] for reward in rows):
        return True

    def paper_beside(box):
        left, top, width, height = box
        return all(ground((left, round(top + way * height), width, max(1, height // 2))) >= PAPER_BESIDE
                   for way in (-1.4, 1.9))

    return any(paper_beside(reward.line.box) for reward in rows)


# A line the Runbook cannot price is a row of the book where it stands like one (Fabi, 20.12.2026: every row of the
# book gets its row in the column, "Unique Jewellery" a dash): at most OTHER_EDGE of a row's writing off the rows'
# right edge, OTHER_HEIGHT times as high, a row's distance from the rows read (ROW_NEAR), and in an unbroken run of
# rows with the rewards read (ROW_REACH). The rows need not stand on a grid: tall and short rows mix.
OTHER_EDGE = 1.0
OTHER_HEIGHT = (.6, 1.6)


def other_rows(rewards, lines):
    """The rows of the book among `lines` (no reward) beside the rewards read, as rows of kind "other"."""
    boxes = [reward.line.box for reward in rewards if reward.line is not None and min(reward.line.box[2:]) > 0]
    if not boxes:
        return []
    right = median(box[0] + box[2] for box in boxes)
    height = median(box[3] for box in boxes)
    pitch = row_pitch(rewards)
    candidates = sorted(((line.box[1] + line.box[3] / 2, line) for line in lines
                         if line.box[2] > 0 and OTHER_HEIGHT[0] * height <= line.box[3] <= OTHER_HEIGHT[1] * height
                         and abs(line.box[0] + line.box[2] - right) <= OTHER_EDGE * height
                         and len(search_text(line.text).replace(" ", "")) >= 3), key=lambda found: found[0])
    taken = [box[1] + box[3] / 2 for box in boxes]
    first, last = min(taken), max(taken)
    found = []

    def free(centre):
        return all(abs(centre - row) >= ROW_NEAR * pitch for row in taken)

    # Between the rewards each line that stands apart from the rows is one.
    for centre, line in candidates:
        if first < centre < last and free(centre):
            taken.append(centre)
            found.append((centre, line))
    # Above and below only an unbroken run of them, each at most ROW_REACH rows from the one before.
    for edge, step in ((first, -1), (last, 1)):
        for centre, line in sorted((candidate for candidate in candidates if (candidate[0] - edge) * step > 0),
                                   key=lambda candidate: (candidate[0] - edge) * step):
            if not free(centre):
                continue
            if abs(centre - edge) > ROW_REACH * pitch:
                break
            taken.append(centre)
            found.append((centre, line))
            edge = centre
    return [other_reward(line) for _, line in sorted(found, key=lambda row: row[0])]


def other_reward(line):
    """A row of the book the Runbook cannot price, named by its text; a count before it as the book writes it, "?x" one
    the reader was unsure of."""
    count, text, counted = _counted(line.text.strip())
    if text.startswith("?x "):
        count, text, counted = 0, text[3:], True
    return BookReward("other", text, count=count or 1, line=line, counted=counted, unsure=not count)


def gem_item_text(reward):
    """The gem as the game copies it, for the price check: a Trade search by name and gem level."""
    kind = "Support Gems" if reward.kind == "support" else "Skill Gems"
    level = f"\n--------\nLevel: {reward.level}" if reward.level else ""
    return f"Item Class: {kind}\nRarity: Gem\n{reward.name}{level}"


def reward_quote(reward, snapshots):
    """The market price of a reward from {category: snapshot}, None for gems and while the prices are missing.
    A row gives `count` items; the quote is for one."""
    key = reward.market_key()
    return market_quote(snapshots.get(key[0]), *key) if key else None


def book_overview(snapshot):
    """What the book can give, without reading it: every Thaumaturgic Flux the Verisium prices list, most valuable
    first, then Verisium itself, then the Kalguuran gems (skills, then supports)."""
    flux = []
    for row in snapshot.rows if snapshot else ():
        if row.variant or not row.name.startswith(FLUX) or (level := re.search(r"\(Level (\d+)\)$", row.name)) is None:
            continue
        flux.append(BookReward("item", FLUX, int(level[1])))
    snapshots = {"Verisium": snapshot}

    def worth(reward):
        quote = reward_quote(reward, snapshots)
        return -(quote.priced_in("Divine Orb").value if quote else 0), -(reward.level or 0)

    data = catalogue()
    gems = [BookReward("skill", data["skills"][key]["name"], GEM_LEVEL_MAX) for key in KALGUURAN_SKILLS
            if key in data["skills"]]
    gems += [BookReward("support", data["supports"][key]["name"]) for key in KALGUURAN_SUPPORTS
             if key in data["supports"]]
    return (*sorted(flux, key=worth), BookReward("verisium", VERISIUM), *gems)


# A gem's price: the median of the cheapest GEM_LISTINGS instant-buyout listings of one Trade search by its name and
# level (19.12.2026: Scouring Flame from 20 Chaos, about a Divine Orb; most level 20 skills 1 Chaos; Runeforged Blades
# 1 Exalted Orb). A price holds GEM_PRICE_SECONDS; a failed search is asked again after GEM_RETRY_SECONDS.
GEM_LISTINGS = 5
GEM_PRICE_SECONDS = 3600
GEM_RETRY_SECONDS = 120
# The book's searches leave the price check room: they wait while the fullest search window of the Runbook has fewer
# than GEM_SPARE searches left, at most GEM_PATIENCE seconds per gem, then the rest of the book stays without a price.
GEM_SPARE = 2
GEM_PATIENCE = 45
GEM_REASON = "Runenbuch-Gem"


def gem_key(reward):
    """(name, level) of a book gem's price: a support has no level."""
    return reward.name, reward.level if reward.kind == "skill" else None


def gem_payload(reward):
    """The Trade search for a gem of the book: its name, exactly its level, instant buyout only, cheapest first."""
    from poe2_build_interchange import _pob_item
    from poe2_item_actions import market_search_payload, trade_item

    item = trade_item(_pob_item(SimpleNamespace(text=gem_item_text(reward))))
    payload = market_search_payload(item, set(), status="securable")
    if reward.kind == "skill" and reward.level:
        filters = payload["query"].setdefault("filters", {}).setdefault("misc_filters", {}).setdefault("filters", {})
        filters["gem_level"] = {"min": reward.level, "max": reward.level}
    return payload


def gem_value(offers, rates):
    """A gem's price in the rates' unit (Divine Orbs) from its listings: the median of the cheapest GEM_LISTINGS in a
    currency with a rate; None without one."""
    values = sorted(offer.amount * rates[offer.currency] for offer in offers
                    if rates.get(offer.currency) and offer.amount > 0)[:GEM_LISTINGS]
    return median(values) if values else None


def gem_quote(value, rates, timestamp=0):
    """The price `value` (in the rates' unit) as a MarketQuote in the unit it reads best in, as the market's rows."""
    values = {unit: value / rates[unit] for unit in QUOTE_UNITS if rates.get(unit)}
    if not values:
        return None
    unit = readable_unit(values)
    return MarketQuote("Trade", None, values[unit], unit, timestamp, tuple(values.items()))


def _search_gem(league, payload):
    """The first page of listings of one Trade search, through the price check's limits."""
    from poe2_item_actions import fetch_trade_offers

    return fetch_trade_offers(league, payload, reason=GEM_REASON).offers


def _searches_left():
    """Searches the Runbook may still send in its fullest window, None while none counts."""
    from poe2_item_actions import TRADE_SEARCH_LIMIT

    state = TRADE_SEARCH_LIMIT.state("search")
    if state is None:
        return None
    return 0 if state.blocked or state.wait else state.allowed - state.used


class GemPrices:
    """The Trade prices of the book's gems, shared by every press of the hotkey. A thread asks GGG for one gem after
    another, each with one search and one fetch through the price check's limits, and keeps the price an hour.

    price(reward) gives ("ok", value, quote), ("wait",) while asked, ("none",) without listings, ("off",) where the
    Trade could not be asked (limit, no connection), None for a gem not asked yet."""

    def __init__(self, search=_search_gem, left=_searches_left, clock=monotonic, pause=sleep):
        self.search, self.left, self.clock, self.pause = search, left, clock, pause
        self.known = {}
        self.lock = threading.Lock()
        self.jobs = None

    def price(self, reward):
        with self.lock:
            entry = self.known.get(gem_key(reward))
        if entry is None:
            return None
        when, state = entry
        if state[0] == "wait":
            return state
        age = self.clock() - when
        return state if age < (GEM_PRICE_SECONDS if state[0] in ("ok", "none") else GEM_RETRY_SECONDS) else None

    def ask(self, rewards, league, rates):
        """Asks the Trade for the gems among `rewards` without a price that still holds; True while any is asked."""
        if not rates:
            return False
        asked = False
        for reward in rewards:
            if not reward.gem:
                continue
            state = self.price(reward)
            if state is None:
                with self.lock:
                    self.known[gem_key(reward)] = (self.clock(), ("wait",))
                self._queue().put((reward, league, dict(rates)))
                asked = True
            asked |= state is not None and state[0] == "wait"
        return asked

    def waiting(self, rewards):
        return any(reward.gem and (state := self.price(reward)) is not None and state[0] == "wait"
                   for reward in rewards)

    def _queue(self):
        if self.jobs is None:
            self.jobs = SimpleQueue()
            threading.Thread(target=self._work, name="runeshape-gems", daemon=True).start()
        return self.jobs

    def _work(self):
        while True:
            reward, league, rates = self.jobs.get()
            self._settle(reward, self._price(reward, league, rates))

    def _settle(self, reward, state):
        with self.lock:
            self.known[gem_key(reward)] = (self.clock(), state)

    def _price(self, reward, league, rates):
        from poe2_item_actions import TradeOfferError

        waited = 0.0
        while (left := self.left()) is not None and left < GEM_SPARE:
            if waited >= GEM_PATIENCE:
                return ("off",)
            self.pause(1.0)
            waited += 1.0
        try:
            offers = self.search(league, gem_payload(reward))
        except (TradeOfferError, OSError, ValueError, KeyError):
            logging.info("Runenbuch: kein Trade-Preis für %s (Stufe %s).", reward.name, reward.level, exc_info=True)
            return ("off",)
        value = gem_value(offers, rates)
        if value is None:
            return ("none",)
        return ("ok", value, gem_quote(value, rates))
