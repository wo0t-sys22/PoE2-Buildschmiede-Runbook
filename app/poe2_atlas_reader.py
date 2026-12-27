"""Reads the Atlas tree's pictures (poe2_atlas_import) in a process of its own.

A player's whole PC stuttered while a picture was read: the reading held Python's lock, and the Runbook's mouse hook,
which Windows asks at every move of the mouse, waited for it. The reading therefore runs in a second process below
normal priority: the Runbook itself only hands the picture over and waits. Where that process cannot start, the
reading runs in the thread that asked; it takes about half a second there.

The installed program starts itself with ARGUMENT, handled before poe2_standalone_overlay loads the Runbook; Python
starts this file. Over the pipes go, both ways, a head line of JSON and, to the reader, the picture's pixels.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Timer
import time

ARGUMENT = "--atlas-read"
LIMIT_SECONDS = 20  # a picture not read after this long: the process is ended
SAVED_HEIGHT = 720  # the last attempt's picture is kept at this height: enough to read it again
SAVED = ("letzter-versuch.png", "letzter-versuch.json")  # the last attempt's picture and what was read in it


def command():
    """What starts the reading process."""
    if getattr(sys, "frozen", False):
        return [sys.executable, ARGUMENT]
    return [sys.executable, "-E", "-B", str(Path(__file__).resolve()), ARGUMENT]


def save_attempt(folder, note, picture=None):
    """Keeps an attempt's note and picture in place of the last one's, only on this PC. Without a picture (the game's
    was empty, or the process with it was ended) the older one goes: it does not belong to the note."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    shown, noted = (folder / name for name in SAVED)
    if picture is None:
        shown.unlink(missing_ok=True)
    else:
        from poe2_atlas_import import scaled
        from poe2_hud_stream import png

        small = scaled(picture, SAVED_HEIGHT)
        pixels = bytearray(small.pixels)
        pixels[3::4] = b"\xff" * (len(pixels) // 4)  # Windows leaves the screen's alpha at 0
        shown.write_bytes(png(small.width, small.height, bytes(pixels)))
    noted.write_text(json.dumps(note, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def forget_attempt(folder):
    """The last attempt went well: nothing of an older one stays."""
    for name in SAVED:
        (Path(folder) / name).unlink(missing_ok=True)


class Work:
    """What the reading process does; the Runbook's own thread where there is none."""

    def __init__(self, tree=None):
        self.tree, self.last = tree, None

    def look(self, picture):
        from poe2_atlas_import import look_at
        from poe2_atlas_tree import load_tree

        self.last = picture
        if self.tree is None:
            self.tree = load_tree()
        return look_at(self.tree, picture)

    def save(self, folder, note):
        """Keeps the last picture with the note; False when there was none, then only the note."""
        save_attempt(folder, note, self.last)
        return self.last is not None


def serve(source, target):
    """The reading process: answers each request until the Runbook closes the pipe."""
    from poe2_atlas_import import Picture

    work = Work()
    while head := source.readline():
        request = json.loads(head)
        try:
            if "save" in request:
                answer = {"saved": work.save(request["save"], request["note"])}
            else:
                size = request["size"]
                pixels = source.read(size)
                if len(pixels) != size:
                    return
                answer = work.look(Picture(request["width"], request["height"], pixels, request["channels"])).to_dict()
        except Exception as error:
            answer = {"error": f"{type(error).__name__}: {error}"}
        target.write(json.dumps(answer).encode("utf-8") + b"\n")
        target.flush()


def main():
    """The process itself: 0 when the Runbook is done with it, 1 when it could not work. No window, no traceback."""
    try:
        if os.name != "nt":
            os.nice(10)
        with open(0, "rb", closefd=False) as source, open(1, "wb", closefd=False) as target:
            serve(source, target)
        return 0
    except Exception:
        return 1


class Reader:
    """The Runbook's side: one reading process from the first picture until close(). Its calls wait, so they belong
    into a thread."""

    def __init__(self, tree=None, start=None):
        self.start_command = start or command
        self.process = None
        self.own = Work(tree)  # reads in this thread when no process can
        self.alone = False
        self.closed = False
        self.lock = Lock()

    def warm(self):
        """Starts the process ahead of the first picture."""
        with self.lock:
            self._running()

    def _running(self):
        if self.closed or self.alone:
            return None
        if self.process is None or self.process.poll() is not None:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            try:
                self.process = subprocess.Popen(self.start_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                stderr=subprocess.DEVNULL, creationflags=flags)
            except OSError as error:
                logging.warning("Atlas-Import: kein eigener Prozess, gelesen wird im Runbook. %s", error)
                self.alone = True
                return None
        return self.process

    def _ask(self, request, pixels=b""):
        """The process's answer; None when there is no process or it did not answer."""
        process = self._running()
        if process is None:
            return None
        late = Timer(LIMIT_SECONDS, process.kill)
        late.daemon = True
        late.start()
        started = time.monotonic()
        try:
            process.stdin.write(json.dumps(request).encode("utf-8") + b"\n")
            process.stdin.write(pixels)
            process.stdin.flush()
            line = process.stdout.readline()
            answer = json.loads(line) if line.endswith(b"\n") else None
        except (OSError, ValueError):
            answer = None
        finally:
            late.cancel()
        if answer is not None:
            return answer
        if self.closed:
            return None
        self._end(kill=True)
        if time.monotonic() - started >= LIMIT_SECONDS - 1:
            raise TimeoutError(f"Bild nach {LIMIT_SECONDS} s nicht gelesen.")
        logging.warning("Atlas-Import: Der eigene Prozess antwortet nicht, gelesen wird im Runbook.")
        self.alone = True
        return None

    def look(self, picture):
        """The Look at a picture, None after close()."""
        from poe2_atlas_import import Look

        with self.lock:
            answer = self._ask({"width": picture.width, "height": picture.height, "channels": picture.channels,
                                "size": len(picture.pixels)}, picture.pixels)
            if answer is None:
                return None if self.closed else self.own.look(picture)
            if "error" in answer:
                raise RuntimeError(answer["error"])
            return Look.from_dict(answer)

    def save(self, folder, note):
        """Keeps the note and the last picture in the folder; False when there was no picture."""
        with self.lock:
            answer = self._ask({"save": str(folder), "note": note})
            if answer is None:
                return not self.closed and self.own.save(folder, note)
            if "error" in answer:
                raise RuntimeError(answer["error"])
            return answer["saved"]

    def _end(self, kill=False):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        if kill:
            process.kill()
        # The process ends by itself once its pipe is closed; a picture it still reads is not waited for.
        try:
            process.wait(5 if kill else .2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()

    def close(self):
        """Ends the process; a call that waits for it returns None."""
        self.closed = True
        process = self.process
        if process is not None and self.lock.locked():
            process.kill()  # a thread waits for its answer
        with self.lock:
            self._end()


if __name__ == "__main__":
    raise SystemExit(main() if sys.argv[1:] == [ARGUMENT] else 2)
