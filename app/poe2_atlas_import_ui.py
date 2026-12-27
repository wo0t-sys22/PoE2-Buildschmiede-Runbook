"""Taking the own Atlas tree over from the game: the flow behind the Atlas tree page's button (poe2_atlas_import).

A click on the button waits for the game: the player clicks next to the open tree in the game, not on a node, whose
card would cover the tree. From then on the Runbook looks at the game's picture, without its own windows, about once a
second until it finds a tree, and says meanwhile what is in the way. Two pictures have to agree before one counts. The
result shows in the page's tree as a preview, with what the reading could not say: picks it could not read, the part
of the tree no picture showed yet. While such a part is left, it goes on looking, so scrolling in the game is enough
(the Atlas tree is taller than the screen). "Übernehmen" makes the preview the own tree. The game's counter (24/35),
where Windows' text recognition finds it, is the check: a different count warns before one takes the tree over.

What the game shows now counts: "Noch eine Aufnahme" after a whole tree starts anew, the old preview stays only until
the new picture is there, and a picture that contradicts the ones before drops them.

The reading runs in a process of its own (poe2_atlas_reader). Every attempt leaves its steps in the log, one that did
not go well, also a cancelled one, its last picture in the profile folder (SCAN_FOLDER), so it can be looked at later.
The next one that goes well deletes it.
"""

from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path
import queue
import time
from threading import Thread

from plattform import is_poe_executable
from poe2_atlas_import import (READ_HEIGHT, Picture, agree, apply_import, contradicts, counter_area, counter_check,
                               counters, merge)
from poe2_atlas_reader import SAVED, Reader, forget_attempt
from poe2_language import display_label

WAIT_SECONDS = 60  # how long the button waits for the game to come in front
LOOK_SECONDS = 45  # with the game in front: how long it looks for a tree, or for the part still missing
POLL_MS = 200
SETTLE_MS = 450  # after the game came in front: the click's own effects fade before the picture
AGAIN_MS = 300  # from the first picture with a tree to the second, which has to agree
RETRY_MS = 700  # to the next picture after one without a tree, or while a part is missing
QUICK_PICTURES = 5  # after so many pictures that say the same, the next ones come SLOW_MS apart
SLOW_MS = 1600
UNREAD_PICTURES = 2  # so many more pictures for a pick that was not readable
ERRORS = 3  # so many failed readings end the attempt: each leaves its traceback in the log
COUNTS = 3  # so many pictures' counters are looked for in one attempt
COUNT_SECONDS = 15  # so long the end of an attempt waits for the counter's text
SCAN_FOLDER = "atlas-scans"  # in the profile folder: the last attempt that did not go well

TEXT = {
    "button": ("Aus dem Spiel übernehmen", "Aus dem Spiel übernehmen", "Take over from the game"),
    "title": ("Baum aus dem Spiel", "Tree aus dem Spiel", "Tree from the game"),
    "wait": ("Öffne im Spiel den Baum und klick daneben ins Bild, nicht auf einen Knoten. Das Runbook liest ihn dann "
             "von selbst.",
             "Öffne im Spiel den Tree und klick daneben ins Bild, nicht auf einen Node. Das Runbook liest ihn dann "
             "von selbst.",
             "Open the tree in the game and click next to it, not on a node. The Runbook then reads it by itself."),
    "read": ("Lese den Baum …", "Lese den Tree …", "Reading the tree …"),
    "looking": ("Das Runbook schaut weiter hin.", "Das Runbook schaut weiter hin.", "The Runbook keeps looking."),
    "nogame": ("Das Spiel kam nicht nach vorn. Klick nach dem Start einmal ins Spiel.",
               "Das Spiel kam nicht nach vorn. Klick nach dem Start einmal ins Spiel.",
               "The game did not come to the front. Click into the game once after the start."),
    # Why there is no tree yet (Look.reason and the flow's own "empty" and "error").
    "gold": ("Kein gesetzter Knoten im Bild. Ist der Atlasbaum offen und schon ein Punkt gesetzt?",
             "Kein gesetzter Node im Bild. Ist der Atlas Tree offen und schon ein Punkt gesetzt?",
             "No allocated node in the picture. Is the Atlas tree open, with a point spent?"),
    "tree": ("Kein Atlasbaum im Bild. Öffne ihn im Spiel und schließ, was davor liegt.",
             "Kein Atlas Tree im Bild. Öffne ihn im Spiel und schließ, was davor liegt.",
             "No Atlas tree in the picture. Open it in the game and close what lies over it."),
    "covered": ("Der Baum ist verdeckt: nur {framed} von {room} Knoten sind zu sehen. Schließ Fenster davor und nimm "
                "die Maus vom Knoten.",
                "Der Tree ist verdeckt: nur {framed} von {room} Nodes sind zu sehen. Schließ Fenster davor und nimm "
                "die Maus vom Node.",
                "Something covers the tree: only {framed} of {room} nodes show. Close windows over it and move the "
                "mouse off the node."),
    "stray": ("Der Baum war nicht eindeutig zu lesen. Nimm die Maus vom Baum und lass ihn kurz stehen.",
              "Der Tree war nicht eindeutig zu lesen. Nimm die Maus vom Tree und lass ihn kurz stehen.",
              "The tree could not be read for certain. Move the mouse off it and leave it still for a moment."),
    "empty": ("Das Spielbild ist leer, wie im exklusiven Vollbild. Wähl im Spiel Fenster oder randloses Fenster.",
              "Das Spielbild ist leer, wie im exklusiven Vollbild. Wähl im Spiel Fenster oder randloses Fenster.",
              "The game's picture is empty, as in exclusive fullscreen. Choose windowed or borderless in the game."),
    "error": ("Das Lesen ging schief. Schick es uns in den Optionen über „Problem melden“.",
              "Das Lesen ging schief. Schick es uns in den Optionen über „Problem melden“.",
              "Reading failed. Send it to us in the settings with “Report a problem”."),
    "bright": ("Das Bild ist zu hell zum Lesen, meist wegen HDR. Schalt HDR kurz aus und nimm den Baum noch einmal "
               "auf.",
               "Das Bild ist zu hell zum Lesen, meist wegen HDR. Schalt HDR kurz aus und nimm den Tree noch einmal "
               "auf.",
               "The picture is too bright to read, mostly because of HDR. Turn HDR off for a moment and take the tree "
               "again."),
    "other": ("Diese Aufnahme zeigt einen anderen Baum: die vorige ist verworfen.",
              "Diese Aufnahme zeigt einen anderen Tree: die vorige ist verworfen.",
              "This picture shows another tree: the one before is dropped."),
    "changed": ("Der Baum ist jetzt anders gesetzt: die vorige Aufnahme ist verworfen.",
                "Der Tree ist jetzt anders gesetzt: die vorige Aufnahme ist verworfen.",
                "The tree's points changed: the picture before is dropped."),
    "found": ("{tree}: {points} erkannt, im Baum unten als Vorschau.", "{tree}: {points} erkannt, im Tree unten als "
              "Vorschau.", "{tree}: {points} found, previewed in the tree below."),
    "counted": ("{tree}: {points} erkannt.", "{tree}: {points} erkannt.", "{tree}: {points} found."),
    "unseen": ("{count} Knoten fehlen noch im Bild: scroll im Spiel dorthin.",
               "{count} Nodes fehlen noch im Bild: scroll im Spiel dorthin.",
               "{count} nodes are not in the picture yet: scroll there in the game."),
    "unseen_one": ("1 Knoten fehlt noch im Bild: scroll im Spiel dorthin.",
                   "1 Node fehlt noch im Bild: scroll im Spiel dorthin.",
                   "1 node is not in the picture yet: scroll there in the game."),
    # Inside the picture, but its frame does not show: something lies over it, and scrolling helps only where the tree
    # is larger than the picture.
    "hidden": ("{count} Knoten sind verdeckt: {clear}.", "{count} Nodes sind verdeckt: {clear}.",
               "{count} nodes are covered: {clear}."),
    "hidden_one": ("1 Knoten ist verdeckt: {clear}.", "1 Node ist verdeckt: {clear}.", "1 node is covered: {clear}."),
    "clear": ("nimm im Spiel die Maus oder das Fenster davor weg", "nimm im Spiel die Maus oder das Fenster davor weg",
              "move the mouse or the window over it away in the game"),
    "clear_scroll": ("nimm im Spiel die Maus oder das Fenster davor weg oder scroll ein Stück",
                     "nimm im Spiel die Maus oder das Fenster davor weg oder scroll ein Stück",
                     "move the mouse or the window over it away in the game, or scroll a little"),
    "cut": ("Der Weg zum Start fehlt noch im Bild: scroll im Spiel dorthin. Bis dahin kommen {taken} von {points} "
            "Punkten mit.",
            "Der Weg zum Start fehlt noch im Bild: scroll im Spiel dorthin. Bis dahin kommen {taken} von {points} "
            "Punkten mit.",
            "The way to the start is not in the picture yet: scroll there in the game. Until then {taken} of {points} "
            "points come over."),
    "cut_hidden": ("Der Weg zum Start ist verdeckt: {clear}. Bis dahin kommen {taken} von {points} Punkten mit.",
                   "Der Weg zum Start ist verdeckt: {clear}. Bis dahin kommen {taken} von {points} Punkten mit.",
                   "Something covers the way to the start: {clear}. Until then {taken} of {points} points come over."),
    "stays": ("Was im Bild fehlt, bleibt beim Übernehmen, wie es im Runbook steht.",
              "Was im Bild fehlt, bleibt beim Übernehmen, wie es im Runbook steht.",
              "What the picture does not show stays as it is in the Runbook when you take it over."),
    "unread": ("{count} Wahl nicht lesbar: {names}. Wähl sie im Baum selbst, der Rest wird übernommen.",
               "{count} Choice nicht lesbar: {names}. Wähl sie im Tree selbst, der Rest wird übernommen.",
               "{count} pick unreadable: {names}. Pick it in the tree yourself, the rest is taken over."),
    "unread_many": ("{count} Wahlen nicht lesbar: {names}. Wähl sie im Baum selbst, der Rest wird übernommen.",
                    "{count} Choices nicht lesbar: {names}. Wähl sie im Tree selbst, der Rest wird übernommen.",
                    "{count} picks unreadable: {names}. Pick them in the tree yourself, the rest is taken over."),
    "glare": ("Das Bild ist sehr hell, meist wegen HDR: Ein Knoten, der nur zur Wahl steht, kann als gesetzt zählen. "
              "Vergleich den Baum mit dem Spiel oder schalt HDR kurz aus.",
              "Das Bild ist sehr hell, meist wegen HDR: Ein Node, der nur zur Wahl steht, kann als gesetzt zählen. "
              "Vergleich den Tree mit dem Spiel oder schalt HDR kurz aus.",
              "The picture is very bright, mostly because of HDR: a node that is only on offer may count as allocated. "
              "Compare the tree with the game or turn HDR off for a moment."),
    "ok": ("✓ Passt zum Zähler im Spiel ({spent}/{total}).", "✓ Passt zum Zähler im Spiel ({spent}/{total}).",
           "✓ Matches the game's counter ({spent}/{total})."),
    "free": ("Im Spiel steht {spent}/{total}: Das passt, wenn du noch {free} frei hast.",
             "Im Spiel steht {spent}/{total}: Das passt, wenn du noch {free} frei hast.",
             "The game shows {spent}/{total}: that fits if you have {free} left to spend."),
    "shows": ("Im Spiel steht {spent}/{total}, erkannt sind {points}.",
              "Im Spiel steht {spent}/{total}, erkannt sind {points}.",
              "The game shows {spent}/{total}, {points} were found."),
    "differs": ("Achtung: Im Spiel steht {spent}/{total}, erkannt sind {points}. Bitte vergleichen, bevor du "
                "übernimmst.",
                "Achtung: Im Spiel steht {spent}/{total}, erkannt sind {points}. Bitte vergleichen, bevor du "
                "übernimmst.",
                "Careful: the game shows {spent}/{total}, {points} were found. Please compare before you take it "
                "over."),
    "compare": ("Vergleiche mit dem Zähler im Spiel: {points}.", "Vergleiche mit dem Zähler im Spiel: {points}.",
                "Compare with the game's counter: {points}."),
    "take": ("Übernehmen", "Übernehmen", "Take over"),
    "again": ("Noch eine Aufnahme", "Noch eine Aufnahme", "Another picture"),
    "retry": ("Noch einmal", "Noch einmal", "Try again"),
    "cancel": ("Abbrechen", "Abbrechen", "Cancel"),
    "kept": ("Geht beim Einlesen etwas schief, bleibt das letzte Bild des Spielfensters für die Fehlersuche liegen, "
             "mit allem, was dort zu sehen ist: {path} im Profilordner. Es bleibt auf diesem PC, ersetzt das vorige "
             "und verschwindet, sobald ein Einlesen ohne Hinweis klappt.",
             "Geht beim Einlesen etwas schief, bleibt das letzte Bild des Spielfensters für die Fehlersuche liegen, "
             "mit allem, was dort zu sehen ist: {path} im Profilordner. Es bleibt auf diesem PC, ersetzt das vorige "
             "und verschwindet, sobald ein Einlesen ohne Hinweis klappt.",
             "When something goes wrong, the last picture of the game's window stays for finding out why, with all "
             "that shows in it: {path} in the profile folder. It stays on this PC, replaces the one before and goes as soon "
             "as a reading works without a hint."),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def points_text(count, language):
    if language == "en":
        return f"{count} point" + ("" if count == 1 else "s")
    return f"{count} " + ("Punkt" if count == 1 else "Punkte")


class AtlasImport:
    """One take-over from the game, kept by the Endgame panel while its page is drawn again.

    phase: "wait" for the game, "read" while no picture showed a tree yet, "done" with a preview, "none" (no tree
    found), "nogame" (the game did not come forward). trouble: why the last picture gave no tree. watching: pictures
    are still taken, also after "done" while something is missing."""

    def __init__(self, panel, state):
        self.panel, self.state = panel, state
        self.phase = "wait"
        self.trouble = ""
        self.look = None  # the last picture's Look
        self.readings = []
        self.result = None
        self.fractions = []
        self.anew = False  # the preview shows a whole tree: the next picture replaces it instead of adding to it
        self.dropped = ""  # why the pictures before were dropped: "other" sub-tree, "changed" points
        self.watching = False
        self.busy = False  # a picture is being read
        self.job = None
        self.deadline = 0.0
        self.front_since = None
        self.reader = None
        self.sight = None  # the last picture's reading, for the next one to agree with
        self.fresh = True  # no picture since the start gave a tree
        self.pictures = self.idle = self.errors = 0
        self.said, self.same = None, 0  # what the last picture said, and how many in a row said the same
        self.counts = 0  # how often the counter was looked for; COUNTS at most
        self.counting = 0  # looks at the counter still under way
        self.size = None  # the game's picture on screen
        self.program = None  # the program in front instead of the game
        self.logged = None
        self.round = 0  # results of an earlier start are dropped
        self.card_space = None  # (its width, scale and language, the tallest it was): the page's card

    @property
    def native(self):
        app = getattr(self.panel, "app", None)
        return getattr(app, "native", None)

    @staticmethod
    def available(panel):
        """Where the game's picture can be read and the own tree is kept (not in the welcome's sample HUD)."""
        native = getattr(getattr(panel, "app", None), "native", None)
        return bool(native and getattr(native, "atlas_reading", False) and getattr(panel, "atlas_tree_store", None))

    # The flow ---------------------------------------------------------------------------------------------------
    def start(self):
        self._cancel_job()
        self._end_reader()
        self.round += 1
        self.phase, self.trouble = "wait", ""
        self.look = self.sight = self.front_since = self.logged = self.said = None
        self.watching, self.busy, self.fresh = True, False, True
        # A tree not yet whole goes on with its missing part; a whole one is read again to correct it.
        self.anew = self.result is not None and not self.result.unseen
        self.pictures = self.idle = self.counts = self.errors = self.same = self.counting = 0
        self.deadline = time.monotonic() + WAIT_SECONDS
        reader = self.reader = Reader(self.state.tree)
        # The process loads the tree while the player still clicks into the game.
        Thread(target=reader.warm, name="atlas-reader", daemon=True).start()
        self._later(POLL_MS, self._poll)
        # "Noch eine Aufnahme" and "Noch einmal": the card says at once what to do, not only with the game's picture.
        self._update()

    def _later(self, delay, callback):
        self.job = self.panel.after(delay, callback)

    def _cancel_job(self):
        if self.job is not None:
            try:
                self.panel.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _end_reader(self, note=None, forget=False):
        """Lets the reading process go; note: first it keeps the last picture with it. forget: what an older attempt
        kept goes."""
        reader, self.reader = self.reader, None
        directory = getattr(getattr(self.panel, "app", None), "directory", None)
        if reader is None:
            return

        def end():
            try:
                folder = Path(directory) / SCAN_FOLDER if directory else None
                if folder is not None and note is not None:
                    kept = reader.save(folder, note)
                    logging.info("Atlas-Import: %s abgelegt unter %s, nur auf diesem PC.",
                                 "Letztes Bild" if kept else "Notiz ohne Bild", f"{SCAN_FOLDER}/{SAVED[not kept]}")
                elif folder is not None and forget:
                    forget_attempt(folder)
            except Exception:
                logging.exception("Atlas-Import: Letztes Bild nicht abgelegt.")
            finally:
                reader.close()

        Thread(target=end, name="atlas-reader-end", daemon=True).start()

    def _game(self):
        """The game's window when it is in front. A window title alone is not the game: a browser tab may carry it."""
        native = self.native
        try:
            view = native.game_panel_view() if native else None
            program = getattr(native, "foreground_program", lambda: None)()
        except OSError:
            return None
        if view is not None and (not program or is_poe_executable(program)):
            return view
        self.program = program
        return None

    def _poll(self):
        self.job = None
        if not self.watching or self.busy:
            return
        view, now = self._game(), time.monotonic()
        if now > self.deadline:
            self._finish()
        elif view is None:
            self.front_since = None
            self._later(POLL_MS, self._poll)
        elif self.front_since is None:
            if self.pictures == 0:
                self.deadline = now + LOOK_SECONDS
            self.front_since = now
            self._later(SETTLE_MS, self._poll)
        else:
            self._take_picture(view)

    def _take_picture(self, view):
        """One picture, taken and read in a thread."""
        self.busy = True
        self.pictures += 1
        self.size = view[-2:]
        if self.phase == "wait":
            self.phase = "read"
            self._update()
        native, reader, answer = self.native, self.reader, queue.Queue(maxsize=1)

        def work():
            look, trouble = None, ""
            try:
                frame = native.capture_game_screen(view, READ_HEIGHT)
                if frame is None:
                    # Empty, or the game went behind another window in this moment.
                    trouble = "empty" if native.game_panel_view() is not None else "left"
                else:
                    look = reader.look(Picture(*frame, 4))
            except Exception:
                logging.exception("Atlas-Import: Bild nicht gelesen.")
                trouble = "error"
            answer.put((look, trouble))

        Thread(target=work, name="atlas-import", daemon=True).start()
        self._later(POLL_MS // 4, lambda: self._collect(answer, self.round, view))

    def _collect(self, answer, number, view):
        self.job = None
        if number != self.round or not self.watching:
            return
        try:
            look, trouble = answer.get_nowait()
        except queue.Empty:
            self._later(POLL_MS // 4, lambda: self._collect(answer, number, view))
            return
        self.busy = False
        self._later(self._looked(look, trouble, view), self._poll)
        if not self._missing():
            self._cancel_job()
            self._finish()

    def _looked(self, look, trouble, view):
        """Takes in what one picture gave; the time to the next one."""
        reading = look.reading if look is not None else None
        if look is not None:
            self.look, trouble = look, look.reason
            if reading is not None and not any(value[0] for value in reading.seen.values()):
                # Without any allocated node there is nothing to take over yet, unless this part of the tree has none.
                # A picture lit too strongly shows gold as white.
                trouble = "bright" if reading.bright else "gold" if self.anew or not self.readings else ""
        before, self.sight = self.sight, None if trouble else reading
        self._log(trouble)
        if trouble:
            if trouble == "error":
                self.errors += 1
                if self.errors >= ERRORS:
                    self.deadline = 0
            if trouble == "left":
                self.front_since = None
            elif not self.readings or self.fresh:
                if (trouble, self.phase) != (self.trouble, "read"):
                    self.trouble, self.phase = trouble, "read"
                    self._update()
            return self._pause(trouble)
        if not agree(before, reading):
            return AGAIN_MS
        if not self.fresh and reading.subtree != self.readings[0].subtree:
            return self._pause(reading.subtree)  # the player looks at another tree meanwhile
        first, news = self.fresh, self.take_reading(reading)
        if news:
            self.idle, self.deadline = 0, time.monotonic() + LOOK_SECONDS
        else:
            self.idle += 1
        self._read_counter(reading, view, first)
        return self._pause("" if news else "same")

    def _pause(self, said):
        """The time to the next picture; longer once picture after picture says the same: each takes the graphics card
        and the processor a moment from the game."""
        self.same = self.same + 1 if said and said == self.said else 0
        self.said = said
        return RETRY_MS if self.same < QUICK_PICTURES else SLOW_MS

    def _missing(self):
        """Whether another picture could still add something."""
        result = self.result
        if self.fresh or result is None or result.unseen:
            return True
        return bool(result.unread) and self.idle < UNREAD_PICTURES

    def take_reading(self, reading, lines=()):
        """Adds what one picture showed; the preview follows. False when it showed nothing new. The pictures before go
        when this one starts anew, shows another tree or contradicts them: the game may show other points by now."""
        anew, self.dropped = self.fresh and self.anew, ""
        if self.readings and reading.subtree != self.readings[0].subtree:
            self.dropped = "other"
        elif not anew and any(contradicts(reading, other) for other in self.readings):
            self.dropped = "changed"
            logging.info("Atlas-Import: Baum anders gesetzt als in den Aufnahmen davor, sie sind verworfen.")
        if anew or self.dropped:
            self.readings, self.fractions, self.result, self.counts = [], [], None, 0
        self.anew = False
        # The list stays the same one: a counter still being read belongs to it.
        self.readings.append(reading)
        self.take_counter(lines, update=False)
        merged, before = self._merged(), self.result
        news = merged != before or self.phase != "done"
        self.fresh, self.trouble = False, ""
        if merged == before:
            self.readings.pop()
        # A scroll changes what is covered, and with it only the hint.
        if news or (merged.hidden, merged.whole) != (before.hidden, before.whole):
            self._show(merged)
        return news

    def _merged(self):
        """The readings as one result. Where the counter shows no more points than were found, none is left for what no
        picture showed: a node under the mouse then needs no other picture."""
        result = merge(self.state.tree, self.readings)
        check = counter_check(result, self.fractions)
        if result.unseen and check is not None and check[0] == "ok":
            result = replace(result, unseen=set(), hidden=set())
        return result

    def _show(self, result):
        state = self.state
        self.result = result
        state.preview = apply_import(state.mine, result)
        state.preview_tree = result.subtree
        state.choose_subtree(result.subtree)
        self.phase = "done"
        self._update()

    def _read_counter(self, reading, view, first=False):
        """The game's counter beside the tree, in a thread: Windows' text recognition takes a while at first. first: of
        this attempt; an earlier one's counter may be out of date."""
        native, look = self.native, self.look
        area = counter_area(self.state.tree, reading, look.width, look.height)
        if self.fractions and not first or area is None or self.counts >= COUNTS:
            return
        self.counts += 1
        self.counting += 1
        scale, number, answer = view[-2] / look.width, self.round, queue.Queue(maxsize=1)
        readings, limit = self.readings, time.monotonic() + COUNT_SECONDS

        def work():
            lines = ()
            try:
                book = native.capture_game_book(view, tuple(round(value * scale) for value in area))
                lines = native.read_game_lines(book) if book is not None else ()
            except Exception:
                logging.exception("Atlas-Import: Zähler nicht gelesen.")
            answer.put(lines)

        def collect():
            if number != self.round or getattr(self.panel, "atlas_import", self) is not self:
                return
            try:
                lines = answer.get_nowait()
            except queue.Empty:
                if time.monotonic() < limit:
                    self.panel.after(POLL_MS, collect)
                    return
                lines = ()
            self.counting -= 1
            if self.readings is readings:  # else the counter of pictures dropped meanwhile
                self.take_counter(lines, replace=first)
                if self.watching and not self._missing():
                    self._cancel_job()
                    self._finish()
                    return
            if not self.watching and not self.counting:
                self._settle()

        Thread(target=work, name="atlas-counter", daemon=True).start()
        self.panel.after(POLL_MS, collect)

    def take_counter(self, lines, update=True, replace=False):
        """Adds the fractions of these lines of the game's text, or puts them in place of the ones before; the card
        shows whether they fit."""
        tree, before = self.state.tree, self.fractions
        found = counters(lines, tree.size(self.readings[0].subtree) if self.readings else 0)
        kept = [] if replace and found else before
        self.fractions = kept + [fraction for fraction in found if fraction not in kept]
        if update and self.fractions != before:
            logging.info("Atlas-Import: Zähler im Spiel %s.", ", ".join(f"{a}/{b}" for a, b in self.fractions))
            self._show(self._merged())

    def _finish(self):
        """No more pictures: all is read, or the time is over."""
        self.watching = False
        if self.fresh:
            # A tree read before this attempt stays; without one the card says what was in the way.
            if self.readings:
                self.phase = "done"
            elif self.trouble or self.look is not None:
                self.phase, self.trouble = "none", self.trouble or "stray"
            else:
                self.phase = "nogame"
        self._log_end("beendet")
        if not self.counting:
            self._settle()
        self._update()

    def _unsolved(self):
        """What was wrong when the attempt ended, "" when nothing was: the reason its last picture is kept for."""
        result = self.result
        if self.fresh:
            return self.trouble or ("stray" if self.look is not None else "")
        check = counter_check(result, self.fractions)
        if check is not None and check[0] == "differs":
            return "differs"
        return "unseen" if result.unseen else "bright" if result.bright else "unread" if result.unread else ""

    def _settle(self, cancelled=False):
        """The attempt is over and its counter read: its last picture stays when something was wrong, else what an
        older attempt kept goes. One that took no picture leaves it as it is."""
        why, note = self._unsolved(), None
        if why:
            look = self.look.to_dict() if self.look is not None else {}
            look.pop("reading", None)
            note = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "game": list(self.size or ()),
                    "pictures": self.pictures, "trouble": why, "cancelled": cancelled, "look": look}
            if not self.fresh:
                result = self.result
                note |= {"counter": self.fractions, "nodes": sorted(result.nodes), "offered": sorted(result.offered),
                         "unseen": sorted(result.unseen), "covered": sorted(result.hidden),
                         "unread": sorted(result.unread)}
        self._end_reader(note, forget=not self.fresh)

    def _log_end(self, how):
        result = self.result
        logging.info("Atlas-Import %s: Schritt %s%s, Bilder %s, %s%s.", how, self.phase,
                     f" ({self.trouble})" if self.trouble else "", self.pictures,
                     f"Teilbaum {result.subtree}, Punkte {result.points}, Wahlen {len(result.choices)}, unlesbar "
                     f"{len(result.unread)}, nicht im Bild {len(result.unseen)}, davon verdeckt {len(result.hidden)}"
                     if result else "kein Baum", f", vorn {self.program}" if self.phase == "nogame" else "")

    def _log(self, trouble):
        """One line whenever a picture says something else than the one before."""
        look = self.look
        key = trouble, look and (look.subtree, look.reading is not None)
        if key == self.logged:
            return
        self.logged = key
        line = f"Atlas-Import: Bild {self.pictures}, Spiel {'x'.join(map(str, self.size or ()))}"
        if look is not None and trouble not in ("empty", "error", "left"):
            line += (f", gelesen {look.width}x{look.height} in {look.seconds} s, Goldringe {look.rings}, Teilbaum "
                     f"{look.subtree or '-'}, Maßstab {look.scale}, Rahmen {look.framed}/{look.room}")
            if look.reading is not None:
                line += (f", Treffer {look.reading.matches}, gesetzt "
                         f"{sum(value[0] for value in look.reading.seen.values())}, frei {len(look.reading.offered)}")
            if look.stray or look.black or look.clipped:
                line += (f", ohne Verbindung {look.stray}, Schwarzwert {look.black}, abgeschnittenes Weiß "
                         f"{look.clipped:.0%}")
        logging.info("%s: %s", line, f"kein Baum ({trouble})" if trouble else "Baum gelesen")

    def take_over(self):
        """The preview becomes the own tree of its sub-tree and what is set in the game there: the planner's next points
        and the Farm start from it (AtlasTreeState.take_read_tree). The page shows it; where the plan of the farm at work
        stays beside it, "Eigene Planung" is on for that."""
        state = self.state
        if state.preview is None:
            return
        self._end_early("beendet")
        key, points = state.preview_tree, state.preview.spent(state.preview_tree)
        if state.take_read_tree(key, state.preview):
            from poe2_atlas_tree_ui import OWN_VIEW
            self.panel._save_preferences(**{OWN_VIEW: True})
        logging.info("Atlas-Import übernommen: Teilbaum %s, Punkte %s.", key, points)
        self.close(update=False)
        self._update(saved=True)

    def _end_early(self, how="abgebrochen"):
        """The player ends the attempt while pictures are taken or the counter is read. It keeps what one that ends by
        itself keeps: who gives up on a tree that is not found needs its picture the most."""
        if self.watching:
            self._log_end(how)
        self.watching = False
        if self.reader is not None:
            self._settle(cancelled=how == "abgebrochen")

    def close(self, update=True):
        self._cancel_job()
        self._end_early()
        self.round += 1
        state = self.state
        state.preview = None
        state.preview_tree = None
        if getattr(self.panel, "atlas_import", None) is self:
            self.panel.atlas_import = None
        if update:
            self._update()

    def _update(self, saved=False):
        page = getattr(self.panel, "atlas_tree_page", None)
        if page is not None and page._alive():
            page._import_changed(saved)

    # What the page shows ----------------------------------------------------------------------------------------
    @property
    def step(self):
        """What the card is about: the page scrolls it into view when this changes."""
        return self.phase, self.trouble

    @property
    def taken(self):
        """The points read that come over: the game allocates only what is connected, so nodes whose way to the start
        no picture showed have to wait for it."""
        preview = self.state.preview
        return len(self.result.nodes & preview.nodes) if self.result is not None and preview is not None else 0

    def _trouble_text(self, language):
        look = self.look
        return text(self.trouble, language, framed=look.framed if look else 0, room=look.room if look else 0)

    def lines(self, language):
        """(text, role) lines for the page's card: "note" for what to check or do, "danger" for a counter that
        differs or a failed attempt, "ok" for the counter's tick."""
        phase = self.phase
        if phase in ("wait", "nogame"):
            return [(text(phase, language), "danger" if phase == "nogame" else "text")]
        if phase == "none":
            return [(self._trouble_text(language), "danger")]
        if phase == "read":
            if not self.trouble:
                return [(text("read", language), "text")]
            return [(self._trouble_text(language), "note"), (text("looking", language), "muted")]
        result, tree = self.result, self.state.tree
        # "Noch eine Aufnahme" without success: why, above what was read before.
        out = [(self._trouble_text(language), "note")] if self.trouble else []
        if self.dropped:
            out.append((text(self.dropped, language), "muted"))
        taken = self.taken
        out.append((text("found" if taken else "counted", language, tree=tree.tree_name(result.subtree, language),
                         points=points_text(result.points, language)), "text"))
        if result.unseen:
            # What lies outside the picture first: a scroll may uncover the rest as well.
            missing, hint = result.unseen - result.hidden, "unseen"
            if not missing:
                missing, hint = result.hidden, "hidden"
            if taken < result.points:
                hint = "cut" if hint == "unseen" else "cut_hidden"
            elif len(missing) == 1:
                hint += "_one"
            out.append((text(hint, language, count=len(missing), taken=taken, points=result.points,
                             clear=text("clear" if result.whole else "clear_scroll", language)), "note"))
            if self.watching:
                out.append((text("looking", language), "muted"))
            elif taken:
                out.append((text("stays", language), "muted"))
        if result.unread:
            names = ", ".join(sorted(tree.name(ident, language) for ident in result.unread))
            key = "unread" if len(result.unread) == 1 else "unread_many"
            out.append((text(key, language, count=len(result.unread), names=names), "note"))
        if result.bright:
            out.append((text("glare", language), "note"))
        check = counter_check(result, self.fractions)
        if check is None:
            if not result.unseen:
                out.append((text("compare", language, points=points_text(result.points, language)), "muted"))
            return out
        kind, (spent, total) = check
        out.append((text(kind, language, spent=spent, total=total, points=result.points,
                         free=points_text(spent - result.points, language)),
                    {"ok": "ok", "free": "text", "shows": "text", "differs": "danger"}[kind]))
        return out

    @staticmethod
    def kept_tip(language):
        """(title, text) of the card's i: which picture stays, where, and until when."""
        return text("title", language), text("kept", language, path=f"{SCAN_FOLDER}/{SAVED[0]}")

    def buttons(self, language):
        """(label, action, primary) for the card's buttons."""
        cancel = (text("cancel", language), self.close, False)
        if self.phase == "done":
            take = [(text("take", language), self.take_over, True)] if self.taken else []
            again = [] if self.watching else [(text("again", language), self.start, not take)]
            return [*take, *again, cancel]
        if self.phase in ("nogame", "none"):
            return [(text("retry", language), self.start, True), cancel]
        return [cancel]
