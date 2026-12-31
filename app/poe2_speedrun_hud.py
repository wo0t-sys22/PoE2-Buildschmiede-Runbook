"""Compact, independently positioned speedrun timer for the in-game HUD."""

import logging
from pathlib import Path
import time
import tkinter as tk

from poe2_overlay_controls import ClickTargets, InputRegion, RoundButton, round_off
from poe2_overlay_theme_art import mix_color, status_color
from poe2_overlay_version import APP_NAME
from poe2_round_art import as_font, disc_icon, photo_disc, smooth_edges


SEGMENT_LABELS = {
    "act1": ("Akt 1", "Act 1"),
    "act2": ("Akt 2", "Act 2"),
    "act3": ("Akt 3", "Act 3"),
    "act4": ("Akt 4", "Act 4"),
    "act5": ("Akt 5", "Act 5"),
    "act6": ("Akt 6", "Act 6"),
}
# A loading screen of the game from each act (Fabi, 25.12.2026: the timer was a bare table).
ACT_ART = {"act1": "forestcamploadingscreen", "act2": "caravanlandscape", "act3": "act3forestexpedition",
           "act4": "act4trade", "act5": "plaza", "act6": "cocoon"}
PICTURE, SIGN = 26, 24
TICK_MS = 33  # two decimals that run, not jump
SLIP = 4  # px
HOVER_MS = 120  # how often the compact timer looks for the pointer
# LiveSplit's colours: ahead of the best run, behind it.
AHEAD, BEHIND = ("#35d35f", "#a0ee7d"), ("#ff5a52", "#ff615b")  # (colour, its name for the red-green aid)
STATUS_LABELS = {
    "ready": ("Bereit", "Ready"),
    "running": ("Läuft", "Running"),
    "paused": ("Pausiert", "Paused"),
    "finished": ("Beendet", "Finished"),
}


def hundredths(seconds):
    return int(round(max(0, seconds) * 100, 3))  # 26.61 * 100 is 2660.9999…


def duration(seconds, *, exact=False):
    if seconds is None:
        return "–"
    ticks = hundredths(seconds)
    hours, rest = divmod(ticks // 100, 3600)
    minutes, seconds = divmod(rest, 60)
    text = f"{minutes:02d}:{seconds:02d}"
    if hours:
        text = f"{hours}:{text}"
    return f"{text}.{ticks % 100:02d}" if exact else text


def split_time(seconds):
    """(time, decimals) as LiveSplit writes them: 26 .61, 1:23 .45, 1:02:03 .45."""
    ticks = hundredths(seconds)
    hours, rest = divmod(ticks // 100, 3600)
    minutes, seconds = divmod(rest, 60)
    text = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}" if minutes else str(seconds)
    return text, f".{ticks % 100:02d}"


def set_text(label, text):
    if label.cget("text") != text:
        label.configure(text=text)


class TimerPosition:
    """Mouse gestures and persisted coordinates independent of the campaign HUD."""

    def __init__(self, hud):
        self.hud = hud
        self.drag = None
        self.moved = False
        self.location = None  # where the window stands
        self.home = None  # where the player put it: at the edge of the screen the large view stands further in

    def restore(self):
        window = self.hud.window
        saved = self.hud.app.prefs.get("speedrun_position")
        if isinstance(saved, list) and len(saved) == 2 and all(type(value) is int for value in saved):
            self.home = tuple(saved)
            self.settle()
            return
        guide = self.hud.app.current.layout
        width = window.winfo_reqwidth()
        left, _, right, _ = guide._work_area(guide.x, guide.y, guide.width, guide.height)
        x = guide.x + guide.width + 12
        if x + width > right and guide.x - width - 12 >= left:
            x = guide.x - width - 12
        self.home = x, guide.y
        self.settle()

    def settle(self):
        """Back to the player's place in the size the window has now. What a long run adds goes to the left."""
        x, y = self.home
        # The monitor is the one of the player's place: the large view may lie mostly on the next one.
        self.place(x - self.hud.extra_width, y, on=(x, y, x + 60, y + 40))

    def place(self, x, y, *, on=None):
        window = self.hud.window
        native = self.hud.app.native
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        rect = (x, y, x + width, y + height)
        work = native.work_area(rect=on or rect) if native else None
        left, top, right, bottom = work or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        x = max(left, min(x, right - width))
        y = max(top, min(y, bottom - height))
        self.location = (x, y)
        if native and window.winfo_ismapped():
            native.place(native.hwnd(window), x, y, width, height)
        else:
            window.geometry(f"+{x}+{y}")
        if self.hud.click_targets:
            self.hud.click_targets.schedule()

    def begin(self, event):
        self.drag = (event.x_root - self.hud.window.winfo_rootx(), event.y_root - self.hud.window.winfo_rooty())
        self.moved = False

    def move(self, event):
        if not self.drag:
            return
        x, y = event.x_root - self.drag[0], event.y_root - self.drag[1]
        window = self.hud.window
        # A hand slips a little in a click; that is no new place.
        self.moved = self.moved or max(abs(x - window.winfo_rootx()), abs(y - window.winfo_rooty())) > SLIP
        if self.moved:
            self.place(x, y)
            self.home = self.location[0] + self.hud.extra_width, self.location[1]

    def finish(self):
        if self.drag and self.moved:
            try:
                self.hud.app.save_preferences(speedrun_position=list(self.home))
            except OSError:
                logging.exception("Position des Speedrun-Timers konnte nicht gespeichert werden.")
        self.drag = None


class CompactTimer(tk.Canvas):
    """Only the running digits, as LiveSplit shows them (a player's wish, 30.12.2026): for streams and small screens.

    Every digit has a cell of its own, counted from the right, so nothing moves while the time runs. Under the pointer
    start, reset, the large view and close lie over the hours and minutes; the window keeps its size."""

    ROOM = len("0:00:00")

    def __init__(self, hud):
        super().__init__(hud.shell, bd=0, highlightthickness=0)
        self.hud = hud
        self.cells = {}  # (part, place from the right) -> [item, text]
        self.room = self.ROOM
        self.color = self.fonts = self.seconds_left = None
        self.strip = tk.Frame(self)
        commands = (lambda: hud.app.control_timer("toggle"), lambda: hud.app.control_timer("reset"),
                    lambda: hud.app.set_speedrun_compact(False), lambda: hud.app.set_speedrun_details(False))
        self.toggle_button, self.reset_button, self.expand_button, self.close_button = self.buttons = tuple(
            tk.Button(self.strip, command=command) for command in commands)
        for button in self.buttons:
            button.pack(side="left", padx=(0, 4))

    @property
    def extra_width(self):
        """What a run of ten hours and more adds."""
        return (self.room - self.ROOM) * self.widths[0]["0"]

    def style(self, theme, family):
        self.configure(bg=theme.panel)
        self.strip.configure(bg=theme.panel)
        self.theme = theme
        self.fonts = tuple(as_font(self, (family, size, "bold")) for size in (34, 22))
        self.widths = tuple({sign: font.measure(sign) for sign in ":."}
                            | {"0": max(font.measure(digit) for digit in "0123456789")} for font in self.fonts)
        self.lay_out()

    def lay_out(self):
        self.delete("all")
        self.cells.clear()
        big, small = self.fonts
        # The digits alone set the height: a font's line has room for umlauts and descenders as well.
        self.base = round(big.metrics("ascent") * .74) + 2
        pattern = ("0:00:00".rjust(self.room, "0"), ".00")
        widths = [sum(self.widths[part][sign] for sign in text) for part, text in enumerate(pattern)]
        right = sum(widths) + 1
        self.configure(width=right, height=self.base + 3)
        self.places = {}
        for part in (1, 0):
            for place, sign in enumerate(reversed(pattern[part])):
                width = self.widths[part][sign]
                self.places[part, place] = right - width / 2
                right -= width
                if (part, place) == (0, 1):
                    self.seconds_left = round(right)

    def show(self, seconds, color):
        parts = split_time(seconds)
        if (room := max(self.ROOM, len(parts[0]))) != self.room:
            self.room = room
            self.lay_out()
            self.hud.fit()
        if color != self.color:
            self.color = color
            self.itemconfigure("all", fill=color)
        seen = set()
        for part, text in enumerate(parts):
            for place, sign in enumerate(reversed(text)):
                seen.add((part, place))
                cell = self.cells.get((part, place))
                if cell is None:
                    font = self.fonts[part]
                    item = self.create_text(self.places[part, place], self.base - font.metrics("ascent"), text=sign,
                                            font=font, fill=color, anchor="n")
                    self.cells[part, place] = [item, sign]
                elif cell[1] != sign:
                    self.itemconfigure(cell[0], text=sign)
                    cell[1] = sign
        for key in self.cells.keys() - seen:  # a reset run is short again
            self.delete(self.cells.pop(key)[0])

    def controls(self, status):
        """The strip's pictures for this state of the run."""
        theme = self.theme
        size = max(16, min(round(26 * self.winfo_fpixels("1i") / 96), (self.seconds_left - 16) // 4))
        main = theme.primary_color
        signs = (("pause" if status == "running" else "play", main, mix_color(main, "#000000", .8)),
                 ("undo", theme.button_color, theme.text), ("expand", theme.button_color, theme.text),
                 ("close", theme.button_color, theme.text))
        with smooth_edges():
            for button, (sign, ground, ink) in zip(self.buttons, signs):
                button.image = disc_icon(button, size, glyph=sign, color=ink, ground=ground, fill_share=.8)
                button.configure(image=button.image, bg=theme.panel, activebackground=theme.panel, bd=0, padx=0, pady=0,
                                 highlightthickness=0, relief="flat", overrelief="flat", cursor="hand2")

    def hover(self, inside):
        if inside == bool(self.strip.winfo_manager()):
            return
        if inside:
            self.strip.place(x=0, y=0, width=self.seconds_left, relheight=1)
        else:
            self.strip.place_forget()
        if self.hud.click_targets:
            self.hud.click_targets.schedule()


class SpeedrunHUD:
    """A top-level that shares the guide's opacity and input routing."""

    def __init__(self, app):
        self.app = app
        self.hud_bg = app.current.hud_bg
        self.window = tk.Toplevel(app.root, bg=self.hud_bg)
        self.window.withdraw()
        self.window.title(f"Speedrun Timer – {APP_NAME}")  # how OBS's window capture finds it again
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.protocol("WM_DELETE_WINDOW", lambda: app.set_speedrun_details(False))
        self.window.bind("<Escape>", lambda _: app.set_speedrun_details(False))
        self.shell = round_off(tk.Frame(self.window, padx=14, pady=12, highlightthickness=0), 16)
        self.shell.pack(fill="both", expand=True)
        self.full = tk.Frame(self.shell)
        self.full.pack(fill="both", expand=True)
        self.compact = CompactTimer(self)
        self.is_compact = False
        self.top = tk.Frame(self.full)
        self.top.pack(fill="x")
        self.title = tk.Label(self.top, text="Speedrun Timer", anchor="w")
        self.title.pack(side="left", fill="x", expand=True)
        self.close_button = tk.Button(self.top, command=lambda: app.set_speedrun_details(False))
        self.close_button.pack(side="right")
        self.help_button = tk.Button(self.top, command=self._show_help)
        self.help_button.pack(side="right", padx=(0, 6))
        self.compact_button = tk.Button(self.top, command=lambda: app.set_speedrun_compact(True))
        self.compact_button.pack(side="right", padx=(0, 6))
        self.time = tk.Label(self.full, anchor="w", width=11, padx=0, pady=0)
        self.time.pack(fill="x")
        self.status = tk.Label(self.full, anchor="w")
        self.status.pack(fill="x", pady=(0, 8))
        self.table = round_off(tk.Frame(self.full, padx=5, pady=6), 12, smooth=True)
        self.table.pack(fill="x")
        self.lines = [tk.Frame(self.table, padx=11, pady=2 if row else 0) for row in range(len(SEGMENT_LABELS) + 1)]
        self.pictures = {}
        for row, line in enumerate(self.lines):
            line.pack(fill="x")
            if row:
                round_off(line, 10, smooth=True)
            # The heading has the pictures' room empty.
            picture = tk.Label(line, bd=0, padx=0, pady=0, image="")
            picture.pack(side="left", padx=(0, 8))
            self.pictures[row] = picture
        header_names = (("Abschnitt", "Segment"), ("Zeit", "Time"), ("Δ PB", "Δ PB"), ("Best", "Best"))
        self.columns = tuple((self._cell(0, column), names) for column, names in enumerate(header_names))
        self.rows = {
            ident: tuple(self._cell(row, column) for column in range(len(header_names)))
            for row, ident in enumerate(SEGMENT_LABELS, 1)
        }
        self.sums = tk.Frame(self.full)
        self.sums.pack(fill="x", pady=(8, 10))
        self.record, self.summary = (round_off(tk.Label(self.sums, padx=10, pady=4), 13, smooth=True)
                                     for _ in range(2))
        self.record.pack(side="left", padx=(0, 6))
        self.summary.pack(side="left")
        self.actions = tk.Frame(self.full)
        self.actions.pack(fill="x")
        self.toggle_button = self._button("toggle", 0)
        self.finish_button = self._button("finish", 1)
        self.reset_button = self._button("reset", 2)
        self.layout = TimerPosition(self)
        self.sample = None
        self.sampled_at = None
        self.tick_job = self.hover_job = None
        self.visible = False
        self.control_state = None
        self.theme_state = None
        self.click_targets = (ClickTargets(self) if app.color_key else InputRegion(self)) if app.native else None
        self.window.bind("<Map>", self._mapped, add="+")
        self.window.bind("<Configure>", self._configured, add="+")
        for widget in (self.top, self.title, self.compact, self.compact.strip):
            widget.bind("<ButtonPress-1>", lambda event: self._begin_gesture("move", event))
            widget.bind("<B1-Motion>", self._move_gesture)
            widget.bind("<ButtonRelease-1>", lambda _: self._finish_gesture())

    @property
    def header(self):
        """Where one takes hold of the window: the title, or the digits of the compact timer."""
        return self.compact if self.is_compact else self.top

    @property
    def running(self):
        return self.visible and self.sample is not None and self.sample["status"] == "running"

    def _show_view(self, compact):
        if compact == self.is_compact:
            return
        self.is_compact = compact
        self.compact.hover(False)
        shown, hidden = (self.compact, self.full) if compact else (self.full, self.compact)
        hidden.pack_forget()
        shown.pack(fill="both", expand=True)
        self.fit()
        self._look_for_pointer()

    def fit(self):
        """The window takes the size of its content where it stands."""
        self.window.update_idletasks()
        if self.visible and self.layout.home:
            self.layout.settle()

    @property
    def extra_width(self):
        return self.compact.extra_width if self.is_compact else 0

    def _look_for_pointer(self):
        """The picture lets the mouse through under Windows, so nothing says that the pointer came: look for it."""
        if self.hover_job is not None:
            self.window.after_cancel(self.hover_job)
            self.hover_job = None
        if not (self.visible and self.is_compact):
            return
        x, y = self.window.winfo_pointerxy()
        left, top = self.window.winfo_rootx(), self.window.winfo_rooty()
        inside = left <= x < left + self.window.winfo_width() and top <= y < top + self.window.winfo_height()
        self.compact.hover(inside and not self.app.locked_mouse_passthrough)
        self.hover_job = self.window.after(HOVER_MS, self._look_for_pointer)

    def _cell(self, row, column):
        label = tk.Label(self.lines[row], anchor="w" if column == 0 else "e", width=(9, 7, 7, 7)[column], padx=3, pady=0)
        label.pack(side="left", fill="x", expand=column == 0)
        return label

    def _button(self, action, column):
        button = RoundButton(self.actions, radius=15, smooth=True, command=lambda: self.app.control_timer(action))
        button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 3, 0 if column == 2 else 3))
        self.actions.columnconfigure(column, weight=1, uniform="timer")
        return button

    def _show_help(self):
        english = self.app.language == "en"
        explanation = (
            "Automatic splits use the area events identified in Client.txt. The areas of Acts 5 and 6 "
            "come from the 1.0 game client; a run with a live log has not confirmed them yet. "
            "Without a game log, you can use the timer as a stopwatch."
            if english else
            "Die automatischen Splits verwenden die erkannten Gebietswechsel aus Client.txt. Die Gebiete "
            "von Akt 5 und 6 stammen aus dem 1.0-Spielclient, ein Lauf mit echtem Log hat sie noch nicht "
            "bestätigt. Ohne Spiel-Log kannst du die Stoppuhr verwenden."
        )
        self.app.inform("Speedrun Timer" if english else "Speedrun-Timer", explanation, parent=self.window)

    @property
    def lookup_dialog(self):
        return self.app.current.lookup_dialog

    def scroll_guide(self, _event):
        return None  # The timer has no scrollable content.

    def _begin_gesture(self, _operation, event):
        if not self.app.click_through:
            self.layout.begin(event)

    def _move_gesture(self, event):
        self.layout.move(event)

    def _finish_gesture(self):
        self.layout.finish()

    def _mapped(self, event):
        if not self.visible:
            return
        if event.widget is self.window:
            self._sync_click_mode()
        elif self.click_targets:
            # Child widgets can map after the transparent native input window.
            self.click_targets.schedule()

    def _configured(self, _event):
        if self.click_targets:
            self.click_targets.schedule()

    def _sync_click_mode(self):
        if not self.window.winfo_viewable():
            return
        cursor = "arrow" if self.app.click_through else "fleur"
        for widget in (self.top, self.title, self.compact):
            widget.configure(cursor=cursor)
        if not self.click_targets:
            return
        try:
            if self.app.color_key:
                # On Windows the picture is click-through; the masked input window
                # handles only interactive controls while the HUD is locked.
                self.app.native.set_click_mode(self.window, True, alpha=self.app.overlay_alpha(), capture=True)
                if self.app.locked_mouse_passthrough:
                    self.click_targets.hide()
                    return
            self.click_targets.show()
        except (OSError, tk.TclError):
            logging.exception("Klickflächen des Speedrun-Timers konnten nicht aktiviert werden.")

    def apply_opacity(self):
        """Update the picture; the separate Windows click layer keeps its own fixed alpha."""
        alpha = self.app.overlay_alpha()
        if self.app.native:
            if not self.app.color_key or self.window.winfo_viewable():
                self.app.native.set_opacity(self.window, alpha)
        else:
            self.window.attributes("-alpha", alpha / 255)

    def show(self):
        if not self.visible:
            self.visible = True
            # X11 drops -alpha while a new toplevel has no wrapper yet; the first idle pass creates it.
            self.window.update_idletasks()
            if not self.app.color_key:
                self.apply_opacity()
            self.layout.restore()
            self.window.deiconify()
            self._sync_click_mode()
            self._look_for_pointer()
        self._schedule_tick()

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        self.layout.finish()
        if self.tick_job is not None:
            self.window.after_cancel(self.tick_job)
            self.tick_job = None
        if self.hover_job is not None:
            self.window.after_cancel(self.hover_job)
            self.hover_job = None
        self.compact.hover(False)
        if self.click_targets:
            self.click_targets.hide()
        self.window.withdraw()

    def close(self):
        self.hide()
        self.window.destroy()

    def _style(self):
        theme = self.app.theme
        family = self.app.theme_font()
        state = (theme, family)
        if state == self.theme_state:
            return False
        self.theme_state = state
        background = theme.panel
        self.shell.configure(bg=background)
        for frame in (self.full, self.top, self.actions, self.sums):
            frame.configure(bg=background)
        self.table.configure(bg=theme.control)
        self.table.round_again()
        self.shell.round_again()
        self.title.configure(bg=background, fg=theme.accent, font=(family, 11, "bold"))
        self.time.configure(bg=background, fg=theme.text, font=("Consolas", 32, "bold"))
        self.status.configure(bg=background, fg=mix_color(theme.text, background, .2), font=(family, 10))
        for label in (self.record, self.summary):
            label.configure(bg=theme.control, fg=theme.text, font=(family, 9))
            label.round_again()
        with smooth_edges():  # on the solid panel, never on the colour key
            for button, sign in ((self.close_button, "close"), (self.help_button, "faq"),
                                 (self.compact_button, "contract")):
                button.image = disc_icon(button, SIGN, glyph=sign, color=theme.text, ground=theme.button_color,
                                         fill_share=.8)
                button.configure(image=button.image, bg=background, activebackground=background, bd=0, padx=0, pady=0,
                                 highlightthickness=0, relief="flat", overrelief="flat", cursor="hand2")
            for row, picture in self.pictures.items():
                art = ACT_ART[f"act{row}"] if row else ""
                path = Path(__file__).with_name("images") / "campaign" / f"laden-{art}.png"
                picture.image = (photo_disc(picture, path, PICTURE) if art else None) or \
                    tk.PhotoImage(master=picture, width=PICTURE, height=PICTURE if art else 1)
                picture.configure(image=picture.image, bg=theme.control)
        self.lines[0].configure(bg=theme.control)
        for label, _ in self.columns:
            label.configure(bg=theme.control, fg=mix_color(theme.text, theme.control, .3), font=(family, 9, "bold"))
        for segment in self.rows.values():
            for label in segment:
                label.configure(bg=theme.control, fg=theme.text, font=(family, 9))
        # The neutral font also under the font style "PoE2": the digits of Constantia hang below the line.
        self.compact.style(theme, self.app.neutral_family)
        # Start is the one main button in the theme's sand, the others grey (Fabi, 22.12.2026).
        for button in (self.toggle_button, self.finish_button, self.reset_button):
            main = button is self.toggle_button
            fill = theme.primary_color if main else theme.button_color
            ink = mix_color(fill, "#000000", .8) if main else theme.text
            button.configure(bg=fill, fg=ink, disabledforeground=mix_color(fill, ink, .4),
                             activebackground=mix_color(fill, "#ffffff" if main else theme.text, .12), activeforeground=ink,
                             bd=0, highlightthickness=0, pady=6, relief="flat", overrelief="flat", cursor="hand2",
                             font=(family, 9, "bold"))
        return True

    def refresh(self, sample):
        self.sample = sample
        self.sampled_at = time.monotonic()
        restyled = self._style()
        self._show_view(self.app.speedrun_compact)
        english = self.app.language == "en"
        self.title.configure(text="Speedrun Timer" if english else "Speedrun-Timer")
        status = sample["status"]
        active = next((row for row in sample["rows"] if row["status"] == "active"), None)
        label = STATUS_LABELS[status][english]
        if active:
            label += "  ·  " + SEGMENT_LABELS[active["id"]][english]
        if status != "ready" and not sample["eligible"]:
            label += "  ·  " + ("Practice" if english else "Übung")
        elif status == "ready" and not sample["autoSplits"]:
            label += "  ·  " + ("No client log" if english else "Kein Spiel-Log")
        self.status.configure(text=label)
        for header, names in self.columns:
            header.configure(text=names[english])
        theme = self.app.theme
        for row in sample["rows"]:
            segment, elapsed, delta, best = self.rows[row["id"]]
            is_active = row["status"] == "active"
            color = theme.accent if is_active else theme.text
            background = theme.active if is_active else theme.control
            segment.configure(text=SEGMENT_LABELS[row["id"]][english], fg=color, bg=background)
            elapsed.configure(text=duration(row["seconds"]), fg=color, bg=background)
            diff = row["delta"]
            sign = "−" if diff is not None and diff < 0 else "+"
            diff_text = sign + duration(abs(diff)) if diff is not None else "–"
            diff_color = status_color(theme, "#a0ee7d" if diff < 0 else "#ffbdb0") if diff else color
            delta.configure(text=diff_text, fg=diff_color, bg=background)
            best.configure(text=duration(row["best"]), fg=color, bg=background)
            line = segment.master
            if line.cget("bg") != background:
                line.configure(bg=background)
                self.pictures[self.lines.index(line)].configure(bg=background)
                line.round_again()
        totals = "Best segments" if english else "Beste Abschnitte"
        self.record.configure(text=f"PB {duration(sample['personalBest'])}")
        self.summary.configure(text=f"{totals} {duration(sample['sumOfBest'])}")
        control_state = english, status, sample["canFinish"]
        if restyled or control_state != self.control_state:
            self.control_state = control_state
            self.compact.controls(status)
            self.toggle_button.configure(text={
                "ready": ("Start", "Start"), "running": ("Pause", "Pause"),
                "paused": ("Weiter", "Resume"), "finished": ("Neuer Lauf", "New run"),
            }[status][english])
            self.finish_button.configure(text="Finish" if english else "Beenden",
                                         state="normal" if sample["canFinish"] else "disabled")
            self.reset_button.configure(text="Reset",
                                        state="disabled" if status == "ready" else "normal")
            if self.click_targets:
                self.click_targets.schedule()
        self._render_time()
        self._schedule_tick()

    def _render_time(self):
        elapsed = self.sample["elapsed"]
        if self.sample["status"] == "running":
            advance = time.monotonic() - self.sampled_at
            elapsed += advance
            active = next((row for row in self.sample["rows"] if row["status"] == "active"), None)
            if active and active["seconds"] is not None and not self.is_compact:
                set_text(self.rows[active["id"]][1], duration(active["seconds"] + advance))
        if self.is_compact:
            self.compact.show(elapsed, self._digit_color(elapsed))
        else:
            set_text(self.time, duration(elapsed, exact=True))

    def _digit_color(self, elapsed):
        """Grey while the run rests, green on the way, red behind the best run."""
        theme, status = self.app.theme, self.sample["status"]
        if status in ("ready", "paused"):
            return mix_color(theme.text, theme.panel, .3)
        best = self.sample["personalBest"]
        # The best run is kept in whole hundredths: a new one is not behind itself.
        behind = (self.sample["lastDelta"] or 0) > 0 or best is not None and round(elapsed, 2) > best
        color, name = BEHIND if behind else AHEAD
        return status_color(theme, name) if theme.red_green_aid else color

    def _schedule_tick(self):
        if self.running and self.tick_job is None:
            self.tick_job = self.window.after(TICK_MS, self._tick)

    def _tick(self):
        self.tick_job = None
        self._render_time()
        self._schedule_tick()
