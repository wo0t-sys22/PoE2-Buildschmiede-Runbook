"""Modern controls of the Build Import Interface in the colours of the Runbook theme.

Tk draws neither rounded corners nor smooth edges. Every surface here is a small antialiased image, blended into
the ground the widget sits on, that ttk stretches like a nine-slice. Menus and prompts are the interface's own
windows, so nothing falls back to the system's grey dialogs.
"""

import base64
from functools import lru_cache
import math
import struct
import tkinter as tk
import zlib
from tkinter import ttk

from plattform import hide_title_bar
from poe2_overlay_theme_art import mix_color
from poe2_tool_dock import is_docked

SAMPLES = tuple((step + .5) / 4 for step in range(4))
# ttk tiles the centre of a nine-slice image across the widget, one draw call per tile. A one-pixel centre made a
# single redraw thousands of calls and starved Tk's idle loop, so every surface carries a wide centre.
CENTRE = 64
# Rounded corners (top left, top right, bottom right, bottom left) and edged sides (left, top, right, bottom) of
# a segment: alone, or as the start, middle or end of a joined row.
SEGMENTS = {None: ((1, 1, 1, 1), (1, 1, 1, 1)), "start": ((1, 0, 0, 1), (1, 1, 1, 1)),
            "middle": ((0, 0, 0, 0), (0, 1, 0, 1)), "end": ((0, 1, 1, 0), (1, 1, 1, 1))}
DANGER = "#c9524a"
WARNING = "#d9a441"


def bind_split(widget, sequence, own, inside=None):
    """bind(sequence, add="+") that parses the event in Python only for `widget` itself: `own(event)` runs for the
    widget's own events, `inside()` without an event for those of every widget inside it, without `inside` nothing.
    A toplevel's binding runs for each widget inside it (Tk's bindtags), and tkinter parses every such event in Python
    (19 fields, the widget looked up by name) only for the callback to see that it is not the window's: opening the
    price check parsed some 1,000 of them, a market page with all rows several thousand (VM, 21.12.2026). Here Tcl
    tells them apart. Like bind, a "break" from `own` ends the event. The returned command names are not funcids for
    `unbind`: that would leave the line behind with a deleted command."""
    full = widget._register(own, widget._substitute)
    path = widget._w
    script = f'+if {{"%W" eq "{path}"}} {{if {{"[{full} {widget._subst_format_str}]" == "break"}} break}}'
    light = None
    if inside is not None:
        light = widget._register(inside)
        script += f" else {{{light}}}"
    widget.tk.call("bind", path, sequence, script)
    return full, light


def rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def hex_color(widget, color):
    red, green, blue = (value // 257 for value in widget.winfo_rgb(color))
    return f"#{red:02x}{green:02x}{blue:02x}"


def ground_of(widget):
    """The colour a widget paints its background with, for tk and ttk widgets alike."""
    try:
        color = widget.cget("background")
    except tk.TclError:
        style = widget.cget("style") or widget.winfo_class()
        color = ttk.Style(widget).lookup(style, "background")
    return hex_color(widget, color or "#000000")


def _inside(x, y, box, radii):
    left, top, right, bottom = box
    if x < left or x > right or y < top or y > bottom:
        return False
    upper = y < (top + bottom) / 2
    radius = (radii[0] if upper else radii[3]) if x < (left + right) / 2 else (radii[1] if upper else radii[2])
    if radius <= 0:
        return True
    cx, cy = min(max(x, left + radius), right - radius), min(max(y, top + radius), bottom - radius)
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius * radius


def _cover(x, y, box, radii):
    return sum(_inside(x + dx, y + dy, box, radii) for dx in SAMPLES for dy in SAMPLES) / 16


def _axis_samples(count, low, high, radii):
    """For each pixel along one axis, its four sample points as (in range, first half, {radius: squared distance
    to the straight part of the edge}): the parts of _inside that depend on that axis alone. With them the pixel as a
    whole: whether some and whether all points are in range, the half they share or None, and {radius: (least, most)}
    of the squares."""
    middle, rows = (low + high) / 2, []
    for pixel in range(count):
        row = []
        for step in SAMPLES:
            point = pixel + step
            row.append((low <= point <= high, point < middle,
                        {radius: (point - min(max(point, low + radius), high - radius)) ** 2 for radius in radii}))
        halves = {first for _, first, _ in row}
        spans = {radius: (min(squares), max(squares)) for radius in radii
                 for squares in [[square[radius] for _, _, square in row]]}
        rows.append((row, any(inside for inside, _, _ in row), all(inside for inside, _, _ in row),
                     halves.pop() if len(halves) == 1 else None, spans))
    return rows


@lru_cache(maxsize=None)
def _cover_grid(width, height, box, radii):
    """_cover for every pixel of a width × height grid, with the same arithmetic but without a call per sample.
    Cached: the surfaces of a window share a few shapes in many colours (the first price check drew 46 surfaces
    from about a dozen shapes). Only pixels the round edge runs through are looked at point by point."""
    left, top, right, bottom = box
    columns, lines = _axis_samples(width, left, right, set(radii)), _axis_samples(height, top, bottom, set(radii))
    grid = []
    for line, line_in, line_full, upper_half, line_spans in lines:
        row = []
        for column, column_in, column_full, first_half, column_spans in columns:
            if not (line_in and column_in):
                row.append(0.0)
                continue
            if upper_half is not None and first_half is not None:
                radius = (radii[0] if upper_half else radii[3]) if first_half else (
                    radii[1] if upper_half else radii[2])
                (x_least, x_most), (y_least, y_most) = column_spans[radius], line_spans[radius]
                if line_full and column_full and (radius <= 0 or x_most + y_most <= radius * radius):
                    row.append(1.0)
                    continue
                if radius > 0 and x_least + y_least > radius * radius:
                    row.append(0.0)
                    continue
            hits = 0
            for y_in, upper, y_square in line:
                if not y_in:
                    continue
                for x_in, first, x_square in column:
                    if not x_in:
                        continue
                    radius = (radii[0] if upper else radii[3]) if first else (radii[1] if upper else radii[2])
                    if radius <= 0 or x_square[radius] + y_square[radius] <= radius * radius:
                        hits += 1
            row.append(hits / 16)
        grid.append(tuple(row))
    return tuple(grid)


@lru_cache(maxsize=None)
def surface_grid(width, height, radius, fill, edge, ground, corners=(1, 1, 1, 1), sides=(1, 1, 1, 1), margin=0):
    """Pixel colours of a rounded rectangle with a one-pixel edge, smoothed into its ground."""
    radii = tuple(radius if corner else 0 for corner in corners)
    inner_radii = tuple(max(0, radius - 1) if corner else 0 for corner in corners)
    outer = (margin, margin, width - margin, height - margin)
    left, top, right, bottom = sides
    inner = (margin + left, margin + top, width - margin - right, height - margin - bottom)
    ground, edge, fill = rgb(ground), rgb(edge), rgb(fill)
    outer_cover, inner_cover = _cover_grid(width, height, outer, radii), _cover_grid(width, height, inner, inner_radii)
    # Most pixels share a few coverages (inside, outside, the edge): each colour is mixed once.
    shades = {}
    rows = []
    for outer_row, inner_row in zip(outer_cover, inner_cover):
        row = []
        for out, core in zip(outer_row, inner_row):
            core = core if out else 0
            color = shades.get((out, core))
            if color is None:
                color = shades[out, core] = "#%02x%02x%02x" % tuple(round(g * (1 - out) + e * (out - core) + f * core)
                                                                    for g, e, f in zip(ground, edge, fill))
            row.append(color)
        rows.append(tuple(row))
    return tuple(rows)


def _segment_distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


@lru_cache(maxsize=None)
def chevron_cover(width, height, size, direction="down", shift=0):
    """How much of each pixel a thin chevron covers, centred in its box (shifted right by shift)."""
    points = ((.2, .36), (.5, .66), (.8, .36))
    if direction == "up":
        points = tuple((x, 1 - y) for x, y in points)
    elif direction in ("left", "right"):
        points = tuple(((1 - y) if direction == "left" else y, x) for x, y in points)
    left, top = (width - shift - size) / 2 + shift, (height - size) / 2
    points = tuple((left + x * size, top + y * size) for x, y in points)
    half = max(.65, size * .075)

    def away(x, y):
        return min(_segment_distance(x, y, points[0], points[1]), _segment_distance(x, y, points[1], points[2]))

    def covered(x, y):
        # Every sample lies within .54 of the pixel's middle: most pixels are plainly beside the chevron.
        if not half - .6 <= (middle := away(x + .5, y + .5)) <= half + .6:
            return float(middle < half)
        return sum(away(x + dx, y + dy) <= half for dx in SAMPLES for dy in SAMPLES) / 16

    return tuple(tuple(covered(x, y) for x in range(width)) for y in range(height))


@lru_cache(maxsize=None)
def triangle_cover(size, opened):
    """How much of each pixel the filled arrow of a fold covers: down while it is open, else to the right."""
    def inside(x, y):
        along, across = (y, x) if opened else (x, y)
        return .24 <= along <= .8 and abs(across - .5) <= (.8 - along) * .75

    return tuple(tuple(sum(inside((x + dx) / size, (y + dy) / size) for dx in SAMPLES for dy in SAMPLES) / 16
                       for x in range(size)) for y in range(size))


@lru_cache(maxsize=None)
def dots_cover(width, height, radius):
    """Three dots in a row, the „more“ sign."""
    gap = (width - 6 * radius) / 4
    centres = tuple((gap + radius + index * (2 * radius + gap), height / 2) for index in range(3))
    return tuple(tuple(sum(any(math.hypot(x + dx - cx, y + dy - cy) <= radius for cx, cy in centres)
                           for dx in SAMPLES for dy in SAMPLES) / 16 for x in range(width)) for y in range(height))


@lru_cache(maxsize=None)
def glyph_photo(master, cover, color):
    """A sign in one colour with smooth, transparent edges: it sits on any button state and any font."""
    red, green, blue = rgb(color)
    width, height = len(cover[0]), len(cover)
    raw = b"".join(b"\x00" + bytes(value for hit in row for value in (red, green, blue, round(hit * 255)))
                   for row in cover)
    return tk.PhotoImage(master=master, data=base64.b64encode(_png(width, height, raw, 6)).decode("ascii"),
                         format="png")


@lru_cache(maxsize=None)
def switch_grid(width, height, track, knob, ground, on):
    """A switch: rounded track with its knob at the left (off) or the right (on)."""
    radius = height / 2
    knob_radius = radius - max(2, height * .16)
    centre = (width - radius if on else radius, radius)
    ground, track, knob = rgb(ground), rgb(track), rgb(knob)
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            body = _cover(x, y, (0, 0, width, height), (radius,) * 4)
            dot = sum(math.hypot(x + dx - centre[0], y + dy - centre[1]) <= knob_radius
                      for dx in SAMPLES for dy in SAMPLES) / 16
            row.append("#%02x%02x%02x" % tuple(round(g * (1 - body) + t * (body - dot) + k * dot)
                                               for g, t, k in zip(ground, track, knob)))
        rows.append(row)
    return tuple(tuple(row) for row in rows)


def stretched(grid, extra):
    """The grid with its middle row and column repeated: the same straight edges, a larger centre to tile."""
    middle = len(grid) // 2
    rows = tuple(row[:middle] + (row[middle],) * (extra + 1) + row[middle + 1:] for row in grid)
    return rows[:middle] + (rows[middle],) * (extra + 1) + rows[middle + 1:]


def _png(width, height, raw, color_type):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


def photo(master, grid):
    """A photo of a grid of "#rrggbb" colours. Handed to Tk as a PNG: `image put` parsed every pixel's colour
    name, 55 ms for the surfaces of the first price check."""
    width, height = len(grid[0]), len(grid)
    try:
        raw = b"".join(b"\x00" + bytes.fromhex("".join(row).replace("#", "")) for row in grid)
    except ValueError:
        raw = b""
    if len(raw) == height * (1 + 3 * width):
        return tk.PhotoImage(master=master, data=base64.b64encode(_png(width, height, raw, 2)).decode("ascii"),
                             format="png")
    image = tk.PhotoImage(master=master, width=width, height=height)  # colour names other than #rrggbb
    image.put(" ".join("{" + " ".join(row) + "}" for row in grid))
    return image


class PlanLooks:
    """Images and ttk styles of one palette, shared by every widget of that palette in one Tk interpreter."""

    @classmethod
    def of(cls, widget, palette, family, scale=1.0, *, heading_family=None, native=None, zoom=1):
        """zoom: the options' zoom for a window that follows it; `scale` holds it, the writing takes it by pt()."""
        root = widget._root()
        known = root.__dict__.setdefault("_plan_looks", {})
        key = (repr(palette), family, round(scale, 2), zoom)
        if key not in known:
            known[key] = cls(root, palette, family, scale, f"Plan{len(known)}", zoom)
        looks = known[key]
        looks.heading_family, looks.native = heading_family or family, native
        return looks

    def __init__(self, root, palette, family, scale, prefix, zoom=1):
        self.root, self.palette, self.family, self.scale, self.prefix = root, palette, family, scale, prefix
        self.heading_family, self.native, self.zoom = family, None, zoom
        self.style = ttk.Style(root)
        self.images, self.names = {}, {}
        # Design C: buttons, fields and selects are round pills.
        self.radius = max(4, round(11 * scale))
        self.flat = palette.flat  # True: cards and fields without an edge (colour direction B)

    def px(self, value):
        return max(1, round(value * self.scale))

    def pt(self, points):
        """A font size at the window's zoom: `points` as they are at 100 %, else Tk's pixels (a negative size), so
        every step of the zoom shows."""
        if self.zoom == 1:
            return points
        return -max(8, round(points * self.zoom * self.root.winfo_fpixels("1i") / 72))

    def _name(self, kind):
        return f"{self.prefix}x{len(self.names)}{kind}"

    def image(self, fill, edge, ground, *, radius=None, segment=None, margin=0):
        """A nine-slice surface and the size of its unstretched border."""
        radius = self.radius if radius is None else radius
        corners, sides = SEGMENTS[segment]
        border = margin + radius + 1
        key = ("surface", fill, edge, ground, radius, segment, margin)
        if key not in self.images:
            size = 2 * border + 1
            self.images[key] = photo(self.root, stretched(surface_grid(size, size, radius, fill, edge, ground, corners,
                                                                       sides, margin), CENTRE))
        return self.images[key], border

    def chevron(self, color, direction="down", *, width=None, height=None):
        """The arrow of fields and steppers; around it shows the field, also lit under the mouse and switched off."""
        width, height = width or self.px(22), height or self.px(16)
        key = ("chevron", color, direction, width, height)
        if key not in self.images:
            self.images[key] = glyph_photo(self.root, chevron_cover(width, height, self.px(10), direction), color)
        return self.images[key]

    def triangle(self, color, opened, size):
        """The arrow before a fold's name, larger than the ▸ and ▾ of the fonts."""
        key = ("triangle", color, opened, size)
        if key not in self.images:
            self.images[key] = glyph_photo(self.root, triangle_cover(size, opened), color)
        return self.images[key]

    def glyph(self, kind, color):
        """A drawn sign instead of a font character that theme fonts may lack: caret (▾) or more (⋯)."""
        key = ("glyph", kind, color)
        if key not in self.images:
            px = self.px
            if kind == "caret":
                cover = chevron_cover(px(16), px(14), px(9), "down", px(6))
            else:
                cover = dots_cover(px(20), px(14), max(1.2, 1.55 * self.scale))
            self.images[key] = glyph_photo(self.root, cover, color)
        return self.images[key]

    def switch(self, ground, on, size=(34, 18)):
        colors = self.palette
        # On is the clear blue of the switches in the options.
        track = (colors.signal or mix_color(colors.field, colors.accent, .55)) if on else \
            mix_color(colors.field, colors.text, .14)
        knob = colors.accent if on else mix_color(colors.text, colors.field, .2)
        key = ("switch", ground, on, size)
        if key not in self.images:
            self.images[key] = photo(self.root, switch_grid(*map(self.px, size), track, knob, ground, on))
        return self.images[key]

    def edge_soft(self, fill):
        return fill if self.flat else mix_color(self.palette.line, fill, .3)

    def dress(self, window, caption=None):
        """The title bar in the theme: dark frame, the theme's edge, caption and text (the desktop's on Linux)."""
        if is_docked(window):
            return
        if self.native is not None:
            # Tk creates the frame window of a fresh toplevel only when it maps; style that one, not a stand-in.
            window.update_idletasks()
            colors = self.palette
            self.native.style_dialog(window, palette=(colors.line, caption or colors.shell, colors.text))
        if "BrandTitleBar" in window.bindtags():
            # The brand line in place of the title bar (poe2_overlay_controls.title_close): off before the window
            # first paints, not only once its Map event comes.
            hide_title_bar(window)

    # Styles -------------------------------------------------------------------------------------------------

    def button(self, tone, ground, *, size=10, bold=True, segment=None):
        key = ("button", tone, ground, size, bold, segment)
        if key in self.names:
            return self.names[key]
        colors = self.palette
        fill, edge, ink, lit = colors.tones[tone]
        name = self._name("") + ".Plan.TButton"
        self.names[key] = name
        hover_edge = lit if edge == fill else edge
        normal, border = self.image(fill, edge, ground, segment=segment)
        hover, _ = self.image(lit, hover_edge, ground, segment=segment)
        pressed, _ = self.image(mix_color(lit, "#000000", .12), hover_edge, ground, segment=segment)
        # A light button that waits goes as grey as the others: its dark letters would vanish on a dimmed fill.
        dim = mix_color(colors.field if tone in ("primary", "main", "warning") else fill, ground, .45)
        quiet, _ = self.image(dim, dim, ground, segment=segment)
        element = name.replace(".Plan.TButton", ".surface")
        self.style.element_create(element, "image", normal, ("disabled", quiet), ("pressed", pressed),
                                  ("active", hover), border=border, padding=0, sticky="nsew",
                                  width=2 * border, height=2 * border)
        self.style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        self.style.configure(name, font=(self.family, self.pt(size), "bold" if bold else "normal"), foreground=ink,
                             background=ground, anchor="center", width=0, relief="flat", borderwidth=0,
                             padding=(self.px(12), self.px(5)))
        self.style.map(name, foreground=[("disabled", colors.disabled), ("!disabled", ink)],
                       background=[("!disabled", ground)], relief=[("pressed", "flat")])
        return name

    def search(self, ground, *, ends=False):
        """The search field of the large windows (poe2_sheet.SearchField): as high as the buttons of their heads, fully
        round, the magnifier inside at its left. It keeps its colour: the caret shows the focus. ends: with room for
        the cross at its end."""
        key = ("search", ground, ends)
        if key in self.names:
            return self.names[key]
        from poe2_mod_icons import sign_icon  # draws with this module's neighbours; late like the views

        colors, px = self.palette, self.px
        name = self._name("") + ".Plan.TEntry"
        self.names[key] = name
        normal, border = self.image(colors.field, colors.field, ground, radius=px(20))
        quiet = mix_color(colors.field, ground, .5)
        field, sign = (name.replace(".Plan.TEntry", part) for part in (".field", ".sign"))
        self.style.element_create(field, "image", normal, ("disabled", self.image(quiet, quiet, ground,
                                                                                 radius=px(20))[0]),
                                  border=border, padding=0, sticky="nsew", width=2 * border, height=2 * border)
        self.style.element_create(sign, "image", sign_icon(self.root, "lookup", px(17), colors.muted), sticky="",
                                  width=px(44))
        self.style.layout(name, [(field, {"sticky": "nsew", "children": [
            (sign, {"side": "left", "sticky": "ns"}),
            ("Entry.padding", {"expand": "1", "sticky": "nsew", "children": [
                ("Entry.textarea", {"sticky": "nsew"})]})]})])
        self._text_colors(name, colors.field)
        self.style.configure(name, padding=(0, 0, px(38 if ends else 16), 0))
        return name

    def _field_states(self, ground, segment=None, quiet=False, faint=False, radius=None):
        colors = self.palette
        fill = colors.field
        edge = self.edge_soft(fill)
        rest = (ground, ground) if quiet else (fill, edge)
        normal, border = self.image(*rest, ground, segment=segment, radius=radius)
        lit = mix_color(fill, colors.text, .06)
        active = [(lit, lit)] * 2 if self.flat else [(fill, mix_color(edge, colors.accent, share))
                                                       for share in (.35, .75)]
        hover, focus = (self.image(*state, ground, segment=segment, radius=radius)[0] for state in active)
        quiet_image, _ = self.image(mix_color(fill, ground, .5), mix_color(edge, ground, .5), ground, segment=segment,
                                    radius=radius)
        return (quiet_image if faint else normal, ("disabled", quiet_image), ("focus", focus), ("pressed", focus), ("hover", hover)), border

    def _text_colors(self, name, fill):
        colors = self.palette
        selection = mix_color(fill, colors.accent, .35)
        self.style.configure(name, foreground=colors.text, fieldbackground=fill, background=fill,
                             insertcolor=colors.text, selectbackground=selection, selectforeground=colors.text,
                             insertwidth=max(1, self.px(1)), borderwidth=0, relief="flat")
        self.style.map(name, foreground=[("disabled", colors.disabled), ("!disabled", colors.text)],
                       fieldbackground=[("!disabled", fill)], selectbackground=[("!disabled", selection)],
                       selectforeground=[("!disabled", colors.text)])

    def entry(self, ground, *, quiet=False, segment=None, faint=False, radius=None):
        """faint: half as far off its ground, for a value nobody asks for at the moment. A field is at least as high as
        its two corners: a lower one needs a smaller `radius`."""
        key = ("entry", ground, quiet, segment, faint, radius)
        if key in self.names:
            return self.names[key]
        name = self._name("") + ".Plan.TEntry"
        self.names[key] = name
        states, border = self._field_states(ground, segment, quiet=quiet, faint=faint, radius=radius)
        element = name.replace(".Plan.TEntry", ".field")
        self.style.element_create(element, "image", *states, border=border, padding=0, sticky="nsew",
                                  width=2 * border, height=2 * border)
        self.style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        self._text_colors(name, self.palette.field)
        self.style.configure(name, padding=(self.px(8), self.px(4)))
        return name

    def combobox(self, ground, *, segment=None):
        key = ("combobox", ground, segment)
        if key in self.names:
            return self.names[key]
        colors = self.palette
        name = self._name("") + ".Plan.TCombobox"
        self.names[key] = name
        states, border = self._field_states(ground, segment)
        field = name.replace(".Plan.TCombobox", ".field")
        arrow = name.replace(".Plan.TCombobox", ".downarrow")
        self.style.element_create(field, "image", *states, border=border, padding=0, sticky="nsew",
                                  width=2 * border, height=2 * border)
        self.style.element_create(arrow, "image", self.chevron(colors.accent),
                                  ("disabled", self.chevron(colors.disabled)), sticky="")
        self.style.layout(name, [(field, {"sticky": "nsew", "children": [
            (arrow, {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
                ("Combobox.textarea", {"sticky": "nsew"})]})]})])
        self._text_colors(name, colors.field)
        self.style.configure(name, padding=(self.px(9), self.px(4), 0, self.px(4)))
        return name

    def spinbox(self, ground):
        key = ("spinbox", ground)
        if key in self.names:
            return self.names[key]
        colors = self.palette
        name = self._name("") + ".Plan.TSpinbox"
        self.names[key] = name
        states, border = self._field_states(ground)
        field = name.replace(".Plan.TSpinbox", ".field")
        up, down = (name.replace(".Plan.TSpinbox", f".{part}arrow") for part in ("up", "down"))
        self.style.element_create(field, "image", *states, border=border, padding=0, sticky="nsew",
                                  width=2 * border, height=2 * border)
        size = dict(width=self.px(20), height=self.px(11))
        for element, direction in ((up, "up"), (down, "down")):
            self.style.element_create(element, "image", self.chevron(colors.accent, direction, **size),
                                      ("disabled", self.chevron(colors.disabled, direction, **size)), sticky="")
        self.style.layout(name, [(field, {"sticky": "nsew", "children": [
            (name.replace(".Plan.TSpinbox", ".arrows"), {"side": "right", "sticky": "ns", "children": [
                (up, {"side": "top", "sticky": ""}), (down, {"side": "bottom", "sticky": ""})]}),
            ("Spinbox.padding", {"expand": "1", "sticky": "nsew", "children": [
                ("Spinbox.textarea", {"sticky": "nsew"})]})]})])
        self._text_colors(name, colors.field)
        self.style.configure(name, padding=(self.px(8), self.px(3), 0, self.px(3)))
        return name

    def scrollbar(self, ground, orient="vertical"):
        key = ("scrollbar", ground, orient)
        if key in self.names:
            return self.names[key]
        colors = self.palette
        vertical = orient == "vertical"
        name = self._name("") + (".Vertical.TScrollbar" if vertical else ".Horizontal.TScrollbar")
        self.names[key] = name
        margin, radius = self.px(2), self.px(2.5)
        thumb, border = self.image(mix_color(colors.text, ground, .74), mix_color(colors.text, ground, .74), ground,
                                   radius=radius, margin=margin)
        lit, _ = self.image(mix_color(colors.text, ground, .55), mix_color(colors.text, ground, .55), ground,
                            radius=radius, margin=margin)
        trough, _ = self.image(ground, ground, ground, radius=0)
        base = name.rsplit(".", 2)[0]
        self.style.element_create(f"{base}.trough", "image", trough, border=1, padding=0, sticky="nsew",
                                  width=2, height=2)
        self.style.element_create(f"{base}.thumb", "image", thumb, ("pressed", lit), ("active", lit),
                                  border=border, padding=0, sticky="nsew",
                                  width=2 * border, height=2 * border)
        size = 2 * border + 1
        self.style.layout(name, [(f"{base}.trough", {"sticky": "ns" if vertical else "ew", "children": [
            (f"{base}.thumb", {"expand": "1", "sticky": "nsew"})]})])
        self.style.configure(name, width=size, arrowsize=size, troughcolor=ground, background=ground)
        return name

    def dropdown(self, combobox, *, size=10):
        """A combobox opens the interface's own menu instead of Tk's list; its list stays styled as a fallback."""
        colors = self.palette

        def open_menu(_event=None):
            if combobox.instate(["disabled"]):
                return "break"
            values = list(combobox.cget("values"))
            if not values:
                return "break"
            menu = PlanMenu(combobox, self, max_rows=12, size=size)

            def pick(index):
                combobox.current(index)
                combobox.event_generate("<<ComboboxSelected>>")
                if combobox.winfo_exists():  # the choice may have rebuilt the page with new fields
                    combobox.focus_set()

            for index, value in enumerate(values):
                menu.add_command(label=value, command=lambda index=index: pick(index))
            # chosen: the entry of a field that shows its name shortened, which Tk then no longer finds in its list.
            current = combobox.current()
            menu.current = current if current >= 0 else getattr(combobox, "chosen", None)
            menu.post(combobox.winfo_rootx(), combobox.winfo_rooty() + combobox.winfo_height() + self.px(4),
                      width=combobox.winfo_width())
            return "break"

        for sequence in ("<Button-1>", "<KeyPress-Down>", "<KeyPress-space>", "<Alt-Down>"):
            combobox.bind(sequence, open_menu)

        def dress():
            try:
                popdown = combobox.tk.call("ttk::combobox::PopdownWindow", combobox)
            except tk.TclError:
                return
            frame = self.names.get("popdown")
            if frame is None:
                frame = self.names["popdown"] = f"{self.prefix}.ComboboxPopdownFrame"
                self.style.configure(frame, background=colors.card, bordercolor=colors.card,
                                     lightcolor=colors.card, darkcolor=colors.card, borderwidth=0, relief="flat",
                                     padding=self.px(3))
            combobox.tk.call(f"{popdown}.f", "configure", "-style", frame)
            combobox.tk.call(f"{popdown}.f.l", "configure", "-background", colors.card, "-foreground", colors.text,
                             "-selectbackground", colors.tones["selected"][0], "-selectforeground", colors.accent,
                             "-font", (self.family, self.pt(size)), "-borderwidth", 0, "-highlightthickness", 0,
                             "-relief", "flat", "-activestyle", "none", "-selectborderwidth", 0)
            combobox.tk.call(f"{popdown}.f.sb", "configure", "-style", self.scrollbar(colors.card))

        combobox.configure(postcommand=dress)


class Pill(tk.Frame):
    """A rounded button of the interface: toolbar, page row, cards and prompts."""

    def __init__(self, parent, text, command=None, *, looks, tone="plain", size=10, menu=None, image=None,
                 bold=True, padx=10, pady=4, segment=None, ground=None):
        self.ground = ground or ground_of(parent)
        super().__init__(parent, bg=self.ground)
        self.looks, self.tone, self.menu, self.size, self.bold, self.segment = looks, tone, menu, size, bold, segment
        self.tones = looks.palette.tones
        # A menu's ▾ is drawn, so it shows in every theme font.
        self.caret = text.endswith("▾")
        if self.caret:
            text = text[:-1].rstrip()
            image = looks.glyph("caret", self.tones[tone][2])
        self.padding = (looks.px(padx + 2), looks.px(pady + 1))
        self.button = ttk.Button(self, text=text, command=self.drop if menu is not None else command,
                                 image=image or "", compound="right" if self.caret else "left", cursor="hand2",
                                 takefocus=False, style=self.style_for(tone), padding=self.padding)
        self.button.pack(fill="both", expand=True)
        self.count, self.chip, self.hovered = 0, None, False

    def style_for(self, tone):
        return self.looks.button(tone, self.ground, size=self.size, bold=self.bold, segment=self.segment)

    def set_tone(self, tone):
        if tone != self.tone:
            self.tone = tone
            self.button.configure(style=self.style_for(tone))
            if self.caret:
                self.button.configure(image=self.looks.glyph("caret", self.tones[tone][2]))
            self.paint_count()

    def set_count(self, count):
        """Design C: how much a page holds as a small round chip at the end of its pill, not as loose digits."""
        count = int(count or 0)
        if count == self.count:
            return
        self.count = count
        if not count:
            if self.chip is not None:
                self.chip.place_forget()
            self.button.configure(padding=self.padding)
            return
        if self.chip is None:
            from poe2_round_art import pill_image  # The round art module loads Tk pictures; late like the views.

            self.pill_image = pill_image
            from tkinter import font as tkfont

            self.chip_font = tkfont.Font(root=self, family=self.looks.family, size=self.looks.pt(max(7, self.size - 2)),
                                         weight="bold")
            self.chip = tk.Label(self, bd=0, padx=0, pady=0, compound="center", cursor="hand2", font=self.chip_font)
            self.chip.bind("<ButtonRelease-1>", lambda _event: self.button.invoke(), add="+")
            for widget in (self.button, self.chip):
                widget.bind("<Enter>", lambda _event: self.hover(True), add="+")
                widget.bind("<Leave>", lambda _event: self.hover(False), add="+")
        self.paint_count()
        px = self.looks.px
        self.chip.place(relx=1, rely=.5, x=-px(9), anchor="e")
        left, vertical = self.padding
        self.button.configure(padding=(left, vertical, left + self.chip.winfo_reqwidth() + px(5), vertical))

    def hover(self, inside):
        if inside != self.hovered:
            self.hovered = inside
            self.paint_count()

    def paint_count(self):
        if not self.count or self.chip is None:
            return
        fill, _edge, ink, lit = self.tones[self.tone]
        ground = lit if self.hovered else fill
        font = self.chip_font
        text = str(self.count)
        px = self.looks.px
        width = max(font.measure(text) + 2 * px(6), font.metrics("linespace") + px(2))
        image = self.pill_image(self, width, font.metrics("linespace") + px(2), mix_color(ground, ink, .18))
        self.chip.configure(text=text, image=image, bg=ground, fg=ink, activebackground=ground)
        self.chip.image = image

    def drop(self):
        self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + self.looks.px(4))


class RoundCard(tk.Canvas):
    """A card with smooth rounded corners; content goes into .body."""

    def __init__(self, parent, looks, *, fill, edge=None, ground=None, padx=14, pady=12, radius=None):
        ground = ground or ground_of(parent)
        super().__init__(parent, bg=fill, bd=0, highlightthickness=0, width=1, height=1, takefocus=False)
        self.looks, self.fill = looks, fill
        radius = radius or looks.px(14)  # Design C: cards round off at 14
        edge = edge or looks.edge_soft(fill)
        size = 2 * (radius + 1) + 1
        grid = surface_grid(size, size, radius, fill, edge, ground)
        half = radius + 1
        self.corners = [photo(self, [row[x:x + half] for row in grid[y:y + half]])
                        for x, y in ((0, 0), (size - half, 0), (size - half, size - half), (0, size - half))]
        self.items = [self.create_image(0, 0, image=image, anchor=anchor)
                      for image, anchor in zip(self.corners, ("nw", "ne", "se", "sw"))]
        self.lines = [self.create_rectangle(0, 0, 0, 0, fill=edge, width=0) for _ in range(4)]
        self.half = half
        self.body = tk.Frame(self, bg=fill)
        self.body.pack(fill="both", expand=True, padx=looks.px(padx), pady=looks.px(pady))
        self.bind("<Configure>", self.layout)

    def layout(self, event):
        width, height, half = event.width, event.height, self.half
        for item, (x, y) in zip(self.items, ((0, 0), (width, 0), (width, height), (0, height))):
            self.coords(item, x, y)
        for line, box in zip(self.lines, ((half, 0, width - half, 1), (width - 1, half, width, height - half),
                                          (half, height - 1, width - half, height), (0, half, 1, height - half))):
            self.coords(line, *box)


class Switch(tk.Frame):
    """An on/off switch with its label, bound to a BooleanVar."""

    def __init__(self, parent, looks, text, variable, command=None, *, states=None, size=(34, 18)):
        ground = ground_of(parent)
        super().__init__(parent, bg=ground)
        self.looks, self.ground, self.variable, self.command, self.size = looks, ground, variable, command, size
        # Off and on words shown instead of a fixed label.
        self.states = states
        self.track = tk.Label(self, bg=ground, bd=0, cursor="hand2")
        self.track.pack(side="left")
        self.label = tk.Label(self, text=text, bg=ground, fg=looks.palette.text, cursor="hand2",
                              font=(looks.family, looks.pt(10)))
        self.label.pack(side="left", padx=(looks.px(8), 0))
        for widget in (self, self.track, self.label):
            widget.bind("<Button-1>", self.toggle)
        self.trace = variable.trace_add("write", lambda *_: self.draw())
        self.bind("<Destroy>", lambda event: event.widget is self and self.variable.trace_remove("write", self.trace))
        self.draw()

    def toggle(self, _event=None):
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()

    def draw(self):
        on = bool(self.variable.get())
        self.track.configure(image=self.looks.switch(self.ground, on, self.size))
        if self.states:
            self.label.configure(text=self.states[on], fg=self.looks.palette.accent if on else self.looks.palette.muted)


class Notice:
    """A short message that rises at the bottom of a window for a few seconds as a round tile, a little lighter than
    the cards; a click closes it early. bottom: logical pixels below it, for a window whose last line shall stay
    readable."""

    bottom = 18  # a subclass that lays out its own card (RoundNotice) places it as well
    watched = False  # whether the card's end takes the timer along
    offer = None  # the word beside the message that a click takes up ("Rückgängig")

    def __init__(self, parent, looks, *, ground=None, size=10, bottom=bottom):
        colors = looks.palette
        self.looks, self.job, self.bottom = looks, None, bottom
        fill = mix_color(colors.card, colors.text, .12)
        self.card = RoundCard(parent, looks, fill=fill, ground=ground or colors.shell, padx=18, pady=9)
        self.label = tk.Label(self.card.body, bg=fill, fg=colors.text, font=(looks.family, looks.pt(size)),
                              justify="left", anchor="w", wraplength=looks.px(640))
        self.label.pack(side="left", fill="x")
        for widget in (self.card, self.card.body, self.label):
            widget.bind("<Button-1>", lambda _event: self.hide(), add="+")

    def show_offer(self, brand, text, word, command, *, right, seconds):
        """show_beside with a word to click behind the text, such as "Item entfernt · Rückgängig"; it goes with the
        message, and the next message has none."""
        self.show_beside(brand, text + "  ·", right=right, seconds=seconds)
        name, size = self.looks.family, self.label.cget("font")
        self.offer = tk.Label(self.card.body, text=word, bg=self.label.cget("bg"), fg=self.looks.palette.accent,
                              font=(name, self.label.tk.splitlist(size)[1], "bold"), cursor="hand2", padx=self.looks.px(6))
        self.offer.pack(side="left")
        self.offer.bind("<Button-1>", lambda _event: (self.hide(), command()))

    def drop_offer(self):
        if self.offer is not None:
            self.offer.destroy()
            self.offer = None

    def show(self, text, seconds=None):
        self.drop_offer()
        self.label.configure(text=text)
        if not text:
            self.hide()
            return
        self.card.place(relx=.5, rely=1, anchor="s", y=-self.looks.px(self.bottom))
        self.card.tk.call("raise", self.card._w)  # a canvas's own lift raises items, not the window
        if self.job is not None:
            self.card.after_cancel(self.job)
        elif not self.watched:
            self.watched = True
            self.card.bind("<Destroy>", self._gone, add="+")
        seconds = seconds or min(10, 3.5 + len(text) / 28)
        self.job = self.card.after(round(seconds * 1000), self.hide)

    def show_beside(self, brand, text, *, right, seconds):
        """On the window's title line, right of its BrandTitle, where it covers neither the way nor a button; right: the
        pixels it keeps from the window's right edge. In a narrow window it breaks instead of hiding the title."""
        if not brand.winfo_manager():  # in a tab of the second monitor the tab has the name (poe2_sheet.HeadBar)
            self.show(text, seconds)
            return
        px, bar = self.looks.px, brand.master
        # A window that is not laid out yet has no width to go by: the message is one line then.
        room = (bar.winfo_width() - right - brand.winfo_x() - brand.winfo_width() - px(16) - 2 * px(18)
                if bar.winfo_width() > 1 else px(640))
        self.label.configure(wraplength=max(px(200), min(px(640), room)))
        self.show(text, seconds)
        if text:
            high = self.label.winfo_reqheight() + 2 * px(9)
            top = max(0, min(px(8), (bar.winfo_height() - high) // 2))
            self.card.place(relx=1, rely=0, anchor="ne", x=-right, y=top)

    def hide(self):
        if self.job is not None:
            self.card.after_cancel(self.job)
            self.job = None
        self.drop_offer()
        self.card.place_forget()

    def _gone(self, _event):
        """The window closed while the message was up."""
        if self.job is not None:
            self.card.after_cancel(self.job)
            self.job = None

    def text(self):
        return self.label.cget("text") if self.card.winfo_manager() else ""


class SteadyLayout:
    """Lays a window's content out once when the mouse lets go of a drag, not on every step of it.

    Each content window Tk moves or redraws costs about a millisecond on Windows, and every large frame is drawn
    through a buffer of its full size. Laying the whole interface out again on each step of a resize, or once more
    when the window crosses onto a monitor with another scale, made dragging stutter. While a mouse button is held
    the content keeps its size; programme changes such as full screen lay out at once.
    """

    def __init__(self, window, content, native=None, *, delay=80):
        self.window, self.content, self.native, self.delay = window, content, native, delay
        self.job, self.size = None, None
        self.take(content)
        bind_split(window, "<Configure>", self.resized)
        bind_split(window, "<Destroy>", self.gone)
        if native is not None:
            try:
                window.update_idletasks()
                native.repaint_changed_only(window)
            except Exception:  # a backend without it keeps the full repaint
                pass

    def take(self, content):
        """`content` fills the window from now on, also in place of the one before (a window drawn anew)."""
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self.content = content
        content.place(x=0, y=0, relwidth=1, relheight=1)

    def held(self):
        try:
            return bool(self.native is not None and self.native.mouse_button_held())
        except Exception:
            return False

    def resized(self, event):
        if event.widget is not self.window:
            return
        size, self.size = (event.width, event.height), (event.width, event.height)
        if self.job is not None or size == (self.content.winfo_width(), self.content.winfo_height()):
            return
        if self.content.winfo_width() > 1 and self.held():
            self.content.place_configure(relwidth=0, relheight=0, width=self.content.winfo_width(),
                                         height=self.content.winfo_height())
            self.job = self.window.after(self.delay, self.settle)

    def gone(self, event):
        if event.widget is self.window and self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None

    def settle(self):
        if self.held():
            self.job = self.window.after(self.delay, self.settle)
            return
        self.job = None
        self.content.place_configure(relwidth=1, relheight=1, width=0, height=0)


class PlanMenu:
    """A drop-down menu in the interface's look, with the entry API of tk.Menu the interface uses: a tile in the colour
    of a field, lighter than the cards it opens over."""

    def __init__(self, owner, looks, *, max_rows=None, size=10):
        self.owner, self.looks, self.max_rows, self.size = owner, looks, max_rows, size
        self.entries, self.popup, self.rows, self.active = [], None, [], None
        # The entry a list menu marks as chosen.
        self.current = None
        self.canvas = None

    # tk.Menu API -------------------------------------------------------------------------------------------

    def add_command(self, label="", command=None, state="normal", **_options):
        self.entries.append({"type": "command", "label": label, "command": command, "state": state})

    def add_separator(self):
        self.entries.append({"type": "separator"})

    def index(self, which):
        if which == "end":
            return len(self.entries) - 1 if self.entries else None
        return int(which)

    def delete(self, first, last=None):
        first = self.index(first)
        last = first if last is None else self.index(last)
        if first is not None and last is not None:
            del self.entries[first:last + 1]

    def type(self, index):
        return self.entries[self.index(index)]["type"]

    def entrycget(self, index, option):
        return self.entries[self.index(index)].get(option, "")

    def entryconfigure(self, index, **options):
        self.entries[self.index(index)].update(options)
        if self.popup is not None:
            self.paint()

    entryconfig = entryconfigure

    def invoke(self, index):
        entry = self.entries[self.index(index)]
        if entry["type"] == "command" and entry.get("state") != "disabled" and entry.get("command"):
            return entry["command"]()
        return None

    def grab_release(self):
        """The popup keeps its own grab until it closes."""

    def tk_popup(self, x, y, _entry=None):
        self.post(x, y)

    # Popup ------------------------------------------------------------------------------------------------

    def post(self, x, y, *, width=0):
        self.unpost()
        looks, colors = self.looks, self.looks.palette
        top = self.owner.winfo_toplevel()
        popup = self.popup = tk.Toplevel(top)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(top)
        fill = colors.field
        popup.configure(bg=fill)
        outer = tk.Frame(popup, bg=fill, padx=looks.px(5), pady=looks.px(5))
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        commands = sum(entry["type"] == "command" for entry in self.entries)
        long = self.max_rows is not None and commands > self.max_rows
        self.canvas = None
        frame = outer
        if long:
            # Long lists scroll inside the menu with the wheel and the arrow keys.
            canvas = self.canvas = tk.Canvas(outer, bg=fill, highlightthickness=0, bd=0)
            frame = tk.Frame(canvas, bg=fill)
            canvas.create_window(0, 0, window=frame, anchor="nw")
            scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview,
                                   style=looks.scrollbar(fill))
            canvas.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y", padx=(looks.px(3), 0))
            canvas.pack(side="left", fill="both", expand=True)
        self.rows = []
        for index, entry in enumerate(self.entries):
            if entry["type"] == "separator":
                tk.Frame(frame, bg=fill, height=looks.px(9)).pack(fill="x")  # room between two groups, no line
                continue
            row = tk.Label(frame, text=entry["label"], anchor="w", bg=fill, bd=0,
                           font=(looks.family, looks.pt(self.size)), padx=looks.px(12), pady=looks.px(5))
            row.pack(fill="x")
            row.bind("<Enter>", lambda _event, i=index: self.hover(i))
            row.bind("<ButtonRelease-1>", lambda _event, i=index: self.choose(i))
            self.rows.append((index, row))
        self.active = self.current
        self.paint()
        popup.update_idletasks()
        if long:
            rows = [row for _, row in self.rows]
            canvas.configure(width=max(frame.winfo_reqwidth(), width - 2 * looks.px(5) - looks.px(14)),
                             height=sum(row.winfo_reqheight() for row in rows[:self.max_rows]),
                             scrollregion=(0, 0, frame.winfo_reqwidth(), frame.winfo_reqheight()))
            canvas.bind("<Configure>", lambda event: canvas.itemconfigure(1, width=event.width))
            popup.update_idletasks()
        popup.update_idletasks()
        width, height = max(width, popup.winfo_reqwidth()), popup.winfo_reqheight()
        native = looks.native
        # Stay on the monitor the menu opens on; the virtual desktop of several monitors as the fallback.
        area = None
        if native is not None and hasattr(native, "work_area"):
            try:
                area = native.work_area(point=(x, y))
            except (OSError, TypeError, ValueError):
                area = None
        left, upper = top.winfo_vrootx(), top.winfo_vrooty()
        left, upper, right, bottom = area or (left, upper, left + top.winfo_vrootwidth(),
                                              upper + top.winfo_vrootheight())
        x = max(left, min(x, right - width - 4))
        y = y if y + height <= bottom - 4 else max(upper, y - height - looks.px(36))
        popup.geometry(f"{width}x{height}+{x}+{y}")
        self.follow(top, x - top.winfo_rootx(), y - top.winfo_rooty())
        popup.deiconify()
        popup.lift()
        popup.attributes("-topmost", True)
        if long:
            popup.after_idle(self.reveal)
        if native is not None and hasattr(native, "style_popup"):
            native.style_popup(popup, border=fill)
        popup.bind("<ButtonPress>", self.press)
        popup.bind("<Escape>", lambda _event: self.unpost())
        popup.bind("<Up>", lambda _event: self.step(-1))
        popup.bind("<Down>", lambda _event: self.step(1))
        popup.bind("<Return>", lambda _event: self.active is not None and self.choose(self.active))
        popup.bind("<FocusOut>", lambda _event: popup.after(80, self.check_focus))
        if long:
            popup.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
            popup.bind("<Button-4>", lambda _event: self.canvas.yview_scroll(-1, "units"))
            popup.bind("<Button-5>", lambda _event: self.canvas.yview_scroll(1, "units"))
        try:
            popup.grab_set()
        except tk.TclError:
            pass
        popup.focus_force()

    def follow(self, top, dx, dy):
        """The open menu keeps its place on its window when the window is moved (Fabi, 17.12.2026: the menu of the
        Options stayed on the screen while the window went on). Moving a window by its title bar passes the menu's
        grab by, so the window's own Configure moves the menu along; one binding per window serves all its menus."""
        self.anchor = (dx, dy)
        top.plan_menu_open = self
        if getattr(top, "plan_menu_follows", False):
            return
        top.plan_menu_follows = True

        def moved(event):
            menu = getattr(top, "plan_menu_open", None)
            if event.widget is not top or menu is None:
                return
            popup = menu.popup
            if popup is None or not popup.winfo_exists():
                top.plan_menu_open = None
                return
            x, y = top.winfo_rootx() + menu.anchor[0], top.winfo_rooty() + menu.anchor[1]
            if (popup.winfo_rootx(), popup.winfo_rooty()) != (x, y):
                popup.geometry(f"+{x}+{y}")
        top.bind("<Configure>", moved, add="+")

    def paint(self):
        colors = self.looks.palette
        for index, row in self.rows:
            entry = self.entries[index]
            disabled = entry.get("state") == "disabled"
            hot = index == self.active and not disabled
            chosen = index == self.current
            row.configure(text=entry["label"], bg=colors.tones["selected"][0] if hot else colors.field,
                          fg=colors.disabled if disabled else (colors.accent if hot or chosen else colors.text),
                          font=(self.looks.family, self.looks.pt(self.size), "bold" if chosen else "normal"),
                          cursor="arrow" if disabled else "hand2")

    def hover(self, index):
        self.active = index
        self.paint()

    def step(self, offset):
        choices = [index for index, _ in self.rows if self.entries[index].get("state") != "disabled"]
        if not choices:
            return
        position = choices.index(self.active) + offset if self.active in choices else (0 if offset > 0 else -1)
        self.hover(choices[position % len(choices)])
        self.reveal()

    def reveal(self):
        """Scroll a long list so the active row shows."""
        canvas = self.canvas
        row = next((row for index, row in self.rows if index == self.active), None)
        if canvas is None or row is None:
            return
        total = max(1, row.master.winfo_reqheight())
        top, bottom = row.winfo_y(), row.winfo_y() + row.winfo_reqheight()
        first, last = canvas.yview()
        if top < first * total or bottom > last * total:
            canvas.yview_moveto(max(0, (top - (last - first) * total / 2) / total))

    def press(self, event):
        popup = self.popup
        inside = 0 <= event.x_root - popup.winfo_rootx() < popup.winfo_width() and \
            0 <= event.y_root - popup.winfo_rooty() < popup.winfo_height()
        if not inside:
            self.unpost()

    def check_focus(self):
        popup = self.popup
        if popup is not None and popup.winfo_exists() and popup.focus_get() is None:
            self.unpost()

    def choose(self, index):
        entry = self.entries[index]
        if entry.get("state") == "disabled":
            return
        self.unpost()
        if entry.get("command"):
            entry["command"]()

    def unpost(self):
        popup, self.popup = self.popup, None
        top = self.owner.winfo_toplevel() if self.owner.winfo_exists() else None
        if top is not None and getattr(top, "plan_menu_open", None) is self:
            top.plan_menu_open = None
        if popup is not None and popup.winfo_exists():
            try:
                popup.grab_release()
            except tk.TclError:
                pass
            popup.destroy()


class PlanPrompt(tk.Toplevel):
    """A question, note or small form in the interface's look, modal over its window.

    result is True or the tuple of field values once accepted, None after cancelling.
    """

    def __init__(self, parent, looks, title, message="", *, fields=(), accept="OK", cancel=None, tone="primary",
                 width=440, wait=True, extra=None, default="accept"):
        super().__init__(parent)
        self.withdraw()
        self.looks, self.result = looks, None
        colors = looks.palette
        self.title(title)
        # A transient of a hidden window stays hidden on Windows: a prompt of the hidden HUD shows on its own.
        if parent.winfo_viewable():
            self.transient(parent)
        self.configure(bg=colors.shell)
        self.resizable(False, False)
        px = looks.px
        bar = tk.Frame(self, bg=colors.bar, padx=px(18), pady=px(12))
        bar.pack(side="bottom", fill="x")
        body = self.body = tk.Frame(self, bg=colors.shell, padx=px(22), pady=px(18))
        body.pack(fill="both", expand=True)
        heading = looks.heading_family
        tk.Label(body, text=title, bg=colors.shell, fg=colors.accent, anchor="w",
                 font=(heading, looks.pt(13), "bold")).pack(fill="x")
        if message:
            tk.Label(body, text=message, bg=colors.shell, fg=colors.text, anchor="w", justify="left",
                     wraplength=px(width - 44), font=(looks.family, looks.pt(10))).pack(fill="x", pady=(px(8), 0))
        self.entries = []
        for label, value in fields:
            # A field without a label sits under the message; its heading names what it takes.
            if label:
                tk.Label(body, text=label, bg=colors.shell, fg=colors.muted, anchor="w", justify="left",
                         font=(looks.family, looks.pt(9), "bold")).pack(fill="x", pady=(px(14), px(5)))
            entry = ttk.Entry(body, style=looks.entry(colors.shell), font=(looks.family, looks.pt(10)))
            entry.insert(0, value)
            entry.pack(fill="x", pady=(0 if label else px(12), 0))
            self.entries.append(entry)
        self.accept = Pill(bar, accept, self.ok, looks=looks, tone=tone, size=10, padx=14)
        self.accept.pack(side="right")
        self.cancel_button = None
        if cancel:
            self.cancel_button = Pill(bar, cancel, self.cancel, looks=looks, tone="plain", size=10, padx=12)
            self.cancel_button.pack(side="right", padx=(0, px(8)))
        if extra:
            # A second way out at the left, such as choosing a file instead of pasting a code: result "extra".
            Pill(bar, extra, self.choose_extra, looks=looks, tone="plain", size=10, padx=12).pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        # Questions whose safe answer is no (deleting, resetting) cancel on Return.
        self.bind("<Return>", lambda _event: self.cancel() if default == "cancel" and cancel else self.ok())
        self.bind("<Escape>", lambda _event: self.cancel())
        self.update_idletasks()
        w = max(px(width), self.winfo_reqwidth())
        h = self.winfo_reqheight()
        if parent.winfo_viewable():
            x = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
            y = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 3)
        else:
            # A hidden window has no place to show over: the middle of the screen.
            x = max(0, (self.winfo_screenwidth() - w) // 2)
            y = max(0, (self.winfo_screenheight() - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        # In front of the HUD and the game, however its window lies.
        self.attributes("-topmost", True)
        self.deiconify()
        self.lift()
        looks.dress(self)
        if self.entries:
            self.entries[0].focus_set()
            self.entries[0].select_range(0, "end")
        else:
            self.focus_set()
        try:
            self.grab_set()
        except tk.TclError:
            pass
        if wait:
            self.wait_window(self)

    def values(self):
        return tuple(entry.get().strip() for entry in self.entries) if self.entries else True

    def validate(self):
        return True

    def ok(self):
        if not self.validate():
            self.bell()
            return
        self.result = self.values()
        self.destroy()

    def choose_extra(self):
        self.result = "extra"
        self.destroy()

    def cancel(self):
        self.destroy()
