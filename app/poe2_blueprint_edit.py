"""The editor of the Blueprint planner in the look of its reading view (Fabi, 23.12.2026: "Bearbeiten" still opened the
old view).

    PlanEditor    the editor (poe2_build_import_interface_ui) as a page: one head, no column of values, larger letters
    GearPage      the values and the gear as the reading view shows them; beside them what the chosen place holds
    SkillsPage    the skills and the round of sockets as the reading view shows them; beside them the chosen gem

The pages draw with the reading view's CharacterTab and read the setup the editor holds; what a click changes, the
editor's own mixins do.
"""

from copy import deepcopy
from functools import cached_property
import tkinter as tk
from tkinter import ttk

from poe2_atlas_looks import fit, measure
from poe2_blueprint_art import disc
from poe2_blueprint_character import CharacterTab, clamp
from poe2_blueprint_data import Gem, Setup, Skill, read_gem
from poe2_build_import_interface_controls import Pill, PlanMenu, RoundCard
from poe2_build_import_interface_gems import GemPicker, GemPreview, catalog_id, is_skill_socket, socket_choices, \
    socket_id
from poe2_build_import_interface_inventory import Suggestions, _item_matches, _modifier_matches, _name, \
    _ScrollColumn, _wish_matches
from poe2_build_import_interface_ui import BuildImportInterfaceWindow
from poe2_build_import_interface_workspace import chrome_family
from poe2_build_items import item_card, item_rarity, render_item_card
from poe2_build_loadout import CHARM_SLOTS
from poe2_build_values_ui import phase_reading, reckoned_setup
from poe2_item_actions import item_clipboard_text, trade_closed, trade_item
from poe2_item_actions_ui import open_trade_dialog
from poe2_mod_icons import sign_icon
from poe2_overlay_controls import watch
from poe2_sheet import ModeTrack, SearchField

SOCKETS = 5
MORE = "+"  # the last place of the jewels: another socket
PAGES = ((0, "Ausrüstung", "Gear"), (1, "Fertigkeiten", "Skills"), (2, "Passivbaum", "Passive Tree"),
         (3, "Hinweise", "Guide notes"))


class EditState(Setup):
    """The setup under the editor's hands, every skill with all of its sockets."""

    def __init__(self, editor):
        super().__init__(editor.setup, editor.language)
        self.editor = editor

    def reading(self, weapon_set=1):
        if weapon_set not in self._readings:
            self._readings[weapon_set] = phase_reading(self.editor, weapon_set)
        return self._readings[weapon_set]

    def gem(self, row, kind):
        """A gem the catalogue does not know keeps its place under the name the plan has."""
        if found := read_gem(row, kind, self.language):
            return found
        return Gem(socket_id(row) or "?", self.editor.reference(row, "skills" if kind == "skill" else "supports")[1],
                   "", kind)

    @cached_property
    def skills(self):
        free, found = self.editor.text("Frei", "Free"), []
        for row in self.raw.get("gems") or ():
            known = row.get("sockets") or ()
            sockets = tuple(self.gem(each, "skill" if is_skill_socket(each) else "support") if socket_id(each) else
                            Gem("", free, "", "support")
                            for each in [*known, *[None] * max(0, SOCKETS - len(known))][:SOCKETS])
            found.append(Skill(self.gem(row, "skill"), (), sockets, row.get("enabled") is not False,
                               str(row.get("weaponSet") or "")))
        return tuple(found)


class EditPage(CharacterTab):
    """A page of the editor that draws like the reading view, with the host's palette and letters."""

    def __init__(self, editor, parent):
        self.editor, self.state = editor, None
        self.slot, self.weapon_set, self.origins = editor.gear_slot, 1, {}
        super().__init__(editor.host, parent)

    @property
    def phase(self):
        if self.state is None:
            self.state = EditState(self.editor)
        return self.state

    def sheets(self):
        return [sheet for panel in self.panels for sheet in panel.sheets]

    def refresh(self):
        self.state = None
        for panel in self.panels:
            panel.draw()


class GearPage(EditPage):
    set_two = True  # both weapon sets can be filled at any time

    def build(self):
        self.values, self.doll = self.panel(self.draw_values), self.panel(self.draw_doll)
        self.inspector = _ScrollColumn(self.frame, self.owner.palette.shell)
        self.frame.bind("<Configure>", self.place_page)

    def place_page(self, _event=None):
        width, height, px = self.frame.winfo_width(), self.frame.winfo_height(), self.owner.px
        if width <= 1:
            return
        gap, left, right = px(16), clamp(width * .19, px(176), px(290)), clamp(width * .32, px(300), px(520))
        self.place(self.values, 0, 0, left, height)
        self.place(self.doll, left + gap, 0, width - left - right - 2 * gap, height)
        self.place(self.inspector.frame, width - right, 0, right, height)

    def places(self):
        return self.editor.slots

    def charms(self):
        """The charms there are, places for three, and one more once those are full."""
        gear = self.editor.setup["gear"]
        found = [slot for slot in self.editor.slots if slot.startswith("charm") and gear.get(slot)]
        return [slot for index in range(1, CHARM_SLOTS + 1)
                if (slot := f"charm{index}") in found or index <= max(3, len(found) + 1)]

    def show_gear(self):
        self.state = None
        self.slot, self.weapon_set = self.editor.gear_slot, int(self.editor.weapon_set)
        self.doll.draw()

    def show_values(self):
        self.state = None
        self.weapon_set = int(self.editor.weapon_set)
        self.values.draw()

    def choose_slot(self, slot):
        self.editor.focus_slot(slot)

    def choose_set(self, weapon_set):
        self.editor._switch_set(str(weapon_set))
        self.show_values()

    def more_places(self):
        return () if len(self.editor.setup["gear"]) >= 64 else (MORE,)

    def draw_place(self, sheet, slot, x0, x1, y0, y1):
        """MORE at the end of the jewels: a + for another socket."""
        if slot != MORE:
            return super().draw_place(sheet, slot, x0, x1, y0, y1)
        colors, px, tag = self.owner.palette, self.owner.px, f"slot:{slot}"
        sheet.paint.box(x0, y0, x1, y1, px(12), colors.field, tags=(tag,))
        sheet.paint.image(sign_icon(sheet, "plus", px(22), colors.text), (x0 + x1) / 2, (y0 + y1) / 2, tags=(tag,))
        sheet.click(tag, self.editor.add_jewel)
        sheet.tips[tag] = "", self.owner.text("Juwelenslot dazu", "Add a jewel socket", "Jewel-Slot dazu")


class SkillsPage(EditPage):
    def build(self):
        self.list = self.panel(self.draw_list, foot=self.draw_list_foot)
        self.orbit = self.panel(self.draw_orbit, ground=self.owner.palette.shell)
        self.side = tk.Frame(self.frame, bg=self.owner.palette.shell)
        self.frame.bind("<Configure>", self.place_page)

    def place_page(self, _event=None):
        width, height, px = self.frame.winfo_width(), self.frame.winfo_height(), self.owner.px
        if width <= 1:
            return
        gap, left, right = px(12), clamp(width * .22, px(200), px(330)), clamp(width * .32, px(292), px(500))
        self.place(self.list, 0, 0, left, height)
        self.place(self.orbit, left + gap, 0, width - left - right - 2 * gap, height)
        self.place(self.side, width - right, 0, right, height)

    @property
    def current(self):
        index = self.editor.selected_index(self.editor.gems)
        return index if index is not None and index < len(self.phase.skills) else None

    @property
    def chosen_gem(self):
        skill, index = self.phase.skills[self.current], self.editor.selected_index(self.editor.socket_list)
        return skill.gem if index is None else skill.sockets[index]

    @staticmethod
    def filled(skill):
        return sum(bool(gem.id) for gem in skill.sockets)

    def choose_skill(self, index, gem=None, draw=True):
        if self.editor.save_gem():
            self.editor.pick_skill(index)

    def choose_socket(self, index):
        if self.editor.save_gem():
            self.editor.pick_socket(index)

    def list_head(self, sheet):
        return self.owner.px(2)

    def draw_list_foot(self, sheet, width):
        return sheet.button(0, 0, width, "+ " + self.owner.text("Fertigkeit", "Skill"),
                            lambda: self.editor.choose_skill(), tone="plain", height=44)

    def draw_title(self, sheet, skill, width):
        """The name; what the gem does stands in the card beside it."""
        y = sheet.words(width / 2, 0, skill.name, 21, "bold", align="center", width=width, limit=2)
        chips = [] if skill.enabled else [{"text": self.owner.text("Ausgeschaltet", "Off"), "tone": "dim"}]
        return sheet.chips(0, width, y + self.owner.px(10), chips, align="center") if chips else y

    def draw_gem_art(self, sheet, gem, x, y, size, enabled=True, tags=()):
        if gem.id and gem.icon:
            super().draw_gem_art(sheet, gem, x, y, size, enabled, tags=tags)
        else:
            sheet.create_text(round(x), round(y), text="?" if gem.id else "+", font=sheet.font(22, "bold"),
                              fill=self.owner.palette.muted, tags=tags)


class Choice:
    """Which row of a list is chosen, with the part of ttk.Treeview's calls the editor's gem pages use: the lists
    themselves are drawn (SkillsPage)."""

    def __init__(self):
        self.rows, self.chosen = [], ()

    def get_children(self):
        return tuple(self.rows)

    def exists(self, row):
        return row in self.rows

    def delete(self, *rows):
        self.rows = [row for row in self.rows if row not in rows]
        self.selection_remove(*rows)

    def selection(self):
        return self.chosen

    def selection_set(self, row):
        self.chosen = (str(row),)

    def selection_remove(self, *rows):
        self.chosen = tuple(row for row in self.chosen if row not in rows)

    def see(self, _row):
        """All rows show."""

    def focus(self, _row=None):
        """The mouse chooses."""

    focus_set = focus


class ButtonGrid(tk.Frame):
    """The round buttons of a card, all of one size: two in a row; the keys in `whole` and a last single one are as
    wide as the card. In a narrow column their letters shrink together, at last they stand one below the other."""

    HIGH, GAP = 42, 10

    def __init__(self, parent, host, *, ground=None, whole=()):
        self.host, self.ground, self.whole = host, ground or host.palette.card, whole
        super().__init__(parent, bg=self.ground)
        self.columnconfigure((0, 1), weight=1, uniform="half")
        self.pills, self.texts, self.keys, self.rows, self.size, self.room = {}, {}, (), [], 12, 0
        self.bind("<Configure>", lambda event: self.fit(event.width))

    def add(self, key, text, command):
        pill = self.pills[key] = Pill(self, text, command, looks=self.host.round_looks, size=12, padx=8, pady=5,
                                      ground=self.ground)
        self.texts[key] = text
        return pill.button

    def set_text(self, key, text):
        self.texts[key] = text
        self.pills[key].button.configure(text=text)
        self.fit()

    def show(self, *keys):
        self.keys = tuple(key for key in keys if key)
        self.fit()

    def pairs(self):
        rows = []
        for key in self.keys:
            if rows and len(rows[-1]) == 1 and not {rows[-1][0], key} & set(self.whole):
                rows[-1].append(key)
            else:
                rows.append([key])
        return rows

    def fits(self, rows, size):
        px, font = self.host.px, self.host.font(size, "bold")
        half = (self.room - px(self.GAP)) / 2
        return all(measure(self, font, self.texts[key]) + px(24) <= (self.room if len(row) == 1 else half)
                   for row in rows for key in row)

    def fit(self, width=None):
        self.room = width or self.room
        pairs, single = self.pairs(), [[key] for key in self.keys]
        rows, size = (pairs, self.size) if self.room <= 1 else next(
            ((rows, size) for rows in (pairs, single) for size in (12, 11, 10) if self.fits(rows, size)), (single, 10))
        if rows != self.rows:
            self.lay_out(rows)
        if size != self.size:
            self.size = size
            for pill in self.pills.values():
                pill.size = size
                pill.button.configure(style=pill.style_for(pill.tone))

    def lay_out(self, rows):
        px = self.host.px
        for key in [key for row in self.rows for key in row]:
            self.pills[key].grid_forget()
        for line in range(max(len(rows), len(self.rows))):
            gap = px(self.GAP) if line else 0
            self.rowconfigure(line, minsize=px(self.HIGH) + gap if line < len(rows) else 0)
            for column, key in enumerate(rows[line] if line < len(rows) else ()):
                paired, half = len(rows[line]) == 2, px(self.GAP) // 2
                self.pills[key].grid(row=line, column=column, columnspan=1 if paired else 2, sticky="nsew",
                                     padx=(half if column else 0, half if paired and not column else 0), pady=(gap, 0))
        self.rows = rows


class PlanEditor(BuildImportInterfaceWindow):
    page_row, first_page = PAGES, 0
    margins = 0
    button_points, field_points = 11, 12
    name_sizes = 16, 15, 14, 13, 12

    @property
    def tree_margins(self):
        return self.edges()

    # The head ----------------------------------------------------------------------------------------------------

    def make_toolbar(self, content):
        """Picture, name and class, HUD and save, as in the reading view's head; everything else in one menu."""
        host, colors, px = self.host, self.host.palette, self.host.px
        family = chrome_family(self.app)
        bar = self.bar = tk.Frame(content, bg=colors.bar, padx=px(16), pady=px(6))
        bar.pack(fill="x")
        bar.columnconfigure(0, weight=1)
        who = self.head_who = tk.Frame(bar, bg=colors.bar)
        who.grid(row=0, column=0, sticky="ew")
        who.columnconfigure(2, weight=1)
        self.read_button = host.pill(who, "‹", host.read, padx=10)
        self.read_button.grid(row=0, column=0, rowspan=2, padx=(0, px(12)))
        self.portrait_size = px(42)
        self.portrait = tk.Label(who, bg=colors.bar, bd=0, padx=0, pady=0, cursor="hand2")
        self.portrait.grid(row=0, column=1, rowspan=2, padx=(0, px(6)))
        self.name = tk.StringVar(self.window)
        self.name_entry = ttk.Entry(who, textvariable=self.name, width=10, font=(self.looks.heading_family, 16, "bold"),
                                    style=self.looks.entry(colors.bar, quiet=True))
        self.name_entry.grid(row=0, column=2, sticky="ew")
        self.name_fonts, self.naming = {}, False
        self.name_short = tk.Label(who, bg=colors.bar, fg=colors.text, anchor="w", bd=0, pady=0, cursor="xterm",
                                   padx=self.looks.px(8))
        self.name_short.bind("<Button-1>", lambda _event: self.name_entry.focus_set())
        self.name_entry.bind("<Configure>", lambda _event: self.fit_name(), add="+")
        self.name_entry.bind("<FocusIn>", lambda _event: self.name_focus(True), add="+")
        self.name_entry.bind("<FocusOut>", lambda _event: self.name_focus(False), add="+")
        watch(self.window, self.name, lambda *_args: self.fit_name())
        self.identity = tk.Label(who, bg=colors.bar, fg=colors.muted, bd=0, padx=self.looks.px(8), pady=0, anchor="w",
                                 font=(family, 11), cursor="hand2", compound="right",
                                 image=self.looks.glyph("caret", colors.muted))
        self.identity.grid(row=1, column=2, sticky="w")
        self.class_menu = PlanMenu(bar, host.round_looks, max_rows=16, size=12)
        for label in (self.portrait, self.identity):
            label.bind("<Button-1>", self.open_class_menu)

        tools = self.head_tools = tk.Frame(bar, bg=colors.bar)
        tools.grid(row=0, column=2, sticky="e", padx=(px(16), 0))
        self.use_button = self.tool(tools, self.text("Im HUD benutzen", "Use in the HUD"), self.use_in_hud).button
        self.save_label = self.text("Speichern", "Save")
        self.save_button = self.tool(tools, self.save_label, self.save, tone="primary").button
        self.plan_menu = self.more_menu = menu = PlanMenu(bar, host.round_looks, size=12)
        menu.add_command(label=self.text("Neue Phase aus diesem Setup", "New phase from this setup"),
                         command=self.add_phase)
        menu.add_command(label=self.text("Phase umbenennen …", "Rename phase …"), command=self.rename_phase)
        menu.add_command(label=self.text("Phase entfernen …", "Remove phase …"), command=self.remove_phase)
        self.phase_entries = 1, 2
        menu.add_command(label=self.text("Phasen verwalten …", "Manage phases …"), command=self.open_planning)
        menu.add_separator()
        menu.add_command(label=self.text("Alle Charakterwerte", "All character values"), command=self.show_values)
        menu.add_command(label=self.text("Vollbild an oder aus", "Full screen on or off"),
                         command=self.toggle_full_screen)
        menu.add_separator()
        menu.add_command(label=self.text("Neuer leerer Plan", "New blank plan"), command=self.new)
        menu.add_command(label=self.text("Build duplizieren", "Duplicate build"), command=self.duplicate)
        menu.add_command(label=self.text("Lokalen Plan löschen …", "Delete local plan …"), command=self.delete_saved)
        self.delete_entry = menu.index("end")
        self.more_button = Pill(tools, "", looks=host.round_looks, size=12, padx=8, pady=6, menu=menu,
                                image=self.looks.glyph("more", colors.text))
        self.more_button.pack(side="left", padx=(px(8), 0), fill="y")
        self.close_mark = host.close_button(bar, who)
        if self.close_mark is not None:
            self.close_mark.grid(row=0, column=3, sticky="e", padx=(px(10), 0))
        self.values_job, self.values_state = None, None

    def tool(self, parent, text, command, **options):
        pill = self.host.pill(parent, text, command, **options)
        pill.pack(side="left", padx=(self.host.px(8), 0))
        return pill

    def open_class_menu(self, _event=None):
        label = self.identity
        self.class_menu.tk_popup(label.winfo_rootx(), label.winfo_rooty() + label.winfo_height() + self.host.px(6))

    def make_page_row(self, _content):
        """The tabs and the phase, below the name or, in a wide window, beside it."""
        host, colors, px, bar = self.host, self.host.palette, self.host.px, self.bar
        ways = self.head_ways = tk.Frame(bar, bg=colors.bar)
        self.track = ModeTrack(ways, host, [(index, self.text(de, en)) for index, de, en in self.page_row],
                               self.select_page, ground=colors.bar)
        self.track.frame.pack(side="left")
        self.page_pills = self.track.pills
        phases = tk.Frame(ways, bg=colors.bar)
        phases.pack(side="left", padx=(px(16), 0))
        self.phase_list = PlanMenu(bar, host.round_looks, max_rows=16, size=12)
        self.phase_menu = self.menu(self.window)  # of a right click
        self.phase_back = host.pill(phases, "‹", lambda: self.step_phase(-1), padx=10)
        self.phase_pill = host.pill(phases, "▾", tone="signal", menu=self.phase_list, padx=16)
        self.phase_next = host.pill(phases, "›", lambda: self.step_phase(1), padx=10)
        for column, pill in enumerate((self.phase_back, self.phase_pill, self.phase_next)):
            pill.grid(row=0, column=column, sticky="ew", padx=(0, px(5)))
        self.phase_pill.button.bind("<Button-3>", lambda event: self.phase_context(event, self.phase))
        self.head_wide = None
        bar.bind("<Configure>", self.fit_head)

    def fit_phase(self):
        """The phase's name takes what the tabs leave of the row. In a narrow tab the arrows go; the menu has all."""
        px, font, titles, phases = self.host.px, self.host.font(12, "bold"), self.phase_titles(), self.phase_pill.master
        # As wide as the longest name: nothing moves from one phase to the next.
        room = min(px(300), max(measure(self.window, font, title) for title in titles))
        if (width := self.bar.winfo_width()) > 1:
            arrows = self.phase_back, self.phase_next
            free = width - 2 * px(16) - px(16) - px(80) - px(5) - self.track.frame.winfo_reqwidth()
            beside = free - sum(pill.winfo_reqwidth() + px(5) for pill in arrows)
            for arrow in arrows:
                arrow.grid() if beside >= px(80) else arrow.grid_remove()
            room = max(px(80), min(room, beside if beside >= px(80) else free))
        title, column = fit(self.window, font, titles[self.phase + 1], room), round(room) + px(80)
        if title != self.phase_pill.button["text"] or column != int(phases.columnconfigure(1)["minsize"]):
            self.phase_pill.button.configure(text=title)
            phases.columnconfigure(1, minsize=column)
            self.bar.update_idletasks()

    def fit_head(self, _event=None):
        """One row where the name keeps enough room beside the tabs, else two."""
        width, px = self.bar.winfo_width(), self.host.px
        if width <= 1:
            return
        self.fit_phase()
        close = self.close_mark.winfo_reqwidth() + px(10) if self.close_mark is not None else 0
        room = width - 2 * px(16) - close - self.head_tools.winfo_reqwidth() - px(16)
        wide = room - self.head_ways.winfo_reqwidth() - px(24) >= px(480)
        if wide != self.head_wide:
            self.head_wide = wide
            if wide:
                self.head_ways.grid(row=0, column=1, columnspan=1, sticky="w", padx=(px(24), 0), pady=0)
            else:
                self.head_ways.grid(row=1, column=0, columnspan=4, sticky="w", padx=0, pady=(px(8), px(4)))

    def notice_spot(self, width):
        """Right of the tabs and the phase, where the second row is free."""
        px, ways = self.host.px, self.head_ways
        if self.head_wide or ways.winfo_x() + ways.winfo_reqwidth() + width + px(32) > self.bar.winfo_width():
            return None
        return {"relx": 1, "x": -px(16), "y": self.bar.winfo_y() + ways.winfo_y() + ways.winfo_height() // 2,
                "anchor": "e"}

    def make_sidebar(self, _parent):
        """The values stand on the gear page."""

    def show_saved(self):
        self.plan_menu.entryconfigure(self.delete_entry,
                                      state="normal" if self.key in self.store.plans else "disabled")

    def show_saved_state(self):
        """The save button's dot says it."""

    def toggle_full_screen(self, leave=False):
        full = bool(int(self.window.attributes("-fullscreen")))
        if full or not leave:
            self.window.attributes("-fullscreen", not full)

    def refresh_phase_picker(self):
        titles, menu = self.phase_titles(), self.phase_list
        menu.delete(0, "end")
        for index, title in enumerate(titles, -1):
            menu.add_command(label="   ·   ".join(filter(None, (title, self.phase_detail(index)))),
                             command=lambda index=index: self.select_phase(index))
        menu.current = self.phase + 1
        self.fit_phase()
        last = len(self.build["phases"]) - 1
        self.phase_back.button.configure(state="normal" if self.phase > -1 else "disabled")
        self.phase_next.button.configure(state="normal" if self.phase < last else "disabled")
        for index in self.phase_entries:
            self.more_menu.entryconfigure(index, state="normal" if self.phase >= 0 else "disabled")
        planning = getattr(self, "planning", None)
        if planning is not None and planning.window.winfo_exists():
            planning.refresh()
        self.show_portrait()
        self.bar.update_idletasks()
        self.fit_head()

    # The class ---------------------------------------------------------------------------------------------------

    def show_class(self):
        menu, chosen = self.class_menu, (self.setup.get("className", ""), self.setup.get("ascendancy", ""))
        menu.delete(0, "end")
        menu.current = None
        for name, label in self.class_labels.items():
            for asc in ("", *self.classes.get(name, {}).get("ascendancies", ())):
                if (name, asc) == chosen:
                    menu.current = len(menu.entries)
                menu.add_command(label=f"      {self.asc_labels.get(asc, asc)}" if asc else label,
                                 command=lambda name=name, asc=asc: self.choose_class(name, asc))
        self.show_identity()

    def choose_class(self, name, ascendancy=""):
        self.setup["className"], self.setup["ascendancy"] = name, ascendancy
        self.refresh()

    def show_identity(self):
        plan = reckoned_setup(self).get("blueprintPlan")
        level = plan.get("calculation", {}).get("level") if isinstance(plan, dict) else None
        name, asc = self.setup.get("className", ""), self.setup.get("ascendancy", "")
        self.identity.configure(text=" · ".join(filter(None, (
            self.class_labels.get(name, name) or self.text("Klasse wählen", "Choose class"),
            self.asc_labels.get(asc, asc),
            self.text(f"Stufe {level}", f"Level {level}", f"Level {level}") if type(level) is int else ""))) + " ")

    def show_portrait(self):
        art = self.setup.get("ascendancy") or self.setup.get("className")
        image = disc(self.window, art, self.portrait_size, zoom=1.8) if art else None
        if image is None:
            image = self.icon("build", self.theme.accent, round(self.portrait_size * .64))
        self.portrait_image = image
        self.portrait.configure(image=image, width=self.portrait_size, height=self.portrait_size)

    def refresh_values(self):
        self.values_job = None
        if self.window.winfo_exists():
            self.values_state = (self.phase, str(self.weapon_set), deepcopy(self.setup))
            self.gear_page.show_values()
            self.show_identity()

    # Gear --------------------------------------------------------------------------------------------------------

    def edges(self):
        return tuple(map(self.host.px, (24, 20, 24, 16)))

    def edge(self, page):
        page.configure(padding=self.edges())
        return page

    def make_phases(self, page):
        super().make_phases(self.edge(page))

    @property
    def note_edge(self):
        return self.host.px(24)

    def make_items(self, page):
        self.gear_slot, self.weapon_set, self.slots = "main1", "1", []
        self.editing_gear = self.upgrade_open = False
        self.slot_buttons = {}  # the places are drawn
        self.gear_page = GearPage(self, self.edge(page))
        self.gear_page.frame.pack(fill="both", expand=True)
        self.equipment, self.inspector = None, self.gear_page.inspector
        self._make_inspector(self.inspector.body)

    def card(self, parent):
        """A quiet card of the right column, as below the item in "Dein Charakter"."""
        colors, px = self.host.palette, self.host.px
        card = RoundCard(parent, self.host.looks, fill=colors.card, edge=colors.card, ground=colors.shell, padx=18,
                         pady=16, radius=px(16))
        card.pack(fill="x", pady=(0, px(12)))
        return card

    def heading(self, parent, text=""):
        return tk.Label(parent, text=text, anchor="w", bg=parent.cget("bg"), fg=self.host.palette.text, bd=0, padx=0,
                        pady=0, font=self.host.font(15, "bold"))

    def _make_inspector(self, right):
        """The item's card, then quiet cards: what to do with the place, the upgrade to plan, the wished modifiers."""
        theme, colors, px, font = self.theme, self.host.palette, self.host.px, self.host.font
        self.item_preview = tk.Frame(right, bg=colors.shell)
        self.place_card = self.card(right)
        body = self.place_card.body
        self.slot_title = self.heading(body)
        self.slot_title.pack(fill="x")
        self.free_note = tk.Label(body, text=self.text("Noch frei", "Still empty"), anchor="w", bg=colors.card,
                                  fg=colors.muted, bd=0, padx=0, pady=0, font=font(12))
        self.item_picker = SearchField(body, self.host.looks, self.text("Item suchen", "Search items"),
                                       on_clear=lambda: self.item_picker.delete(0, "end"))
        self.item_picker.pack(fill="x", pady=px(12))
        self.item_suggestions = Suggestions(
            self.item_picker, theme, lambda query: _item_matches(self.gear_slot, self.language, query),
            self._choose_item, self.text("Kein Treffer. Mit Enter eigenen Namen verwenden.",
                                         "No match. Press Enter to use your own name."),
            hint=self.text("Mit Klick oder ↑ ↓ und Enter ausrüsten.", "Click or use ↑ ↓ and Enter to equip."))
        self.item_picker.bind("<Return>", self._typed_item)
        tools = self.item_tools = ButtonGrid(body, self.host, whole=("craft",))
        tools.pack(fill="x")
        self.craft_button = tools.add("craft", "", self._open_craft)
        tools.add("catalogue", self.text("Katalog …", "Catalogue …"), self._open_catalogue)
        self.remove_item_button = tools.add("remove", self.text("Ablegen", "Unequip"), lambda: self._choose_item(""))
        tools.add("copy", self.text("Item kopieren", "Copy item"), self.copy_item)
        tools.add("trade", self.text("Handel …", "Trade …"), self.trade_item)
        self.shown_item = self.copied_job = self.trade_dialog = None

        self.wish_place = self.card(right)
        upgrade = self.wish_place.body
        self.upgrade_toggle = tk.Button(upgrade, anchor="w", relief="flat", bd=0, highlightthickness=0, padx=0, pady=0,
                                        bg=colors.card, activebackground=colors.card, fg=colors.text, compound="left",
                                        activeforeground=colors.text, cursor="hand2", font=font(15, "bold"),
                                        command=self._toggle_upgrade)
        self.upgrade_toggle.pack(fill="x")
        self.upgrade_target = tk.Label(upgrade, anchor="w", justify="left", bg=colors.card, fg=colors.muted, bd=0,
                                       padx=0, pady=0, font=font(12))
        self.upgrade_target.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width)))
        self.upgrade_fields = tk.Frame(upgrade, bg=colors.card)
        self.goal_text, self.mod_text = tk.StringVar(right), tk.StringVar(right)
        self.item_goal = self.wide_field(self.text("Wofür brauche ich das Upgrade?", "Why upgrade this slot?"),
                                         self.goal_text)
        self.item_mod = self.wide_field(self.text("Gewünschter Wert (z. B. Leben)", "Wanted stat (e.g. life)"),
                                        self.mod_text)
        self.mod_suggestions = Suggestions(
            self.item_mod, theme, lambda query: _modifier_matches(
                self.gear_slot, self.setup["gear"].get(self.gear_slot, {}), self.language, query), self.mod_text.set,
            self.text("Kein Katalogtreffer. Eigener Wunschwert bleibt erhalten.",
                      "No catalogue match. Your custom target is kept."), preview=True)
        watch(right, self.goal_text, self._edit_target)
        watch(right, self.mod_text, self._edit_target)
        self._make_wishes(right)

    def wide_field(self, label, text):
        colors, px, font = self.host.palette, self.host.px, self.host.font(12)
        tk.Label(self.upgrade_fields, text=label, bg=colors.card, fg=colors.muted, anchor="w", bd=0, padx=0, pady=0,
                 font=font).pack(fill="x", pady=(px(12), px(6)))
        entry = ttk.Entry(self.upgrade_fields, textvariable=text, font=font, width=1,
                          style=self.host.round_looks.entry(colors.card))
        entry.pack(fill="x", ipady=px(1))
        return entry

    def _upgrade_caption(self):
        colors, px = self.host.palette, self.host.px
        self.upgrade_toggle.configure(text="  " + self.text("Upgrade planen", "Plan an upgrade"), image=sign_icon(
            self.window, "down" if self.upgrade_open else "right", px(17), colors.muted))
        target = self.mod_text.get() or self.goal_text.get()
        self.upgrade_target.configure(text=target)
        for part, shown, space in ((self.upgrade_target, target and not self.upgrade_open, px(8)),
                                   (self.upgrade_fields, self.upgrade_open, 0)):
            if shown:
                part.pack(fill="x", pady=(space, 0))
            else:
                part.pack_forget()

    def show_slot(self):
        super().show_slot()
        item, tools = self.setup["gear"].get(self.gear_slot, {}), self.item_tools
        if self.craft_button.instate(["disabled"]):  # in the words a narrow column has room for
            tools.set_text("craft", self.text("Feste Modifikatoren", "Fixed modifiers", "Feste Mods")
                           if item_rarity(item) == "unique" else self.text("Affixdaten fehlen", "No affix data"))
        else:
            tools.set_text("craft", self.craft_button["text"])
        self.free_note.pack_forget()
        if self.shown_item is None:
            self.free_note.pack(after=self.slot_title, fill="x", pady=(self.host.px(4), 0))
        self.reset_copied()
        there = self.shown_item is not None
        tools.show("craft", "catalogue", _name(item) and "remove", there and item_clipboard_text(item) and "copy",
                   there and trade_item(item) is not None and not trade_closed() and "trade")

    def show_item_card(self, item):
        """The item in the game's look, as in "Dein Charakter"; what one can do with it stands in the card below."""
        host, self.shown_item = self.host, item
        if item is None:
            self.item_preview.pack_forget()
            return
        render_item_card(self.item_preview, item_card(item, self.language), self.theme, px=host.px, font=host.font,
                         language=self.language, app=self.app, icon_size=72).pack(fill="x", pady=(0, host.px(12)))
        self.item_preview.pack(fill="x", before=self.place_card)

    def copy_item(self):
        """The item for Path of Building; the button says for a moment that it worked."""
        self.reset_copied()
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(item_clipboard_text(self.shown_item))
        except tk.TclError:
            said = self.text("Kopieren fehlgeschlagen", "Copy failed")
        else:
            said = self.text("Für PoB kopiert", "Copied for PoB")
        self.item_tools.set_text("copy", said)
        self.copied_job = self.item_tools.after(1400, self.reset_copied)

    def reset_copied(self):
        if self.copied_job is not None:
            self.item_tools.after_cancel(self.copied_job)
            self.copied_job = None
        self.item_tools.set_text("copy", self.text("Item kopieren", "Copy item"))

    def trade_item(self):
        self.trade_dialog = open_trade_dialog(
            self.item_preview, self.theme, self.language, self.host.px, self.app, listing=trade_item(self.shown_item),
            card=item_card(self.shown_item, self.language), existing=self.trade_dialog, gear=self.shown_item)

    def _draw_tiles(self):
        self.gear_page.show_gear()

    def _caption(self, _key):
        """The right column names the chosen place, the hint the one under the pointer."""

    def _make_wishes(self, parent):
        colors, px = self.host.palette, self.host.px
        self.wish_font, self.wish_help = self.host.font(12), False
        frame = self.wish_frame = self.card(parent)
        self.heading(frame.body, self.text("Wunschmods", "Desired modifiers")).pack(fill="x")
        self.wish_entry = SearchField(frame.body, self.host.looks, self.text("Mod suchen", "Search a modifier"),
                                      on_clear=lambda: self.wish_entry.delete(0, "end"))
        self.wish_entry.pack(fill="x", pady=(px(12), 0))
        self.wish_suggestions = Suggestions(
            self.wish_entry, self.theme, lambda query: _wish_matches(query, self.language), self._add_wish,
            self.text("Kein Affix gefunden.", "No affix found."),
            hint=self.text("Mit Klick oder ↑ ↓ und Enter vormerken.", "Click or use ↑ ↓ and Enter to add."))
        self.wish_rows = tk.Frame(frame.body, bg=colors.card)

    def refresh_wishes(self):
        super().refresh_wishes()
        rows, px = self.wish_rows.winfo_children(), self.host.px
        if not rows:
            self.wish_rows.pack_forget()
            return
        self.wish_rows.pack(fill="x", pady=(px(4), 0))
        for row in rows:
            row.pack_configure(pady=(px(6), 0))

    def _wish_cross(self, row, command):
        colors, px = self.host.palette, self.host.px
        return tk.Button(row, image=sign_icon(self.window, "close", px(17), colors.muted), command=command, bd=0,
                         relief="flat", highlightthickness=0, bg=colors.card, activebackground=colors.card, padx=px(4),
                         pady=0, cursor="hand2")

    # Skills ------------------------------------------------------------------------------------------------------

    def make_gems(self, page):
        self.gem_color, self.gem_images, self.edited_gem = "#86d6ca", {}, None
        self.gems, self.socket_list = Choice(), Choice()
        px, ground = self.host.px, self.host.palette.shell
        self.skills_page = SkillsPage(self, self.edge(page))
        self.skills_page.frame.pack(fill="both", expand=True)
        side = self.skills_page.side
        self.gem_card = GemPreview(side, self, line_limit=12, picture=px(84), points=(17, 11, 12))
        self.gem_card.frame.configure(padx=px(18), pady=px(16))
        self.gem_card.frame.pack(fill="x")
        self.gem_vars, self.value_gem = [], None
        self.make_gem_values((chrome_family(self.app), 12))
        self.gem_tools = ButtonGrid(side, self.host, ground=ground)
        self.gem_tools.pack(fill="x", pady=(px(12), 0))
        self.socket_edit, self.socket_clear, _swap, self.gem_remove = (self.gem_tools.add(*each) for each in (
            ("edit", "", self.choose_socket),
            ("clear", self.text("Sockel leeren", "Clear socket"), self.clear_socket),
            ("swap", self.text("Fertigkeit tauschen", "Swap skill"), self.swap_skill),
            ("remove", self.text("Entfernen", "Remove"), self.remove_gem)))

    def refresh_gems(self, index=0):
        count = len(self.setup["gems"])
        self.gems.rows = [str(row) for row in range(count)]
        self.gems.chosen = (str(min(max(0, index), count - 1)),) if count else ()
        self.select_gem()

    def select_gem(self, _event=None):
        """The chosen skill and its sockets."""
        index = self.selected_index(self.gems)
        self.edited_gem = self.setup["gems"][index] if index is not None else None
        self.socket_list.delete(*self.socket_list.get_children())
        if self.edited_gem:
            self.socket_list.rows = [str(index) for index in range(SOCKETS)]
        self.show_socket()

    def show_socket(self, _event=None):
        super().show_socket()
        self.gem_tools.set_text("edit", self.socket_edit["text"])
        in_socket = self.selected_index(self.socket_list) is not None
        self.gem_tools.show(*(() if not self.edited_gem else ("edit", "clear") if in_socket else ("swap", "remove")))
        self.skills_page.refresh()

    def pick_skill(self, index):
        self.gems.selection_set(index)
        self.select_gem()

    def pick_socket(self, index):
        """A click on a free socket goes straight to the choice."""
        self.socket_list.chosen = () if index is None else (str(index),)
        self.show_socket()
        if index is not None and not self.skills_page.chosen_gem.id:
            self.choose_socket()

    def swap_skill(self):
        """Another skill in its place; it keeps the supports that fit it."""
        index, title = self.selected_index(self.gems), self.text("Fertigkeit tauschen", "Swap skill")
        if index is not None:
            GemPicker(self, self.data["skills"], title, lambda ident: self.set_skill(index, ident),
                      catalog_id(self.setup["gems"][index], "skills", self.data), title, grouped=True)

    def set_skill(self, index, ident):
        old = self.setup["gems"][index]
        if catalog_id(old, "skills", self.data) != ident:
            fitting = socket_choices(self.data, ident)
            sockets = [socket if socket_id(socket) and (is_skill_socket(socket) or catalog_id(
                socket, "supports", self.data) in fitting) else None for socket in old.get("sockets", ())]
            while sockets and sockets[-1] is None:
                sockets.pop()
            kept = {key: old[key] for key in ("level", "quality", "enabled", "weaponSet") if key in old}
            self.setup["gems"][index] = {"id": ident, "sockets": sockets, **kept}
        self.refresh_gems(index)
