"""The Well of Souls, read from the screen (prototype, Fabi 18.12.2026).

After "Reveal" the game's Well of Souls window shows three modifiers, each in a box of its own. While the game's log
puts the player in the Well of Souls, the Runeshape book's hotkey (Alt+R) reads the game picture once instead of the
book: the lines of each box (`well_lines`) are one modifier, the three that fit the pool of the item in the Well of
Souls helper become its offers, each with its tier, and the helper names the one worth most.

Alt+R needs no item checked first (Fabi, 18.12.2026: "einfach nur Alt+R drücken"): without a helper on screen the
offers name the item's class (`guess_items`), and the helper opens for a made-up item of that class with the offers,
their tiers and chances. The prices need the item itself: Alt+E over it in the well loads it into the helper, which
reads the same offers into its pool (`app.well_reading`).

The screen is only read; nothing is sent to the game. Where it cannot be read (Linux, the game not in front) or no
item was checked at the well, the HUD says so in its feedback line.
"""

from __future__ import annotations

from functools import lru_cache
from itertools import product
import logging
from math import prod
import queue
import re
from threading import Lock, Thread
from time import monotonic
from types import SimpleNamespace

import poe2_crafting_engine as engine
from poe2_well_of_souls import SHOWN, WellChoices, well_pool, well_uniques


# How often the reader looks for the OCR's result (ms).
READ_POLL = 50
# The game's Well of Souls window is a panel at the left edge of the game about 0.6 of its height wide (the helper's
# GAME_PANEL); lines whose middle stands further right belong to something else (the inventory, a tooltip).
PANEL_SHARE = .75
# A modifier stands on at most this many lines of the well's narrow window: a long wording wraps, a hybrid's two
# lines may each wrap (Fabi, 18.12.2026: of three offers only one was read). Read without the lines' places.
MOST_LINES = 4
# A modifier has at most this many lines of its own: "+# to Evasion Rating", "+# to maximum Energy Shield" and "#%
# increased Evasion and Energy Shield" are one modifier of body armours.
MOST_BREAKS = 2
# The lines of one offer stand closer than this share of a line's height, the offers' boxes much further apart
# (Fabi's body armour, 19.12.2026: about 0.4 within an offer, 2.6 between two).
BOX_GAP = .75
# A box of more lines holds no modifier: a paragraph of another window over the game.
BOX_LINES = 6
# A made-up item of each class reads the offers when no item was checked: at this item level every tier the well
# shows is reachable.
GUESS_LEVEL = 82
GUESS_NAME = "Well of Souls"
# A modifier of unknown weight (the lich-bound rows) counts this much in a guess's likelihood.
UNKNOWN_CHANCE = .01
# How long a reading waits for its item: Alt+E over the item in the well reads the same offers into its helper.
READING_KEEPS = 600


def _text(app, german, english):
    """German, hybrid or English. Hybrid is German with the game's English names: the well's messages name two, the
    well and its button (Fabi, 19.12.2026: the well's words in hybrid too)."""
    language = getattr(app, "language", "de")
    if language == "en":
        return english
    if language == "hybrid":
        return re.sub(r"\bBrunnen\b", "Well of Souls", german).replace("„Enthüllen“", "„Reveal“")
    return german


class WellBoxes(list):
    """The boxes of the game's Well of Souls window as well_lines found them, top to bottom: each box's lines joined
    by line breaks. A box holds one modifier: a wording that wraps, or a hybrid's lines one below the other (Fabi,
    19.12.2026: the second line of "30% increased Evasion and Energy Shield / +28 to maximum Life" was read as an
    offer of its own, and the offers' last one was lost)."""


def well_lines(lines, view=None):
    """The boxes of an OCR reading ((text, x, y, width, height) on screen) inside the game's Well of Souls window when
    the game's place (hwnd, x, y, width, height) is known, top to bottom (WellBoxes). Lines without a value stay: a
    long modifier wraps, and its value may stand on either line.

    Pieces of one row are one line. A line belongs to the box above when it follows that box's last line closer than
    BOX_GAP of their height and the two stand one above the other: the offers' lines are centred, the window's other
    text (title, button, a paragraph of the Runbook's own window over the game) stands apart."""
    found = []
    for text, x, y, width, height in lines:
        text = " ".join(str(text).split())
        if not text:
            continue
        if view is not None and x + width / 2 > view[1] + view[4] * PANEL_SHARE:
            continue
        found.append([text, x, y, width, max(height, 1)])
    rows = []
    for line in sorted(found, key=lambda line: (line[2], line[1])):
        row = next((row for row in reversed(rows[-4:]) if _same_row(row, line)), None)
        if row is None:
            rows.append(line)
            continue
        left, right = min(row[1], line[1]), max(row[1] + row[3], line[1] + line[3])
        top, bottom = min(row[2], line[2]), max(row[2] + row[4], line[2] + line[4])
        row[0] = f"{row[0]} {line[0]}" if row[1] <= line[1] else f"{line[0]} {row[0]}"
        row[1:] = [left, top, right - left, bottom - top]
    boxes = []
    for row in sorted(rows, key=lambda row: (row[2], row[1])):
        box = next((box for box in reversed(boxes) if _below(box[-1], row)), None)
        if box is None:
            boxes.append([row])
        else:
            box.append(row)
    return WellBoxes("\n".join(row[0] for row in box) for box in boxes)


def _same_row(row, line):
    """Whether two pieces stand side by side on one row of text."""
    _, x, y, width, height = row
    _, other_x, other_y, other_width, other_height = line
    overlap = min(y + height, other_y + other_height) - max(y, other_y)
    gap = max(other_x - (x + width), x - (other_x + other_width))
    return overlap >= min(height, other_height) / 2 and gap < 2 * max(height, other_height)


def _below(upper, lower):
    """Whether `lower` is the next line of `upper`'s box: close below it, the middle of one within the other."""
    _, x, y, width, height = upper
    _, other_x, other_y, other_width, other_height = lower
    gap = other_y - (y + height)
    if not -min(height, other_height) / 2 < gap < BOX_GAP * (height + other_height) / 2:
        return False
    return x <= other_x + other_width / 2 <= x + width or other_x <= x + width / 2 <= other_x + other_width


def read_well(well, lines):
    """(modifier id, tier, numbers) of up to three offers among `lines` for the pool of `well` (WellChoices). The exact
    wording first; else the closest one when the OCR misread a letter or two. Each modifier once, in the order the
    window shows them.

    The boxes of well_lines are one modifier each, read with all their lines: a wrapped wording joined by a space, a
    hybrid's lines by line breaks. Plain lines without their places: from each line on the wording that uses most
    lines."""
    return [reading for reading, _ in _readings(well, lines)]


def _readings(well, lines):
    """[(reading, exact)] of read_well: `exact` where the pool holds the wording as read."""
    readings = []
    if isinstance(lines, WellBoxes):
        for box in lines:
            if len(readings) >= SHOWN:
                break
            found, exact = _read_box(well, box)
            if found and all(found[0] != known[0] for known, _ in readings):
                readings.append((found, exact))
        return readings
    index = 0
    while index < len(lines) and len(readings) < SHOWN:
        found, used, exact = _read_at(well, lines, index)
        if found and all(found[0] != known[0] for known, _ in readings):
            readings.append((found, exact))
        index += used if found else 1
    return readings


def _joined(parts):
    """The wordings of lines that hold one modifier: the lines joined by spaces (a wording that wraps) or line breaks
    (a hybrid's lines), at most MOST_BREAKS of them. A wording may have no value at all ("Grenade Skills Fire an
    additional Projectile", Fabi's well 18.12.2026)."""
    for joins in product((" ", "\n"), repeat=len(parts) - 1):
        if joins.count("\n") <= MOST_BREAKS:
            yield parts[0] + "".join(join + line for join, line in zip(joins, parts[1:]))


def _wordings(lines, index):
    """(text, lines used) of the wordings starting at `index`, those of most lines first. The pool's exact wording
    keeps the window's other lines out."""
    for count in range(min(MOST_LINES, len(lines) - index), 0, -1):
        for text in _joined(lines[index:index + count]):
            yield text, count


def _read_at(well, lines, index):
    """(reading, lines used, exact) of the offer starting at `index`, or (None, 1, False)."""
    for text, count in _wordings(lines, index):
        if found := well.read_line(text):
            return found, count, True
    likeness, found, used = 0, None, 1
    for text, count in _wordings(lines, index):
        close, reading = well.read_loosely(text)
        if close > likeness:
            likeness, found, used = close, reading, count
    return found, used, False


def _read_box(well, box):
    """(reading, exact) of a box's modifier with all the box's lines, or (None, False)."""
    parts = box.split("\n")
    if len(parts) > BOX_LINES:
        return None, False
    for text in _joined(parts):
        if found := well.read_line(text):
            return found, True
    likeness, found = 0, None
    for text in _joined(parts):
        close, reading = well.read_loosely(text)
        if close > likeness:
            likeness, found = close, reading
    return found, False


def guess_raw(kind, base, side):
    """The text of a made-up rare `base` (its class `kind`, a base's "type") that hides a desecrated modifier on
    `side`: what the helper opens for until the item itself is checked."""
    word = "Prefix" if side == "prefix" else "Suffix"
    return (f"Item Class: {engine.TYPE_LABELS.get(kind, (kind, kind))[1]}\nRarity: Rare\n{GUESS_NAME}\n{base}\n"
            f"--------\nItem Level: {GUESS_LEVEL}\n--------\n{{ {word} Modifier \"of the Veil\" }}\nDesecrated {word}")


def guessed_item(raw):
    """The parsed item of a text: (gear, listing), or (None, None)."""
    from poe2_build_interchange import _pob_item
    from poe2_item_actions import trade_item

    gear = _pob_item(SimpleNamespace(text=raw))
    return (gear, trade_item(gear)) if gear else (None, None)


@lru_cache(maxsize=1)
def _class_bases():
    """{profile: (type, base)}: for each modifier profile one released base, the latest to drop."""
    db = engine.bench()
    found = {}
    for name, base in sorted(db.bases.items(), key=lambda item: (bool(item[1].get("hidden")),
                                                                  item[1].get("release") != "released",
                                                                  -(item[1].get("dropLevel") or 0), item[0])):
        profile = base.get("profile")
        if profile and profile not in found and base.get("type") in engine.TYPE_LABELS:
            found[profile] = (base["type"], name)
    return found


def guess_unique_raw(name, record, side):
    """The text of a made-up unique `name` (Heart of the Well) with all its hidden modifiers, those of `side` first:
    the well reveals the first."""
    sides = sorted(("prefix",) * record["hidden"].get("prefix", 0) + ("suffix",) * record["hidden"].get("suffix", 0),
                   key=lambda hidden: hidden != side)
    hidden = "\n".join("Desecrated Prefix" if hidden == "prefix" else "Desecrated Suffix" for hidden in sides)
    return (f"Item Class: Jewels\nRarity: Unique\n{name}\n{record['base']}\n--------\nItem Level: {GUESS_LEVEL}\n"
            f"--------\n{hidden}")


@lru_cache(maxsize=512)
def _guess_choices(profile, side):
    kind, base = _class_bases()[profile]
    _, listing = guessed_item(guess_raw(kind, base, side))
    pool = well_pool(listing, side) if listing is not None else ()
    return WellChoices(side, pool) if pool else None


@lru_cache(maxsize=16)
def _guess_unique_choices(name, side):
    record = well_uniques().get(name)
    if record is None or not record["hidden"].get(side):
        return None, ""
    raw = guess_unique_raw(name, record, side)
    _, listing = guessed_item(raw)
    pool = well_pool(listing, side) if listing is not None else ()
    return (WellChoices(side, pool) if pool else None), raw


def _guesses():
    """(kind, side, choices, raw) of every made-up item the offers may fit: a base of each class and each unique
    with a pool of its own (Heart of the Well, Fabi 19.12.2026)."""
    bases = _class_bases()
    for profile in bases:
        for side in engine.SIDES:
            choices = _guess_choices(profile, side)
            if choices is not None:
                kind, base = bases[profile]
                yield kind, choices, guess_raw(kind, base, side)
    for name in well_uniques():
        for side in engine.SIDES:
            choices, raw = _guess_unique_choices(name, side)
            if choices is not None:
                yield name, choices, raw


# The made-up items are built once, by whoever asks first; the others wait for them.
_GUESS_LOCK = Lock()


@lru_cache(maxsize=1)
def _built_guesses():
    return tuple(_guesses())


def _all_guesses():
    with _GUESS_LOCK:
        return _built_guesses()


def warm_guesses():
    """Builds the made-up items of every class in the background: the first Alt+R without an item check waited for
    them after the text recognition, about 1.5 s (night run 19.12.2026). Started beside the recognition, which waits
    for its own process, they are mostly ready when its lines come. The thread, or None when they stand."""
    if _built_guesses.cache_info().currsize:
        return None
    thread = Thread(target=_all_guesses, name="well-guesses", daemon=True)
    thread.start()
    return thread


def guess_items(lines):
    """The item classes whose pool reads most of the offers in `lines` (well_lines), the likeliest first by the
    chance of the offers read: [(kind, raw of a made-up item, readings)]. Fabi's Trarthan Cannon (18.12.2026) is a
    crossbow by its offers alone; three resistances fit many classes.

    Of the bases of one class the one whose pool holds most offers as read wins: "30% increased Evasion and Energy
    Shield" makes an evasion and energy shield body armour, not one of energy shield whose pool holds a wording a
    little like it (Fabi, 19.12.2026)."""
    found, most = {}, 1
    for kind, choices, raw in _all_guesses():
        read = _readings(choices, lines)
        if len(read) < most:
            continue
        if len(read) > most:
            found, most = {}, len(read)
        readings = [reading for reading, _ in read]
        chances = {entry["group"]: entry["chance"] for entry in choices.outlook}
        rank = (sum(exact for _, exact in read),
                prod(chances.get(reading[0]) or UNKNOWN_CHANCE for reading in readings))
        if kind not in found or rank > found[kind][0]:
            found[kind] = (rank, raw, readings)
    return [(kind, raw, readings) for kind, (_, raw, readings) in sorted(found.items(), key=lambda item: (
        -item[1][0][0], -item[1][0][1]))]


def item_choices(raw):
    """The offers model (WellChoices) of an item text that hides a desecrated modifier, else None."""
    from poe2_well_of_souls import veiled_sides

    _, listing = guessed_item(raw) if raw else (None, None)
    sides = veiled_sides(listing) if listing is not None else ()
    pool = well_pool(listing, sides[0]) if sides else ()
    return WellChoices(sides[0], pool) if pool else None


def check_key(app):
    """The key that checks the item under the mouse as the HUD shows it ("Alt+R"), or ""."""
    from poe2_hotkeys import display_hotkey, price_key

    return display_hotkey(price_key(app), getattr(app, "language", "de") == "en")


def read_key(app):
    """The key that reads the well's offers as the HUD shows it."""
    from poe2_hotkeys import display_hotkey, reading_key

    return display_hotkey(reading_key(app, True), getattr(app, "language", "de") == "en")


def fresh_reading(app):
    """The last reading of the well while it waits for its item, else None."""
    reading = getattr(app, "well_reading", None)
    if reading is None or monotonic() - reading.time > READING_KEEPS:
        return None
    return reading


def remember_well_item(app, raw):
    """The item last checked at the well: the reader opens its helper again if it was closed since."""
    if raw:
        try:
            app.last_well_raw = raw
        except AttributeError:
            pass


class WellReader:
    """What the hotkey does in the Well of Souls: one reading of the game's window per press."""

    def __init__(self, app):
        self.app = app
        self.reading = False
        self.poll_job = None
        # The Runbook key's press this reading belongs to (RuneshapeReader.shared), None after the book's own key;
        # whether "nothing found" waits for its item copy.
        self.shared = None
        self.nothing_held = False

    def _flash(self, german, english):
        guide = getattr(self.app, "current", None)
        if guide is not None and hasattr(guide, "flash"):
            guide.flash(_text(self.app, german, english))

    def helper(self, reopen=True):
        """The Well of Souls helper on screen, or one opened again for the item last checked at the well."""
        from poe2_well_view import WellView

        def shown():
            for window in reversed(getattr(self.app, "price_windows", ())):
                try:
                    dialog = getattr(window, "trade_dialog", None) if window.winfo_exists() else None
                except Exception:
                    dialog = None
                if isinstance(dialog, WellView) and dialog.well is not None:
                    return dialog
            return None

        if (dialog := shown()) is not None or not reopen:
            return dialog
        raw, guide = getattr(self.app, "last_well_raw", None), getattr(self.app, "current", None)
        if raw and guide is not None and hasattr(guide, "_open_market_item_check"):
            guide._open_market_item_check(raw)
            return shown()
        return None

    def _nothing_read(self):
        """Says that the window shows no offers. Where the Runbook key copied no item either, it was as likely as not
        meant for one: the line asks for another press first, and waits while the item may still arrive (answered)."""
        shared = self.shared
        self.nothing_held = shared is not None and shared.item is None
        if self.nothing_held:
            return
        if shared is not None and shared.copies and not shared.item:
            key = read_key(self.app)
            self._flash(f"Brunnen: nichts erkannt. Maus aufs Item und {key} nochmal drücken, oder erst „Enthüllen“ "
                        "drücken.",
                        f"Well of Souls: nothing found. Point at the item and press {key} again, or press \"Reveal\" "
                        "first.")
            return
        self._flash("Brunnen: keine der möglichen Mods auf dem Bild erkannt – erst „Enthüllen“ drücken.",
                    "Well of Souls: none of the possible modifiers found on screen – press \"Reveal\" first.")

    def answered(self):
        """The Runbook key's item copy has its answer: what waited for it is said."""
        if self.nothing_held and not getattr(self.app, "closed", False):
            self._nothing_read()

    def press(self, shared=None):
        """shared: the Runbook key's press, whose item copy runs beside this reading."""
        self.shared, self.nothing_held = shared, False
        app = self.app
        if getattr(app, "current", None) is None or self.reading:
            return
        native = getattr(app, "native", None)
        if not (native and getattr(native, "well_reading", getattr(native, "runeshape_reading", False))):
            if self.helper() is None:
                key = check_key(app)
                self._flash(f"Brunnen lesen gibt es bisher nur unter Windows: das Item mit dem Preis-Check"
                            f"{f' ({key})' if key else ''} ansehen und die drei Mods im Helfer anklicken.",
                            f"Reading the well works on Windows only so far: check the item"
                            f"{f' ({key})' if key else ''} and pick the three modifiers in the helper.")
            else:
                self._flash("Brunnen lesen gibt es bisher nur unter Windows: die drei Mods bitte im Helfer anklicken.",
                            "Reading the well works on Windows only so far: pick the three modifiers in the helper.")
            return
        try:
            view = native.game_panel_view()
            capture = native.capture_game_book(view) if view else None
        except OSError:
            logging.exception("Brunnen: Spielbild nicht aufgenommen.")
            view = capture = None
        if capture is None:
            self._flash("Brunnen: kein Spielbild – ist das Spiel vorne?", "Well of Souls: no game picture – is the game "
                                                                         "in front?")
            return
        self.reading = True
        result = queue.Queue(maxsize=1)
        helper = self.helper(reopen=False)
        # Without a helper for the item itself the offers name its class (guess_items); the item last checked at the
        # well is taken when the offers fit it as well as any class.
        last = None if helper is not None and not helper.guessed else getattr(app, "last_well_raw", None)
        guess = helper is None or helper.guessed
        if guess:
            # The first guess builds every class's pool: a moment, the HUD says it is on its way, and the pools are
            # built while the text recognition runs.
            warm_guesses()
            self._flash("Brunnen wird gelesen …", "Reading the well …")

        def work():
            try:
                lines = native.read_game_lines(capture)
            except Exception:
                logging.exception("Brunnen: Texterkennung fehlgeschlagen.")
                result.put((None, None))
                return
            found = None
            if guess and lines:
                try:
                    shown = well_lines(lines, view)
                    choices = item_choices(last) if last else None
                    found = SimpleNamespace(guesses=guess_items(shown), last=last,
                                            fits=len(read_well(choices, shown)) if choices else 0)
                except Exception:
                    logging.exception("Brunnen: Item-Art nicht erkannt.")
            result.put((lines, found))

        Thread(target=work, name="well-ocr", daemon=True).start()
        self.poll_job = app.root.after(READ_POLL, lambda: self._poll(result, view))

    def _poll(self, result, view):
        self.poll_job = None
        try:
            lines, found = result.get_nowait()
        except queue.Empty:
            self.poll_job = self.app.root.after(READ_POLL, lambda: self._poll(result, view))
            return
        self.reading = False
        if getattr(self.app, "closed", False):
            return
        self.show(lines, view, found)

    def show(self, lines, view=None, found=None):
        """Puts what the reading found into the helper; the picks made by hand stay if it found nothing. Without a
        helper for the item the helper opens for the item the offers fit (`found`, from press)."""
        app = self.app
        shown = well_lines(lines or (), view)
        helper = self.helper(reopen=False)
        if helper is None or helper.guessed:
            helper = self._open_for(shown, found, helper)
            if helper is None:
                return ()
        else:
            app.well_reading = SimpleNamespace(lines=shown, time=monotonic(), guesses=(), guess=None, item=helper.raw)
        # The offers before this reading, before a reading of the other side replaces them.
        known, side = {offer.group for offer in helper.well.offers}, helper.well.side
        readings = self._step_readings(helper, shown)
        # What the OCR saw and what it became, for the next look at a line that was not read (prototype).
        boxes = " | ".join(box.replace("\n", " / ") for box in shown)
        logging.info("Brunnen gelesen: %d von %d Mods %s; Kästen im Brunnen-Fenster: %s", len(readings), SHOWN,
                     [reading[:2] for reading in readings], boxes[:2000])
        if not readings:
            self._nothing_read()
            return ()
        # Offers the helper did not have. Where they fit beside the known ones (one or two read or picked before), the
        # reading completes them in the screen's order and keeps a known one the OCR missed this time; else the
        # reading replaces them. The next hidden modifier's three can repeat one the player did not take: with all
        # three known, one new offer is a corrected reading, two or another side the next step (review, 19.12.2026:
        # one offer read, then all three, was taken for the next step).
        read = [reading[0] for reading in readings]
        fresh = set(read) - known
        turned = bool(known) and helper.well.side != side
        if not known or turned or fresh and len(known | set(read)) > SHOWN:
            taken = helper.fill_offers(readings)
        elif fresh:
            missed = [(offer.group, offer.tier, offer.rolled or None, offer.tier_id or None)
                      for offer in helper.well.offers if offer.group not in read]
            taken = helper.fill_offers(list(readings) + missed)
        else:
            taken = tuple(helper.well.offers)
        new_step = turned or len(known) >= SHOWN and len(fresh) >= 2
        if new_step and helper.steps is not None and helper.steps.several and not helper.guessed:
            # Other offers than before: the well revealed the next hidden modifier. Which one was taken the item text
            # tells (Alt+E over the item), or "Genommen" (Fabi, 19.12.2026: four modifiers, one after the other).
            key = check_key(app)
            self._flash(f"Brunnen: neue Angebote gelesen. Damit der Tipp auf dem eben gewählten Mod aufbaut: Maus "
                        f"über das Item, {key or 'Runbook-Taste'} – oder vor „Enthüllen“ „Genommen“ klicken.",
                        f"Well of Souls: new offers read. For the tip to build on the modifier you just took: mouse "
                        f"over the item, {key or 'Runbook key'} – or click \"Taken\" before \"Reveal\".")
        elif len(taken) < SHOWN:
            self._flash(f"Brunnen: {len(taken)} von {SHOWN} Mods gelesen – die übrigen bitte in den Gruppen anklicken.",
                        f"Well of Souls: read {len(taken)} of {SHOWN} modifiers – pick the others in the groups.")
        elif helper.guessed:
            key = check_key(app)
            self._flash(f"Brunnen: {len(taken)} von {SHOWN} Mods gelesen. Für Preise: Maus über das Item, "
                        f"{key or 'Runbook-Taste'}.",
                        f"Well of Souls: read {len(taken)} of {SHOWN} modifiers. For prices: mouse over the item, "
                        f"{key or 'Runbook key'}.")
        else:
            self._flash(f"Brunnen: {len(taken)} von {SHOWN} Mods gelesen.",
                        f"Well of Souls: read {len(taken)} of {SHOWN} modifiers.")
        try:
            helper.window.deiconify()
            helper.window.lift()
        except Exception:
            pass
        return taken

    @staticmethod
    def _step_readings(helper, shown):
        """The readings for the helper's side, or for another side the item still hides when that one reads more:
        the helper then shows that side (Heart of the Well hides prefixes and suffixes)."""
        readings = read_well(helper.well, shown)
        if len(readings) >= SHOWN or helper.guessed:
            return readings
        for side in helper.other_sides():
            other = WellChoices(side, well_pool(helper.well_listing, side, helper.language, breach=helper.breach))
            found = read_well(other, shown)
            if len(found) > len(readings):
                helper.choose_side(side)
                return read_well(helper.well, shown)
        return readings

    def _open_for(self, shown, found, helper):
        """The helper for the offers on screen: the item last checked at the well if they fit it as well as any
        class, else a made-up item of the likeliest class. The helper reads the offers itself (`app.well_reading`)."""
        app = self.app
        if found is None:
            choices = None if helper is not None else item_choices(getattr(app, "last_well_raw", None))
            found = SimpleNamespace(guesses=guess_items(shown), last=getattr(app, "last_well_raw", None),
                                    fits=len(read_well(choices, shown)) if choices else 0)
        best = len(found.guesses[0][2]) if found.guesses else 0
        if not best and not found.fits:
            self._nothing_read()
            return None
        reading = app.well_reading = SimpleNamespace(lines=shown, time=monotonic(), guesses=tuple(found.guesses),
                                                     guess=None, item=None)
        guide = getattr(app, "current", None)
        if found.last and found.fits >= best:
            raw = found.last
        else:
            raw = reading.guess = found.guesses[0][1]
        if helper is not None:
            helper.load_item_text(raw)
        elif guide is not None and hasattr(guide, "_open_market_item_check"):
            guide._open_market_item_check(raw)
        opened = self.helper(reopen=False)
        if opened is None:
            key = check_key(app)
            self._flash(f"Brunnen: Helfer nicht geöffnet – das Item mit dem Preis-Check{f' ({key})' if key else ''} "
                        f"ansehen, dann liest {read_key(app)} die drei Mods.",
                        f"Well of Souls: helper not opened – check the item{f' ({key})' if key else ''}, then "
                        f"{read_key(app)} reads the three modifiers.")
        return opened

    def stop(self):
        if self.poll_job is not None:
            self.app.root.after_cancel(self.poll_job)
            self.poll_job = None
        self.reading = self.nothing_held = False  # else the next press would wait for a reading nobody looks at
