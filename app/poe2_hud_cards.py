"""Building blocks of the HUD's picture pages (drafts "Boss-Guide" and "Kampagne", Fabi's choice L286, 22.12.2026).

A page is a picture with its title, round cards with a sign, a way of steps, one main button in sand and quiet grey
pills. Every function takes the GuideWindow (`view`) first; sizes are the draft's pixels at 100 % and follow the
screen and the HUD zoom through unit(). Cards keep the player's card setting (view.card_shell); pictures, discs and
buttons are solid. Nothing here has a frame or a ring.
"""

from functools import partial
import logging
import math
import tkinter as tk

from poe2_atlas_looks import SAND_TEXT, LookCanvas, linespace, measure, wrap_lines
from poe2_boss_icons import boss_icon  # its module registers the arrow of the way
from poe2_build_art import _png_rows, build_icon
from poe2_mod_icons import sign_icon
from poe2_overlay_base import CARD_TRANSLUCENT_OPACITY
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import _crop, _photo_rgb, _rgb, _scale, arrow_disc, disc_icon, disc_with, hard_edges, round_check

GAP = 11  # between two cards
CARD_RADIUS, HERO_RADIUS = 14, 16
TICK, TICK_INK = "#2c5a35", "#bdf0c6"
ARROW = "#5c636b"
TURNS = 3  # how often a page changes its columns before the HUD gets to rest
KEPT = {"hud-photo": 12, "hud-cover": 16}  # more than one page shows; every width of the HUD needs covers of its own
STEP_INK = "#9fc4e8"  # signs of the way and the current step
STEP_DONE, STEP_OPEN = "#4b6076", "#2b2f35"


def view_width(view):
    """The width a page of the HUD gets; a HUD that was never shown knows it only from its settings."""
    width = view._route_width()
    return width if width > 1 else view.layout.width


def turn_page(view, page):
    """Lays the page out again for another number of columns, at most TURNS times until the HUD is at rest: behind the
    tutorial of the start it has no final width, and a page that changed there without end kept the Runbook from
    opening (22.12.2026). True if it does."""
    if view.page_turns >= TURNS:
        return False
    if not view.page_turns:
        view.window.after(400, partial(setattr, view, "page_turns", 0))
    view.page_turns += 1
    page.after_idle(lambda: page.winfo_exists() and view.refresh_guide())
    return True


def unit(view, length):
    """A length of the draft on this screen: DPI, HUD zoom and the second monitor's scale, a little less in the
    vertical HUD, whose text is smaller too."""
    layout = view.layout
    share = .87 if getattr(layout, "top_bar", False) else 1
    return layout.content_px(length * share * layout.scale / 100)


def tint(view, color):
    """A tinted card's colour, stronger on the half-transparent cards so that it looks like the draft there too."""
    if view.card_background != "translucent":
        return color
    ground = _rgb(view.theme.panel)
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(base + (part - base) / CARD_TRANSLUCENT_OPACITY)))
                                   for base, part in zip(ground, _rgb(color)))


def drawn_card(view):
    """The colour of a card drawn on a canvas: like the cards beside it, solid where those are see-through."""
    surface = view._card_surface(card_color(view.theme))
    return view.theme.control if surface == view.hud_bg else surface


def fit_font(widget, make, points, text, room, weight="bold"):
    """make(points, weight), up to a third smaller where the longest word of the text needs more than the room: Tk
    breaks such a word anywhere."""
    for share in (1, .92, .84, .76, .67):
        font = make(points * share, weight)
        if all(measure(widget, font, word) <= room for word in text.split()):
            break
    return font


def muted(view, ground=None):
    """The quiet ink of a caption on a card."""
    return mix_color(view.theme.text, ground or view.theme.control, .42)


# Pictures -------------------------------------------------------------------------------------------------------
def _recent(master, kind, key, make):
    """make()'s result, kept per Tk root while it is one of the last KEPT[kind] in use; a page that still shows an
    older picture holds it itself."""
    cache = master._root().__dict__.setdefault("_atlas_looks", {}).setdefault(kind, {})
    if (result := cache.pop(key, None)) is None:
        result = make()
    if result is not None:
        cache[key] = result
        while len(cache) > KEPT[kind]:
            cache.pop(next(iter(cache)))
    return result


def photo_pixels(master, key, load):
    """(width, height, opaque RGBA bytes) of a photo that load() makes as a Tk picture, kept per Tk root under key;
    None when it cannot be read."""
    def read():
        try:
            source = load()
            width, height = source.width(), source.height()
            rgb = _photo_rgb(source, width, height)
        except (tk.TclError, OSError, ValueError) as error:
            logging.warning("Bild %s konnte nicht gelesen werden: %s", key, error)
            return None
        pixels = bytearray(b"\xff") * (width * height * 4)
        for channel in range(3):
            pixels[channel::4] = rgb[channel::3]
        return width, height, pixels

    return _recent(master, "hud-photo", key, read)


def round_corners(pixels, width, height, radius):
    """Cuts the four corners of opaque RGBA pixels round, without half tones where the HUD needs hard edges."""
    radius = max(0, min(radius, width // 2, height // 2))
    for y in range(radius):
        for x in range(radius):
            cover = max(0.0, min(1.0, radius - math.hypot(radius - x - .5, radius - y - .5) + .5))
            if hard_edges():
                cover = 1.0 if cover >= .5 else 0.0
            alpha = round(255 * cover)
            for row in (y, height - 1 - y):
                for column in (x, width - 1 - x):
                    pixels[(row * width + column) * 4 + 3] = alpha
    return pixels


def _tk_photo(master, pixels, width, height):
    stride = width * 4
    return tk.PhotoImage(master=master._root(), format="png", data=_png_rows(
        [pixels[row * stride:(row + 1) * stride] for row in range(height)], width, 6))


def _lift(pixels):
    """How much brighter a dark scene is shown so its boss can be seen: 1 for a light one, at most 1.8."""
    sample = pixels[1::404] or b"\x80"
    mean = sum(sample) / len(sample)
    return max(1.0, min(1.8, 78 / max(1.0, mean)))


def cover_photo(master, photo, width, height, *, radius, focus=None, fade=None, lift=None):
    """A photo (photo_pixels) filling width × height, cut and never stretched, with round corners.

    focus (x, y, share) names the middle of the part to show and its share of the photo's width; fade (colour, rows)
    lets the lowest rows run into the colour, so a title can stand on them; lift is the brightness."""
    width, height = max(1, round(width)), max(1, round(height))
    # The pixels stay beside the picture: another photo cannot get their id while the picture is kept.
    return _recent(master, "hud-cover", (id(photo[2]), width, height, radius, focus, fade, lift, hard_edges()),
                   lambda: (_draw_cover(master, photo, width, height, radius, focus, fade, lift), photo[2]))[0]


def _draw_cover(master, photo, width, height, radius, focus, fade, lift):
    source_width, source_height, pixels = photo
    middle_x, middle_y, share = focus or (.5, .5, 1)
    crop_width = min(source_width, max(2, round(source_width * share)), round(source_height * width / height))
    crop_height = min(source_height, max(2, round(crop_width * height / width)))
    left = max(0, min(source_width - crop_width, round(source_width * middle_x - crop_width / 2)))
    top = max(0, min(source_height - crop_height, round(source_height * middle_y - crop_height / 2)))
    part = _crop(pixels, source_width, left, top, crop_width, crop_height)
    gain = lift or _lift(part)
    result = _scale(part, crop_width, crop_height, width, height)
    ground, rows = (_rgb(fade[0]), max(1, min(height, round(fade[1])))) if fade else ((0, 0, 0), 0)
    stride = width * 4
    tables = {}
    for y in range(height):
        # The draft's gradient: soft at first, 85 % after half its way, nearly the ground colour at the end.
        way = (y - (height - rows) + 1) / rows if rows and y >= height - rows else 0
        dark = round(100 * (.85 * way / .55 if way < .55 else .85 + .11 * (way - .55) / .45))
        if dark == 0 and gain == 1:
            continue
        if dark not in tables:
            tables[dark] = [bytes(min(255, round(min(255, value * gain) * (100 - dark) / 100 + tone * dark / 100))
                                  for value in range(256)) for tone in ground]
        for channel, table in enumerate(tables[dark]):
            lane = slice(y * stride + channel, (y + 1) * stride, 4)
            result[lane] = result[lane].translate(table)
    return _tk_photo(master, round_corners(result, width, height, radius), width, height)


def sign_tile(master, width, height, radius, fill, sign, size, ink):
    """A round-cornered tile with a sign in its middle: what stands where a picture is still missing."""
    width, height, size = round(width), round(height), max(8, round(size))
    cache = master._root().__dict__.setdefault("_atlas_looks", {})
    key = ("hud-tile", width, height, radius, fill, sign, size, ink, hard_edges())
    if key not in cache:
        pixels = bytearray(bytes((*_rgb(fill), 255)) * (width * height))
        picture = _tk_photo(master, round_corners(pixels, width, height, radius), width, height)
        icon = sign_icon(master, sign, size, ink)
        picture.tk.call(picture.name, "copy", icon.name, "-to", (width - size) // 2, (height - size) // 2,
                        "-compositingrule", "overlay")
        cache[key] = picture
    return cache[key]


def sign_disc(master, size, ground, *, sign=None, art=None, ink=STEP_INK, share=.62):
    """A round disc with a sign, or with an item's picture inside."""
    size = max(8, round(size))
    if art and (picture := disc_icon(master, size, art=art, ground=ground)):
        return picture
    return disc_with(master, size, sign_icon(master, sign or "boss", max(6, round(size * share)), ink), ground=ground)


# Canvases -------------------------------------------------------------------------------------------------------
class Hero(LookCanvas):
    """The picture at the head of a page. Its lower part runs into the dark, the title stands on it; without a
    picture a low card with the page's round sign takes its place.

    picture(width, height) returns a Tk picture or None. chips: (label, command or None, sign or None) below the
    title. action: (label, sign, command), the pill at the upper right."""

    def __init__(self, view, parent, title, *, picture=None, sign="boss", ink=STEP_INK, height=228, subtitle="",
                 chips=(), action=None):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.title, self.subtitle = view, title, subtitle
        self.picture, self.sign, self.ink, self.tall = picture, sign, ink, height
        self.chips, self.action = tuple(chips), action

    def render(self, width):
        view, paint = self.view, self.paint
        u = lambda length: unit(view, length)
        theme, dark = view.theme, view.theme.panel
        small, plain = view.ui_font(10, "bold"), view.ui_font(11)
        pill_height = linespace(self, small) + 2 * u(6)
        head = u(12) + pill_height if self.action else 0
        pill_width = self._pill_width(small, *self.action[:2], pill_height, u) if self.action else 0
        disc, photo = u(76), None
        if self.picture:
            start = u(18)
            room = across = width - 2 * start
            font = fit_font(self, view.title_font, 18, self.title, room)
            text_height, lines, below, chip_height, chips = self._text(font, small, plain, room, across, u)
            photo = self.picture(width, max(u(self.tall), head + text_height + u(40)))
        if photo is not None:
            height = photo.height()
            paint.image(photo, 0, 0, "nw", ("photo",))
            y = height - u(14) - text_height
        else:
            start, above = u(14) + disc + u(16), 0
            across = width - start - u(14)
            room = across - (pill_width + u(6) if self.action else 0)
            if room < u(170):
                # Too narrow for the title beside the pill and the sign: it starts below them.
                start, above = u(18), max(head, u(12) + disc)
                room = across = width - 2 * start
            font = fit_font(self, view.title_font, 18, self.title, room)
            text_height, lines, below, chip_height, chips = self._text(font, small, plain, room, across, u)
            height = max(disc + 2 * u(14), above + text_height + 2 * u(14))
            paint.box(0, 0, width, height, u(HERO_RADIUS), drawn_card(view), tags=("photo",))
            paint.image(sign_disc(self, disc, theme.field_color, sign=self.sign, ink=self.ink), u(14) + disc / 2,
                        u(12) + disc / 2 if above else height / 2)
            y = above + (height - above - text_height) // 2
        for line in lines:
            self.create_text(start, y, text=line, font=font, fill=theme.text, anchor="nw", tags=("title",))
            y += linespace(self, font)
        for line in below:
            self.create_text(start, y, text=line, font=plain, fill=mix_color(theme.text, dark, .12), anchor="nw",
                             tags=("subtitle",))
            y += linespace(self, plain)
        solid = mix_color(dark, theme.text, .12)
        for index, (left, row, chip_width) in enumerate(chips):
            label, command, sign = self.chips[index]
            tag, top = f"chip:{index}", y + u(6) + row * (chip_height + u(6))
            x = start - u(2) + left
            self._pill(x, top, chip_width, chip_height, label, sign, solid, small, tag)
            if command:
                self.click(tag, command)
        if self.action:
            label, sign, command = self.action
            self._pill(width - u(12) - pill_width, u(12), pill_width, pill_height, label, sign, solid, small, "action")
            self.click("action", command)
        return height

    def _text(self, font, small, plain, room, across, u):
        """(height, title lines, subtitle lines, height of a chip, places of the chips): the title within room, the
        chips below it within across."""
        lines = wrap_lines(self, font, self.title, room)
        below = wrap_lines(self, plain, self.subtitle, room) if self.subtitle else []
        chip_height = linespace(self, small) + 2 * u(4)
        chips, rows = self._flow(small, chip_height, across, u)
        height = (len(lines) * linespace(self, font) + len(below) * linespace(self, plain)
                  + rows * (chip_height + u(6)))
        return height, lines, below, chip_height, chips

    def _pill_width(self, font, label, sign, height, u):
        icon = round(height * .58) + u(6) if sign else 0
        return round(measure(self, font, label)) + icon + 2 * u(11)

    def _flow(self, font, height, room, u):
        """The chips' places (left, row, width) and the number of rows."""
        places, left, row = [], 0, 0
        for label, _command, sign in self.chips:
            width = min(room, self._pill_width(font, label, sign, height, u))
            if left and left + width > room:
                left, row = 0, row + 1
            places.append((left, row, width))
            left += width + u(6)
        return places, row + 1 if places else 0

    def _pill(self, x, y, width, height, label, sign, fill, font, tag):
        view = self.view
        ink = view.theme.text
        self.paint.box(x, y, x + width, y + height, height // 2, fill, over=view.theme.panel, tags=(tag,))
        left = x + unit(view, 11)
        if sign:
            size = round(height * .58)
            self.paint.image(sign_icon(self, sign, size, ink), left + size / 2, y + height / 2, tags=(tag,))
            left += size + unit(view, 6)
        self.create_text(left, y + height / 2, text=label, font=font, fill=ink, anchor="w", tags=(tag,))


class MainButton(LookCanvas):
    """The one main button of a page, sand from edge to edge."""

    def __init__(self, view, parent, label, command, *, height=54):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.label, self.command, self.tall, self.lit = view, label, command, height, False
        self.configure(takefocus=True)
        self.bind("<Enter>", lambda _event: self._light(True), add="+")
        self.bind("<Leave>", lambda _event: self._light(False), add="+")
        for key in ("<Return>", "<KP_Enter>", "<space>"):
            self.bind(key, lambda _event: self.invoke())

    def _light(self, lit):
        self.lit = lit
        self.draw()

    def render(self, width):
        view = self.view
        sand = getattr(view.theme, "primary_color", "") or view.theme.accent
        height = unit(view, self.tall)
        self.paint.box(0, 0, width, height, height // 2, mix_color(sand, "#ffffff", .1) if self.lit else sand,
                       tags=("button",))
        self.create_text(width / 2, height / 2, text=self.label, font=view.ui_font(13, "bold"), fill=SAND_TEXT,
                         tags=("button",))
        self.click("button", self.command)
        return height

    def invoke(self):
        self.command()


class StepRow(LookCanvas):
    """The way as round signs with arrows between them. A step is a dict: label, sign or art, state ("done",
    "now" or "open") and, where a click leads somewhere, command. Where the names need more room than their part of
    the width the type gets a little smaller, then the way goes on in a second row."""

    def __init__(self, view, parent, steps, *, disc_size=64, joined=False):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.steps, self.disc_size = view, list(steps), disc_size
        self.joined = joined  # the lower part of the card right above it: no corners at its top

    def _fit(self, width, u):
        """(steps in a row, font): the names' longest word decides."""
        count = len(self.steps)
        words = [word for step in self.steps for word in step.get("label", "").split()]
        for rows in range(1, count + 1):
            across = math.ceil(count / rows)
            for share in (1, .92, .84):
                font = self.view.ui_font(9.5 * share, "bold")
                if all(measure(self, font, word) <= width / across - u(6) for word in words):
                    return across, font
        return 1, font

    def render(self, width):
        view, paint = self.view, self.paint
        if not self.steps:
            return 1
        u = lambda length: unit(view, length)
        theme, card = view.theme, drawn_card(view)
        across, font = self._fit(width, u)
        cell = width / across
        size = max(u(28), min(u(self.disc_size), int(cell - u(26))))
        captions = [wrap_lines(self, font, step.get("label", ""), cell - u(6)) for step in self.steps]
        tops, top = [], u(4 if self.joined else 12)
        for first in range(0, len(self.steps), across):
            tops.append(top)
            top += size + u(7) + max(map(len, captions[first:first + across])) * linespace(self, font) + u(12)
        paint.box(0, -2 * u(CARD_RADIUS) if self.joined else 0, width, top, u(CARD_RADIUS), card)
        for index, step in enumerate(self.steps):
            row, place = divmod(index, across)
            tag, x, y = f"step:{index}", cell * (place + .5), tops[row] + size / 2
            now = step.get("state") == "now"
            paint.image(sign_disc(self, size, theme.active if now else theme.field_color, sign=step.get("sign"),
                                  art=step.get("art")), x, y, tags=(tag,))
            if step.get("state") == "done":
                mark = round(size * .38)
                paint.image(round_check(self, mark, True, TICK, TICK_INK), x + size / 2 - mark * .3,
                            y + size / 2 - mark * .3, tags=(tag,))
            line_y = tops[row] + size + u(7)
            for line in captions[index]:
                self.create_text(x, line_y, text=line, font=font, anchor="n", tags=(tag,),
                                 fill=theme.text if now else mix_color(theme.text, card, .2))
                line_y += linespace(self, font)
            if place:
                arrow = min(u(22), int(cell - size - u(4)))
                if arrow >= u(8):
                    paint.image(boss_icon(self, "arrow_right", arrow, ARROW), cell * place, y)
            if step.get("command"):
                self.click(tag, step["command"])
        return top


# Cards ----------------------------------------------------------------------------------------------------------
def card(view, parent, *, fill=None, pad=10):
    """A round card without a frame; its content goes into .body, which names its ground for pack_message."""
    fill = fill or card_color(view.theme)
    shell = view.card_shell(parent, fill=fill, border=fill, radius=unit(view, CARD_RADIUS), inset=unit(view, pad),
                            border_inset=0)
    # The edge in the card's visible colour: on a half-transparent card the plain colour stood out as a frame.
    shell.set_colors(border=shell.fill)
    shell.body.guide_card_color = shell.fill
    return shell


def column(parent):
    """A frame on a card that carries the card's ground on to its texts."""
    ground = getattr(parent, "guide_card_color", None) or parent.cget("bg")
    # No width: a frame that has one asks Tk for just that size again with every later configure() (the hand of a
    # clickable card), and its texts, already laid out, would be cut to one pixel.
    frame = tk.Frame(parent, bg=ground)
    frame.guide_card_color = ground
    return frame


def picture_label(parent, picture, **options):
    label = tk.Label(parent, image=picture, bg=parent.cget("bg"), bd=0, padx=0, pady=0, highlightthickness=0, **options)
    label.picture = picture
    return label


def steady_width():
    """What a text wraps at in a column of this width. The wrapped text sets the width its column asks for, so two
    columns can hand one pixel back and forth without end (90, 91, 90, 91 …), and update() never returns: up to 2 px
    wider keeps the smaller width."""
    kept = 0

    def width(given):
        nonlocal kept
        kept = kept if kept < given <= kept + 2 else max(1, given)
        return kept

    return width


def wrap_to(view, parent, widget, points, weight):
    """Breaks a label's or button's text at the width of the column it stands in; its size gives way to a long word
    (fit_font)."""
    steady = steady_width()

    def wrap(event):
        width = steady(event.width)
        if widget.winfo_pixels(widget.cget("wraplength")) != width:
            widget.configure(wraplength=width,
                             font=fit_font(widget, view.ui_font, points, widget.cget("text"), width, weight))

    parent.bind("<Configure>", wrap, add="+")
    return widget


def caption_label(view, parent, text, *, fill=None, points=10):
    return wrap_to(view, parent, tk.Label(
        parent, text=text, bg=parent.cget("bg"), fg=muted(view, fill), font=view.ui_font(points), bd=0, padx=0,
        pady=0, anchor="w", justify="left"), points, "normal")


def sign_card(view, parent, *, sign=None, art=None, ink=STEP_INK, ground=None, fill=None, caption="", size=64,
              share=.62, bare=False):
    """A card with a round sign at its left. Returns (shell, column): the column beside the sign takes the texts, a
    quiet caption stands first in it. bare shows an item's picture without a disc."""
    shell = card(view, parent, fill=fill)
    body, side = shell.body, unit(view, size)
    picture = None
    if art and bare:
        picture = build_icon(body, art, side, limit=224)
    if picture is None:
        picture = sign_disc(body, side, ground or view.theme.field_color, sign=sign, art=art, ink=ink, share=share)
    mark = picture_label(body, picture)
    mark.pack(side="left", padx=(unit(view, 4), unit(view, 9)))
    texts = column(body)
    texts.pack(side="left", fill="x", expand=True)
    if caption:
        caption_label(view, texts, caption, fill=fill).pack(anchor="w", padx=view.layout.px(4))
    shell.mark, shell.texts = mark, texts
    return shell, texts


def card_button(view, parent, text, action, *, points=12.5):
    """The heading of a card that answers as a whole: a plain button without a surface of its own."""
    ground = parent.cget("bg")
    button = view.small_button(parent, text, action)
    button.configure(font=view.ui_font(points, "bold"), bg=ground, fg=view.theme.text, anchor="w", justify="left",
                     activebackground=ground, activeforeground=view.theme.text, bd=0, highlightthickness=0, padx=0,
                     pady=0, relief="flat", overrelief="flat")
    return wrap_to(view, parent, button, points, "bold")


def activate_card(view, shell, button, *, hover=None):
    """The whole card answers a click like its button and lights up under the pointer."""
    fill = shell.card_backdrop_color
    button.configure(activebackground=view._card_surface(hover or mix_color(fill, view.theme.text, .06)))
    shell.activate(button)
    stack = [shell.body]
    while stack:
        widget = stack.pop()
        stack.extend(widget.winfo_children())
        if widget is button or callable(getattr(widget, "invoke", None)):
            continue
        widget.configure(cursor="hand2")
        widget.bind("<ButtonRelease-1>", lambda _event: button.invoke(), add="+")
    return shell


def arrow_label(view, parent, *, size=22, color=ARROW):
    return picture_label(parent, boss_icon(parent, "arrow_right", unit(view, size), color))


def pager(view, parent, index, total, go):
    """‹ 1 von 3 ›: two round buttons at the edges, the place between them. go(index) shows another one."""
    english = view.display_language == "en"
    ground = parent.cget("bg")
    row = tk.Frame(parent, bg=ground)
    size = unit(view, 42)
    theme = view.theme
    row.steps = []
    for direction, side in ((-1, "left"), (1, "right")):
        picture = arrow_disc(row, size, direction, theme.field_color, theme.field_color, theme.text, horizontal=True)
        button = tk.Button(row, image=picture, command=lambda step=direction: go((index + step) % total), bg=ground,
                           activebackground=ground, bd=0, highlightthickness=0, padx=0, pady=0, relief="flat",
                           overrelief="flat", cursor="hand2")
        button.picture = picture
        button.pack(side=side)
        row.steps.append(button)
    place = tk.Label(row, text=f"{index + 1} {'of' if english else 'von'} {total}", bg=ground, bd=0,
                     fg=muted(view), font=view.ui_font(11, "bold"))
    place.pack(expand=True)
    row.place_label = place
    return row


def rounded(photo, corners):
    """Stamps the ground's colour over the corners of a running clip, frame by frame."""
    width, height = photo.width(), photo.height()
    for corner, (x, y) in zip(corners.values(), ((0, 0), (1, 0), (0, 1), (1, 1))):
        side = corner.width()
        photo.tk.call(photo, "copy", corner, "-to", x * (width - side), y * (height - side), "-compositingrule",
                      "overlay")


def clip_corners(master, radius, ground):
    """Four pictures in the ground's colour that leave a round corner free, for rounded()."""
    cache = master._root().__dict__.setdefault("_atlas_looks", {})
    key = ("hud-clip-corner", radius, ground, hard_edges())
    if key not in cache:
        shapes, tone = {}, _rgb(ground)
        for which, (right, low) in {"nw": (0, 0), "ne": (1, 0), "sw": (0, 1), "se": (1, 1)}.items():
            pixels = bytearray(bytes((*tone, 0)) * (radius * radius))
            for y in range(radius):
                for x in range(radius):
                    cover = max(0.0, min(1.0, radius - math.hypot(radius - x - .5, radius - y - .5) + .5))
                    if hard_edges():
                        cover = 1.0 if cover >= .5 else 0.0
                    column, row = (radius - 1 - x if right else x), (radius - 1 - y if low else y)
                    pixels[(row * radius + column) * 4 + 3] = round(255 * (1 - cover))
            shapes[which] = _tk_photo(master, pixels, radius, radius)
        cache[key] = shapes
    return cache[key]
