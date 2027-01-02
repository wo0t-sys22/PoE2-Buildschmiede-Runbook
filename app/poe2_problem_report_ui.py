"""The „Problem melden“ dialog (Fabi, 20.12.2026): what does not work, which cleaned logs go along, a preview of
exactly what is sent, and afterwards the short code the player gives Fabi in the chat.

Entry point: open_problem_report(app, parent). `app` is the StandaloneOverlay (theme, language, theme_font, native,
current.layout, directory, root); `parent` the window the dialog belongs to, today the options. Gathering, cleaning
and sending run on a worker thread; only the Tk thread touches widgets. poe2_problem_report holds the logic.
"""

from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont, ttk

from plattform import desktop_dir, place_window
import poe2_problem_report as reports
from poe2_build_import_interface_controls import PlanLooks, RoundCard
from poe2_overlay_base import DANGER
from poe2_overlay_controls import BrandTitle, brand_sand, brand_title, round_off, title_close
from poe2_overlay_layout import TEXT_BOOST
from poe2_overlay_theme_art import mix_color
from poe2_round_art import check_box


# German, hybrid, English.
TEXTS = {
    "title": ("Problem melden", "Problem melden", "Report a problem"),
    "intro": ("Beschreib kurz, was nicht geht. Die Buildschmiede bekommt deine Beschreibung und die Protokolle, die du "
              "anhakst.",
              "Beschreib kurz, was nicht geht. Die Buildschmiede bekommt deine Beschreibung und die Logs, die du "
              "anhakst.",
              "Describe briefly what does not work. The Buildschmiede gets your description and the logs you tick."),
    "question": ("Was geht nicht?", "Was geht nicht?", "What does not work?"),
    "attachments": ("Anhänge", "Anhänge", "Attachments"),
    "cleaned": ("Vor dem Senden entfernt das Runbook Benutzer- und Charakternamen, Chat und Flüstern, IP- und "
                "E-Mail-Adressen sowie Schlüssel wie POESESSID.",
                "Vor dem Senden entfernt das Runbook Benutzer- und Charakternamen, Chat und Whisper, IP- und "
                "E-Mail-Adressen sowie Keys wie POESESSID.",
                "Before sending, the Runbook removes user and character names, chat and whispers, IP and e-mail "
                "addresses and keys such as POESESSID."),
    "preview": ("Vorschau", "Vorschau", "Preview"),
    "send": ("Senden", "Senden", "Send"),
    "cancel": ("Abbrechen", "Abbrechen", "Cancel"),
    "close": ("Schließen", "Schließen", "Close"),
    "copy": ("Kopieren", "Kopieren", "Copy"),
    "copied": ("Kopiert ✓", "Kopiert ✓", "Copied ✓"),
    "save": ("Als Datei speichern", "Als Datei speichern", "Save as file"),
    "retry": ("Nochmal senden", "Nochmal senden", "Send again"),
    "total": ("Zusammen {size} (höchstens {limit})", "Zusammen {size} (höchstens {limit})",
              "Together {size} (at most {limit})"),
    "short": ("Noch {count} Zeichen, mindestens 10.", "Noch {count} Zeichen, mindestens 10.",
              "{count} more characters, at least 10."),
    "long": ("Höchstens 2.000 Zeichen.", "Höchstens 2.000 Zeichen.", "At most 2,000 characters."),
    "preparing": ("Wird vorbereitet …", "Wird vorbereitet …", "Preparing …"),
    "sending": ("Wird gesendet …", "Wird gesendet …", "Sending …"),
    "sent": ("Gesendet. Dein Code:", "Gesendet. Dein Code:", "Sent. Your code:"),
    "tell": ("Schick uns den Code im Chat oder auf Discord.", "Schick uns den Code im Chat oder auf Discord.",
             "Send us the code in the chat or on Discord."),
    "text_only": ("Die Website hat nur deinen Text angenommen, noch keine Protokolle. Wenn wir danach fragen: "
                  "„Als Datei speichern“ und die Datei auf Discord schicken.",
                  "Die Website hat nur deinen Text angenommen, noch keine Logs. Wenn wir danach fragen: "
                  "„Als Datei speichern“ und die Datei auf Discord schicken.",
                  "The website took your text only, no logs yet. If we ask for them: \"Save as file\" and "
                  "send the file on Discord."),
    "offline": ("Senden hat nicht geklappt: keine Verbindung zur Website.",
                "Senden hat nicht geklappt: keine Verbindung zur Website.",
                "Sending failed: no connection to the website."),
    "rate_limited": ("Senden hat nicht geklappt: zu viele Meldungen in der letzten Stunde.",
                     "Senden hat nicht geklappt: zu viele Meldungen in der letzten Stunde.",
                     "Sending failed: too many reports in the last hour."),
    "failed": ("Senden hat nicht geklappt: Die Website hat abgelehnt ({reason}).",
               "Senden hat nicht geklappt: Die Website hat abgelehnt ({reason}).",
               "Sending failed: the website refused ({reason})."),
    "fallback": ("Speichere die Meldung als Datei und schick sie uns auf Discord.",
                 "Speichere die Meldung als Datei und schick sie uns auf Discord.",
                 "Save the report as a file and send it to us on Discord."),
    "saved": ("Gespeichert: {path}\nSchick uns die Datei auf Discord.",
              "Gespeichert: {path}\nSchick uns die Datei auf Discord.",
              "Saved: {path}\nSend us the file on Discord."),
    "save_failed": ("Speichern hat nicht geklappt: {error}", "Speichern hat nicht geklappt: {error}",
                    "Saving failed: {error}"),
    "preview_title": ("Vorschau: genau das wird gesendet", "Vorschau: genau das wird gesendet",
                      "Preview: exactly this is sent"),
}


def text(key, language, **values):
    return reports.label(TEXTS[key], language).format(**values)


def open_problem_report(app, parent=None):
    """Open the dialog over parent, or bring the open one forward. Returns the ProblemReportDialog."""
    current = getattr(app, "problem_report", None)
    if current is not None and current.exists():
        current.lift()
        return current
    app.problem_report = ProblemReportDialog(app, parent)
    return app.problem_report


class CheckRow(tk.Frame):
    """A HUD check box with its label and a muted size on the right; a click anywhere on the row toggles it."""

    def __init__(self, parent, dialog, caption, *, checked=True):
        colors = dialog.colors
        super().__init__(parent, bg=colors.card, cursor="hand2")
        self.dialog, self.checked = dialog, checked
        side = dialog.px(16)
        self.box = tk.Canvas(self, width=side + 2, height=side + 2, bg=colors.card, bd=0, highlightthickness=0)
        self.box.pack(side="left", padx=(0, dialog.px(8)))
        self.caption = tk.Label(self, text=caption, bg=colors.card, fg=colors.text, font=dialog.font(13), anchor="w")
        self.caption.pack(side="left")
        self.size = tk.Label(self, text="", bg=colors.card, fg=colors.muted, font=dialog.font(12), anchor="e")
        self.size.pack(side="right")
        for widget in (self, self.box, self.caption, self.size):
            widget.bind("<ButtonRelease-1>", self.toggle)
        self.draw()

    def toggle(self, _event=None):
        if self.dialog.busy:
            return
        self.checked = not self.checked
        self.draw()
        self.dialog.refresh_total()

    def draw(self):
        colors, theme = self.dialog.colors, self.dialog.theme
        self.box.delete("all")
        # As the HUD's checklist (Fabi, 18.12.2026): open, a light edge round a dark box; done, the light box with a
        # dark check mark. No sand, no blue for a plain tick.
        check_box(self.box, 1, 1, self.dialog.px(16), self.checked,
                  theme.accent if self.checked else mix_color(colors.card, theme.text, .5),
                  mix_color(colors.card, "#000000", .25), colors.card)


class ProblemReportDialog:
    def __init__(self, app, parent=None):
        from poe2_build_import_interface_workspace import plan_palette

        self.app = app
        self.language = getattr(app, "language", "de")
        self.theme = app.theme
        layout = app.current.layout
        self.px = layout.px
        self.family = app.theme_font()
        self.heading_family = app.theme_font(heading=True)
        self.colors = colors = plan_palette(self.theme)
        self.parent = parent or app.root
        self.busy = False
        self.report = None
        self.result = None
        self.saved_path = None
        self.jobs = set()
        self.draft, self.chosen_keys = "", set(reports.PART_KEYS)
        self.results = queue.Queue()
        self.preview_window = None
        self.closed = False

        window = self.window = tk.Toplevel(self.parent, bg=colors.shell, padx=self.px(16), pady=self.px(14))
        window.withdraw()
        window.title(brand_title(text("title", self.language)))
        window.resizable(False, False)
        try:
            if self.parent.winfo_viewable():
                window.transient(self.parent)
            window.attributes("-topmost", bool(self.parent.attributes("-topmost")))
        except tk.TclError:
            window.attributes("-topmost", True)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _event: self.close())
        window.bind("<Destroy>", self._destroyed, add="+")
        self.looks = PlanLooks.of(window, colors, self.family, self.px(100) / 100, heading_family=self.heading_family,
                                  native=getattr(app, "native", None))
        self.style = ttk.Style(window)
        self._build_head()
        self.content = tk.Frame(window, bg=colors.shell)
        self.content.pack(fill="both", expand=True)
        self._build_form()
        self.gather_sizes()
        window.update_idletasks()
        self._place()
        window.deiconify()
        self.looks.dress(window, colors.shell)
        self.field.focus_set()

    # Helpers ----------------------------------------------------------------------------------------------------

    def t(self, key, **values):
        return text(key, self.language, **values)

    def font(self, size, weight="normal", family=None):
        # Pixel sizes a step larger, as in the options (TEXT_BOOST).
        return (family or self.family, -self.px(size * TEXT_BOOST), weight)

    def button(self, parent, key, command, *, tone="plain", bold=False, ground=None):
        ground = ground or self.colors.shell
        base = self.looks.button(tone, ground, size=10, bold=bold)
        name = "Report." + base
        self.style.configure(name, font=self.font(13, "bold" if bold else "normal"))
        return ttk.Button(parent, text=self.t(key), command=command, style=name, cursor="hand2", takefocus=True,
                          padding=(self.px(14), self.px(5)))

    def exists(self):
        try:
            return not self.closed and bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def lift(self):
        if self.window.state() in ("iconic", "withdrawn"):
            self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def after(self, milliseconds, callback):
        def run():
            self.jobs.discard(job)
            callback()

        job = self.window.after(milliseconds, run)
        self.jobs.add(job)
        return job

    def _place(self):
        window, parent = self.window, self.parent
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        try:
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
        except tk.TclError:
            x, y = (window.winfo_screenwidth() - width) // 2, (window.winfo_screenheight() - height) // 3
        x = max(0, min(x, window.winfo_screenwidth() - width))
        y = max(0, min(y, window.winfo_screenheight() - height))
        place_window(window, x, y)

    def _clear(self):
        for child in self.content.winfo_children():
            child.destroy()
        # Every view keeps the form's width, so the window does not jump when the code appears.
        width = getattr(self, "form_width", 0)
        if width:
            tk.Frame(self.content, width=width, height=1, bg=self.colors.shell).pack(side="bottom")

    def _note(self, message, color, *, before=None):
        """A line under the view, shown only once it has something to say."""
        self.status.configure(text=message, fg=color)
        if message and not self.status.winfo_manager():
            self.status.pack(fill="x", pady=(self.px(8), 0), before=before or self.footer)

    # The form ---------------------------------------------------------------------------------------------------

    def _build_head(self):
        """The brand line in place of the heading (Fabi, 20.12.2026): icon, "Buildschmiede Runbook", sand dot, name.
        It stays over every view: on Windows it is the window's title bar, with its X (title_close)."""
        colors, px = self.colors, self.px
        head = self.head = tk.Frame(self.window, bg=colors.shell)
        head.pack(fill="x")
        self.brand = BrandTitle(head, self.t("title"), px=px, text=colors.text, sand=brand_sand(self.app.theme),
                                points=15, font=lambda points, weight="normal": self.font(
                                    points, weight, self.heading_family if weight == "bold" else None))
        self.brand.pack(side="left")
        self.close_mark = title_close(self.window, head, self.brand, looks=self.looks, points=10, pady=5)
        room = px(460)  # as wide as the text under it at most
        if self.close_mark is not None:
            self.close_mark.pack(side="right", anchor="n")
            room -= self.close_mark.winfo_reqwidth() + px(12)
        self.brand.fit(room)

    def _build_form(self):
        colors, px = self.colors, self.px
        self._clear()
        intro = tk.Label(self.content, text=self.t("intro"), bg=colors.shell, fg=colors.muted, anchor="w",
                         justify="left", font=self.font(12), wraplength=px(460))
        intro.pack(fill="x", pady=(px(2), px(10)))

        card = RoundCard(self.content, self.looks, fill=colors.card, ground=colors.shell, padx=14, pady=12)
        card.pack(fill="x")
        body = card.body
        question = tk.Frame(body, bg=colors.card)
        question.pack(fill="x")
        tk.Label(question, text=self.t("question"), bg=colors.card, fg=colors.text, anchor="w",
                 font=self.font(13, "bold")).pack(side="left")
        self.counter = tk.Label(question, text="", bg=colors.card, fg=colors.muted, font=self.font(12))
        self.counter.pack(side="right")
        self.field = tk.Text(body, height=5, width=52, wrap="word", undo=True, bg=colors.field, fg=colors.text,
                             insertbackground=colors.text, selectbackground=mix_color(colors.field, colors.accent, .35),
                             relief="flat", bd=0, highlightthickness=0, padx=px(10), pady=px(8),
                             font=self.font(13))
        self.field.pack(fill="x", pady=(px(6), px(12)))
        round_off(self.field, px(10))
        for sequence in ("<KeyRelease>", "<<Paste>>", "<<Cut>>", "<<Undo>>", "<<Redo>>"):
            self.field.bind(sequence, lambda _event: self.after(1, self.refresh_counter), add="+")
        if self.draft:
            self.field.insert("1.0", self.draft)

        tk.Label(body, text=self.t("attachments"), bg=colors.card, fg=colors.text, anchor="w",
                 font=self.font(13, "bold")).pack(fill="x")
        self.rows = {}
        for part in reports.PARTS:
            row = CheckRow(body, self, reports.label(part, self.language), checked=part.key in self.chosen_keys)
            row.pack(fill="x", pady=(px(5), 0))
            self.rows[part.key] = row
        tk.Label(body, text=self.t("cleaned"), bg=colors.card, fg=colors.muted, anchor="w", justify="left",
                 font=self.font(11), wraplength=px(430)).pack(fill="x", pady=(px(10), 0))

        self.status = tk.Label(self.content, text="", bg=colors.shell, fg=colors.muted, anchor="w", justify="left",
                               font=self.font(12), wraplength=px(460))
        self.status.pack(fill="x", pady=(px(10), 0))
        footer = self.footer = tk.Frame(self.content, bg=colors.shell)
        footer.pack(fill="x", pady=(px(8), 0))
        self.preview_button = self.button(footer, "preview", self.show_preview)
        self.preview_button.pack(side="left")
        self.send_button = self.button(footer, "send", self.send, tone="primary", bold=True)
        self.send_button.pack(side="right")
        self.button(footer, "cancel", self.close).pack(side="right", padx=(0, px(8)))
        self.refresh_counter()
        self.refresh_total()
        self.content.update_idletasks()
        self.form_width = max(getattr(self, "form_width", 0), self.content.winfo_reqwidth())

    def description(self):
        return self.field.get("1.0", "end-1c")

    def selected_parts(self):
        return {key for key, row in self.rows.items() if row.checked}

    def refresh_counter(self):
        if not self.exists() or not hasattr(self, "field") or not self.field.winfo_exists():
            return
        typed = self.description().strip()
        problem = reports.description_problem(typed)
        number = f"{len(typed):,}".replace(",", "." if self.language != "en" else ",")
        limit = "2.000" if self.language != "en" else "2,000"
        self.counter.configure(text=f"{number} / {limit}",
                               fg=self.app.theme.text if problem is None else
                               (DANGER if problem == "long" else self.colors.muted))
        if not self.busy:
            self.send_button.state(["!disabled"] if problem is None else ["disabled"])

    def refresh_total(self):
        if self.report is None or not hasattr(self, "rows"):
            return
        sizes = {item.key: item.size for item in self.report.attachments}
        total = 0
        for key, row in self.rows.items():
            size = sizes.get(key, 0)
            row.size.configure(text=reports.format_size(size, self.language) if size else "–")
            total += size if row.checked else 0
        if not self.busy:
            self.status.configure(fg=self.colors.muted, text=self.t(
                "total", size=reports.format_size(total, self.language),
                limit=reports.format_size(reports.BUDGET, self.language)))

    # Work on the worker thread ----------------------------------------------------------------------------------

    def _extra(self):
        """Version and system lines only the running Runbook knows."""
        app, root = self.app, self.window
        extra = []
        try:
            extra.append(("Tk", root.tk.call("info", "patchlevel")))
            extra.append(("Bildschirm", f"{root.winfo_screenwidth()}×{root.winfo_screenheight()}, "
                                        f"Skalierung {self.px(100)} %"))
        except tk.TclError:
            pass
        native = getattr(app, "native", None)
        extra.append(("Fenster-Backend", type(native).__name__ if native is not None else "keins"))
        extra.append(("Zweiter Monitor", "ja" if getattr(app, "second_monitor_mode", False) else "nein"))
        try:
            import server

            location = server.get_location_status()
            path = str(location.get("resolved_path") or "")
            kind = ("Steam" if "steamapps" in path.lower() else "Standalone" if path else "nicht gefunden")
            manual = " (Pfad von Hand)" if location.get("client_log_path") else ""
            extra.append(("Gebietserkennung", f"{location.get('status', '?')}, Client.txt: {kind}{manual}"))
            extra.append(("Gebiet", str(location.get("zone") or "–")))
        except Exception:  # the report must open even if the server state is odd
            logging.exception("Problem melden: Gebietserkennung nicht lesbar.")
        return extra

    def _client_log(self):
        try:
            import server

            path = server.get_location_status().get("resolved_path")
            if path:
                return path
            found = server.find_client_log(server.get_location_config())
            return str(found) if found else None
        except Exception:
            return None

    def _start(self, job, done, status_key):
        """Run job() on a worker thread and done(result) on the Tk thread."""
        self.busy = True
        self.status.configure(text=self.t(status_key), fg=self.colors.muted)
        for widget in (getattr(self, "send_button", None), getattr(self, "preview_button", None)):
            if widget is not None and widget.winfo_exists():
                widget.state(["disabled"])
        directory = getattr(self.app, "directory", None)
        description, chosen, language = self.description(), self.selected_parts(), self.language
        extra, client_log = self._extra(), self._client_log()
        code = self.report.code if self.report is not None else None

        def work():
            try:
                report = reports.prepare(directory, description, language, chosen, client_log=client_log,
                                         extra=extra, code=code)
                self.results.put((done, report, job(report)))
            except Exception as error:  # shown, not raised into a dead thread
                logging.exception("Problem melden: Vorbereiten oder Senden fehlgeschlagen.")
                self.results.put((done, None, error))

        threading.Thread(target=work, name="problem-report", daemon=True).start()
        self.after(60, self._poll)

    def _poll(self):
        if not self.exists():
            return
        try:
            done, report, outcome = self.results.get_nowait()
        except queue.Empty:
            self.after(60, self._poll)
            return
        self.busy = False
        if report is not None:
            self.report = report
        if hasattr(self, "send_button") and self.send_button.winfo_exists():
            self.preview_button.state(["!disabled"])
            self.refresh_counter()
            self.refresh_total()
        done(outcome)

    def gather_sizes(self):
        """Clean every part once on opening, to show its size beside its tick."""
        self._start(lambda report: None, lambda _outcome: None, "preparing")

    # Preview ----------------------------------------------------------------------------------------------------

    def show_preview(self):
        if self.busy:
            return
        self._start(lambda report: reports.preview_text(report, self.language), self._open_preview, "preparing")

    def _open_preview(self, outcome):
        if isinstance(outcome, Exception):
            self._note(str(outcome), DANGER)
            return
        colors, px = self.colors, self.px
        if self.preview_window is not None and self.preview_window.winfo_exists():
            self.preview_window.destroy()
        window = self.preview_window = tk.Toplevel(self.window, bg=colors.shell, padx=px(14), pady=px(12))
        window.withdraw()
        window.title(brand_title(self.t("preview_title")))
        window.transient(self.window)
        window.attributes("-topmost", bool(self.window.attributes("-topmost")))
        window.bind("<Escape>", lambda _event: window.destroy())
        tk.Label(window, text=self.t("preview_title"), bg=colors.shell, fg=colors.accent, anchor="w",
                 font=self.font(15, "bold", self.heading_family)).pack(fill="x", pady=(0, px(8)))
        frame = tk.Frame(window, bg=colors.shell)
        frame.pack(fill="both", expand=True)
        families = {name.lower() for name in tkfont.families(window)}
        mono = next((name for name in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono",
                                       "Liberation Mono") if name.lower() in families), "TkFixedFont")
        view = tk.Text(frame, width=96, height=30, wrap="char", bg=colors.field, fg=colors.text, relief="flat", bd=0,
                       highlightthickness=0, padx=px(8), pady=px(6), font=(mono, -self.px(12)))
        bar = ttk.Scrollbar(frame, orient="vertical", command=view.yview, style=self.looks.scrollbar(colors.shell))
        view.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        view.pack(side="left", fill="both", expand=True)
        view.insert("1.0", outcome)
        view.configure(state="disabled")
        footer = tk.Frame(window, bg=colors.shell)
        footer.pack(fill="x", pady=(px(8), 0))
        self.button(footer, "close", window.destroy).pack(side="right")
        window.update_idletasks()
        x = self.window.winfo_rootx() + (self.window.winfo_width() - window.winfo_reqwidth()) // 2
        y = max(0, self.window.winfo_rooty() - px(40))
        place_window(window, max(0, x), y)
        window.deiconify()
        self.looks.dress(window, colors.shell)

    # Sending ----------------------------------------------------------------------------------------------------

    def send(self):
        if self.busy or reports.description_problem(self.description()) is not None:
            return
        self.draft, self.chosen_keys = self.description(), self.selected_parts()
        self._start(lambda report: reports.send_report(report), self._sent, "sending")

    def _sent(self, outcome):
        if isinstance(outcome, Exception):
            outcome = reports.SendResult("failed", self.report.code if self.report else "", type(outcome).__name__)
        self.result = outcome
        logging.info("Problem melden: %s, Code %s%s", outcome.state, outcome.code,
                     f" ({outcome.reason})" if outcome.reason else "")
        if outcome.state in ("sent", "text_only"):
            self._show_code(outcome)
        else:
            self._show_failure(outcome)

    def _show_code(self, outcome):
        colors, px = self.colors, self.px
        self._clear()
        tk.Label(self.content, text=self.t("sent"), bg=colors.shell, fg=colors.text, anchor="w",
                 font=self.font(14, "bold")).pack(fill="x")
        card = RoundCard(self.content, self.looks, fill=colors.card, ground=colors.shell, padx=18, pady=14)
        card.pack(fill="x", pady=(px(8), px(8)))
        row = tk.Frame(card.body, bg=colors.card)
        row.pack(fill="x")
        code = tk.Label(row, text=outcome.code, bg=colors.card, fg=colors.text, anchor="w",
                        font=self.font(34, "bold", self.heading_family))
        code.pack(side="left")
        copy = self.button(row, "copy", None, tone="primary", ground=colors.card)
        copy.configure(command=lambda: self._copy(outcome.code, copy))
        copy.pack(side="right")
        tk.Label(self.content, text=self.t("tell"), bg=colors.shell, fg=colors.text, anchor="w", justify="left",
                 font=self.font(13), wraplength=px(460)).pack(fill="x")
        footer = self.footer = tk.Frame(self.content, bg=colors.shell)
        if outcome.state == "text_only":
            tk.Label(self.content, text=self.t("text_only"), bg=colors.shell, fg=colors.muted, anchor="w",
                     justify="left", font=self.font(12), wraplength=px(460)).pack(fill="x", pady=(px(8), 0))
            self.button(footer, "save", self.save_file).pack(side="left")
        self.status = tk.Label(self.content, text="", bg=colors.shell, fg=colors.muted, anchor="w", justify="left",
                               font=self.font(12), wraplength=px(460))
        footer.pack(fill="x", pady=(px(12), 0))
        self.button(footer, "close", self.close).pack(side="right")
        self._relayout()

    def _show_failure(self, outcome):
        colors, px = self.colors, self.px
        self._clear()
        key = outcome.state if outcome.state in ("offline", "rate_limited") else "failed"
        tk.Label(self.content, text=self.t(key, reason=outcome.reason), bg=colors.shell, fg=colors.text, anchor="w",
                 justify="left", font=self.font(14, "bold"), wraplength=px(460)).pack(fill="x")
        tk.Label(self.content, text=self.t("fallback"), bg=colors.shell, fg=colors.muted, anchor="w",
                 justify="left", font=self.font(13), wraplength=px(460)).pack(fill="x", pady=(px(6), 0))
        self.status = tk.Label(self.content, text="", bg=colors.shell, fg=colors.muted, anchor="w", justify="left",
                               font=self.font(12), wraplength=px(460))
        footer = self.footer = tk.Frame(self.content, bg=colors.shell)
        footer.pack(fill="x", pady=(px(12), 0))
        self.button(footer, "save", self.save_file).pack(side="left")
        self.button(footer, "close", self.close).pack(side="right")
        self.button(footer, "retry", self._back_to_form, tone="primary", bold=True).pack(side="right", padx=(0, px(8)))
        self._relayout()

    def _back_to_form(self):
        # The form comes back with the draft and the ticks; the report keeps its code.
        self._build_form()
        self._relayout()

    def _relayout(self):
        self.window.update_idletasks()
        self._place()

    def _copy(self, code, button):
        self.window.clipboard_clear()
        self.window.clipboard_append(code)
        button.configure(text=self.t("copied"))
        self.after(1600, lambda: button.winfo_exists() and button.configure(text=self.t("copy")))

    def save_file(self):
        if self.report is None:
            return
        try:
            path = reports.save_zip(self.report, desktop_dir())
        except OSError as error:
            self._note(self.t("save_failed", error=error), DANGER)
            return
        self.saved_path = path
        logging.info("Problem melden: als Datei gespeichert, Code %s.", self.report.code)
        self._note(self.t("saved", path=path), self.colors.text)
        self._relayout()

    # Closing ----------------------------------------------------------------------------------------------------

    def close(self):
        if self.exists():
            self.window.destroy()

    def _destroyed(self, event):
        if event.widget is not self.window:
            return
        self.closed = True
        for job in self.jobs:
            try:
                self.window.after_cancel(job)
            except tk.TclError:
                pass
        self.jobs.clear()
        if getattr(self.app, "problem_report", None) is self:
            self.app.problem_report = None
