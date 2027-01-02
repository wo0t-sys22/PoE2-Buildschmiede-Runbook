"""The Runeshape book's hotkey: prices beside the open book.

With the book open, the hotkey reads the game picture (poe2_runeshape). Beside the book stands one column of prices
(variant C of the draft, Fabi 20.12.2026): from the book's first row on, each of its rows gets a row of the column at
the height the row was read at, tall rows (the combination's pictures above them) and short ones alike. The count as
the book writes it stands before the price of one piece ("3× 1,2"), with the option NAMES_PREF the name too ("3× Orb
of Alchemy 1,2", a wider column), all prices in one currency:
currency its market price, a Kalguuran gem its price from GGG's Trade (poe2_runeshape.GemPrices, one search per gem
and level, kept an hour; a click on a gem opens the price check with its listings), a row the Runbook cannot price a
dash. Writing and pictures keep the size of a full book's column, only the rows follow the book's. A press shows the
column once (Fabi, 20.12.2026, 15:46: it jumped from one picture's place to the next): it reads the game's picture until
two in a row put the rows at the same place, or one puts them where they last stood at this game window; until then only
the note that the book is read shows. Where no two agree, the likeliest reading shows after the last picture. After the
column shows, each of its rows is measured on screen against its row of the book; one off by more than a few pixels is
placed again or named in the log. The column moves sideways by its title, never up or down (Fabi, 20.12.2026: a shift
kept from a drag put every row a row above its row of the book); where the player put it is kept as a shift from its
place at the book's edge, a double click on the title takes it back. Its title is the Buildschmiede mark alone.

A picture without the book is followed by a few more for about a second (the book still opening, an older picture of
the game); a reading that takes longer shows a note that it runs. Where no book is read (the game not in front, its
picture empty, no book on screen) a short note at the mouse says why and goes by itself, and overlay_fehler.txt gets
one line with what the Runbook saw. Where the system hands out no picture of the game or has no text recognition
(Linux) the overview opens with the reason instead: the book's currency by value and its gems, each a Trade search away.

The Ritual, the stash and the book read the same picture of a press. Over the Ritual window and the stash it stays the
only one: the book takes another only once the stash scan has found none (_after_scan). On Linux a press never takes more
than that one (one_picture_per_press): what it shows counts, no second one confirms it, and a book that was still opening
needs the key again.

The key is the Runbook key (runbook_key): in game the item under the mouse is copied first, the reading starts a moment
later. A copied item wins and this press's reading stops; without one the reading goes on, and its notes wait for that
answer. Only a key of its own for the book (poe2_hotkeys.OWN_BOOK_KEY) reads without a copy.

After the controller (native.controller_last, Windows) the key looks for the book before anything goes to the game
(_look_first): PoE2 1.0 seems to turn to its keyboard interface with the Ctrl+C and to lay its windows anew, the open
book among them. A book there shows its prices and the game gets no Ctrl+C; without one the press goes on as above.
"""

from __future__ import annotations

from contextlib import nullcontext
import logging
import queue
import re
from threading import Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from plattform import NoTextRecognition
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import PlanLooks, Pill, RoundCard
from poe2_build_import_interface_workspace import plan_palette
from poe2_click_beside import ClickBeside
from poe2_hotkeys import (ITEM_CHECK_ACTION, ITEM_COPY_ANSWER_WAIT, ITEM_COPY_WAIT,
                          RUNESHAPE_ACTION, SECOND_RUNBOOK_ACTION, display_hotkey, price_key,
                          reading_key, runbook_key_does_all)
from poe2_language import pair_text, without_well
from poe2_market import market_exchange_rates, market_unit_art, own_market_league, own_market_state
from poe2_money import show_money
from poe2_overlay_base import SUCCESS, TRANSPARENT
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text, shown_quote
from poe2_round_art import disc_icon
from poe2_runeshape import (BOOK_MARKETS, ROW_DRIFT, BookLine, GemPrices, best_row, book_area,
                            book_grid, book_overview, certain_book, column_layout, column_lines, column_place,
                            column_price, column_unit, gem_item_text, plausible_reading, read_book, reading_offset,
                            reward_quote, row_drift, settled_reading, shorten)


# How often the window looks for the OCR's result, and for prices that still load (ms, times). The reading takes a few
# hundred milliseconds; a look every 15 ms shows the window at most that much after it.
READ_POLL = 15
PRICE_POLL = 300
PRICE_TRIES = 20
# The gems' Trade prices come one after another and wait for room in the Trade's limits: the chips look for them up
# to two minutes (times PRICE_POLL).
GEM_TRIES = 400
# How long the note "Runenbuch nicht erkannt" stays (ms).
HINT_MS = 6000
# A press that finds no book reads new pictures of the game before it says so, RETRY_MS apart, at most RETRY_PICTURES
# in all and none started later than RETRY_SECONDS after the press: right after the book opens its rows are not on
# the picture yet, and Windows may hand an older one (users in the chat, 19.12.2026: Alt+R did nothing, or only at the
# second or third try). A reading that has no answer after PROGRESS_MS shows a note that it runs.
RETRY_MS = 120
RETRY_PICTURES = 4
RETRY_SECONDS = .8
PROGRESS_MS = 600
# The note stays at most this long (ms): the first reading after the start may take several seconds.
PROGRESS_LASTS = 25000
# The Runbook key's copy answers within a second, or ITEM_COPY_WAIT + ITEM_COPY_ANSWER_WAIT longer while the keys are
# held. A copy that never answers (another key's copy took its place) counts as nothing copied after this long (ms).
COPY_ANSWER_MS = round((1 + ITEM_COPY_WAIT + ITEM_COPY_ANSWER_WAIT) * 1000) + 500
# The Runbook key copies first: the game's picture is taken this long after its Ctrl+C was sent (ms), and not at all
# where the item came by then. Pictures and text recognition at the same moment as the copy cost the game the frame in
# which it reads the keys (up to 2.2.1 both started together, and the item was missed now and then).
COPY_LEAD_MS = 150
# While the player still holds the keys no copy is sent yet: then the reading starts this long after the press (ms).
HELD_READ_MS = 300
# A note that nothing was found waits this long while the keys are held (ms); an item that comes later still wins. Once
# the Ctrl+C is out it waits for the item (ITEM_COPY_ANSWER_WAIT).
NOTES_WAIT_MS = 2500
# Why a press showed no prices, in the log (overlay_fehler.txt), so users can send it.
MISSED = {"no_game": "Spiel nicht im Vordergrund", "blank": "Spielbild leer", "not_found": "kein Buch im Bild",
          "error": "Texterkennung fehlgeschlagen", "no_ocr": "Texterkennung fehlt"}
# A press reads at most SETTLE_PICTURES pictures from the first with the book on, for two in a row that agree
# (poe2_runeshape.settled_reading); then the likeliest reading shows (plausible_reading).
SETTLE_PICTURES = 4
# How long after the column shows its rows are measured against the book's (ms): Tk has placed the window by then.
CHECK_MS = 60
# The most valuable row reads green, as on the draft page.
BEST = SUCCESS
# Colour direction B (Fabi, 18.12.2026): grey ground, round cards without a frame, buttons in the theme's blue,
# white headings, larger pictures and writing. The book's column takes its sizes from the book (column_sizes).
# Wide enough for the longest gem name at 11 pt in each of the two columns.
OVERVIEW_WIDTH = 640
PRICE_ICON = 26
ITEM_ICON = 30
# Where the player moved the book's column (Fabi, 20.12.2026): [right, 0] in pixels from its place at the book's edge,
# so it stands right again at the next book wherever that is. The second number stays 0: the column moves sideways
# only. Kept before as [right, down], the down of an older profile is dropped once (RuneshapeReader.column_shift).
SHIFT_PREF = "runeshape_column_shift"
# Whether the column names each row as the book writes it (Fabi, 20.12.2026: an option for players whose rows slip,
# "standardmäßig die alte Ansicht"): off, the narrow column of count and price; on, the wider one with the names.
NAMES_PREF = "runeshape_names"
# The column's title: the Runbook's mark as on the HUD and the other pop-ups, BRAND_LARGEST px (as theirs) or this
# share of the title's line, whichever is smaller: the narrow column's head keeps its height.
BRAND_ART = "topics/runbook-brand.png"
BRAND_LARGEST = 30
BRAND_SHARE = .75


def _text(app, german, english):
    return english if app.language == "en" else german


def _pictures(reasons):
    """'3× kein Buch im Bild, 1× Spielbild leer': what the pictures of a press showed, for the log."""
    counts = {}
    for reason in reasons:
        counts[reason] = counts.get(reason, 0) + 1
    return ", ".join(f"{count}× {MISSED[reason]}" for reason, count in counts.items())


def _key_press(item=None, copies=True, looked=""):
    """A press of the Runbook key (RuneshapeReader.shared). item: its copy's answer, None while there is none. late:
    the notes no longer wait for the copy. held: the keys were held for too long, or still are. before: the item text of
    before, where the same item copied again cannot be told from none (_item_before). copies: the game was asked for an
    item. went_on: the player did something else since. looked: what the look before the copy saw, for the log. pad: the
    controller was used last (after_controller)."""
    return SimpleNamespace(item=item, late=False, held=False, before="", copies=copies, went_on=False, looked=looked,
                           pad=False)


def after_controller(app):
    """The key that copies an item was pressed after the controller, the mouse not moved since (Windows). The game
    then seems to turn to its mouse interface with the Ctrl+C, and its stash looks different with the controller
    (Fabi, 30.12.2026), so the stash value finds no tab (a player that day: not at the stash with the controller, with
    the mouse it works). The notes say to move the mouse first. False where the key itself is a button of the
    controller: pressing it again would be one more use of the controller."""
    native = getattr(app, "native", None)
    return getattr(native, "controller_last", None) is True and getattr(native, "controller_key", False) is not True


class RuneshapeReader:
    """What the hotkey does: the book's prices beside it, or a note why not."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.reading = False
        self.poll_job = None
        # The press being answered: its pictures so far and what they showed; the next picture's job; the note that
        # the reading runs, and its job; a press while the book is read; whether a reading ever answered.
        self.attempt = None
        self.retry_job = None
        self.progress = None
        self.progress_job = None
        self.again = False
        self.answered = False
        # The book's rows per game window as last settled (two pictures agreed on them), so a press that finds them
        # there again shows at once; the press a picture belongs to.
        self.places = {}
        self.generation = 0
        # The gems' Trade prices, shared by every press (made at the first book with gems).
        self.gems = None
        # The game window the book was read from, and the look at its picture while the prices show.
        self.view = None
        # In the Well of Souls the same key reads its three offers (poe2_well_reader, a prototype).
        self.well = None
        # Over a special stash tab it sums up what the tab is worth (poe2_stash_value_ui, a prototype).
        self.stash = None
        # While that scan runs the book is read too; what it found shows once the scan found no tab.
        self.book_held = False
        self.book_pending = None
        # The Runbook key's press (runbook_key) while it is this reading's: its item copy's answer (item None while
        # there is none yet). Until then a note waits (held_note, progress_held): over an item none shows.
        self.shared = None
        self.held_note = None
        self.progress_held = False
        # The Runbook key's press whose reading waits for the copy (shared), and its job.
        self.waiting = None
        self.start_job = None
        # The look for the book before the copy (_look_first): how the press goes on without one, and whether it is there.
        self.first = None

    def runbook_key(self, check, looked=""):
        """The Runbook key, pressed in game: one key for everything (Fabi, 26.12.2026). The item under the mouse is
        copied first: check(on_item) (the overlay's check_hovered_item) hands on_item the copied text, or nothing. The
        book, the Well of Souls, the Ritual window or the stash tab is read a moment after the copy was sent
        (_start_reading), so neither its pictures nor its windows are in the way of the item, and not a second later
        either (Fabi, 20.12.2026).

        A copied item wins: this press's reading does not start or stops (cancel) and the price check opens with the
        item. At the Well of Souls nothing stops: the item opens the well's helper, the reading fills its offers.
        Without an item (or with a copied text that is none, no "Rarity:" in it) no empty price check opens; the
        reading goes on and its notes, held until then, show. One press sends one Ctrl+C: where the game missed it, the
        note asks for another press.

        After the controller the book comes before all of this (_look_first); looked: what that look saw without one."""
        from poe2_build_items import RARITY_HEADER
        from poe2_item_actions_ui import at_the_well

        self._drop_start()
        if not looked and self._look_first(check):
            return
        shared = _key_press(looked=looked)
        shared.pad = after_controller(self.app)

        def on_item(item_text=None):
            if shared.item is not None:
                return
            if not item_text or not RARITY_HEADER.search(item_text):
                shared.pad = shared.pad and not item_text  # a text that is no item was copied all the same
                self._nothing_copied(shared)
                if self.well is not None:
                    self.well.answered()
                return
            shared.item = True
            # At the Well of Souls the press does not take `shared` (press): nothing stops there.
            if shared is self.shared or shared is self.waiting:
                self.cancel()
            guide = getattr(self.app, "current", None)
            if guide is not None and not getattr(self.app, "closed", False):
                guide._open_market_item_check(item_text)
            if self.well is not None:
                self.well.answered()

        check(on_item)
        if shared.item is True:
            return
        unsent = getattr(getattr(self.app, "native", None), "item_copy_unsent", None)
        if shared.item is None and callable(unsent) and not at_the_well():
            self.waiting = shared
            self._start_reading(shared, unsent, time.monotonic())
        else:
            self.press(shared=shared)
        if shared.item is None:
            self.app.root.after(NOTES_WAIT_MS, lambda: self._notes_due(shared))
            self.app.root.after(COPY_ANSWER_MS, on_item)

    def runbook_key_elsewhere(self):
        """The Runbook key without a game that could copy an item: another program or the Runbook itself is in front.
        What is open in the game behind it is read; without a game the note says what the key does there."""
        self._drop_start()
        shared = _key_press(item=False, copies=False)
        native = self.app.native
        try:
            view = getattr(native, "game_book_view", native.game_panel_view)()
        except OSError:
            view = None
        if view is not None:
            self.press(shared=shared)
            return
        self.cancel()
        self.shared = shared
        self.show_hint("no_game", program=self._front_program(), busy=self._key_busy())

    def _look_first(self, check):
        """After the controller the Runbook key looks for the open book before the game gets anything from it (a player,
        28.12.2026: since the copy goes first, 14 of 15 presses over the book read nothing). A book shows its prices, and
        this press sends no Ctrl+C at all. Without one the press starts over with the copy (_look_over); the native layer
        sends none where the player went on meanwhile. Only the book goes before an item under the mouse, not the stash,
        the Ritual window or the Well of Souls. True while this press is the look's."""
        from poe2_item_actions_ui import at_the_well

        native, stash = getattr(self.app, "native", None), self.stash
        running = self.first is not None and (self.reading or self.retry_job is not None)
        if (getattr(native, "controller_last", None) is not True or getattr(self.app, "current", None) is None
                or not getattr(native, "runeshape_reading", False) or at_the_well()
                # The Ritual window is open and being read: no book is there.
                or stash is not None and stash.busy is True and stash.ritual_open is True):
            if running:
                self.first = None  # this press copies
                self.cancel()
            return False
        if running:
            # Pressed again: the look goes on for this press, the note shows the key was heard.
            self.first.check, self.first.presses = check, self._copy_presses()
            native.item_copy_look("drop" if self.first.found else "look")
            self._show_progress()
            return True
        drop_copy = getattr(self.app, "drop_item_copy", None)
        if callable(drop_copy):
            drop_copy()  # an earlier press still waits for its item: this one looks and copies anew
        clear_view(native, self)
        if self.reading or self.retry_job is not None or self.book_held:
            if stash is not None:
                clear_view(native, stash)
            self.cancel()  # an earlier press, still being answered or its tab's value still there
        self._fresh(_key_press(item=False, copies=False))
        if stash is not None:
            stash.unknown_tab = ""  # the earlier press's (_other_tab)
        native.item_copy_look("look")
        self.first = SimpleNamespace(check=check, found=False, presses=self._copy_presses())
        self._read_book()
        return True

    def _copy_presses(self):
        """How many presses of a key that copies an item the native layer has seen, one still on its way here as well."""
        return getattr(self.app.native, "item_copy_presses", 0)

    def _drop_look(self):
        """The look before the copy ends without an answer: its press sends no Ctrl+C any more."""
        first, self.first = self.first, None
        if first is not None and not first.found and first.presses == self._copy_presses():
            self.app.native.item_copy_look("drop")

    def _look_over(self, reason, lines):
        """The look before the copy saw no book: the press goes on with the copy. Where the key was pressed again just
        now, that press looks and copies: this one's copy would go out in the middle of its look."""
        first, self.first, self.shared = self.first, None, None
        self._stop_progress()
        if first.presses != self._copy_presses():
            return
        check = first.check
        self.runbook_key(check, f"Controller, erster Blick ohne Strg+C: {MISSED[reason]}, {len(lines or ())} Textzeilen")

    def _start_reading(self, shared, unsent, pressed, sent=None):
        """Starts the reading of the Runbook key's press COPY_LEAD_MS after the game got its Ctrl+C, or HELD_READ_MS
        after the press while the keys are held. An item that came meanwhile has dropped it (cancel)."""
        self.start_job = None
        now = time.monotonic()
        if unsent() is True:
            due = pressed + HELD_READ_MS / 1000
        else:
            sent = sent or now
            due = sent + COPY_LEAD_MS / 1000
        if now < due and shared.item is None:
            self.start_job = self.app.root.after(READ_POLL, lambda: self._start_reading(shared, unsent, pressed, sent))
            return
        self.waiting = None
        self.press(shared=shared)

    def _drop_start(self):
        """A reading that still waits for its copy does not start."""
        self.waiting = None
        if self.start_job is not None:
            self.app.root.after_cancel(self.start_job)
            self.start_job = None

    def _unsent(self):
        """The game's Ctrl+C is still to come: the player holds the keys."""
        unsent = getattr(self.app.native, "item_copy_unsent", None)
        return callable(unsent) and unsent() is True

    def _notes_due(self, shared):
        """The copy has no answer yet, but a note waited long enough: it shows. An item that comes now still wins. Let go
        of just now, the keys have sent their Ctrl+C and the item may arrive: its answer shows the note then."""
        if shared.item is None and shared is self.shared:
            held, busy = self._unsent(), getattr(self.app.native, "item_copy_busy", None)
            if not held and callable(busy) and busy() is True:
                return
            shared.late, shared.held = True, held
            self._show_held()

    def _nothing_copied(self, shared):
        """The Runbook key copied no item: the reading is the press's alone, the notes it held show."""
        shared.item = False
        failure = getattr(getattr(self.app, "native", None), "item_copy_failure", None)
        failure = failure() if callable(failure) else None
        shared.held, shared.went_on = shared.held or failure == "held", failure == "went_on"
        shared.pad = shared.pad and failure != "no_game"  # nothing went to the game then
        shared.before = "" if failure else self._item_before()
        if not getattr(self.app, "price_windows", None):
            # No price window opens for this press: a later one does not hand the keyboard to the game.
            self.app.price_from_game = False
        if shared is self.shared:
            self._show_held()

    def _item_before(self):
        """The item text in the clipboard where it has no copy counter (X11), "" otherwise: there the same item copied
        again looks as if nothing was copied."""
        from poe2_build_items import RARITY_HEADER

        counter, read = getattr(self.app.native, "clipboard_sequence", None), getattr(self.app, "_clipboard_text", None)
        if not (callable(counter) and callable(read)) or counter() is not None:
            return ""
        text = read()
        return text if RARITY_HEADER.search(text) else ""

    def _show_held(self):
        """What the reading had to say while the Runbook key's copy had no answer."""
        progress, self.progress_held = self.progress_held, False
        if progress and (self.reading or self.retry_job is not None):
            self._show_progress()
        held, self.held_note = self.held_note, None
        if held is not None and not getattr(self.app, "closed", False):
            held()

    def _item_open(self):
        """The Runbook key's item copy has no answer yet, and its notes still wait for it."""
        return self.shared is not None and self.shared.item is None and not self.shared.late

    def _note(self, show):
        """Shows a note (or the overview) now, or, while the Runbook key's copy has no answer, once it copied
        nothing: over an item the price check opens instead, no note flashes before it."""
        if self._item_open():
            self.held_note = show
        else:
            show()

    def cancel(self):
        """Stops this press as if it had not run: the item of the Runbook key won. Its jobs, note and window go, the
        stash scan stops; a picture still read in its thread shows nothing (its generation is gone). The next press
        starts afresh."""
        self.generation += 1
        root = self.app.root
        self._drop_start()
        for name in ("poll_job", "retry_job"):
            job = getattr(self, name)
            if job is not None:
                root.after_cancel(job)
                setattr(self, name, None)
        self._stop_progress()
        self.reading, self.attempt, self.again = False, None, False
        self.book_held, self.book_pending = False, None
        self.shared, self.held_note = None, None
        self._drop_look()
        if self.stash is not None:
            self.stash.stop()
        self.close()

    def press(self, stash=True, shared=None):
        """One press of the key. shared: the Runbook key's press (runbook_key), whose item copy runs beside it."""
        app = self.app
        guide = getattr(app, "current", None)
        if guide is None:
            return
        from poe2_item_actions_ui import at_the_well

        if at_the_well():
            if self.well is None:
                from poe2_well_reader import WellReader

                self.well = WellReader(app)
            self.well.press(shared)
            return
        if self.reading or self.retry_job is not None:
            # Pressed again while the book is read: that reading goes on, and where it finds no book the next picture
            # is read at once. The note shows the key was heard.
            self._drop_look()
            self.shared = shared
            self.again = True
            self._show_progress()
            return
        # What takes the game's picture during this call shares one: the stash scan and the book's first look.
        with getattr(getattr(app, "native", None), "one_picture", nullcontext)():
            self._press(stash, shared)

    def _one_picture(self):
        """Whether a press takes a single picture of the game (Linux), none on its own after it."""
        return getattr(getattr(self.app, "native", None), "one_picture_per_press", False) is True

    def _fresh(self, shared):
        """A new press: a picture still read for an earlier one no longer counts."""
        self.generation += 1
        self.book_held, self.book_pending = False, None
        self.shared, self.held_note, self.progress_held, self.first = shared, None, False, None

    def _press(self, stash, shared):
        app = self.app
        self._fresh(shared)
        if stash:
            if self.stash is None:
                from poe2_stash_value_ui import StashScanner

                self.stash = StashScanner(app)
            # The scan looks for a stash tab; the book is read meanwhile (rather than after the scan's half second)
            # and shows once the scan found no tab.
            self.book_held = True
            clear_view(getattr(app, "native", None), self)  # an old note would lie on the picture, over the slots
            if not self.stash.press(self._release_book):
                self.book_held = False
            elif self.stash.ritual_open is True:
                # The Ritual window is open, so no book: no second picture of the game (once per press, GGG's rule),
                # and the next press puts the prices away at once.
                self.book_held = False
                self.close()
                return
        self.close()
        native = getattr(app, "native", None)
        if not (native and getattr(native, "runeshape_reading", False)):
            self._note(lambda: self.show_overview("off"))
            return
        self._read_book()

    def _read_book(self):
        # unread: why a picture could not be read, set in the reading's thread.
        self.attempt = SimpleNamespace(started=time.monotonic(), pictures=0, reasons=[], lines=None, view=None,
                                       unread="error", held=0)
        self.again = False
        self.progress_job = self.app.root.after(PROGRESS_MS, self._progress_due)
        self._try()

    def _try(self):
        """Takes a picture of the game and reads it; without a picture tries again a moment later."""
        self.retry_job = None
        if self._stash_shown():
            self._leave_to_stash()
            return
        attempt, native = self.attempt, self.app.native
        attempt.pictures += 1
        find = getattr(native, "game_book_view", native.game_panel_view)
        try:
            view = self.view = find()
        except OSError:
            logging.exception("Runenbuch: Spielfenster nicht gefunden.")
            view = self.view = None
        attempt.view = view or attempt.view
        capture = self._capture()
        if capture is None:
            self._missed("no_game" if view is None else "blank")
            return
        self._read(capture, self._first_reading)

    def _missed(self, reason, lines=None):
        """A picture without the book: the next one, or, once the press has used its pictures, a note why not. The look
        before the copy takes a single one."""
        if self.first is not None:
            self._look_over(reason, lines)
            return
        attempt = self.attempt
        attempt.reasons.append(reason)
        if lines:
            attempt.lines = lines
        again, self.again = self.again, False
        late = time.monotonic() - attempt.started - attempt.held >= RETRY_SECONDS
        # Where a press has one picture (Linux) only the key pressed again meanwhile takes another.
        if reason not in ("error", "no_ocr") and not self._other_tab() and (
                again or attempt.pictures < RETRY_PICTURES and not late and not self._one_picture()):
            # Without a picture nothing is read: the next look waits longer, over the whole time, for a game that is
            # back in front.
            delay = 1 if again else RETRY_MS if reason == "not_found" else 2 * RETRY_MS
            self.retry_job = self.app.root.after(delay, lambda: self._after_scan(
                self._try, lambda: self._give_up(reason)))
            return
        self._give_up(reason)

    def _after_scan(self, look, stay, since=None):
        """Another picture of the game (`look`) once this press's stash scan is done: over a stash the first one stays
        the press's only one. Where the scan found a tab the press is its; `stay` where it saw a stash it cannot read."""
        self.retry_job = None
        since = since or time.monotonic()
        if self.book_held and self.stash.busy:
            self.retry_job = self.app.root.after(READ_POLL, lambda: self._after_scan(look, stay, since))
            return
        if self.attempt is not None:
            self.attempt.held += time.monotonic() - since
        if self.book_held:
            self._leave_to_stash()
        elif self._other_tab():
            stay()
        else:
            look()

    def _give_up(self, reason):
        self._diagnose(reason)
        program = self._front_program() if reason == "no_game" else None
        busy = self._key_busy()
        self._outcome(lambda: self._note(lambda: self._show_missed(reason, program, busy)))

    def _show_missed(self, reason, program, busy):
        """Why the press shows no prices. On Linux the overview stands in where the picture or the text recognition is
        missing, also where only a German client's language pack is; over the stash its own note. An open price check
        says that no new item came (_no_new_item)."""
        told = reason != "no_game" and self._no_new_item()
        if self._one_picture():
            if reason == "no_ocr" and self._other_tab():
                reason = "not_found"
            elif reason == "not_found" and not self._other_tab() and self.app.native.recognition_hint():
                reason = "no_language"
            if self.shared is not None and reason in ("no_ocr", "no_language"):
                # The Runbook key was meant for an item as likely as for the book: the note says both.
                self.show_hint("not_found", busy=busy, install=self.app.native.recognition_hint())
                return
            if reason in BookOverview.REASONS:
                self.show_overview(reason)
                return
        if not (told and reason == "not_found") or self.stash is not None and self.stash.unknown_tab == "stash_line":
            self.show_hint(reason, program=program, busy=busy)

    def _no_new_item(self):
        """The Runbook key copied no item while a price check is open: it still shows the item before, makes way for an
        empty one and says why (open_trade_dialog's missed). False without one, and where the player went on: a window
        would take the keyboard from what they do now, the note does not."""
        shared = self.shared
        if shared is None or not shared.copies or shared.before or shared.went_on:
            return False
        for window in getattr(self.app, "price_windows", None) or ():
            if window.winfo_exists() and getattr(window, "trade_dialog", None) is not None:
                why = "held" if shared.held else "controller" if shared.pad else True
                self.app.current._open_market_item_check(missed=why)
                return True
        return False

    def _front_program(self):
        try:
            return self.app.native.foreground_program()
        except (AttributeError, OSError):
            return None

    def _key_busy(self):
        """The key another program uses too, "" without one: the native layer then polls it (busy_hotkeys)."""
        busy, keys = getattr(self.app.native, "busy_hotkeys", ()), getattr(self.app, "keys", None) or {}
        if runbook_key_does_all(self.app) and ITEM_CHECK_ACTION in busy:
            return keys.get(ITEM_CHECK_ACTION) or reading_key(self.app, True)
        if RUNESHAPE_ACTION in busy or SECOND_RUNBOOK_ACTION in busy:
            return keys.get(RUNESHAPE_ACTION) or reading_key(self.app, True)
        return ""

    def _diagnose(self, reason):
        """One line per press without prices in overlay_fehler.txt: why, and what the Runbook saw."""
        attempt = self.attempt
        view = attempt.view
        window = f"{view[3]}×{view[4]} bei {view[1]},{view[2]}" if view else "nicht gefunden"
        busy = self._key_busy()
        lines = attempt.lines or ()
        seen = " | ".join(str(line[0])[:40] for line in lines[:4])
        key = display_hotkey(reading_key(self.app, True), False)
        last = {True: "Controller", False: "Maus/Tastatur"}.get(getattr(self.app.native, "controller_last", None),
                                                                "unbekannt")
        if self.shared is not None:
            key += " (Runbook-Taste)"
            last = self.shared.looked or last
        logging.info("Runenbuch: %s ohne Preise – %s; %d Bilder in %d ms (%s); Spielfenster %s; vorn %s; Taste %s; "
                     "zuletzt benutzt: %s; Texterkennung %s; %d Textzeilen: %s.", key, MISSED[reason], attempt.pictures,
                     (time.monotonic() - attempt.started) * 1000, _pictures(attempt.reasons), window,
                     self._front_program() or "unbekannt", "auch von einem anderen Programm belegt" if busy else "frei",
                     last, "bereit" if self.answered else "noch nie gelesen", len(lines), seen or "–")

    def _leave_to_stash(self):
        """The press is the stash tab's: no prices of a book."""
        self._stop_progress()

    def _stash_shown(self):
        """The stash scan of this press found a tab: the press is its, the book's reading ends."""
        window = self.stash.window if self.book_held and self.stash is not None else None
        return window is not None and window.winfo_exists()

    def _other_tab(self):
        """The stash scan of this press found the stash open, but none of the tabs it reads: no book is there."""
        return self.stash is not None and self.stash.unknown_tab

    def _progress_due(self):
        self.progress_job = None
        self._show_progress(due=True)

    def _show_progress(self, due=False):
        """The note that the book is read, at the mouse; it goes with the prices or the note why not. due: the reading
        runs for PROGRESS_MS, so an item under the mouse would have answered by now, unless the keys are held."""
        if self.progress_job is not None:
            # Shown early, for a press while the book is read: the job would show it again later, over the prices.
            self.app.root.after_cancel(self.progress_job)
            self.progress_job = None
        if self.progress is not None and self.progress.winfo_exists() or self._stash_shown():
            return
        if self._item_open() and not (due and not self._unsent()):
            self.progress_held = True
            if not due:
                self.progress_job = self.app.root.after(PROGRESS_MS, self._progress_due)
            return
        self.progress_held = False
        self.close()
        self.window = self.progress = BookHint(self.app, "reading", self, first=not self.answered).window

    def _stop_progress(self):
        self.progress_held = False
        if self.progress_job is not None:
            self.app.root.after_cancel(self.progress_job)
            self.progress_job = None
        if self.progress is not None:
            if self.progress.winfo_exists():
                self.progress.destroy()
            if self.window is self.progress:
                self.window = None
            self.progress = None

    def _capture(self):
        """A picture of the game for the book's reading; None without one."""
        native, view = self.app.native, self.view
        try:
            return native.capture_game_book(view) if view else None
        except OSError:
            logging.exception("Runenbuch: Spielbild nicht aufgenommen.")
            return None

    def _read(self, capture, done):
        """Reads the picture in a thread and calls done(lines, rewards) in Tk's: lines None where the text
        recognition failed. While it reads, a press of the key is one more of this press (`reading`)."""
        native = self.app.native
        self.reading = True
        result = queue.Queue(maxsize=1)
        markets = self._book_markets()
        attempt = self.attempt
        # The look before the copy asks for a certain book. It reads the whole picture too: the log of that player has the
        # book 1028 px further right at times, past the book's part (27.12.2026).
        looking = self.first is not None and not self.first.found

        def work():
            # The rows are matched here, not in Tk's thread: the first reading loads the Lexicon's names (about a
            # second on Windows), and the market keys of the rows with it.
            # Windows reads the book alone first: the scene beside it leads its text recognition astray
            # (windows.BOOK_SHARE). The whole of the same picture is read only where that shows no book.
            part = getattr(native, "book_part", None)
            lines, rewards = None, ()
            for picture in (part, None) if callable(part) else (None,):
                try:
                    lines = native.read_game_lines(capture if picture is None else picture(capture))
                    lines = None if lines is None else tuple(lines)
                except NoTextRecognition:
                    attempt.unread, lines = "no_ocr", None
                    break
                except Exception:
                    logging.exception("Runenbuch: Texterkennung fehlgeschlagen.")
                    lines = None
                    break
                try:
                    rewards = read_book((BookLine(text, (x, y, width, height))
                                         for text, x, y, width, height in lines or ()), markets)
                    if looking and not certain_book(rewards, lambda box: native.line_ground(capture, box)):
                        rewards = ()
                    for reward in rewards:
                        reward.market_key()
                except Exception:
                    logging.exception("Runenbuch: Zeilen nicht erkannt.")
                    rewards = ()
                if rewards:
                    break
            result.put((lines, rewards))

        Thread(target=work, name="runeshape-ocr", daemon=True).start()
        self._poll_later(result, done, self.generation)

    def _book_markets(self):
        """{category: snapshot} of the markets the book's rows come from (poe2_runeshape.BOOK_MARKETS), as loaded
        now: the reading knows their items by name too, those the Lexicon lacks included."""
        market = getattr(self.app, "market", None)
        if market is None:
            return {}
        found = {}
        for category in BOOK_MARKETS:
            try:
                snapshot = own_market_state(self.app, category).snapshot
            except (OSError, ValueError):
                continue
            if snapshot is not None:
                found[category] = snapshot
        return found

    def _poll_later(self, result, done, generation=None):
        self.poll_job = self.app.root.after(READ_POLL, lambda: self._poll(result, done, generation))

    def _poll(self, result, done, generation=None):
        if generation is not None and generation != self.generation:
            return  # the press was stopped meanwhile (cancel): its picture shows nothing
        self.poll_job = None
        try:
            lines, rewards = result.get_nowait()
        except queue.Empty:
            self._poll_later(result, done, generation)
            return
        self.reading = False
        if lines is not None:
            self.answered = True
        if not getattr(self.app, "closed", False):
            done(lines, rewards)

    def _first_reading(self, lines, rewards):
        if self._stash_shown():
            self._leave_to_stash()
            return
        if not rewards:
            self._missed(self.attempt.unread if lines is None else "not_found", lines)
            return
        if self.first is not None:
            self.first.found = True
            self.app.native.item_copy_look("drop")
            if self.stash is not None:
                self.stash.close()  # an earlier press's, as its scan would have closed it
        attempt = self.attempt
        if attempt is not None and attempt.pictures > 1:
            logging.info("Runenbuch: Buch im %d. Bild erkannt nach %d ms (davor %s).", attempt.pictures,
                         (time.monotonic() - attempt.started) * 1000, _pictures(attempt.reasons))
        self._settle([rewards], 1)

    def _settle(self, readings, pictures, found=True):
        """Shows the column once per press, where the book's rows stand (Fabi, 20.12.2026, 15:46: "dazwischen ist es
        noch hin und her gesprungen": every picture that put the rows elsewhere moved the column there). `readings`:
        the press's readings with the book, oldest first; `pictures`: the pictures taken since the first of them;
        `found`: whether the newest picture showed the book. The column shows once the newest reading agrees with the
        one before or with the reading last settled at this game window (poe2_runeshape.settled_reading); until then
        nothing new shows (the note that the book is read, if due), and the next picture is taken (_after_scan). After
        SETTLE_PICTURES pictures the likeliest reading shows (plausible_reading); a book seen once and gone since shows
        nothing but the note that it was not found. A press with a single picture (Linux) shows what that one read."""
        if self._stash_shown():
            self._leave_to_stash()
            return
        if self._one_picture():
            self._show_once(readings[0])
            return
        place = self._place()
        known = self.places.get(place)
        chosen = settled_reading(readings, known) if found else None
        if chosen is not None:
            if pictures > 2:
                logging.info("Runenbuch: %d. Bild bestätigt die Zeilen, Preise dort.", pictures)
            self.places[place] = readings[chosen]
            self._show_once(readings[chosen])
            return
        if found and (len(readings) > 1 or known):
            right, down = reading_offset(readings[-2] if len(readings) > 1 else known, readings[-1])
            logging.info("Runenbuch: Zeilen im %d. Bild %+.0f px rechts, %+.0f px tiefer als %s, noch nicht gezeigt.",
                         pictures, right, down, "im Bild davor" if len(readings) > 1 else "zuletzt")
        if pictures < SETTLE_PICTURES:
            self._after_scan(lambda: self._settle_look(readings, pictures) or self._settle_for(readings, pictures, found),
                             lambda: self._show_once(readings[-1]))
            return
        self._settle_for(readings, pictures, found)

    def _settle_for(self, readings, pictures, found):
        """No further picture: the likeliest of the readings shows."""
        place = self._place()
        index, why = plausible_reading(readings)
        if len(readings) == 1 and not found:
            # Closed after the first picture, or never there (a picture of the book still sliding open).
            logging.info("Runenbuch: %d Bilder, das Buch nur im ersten; keine Preise.", pictures)
            busy = self._key_busy()
            self._outcome(lambda: self._note(lambda: self.show_hint("not_found", busy=busy)))
            return
        if len(readings) == 1:
            logging.info("Runenbuch: %d Bilder, nur eines mit Buch; Preise dort.", pictures)
        elif why == "twice":
            logging.info("Runenbuch: %d Bilder, keine zwei hintereinander gleich; Preise dort, wo zwei Bilder die "
                         "Zeilen sahen.", pictures)
            self.places[place] = readings[index]
        else:
            logging.info("Runenbuch: %d Bilder, keine zwei gleich; Preise beim mittleren der %d Bilder mit Buch.",
                         pictures, len(readings))
        self._show_once(readings[index])

    def _settle_look(self, readings, pictures):
        """Reads the game's picture once more for `_settle`; False without a picture (the game no longer in front)."""
        generation = self.generation
        capture = self._capture()
        if capture is None:
            return False

        def done(_lines, later):
            if generation != self.generation:
                return
            # A picture without the book (a tooltip over all of it, the OCR's angle far off) counts, its reading not.
            self._settle([*readings, later] if later else readings, pictures + 1, bool(later))

        self._read(capture, done)
        return True

    def _show_once(self, rewards):
        """The press's column, shown once at the rows of `rewards`."""
        self._outcome(lambda: self._show_reading(rewards, book_grid(rewards)))

    def _place(self):
        """The game window's place and size: the book's grid holds for it."""
        return tuple(self.view[1:5]) if self.view else None

    def _show_reading(self, rewards, grid):
        self.show_book(rewards, grid)

    def _outcome(self, show):
        """Shows what the book reading found: now, or while the stash scan runs once it found no tab."""
        self._stop_progress()
        if self.book_held:
            self.book_pending = show
        else:
            show()

    def _release_book(self):
        """The stash scan found no tab: the book's reading shows, now or once it is done."""
        self.book_held = False
        pending, self.book_pending = self.book_pending, None
        if pending is not None and not getattr(self.app, "closed", False):
            pending()

    def show_book(self, rewards, grid=None):
        self.close()
        self.window = BookPrices(self.app, rewards, self, grid).window

    def show_overview(self, reason="off"):
        """No picture of the game or no text recognition (Linux): the key lists what the book can give, and why."""
        self.close()
        self.window = BookOverview(self.app, reason, self).window

    def show_hint(self, reason, *, program=None, busy="", install=""):
        """No book read: a short note at the mouse; the prices of an earlier reading are gone already. After the
        Runbook key it says what the key can do, that it was held for too long, that no new item came (_item_before) or
        that the game copied none after the controller (after_controller), which wins over a stash tab without values;
        else over a stash tab that cannot be read it names the tabs that can, and the item where the game was asked
        for one. install: how to install the text recognition that is missing (Linux)."""
        self.close()
        shared = self.shared
        before = shared.before if shared is not None and not shared.held else ""
        pad = shared is not None and shared.pad and not shared.held
        if reason == "not_found" and self._other_tab() and not (
                (before or pad) and self.stash.unknown_tab != "stash_line"):
            reason = "stash_line" if self.stash.unknown_tab == "stash_line" else "stash_tab"
        elif reason == "not_found" and before:
            reason = "same_item"
        elif reason == "not_found" and pad:
            reason = "controller"
        elif shared is not None and shared.held and reason in ("not_found", "no_game"):
            reason = "held"
        self.window = BookHint(self.app, reason, self, program=program, busy=busy, shared=shared is not None,
                               install=install, item=getattr(shared, "copies", False)).window

    def no_item(self):
        """The price check's own key copied no item, and the player went on: this note in place of the empty window."""
        if not getattr(self.app, "price_windows", None):
            self.app.price_from_game = False
        self.close()
        reason = "controller_item" if after_controller(self.app) else "no_item"
        self.window = BookHint(self.app, reason, self, shared=True).window

    def paste_item(self, from_game=True, pad=False):
        """The note's button: the price check to paste an item into, only when the player wants it (Fabi,
        26.12.2026). Out of the game no copy failed, and the window has nothing to say about one. pad: the note's
        reason was the controller, the window says the same."""
        self.close()
        # As after an item from the game: closing it gives the game its keyboard back.
        self.app.price_from_game = from_game
        self.app.current._open_market_item_check(missed="controller" if pad else from_game)

    def check_again(self):
        """The button of the note that no new item came: the item copied before, once more."""
        text = self.shared.before
        self.close()
        self.app.price_from_game = True
        self.app.current._open_market_item_check(text)

    def gem_prices(self):
        if self.gems is None:
            self.gems = GemPrices()
        return self.gems

    def column_shift(self):
        """(right, 0) in pixels: how far the player moved the book's column sideways from its place at the book's
        edge. Up or down it never moves: its rows stand at the book's. A profile that kept a shift up or down (Fabi,
        20.12.2026: [87, -94], every row 94 px above its row of the book) keeps its shift sideways and drops the rest,
        once, with a line in the log."""
        prefs = getattr(self.app, "prefs", None)
        shift = prefs.get(SHIFT_PREF) if isinstance(prefs, dict) else None
        if not (isinstance(shift, (list, tuple)) and len(shift) == 2
                and all(isinstance(value, int) and not isinstance(value, bool) for value in shift)):
            return 0, 0
        right, down = shift
        if down:
            logging.info("Runenbuch: Versatz der Spalte %+d px nach unten verworfen (nur noch seitlich verschiebbar, "
                         "die Zeilen stehen immer auf Höhe der Buchzeilen); %+d px nach rechts bleiben.", down, right)
            self._save_shift(right)
        return right, 0

    def show_names(self):
        """Whether the book's column names its rows (NAMES_PREF); read as a column opens, so a change in the options
        holds from the next book on."""
        prefs = getattr(self.app, "prefs", None)
        return isinstance(prefs, dict) and prefs.get(NAMES_PREF) is True

    def keep_shift(self, shift):
        """Keeps how far the player moved the column sideways, for this and every later book; (0, 0) back to the
        book's edge. A shift up or down is no shift: the rows stand at the book's."""
        right = int(shift[0])
        if right != self.column_shift()[0]:
            self._save_shift(right)

    def _save_shift(self, right):
        shift = [int(right), 0]
        save = getattr(self.app, "save_preferences", None)
        if callable(save):
            save(**{SHIFT_PREF: shift})
        elif isinstance(getattr(self.app, "prefs", None), dict):
            self.app.prefs[SHIFT_PREF] = shift

    def close(self):
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None
        self.progress = None

    def stop(self):
        # As cancel, which leaves no reading behind that would hold the next press (`reading` stayed True here).
        self.cancel()
        if self.well is not None:
            self.well.stop()


def clear_view(native, owner):
    """Closes the owner's window and waits until the screen no longer shows it, before a picture of the game."""
    shown = owner.window is not None and owner.window.winfo_exists()
    owner.close()
    drawn = getattr(native, "screen_drawn", None)
    if shown and callable(drawn):
        drawn()


class _PriceWindow:
    """A borderless window over the game that leaves the keyboard with it. Escape closes it like a price window, and
    with "Beim Klick daneben schließen" a click beside it."""
    WATCHES_CLICKS = True

    def __init__(self, app, reader):
        self.app, self.reader = app, reader
        guide = app.current
        self.guide, self.theme, self.px = guide, guide.theme, guide.layout.px
        self.language = app.language
        self.english = app.language == "en"
        self.names = "de" if guide.display_language == "de" else "en"
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        # The look of the price check: the planner's palette, its round cards and pills.
        theme = self.theme
        field = getattr(theme, "field_color", theme.control)
        self.colors = colors = plan_palette(SimpleNamespace(
            panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
            field_color=field, edge=getattr(theme, "edge", field), active=getattr(theme, "active", theme.control),
            text=theme.text, accent=theme.accent))
        self.family = family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.looks = PlanLooks.of(window, colors, family, max(1.0, self.px(100) / 100))
        window.configure(bg=colors.shell)
        self.body = tk.Frame(window, bg=colors.shell)
        self.body.pack(fill="both", expand=True)
        self.price_job = None
        self.price_tries = 0
        window.bind("<Destroy>", self._destroyed, add="+")

    def text(self, german, english):
        return pair_text(german, english, self.language)

    def font(self, points, weight="normal"):
        return self.guide.ui_font(points, weight)

    def pixels(self, size, weight="normal"):
        """The window's font `size` pixels high, for writing measured on the game's picture (the book's column)."""
        return self.family, -max(1, int(size)), weight

    def label(self, parent, text, *, color=None, points=11, weight="normal", bg=None, font=None, **options):
        return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=color or self.colors.text, bd=0,
                        font=font or self.font(points, weight), **options)

    def card(self, parent, *, fill=None, padx=14, pady=10, radius=None):
        """A round card without a frame on the window's ground."""
        fill = fill or self.colors.card
        card = RoundCard(parent, self.looks, fill=fill, edge=fill, ground=parent.cget("bg"), padx=padx, pady=pady,
                         radius=self.px(radius) if radius else None)
        return card

    def close_mark(self, parent):
        close = self.label(parent, "✕", color=self.colors.muted, points=12, cursor="hand2")
        close.bind("<Button-1>", lambda _: self.window.destroy())
        return close

    def snapshots(self, categories):
        """{category: snapshot} of the market prices in `categories`, and whether some still load."""
        market = getattr(self.app, "market", None)
        snapshots, loading = {}, False
        if market is None:
            return snapshots, loading
        for category in set(categories):
            try:
                state = own_market_state(self.app, category)
            except (OSError, ValueError):
                continue
            snapshots[category] = state.snapshot
            loading |= state.status == "loading"
        return snapshots, loading

    def price(self, parent, quote, *, prefix="", color=None, points=13, weight="bold", font=None, icon=None):
        """'1,5 ⬤' with the unit's icon; '…' without a quote. In the currency the HUD writes the price in
        (poe2_price_summary.shown_quote). font and icon (pixels) for the book's column."""
        quote = shown_quote(quote) if quote else None
        return self.amount(parent, (quote.value, quote.unit) if quote else None, prefix=prefix, color=color,
                           points=points, weight=weight, font=font, icon=icon)

    def amount(self, parent, priced, *, prefix="", color=None, points=13, weight="bold", font=None, icon=None):
        """'1,5 ⬤': priced (value, currency) with the currency's icon; '…' without one. Written as the HUD writes
        prices (Fabi, 20.12.2026; poe2_market.format_price): Exalted and Chaos Orbs whole, others with one decimal,
        "<1" and "<0,1" below."""
        label = self.label(parent, prefix + "…", color=color, points=points, weight=weight, font=font)
        if not priced:
            return label
        size = icon or self.px(PRICE_ICON)
        return show_money(label, prefix + price_text(priced[0], self.app.language, priced[1]), priced[1], size,
                          padx=self.px(3) if icon is None else max(2, round(size / 13)), language=self.app.language)

    def item_icon(self, parent, reward):
        """The picture of the reward's item (flux, Verisium); None without one."""
        # The market lists the flux by its full name, "Thaumaturgic Flux (Level 20)".
        name = (f"{reward.name} (Level {reward.level})" if reward.level is not None else reward.name
                ) if reward.kind == "item" else "Verisium"
        art = build_icon(parent, market_unit_art(name) or market_unit_art(reward.name), self.px(ITEM_ICON))
        if art is None:
            return None
        picture = tk.Label(parent, image=art, bg=parent.cget("bg"), bd=0)
        picture.image = art
        return picture

    def gem_tile(self, parent, reward):
        """The button of a gem with its round picture and the name beside it, both at the left (Fabi, 25.12.2026)."""
        from poe2_lexicon_ui import _gem_art_by_name  # late: the catalogue loads with the first window

        looks, ref = self.looks, _gem_art_by_name("skills" if reward.kind == "skill" else "supports").get(
            reward.name.casefold())
        fill = looks.palette.tones["plain"][0]
        disc = disc_icon(parent, self.px(26), art=ref, glyph="gem", color=self.colors.text,
                         ground=mix_color(fill, "#000000", .35))
        tile = Pill(parent, " " + reward.label(self.names), lambda: self.check_gem(reward), looks=looks, tone="plain",
                    size=11, padx=5, pady=1, ground=parent.cget("bg"), image=disc)
        style = tile.button.cget("style")
        looks.style.configure("Left." + style, anchor="w")
        tile.button.configure(style="Left." + style)
        tile.picture = disc
        return tile

    @staticmethod
    def clickable(widget, command):
        """A click anywhere on `widget` and what it holds runs `command`."""
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _: command(), add="+")
        for child in widget.winfo_children():
            _PriceWindow.clickable(child, command)

    def check_gem(self, reward):
        """The price check with a Trade search for the gem at the row's level."""
        app = self.app
        # The game stays in front: the price window gives it the keyboard back when it closes.
        app.price_from_game = True
        app.current._open_market_item_check(gem_item_text(reward))

    def show(self, x, y, width, height, *, through=False):
        """through: clicks go through the window to the game (a note without buttons)."""
        window = self.window
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.attributes("-topmost", True)
        native = getattr(self.app, "native", None)
        if native is not None:
            try:
                window.update_idletasks()
                native.set_click_mode(window, through, no_activate=True)
            except (OSError, tk.TclError):
                logging.debug("Runenbuch-Fenster nimmt dem Spiel den Fokus.", exc_info=True)
        track = getattr(self.app, "track_price_window", None)
        if callable(track):
            track(window)
        if self.WATCHES_CLICKS:
            self.click_beside = ClickBeside(window, self.app, window.destroy)

    def wait_for_prices(self, loading, tries=PRICE_TRIES):
        if loading and self.price_tries < tries and self.window.winfo_exists():
            self.price_tries += 1
            self.price_job = self.window.after(PRICE_POLL, self.redraw)

    def redraw(self):
        self.price_job = None

    def _destroyed(self, event):
        if event.widget is not self.window:
            return
        for name in ("price_job", "check_job", "watch_job", "mirror_job"):
            if getattr(self, name, None) is not None:
                self.window.after_cancel(getattr(self, name))
                setattr(self, name, None)


class BookPrices(_PriceWindow):
    """Variant C of the draft (Fabi, 20.12.2026): one column at the book's edge, the title on top, a row at the height
    of each of the book's rows from the first on, fine lines between them, the most valuable row green. A row shows
    count and name as the book writes them and the price of one piece ("3× Orb of Alchemy 1,2" beside "3x Orb of
    Alchemy"), all in the column's currency (poe2_runeshape.column_unit), one picture of it down the column; a row the
    Runbook cannot price a quiet dash after its name. No item's picture and no "für 3": a row with pictures of two
    currencies confused. The names (Fabi, 20.12.2026: "Für den Fall, dass es verrutscht, dass man es trotzdem einfach
    lesen kann, was ist") stay in the game client's language and are cut with "…" at the column's names width.

    The names are an option (NAMES_PREF, Fabi 20.12.2026: "standardmäßig die alte Ansicht"): without them the column
    stays narrow, the count before the price of one piece ("3× 1,2"), Verisium's "je" in place of a count, a dash where
    a price would start.

    Each row stands where its row of the book was read: the book mixes short rows and tall ones with the combination's
    pictures above them (Fabi, 20.12.2026: on one grid two rows fell on one place and a dash stood between two rows). A
    row the OCR missed between two read gets a dash where the gap is two or more short rows (poe2_runeshape.missed_rows).
    Writing and pictures take their sizes from the book's writing (poe2_runeshape.size_pitch): on a smaller screen the
    column is smaller too, at tall rows of the book no larger than at a full book. The title moves the column sideways
    (it stays on its monitor), never up or down: its rows stay at the book's; a double click on it takes the column
    back to the book's edge. A moment after it shows, each row is measured on screen against its row of the book
    (check_rows): a column off by more than ROW_DRIFT pixels is placed again, what stays off is named in the log."""

    def __init__(self, app, rewards, reader, grid=None):
        super().__init__(app, reader)
        # Every row of the book gets its row where it was read, one the OCR missed between two read a dash. Writing and
        # pictures as large as at a full book's (size_pitch); a row never reaches into the next. The window: the title
        # above the first row, a narrow foot under the last; beside the book's edge, past its frame and scroll bar. At
        # the top of the monitor the title stands under the last row: the rows stay at the book's.
        left, top, width, _ = book_area(rewards)
        layout = column_layout(rewards, grid, self.px(16), self._area((left + width - 1, top), full=True))
        self.centres, self.rewards = layout.centres, layout.rewards
        self.sizes = sizes = layout.sizes
        self.top, self.height = layout.top, layout.height
        self.layout = layout
        self.name_font = tkfont.Font(root=self.window, font=self.pixels(sizes.name))
        # With the names the count stands in their writing before them, without it in the price's before the price.
        self.wide = reader.show_names()
        self.count_size = sizes.name if self.wide else sizes.price
        self.count_font = tkfont.Font(root=self.window, font=self.pixels(self.count_size))
        # Windows: the colour key leaves only the column over the game; elsewhere it stands on the panel's grey.
        self.ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=self.ground)
        self.body.configure(bg=self.ground)
        self.fill = self.colors.card
        self.line_color = mix_color(self.fill, self.colors.line, .5)
        self.rows_height = layout.layer_height
        self.panel = RoundCard(self.body, self.looks, fill=self.fill, edge=self.fill, ground=self.ground,
                               radius=sizes.radius, padx=0, pady=0)
        self.panel.body.pack_forget()
        self.panel.pack(fill="both", expand=True)
        # The title in the column's head, no button beside it: a stray click there opened the overview in place of
        # the prices (Fabi, 19.12.2026). The Buildschmiede mark and "Runenbuch" beside it (Fabi, 20.12.2026: "Runenbuch
        # soll schon trotzdem noch drinstehen, und nicht nur das Icon"); one label, so dragging and the double click
        # work on both. The column widens to the title where it needs to (fit).
        name = self.text("Runenbuch", "Runeshape book")
        mark = build_icon(self.window, BRAND_ART, min(self.px(BRAND_LARGEST), round(sizes.head * BRAND_SHARE)))
        self.title = self.label(self.panel, f" {name}" if mark is not None else name, bg=self.fill,
                                font=self.pixels(sizes.title, "bold"), image=mark or "", compound="left", padx=0,
                                pady=0)
        self.title.image = mark
        self.title.place(x=sizes.inset + sizes.pad, y=layout.head, anchor="w")
        close = self.label(self.panel, "✕", color=self.colors.muted, bg=self.fill, font=self.pixels(sizes.close),
                           cursor="hand2")
        close.bind("<Button-1>", lambda _: self.window.destroy())
        close.place(relx=1, x=-(sizes.inset + sizes.pad), y=layout.head, anchor="e")
        self.close = close
        self.layer = None
        self.shown = None
        self.asked = False
        self.visible = False
        self.width = sizes.width
        # Moved by the player, the column keeps its distance from the book's edge (RuneshapeReader.column_shift),
        # sideways only.
        self.edge = layout.edge
        self.wanted = layout.left, self.top
        self.shift = reader.column_shift()
        self.drag = None  # (pointer x, pointer y, window x, window y) while the title is dragged
        self.cells = []  # the rows of the column as drawn, top to bottom, for check_rows
        self.check_job = None
        self.drift = None  # how far the rows stood off the book's at the last check (pixels), None before it
        for widget in (self.panel, self.title):
            widget.bind("<ButtonPress-1>", self._drag_start, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
            widget.bind("<ButtonRelease-1>", self._drag_end, add="+")
            widget.bind("<Double-Button-1>", self._back_to_book, add="+")
        self.title.configure(cursor="sb_h_double_arrow")
        self.draw()
        self.show(*self.place(), self.width, self.height)
        self.visible = True
        self.check_later()

    def place(self):
        """(x, y) of the window: beside the book, moved sideways as far as the player moved it, whole on the work
        area of the book's monitor; y the book's rows' (poe2_runeshape.column_place)."""
        return column_place(self.wanted[0], self.top, self.width, self.shift[0],
                            self._area((self.edge - 1, round(min(self.centres)))))

    def _area(self, point, full=False):
        """(left, top, right, bottom) of the work area of the monitor at `point`, the whole monitor with `full`; None
        without the native layer."""
        native = getattr(self.app, "native", None)
        if native is None or not hasattr(native, "work_area"):
            return None
        try:
            area = native.work_area(point=point, full_monitor=True) if full else native.work_area(point=point)
        except (OSError, tk.TclError, TypeError):
            return None
        return tuple(area) if isinstance(area, (tuple, list)) and len(area) == 4 else None

    def check_later(self):
        """Measures the rows against the book's once Tk has placed the window (check_rows)."""
        if self.check_job is not None:
            self.window.after_cancel(self.check_job)
        self.check_job = self.window.after(CHECK_MS, self.check_rows)

    def row_heights(self):
        """The heights the column's rows stand at on screen now, top to bottom, as Tk placed them."""
        self.window.update_idletasks()
        return [cell.winfo_rooty() + cell.winfo_height() / 2 for cell in self.cells]

    def check_rows(self, again=True):
        """The self-check (Fabi, 20.12.2026: \"in der VM auch wirklich verifiziert\"): each row of the column on
        screen against its row of the book. Off by more than ROW_DRIFT pixels, the window is put where it belongs once
        more and checked again; what stays off goes to the log with where the window stands and where it should.
        True where every row stands at its row of the book."""
        self.check_job = None
        if not self.window.winfo_exists() or not self.cells:
            return None
        drift = row_drift(self.centres, self.row_heights())
        worst = max(drift, key=abs, default=0)
        self.drift = worst
        if abs(worst) <= ROW_DRIFT:
            return True
        wanted = self.place()
        seen = self.window.winfo_rootx(), self.window.winfo_rooty()
        if again and seen != wanted:
            # The window does not stand where it was put (the system moved it): once more, then look again.
            logging.info("Runenbuch: Spalte %+.0f px neben den Buchzeilen (Fenster bei %d,%d statt %d,%d), neu gesetzt.",
                         worst, *seen, *wanted)
            self.window.geometry(f"{self.width}x{self.height}+{wanted[0]}+{wanted[1]}")
            self.check_job = self.window.after(CHECK_MS, lambda: self.check_rows(again=False))
            return False
        row = drift.index(worst)
        logging.info("Runenbuch: Spalte steht %+.0f px neben den Buchzeilen (Zeile %d: Buch %.0f, Spalte %.0f; "
                     "Fenster bei %d,%d, gewollt %d,%d).", worst, row + 1, self.centres[row],
                     self.centres[row] + worst, *seen, *wanted)
        return False

    def origin(self):
        """(x, y) of the window's top left corner, as last placed."""
        found = re.search(r"\+(-?\d+)\+(-?\d+)$", self.window.geometry())
        if found:
            return int(found.group(1)), int(found.group(2))
        return self.window.winfo_rootx(), self.window.winfo_rooty()

    def _drag_start(self, event):
        self.drag = (event.x_root, event.y_root, *self.origin())

    def _drag_move(self, event):
        """Moves the column sideways with the mouse, never up or down: its rows stay at the book's. It stays whole on
        the work area of the monitor under the mouse."""
        if self.drag is None:
            return
        start_x, _, x, y = self.drag
        x = x + event.x_root - start_x
        if area := self._area((event.x_root, y)):
            x = max(area[0], min(x, area[2] - self.width))
        self.window.geometry(f"+{x}+{y}")

    def _drag_end(self, _event):
        """Keeps how far the column stands from the book's edge now, for every later book."""
        if self.drag is None:
            return
        start = self.drag[2]
        self.drag = None
        x = self.origin()[0]
        if x != start:
            self.shift = x - self.wanted[0], 0
            self.reader.keep_shift(self.shift)

    def _back_to_book(self, _event=None):
        """A double click on the title: back to the book's edge, for later books too."""
        self.drag = None
        self.shift = (0, 0)
        self.reader.keep_shift(self.shift)
        x, y = self.place()
        self.window.geometry(f"+{x}+{y}")
        self.check_later()

    def gem_states(self, snapshots):
        """{row: Trade price state} of the book's gems (poe2_runeshape.GemPrices); asks for them once per window, as
        soon as the market's exchange rates are there."""
        gems = [reward for reward in self.rewards if reward.gem]
        if not gems:
            return {}
        prices = self.reader.gem_prices()
        if not self.asked:
            league, rates = self.gem_rates(snapshots)
            if rates:
                prices.ask(gems, league, rates)
                self.asked = True
        return {index: prices.price(reward) for index, reward in enumerate(self.rewards) if reward.gem}

    def gem_rates(self, snapshots):
        """(league, rates) of the price check's Trade league: the currency prices in the snapshots' unit."""
        from poe2_device_strip import trade_league

        league = trade_league(self.app)
        market = getattr(self.app, "market", None)
        rates = {}
        if market is not None:
            try:
                state = market.get("Currency", online=True, league=league, current=not own_market_league(league))
                rates = market_exchange_rates(state.snapshot, league)
            except (OSError, ValueError):
                rates = {}
        if not rates:
            # The book's own market prices carry the rates of their league too.
            snapshot = next((snapshot for snapshot in snapshots.values()
                             if snapshot is not None and snapshot.league_id == league and snapshot.rates), None)
            rates = {snapshot.unit: 1, **dict(snapshot.rates)} if snapshot is not None else {}
        return league, rates

    def draw(self):
        snapshots, loading = self.snapshots(key[0] for reward in self.rewards if (key := reward.market_key()))
        quotes = {index: reward_quote(reward, snapshots) for index, reward in enumerate(self.rewards)}
        gems = self.gem_states(snapshots)
        best = best_row(self.rewards, quotes, gems)
        waiting = any(state is not None and state[0] == "wait" for state in gems.values())
        # A new look only where something changed, laid over the old one before it goes: no flicker.
        shown = (tuple(quotes.values()), tuple(gems.values()), best, loading)
        if shown != self.shown:
            self.shown = shown
            sizes = self.sizes
            layer = tk.Frame(self.panel, bg=self.fill)
            layer.place(x=sizes.inset, y=self.layout.layer, relwidth=1, width=-2 * sizes.inset,
                        height=self.rows_height)
            # Rows and lines in the layer's own heights: the window starts `top`, the layer `layout.layer` lower (the
            # title's line, or nothing where the title stands below the rows).
            down = self.top + self.layout.layer
            margin = sizes.line - sizes.inset
            for line in column_lines(self.centres):
                tk.Frame(layer, bg=self.line_color, height=1).place(x=margin, y=round(line - down), relwidth=1,
                                                                    width=-2 * margin)
            bodies, cells = [], []
            # One currency for the column; count and name as the book writes them before each price, the counts in a
            # column of their own: the names start in one line, the prices end in one. Without the names the prices
            # start in one line after the counts.
            unit = column_unit(self.rewards, quotes, gems)
            counts = {index: text for index, reward in enumerate(self.rewards) if (text := self.count_text(reward))}
            count_width = max((self.count_font.measure(text) for text in counts.values()), default=0)
            for index, reward in enumerate(self.rewards):
                cell, body = self.cell(layer, index == best)
                if counts:
                    self.count_place(body, counts.get(index, ""), count_width)
                if reward.kind == "other":
                    # A row the Runbook cannot price: a quiet dash where the prices' numbers end, or start.
                    dash = self.label(body, "–", color=self.colors.muted, font=self.pixels(sizes.price))
                    if self.wide:
                        dash.pack(side="right", padx=(0, sizes.unit + 2 * max(2, round(sizes.unit / 13))))
                    else:
                        dash.pack(side="left")
                elif reward.gem:
                    self.gem_row(body, reward, gems.get(index), index == best, unit)
                    self.clickable(cell, lambda reward=reward: self.check_gem(reward))
                else:
                    self.currency_row(body, reward, quotes[index], index == best, loading, unit)
                if self.wide:
                    self.name_place(body, reward)
                cell.place(x=0, y=round(self.centres[index] - down), relwidth=1, height=sizes.row, anchor="w")
                bodies.append(body)
                cells.append(cell)
            if self.layer is not None:
                self.layer.destroy()
            self.layer = layer
            self.cells = cells
            self.fit(bodies)
        if loading and self.price_tries < PRICE_TRIES or waiting or gems and not self.asked:
            self.wait_for_prices(True, GEM_TRIES)

    def fit(self, bodies):
        """Widens the column to its widest row (a gem's "kein Angebot", a price of four digits); it never narrows,
        so the column does not jump while prices come."""
        sizes = self.sizes
        self.window.update_idletasks()
        rows = max((body.winfo_reqwidth() for body in bodies), default=0) + 2 * sizes.pad
        head = self.title.winfo_reqwidth() + self.close.winfo_reqwidth() + 2 * sizes.pad + sizes.space
        width = max(self.width, max(rows, head) + 2 * sizes.inset)
        if width != self.width:
            self.width = width
            if self.visible:
                x, y = self.place()
                self.window.geometry(f"{width}x{self.height}+{x}+{y}")
                self.check_later()

    def cell(self, layer, best):
        """A row of the column and the frame that holds its content, centred in it. The best row on a faint green
        card with round corners, the others on the column's ground."""
        sizes = self.sizes
        if best:
            fill = mix_color(self.fill, BEST, .14)
            cell = RoundCard(layer, self.looks, fill=fill, edge=fill, ground=self.fill, radius=sizes.cell_radius,
                             padx=0, pady=0)
            body = cell.body
            body.pack_forget()
        else:
            cell = tk.Frame(layer, bg=self.fill)
            body = tk.Frame(cell, bg=self.fill)
        body.place(x=sizes.pad, rely=.5, anchor="w", relwidth=1, width=-2 * sizes.pad)
        return cell, body

    def count_text(self, reward):
        """What stands before a row's name: its count as the book writes it ("3×", "1×"); "" for a row the book writes
        without a count, "?×" for one that was not read. Without the names "je" before Verisium's price of one piece."""
        if reward.kind == "verisium":
            return "" if self.wide else self.text("je", "each")
        return "?×" if reward.unsure else f"{reward.count}×" if reward.counted else ""

    def count_place(self, body, text, width):
        """The count before the name (the price without the names), right-aligned in a column of its own: the names
        (prices) start in one line."""
        sizes = self.sizes
        holder = tk.Frame(body, bg=body.cget("bg"), width=width, height=self.count_font.metrics("linespace") + 2)
        holder.pack(side="left", padx=(0, sizes.space))
        holder.pack_propagate(False)
        if text:
            self.label(holder, text, color=self.colors.muted, font=self.pixels(self.count_size)).pack(side="right")

    def name_place(self, body, reward):
        """The row's name as the book writes it (Fabi, 20.12.2026), after its count and before its price, which stand
        packed already: a long name loses its first words to "…" at the column's names width ("…Rune of Blades",
        poe2_runeshape.shorten), never the price."""
        name = reward.book_name()
        if not name:
            return
        sizes = self.sizes
        text = shorten(name, sizes.names, self.name_font.measure)
        self.label(body, text, color=mix_color(self.colors.text, self.colors.muted, .3),
                   font=self.pixels(sizes.name), anchor="w").pack(side="left", padx=(0, sizes.space))

    def currency_row(self, body, reward, quote, best, loading, unit=None):
        """One piece's price in the column's currency (Fabi, 20.12.2026: "3× 0,08" as the book writes "3x"), at the
        row's right end (after the count without the names); green where the row is worth the most, Verisium muted
        after "je" (a pile's size varies, never the best row)."""
        sizes, muted = self.sizes, self.colors.muted
        small = self.pixels(sizes.small)
        color = muted if reward.kind == "verisium" else BEST if best else None
        weight = "normal" if reward.kind == "verisium" else "bold"
        price = self.amount(body, column_price(reward, quote, unit), color=color, font=self.pixels(sizes.price, weight),
                            icon=sizes.unit)
        if quote is None and not loading:
            price.configure(text=self.text("kein Marktpreis", "no market price"), fg=muted, font=small)
        price.pack(side="right" if self.wide else "left")
        if reward.kind == "verisium" and quote is not None and self.wide:
            self.label(body, self.text("je", "each"), color=muted, font=self.pixels(sizes.name)).pack(
                side="right", padx=(sizes.space, max(2, sizes.space // 2)))

    def gem_row(self, body, reward, state, best, unit=None):
        """A gem's Trade price like the currency's (Fabi, 19.12.2026: in place of the blue Trade button), "Trade"
        before it (after it, at the row's end, without the names); a click opens the price check with its listings."""
        sizes, muted = self.sizes, self.colors.muted
        small = self.pixels(sizes.small)
        kind = state[0] if state else "off"
        side = "right" if self.wide else "left"
        if kind == "ok":
            self.amount(body, column_price(reward, state[2], unit), color=BEST if best else None,
                        font=self.pixels(sizes.price, "bold"), icon=sizes.unit).pack(side=side)
            self.label(body, "Trade", color=muted, font=small).pack(
                side="right", padx=(sizes.space, sizes.space if self.wide else 0))
            return
        text = {"wait": "Trade …", "none": self.text("kein Angebot", "no listings")}.get(kind, "Trade ›")
        self.label(body, text, color=muted, font=small).pack(side=side)

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()


class BookHint(_PriceWindow):
    """A short note at the mouse in place of the prices: why no book was read, or, while a reading takes longer, that
    it runs. Clicks go through it to the game, it goes by itself after HINT_MS or with Escape. With its button, which
    opens the price check to paste an item, a click beside the button closes it."""

    NOTES = {
        # The key also reads the stash and the Well of Souls: over a tab that was not read the note spoke of the book
        # alone (feedback on the 2.3 beta, 24.12.2026).
        "not_found": (("Nichts zum Lesen erkannt", "Runenbuch, Brunnen der Seelen, Ritual oder Truhe offen lassen und "
                       "{key} nochmal drücken."),
                      ("Nothing to read found", "Keep the Runeshape book, the Well of Souls, the Ritual window or the "
                       "stash open and press {key} again.")),
        "no_game": (("Runenbuch nicht erkannt", "Das Spiel war nicht im Vordergrund{program}. Buch öffnen und {key} "
                     "im Spiel drücken."),
                    ("Runeshape book not found", "The game was not in front{program}. Open the book and press {key} "
                     "in game.")),
        "blank": (("Runenbuch nicht gelesen", "Das Spielbild war leer, wie im exklusiven Vollbild. Im Spiel Fenster "
                   "oder randloses Fenster wählen und {key} nochmal drücken."),
                  ("Runeshape book not read", "The game's picture was empty, as in exclusive fullscreen. Choose "
                   "windowed or borderless in the game and press {key} again.")),
        "error": (("Runenbuch nicht gelesen", "Die Texterkennung ist fehlgeschlagen. {key} nochmal drücken."),
                  ("Runeshape book not read", "Text recognition failed. Press {key} again.")),
        "reading": (("Runenbuch wird gelesen …", ""), ("Reading the Runeshape book …", "")),
    }
    # The Runbook key found neither an item under the mouse nor a book: what it can do.
    SHARED = {
        "not_found": (("Kein Item und kein Runenbuch erkannt", "Maus aufs Item und {key} nochmal drücken. Oder "
                       "Runenbuch, Brunnen der Seelen, Ritual bzw. Truhe öffnen."),
                      ("No item or Runeshape book found", "Point at the item and press {key} again. Or open the "
                       "Runeshape book, the Well of Souls, the Ritual window or the stash.")),
        "no_game": (("Kein Item erkannt", "Das Spiel war nicht im Vordergrund{program}. {key} im Spiel drücken: Maus "
                     "über ein Item für den Preis-Check, oder Runenbuch, Brunnen der Seelen, Ritual bzw. Truhe "
                     "öffnen."),
                    ("No item found", "The game was not in front{program}. Press {key} in game: point at an item for "
                     "the price check, or open the Runeshape book, the Well of Souls, the Ritual window or the "
                     "stash.")),
        # The keys were not let go in time, so the game copied nothing (26.12.2026: an empty price check opened).
        "held": (("Taste zu lange gehalten", "Maus über das Item halten, {key} kurz drücken und loslassen."),
                 ("Key held too long", "Point at the item, press {key} briefly and let go.")),
        "no_item": (("Kein Item kopiert", "Maus über das Item halten und {key} nochmal drücken."),
                    ("No item copied", "Point at the item and press {key} again.")),
        # After the controller (after_controller): the price check's own key; the Runbook key's note is CONTROLLER.
        "controller_item": (("Kein Item kopiert", "Mit dem Controller klappt das noch nicht immer. Beweg die Maus auf "
                             "das Item und drück {key} nochmal."),
                            ("No item copied", "This does not always work with the controller yet. Move the mouse over "
                             "the item and press {key} again.")),
        # Linux: the clipboard still holds the item before, and the same one copied again looks just like that.
        "same_item": (("Kein neues Item", "Dasselbe Item wie zuletzt? „Nochmal prüfen“ öffnet es. Sonst Maus über ein "
                       "anderes Item halten oder Runenbuch, Ritual bzw. Truhe öffnen und {key} nochmal drücken."),
                      ("No new item", "The same item as before? \"Check again\" opens it. Otherwise point at another "
                       "item, or open the Runeshape book, the Ritual window or the stash and press {key} again.")),
    }
    # The button on the notes that found nothing, and on the one with the item before.
    PASTE = ("Item einfügen", "Paste item")
    AGAIN = ("Nochmal prüfen", "Check again")
    # Without an item and without the text recognition (Linux).
    INSTALL = ("Zum Lesen des Runenbuchs fehlt Tesseract oder ein Sprachpaket. Im Terminal installieren:\n{install}",
               "Reading the Runeshape book needs Tesseract with its language packs. Install in a terminal:\n{install}")
    # After the controller (after_controller) the Runbook key found nothing: it may have been meant for the stash value.
    CONTROLLER = {
        "de": ("Nichts erkannt", "Mit dem Controller klappt das noch nicht immer. Beweg die Maus auf das Item, für den "
               "Truhenwert neben das Fach, und drück {key} nochmal."),
        "hybrid": ("Nichts erkannt", "Mit dem Controller klappt das noch nicht immer. Beweg die Maus auf das Item, für "
                   "den Stash-Wert neben den Tab, und drück {key} nochmal."),
        "en": ("Nothing found", "This does not always work with the controller yet. Move the mouse over the item, or "
               "beside the tab for the stash value, and press {key} again."),
    }
    # The stash is open, but no tab the stash value reads was found in it (poe2_stash_value_ui): by language.
    STASH_TAB = {
        "de": ("Truhenfach nicht erkannt", "Lesbar sind Währung, Runen, Essenzen, Delirium, Ritual, Abgrund, "
               "Expedition, Fragmente und Riss-Katalysatoren. Maus vom Fach nehmen und {key} nochmal drücken."),
        "hybrid": ("Stash-Tab nicht erkannt", "Lesbar sind Currency, Runes, Essences, Delirium, Ritual, Abyss, "
                   "Expedition, Fragments und Breach Catalysts. Maus vom Tab nehmen und {key} nochmal drücken."),
        "en": ("Stash tab not recognised", "The stash value reads Currency, Runes, Essences, Delirium, Ritual, Abyss, "
               "Expedition, Fragments and Breach Catalysts. Move the mouse off the tab and press {key} again."),
    }
    # A tab it reads seems open, but the coloured line around it, which says where its slots lie, was not seen.
    STASH_LINE = {
        "de": ("Truhenfach nicht sicher erkannt", "Der farbige Rand um das Fach ist verdeckt oder zu dunkel. Maus und "
               "Fenster vom Rand wegnehmen oder dem Fach eine hellere Farbe geben, dann {key} nochmal drücken."),
        "hybrid": ("Stash-Tab nicht sicher erkannt", "Der farbige Rand um den Tab ist verdeckt oder zu dunkel. Maus und "
                   "Fenster vom Rand wegnehmen oder dem Tab eine hellere Farbe geben, dann {key} nochmal drücken."),
        "en": ("Stash tab not clearly recognised", "The coloured edge around the tab is covered or too dark. Move the "
               "mouse and any window off it or give the tab a brighter colour, then press {key} again."),
    }
    # The same two after the Runbook key copied nothing: as likely as not it was meant for an item in the stash, and the
    # game missed the Ctrl+C. No longer than the notes above: the window stays as large.
    STASH_TAB_ITEM = {
        "de": (STASH_TAB["de"][0], "Lesbar sind Währung, Runen, Essenzen, Delirium, Ritual, Abgrund, Expedition, "
               "Fragmente und Riss-Katalysatoren. Maus aufs Item oder neben das Fach und {key} nochmal drücken."),
        "hybrid": (STASH_TAB["hybrid"][0], "Lesbar sind Currency, Runes, Essences, Delirium, Ritual, Abyss, Expedition, "
                   "Fragments und Breach Catalysts. Maus aufs Item oder neben den Tab und {key} nochmal drücken."),
        "en": (STASH_TAB["en"][0], "The stash value reads Currency, Runes, Essences, Delirium, Ritual, Abyss, "
               "Expedition, Fragments and Breach Catalysts. Point at the item or beside the tab and press {key} again."),
    }
    STASH_LINE_ITEM = {
        "de": (STASH_LINE["de"][0], "Der farbige Rand ist verdeckt oder zu dunkel: Maus und Fenster dort wegnehmen oder "
               "Fach heller färben. Item gemeint? Maus darauf. Dann {key} nochmal drücken."),
        "hybrid": (STASH_LINE["hybrid"][0], "Der farbige Rand ist verdeckt oder zu dunkel: Maus und Fenster dort "
                   "wegnehmen oder Tab heller färben. Item gemeint? Maus darauf. Dann {key} nochmal drücken."),
        "en": (STASH_LINE["en"][0], "The coloured edge is covered or too dark: move the mouse and any window off it or "
               "brighten the tab. Meant an item? Point at it. Then press {key} again."),
    }
    # The Ritual window is open, but offers nothing the prices name (poe2_ritual_value_ui).
    RITUAL_EMPTY = {
        "de": ("Nichts mit Preis im Ritual", "Preise gibt es hier für einzigartige Gegenstände und Omen."),
        "hybrid": ("Nichts mit Preis im Ritual", "Preise gibt es hier für Uniques und Omen."),
        "en": ("Nothing with a price in the Ritual", "Prices stand here at Uniques and Omens."),
    }
    # The Ritual window is open, but nothing was seen in it: a very dark picture hides the items' ground.
    RITUAL_BLANK = {
        **dict.fromkeys(("de", "hybrid"), (
            "Keine Items im Ritual erkannt", "Liegt dort etwas, ist das Bild zu dunkel. Im Spiel die Helligkeit erhöhen "
            "und {key} nochmal drücken.")),
        "en": ("No items seen in the Ritual", "If something lies there, the picture is too dark. Raise the brightness in "
               "game and press {key} again."),
    }
    # A click on one of the two in the tab "Tools" (poe2_tools): both stand beside what is open in game only.
    TOOLS = {
        "book_value": {
            **dict.fromkeys(("de", "hybrid"), (
                "Runenbuch-Preise", "Im Spiel das Runenbuch öffnen und {key} drücken. Der Preis steht dann neben jeder "
                "Belohnung. Im offenen Ritual-Fenster stehen die Preise an Uniques und Omen.")),
            "en": ("Runeshape prices", "Open the Runeshape book in game and press {key}. The price then stands beside "
                   "every reward. In the open Ritual window the prices stand at Uniques and Omens."),
        },
        "stash_value": {
            "de": ("Truhenwert", "Im Spiel die Truhe öffnen und {key} drücken. Gelesen werden Währung, Runen, "
                   "Essenzen, Delirium, Ritual, Abgrund, Expedition, Fragmente und Riss-Katalysatoren."),
            "hybrid": ("Stash-Wert", "Im Spiel den Stash öffnen und {key} drücken. Gelesen werden Currency, Runes, "
                       "Essences, Delirium, Ritual, Abyss, Expedition, Fragments und Breach Catalysts."),
            "en": ("Stash value", "Open the stash in game and press {key}. It reads Currency, Runes, Essences, Delirium, "
                   "Ritual, Abyss, Expedition, Fragments and Breach Catalysts."),
        },
    }
    NO_KEY = ("Dafür fehlt noch eine Taste. In den Optionen unter Preis-Check › Das Wichtigste eine festlegen.",
              "This needs a key first. Set one in the options under Price check › The essentials.")
    FIRST = ("Das erste Lesen nach dem Start dauert ein paar Sekunden.",
             "The first reading after the start takes a few seconds.")
    PROGRAM = (", sondern {program}", ", {program} was")
    BUSY = ("{key} nutzt auch ein anderes Programm, etwa ein Grafik-Overlay. In den Optionen unter Preis-Check › "
            "Das Wichtigste eine andere Taste wählen.",
            "Another program uses {key} too, such as a graphics overlay. Choose another key in the options under "
            "Price check › The essentials.")

    def __init__(self, app, reason, reader, *, program=None, busy="", first=False, shared=False, install="",
                 item=False):
        super().__init__(app, reader)
        self.reason = reason
        px = self.px
        ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=ground)
        self.body.configure(bg=ground)
        known = {**self.NOTES, **self.SHARED} if shared else self.NOTES
        texts = known.get(reason, known["not_found"])
        # Where the key does not read the Well of Souls (Linux) the notes do not name it.
        if getattr(getattr(app, "native", None), "well_reading", True) is False:
            texts = tuple(zip(*map(without_well, zip(*texts))))
        by_language = {"controller": self.CONTROLLER,
                       "stash_tab": self.STASH_TAB_ITEM if item else self.STASH_TAB,
                       "stash_line": self.STASH_LINE_ITEM if item else self.STASH_LINE,
                       "ritual_empty": self.RITUAL_EMPTY,
                       "ritual_blank": self.RITUAL_BLANK, **self.TOOLS}.get(reason)
        title, note = (by_language.get(app.language, by_language["en"]) if by_language else
                       (self.text(*pair) for pair in zip(*texts)))
        if reason in self.TOOLS and not reading_key(app):
            note = self.text(*self.NO_KEY)
        for_items = reason in ("no_item", "controller_item")
        key = display_hotkey(price_key(app) if for_items else reading_key(app, True), self.english)
        program = self.PROGRAM[self.english].format(program=program) if program and program != "Runbook" else ""
        notes = [note.format(key=key, program=program)] if note else []
        if reason == "reading" and first:
            notes.append(self.FIRST[self.english])
        if install:
            notes.append(self.INSTALL[self.english].format(install=install))
        if busy and reason != "reading":
            notes.append(self.text(*self.BUSY).format(key=display_hotkey(busy, self.english)))
        card = self.card(self.body, padx=14, pady=8, radius=12)
        card.pack()
        self.label(card.body, title, points=12, weight="bold", anchor="w").pack(fill="x")
        for line in notes:
            self.label(card.body, line, color=self.colors.muted, points=11, anchor="w", justify="left",
                       wraplength=px(440)).pack(fill="x", pady=(px(2), 0))
        button = None
        if shared and reason == "same_item":
            button = self.AGAIN, reader.check_again
        elif shared and reason in ("not_found", "no_game", "no_item", "controller", "controller_item"):
            button = self.PASTE, lambda: reader.paste_item(reason != "no_game", reason.startswith("controller"))
        if button:
            self.clickable(card, self.window.destroy)
            Pill(card.body, self.text(*button[0]), button[1], looks=self.looks, tone="plain", size=10, padx=10, pady=3,
                 ground=card.body.cget("bg")).pack(anchor="w", pady=(px(8), px(2)))
        window = self.window
        window.update_idletasks()
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        x, y = window.winfo_pointerxy()
        native = getattr(app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        place_x = x + px(20) if x + px(20) + width <= right else x - px(20) - width
        place_y = min(max(top, y + px(20)), bottom - height)
        self.show(max(left, place_x), max(top, place_y), width, height, through=button is None)
        # As a price job: it ends with the window, also when Escape closed it first.
        self.price_job = window.after(PROGRESS_LASTS if reason == "reading" else HINT_MS, window.destroy)


class BookOverview(_PriceWindow):
    """In place of the prices where the system hands out no picture of the game or cannot read it (Linux): the reason,
    then what the book can give, the currency by value, the gems a Trade search away. On Windows a book not read gets
    a note (BookHint) instead (Fabi, 19.12.2026: the overview was not understood)."""

    # {key}: the key that reads the book; {install}: how to install what is missing.
    REASONS = {
        "off": ("Hier liest das Runbook das Buch nicht.", "The Runbook does not read the book here."),
        "no_game": ("Kein Spielfenster gefunden. Öffne das Buch und drücke {key}, während das Spiel vorne ist. Läuft "
                    "Proton direkt auf Wayland, stell es auf XWayland zurück (die Voreinstellung).",
                    "No game window found. Open the book and press {key} while the game is in front. If Proton runs "
                    "directly on Wayland, set it back to XWayland (the default)."),
        "blank": ("Das Bild vom Spiel ist leer. Stell das Spiel auf randloses Fenster und drücke {key} nochmal.",
                  "The game's picture is empty. Set the game to borderless window and press {key} again."),
        "no_ocr": ("Zum Lesen fehlt das Programm Tesseract. Installiere es im Terminal und drücke {key} nochmal:\n"
                   "{install}",
                   "Reading needs the program Tesseract. Install it in a terminal and press {key} again:\n{install}"),
        "no_language": ("Kein Runenbuch erkannt. Für Deutsch und Englisch braucht Tesseract beide Sprachpakete. "
                        "Installiere sie im Terminal und drücke {key} nochmal:\n{install}",
                        "No Runeshape book found. Tesseract needs both language packs for German and English. Install "
                        "them in a terminal and press {key} again:\n{install}"),
    }
    BELOW = ("Hier steht, was das Buch geben kann.", "This is what the book can give.")

    def __init__(self, app, reason, reader):
        super().__init__(app, reader)
        self.reason = reason
        px = self.px
        bar = tk.Frame(self.body, bg=self.colors.shell)
        bar.pack(fill="x", padx=px(16), pady=(px(12), px(8)))
        self.close_mark(bar).pack(side="right")
        self.label(bar, self.text("Runenbuch", "Runeshape book"), points=15, weight="bold").pack(side="left")
        self.label(bar, self.text("Belohnungen nach Wert", "Rewards by value"), color=self.colors.muted,
                   points=11).pack(side="left", padx=(px(10), 0), pady=(px(3), 0))
        self.content = tk.Frame(self.body, bg=self.colors.shell)
        self.content.pack(fill="both", expand=True, padx=px(16), pady=(0, px(16)))
        self.draw()
        self.place()

    def note(self):
        """The reason and what stands below it."""
        text = self.REASONS.get(self.reason, self.REASONS["off"])[self.english]
        key = display_hotkey(reading_key(self.app, True), self.english)
        install = self.app.native.recognition_hint() if "{install}" in text else ""
        return text.format(key=key, install=install), self.BELOW[self.english]

    def place(self):
        window, px = self.window, self.px
        width = px(OVERVIEW_WIDTH)
        window.update_idletasks()
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        height = min(self.body.winfo_reqheight(), bottom - top - px(40))
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(40)), bottom - height - px(8))
        self.show(max(left, place_x), max(top, place_y), width, height)

    def draw(self):
        px, muted = self.px, self.colors.muted
        for child in self.content.winfo_children():
            child.destroy()
        for line in self.note():
            self.label(self.content, line, color=muted, points=11, justify="left",
                       wraplength=px(OVERVIEW_WIDTH - 40), anchor="w").pack(fill="x", pady=(0, px(8)))
        snapshots, loading = self.snapshots(("Verisium",))
        rewards = book_overview(snapshots.get("Verisium"))
        priced = [reward for reward in rewards if not reward.gem]
        if priced:
            card = self.card(self.content, padx=14, pady=8)
            card.pack(fill="x")
            for index, reward in enumerate(priced):
                row = tk.Frame(card.body, bg=card.body.cget("bg"))
                row.pack(fill="x", pady=px(3))
                if picture := self.item_icon(row, reward):
                    picture.pack(side="left", padx=(0, px(10)))
                name = reward.label(self.names)
                if reward.kind == "verisium":
                    name = self.text("Verisium (je Stück, Haufen variieren)", "Verisium (each, piles vary)")
                self.label(row, name, points=12, anchor="w").pack(side="left")
                quote = reward_quote(reward, snapshots)
                color = BEST if index == 0 and quote and reward.kind == "item" else None
                self.price(row, quote, color=color).pack(side="right")
        if not priced or (loading and len(priced) == 1):
            self.label(self.content, self.text("Marktpreise werden geladen …", "Loading the market prices …"),
                       color=muted, points=11, anchor="w").pack(fill="x", pady=(px(6), 0))
        gems = [reward for reward in rewards if reward.gem]
        if gems:
            card = self.card(self.content, padx=14, pady=12)
            card.pack(fill="x", pady=(px(12), 0))
            self.label(card.body, self.text("Kalguur-Gemmen", "Kalguuran gems"), points=13, weight="bold",
                       anchor="w").pack(fill="x")
            self.label(card.body, self.text("Fertigkeiten auf Stufe 20 · Klick sucht im Trade",
                                            "Skills at level 20 · click to search the Trade"),
                       color=muted, points=10, anchor="w").pack(fill="x", pady=(px(1), px(8)))
            # Two columns: the window takes its height from them before it shows.
            grid = tk.Frame(card.body, bg=card.body.cget("bg"))
            grid.pack(fill="x")
            grid.columnconfigure((0, 1), weight=1, uniform="gems")
            for index, reward in enumerate(gems):
                self.gem_tile(grid, reward).grid(row=index // 2, column=index % 2, sticky="ew",
                                                 padx=(0, 0 if index % 2 else px(6)), pady=(0, px(4)))
        self.wait_for_prices(loading)

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()
