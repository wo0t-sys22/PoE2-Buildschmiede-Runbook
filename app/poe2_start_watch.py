"""Keeps a start with the campaign view "Intelligent (Modern)" from hanging twice.

On 22.12.2026 its page changed its width without end before the HUD was first shown: the Runbook never opened, and the
saved view brought that back at every start. The page is at rest since, and the player's view survives a restart. Should
the drawing get stuck again, this notes it while it happens, and the next start opens in Intelligent.

The note is written only once the Runbook has not answered for PATIENCE seconds while the page is drawn, and goes as soon
as it does. So a start cut short by the end of the PC, an update or an error elsewhere leaves none. The next start marks
it as used: it stays until the player has read why Intelligent is open, and sends no further start back."""

import json
import logging
from pathlib import Path
from threading import Event, Lock, Thread
from traceback import walk_tb

from poe2_overlay_version import BUILD

NOTE = "modern-start.json"
PATIENCE = 8.0  # seconds; a slow PC that gets there after all takes the note away again
STEP = .25
IDLE_MS = 250
PAGES = {"poe2_campaign_modern", "poe2_campaign_short", "poe2_campaign_art"}


class StartWatch:
    def __init__(self, directory, patience=PATIENCE):
        self.path, self.patience = Path(directory) / NOTE, patience
        self.lock, self.rest = Lock(), None
        self.noted = False

    def _read(self):
        try:
            note = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return note if isinstance(note, dict) else {}

    def stuck_last_time(self):
        """Whether this version's last start got stuck in the page. An update may have mended it: its start tries again."""
        note = self._read()
        return note.get("build") == BUILD and not note.get("used")

    def use(self):
        """This start opens in Intelligent because of the note."""
        self._note(used=True)

    def untold(self):
        """Whether a start opened in Intelligent and the player has not read why."""
        return self._read().get("used") is True

    def forget(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            logging.warning("Startvermerk der Kampagnenansicht bleibt liegen.", exc_info=True)

    def begin(self):
        self.done()
        self.rest = Event()
        Thread(target=self._watch, args=(self.rest,), name="modern-start", daemon=True).start()

    def _stop(self):
        with self.lock:
            if self.rest is not None:
                self.rest.set()
                self.rest = None
            noted, self.noted = self.noted, False
        return noted

    def done(self):
        if self._stop():
            self.forget()

    def until_idle(self, root):
        """Watches until the window loop answers: a page without end never lets it come to its timers."""
        self.begin()
        rest = self.rest
        root.after(IDLE_MS, lambda: self.done() if self.rest is rest else None)

    def __enter__(self):
        self.begin()
        return self

    def __exit__(self, kind, error, trace):
        if error is not None and not isinstance(error, Exception):
            # The player's log-out or the end of the PC (SystemExit): no fault of the page. Had it been stuck before,
            # its note stays.
            self._stop()
            return False
        self.done()
        if error is not None and any(frame.f_globals.get("__name__") in PAGES for frame, _ in walk_tb(trace)):
            self._note()
        return False

    def _watch(self, rest):
        # Counted in steps, not by the clock: a PC that slept meanwhile did not wait for the page.
        for _ in range(round(self.patience / STEP)):
            if rest.wait(STEP):
                return
        with self.lock:
            if rest.is_set():
                return
            self.noted = self._note()
        logging.warning("Der Start mit „Intelligent (Modern)“ antwortet seit %s Sekunden nicht.", round(self.patience))

    def _note(self, **more):
        try:
            self.path.write_text(json.dumps({"build": BUILD, **more}) + "\n", encoding="utf-8")
        except OSError:
            return False
        return True
