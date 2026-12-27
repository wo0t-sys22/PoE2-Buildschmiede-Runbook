"""Native Build Import Interface for importing, editing and displaying builds."""

from bisect import bisect_right
from copy import deepcopy
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, font as tkfont, ttk
import webbrowser

from poe2_build_editorial import WEBSITE_TOPICS
from poe2_blueprint import blueprint_document, encode as blueprint_code, is_code, short_link_key
from poe2_build_import_interface import CLASS_LABELS_DE, blank_setup, export_plan, import_code, import_plans, new_plan
from poe2_build_import_interface_controls import Notice, PlanLooks, PlanMenu, PlanPrompt, SteadyLayout, ground_of
from poe2_build_import_interface_tree import BuildImportTree
from poe2_language import pair_text
from poe2_lexicon import catalogue
from poe2_build_import_interface_inventory import BuildImportInventoryMixin
from poe2_build_import_interface_gems import BuildImportGemsMixin
from poe2_build_import_interface_guide import BuildImportGuideMixin
from poe2_build_import_interface_rail import BuildImportPhaseRailMixin, tree_nodes
from poe2_build_import_interface_workspace import (OVERVIEW, PAGE_ROW, BuildImportWorkspaceMixin, chrome_family,
                                                   fitted_width, plan_palette, round_palette, schmiedeplan_theme)
from poe2_hud_icons import hud_icon
from poe2_overlay_controls import RoundButton, brand_title, round_off
from poe2_overlay_theme_art import mix_color
from poe2_tool_dock import is_docked, tool_window
from poe2_tree_versions import planner_tree
from poe2_website_content import BUILD_PLANNER_URL
from plattform import frame_origin, place_window


def _import_interface_bounds(work_area):
    """Centre the client on the HUD monitor, leaving room for window decorations."""
    left, top, right, bottom = work_area
    width, height = right - left, bottom - top
    max_height, max_width = max(1, height - 48), max(1, width - 20)
    previous_height = min(max_height, max(500, min(760, height - 90)))
    previous_width = min(max_width, max(675, min(1120, width - 50)))
    large_height = min(max_height, max(500, round(height * .88)))
    large_width = min(max_width, max(675, round(min(width * .86, large_height * 1.95))))
    client_height = round((previous_height + large_height) / 2)
    client_width = round((previous_width + large_width) / 2)
    return client_width, client_height, left + (width - client_width) // 2, top + (height - client_height - 34) // 2


TABS = (("Inventar", "Inventory", "inventory", "#e8c68f"),
        ("Fertigkeiten & Supports", "Skills & Supports", "gem", "#86d6ca"),
        ("Passivbaum", "Passive Tree", "build", "#c3ace5"),
        ("Hinweise", "Guide notes", "quest", "#99bedc"))


def take_window(window, other):
    """Put a rebuilt window where the old one is: its place, size and state."""
    if is_docked(window) or is_docked(other):
        if is_docked(window) and is_docked(other):
            other.guide.swap_tool(window, other)
        return
    if (origin := frame_origin(window)) is not None:
        # KWin under Wayland reports the window below its title bar; the copy goes where the frame is.
        width, height = map(int, re.match(r"(\d+)x(\d+)", window.geometry()).groups())
        place_window(other, *origin, width, height)
    else:
        other.geometry(window.geometry())
    state = window.state()
    if state == "zoomed":
        other.state("zoomed")
    elif state == "withdrawn":
        other.withdraw()
    elif state == "iconic":
        other.iconify()
    elif window.tk.call("tk", "windowingsystem") == "x11" and window.attributes("-zoomed"):
        other.attributes("-zoomed", True)


class PlanWindow:
    """What the editor and the planner's reading view (poe2_blueprint_window) share: the window itself, and how a plan
    comes in and goes out as a file, a code or a link, with the questions that needs.

    The class has app, language, theme, palette, store, build and text(); close(); discard() and load() for a plan that
    comes in, prepare_save() for one that goes out, give_status() for its messages."""

    def open_window(self, app):
        """A window in the middle of the HUD's monitor, with its scale and the look of its buttons; returns where it
        stands: width, height, x, y."""
        self.window = tool_window(app)
        self.window.title(brand_title(self.text("Blueprint-Planer", "Blueprint planner")))
        work = None
        if getattr(app, "native", None):
            layout = app.current.layout
            work = app.native.work_area(rect=(layout.x, layout.y, layout.x + layout.width, layout.y + layout.height))
        bounds = work or (0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight())
        w, h, x, y = _import_interface_bounds(bounds)
        # Fonts follow the monitor's DPI through Tk; fixed pixel widths follow with this factor.
        self.ui_scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        # Rounded buttons, fields, menus and prompts in the theme's colours.
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), self.ui_scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None))
        # Values sidebar and passive details need room beside the tree.
        self.window.minsize(min(round(860 * self.ui_scale), w), min(500, h))
        self.window.geometry(f"{w}x{h}+{x}+{y}")
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.configure(bg=self.theme.panel)
        return w, h, x, y

    def ask(self, title, message, accept, *, danger=False):
        """A yes-or-cancel question in the interface's look."""
        return PlanPrompt(self.window, self.looks, title, message, accept=accept,
                          cancel=self.text("Abbrechen", "Cancel"), tone="danger" if danger else "primary").result is True

    def ask_text(self, title, message, initial=""):
        """One line of text, such as a build code; None after cancelling."""
        result = PlanPrompt(self.window, self.looks, title, "", fields=((message, initial),), width=520,
                            accept=self.text("Importieren", "Import"), cancel=self.text("Abbrechen", "Cancel")).result
        return result[0] if result else None

    def open_website(self):
        try:
            if webbrowser.open(BUILD_PLANNER_URL):
                return
        except webbrowser.Error:
            pass
        self.give_status("Der Browser konnte nicht geöffnet werden.", "Could not open the browser.")

    def error(self, error, parent=None):
        PlanPrompt(parent or self.window, self.looks, self.text("Das hat nicht geklappt", "That did not work"),
                   str(error))

    def import_build(self):
        file = filedialog.askopenfilename(parent=self.window, title=self.text("Build importieren", "Import build"),
                                          filetypes=[(self.text("Build-Dateien", "Build files"), "*.json *.build *.zip *.xml *.txt *.pob *.pob2"),
                                                     ("Buildschmiede JSON", "*.json"), ("PoE2 / Mobalytics", "*.build *.zip"),
                                                     ("Path of Building 2", "*.xml *.txt *.pob *.pob2"),
                                                     (self.text("Alle Dateien", "All files"), "*")])
        if file:
            self.accept_import(lambda: import_plans(file))

    def import_pob_code(self):
        from poe2_build_interchange import pob_code, pob_plan

        code = self.ask_text("Path of Building 2", self.text(
            "Exportcode des aktiven Setups einfügen", "Paste the export code for the active setup"))
        if code:
            self.accept_import(lambda: [pob_plan(pob_code(code))])

    def with_planner_gems(self, plans):
        """A PoB2 code without gems, as poe.ninja exports its characters, takes them from a Build Planner file."""
        from poe2_build_interchange import PLANNER_GEMS_PROMPT, needs_planner_gems, planner_gems

        if not needs_planner_gems(plans):
            return plans
        title, message, accept, dialog = PLANNER_GEMS_PROMPT["en" if self.language == "en" else "de"]
        if not self.ask(title, message, accept):
            return plans
        file = filedialog.askopenfilename(parent=self.window, title=dialog,
                                          filetypes=[("Build Planner", "*.build *.zip"),
                                                     (self.text("Alle Dateien", "All files"), "*")])
        return [planner_gems(plans[0], file)] if file else plans

    def import_blueprint_code(self):
        """A code from the website's Schmiedeplan; one already on the clipboard is filled in."""
        try:
            clipboard = self.window.clipboard_get()
        except tk.TclError:
            clipboard = ""
        pasted = clipboard.strip() if is_code(clipboard) or short_link_key(clipboard) else ""
        code = self.ask_text("Blueprint", self.text(
            "Blueprint-Code (BSBP2. …) oder Kurzlink (buildschmiede.de/b/…) aus dem Schmiedeplan einfügen",
            "Paste a Blueprint code (BSBP2. …) or short link (buildschmiede.de/b/…) from the Schmiedeplan"), pasted)
        if not code:
            return
        if not (link := short_link_key(code)):
            self.accept_import(lambda: import_code(code))
            return
        # The website may take seconds: the editor and the HUD go on meanwhile.
        self.give_status("Der Kurzlink wird geladen …", "The short link is loading …")
        self.app.fetch_link_page(link, lambda page: self.window.winfo_exists() and self.accept_import(
            lambda: import_code(code, page=page)))

    def copy_code(self):
        """The plan as a Blueprint code on the clipboard, for the website's import field."""
        if not self.prepare_save():
            return
        try:
            code = blueprint_code(blueprint_document(self.build))
        except ValueError as error:
            self.error(error)
            return
        self.window.clipboard_clear()
        self.window.clipboard_append(code)
        self.give_status(f"Blueprint-Code kopiert ({len(code)} Zeichen). Auf der Website beim Build-Import einfügen.",
                         f"Blueprint code copied ({len(code)} characters). Paste it into the website's build import.")

    def pob_export(self):
        """The plan as a Path of Building 2 build, one loadout per phase; None after an error."""
        from poe2_pob_export import pob_export

        if not self.prepare_save():
            return None
        try:
            return pob_export(self.build)
        except ValueError as error:
            self.error(error)
            return None

    def copy_pob_code(self):
        """The plan as a PoB2 code on the clipboard, for PoB2's Import from code."""
        if not (result := self.pob_export()):
            return
        self.window.clipboard_clear()
        self.window.clipboard_append(result["code"])
        count = len(result["loadouts"])
        self.give_status(f"PoB2-Code kopiert ({count} Loadout{'s' if count != 1 else ''}). "
                         "In PoB2: Import/Export Build › Import from code.",
                         f"PoB2 code copied ({count} loadout{'s' if count != 1 else ''}). "
                         "In PoB2: Import/Export Build › Import from code.")

    def export_pob_file(self):
        """The plan as a PoB2 build file, by default in PoB2's build folder so its build list shows it."""
        if not (result := self.pob_export()):
            return
        folder = Path.home() / "Documents" / "Path of Building (PoE2)" / "Builds"
        basename = re.sub(r'[^\w -]', '_', self.build["name"]).strip(" .") or "Build"
        file = filedialog.asksaveasfilename(parent=self.window, title=self.text("Als PoB2-Datei speichern",
                                                                                "Save as PoB2 file"),
                                            initialdir=str(folder) if folder.is_dir() else None,
                                            defaultextension=".xml", initialfile=basename + ".xml",
                                            filetypes=[("Path of Building 2", "*.xml")])
        if not file:
            return
        try:
            Path(file).write_bytes(result["xml"])
        except OSError as error:
            self.error(error)
        else:
            self.give_status("PoB2-Datei gespeichert. PoB2 zeigt sie in seiner Build-Liste.",
                             "PoB2 file saved. PoB2 lists it among its builds.")

    def accept_import(self, reader):
        written = []
        try:
            plans = self.with_planner_gems(reader())
            if not self.discard():
                return
            for build in plans:
                key = next((ident for ident, plan in self.store.plans.items() if plan == build), None)
                key = key or self.store.save(build, origin="imported")
                self.app.update_imported_build(key)
                written.append(key)
        except (OSError, ValueError) as error:
            self.error(error)
        if written:
            self.load(self.store.plans[written[0]], written[0])
            self.give_status(f"{len(written)} Build(s) importiert. In Suche → Builds verfügbar.",
                             f"{len(written)} build(s) imported. Available in Search → Builds.")
            if len(plans) == 1 and plans[0].get("importFormat") == "pob2-active" and plans[0].get("gems"):
                self.give_status("Aktives PoB2-Setup importiert · Ausrüstung, Gemmen und Passivbaum.",
                                 "Active PoB2 setup imported · gear, gems and passive tree.")
            elif len(plans) == 1 and plans[0].get("importFormat") == "pob2-active":
                self.give_status("Aktives PoB2-Setup importiert · Ausrüstung und Passivbaum, ohne Gemmen.",
                                 "Active PoB2 setup imported · gear and passive tree, without gems.")
            missing = {node for plan in plans for setup in (plan, *(p["setup"] for p in plan.get("phases", [])))
                       if isinstance(setup.get("unresolvedGamePassives"), list)
                       for node in setup["unresolvedGamePassives"] if isinstance(node, str)}
            if missing:
                preview = ", ".join(sorted(missing)[:3]) + (" …" if len(missing) > 3 else "")
                self.give_status(f"Importiert. {len(missing)} Passiv-IDs ohne Knoten im Offline-Baum ({preview}). Alle IDs sind im Plan gespeichert.",
                                 f"Imported. {len(missing)} passive IDs have no node in the offline tree ({preview}). All IDs are saved in the plan.")

    def export_build(self):
        if not self.prepare_save():
            return
        basename = re.sub(r'[^\w -]', '_', self.build["name"]).strip(" .") or "Build"
        file = filedialog.asksaveasfilename(parent=self.window, title=self.text("Plan exportieren", "Export plan"),
                                            defaultextension=".json", initialfile=basename + ".json",
                                            filetypes=[("Buildschmiede JSON", "*.json")])
        if file:
            try:
                export_plan(self.build, file, website_language=self.language)
            except (OSError, ValueError) as error:
                self.error(error)
            else:
                self.give_status("Bearbeitbare JSON-Datei exportiert.", "Editable JSON file exported.")


class BuildImportInterfaceWindow(PlanWindow, BuildImportWorkspaceMixin, BuildImportPhaseRailMixin,
                                 BuildImportInventoryMixin, BuildImportGemsMixin, BuildImportGuideMixin):
    """The editor. It has a window of its own, or with a host (poe2_blueprint_window.BlueprintWindow) a page in the
    host's window: host.window, host.pages (the page's parent), host.looks, host.ui_scale and host.notice, host.ask() for
    its questions, host.read() for the way back, host.close() and host.plan_saved(). The page looks different
    (poe2_blueprint_edit.PlanEditor) and works the same."""

    page_row, first_page, page_tones = PAGE_ROW, OVERVIEW, ("page", "selected")
    margins, tree_margins = (12, 10, 12, 4), (0, 4, 0, 0)  # around the open page, within the tree's
    note_edge = 0  # beside and half of it below the line with the phase's note
    button_points, field_points = 9, 10

    def __init__(self, app, host=None):
        self.host = host
        self.app = app
        self.language = app.language
        # The Runbook theme on the window ground of the second-monitor mode; the chrome follows the options window.
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        self.style_key = self.app_style(app)
        self.store = app.build_import_store
        self.data = catalogue()
        self.key, self.phase = None, -1
        self.hud_source_key = None
        self.build = new_plan()
        self.checkpoint = deepcopy(self.build)
        if host is None:
            self.open_window(app)
        else:
            self.window, self.ui_scale = host.window, host.ui_scale
            self.palette = round_palette(self.palette)
            self.looks = PlanLooks.of(self.window, self.palette, host.looks.family, self.ui_scale,
                                      heading_family=host.looks.heading_family, native=host.looks.native)
            self.looks.flat = True
            if hasattr(self.theme, "_replace"):
                self.theme = self.theme._replace(edge=mix_color(self.palette.shell, self.palette.text, .1))
        theme = self.theme
        self.styles()
        self.images = []
        self.dirty, self.dirty_job = False, None
        self.asc_labels = self.data.get("ascendancyLabelsDe", {}) if self.language == "de" else {}
        content = self.content = ttk.Frame(self.window if host is None else host.pages, style="BuildImport.TFrame")
        if host is None:
            # Dragging or resizing with the mouse lays the content out once on release, not on every step.
            self.steady = SteadyLayout(self.window, content, getattr(app, "native", None))
        # Messages rise briefly at the bottom of the window instead of sitting in a footer line.
        self.notice = Notice(content, self.looks) if host is None else host.notice
        self.status = self.notice.label
        self.make_toolbar(content)
        self.make_page_row(content)

        body = tk.Frame(content, bg=self.palette.shell)
        body.pack(fill="both", expand=True)
        if (side := self.make_sidebar(body)) is not None:
            side.pack(side="left", fill="y")
        main = ttk.Frame(body, padding=self.margins, style="BuildImport.TFrame")
        main.pack(side="left", fill="both", expand=True)
        self.guide_line = ""
        self.guide_link = RoundButton(main, radius=14, ground=self.palette.shell, anchor="w", justify="left",
                                      cursor="hand2", relief="flat", bd=0,
                                      highlightthickness=0, padx=14, pady=5, bg=theme.field_color, fg=theme.text,
                                      activebackground=mix_color(theme.field_color, theme.text, .1),
                                      activeforeground=theme.text,
                                      command=lambda: self.show_guide_topic(self.tabs.index("current")))
        # The page row above picks the page; the notebook only holds the pages.
        self.tabs = ttk.Notebook(main, style="Pages.BuildImport.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        pages = [ttk.Frame(self.tabs, padding=12) for _ in TABS]
        for page, (de, en, glyph, color) in zip(pages, TABS):
            self.tabs.add(page, text=self.text(de, en), compound="left", image=self.icon(glyph, color, 18))
        pages[2].configure(padding=self.tree_margins)
        self.make_items(pages[0])
        self.make_gems(pages[1])
        self.tree = BuildImportTree(self, pages[2])
        self.make_phases(pages[3])
        if self.first_page == OVERVIEW:
            overview = ttk.Frame(self.tabs, padding=(18, 12))
            self.tabs.add(overview, text=self.text("Übersicht", "Overview"))
            self.make_overview(overview)
        self.apply_palette(content)
        self.show_saved()
        self.refresh()
        self.tabs.bind("<<NotebookTabChanged>>", self.tab_changed)
        self.guide_link.bind("<Configure>", self.fit_guide_link, add="+")
        self.tabs.select(self.first_page)
        self.mark_page()
        self.window.bind("<Destroy>", self.window_destroyed, add="+")
        self.watch_changes()
        if host is not None:
            return
        self.window.bind("<Control-s>", self.save_shortcut)
        self.window.bind("<Escape>", lambda _event: self.toggle_full_screen(leave=True))
        self.window.lift()
        # Every window of the interface wears the theme up to its title bar, here in the toolbar's colour.
        self.looks.dress(self.window, caption=self.palette.bar)

    def menu(self, owner):
        return PlanMenu(owner, self.looks)

    def unsaved(self):
        """Whether the plan differs from its last saved or loaded state. The open phase is navigation."""
        current = {**self.build, "name": self.name.get().strip()}
        saved = dict(self.checkpoint)
        current.pop("phaseId", None)
        saved.pop("phaseId", None)
        return current != saved

    def watch_changes(self):
        """Mark the save button while the plan has unsaved changes."""
        self.dirty_job = None
        dirty = self.unsaved()
        if dirty != self.dirty:
            self.dirty = dirty
            self.save_button.configure(text=("● " if dirty else "") + self.save_label)
            self.show_saved_state()
        self.values_changed()
        self.dirty_job = self.window.after(700, self.watch_changes)

    def window_destroyed(self, event):
        if event.widget is not self.window:
            return
        for job in ("dirty_job", "values_job"):
            if getattr(self, job, None) is not None:
                self.window.after_cancel(getattr(self, job))
                setattr(self, job, None)

    def save_shortcut(self, _event):
        self.save()
        return "break"

    def icon(self, name, color, size=15):
        image = hud_icon(self.window, name, size, color)
        self.images.append(image)
        return image

    def tab_changed(self, _event=None):
        tab = self.tabs.index("current")
        if tab == 3:
            self.refresh_phases()
        self.mark_page()
        self.refresh_guide_link()
        self.update_counts()

    def tree_changed(self):
        """A passive edit changes the tab count and what this phase adds to the one before."""
        self.update_counts()
        self.refresh_phase_picker()

    def update_counts(self):
        """Show in each tab how much of the current phase it holds."""
        counts = (sum(bool(item) for item in self.setup.get("gear", {}).values()),
                  len(self.setup.get("gems", [])), len(tree_nodes(self.setup)), 0)
        for page, (de, en, _, _), count in zip(self.tabs.tabs(), TABS, counts):
            self.tabs.tab(page, text=self.text(de, en) + (f"  {count}" if count else ""))
        for index, de, en in self.page_row:
            count = counts[index] if index < len(counts) else 0
            self.page_pills[index].button.configure(text=self.text(de, en))
            self.page_pills[index].set_count(count)
        self.schedule_values()

    def refresh_guide_link(self):
        tab = self.tabs.index("current")
        excerpt = self.guide_excerpt(tab) if tab < 3 else ""
        self.guide_line = " ".join(excerpt.split())
        if excerpt:
            self.fit_guide_link()
            self.guide_link.pack(side="bottom", fill="x", before=self.tabs, padx=self.note_edge,
                                 pady=(5, self.note_edge // 2))
        else:
            self.guide_link.pack_forget()

    def fit_guide_link(self, event=None):
        """The start of the phase's note, as many whole words as the button beside the sidebar has room for."""
        button, words = self.guide_link, self.guide_line.split()
        # The button learns a new width of the window before the pages do.
        width = event.width if event is not None else self.tabs.winfo_width() - 2 * self.note_edge
        room = width - 2 * sum(button.winfo_pixels(button.cget(option)) for option in ("padx", "bd"))
        measure = tkfont.Font(root=button, font=button.cget("font")).measure

        def start(count):
            return (self.text("Phasenhinweis", "Phase note") + "   ·   " + " ".join(words[:count])
                    + ("…" if count < len(words) else "") + "   →")
        line = start(len(words))
        if len(words) > 1 and measure(line) > room:
            # Halving takes 8 measurements for 200 words; one word less at a time took 200 while the window is drawn
            # larger or smaller (23.12.2026: 14 to 68 ms a step, now below 1).
            line = start(max(1, bisect_right(range(1, len(words)), room, key=lambda count: measure(start(count)))))
        if button.cget("text") != line:
            button.configure(text=line)

    def open_guide_target(self, kind, ident):
        tab = {"item": 0, "group": 1, "gem": 1, "node": 2}.get(kind)
        if tab is None:
            return False
        self.tabs.select(tab)
        if kind == "item":
            found = self.focus_slot(ident)
        elif kind == "node":
            found = self.tree.open_node(str(ident))
        else:
            found = self.focus_guide_gem(kind, ident)
        if not found:
            self.give_status("Der Verweis ist in diesem Setup oder Katalog nicht aufgelöst.",
                             "This reference could not be found in this setup or catalogue.")
        return found

    def open_hud_section(self, phase_id, section, target=None, tree_scope=None):
        """Navigate the current draft without reloading it or recording a passive allocation."""
        phases = self.build["phases"]
        if phases:
            index = next((i for i, row in enumerate(phases) if row["id"] == phase_id), None)
            if index is None:
                self.give_status("Diese Runbook-Phase ist in deinem Entwurf nicht mehr vorhanden.",
                                 "This Runbook phase is no longer present in your draft.")
                return
            self.select_phase(index)
        if section is None:
            return
        choices = {"craft": 0, "skills": 1, "passives": 2}
        self.tabs.select(choices[section])
        if section == "craft" and target:
            self.open_guide_target("item", target)
        elif section == "passives":
            scope = {"main": "main", "weaponSet1": "I", "weaponSet2": "II", "ascendancy": "asc"}.get(tree_scope)
            if scope and self.tree.scope != scope:
                self.tree.change_scope(scope)
            if target:
                self.open_guide_target("node", target)

    def styles(self):
        style = ttk.Style(self.window)
        theme = self.theme
        style.configure("BuildImport.TFrame", background=theme.panel)
        style.configure("BuildImport.TLabel", background=theme.panel, foreground=theme.text)
        # No frames: what clam would draw as one takes the colour of the surface.
        edges = dict(bordercolor=theme.control, lightcolor=theme.control, darkcolor=theme.control)
        faint = mix_color(theme.text, theme.control, .6)
        style.configure("BuildImport.TNotebook", background=theme.panel, **edges)
        flat = dict(bordercolor=theme.panel, lightcolor=theme.panel, darkcolor=theme.panel)
        style.configure("Pages.BuildImport.TNotebook", background=theme.panel, borderwidth=0, tabmargins=0,
                        padding=0, **flat)
        style.layout("Pages.BuildImport.TNotebook.Tab", [])
        colors = self.palette
        style.configure("Heading.BuildImport.TLabel", foreground=theme.accent,
                        font=(chrome_family(self.app, heading=True), 12, "bold"))
        style.configure("Muted.BuildImport.TLabel", foreground=colors.muted)
        style.configure("Footer.BuildImport.TFrame", background=colors.bar)
        style.configure("Footer.BuildImport.TLabel", background=colors.bar, foreground=colors.muted,
                        font=(chrome_family(self.app), 9))
        style.configure("BuildImport.TNotebook.Tab", background=theme.panel, foreground=colors.muted,
                        padding=(10, 6), **edges)
        style.map("BuildImport.TNotebook.Tab", background=[("selected", theme.active), ("active", theme.control)],
                  foreground=[("selected", theme.accent), ("active", theme.text)], padding=[("selected", (10, 6))],
                  expand=[("selected", (0, 0, 0, 0))])
        style.configure("BuildImport.TButton", background=theme.control, foreground=theme.text,
                        anchor="center", padding=(8, 4), **edges)
        style.map("BuildImport.TButton", background=[("active", theme.active)],
                  bordercolor=[("active", theme.accent)], foreground=[("disabled", faint), ("active", theme.text)])
        style.configure("Primary.BuildImport.TButton", background=theme.selection_color, foreground=theme.selection_text,
                        bordercolor=theme.accent, font=(chrome_family(self.app), 10, "bold"))
        style.map("Primary.BuildImport.TButton", background=[("active", theme.accent), ("!disabled", theme.selection_color)],
                  foreground=[("disabled", faint), ("!disabled", theme.selection_text)])
        # ttk also takes the padding off each row: 8 above and below left 20 of 36 pixels, and the names of the gems lost
        # their lower ends at 150 % (23.12.2026).
        line = tkfont.Font(root=self.window, font=style.lookup("Gems.BuildImport.Treeview", "font") or "TkDefaultFont")
        style.configure("Gems.BuildImport.Treeview", background=theme.control, fieldbackground=theme.control,
                        foreground=theme.text, rowheight=max(36, line.metrics("linespace") + 6), indent=3,
                        relief="flat", padding=(8, 0), **edges)
        style.map("Gems.BuildImport.Treeview", background=[("selected", theme.active)],
                  foreground=[("selected", theme.accent)])
        # Slim scrollbars as in the options window.
        thin = round(11 * getattr(self, "ui_scale", 1.0))
        for orient in ("Vertical", "Horizontal"):
            style.configure(f"BuildImport.{orient}.TScrollbar", troughcolor=theme.panel, background=theme.field_color,
                            arrowcolor=theme.accent, gripcount=0, arrowsize=thin, width=thin, **edges)
        style.configure("BuildImport.TMenubutton", background=theme.control, foreground=theme.text,
                        arrowcolor=theme.accent, padding=(6, 4), **edges)
        # Without a map clam paints an open menu button light grey under the light label.
        style.map("BuildImport.TMenubutton", background=[("pressed", theme.active), ("active", theme.active)],
                  foreground=[("disabled", faint), ("!disabled", theme.text)],
                  bordercolor=[("pressed", theme.accent), ("active", theme.accent)])
        for widget in ("TEntry", "TCombobox", "TSpinbox"):
            name = f"BuildImport.{widget}"
            style.configure(name, fieldbackground=theme.field_color, background=theme.control,
                            foreground=theme.text, arrowcolor=theme.accent, **edges,
                            insertcolor=theme.text, selectbackground=theme.selection_color,
                            selectforeground=theme.selection_text)
            style.map(name, fieldbackground=[("readonly", theme.field_color)],
                      foreground=[("disabled", faint), ("readonly", theme.text)])
        style.configure("Name.BuildImport.TEntry", fieldbackground=colors.rail, foreground=theme.text,
                        bordercolor=colors.rail, lightcolor=colors.rail, darkcolor=colors.rail, padding=(2, 1),
                        insertcolor=theme.text, selectbackground=theme.selection_color,
                        selectforeground=theme.selection_text)
        style.map("Name.BuildImport.TEntry", bordercolor=[("focus", theme.accent), ("hover", theme.edge)],
                  lightcolor=[("focus", theme.accent)])

    def apply_palette(self, widget):
        """Give every plain widget of a page or dialog the interface's look; styled widgets keep theirs."""
        looks = self.looks
        style = str(widget.cget("style")) if isinstance(widget, ttk.Widget) else ""
        own = style.startswith(looks.prefix)
        if isinstance(widget, ttk.Scrollbar):
            if not own and not style.startswith("Plan"):
                widget.configure(style=looks.scrollbar(ground_of(widget.master), str(widget.cget("orient"))))
        elif isinstance(widget, ttk.Button):
            if style in ("", "TButton", "BuildImport.TButton", "Primary.BuildImport.TButton"):
                tone = "primary" if style.startswith("Primary") else "plain"
                widget.configure(style=looks.button(tone, ground_of(widget.master), size=self.button_points), cursor="hand2")
        elif isinstance(widget, (ttk.Entry, ttk.Combobox, ttk.Spinbox)):
            if not style.startswith("Plan"):
                ground = ground_of(widget.master)
                if isinstance(widget, ttk.Combobox):
                    widget.configure(style=looks.combobox(ground))
                    looks.dropdown(widget)
                elif isinstance(widget, ttk.Spinbox):
                    widget.configure(style=looks.spinbox(ground))
                else:
                    widget.configure(style=looks.entry(ground))
            # Input fields speak the theme's font too, unless they were given their own.
            if str(widget.cget("font")) in ("", "TkTextFont"):
                widget.configure(font=(chrome_family(self.app), self.field_points))
        elif isinstance(widget, (ttk.Frame, ttk.Label, ttk.Menubutton)):
            if not style:
                widget.configure(style=f"BuildImport.{widget.winfo_class()}")
        elif isinstance(widget, (tk.Listbox, tk.Text)) and not getattr(widget, "build_import_colors", False):
            colors = self.palette
            widget.configure(background=self.theme.field_color, foreground=self.theme.text, relief="flat",
                             selectbackground=colors.tones["selected"][0], selectforeground=colors.accent,
                             highlightthickness=0)
            if not hasattr(widget, "round_own"):
                round_off(widget, looks.px(10))
            if isinstance(widget, tk.Text):
                widget.configure(insertbackground=self.theme.text)
        for child in widget.winfo_children():
            self.apply_palette(child)

    def text(self, german, english, hybrid=None):
        """hybrid: where the names of poe2_language.HYBRID_NAMES are not enough."""
        return hybrid if hybrid is not None and self.language == "hybrid" else pair_text(german, english, self.language)

    @property
    def setup(self):
        return self.build["phases"][self.phase]["setup"] if self.phase >= 0 else self.build

    @property
    def classes(self):
        return planner_tree()["classes"]

    @property
    def class_labels(self):
        return {key: CLASS_LABELS_DE.get(key, key) if self.language == "de" else key for key in self.classes}

    def ask(self, title, message, accept, *, danger=False):
        return self.host.ask(title, message, accept, danger=danger) if self.host is not None else \
            super().ask(title, message, accept, danger=danger)

    def give_status(self, german, english, hybrid=None):
        self.notice.show(self.text(german, english, hybrid))

    def show_saved(self):
        bundled = getattr(self.app, "bundled_plans", {})
        self.saved_ids = [*self.store.plans, *bundled]
        local = self.text("Lokal", "Local")
        values = [self.saved_label, *(f'{local} · {row["name"]}' for row in self.store.plans.values()),
                  *("Guide · " + row["name"] for row in bundled.values())]
        self.saved.configure(values=values)
        self.saved_names = values
        key = self.key or self.hud_source_key
        self.saved.chosen = 1 + self.saved_ids.index(key) if key in self.saved_ids else 0
        self.saved.current(self.saved.chosen)
        self.fit_toolbar()
        self.plan_menu.entryconfigure(self.delete_entry, state="normal" if self.key in self.store.plans else "disabled")
        self.show_saved_state()

    def delete_saved(self):
        plan = self.store.plans.get(self.key)
        if not plan or self.key in getattr(self.app, "bundled_plans", {}):
            return
        if self.ask(self.text("Lokalen Build löschen", "Delete local build"),
                    self.text(f"„{plan['name']}“ von diesem Gerät löschen?", f"Delete “{plan['name']}” from this device?"),
                    self.text("Löschen", "Delete"), danger=True):
            try:
                self.app.delete_imported_build(self.key)
            except OSError as error:
                self.error(error)

    def build_deleted(self, key):
        if self.key == key:
            self.load(new_plan())
            self.give_status("Lokaler Build gelöscht.", "Local build deleted.")
        else:
            self.show_saved()

    def discard(self):
        unsaved = self.unsaved()
        self.build["name"] = self.name.get().strip()
        return not unsaved or self.ask(
            self.text("Ungespeicherte Änderungen", "Unsaved changes"),
            self.text("Dein Plan hat Änderungen, die noch nicht gespeichert sind. Verwerfen?",
                      "Your plan has changes that are not saved yet. Discard them?"),
            self.text("Verwerfen", "Discard"), danger=True)

    def close(self):
        if self.host is not None:
            self.host.close()
        elif self.discard():
            self.window.destroy()

    @staticmethod
    def app_style(app):
        return app.theme, getattr(app, "font_style", None), app.language

    def restyle(self):
        """Follow a new theme, font or language of the Runbook. Returns the window that is open afterwards."""
        if not self.window.winfo_exists() or self.style_key == self.app_style(self.app):
            return self
        return self.relocalize()

    def relocalize(self):
        """Rebuild translated and themed widgets, keeping the unsaved document and its navigation."""
        other = type(self)(self.app)
        self.carry_to(other)
        take_window(self.window, other.window)
        if int(self.window.attributes("-fullscreen")):
            other.toggle_full_screen()
        # Keep the place in the window stack: a theme picked in the options stays in front.
        other.window.lower(self.window)
        self.window.destroy()
        return other

    def carry_to(self, other):
        """Hand the unsaved document and the place in it to a new editor."""
        other.key, other.hud_source_key = self.key, self.hud_source_key
        other.build, other.checkpoint, other.phase = self.build, self.checkpoint, self.phase
        other.name.set(self.name.get())
        other.weapon_set, other.gear_slot = self.weapon_set, self.gear_slot
        other.guide_topic = self.guide_topic
        other.show_saved()
        other.refresh()
        other.refresh_gems(self.selected_index(self.gems) or 0)
        socket = self.selected_index(self.socket_list)
        if socket is not None and other.socket_list.exists(str(socket)):
            other.socket_list.selection_set(str(socket))
            other.show_socket()
        other.tree.set_scope(self.tree.scope, home=False)
        other.tree.selected, other.tree.history = self.tree.selected, self.tree.history
        other.tree.center, other.tree.zoom = self.tree.center, self.tree.zoom
        other.tree.fit_on_draw = self.tree.fit_on_draw
        other.tree.show_details()
        other.tabs.select(self.tabs.index("current"))

    def load(self, build, key=None, *, hud_source_key=None):
        self.key, self.build = key, deepcopy(build)
        self.hud_source_key = hud_source_key
        self.build.setdefault("phases", [])
        # Every setup gets its empty fields now, so switching phases never counts as an edit.
        for setup in (self.build, *(row["setup"] for row in self.build["phases"] if isinstance(row.get("setup"), dict))):
            for field, value in blank_setup().items():
                setup.setdefault(field, value)
        self.phase = next((i for i, phase in enumerate(self.build["phases"]) if phase["id"] == build.get("phaseId")),
                          0 if self.build["phases"] else -1)
        self.guide_topic = ("overview" if self.build.get("editorial") or any(self.build.get(field)
                            for field in WEBSITE_TOPICS.values()) else "general")
        self.name.set(build["name"])
        self.show_saved()
        self.refresh()
        self.checkpoint = deepcopy(self.build)

    def new(self):
        if self.discard():
            self.load(new_plan())
            self.tabs.select(2)
            self.give_status("Leerer Plan geöffnet.", "Blank plan opened.")

    def open_saved(self, _event=None):
        index = self.saved.current() - 1
        if index >= 0 and self.discard():
            key = self.saved_ids[index]
            if key in self.store.plans:
                self.load(self.store.plans[key], key)
            else:
                self.load(self.app.bundled_plans[key], hud_source_key=key)
                self.give_status("Guide als Entwurf geöffnet. Speichern legt eine eigene Kopie an.",
                                 "Guide opened as a draft. Save to create your own copy.")
        else:
            self.show_saved()

    def show_values(self):
        """Life, mana, Spirit and defences of the open phase from the website's Rechenkern."""
        from poe2_build_values_ui import BuildValues

        BuildValues(self)

    def prepare_save(self):
        self.build["name"] = self.name.get().strip()
        if not self.build["name"]:
            self.give_status("Gib deinem Plan einen Namen, um ihn zu speichern.", "Give your plan a name to save it.")
            self.name_entry.focus_set()
            return False
        return self.flush()

    def flush(self):
        """What still stands in a field goes into the plan; False when it cannot."""
        self.build["name"] = self.name.get().strip()
        tab = self.tabs.index("current")
        if tab == 0:
            self.save_slot()
        elif tab == 1 and self.save_gem() is False:
            return False
        elif tab == 3:
            self.save_phase_notes()
        return True

    def save(self):
        if not self.prepare_save():
            return False
        try:
            self.key = self.store.save(self.build, self.key)
        except (OSError, ValueError) as error:
            self.error(error)
            return False
        self.app.update_imported_build(self.key)
        self.checkpoint = deepcopy(self.build)
        self.show_saved()
        if self.host is not None:
            self.host.plan_saved()
        self.give_status("Plan lokal gespeichert.", "Plan saved locally.")
        return True

    def use_in_hud(self):
        if self.save():
            self.app.show_build_guide(self.key)
            self.give_status("Build im Runbook aktiv. Die Phase folgt deiner Charakterstufe.",
                             "Build active in Runbook. The phase follows your character level.")

    def refresh(self):
        for key, value in blank_setup().items():
            self.setup.setdefault(key, value)
        self.show_class()
        self.refresh_phase_picker()
        self.refresh_gear()
        self.refresh_gems()
        self.tree.refresh()
        self.refresh_phases()
        self.refresh_guide_link()
        self.update_counts()

    def show_class(self):
        class_name = self.setup.get("className", "")
        self.class_picker.configure(values=[self.text("Klasse wählen", "Choose class"), *self.class_labels.values()])
        self.class_picker.set(self.class_labels.get(class_name, class_name) or self.class_picker["values"][0])
        asc = self.setup.get("ascendancy", "")
        self.asc_ids = self.classes.get(class_name, {}).get("ascendancies", [])
        self.asc_picker.configure(values=[self.text("Aszendenz wählen", "Choose ascendancy"),
                                          *(self.asc_labels.get(key, key) for key in self.asc_ids)])
        self.asc_picker.set(self.asc_labels.get(asc, asc) or self.asc_picker["values"][0])
        self.phase_heading.configure(text=self.phase_caption())

    def pick_class(self, _event=None):
        index = self.class_picker.current()
        self.setup["className"] = list(self.class_labels)[index - 1] if index > 0 else ""
        self.setup["ascendancy"] = ""
        self.refresh()

    def pick_asc(self, _event=None):
        index = self.asc_picker.current()
        self.setup["ascendancy"] = self.asc_ids[index - 1] if index > 0 else ""
        self.show_portrait()
        self.tree.refresh()
        self.schedule_values()

    @staticmethod
    def listbox(parent, height=12):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        box = tk.Listbox(frame, height=height, exportselection=False, relief="flat", borderwidth=0)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        return box

    @staticmethod
    def replace_rows(box, rows, index=0):
        box.delete(0, "end")
        if rows:
            box.insert("end", *rows)
            choose = min(index, len(rows) - 1)
            box.selection_set(choose)
            box.see(choose)

    @staticmethod
    def field(parent, label, widget):
        ttk.Label(parent, text=label).pack(anchor="w", pady=(7, 2))
        widget.pack(fill="x")
        return widget

