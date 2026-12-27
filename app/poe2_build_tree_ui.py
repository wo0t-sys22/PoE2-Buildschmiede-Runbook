"""Read-only rendering of the planner's published passive tree geometry."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math
import tkinter as tk

from poe2_build_art import backdrop_icon, build_icon, disc_icon
from poe2_build_tree_routes import node_effective_record
from poe2_item_frame import CARD, ItemHeader, fontin_installed, game_family, separator
from poe2_build_pages_ui import info_mark
from poe2_language import display_label
from poe2_lexicon import NODE_KINDS, display_stats
from poe2_overlay_controls import FlowRow, RoundedSurface
from poe2_overlay_theme_art import mix_color
from poe2_round_art import CARD_RADIUS, RoundPill, as_font, fit_pill, fold_disc, pill_image
from poe2_tree_versions import planner_tree, tree_catalogue


PATH_LABELS = {
    "main": ("Gemeinsam", "Gemeinsam", "Shared"),
    "weaponSet1": ("Waffenset I", "Weapon Set I", "Weapon Set I"),
    "weaponSet2": ("Waffenset II", "Weapon Set II", "Weapon Set II"),
    "ascendancy": ("Aszendenz", "Ascendancy", "Ascendancy"),
}
TREE_SURFACE = "#15191b"
# The view of the tree, 10 % more above and below than before (Fabi, 18.12.2026: the icons readable at a
# comfortable zoom without zooming in further).
COMPACT_TREE_HEIGHT = 336
DESKTOP_TREE_MAX_HEIGHT = 624
# One wheel notch (120) zooms by this factor around the pointer; the buttons take 1.5.
WHEEL_ZOOM = 1.25
MIN_ZOOM, MAX_ZOOM = .5, 32
EXTRA_KINDS = {
    "attribute": ("Attribute", "Attribute", "Attributes"),
    "root": ("Startpunkte", "Startpunkte", "Starting points"),
    "other": ("Weitere", "Weitere", "Other"),
}
KINDS = ("keystone", "notable", "socket", "attribute", "small", "root", "other")
# Tk repaints every canvas item on each pan step, about 80 dots per millisecond. The limits count the
# dots expected on screen at the current zoom. Far out, only the connecting lines remain. Between
# overview and close-up, notables, keystones and sockets keep their dot; small passives still show
# where the lines meet.
BACKGROUND_NODE_LIMIT = 150
SMALL_NODE_LIMIT = 220
# Drawn node pictures a tree keeps: one closest zoom level needs a few hundred, all of them together thousands.
IMAGE_CACHE = 1200
LANDMARK_KINDS = frozenset(("notable", "keystone", "jewel"))
# Up to this many view widths and heights, the whole tree is drawn at once and a pan never reloads.
WHOLE_TREE_SPAN = 2.5
# Colours and sizes follow the website planner. The route runs in gold over a dark underlay.
EDGE_STYLES = (("#4e4a42", 1), ("#8b774c", 1), ("#ffd270", 3))
ROUTE_UNDERLAY = "#472b0c"
# Weapon set points as in the game: set I red, set II green. With the red-green aid pink and blue instead, which
# stay apart from each other and from the gold route under every colour vision deficiency.
WEAPON_SETS = ("weaponSet1", "weaponSet2")
WEAPON_SET_COLOURS = {"weaponSet1": "#ec4a3c", "weaponSet2": "#52c45a"}
RED_GREEN_WEAPON_SET_COLOURS = {"weaponSet1": "#f06bb0", "weaponSet2": "#4ea8ff"}
# Edge kinds after idle, shared and own route: one per weapon set.
SET_EDGE_KINDS = {key: 3 + index for index, key in enumerate(WEAPON_SETS)}
# Without the node dots the plain lines carry the tree's outline.
OUTLINE_EDGE = "#5d574c"
NODE_FILL = "#14171a"
# Unallocated, next to the route, allocated: the order of the frame states in the tree atlas.
NODE_OUTLINES = ("#655b4b", "#a39775", "#f3ca7f")
ICON_SHADES = (.52, .72, 1.0)
WORLD_RADIUS = {"small": 31, "attribute": 31, "jewel": 45, "notable": 56, "keystone": 81, "root": 85}
FRAME_KINDS = {"jewel": "Socket", "notable": "Notable", "keystone": "Keystone"}
# Few artwork sizes keep the icon cache warm across zoom steps.
ICON_SIZES = (8, 10, 12, 14, 16, 19, 22, 26, 30, 35, 41, 48, 56, 66, 78, 92, 108)
# Screen pixels per straight piece of an orbit arc.
ARC_STEP = 5
# The ascendancy view: its art covers the view's height a little beyond, as the website's background does, and
# the tree keeps this margin in tree units around its nodes so the start's portrait fits.
BACKDROP_COVER = 1.06
ASCENDANCY_MARGIN = 220
ASCENDANCY_POINTS = ("Aszendenzpunkte", "Ascendancy-Punkte", "Ascendancy points")
# Passive cards as the game's tooltips (Fabi, 18.12.2026): the client's header per node type, the values in the blue
# the game gives passive stats ("magic" in its UI palette), the guide's note in a warm tone, the place in the route.
PASSIVE_FRAMES = {"notable": "passive-notable", "keystone": "passive-keystone", "jewel": "passive-jewel"}
PASSIVE_COLORS = {"stat": "#8888ff", "note": "#c9b98f", "status": CARD["label"]}
PASSIVE_TIP_WIDTH = 330


def ascendancy_points(idents, nodes):
    """Points an ascendancy allocation costs, as on the website: its start and free nodes cost none."""
    return sum(1 for ident in idents if (node := nodes.get(str(ident)))
               and node.get("kind") != "root" and not node.get("isFreeAllocate"))


def ascendancy_shown(nodes, allocation, setup):
    """The ascendancy a view shows: the one its allocated nodes belong to, else the setup's choice."""
    chosen = {nodes.get(str(ident), {}).get("asc") for ident in allocation} - {None}
    if len(chosen) == 1:
        return chosen.pop()
    name = (setup or {}).get("ascendancy")
    return name if planner_tree().get("ascRoots", {}).get(name) in nodes else None


def weapon_set_colours(theme):
    """Colour of each weapon set's points: red and green as in the game, pink and blue with the red-green aid."""
    return RED_GREEN_WEAPON_SET_COLOURS if getattr(theme, "red_green_aid", False) else WEAPON_SET_COLOURS


def _edge_walks(edges, allowed, style):
    """Join the edges of each style into one polyline per connected part.

    Tk spends about as much on one canvas item as on fifty line points, both when creating and when
    painting it. A walk therefore runs out and back along dead ends instead of starting a new item:
    the line back covers the same pixels.
    """
    adjacency = defaultdict(lambda: defaultdict(list))
    for first, second in edges:
        if first in allowed and second in allowed:
            links = adjacency[style(first, second)]
            links[first].append(second)
            links[second].append(first)
    walks = []
    for kind, links in sorted(adjacency.items()):
        used = set()
        for start in links:
            if all(_edge_key(start, other) in used for other in links[start]):
                continue
            walk, stack, forward = [start], [(start, iter(links[start]))], 1
            while stack:
                node, neighbours = stack[-1]
                for other in neighbours:
                    key = _edge_key(node, other)
                    if key not in used:
                        used.add(key)
                        walk.append(other)
                        forward = len(walk)
                        stack.append((other, iter(links[other])))
                        break
                else:
                    stack.pop()
                    if stack:
                        walk.append(stack[-1][0])
            # The way back after the last new edge draws nothing new.
            walks.append((kind, tuple(walk[:forward])))
    return walks


@lru_cache(maxsize=1)
def _geometry():
    nodes = planner_tree().get("nodes", {})
    # The archive records reciprocal links. Normalize once, including one-way input.
    endpoints = {tuple(sorted((ident, other))) for ident, point in nodes.items()
                 for other in point.get("links", ()) if other in nodes and other != ident}
    return nodes, tuple(sorted(endpoints))


def _edge_key(first, second):
    return (first, second) if first < second else (second, first)


@lru_cache(maxsize=1)
def _orbits():
    """Circle of every curved link, as on the website: the sign picks the side of the centre."""
    tree = planner_tree()
    nodes, radii = tree.get("nodes", {}), tree.get("orbitRadii", ())
    orbits = {}
    for first, second, signed in tree.get("curves", ()):
        start, end = nodes.get(first), nodes.get(second)
        radius = radii[abs(signed)] if signed and abs(signed) < len(radii) else 0
        if not start or not end or not radius:
            continue
        dx, dy = end["x"] - start["x"], end["y"] - start["y"]
        distance = math.hypot(dx, dy)
        if not distance or distance > 2 * radius:
            continue
        height = math.sqrt(radius * radius - distance * distance / 4) * (1 if signed > 0 else -1)
        orbits[_edge_key(first, second)] = ((start["x"] + end["x"]) / 2 + height * dy / distance,
                                            (start["y"] + end["y"]) / 2 - height * dx / distance, radius)
    return orbits


def _arc(orbit, start, end, step):
    """Tree points strictly between two linked nodes on their orbit, about `step` tree units apart."""
    centre_x, centre_y, radius = orbit
    first = math.atan2(start["y"] - centre_y, start["x"] - centre_x)
    last = math.atan2(end["y"] - centre_y, end["x"] - centre_x)
    sweep = math.atan2(math.sin(last - first), math.cos(last - first))
    count = min(24, int(abs(sweep) * radius / step))
    return [(centre_x + radius * math.cos(first + sweep * k / count), centre_y + radius * math.sin(first + sweep * k / count))
            for k in range(1, count)]


def _start_node(nodes, route):
    """The class or ascendancy start a route grows from. Its first allocated nodes link to it."""
    ascendancy_roots = planner_tree().get("ascRoots", {})
    if route and (root := ascendancy_roots.get(nodes.get(route[0].id, {}).get("asc"))) in nodes:
        return root
    for node in route:
        point = nodes.get(node.id, {})
        for other in point.get("links", ()):
            if nodes.get(other, {}).get("kind") == "root" and nodes[other].get("asc") == point.get("asc"):
                return other
    return None


def _start_art(planner, nodes, start, paths):
    """Portrait for a start, as on the website: the ascendancy, or the class its ascendancy belongs to."""
    if start not in nodes:
        return ""
    if ascendancy := nodes[start].get("asc"):
        return planner.get("ascArt", {}).get(ascendancy, "")
    chosen = {nodes.get(node.id, {}).get("asc") for node in paths.get("ascendancy", ())} - {None}
    classes = [info for info in planner.get("classes", {}).values() if info.get("root") == start]
    matches = [info for info in classes if chosen & set(info.get("ascendancies", ()))]
    # Two classes share each start; without a chosen ascendancy the portrait would be a guess.
    if len(matches) == 1 or (not chosen and len(classes) == 1):
        return (matches or classes)[0].get("image", "")
    return ""


def render_passive_tree(window, parent, paths, setup=None, *, blueprint=None):
    """Return the interactive map when the published references have coordinates.

    blueprint(scope, node) opens the build's passive tree in the Blueprint planner; without it there is no button.
    """
    nodes, edges = _geometry()
    available = {path.key: tuple(node for node in path.nodes if node.id in nodes)
                 for path in paths if path.key in PATH_LABELS}
    available = {key: allocation for key, allocation in available.items() if allocation}
    # The ascendancy view opens before its first point too: the setup names the ascendancy.
    if available and "ascendancy" not in available and ascendancy_shown(nodes, (), setup):
        available["ascendancy"] = ()
    if not available:
        return None
    return _PassiveTree(window, parent, nodes, edges, available, setup or {}, blueprint)


def _node_parts(ident, asset, language, setup):
    """A node's name, values, the guide's note on it and its icon."""
    record = node_effective_record(ident, setup, tree_catalogue())
    if not record.get("name") and asset:
        record = asset.record or {}
    name = ((record.get("de") if language == "de" else None) or record.get("name")
            or (asset.name if asset else ident))
    stats = tuple(display_stats(record.get("stats", ()), language,
                                german=record.get("statsDe", ()), hybrid=record.get("statsHybrid", ())))
    icon = record.get("atlasIcon", -1)
    return name, stats, (asset.note if asset and asset.note else ""), f"tree/{icon}" if icon >= 0 else ""


def _empty_text(language):
    return "No stat values recorded." if language == "en" else "Keine Werte hinterlegt."


def _node_detail(ident, asset, language, setup):
    name, stats, note, icon = _node_parts(ident, asset, language, setup)
    lines = [*stats, *([note] if note else [])] or [_empty_text(language)]
    return name, "\n".join(lines), None, icon


def passive_frame(node):
    """The game's tooltip header of a node: ascendancy nodes share one, else by kind; small ones take the plain one."""
    if node.get("asc"):
        return "passive-ascendancy"
    return PASSIVE_FRAMES.get(node.get("kind"), "passive-normal")


@dataclass(frozen=True)
class PassiveCard:
    """A passive node as the game's tooltip; the hover tooltip draws it through build_card."""
    kind: str
    title: str
    icon: str
    lines: tuple
    note: str = ""
    status: str = ""
    empty: str = ""

    def build_card(self, parent, px, family=None):
        view = PassiveCardView(parent, px, family, width=px(PASSIVE_TIP_WIDTH))
        view.show(self)
        return view.holder


class PassiveCardView:
    """The widgets of a passive card. With a width it keeps it, as a tooltip; without, it follows its parent."""

    def __init__(self, parent, px, family=None, *, width=None):
        self.px = px
        holder = self.holder = tk.Frame(parent, bg=CARD["window"])
        holder.columnconfigure(0, weight=1)
        game, fontin = game_family(holder), fontin_installed(holder)
        plain = family or "TkDefaultFont"
        self.font = lambda size: (game, -px(size + 5)) if fontin else (plain, size)
        title_font = (game, -px(17)) if game else (plain, 12, "bold")
        base_font = (game, -px(13)) if game else (plain, 9)
        self.header = ItemHeader(holder, "passive-normal", "", "", px=px, title_font=title_font, base_font=base_font)
        if width:
            self.header.configure(width=width)
        self.header.grid(row=0, column=0, sticky="ew")
        body = self.body = tk.Frame(holder, bg=CARD["window"], padx=px(12), pady=px(6))
        body.grid(row=1, column=0, sticky="ew")
        self.stats = self._label(PASSIVE_COLORS["stat"], 10)
        self.rule = separator(body, px)
        self.note = self._label(PASSIVE_COLORS["note"], 10)
        self.status = self._label(PASSIVE_COLORS["status"], 9)
        self._wrap(width or px(PASSIVE_TIP_WIDTH))
        if not width:
            holder.bind("<Configure>", lambda event: self._wrap(event.width), add="+")

    def _label(self, color, size):
        return tk.Label(self.body, fg=color, bg=CARD["window"], font=self.font(size), bd=0, justify="center",
                        anchor="center")

    def _wrap(self, width):
        for label in (self.stats, self.note, self.status):
            label.configure(wraplength=max(self.px(60), width - self.px(26)))

    def show(self, card):
        px = self.px
        # As in the game the card has no picture: the node shows it in the tree.
        self.header.set(card.kind, card.title, "")
        stats = "\n".join(card.lines) or ("" if card.note else card.empty)
        self.stats.configure(text=stats, fg=PASSIVE_COLORS["stat" if card.lines else "status"])
        self.note.configure(text=card.note)
        self.status.configure(text=card.status)
        for widget in self.body.winfo_children():
            widget.pack_forget()
        if stats:
            self.stats.pack(fill="x")
        if card.note:
            if stats:
                self.rule.pack(fill="x", pady=(px(3), px(2)))
            self.note.pack(fill="x")
        if card.status:
            self.status.pack(fill="x", pady=(px(5), 0))


def _groups(nodes):
    groups = defaultdict(list)
    geometry = planner_tree()["nodes"]
    for number, node in enumerate(nodes, 1):
        kind = (node.record or {}).get("type")
        tree_kind = geometry.get(node.id, {}).get("kind")
        if tree_kind in {"attribute", "root"}:
            kind = tree_kind
        groups[kind if kind in KINDS else "other"].append((number, node))
    return [(kind, groups[kind]) for kind in KINDS if kind in groups]


def _disclosure(window, parent, label, populate):
    """A fold of Design C (Fabi, 18.12.2026: the old "▸ …" rows looked dated): a round row with its title, the count
    of "Title · 9" as a round chip and a chevron disc; the whole row opens and closes. The body fills on first
    opening so an imported 100-point tree stays cheap to display."""
    px, theme = window.layout.px, window.theme
    ground = parent.cget("bg")
    title, _, count = label.rpartition(" · ")
    if not count.isdigit():
        title, count = label, ""
    section = tk.Frame(parent, bg=ground)
    section.pack(fill="x", pady=(0, px(4)))
    fill = mix_color(ground, theme.text, .06)
    shell = RoundedSurface(section, bg=ground, fill=fill, border="", radius=px(CARD_RADIUS), inset=px(3))
    shell.pack(fill="x")
    body = tk.Frame(section, bg=ground, padx=px(6))
    populated = False
    size = max(px(14), as_font(parent, window.ui_font(10)).metrics("linespace"))

    def chevron(opened):
        image = fold_disc(arrow, size, opened, fill, theme.accent)
        arrow.configure(image=image)
        arrow.image = image

    def toggle():
        nonlocal populated
        if body.winfo_manager():
            body.pack_forget()
            chevron(False)
        else:
            if not populated:
                populate(body)
                populated = True
            body.pack(fill="x", pady=(px(3), 0))
            chevron(True)
        window._refit_route()
        window._schedule_targets()

    head = shell.body
    arrow = tk.Label(head, bg=fill, bd=0, cursor="hand2")
    arrow.pack(side="right", padx=(px(4), px(3)))
    arrow.bind("<ButtonRelease-1>", lambda _event: toggle())
    if count:
        font = window.ui_font(8, "bold")
        chip = tk.Label(head, text=count, compound="center", padx=0, pady=0, font=font, bd=0, bg=fill,
                        fg=theme.text, highlightthickness=0, cursor="hand2")

        def paint(width, height):
            chip.pill = pill_image(chip, max(width, height), height, mix_color(fill, theme.text, .12))
            chip.configure(image=chip.pill)

        fit_pill(chip, font, px(6), px(1), paint)
        chip.pack(side="right")
        chip.bind("<ButtonRelease-1>", lambda _event: toggle())
    button = tk.Button(head, text=title, command=toggle, anchor="w", justify="left", bd=0, relief="flat",
                       overrelief="flat", highlightthickness=0, bg=fill, fg=theme.accent, activebackground=fill,
                       activeforeground=theme.accent, font=window.ui_font(10, "bold"), padx=px(6), pady=px(3),
                       cursor="hand2")
    button.pack(side="left", fill="x", expand=True)
    button.fold_count = count
    shell.activate(button, focus_color=theme.accent)
    chevron(False)


def render_passive_list(window, parent, paths, view=None, setup=None):
    if not paths:
        return
    language = window.app.language
    px = window.layout.px
    open_row = None
    nodes = planner_tree().get("nodes", {})

    def populate_rows(body, path, rows):
        nonlocal open_row
        for number, node in rows:
            name, stats, note, icon = _node_parts(node.id, node, language, setup or {})
            entry = _node_detail(node.id, node, language, setup or {})
            summary = entry[1]
            # The row's tooltip is the node's game card too.
            entry = (*entry, PassiveCard(passive_frame(nodes.get(node.id, {})), name, icon, stats, note,
                                         f"{number}/{len(path.nodes)}", _empty_text(language)))
            row = tk.Frame(body, bg=body.cget("bg"))
            row.pack(fill="x")

            def select(row=row, ident=node.id, summary=summary):
                nonlocal open_row
                previous = open_row
                if previous:
                    previous.destroy()
                    open_row = None
                if previous is not None and previous.master is row:
                    window._refit_route()
                    window._schedule_targets()
                    return
                if view:
                    view.locate(path.key, ident)
                open_row = tk.Label(row, text=summary, justify="left", anchor="w", padx=px(8), pady=px(3),
                                    font=window.ui_font(10), bg=window.theme.control, fg=window.theme.text)
                open_row.pack(fill="x")
                open_row.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(px(24), e.width - px(20))))
                window._refit_route()
                window._schedule_targets()

            button = window.small_button(row, f"{number} · {name}", select)
            button.configure(anchor="w", justify="left", bd=0, relief="flat", highlightthickness=0,
                             bg=body.cget("bg"), font=window.ui_font(10), padx=px(4), pady=px(1))
            button.pack(fill="x")
            button.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(px(24), e.width - px(12))))
            button.detail_at_point = lambda x, y, ident=node.id, entry=entry: (ident, entry)
            window.app.term_tips.register(button)

    def populate(body):
        for path in paths:
            scope = display_label(PATH_LABELS[path.key], language)
            tk.Label(body, text=scope, anchor="w", bg=body.cget("bg"), fg=window.theme.text,
                     font=window.ui_font(10, "bold")).pack(fill="x", pady=(px(4), px(1)))
            for kind, rows in _groups(path.nodes):
                labels = NODE_KINDS[kind] if kind in NODE_KINDS else EXTRA_KINDS[kind]
                title = f"{display_label(labels, language)} · {len(rows)}"
                _disclosure(window, body, title, lambda group, p=path, r=rows: populate_rows(group, p, r))

    total = sum(len(path.nodes) for path in paths)
    label = "Allocated nodes" if language == "en" else "Zugewiesene Knoten"
    _disclosure(window, parent, f"{label} · {total}", populate)


class _PassiveTree:
    def __init__(self, window, parent, nodes, edges, paths, setup, blueprint=None):
        self.window = window
        self.blueprint = blueprint
        self.language = window.app.language
        self.px = window.layout.px
        self.nodes = nodes
        self.edges = edges
        self.paths = paths
        self.setup = setup
        self.path_key = next(iter(paths))
        self.selected = 0
        self.inspected = None
        self.center = None
        self.zoom = 1.0
        self.scale = 1.0
        self.hits = {}
        self.images = []
        self.gesture = None
        self.redraw_job = None
        self.drag_delta = (0, 0)
        # Pan offset since the last full draw; hit positions are stored at draw time.
        self.shift = (0, 0)
        self.culled = True
        self.chains = {}
        # Per path: the weapon set points it colours, each with the sets that allocate it.
        self.set_owners = {}
        self.candidates = {}
        # Per path: the tree's bounding box and its mean density of all nodes and of landmarks.
        self.spread = {}
        self.steps = {}
        # Orbit arcs in tree units for the current arc step; pans at one zoom reuse them.
        self.arcs = {}
        self.arc_step = None
        planner = planner_tree()
        main_start = _start_node(nodes, paths.get("main", ()))
        self.ascendancy = ascendancy_shown(nodes, (node.id for node in paths.get("ascendancy", ())), setup)
        asc_start = planner.get("ascRoots", {}).get(self.ascendancy)
        # Weapon sets branch off the shared route, so they share its start.
        self.starts = {key: main_start if key.startswith("weaponSet") and main_start
                       else asc_start if key == "ascendancy" and asc_start in nodes else _start_node(nodes, route)
                       for key, route in paths.items()}
        self.frames = planner.get("frames", {})
        self.start_art = {key: _start_art(planner, nodes, start, paths) for key, start in self.starts.items()}
        self.icon_cache = {}
        self.path_buttons = {}
        self.viewport = window.body if window.desktop_mode else None
        bg = parent.guide_card_color

        # Design C (Fabi, 18.12.2026): the parts of the tree as round pills, the tree in a round frame, the
        # focused node in a round card and the controls as pills.
        if len(paths) > 1:
            scopes = FlowRow(parent, bg=bg, gap=self.px(4))
            scopes.pack(fill="x", padx=self.px(3), pady=(0, self.px(5)))
            for key in paths:
                label = display_label(PATH_LABELS[key], self.language)
                self.path_buttons[key] = RoundPill(window, scopes, label, lambda key=key: self._choose(key),
                                                   toggle=True)

        frame = RoundedSurface(parent, bg=bg, fill=TREE_SURFACE, border=TREE_SURFACE,
                               radius=self.px(CARD_RADIUS), inset=self.px(3), border_inset=0)
        frame.pack(fill="x", padx=self.px(3))
        self.frame = frame
        self.canvas = tk.Canvas(frame.body, bg=TREE_SURFACE, width=1, height=self.px(COMPACT_TREE_HEIGHT), bd=0,
                                highlightthickness=0, cursor="fleur", takefocus=True)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<Destroy>", self._destroy)
        if self.viewport is not None:
            # Keep the viewport callback separate from the route's scroll layout.
            self.resize_tag = f"passive-tree:{self.canvas}"
            self.canvas.tk.call("bind", self.resize_tag, "<Configure>", self.canvas.register(self._fit_height))
            self.viewport.bindtags((*self.viewport.bindtags(), self.resize_tag))
            self.canvas.bind("<Map>", self._fit_height)
        self.canvas.overlay_pointer = self._pointer
        # The guide hands wheel turns over the tree to it; the native click-through hook has no Tk event.
        self.canvas.overlay_wheel = self.wheel
        views = getattr(window, "wheel_zoom_views", None)
        if views is not None:
            views.add(self.canvas)
        for event, phase in (("<ButtonPress-1>", "press"), ("<B1-Motion>", "motion"), ("<ButtonRelease-1>", "release")):
            self.canvas.bind(event, lambda e, phase=phase: self._pointer(phase, e))
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda e, dx=dx, dy=dy: self._key_pan(dx, dy))
        self.canvas.detail_at_point = self._hover
        self.window.app.term_tips.register(self.canvas)
        english = self.language == "en"
        hint = ("Drag to pan · Wheel to zoom · Hover over nodes for stats" if english
                else "Ziehen zum Verschieben · Mausrad zum Zoomen · Maus über Knoten für Werte")
        self._build_card(parent)

        controls = FlowRow(parent, bg=bg, gap=self.px(5))
        controls.pack(fill="x", padx=self.px(3), pady=(self.px(5), self.px(4)))
        # Not the page's way back: it goes to the node before, with the arrow of the one beside it.
        self.previous = RoundPill(window, controls, "‹ Previous node" if english else "‹ Voriger Knoten",
                                  lambda: self._move(-1))
        self.following = RoundPill(window, controls, "Next node ›" if english else "Nächster Knoten ›",
                                   lambda: self._move(1), primary=True)
        self.zoom_out = RoundPill(window, controls, "−", lambda: self._scale(1 / 1.5))
        self.zoom_in = RoundPill(window, controls, "+", lambda: self._scale(1.5))
        self.overview = RoundPill(window, controls, "Overview" if english else "Übersicht", self._overview)
        self.blueprint_pill = None
        if self.blueprint is not None:
            # The large tree is one click away: the Blueprint planner opens on this phase, path and node.
            self.blueprint_pill = RoundPill(window, controls, "Blueprint ↗", self._open_blueprint)
        # How to move the tree stands behind an i, not as a loose line below it (Fabi, 22.12.2026).
        self.gesture_hint = info_mark(window, controls, display_label(("Passivbaum", "Passive Tree", "Passive tree"),
                                                                      self.language), hint)
        self._update_selection()

    def _open_blueprint(self):
        path = self.paths[self.path_key]
        self.blueprint(self.path_key, self.inspected or (path[self.selected].id if path else None))

    def _build_card(self, parent):
        """The focused node as its tooltip in the game: the card the pointer shows, under the tree."""
        px = self.px
        border = tk.Frame(parent, bg=CARD["border"], padx=1, pady=1)
        border.pack(fill="x", padx=px(3), pady=(px(5), 0))
        family = getattr(self.window.app, "theme_font", None)
        view = self.card_view = PassiveCardView(border, px, family() if family else None)
        view.holder.pack(fill="x")
        self.card = view.holder
        self.card_header, self.card_body = view.header, view.stats
        self.card_note, self.card_status = view.note, view.status

    def _fit_height(self, _event=None):
        # Leave space for the heading, selected node, and controls below the tree.
        height = max(self.px(COMPACT_TREE_HEIGHT),
                     min(self.px(DESKTOP_TREE_MAX_HEIGHT), self.viewport.winfo_height() * 18 // 25))
        if self.canvas.winfo_pixels(self.canvas.cget("height")) != height:
            self.canvas.configure(height=height)

    def _destroy(self, _event):
        self._cancel_redraw()
        views = getattr(self.window, "wheel_zoom_views", None)
        if views is not None:
            views.discard(self.canvas)
        if self.viewport is not None:
            if self.viewport.winfo_exists():
                self.viewport.bindtags(tuple(tag for tag in self.viewport.bindtags() if tag != self.resize_tag))
            self.canvas.unbind_class(self.resize_tag, "<Configure>")

    def _choose(self, key):
        self.path_key = key
        self.selected = 0
        self.inspected = None
        self._overview()
        self._update_selection()

    def _overview(self):
        self.zoom = 1.0
        self.center = None
        self.draw()

    def _move(self, offset):
        path = self.paths[self.path_key]
        if not path:
            return
        self.selected = min(len(path) - 1, max(0, self.selected + offset))
        self.inspected = None
        point = self.nodes[path[self.selected].id]
        self.center = point["x"], point["y"]
        self._update_selection()
        self.draw()

    def _scale(self, factor):
        self.zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * factor))
        self.draw()

    def wheel(self, delta, x_root, y_root):
        """Zoom by the wheel so that the point under the pointer stays in place."""
        canvas = self.canvas
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * WHEEL_ZOOM ** (delta / 120)))
        if zoom == self.zoom or not canvas.winfo_ismapped():
            return
        if self.center is not None:
            x = x_root - canvas.winfo_rootx() - canvas.winfo_width() / 2
            y = y_root - canvas.winfo_rooty() - canvas.winfo_height() / 2
            keep = 1 - self.zoom / zoom
            cx, cy = self.center
            self.center = cx + x / self.scale * keep, cy + y / self.scale * keep
            # Further notches before the redraw build on the new scale.
            self.scale *= zoom / self.zoom
        self.zoom = zoom
        self.window.app.term_tips.hide()
        # A fast turn or a touchpad sends many small steps; they share one redraw.
        if self.redraw_job is None:
            self.redraw_job = canvas.after_idle(self.draw)

    @property
    def focused_id(self):
        path = self.paths[self.path_key]
        # An ascendancy without points yet shows its start.
        return self.inspected or (path[self.selected].id if path else self.starts.get(self.path_key))

    @property
    def ascendancy_view(self):
        """The ascendancy alone, centred over its art, instead of its place in the ring around the tree."""
        return self.path_key == "ascendancy" and self.starts.get("ascendancy") in self.nodes

    def locate(self, key, ident):
        if ident not in self.nodes or key not in self.paths:
            return
        self.path_key = key
        self.selected = next(i for i, node in enumerate(self.paths[key]) if node.id == ident)
        self.zoom = max(2, self.zoom)
        self._move(0)

    def _shown_paths(self):
        """The shown path and those it draws with it: a weapon set over the shared tree, the shared tree with both sets."""
        keys = [self.path_key]
        if self.path_key in WEAPON_SETS:
            keys.append("main")
        elif self.path_key == "main":
            keys += [key for key in WEAPON_SETS if key in self.paths]
        return keys

    def _owner(self, ident):
        """The path that allocates a node in this view, and its entry there."""
        for key in self._shown_paths():
            for node in self.paths.get(key, ()):
                if node.id == ident:
                    return key, node
        return None, None

    def _asset(self, ident):
        return self._owner(ident)[1]

    def _set_nodes(self):
        """Weapon set points of this view with their sets: both sets in the shared tree, else the shown set."""
        key = self.path_key
        if key not in self.set_owners:
            owners = defaultdict(list)
            for scope in self._shown_paths():
                if scope in WEAPON_SETS:
                    for node in self.paths[scope]:
                        if scope not in owners[node.id]:
                            owners[node.id].append(scope)
            self.set_owners[key] = {ident: tuple(scopes) for ident, scopes in owners.items()}
        return self.set_owners[key]

    def _nearest(self, x, y):
        candidates = self.canvas.find_overlapping(x - self.px(4), y - self.px(4), x + self.px(4), y + self.px(4))
        shift_x, shift_y = self.shift
        return min((self.hits[item] for item in candidates if item in self.hits),
                   key=lambda hit: (hit[1] + shift_x - x) ** 2 + (hit[2] + shift_y - y) ** 2, default=(None,))[0]

    def _hover(self, x, y):
        if self.gesture is None and (ident := self._nearest(x, y)):
            title, summary, _, icon = _node_detail(ident, self._asset(ident), self.language, self.setup)
            return ident, (title, summary, None, icon, self._node_card(ident))

    def _status(self, ident):
        """Where a node stands: its step in the shown route, the route that takes it, or not allocated."""
        path = self.paths[self.path_key]
        for index, node in enumerate(path):
            if node.id == ident:
                return f"{index + 1}/{len(path)}"
        english = self.language == "en"
        if not path and ident == self.starts.get(self.path_key):
            return "Start" if english else "Startpunkt"
        owner = self._owner(ident)[0]
        if owner:
            return display_label(PATH_LABELS[owner], self.language)
        return "Not allocated" if english else "Nicht zugewiesen"

    def _node_card(self, ident):
        name, stats, note, icon = _node_parts(ident, self._asset(ident), self.language, self.setup)
        return PassiveCard(passive_frame(self.nodes.get(ident, {})), name, icon, stats, note, self._status(ident),
                           _empty_text(self.language))

    def _key_pan(self, dx, dy):
        if self.window.app.click_through:
            return
        if self.center:
            x, y = self.center
            self.center = x + dx * self.px(40) / self.scale, y + dy * self.px(40) / self.scale
            self.draw()
        return "break"

    def _cancel_redraw(self):
        if self.redraw_job is not None:
            self.canvas.after_cancel(self.redraw_job)
            self.redraw_job = None

    def _pointer(self, phase, event):
        canvas = self.canvas
        x, y = event.x_root - canvas.winfo_rootx(), event.y_root - canvas.winfo_rooty()
        if phase == "press":
            # Transparent edit mode forwards the click from a non-activating native
            # target. Only an intentional press in edit mode transfers keyboard focus.
            if not self.window.app.click_through:
                canvas.focus_force()
            self.gesture = (x, y, x, y, False)
            self.window.app.term_tips.hide()
            return
        if self.gesture is None or self.center is None:
            return
        x0, y0, last_x, last_y, dragged = self.gesture
        dragged = dragged or max(abs(x - x0), abs(y - y0)) >= self.px(3)
        if dragged:
            dx, dy = x - last_x, y - last_y
            cx, cy = self.center
            self.center = cx - dx / self.scale, cy - dy / self.scale
            canvas.move("all", dx, dy)
            # The ascendancy's art and its point count stay in place, as on the website.
            canvas.move("fixed", -dx, -dy)
            self.shift = self.shift[0] + dx, self.shift[1] + dy
            self.drag_delta = self.drag_delta[0] + dx, self.drag_delta[1] + dy
            self.gesture = (x0, y0, x, y, True)
            # Shift existing Tk objects immediately. Refill the overscan only when parts were left out.
            if (self.culled and max(map(abs, self.drag_delta)) > self._overscan() // 2
                    and self.redraw_job is None):
                self.redraw_job = canvas.after(45, self.draw)
        if phase == "release":
            self.gesture = None
            if not dragged and (ident := self._nearest(x, y)):
                self.inspected = ident
                for index, node in enumerate(self.paths[self.path_key]):
                    if node.id == ident:
                        self.selected = index
                        self.inspected = None
                        break
                self._update_selection()
            if not dragged or self.culled:
                self.draw()

    def _update_selection(self):
        for key, button in self.path_buttons.items():
            button.set(selected=key == self.path_key)
        path = self.paths[self.path_key]
        self.previous.set(enabled=bool(self.selected))
        self.following.set(enabled=self.selected + 1 < len(path))
        self.card_view.show(self._node_card(self.focused_id))
        self.window._schedule_targets()

    def _overscan(self):
        # Content beyond the edge lets a pan run without a redraw.
        return max(self.px(40), min(self.canvas.winfo_width(), self.canvas.winfo_height()) // 2)

    def _path_chains(self, picked, shared, sets, allowed):
        key = self.path_key
        if key not in self.chains:
            owned = picked | shared

            def style(first, second):
                # A link belongs to a weapon set when it leads into the set's points from the tree they grow from.
                for scope in (*sets.get(first, ()), *sets.get(second, ())):
                    if all(node in owned or scope in sets.get(node, ()) for node in (first, second)):
                        return SET_EDGE_KINDS[scope]
                if first in picked and second in picked:
                    return 2
                if (first in shared or first in picked) and (second in shared or second in picked):
                    return 1
                return 0
            self.chains[key] = _edge_walks(self.edges, allowed, style)
        return self.chains[key]

    def _walk_steps(self, picked, shared, sets, allowed):
        """Each walk as (node, curved link or None, backwards) steps, prepared once per path."""
        key = self.path_key
        if key not in self.steps:
            orbits = _orbits()
            prepared = []
            for kind, walk in self._path_chains(picked, shared, sets, allowed):
                steps, previous = [], None
                for ident in walk:
                    edge = _edge_key(previous, ident) if previous is not None else None
                    curved = edge if edge in orbits else None
                    steps.append((ident, curved, curved is not None and previous != curved[0]))
                    previous = ident
                prepared.append((kind, steps))
            self.steps[key] = prepared
        return self.steps[key]

    def _image(self, ref, size, shade=1.0, circle=False):
        size = next((step for step in ICON_SIZES if step >= size * .94), ICON_SIZES[-1])
        key = ref, size, shade, circle
        if key not in self.icon_cache:
            self.icon_cache[key] = build_icon(self.canvas, ref, size, shade=shade, circle=circle)
        image = self.icon_cache[key]
        if image:
            self.images.append(image)
        return image

    def _node_image(self, radius, icon_ref, shade, frame_ref):
        """Disc, round icon and frame in one picture. Tk pays per image item on every pan step,
        so one item instead of three halves the close-up's paint time. Tk blends the layers itself."""
        diameter = next((step for step in ICON_SIZES if step >= 2 * radius * .94), ICON_SIZES[-1])
        key = "node", diameter, icon_ref, shade, frame_ref
        if key not in self.icon_cache:
            outer = round(diameter * 1.27)
            if ("disc", diameter) not in self.icon_cache:
                self.icon_cache["disc", diameter] = disc_icon(self.canvas, diameter, NODE_FILL)
            layers = (self.icon_cache["disc", diameter],
                      build_icon(self.canvas, icon_ref, round(diameter * .96), shade=shade, circle=True)
                      if icon_ref else None,
                      build_icon(self.canvas, frame_ref, outer))
            image = tk.PhotoImage(master=self.canvas, width=outer, height=outer)
            for layer in layers:
                if layer is not None:
                    offset = (outer - layer.width()) // 2
                    image.tk.call(image, "copy", layer, "-to", offset, offset, "-compositingrule", "overlay")
            self.icon_cache[key] = image
        image = self.icon_cache[key]
        self.images.append(image)
        return image

    def _draw_backdrop(self, width, height):
        """The ascendancy's dimmed art behind its tree, fixed to the view as on the website."""
        art = self.start_art.get(self.path_key)
        image = backdrop_icon(self.canvas, art, height * BACKDROP_COVER, TREE_SURFACE) if art else None
        if image is not None:
            self.images.append(image)
            self.canvas.create_image(width / 2, height / 2, image=image, tags=("fixed", "backdrop"))

    def _draw_points(self, picked):
        """Name and spent points of the ascendancy over the top left corner of the view."""
        canvas, px = self.canvas, self.px
        start = self.starts[self.path_key]
        name = _node_detail(start, None, self.language, self.setup)[0]
        points = ascendancy_points(picked, self.nodes)
        label = f"{name} · {points} {display_label(ASCENDANCY_POINTS, self.language)}"
        canvas.create_text(px(8), px(7), text=label, anchor="nw", fill="#e8cc8b", font=self.window.ui_font(9, "bold"),
                           tags=("fixed", "points"))

    def draw(self, event=None):
        self._cancel_redraw()
        self.drag_delta = (0, 0)
        self.shift = (0, 0)
        canvas = self.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        path = self.paths[self.path_key]
        picked = {node.id for node in path}
        shared = {node.id for node in self.paths.get("main", ())} if self.path_key.startswith("weaponSet") else set()
        start = self.starts.get(self.path_key)
        if start:
            # The route grows from its start, so its first links light up as well.
            (shared if shared else picked).add(start)
        sets = self._set_nodes()
        colours = weapon_set_colours(self.window.theme)
        focused = self.focused_id
        if self.path_key not in self.candidates:
            branches = {self.nodes[ident].get("asc") for ident in picked}
            # As on the website, other class and ascendancy starts stay out of the picture.
            candidates = [(ident, point["x"], point["y"]) for ident, point in self.nodes.items()
                          if point.get("asc") in branches and (point.get("kind") != "root" or ident == start)]
            xs, ys = [x for _, x, _ in candidates], [y for _, _, y in candidates]
            box = min(xs), min(ys), max(xs), max(ys)
            area = max(1, (box[2] - box[0]) * (box[3] - box[1]))
            landmarks = sum(1 for ident, _, _ in candidates if self.nodes[ident].get("kind") in LANDMARK_KINDS)
            self.candidates[self.path_key] = candidates
            self.spread[self.path_key] = box, len(candidates) / area, landmarks / area
        box, density, landmark_density = self.spread[self.path_key]
        ascendancy_view = self.ascendancy_view
        margin = self.px(26)
        if ascendancy_view:
            # The whole ascendancy, centred and as large as the view allows; its few nodes keep their pictures.
            extra = ASCENDANCY_MARGIN
            bounds = box[0] - extra, box[1] - extra, box[2] + extra, box[3] + extra
            least = 1
        else:
            # The shared tree's overview takes in the weapon sets branching off it.
            x_coords = [self.nodes[ident]["x"] for ident in picked | sets.keys()]
            y_coords = [self.nodes[ident]["y"] for ident in picked | sets.keys()]
            bounds = min(x_coords), min(y_coords), max(x_coords), max(y_coords)
            least = 700
        if self.center is None:
            self.center = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
        center_x, center_y = self.center
        scale = max(.01, min((width - margin) / max(least, bounds[2] - bounds[0]),
                             (height - margin) / max(least, bounds[3] - bounds[1]))) * self.zoom
        self.scale = scale
        offset_x, offset_y = width / 2 - center_x * scale, height / 2 - center_y * scale
        positions = {ident: (x * scale + offset_x, y * scale + offset_y)
                     for ident, x, y in self.candidates[self.path_key]}

        canvas.delete("all")
        self.hits.clear()
        self.images.clear()
        if len(self.icon_cache) > IMAGE_CACHE:
            self.icon_cache.clear()
        if ascendancy_view:
            self._draw_backdrop(width, height)
        pad = self._overscan()
        left, top, right, bottom = -pad, -pad, width + pad, height + pad
        # Node dots need less margin than lines; a pan redraws before reaching their edge.
        dot_pad = pad // 2 + self.px(20)
        dot_area = -dot_pad, -dot_pad, width + dot_pad, height + dot_pad
        tree = box[0] * scale + offset_x, box[1] * scale + offset_y, box[2] * scale + offset_x, box[3] * scale + offset_y
        if tree[2] - tree[0] <= WHOLE_TREE_SPAN * width and tree[3] - tree[1] <= WHOLE_TREE_SPAN * height:
            # Far out the whole tree is drawn once. A pan then only moves it, however fast the mouse is.
            margin = self.px(20)
            left, top = min(left, tree[0] - margin), min(top, tree[1] - margin)
            right, bottom = max(right, tree[2] + margin), max(bottom, tree[3] + margin)
            dot_area = left, top, right, bottom
        detailed = ascendancy_view or (self.zoom >= 2 and scale * 120 >= self.px(14))
        inside = [(ident, x, y) for ident, (x, y) in positions.items() if left <= x <= right and top <= y <= bottom]
        culled = len(inside) < len(positions)
        # The level of detail follows the zoom, not the position: the expected dots on screen come from
        # the tree's mean density. Counting the visible ones let a pan toward the tree's edge switch
        # hundreds of dots on in a single frame.
        on_screen = width * height / (scale * scale)
        show_background = detailed or landmark_density * on_screen <= BACKGROUND_NODE_LIMIT
        show_small = detailed or density * on_screen <= SMALL_NODE_LIMIT
        orbits = _orbits()
        step = self.px(ARC_STEP) / scale
        if step != self.arc_step:
            self.arcs, self.arc_step = {}, step
        arcs = self.arcs
        routes = defaultdict(list)
        # Which side of the drawn area each node lies beyond: 0 inside, one bit per edge.
        sides = {ident: (x < left) | (x > right) << 1 | (y < top) << 2 | (y > bottom) << 3
                 for ident, (x, y) in positions.items()}

        for kind, steps in self._walk_steps(picked, shared, sets, positions):
            runs, coords, previous, previous_side = [], [], None, 0
            for ident, curved, backwards in steps:
                where = sides[ident]
                if previous is not None:
                    if where & previous_side:
                        # Both ends lie beyond the same edge, so the piece cannot show. Leave it out.
                        culled = True
                        if len(coords) > 2:
                            runs.append(coords)
                        coords = []
                    else:
                        if not coords:
                            coords = [*positions[previous]]
                        # Links on a common orbit bend along their circle instead of cutting across it.
                        if curved:
                            if (points := arcs.get(curved)) is None:
                                points = arcs[curved] = _arc(orbits[curved], self.nodes[curved[0]],
                                                             self.nodes[curved[1]], step)
                            for arc_x, arc_y in (reversed(points) if backwards else points):
                                coords += (arc_x * scale + offset_x, arc_y * scale + offset_y)
                        coords += positions[ident]
                previous, previous_side = ident, where
            if len(coords) > 2:
                runs.append(coords)
            if kind >= 2:
                routes[kind] += runs
                continue
            colour, line_width = EDGE_STYLES[kind]
            if kind == 0 and not show_background:
                colour = OUTLINE_EDGE
            for coords in runs:
                canvas.create_line(*coords, fill=colour, width=line_width, joinstyle="round")
        route_colours = {2: EDGE_STYLES[2][0], **{SET_EDGE_KINDS[key]: colours[key] for key in WEAPON_SETS}}
        line_width = EDGE_STYLES[2][1]
        # All underlays first, so no dark edge crosses a route where two route chains meet.
        for kind in sorted(routes):
            underlay = ROUTE_UNDERLAY if kind == 2 else mix_color(route_colours[kind], "#000000", .7)
            for coords in routes[kind]:
                canvas.create_line(*coords, fill=underlay, width=self.px(line_width + 2), joinstyle="round",
                                   capstyle="round")
        for kind in sorted(routes):
            for coords in routes[kind]:
                canvas.create_line(*coords, fill=route_colours[kind], width=self.px(line_width), joinstyle="round",
                                   capstyle="round")
        self.culled = culled
        near = set()
        if detailed:
            allocated = picked | shared | sets.keys()
            near = {other for ident in allocated for other in self.nodes[ident].get("links", ())} - allocated
        radii = {}
        for ident, x, y in inside:
            point = self.nodes[ident]
            nearby = dot_area[0] <= x <= dot_area[2] and dot_area[1] <= y <= dot_area[3]
            if ident == start:
                radius = max(self.px(6), min(WORLD_RADIUS["root"] * scale, self.px(30))) if detailed else self.px(6)
                canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=NODE_FILL, outline="")
                art = self.start_art.get(self.path_key)
                if detailed and art and (image := self._image(art, 2 * radius * .92, circle=True)):
                    canvas.create_image(x, y, image=image)
                else:
                    inner = radius * .62
                    canvas.create_oval(x - inner, y - inner, x + inner, y + inner, outline="#8b6d3c")
                canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                                   outline=NODE_OUTLINES[2], width=self.px(2))
                radii[ident] = radius
                continue
            allocated = ident in picked or ident in shared or ident in sets
            if detailed:
                if not allocated and not nearby:
                    self.culled = True
                    continue
                kind = point.get("kind", "small")
                world = WORLD_RADIUS.get(kind, WORLD_RADIUS["small"])
                radius = max(self.px(4), min(world * scale, self.px(world * .45)))
                state = 2 if allocated else 1 if ident in near else 0
                icon = node_effective_record(ident, self.setup).get("atlasIcon", -1)
                icon_ref = f"tree/{icon}" if icon >= 0 else ""
                frame = self.frames.get(FRAME_KINDS.get(kind, "Normal"), ())
                if len(frame) > state:
                    image = self._node_image(radius, icon_ref, ICON_SHADES[state], f"tree/{frame[state]}")
                    self.hits[canvas.create_image(x, y, image=image)] = (ident, x, y)
                else:
                    item = canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                                              fill=NODE_FILL, outline=NODE_OUTLINES[state])
                    self.hits[item] = (ident, x, y)
                    if icon_ref and (image := self._image(icon_ref, 2 * radius * .96, ICON_SHADES[state], True)):
                        self.hits[canvas.create_image(x, y, image=image)] = (ident, x, y)
                if ident in sets:
                    # Close up a ring in the set's colour just outside the frame; one ring per set.
                    ring = radius * 1.3 + self.px(1)
                    for scope in sets[ident]:
                        canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline=colours[scope],
                                           width=self.px(2))
                        ring += self.px(3)
                    radius = ring
                radii[ident] = radius
                continue
            # Without icons, a slightly larger dot still tells notables and keystones apart.
            larger = {"notable": 1, "jewel": 1, "keystone": 2}.get(point.get("kind"), 0)
            if ident in sets:
                scopes = sets[ident]
                fill = colours[scopes[0]]
                # A point of both sets wears the second set's colour around the first's.
                outline = colours[scopes[-1]] if len(scopes) > 1 else mix_color(fill, "#000000", .45)
                radius, rim = self.px(4 + larger), self.px(len(scopes))
            elif ident in picked:
                radius, fill, outline = self.px(4 + larger), "#e8cc8b", "#9b7943"
            elif ident in shared:
                radius, fill, outline = self.px(3 + larger), "#a18151", "#615036"
            elif not show_background or not nearby:
                self.culled = self.culled or show_background
                continue
            elif not show_small and point.get("kind") not in LANDMARK_KINDS:
                continue
            else:
                radius, fill, outline = self.px(2 + larger), NODE_OUTLINES[0], TREE_SURFACE
            item = canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=fill, outline=outline,
                                      width=rim if ident in sets else 1)
            self.hits[item] = (ident, x, y)
            radii[ident] = radius
        x, y = positions[focused]
        radius = radii.get(focused, self.px(9 if detailed else 3)) + self.px(4)
        canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="#fff2c6", width=2)
        if ascendancy_view:
            self._draw_points(picked)
        shown = [key for key in WEAPON_SETS if any(key in scopes for scopes in sets.values())]
        if shown:
            self._draw_legend(shown, colours)

    def _draw_legend(self, keys, colours):
        """Which colour is which weapon set, fixed over the bottom left corner of the view."""
        canvas, px = self.canvas, self.px
        x, middle = px(8), canvas.winfo_height() - px(14)
        dot = px(4)
        font = self.window.ui_font(8)
        tags = ("fixed", "legend")
        for key in keys:
            canvas.create_oval(x, middle - dot, x + 2 * dot, middle + dot, fill=colours[key], outline="", tags=tags)
            label = canvas.create_text(x + 2 * dot + px(4), middle, text=display_label(PATH_LABELS[key], self.language),
                                       anchor="w", fill=self.window.theme.text, font=font, tags=tags)
            x = canvas.bbox(label)[2] + px(10)
        left, top, right, bottom = canvas.bbox("legend")
        # A round plate without an edge (Fabi, 22.12.2026: no frames, no square boxes).
        canvas.legend_plate = pill_image(canvas, right - left + 2 * px(7), bottom - top + 2 * px(3),
                                         mix_color(TREE_SURFACE, self.window.theme.text, .08))
        plate = canvas.create_image(left - px(7), top - px(3), image=canvas.legend_plate, anchor="nw", tags=tags)
        canvas.tag_lower(plate, "legend")
