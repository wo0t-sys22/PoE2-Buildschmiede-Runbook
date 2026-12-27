"""A screenshot faint behind a card (Fabi's choice on L130, 19.12.2026: "Gebietsbild A", strength "zart"): the
picture fills the card (cover), mixed into the card's colour at 45 %, a little desaturated, and fades out towards the
edges. Pure Tk: Tk 9 reads PNG, the mixing runs on the picture's pixel rows once per card size and colour.

Every widget of the card in the card's colour shows its piece of the picture: a canvas gets it as its lowest item, a
frame a label under its children, a label with text a canvas over it that draws the text again, a label with a
picture that picture on its piece. The picture follows the card's size.
"""
from __future__ import annotations

import time
import tkinter as tk

OPACITY, DARKEN, DESATURATE = .45, .0, .35
# A switch to leave every card plain: on 19.12.2026 a card grew with its backdrop without end and hung Fabi's HUD (a
# FlowRow laid the backdrop out as one of its children); fixed, with the safeguard below.
ENABLED = True
# A safeguard: a card that keeps changing its size because of its backdrop would paint without end. After this many
# paints within two seconds the card keeps its last one.
PAINTS_IN_TWO_SECONDS = 6
# The source pictures parsed once, desaturated and packed as 0xRRGGBB: {(path, desaturate, half): (width, height,
# rows)}. A picture to be drawn at less than about half its size is read at half size first, averaged over 2×2.
_SOURCES = {}
_SIZES = {}


def _hex(value):
    return int(value[1:7], 16)


def _rgb(widget, color):
    red, green, blue = widget.winfo_rgb(color)
    return red >> 8, green >> 8, blue >> 8


def _source(master, path, desaturate, half):
    key = (str(path), desaturate, half)
    if key in _SOURCES:
        return _SOURCES[key]
    image = tk.PhotoImage(master=master, file=str(path))
    try:
        rows = [[_hex(value) for value in master.tk.splitlist(row)]
                for row in master.tk.splitlist(master.tk.call(image, "data"))]
    finally:
        master.tk.call("image", "delete", image.name)
    if half:
        rows = [[_mean(top[x], top[x + 1], bottom[x], bottom[x + 1]) for x in range(0, len(top) - 1, 2)]
                for top, bottom in zip(rows[0::2], rows[1::2])]
    packed = []
    for row in rows:
        line = []
        for value in row:
            red, green, blue = value >> 16, (value >> 8) & 255, value & 255
            grey = .3 * red + .59 * green + .11 * blue
            line.append((int(red + (grey - red) * desaturate) << 16) | (int(green + (grey - green) * desaturate) << 8)
                        | int(blue + (grey - blue) * desaturate))
        packed.append(line)
    _SOURCES[key] = (len(packed[0]) if packed else 0, len(packed), packed)
    return _SOURCES[key]


def _mean(*values):
    return ((sum(value >> 16 for value in values) // 4) << 16 | (sum((value >> 8) & 255 for value in values) // 4) << 8
            | sum(value & 255 for value in values) // 4)


def faint_picture(master, path, width, height, fill, fade, opacity=OPACITY, darken=DARKEN, desaturate=DESATURATE):
    """A PhotoImage of `width`×`height`: the picture at `path` covering it, faint in the colour `fill` (r, g, b),
    fading into it over `fade` pixels at the edges. Each pixel takes the picture's pixel under its middle."""
    if str(path) not in _SIZES:
        probe = tk.PhotoImage(master=master, file=str(path))
        try:
            _SIZES[str(path)] = probe.width(), probe.height()
        finally:
            master.tk.call("image", "delete", probe.name)
    full_w, full_h = _SIZES[str(path)]
    if not full_w or not full_h:
        return None
    half = max(width / full_w, height / full_h) < .6
    src_w, src_h, pixels = _source(master, path, desaturate, half)
    if not src_w or not src_h:
        return None
    scale = max(width / src_w, height / src_h)
    off_x, off_y = (src_w * scale - width) / 2, (src_h * scale - height) / 2
    columns = [min(src_w - 1, int((x + .5 + off_x) / scale)) for x in range(width)]
    fade = max(1, fade)
    # The share of the picture at each distance from the edge: smooth from 0 at the edge to the full opacity.
    ramp = [opacity * (t * t * (3 - 2 * t)) for t in (min(1, d / fade) for d in range(fade + 1))]
    keep = 1 - darken
    red0, green0, blue0 = fill
    edge_x = [min(x, width - 1 - x, fade) for x in range(width)]
    lines = []
    for y in range(height):
        source = pixels[min(src_h - 1, int((y + .5 + off_y) / scale))]
        edge_y = min(y, height - 1 - y, fade)
        row = []
        for x in range(width):
            share = ramp[min(edge_x[x], edge_y)]
            value = source[columns[x]]
            row.append("#%02x%02x%02x" % (
                int(red0 + ((value >> 16) * keep - red0) * share),
                int(green0 + (((value >> 8) & 255) * keep - green0) * share),
                int(blue0 + ((value & 255) * keep - blue0) * share)))
        lines.append("{" + " ".join(row) + "}")
    picture = tk.PhotoImage(master=master, width=width, height=height)
    picture.put(" ".join(lines))
    return picture


def backdrop(view, outline, path):
    """Lays the picture at `path` faint behind the card `outline` (a card_shell) and keeps it there when the card
    changes its size. Returns the outline."""
    if not ENABLED:
        return outline
    body = outline.body
    state = {"size": None, "parts": [], "crops": [], "job": None, "paints": []}
    outline.backdrop_state = state

    def clear():
        for part in state["parts"]:
            try:
                if isinstance(part, tuple):
                    canvas, item = part
                    canvas.delete(item)
                else:
                    part.destroy()
            except tk.TclError:
                pass
        state["parts"] = []

    def paint():
        state["job"] = None
        if not body.winfo_exists():
            return
        # The card's children laid out first: a label still 1×1 would get its text drawn at its top.
        body.update_idletasks()
        width, height = body.winfo_width(), body.winfo_height()
        if width < 8 or height < 8 or state["size"] == (width, height):
            return
        now = time.monotonic()
        state["paints"] = [moment for moment in state["paints"] if now - moment < 2] + [now]
        if len(state["paints"]) > PAINTS_IN_TWO_SECONDS:
            return
        fill = _rgb(body, outline.fill)
        cache = getattr(view, "_backdrop_cache", None)
        if cache is None:
            cache = view._backdrop_cache = {}
        key = (str(path), width, height, fill)
        if key not in cache:
            picture = faint_picture(body, path, width, height, fill, view.layout.px(16))
            if picture is None:
                return
            if len(cache) > 8:
                cache.clear()
            cache[key] = picture
        picture = cache[key]
        clear()
        crops = state["crops"] = []
        outline.backdrop_paints = getattr(outline, "backdrop_paints", 0) + 1
        state["size"] = (width, height)
        outline.backdrop_picture = picture
        left, top = body.winfo_rootx(), body.winfo_rooty()

        def crop(dx, dy, w, h):
            part = tk.PhotoImage(master=body, width=w, height=h)
            x0, y0, x1, y1 = max(0, dx), max(0, dy), min(width, dx + w), min(height, dy + h)
            if x1 > x0 and y1 > y0:
                part.tk.call(part.name, "copy", picture.name, "-from", x0, y0, x1, y1, "-to", x0 - dx, y0 - dy)
            crops.append(part)
            return part

        def lay(widget):
            try:
                color = widget.cget("bg")
            except tk.TclError:
                return
            if getattr(widget, "backdrop_part", False) or _rgb(widget, color) != fill:
                return
            dx, dy = widget.winfo_rootx() - left, widget.winfo_rooty() - top
            w, h = widget.winfo_width(), widget.winfo_height()
            kind = widget.winfo_class()
            children = [child for child in widget.winfo_children() if not getattr(child, "backdrop_part", False)]
            if isinstance(widget, tk.Canvas):
                item = widget.create_image(-dx, -dy, image=picture, anchor="nw", tags=("backdrop",))
                widget.tag_lower(item)
                state["parts"].append((widget, item))
            elif isinstance(widget, tk.Frame):
                under = tk.Label(widget, image=picture, bd=0, highlightthickness=0, padx=0, pady=0)
                under.backdrop_part = True
                under.place(x=-dx, y=-dy)
                under.lower()
                state["parts"].append(under)
            elif kind == "Label" and widget.cget("text") and not widget.cget("image"):
                if w <= 1 or h <= 1:
                    state["unready"] = True
                    return
                # The text drawn again on a canvas over the label, its piece of the picture under it.
                canvas = tk.Canvas(widget, width=w, height=h, bd=0, highlightthickness=0, bg=color)
                canvas.backdrop_part = True
                canvas.place(x=0, y=0, relwidth=1, relheight=1)
                canvas.create_image(0, 0, image=crop(dx, dy, w, h), anchor="nw")
                anchor = str(widget.cget("anchor"))
                padx, pady = int(str(widget.cget("padx"))), int(str(widget.cget("pady")))
                x = padx if "w" in anchor else w - padx if "e" in anchor else w / 2
                y = pady if anchor.startswith("n") else h - pady if anchor.startswith("s") else h / 2
                wrap = int(str(widget.cget("wraplength")) or 0)
                canvas.create_text(x, y, text=widget.cget("text"), font=widget.cget("font"), fill=widget.cget("fg"),
                                   anchor=anchor, width=wrap if wrap > 1 else 0, justify=widget.cget("justify"))
                for sequence in widget.bind():
                    canvas.bind(sequence, widget.bind(sequence))
                canvas.configure(cursor=widget.cget("cursor"))
                state["parts"].append(canvas)
            elif kind in {"Label", "Button"} and (getattr(widget, "backdrop_image", None) or widget.cget("image")):
                # The label's own picture on its piece of the backdrop, as large as the picture, so the label keeps
                # its size (a larger one would grow it by its padding at every paint); a new size lays the original
                # again.
                image = getattr(widget, "backdrop_image", None)
                if not image or image not in widget.tk.splitlist(widget.tk.call("image", "names")):
                    image = str(widget.cget("image")).split()[0]
                iw, ih = int(widget.tk.call("image", "width", image)), int(widget.tk.call("image", "height", image))
                part = crop(dx + (w - iw) // 2, dy + (h - ih) // 2, iw, ih)
                part.tk.call(part.name, "copy", image, "-to", 0, 0, "-compositingrule", "overlay")
                widget.backdrop_image = image
                widget.configure(image=part)
            for child in children:
                lay(child)

        state["unready"] = False
        lay(body)
        if state["unready"] and body.winfo_exists():
            # A label not laid out yet: once more a moment later (the safeguard above still holds).
            state["size"] = None
            state["job"] = body.after(60, paint)

    def schedule(_event=None):
        if state["job"] is None and body.winfo_exists():
            state["job"] = body.after_idle(paint)

    body.bind("<Configure>", schedule, add="+")
    schedule()
    return outline


__all__ = ["backdrop", "faint_picture"]
