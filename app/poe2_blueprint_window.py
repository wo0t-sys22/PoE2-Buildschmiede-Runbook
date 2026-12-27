"""The Blueprint planner's window: a start page, the reading view of a build with three tabs, and the editor
(poe2_blueprint_edit) as a page behind "Bearbeiten" (Fabi, 22.12.2026: start A, with B and C).

    poe2_blueprint_way.WayTab                "Dein Weg", opens first
    poe2_blueprint_character.CharacterTab    "Dein Charakter"
    poe2_blueprint_missing.MissingTab        "Was fehlt dir noch?"

The Runbook keeps it as app.build_import_interface. What it does not have itself (name, tree, gems, page_pills, …) it
hands to the editor, so callers of the old window need not know which page shows.
"""

from __future__ import annotations

import logging
from threading import Thread
import tkinter as tk
import webbrowser

from poe2_atlas_looks import fit, measure
from poe2_blueprint import short_link_key
from poe2_blueprint_art import disc
from poe2_blueprint_character import CharacterTab
from poe2_blueprint_data import BlueprintData, BlueprintProgress, Character, say, trade_link
from poe2_blueprint_edit import PlanEditor
from poe2_blueprint_missing import MissingTab
from poe2_blueprint_pieces import PlanTab
from poe2_blueprint_start import StartTab
from poe2_blueprint_way import WayTab
from poe2_build_import_interface import guide_address, import_plans, import_problem, import_text, known_guide, new_plan
from poe2_build_import_interface_controls import Notice, Pill, PlanLooks, PlanMenu, RoundCard, SteadyLayout
from poe2_build_import_interface_ui import BuildImportInterfaceWindow, PlanWindow, take_window
from poe2_build_import_interface_workspace import chrome_family, plan_palette, round_palette, \
    schmiedeplan_theme
from poe2_overlay_controls import brand_title, title_close
from poe2_overlay_theme_art import mix_color
from poe2_sheet import GOOD, GOOD_FILL, HeadBar, ModeTrack, RoundHint
from poe2_tool_dock import is_docked

TABS = (("way", "Dein Weg", "Your path", WayTab),
        ("character", "Dein Charakter", "Your character", CharacterTab),
        ("missing", "Was fehlt dir noch?", "What do you need?", MissingTab))
SECTION_TABS = {"craft": "character", "skills": "character", "passives": "way", None: "way"}
WATCH = 1000  # ms between two looks at the HUD's build and level
TEXT_WIDTH = 940  # of a page of text
ROOMY = 1400, 860  # what the pages need to show all they have; the first window is at least that large


class RoundNotice(Notice):
    """The Notice as a round filled tile at the top, where it covers no button. spot(width) says where it stands."""

    def __init__(self, parent, looks, spot):
        colors = looks.palette
        self.looks, self.job, self.spot = looks, None, spot
        fill = mix_color(colors.field, colors.text, .1)
        self.card = RoundCard(parent, looks, fill=fill, edge=fill, ground=colors.shell, padx=18, pady=8,
                              radius=looks.px(18))
        self.label = tk.Label(self.card.body, bg=fill, fg=colors.text, font=(looks.family, 12), justify="left",
                              anchor="w", wraplength=looks.px(640))
        self.label.pack(fill="x")
        for widget in (self.card, self.card.body, self.label):
            widget.bind("<Button-1>", lambda _event: self.hide(), add="+")

    def show(self, text, seconds=None):
        super().show(text, seconds)
        if text:
            self.card.place(**self.spot(self.card.winfo_reqwidth()))


class ExplainTab(PlanTab):
    """The guide's whole text of the phase or of the build, in the place of the tab it was opened from."""

    def build(self):
        owner, colors, px = self.owner, self.owner.palette, self.owner.px
        self.whole = False
        row = tk.Frame(self.frame, bg=colors.shell)
        row.pack(fill="x", pady=(0, px(14)))
        owner.pill(row, "‹  " + owner.text("Zurück", "Back"), owner.leave_explanation).pack(side="left",
                                                                                             padx=(0, px(14)))
        self.pills = {}
        for whole, label in ((False, owner.text("Diese Phase", "This phase")),
                             (True, owner.text("Der ganze Build", "The whole build"))):
            pill = self.pills[whole] = owner.pill(row, label, lambda whole=whole: self.choose(whole))
            pill.pack(side="left", padx=(0, px(6)))
        self.panel(self.draw).pack(fill="both", expand=True)

    def choose(self, whole):
        self.whole = whole
        self.refresh()
        self.panels[0].top()

    def refresh(self):
        for whole, pill in self.pills.items():
            pill.set_tone("signal" if whole == self.whole else "plain")
        super().refresh()

    def draw(self, sheet, width):
        owner, data, px = self.owner, self.owner.data, sheet.px
        phase = self.phase
        room, left = min(width - px(16), px(TEXT_WIDTH)), px(6)
        y = sheet.words(left, px(6), data.name if self.whole else phase.title, 20, "bold", width=room) + px(16)
        sections = data.about() if self.whole else phase.explanation
        if not sections:
            return sheet.words(left, y, owner.text("Dazu hat der Guide keinen Text.", "The guide has no text on this."),
                               13, fill=owner.palette.muted, width=room)
        soft = mix_color(owner.palette.text, sheet.ground, .1)
        for section in sections:
            y = sheet.words(left, y, section.title, 14, "bold", width=room) + px(6)
            for paragraph in section.paragraphs:
                y = sheet.words(left, y, paragraph, 13, fill=soft, width=room) + px(8)
            y += px(14)
        return y


class BlueprintWindow(PlanWindow):
    """The window, and what its tabs may use. A tab is a poe2_blueprint_pieces.PlanTab with this as its owner:

    data, phase             the read model (poe2_blueprint_data.BlueprintData) and the index of the open phase
    here                    the index of the phase the player is in; None while the build does not run in the HUD
    level, league           the character's level in the HUD (None: unknown), the trade league
    text(de, en, hybrid)    a text in the reader's language (poe2_blueprint_data.say)
    palette, looks, px, font(size, weight), hint        what Sheet, Panel and Pill draw with
    pill(parent, text, command)                         a round button of the window

    select_phase(index)     another phase, for all tabs
    pick("character")       another tab
    set_done(step.id, on)   ticks one of data.news(phase).steps and draws the tabs again
    explain()               the guide's whole text of the phase ("Ganze Erklärung"), with a way back
    open_trade(item)        the trade site's search in the browser
    craft(index, slot)      the crafting workbench with the item of a phase as its goal
    edit(section, target)   the editor at that place: "craft" and a slot, "skills", "passives" and a passive
    import_character()      asks for the player's own character; forget_character() drops it
    notify(text)            a short message at the top
    """

    def __init__(self, app, *, other=None):
        """Opens with the build that runs in the HUD, where there is one. other: the window it takes over from after a
        change of theme, font or language."""
        self.app, self.language = app, app.language
        self.theme, self.palette = schmiedeplan_theme(app.theme), plan_palette(app.theme)
        self.style_key = BuildImportInterfaceWindow.app_style(app)
        self.store = app.build_import_store
        self.progress = BlueprintProgress(self.store.directory.parent)
        self.character_plan = self.progress.character()
        # The open plan, as long as the editor does not hold it.
        self.plan = self.plan_key = self.plan_source = None
        self.editor, self.held = None, False
        self.data, self.phase, self.mode, self.explaining = None, 0, TABS[0][0], False
        self.page, self.start_tab, self.views, self.stale = "", None, {}, set()
        self.job = self.seen = self.fetching = None
        place = self.open_window(app)
        self.window.configure(bg=self.palette.shell)
        self.restore_size(*place)
        self.px, self.family = self.looks.px, chrome_family(app)
        self.round_looks = self.make_round_looks()
        self.hint = RoundHint(self)
        self.build_pages()
        self.bind_keys()
        self.window.bind("<Destroy>", self.window_destroyed, add="+")
        if other is not None:
            self.take_over(other)
        elif not self.open_plan(self.hud_key):
            self.show_page("start")
        self.watch()
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    def __getattr__(self, name):
        if name.startswith("_") or "seen" not in self.__dict__:
            raise AttributeError(name)
        return getattr(self.edited(), name)

    # What the tabs draw with -------------------------------------------------------------------------------------

    def text(self, german, english, hybrid=None):
        return say(self.language, german, english, hybrid)

    def font(self, size=12, weight="normal"):
        return self.family, size, weight

    def make_round_looks(self):
        """The window's own buttons: fully round, without an edge (colour direction B)."""
        colors = round_palette(plan_palette(self.app.theme))
        tones = {**colors.tones, "running": (GOOD_FILL, GOOD_FILL, GOOD, mix_color(GOOD_FILL, GOOD, .1))}
        looks = PlanLooks.of(self.window, colors._replace(line=colors.card, tones=tones), self.family, self.ui_scale,
                             heading_family=self.looks.heading_family, native=self.looks.native)
        looks.radius = self.px(19)
        return looks

    def pill(self, parent, text, command=None, *, tone="plain", menu=None, padx=18):
        return Pill(parent, text, command, looks=self.round_looks, tone=tone, size=12, padx=padx, pady=6, menu=menu)

    def notify(self, text):
        self.notice.show(text)

    def give_status(self, german, english):
        self.notify(self.text(german, english))

    # The open plan -----------------------------------------------------------------------------------------------

    @property
    def build(self):
        return self.editor.build if self.held else self.plan

    @property
    def key(self):
        return self.editor.key if self.held else self.plan_key

    @property
    def hud_source_key(self):
        return self.editor.hud_source_key if self.held else self.plan_source

    @property
    def ident(self):
        """What ticks and the last phase are kept under."""
        return self.key or self.hud_source_key or (self.build or {}).get("id") or ""

    @property
    def hud_key(self):
        return getattr(self.app, "build_id", "") or ""

    @property
    def running(self):
        """Whether the HUD shows this very plan."""
        return bool(self.hud_key) and self.hud_key == (self.key or self.hud_source_key) and not self.unsaved()

    @property
    def level(self):
        level = ((getattr(self.app, "state", None) or {}).get("levelCheck") or {}).get("characterLevel")
        return level if isinstance(level, int) else None

    @property
    def here(self):
        return self.data.phase_at(self.level) if self.data and self.level and self.running else None

    @property
    def league(self):
        from poe2_device_strip import trade_league

        return trade_league(self.app)

    @property
    def character(self):
        """The player's own character as a Setup, None without one."""
        if self.data is not None:
            return self.data.character
        return Character(self.character_plan, self.language) if self.character_plan else None

    def open_plan(self, key):
        """A saved build or a guide by its key; False when there is none."""
        guides = getattr(self.app, "bundled_plans", {})
        if key in self.store.plans:
            plan, source = self.store.plans[key], None
        elif key in guides:
            plan, key, source = guides[key], None, key
        else:
            return False
        if self.discard():
            self.load(plan, key, hud_source_key=source)
        return True

    def load(self, build, key=None, *, hud_source_key=None):
        """Show a plan. One that is still empty opens in the editor."""
        self.plan, self.plan_key, self.plan_source, self.held = build, key, hud_source_key, False
        self.phase = None
        self.show_build()

    def new(self):
        if self.discard():
            self.load(new_plan())

    def read_build(self):
        self.data = BlueprintData(self.build, key=self.ident, language=self.language, progress=self.progress,
                                  character=self.character_plan)

    def show_build(self, back=False):
        """The read model and new tabs for the open plan, as it is now. back: from the editor, where a plan with
        nothing in it leads on to the start page."""
        self.read_build()
        if self.data.empty:
            self.start() if back else self.edit()
            return
        if self.phase is None:
            self.phase = self.first_phase()
        self.phase = max(0, min(self.phase, len(self.data.phases) - 1))
        for view in self.views.values():
            view.frame.destroy()
        self.views.clear()
        self.stale.clear()
        self.explaining = False
        self.progress.visit(self.ident, self.data.phases[self.phase].id)
        self.show_page("read")

    def first_phase(self):
        """Where the player is, else where the build was read last, else where the plan was saved."""
        if (here := self.here) is not None:
            return here
        found = (self.data.index_of(ident) for ident in (self.progress.phase(self.ident), self.build.get("phaseId")))
        return next((index for index in found if index is not None), 0)

    # Reading and editing -----------------------------------------------------------------------------------------

    def edited(self):
        """The editor with the open plan. It is made when it is first needed, and from then on holds the plan."""
        fresh = self.editor is None
        if fresh:
            self.editor = PlanEditor(self.app, host=self)
        if not self.held:
            self.held = True
            if self.plan is not None or not fresh:
                self.editor.load(self.plan or new_plan(), self.plan_key, hud_source_key=self.plan_source)
        return self.editor

    def edit(self, section=None, target=None, tree_scope=None):
        draft = self.key is None and self.hud_source_key
        editor = self.edited()
        phases = editor.build["phases"]
        if phases and self.data is not None:
            editor.select_phase(min(self.phase or 0, len(phases) - 1))
        if section is not None:
            editor.open_hud_section(phases[editor.phase]["id"] if phases else None, section, target, tree_scope)
        self.show_page("edit")
        if draft:
            self.give_status("Speichern legt eine eigene Kopie des Guides an.", "Saving creates your own copy.")

    def read(self):
        """Back from the editor: the plan as it stands there, saved or not."""
        if self.held:
            if not self.editor.flush():
                return
            self.phase = max(0, self.editor.phase)
        self.notice.hide()
        self.show_build(back=True)

    def start(self):
        """All builds."""
        if self.discard():
            self.notice.hide()
            self.plan = self.plan_key = self.plan_source = self.data = None
            self.held = False
            self.show_page("start")

    def unsaved(self):
        return self.held and self.editor.unsaved()

    def discard(self):
        return not self.held or self.editor.discard()

    def prepare_save(self):
        return not self.held or self.editor.prepare_save()

    def save(self):
        return self.edited().save()

    def plan_saved(self):
        """The editor saved: a guide's own copy takes the ticks along."""
        self.progress.adopt(self.hud_source_key or self.build.get("id"), self.key)
        if self.data is not None:
            self.data.key = self.ident
        self.show_head()

    def build_deleted(self, key):
        self.progress.forget(key)
        gone = key == self.key
        if self.editor is not None and (gone or self.held):
            self.editor.build_deleted(key)
        if gone:
            self.held = False
            self.start()
        elif self.page == "start":
            self.start_tab.refresh()

    def use_in_hud(self):
        if self.unsaved() or not (self.key or self.hud_source_key):
            self.edited().use_in_hud()
        else:
            self.app.show_build_guide(self.key or self.hud_source_key)
            self.give_status("Build im Runbook aktiv. Die Phase folgt deiner Charakterstufe.",
                             "Build active in Runbook. The phase follows your character level.")
        self.show_head()

    def open_hud_section(self, phase_id, section, target=None, tree_scope=None):
        """A link of the HUD: the phase and, for gear, skills or a passive, the place that shows it. Who is editing
        stays in the editor."""
        if self.page == "edit":
            self.editor.open_hud_section(phase_id, section, target, tree_scope)
            return
        index = self.data.index_of(phase_id)
        if index is None and self.build.get("phases"):
            self.give_status("Diese Runbook-Phase ist in deinem Entwurf nicht mehr vorhanden.",
                             "This Runbook phase is no longer present in your draft.")
            return
        self.select_phase(index or 0)
        view = self.pick(SECTION_TABS[section])
        if section is not None and not view.reveal(section, target, tree_scope):
            self.edit(section, target, tree_scope)

    # Ways in and out ---------------------------------------------------------------------------------------------

    def ask_source(self, title, done, message=None, accept=None, guides=False):
        """done(reader) with what reads the plans of a pasted code, link or file, unless that is cancelled. A short link
        is fetched beside the window, which stays in use meanwhile. guides: the page of a guide on buildschmiede.de
        opens that guide."""
        source = self.app.ask_build_source(title=title, message=message, accept=accept, parent=self.window,
                                           guides=guides)
        if source is None:
            return
        kind, value = source
        if guides and kind == "code" and guide_address(value):
            self.open_guide(value)
            return
        if kind == "file" or not short_link_key(value):
            done(lambda: import_plans(value) if kind == "file" else import_text(value))
            return
        found = []

        def fetch():
            try:
                found.append(import_text(value))
            except (OSError, ValueError) as error:
                found.append(error)

        def reader():
            if isinstance(found[0], Exception):
                raise found[0]
            return found[0]

        def wait():
            self.fetching = None if found else self.window.after(80, wait)
            if found:
                self.notice.hide()
                done(reader)
        Thread(target=fetch, name="blueprint-short-link", daemon=True).start()
        self.notice.show(self.text("Der Kurzlink wird geladen …", "The short link is loading …"), 60)
        wait()

    def open_guide(self, address, asked=False):
        """The guide behind a pasted address. One the Runbook does not know is looked for on the website once."""
        key = known_guide(address, self.app.companion.get("builds", ()))
        if asked:
            self.notice.hide()  # it said that the build is being looked for
        if key and self.open_plan(key):
            return
        if not asked and self.app.unknown_guide("code", address):
            self.notice.show(self.text("Build wird gesucht …", "Looking for the build …"), 60)
            self.app.fetch_new_guides(lambda: self.window.winfo_exists() and self.open_guide(address, True))
            return
        self.give_status(*import_problem("code", address))

    def paste_build(self):
        self.ask_source(self.text("Build einfügen", "Paste a build"), self.accept_import, guides=True)

    def import_character(self):
        self.ask_source(self.text("Dein Charakter", "Your character"), self.accept_character, self.text(
            "Füge den PoB2-Code deines Charakters ein, zum Beispiel von poe.ninja, oder wähle eine Datei.",
            "Paste the PoB2 code of your character, for example from poe.ninja, or choose a file."),
            self.text("Importieren", "Import"))

    def accept_character(self, reader):
        try:
            plan = reader()[0]
            if not any(any((setup.get("gear") or {}).values())
                       for setup in (plan, *(phase.get("setup") or {} for phase in plan.get("phases") or ()))):
                # Such as the Build Planner file of poe.ninja: it holds skills only and would empty every place.
                self.give_status("Darin steht keine Ausrüstung. Nimm den PoB2-Code deines Charakters.",
                                 "There is no gear in it. Use the PoB2 code of your character.")
                return
            self.progress.save_character(plan)
        except (OSError, ValueError, IndexError) as error:
            self.error(error)
            return
        self.take_character(plan)
        self.give_status("Dein Charakter ist importiert.", "Your character has been imported.")

    def forget_character(self):
        if not self.app.ask(self.text("Charakter entfernen", "Remove character"), self.text(
                "Deinen importierten Charakter von diesem Gerät entfernen?",
                "Remove the character you imported from this device?"), parent=self.window,
                accept=self.text("Entfernen", "Remove"), danger=True):
            return
        self.progress.forget_character()
        self.take_character(None)

    def take_character(self, plan):
        self.character_plan = plan
        if self.data is not None:
            self.read_build()
        self.refresh()

    def open_trade(self, item):
        url = trade_link(item, self.league, self.app)
        if not url:
            self.give_status("Dieses Item kennt die Trade-Suche noch nicht.", "Trade cannot search this item yet.")
            return
        try:
            if webbrowser.open(url):
                return
        except webbrowser.Error:
            pass
        self.give_status("Der Browser konnte nicht geöffnet werden.", "Could not open the browser.")

    def craft(self, index, slot):
        goal = self.data.bench(index, slot)
        if goal is None:
            self.give_status("Dieses Item lässt sich nicht craften.", "This item cannot be crafted.")
            return
        self.app.open_crafting_window()
        self.app.crafting_window.take_goal(*goal)

    # Pages -------------------------------------------------------------------------------------------------------

    def build_pages(self):
        colors, px = self.palette, self.px
        self.content = tk.Frame(self.window, bg=colors.shell)
        # Dragging or resizing with the mouse lays the content out once on release, not on every step.
        self.steady = SteadyLayout(self.window, self.content, getattr(self.app, "native", None))
        self.pages = tk.Frame(self.content, bg=colors.shell)
        self.pages.pack(fill="both", expand=True)
        self.pages.rowconfigure(0, weight=1)
        self.pages.columnconfigure(0, weight=1)
        self.notice = RoundNotice(self.content, self.looks, self.notice_spot)
        self.start_page, self.read_page = (tk.Frame(self.pages, bg=colors.shell) for _ in range(2))
        self.build_start_bar()
        self.start_stage = tk.Frame(self.start_page, bg=colors.shell)
        self.start_stage.pack(fill="both", expand=True, padx=px(8), pady=(px(8), px(4)))
        self.build_head()
        self.stage = tk.Frame(self.read_page, bg=colors.shell)
        self.stage.pack(fill="both", expand=True, padx=px(24), pady=(px(20), px(24)))
        # A tab must not set the size: Tk's grid leaves a new one unplaced, and the window empty, when the size it asks
        # for changes and is one pixel high (ArrangeGrid in tkGrid.c).
        self.stage.grid_propagate(False)
        self.stage.rowconfigure(0, weight=1)
        self.stage.columnconfigure(0, weight=1)

    def notice_spot(self, width):
        """Below the head; in the editor beside its tabs where there is room."""
        self.window.update_idletasks()
        if self.page == "edit" and (spot := self.editor.notice_spot(width)):
            return spot
        bar = {"start": self.start_bar, "edit": getattr(self.editor, "bar", None)}.get(self.page) or self.bar
        return {"relx": .5, "rely": 0, "x": 0, "y": bar.winfo_height() + self.px(12), "anchor": "n"}

    def build_start_bar(self):
        """The brand line, as on top of the other tool windows."""
        bar = self.start_bar = HeadBar(self.start_page, self, self.text("Blueprint-Planer", "Blueprint planner"))
        self.pill(bar, self.text("Web-Planer ↗", "Web planner ↗"), self.open_website).pack(side="right")

    def close_button(self, bar, *grips):
        """Windows: the bar is the title bar, its X at the right end (poe2_overlay_controls.title_close)."""
        return title_close(self.window, bar, *grips, looks=self.round_looks, points=12, pady=6)

    def show_page(self, page):
        self.page = page
        self.hint.hide()
        frames = {"start": self.start_page, "read": self.read_page,
                  "edit": self.editor.content if self.editor is not None else None}
        for name, frame in frames.items():
            if frame is not None and name != page:
                frame.grid_remove()
        frames[page].grid(row=0, column=0, sticky="nsew")
        if page == "start":
            if self.start_tab is None:
                self.start_tab = StartTab(self, self.start_stage)
                self.start_tab.frame.pack(fill="both", expand=True)
            else:
                self.start_tab.refresh()
        elif page == "read":
            self.show_head()
            self.pick(self.mode)
        planner, name = self.text("Blueprint-Planer", "Blueprint planner"), ""
        if page != "start":
            name = self.build.get("name") or ""
        self.window.title(brand_title(f"{planner} · {name}" if name else planner))

    def pick(self, mode):
        """Shows one of the three tabs, and builds it the first time."""
        self.mode, self.explaining = mode, False
        return self.show_view(mode)

    def explain(self):
        self.explaining = True
        self.show_view("explain")

    def leave_explanation(self):
        self.pick(self.mode)

    def show_view(self, name):
        self.hint.hide()
        if name not in self.views:
            kind = ExplainTab if name == "explain" else next(row[3] for row in TABS if row[0] == name)
            self.views[name] = kind(self, self.stage)
            self.stale.add(name)
        for other, view in self.views.items():
            if other != name:
                view.frame.grid_remove()
        view = self.views[name]
        view.frame.grid(row=0, column=0, sticky="nsew")
        if name in self.stale:
            self.stale.discard(name)
            view.refresh()
        self.track.show(name)
        return view

    def refresh(self):
        """Draws what shows again; the other tabs follow when they show."""
        self.stale = set(self.views)
        if self.page == "start":
            self.start_tab.refresh()
        elif self.page == "read":
            self.show_head()
            self.show_view("explain" if self.explaining else self.mode)

    def select_phase(self, index):
        index = max(0, min(index, len(self.data.phases) - 1))
        if index == self.phase:
            return
        self.phase = index
        self.progress.visit(self.ident, self.data.phases[index].id)
        self.refresh()
        for view in self.views.values():
            for panel in view.panels:
                panel.top()

    def step_phase(self, step):
        if self.page == "edit":
            self.editor.step_phase(step)
        elif self.page == "read":
            self.select_phase(self.phase + step)
        return "break"

    def set_done(self, step, value=True):
        self.data.set_done(self.phase, step, value)
        self.refresh()

    # The head ----------------------------------------------------------------------------------------------------

    def build_head(self):
        """Picture and name, tabs, phase, HUD, edit and share in one row; in a narrow window the tabs and the phase
        take a second one."""
        colors, px = self.palette, self.px
        bar = self.bar = tk.Frame(self.read_page, bg=colors.bar, padx=px(16), pady=px(6))
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        who = self.head_who = tk.Frame(bar, bg=colors.bar)
        who.grid(row=0, column=0, sticky="w")
        self.pill(who, "‹", self.start, padx=10).pack(side="left", padx=(0, px(12)))
        self.head_art = tk.Label(who, bg=colors.bar, bd=0, padx=0, pady=0)
        self.head_art.pack(side="left", padx=(0, px(10)))
        self.head_name = tk.Label(who, bg=colors.bar, fg=colors.text, bd=0, padx=0, pady=0, anchor="w",
                                  font=self.font(16, "bold"))
        self.head_name.pack(side="left")

        ways = self.head_ways = tk.Frame(bar, bg=colors.bar)
        self.track = ModeTrack(ways, self, [(key, self.text(de, en)) for key, de, en, _tab in TABS], self.pick,
                               ground=colors.bar)
        self.track.frame.pack(side="left")
        self.tab_pills = self.track.pills
        phases = self.head_phases = tk.Frame(ways, bg=colors.bar)
        self.phase_menu = PlanMenu(bar, self.round_looks, max_rows=16, size=12)
        self.phase_back = self.pill(phases, "‹", lambda: self.step_phase(-1), padx=10)
        self.phase_pill = self.pill(phases, "▾", tone="signal", menu=self.phase_menu, padx=16)
        self.phase_next = self.pill(phases, "›", lambda: self.step_phase(1), padx=10)
        for column, pill in enumerate((self.phase_back, self.phase_pill, self.phase_next)):
            pill.grid(row=0, column=column, sticky="ew", padx=(0, px(5)))

        tools = self.head_tools = tk.Frame(bar, bg=colors.bar)
        tools.grid(row=0, column=2, sticky="e")
        self.hud_pill = self.pill(tools, self.text("Im HUD benutzen", "Use in the HUD"), self.use_in_hud)
        self.keep_pill = self.pill(tools, self.text("Speichern", "Save"), self.save)
        self.edit_pill = self.pill(tools, self.text("Bearbeiten", "Edit"), self.edit)
        self.head_share = menu = PlanMenu(bar, self.round_looks, size=12)
        menu.add_command(label=self.text("PoB2-Code kopieren", "Copy PoB2 code"), command=self.copy_pob_code)
        menu.add_command(label=self.text("Blueprint-Code kopieren", "Copy Blueprint code"), command=self.copy_code)
        menu.add_separator()
        menu.add_command(label=self.text("Als PoB2-Datei speichern …", "Save as PoB2 file …"),
                         command=self.export_pob_file)
        menu.add_command(label=self.text("Als JSON-Datei speichern …", "Save as JSON file …"),
                         command=self.export_build)
        self.share_pill = self.pill(tools, self.text("Teilen ▾", "Share ▾"), menu=menu)
        self.head_close = self.close_button(bar, who, self.head_art, self.head_name)
        if self.head_close is not None:
            self.head_close.grid(row=0, column=3, sticky="e", padx=(px(10), 0))
        self.head_wide = None
        bar.bind("<Configure>", self.fit_head)

    def show_head(self):
        """The head for the open build and phase."""
        if self.data is None or self.page != "read":
            return
        data, px = self.data, self.px
        art = disc(self.window, data.art, px(42), zoom=1.8)
        self.head_art.configure(image=art or "")
        self.head_art.image = art
        self.fill_phase_menu()
        self.phase_back.button.configure(state="normal" if self.phase else "disabled")
        self.phase_next.button.configure(state="normal" if self.phase < len(data.phases) - 1 else "disabled")
        if len(data.phases) > 1:
            self.head_phases.pack(side="left", padx=(px(16), 0))
        else:
            self.head_phases.pack_forget()
        self.seen = running, unsaved, _level = self.state()
        self.hud_pill.set_tone("running" if running else "plain")
        self.hud_pill.button.configure(text=self.text("Läuft im HUD", "Running in the HUD") if running else
                                       self.text("Im HUD benutzen", "Use in the HUD"))
        for pill in (self.hud_pill, self.keep_pill, self.edit_pill, self.share_pill):
            pill.pack_forget()
            if pill is not self.keep_pill or unsaved:
                pill.pack(side="left", padx=(px(8), 0))
        self.bar.update_idletasks()
        self.fit_head()

    def fill_phase_menu(self):
        menu, variants = self.phase_menu, False
        menu.delete(0, "end")
        for phase in self.data.phases:
            if phase.variant and not variants:
                variants = True
                menu.add_separator()
            if phase.index == self.phase:
                menu.current = len(menu.entries)
            menu.add_command(label="   ·   ".join(filter(None, (phase.title, phase.level_text))),
                             command=lambda index=phase.index: self.select_phase(index))

    def fit_head(self, _event=None):
        """One row where all of it fits beside the whole name, a little smaller if need be, else two. The phase with the
        longest name decides on both, so nothing moves from one phase to the next."""
        width, px, font = self.bar.winfo_width(), self.px, self.font(12, "bold")
        if width <= 1 or self.data is None:
            return
        # The phase's name takes what its row leaves.
        pill, phases = self.phase_pill, self.head_phases
        shown, titles = pill.button["text"], [phase.title for phase in self.data.phases]
        own = pill.winfo_reqwidth() - measure(self.window, font, shown)
        column = max(pill.winfo_reqwidth() + px(5), int(phases.columnconfigure(1)["minsize"]))
        free = width - 2 * px(16) - (self.head_ways.winfo_reqwidth() - column) - px(5) - own
        room = min(max(px(80), min(px(300), free)), max(measure(self.window, font, title) for title in titles))
        title, column = fit(self.window, font, titles[self.phase], room), round(room + own + px(5))
        if title != shown or column != int(phases.columnconfigure(1)["minsize"]):
            pill.button.configure(text=title)
            phases.columnconfigure(1, minsize=column)
            self.bar.update_idletasks()
        close = self.head_close.winfo_reqwidth() + px(10) if self.head_close is not None else 0
        room = width - 2 * px(16) - self.head_tools.winfo_reqwidth() - close - px(20) \
            - (self.head_who.winfo_reqwidth() - self.head_name.winfo_reqwidth())
        beside = room - self.head_ways.winfo_reqwidth() - px(24)
        name, fonts = self.data.name, [self.font(size, "bold") for size in (16, 15, 14)]
        font = next((font for font in fonts if measure(self.window, font, name) <= beside), None)
        wide, font = font is not None, font or fonts[0]
        self.head_name.configure(font=font, text=fit(self.window, font, name, max(px(60), beside if wide else room)))
        if wide != self.head_wide:
            self.head_wide = wide
            if wide:
                self.head_ways.grid(row=0, column=1, columnspan=1, sticky="w", padx=(px(24), 0), pady=0)
            else:
                self.head_ways.grid(row=1, column=0, columnspan=4, sticky="w", padx=0, pady=(px(8), px(4)))

    # The window --------------------------------------------------------------------------------------------------

    def bind_keys(self):
        bind = self.window.bind
        bind("<Control-s>", self.save_key)
        bind("<Escape>", lambda _event: self.leave())
        bind("<F11>", lambda _event: self.toggle_full_screen())
        bind("<Control-Prior>", lambda _event: self.step_phase(-1))
        bind("<Control-Next>", lambda _event: self.step_phase(1))

    def save_key(self, _event=None):
        if self.held:
            self.editor.save()
        return "break"

    def leave(self):
        if self.explaining and self.page == "read":
            self.leave_explanation()
        else:
            self.toggle_full_screen(leave=True)

    def toggle_full_screen(self, leave=False):
        if self.editor is not None:
            self.editor.toggle_full_screen(leave)
            return
        full = bool(int(self.window.attributes("-fullscreen")))
        if full or not leave:
            self.window.attributes("-fullscreen", not full)

    def state(self):
        return self.running, self.unsaved(), self.level

    def watch(self):
        self.job = self.window.after(WATCH, self.watch)
        self.follow_hud()

    def follow_hud(self):
        """The head and the player's phase go with the build and the level of the HUD while the window is open, the
        start page with the builds the Runbook has."""
        if self.page == "read" and self.state() != self.seen:
            self.refresh()
        elif self.page == "start" and self.start_tab.outdated:
            self.start_tab.refresh()

    def window_destroyed(self, event):
        if event.widget is not self.window:
            return
        for owner in (self, self.notice):
            if owner.job is not None:
                self.window.after_cancel(owner.job)
                owner.job = None
        if self.fetching is not None:
            self.window.after_cancel(self.fetching)
            self.fetching = None
        self.hint.hide()  # its timer would outlive the window

    def restore_size(self, width, height, x, y):
        """The size it was closed with, in the middle of the HUD's monitor; the first time with room for its pages at
        the monitor's scale."""
        if is_docked(self.window):
            return
        size = (getattr(self.app, "prefs", None) or {}).get("blueprintWindow")
        try:
            wide, high, zoomed = int(size["width"]), int(size["height"]), size.get("zoomed") is True
        except (TypeError, ValueError, KeyError, AttributeError):
            wide, high = (max(now, round(least * self.ui_scale)) for now, least in zip((width, height), ROOMY))
            zoomed = False
        native, work = getattr(self.app, "native", None), None
        if native is not None:
            work = native.work_area(rect=(x, y, x + width, y + height))
        left, top, right, bottom = work or (0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight())
        least, low = self.window.minsize()
        wide, high = max(least, min(wide, right - left - 20)), max(low, min(high, bottom - top - 48))
        self.window.geometry(f"{wide}x{high}+{left + (right - left - wide) // 2}"
                             f"+{top + max(0, bottom - top - high - 34) // 2}")
        if zoomed:
            try:
                self.window.state("zoomed")
            except tk.TclError:  # X11 has it as an attribute
                self.window.attributes("-zoomed", True)

    def remember_size(self):
        save = getattr(self.app, "save_preferences", None)
        state = self.window.state()
        if save is None or is_docked(self.window) or state not in ("normal", "zoomed") or int(self.window.attributes("-fullscreen")):
            return
        before = (getattr(self.app, "prefs", None) or {}).get("blueprintWindow")
        size = {"width": self.window.winfo_width(), "height": self.window.winfo_height(), "zoomed": state == "zoomed"}
        if size["zoomed"] and isinstance(before, dict):
            size = {**before, "zoomed": True}
        if size != before and size["width"] > 1:
            try:
                save(blueprintWindow=size)
            except OSError:
                logging.exception("Größe des Blueprint-Planers nicht gespeichert.")

    def close(self):
        if self.discard():
            self.hint.hide()
            self.remember_size()
            self.window.destroy()

    def restyle(self):
        """Follow a new theme, font or language of the Runbook. Returns the window that is open afterwards."""
        if not self.window.winfo_exists() or self.style_key == BuildImportInterfaceWindow.app_style(self.app):
            return self
        self.hint.hide()
        other = self.app.quiet_docks(lambda: type(self)(self.app, other=self))
        take_window(self.window, other.window)
        if int(self.window.attributes("-fullscreen")):
            other.toggle_full_screen()
        # Keep the place in the window stack: a theme picked in the options stays in front.
        other.window.lower(self.window)
        self.window.destroy()
        return other

    def moved(self):
        """The same planner in the place of the mode the HUD is in now: a tab of the second monitor or a window."""
        self.hint.hide()
        other = type(self)(self.app, other=self)
        self.window.destroy()
        return other

    def take_over(self, old):
        """The plan, saved or not, and the place in it from the window this one replaces."""
        self.plan, self.plan_key, self.plan_source = old.plan, old.plan_key, old.plan_source
        self.phase, self.mode = old.phase, old.mode
        if old.held:
            self.editor, self.held = PlanEditor(self.app, host=self), True
            old.editor.carry_to(self.editor)
        if old.page == "read":
            self.show_build()
            if old.explaining:
                self.explain()
        elif old.page == "edit":
            self.read_build()
            self.show_page("edit")
        else:
            self.show_page("start")
