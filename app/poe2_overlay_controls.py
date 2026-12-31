"""Shared controls and the clickable areas of a guide that lets other mouse input through."""

from contextlib import contextmanager, nullcontext
from functools import lru_cache
import logging
import math
from queue import Empty, SimpleQueue
import re
import threading
from time import monotonic
import tkinter as tk
from tkinter import font as tkfont, ttk

from plattform import (IS_WINDOWS, drops_title_bar, forget_title_bar, hide_title_bar, in_window_procedure,
                       keep_children_drawn, move_with_mouse, title_double_click)
from poe2_build_import_interface_controls import bind_split, ground_of, photo, surface_grid, switch_grid  # noqa: F401
from poe2_overlay_theme_art import mix_color
from poe2_round_art import arrow_disc, as_font, corner, disc, draw_box, safe_inset, smooth_edges, solid, split_pill


# _tkinter's flags for one event: the windows' own and idle work, without waiting. Timers and the queues of other
# threads stay for the main loop.
WINDOW_AND_IDLE = 4 | 32 | 2
# Tk rebuilds a Windows window when its alpha returns to exactly 1; this one rounds to 255 of 255 as well.
OPAQUE = .9985 if IS_WINDOWS else 1


def settle_window(window, limit=1.0):
    """Lays out and draws what is under way now. Tk otherwise sizes, scales pictures and paints in several rounds of its
    main loop, each of them on screen."""
    end = monotonic() + limit
    window.update_idletasks()
    while window.winfo_exists() and monotonic() < end:
        if window.tk.dooneevent(WINDOW_AND_IDLE):
            continue
        window.winfo_pointerxy()  # a round trip: X11's answers to the last changes are here now
        if not window.tk.dooneevent(WINDOW_AND_IDLE):
            return


@contextmanager
def hidden_until_drawn(window):
    """A new window opens see-through and shows once the block is through, complete: before it is on screen Tk gives its
    content no size, so nothing in it can be drawn ahead."""
    if not IS_WINDOWS:
        window.wm_group(window)  # X11: Tk forgets the alpha of a window without its frame, this creates the frame
    window.attributes("-alpha", 0.0)
    try:
        yield
    finally:
        if window.winfo_exists():
            window.attributes("-alpha", OPAQUE)


class OneStep:
    """Changes an open window's content in one visible step: `with step():` lays a picture of the window over it, does
    the work, lets Tk size and draw everything below and takes the picture away. `finish` runs once the new sizes stand.
    The picture is a window of its own: taken off one within the window, the widgets below would draw in turn again.
    Without the backend's picture (tests) everything happens at once all the same, only uncovered.

    What the player types meanwhile takes effect once the change stands, in its order, as a step within this one; what
    they click on the picture goes to the widget below it once the picture is gone."""

    def __init__(self, window, native=None, finish=None):
        self.window, self.native, self.finish, self.open = window, native, finish, False
        self.again, self.clicks = False, []

    @contextmanager
    def __call__(self):
        if self.open or not self.window.winfo_viewable():
            self.again = True
            yield  # within another step, or before the window shows
            return
        self.open, cover = True, None
        self.clicks.clear()
        try:
            cover = self._cover()
            yield
            if self.window.winfo_exists():
                settle_window(self.window)
            self.again = self.finish is not None
            while self.again and self.window.winfo_exists():
                self.again = False  # a key pressed while the last sizes settle may change the page once more
                self.finish()
                settle_window(self.window)
        finally:
            self.open = False
            if cover is not None and cover.winfo_exists():
                cover.destroy()
        self._pass_clicks()

    def _pass_clicks(self):
        """The clicks the picture took, to what stands there now: queued, so after whatever began this step."""
        clicks, self.clicks = self.clicks, []
        if not clicks or not self.window.winfo_exists():
            return
        if self.window.focus_displayof() is None:
            self.window.focus_lastfor().focus_force()  # the click had given the keyboard to the picture
        for kind, button, x, y in clicks:
            below = self.window.winfo_containing(x, y)
            if below is not None and below.winfo_toplevel() == self.window:
                below.event_generate(f"<{kind}-{button}>", x=x - below.winfo_rootx(), y=y - below.winfo_rooty(),
                                     rootx=x, rooty=y, when="tail")

    def _cover(self):
        window, capture = self.window, getattr(self.native, "window_pixels", None)
        try:
            taken = capture(window, content=True) if capture else None
        except Exception:
            logging.debug("Fensterbild fehlt.", exc_info=True)
            taken = None
        if not taken:
            return None
        x, y, width, height, pixels = taken
        rgb = bytearray(width * height * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = pixels[2::4], pixels[1::4], pixels[0::4]
        image = tk.PhotoImage(master=window, data=b"P6 %d %d 255\n" % (width, height) + rgb, format="ppm")
        cover = tk.Toplevel(window, bd=0, highlightthickness=0)
        cover.withdraw()
        cover.overrideredirect(True)
        cover.transient(window)
        cover.geometry(f"{width}x{height}+{x}+{y}")
        label = tk.Label(cover, bd=0, padx=0, pady=0, highlightthickness=0)
        for kind in ("ButtonPress", "ButtonRelease"):
            for button in (1, 2, 3):
                label.bind(f"<{kind}-{button}>", lambda event, kind=kind: self.clicks.append(
                    (kind, event.num, event.x_root, event.y_root)))
        # Drawn in idle tasks alone, into windows that are there already: the event loop would also run the player's
        # next key, before the change this step is for (review, 26.12.2026).
        with hidden_until_drawn(cover):
            cover.attributes("-topmost", bool(window.attributes("-topmost")))
            cover.deiconify()
            cover.lift()
            cover.update_idletasks()
            label.place(x=0, y=0, width=width, height=height)
            cover.update_idletasks()
            label.image = image
            label.configure(image=image)
            cover.update_idletasks()
        cover.update_idletasks()
        cover.winfo_pointerxy()  # X11: a round trip, the picture is on screen now
        return cover


WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")
PATCH_RELEASE = "1.0"
PATCH_GOLD = "#e1c887"
# verified: done for 1.0. announced: follows the official notes, confirmation in the client pending.
# review: last checked for an older version, the 1.0 review is still open. legacy: retired with 1.0.
# The words as text lines show them ("1.0.0c ✓ Geprüft"); the badge puts the sign into its round seal.
PATCH_STATUS = {
    "verified": {"de": "✓ Geprüft", "hybrid": "✓ Verified", "en": "✓ Verified"},
    "announced": {"de": "Angekündigt", "hybrid": "Announced", "en": "Announced"},
    "review": {"de": "In Prüfung", "hybrid": "In Prüfung", "en": "In review"},
    "legacy": {"de": "Legacy", "hybrid": "Legacy", "en": "Legacy"},
    "removed": {"de": "Entfernt", "hybrid": "Entfernt", "en": "Removed"},
}
PATCH_SEAL = {"verified": "✓", "announced": "!", "review": "…", "legacy": "–", "removed": "–"}
# Fabi's B4 (18.12.2026): green once checked, amber while in review, no more gold capitals.
PATCH_ACCENT = {"verified": "#8fc27a", "announced": "#86d4b0", "review": "#e3a84c", "legacy": "#aaa49b",
                "removed": "#aaa49b"}


def split_patch(patch):
    """Separate the game version from a context such as a build or Companion version."""
    version, _, context = str(patch or "").partition("·")
    return version.strip(), context.strip()


def patch_verified(version, release=PATCH_RELEASE):
    """Whether content was checked against the full release or a later game version."""
    def parts(value):
        return tuple(int(part) for part in re.findall(r"\d+", value)[:3])

    return bool(parts(version)) and parts(version) >= parts(release)


def patch_status(patch, status=None):
    """An authored review status wins; otherwise content from before 1.0 is still in review."""
    if status in PATCH_STATUS:
        return status
    return "verified" if patch_verified(split_patch(patch)[0]) else "review"


def patch_word(state, language):
    """The status word without its sign, as the badge writes it beside its seal."""
    return PATCH_STATUS[state].get(language, PATCH_STATUS[state]["en"]).removeprefix("✓ ")


def patch_badge(parent, patch, language, *, base, text, font, px=lambda value: value, status=None):
    """The game version of a text and its 1.0 review status (Fabi's B4, 18.12.2026): one round capsule in two
    parts, the version on the left, the status on the right with a round seal (✓ checked, … in review), tinted
    green once checked and amber while in review. A canvas: its texts carry the tag "ink"."""
    version = split_patch(patch)[0]
    state = patch_status(patch, status)
    accent = PATCH_ACCENT[state]
    word = patch_word(state, language)
    font = as_font(parent, font)
    try:
        ground = "#%02x%02x%02x" % tuple(value // 257 for value in parent.winfo_rgb(parent.cget("bg")))
    except tk.TclError:
        ground = solid(str(parent.cget("bg"))) or base
    badge = tk.Canvas(parent, bg=ground, bd=0, highlightthickness=0)

    def size():
        return font.measure(version + word), font.metrics("linespace")

    def draw():
        badge.delete("all")
        line = font.metrics("linespace")
        height = line + 2 * px(1)
        seal = max(8, line - px(2))
        pad = px(6)
        split = font.measure(version) + 2 * pad
        width = split + px(3) + seal + px(4) + font.measure(word) + pad
        # No line around the capsule (Fabi, 18.12.2026: the thin frames do not render cleanly).
        picture = split_pill(parent, width, height, split, mix_color(base, text, .09), mix_color(base, accent, .16))
        mark = disc(parent, seal, accent)
        badge.configure(width=width, height=height)
        badge.create_image(0, 0, image=picture, anchor="nw", tags=("capsule",))
        badge.create_text(split / 2, height / 2, text=version, fill=mix_color(text, base, .12), font=font,
                          tags=("ink", "version"))
        left = split + px(3)
        badge.create_image(left, (height - seal) // 2, image=mark, anchor="nw", tags=("seal",))
        badge.create_text(left + seal / 2, height / 2, text=PATCH_SEAL[state], fill="#14161a",
                          font=(font.actual("family"), max(6, round(abs(font.actual("size")) * .8)), "bold"),
                          tags=("seal",))
        badge.create_text(left + seal + px(4), height / 2, text=word, anchor="w", fill=mix_color(accent, text, .45),
                          font=font, tags=("ink", "status"))
        badge.pictures = (picture, mark)
        badge.drawn_size = size()

    def fit_font():
        """The HUD's fonts follow its scale and the screen's DPI after a badge was drawn: then its text outgrew the
        capsule and the next chip covered "Verified" (Fabi, 18.12.2026). Draws it again at the font's size; True if
        it changed."""
        if not badge.winfo_exists() or size() == badge.drawn_size:
            return False
        draw()
        return True

    draw()
    badge.fit_font = fit_font
    badge.patch_verified = state == "verified"
    badge.patch_status = state
    badge.patch_texts = (version, word)
    return badge


def bind_wheel(widget, scroll):
    widget.bind("<MouseWheel>", lambda event: scroll(-int(event.delta / 120)))
    # Tk 9 can report different button numbers for the same bound wheel events.
    widget.bind("<Button-4>", lambda _: scroll(-1))
    widget.bind("<Button-5>", lambda _: scroll(1))


class TouchpadWheel:
    """Tk 9 reports every turn of the wheel that is no whole notch as <TouchpadScroll>: two fingers on a touchpad, a fine
    mouse wheel, a PC used from afar. No window of the Runbook listened to that, nothing scrolled (Fabi, 28.12.2026,
    in the Item-Finder's list of bases over RDP). Here the small turns add up to notches of <MouseWheel>, for the
    widget below the pointer and with the keys held, so that each window scrolls as with a mouse."""

    NOTCH, PAUSE = 120, .5

    def __init__(self, root):
        self.root, self.rest, self.at = root, 0, 0.0
        try:
            for name in ("Text", "Listbox", "Scrollbar", "TScrollbar", "Treeview", "TCombobox", "TNotebook", "TSpinbox"):
                root.unbind_class(name, "<TouchpadScroll>")  # Tk's own answer would come on top
            root.bind_all("<TouchpadScroll>", self.scroll)
        except tk.TclError:
            pass  # Tk 8.6 (Linux) knows only the wheel

    def turn(self, packed):
        """The whole notches a small turn completes, as the delta of <MouseWheel>. `packed`: sideways << 16 | upwards."""
        delta, now = (packed & 0xffff ^ 0x8000) - 0x8000, monotonic()
        if now - self.at > self.PAUSE or delta * self.rest < 0:
            self.rest = 0  # another turn, or back again
        self.at, self.rest = now, self.rest + delta
        whole = int(self.rest / self.NOTCH) * self.NOTCH
        self.rest -= whole
        return whole

    def scroll(self, event):
        if delta := self.turn(event.delta):
            # By its path: the list of an open choice (ttk's combobox) is Tk's own, tkinter knows no widget for it.
            self.root.tk.call("event", "generate", str(event.widget), "<MouseWheel>", "-delta", delta,
                              "-state", event.state, "-x", event.x, "-y", event.y,
                              "-rootx", event.x_root, "-rooty", event.y_root)


def detail_variant(compact, detailed, *, default_compact, overrides, key):
    """Select an authored view and offer a switch only for two distinct views."""
    if not (compact and detailed):
        return bool(compact), False
    return overrides.get(key, default_compact), compact != detailed


def detail_action(compact, language, toggle):
    if compact:
        label = "Explain in detail" if language == "en" else "Ausführlich erklären"
    else:
        label = "Show compact view" if language == "en" else "Kompakt anzeigen"
    return label, toggle


class _GuidePointerTarget:
    """Forward Windows overlay hit targets to the underlying widget."""

    focus_on_press = False

    def overlay_pointer(self, phase, event):
        if phase == "press" and self.focus_on_press:
            self.focus_force()
        event_name = {"press": "ButtonPress-1", "motion": "B1-Motion", "release": "ButtonRelease-1"}[phase]
        self.event_generate(f"<{event_name}>", x=event.x_root - self.winfo_rootx(),
                            y=event.y_root - self.winfo_rooty(), rootx=event.x_root, rooty=event.y_root)


class GuideSearchEntry(_GuidePointerTarget, tk.Entry):
    focus_on_press = True


class GuideNotesText(_GuidePointerTarget, tk.Text):
    focus_on_press = True


class GuideAreaTitle(_GuidePointerTarget, tk.Button):
    pass


def rounded_rect_points(left, top, right, bottom, radius):
    r = min(radius, (right - left) / 2, (bottom - top) / 2)
    return (left + r, top, right - r, top, right - r, top, right, top, right, top + r,
            right, bottom - r, right, bottom - r, right, bottom, right - r, bottom,
            left + r, bottom, left + r, bottom, left, bottom, left, bottom - r, left, top + r,
            left, top + r, left, top, left + r, top)


def arc_rect_points(left, top, right, bottom, radius, shrink=.5):
    """The outline of the rounded box draw_box paints from pixel left, top up to right, bottom, as a plain polygon
    with true circular corners, half a pixel inside its edge. A smooth (spline) polygon bulges past such corners."""
    radius = max(0, min(round(radius), (right - left) // 2, (bottom - top) // 2))
    if radius <= shrink:
        return (left, top, right, top, right, bottom, left, bottom)
    reach = radius - shrink
    steps = max(3, min(24, round(radius / 1.5)))
    points = []
    for cx, cy, start in ((left + radius, top + radius, 180), (right - radius, top + radius, 270),
                          (right - radius, bottom - radius, 0), (left + radius, bottom - radius, 90)):
        for step in range(steps + 1):
            angle = math.radians(start + 90 * step / steps)
            points += (cx + reach * math.cos(angle), cy + reach * math.sin(angle))
    return tuple(points)


class RoundedSurface(tk.Canvas):
    """Draw a smooth rounded edge around ordinary Tk content and controls (Design C).

    The corners are antialiased pictures, the straight parts plain rectangles. The inset keeps the square content
    frame inside the rounded edge, so a larger radius moves the content in a little."""

    def __init__(self, parent, *, bg, fill, border, radius=5, inset=3, border_inset=1):
        inset = safe_inset(radius, inset)
        minimum = 2 * inset + 2
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=minimum, height=minimum, takefocus=False)
        self.fill = fill
        self.border = border
        self.radius = radius
        self.inset = inset
        self.border_inset = border_inset
        self.overlay_control = None
        self.focus_color = None
        self.focused = False
        self.hovered = None
        self.pictures = []
        self.body = tk.Frame(self, bg=fill, bd=0, highlightthickness=0)
        # The outline of the card, kept for its size; the visible card is drawn smooth under the tag "surface".
        self.shape = self.create_polygon(0, 0, 0, 0, fill="", outline="", smooth=True, splinesteps=16,
                                         state="hidden")
        # Packing propagates the natural size even before this card becomes visible.
        self.body.pack(fill="x", expand=True, padx=inset, pady=inset)
        self.bind("<Configure>", self._layout)
        if isinstance(parent, FlowRow):
            self.body.bind("<Configure>", parent.reflow)

    def set_colors(self, *, bg=None, fill=None, border=None):
        # Every canvas configure resets the requested size to the minimum until pack passes the
        # content size up again. Callers that restyle on <Configure> would otherwise resize the
        # surface's parent back and forth and never settle.
        lit = bool(self.hovered)
        if self.hovered:
            rest, hover = self.hovered
            self.hovered = None
            self._recolor(hover, rest)
        if bg is not None and bg != self.cget("bg"):
            self.configure(bg=bg)
        if fill is not None:
            self.fill = fill
            if fill != self.body.cget("bg"):
                self.body.configure(bg=fill)
        if border is not None:
            self.border = border
        self._paint()
        if lit:
            # A restyle under the pointer (a click on a main tab restyles all of them) lit the card again once the
            # caller has set the button's new colours; else the blue flickered away and the pressed button stood
            # as a square in the card (Fabi, 18.12.2026).
            self.after_idle(self._relight)

    def _relight(self):
        try:
            if self.winfo_exists():
                self._hover(self._pointer_inside())
        except tk.TclError:
            pass

    def set_inset(self, inset, *, exact=False):
        """exact keeps the inset as given: for content in the card's own fill, whose square corners do not show
        against the rounded edge."""
        inset = inset if exact else safe_inset(self.radius, inset)
        if inset != self.inset:
            self.inset = inset
            self.body.pack_configure(padx=inset, pady=inset)
            self._layout()

    def activate(self, button, *, focus_color=None):
        self.overlay_control = button
        self.focus_color = focus_color
        self.configure(cursor="hand2")
        button.bind("<FocusIn>", lambda _: self._focus(True), add="+")
        button.bind("<FocusOut>", lambda _: self._focus(False), add="+")
        # The whole round card lights up under the pointer, not only the button's rectangle.
        for widget in (self, button):
            widget.bind("<Enter>", lambda _: self._hover(True), add="+")
            widget.bind("<Leave>", lambda event: self._hover(self._pointer_inside()), add="+")
        self.bind("<ButtonRelease-1>", lambda event: button.invoke()
                  if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height() else None)

    def _focus(self, focused):
        self.focused = focused
        self._paint()

    def _pointer_inside(self):
        try:
            x, y = self.winfo_pointerxy()
            left, top = self.winfo_rootx(), self.winfo_rooty()
            return left <= x < left + self.winfo_width() and top <= y < top + self.winfo_height()
        except tk.TclError:
            return False

    def _hover(self, inside):
        button = self.overlay_control
        if button is None or not button.winfo_exists():
            return
        if inside:
            if self.hovered or str(button.cget("state")) == "disabled":
                return
            try:
                hover = self._hex(button.cget("activebackground"))
            except tk.TclError:
                return
            rest = self._hex(self.fill)
            if not hover or not rest or hover == rest:
                return
            self.hovered = rest, hover
            self._recolor(rest, hover)
        elif self.hovered:
            rest, hover = self.hovered
            self.hovered = None
            self._recolor(hover, rest)

    def _recolor(self, old, new):
        """Swap the card's drawn fill, and the background of the content drawn in it, the button included: on
        Windows a Tk button shows its active colour only while pressed, so under the pointer its square stood out
        from the lit card (Fabi, 18.12.2026). self.fill keeps the resting colour."""
        stack = [self.body]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            # Tinted badges keep their own colour.
            if hasattr(widget, "card_backdrop_color"):
                continue
            try:
                if self._hex(widget.cget("bg")) == old:
                    widget.configure(bg=new)
            except tk.TclError:
                pass
        self._paint()

    def _paint(self):
        border = self.border
        if self.focused and self.overlay_control:
            border = self.focus_color or self.overlay_control.cget("highlightcolor")
        self.delete("surface")
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 2 * self.inset or height <= 2 * self.inset:
            self.pictures = []
            return
        edge = self.border_inset
        fill = self.hovered[1] if self.hovered else self._hex(self.fill)
        self.pictures = draw_box(self, edge, edge, width - edge, height - edge, self.radius, fill,
                                 self._hex(border), 1, tags=("surface",))
        self.tag_lower("surface")

    def _hex(self, color):
        if not color:
            return None
        if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
            return color
        try:
            return "#%02x%02x%02x" % tuple(value // 257 for value in self.winfo_rgb(color))
        except tk.TclError:
            return None

    def _layout(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 2 * self.inset or height <= 2 * self.inset:
            return
        edge = self.border_inset
        self.coords(self.shape, *rounded_rect_points(edge, edge, width - edge - 1, height - edge - 1, self.radius))
        self._paint()


def _hex_color(widget, color):
    if not color:
        return None
    if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
        return color
    try:
        return "#%02x%02x%02x" % tuple(value // 257 for value in widget.winfo_rgb(color))
    except tk.TclError:
        return None


class RoundBar(tk.Canvas):
    """A frame that draws a smooth rounded box behind the widgets gridded or packed into it: the tab and segment
    bars of Design C. It is their geometry master, so they stay its direct children."""

    # The box fills the whole bar, its edge on the outermost pixel (a native backdrop shades the same box).
    border_inset = 0

    def __init__(self, parent, *, bg, fill, border, radius=12, pad=3):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=1, height=1, takefocus=False)
        self.fill, self.border, self.radius, self.pad = fill, border, radius, pad
        self.pictures = []
        # A class tag, so callers that bind <Configure> to the bar itself do not replace the drawing.
        self.bindtags((str(self), "RoundBar", *self.bindtags()[1:]))
        # Once per Tk: bind_class never frees the command it replaces, one more per bar otherwise.
        if not self.bind_class("RoundBar", "<Configure>"):
            self.bind_class("RoundBar", "<Configure>", lambda event: event.widget._paint())

    def set_colors(self, *, bg=None, fill=None, border=None):
        if bg is not None and bg != self.cget("bg"):
            self.configure(bg=bg)
        if fill is not None:
            self.fill = fill
        if border is not None:
            self.border = border
        self._paint()

    @property
    def backdrop_radius(self):
        return min(self.radius, self.winfo_height() // 2)

    def _paint(self):
        self.delete("bar")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 4 or height < 4:
            self.pictures = []
            return
        self.pictures = draw_box(self, 0, 0, width, height, min(self.radius, height // 2),
                                 _hex_color(self, self.fill), _hex_color(self, self.border), 1, tags=("bar",))
        self.tag_lower("bar")


class AutoHideScrollbar(ttk.Scrollbar):
    """A grid-managed scrollbar that only appears for overflowing content."""

    def set(self, first, last):
        super().set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.grid_remove()
        else:
            self.grid()


class MarginScrollbar(ttk.Scrollbar):
    """A scrollbar over the empty right margin of its content, shown only while that overflows: the content keeps its
    width whether the bar shows or not."""

    def set(self, first, last):
        super().set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.place_forget()
        elif not self.winfo_manager():
            self.place(relx=1, rely=0, relheight=1, anchor="ne")


def smooth_image(widget, kind, *key):
    """A small antialiased picture shared by every settings control of one Tk interpreter."""
    root = widget._root()
    images = root.__dict__.setdefault("_settings_images", {})
    name = (kind, *key)
    if name not in images:
        if kind == "switch":
            width, height, track, knob, ground, on = key
            grid = switch_grid(width, height, track, knob, ground, on)
        else:
            diameter, fill, edge, ground = key
            grid = surface_grid(diameter, diameter, diameter / 2 - .5, fill, edge, ground)
        images[name] = photo(root, grid)
    return images[name]


class SettingsSwitch(tk.Frame):
    """A native checkbutton with either a state label or a descriptive row; bare: the pill alone, for a row that
    names it elsewhere."""

    @staticmethod
    def configure_style(style, theme, family, px):
        name = "Settings.Switch.TCheckbutton"
        style.layout(name, [("Button.padding", {"sticky": "nswe", "children": [
            ("Button.focus", {"sticky": "nswe", "children": [("Button.label", {"sticky": "w"})]})
        ]})])
        style.configure(name, background=theme.control, foreground=theme.text, focuscolor=theme.accent,
                        font=(family, -px(40 / 3)), padding=(px(2), px(3)))
        style.map(name, foreground=[("disabled", mix_color(theme.text, theme.control, 0.55))],
                  background=[("disabled", theme.control), ("!disabled", theme.control)])

    def __init__(self, parent, *, variable, language, px, descriptionvariable=None, bare=False, **options):
        super().__init__(parent)
        self.variable = variable
        self.language = language
        self.px = px
        self.theme = None
        self.description = None
        self.button = ttk.Checkbutton(self, variable=variable, style="Settings.Switch.TCheckbutton", **options)
        self.bare = bare
        indicator_width = px(36 if bare or descriptionvariable is not None else 69)
        self.indicator = tk.Canvas(self, width=indicator_width, height=px(24), bd=0, highlightthickness=0)
        if bare:
            self.indicator.pack()
            self.indicator.configure(takefocus=True)
            for key in ("<space>", "<Return>"):
                self.indicator.bind(key, lambda _event: self.button.invoke())
            for event in ("<FocusIn>", "<FocusOut>"):
                self.indicator.bind(event, self.draw)
        elif descriptionvariable is None:
            self.indicator.pack(side="left", padx=(0, px(6)))
            self.button.pack(side="left", anchor="w")
        else:
            self.columnconfigure(0, weight=1)
            self.button.grid(row=0, column=0, sticky="w")
            self.description = tk.Label(self, textvariable=descriptionvariable, bd=0, anchor="w", justify="left")
            self.description.grid(row=1, column=0, sticky="ew", padx=px(2))
            self.description.bind("<Configure>", lambda event: self.description.configure(wraplength=event.width))
            self.indicator.grid(row=0, column=1, rowspan=2, sticky="e", padx=(px(6), 0))
        self.indicator.bind("<ButtonRelease-1>", self._click_indicator)
        self.indicator.bind("<Motion>", self._indicator_cursor)
        self.traces = [(value, value.trace_add("write", self.draw)) for value in (variable, language)]

    def _indicator_hit(self, event):
        return (not self.button.instate(("disabled",)) and
                bool(self.indicator.find_overlapping(event.x, event.y, event.x + 1, event.y + 1)))

    def _click_indicator(self, event):
        if self._indicator_hit(event):
            self.button.invoke()

    def _indicator_cursor(self, event):
        cursor = "hand2" if self._indicator_hit(event) else "arrow"
        if self.indicator.cget("cursor") != cursor:
            self.indicator.configure(cursor=cursor)

    def state(self, states):
        self.button.state(states)
        if self.bare:
            self.indicator.configure(takefocus=self.button.instate(("!disabled",)))
        self.draw()

    def apply_theme(self, theme, family):
        self.theme, self.family = theme, family
        self.configure(bg=theme.control)
        self.indicator.configure(bg=theme.control)
        self.draw()

    def draw(self, *_):
        theme = self.theme
        if theme is None:
            return
        canvas, px = self.indicator, self.px
        enabled = bool(self.variable.get())
        disabled = self.button.instate(("disabled",))
        ground, field = theme.control, theme.field_color
        # The switch of the Build Import Interface: a smooth pill with its knob left (off) or right (on).
        # Colour direction B (Fabi, 18.12.2026): a switch that is on wears the website's blue, between the theme's
        # active and selection blue, with a light knob; off it stays grey.
        # Clearly blue since Fabi's word of 18.12.2026 ("Deutlich erkennbar von der Farbe").
        on_track = getattr(theme, "signal_color", None) or mix_color(theme.active, theme.selection_color, .5)
        track = on_track if enabled else mix_color(field, theme.text, .08)
        knob = theme.text if enabled else mix_color(theme.text, field, .45)
        if self.bare and canvas.focus_get() is canvas:
            track = mix_color(track, theme.text, .15)  # reached with the Tab key
        status_color = theme.accent if enabled else mix_color(theme.text, ground, 0.35)
        if disabled:
            knob, track, status_color = (mix_color(color, ground, 0.55) for color in (knob, track, status_color))
        cursor = "arrow" if disabled else "hand2"
        self.button.configure(cursor=cursor)
        canvas.configure(cursor="arrow")
        canvas.delete("all")
        y = px(12)
        image = smooth_image(canvas, "switch", px(34), px(18), track, knob, ground, enabled)
        canvas.create_image(px(1), y - px(18) // 2, image=image, anchor="nw")
        if self.description is None and not self.bare:
            off, on = ("Off", "On") if self.language.get() == "en" else ("Aus", "Ein")
            canvas.create_text(px(42), y, text=on if enabled else off, anchor="w", fill=status_color,
                               font=(self.family, -px(12)), tags="status")

    def destroy(self):
        for value, trace in self.traces:
            value.trace_remove("write", trace)
        super().destroy()


def set_command(widget, command):
    """configure(command=…) that frees the callback it replaces. Tk keeps every command a widget was given until the
    widget goes: the long-lived Back button collected one per page, each holding on to its page."""
    old = str(widget.cget("command"))
    widget.configure(command=command)
    if old and old in (widget._tclCommands or ()) and old != str(widget.cget("command")):
        widget.deletecommand(old)


def bind_own(widget, sequence, callback):
    """bind(sequence, add="+") for the events of `widget` itself, not those of the widgets inside it; `callback()`
    gets no event. A toplevel's binding runs for every widget inside it as well (Tk's bindtags), each time with an
    event parsed in Python: the 23 key traces with the options window as owner made closing it take half a second
    (VM, 20.12.2026). Here Tcl checks the widget, so Python runs once."""
    command = widget._register(callback)
    widget.tk.call("bind", widget._w, sequence, f'+if {{"%W" eq "{widget._w}"}} {{{command}}}')
    return command


def watch(owner, variable, callback):
    """trace_add that ends with `owner`. Tcl holds a trace callback, and whatever it reaches, until the trace is
    removed: one left on a variable keeps its whole page in memory (Dauertest 19.12.2026)."""
    trace = variable.trace_add("write", callback)

    def release():
        try:
            variable.trace_remove("write", trace)
        except tk.TclError:
            pass

    bind_own(owner, "<Destroy>", release)
    return trace


# Tk pictures, variables and fonts that a worker thread's garbage collection let go of, or one that started inside a
# window procedure (plattform.in_window_procedure): the Tk thread deletes them.
_FREED = SimpleQueue()
_TK_THREAD = None


def _in_tk_thread():
    """Whether a finalizer may call Tcl here: in the Tk thread, and not inside the pop-ups' window procedure, which
    Windows calls in the middle of Tcl (a Tcl call from there ended Python in the night suite of 21.12.2026)."""
    return (_TK_THREAD is None or threading.get_ident() == _TK_THREAD) and not in_window_procedure()


def _image_del(self, original=tk.Image.__del__):
    if _in_tk_thread():
        original(self)
    elif self.name:
        _FREED.put((self.tk.call, ("image", "delete", self.name)))
        self.name = None


def _unset_variable(app, name, commands):
    if app.getboolean(app.call("info", "exists", name)):
        app.globalunsetvar(name)
    for command in commands:
        app.deletecommand(command)


def _variable_del(self, original=tk.Variable.__del__):
    if _in_tk_thread():
        original(self)
    elif self._tk is not None:
        _FREED.put((_unset_variable, (self._tk, self._name, tuple(self._tclCommands or ()))))
        self._tclCommands = None


def _font_del(self, original=tkfont.Font.__del__):
    if _in_tk_thread():
        original(self)
    elif getattr(self, "delete_font", False):
        _FREED.put((self._call, ("font", "delete", self.name)))
        self.delete_font = False


def guard_tk_finalizers():
    """Let Tkinter's finalizers call Tcl only in this thread, the Tk thread; in any other one they queue the call for
    defer_tk_finalizers' drain. Without a root that drains them, as in tests whose threads may collect the closed
    windows of earlier tests (the market's requests, 20.12.2026: each picture waited a second for the main loop and
    failed, and every gc.collect meanwhile did nothing), the queued names wait for the next root that drains."""
    global _TK_THREAD
    if _TK_THREAD is None:
        _TK_THREAD = threading.get_ident()
        tk.Image.__del__, tk.Variable.__del__, tkfont.Font.__del__ = _image_del, _variable_del, _font_del


def defer_tk_finalizers(root, interval=500):
    """Free Tk objects in the Tk thread, whichever thread the garbage collector runs in.

    Tkinter's own __del__ calls Tcl. From another thread that call waits until the main loop has run it, so a
    collection in the hotkey thread, while the main thread waited for that thread in HotkeyUpdates.apply, hung both
    for good (reproduced in the VM, 20.12.2026). Here a finalizer outside the Tk thread only queues the name, and the
    Tk thread deletes it within `interval` ms."""
    guard_tk_finalizers()
    job = None

    def drain():
        nonlocal job
        while True:
            try:
                call, args = _FREED.get_nowait()
            except Empty:
                break
            try:
                call(*args)
            except Exception:  # deleted already, or its interpreter is gone; like tkinter's own Font.__del__
                pass
        job = root.after(interval, drain)

    def stop(event):
        # Tcl keeps a destroyed root's timers; without this one fired into a deleted command.
        if event.widget is root:
            root.after_cancel(job)

    job = root.after(interval, drain)
    root.bind("<Destroy>", stop, add="+")


# Drawn pictures kept per Tk root to be shown again. Every reader of these draws a picture that is missing.
PICTURE_CACHES = ("_atlas_looks", "_poe2_build_icon_cache", "_farm_tree_nodes", "_atlas_node_images", "_campaign_covers",
                  "_poe2_cover_cache", "_poe2_snug_cache", "_mod_icons")
PICTURES_MOST, PICTURES_LEFT = 2500, 1500


def _pictures(value):
    if isinstance(value, tk.Image):
        return [value]
    values = value.values() if isinstance(value, dict) else value if isinstance(value, (tuple, list)) else ()
    return [each for each in values if isinstance(each, tk.Image)]


def free_unused_pictures(root, interval=20_000, most=PICTURES_MOST, left=PICTURES_LEFT):
    """Lets go of kept pictures nobody shows once there are too many.

    Under Windows each picture of Tk holds a GDI object, shown or not, and a process that asks for its 10,001st ends
    without a word (sweep over all pages, 27.12.2026: 8,600 after 550 pages, most of them kept pictures). The oldest go
    first, and only those that were unused at the check before, too: a page being drawn has not shown its own yet."""
    job, idle = None, set()

    def used(picture):
        return root.tk.getboolean(root.tk.call("image", "inuse", picture.name))

    def check():
        nonlocal job
        try:
            look()
        finally:
            job = root.after(interval, check)

    def look():
        nonlocal idle
        count, now = len(root.tk.splitlist(root.tk.call("image", "names"))), set()
        if count > most:
            for name in PICTURE_CACHES:
                cache = root.__dict__.get(name) or {}
                for key, value in list(cache.items()):
                    pictures = _pictures(value)
                    if not pictures or any(map(used, pictures)):
                        continue
                    if (name, key) in idle and count > left:
                        del cache[key]
                        count -= len(pictures)
                    else:
                        now.add((name, key))
        idle = now

    def stop(event):
        if event.widget is root:
            root.after_cancel(job)

    job = root.after(interval, check)
    root.bind("<Destroy>", stop, add="+")


def round_corners(widget, radius, fill, ground, edge=None, lit=None, focus=None, corners=("nw", "ne", "se", "sw")):
    """Round corners in colours the caller names (_round_corners), instead of those round_off reads."""
    widget.round_own = False
    _round_corners(widget, radius, fill, ground, edge, lit, focus, corners)


def _round_corners(widget, radius, fill, ground, edge, lit, focus, corners=("nw", "ne", "se", "sw")):
    """Design C for a flat widget that stays as it is: four small pictures round off its corners, over its ring.
    With lit, the corners follow the pointer's hover colour; with focus, the ring colour of a focused field. corners
    names the ones to round, the others stay square (the top and the bottom of the menu block)."""
    marks = getattr(widget, "round_marks", None)
    if marks is None:
        marks = widget.round_marks = [tk.Label(widget, bd=0, padx=0, pady=0, highlightthickness=0, takefocus=False)
                                      for _ in range(4)]
        if isinstance(widget, (tk.Button, tk.Label)):
            keep_children_drawn(widget)

        def paint(colour=None):
            colour = colour or (widget.round_lit if widget.round_hover and widget.round_lit else widget.round_fill)
            focused = widget.round_focus and widget.focus_get() is widget
            for mark, which in zip(widget.round_marks, ("nw", "ne", "se", "sw")):
                with smooth_edges() if getattr(widget, "round_smooth", False) else nullcontext():
                    mark.image = corner(widget, widget.round_radius, colour,
                                        widget.round_focus if focused else widget.round_edge, 1, which)
                mark.configure(image=mark.image, bg=widget.round_ground, cursor=widget.cget("cursor"))

        def hover(inside):
            widget.round_hover = inside
            paint()
            # On Windows a Tk button shows its active colour only while pressed: under the pointer the lit corners
            # stood around a grey square (Fabi, 18.12.2026). The button takes the lit colour itself.
            if widget.round_lit and isinstance(widget, tk.Button):
                widget.round_lighting = True
                try:
                    widget.configure(bg=widget.round_lit if inside else widget.round_fill)
                except tk.TclError:
                    pass
                widget.round_lighting = False

        widget.round_paint, widget.round_hover = paint, False
        widget.bind("<Enter>", lambda _e: hover(True), add="+")
        widget.bind("<Leave>", lambda _e: hover(False), add="+")
        widget.bind("<FocusIn>", lambda _e: paint(), add="+")
        widget.bind("<FocusOut>", lambda _e: paint(), add="+")
        def hand_on(name):
            return lambda event: widget.event_generate(
                name, x=event.x_root - widget.winfo_rootx(), y=event.y_root - widget.winfo_rooty(),
                rootx=event.x_root, rooty=event.y_root)

        for mark in marks:
            # A click on a corner belongs to the widget below it.
            mark.round_of = widget
            if hasattr(widget, "invoke"):
                mark.bind("<ButtonRelease-1>", lambda _e: str(widget.cget("state")) != "disabled" and widget.invoke())
            else:
                for name in ("<Button-1>", "<ButtonRelease-1>", "<Button-2>"):
                    mark.bind(name, hand_on(name))
    widget.round_radius, widget.round_fill, widget.round_ground = max(2, radius), fill, ground
    widget.round_edge, widget.round_lit, widget.round_focus = edge, lit, focus
    widget.round_paint()
    for mark, (relx, rely, anchor) in zip(marks, ((0, 0, "nw"), (1, 0, "ne"), (1, 1, "se"), (0, 1, "sw"))):
        if anchor in corners:
            mark.place(relx=relx, rely=rely, anchor=anchor, bordermode="outside")
        else:
            mark.place_forget()


def square_corners(widget):
    """Take round_corners off a widget again."""
    for mark in getattr(widget, "round_marks", ()):
        mark.place_forget()


def _clear_edge(button):
    """The pixels between the side of a button or a label and its words: as far a corner may reach without covering
    them."""
    edge = sum(button.winfo_pixels(button.cget(option)) for option in ("padx", "bd", "highlightthickness"))
    if str(button.cget("anchor")) != "center":
        return edge
    if not int(button.cget("width")):
        return edge + max(0, button.winfo_width() - button.winfo_reqwidth()) // 2
    if (image := str(button.cget("image"))) and (not button.cget("text") or str(button.cget("compound")) == "none"):
        return max(edge, (button.winfo_width() - button.tk.getint(button.tk.call("image", "width", image))) // 2)
    return edge


def overwrite_on_click(field):
    """The first click into a field with a number marks it: what one types takes its place (Fabi, 28.12.2026). A second
    click sets the cursor, a drag marks what it covers, a double click all of it, "2,7" as well."""
    slip = 4  # pixels a hand moves in a click

    def mark(_event=None):
        if not re.fullmatch(r"[\s\d.,+%-]*\d[\s\d.,+%-]*", field.get()):
            return None
        field.selection_range(0, "end")
        field.icursor("end")
        return "break"

    def press(event):
        field.fresh = event.x if field.focus_get() is not field else None

    def release(event):
        if field.fresh is not None and abs(event.x - field.fresh) <= slip:
            mark()
        field.fresh = None

    field.fresh = None
    field.bind("<Button-1>", press, add="+")
    field.bind("<ButtonRelease-1>", release, add="+")
    field.bind("<Double-Button-1>", mark, add="+")
    return field


def round_off(widget, radius, *, ground=None, smooth=False):
    """Rounds a flat button or frame where it stands (Fabi, 22.12.2026, L289: no square buttons and frames). Its fill,
    its ring and the fill under the pointer are read once it has its size, so a caller may style it after this call.
    The corners of a button or a chip end where its words begin (23.12.2026: "Evasion Rating" lost the edges of its
    first and last letter in the price check). What has a picture of its own (a pill), or neither fill nor ring,
    stays as it is, and round_corners takes over from here for good. widget.round_again() reads the colours again.
    smooth: the ground is solid also in the see-through HUD windows, so the corners keep their half tones there."""
    def colour(option):
        return "#%02x%02x%02x" % tuple(part // 257 for part in widget.winfo_rgb(widget.cget(option)))

    def fit(_event=None):
        if getattr(widget, "pill_images", None) or not widget.round_own:
            return
        master = widget.nametowidget(widget.winfo_parent())
        try:
            below = "#%02x%02x%02x" % tuple(part // 257 for part in widget.winfo_rgb(ground or master.cget("bg")))
        except tk.TclError:  # a ttk parent
            return
        height = widget.winfo_height() if widget.winfo_height() > 1 else widget.winfo_reqheight()
        button = isinstance(widget, tk.Button)
        clear = _clear_edge(widget) if isinstance(widget, (tk.Button, tk.Label)) else radius
        size = widget.backdrop_corners = max(2, min(height // 2, radius, clear))
        fill = widget.round_base or colour("bg")
        ring = widget.winfo_pixels(widget.cget("highlightthickness"))
        edge = colour("highlightbackground") if ring else fill
        lit = colour("activebackground") if button else None
        focus = colour("highlightcolor") if ring and not isinstance(widget, tk.Frame) else None
        look = size, below, fill, edge, lit, focus
        if widget.round_look == look:
            return
        widget.round_look = look
        if fill == below and edge in (fill, below):
            square_corners(widget)
            return
        _round_corners(widget, size, fill, below, edge if edge != fill else None, lit, focus or None)
        for mark in widget.round_marks:
            mark.lift()

    widget.round_smooth = smooth
    widget.round_own, widget.round_base, widget.round_look, widget.round_again = True, None, None, fit
    # As a tag of its own: many callers bind <Configure> of their button anew for the line breaks of its label.
    root = widget._root()
    if not getattr(root, "round_off_bound", False):
        root.round_off_bound = True
        root.bind_class("RoundOff", "<Configure>", lambda event: event.widget.round_again())
    if "RoundOff" not in (tags := widget.bindtags()):
        widget.bindtags((*tags, "RoundOff"))
    return widget


def round_picker(box, radius):
    """Round corners for a ttk drop-down in the colours of its style (Fabi, 22.12.2026, L289)."""
    style, name = ttk.Style(box), str(box.cget("style"))
    fill, edge = (str(style.lookup(name, option)) for option in ("fieldbackground", "bordercolor"))
    if not fill or not edge:  # a style without colours of its own
        return
    round_corners(box, radius, fill, box.nametowidget(box.winfo_parent()).cget("bg"), edge, None,
                  str(style.lookup(name, "bordercolor", ("focus",))))
    for mark in box.round_marks:
        mark.bind("<Button-1>", lambda _event: box.event_generate("<Down>"))


class RoundButton(tk.Button):
    """A flat button with round corners that follow its colours (round_off)."""

    def __init__(self, parent, *, radius, ground=None, smooth=False, **options):
        super().__init__(parent, **options)
        round_off(self, radius, ground=ground, smooth=smooth)

    def configure(self, cnf=None, **options):
        result = super().configure(cnf, **options)
        changed = {**cnf, **options} if isinstance(cnf, dict) else options
        # The light under the pointer (round_corners) is no new colour of the button.
        if not getattr(self, "round_lighting", False) and not COLOURS.isdisjoint(changed):
            if fill := changed.get("bg", changed.get("background")):
                self.round_base = "#%02x%02x%02x" % tuple(part // 257 for part in self.winfo_rgb(fill))
            if self.winfo_width() > 1:  # before that, its first <Configure> rounds it once with all its colours
                self.round_again()
        return result

    config = configure


COLOURS = frozenset(("bg", "background", "activebackground", "highlightbackground", "highlightcolor",
                     "highlightthickness", "padx", "image"))


class ScrollArrows(tk.Frame):
    """Page controls for content that exceeds the available height."""

    def __init__(self, parent, view, background, accent, *, inset=4, inline=False, size=None):
        super().__init__(parent, bg=background)
        self.view = view
        self.inset = inset
        self.inline = inline
        # Design C: two round discs with a drawn chevron instead of the old ▲ ▼ font signs.
        self.size = size or max(20, round(28 * self.winfo_fpixels("1i") / 96))
        self.buttons = []
        for direction in (-1, 1):
            button = tk.Button(self, relief="flat", bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2",
                               command=lambda d=direction: self.page(d))
            button.direction, button.enabled, button.discs = direction, True, ()
            button.pack(side="left", padx=(0, max(2, self.size // 7)) if direction < 0 else 0)
            self.buttons.append(button)
        self.colors(background, accent)

    def page(self, direction):
        if self.buttons[direction > 0].enabled:
            self.view.yview_scroll(direction, "pages")

    def colors(self, background, accent):
        # The discs float over the content, so the frame takes the ground they stand on.
        ground = self.master.cget("bg") if str(self.master.cget("bg")).startswith("#") else background
        self.configure(bg=ground)
        # Without rings (Fabi, 22.12.2026); the fill sets the discs off the content below them.
        fill = mix_color(background, accent, .16)
        quiet = mix_color(background, accent, .1)
        for button in self.buttons:
            lit = arrow_disc(self, self.size, button.direction, fill, fill, accent)
            dim = arrow_disc(self, self.size, button.direction, quiet, quiet, mix_color(accent, background, .62))
            button.discs = (lit, dim)
            button.configure(bg=ground, activebackground=ground, image=lit if button.enabled else dim)

    def enable(self, button, enabled):
        """A disabled Tk button stipples its picture, so a page button only dims its disc."""
        if button.enabled != enabled:
            button.enabled = enabled
            button.configure(image=button.discs[not enabled], cursor="hand2" if enabled else "arrow")

    def extent(self, first, last, *, manage=True):
        above, below = float(first) > 0.00001, float(last) < 0.99999
        if above or below:
            if manage and not self.winfo_manager():
                if self.inline:
                    self.grid(row=0, column=1, sticky="se", padx=(self.inset, 0))
                else:
                    self.place(relx=1, rely=1, x=-self.inset, y=-3, anchor="se")
            if manage:
                self.lift()
            for button, enabled in zip(self.buttons, (above, below)):
                self.enable(button, enabled)
        elif manage and self.winfo_manager():
            if self.inline:
                self.grid_remove()
            else:
                self.place_forget()


class BrassSlider(tk.Canvas):
    """Integer slider with a bevelled thumb and keyboard control.

    command(value) comes when the thumb is let go, or KEYS_SETTLE after the last key: every value on the way would lay
    the windows out again and hold the thumb up (Fabi, 26.12.2026). moving(value) follows the thumb meanwhile."""

    KEYS_SETTLE = 300  # ms

    def __init__(self, parent, low, high, initial, command, px, moving=None):
        super().__init__(parent, width=px(140), height=px(26), bg="#151515",
                         highlightthickness=1, highlightbackground="#151515",
                         highlightcolor="#a39069", bd=0, takefocus=True, cursor="hand2")
        self.low, self.high = low, high
        self.value = initial
        self.command, self.moving = command, moving
        self.held = None  # the value before the thumb was taken, until the new one counts
        self.settling = None
        self.disabled = False
        self.colors = ("#64573f", "#24211e", "#a68f61", "#8a7752", "#dfcca0", "#e3d5b1")
        self.px = px
        self.thumb = "diamond"
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.pick)
        self.bind("<B1-Motion>", self.pick)
        self.bind("<ButtonRelease-1>", self.settle)
        for key, delta in (("Left", -1), ("Right", 1), ("Down", -1), ("Up", 1)):
            self.bind("<" + key + ">", lambda event, d=delta: self.step(self.value + d))
        self.bind("<Home>", lambda event: self.step(self.low))
        self.bind("<End>", lambda event: self.step(self.high))
        self.bind("<FocusOut>", self.settle)
        self.bind("<Destroy>", self._gone)

    def state(self, states):
        """As ttk's: ["disabled"] greys it out and holds it, ["!disabled"] brings it back."""
        disabled = "disabled" in states
        if disabled != self.disabled:
            self.disabled = disabled
            self.configure(cursor="arrow" if disabled else "hand2", takefocus=not disabled)
            self.draw()

    def move(self, value):
        """The thumb goes to a value from the player, which counts once it settles; a greyed out one stays."""
        if self.disabled:
            return
        if self.held is None:
            self.held = self.value
        value = max(self.low, min(self.high, round(value)))
        if self.value != value:
            self.value = value
            self.draw()
            if self.moving:
                self.moving(value)

    def step(self, value):
        """A key: held down it runs, so its value counts after a short pause."""
        self.move(value)
        if self.settling:
            self.after_cancel(self.settling)
        self.settling = self.after(self.KEYS_SETTLE, self.settle)
        return "break"

    def _gone(self, _event):
        """The options were closed before the last key settled: its value counts all the same."""
        if self.settling:
            self.after_cancel(self.settling)
            self.settling = None
            if self.held not in (None, self.value):
                value, self.held = self.value, None
                self._root().after_idle(lambda: self.command(value))

    def settle(self, _event=None):
        """The thumb was let go: its value counts now."""
        if self.settling:
            self.after_cancel(self.settling)
            self.settling = None
        before, self.held = self.held, None
        if before is not None and before != self.value:
            self.command(self.value)

    def set(self, value, *, notify=True):
        value = max(self.low, min(self.high, round(value)))
        if self.held is not None:
            # In the player's hand: the thumb stays there, only what it is measured against changes.
            self.held = value
            return "break"
        if self.value != value:
            self.value = value
            self.draw()
            if notify:
                self.command(value)
        return "break"

    def pick(self, event):
        if self.disabled:
            return
        self.focus_set()
        margin = self.px(9)
        width = max(1, self.winfo_width() - 2 * margin)
        self.move(self.low + (event.x - margin) * (self.high - self.low) / width)

    def apply_theme(self, theme):
        self.configure(bg=theme.panel, highlightbackground=theme.panel,
                       highlightcolor=mix_color(theme.accent, theme.panel, .35))
        # The filled part and the knob in the clear blue of the options (Fabi, 18.12.2026).
        signal = getattr(theme, "signal_color", None) or theme.accent
        self.colors = (theme.edge, theme.control, signal, theme.active, theme.accent, theme.text)
        self.ground, self.field = theme.panel, theme.field_color
        self.thumb = theme.treatment.slider_thumb
        self.draw()

    def draw(self, event=None):
        self.delete("all")
        pad = self.px(9)
        right = max(pad + 1, self.winfo_width() - pad)
        y = self.winfo_height() // 2
        x = pad + (right-pad) * (self.value-self.low) / max(1, self.high-self.low)
        edge, track, fill, handle, outline, light = self.colors
        ground = getattr(self, "ground", None)
        if ground is not None:
            # The slider of the Build Import Interface: a smooth rounded track, filled up to a round knob.
            px = self.px
            rest = mix_color(self.field, self.colors[5], .14)
            if self.disabled:
                fill, rest = mix_color(fill, ground, .6), mix_color(rest, ground, .5)
            height = max(5, px(6)) | 1
            top = y - height // 2
            for start, end, color in ((pad, right, rest), (pad, x, fill)):
                if end - start >= 1:
                    self.create_rectangle(start, top, end, top + height, fill=color, outline="")
                cap = smooth_image(self, "disc", height, color, color, ground)
                self.create_image(start, y, image=cap)
            self.create_image(right, y, image=smooth_image(self, "disc", height, rest, rest, ground))
            self.create_image(x, y, image=smooth_image(self, "disc", height, fill, fill, ground))
            size = px(16) | 1
            ring = mix_color(fill, "#ffffff", .25)
            self.create_image(x, y, image=smooth_image(self, "disc", size, fill, ring, ground))
            return
        if self.thumb == "diamond":
            self.create_line(pad, y, right, y, width=self.px(7), fill=edge, capstyle="round")
            self.create_line(pad, y, right, y, width=self.px(5), fill=track, capstyle="round")
            self.create_line(pad, y, x, y, width=self.px(3), fill=fill, capstyle="round")
            w, h = self.px(5), self.px(8)
            self.create_polygon(x-w, y, x, y-h, x+w, y, x, y+h, fill=handle, outline=outline)
            self.create_polygon(x-w+1, y, x, y-h+1, x, y, fill=light, outline="")
            return

        self.create_line(pad, y, right, y, width=self.px(2), fill=edge)
        self.create_line(pad, y, x, y, width=self.px(2), fill=fill)
        w, h = self.px(5), self.px(7)
        if self.thumb == "dot":
            self.create_oval(x-w, y-w, x+w, y+w, fill=fill, outline="")
        elif self.thumb == "chamfer":
            notch = self.px(3)
            self.create_polygon(x-w, y-h+notch, x-w+notch, y-h, x+w, y-h, x+w, y+h-notch,
                                x+w-notch, y+h, x-w, y+h, fill=handle, outline=outline)
        elif self.thumb == "block":
            self.create_rectangle(x-w, y-h, x+w, y+h, fill=fill, outline="")
        elif self.thumb == "bar":
            self.create_line(x, y-h, x, y+h, fill=fill, width=self.px(3))
        elif self.thumb == "tally":
            self.create_rectangle(x-w, y-h, x+w, y+h, fill=handle, outline=outline)
            self.create_line(x, y-h+2, x, y+h-2, fill=outline)



class SearchCategories(tk.Frame):
    """Keep category positions aligned and reserve room for the actual search results."""

    def __init__(self, parent, guide, labels, current, select, caption):
        super().__init__(parent, bg=guide.hud_bg)
        self.gap = guide._icon_pixels(3)
        self.columns = None
        theme = guide.theme
        self.buttons = []
        for index, label in enumerate(labels):
            button = guide.small_button(self, label, lambda i=index: select(i))
            button.configure(padx=guide._icon_pixels(5), pady=guide._icon_pixels(3))
            if index == current:
                button.configure(bg=theme.selection_color, fg=theme.selection_text,
                                 activebackground=theme.selection_color, activeforeground=theme.selection_text,
                                 highlightbackground=theme.accent)
            self.buttons.append(button)

        self.compact = tk.Frame(self, bg=theme.panel)
        self.compact.columnconfigure(1, weight=1)
        self.caption = tk.Label(self.compact, text=caption, bg=theme.panel, fg=theme.accent,
                                font=guide.ui_font(9, "bold"), padx=2 * self.gap)
        self.caption.grid(row=0, column=0)
        self.picker = ttk.Combobox(self.compact, values=labels, state="readonly", width=1,
                                   font=guide.ui_font(9, "bold"), style="Atlas.TCombobox")
        if current is not None:
            self.picker.current(current)
        self.picker.bind("<<ComboboxSelected>>", lambda event: select(self.picker.current()))
        self.picker.grid(row=0, column=1, sticky="ew")
        round_picker(self.picker, guide.layout.px(8))
        self.picker_fonts = []
        for points in range(9, 4, -1):
            font = guide.ui_font(points, "bold")
            self.picker_fonts.append((font, max(font.measure(label) for label in labels)))
        self.picker_inset = self.picker.winfo_reqwidth() - guide.ui_font(9, "bold").measure("0") + self.gap

    def fit(self, width, body_height):
        widths = [b.winfo_reqwidth() for b in self.buttons]
        row_height = max(b.winfo_reqheight() for b in self.buttons)
        count = len(widths)
        columns = 0
        for candidate in (8, 4, 2):
            if candidate > count:
                continue
            # The longest label sets its column's minimum across all rows.
            needed = sum(max(widths[i::candidate]) for i in range(candidate)) + (candidate - 1) * self.gap
            rows = (count + candidate - 1) // candidate
            # Allow for the search action and at least three lines below the filters.
            if needed <= width and (rows + 4) * row_height + rows * self.gap <= body_height:
                columns = candidate
                break
        if not columns:
            room = width - self.picker_inset
            if self.caption.winfo_reqwidth() + self.picker_fonts[0][1] <= room:
                if not self.caption.winfo_manager():
                    self.caption.grid()
                room -= self.caption.winfo_reqwidth()
            elif self.caption.winfo_manager():
                self.caption.grid_remove()
            font = next((font for font, needed in self.picker_fonts if needed <= room), self.picker_fonts[-1][0])
            if str(self.picker.cget("font")) != str(font):
                self.picker.configure(font=font)
        if columns == self.columns:
            return
        for col in range(self.columns or 0):
            self.columnconfigure(col, weight=0)
        self.columns = columns
        if not columns:
            for button in self.buttons:
                button.grid_remove()
            self.compact.grid(row=0, column=0, sticky="ew")
            self.columnconfigure(0, weight=1)
            return
        self.compact.grid_remove()
        for col in range(columns):
            self.columnconfigure(col, weight=1)
        for index, button in enumerate(self.buttons):
            row, col = divmod(index, columns)
            button.grid(row=row, column=col, sticky="nsew",
                        padx=(0, self.gap if col + 1 < columns else 0), pady=(self.gap if row else 0, 0))


class FlowRow(tk.Frame):
    """Wrap controls within the width already assigned by the surrounding pane."""

    def __init__(self, parent, *, bg, gap=4, distribute=False, max_columns=None, balance=False):
        super().__init__(parent, bg=bg, height=1)
        self.distribute = distribute
        self.max_columns = max_columns
        self.balance = balance
        self.gap = gap
        self.pending = None
        self.bind("<Configure>", self.reflow)

    def reflow(self, event=None):
        if self.pending is None:
            self.pending = self.after_idle(self._layout)

    def _layout(self):
        self.pending = None
        available = self.winfo_width()
        if available <= 1:
            return
        # A card's faint backdrop (poe2_area_backdrop) lies under the row's own children, not in its flow.
        children = [child for child in self.winfo_children() if not getattr(child, "backdrop_part", False)]
        # A child drawn to the size of its font (a patch badge) draws itself again once the font changed size; its
        # new width counts once Tk passed it on, so the row lays itself out again then.
        refitted = [fit() for child in children if callable(fit := getattr(child, "fit_font", None))]
        if any(refitted):
            self.reflow()
        if self.distribute and children:
            minimum = max(child.winfo_reqwidth() for child in children)
            columns = max(1, min(len(children), self.max_columns or len(children),
                                 (available + self.gap) // (minimum + self.gap)))
            if self.balance:
                rows = (len(children) + columns - 1) // columns
                columns = (len(children) + rows - 1) // rows
            height = max(child.winfo_reqheight() for child in children)
            for start in range(0, len(children), columns):
                row = children[start:start+columns]
                cells = columns if self.max_columns else len(row)
                usable = available - self.gap * (cells-1)
                for i, child in enumerate(row):
                    left = i * usable // cells
                    right = (i+1) * usable // cells
                    child.place(x=left+i*self.gap, y=(start//columns)*(height+self.gap),
                                width=right-left, height=height)
            total = ((len(children)-1)//columns+1)*(height+self.gap)-self.gap
            if int(self.cget("height")) != total:
                self.configure(height=total)
            return
        x, rows = 0, [[]]
        for child in children:
            width = min(available, child.winfo_reqwidth())
            if x and x + width > available:
                x = 0
                rows.append([])
            rows[-1].append((child, x, width, child.winfo_reqheight()))
            x += width + self.gap
        y = 0
        for row in rows:
            row_height = max((height for *_, height in row), default=0)
            for child, x, width, height in row:  # chips of unlike height share one middle line
                child.place(x=x, y=y + (row_height - height) // 2, width=width, height=height)
            y += row_height + self.gap
        height = max(1, y - self.gap)
        if int(self.cget("height")) != height:
            self.configure(height=height)

    def destroy(self):
        self.unbind("<Configure>")
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        super().destroy()


# The Runbook's brand on its pop-ups (Fabi, 20.12.2026): "Wir brauchen unser Branding noch oben in den Titeln aller
# Pop-up-Fenster ... Damit das immer auch, wenn das auf Twitch gezeigt wird, zu sehen ist. Weil sonst fragen die Leute
# immer, hey, was ist das für ein Tool?" The icon, "Buildschmiede Runbook", a sand dot and the function. The sand is the
# website's accent (colour direction B, the theme's `primary`); the dot is the only sand in the line.
BRAND_SAND = "#b9a482"
# The sand dot between brand and function, in logical pixels: a drawn disc, round and full at every font size (Fabi,
# 20.12.2026: "etwas fettere Schriftart"; the "•" of the font stayed thin beside the bold words).
BRAND_DOT_SIZE = 9
BRAND_ICON = "topics/runbook-brand.png"
# The icon beside the brand, in logical pixels: as high as the brand and the quiet line under it together (Fabi,
# 20.12.2026: "Icon entsprechend auch etwas größer noch").
BRAND_ICON_SIZE = 38
# The writing of the brand line, in points (Fabi, 20.12.2026: "etwas fettere Schriftart ... wirkt etwas flach und dünn").
BRAND_POINTS = 13
# A font's heaviest cut, where the system has it as a family of its own ("Segoe UI Black" on Windows, "Noto Sans
# Black" on Linux); Tk itself only knows normal and bold.
HEAVY_CUTS = (" Black", " Heavy", " ExtraBold", " Extra Bold", " UltraBold")
_heavy_families = {}


def brand_title(name, *details):
    """The system's title of a Runbook pop-up: "Buildschmiede Runbook · Preis-Check" in the taskbar, Alt+Tab and OBS's
    window capture, the brand first. The HUD's own windows (plattform GUIDE_WINDOWS: the Runbook finds them by their
    title) and the speedrun timer (OBS's window capture finds it by its title) keep theirs."""
    from poe2_overlay_version import APP_NAME

    return " · ".join(str(part) for part in (APP_NAME, name, *details) if part)


def brand_icon(master, size):
    """The Runbook's icon (the book of the HUD's brand) as a picture `size` pixels square; None without its art."""
    from poe2_build_art import build_icon

    return build_icon(master, BRAND_ICON, size)


def brand_sand(theme):
    """The sand of the brand's dot in the theme: its main button's colour where it has one, else the website's."""
    return getattr(theme, "primary", None) or BRAND_SAND


def heavy_font(widget, family, size):
    """`family` in its heaviest cut at `size` (points, or pixels when negative): the Black family where the system has
    one ("Segoe UI Black"), else Tk's bold a point larger, as Tk itself knows only normal and bold."""
    if family not in _heavy_families:
        names = {name.lower(): name for name in tkfont.families(widget)}
        _heavy_families[family] = next((names[(family + cut).lower()] for cut in HEAVY_CUTS
                                        if (family + cut).lower() in names), None)
    heavy = _heavy_families[family]
    return (heavy, size) if heavy else (family, _grown(size, 1), "bold")


def _grown(size, points):
    """A font size (points, or pixels when negative) `points` points larger; smaller for negative `points`."""
    return size + points if size > 0 else size - round(points * 4 / 3)


def _font_parts(font):
    """Family and size of a font given as a tuple or a tkinter Font."""
    if isinstance(font, tkfont.Font):
        return font.cget("family"), font.cget("size")
    return font[0], font[1]


class BrandTitle(tk.Frame):
    """The brand line on top of a Runbook pop-up: the icon, "Buildschmiede Runbook", a sand dot and the function
    ("Preis-Check", "Atlas-Planer"). It is what the stream shows: the OBS page reads each window's content, not the
    system's title bar (StandaloneOverlay._stream_frame). Grey ground, no frame or ring, the writing white.

    What a window adds (its league, an item's name) goes into `detail`, a quiet second line under the name that shows
    once show_detail() is called; the icon then spans both lines. font: a callable (points, weight) giving the
    window's own fonts, such as the HUD's ui_font. The brand stands in the font's heaviest cut, the function bold.
    fit() keeps the line inside a narrow window: up to STEPS points smaller, else the function moves to a line of its
    own under the brand and `detail` one further down (stacked=True puts it there from the start).
    """

    STEPS = 2

    def __init__(self, parent, name, *, px=round, family="TkDefaultFont", heading_family=None, text="#f0ede7",
                 sand=BRAND_SAND, points=BRAND_POINTS, icon=BRAND_ICON_SIZE, bg=None, font=None, stacked=False):
        from poe2_overlay_version import APP_NAME

        bg = bg or parent.cget("bg")
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0)
        self.px = px
        if font:
            family, points = _font_parts(font(points, "bold"))
            heading_family = None
        self.family, self.heading_family, self.size = family, heading_family or family, points
        self.image = brand_icon(self, px(icon)) if icon else None
        self.mark = tk.Label(self, image=self.image or "", bg=bg, bd=0, padx=0, pady=0)
        if self.image is not None:
            self.mark.grid(row=0, column=0, rowspan=3, sticky="w", padx=(0, px(9)))
        line = self.line = tk.Frame(self, bg=bg)
        line.grid(row=0, column=1, sticky="w")
        self.sand = sand
        self.brand = tk.Label(line, text=APP_NAME, bg=bg, fg=text, bd=0, padx=0, pady=0)
        self.dot = tk.Label(line, bg=bg, bd=0, padx=0, pady=0)
        self.name = tk.Label(line, text=name, bg=bg, fg=text, bd=0, padx=0, pady=0)
        self.brand.pack(side="left")
        # The function on a line of its own when it does not fit beside the brand.
        lower = self.lower = tk.Frame(self, bg=bg)
        self.low_dot = tk.Label(lower, bg=bg, bd=0, padx=0, pady=0)
        self.low_name = tk.Label(lower, text=name, bg=bg, fg=text, bd=0, padx=0, pady=0)
        self.low_dot.pack(side="left", padx=(px(1), px(7)))
        self.low_name.pack(side="left")
        self.detail = tk.Frame(self, bg=bg)
        self.columnconfigure(1, weight=1)
        self.detail_shown, self.only_stacked = False, stacked
        self.step = self.stacked = None
        self._apply(0, stacked)

    def _fonts(self, step):
        size = _grown(self.size, -step)
        return heavy_font(self, self.heading_family, size), (self.family, size, "bold")

    def _dot_size(self, step):
        return max(4, self.px(BRAND_DOT_SIZE - step))

    def _apply(self, step, stacked):
        if (step, stacked) == (self.step, self.stacked):
            return
        self.step, self.stacked = step, stacked
        brand, name = self._fonts(step)
        self.brand.configure(font=brand)
        self.dot_image = disc(self, self._dot_size(step), self.sand)
        for label in (self.dot, self.low_dot):
            label.configure(image=self.dot_image)
        for label in (self.name, self.low_name):
            label.configure(font=name)
        if stacked:
            self.dot.pack_forget()
            self.name.pack_forget()
            self.lower.grid(row=1, column=1, sticky="w")
        else:
            self.lower.grid_remove()
            self.dot.pack(side="left", padx=self.px(8))  # an image label leaves its own padx out
            self.name.pack(side="left")
        self._show_detail()

    def _show_detail(self):
        if self.detail_shown:
            self.detail.grid(row=2 if self.stacked else 1, column=1, sticky="w", pady=(self.px(1), 0))
        else:
            self.detail.grid_remove()

    def width(self, step, stacked):
        """The pixels the line asks for at `step` points smaller, with the function beside or under the brand."""
        from poe2_overlay_version import APP_NAME

        brand, name = self._fonts(step)

        def measure(font, text):
            return int(self.tk.call("font", "measure", font, text))

        icon = self.image.width() + self.px(9) if self.image is not None else 0
        function = measure(name, self.name.cget("text"))
        dot = self._dot_size(step)
        if stacked:
            return icon + max(measure(brand, APP_NAME), self.px(1) + dot + self.px(7) + function)
        return icon + measure(brand, APP_NAME) + dot + 2 * self.px(8) + function

    def fit(self, room):
        """The largest writing whose line fits `room` pixels; the function under the brand only when none does."""
        tries = [(step, stacked) for stacked in (False, True) if stacked or not self.only_stacked
                 for step in range(self.STEPS + 1)]
        self._apply(*next((each for each in tries if self.width(*each) <= room), tries[-1]))

    def set_name(self, name):
        for label in (self.name, self.low_name):
            label.configure(text=name)

    def show_detail(self, shown=True):
        """The second line under the name, with what the window packed into `detail`."""
        self.detail_shown = shown
        self._show_detail()

    def grips(self):
        """The parts of the line a press on moves the window (title_close): all but what a window packed into
        `detail`, such as the price check's league link."""
        return (self, self.mark, self.line, self.brand, self.dot, self.name, self.lower, self.low_dot, self.low_name,
                self.detail)


def close_window(window):
    """Closes `window` as the system's X does: through its WM_DELETE_WINDOW handler, destroy() without one."""
    command = window.protocol("WM_DELETE_WINDOW")
    if command:
        window.tk.call(command)
    else:
        window.destroy()


def _stroke_distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


@lru_cache(maxsize=None)
def cross_cover(width, height, arm, half):
    """How much of each pixel a cross covers: two strokes over `arm` pixels, `half` a pixel thick to each side of
    their middle, centred in a width × height box."""
    left, top = (width - arm) / 2, (height - arm) / 2
    strokes = (((left, top), (left + arm, top + arm)), ((left + arm, top), (left, top + arm)))
    samples = tuple((step + .5) / 4 for step in range(4))

    def covered(x, y):
        # Every sample lies within .54 of the pixel's middle: most pixels are plainly beside the cross or inside it.
        middle = min(_stroke_distance(x + .5, y + .5, *stroke) for stroke in strokes)
        if middle > half + .6 or middle < half - .6:
            return float(middle < half)
        return sum(min(_stroke_distance(x + dx, y + dy, *stroke) for stroke in strokes) <= half
                   for dx in samples for dy in samples) / 16

    return tuple(tuple(covered(x, y) for x in range(width)) for y in range(height))


def _close_image(master, width, height, radius, fill, ink, ground):
    """The X as a picture: a pill of `fill` on `ground` with the cross in `ink`; one per look in an interpreter."""
    root = master._root()
    images = root.__dict__.setdefault("_close_images", {})
    key = (width, height, radius, fill, ink, ground)
    if key not in images:
        surface = surface_grid(width, height, radius, fill, fill, ground)
        cover = cross_cover(width, height, max(6, round(height * .34)), max(.7, height * .045))
        images[key] = photo(root, tuple(tuple(mix_color(color, ink, hit) if hit else color
                                              for color, hit in zip(row, hits)) for row, hits in zip(surface, cover)))
    return images[key]


class CloseButton(tk.Label):
    """The X at the right end of a brand line in place of the system's title bar (title_close): a pill like the
    bar's buttons with a drawn cross, lit under the pointer, without frame or ring. A click closes the window as the
    title bar's X did (close_window)."""

    def __init__(self, parent, window, *, fill, lit, ink, height, radius):
        ground = ground_of(parent)
        super().__init__(parent, bg=ground, bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2", takefocus=0)
        width, radius = round(height * 1.3), min(radius, height // 2)
        self.images = tuple(_close_image(self, width, height, radius, color, ink, ground) for color in (fill, lit))
        self.configure(image=self.images[0])
        self.window = window
        self.bind("<Enter>", lambda _event: self.configure(image=self.images[1]))
        self.bind("<Leave>", lambda _event: self.configure(image=self.images[0]))
        self.bind("<ButtonRelease-1>", self._released)

    def _released(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        close_window(self.window)


# Bind tags of title_close, bound once per interpreter (bind_class per window would leave a Tcl command each time):
# the toplevels without the system's title bar, and the parts of their brand lines that move them.
TITLE_BAR_TAG = "BrandTitleBar"
TITLE_GRIP_TAG = "BrandTitleGrip"


def _title_tags(widget):
    root = widget._root()
    if root.__dict__.get("_brand_title_tags"):
        return
    root.__dict__["_brand_title_tags"] = True
    # Mapped, and again for a frame window Tk makes anew (the Blueprint planner's full screen and back).
    widget.bind_class(TITLE_BAR_TAG, "<Map>", lambda event: hide_title_bar(event.widget))
    widget.bind_class(TITLE_BAR_TAG, "<Configure>", lambda event: hide_title_bar(event.widget))
    widget.bind_class(TITLE_BAR_TAG, "<Destroy>", lambda event: forget_title_bar(event.widget))
    widget.bind_class(TITLE_GRIP_TAG, "<ButtonPress-1>", lambda event: move_with_mouse(event.widget.winfo_toplevel()))
    widget.bind_class(TITLE_GRIP_TAG, "<Double-ButtonPress-1>",
                      lambda event: title_double_click(event.widget.winfo_toplevel()))


def _tagged(widget, tag):
    tags = widget.bindtags()
    if tag not in tags:
        widget.bindtags((tag, *tags))


def title_close(window, bar, *grips, looks=None, tone=None, family=None, px=None, points=9, pady=3):
    """The brand line as the window's title bar (Fabi, 20.12.2026: "Doppelt muss es nicht sein, aber dann das obere
    weg und der Platz eingespart werden, sofern das mit dem X-Button nicht sich beißt.").

    Where the system's title bar can go (plattform.drops_title_bar: Windows), it goes once the window shows; a press
    on `bar` or on `grips` (a BrandTitle stands for its writing and icon, BrandTitle.grips) moves the window as the
    title bar did; and the returned X closes it as the title bar's X: the caller puts it at the right end of `bar`,
    before the bar's other buttons. The X is as high as the bar's buttons, their writing `points` bold with `pady`
    above and below, in their colours: those of `looks` (PlanLooks) or `tone` (fill, ink, lit) with `family` and
    `px`. Elsewhere None: the title bar stays, with its own X.
    """
    if getattr(window, "docked", False) or not drops_title_bar():
        return None
    # The window procedure that takes the title bar away runs in the middle of Tcl: no finalizer may call Tcl there.
    guard_tk_finalizers()
    _title_tags(window)
    for grip in (bar, *grips):
        for part in grip.grips() if isinstance(grip, BrandTitle) else (grip,):
            _tagged(part, TITLE_GRIP_TAG)
    _tagged(window, TITLE_BAR_TAG)
    if window.winfo_ismapped():
        hide_title_bar(window)
    font = (looks.family, looks.pt(points), "bold") if looks else (family, points, "bold")
    height = int(bar.tk.call("font", "metrics", font, "-linespace"))
    if looks is not None:
        fill, _edge, ink, lit = looks.palette.tones["plain"]
        # A PlanLooks button is never lower than its two rounded ends (PlanLooks.image: radius and a pixel each).
        height = max(height + 2 * looks.px(pady), 2 * looks.radius + 2)
    else:
        (fill, ink, lit), height = tone, height + 2 * px(pady)
    return CloseButton(bar, window, fill=fill, lit=lit, ink=ink, height=height, radius=height // 2)


def children_in_view(widget, top, bottom):
    """The children of widget that can reach into the screen rows top to bottom.

    A frame marked stacked_rows packs all its children one below the other, such as the map index with its 124 maps.
    Its rows in view are found by halving instead of asking every row where it is: the click areas and the card
    shades walk the page after each wheel notch, and the many rows out of view cost more than the notch itself
    (Fabi, 19.12.2026: the map index lagged while scrolling). Before the packer has placed every row, all children
    count as before."""
    if not getattr(widget, "stacked_rows", False):
        return widget.winfo_children()
    rows = widget.pack_slaves()
    if not rows or rows[0].winfo_height() <= 1 or rows[-1].winfo_height() <= 1:
        return widget.winfo_children()
    origin = widget.winfo_rooty()
    low, high = 0, len(rows)
    while low < high:
        # The first row that ends below top.
        middle = (low + high) // 2
        row = rows[middle]
        if origin + row.winfo_y() + row.winfo_height() <= top:
            low = middle + 1
        else:
            high = middle
    shown = []
    for row in rows[low:]:
        if origin + row.winfo_y() >= bottom:
            break
        shown.append(row)
    return shown


class ClickTargets:
    ALPHA = 1
    FILL = "#020202"  # Different from the Windows color key (#010101).
    HOLE = "#010101"

    def __init__(self, guide, *, locked_controls=()):
        self.guide = guide
        self.locked_controls = locked_controls
        self.native = guide.app.native
        self.window = tk.Toplevel(guide.window, bg=guide.hud_bg)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        # Set Tk's opacity before the window can map or recreate its native wrapper.
        self.window.attributes("-alpha", self.ALPHA / 255)
        self.canvas = tk.Canvas(self.window, bg=guide.hud_bg, bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<MouseWheel>", guide.scroll_guide)
        self.canvas.bind("<Motion>", self._point)
        self.pressed = None
        self.dragging_header = False
        self.targets = {}
        self.signature = None
        self.native_handle = None
        self.pending = None
        self.enabled = False
        self.window.bind("<Map>", self._mapped, add="+")

    def show(self):
        self.enabled = True
        # Applying the guide's click mode raises its window. Put the targets
        # back above it even if the button geometry stayed the same.
        self.native_handle = None
        self.sync()

    def _mapped(self, event):
        if event.widget is self.window:
            self.native_handle = None
            self.schedule()

    def hide(self):
        self.enabled = False
        if self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None
        self.pressed = None
        self.dragging_header = False
        self.signature = None
        self.native_handle = None
        self.window.withdraw()

    def schedule(self):
        if self.enabled and not self.pending:
            self.pending = self.window.after_idle(self.sync)

    @staticmethod
    def _size(widget):
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        return x, y, x + widget.winfo_width(), y + widget.winfo_height()

    @staticmethod
    def _enabled(widget):
        """A frame or toplevel made clickable with an invoke() of its own, such as a ticked row of the campaign
        book, has no state: without this the search for hit areas failed, the lock could not lock the HUD and fell
        back to unlocked (Fabi, 18.12.2026: "Ich sehe gar keinen Unterschied, wenn ich draufklicke")."""
        try:
            return str(widget.cget("state")) != "disabled"
        except tk.TclError:
            return True

    def _widgets(self, widget, clip):
        if not widget.winfo_ismapped():
            return
        a, b, c, d = self._size(widget)
        rect = max(a, clip[0]), max(b, clip[1]), min(c, clip[2]), min(d, clip[3])
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            return
        control = getattr(widget, "overlay_control", None)
        if control is not None and control.winfo_ismapped() and self._enabled(control):
            # A clickable card answers as a whole, but what it holds and answers itself lies above it, as in Tk:
            # links and buttons in an opened fold card only folded the card in the game (19.12.2026).
            yield control, rect
            for child in children_in_view(widget, rect[1], rect[3]):
                yield from (hit for hit in self._widgets(child, rect) if hit[0] is not control)
            return
        interactive = (isinstance(widget, (tk.Button, ttk.Button, ttk.Combobox))
                       or callable(getattr(widget, "invoke", None))
                       or callable(getattr(widget, "overlay_pointer", None)))
        if interactive and self._enabled(widget):
            yield widget, rect
            if not isinstance(widget, (tk.Button, ttk.Button, ttk.Combobox)):
                # A row that answers as a whole holds signs of its own, such as the bin of an imported build: in the
                # game a click on it only opened the build (Fabi, 26.12.2026).
                for child in children_in_view(widget, rect[1], rect[3]):
                    yield from self._widgets(child, rect)
        elif getattr(widget, "inline_links", False):
            for left, top, right, bottom, _ in getattr(widget, "link_boxes", ()):
                area = (max(rect[0], a + int(left)), max(rect[1], b + int(top)),
                        min(rect[2], a + int(right)), min(rect[3], b + int(bottom)))
                if area[0] < area[2] and area[1] < area[3]:
                    yield widget, area
        else:
            if self._bound(widget):
                yield widget, rect
            for child in children_in_view(widget, rect[1], rect[3]):
                yield from self._widgets(child, rect)

    @staticmethod
    def _bound(widget):
        """A widget that shows the hand and answers a click through its own binding, such as a skill slot or a gem row
        of the build page. The game's click window passes it the click as Tk would."""
        if hasattr(widget, "link_boxes") or isinstance(widget, (tk.Button, ttk.Button)) or callable(
                getattr(widget, "invoke", None)):
            return False  # texts show the hand over their links only; buttons answer through invoke()
        try:
            if str(widget.cget("cursor")) != "hand2":
                return False
        except tk.TclError:
            return False
        return "<ButtonRelease-1>" in widget.bind()

    def _clickable_widgets(self, clip):
        if self.guide.app.locked_mouse_passthrough:
            for button in self.locked_controls:
                if button.winfo_viewable():
                    yield from self._widgets(button, clip)
        else:
            yield from self._widgets(self.guide.shell, clip)

    def sync(self):
        self.pending = None
        if not self.enabled or not self.guide.window.winfo_ismapped():
            return
        if not self.window.winfo_viewable():
            self.window.deiconify()
            if not self.window.winfo_viewable():
                return  # <Map> schedules another pass once the native window exists.
        handle = self.native.hwnd(self.window)
        if handle != self.native_handle:
            # Apply the colour key and input style to the mapped wrapper. Tk
            # can recreate it after deiconify or when reconfiguring the HUD.
            self.native.set_click_mode(self.window, False, no_activate=True, alpha=self.ALPHA, owner=self.guide.window)
            self.native_handle = handle
            self.signature = None
        x, y, right, bottom = self._size(self.guide.window)
        rectangles = tuple(self._clickable_widgets((x, y, right, bottom)))
        if not self.guide.app.click_through:
            rectangles = ((self.guide.header, self._size(self.guide.header)), *rectangles)
        dialog = self.guide.lookup_dialog or self.guide.app.welcome or self.guide.app.settings
        mask = self._size(dialog) if dialog and dialog.winfo_ismapped() else None
        # The browser's window lies below its page: every click there is its own, also with an opaque background.
        page = getattr(self.guide.app, "browser_page", None)
        hole = page.hole if page is not None and page.guide is self.guide and page.handle else None
        hole = self._size(hole) if hole is not None and hole.winfo_viewable() else None
        signature = x, y, right, bottom, rectangles, mask, hole
        previous = self.signature
        if signature == previous:
            return
        if previous is not None and signature[:4] == previous[:4] and signature[5:] == previous[5:] and (
                tuple(rect for _, rect in rectangles) == tuple(rect for _, rect in previous[4])):
            # A refreshed page can replace the widgets while keeping the same hit areas.
            self.targets = dict(zip(self.targets, (widget for widget, _ in rectangles)))
            self.signature = signature
            return
        if previous is None or signature[:4] != previous[:4]:
            self.native.place(handle, x, y, right - x, bottom - y)
        self.canvas.delete("all")
        self.targets.clear()
        for widget, (a, b, c, d) in rectangles:
            item = self.canvas.create_rectangle(a-x, b-y, c-x, d-y, fill=self.FILL, outline="")
            self.targets[item] = widget
        if hole:
            a, b, c, d = hole
            self.canvas.create_rectangle(a-x, b-y, c-x, d-y, fill=self.HOLE, outline="")
        if mask:
            a, b, c, d = mask
            self.canvas.create_rectangle(a-x, b-y, c-x, d-y, fill=self.guide.hud_bg, outline="")
        self.signature = signature

    def _at(self, event):
        for item in reversed(self.canvas.find_overlapping(event.x, event.y, event.x + 1, event.y + 1)):
            if item in self.targets:
                return self.targets[item]
        return None

    def _point(self, event):
        """The hand over what one clicks, the text cursor over a field one writes in (notes, search)."""
        cursor = "xterm" if getattr(self._at(event), "focus_on_press", False) else "hand2"
        if str(self.canvas.cget("cursor")) != cursor:
            self.canvas.configure(cursor=cursor)

    def _press(self, event):
        self.pressed = self._at(event)
        if self.pressed is not None and not self.guide.app.click_through:
            # The Windows click window does not activate the Tk guide by itself.
            window = self.guide.window
            focused = window.focus_get()
            if focused is None or focused.winfo_toplevel() is not window:
                window.focus_force()
        self.dragging_header = self.pressed is self.guide.header
        if self.dragging_header:
            self.guide._begin_gesture("move", event)
        elif self.pressed is not None and hasattr(self.pressed, "overlay_pointer"):
            self.pressed.overlay_pointer("press", event)

    def _drag(self, event):
        if self.dragging_header:
            self.guide._move_gesture(event)
        elif self.pressed is not None and self.pressed.winfo_exists() and hasattr(self.pressed, "overlay_pointer"):
            self.pressed.overlay_pointer("motion", event)

    def _release(self, event):
        widget, self.pressed = self.pressed, None
        if self.dragging_header:
            self.dragging_header = False
            self.guide._finish_gesture()
            return
        if widget is not None and widget.winfo_exists() and hasattr(widget, "overlay_pointer"):
            widget.overlay_pointer("release", event)
        elif widget is not None and widget == self._at(event) and widget.winfo_exists():
            if getattr(widget, "inline_links", False) or self._bound(widget):
                widget.event_generate("<ButtonRelease-1>", x=event.x_root - widget.winfo_rootx(),
                                      y=event.y_root - widget.winfo_rooty())
            elif isinstance(widget, ttk.Combobox):
                widget.tk.call("ttk::combobox::Post", str(widget))
            else:
                widget.invoke()


class BackgroundMirror:
    """Linux: shows the guide with a see-through background through the backend's ARGB mirror.

    The backend copies the guide's picture into an ARGB window after layout changes and every
    300 ms (timers, tooltips, redraws); it only uploads pixels that changed. On any error the
    mirror is removed and the guide shows itself again with its normal, opaque background.
    """

    INTERVAL = 300

    def __init__(self, guide):
        self.guide = guide
        self.native = guide.app.native
        self.window = guide.window
        self.pending = None
        self.heartbeat = None
        self.stopped = False

    def schedule(self):
        if self.pending is None and not self.stopped:
            self.pending = self.window.after(40, self._sync_when_idle)

    def _sync_when_idle(self):
        # Copy after the redraws Tk has already queued. Flushing them with update_idletasks would
        # also run layout callbacks, and a layout that does not settle would block the event loop.
        self.pending = self.window.after_idle(self.sync)

    def sync(self):
        self.pending = None
        if self.heartbeat is not None:
            self.window.after_cancel(self.heartbeat)
            self.heartbeat = None
        if self.stopped:
            return
        try:
            if self.window.winfo_viewable():
                app = self.guide.app
                self.native.mirror_update(self.window, app.overlay_alpha(), app.translucent_colors())
            else:
                self.native.mirror_hide(self.window)
        except Exception:
            logging.exception("Durchsichtiger Hintergrund abgeschaltet, HUD wird deckend angezeigt.")
            self.close()
            return
        self.heartbeat = self.window.after(self.INTERVAL, self.schedule)

    def hide(self):
        try:
            self.native.mirror_hide(self.window)
        except Exception:
            logging.exception("Spiegelfenster konnte nicht ausgeblendet werden.")

    def close(self):
        self.stopped = True
        for job in (self.pending, self.heartbeat):
            if job is not None:
                self.window.after_cancel(job)
        self.pending = self.heartbeat = None
        try:
            self.native.mirror_close(self.window, self.guide.app.overlay_alpha())
        except Exception:
            logging.exception("Spiegelfenster konnte nicht entfernt werden.")


class InputRegion(ClickTargets):
    """Click-through without a colour key (X11): the guide itself only takes input on its buttons.

    Shares the button search with ClickTargets but needs no extra window. The backend's
    ``set_input_region`` receives rectangles relative to the guide window, or ``None`` when
    the whole guide should take mouse input (edit mode).
    """

    def __init__(self, guide, *, locked_controls=()):
        self.guide = guide
        self.locked_controls = locked_controls
        self.native = guide.app.native
        self.window = guide.window
        self.signature = None
        self.pending = None
        self.enabled = False

    def show(self):
        # set_click_mode may just have reset the region, so apply it again.
        self.signature = "stale"
        self.enabled = True
        self.sync()

    def schedule(self):
        app = self.guide.app
        if not self.enabled and app.visible and app.current is self.guide and self.window.winfo_viewable():
            # The guide maps after enter() set the click mode: activate the region now.
            self.guide._sync_click_mode()
            return
        super().schedule()

    def hide(self):
        self.enabled = False
        if self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None
        if self.signature is not None and self.window.winfo_exists():
            self.native.set_input_region(self.window, None)
        self.signature = None

    @staticmethod
    def relative(rectangles, origin):
        x, y = origin
        return tuple((a - x, b - y, c - x, d - y) for a, b, c, d in rectangles)

    def sync(self):
        self.pending = None
        if not self.enabled or not self.window.winfo_ismapped():
            return
        if self.guide.app.click_through:
            x, y, right, bottom = self._size(self.window)
            buttons = (rect for _, rect in self._clickable_widgets((x, y, right, bottom)))
            region = self.relative(buttons, (x, y))
        else:
            region = None
        # Tk may create the outer window only when it first maps: apply again if it changes.
        signature = self.window.wm_frame(), region
        if signature != self.signature:
            self.native.set_input_region(self.window, region)
            self.signature = signature
