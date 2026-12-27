"""Schmiedeplan layout of the Build Import Interface: toolbar, page row, values sidebar and overview.

Order and areas follow the website's Schmiedeplan editor (modules/editor/ of the plugin). Colours and fonts
come from the Runbook theme, derived like the options window and the second-monitor mode.
"""

from copy import deepcopy
import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import NamedTuple

from poe2_atlas_looks import SAND, SAND_TEXT
from poe2_blueprint_calc import STAT_NAMES, STATUS_LABELS, reason_text
from poe2_build_import_interface_controls import DANGER, WARNING, Pill, RoundCard
from poe2_build_art import item_art_ref
from poe2_build_import_interface_inventory import SILHOUETTES, _slot_kind
from poe2_build_import_interface_rail import node_count, tree_nodes
from poe2_build_items import item_card
from poe2_build_loadout import slot_label
from poe2_build_values_ui import STAT_COLORS, number, phase_reading, reckoned_setup
from poe2_overlay_controls import AutoHideScrollbar, BrandTitle, brand_sand, title_close, watch
from poe2_overlay_theme_art import mix_color, theme_family as chrome_family
from poe2_round_art import disc_icon, pill_image, progress_ring


class PlanPalette(NamedTuple):
    """Surfaces of the interface chrome for one Runbook theme."""
    shell: str      # pages, like the second-monitor window
    bar: str        # toolbar, like the title bar of the options window
    rail: str       # page row and values column, like the page list of the options window
    card: str
    field: str
    line: str
    text: str
    muted: str
    accent: str
    disabled: str
    # Fill, border, text and hover of each button kind.
    tones: dict
    # No outline around fields, selects and cards: the fill alone answers the mouse.
    flat: bool = True
    signal: str = ""  # the track of a switch that is on
    pick: str = ""  # what is chosen on the Atlas planner's page


def plan_palette(theme):
    """The colours of every window: nothing has an edge, buttons are the quiet grey of a field, the theme's dark blue is
    what is chosen and its sand the one main button (Fabi, 22.12.2026)."""
    shell = getattr(theme, "desktop_panel", "") or theme.panel
    rail = mix_color(shell, "#000000", .14)
    card, field, edge, active = theme.control, theme.field_color, theme.edge, theme.active
    text, accent = theme.text, theme.accent
    # Under the pointer a clear blue, as in the options (Fabi, 18.12.2026: "auch für die Hovers").
    hover = getattr(theme, "signal_hover", active)
    muted = mix_color(text, shell, .24)
    danger, warning = mix_color(card, DANGER, .78), mix_color(card, WARNING, .82)
    main = getattr(theme, "primary", "") or SAND
    plain = field, field, text, mix_color(field, text, .1)
    # On a card or a field a little lighter than either.
    raised = mix_color(field, text, .05)
    return PlanPalette(
        shell=shell, bar=mix_color(shell, "#000000", .24), rail=rail, card=card, field=field, line=edge,
        text=text, muted=muted, accent=accent, disabled=mix_color(text, card, .62),
        tones={
            "plain": plain,
            "page": (rail, rail, muted, mix_color(rail, text, .07)),
            # Colour direction B (Fabi, 18.12.2026): the chosen entry in the theme's dark blue without a light frame.
            "selected": (active, active, accent, mix_color(active, accent, .08)),
            # Chosen as well, with a clear blue under the pointer: the open phase and tab of the Blueprint planner.
            "signal": (active, active, text, hover),
            "manage": plain,
            "primary": (main, main, SAND_TEXT, mix_color(main, "#ffffff", .16)),
            "screen": plain,
            "card": (raised, raised, *plain[2:]),
            # On the light tile of prefixes and suffixes in the price check, which is as light as "card".
            "light": (mix_color(field, text, .1), mix_color(field, text, .1), text, mix_color(field, text, .2)),
            "danger": (danger, danger, "#ffffff", mix_color(card, DANGER, .9)),
            "warning": (warning, warning, mix_color(shell, "#000000", .2), mix_color(WARNING, "#ffffff", .14)),
        }, signal=getattr(theme, "signal_color", ""), pick=getattr(theme, "pick_color", active))


def round_palette(colors):
    """The palette for the pages of the Blueprint planner: their few lines vanish in the page's ground as well."""
    return colors._replace(line=colors.shell)


SHORT_NAMES = {"physical": ("Physisch", "Physical"), "fire": ("Feuer", "Fire"), "cold": ("Kälte", "Cold"),
               "lightning": ("Blitz", "Lightning"), "chaos": ("Chaos", "Chaos")}
SIDEBAR_GROUPS = (
    ("Ressourcen", "Resources", ("life", "mana", "spirit", "energyShield")),
    ("Attribute", "Attributes", ("strength", "dexterity", "intelligence")),
    ("Maximaler Treffer", "Maximum hit", ("max-physical", "max-fire", "max-cold", "max-lightning", "max-chaos")),
    ("Verteidigung", "Defences", ("armour", "evasion")),
    ("Minderung", "Mitigation", ("physicalReduction", "deflection")),
    ("Widerstände", "Resistances", ("fire", "cold", "lightning", "chaos")),
)
OVERVIEW_STATS = ("life", "mana", "spirit", "energyShield", "fire", "cold", "lightning", "chaos")
RESISTANCE_RINGS = ("fire", "cold", "lightning", "chaos")
# Notebook page per entry of the page row: Übersicht, Passivbaum, Inventar, Fertigkeiten, Hinweise.
OVERVIEW = 4
PAGE_ROW = ((OVERVIEW, "Übersicht", "Overview"), (2, "Passivbaum", "Passive Tree"), (0, "Inventar", "Inventory"),
            (1, "Fertigkeiten", "Skills"), (3, "Hinweise", "Guide notes"))
SIDEBAR_WIDTH = 264


def fitted_width(values, least, most):
    """Combobox width in characters for its longest entry, within bounds."""
    return max(least, min(most, max(map(len, values), default=0) + 1))


def packed_width(frame):
    """The width the widgets packed side by side in frame ask for right now; its own request follows only when idle."""
    slaves = frame.pack_slaves()
    pads = (child.pack_info()["padx"] for child in slaves)
    return sum(child.winfo_reqwidth() for child in slaves) + sum(
        sum(pad) if isinstance(pad, tuple) else 2 * int(pad) for pad in pads)


def short_name(name, width, measure):
    """The name up to the last whole word that fits into width, "…" behind it; a single long word is cut."""
    if measure(name) <= width:
        return name
    cut = len(name)
    while cut and measure(name[:cut].rstrip() + "…") > width:
        cut -= 1
    start = name[:cut]
    if cut < len(name) and not name[cut].isspace() and " " in start.strip():
        start = start[:start.rindex(" ")]
    return start.rstrip(" ·-–,:") + "…"


def schmiedeplan_theme(theme):
    """The HUD theme on the window surface of the second-monitor mode, so every page sits on the same ground."""
    replace = getattr(theme, "_replace", None)
    if replace is None:
        return theme
    return replace(panel=plan_palette(theme).shell)


def stat_name(key, language):
    ident = key[4:] if key.startswith("max-") else key
    # The game's words: English in Hybrid as well.
    if ident in SHORT_NAMES:
        return SHORT_NAMES[ident][language != "de"]
    return STAT_NAMES[key][language != "de"]


class PlanningDialog:
    """Phasen verwalten: every phase with its level range and passives, as the website's Planung lists them."""

    def __init__(self, interface):
        self.interface = interface
        text, app, colors, looks = interface.text, interface.app, interface.palette, interface.looks
        parent = interface.window
        win = self.window = tk.Toplevel(parent)
        win.withdraw()
        win.title(text("Phasen verwalten", "Manage phases"))
        win.transient(parent)
        win.attributes("-topmost", True)  # in front of the HUD and the game, like every popup
        win.configure(bg=colors.shell)
        width, height = 560, 470
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
        win.geometry(f"{width}x{height}+{x}+{y}")
        win.minsize(420, 320)
        win.bind("<Escape>", lambda _event: win.destroy())
        body = tk.Frame(win, bg=colors.shell, padx=16, pady=14)
        body.pack(fill="both", expand=True)
        family = chrome_family(app)
        tk.Label(body, text=text("Phasen verwalten", "Manage phases"), bg=colors.shell, fg=colors.accent, anchor="w",
                 font=(chrome_family(app, heading=True), 15, "bold")).pack(fill="x")
        note = tk.Label(body, bg=colors.shell, fg=colors.muted, anchor="w", justify="left", font=(family, 9), text=text(
            "Jede Phase hält ein eigenes Setup. „Aktuelles Setup“ ist der Grundzustand ohne Phase. Im Runbook folgt "
            "die Phase deiner Charakterstufe.",
            "Each phase holds its own setup. “Current setup” is the base state without a phase. In the Runbook the "
            "phase follows your character level."))
        note.pack(fill="x", pady=(2, 10))
        note.bind("<Configure>", lambda event: note.configure(wraplength=max(1, event.width)))
        buttons = tk.Frame(body, bg=colors.shell)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        card = RoundCard(body, looks, fill=colors.card, padx=6, pady=6)
        card.pack(fill="both", expand=True)
        frame = card.body
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.rows = tk.Listbox(frame, activestyle="none", exportselection=False, relief="flat", bd=0,
                               highlightthickness=0, bg=colors.card, fg=colors.text,
                               selectbackground=colors.tones["selected"][0], selectforeground=colors.accent,
                               font=(family, 11), selectborderwidth=0)
        self.rows.build_import_colors = True
        scroll = AutoHideScrollbar(frame, orient="vertical", command=self.rows.yview)
        self.rows.configure(yscrollcommand=scroll.set)
        self.rows.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=4)
        scroll.grid(row=0, column=1, sticky="ns")
        self.rows.bind("<<ListboxSelect>>", self.pick)
        self.rows.bind("<Double-Button-1>", lambda _event: self.act(interface.rename_phase))
        self.new = Pill(buttons, text("Neue Phase", "New phase"), lambda: self.act(interface.add_phase),
                        looks=looks, size=9)
        self.rename = Pill(buttons, text("Umbenennen …", "Rename …"), lambda: self.act(interface.rename_phase),
                           looks=looks, size=9)
        self.up = Pill(buttons, "↑", lambda: self.act(lambda: interface.move_phase(-1)), looks=looks, size=10,
                       padx=6, segment="start")
        self.down = Pill(buttons, "↓", lambda: self.act(lambda: interface.move_phase(1)), looks=looks, size=10,
                         padx=6, segment="end")
        self.remove = Pill(buttons, text("Entfernen …", "Remove …"), lambda: self.act(interface.remove_phase),
                           looks=looks, size=9)
        self.new.pack(side="left", padx=(0, 6))
        self.rename.pack(side="left", padx=(0, 6))
        self.up.pack(side="left", fill="y")
        self.down.pack(side="left", fill="y", padx=(0, 6))
        self.remove.pack(side="left")
        Pill(buttons, text("Schließen", "Close"), win.destroy, tone="primary", looks=looks, size=9).pack(side="right")
        interface.apply_palette(win)
        self.refresh()
        win.deiconify()
        looks.dress(win)
        self.rows.focus_set()

    def act(self, action):
        action()
        if self.window.winfo_exists():
            self.refresh()
            self.window.lift()

    def pick(self, _event=None):
        chosen = self.rows.curselection()
        if chosen:
            self.interface.select_phase(chosen[0] - 1)

    def refresh(self):
        interface = self.interface
        titles = interface.phase_titles()
        self.rows.delete(0, "end")
        for index, title in enumerate(titles, -1):
            detail = interface.phase_detail(index)
            self.rows.insert("end", f"  {title}" + (f"   ·   {detail}" if detail else ""))
            self.rows.itemconfigure("end", foreground=self.interface.palette.muted if index < 0 else
                                    self.interface.palette.text)
        current = interface.phase + 1
        self.rows.selection_clear(0, "end")
        self.rows.selection_set(current)
        self.rows.see(current)
        phase, last = interface.phase, len(interface.build["phases"]) - 1
        for pill, active in ((self.rename, phase >= 0), (self.remove, phase >= 0), (self.up, phase > 0),
                             (self.down, 0 <= phase < last)):
            pill.button.configure(state="normal" if active else "disabled")


class BuildImportWorkspaceMixin:
    name_sizes = 12, 11, 10, 9

    def pill(self, parent, text, command=None, *, side="left", padx=(0, 6), inner=None, **options):
        if inner is not None:
            options["padx"] = inner
        pill = Pill(parent, text, command, looks=self.looks, **options)
        pill.pack(side=side, padx=padx, fill="y")
        return pill

    def make_toolbar(self, content):
        """Build öffnen, Speichern, Charakter, Planung and the phase on the left; managing and sharing on the right."""
        colors = self.palette
        # The brand above the toolbar (Fabi, 20.12.2026): icon, "Buildschmiede Runbook", sand dot, the planner's name.
        scale = getattr(self, "ui_scale", 1.0)
        head = tk.Frame(content, bg=colors.bar, padx=round(12 * scale), pady=round(8 * scale))
        head.pack(fill="x")
        if getattr(self, "host", None) is not None:  # the editor as a page of the planner: back to the reading view
            self.read_button = self.pill(head, "‹  " + self.text("Zur Ansicht", "Back to the view"), self.host.read,
                                         padx=(0, round(14 * scale)))
        self.brand = BrandTitle(head, self.text("Blueprint-Planer", "Blueprint planner"),
                                px=lambda value: round(value * scale), family=chrome_family(self.app),
                                heading_family=chrome_family(self.app, heading=True), text=colors.text,
                                sand=brand_sand(getattr(self.app, "theme", None)))
        self.brand.pack(side="left")
        # Windows: the brand line is the title bar, its X at the right end (poe2_overlay_controls.title_close).
        self.close_mark = title_close(self.window, head, self.brand, looks=self.looks, points=10, pady=5)
        if self.close_mark is not None:
            self.close_mark.pack(side="right")
        bar = tk.Frame(content, bg=colors.bar, padx=10, pady=7)
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        left = self.toolbar_left = tk.Frame(bar, bg=colors.bar)
        right = self.toolbar_right = tk.Frame(bar, bg=colors.bar)
        left.grid(row=0, column=0, sticky="w")
        right.grid(row=0, column=1, sticky="e")
        self.toolbar_wide = True
        bar.bind("<Configure>", self.fit_toolbar)
        left.bind("<Configure>", lambda _event: self.fit_toolbar())  # the phase picker beside it grew or shrank

        self.saved_label = self.text("Build öffnen …", "Open build …")
        self.saved_names = ()
        self.saved_font = tkfont.Font(root=self.window, family=chrome_family(self.app), size=10)
        self.saved = ttk.Combobox(left, state="readonly", width=20, style=self.looks.combobox(colors.bar),
                                  font=self.saved_font)
        self.looks.dropdown(self.saved)
        self.saved.pack(side="left", padx=(0, 8), fill="y")
        self.saved.bind("<<ComboboxSelected>>", self.open_saved)
        menu = self.menu(left)
        menu.add_command(label=self.text("Build-Datei importieren …", "Import build file …"), command=self.import_build)
        menu.add_command(label=self.text("PoB2-Code einfügen …", "Paste PoB2 code …"), command=self.import_pob_code)
        menu.add_command(label=self.text("Blueprint-Code oder Kurzlink einfügen …",
                                         "Paste Blueprint code or short link …"), command=self.import_blueprint_code)
        menu.add_separator()
        menu.add_command(label=self.text("Web-Planer öffnen ↗", "Open web planner ↗"), command=self.open_website)
        self.pill(left, self.text("Importieren ▾", "Import ▾"), menu=menu)
        self.save_label = self.text("Speichern", "Save")
        self.save_button = self.pill(left, self.save_label, self.save).button
        self.pill(left, self.text("Charakter", "Character"), self.show_values)
        self.pill(left, self.text("Planung", "Planning"), self.open_planning)
        self.make_phase_picker(left)

        self.plan_menu = self.menu(right)
        self.plan_menu.add_command(label=self.text("Neuer leerer Plan", "New blank plan"), command=self.new)
        self.plan_menu.add_command(label=self.text("Build duplizieren", "Duplicate build"), command=self.duplicate)
        self.plan_menu.add_separator()
        self.plan_menu.add_command(label=self.text("Lokalen Plan löschen …", "Delete local plan …"),
                                   command=self.delete_saved)
        self.delete_entry = self.plan_menu.index("end")
        self.pill(right, self.text("Build verwalten ▾", "Manage build ▾"), menu=self.plan_menu, tone="manage")
        menu = self.share_menu = self.menu(right)
        menu.add_command(label=self.text("Plan als JSON exportieren …", "Export plan as JSON …"),
                         command=self.export_build)
        menu.add_command(label=self.text("Blueprint-Code kopieren", "Copy Blueprint code"), command=self.copy_code)
        menu.add_separator()
        menu.add_command(label=self.text("PoB2-Code kopieren", "Copy PoB2 code"), command=self.copy_pob_code)
        menu.add_command(label=self.text("Als PoB2-Datei speichern …", "Save as PoB2 file …"),
                         command=self.export_pob_file)
        self.pill(right, self.text("Teilen und exportieren ▾", "Share and export ▾"), menu=menu)
        label = self.text("Im Runbook verwenden →", "Use in Runbook →") if getattr(self, "host", None) is None else \
            self.text("Im HUD benutzen", "Use in the HUD")  # as in the reading view
        self.use_button = self.pill(right, label, self.use_in_hud, tone="primary", padx=0).button

    def fit_toolbar(self, event=None):
        """Below the toolbar's left group once both no longer fit in one row, as the website wraps them. The build picker
        takes the room that is left for the names of the builds (23.12.2026: "Guide · Terence · Spectra")."""
        room = (event.width if event is not None else self.toolbar_left.master.winfo_width()) - 20
        least, most = (fitted_width(self.saved_names, 16, top) for top in (20, 60))
        letter = self.saved_font.measure("0")
        if room <= 0:  # not laid out yet
            self.saved.configure(width=least)
            return
        left = packed_width(self.toolbar_left) - int(self.saved.cget("width")) * letter
        right = self.toolbar_right.winfo_reqwidth() + 16
        wide = left + least * letter + right <= room
        # In a very narrow window shorter still: the button at the end of the row went out of the window.
        width = max(12, min(most, (room - left - (right if wide else 0)) // letter))
        if width != int(self.saved.cget("width")):
            self.saved.configure(width=width)
        if self.saved_names:
            shown = short_name(self.saved_names[self.saved.chosen], width * letter, self.saved_font.measure)
            if self.saved.get() != shown:
                self.saved.set(shown)
        if wide != self.toolbar_wide:
            self.toolbar_wide = wide
            if wide:
                self.toolbar_right.grid(row=0, column=1, columnspan=1, sticky="e", pady=0)
            else:
                self.toolbar_right.grid(row=1, column=0, columnspan=2, sticky="e", pady=(6, 0))

    def make_phase_picker(self, parent):
        """One stepper for the phase: back, the phase list and forward, joined like a segmented control."""
        stepper = tk.Frame(parent, bg=self.palette.bar)
        stepper.pack(side="left", fill="y", padx=(2, 6))
        self.phase_back = self.pill(stepper, "‹", lambda: self.step_phase(-1), padx=(0, 0), size=12, pady=0,
                                    inner=4, segment="start")
        self.phase_picker = ttk.Combobox(stepper, state="readonly", width=20, font=(chrome_family(self.app), 10),
                                         style=self.looks.combobox(self.palette.bar, segment="middle"))
        self.looks.dropdown(self.phase_picker)
        self.phase_picker.pack(side="left", fill="y")
        self.phase_picker.bind("<<ComboboxSelected>>", lambda _event: self.select_phase(self.phase_picker.current() - 1))
        self.phase_picker.bind("<Button-3>", lambda event: self.phase_context(event, self.phase))
        self.phase_next = self.pill(stepper, "›", lambda: self.step_phase(1), padx=(0, 0), size=12, pady=0,
                                    inner=4, segment="end")
        self.more_menu = menu = self.menu(parent)
        menu.add_command(label=self.text("Neue Phase aus diesem Setup", "New phase from this setup"),
                         command=self.add_phase)
        menu.add_command(label=self.text("Phase umbenennen …", "Rename phase …"), command=self.rename_phase)
        menu.add_command(label=self.text("Phase entfernen …", "Remove phase …"), command=self.remove_phase)
        menu.add_separator()
        menu.add_command(label=self.text("Phasen verwalten …", "Manage phases …"), command=self.open_planning)
        menu.add_command(label=self.text("Web-Planer öffnen ↗", "Open web planner ↗"), command=self.open_website)
        self.more_button = self.pill(parent, "", menu=menu, padx=(0, 0), size=11, inner=6,
                                     image=self.looks.glyph("more", self.palette.text))
        self.phase_menu = self.menu(self.window)
        if getattr(self, "host", None) is None:  # a host steps for both of its pages
            self.window.bind("<Control-Prior>", lambda _event: self.step_phase(-1))
            self.window.bind("<Control-Next>", lambda _event: self.step_phase(1))

    def refresh_phase_picker(self):
        titles = self.phase_titles()
        self.phase_picker.configure(values=titles, width=fitted_width(titles, 16, 22))
        self.phase_picker.current(self.phase + 1)
        last = len(self.build["phases"]) - 1
        self.phase_back.button.configure(state="normal" if self.phase > -1 else "disabled")
        self.phase_next.button.configure(state="normal" if self.phase < last else "disabled")
        for index in (1, 2):
            self.more_menu.entryconfigure(index, state="normal" if self.phase >= 0 else "disabled")
        planning = getattr(self, "planning", None)
        if planning is not None and planning.window.winfo_exists():
            planning.refresh()
        self.show_portrait()

    def open_planning(self):
        planning = getattr(self, "planning", None)
        if planning is not None and planning.window.winfo_exists():
            planning.window.deiconify()
            planning.window.lift()
            return
        self.planning = PlanningDialog(self)

    def make_page_row(self, content):
        colors = self.palette
        row = tk.Frame(content, bg=colors.rail, padx=10, pady=6)
        row.pack(fill="x")
        self.page_pills = {}
        # Design C: the pages sit in a round track.
        track = RoundCard(row, self.looks, fill=colors.rail, edge=mix_color(colors.line, colors.rail, .35),
                          ground=colors.rail, padx=4, pady=3, radius=self.looks.px(12))
        track.pack(side="left")
        for index, de, en in PAGE_ROW:
            self.page_pills[index] = self.pill(track.body, self.text(de, en), lambda i=index: self.select_page(i),
                                               tone="page", padx=(0, 2), pady=2)
        self.screen_button = self.pill(row, "⛶  " + self.text("Im Vollbild öffnen", "Open full screen"),
                                       self.toggle_full_screen, side="right", padx=0, tone="screen", size=9).button
        if getattr(self, "host", None) is None:
            self.window.bind("<F11>", lambda _event: self.toggle_full_screen())

    def select_page(self, index):
        self.tabs.select(index)

    def mark_page(self):
        current = self.tabs.index("current")
        for index, pill in self.page_pills.items():
            pill.set_tone(self.page_tones[index == current])

    def toggle_full_screen(self, leave=False):
        full = bool(int(self.window.attributes("-fullscreen")))
        if leave and not full:
            return
        self.window.attributes("-fullscreen", not full)
        self.screen_button.configure(text="⛶  " + (self.text("Im Vollbild öffnen", "Open full screen") if full else
                                                   self.text("Vollbild beenden", "Leave full screen")))

    def make_sidebar(self, parent):
        """Character card and the Rechenkern's values of the open phase, as the Schmiedeplan's left column."""
        scale = getattr(self, "ui_scale", 1.0)
        app, family = self.app, chrome_family(self.app)
        colors = self.palette
        side = tk.Frame(parent, bg=colors.rail, width=round(SIDEBAR_WIDTH * scale))
        side.grid_propagate(False)
        side.columnconfigure(0, weight=1)
        side.rowconfigure(0, weight=1)
        canvas = self.sidebar_canvas = tk.Canvas(side, bg=colors.rail, highlightthickness=0, bd=0, width=1, height=1)
        scroll = AutoHideScrollbar(side, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        inner = tk.Frame(canvas, bg=colors.rail, padx=12, pady=12)
        item = canvas.create_window(0, 0, window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(item, width=event.width))
        inner.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        inner.columnconfigure(0, weight=1)

        # The planner's name stands in the brand line above the toolbar (make_toolbar).
        self.portrait_size = round(44 * scale)
        card = tk.Frame(inner, bg=colors.rail)
        card.grid(row=1, column=0, sticky="ew")
        self.portrait = tk.Label(card, bg=colors.rail, width=self.portrait_size, height=self.portrait_size)
        self.portrait.pack(side="left", padx=(0, 8), anchor="n")
        who = tk.Frame(card, bg=colors.rail)
        who.pack(side="left", fill="x", expand=True)
        self.name = tk.StringVar(self.window)
        # The name gets the full width: imported builds bring long names like "Pathfinder · Level 100".
        self.name_entry = ttk.Entry(who, textvariable=self.name, width=10, style=self.looks.entry(colors.rail, quiet=True),
                                    font=(chrome_family(app, heading=True), 12, "bold"))
        self.name_entry.pack(fill="x")
        self.name_fonts, self.naming = {}, False
        # Over the field while nobody types in it: a name that is too long even in the smallest size, with "…".
        self.name_short = tk.Label(who, bg=colors.rail, fg=colors.text, anchor="w", bd=0, pady=0, cursor="xterm",
                                   padx=self.looks.px(8))
        self.name_short.bind("<Button-1>", lambda _event: self.name_entry.focus_set())
        self.name_entry.bind("<Configure>", lambda _event: self.fit_name(), add="+")
        self.name_entry.bind("<FocusIn>", lambda _event: self.name_focus(True), add="+")
        self.name_entry.bind("<FocusOut>", lambda _event: self.name_focus(False), add="+")
        watch(self.window, self.name, lambda *_args: self.fit_name())
        self.identity = tk.Label(who, bg=colors.rail, fg=colors.muted, anchor="w", justify="left", font=(family, 9))
        self.identity.pack(fill="x", padx=(3, 0))
        pickers = tk.Frame(inner, bg=colors.rail)
        pickers.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.class_picker = ttk.Combobox(pickers, state="readonly", width=10, style=self.looks.combobox(colors.rail),
                                         font=(family, 10))
        self.class_picker.pack(fill="x", pady=(0, 6))
        self.class_picker.bind("<<ComboboxSelected>>", self.pick_class)
        self.asc_picker = ttk.Combobox(pickers, state="readonly", width=10, style=self.looks.combobox(colors.rail),
                                       font=(family, 10))
        for picker in (self.class_picker, self.asc_picker):
            self.looks.dropdown(picker)
        self.asc_picker.pack(fill="x")
        self.asc_picker.bind("<<ComboboxSelected>>", self.pick_asc)
        self.saved_state = tk.Label(inner, bg=colors.rail, fg=colors.muted, anchor="e", font=(family, 8))
        self.saved_state.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        tk.Frame(inner, bg=colors.rail, height=1).grid(row=4, column=0, sticky="ew", pady=(8, 10))

        ehp = tk.Frame(inner, bg=colors.rail)
        ehp.grid(row=5, column=0, sticky="ew")
        tk.Label(ehp, text=self.text("Effektive HP", "Effective HP"), bg=colors.rail, fg=colors.text, anchor="w",
                 font=(family, 10, "bold")).pack(fill="x")
        self.ehp_value = tk.Label(ehp, bg=colors.rail, fg=colors.text, anchor="w", font=(family, 19, "bold"))
        self.ehp_value.pack(fill="x")
        self.phase_heading = tk.Label(ehp, bg=colors.rail, fg=colors.muted, anchor="w", justify="left", font=(family, 9))
        self.phase_heading.pack(fill="x")
        self.set_line = tk.Label(ehp, bg=colors.rail, fg=colors.muted, anchor="w", justify="left", font=(family, 8))
        self.set_line.pack(fill="x")
        for label in (self.phase_heading, self.set_line, self.identity):  # its own border is not room for words
            label.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width - 4)))

        self.stat_values = {}
        row = 6
        for group_de, group_en, keys in SIDEBAR_GROUPS:
            tk.Label(inner, text=self.text(group_de, group_en), bg=colors.rail, fg=colors.accent, anchor="w",
                     font=(family, 10, "bold")).grid(row=row, column=0, sticky="ew", pady=(12, 2))
            row += 1
            for key in keys:
                line = tk.Frame(inner, bg=colors.rail)
                line.grid(row=row, column=0, sticky="ew")
                tk.Label(line, text=stat_name(key, self.language), bg=colors.rail, fg=STAT_COLORS.get(key, colors.text),
                         anchor="w", font=(family, 9, "bold")).pack(side="left")
                value = tk.Label(line, bg=colors.rail, fg=colors.text, anchor="e", font=(family, 9, "bold"))
                value.pack(side="right")
                self.stat_values[key] = value
                row += 1
        link = tk.Label(inner, text="+ " + self.text("Alle Charakterwerte", "All character values"), bg=colors.rail,
                        fg=colors.accent, cursor="hand2", anchor="w", font=(family, 9, "bold"))
        link.grid(row=row, column=0, sticky="ew", pady=(14, 4))
        link.bind("<Button-1>", lambda _event: self.show_values())
        self.sidebar_scroll = scroll
        self.bind_sidebar_wheel(inner)
        self.values_job, self.values_state = None, None
        return side

    def name_focus(self, typing):
        self.naming = typing
        self.fit_name()

    def fit_name(self):
        """Show the whole plan name: a long name steps down in size until it fits its field. What is too long even then
        ends in "…" until the field is clicked."""
        entry = self.name_entry
        if not entry.winfo_exists():
            return
        room, text = entry.winfo_width() - 2 * self.looks.px(8), self.name.get()  # less the padding of the field
        family = chrome_family(self.app, heading=True)
        for size in self.name_sizes:
            if size not in self.name_fonts:
                self.name_fonts[size] = tkfont.Font(root=self.window, family=family, size=size, weight="bold")
            font = self.name_fonts[size]
            if room <= 1 or font.measure(text) <= room:
                break
        if str(entry.cget("font")) != str(font):
            entry.configure(font=font)
        if self.naming or room <= 1 or font.measure(text) <= room:
            self.name_short.place_forget()
        else:
            self.name_short.configure(text=short_name(text, room, font.measure), font=font)
            self.name_short.place(in_=entry, relwidth=1, relheight=1)

    def bind_sidebar_wheel(self, widget):
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(sequence, self.scroll_sidebar, add="+")
        for child in widget.winfo_children():
            if not isinstance(child, ttk.Combobox):
                self.bind_sidebar_wheel(child)

    def scroll_sidebar(self, event):
        if self.sidebar_scroll.winfo_ismapped():
            down = event.num == 5 or getattr(event, "delta", 0) < 0
            self.sidebar_canvas.yview_scroll(1 if down else -1, "units")
        return "break"

    def make_overview(self, page):
        """Übersicht: the three areas of the build, its core values and the way to the phase plan."""
        app, family = self.app, chrome_family(self.app)
        colors, heading = self.palette, chrome_family(self.app, heading=True)
        head = tk.Frame(page, bg=colors.shell)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Übersicht", "Overview"), bg=colors.shell, fg=colors.accent, anchor="w",
                 font=(heading, 19, "bold")).pack(fill="x")
        self.overview_meta = tk.Label(head, bg=colors.shell, fg=colors.muted, anchor="w", font=(family, 10))
        self.overview_meta.pack(fill="x", pady=(2, 0))
        cards = tk.Frame(page, bg=colors.shell)
        cards.pack(fill="x", pady=(14, 0))
        self.overview_cards, self.overview_lines, self.overview_shown = {}, {}, {}
        specs = (("gear", "Ausrüstung", "Equipment", "inventory", "#e8c68f", "Inventar öffnen", "Open inventory", 0),
                 ("gems", "Fertigkeiten", "Skills", "gem", "#86d6ca", "Skill-Setup öffnen", "Open skill setup", 1),
                 ("tree", "Passivbaum", "Passive tree", "build", "#c3ace5", "Passivbaum öffnen", "Open passive tree",
                  2))
        for column, (key, de, en, glyph, color, open_de, open_en, target) in enumerate(specs):
            cards.columnconfigure(column, weight=1, uniform="cards")
            edge = RoundCard(cards, self.looks, fill=colors.card, padx=16, pady=14)
            edge.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 10, 0))
            box = edge.body
            # Design C: the title with the count as a round chip at its end, then one row per entry: a disc with
            # the item or gem, or for the tree a bar per part of it.
            top = tk.Frame(box, bg=colors.card)
            top.pack(fill="x")
            tk.Label(top, text=" " + self.text(de, en), image=self.icon(glyph, color, 18), compound="left",
                     bg=colors.card, fg=colors.text, anchor="w", padx=0, font=(heading, 12, "bold")).pack(side="left")
            summary = tk.Label(top, bg=colors.card, fg=colors.muted, compound="center", bd=0, padx=0, pady=0,
                               font=(family, 8, "bold"))
            summary.pack(side="right")
            lines = tk.Frame(box, bg=colors.card)
            lines.pack(fill="both", expand=True, pady=(10, 10))
            lines.tint = color
            Pill(box, self.text(open_de, open_en) + "  →", lambda i=target: self.select_page(i), tone="card",
                 looks=self.looks, size=9).pack(anchor="w")
            self.overview_cards[key] = (summary, lines)

        edge = RoundCard(page, self.looks, fill=colors.card, ground=colors.shell, padx=16, pady=12)
        edge.pack(fill="x", pady=(12, 0))
        strip = edge.body
        self.overview_values, tiles = {}, []
        for key in OVERVIEW_STATS:
            tile = tk.Frame(strip, bg=colors.card)
            tiles.append(tile)
            name = STAT_NAMES[key][self.language == "en"]
            tk.Label(tile, text=name, bg=colors.card, fg=STAT_COLORS.get(key, colors.text), anchor="w",
                     font=(family, 8, "bold")).pack(anchor="w")
            value = tk.Label(tile, bg=colors.card, fg=colors.text, anchor="w", font=(family, 13, "bold"))
            value.pack(anchor="w")
            self.overview_values[key] = value
        self.overview_tiles, self.overview_columns = tiles, 0
        strip.bind("<Configure>", self.arrange_overview_values)
        self.arrange_overview_values()

        actions = tk.Frame(page, bg=colors.shell)
        actions.pack(fill="x", pady=(12, 0))
        Pill(actions, "+ " + self.text("Alle Charakterwerte", "All character values"), self.show_values,
             tone="plain", looks=self.looks, size=9).pack(side="left", padx=(0, 8))
        Pill(actions, self.text("Phasenplan öffnen", "Open phase plan"), self.open_planning, tone="plain",
             looks=self.looks, size=9).pack(side="left", padx=(0, 8))
        Pill(actions, self.text("Phasenhinweise", "Phase notes"), lambda: self.select_page(3), tone="plain",
             looks=self.looks, size=9).pack(side="left")
        self.overview_note = tk.Label(page, bg=colors.shell, fg=colors.muted, anchor="w", justify="left", font=(family, 9))
        self.overview_note.pack(fill="x", pady=(14, 0))
        self.overview_note.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width)))

    def arrange_overview_values(self, event=None):
        """The eight core values in one row, or in two rows of four once their text no longer fits."""
        tiles = self.overview_tiles
        strip = tiles[0].master
        width = event.width if event is not None else strip.winfo_width()
        need = max(tile.winfo_reqwidth() for tile in tiles) + 12
        columns = len(tiles) if width <= 1 or need * len(tiles) <= width - 24 else len(tiles) // 2
        if columns == self.overview_columns:
            return
        self.overview_columns = columns
        for column in range(len(tiles)):
            strip.columnconfigure(column, weight=1 if column < columns else 0, uniform="values" if column < columns else "")
        for index, tile in enumerate(tiles):
            row, column = divmod(index, columns)
            tile.grid(row=row, column=column, sticky="w", pady=(8 if row else 0, 0))

    def ring_value(self, label, key, result):
        """Design C: a resistance shows as a ring that fills towards its cap; an open value leaves it empty."""
        value = result["display"].get(key)
        cap = (result["resists"].get(key) or {}).get("cap") or 75
        colors = self.palette
        share = max(0.0, float(value)) if isinstance(value, (int, float)) else 0.0
        ring = progress_ring(label, self.looks.px(26), share, cap, STAT_COLORS.get(key, colors.accent),
                             track=mix_color(colors.card, colors.text, .14))
        label.configure(image=ring, compound="left", padx=0, text="  " + label.cget("text"))
        label.ring = ring

    def schedule_values(self, _event=None):
        if self.values_job is None and self.window.winfo_exists():
            self.values_job = self.window.after(60, self.refresh_values)

    def values_changed(self):
        """Gear, gems, passives and the base state all feed the values, so any change of the setup counts."""
        state = (self.phase, str(getattr(self, "weapon_set", "1") or "1"), self.setup)
        if state != self.values_state:
            self.schedule_values()

    def value_text(self, key, result):
        value = result["display"].get(key)
        if value is None:
            return STATUS_LABELS["pending"][self.language == "en"]
        unit = STAT_NAMES[key][2]
        text = number(value, self.language) + unit.replace("%", " %" if self.language == "de" else "%")
        resist = result["resists"].get(key)
        if resist and resist.get("cap") is not None:
            text += f" / {resist['cap']}" + (" %" if self.language == "de" else "%")
        if result["status"].get(key) == "partial":
            text = "≈ " + text
        return text

    def refresh_values(self):
        self.values_job = None
        if not self.window.winfo_exists():
            return
        weapon = str(getattr(self, "weapon_set", "1") or "1")
        self.values_state = (self.phase, weapon, deepcopy(self.setup))
        result = phase_reading(self, int(weapon) if weapon in ("1", "2") else 1)
        en = self.language == "en"
        for key, label in self.stat_values.items():
            label.configure(text=self.value_text(key, result))
        ehp = result["display"].get("ehp")
        self.ehp_value.configure(text=number(ehp, self.language) if ehp is not None else
                                 STATUS_LABELS["pending"][en])
        detail = self.phase_detail(self.phase)
        self.set_line.configure(text=" · ".join(filter(None, (
            self.text("Waffenset ", "Weapon set ") + ("II" if result["set"] == 2 else "I"), detail))))
        plan = reckoned_setup(self).get("blueprintPlan")
        level = plan.get("calculation", {}).get("level") if isinstance(plan, dict) else None
        class_name, asc = self.setup.get("className", ""), self.setup.get("ascendancy", "")
        self.identity.configure(text=" · ".join(filter(None, (
            self.class_labels.get(class_name, class_name) or self.text("Keine Klasse", "No class"),
            self.asc_labels.get(asc, asc),
            self.text(f"Stufe {level}", f"Level {level}", f"Level {level}") if type(level) is int else
            self.text("Stufe offen", "Level pending", "Level offen")))))
        for key, label in self.overview_values.items():
            text = self.value_text(key, result)
            label.configure(text=text)
            if key in RESISTANCE_RINGS:
                self.ring_value(label, key, result)
        self.refresh_overview(result)

    def refresh_overview(self, result):
        setup, en = self.setup, self.language == "en"
        class_name = setup.get("className", "")
        self.overview_meta.configure(text=" · ".join(filter(None, (
            self.phase_caption(), f"PoE 2 {result['patch']}", self.class_labels.get(class_name, class_name)))))
        gear = {slot: item for slot, item in setup.get("gear", {}).items() if isinstance(item, dict) and item}
        self.overview_chip("gear", self.text(f"{len(gear)} Plätze belegt", f"{len(gear)} slots filled") if gear else
                           self.text("Noch keine Ausrüstung", "No equipment yet"))
        from poe2_blueprint_data import read_item

        rows = []
        for slot, item in list(gear.items())[:4]:
            name = item.get("name") or item.get("base") or "—"
            shown = item.get("name") or item_card(item, self.language).title or name  # as its card names it
            if getattr(self, "host", None) is not None and (read := read_item(slot, item, self.language)):
                name = shown = read.name if read.rarity in ("unique", "relic") else read.base or read.name
            fallback = SILHOUETTES.get(slot) or SILHOUETTES.get(_slot_kind(slot))
            art = item_art_ref(name, item.get("base") or "") if name != "—" else ""
            rows.append((slot_label(slot, self.language), shown,
                         art or (f"assets/ui/icon_{fallback}.png" if fallback else "")))
        self.overview_rows("gear", rows, more=len(gear) > 4)
        groups = setup.get("gems", [])
        self.overview_chip("gems", self.text(f"{len(groups)} Fertigkeiten", f"{len(groups)} skills") if groups else
                           self.text("Fertigkeiten offen", "Skills pending"))
        rows = []
        for group in groups[:4]:
            record, title, _note = self.reference(group, "skills")
            rows.append(("", title, record.get("icon") or record.get("imageLocal") or ""))
        self.overview_rows("gems", rows, more=len(groups) > 4)
        nodes = tree_nodes(setup)
        tree = setup.get("tree", {}) if isinstance(setup.get("tree"), dict) else {}
        self.overview_chip("tree", node_count(len(nodes), self.language) if nodes else
                           self.text("Noch keine Passivpunkte", "No passives yet"))
        asc = setup.get("ascendancy", "")
        counts = [(self.text("Gemeinsam", "Shared"), len(tree.get("main", []) or [])),
                  (self.text("Waffenset I", "Weapon set I"), len(tree.get("I", []) or [])),
                  (self.text("Waffenset II", "Weapon set II"), len(tree.get("II", []) or [])),
                  (self.asc_labels.get(asc, asc) or self.text("Aszendenz", "Ascendancy"), len(tree.get("asc", []) or []))]
        detail = self.phase_detail(self.phase) if self.phase > 0 else ""
        self.overview_bars(counts, detail if "+" in detail else "")
        # What still keeps values open, in the player's words.
        reasons = list(dict.fromkeys(reason_text(entry, self.language) for entry in result["open"]))
        self.overview_note.configure(text=(self.text("Noch offen: ", "Still open: ") + " ".join(reasons[:2]) +
                                           (" …" if len(reasons) > 2 else "")) if reasons else "")

    def overview_chip(self, key, text):
        """The count of an overview card as a round chip beside its title."""
        summary, lines = self.overview_cards[key]
        if summary.cget("text") == text:
            return
        colors = self.palette
        font = tkfont.Font(root=summary, font=summary.cget("font"))
        image = pill_image(summary, font.measure(text) + 18, font.metrics("linespace") + 6,
                           mix_color(colors.card, lines.tint, .14))
        summary.configure(text=text, image=image, fg=mix_color(lines.tint, colors.text, .35))
        summary.image = image

    def overview_rows(self, key, rows, *, more=False):
        """Gear or skills of an overview card: a round disc with the picture, the slot and the name. Drawn anew
        only when they change, so a value update does not flicker the cards."""
        summary, lines = self.overview_cards[key]
        self.overview_lines[key] = [f"{slot}: {name}" if slot else name for slot, name, _art in rows]
        shown = (tuple(rows), more, self.language)
        if self.overview_shown.get(key) == shown:
            return
        self.overview_shown[key] = shown
        for child in lines.winfo_children():
            child.destroy()
        colors, family = self.palette, chrome_family(self.app)
        size = self.looks.px(26)
        ground = mix_color(colors.card, "#000000", .25)
        edge = mix_color(colors.card, lines.tint, .45)
        for slot, name, art in rows:
            row = tk.Frame(lines, bg=colors.card)
            row.pack(fill="x", pady=(0, 5))
            glyph = None if art else "inventory" if key == "gear" else "gem"
            picture = disc_icon(row, size, art=art or None, glyph=glyph, color=lines.tint, ground=ground, edge=edge)
            disc = tk.Label(row, image=picture, bg=colors.card, bd=0)
            disc.image = picture
            disc.pack(side="left", padx=(0, 8))
            if slot:
                tk.Label(row, text=slot, bg=colors.card, fg=colors.muted, anchor="w", width=12,
                         font=(family, 8)).pack(side="left")
            tk.Label(row, text=name, bg=colors.card, fg=colors.text, anchor="w",
                     font=(family, 9)).pack(side="left", fill="x", expand=True)
        if more:
            tk.Label(lines, text="…", bg=colors.card, fg=colors.muted, anchor="w",
                     font=(family, 9)).pack(fill="x")

    def overview_bars(self, counts, detail=""):
        """The passive tree card: one thin round bar per part of the tree, as share of all its points."""
        summary, lines = self.overview_cards["tree"]
        self.overview_lines["tree"] = [f"{label} · {count}" for label, count in counts] + ([detail] if detail else [])
        shown = (tuple(counts), detail)
        if self.overview_shown.get("tree") == shown:
            return
        self.overview_shown["tree"] = shown
        for child in lines.winfo_children():
            child.destroy()
        colors, family, px = self.palette, chrome_family(self.app), self.looks.px
        total = max(1, sum(count for _label, count in counts))
        track = mix_color(colors.card, colors.text, .1)
        for label, count in counts:
            row = tk.Frame(lines, bg=colors.card)
            row.pack(fill="x", pady=(0, 7))
            head = tk.Frame(row, bg=colors.card)
            head.pack(fill="x")
            tk.Label(head, text=label, bg=colors.card, fg=colors.text, anchor="w", font=(family, 8)).pack(side="left")
            tk.Label(head, text=str(count), bg=colors.card, fg=colors.text, font=(family, 8, "bold")).pack(side="right")
            bar = tk.Canvas(row, bg=colors.card, height=px(5), highlightthickness=0, bd=0)
            bar.pack(fill="x", pady=(px(3), 0))
            bar.share = count / total

            def draw(event, bar=bar):
                bar.delete("all")
                middle, thick = event.height / 2, max(2, event.height - 1)
                left, right = thick / 2, max(thick / 2, event.width - thick / 2)
                bar.create_line(left, middle, right, middle, fill=track, width=thick, capstyle="round")
                if bar.share > 0:
                    end = left + (right - left) * bar.share
                    bar.create_line(left, middle, max(left + .5, end), middle, fill=lines.tint, width=thick,
                                    capstyle="round")
            bar.bind("<Configure>", draw)
        if detail:
            tk.Label(lines, text=detail, bg=colors.card, fg=colors.muted, anchor="w", justify="left",
                     font=(family, 8)).pack(fill="x")

    def show_saved_state(self):
        if self.dirty:
            text = self.text("Ungespeicherte Änderungen", "Unsaved changes")
        elif self.key in self.store.plans:
            text = self.text("Lokal gespeichert", "Saved locally")
        elif self.hud_source_key in getattr(self.app, "bundled_plans", {}):
            text = self.text("Guide als Entwurf", "Guide as draft")
        else:
            text = self.text("Neuer Plan", "New plan")
        self.saved_state.configure(text=text)

    def duplicate(self):
        name = self.name.get().strip()
        if not name:
            self.prepare_save()
            return
        self.name.set(self.text(f"{name} (Kopie)", f"{name} (copy)"))
        self.key = None
        if self.save():
            self.give_status("Kopie lokal gespeichert.", "Copy saved locally.")
