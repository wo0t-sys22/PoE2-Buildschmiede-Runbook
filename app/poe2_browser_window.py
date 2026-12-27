"""The item filter's window: a small browser with FilterBlade's own page (Fabi, 27.12.2026). The key Alt+F and the tile
"Itemfilter" open it as a page of the HUD, without a frame (poe2_browser_page), or where that cannot be as a window at the
HUD's place. A button makes it as large as a browser's window and back.

It runs in a process of its own, as the engine (WebView2, plattform/webview2) does: nothing of it weighs on the Runbook
while it is closed, and nothing of a page reaches the Runbook. The installed program starts itself with ARGUMENT, handled
before poe2_standalone_overlay loads the Runbook; Python starts this file. The Runbook says "show" or "dock" over a
pipe and hears back over another, and the window goes with the Runbook, so an update finds no file in use. Where Windows has no such engine, and on
Linux, the page opens in the player's own browser.
"""

from __future__ import annotations

import argparse
from functools import partial
import json
import logging
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Thread, Timer
import tkinter as tk
from urllib.parse import urlsplit
import webbrowser

HERE = Path(__file__).resolve().parent
ARGUMENT = "--browser"
LANGUAGES = "de", "hybrid", "en"
GROUND, FIELD, FIELD_LIT, TEXT, QUIET = "#111214", "#25282d", "#30343a", "#f0ede7", "#b9b2a5"
WARNING = "#f0a79b"
PAGE = "https://www.filterblade.xyz/?game=Poe2"
WORDS = {
    "title": ("Itemfilter (FilterBlade)", "Itemfilter (FilterBlade)", "Item filter (FilterBlade)"),
    "loading": ("Seite wird geladen …", "Seite wird geladen …", "Loading the page …"),
    "gone": ("Die Seite ist abgestürzt. Der Knopf „Neu laden“ öffnet sie wieder.",
             "Die Seite ist abgestürzt. Der Knopf „Neu laden“ öffnet sie wieder.",
             "The page has crashed. The button “Reload” opens it again."),
    "open": ("Nicht verschlüsselt: {}", "Nicht verschlüsselt: {}", "Not encrypted: {}"),
    "back": ("Zurück", "Zurück", "Back"), "reload": ("Neu laden", "Neu laden", "Reload"),
    "large": ("Großes Fenster", "Großes Fenster", "Large window"),
    "small": ("Zurück zur Größe des HUDs", "Zurück zur Größe des HUDs", "Back to the size of the HUD"),
}
# A link that wants a window of its own stays in this one when it leads to these pages (FilterBlade's login goes to
# pathofexile.com and back); any other opens in the player's own browser.
INSIDE = "filterblade.xyz", "pathofexile.com"
FIRST, LEAST = (432, 600), (360, 380)  # logical pixels
STATE = "browser-window.json"


def split(address):
    try:
        return urlsplit(address)
    except ValueError:  # "https://["
        return urlsplit("")


def inside(address):
    parts = split(address)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == name or host.endswith("." + name) for name in INSIDE)


def shown(address, warning="{}"):
    """The address line: the host one is on, with a warning where the way to it is not encrypted."""
    parts = split(address)
    host = parts.hostname or ""
    return host if parts.scheme == "https" or not host else warning.format(host)


def _saved(file):
    try:
        saved = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def hud_rect(folder):
    """Where the Runbook's HUD stood last, None when unknown."""
    try:
        saved = _saved(folder / "poe2_overlay_window.json")
        return tuple(int(saved[key]) for key in ("width", "height", "x", "y"))
    except (ValueError, KeyError, TypeError):
        return None


def saved_places(folder):
    """{"small": (width, height, x, y), "large": …} as the player left the window, without what is no place."""
    places = {}
    for name, rect in _saved(folder / STATE).items():
        if name in ("small", "large") and isinstance(rect, list) and len(rect) == 4 \
                and all(isinstance(value, int) for value in rect):
            places[name] = tuple(rect)
    return places


# The Runbook's side ---------------------------------------------------------------------------------------------------

def command(folder, language, docked=False):
    """What starts the window's process; docked: it waits unseen for its place in the HUD."""
    started = ([sys.executable] if getattr(sys, "frozen", False)
               else [sys.executable, "-E", "-B", str(Path(__file__).resolve())])
    return [*started, ARGUMENT, "--data", str(folder), "--language", language,
            *(["--docked"] if docked else [])]


class Browser:
    """The Runbook's side of the window: at most one process, from the first show() or toggle() until its window or the
    Runbook closes."""

    def __init__(self, folder, native=None):
        self.folder, self.native, self.process = Path(folder), native, None
        self.said = SimpleQueue()  # the window's lines

    def running(self):
        return self.process is not None and self.process.poll() is None

    def show(self, language):
        self._say("show", language)

    def toggle(self, language):
        """The key: opens the window, and puts it away while it is in front."""
        self._say("toggle", language)

    def dock(self, language, spot):
        """The window without its frame at spot (x, y, width, height); it answers "docked <its handle>"."""
        self._say("dock", language, *spot)

    def small(self, language):
        """The answer to "small" where the HUD has no place for it: a window of its own again."""
        self._tell("small", language)

    def away(self, language):
        self._tell("away", language)

    def heard(self):
        """The window's lines since the last call, each split into its words."""
        lines = []
        while True:
            try:
                lines.append(self.said.get_nowait().split())
            except Empty:
                return [line for line in lines if line]

    def _say(self, word, language, *values):
        if sys.platform != "win32":
            webbrowser.open(PAGE)
            return
        if self._tell(word, language, *values):
            return
        try:
            self.process = subprocess.Popen(command(self.folder, language, word == "dock"), stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
            self.said = SimpleQueue()  # nothing of a window before it
            Thread(target=read_lines, args=(self.process.stdout.fileno(), self.said.put), daemon=True).start()
        except OSError:
            logging.exception("Itemfilter: Das Fenster startet nicht.")
            webbrowser.open(PAGE)
            return
        # While it is in front the Runbook's keys and windows stay, as over the Runbook's own windows.
        if self.native is not None:
            self.native.companion_pids = frozenset((self.process.pid,))
        if word == "dock":
            self._tell(word, language, *values)

    def _tell(self, *words):
        """A line for the window that runs; False when none does."""
        if not self.running():
            return False
        try:
            allow_front(self.process.pid)
            self.process.stdin.write((" ".join(map(str, words)) + "\n").encode())
            self.process.stdin.flush()
            return True
        except OSError:  # it closes just now
            self.close()
            return False

    def close(self):
        """Its pipe closes, so it goes by itself; one that hangs is ended."""
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            process.kill()


def read_lines(source, work):
    """work(line) for each line of a pipe until it ends. Read without Python's buffers: their lock, held by a waiting
    thread, would crash the process at its end."""
    rest = b""
    while True:
        try:
            read = os.read(source, 4096)
        except OSError:
            read = b""
        if not read:
            return
        *lines, rest = (rest + read).split(b"\n")
        for line in lines:
            work(line.decode("ascii", "replace"))


def allow_front(pid):
    """Lets the process bring its window forward: Windows gives that right to the program in front only."""
    import ctypes
    ctypes.windll.user32.AllowSetForegroundWindow(pid)


# The window's own process ---------------------------------------------------------------------------------------------

def dark_caption(window):
    """The title bar in the window's own colour (Windows 11; older ones keep theirs)."""
    import ctypes
    handle = ctypes.windll.user32.GetAncestor(window.winfo_id(), 2)
    for attribute, value in ((20, 1), (35, 0x141211), (36, 0xE7EDF0)):  # dark, caption, text; colours as BGR
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(ctypes.c_int(value)), 4)


def work_area(x, y, near=True):
    """(left, top, right, bottom) without the taskbar of the monitor at x, y; None for a place on none unless `near`."""
    import ctypes
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("whole", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    find, read = ctypes.windll.user32.MonitorFromPoint, ctypes.windll.user32.GetMonitorInfoW
    find.argtypes, find.restype = (w.POINT, w.DWORD), w.HMONITOR
    read.argtypes = w.HMONITOR, ctypes.POINTER(Info)
    monitor, info = find(w.POINT(x, y), 2 if near else 0), Info(size=ctypes.sizeof(Info))
    if not monitor or not read(monitor, ctypes.byref(info)):
        return None
    return info.work.left, info.work.top, info.work.right, info.work.bottom


def frame_of(window):
    """The handle of the window itself, around Tk's own."""
    import ctypes
    find = ctypes.windll.user32.GetAncestor
    find.argtypes, find.restype = (ctypes.c_void_p, ctypes.c_uint), ctypes.c_void_p
    return find(window.winfo_id(), 2)


def in_front():
    """Whether a window of this process has the keyboard."""
    import ctypes
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(ctypes.windll.user32.GetForegroundWindow()),
                                                  ctypes.byref(pid))
    return pid.value == os.getpid()


class Pill(tk.Label):
    """A round button with a sign."""

    def __init__(self, parent, work, sign, size, hint):
        super().__init__(parent, bg=GROUND, bd=0, cursor="hand2")
        self.sign, self.size, self.lit = sign, size, False
        self.bind("<ButtonRelease-1>", lambda _event: work())
        self.bind("<Enter>", lambda _event: (self.paint(lit=True), hint(True)))
        self.bind("<Leave>", lambda _event: (self.paint(lit=False), hint(False)))
        self.paint()

    def paint(self, lit=None, sign=None):
        from poe2_mod_icons import sign_icon
        from poe2_round_art import pill_image

        self.lit = self.lit if lit is None else lit
        self.sign = sign or self.sign
        mark = sign_icon(self, self.sign, round(self.size * .5), TEXT)
        offset = (self.size - mark.width()) // 2
        self.picture = picture = tk.PhotoImage(master=self, width=self.size, height=self.size)
        picture.tk.call(picture, "copy", pill_image(self, self.size, self.size, FIELD_LIT if self.lit else FIELD))
        picture.tk.call(picture, "copy", mark, "-to", offset, offset, "-compositingrule", "overlay")
        self.configure(image=picture)


class BrowserWindow:
    """The window. Its page stays as it is while it is put away or changes its size: a filter one is just changing must
    not load anew."""

    def __init__(self, folder, loader, language="de", docked=False, answer=None):
        self.folder, self.loader = folder, loader
        self.language = LANGUAGES.index(language)
        self.events, self.view, self.ready, self.at = SimpleQueue(), None, False, ""  # at: the page's address
        self.large = self.closed = False
        # docked: a page of the HUD, without a frame. answer: a line for the Runbook, which says where the way back from
        # the large window leads; None without a Runbook.
        self.docked, self.answer = False, answer
        self.root = root = tk.Tk()
        self.scale = root.winfo_fpixels("1i") / 96
        px = self.px
        root.withdraw()
        root.title(f"{self.word('title')} · Buildschmiede Runbook")
        root.configure(bg=GROUND)
        root.iconbitmap(str(HERE / "runbook.ico"))
        root.minsize(*map(px, LEAST))
        self.places = self.first_places()
        bar = tk.Frame(root, bg=GROUND)
        bar.pack(fill="x", padx=px(7), pady=px(5))
        size = px(30)

        def button(sign, word, work, **packing):
            pill = Pill(bar, work, sign, size, lambda on: self.say(word() if on else None))
            pill.pack(**packing)
            return pill
        button("back", lambda: self.word("back"), self.back, side="left")
        button("refresh", lambda: self.word("reload"), self.reload, side="left", padx=px(4))
        self.sizer = button("expand", lambda: self.word("small" if self.large else "large"), self.resize, side="right")
        # Always the address one is really on: a player logs in here with the account of the game. Too long a one loses
        # its beginning, never the end that says whose page it is.
        self.address = tk.Label(bar, bg=GROUND, fg=QUIET, font=("Segoe UI", 11), anchor="e")
        self.address.pack(side="left", padx=px(6))
        self.stage = tk.Frame(root, bg=GROUND)
        self.stage.pack(fill="both", expand=True)
        self.note = tk.Label(self.stage, bg=GROUND, fg=QUIET, font=("Segoe UI", 11), wraplength=px(300))
        if not docked:
            self.stand()
            root.deiconify()
        root.update()
        if not docked:
            dark_caption(root)
        self.stage.bind("<Configure>", lambda _event: self.fit())
        root.bind("<Configure>", lambda _event: self.moved(), add="+")
        root.bind("<Unmap>", lambda event: self.rest(event, True), add="+")
        root.bind("<Map>", lambda event: self.rest(event, False), add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.protocol("WM_SAVE_YOURSELF", self.close)  # the setup or Windows asks all programs to end
        self.open()
        self.job = root.after(1, self.tick)

    def px(self, value):
        return round(value * self.scale)

    def word(self, key):
        return WORDS[key][self.language]

    # Its place --------------------------------------------------------------------------------------------------------

    def first_places(self):
        """Where the player left it, else over the HUD; the large one in the middle of the same monitor."""
        places = {name: rect for name, rect in saved_places(self.folder).items()
                  if rect[0] >= 200 and rect[1] >= 200 and work_area(rect[2] + rect[0] // 2, rect[3] + 10, near=False)}
        if "small" not in places:
            width, height, x, y = hud_rect(self.folder) or (*map(self.px, FIRST), 40, 80)
            left, top, right, bottom = work_area(x + 20, y + 20) or (0, 0, 1920, 1040)
            width = min(max(width, self.px(LEAST[0])), right - left)
            height = min(max(height, self.px(FIRST[1])), bottom - top - self.px(40))
            places["small"] = (width, height, min(max(x, left), right - width),
                               min(max(y, top), bottom - height - self.px(40)))
        if "large" not in places:
            width, _height, x, y = places["small"]
            left, top, right, bottom = work_area(x + width // 2, y + 10) or (0, 0, 1920, 1040)
            wide, high = min(self.px(1400), round((right - left) * .9)), round((bottom - top) * .88)
            places["large"] = wide, high, left + (right - left - wide) // 2, top + (bottom - top - high) // 3
        return places

    def stand(self):
        # Small it stands beside the game like the HUD; large it is a window like any other. Tk drops a new place that
        # comes just before this change.
        self.root.attributes("-topmost", not self.large)
        self.root.update_idletasks()
        width, height, x, y = self.places["large" if self.large else "small"]
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def keep(self):
        if self.root.state() == "normal" and not self.docked:
            size, x, y = self.root.geometry().replace("+-", "+~").split("+")
            self.places["large" if self.large else "small"] = (
                *map(int, size.split("x")), int(x.replace("~", "-")), int(y.replace("~", "-")))

    def dock(self, x, y, width, height):
        """As a page of the HUD. From here on the Runbook moves it (BrowserPage.sync) and keeps it below the HUD."""
        if not self.docked:
            if self.root.state() == "zoomed":
                self.root.state("normal")
            self.keep()
            self.root.withdraw()
            self.docked, self.large = True, False
            self.sizer.paint(sign="expand")
            self.root.minsize(1, 1)
            self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)  # as the HUD; the Runbook lays it directly below that
        self.root.update_idletasks()
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.deiconify()  # without a frame it takes no keyboard from the game
        self.root.update_idletasks()
        self.answer(f"docked {frame_of(self.root)}")

    def undock(self):
        """Its own window again, not shown yet."""
        if self.docked:
            self.root.withdraw()
            self.docked = False
            self.root.overrideredirect(False)
            self.root.minsize(*map(self.px, LEAST))
            self.stand()
            self.root.deiconify()
            self.root.update_idletasks()
            dark_caption(self.root)

    def resize(self):
        """The button."""
        if self.answer is not None:
            self.answer("small" if self.large else "large")
            if self.large:
                return  # the HUD takes it back, or says "small"
        self.change()

    def change(self):
        """Large, or small again."""
        docked = self.docked
        if self.root.state() == "zoomed":
            self.root.state("normal")
        else:
            self.keep()
        self.large = not self.large
        if docked:
            self.undock()
        self.stand()
        self.sizer.paint(sign="contract" if self.large else "expand")
        self.say(None)
        self.front()

    def rest(self, event, resting):
        """Put away or minimised, the page does not work on beside the game (pictures, timers)."""
        if self.ready and event.widget is self.root:
            self.view.show(not resting)

    def front(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # What happens -----------------------------------------------------------------------------------------------------

    def tick(self):
        # The browser's answers only queue: Tk is never called from inside one. One that fails stops neither the others
        # nor the address line.
        while not self.closed:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            try:
                getattr(self, "on_" + kind)(value)
            except Exception:
                logging.exception("Browser: %s", kind)
        if not self.closed:
            self.job = self.root.after(40, self.tick)

    def on_said(self, line):
        """A line of the Runbook's."""
        word, language, *values = line.split()
        self.language = LANGUAGES.index(language)
        if word == "away":
            if self.docked:
                self.root.withdraw()
            return
        if word == "dock":
            self.dock(*map(int, values))
        elif word == "toggle" and not self.docked and self.root.state() in ("normal", "zoomed") and (
                in_front() or not self.large):
            self.keep()
            self.root.withdraw()
            return
        else:
            if word == "small" and self.large:
                self.change()
            self.undock()
            self.front()
        if self.view is None:
            self.open()

    def on_ended(self, _value):
        self.close()

    def on_ready(self, _value):
        self.ready = True
        self.fit()
        self.view.show(self.root.state() in ("normal", "zoomed"))
        self.view.go(PAGE)

    def on_failed(self, value):
        """No engine: the page opens in the player's own browser instead, without an empty window beside it."""
        logging.warning("Browser startet nicht: %s", value)
        webbrowser.open(PAGE)
        self.close()

    def on_gone(self, _value):
        """The engine's process ended: the page's place says how to get it back."""
        view, self.view, self.ready, self.at = self.view, None, False, ""
        if view is not None:
            try:
                view.close()
            except OSError:
                pass  # there is nothing left to close
        self.say(None)
        self.tell("gone")

    def on_address(self, value):
        self.at = value
        self.say(None)

    def on_loaded(self, value):
        self.loaded = value
        self.tell(None)

    def on_loading(self, _value):
        pass

    def on_outside(self, value):
        if inside(value):
            self.view.go(value)
        elif split(value).scheme in ("http", "https"):
            webbrowser.open(value)

    def say(self, words):
        """The line above the page: the address, or what the button under the mouse does."""
        # Followed links stay in the window (a login may lead over another site): a page that is none of ours stands out.
        strange = not words and split(self.at).scheme in ("http", "https") and not inside(self.at)
        self.address.configure(text=words or shown(self.at, self.word("open")) or " ", fg=WARNING if strange else QUIET)

    def tell(self, key):
        """The words in the page's place, while it has nothing to show. They may never lie over the page."""
        if key is None:
            self.note.place_forget()
        else:
            self.note.configure(text=self.word(key))
            self.note.place(relx=.5, rely=.4, anchor="center")

    # What one does ----------------------------------------------------------------------------------------------------

    def open(self):
        from plattform.webview2 import WebView

        self.tell("loading")
        try:
            self.view = WebView(self.stage.winfo_id(), self.folder / "browser", self.loader,
                                lambda kind, value: self.events.put((kind, value)))
        except OSError as error:
            self.events.put(("failed", str(error)))

    def back(self):
        if self.ready:
            self.view.back()

    def reload(self):
        if self.ready:
            self.view.reload()
        elif self.view is None:
            self.open()

    def fit(self):
        if self.ready:
            self.view.resize(self.stage.winfo_width(), self.stage.winfo_height())

    def moved(self):
        if self.ready:
            self.view.moved()

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.job is not None:
            self.root.after_cancel(self.job)
        try:
            self.keep()
            (self.folder / STATE).write_text(json.dumps(self.places), encoding="utf-8")
        except (OSError, ValueError, tk.TclError):
            logging.warning("Browser: Platz nicht gespeichert.", exc_info=True)
        if self.view is not None:
            try:
                self.view.close()
            except OSError:
                logging.warning("Browser: Seite nicht geschlossen.", exc_info=True)
        self.root.destroy()


def listen(events, wake):
    """The Runbook's lines, in a thread. Its pipe ends with the Runbook."""
    def put(*event):
        events.put(event)
        wake()
        again = Timer(.06, wake)  # the first may come before Tk's next look at the queue is due
        again.daemon = True
        again.start()

    read_lines(0, lambda line: put("said", line))
    put("ended", None)


def answer(line):
    try:
        os.write(1, f"{line}\n".encode())
    except OSError:
        pass  # the Runbook closes just now


def main(arguments):
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--language", choices=LANGUAGES, default="de")
    parser.add_argument("--alone", action="store_true", help="without the Runbook")
    parser.add_argument("--docked", action="store_true", help="unseen until the Runbook gives it a place in the HUD")
    options = parser.parse_args(arguments)
    import ctypes

    from plattform import register_bundled_fonts

    options.data.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=options.data / "browser.log", filemode="w", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        register_bundled_fonts(HERE / "fonts")
        window = BrowserWindow(options.data, HERE / "plattform" / "WebView2Loader.dll", options.language,
                               options.docked, None if options.alone else answer)
        if not options.alone:
            # Beside the browser Tk can sleep past its own timer while the window is hidden, until any message comes.
            wake = partial(ctypes.windll.user32.PostThreadMessageW, ctypes.windll.kernel32.GetCurrentThreadId(), 0, 0, 0)
            Thread(target=listen, args=(window.events, wake), daemon=True).start()
        window.root.mainloop()
        return 0
    except Exception:
        logging.exception("Browser: Fenster startet nicht.")
        webbrowser.open(PAGE)
        return 1


def run(arguments):
    """The whole process. It ends at once: the thread that waits for the Runbook's next line cannot be woken."""
    result = main(arguments)
    logging.shutdown()
    os._exit(result)


if __name__ == "__main__":
    run([value for value in sys.argv[1:] if value != ARGUMENT])
