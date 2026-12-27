"""The Atlas skill tree on a canvas, shared by the Endgame reader's overview and the Atlas planner window.

The overview fits the whole sub-tree into a tall canvas, and every icon has a smallest size that still shows what it
is. Both zoom by the wheel and pan by dragging; the overview keeps the player's view until it is fitted again. Both mark
the choice nodes as the game does (a dot per option, the picked one light). The HUD picks an option in a small menu drawn
at the node: on the canvas, because the click-through HUD hands every click on the canvas to its pointer handler; the
planner opens a card of its own (on_menu). Hovering a node shows its card in the look of the game's tooltips (AtlasCard).

The planner shows two trees at once, so a view can keep to one sub-tree (subtree). Beside the farm's nodes stand signs
with an i (SignText); poe2_atlas_signs finds their places.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from itertools import combinations
import math
import tkinter as tk

from poe2_atlas_signs import CROWDED, Sign, TreeShape, arranging, beside, whole
from poe2_atlas_tree import advise, fitting_options, game_language
from poe2_build_art import build_icon, disc_icon
from poe2_build_tree_ui import (ARC_STEP, EDGE_STYLES, ICON_SHADES, ICON_SIZES, MAX_ZOOM, MIN_ZOOM, NODE_FILL,
                                OUTLINE_EDGE, TREE_SURFACE, WHEEL_ZOOM, _arc)
from poe2_item_frame import CARD, ItemHeader, fontin_installed, game_family, separator
from poe2_language import display_label
from poe2_money import money_parts, money_text


# Node size in tree units, as in the passive tree; choice nodes are keystones in the game's data.
WORLD_RADIUS = {"small": 31, "notable": 56, "keystone": 81, "choice": 81, "start": 70}
FRAME_KINDS = {"notable": "Notable", "keystone": "Keystone", "choice": "Keystone"}
# The smallest node pictures in screen pixels, so the icons stay recognisable while the whole tree fits.
MIN_RADIUS = {"small": 6, "notable": 9, "keystone": 12, "choice": 12, "start": 11}
# Pictures stay apart: two closest neighbours fill at most this share of the way between them, in proportion to
# their sizes, so a choice node beside a small one keeps its size.
GAP_SHARE = .94
# The overview stands upright: as tall as the sub-tree needs at the reader's width, within these heights.
OVERVIEW_HEIGHT = (300, 760)
# Fabi's colours (18.12.2026): the picked option light, the popup's edge and pick in the website's blue.
PICKED_DOT, OPEN_DOT, DOT_EDGE = "#d6d9de", "#24272c", "#5d6470"
POPUP_FILL, POPUP_EDGE, POPUP_PICKED = "#111214", "#354a60", "#213245"
# Text colours of the game card: values in the game's blue, picks and advice in the card's gold.
CARD_COLORS = {"mod": "#8888ff", "description": "#c9b98f", "picked": "#a3a3ff", "other": "#6f6c8c",
               "recommended": "#e0c27a", "requires": CARD["requires"], "status": "#b4ad9e", "advice": "#e8cc8b",
               "danger": CARD["corrupted"], "plain": "#f0ede7"}
CARD_WIDTH = 340
FOCUS = "#d6d9de"  # the pick of the mastery window
OVERVIEW_LOWEST = .7  # how far the HUD's overview zooms out: below 1, the whole sub-tree with room around it
HIGHLIGHT = "#8fd3c7"  # Atlas nodes that work with a league goal
HEAD_MUTED = "#a7abb2"  # the quieter words in the tree's head
# As in the game's Atlas (Fabi's screenshot, 18.12.2026): links between allocated nodes glow orange around a light core,
# only the links to the nodes one can take next are blue. The frames are the client's (golden, orange once allocated).
ROUTE_GLOW, ROUTE_EDGE, ROUTE_CORE = "#5c3525", "#c07a52", "#ffe0cc"
# The signs beside the planner's trees: a picked option on blue, a node on grey, its i a little lighter; the thin line.
SIGN_FILL, SIGN_MARK, SIGN_LINE = {True: "#213245", False: "#363b43"}, {True: "#3a5673", False: "#4a505a"}, "#8b929b"
SIGN_WIDTHS = (168, 112)  # a sign's words break into lines this wide; the one that stands better wins
NODE_SIZES = (*ICON_SIZES, 128, 150, 176)  # the planner's big tree on a 4K screen has the last ones
PLAN_EDGE = "#7d6a4a"  # links of the planner's plan that are not set in the game yet
# Plain discs where a node is too small for its picture, ringed like the frames: bronze, then orange once allocated.
ATLAS_OUTLINES = ("#655b4b", "#b0844f", "#f0a35e")
SELECTED_RING = "#b9a482"  # the node whose card shows, in Fabi's sand: blue marks only the next links
CARD_KINDS = {"start": "currency", "choice": "unique", "keystone": "unique", "notable": "rare"}
# Node pictures are shared by the reader's pages and the planner window, the most recently used kept.
NODE_IMAGE_LIMIT = 900
# While the wheel turns, nodes take the closest picture already made within these shares of their size; the exact
# pictures follow once the wheel has rested this long.
QUICK_SHARE = (.7, 1.45)
ZOOM_SETTLE_MS = 160

TEXT = {
    "allocated": ("Gewählt", "Gewählt", "Allocated"),
    "free": ("Nicht gewählt · {points}", "Nicht gewählt · {points}", "Not allocated · {points}"),
    "start": ("Startpunkt", "Startpunkt", "Start"),
    "open": ("Wahl offen", "Wahl offen", "Nothing picked"),
    "drop": ("Abwählen", "Abwählen", "Remove"),
    "recommended": ("★ Empfehlung für {topic}", "★ Empfehlung für {topic}", "★ Recommended for {topic}"),
    "any": ("★ Jede markierte Wahl passt zu {topic}", "★ Jede markierte Wahl passt zu {topic}",
            "★ Every marked pick fits {topic}"),
    "free_pick": ("Für {topic} ist die Wahl egal.", "Für {topic} ist die Wahl egal.",
                  "The pick does not matter for {topic}."),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def points_label(count, language):
    if language == "en":
        return f"{count} point" + ("" if count == 1 else "s")
    return f"{count} " + ("Punkt" if count == 1 else "Punkte")


def node_status(tree, allocation, ident, language):
    if ident in tree.start_ids:
        return text("start", language)
    if ident in allocation.nodes:
        return text("allocated", language)
    steps = tree.path(allocation.nodes, ident) or ()
    return text("free", language, points=f"+{points_label(len(steps), language)}")


def recommendation(tree, ident, goal):
    """The options of a choice node that serve a goal best, marked ★; () without a goal."""
    return fitting_options(tree, ident, goal) if goal is not None else ()


@dataclass(frozen=True)
class AtlasCard:
    """A node's tooltip in the look of the game's cards: framed name, the values in blue, conditions below."""
    kind: str
    title: str
    subtitle: str
    icon: str
    description: str
    lines: tuple  # (text, role) with the roles of CARD_COLORS
    notes: tuple

    def build_card(self, parent, px, family=None):
        width = px(CARD_WIDTH)
        holder = tk.Frame(parent, bg=CARD["window"])
        holder.columnconfigure(0, weight=1)
        game = game_family(holder)
        fontin = fontin_installed(holder)
        plain = family or "TkDefaultFont"

        def face(size):
            return (game, -px(size + 5)) if fontin else (plain, size)

        title_font = (game, -px(17)) if game else (plain, 12, "bold")
        base_font = (game, -px(13)) if game else (plain, 9)
        header = ItemHeader(holder, self.kind, self.title, self.subtitle, px=px, title_font=title_font,
                            base_font=base_font)
        header.configure(width=width)
        header.grid(row=0, column=0, sticky="ew")
        body = tk.Frame(holder, bg=CARD["window"], padx=px(12), pady=px(6))
        body.grid(row=1, column=0, sticky="ew")
        holder.labels = []
        holder.icon = build_icon(holder, self.icon, px(40), circle=True) if self.icon else None
        if holder.icon:
            tk.Label(body, image=holder.icon, bg=CARD["window"], bd=0).pack(pady=(px(1), px(4)))

        def line(value, role):
            if len(money_parts(value)) > 1:
                # A price with its currency's picture, never its word (poe2_money; Fabi, 22.12.2026), centred.
                label = money_text(body, value, fg=CARD_COLORS[role], bg=CARD["window"], font=face(10),
                                   wraplength=width - px(24))
                label.pack(pady=(0, px(1)))
            else:
                label = tk.Label(body, text=value, fg=CARD_COLORS[role], bg=CARD["window"], font=face(10), bd=0,
                                 justify="center", anchor="center", wraplength=width - px(24))
                label.pack(fill="x", pady=(0, px(1)))
            holder.labels.append(label)

        if self.description:
            line(self.description, "description")
        for index, (value, role) in enumerate(self.lines):
            if index == 0 and self.description:
                separator(body, px).pack(fill="x", pady=(px(2), px(2)))
            line(value, role)
        for index, (value, role) in enumerate(self.notes):
            if index == 0 and (self.description or self.lines):
                separator(body, px).pack(fill="x", pady=(px(3), px(2)))
            line(value, role)
        return holder

    @property
    def summary(self):
        """The card as plain lines, for a tooltip without the card."""
        return "\n".join([self.description] * bool(self.description) + [value for value, _ in self.lines]
                         + [value for value, _ in self.notes])


def node_card(tree, ident, language, allocation, goal=None):
    """The game card of a node with the options of a choice node: the pick in bright blue, the advice marked ★."""
    node = tree.nodes[ident]
    kind = "start" if ident in tree.start_ids else node["kind"]
    game = game_language(language)
    icon = f"atlas/tree/{node['icon']}" if "icon" in node else ""
    stats = list(node.get("stats", {}).get(game) or node.get("stats", {}).get("en", ()))
    subtitle = text("start", language) if kind == "start" else tree.tree_name(node["tree"], language)
    description, lines, notes = "", [], []
    if options := node.get("choices"):
        description = " ".join(stats)
        picked = allocation.choices.get(ident)
        advised = recommendation(tree, ident, goal)
        for entry in options:
            option = entry["id"]
            star = " ★" if option in advised else ""
            role = "picked" if option == picked else "recommended" if star else "other"
            lines.append((f"{'◆' if option == picked else '◇'} {tree.option_text(ident, option, language)}{star}",
                          role))
        if goal is not None:
            topic = display_label(goal.topics, language)
            notes.append((text("any" if len(advised) > 1 else "recommended", language, topic=topic) if advised
                          else text("free_pick", language, topic=topic), "advice"))
        if ident in allocation.nodes and picked is None:
            notes.append((text("open", language), "danger"))
    elif kind != "start":
        lines = [(value, "mod") for value in stats]
    notes += [(value, "requires") for value in tree.conditions(ident, language)]
    notes.append((node_status(tree, allocation, ident, language), "status"))
    return AtlasCard(CARD_KINDS.get(kind, "normal"), tree.name(ident, language), subtitle, icon, description,
                     tuple(lines), tuple(notes))


def waiting_choices(allocation, goal, members):
    """The choice nodes among members that are taken but do nothing yet, as the view marks them with "?"."""
    advice = {item.node: item.status for item in advise(allocation, goal)} if goal is not None else {}
    nodes = allocation.tree.nodes
    return [ident for ident in members if ident in allocation.nodes and nodes[ident].get("choices") and
            advice.get(ident, "ok" if allocation.choices.get(ident) else "open") == "open"]


@dataclass(frozen=True)
class SignText:
    """What a sign says about a node of the farm. choice: it names the picked option, not the node."""
    node: str
    text: str
    choice: bool = False


def sign_lines(text, limit, measure):
    """A sign's words in as few lines as the limit needs, the lines about equally long."""
    words = text.split()
    best = (text,)
    width = measure(text)
    for count in range(2, min(3, len(words)) + 1):
        if width <= limit:
            break
        for cuts in combinations(range(1, len(words)), count - 1):
            ends = (0, *cuts, len(words))
            lines = tuple(" ".join(words[first:last]) for first, last in zip(ends, ends[1:]))
            if any(line[0] in "%·–" for line in lines):
                continue  # "+25 %" stays in one piece
            wide = max(map(measure, lines))
            if wide < width:
                best, width = lines, wide
    return best


class NodeSizes:
    """How large the nodes of a tree are drawn, without a canvas: the overview, the planner and the search for the
    signs' places (poe2_atlas_signs) use the same."""

    def __init__(self, tree, px):
        self.tree, self.px = tree, px
        self.neighbours = {}

    def kind(self, ident):
        return "start" if ident in self.tree.start_ids else self.tree.nodes[ident]["kind"]

    def neighbour(self, ident):
        """The closest other node of the same sub-tree and its distance in tree units."""
        subtree = self.tree.tree_of(ident)
        if subtree not in self.neighbours:
            nodes = self.tree.nodes
            members = list(self.tree.members(subtree))
            closest = {}
            for one in members:
                point = nodes[one]["x"], nodes[one]["y"]
                closest[one] = min(((math.dist(point, (nodes[other]["x"], nodes[other]["y"])), other)
                                    for other in members if other != one), default=(0, None))[::-1]
            self.neighbours[subtree] = closest
        return self.neighbours[subtree][ident]

    def wanted_radius(self, kind, scale):
        world = WORLD_RADIUS.get(kind, WORLD_RADIUS["small"])
        return min(max(world * scale, self.px(MIN_RADIUS.get(kind, MIN_RADIUS["small"]))), self.px(world * .45))

    def radius(self, ident, scale):
        """A node's picture radius: its kind's size, at least the smallest one can tell, apart from its neighbour."""
        own = self.wanted_radius(self.kind(ident), scale)
        other, distance = self.neighbour(ident)
        if other is None:
            return own
        theirs = self.wanted_radius(self.kind(other), scale)
        return min(own, GAP_SHARE * distance * scale * own / (own + theirs))

    def shape(self, subtree):
        """The sub-tree as poe2_atlas_signs wants it."""
        nodes = self.tree.nodes
        members = self.tree.members(subtree)
        return TreeShape((id(self.tree), subtree), {ident: (nodes[ident]["x"], nodes[ident]["y"]) for ident in members},
                         self.tree.edges(subtree),
                         {ident: len(nodes[ident]["choices"]) for ident in members if nodes[ident].get("choices")},
                         self.radius)


class CardTip:
    """The planner's own tooltip window with a node's game card next to the pointer."""

    def __init__(self, master, px, family=None):
        self.master, self.px, self.family = master, px, family
        self.window = None
        self.shown = None

    def show(self, key, card, x_root, y_root):
        if self.window is None or not self.window.winfo_exists():
            self.window = tk.Toplevel(self.master)
            self.window.withdraw()
            self.window.overrideredirect(True)
            self.window.attributes("-topmost", True)
            self.window.configure(bg=CARD["border"], padx=1, pady=1)
            self.window.card = None
        window = self.window
        if self.shown != key:
            if window.card is not None:
                window.card.destroy()
            window.card = card.build_card(window, self.px, self.family)
            window.card.pack(fill="both", expand=True)
            self.shown = key
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        right, bottom = window.winfo_screenwidth(), window.winfo_screenheight()
        x_root, y_root = int(x_root), int(y_root)
        x, y = x_root + self.px(18), y_root + self.px(18)
        if x + width > right:
            x = max(0, x_root - self.px(18) - width)
        if y + height > bottom:
            y = max(0, y_root - self.px(12) - height)
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        window.lift()

    def hide(self):
        self.shown = None
        if self.window is not None and self.window.winfo_exists():
            self.window.withdraw()


class AtlasTreeView:
    """One canvas with a sub-tree of the Atlas. mode "overview" fits it whole, "planner" zooms and pans.

    on_change(kind) runs after the view changed the allocation ("node", "option") or the selection ("select").
    """

    def __init__(self, parent, state, *, mode, px, language, tone, danger, font, on_change, hide_tips=None,
                 edge="#3a3a3a", surface=TREE_SURFACE, subtree=None):
        self.state = state
        self.tree = state.tree
        self.mode = mode
        self.own_subtree = subtree  # the planner's two trees keep to theirs; None: the one the state shows
        self.own = False  # the own tree instead of what the sub-tree plans for (the HUD's "Eigene Planung")
        self.fixed = False  # a plan one only looks at: a click selects a node and picks options, it sets no points
        self.px = px
        self.language = language
        self.tone, self.danger = tone, danger
        self.font = font
        self.on_change = on_change
        self.hide_tips = hide_tips
        self.goal = None  # the goal the advice and the ★ follow
        # Beside the points in the tree's head: the planner's verdict of the shown tree, [(label, colour or "")].
        self.header_chips = ()
        # At the right of the tree's head: a chip one can click, (label, colour or "", command) or None; the planner's
        # choices of the shown tree (Fabi, 22.12.2026: "die 2/2 choices wandern noch in den Atlas Tree Fenster").
        self.header_link = None
        self.header_hit = None  # its box in the canvas' window coordinates
        self.header_paint = None
        # The planner's trees: the nodes set in the game already, None while the tree is no plan; the node to set next
        # with its number; no name in the corner; no red marks once the player ticked the tree off.
        self.progress = None
        self.next_node = None
        self.bare = False
        self.marks = True
        self.numbers = ()  # [(node, number)]: the farm's important nodes as the HUD's Farm numbers them
        # The signs [SignText] beside the farm's nodes, and where they stand: [(box, node)] in window coordinates.
        self.signs, self.sign_size, self.sign_hits = (), 12, []
        self.sign_points = 12  # what they are written in: less than sign_size where one would find no place
        self.size = None  # the planner's page says how large the canvas is before Tk does
        self.on_menu = None  # on_menu(node): the planner's own menu of a choice node, instead of the drawn one
        self.pick = SIGN_FILL[True]  # what a sign of a picked option stands on: the planner's theme names its own
        self.guard = None  # guard() is False while a click must not change the tree (a farm only looked at)
        self.focus = None  # a node ringed in light grey, such as the pick of the mastery window
        self.framing = None  # framing(width, height) sets zoom and centre before every drawing
        # The overview after the player zoomed or moved it: no framing until fit() or a new page.
        self.user_view = False
        self.on_view = None  # on_view() after the player zoomed, moved or fitted the overview
        self.zoom = 1.0
        self.center = None
        self.scale = 1.0
        self.offset = (0, 0)  # a tree point stands at x * scale + offset, plus the shift while one drags
        self.shift = (0, 0)
        self.hits = {}
        self.images = []
        self.zooming = False  # while the wheel turns: quick pictures, the exact ones after ZOOM_SETTLE_MS
        self.settle_job = None
        self.gesture = None
        self.redraw_job = None
        self.popup = None
        self.popup_rows = []
        self.popup_box = None
        self.advice = {}
        self.sizes = NodeSizes(state.tree, px)
        self.canvas = tk.Canvas(parent, bg=surface, width=1, height=px(OVERVIEW_HEIGHT[0]), bd=0,
                                highlightthickness=1 if edge else 0)
        if edge:
            self.canvas.configure(highlightbackground=edge, highlightcolor=tone)
        canvas = self.canvas
        canvas.bind("<Configure>", self.draw)
        canvas.bind("<Motion>", lambda e: self._cursor(e.x, e.y), add="+")
        canvas.overlay_pointer = self._pointer
        # The HUD hands wheel turns over a registered view to overlay_wheel; the planner window binds its own.
        canvas.overlay_wheel = self.wheel
        for event, phase in (("<ButtonPress-1>", "press"), ("<B1-Motion>", "motion"),
                             ("<ButtonRelease-1>", "release")):
            canvas.bind(event, lambda e, phase=phase: self._pointer(phase, e))
        if mode == "planner":
            canvas.bind("<MouseWheel>", lambda e: self.wheel(e.delta, e.x_root, e.y_root))
            canvas.bind("<Button-4>", lambda e: self.wheel(120, e.x_root, e.y_root))
            canvas.bind("<Button-5>", lambda e: self.wheel(-120, e.x_root, e.y_root))

    @property
    def subtree(self):
        return self.own_subtree or self.state.subtree

    @property
    def allocation(self):
        return self.state.own_allocation(self.subtree) if self.own else self.state.allocation_of(self.subtree)

    # Geometry ---------------------------------------------------------------------------------------------------
    def bounds(self, subtree=None):
        nodes = self.tree.nodes
        members = self.tree.members(subtree or self.subtree)
        xs, ys = [nodes[ident]["x"] for ident in members], [nodes[ident]["y"] for ident in members]
        return min(xs), min(ys), max(xs), max(ys)

    def margin(self):
        return self.px(26)

    def preferred_height(self, width, limit=None):
        """The overview's height at a width: the whole sub-tree at the width's scale, within OVERVIEW_HEIGHT."""
        left, top, right, bottom = self.bounds()
        margin = self.margin()
        wanted = (width - margin) * (bottom - top) / max(400, right - left) + margin
        highest = self.px(OVERVIEW_HEIGHT[1]) if limit is None else min(self.px(OVERVIEW_HEIGHT[1]), limit)
        return round(max(self.px(OVERVIEW_HEIGHT[0]), min(highest, wanted)))

    def radius(self, ident, scale):
        return self.sizes.radius(ident, scale)

    # View changes -----------------------------------------------------------------------------------------------
    def overview(self):
        self.zoom, self.center = 1.0, None
        self.popup = None
        self.draw()
        if self.on_view:
            self.on_view()

    def scale_by(self, factor):
        self.hold_view()
        self.zoom = min(MAX_ZOOM, max(MIN_ZOOM, self.zoom * factor))
        if self.mode == "planner" and self.zoom <= 1:
            self.overview()
            return
        self.draw()
        if self.on_view:
            self.on_view()

    def hold_view(self):
        """The planner's whole tree has no centre of its own (its signs decide where it stands) until the player zooms
        or moves it."""
        if self.center is None and self.mode == "planner":
            width, height = self.room()
            self.center = (width / 2 - self.offset[0]) / self.scale, (height / 2 - self.offset[1]) / self.scale

    def room(self):
        return self.size or (self.canvas.winfo_width(), self.canvas.winfo_height())

    def fit_to(self, width, height):
        """The planner's page places the canvas: its size counts at once, before Tk has laid it out."""
        self.size = round(width), round(height)

    def fit(self):
        """The overview framed again by its page, as before the player zoomed or moved it."""
        self.user_view = False
        self.draw()
        if self.on_view:
            self.on_view()

    def _moved_by_player(self):
        if self.mode == "overview" and not self.user_view:
            self.user_view = True
            if self.on_view:
                self.on_view()

    def wheel(self, delta, x_root, y_root):
        """Zoom by the wheel so that the point under the pointer stays in place. False when the overview is already
        as small as it gets: then the wheel scrolls the reader instead."""
        canvas = self.canvas
        # The overview zooms out a little past the whole sub-tree (Fabi, 18.12.2026: "weiter rauszoombar").
        lowest = OVERVIEW_LOWEST if self.mode == "overview" else MIN_ZOOM
        zoom = min(MAX_ZOOM, max(lowest, self.zoom * WHEEL_ZOOM ** (delta / 120)))
        if zoom == self.zoom or not canvas.winfo_ismapped():
            return False if self.mode == "overview" and delta < 0 else None
        if self.mode == "planner" and zoom <= 1:
            if self.center is not None:
                self.overview()
            return None
        self._moved_by_player()
        self.hold_view()
        if self.center is not None:
            x = x_root - canvas.winfo_rootx() - canvas.winfo_width() / 2
            y = y_root - canvas.winfo_rooty() - canvas.winfo_height() / 2
            keep = 1 - self.zoom / zoom
            cx, cy = self.center
            self.center = cx + x / self.scale * keep, cy + y / self.scale * keep
            self.scale *= zoom / self.zoom
        self.zoom = zoom
        if self.hide_tips:
            self.hide_tips()
        if self.on_view and self.mode == "planner":
            self.on_view()
        self.zooming = True
        if self.settle_job is not None:
            canvas.after_cancel(self.settle_job)
        self.settle_job = canvas.after(ZOOM_SETTLE_MS, self._zoom_settled)
        if self.redraw_job is None:
            self.redraw_job = canvas.after_idle(self.draw)

    def _zoom_settled(self):
        self.settle_job = None
        self.zooming = False
        if self.canvas.winfo_exists():
            self.draw()

    def open_popup(self, ident):
        choice = bool(self.tree.nodes.get(ident, {}).get("choices"))
        self.popup = ident if choice and self.on_menu is None else None
        self.state.selected = ident
        self.draw()
        if choice and self.on_menu is not None:
            self.on_menu(ident)

    def _header_link(self, width, beside):
        """The chip at the right of the tree's head while it fits beside the name (beside: its right edge); returns
        its left edge, else the canvas' right edge."""
        from poe2_atlas_looks import Painter, mix_color

        canvas, px = self.canvas, self.px
        self.header_hit, self.header_paint = None, None
        if not self.header_link:
            return width - px(2)
        label, color, _command = self.header_link
        font = self.font(9, "bold")
        item = canvas.create_text(0, 0, text=label, anchor="nw", font=font, fill=color or "#f0ede7",
                                  tags=("fixed", "headlink"))
        x0, y0, x1, y1 = canvas.bbox(item)
        height = y1 - y0 + px(6)
        right = width - px(8)
        left = right - (x1 - x0) - px(20)
        if left < beside + px(12):
            canvas.delete(item)
            return width - px(2)
        ground = canvas.cget("bg")
        fill = mix_color(ground, color, .17) if color else mix_color(ground, "#ffffff", .1)
        self.header_paint = Painter(canvas)
        self.header_paint.box(left, px(5), right, px(5) + height, height // 2, fill, over=ground,
                              tags=("fixed", "headlink"))
        canvas.coords(item, left + px(10), px(5) + px(3))
        canvas.tag_raise(item)
        self.header_hit = (left, px(5), right, px(5) + height)
        return left

    # Pointer ----------------------------------------------------------------------------------------------------
    def nearest(self, x, y):
        reach = self.px(4)
        candidates = self.canvas.find_overlapping(x - reach, y - reach, x + reach, y + reach)
        shift_x, shift_y = self.shift
        return min((self.hits[item] for item in candidates if item in self.hits),
                   key=lambda hit: (hit[1] + shift_x - x) ** 2 + (hit[2] + shift_y - y) ** 2, default=(None,))[0]

    def in_popup(self, x, y):
        box = self.popup_box
        return box is not None and box[0] <= x <= box[2] and box[1] <= y <= box[3]

    def card(self, ident):
        return node_card(self.tree, ident, self.language, self.allocation, self.goal)

    def sign_at(self, x, y):
        """The node whose sign stands at a canvas point, or None."""
        x, y = x - self.shift[0], y - self.shift[1]
        return next((ident for (x0, y0, x1, y1), ident in self.sign_hits if x0 <= x <= x1 and y0 <= y <= y1), None)

    def hover(self, x, y):
        """(ident, tooltip entry) for the node under a canvas point; the entry carries the game card."""
        if self.gesture is not None or self.in_popup(x, y) or not (ident := self.nearest(x, y)):
            return None
        card = self.card(ident)
        return ident, (card.title, card.summary, None, card.icon, card)

    def _pointer(self, phase, event):
        canvas = self.canvas
        x, y = event.x_root - canvas.winfo_rootx(), event.y_root - canvas.winfo_rooty()
        if phase == "press":
            self.gesture = (x, y, x, y, False)
            if self.hide_tips:
                self.hide_tips()
            return
        if self.gesture is None:
            return
        x0, y0, last_x, last_y, dragged = self.gesture
        if not dragged and max(abs(x - x0), abs(y - y0)) >= self.px(3):
            canvas.configure(cursor="fleur")
            self._moved_by_player()
            if self.mode == "planner":
                self.hold_view()
                if self.on_view:
                    self.on_view()
        dragged = dragged or max(abs(x - x0), abs(y - y0)) >= self.px(3)
        if dragged and self.center is not None:
            dx, dy = x - last_x, y - last_y
            cx, cy = self.center
            self.center = cx - dx / self.scale, cy - dy / self.scale
            canvas.move("all", dx, dy)
            # The sub-tree's name and points stay in the corner.
            canvas.move("fixed", -dx, -dy)
            self.shift = self.shift[0] + dx, self.shift[1] + dy
            if self.popup_box is not None:
                left, top, right, bottom = self.popup_box
                self.popup_box = left + dx, top + dy, right + dx, bottom + dy
                self.popup_rows = [(a + dx, b + dy, c + dx, d + dy, action)
                                   for a, b, c, d, action in self.popup_rows]
        self.gesture = (x0, y0, x, y, dragged)
        if phase == "release":
            self.gesture = None
            if not dragged:
                self.click(x, y)
            if canvas.winfo_exists():
                self._cursor(x, y)

    def _cursor(self, x, y):
        """The normal arrow; a hand where a click does something (a node, a row of the open menu)."""
        if self.gesture is not None and self.gesture[4]:
            return
        if self.header_link and self.on_header_link(x, y):
            cursor = "hand2"
        elif self.popup is not None and any(row[0] <= x <= row[2] and row[1] <= y <= row[3] for row in self.popup_rows):
            cursor = "hand2"
        elif self.in_popup(x, y):
            cursor = ""
        else:
            cursor = "hand2" if self.sign_at(x, y) or self.nearest(x, y) else ""
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def on_header_link(self, x, y):
        box = self.header_hit
        return box is not None and box[0] <= x <= box[2] and box[1] <= y <= box[3]

    def click(self, x, y):
        """A click at a canvas point: the chip in the head, a row of the open menu, a node, or beside the menu to
        close it."""
        state = self.state
        allocation = self.allocation
        if self.header_link and self.on_header_link(x, y):
            self.header_link[2]()
            return
        if self.popup is not None:
            row = next((row[4] for row in self.popup_rows if row[0] <= x <= row[2] and row[1] <= y <= row[3]), None)
            if row is None and self.in_popup(x, y):
                return
            ident, self.popup = self.popup, None
            if row is None:
                self.draw()
                return
            if row[0] == "option":
                state.pick(allocation, ident, row[1])
                self.on_change("option")
            else:
                allocation.deallocate(ident)
                self.on_change("node")
            return
        # A sign answers like its node, but it never takes a point away.
        sign = self.sign_at(x, y)
        ident = sign or self.nearest(x, y)
        if not ident or self.guard is not None and not self.guard():
            return
        if self.own_subtree and state.subtree != self.own_subtree:
            state.choose_subtree(self.own_subtree)
        state.selected = ident
        if sign and ident in allocation.nodes and not self.tree.nodes[ident].get("choices"):
            self.on_change("select")
            return
        if ident in self.tree.start_ids or self.fixed and ident not in allocation.nodes:
            self.on_change("select")
        elif self.tree.nodes[ident].get("choices"):
            # A choice node opens its menu; it is allocated first, with the way to it.
            self.popup = ident if self.on_menu is None else None
            if ident not in allocation.nodes:
                allocation.allocate(ident)
                self.on_change("node")
            else:
                self.on_change("select")
            if self.on_menu is not None:
                self.on_menu(ident)
        elif self.fixed:
            self.on_change("select")
        else:
            allocation.toggle(ident)
            self.on_change("node")

    # Drawing ----------------------------------------------------------------------------------------------------
    def _node_images(self):
        root = self.canvas._root()
        cache = root.__dict__.get("_atlas_node_images")
        if cache is None:
            cache = root._atlas_node_images = OrderedDict()
            root._atlas_node_sizes = {}
        return cache, root._atlas_node_sizes

    def _node_image(self, radius, icon_ref, shade, frame_ref):
        """Disc, round icon and frame in one picture, as in the Build guide's passive tree. While the wheel turns, the
        closest picture already made, or None for a plain disc: making a new size costs far more than drawing."""
        diameter = next((step for step in NODE_SIZES if step >= 2 * radius * .94), NODE_SIZES[-1])
        cache, sizes = self._node_images()
        art = icon_ref, shade, frame_ref
        key = diameter, *art
        if key not in cache and self.zooming:
            # free_unused_pictures may have let go of a size made earlier.
            made = [size for size in sizes.get(art, ())
                    if QUICK_SHARE[0] <= size / diameter <= QUICK_SHARE[1] and (size, *art) in cache]
            if not made:
                return None
            key = min(made, key=lambda size: abs(size - diameter)), *art
        if key not in cache:
            outer = round(diameter * 1.27)
            disc_key = diameter, "disc"
            if disc_key not in cache:
                cache[disc_key] = disc_icon(self.canvas, diameter, NODE_FILL)
            layers = (cache[disc_key],
                      build_icon(self.canvas, icon_ref, round(diameter * .96), shade=shade, circle=True, limit=outer)
                      if icon_ref else None,
                      build_icon(self.canvas, frame_ref, outer, limit=outer))
            image = tk.PhotoImage(master=self.canvas._root(), width=outer, height=outer)
            for layer in layers:
                if layer is not None:
                    offset = (outer - layer.width()) // 2
                    image.tk.call(image, "copy", layer, "-to", offset, offset, "-compositingrule", "overlay")
            cache[key] = image
            sizes.setdefault(art, set()).add(diameter)
            while len(cache) > NODE_IMAGE_LIMIT:
                (old, *old_art), _ = cache.popitem(last=False)
                if len(old_art) == 3:
                    sizes.get(tuple(old_art), set()).discard(old)
        cache.move_to_end(key)
        return cache[key]

    def _choice_marks(self, ident, x, y, radius, allocated):
        """A dot per option under a choice node, the pick light; a badge when the pick differs from the advice."""
        canvas, px = self.canvas, self.px
        options = [entry["id"] for entry in self.tree.nodes[ident]["choices"]]
        picked = self.allocation.choices.get(ident)
        advice = self.advice.get(ident)
        dot = max(px(2), round(radius * .2))
        step = dot * 2 + px(3)
        top = y + radius * 1.12 + px(2)
        left = x - step * (len(options) - 1) / 2
        for index, option in enumerate(options):
            cx = left + index * step
            fill = PICKED_DOT if option == picked else OPEN_DOT
            outline = PICKED_DOT if advice is not None and option in advice.accept else DOT_EDGE
            canvas.create_oval(cx - dot, top - dot, cx + dot, top + dot, fill=fill, outline=outline,
                               width=1 if fill == PICKED_DOT else max(1, px(1)))
        if not allocated or not self.marks:
            return
        status = advice.status if advice is not None else ("open" if picked is None else "ok")
        if status == "open":
            # Allocated without a pick: the node does nothing yet.
            ring = radius * 1.3
            canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline=self.danger, width=px(2), dash=(4, 3))
        if status in ("open", "change"):
            size = max(px(7), round(radius * .42))
            bx, by = x + radius * .82, y - radius * .82
            canvas.create_oval(bx - size, by - size, bx + size, by + size, fill=self.danger, outline="#1a120c",
                               width=1)
            canvas.create_text(bx, by, text="?" if status == "open" else "!", fill="#ffffff",
                               font=self.font(max(7, round(size / px(1) * .95)), "bold"))

    def _popup(self, ident, x, y, radius, width, height):
        """The menu at a choice node: its options, the advice marked ★, and Remove."""
        canvas, px, tree, language = self.canvas, self.px, self.tree, self.language
        allocation = self.allocation
        picked = allocation.choices.get(ident)
        advised = recommendation(tree, ident, self.goal)
        inner = min(px(290), width - px(28))
        pad = px(7)
        rows = [("title", tree.name(ident, language), None)]
        for entry in tree.nodes[ident]["choices"]:
            option = entry["id"]
            label = f"{'◆' if option == picked else '◇'} {tree.option_text(ident, option, language)}"
            rows.append(("option", label + (" ★" if option in advised else ""), option))
        if ident in allocation.nodes and not self.fixed:
            rows.append(("drop", f"✕ {text('drop', language)}", None))
        items, heights = [], []
        for kind, value, _ in rows:
            colour = (self.tone if kind == "title" else PICKED_DOT if kind == "option" and value.startswith("◆")
                      else "#d9cfb8" if kind == "option" else "#c7a28f")
            item = canvas.create_text(0, 0, text=value, anchor="nw", width=inner, fill=colour,
                                      font=self.font(9, "bold" if kind == "title" else "normal"), tags=("popup",))
            box = canvas.bbox(item)
            items.append(item)
            heights.append(box[3] - box[1])
        total = sum(heights) + pad * (len(rows) + 1)
        box_width = inner + 2 * pad
        left = x + radius * 1.2 + px(6)
        if left + box_width > width - px(4):
            left = x - radius * 1.2 - px(6) - box_width
        left = max(px(4), min(left, width - px(4) - box_width))
        top = max(px(4), min(y - total / 2, height - px(4) - total))
        frame = canvas.create_rectangle(left, top, left + box_width, top + total, fill=POPUP_FILL,
                                        outline=POPUP_EDGE, width=px(1), tags=("popup",))
        canvas.tag_lower(frame, items[0])
        self.popup_box = (left, top, left + box_width, top + total)
        self.popup_rows = []
        row_top = top + pad
        for item, (kind, value, option), row_height in zip(items, rows, heights):
            canvas.coords(item, left + pad, row_top)
            if kind != "title":
                bounds = (left + px(2), row_top - pad / 2, left + box_width - px(2), row_top + row_height + pad / 2)
                if kind == "option" and option == picked:
                    shade = canvas.create_rectangle(*bounds, fill=POPUP_PICKED, outline="", tags=("popup",))
                    canvas.tag_lower(shade, item)
                    canvas.tag_raise(shade, frame)
                self.popup_rows.append((*bounds, ("option", option) if kind == "option" else ("drop",)))
            else:
                rule = row_top + row_height + pad / 2
                canvas.create_line(left + pad, rule, left + box_width - pad, rule, fill=POPUP_EDGE, tags=("popup",))
            row_top += row_height + pad

    def _halo(self, x, y, radius):
        """The soft light around the node to set next."""
        from poe2_atlas_looks import SAND, Painter, mix_color

        paint, ground = Painter(self.canvas), self.canvas.cget("bg")
        for share, strength in ((2.5, .08), (2.15, .2), (1.85, .42), (1.6, .75)):
            paint.disc(x, y, 2 * radius * share, mix_color(ground, SAND, strength), over=ground, tags=("halo",))
        paint.disc(x, y, 2 * radius * 1.3, ground, over=ground, tags=("halo",))
        self.images.extend(paint.keep)

    def _next_number(self, places, scale, signs=()):
        """The number of the node to set next, on its halo; at the first corner no sign covers."""
        from poe2_atlas_looks import SAND, SAND_TEXT, Painter

        px, paint = self.px, Painter(self.canvas)
        ident, number = self.next_node
        x, y = places[ident]
        radius = self.radius(ident, scale) * 1.55
        size = max(px(22), min(px(38), radius))
        corners = [(x + across * radius * .8, y + down * radius * .8)
                   for down, across in ((1, 1), (1, -1), (-1, 1), (-1, -1))]
        x, y = next(((x, y) for x, y in corners if not any(
            x0 < x + size / 2 and x - size / 2 < x1 and y0 < y + size / 2 and y - size / 2 < y1
            for x0, y0, x1, y1 in (place.box for place in signs))), corners[0])
        paint.disc(x, y, size, SAND, over=self.canvas.cget("bg"), tags=("next",))
        self.canvas.create_text(round(x), round(y), text=str(number), fill=SAND_TEXT,
                                font=self.font(11 if size >= px(32) else 9, "bold"), tags=("next",))
        self.images.extend(paint.keep)

    def _farm_numbers(self, places, scale):
        """The farm's numbers at the upper left of their nodes; the "?" of an open choice has the other corner."""
        found = [(ident, number) for ident, number in self.numbers if ident in places]
        if not found:
            return
        from poe2_atlas_looks import Painter
        from poe2_farm_steps import NUMBER, NUMBER_TEXT

        paint, size = Painter(self.canvas), self.px(21)
        for ident, number in found:
            (x, y), radius = places[ident], self.radius(ident, scale)
            x, y, tags = x - radius * .9, y - radius * .9, ("farm-number", f"number:{ident}")
            paint.disc(x, y, size, NUMBER, over=self.canvas.cget("bg"), tags=tags)
            self.canvas.create_text(round(x), round(y), text=str(number), fill=NUMBER_TEXT, font=self.font(9, "bold"),
                                    tags=tags)
        self.images.extend(paint.keep)

    # The signs --------------------------------------------------------------------------------------------------
    def _sign_boxes(self, limit, points):
        """The signs with their words in lines no wider than the limit, in letters of that many points."""
        from poe2_atlas_looks import measure

        unit, font = self.px(100) / 100, self.font(points, "bold")
        letter = points * 4 / 3 * unit
        boxes = []
        for sign in self.signs:
            lines = sign_lines(sign.text, limit * unit, lambda words: measure(self.canvas, font, words))
            width = max(measure(self.canvas, font, line) for line in lines) + 40 * unit
            boxes.append(Sign(sign.node, lines, round(width),
                              round(letter * (1.85 if len(lines) == 1 else .72 + 1.22 * len(lines))), sign.choice))
        return tuple(boxes)

    def arranged(self, width, height):
        """The planner's whole tree with its signs (poe2_atlas_signs.arrange), and the signs as they stand there."""
        shape, layout, narrow, self.sign_points = whole(self.arranging(width, height))
        return shape, layout, narrow

    def arranging(self, width, height):
        """The search for arranged in steps, for a size the tree may get next too: shape, Layout, signs, their letters."""
        unit, shape = self.px(100) / 100, self.sizes.shape(self.subtree)
        best = None
        # Smaller letters only where a sign finds no place at all or the lines wind around the tree, the smallest ones
        # for a sign without a place alone.
        for less in range(4):
            every = best is not None and len(best[0].places) == len(self.signs)
            if every and (less == 3 or best[0].score < CROWDED):
                break
            points = self.sign_size - less
            signs, narrow = (self._sign_boxes(limit, points) for limit in SIGN_WIDTHS)
            layout = yield from arranging(shape, signs, width, height, unit, narrow, less > 1)
            if best is None or layout.score + 40 * less < best[0].score:
                best = layout, narrow, points
        return shape, *best

    def _draw_signs(self, layout):
        from poe2_atlas_looks import TEXT_LIGHT, Painter, mix_color

        canvas, px = self.canvas, self.px
        paint, font = Painter(canvas), self.font(self.sign_points, "bold")
        letter = self.sign_points * 4 / 3 * px(100) / 100
        for place in layout.places:
            x0, y0, x1, y1 = place.box
            sign, mark, tags = place.sign, px(20), ("sign", f"sign:{place.sign.node}")
            fill, disc = SIGN_FILL[sign.choice], SIGN_MARK[sign.choice]
            if sign.choice and self.pick != fill:
                fill, disc = self.pick, mix_color(self.pick, "#ffffff", .15)
            paint.box(x0, y0, x1, y1, letter * .7, fill, over=canvas.cget("bg"), tags=tags)
            middle, center = (y0 + y1) / 2, (x0 + px(9) + x1 - mark - px(11)) / 2
            for index, line in enumerate(sign.lines):
                canvas.create_text(round(center), round(middle + (index - (len(sign.lines) - 1) / 2) * letter * 1.22),
                                   text=line, font=font, fill=TEXT_LIGHT, tags=tags)
            at = x1 - mark / 2 - px(7)
            paint.disc(at, middle, mark, disc, over=fill, tags=tags)
            canvas.create_text(round(at), round(middle), text="i", fill="#dfe2e6", tags=tags,
                               font=("Georgia", 9, "bold italic"))
            self.sign_hits.append((place.box, sign.node))
        self.images.extend(paint.keep)

    def draw(self, event=None):
        if self.redraw_job is not None:
            self.canvas.after_cancel(self.redraw_job)
            self.redraw_job = None
        canvas, state, tree, px = self.canvas, self.state, self.tree, self.px
        if event is not None and self.size is not None:
            return  # the page has drawn it at the size it gave it
        width, height = self.room()
        if width <= 1 or height <= 1:
            return
        self.shift = (0, 0)
        if self.framing is not None and not self.user_view:
            self.framing(width, height)
        subtree = self.subtree
        members = tree.members(subtree)
        nodes = tree.nodes
        layout = None
        if self.mode == "planner":
            shape, layout, signs = self.arranged(width, height)
            scale, (offset_x, offset_y) = layout.scale, layout.shift
            if self.center is not None:
                scale *= self.zoom
                offset_x, offset_y = width / 2 - self.center[0] * scale, height / 2 - self.center[1] * scale
                layout = beside(shape, signs, scale, (offset_x, offset_y), width, height, px(100) / 100)
        else:
            bounds = self.bounds()
            if self.center is None:
                self.center = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
            margin = self.margin()
            scale = max(.01, min((width - margin) / max(400, bounds[2] - bounds[0]),
                                 (height - margin) / max(400, bounds[3] - bounds[1]))) * self.zoom
            offset_x, offset_y = width / 2 - self.center[0] * scale, height / 2 - self.center[1] * scale
        self.scale, self.offset = scale, (offset_x, offset_y)
        places = {ident: (nodes[ident]["x"] * scale + offset_x, nodes[ident]["y"] * scale + offset_y)
                  for ident in members}
        allocation = self.allocation
        goal = self.goal
        self.advice = {item.node: item for item in advise(allocation, goal)} if goal is not None else {}
        start = tree.starts[subtree]
        picked = {ident for ident in allocation.nodes if ident in places} | {start}
        near = {other for ident in picked for other in tree.links[ident] if other in places} - picked
        planned = set()
        if self.progress is not None:
            # What is set in the game glows, what the plan still wants keeps its golden frame, the rest steps back.
            planned = picked - set(self.progress) - {start}
            picked, near = picked - planned, planned

        canvas.delete("all")
        self.hits.clear()
        self.images.clear()
        self.sign_hits.clear()
        self.popup_box, self.popup_rows = None, []
        step = px(ARC_STEP) / scale
        routes, plain, wanted = [], [], []
        for first, second in tree.edges(subtree):
            coords = [*places[first]]
            if orbit := tree.curves.get((first, second)):
                for arc_x, arc_y in _arc(orbit, nodes[first], nodes[second], step):
                    coords += (arc_x * scale + offset_x, arc_y * scale + offset_y)
            coords += places[second]
            if first in picked and second in picked:
                routes.append(coords)
            elif planned and first in picked | planned and second in picked | planned:
                wanted.append(coords)
            else:
                plain.append(coords)
        # Links beside the route as plain as the others: the game draws no blue line there (Fabi, 18.12.2026).
        for coords in plain:
            colour, line_width = EDGE_STYLES[0]
            canvas.create_line(*coords, fill=colour if scale > .08 else OUTLINE_EDGE, width=px(line_width),
                               joinstyle="round")
        for coords in wanted:
            canvas.create_line(*coords, fill=PLAN_EDGE, width=px(2.5), joinstyle="round")
        for colour, line_width in ((ROUTE_GLOW, 7), (ROUTE_EDGE, 4), (ROUTE_CORE, 1.5)):
            for coords in routes:
                canvas.create_line(*coords, fill=colour, width=px(line_width), joinstyle="round", capstyle="round",
                                   tags=("route",))
        if self.next_node and self.next_node[0] in places:
            self._halo(*places[self.next_node[0]], self.radius(self.next_node[0], scale))
        for place in layout.places if layout is not None else ():
            if place.path:
                canvas.create_line(*(value for point in place.path for value in point), fill=SIGN_LINE,
                                   width=max(1, px(1.6)), capstyle="round", joinstyle="round", tags=("leader",))
        frames = tree.frames
        for ident in members:
            x, y = places[ident]
            node = nodes[ident]
            kind = "start" if ident == start else node["kind"]
            radius = self.radius(ident, scale)
            if ident == start:
                canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=NODE_FILL,
                                   outline=ATLAS_OUTLINES[2], width=px(2))
                inner = radius * .55
                canvas.create_oval(x - inner, y - inner, x + inner, y + inner, outline="#5d6470")
                self.hits[canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="")] = \
                    (ident, x, y)
                continue
            level = 2 if ident in picked else 1 if ident in near else 0
            frame = frames.get(FRAME_KINDS.get(kind, "Normal"), ())
            image = None
            if radius >= px(4.5) and len(frame) > level:
                icon = f"atlas/tree/{node['icon']}" if "icon" in node else ""
                image = self._node_image(radius, icon, ICON_SHADES[level], f"atlas/tree/{frame[level]}")
            if image is not None:
                self.images.append(image)
                item = canvas.create_image(x, y, image=image)
            else:
                item = canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=NODE_FILL,
                                          outline=ATLAS_OUTLINES[level], width=px(1))
            self.hits[item] = (ident, x, y)
            if node.get("choices"):
                self._choice_marks(ident, x, y, radius, ident in picked or ident in planned)
        self._farm_numbers(places, scale)
        if self.next_node and self.next_node[0] in places:
            self._next_number(places, scale, layout.places if layout is not None else ())
        for ident in getattr(state, "highlight", ()):
            if ident in places:
                x, y = places[ident]
                ring = self.radius(ident, scale) * 1.3
                canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline=HIGHLIGHT, width=px(1.5))
        if (selected := state.selected) in places and selected != self.popup:
            x, y = places[selected]
            ring = self.radius(selected, scale) * 1.45
            canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline=SELECTED_RING, width=px(2),
                               tags=("selected",))
        if self.focus in places and self.focus != self.popup:
            x, y = places[self.focus]
            ring = self.radius(self.focus, scale) * 1.6
            canvas.create_oval(x - ring, y - ring, x + ring, y + ring, outline=FOCUS, width=px(2.5))
        if layout is not None:
            self._draw_signs(layout)
        self.header_hit = None
        if not self.bare:
            self._head(subtree, width)
        if self.popup in places:
            x, y = places[self.popup]
            self._popup(self.popup, x, y, self.radius(self.popup, scale), width, height)
        else:
            self.popup = None

    def _head(self, subtree, width):
        """The sub-tree's name and points in the corner, with the verdict and the choices beside them."""
        canvas, px = self.canvas, self.px
        name = self.tree.tree_name(subtree, self.language)
        spent = self.allocation.spent(subtree)
        title = canvas.create_text(px(10), px(8), anchor="nw", text=f"{name} · {points_label(spent, self.language)}",
                                   fill="#f0ede7", font=self.font(9, "bold"), tags=("fixed",))
        # On a plate of the canvas colour, so nodes behind the corner do not run through the name.
        left, top, right, bottom = canvas.bbox(title)
        limit = self._header_link(width, right) - px(8)
        for label, color in self.header_chips:
            # The verdict beside the points while it fits the canvas, in its colour; the fit quieter.
            dot = canvas.create_text(right + px(6), px(8), anchor="nw", text="·", fill=HEAD_MUTED,
                                     font=self.font(9, "bold"), tags=("fixed",))
            item = canvas.create_text(canvas.bbox(dot)[2] + px(6), px(8), anchor="nw", text=label,
                                      fill=color or HEAD_MUTED, font=self.font(9, "bold" if color else "normal"),
                                      tags=("fixed",))
            if canvas.bbox(item)[2] > limit:
                canvas.delete(dot, item)
                break
            right = canvas.bbox(item)[2]
        plate = canvas.create_rectangle(left - px(5), top - px(2), right + px(5), bottom + px(2),
                                        fill=canvas.cget("bg"), outline="", tags=("fixed",))
        canvas.tag_lower(plate, title)

