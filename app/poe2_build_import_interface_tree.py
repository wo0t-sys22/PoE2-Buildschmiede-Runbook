"""Standalone interface view of the offline Buildschmiede passive tree."""

from collections import defaultdict
from copy import deepcopy
from itertools import islice
import time
import tkinter as tk
from tkinter import ttk

from poe2_build_art import backdrop_icon, build_icon, disc_icon
from poe2_build_import_interface_controls import Pill, RoundCard
from poe2_build_import_interface_inventory import Suggestions
from poe2_build_tree_routes import ATTRIBUTES_DE, SCOPES, TreeRoutes, node_effective_record
from poe2_build_tree_ui import (ASCENDANCY_MARGIN, ASCENDANCY_POINTS, BACKDROP_COVER, _arc, _edge_key, _edge_walks,
                                _geometry, _orbits, ascendancy_points, weapon_set_colours)
from poe2_language import display_label
from poe2_lexicon import display_stats
from poe2_overlay_controls import RoundButton, round_off
from poe2_overlay_lookup import search_text
from poe2_overlay_theme_art import mix_color, theme_family
from poe2_round_art import pill_image
from poe2_sheet import SearchField
from poe2_tree_versions import planner_tree, tree_catalogue


SURFACE = "#15171a"
GOLD = "#e7bd75"
PREVIEW = "#87d6bf"
# Passives this phase adds to the phase before it.
NEW = "#fff1c5"
COLORS = {"main": GOLD, "asc": "#c5a1eb"}
# The weapon sets take the colours of the build guide's tree: red and green as in the game, pink and blue with the
# red-green aid.
WEAPON_SET_KEYS = {"I": "weaponSet1", "II": "weaponSet2"}
RADII = {"small": 31, "attribute": 31, "jewel": 45, "notable": 56, "keystone": 81, "root": 85}
FRAME_KIND = {"small": "Normal", "attribute": "Normal", "jewel": "Socket", "notable": "Notable", "keystone": "Keystone"}
KIND = {"small": ("Kleine Passive", "Small passive"), "attribute": ("Attribut", "Attribute"),
        "jewel": ("Juwelensockel", "Jewel socket"), "notable": ("Bedeutende Passive", "Notable"),
        "keystone": ("Schlüsselfertigkeit", "Keystone"), "root": ("Startpunkt", "Starting point")}
# Node diameters: the sizes stored in the art pack, so no icon is ever resampled while zooming.
SIZES = (12, 16, 20, 24, 32, 40, 48)
EDGE_IDLE = "#49483e"
NODE_FILL = "#232723"
# Ring of a node away from the route, and next to it.
RINGS = ("#756b57", "#a99872")
# Icon brightness away from the route, next to it and allocated.
ICON_SHADES = (.62, .8, 1.0)
# From this radius a node shows its icon. Below the dot radius a node off the route stays out: far out the
# lines carry the tree, and notables and keystones, being larger, keep their dots longest.
ART_RADIUS, DOT_RADIUS = 5, 3.4
# Screen pixels per straight piece of an orbit arc.
ARC_STEP = 5
CELL = 32
# Render at least this margin so small mouse and keyboard pans can move the existing scene.
PAN_MARGIN = 100
DETAIL_WIDTH = 270
IMAGE_CACHE = 2500
WHEEL_STEP = 1.24
# A wheel turn scales the drawn scene at once; the map is rebuilt in its new size once the wheel has rested for
# this many milliseconds, not once per turn.
SPIN_SETTLE = 120
# Zoom levels whose orbit arcs stay prepared.
ARC_LEVELS = 16
# Pixels of the chip and button rows over the map, kept free when the ascendancy view fits its tree.
ASCENDANCY_TOOLBARS = 70


class BuildImportTree:
    def __init__(self, interface, parent):
        self.interface = interface
        self.t = interface.text
        self.theme = interface.theme
        self.load_tree()
        self.scope = "main"
        self.selected = self.press = self.hover = None
        self.tip_job = self.draw_job = self.warm_job = None
        self.warm_queue = (None, [])
        self.motion = False
        self.history = []
        self.records = {}
        self.hit_cells = {}
        self.scene_key = self.overlay_key = self.walk_key = self.arc_step = None
        self.scene_offset = self.scene_shift = (0., 0.)
        self.scene_pad = PAN_MARGIN
        self.whole_scene = False
        self.images = {}
        self.node_images = {}
        self.discs = {}
        self.arcs = {}
        self.walk_steps = ()
        # Lines of the scope that do not depend on the allocation, node looks per allocation and orbit arcs per
        # level of detail: a wheel turn or an allocation rebuilds the scene from these instead of from scratch.
        self.idle_walks = (None, ())
        self.look_key, self.looks_cache = None, {}
        self.arc_levels = {}
        self.base_radius = {}
        self.spinning = False
        # The ascendancy's art behind its tree: what was laid last, so a pan or a resize keeps it.
        self.backdrop_key = None
        self.scope_names = dict(zip(SCOPES, (self.t("Gemeinsam", "Shared"), self.t("Waffenset I", "Weapon set I"),
                                              self.t("Waffenset II", "Weapon set II"), self.t("Aszendenz", "Ascendancy"))))
        family = theme_family(self.interface.app)
        looks, colors = interface.looks, interface.looks.palette
        px, high, detail = looks.px, looks.px(42), looks.px(DETAIL_WIDTH)

        body = tk.Frame(parent, bg=colors.shell)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=SURFACE, highlightthickness=0, cursor="hand2", takefocus=True, width=1,
                                height=1)
        self.canvas.pack(side="left", fill="both", expand=True)
        round_off(self.canvas, 14)
        self.canvas.bind("<Configure>", self.resized)
        self.canvas.bind("<ButtonPress-1>", self.start)
        self.canvas.bind("<B1-Motion>", self.pan)
        self.canvas.bind("<ButtonRelease-1>", self.stop)
        self.canvas.bind("<Motion>", self.pointer)
        self.canvas.bind("<Leave>", self.hide_tip)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", self.wheel)
        self.canvas.bind("<Button-5>", self.wheel)
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda _event, dx=dx, dy=dy: self.shift(dx, dy))
        for key in ("plus", "equal", "KP_Add"):
            self.canvas.bind(f"<{key}>", lambda _event: self.scale(1.4))
        for key in ("minus", "KP_Subtract"):
            self.canvas.bind(f"<{key}>", lambda _event: self.scale(1 / 1.4))
        self.canvas.bind("<Return>", lambda _event: self.toggle())
        self.canvas.bind("<Destroy>", self.dispose)
        self.center = (0., 0.)
        self.zoom = .13
        self.fit_on_draw = None

        # The tools float over the map, as in the web planner.
        self.chips = chips = tk.Frame(self.canvas, bg=SURFACE)
        chips.place(x=12, y=12 + high // 2, anchor="w")
        self.buttons = {}
        for key, name in self.scope_names.items():
            # Its colour on the map as a dot in front; the chosen one in the theme's blue.
            dot = pill_image(chips, 9, 9, self.scope_color(key))
            button = RoundButton(chips, radius=14, text=f" {name}", image=dot, compound="left", relief="flat", bd=0,
                                 highlightthickness=0, padx=12, pady=5, cursor="hand2", font=(family, 10, "bold"),
                                 command=lambda scope=key: self.change_scope(scope))
            button.dot = dot
            button.pack(side="left", padx=(0, 5))
            self.buttons[key] = button
        self.finder = finder = tk.Frame(self.canvas, bg=SURFACE)
        self.search = SearchField(finder, looks, self.t("Passive oder ID suchen", "Search passive or ID"),
                                  ground=SURFACE, on_clear=lambda: self.search.delete(0, "end"))
        self.search.configure(width=24)
        self.search.pack(side="left", padx=(0, px(8)))
        self.suggestions = Suggestions(self.search, self.theme, self.find, self.show_found,
                                       self.t("Keine passende Passive gefunden.", "No matching passive found."))
        Pill(finder, self.t("Suchen", "Find"), self.find_selected, looks=looks, size=12, padx=14,
             ground=SURFACE).pack(side="left", fill="y")
        view = tk.Frame(self.canvas, bg=SURFACE)
        view.place(relx=1.0, rely=1.0, x=-12, y=-12, anchor="se")
        for label, width, action in (("−", 2, lambda: self.scale(1 / 1.4)), ("+", 2, lambda: self.scale(1.4)),
                                     (self.t("Übersicht", "Overview"), 0, self.reset_view),
                                     (self.t("Startpunkt", "Class start"), 0, self.focus_root),
                                     (self.t("Mein Pfad", "My path"), 0, self.fit_allocations)):
            ttk.Button(view, text=label, width=width, command=action).pack(side="left", padx=(3, 0))
        self.legend = tk.Label(self.canvas, bg=SURFACE, fg=NEW, font=(family, 9))
        self.points = tk.Label(self.canvas, bg=SURFACE, fg=self.theme.text, font=(family, 10, "bold"))

        # The chosen node in a card of its own, as the columns of the other pages.
        panel_bg, muted = colors.card, colors.muted
        card = RoundCard(body, looks, fill=panel_bg, edge=panel_bg, ground=colors.shell, padx=18, pady=16, radius=px(16))
        card.configure(width=detail + 2 * px(18))
        card.pack(side="left", fill="y", padx=(px(12), 0))
        card.pack_propagate(False)
        panel = card.body
        self.counts = tk.Label(panel, anchor="w", justify="left", bg=panel_bg, fg=muted, font=(family, 11), bd=0, padx=0,
                               wraplength=detail)
        self.counts.pack(side="bottom", fill="x", pady=(px(10), 0))
        actions = tk.Frame(panel, bg=panel_bg)
        actions.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.allocate, self.undo = (
            Pill(actions, text, command, looks=looks, size=12, padx=8, pady=6, ground=panel_bg)
            for text, command in (("", self.toggle), (self.t("Rückgängig", "Undo"), self.undo_edit)))
        for pill in (self.allocate, self.undo):
            pill.pack(fill="x", pady=(0 if pill is self.allocate else px(10), 0))
        self.allocate, self.undo = self.allocate.button, self.undo.button
        self.caption = tk.Label(panel, anchor="w", bg=panel_bg, fg=muted, font=(family, 11), bd=0, padx=0)
        self.caption.pack(fill="x")
        self.title = tk.Label(panel, anchor="w", justify="left", bg=panel_bg, fg=self.theme.text, font=(family, 15, "bold"),
                              bd=0, padx=0, wraplength=detail)
        self.title.pack(fill="x", pady=(1, 0))
        self.kind = tk.Label(panel, anchor="w", bg=panel_bg, fg=muted, font=(family, 11), bd=0, padx=0)
        self.kind.pack(fill="x")
        self.attribute = ttk.Combobox(panel, state="readonly", width=14)
        self.attribute.bind("<<ComboboxSelected>>", self.choose_attribute)
        self.details = tk.Text(panel, height=4, width=4, bd=0, wrap="word", relief="flat",
                               bg=panel_bg, fg=self.theme.text, font=(family, 12),
                               highlightthickness=0, cursor="arrow", takefocus=False, spacing1=1, spacing3=3)
        self.details.pack(fill="both", expand=True, pady=(8, 0))
        self.details.build_import_colors = True
        self.refresh()

    def resized(self, event=None):
        """Search beside the scope chips, or below them when the map is too narrow for both."""
        width = self.canvas.winfo_width()
        beside = self.chips.winfo_reqwidth() + self.finder.winfo_reqwidth() + 36 <= width
        if beside:
            self.finder.place(relx=1.0, x=-12, y=12, anchor="ne")
        else:
            self.finder.place(relx=0, x=12, y=18 + (self.finder.winfo_reqheight() + self.chips.winfo_reqheight()) // 2,
                              anchor="nw")
        self.schedule_draw(event)

    def dispose(self, _event=None):
        for job in (self.tip_job, self.draw_job, self.warm_job):
            if job is not None:
                self.canvas.after_cancel(job)
        self.tip_job = self.draw_job = self.warm_job = None

    def load_tree(self):
        """The game's tree from the catalogue, and empty caches for its pictures and positions."""
        self.data = tree_catalogue()
        self.tree_data = planner_tree()
        self.nodes, self.edges = _geometry()
        self.start_names = defaultdict(list)
        for name, entry in self.tree_data["classes"].items():
            self.start_names[entry["root"]].append(self.interface.class_labels.get(name, name))
        # Every cached picture and position belongs to the tree it was drawn from.
        self.records = {}
        self.arcs = {}
        self.arc_levels = {}
        self.arc_step = None
        self.idle_walks = (None, ())
        self.hit_cells = {}
        self.scene_key = self.overlay_key = self.walk_key = None
        self.backdrop_key = None

    def refresh(self):
        self.selected = None
        self.history.clear()
        self.set_scope(self.scope, home=True)

    def scope_color(self, scope):
        """Chip, route and ring colour of a scope."""
        if scope in WEAPON_SET_KEYS:
            return weapon_set_colours(self.theme)[WEAPON_SET_KEYS[scope]]
        return COLORS[scope]

    def change_scope(self, key):
        if key == self.scope:
            return
        home = "asc" in {self.scope, key}
        self.selected = None
        self.set_scope(key, home=home)

    def set_scope(self, key, *, home):
        self.hide_tip()
        self.scope = key
        self.routes = TreeRoutes(self.tree_data, self.interface.setup, key)
        asc = self.interface.setup.get("ascendancy")
        if key == "asc":
            self.visible = {i: n for i, n in self.nodes.items() if n.get("asc") and (not asc or n["asc"] == asc)}
        else:
            self.visible = {i: n for i, n in self.nodes.items() if not n.get("asc") and
                            (n.get("kind") != "root" or i == self.routes.root or not self.routes.root)}
        self.visible_edges = tuple(edge for edge in self.edges if edge[0] in self.visible and edge[1] in self.visible)
        self.base_radius = {ident: RADII.get(node.get("kind", "small"), 31) for ident, node in self.visible.items()}
        self.records.clear()
        self.search_words = None
        self.search.delete(0, "end")
        for scope, button in self.buttons.items():
            fill = self.theme.active if scope == key else self.theme.field_color
            button.configure(bg=fill, fg=self.theme.text, activeforeground=self.theme.text,
                             activebackground=mix_color(fill, self.theme.text, .1))
        if home:
            if self.scope == "asc":
                # The ascendancy view centres the whole ascendancy, as large as the map allows.
                self.reset_view()
            elif self.routes.root in self.visible:
                self.focus_root()
            else:
                # The empty interface opens on the class starts, with recognisable nodes.
                self.center = (0., 0.)
                self.fit_on_draw = (4050, 3920)
        self.show_details()
        self.schedule_draw()

    def record(self, ident):
        if ident not in self.records:
            self.records[ident] = node_effective_record(ident, self.interface.setup, self.data)
        return self.records[ident]

    def label(self, ident):
        if ident == self.routes.root:
            if self.scope == "asc":
                asc = self.interface.setup.get("ascendancy", "")
                return self.interface.asc_labels.get(asc, asc)
            return self.class_label()
        if ident in self.start_names:
            return " / ".join(self.start_names[ident])
        row = self.record(ident)
        return (row.get("de") if self.interface.language == "de" else None) or row.get("name") or ident

    def class_label(self):
        key = self.interface.setup.get("className", "")
        return self.interface.class_labels.get(key, key)

    def effects(self, ident):
        row = self.record(ident)
        stats = display_stats(row.get("stats", ()), self.interface.language,
                              german=row.get("statsDe", ()), hybrid=row.get("statsHybrid", ()))
        notes = self.interface.setup.get("treeNotes")
        note = notes.get(ident) if isinstance(notes, dict) else None
        extra = (note,) if isinstance(note, str) and note.strip() else ()
        return (*stats, *extra)

    def find(self, query):
        """[(node, its line in the list)] of the open tree for what stands in the search field, at most 80."""
        query = search_text(query)
        if not query:
            return []
        if self.search_words is None:
            self.search_words = {}
            for ident in self.visible:
                row = self.record(ident)
                names = (ident, self.label(ident), row.get("name"), row.get("de"), *row.get("aliases", ()))
                self.search_words[ident] = search_text(" ".join(name for name in names if name))
        hits = (ident for ident, words in self.search_words.items() if query in words)
        return [(ident, f"{self.label(ident)} · {ident}") for ident in islice(hits, 80)]

    def show_found(self, ident):
        self.search.query.set(self.label(ident))
        self.select(ident, focus=True)

    def find_selected(self, _event=None):
        self.suggestions.close()
        entry = self.search.get().strip()
        ident = entry if entry in self.visible else next((ident for ident, _line in self.find(entry)), None)
        if ident:
            self.select(ident, focus=True)
        elif entry:
            self.caption.configure(text="")
            self.title.configure(text=self.t("Keine passende Passive gefunden.", "No matching passive found."))

    def open_node(self, ident):
        """Focus a guide reference without editing the setup."""
        ident = str(ident)
        if ident not in self.nodes:
            return False
        paths = self.interface.setup.get("tree", {})
        if self.nodes[ident].get("asc"):
            if self.interface.setup.get("ascendancy") not in (None, "", self.nodes[ident]["asc"]):
                return False
            scope = "asc"
        else:
            choices = [s for s in SCOPES[:3] if ident in map(str, paths.get(s, ()))]
            scope = self.scope if self.scope in choices else next(iter(choices), "main")
        if scope != self.scope:
            self.change_scope(scope)
        if ident not in self.visible:
            return False
        self.select(ident, focus=True)
        return True

    def reset_view(self):
        self.fit_nodes(self.visible)

    def fit_allocations(self):
        active = self.routes.owned & self.visible.keys()
        if len(active) > 1:
            self.fit_nodes(active)
        else:
            self.focus_root()

    def fit_nodes(self, nodes):
        if nodes:
            xs, ys = ([self.visible[i][k] for i in nodes] for k in ("x", "y"))
            self.center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
            # Around an ascendancy, room for its start's portrait and name clear of the chips and buttons.
            pad = 2 * ASCENDANCY_MARGIN if self.ascendancy_view else 0
            self.fit_on_draw = (max(xs) - min(xs) + pad, max(ys) - min(ys) + pad)
        self.schedule_draw()

    def focus_root(self):
        if self.routes.root in self.visible:
            self.select(self.routes.root, focus=True)
        else:
            self.reset_view()

    def scale(self, change, point=None, *, spin=False):
        self.hide_tip()
        self.fit_on_draw = None
        before = self.zoom
        self.zoom = min(.82, max(.006, self.zoom * change))
        if point:
            x, y = point
            self.center = (self.center[0] + (x - self.canvas.winfo_width() / 2) * (1 / before - 1 / self.zoom),
                           self.center[1] + (y - self.canvas.winfo_height() / 2) * (1 / before - 1 / self.zoom))
        if spin and (self.scene_key is not None or self.spinning) and self.zoom != before:
            # The drawn scene grows around the pointer at once, and the map is rebuilt in its new size when the
            # wheel rests. A rebuild per turn made a fast spin trail the wheel.
            x, y = point or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
            self.canvas.scale("map", x, y, self.zoom / before, self.zoom / before)
            self.scene_key, self.hit_cells = None, {}
            if self.draw_job is not None:
                self.canvas.after_cancel(self.draw_job)
            self.spinning, self.draw_job = True, self.canvas.after(SPIN_SETTLE, self.draw)
            return "break"
        self.schedule_draw()
        return "break"

    def wheel(self, event):
        up = event.num == 4 or getattr(event, "delta", 0) > 0
        return self.scale(WHEEL_STEP if up else 1 / WHEEL_STEP, (event.x, event.y), spin=True)

    def shift(self, dx, dy):
        self.hide_tip()
        self.center = (self.center[0] + dx * 85 / self.zoom, self.center[1] + dy * 85 / self.zoom)
        self.schedule_draw()
        return "break"

    def start(self, event):
        self.canvas.focus_set()
        self.hide_tip()
        self.press, self.motion = (event.x, event.y), False

    def pan(self, event):
        if self.press:
            dx, dy = event.x - self.press[0], event.y - self.press[1]
            if self.motion or abs(dx) + abs(dy) >= 4:
                self.center = self.center[0] - dx / self.zoom, self.center[1] - dy / self.zoom
                self.press, self.motion = (event.x, event.y), True
                self.schedule_draw()

    def stop(self, event):
        if self.press and not self.motion:
            ident = self.hit(event.x, event.y)
            if ident:
                self.select(ident)
        self.press = None

    def hit(self, x, y):
        nearest, best = None, float("inf")
        x -= self.scene_offset[0]
        y -= self.scene_offset[1]
        for ident, a, b, radius in self.hit_cells.get((x // CELL, y // CELL), ()):
            distance = (x - a) ** 2 + (y - b) ** 2
            if distance < best and distance <= radius ** 2:
                nearest, best = ident, distance
        return nearest

    def select(self, ident, *, focus=False):
        self.hide_tip()
        self.selected = ident
        if focus:
            self.center = self.visible[ident]["x"], self.visible[ident]["y"]
            self.fit_on_draw = None
            self.zoom = max(.21 if self.scope != "asc" else .31, self.zoom)
        self.show_details()
        self.schedule_draw()

    def toggle(self):
        if not self.selected or str(self.allocate["state"]) == "disabled":
            return
        previous = self.snapshot()
        if self.selected in self.routes.active:
            changed = self.routes.refund(self.selected)
        else:
            changed = self.routes.allocate(self.selected)
        if changed:
            self.record_edit(previous)

    def snapshot(self):
        setup = self.interface.setup
        return {k: deepcopy(setup[k]) for k in ("tree", "treeOrder", "treeOptions") if k in setup}

    def record_edit(self, previous):
        self.history.append(previous)
        del self.history[:-20]
        self.after_edit()

    def choose_attribute(self, _event=None):
        ident = self.selected
        choices = self.visible.get(ident, {}).get("choices")
        index = self.attribute.current()
        if not choices or ident not in self.routes.owned or index < 0 or index > len(choices):
            return
        previous = self.snapshot()
        setup = self.interface.setup
        if not isinstance(setup.get("treeOptions"), dict):
            setup["treeOptions"] = {}
        if index:
            setup["treeOptions"][ident] = str(choices[index - 1]["id"])
        else:
            setup["treeOptions"].pop(ident, None)
        self.record_edit(previous)

    def undo_edit(self):
        if self.history:
            previous = self.history.pop()
            for key in ("tree", "treeOrder", "treeOptions"):
                if key in previous:
                    self.interface.setup[key] = previous[key]
                else:
                    self.interface.setup.pop(key, None)
            self.after_edit()

    def after_edit(self):
        self.hide_tip()
        self.routes = TreeRoutes(self.tree_data, self.interface.setup, self.scope)
        self.records.clear()
        self.search_words = None
        self.show_details()
        self.schedule_draw()
        changed = getattr(self.interface, "tree_changed", None)
        if callable(changed):
            changed()

    def marked_nodes(self):
        """Passives of this scope that the phase before did not have yet; empty without such a phase."""
        previous = getattr(self.interface, "previous_tree", None)
        tree = previous() if callable(previous) else None
        if tree is None:
            return frozenset()
        return frozenset(self.routes.active - set(map(str, tree.get(self.scope, ()))))

    def show_details(self):
        active = self.routes.active
        root = self.routes.root
        ident = self.selected
        choices = self.visible.get(ident, {}).get("choices")
        if choices and ident in self.routes.owned:
            names = [ATTRIBUTES_DE.get(row["name"], row["name"]) if self.interface.language == "de" else row["name"]
                     for row in choices]
            options = self.interface.setup.get("treeOptions")
            selected = options.get(ident) if isinstance(options, dict) else None
            self.attribute.configure(values=[self.t("Attribut wählen", "Choose attribute"), *names])
            self.attribute.current(next((n for n, row in enumerate(choices, 1) if str(row["id"]) == str(selected)), 0))
            self.attribute.pack(fill="x", pady=(6, 0), after=self.kind)
        else:
            self.attribute.pack_forget()
        action = self.t("Weg zuweisen", "Allocate path")
        enabled = False
        scope = f"{self.scope_names[self.scope]} · {len(active)} " + self.t("zugewiesen", "allocated")
        if ident:
            self.caption.configure(text=self.t("Ausgewählt", "Selected"))
            self.title.configure(text=self.label(ident))
            self.kind.configure(text=self.t(*KIND.get(self.visible[ident].get("kind"), KIND["small"])))
            lines = list(self.effects(ident))
        else:
            self.caption.configure(text=self.t("Passivbaum", "Passive tree"))
            self.title.configure(text=scope)
            self.kind.configure(text="")
            lines = []
        if not root:
            lines.insert(0, self.t("Wähle links eine Aszendenz, um hier Punkte zu vergeben.",
                                  "Choose an ascendancy on the left to allocate points here.") if self.scope == "asc"
                         else self.t("Wähle links eine Klasse für den Startpunkt deines Builds.",
                                     "Choose a class on the left to set your build’s starting point."))
        elif ident in active and ident != root:
            refunds = self.routes.refunds(ident)
            n = sum(map(len, refunds.values()))
            action = self.t(f"{n} zurücknehmen", f"Refund {n}")
            enabled = True
            if n > 1:
                lines.insert(0, self.t(f"Dieser Zweig verliert seine Verbindung ({n} Knoten).",
                                       f"This branch loses its connection ({n} nodes).",
                                       f"Dieser Zweig verliert seine Verbindung ({n} Nodes)."))
        elif ident and ident not in self.routes.owned:
            steps = self.routes.steps(ident)
            if steps:
                n = len(steps)
                action = self.t(f"Weg zuweisen (+{n})", f"Allocate path (+{n})")
                enabled = len(self.routes.active) + n <= 300
                if not enabled:
                    lines.insert(0, self.t("Das Dateiformat erlaubt 300 Knoten pro Set.", "File limit: 300 nodes per set.",
                                           "Das Dateiformat erlaubt 300 Nodes pro Set."))
            else:
                lines.insert(0, self.t("Für diese Klasse und Punkteauswahl ist kein Weg verfügbar.",
                                       "No path is available with this class and allocation."))
        elif ident in self.routes.owned and ident != root:
            lines.insert(0, self.t("Bereits im gemeinsamen Baum zugewiesen.", "Already allocated in the shared tree."))
        if not lines:
            lines.append(self.t("Wähle einen Zielknoten für die Wegvorschau. Ziehen verschiebt die Karte, "
                                "das Mausrad zoomt.",
                                "Select a target to preview its path. Drag to move the map, scroll to zoom.",
                                "Wähle eine Ziel-Node für die Wegvorschau. Ziehen verschiebt die Karte, "
                                "das Mausrad zoomt."))
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("end", "\n".join(lines))
        self.details.configure(state="disabled")
        self.allocate.configure(text=action, state="normal" if enabled else "disabled")
        self.undo.configure(state="normal" if self.history else "disabled")
        paths = self.interface.setup.get("tree", {})
        short = dict(zip(SCOPES, (self.scope_names["main"], "Set I", "Set II", self.scope_names["asc"])))
        self.counts.configure(text="\n".join("  ·  ".join(f"{short[key]} {len(paths.get(key, ()))}" for key in pair)
                                             for pair in (("main", "asc"), ("I", "II"))))
        lift = 0
        if self.ascendancy_view:
            asc = self.interface.setup.get("ascendancy", "")
            points = ascendancy_points(active, self.nodes)
            self.points.configure(text=f"{self.interface.asc_labels.get(asc, asc)} · {points} "
                                       + display_label(ASCENDANCY_POINTS, self.interface.language))
            self.points.place(x=16, rely=1.0, y=-12, anchor="sw")
            lift = self.points.winfo_reqheight() + 4
        else:
            self.points.place_forget()
        marked = self.marked_nodes()
        if marked:
            self.legend.configure(text="━  " + self.t(f"{len(marked)} neu in dieser Phase",
                                                      f"{len(marked)} new in this phase"))
            self.legend.place(x=16, rely=1.0, y=-12 - lift, anchor="sw")
        else:
            self.legend.place_forget()

    @property
    def ascendancy_view(self):
        """The chosen ascendancy alone, centred over its art, rather than all of them in their ring."""
        return self.scope == "asc" and self.routes.root in self.visible

    def place_backdrop(self, width, height):
        """The ascendancy's dimmed art behind its tree, fixed to the view as on the website."""
        ref = None
        if self.ascendancy_view:
            ref = self.tree_data.get("ascArt", {}).get(self.interface.setup.get("ascendancy"))
        size = round(height * BACKDROP_COVER)
        key = (ref, size, width, height) if ref else None
        if key == self.backdrop_key:
            return
        self.backdrop_key = key
        self.canvas.delete("backdrop")
        image = backdrop_icon(self.canvas, ref, size, SURFACE) if ref else None
        if image is not None:
            self.images["backdrop"] = image
            self.canvas.create_image(width / 2, height / 2, image=image, tags="backdrop")
            self.canvas.tag_lower("backdrop")

    def pointer(self, event):
        if self.press:
            return
        ident = self.hit(event.x, event.y)
        if ident == self.hover:
            return
        self.hide_tip()
        if ident:
            self.hover = ident
            self.tip_job = self.canvas.after(150, lambda: self.show_tip(ident, event.x, event.y))

    def hide_tip(self, _event=None):
        if self.tip_job is not None:
            self.canvas.after_cancel(self.tip_job)
            self.tip_job = None
        self.hover = None
        self.canvas.delete("tip")

    def show_tip(self, ident, x, y):
        self.tip_job = None
        if self.hover != ident or self.press:
            return
        c = self.canvas
        width = max(80, min(300, c.winfo_width() - 28))
        tx, ty = x + 16, y + 14
        title = c.create_text(tx, ty, text=self.label(ident), anchor="nw", fill=GOLD, width=width,
                              font=(theme_family(self.interface.app), 10, "bold"), tags="tip")
        steps = self.routes.steps(ident)
        lines = list(self.effects(ident))
        if steps:
            n = len(steps)
            lines.insert(0, self.t(f"Kürzester Weg · +{n} Punkte", f"Shortest path · +{n} points"))
        elif ident in self.routes.owned:
            lines.insert(0, self.t("Zugewiesen", "Allocated") if ident != self.routes.root else self.t("Startpunkt", "Class start"))
        if lines:
            c.create_text(tx, c.bbox(title)[3] + 3, anchor="nw", width=width, text="\n".join(lines),
                          fill=self.theme.text, font=(theme_family(self.interface.app), 9), tags="tip")
        left, top, right, bottom = c.bbox("tip")
        frame = c.create_rectangle(left - 8, top - 5, right + 8, bottom + 6, outline="#927d55", fill="#161a1a", tags="tip")
        c.tag_lower(frame, title)
        box = c.bbox("tip")
        c.move("tip", max(3 - box[0], min(0, c.winfo_width() - box[2] - 3)),
               max(3 - box[1], min(0, c.winfo_height() - box[3] - 3)))

    def schedule_draw(self, _event=None):
        if self.spinning and self.draw_job is not None:
            # Anything but a further wheel turn ends a spin and draws at once.
            self.canvas.after_cancel(self.draw_job)
            self.draw_job = None
        if self.draw_job is None:
            self.draw_job = self.canvas.after_idle(self.draw)

    def radius(self, ident, zoom):
        base = self.base_radius.get(ident)
        if base is None:
            base = RADII.get(self.visible[ident].get("kind", "small"), 31)
        return max(2, min(27, zoom * base))

    def _walks(self, owned, active, marked):
        """Edges joined into one polyline per style and connected part.

        Tk pays per canvas item when it paints, so a few long lines pan far faster than one item per link.
        Every link of the scope is drawn once in the idle style, prepared once per scope; the allocated links
        are drawn over it in their colours, prepared once per allocation from these few links only.
        """
        if self.idle_walks[0] is not self.visible_edges:
            walks = _edge_walks(self.visible_edges, self.visible, lambda first, second: 0)
            self.idle_walks = (self.visible_edges, self._steps(walks))
        key = self.routes, marked
        if self.walk_key != key:
            def style(first, second):
                if first in marked or second in marked:
                    return 3
                return 2 if first in active or second in active else 1

            edges = [edge for edge in self.visible_edges if edge[0] in owned and edge[1] in owned]
            self.walk_key, self.walk_steps = key, self._steps(_edge_walks(edges, owned, style))
        return (*self.idle_walks[1], *self.walk_steps)

    def _steps(self, walks):
        """Each walk as (node, curved link or None, backwards) steps."""
        orbits = _orbits()
        prepared = []
        for kind, walk in walks:
            steps, previous = [], None
            for ident in walk:
                edge = _edge_key(previous, ident) if previous is not None else None
                curved = edge if edge in orbits else None
                steps.append((ident, curved, curved is not None and previous != curved[0]))
                previous = ident
            prepared.append((kind, steps))
        return prepared

    def _arc_points(self, edge, backwards, zoom, dx, dy):
        if zoom <= .035:
            return ()
        points = self.arcs.get(edge)
        if points is None:
            points = self.arcs[edge] = _arc(_orbits()[edge], self.nodes[edge[0]], self.nodes[edge[1]], self.arc_step)
        return [(x * zoom + dx, y * zoom + dy) for x, y in (reversed(points) if backwards else points)]

    def node_look(self, ident, row, marked, color):
        """Ring colour, allocation and reachability of a node as the map draws it, kept per allocation."""
        key = self.routes, marked, color
        if key != self.look_key:
            self.look_key, self.looks_cache = key, {}
        look = self.looks_cache.get(ident)
        if look is None:
            owned = self.routes.owned
            allocated = ident in owned
            near = not allocated and any(link in owned for link in row["links"]) and self.routes.available(ident)
            if ident in marked:
                ring = NEW
            elif ident in self.routes.active or ident == self.routes.root:
                ring = color
            else:
                ring = GOLD if allocated else RINGS[near]
            look = self.looks_cache[ident] = ring, allocated, near
        return look

    def warm_zoom(self):
        """While the map rests, prepare the node pictures of the next zoom step in and out.

        Pictures come in a few fixed sizes, so a step that crosses into a new size would
        otherwise compose every visible node at once and stall the first wheel turn."""
        self.warm_job = None
        key = self.scene_key
        if key is None:
            return
        width, height = self.scene_size
        # The same margin a rebuild draws beyond the view.
        margin = 52 + self.scene_pad
        pending = []
        for change in (WHEEL_STEP, 1 / WHEEL_STEP):
            zoom = min(.82, max(.006, key[0] * change))
            for ident, node in self.visible.items():
                radius = self.radius(ident, zoom)
                if radius < ART_RADIUS:
                    continue
                x = (node["x"] - self.center[0]) * zoom + width / 2
                y = (node["y"] - self.center[1]) * zoom + height / 2
                if -margin <= x <= width + margin and -margin <= y <= height + margin:
                    pending.append((ident, radius))
        self.warm_queue = (key, pending)
        self.warm_step()

    def warm_step(self):
        self.warm_job = None
        key, pending = self.warm_queue
        if key != self.scene_key:
            return
        color = self.scope_color(self.scope)
        started = time.perf_counter()
        # Short slices keep the map answering the mouse while pictures are prepared.
        while pending and time.perf_counter() - started < .006:
            ident, radius = pending.pop()
            row = self.visible.get(ident)
            if row is not None:
                ring, allocated, near = self.node_look(ident, row, key[2], color)
                self.node_image(ident, row, row.get("kind", "small"), radius, ring, 2 if allocated else int(near))
        if pending:
            self.warm_job = self.canvas.after(1, self.warm_step)

    def _disc(self, colour, size):
        key = colour, size
        if key not in self.discs:
            self.discs[key] = disc_icon(self.canvas, size, colour)
        return self.discs[key]

    def node_image(self, ident, row, kind, radius, ring, state):
        """Ring, icon and frame of a node in one picture: one canvas item instead of three."""
        diameter = min(SIZES, key=lambda size: abs(size - 2 * radius))
        icon = self.record(ident).get("atlasIcon", -1)
        art = f"tree/{icon}" if isinstance(icon, int) and icon >= 0 else None
        if ident in self.start_names:
            # The client's icon of a class start is a placeholder that says "TEMP": the chosen class shows its
            # portrait instead, as in the build guide's tree, the other starts stay plain.
            art = (self.tree_data["classes"].get(self.interface.setup.get("className"), {}).get("image")
                   if ident == self.routes.root else None)
        frames = row.get("frames") or self.tree_data.get("frames", {}).get(FRAME_KIND.get(kind))
        frame = frames[state] if frames and radius >= 7 and len(frames) > state else None
        key = diameter, art, ring, state, frame
        image = self.node_images.get(key)
        if image is None:
            outer = min(SIZES[1:], key=lambda size: abs(size - 1.25 * diameter)) if frame is not None else diameter
            outer = max(outer, diameter + 2)
            image = tk.PhotoImage(master=self.canvas, width=outer, height=outer)
            layers = [self._disc(ring, diameter), self._disc(NODE_FILL, diameter - 2)]
            if art:
                layers.append(build_icon(self.canvas, art, diameter, shade=ICON_SHADES[state], circle=True))
            if frame is not None:
                layers.append(build_icon(self.canvas, f"tree/{frame}", outer))
            for layer in layers:
                if layer is not None:
                    offset = (outer - layer.width()) // 2
                    image.tk.call(image, "copy", layer, "-to", offset, offset, "-compositingrule", "overlay")
            self.node_images[key] = image
        return image

    def draw(self):
        self.draw_job = None
        self.spinning = False
        canvas = self.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 5 or height < 5:
            return
        self.hide_tip()
        self.place_backdrop(width, height)
        if self.fit_on_draw is not None:
            sx, sy = self.fit_on_draw
            # The ascendancy reaches from the chips to the buttons; it keeps their rows free, as on the website.
            rows = ASCENDANCY_TOOLBARS if self.ascendancy_view else 0
            self.zoom = max(.006, min(.35, max(10, width - 44) / max(240, sx),
                                      max(10, height - 44 - rows) / max(240, sy)))
            self.fit_on_draw = None
        zoom = self.zoom
        marked = self.marked_nodes()
        key = (zoom, self.routes, marked)
        if key == self.scene_key:
            original_width, original_height = self.scene_size
            sx = (self.scene_center[0] - self.center[0]) * zoom + (width - original_width) / 2
            sy = (self.scene_center[1] - self.center[1]) * zoom + (height - original_height) / 2
            # Resizing and panning both translate the original scene. Refill only
            # when an edge of the new viewport would expose uncached map content.
            exposed = max(sx, sy, width - original_width - sx, height - original_height - sy)
            if self.whole_scene or exposed <= self.scene_pad:
                old_x, old_y = self.scene_offset
                if (sx, sy) != (old_x, old_y):
                    canvas.move("map", sx - old_x, sy - old_y)
                self.scene_offset = (sx, sy)
                if self.overlay_key != (key, self.selected):
                    self.draw_overlay()
                return
        self.scene_key = key
        self.scene_size = width, height
        self.scene_center = self.center
        self.scene_offset = (0., 0.)
        # A margin of a third of the view lets ordinary drags move the drawn scene instead of rebuilding it.
        pad = self.scene_pad = max(PAN_MARGIN, min(width, height) // 3)
        self.whole_scene = True
        canvas.delete("map")
        if len(self.node_images) > IMAGE_CACHE:
            self.node_images.clear()
        dx, dy = width / 2 - self.center[0] * zoom, height / 2 - self.center[1] * zoom
        self.scene_shift = dx, dy
        # Orbit arcs keep their points per zoom for the last few zooms: a wheel spin in and out meets them again.
        step = float(f"{ARC_STEP / zoom:.9g}")
        if step != self.arc_step:
            if step not in self.arc_levels and len(self.arc_levels) >= ARC_LEVELS:
                del self.arc_levels[next(iter(self.arc_levels))]
            self.arcs, self.arc_step = self.arc_levels.setdefault(step, {}), step
        owned, active = self.routes.owned, self.routes.active
        color = self.scope_color(self.scope)
        root = self.routes.root
        coords = {i: (n["x"] * zoom + dx, n["y"] * zoom + dy) for i, n in self.visible.items()}
        # The class art lies around its start; the ascendancy's art lies behind the whole view instead.
        self.images.pop("portrait", None)
        if root in coords and zoom >= .08 and self.scope != "asc":
            x, y = coords[root]
            margin = 112 + pad
            if -margin <= x <= width + margin and -margin <= y <= height + margin:
                ref = self.tree_data["classes"].get(self.interface.setup.get("className"), {}).get("image")
                portrait = build_icon(canvas, ref, 224)
                if portrait is not None:
                    self.images["portrait"] = portrait
                    canvas.create_image(x, y, image=portrait, tags="map")
            else:
                self.whole_scene = False

        edge_margin = 45 + pad
        left, top, right, bottom = -edge_margin, -edge_margin, width + edge_margin, height + edge_margin
        # Which side of the drawn area each node lies beyond: 0 inside, one bit per edge.
        sides = {ident: (x < left) | (x > right) << 1 | (y < top) << 2 | (y > bottom) << 3
                 for ident, (x, y) in coords.items()}
        styles = ((EDGE_IDLE, 1), (GOLD, 2), (color, 2), (NEW, 3))
        # Thousands of items per rebuild: the canvas command directly, without tkinter's option handling.
        call, path = canvas.tk.call, canvas._w
        for kind, steps in self._walks(owned, active, marked):
            runs, points, previous, previous_side = [], [], None, 0
            for ident, curved, backwards in steps:
                where = sides[ident]
                if previous is not None:
                    if where & previous_side:
                        # Both ends lie beyond the same edge, so the piece cannot show. Leave it out.
                        self.whole_scene = False
                        if len(points) > 2:
                            runs.append(points)
                        points = []
                    else:
                        if not points:
                            points = [*coords[previous]]
                        if curved:
                            for point in self._arc_points(curved, backwards, zoom, dx, dy):
                                points += point
                        points += coords[ident]
                previous, previous_side = ident, where
            if len(points) > 2:
                runs.append(points)
            fill, line_width = styles[kind]
            for run in runs:
                call(path, "create", "line", *run, "-fill", fill, "-width", line_width, "-joinstyle", "round",
                     "-tags", "map")

        cells = defaultdict(list)
        node_margin = 52 + pad
        label_font = (theme_family(self.interface.app), 9, "bold")
        for ident, (x, y) in coords.items():
            if x < -node_margin or x > width + node_margin or y < -node_margin or y > height + node_margin:
                self.whole_scene = False
                continue
            row = self.visible[ident]
            kind = row.get("kind", "small")
            radius = self.radius(ident, zoom)
            ring, allocated, near = self.node_look(ident, row, marked, color)
            if radius >= ART_RADIUS:
                image = self.node_image(ident, row, kind, radius, ring, 2 if allocated else int(near))
                call(path, "create", "image", x, y, "-image", image, "-tags", "map")
            elif allocated or near or kind == "root" or radius >= DOT_RADIUS:
                dot = max(3, radius) if allocated else radius
                # Filled only: the same pixels as a ring of the fill's colour, at less than half the paint time.
                call(path, "create", "oval", x - dot, y - dot, x + dot, y + dot, "-fill", ring, "-outline", "",
                     "-tags", "map")
            else:
                # A dot for each would only slow every pan.
                continue
            if (ident == root or (not root and ident in self.start_names)) and zoom >= .04:
                canvas.create_text(x, y + radius + 6, anchor="n", text=self.label(ident), fill=GOLD,
                                   font=label_font, tags="map")
            hit_radius = max(5, radius + 3)
            for col in range(int((x - hit_radius) // CELL), int((x + hit_radius) // CELL) + 1):
                for line in range(int((y - hit_radius) // CELL), int((y + hit_radius) // CELL) + 1):
                    cells[col, line].append((ident, x, y, hit_radius))
        self.hit_cells = cells
        self.draw_overlay()
        if self.warm_job is not None:
            canvas.after_cancel(self.warm_job)
        self.warm_job = canvas.after(150, self.warm_zoom)

    def draw_overlay(self):
        """Path preview and selection ring on top of the scene, so a click never rebuilds the map."""
        canvas = self.canvas
        canvas.delete("overlay")
        self.overlay_key = (self.scene_key, self.selected)
        if self.scene_key is None:
            return
        zoom = self.scene_key[0]
        dx, dy = self.scene_shift[0] + self.scene_offset[0], self.scene_shift[1] + self.scene_offset[1]
        tags = ("map", "overlay")

        def at(ident):
            node = self.visible[ident]
            return node["x"] * zoom + dx, node["y"] * zoom + dy

        route = [ident for ident in self.routes.route(self.selected) if ident in self.visible]
        if len(route) > 1:
            orbits = _orbits()
            points = [*at(route[0])]
            for previous, ident in zip(route, route[1:]):
                edge = _edge_key(previous, ident)
                if edge in orbits:
                    for point in self._arc_points(edge, previous != edge[0], zoom, dx, dy):
                        points += point
                points += at(ident)
            canvas.create_line(*points, fill=PREVIEW, width=3, joinstyle="round", capstyle="round", tags=tags)
            for ident in route[1:]:
                x, y = at(ident)
                radius = self.radius(ident, zoom) + 2
                canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline=PREVIEW, width=2, tags=tags)
        if self.selected in self.visible:
            x, y = at(self.selected)
            radius = self.radius(self.selected, zoom) + 4
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="#fff0be", width=2, tags=tags)
        canvas.tag_raise("tip")
