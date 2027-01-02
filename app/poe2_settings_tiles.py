"""The large clickable parts of the options (Fabi's draft of 24.12.2026, L337): the start page's tiles, the topics at
the left, the head line with its round buttons, the views as pictures and the scene that shows how large the Runbook is.

Each is one canvas that draws itself for the size it gets, so the options fill their window without empty borders. The
pictures are drawn, not photographed: they follow the theme and the language.
"""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont

from poe2_atlas_looks import smooth_edges
from poe2_build_art import build_icon
from poe2_market import market_unit_art
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon, draw_box, photo_disc, photo_scene, round_check

TILE_RADIUS = 18
PICTURES = Path(__file__).resolve().parent / "images" / "options"  # scenes of the game (Fabi's choice B, L344)
SCENE_INK, SCENE_SHADE = "#f6f4ef", "#0b0c0d"  # words on a scene and their shadow
# Behind the name of a tile's pages: a loading screen of the game and how far down the cut begins.
SCENES = {tile: (PICTURES.parent / "campaign" / f"laden-{name}.png", top) for tile, name, top in (
    ("price", "act4trade", .4), ("campaign", "act3forestexpedition", .42), ("endgame", "atziriloadingscreen", .45),
    ("build", "caravanlandscape", .62), ("look", "graveyard", .62), ("no_hud", "oldforest", .6),
    ("keys", "castleloadingscreen", .12), ("start", "forestcamploadingscreen", .4))}
RARE, FAST, PATIENT, LINK = "#e9df6d", "#7fc98a", "#d9b25f", "#7fc4d6"
CHOSEN_MARK = "#3f8f4f"
CHECKED_ITEM = "assets/items/ac449fd7840c764a2654.webp"  # the body armour in the picture of the mini notice
FADED = .55  # how far a greyed out picture steps back towards its ground
LANGUAGES = {"de": 0, "hybrid": 1, "en": 2}


def margins(index, count, gap):
    """The space before and behind the `index`th of `count` cells, so that all are equally large with `gap` between."""
    before = round(index * gap / count)
    return before, round(gap * (count - 1) / count) - before


def longest_word(widget, family, high, text, weight="bold"):
    """How wide the longest word of a name `high` pixels tall is."""
    font = tkfont.Font(root=widget, family=family, size=-high, weight=weight)
    return max(map(font.measure, text.split()), default=0)


class CanvasButton(tk.Canvas):
    """A canvas that is pressed: by the mouse, by Return or the space bar, or by invoke()."""

    def __init__(self, parent, command):
        super().__init__(parent, bd=0, highlightthickness=0, width=1, height=1, takefocus=True, cursor="hand2")
        self.command, self.look, self.lit, self.selected, self.disabled = command, None, False, False, False
        self.bind("<Configure>", self.draw)
        self.bind("<Enter>", lambda _event: self.light(True), add="+")
        self.bind("<Leave>", lambda _event: self.light(False), add="+")
        self.bind("<FocusIn>", lambda _event: self.light(True), add="+")
        self.bind("<FocusOut>", lambda _event: self.light(False), add="+")
        self.bind("<ButtonRelease-1>", self._released)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _event: self.invoke())

    def _released(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if not self.disabled:
            self.command()
        return "break"

    def state(self, states):
        """As ttk's: ["disabled"] greys it out and takes no press, ["!disabled"] brings it back."""
        disabled = "disabled" in states
        if disabled != self.disabled:
            self.disabled = disabled
            self.configure(cursor="arrow" if disabled else "hand2", takefocus=not disabled)
            self.draw()

    def light(self, lit):
        if lit != self.lit:
            self.lit = lit
            self.draw()

    def apply(self, look, ground):
        self.look, self.ground = look, ground
        self.configure(bg=ground)
        self.draw()

    def select(self, selected):
        if selected != self.selected:
            self.selected = selected
            self.draw()

    def surface(self, fill):
        """The rounded ground over the whole canvas; returns its colour."""
        look = self.look
        fill = look.active if self.selected else fill
        if self.disabled:
            fill = mix_color(fill, look.row, FADED)
        elif self.lit:
            fill = mix_color(fill, look.text, .05)
        self.delete("all")
        self.kept = draw_box(self, 0, 0, self.winfo_width(), self.winfo_height(), look.px(TILE_RADIUS), fill)
        return fill

    def draw(self, _event=None):
        raise NotImplementedError


class Tile(CanvasButton):
    """A tile of the start page: a round picture from the game (its sign where the picture is missing), beside it its
    name and what is set there now."""

    def __init__(self, parent, icon, name, value, command, picture=""):
        super().__init__(parent, command)
        self.icon, self.name, self.value, self.scene = icon, name, value, picture

    def draw(self, _event=None):
        look, width, height = self.look, self.winfo_width(), self.winfo_height()
        if look is None or width <= 1:
            return
        self.surface(look.panel)
        px, pad = look.px, look.px(18)
        size = max(px(24), min(px(76), height - 2 * px(10), round(width * .3)))
        with smooth_edges():
            self.picture = photo_disc(self, PICTURES / f"tile-{self.scene}.png", size) if self.scene else None
            if self.picture is None:
                self.picture = disc_icon(self, size, glyph=self.icon, color=look.text, ground=look.shell, fill_share=.66)
        self.create_image(pad, height // 2, anchor="w", image=self.picture)
        left = pad + size + px(15)
        room = max(1, width - left - px(12))
        name = self.create_text(left, 0, anchor="nw", text=self.name(), fill=look.text, justify="left", width=room)
        value = self.create_text(left, 0, anchor="nw", text=self.value(), fill=look.muted, justify="left", width=room)
        for share in (1, .92, .84, .76, .68):  # a low tile with long words: smaller writing instead of cut lines
            self.itemconfigure(name, font=(look.family, -round(look.fpx(18) * share), "bold"))
            self.itemconfigure(value, font=(look.family, -round(look.fpx(13.5) * share)))
            self.coords(value, left, self.bbox(name)[3])
            if self.bbox(value)[3] <= height - px(4):
                break
        down = max(0, (height - self.bbox(value)[3]) // 2)
        for text in (name, value):
            self.move(text, 0, down)


class Hero(tk.Canvas):
    """The head of the start page: a scene from the game behind the brand line, the question and the search field
    (Fabi, 25.12.2026: "zu sehr grau in grau"). It lies over the head line and runs into the page's ground below.

    brand(): (icon, brand, function, the two fonts, colour of the dot, version). The search field and the round buttons
    are widgets of their own; arrange() places them on it."""

    # How much of the page's ground lies over the scene, from the top: on the start page and behind a page's name.
    FADE = ((0, .72), (.24, .14), (.5, .14), (1, 1))
    PAGE_FADE = ((0, .5), (.35, .22), (.6, .22), (1, 1))

    def __init__(self, parent, brand, question, decorate):
        super().__init__(parent, bd=0, highlightthickness=0, width=1, height=1)
        self.brand, self.question, self.decorate = brand, question, decorate
        self.look, self.field, self.buttons, self.job = None, None, [], None
        self.scene, self.scene_key, self.box, self.kept = None, None, None, []
        self.asks, self.head, self.drawn, self.name, self.picture = False, 0, None, "", None
        self.held = False  # while the window arranges itself: drawn once at the end, at its final size
        self.bind("<Configure>", self._resized)

    def _resized(self, _event=None):
        """The scene is scaled once the window rests; until then the last one stays."""
        size = self.winfo_width(), self.winfo_height()
        if self.held or self.look is None or size == self.drawn:
            return
        self.draw(scale=self.scene is None)
        if self.scene_key is not None and self.scene_key[:2] != size:
            if self.job is not None:
                self.after_cancel(self.job)
            self.job = self.after(40, self._rested)

    def _rested(self):
        self.job = None
        self.draw()

    def release(self):
        """Everything has its place: the one drawing the changes since `held` ask for."""
        self.held = False
        if self.job is not None:
            self.after_cancel(self.job)
        self._rested()

    def destroy(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        super().destroy()

    def apply(self, look, field):
        self.look, self.field = look, field
        self.configure(bg=look.shell)
        self.draw()

    def show(self, name="", scene=None):
        """The start page, or the name of a page over the scene (path, how far down the cut begins) of its tile."""
        if (name, scene) != (self.name, self.picture):
            self.name, self.picture = name, scene
            self.draw()

    def paint_scene(self, width, height):
        path, top = self.picture or (PICTURES / "start.png", .2)
        key = width, height, self.look.shell, path
        if key != self.scene_key:
            self.scene = photo_scene(self, path, width, height, self.look.shell,
                                     self.PAGE_FADE if self.name else self.FADE, top)
            self.scene_key = key

    def arrange(self, box, asks, head):
        """box: where the search field lies (x, y, width, height); asks: whether the question stands above it; head: the
        height of the brand line."""
        if (box, asks, head) != (self.box, self.asks, self.head):
            self.box, self.asks, self.head = box, asks, head
            self.draw()

    def over_field(self, event):
        """Whether a press meets the round ends of the search field: the middle is the field itself."""
        left, top, wide, high = self.box or (0, 0, 0, 0)
        return left <= event.x < left + wide and top <= event.y < top + high

    def draw(self, scale=True):
        look, width, height = self.look, self.winfo_width(), self.winfo_height()
        if self.held or look is None or self.box is None or width <= 1 or height <= 1:
            return
        if scale:
            self.paint_scene(width, height)
        self.delete("all")
        self.drawn = width, height
        px, middle = look.px, self.head // 2
        if self.scene is not None:
            self.create_image(0, 0, anchor="nw", image=self.scene)
        icon, brand, name, (brand_font, name_font), sand, version = self.brand()
        x, right = px(20), width - px(20)
        for button in self.buttons:
            if button.leads:
                if self.name:
                    button.place(x=x, y=self.name_line(height), anchor="w")
                    x += button.size[0] + px(16)
                else:
                    button.place_forget()
            elif button.shown():
                right -= button.size[0]
                button.place(x=right, y=middle, anchor="w")
                right -= px(12)
            else:
                button.place_forget()
        if self.name:
            self.draw_name(x, right, height)
            return
        self.kept = [icon]
        if icon is not None:
            self.create_image(x, middle, anchor="w", image=icon)
            x += icon.width() + px(9)
        label = self.create_text(x, middle, anchor="w", text=brand, fill=look.text, font=brand_font)
        size = brand_font[1]
        while self.bbox(label)[2] > right - px(8) and abs(size) > 10:  # the narrowest window with large writing
            size += 1 if size < 0 else -1
            self.itemconfigure(label, font=(brand_font[0], size, *brand_font[2:]))
        x = self.bbox(label)[2]
        with smooth_edges():
            dot = disc_icon(self, px(8), ground=sand)
            self.kept.append(dot)
            mark = self.create_image(x + px(11), middle, anchor="w", image=dot)
            brand_end = x
            title = self.create_text(x + px(30), middle, anchor="w", text=name, fill=look.text, font=name_font)
            x = self.bbox(title)[2]
            if x > right - px(8):  # a narrow window with large writing: the brand alone, nothing below the buttons
                self.delete(title, mark)
                x = brand_end
            note = self.create_text(right, middle, anchor="e", text=version, fill=look.muted,
                                    font=(look.family, -look.fpx(12)))
            if self.bbox(note)[0] < x + px(16):
                self.delete(note)
            else:
                right = self.bbox(note)[0]
            self.decorate(self, (x + px(15), px(7), right - px(12), self.head - px(7)))
            left, top, wide, high = self.box
            self.kept += draw_box(self, left, top, left + wide, top + high, high / 2, self.field)
        if self.asks:
            self.shaded(width // 2, top - px(16), "s", self.question(), look.fpx(32), width - px(40))
        for button in self.buttons:
            button.paint()

    def tall(self, height):
        """Whether a strip of the scene shows below the head line; a sliver of it holds no larger name."""
        return height - self.head > self.look.px(24)

    def name_line(self, height):
        return (self.head + height) // 2 - self.look.px(8) if self.tall(height) else height // 2

    def draw_name(self, x, right, height):
        """A page: its name beside the way back, the Christmas theme's fir behind it."""
        px, middle = self.look.px, self.name_line(height)
        self.kept = []
        end = self.shaded(x, middle, "w", self.name, self.look.fpx(26 if self.tall(height) else 20), right - x - px(12))
        self.decorate(self, (end + px(15), px(7), right - px(12), self.head - px(7)))
        for button in self.buttons:
            button.paint()

    def shaded(self, x, y, anchor, text, size, room):
        """Large words on the scene, as large as the room lets them be; their shadow keeps them readable. Returns their
        right end."""
        font = tkfont.Font(root=self, family=self.look.family, size=-size, weight="bold")
        while size > self.look.px(16) and font.measure(text) > room:
            size -= 2
            font.configure(size=-size)
        plain = self.scene is None
        for step, color in ((0, self.look.text),) if plain else ((2, SCENE_SHADE), (1, SCENE_SHADE), (0, SCENE_INK)):
            words = self.create_text(x + step, y + step, anchor=anchor, text=text, fill=color, font=font)
        return self.bbox(words)[2]


class SceneTitle(tk.Canvas):
    """The head of a small window: a scene of the game, on it a short line and the page's title. It runs into the
    window's ground below."""

    def __init__(self, parent, width, px, ground, muted, fonts):
        super().__init__(parent, bg=ground, bd=0, highlightthickness=0, width=width, height=1)
        self.wide, self.px, self.ground, self.muted, self.fonts = width, px, ground, muted, fonts
        self.title, self.line, self.scene = "", "", None

    def show(self, line, title, scene):
        px, pad = self.px, self.px(24)
        self.line, self.title = line, title
        self.delete("all")
        y = px(44)
        items = []
        for words, font, color, gap in ((line, self.fonts[0], mix_color(SCENE_INK, SCENE_SHADE, .2), px(3)),
                                        (title, self.fonts[1], SCENE_INK, px(14))):
            for step, fill in ((2, SCENE_SHADE), (1, SCENE_SHADE), (0, color)):
                items.append(self.create_text(pad + step, y + step, anchor="nw", text=words, fill=fill, font=font,
                                              width=self.wide - 2 * pad, justify="left"))
            y = self.bbox(items[-1])[3] + gap
        path, top = scene
        self.scene = photo_scene(self, path, self.wide, y, self.ground, Hero.PAGE_FADE, top)
        if self.scene is not None:
            self.tag_lower(self.create_image(0, 0, anchor="nw", image=self.scene))
        self.configure(height=y)


class HeroButton(tk.Label):
    """A round button on the hero. Its corners show the scene behind them: Tk knows no see-through widgets."""

    def __init__(self, hero, icon, size, command, shown=lambda: True, *, leads=False):
        super().__init__(hero, bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2", takefocus=True)
        self.hero, self.icon, self.size, self.command, self.shown, self.lit = hero, icon, size, command, shown, False
        self.leads = leads  # the way back, at the left of a page's name
        for sequence, lit in (("<Enter>", True), ("<Leave>", False), ("<FocusIn>", True), ("<FocusOut>", False)):
            self.bind(sequence, lambda _event, lit=lit: self.light(lit), add="+")
        self.bind("<ButtonRelease-1>", self._released)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _event: self.invoke())
        hero.buttons.append(self)

    def _released(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        self.command()
        return "break"

    def light(self, lit):
        if lit != self.lit:
            self.lit = lit
            self.paint()

    def paint(self):
        hero, look, (wide, high) = self.hero, self.hero.look, self.size
        if look is None or not self.shown():
            return
        fill = mix_color(hero.field, look.text, .1) if self.lit else hero.field
        self.picture = tk.PhotoImage(master=self._root(), width=wide, height=high)
        info = self.place_info()
        if hero.scene is not None and info:
            x, y = int(info["x"]), int(info["y"]) - high // 2
            scene = hero.scene
            if 0 <= x and x + wide <= scene.width() and 0 <= y and y + high <= scene.height():
                self.picture.tk.call(self.picture.name, "copy", scene.name, "-from", x, y, x + wide, y + high)
        with smooth_edges():
            disc = disc_icon(self, high, glyph=self.icon, color=look.text, ground=fill, fill_share=.5)
        self.picture.tk.call(self.picture.name, "copy", disc.name, "-to", (wide - high) // 2, 0,
                             "-compositingrule", "overlay")
        self.configure(image=self.picture, bg=look.shell)


class Topic(CanvasButton):
    """A topic at the left of a page: a round picture (its sign where that is missing) and its name; in a narrow window
    the picture alone."""

    def __init__(self, parent, icon, name, command, picture=""):
        super().__init__(parent, command)
        self.icon, self.name, self.scene, self.narrow = icon, name, picture, False

    def draw(self, _event=None):
        look, width, height = self.look, self.winfo_width(), self.winfo_height()
        if look is None or width <= 1:
            return
        self.surface(look.panel)
        px = look.px
        size = max(px(22), min(px(60), height - px(12)))
        with smooth_edges():
            self.picture = photo_disc(self, PICTURES / f"topic-{self.scene}.png", size) if self.scene else None
            if self.picture is None:
                self.picture = disc_icon(self, size, glyph=self.icon, color=look.text, ground=look.shell, fill_share=.62)
        if self.narrow:
            self.create_image(width // 2, height // 2, image=self.picture)
            return
        self.create_image(px(18), height // 2, anchor="w", image=self.picture)
        left = px(18) + size + px(14)
        room, high = max(1, width - left - px(12)), look.fpx(15.5)
        # Large writing: a long word keeps to one line.
        while high > px(12) and longest_word(self, look.family, high, self.name()) > room:
            high -= 1
        self.create_text(left, height // 2, anchor="w", text=self.name(), fill=look.text, justify="left",
                         font=(look.family, -high, "bold"), width=room)


class PictureCard(CanvasButton):
    """A choice as a picture: what it looks like, its name and a few words."""
    # Of the card's height, what its words take at the usual writing: the picture keeps the rest at any writing.
    WORDS = 66

    def __init__(self, parent, picture, name, text, command, *, height=190):
        super().__init__(parent, command)
        self.picture, self.name, self.text, self.least = picture, name, text, height

    def apply(self, look, ground):
        self.configure(height=look.px(self.least))
        super().apply(look, ground)

    def draw(self, _event=None):
        look, width, height = self.look, self.winfo_width(), self.winfo_height()
        if look is None or width <= 1:
            return
        self.surface(look.row)
        tone = (lambda color: mix_color(color, look.row, FADED)) if self.disabled else lambda color: color
        px, pad = look.px, look.px(10)
        low = look.fpx(12.5)
        while low > px(9) and longest_word(self, look.family, low, self.text(), "normal") > width - 2 * pad:
            low -= 1
        text = self.create_text(pad + px(4), height - pad, anchor="sw", text=self.text(), fill=tone(look.muted),
                                font=(look.family, -low), width=max(1, width - 2 * pad))
        high = look.fpx(15)
        # As in a topic: in a narrow window at large writing a long word keeps to one line ("Mini-Hinwei/s").
        while high > px(12) and longest_word(self, look.family, high, self.name()) > width - 2 * pad:
            high -= 1
        name = self.create_text(pad + px(4), self.bbox(text)[1] - px(1), anchor="sw", text=self.name(),
                                fill=tone(look.text), font=(look.family, -high, "bold"), width=max(1, width - 2 * pad))
        # Larger or more words make the card taller, not its picture smaller (26.12.2026: unreadable at 130 %).
        needed = max(px(self.least), px(self.least - self.WORDS) + height - self.bbox(name)[1] + px(7) + pad)
        if self.winfo_pixels(self.cget("height")) != needed:
            self.configure(height=needed)
        x0, y0, x1, y1 = pad, pad, width - pad, self.bbox(name)[1] - px(7)
        if y1 - y0 < px(40):
            return
        self.kept += draw_box(self, x0, y0, x1, y1, px(12), look.shell)
        paint_view(self, look, self.picture, (x0, y0, x1, y1), tone)
        if self.selected:
            self.mark = round_check(self, px(22), True, tone(CHOSEN_MARK), tone("#ffffff"))
            self.create_image(x1 - px(5), y0 + px(5), anchor="ne", image=self.mark)


class _Pen:
    """Draws in units of a small picture, `width` × `height` units large, centred in a box of the canvas."""

    def __init__(self, canvas, look, box, width, height, tone):
        x0, y0, x1, y1 = box
        self.canvas, self.look, self.tone = canvas, look, tone
        self.scale = min((x1 - x0) / width, (y1 - y0) / height)
        self.x = x0 + (x1 - x0 - width * self.scale) / 2
        self.y = y0 + (y1 - y0 - height * self.scale) / 2

    def at(self, x, y):
        return round(self.x + x * self.scale), round(self.y + y * self.scale)

    def font(self, size, bold=False):
        return self.look.family, -max(6, round(size * self.scale)), "bold" if bold else "normal"

    def box(self, x, y, width, height, fill, radius=6):
        self.canvas.kept += draw_box(self.canvas, *self.at(x, y), *self.at(x + width, y + height),
                                     max(2, round(radius * self.scale)), fill)

    def text(self, x, y, text, size=10, *, color=None, bold=False, anchor="w"):
        return self.canvas.create_text(*self.at(x, y), text=text, fill=self.tone(color or self.look.text), anchor=anchor,
                                       font=self.font(size, bold))

    def coin(self, x, y, size=14, unit="Divine Orb"):
        self.art(x, y, size, market_unit_art(unit))

    def art(self, x, y, size, ref):
        picture = build_icon(self.canvas, ref, max(8, round(size * self.scale)))
        if picture is not None:
            self.canvas.kept.append(picture)
            self.canvas.create_image(*self.at(x, y), image=picture)

    def sign(self, x, y, size, glyph, *, color=None, ground=None, badge=None):
        picture = disc_icon(self.canvas, round(size * self.scale), glyph=glyph,
                            color=self.tone(color or self.look.text), ground=ground or self.look.row, badge=badge, fill_share=.66)
        self.canvas.kept.append(picture)
        self.canvas.create_image(*self.at(x, y), image=picture)

    def pointer(self, x, y, size):
        """The mouse, its tip at x, y."""
        shape = ((0, 0), (0, .8), (.19, .63), (.32, .95), (.46, .89), (.33, .58), (.58, .56))
        points = [value for dx, dy in shape for value in self.at(x + dx * size, y + dy * size)]
        self.canvas.create_polygon(points, fill=self.tone(self.look.text), outline=self.tone(self.look.shell),
                                   width=max(1, round(self.scale)))

    def flow(self, x, y, width, words, size=10, line=15):
        """Words that wrap; a pair (text, colour) is a term in its colour."""
        # By its parts: from font=… Tk rounds to whole points, and at 200 % six pixels became five (25.12.2026).
        family, high, weight = self.font(size)
        font = tkfont.Font(root=self.canvas, family=family, size=high, weight=weight)
        left, room, space = 0, width * self.scale, font.measure(" ")
        for part in words:
            text, color = part if isinstance(part, tuple) else (part, self.look.text)
            for word in text.split():
                wide = font.measure(word)
                if left and left + wide > room:
                    left, y = 0, y + line
                px, py = self.at(x, y)
                self.canvas.create_text(px + left, py, text=word, fill=self.tone(color), anchor="w", font=font)
                left += wide + space
        return y + line


def paint_view(canvas, look, view, box, tone=lambda color: color):
    """The picture of one view of the price check (verdict, classic, toast) or of the campaign guide (its modes).
    tone: what a greyed out picture makes of each colour."""
    index = LANGUAGES[look.language()]
    say = lambda de, hybrid, en: (de, hybrid, en)[index]
    if view in ("verdict", "classic", "toast"):
        _paint_price(_Pen(canvas, look, box, 226, 170, tone), view, say)
    else:
        _paint_campaign(_Pen(canvas, look, box, 300, 178, tone), view, say)


def _paint_notice(pen, say):
    """The mini notice over the game: the mouse on an item of the inventory, above it the notice with its price."""
    look, side, gap = pen.look, 26, 4
    cell = mix_color(look.shell, look.panel, .55)
    left, top = 10, 64
    # The checked item takes two by three cells, as in the game.
    pen.box(left + side + gap, top, 2 * side + gap, 3 * side + 2 * gap, look.field, 5)
    pen.art(left + 2 * side + 1.5 * gap, top + 1.5 * side + gap, 60, CHECKED_ITEM)
    held = {(4, 0): "Exalted Orb", (5, 0): "Chaos Orb", (4, 1): "Orb of Annulment"}
    for row in range(3):
        for column in range(7):
            if column in (1, 2):
                continue
            x, y = left + column * (side + gap), top + row * (side + gap)
            pen.box(x, y, side, side, cell, 5)
            if unit := held.get((column, row)):
                pen.coin(x + side / 2, y + side / 2, 18, unit)
    pen.box(10, 4, 206, 54, look.panel, 8)
    pen.text(18, 15, say("Rares Wams", "Rare Body Armour", "Rare Body Armour"), 10.5, color=RARE, bold=True)
    # The two prices of the Verdict, small: their signs say which is which, words would not fit.
    for x, glyph, price, color in ((16, "bolt", "9", FAST), (115, "hourglass", "11", PATIENT)):
        pen.box(x, 26, 95, 23, look.field, 5)
        pen.sign(x + 14, 37.5, 18, glyph, color=color, ground=mix_color(look.field, color, .16))
        pen.text(x + 72, 37.5, price, 12, bold=True, anchor="e")
        pen.coin(x + 83, 37.5, 15)
    # The line that runs down until it closes.
    pen.box(16, 53, 194, 2, look.field, 1)
    pen.box(16, 53, 122, 2, look.muted, 1)
    pen.pointer(left + 2 * side + 2 * gap, top + side, 26)


def _paint_price(pen, view, say):
    if view == "toast":
        return _paint_notice(pen, say)
    look = pen.look
    pen.box(10, 8, 206, 26, look.panel)
    pen.text(20, 21, say("Rares Wams", "Rare Body Armour", "Rare Body Armour"), 11, color=RARE, bold=True)
    if view == "verdict":
        for x, title, price, color in ((10, say("Schnell weg", "Schnell weg", "Sells fast"), "9", FAST),
                                       (116, say("Mit Geduld", "Mit Geduld", "With patience"), "11", PATIENT)):
            pen.box(x, 40, 100, 56, look.panel)
            pen.text(x + 9, 54, title, 9.5, color=color, bold=True)
            pen.text(x + 9, 78, price, 20, bold=True)
            pen.coin(x + 46, 78, 20)
        line = pen.text(12, 114, say("Ähnliche Items ab 9", "Ähnliche Items ab 9", "Similar items from 9"), 9.5,
                        color=look.muted)
        pen.coin((pen.canvas.bbox(line)[2] - pen.x) / pen.scale + 9, 114, 13)
        for y in (128, 146):
            pen.box(10, y, 206, 14, look.panel, 5)
        return
    life = say("+198 Leben", "+198 Life", "+198 Life")
    resistance = say("+42% Feuerwiderstand", "+42% Fire Resistance", "+42% Fire Resistance")
    skill = say("+29 Geschick", "+29 Dexterity", "+29 Dexterity")
    mods = (life, "179–217", True), (resistance, "41–45%", True), (skill, "27–31", False)
    y, canvas, spans, tight = 39, pen.canvas, [], False
    for text, span, chosen in mods:
        pen.box(10, y, 206, 20, look.panel, 5)
        pen.box(17, y + 6, 8, 8, look.text if chosen else look.field, 2)
        name = pen.text(31, y + 10, text, 9.5)
        spans.append(pen.text(209, y + 10, span, 9.5, anchor="e", color=look.muted))
        tight |= canvas.bbox(name)[2] >= canvas.bbox(spans[-1])[0]
        y += 23
    if tight:
        canvas.delete(*spans)  # large writing leaves a small picture, whose letters shrink no further
    y += 6
    for price in ("9", "10"):
        pen.box(10, y, 206, 22, look.panel, 5)
        pen.text(18, y + 11, say("Angebot", "Angebot", "Listing"), 9.5, color=look.muted)
        pen.text(188, y + 11, price, 11, bold=True, anchor="e")
        pen.coin(200, y + 11, 15)
        y += 25


def _paint_campaign(pen, view, say):
    look = pen.look
    waypoint = (say("Wegpunkt", "Waypoint", "Waypoint"), LINK)
    altar = (say("Ritualaltar", "Ritual Altar", "Ritual Altar"), LINK)
    long_way = (say("Aktiviere den", "Aktiviere den", "Activate the"), waypoint,
                say("und geh zum", "und geh zum", "and go to the"), altar, say("in der Gebietsmitte.", "in der Gebietsmitte.", "in the middle of the area."))
    if view in ("focus", "modern"):
        pen.text(150, 16, say("Jagdgründe", "Hunting Grounds", "Hunting Grounds"), 10.5, bold=True, anchor="center")
    if view == "focus":
        pen.box(48, 30, 204, 92, look.panel)
        pen.text(60, 44, say("Jetzt", "Jetzt", "Now"), 9, color=look.muted)
        pen.flow(60, 60, 184, long_way, 11, 16)
        pen.box(60, 100, 66, 17, look.field, 8)
        pen.text(93, 108, say("Erledigt", "Erledigt", "Done"), 9, anchor="center", bold=True)
        for x, name in ((48, "Route"), (152, "Quest")):
            pen.box(x, 128, 100, 28, look.panel)
            pen.text(x + 12, 142, name, 9.5, bold=True)
        return
    if view == "modern":
        pen.box(48, 30, 204, 58, look.panel)
        pen.sign(76, 59, 38, "ritual", ground=look.shell)
        pen.text(104, 52, say("Geh zum Ritualaltar", "Geh zum Ritual Altar", "Go to the Ritual Altar"), 12, bold=True)
        pen.text(104, 69, say("Mitten im Gebiet", "Mitten im Gebiet", "In the middle"), 9.5, color=look.muted)
        pen.box(48, 94, 204, 62, look.panel)
        for index, (glyph, name) in enumerate((("endgame", waypoint[0]), ("ritual", "Ritual"), ("boss", "Boss"),
                                               ("forward", say("Weiter", "Weiter", "Next")))):
            x = 74 + index * 51
            pen.sign(x, 116, 28, glyph, ground=look.active if index == 1 else look.shell,
                     badge=CHOSEN_MARK if index == 0 else None)
            pen.text(x, 142, name, 8, anchor="center", color=look.muted)
        return
    pen.box(48, 12, 204, 24, mix_color(look.panel, LINK, .3))
    pen.text(62, 24, "Layout", 11.5, bold=True)
    rows = (long_way, (say("Nimm danach den Weg nach Osten: Hier laufen die Wege zusammen.",
                           "Nimm danach den Weg nach Osten: Hier laufen die Wege zusammen.",
                           "Then take the way east: this is where the paths meet."),)) if view == "basis" else (
        (waypoint, "·", altar, say("in der Mitte", "in der Mitte", "in the middle")),
        (say("Weiter nach Osten", "Weiter nach Osten", "On to the east"),),
        (say("Boss vor dem Ausgang", "Boss vor dem Ausgang", "Boss before the exit"),))
    y = 52
    for words in rows:
        pen.box(52, y - 6, 11, 11, look.field, 3)
        y = pen.flow(72, y, 176, words, 11, 16) + 7


class SizeScene(tk.Canvas):
    """The screen with the Runbook on it, as large, as wide and as see-through as the sliders say.

    place(): (screen width, HUD x, y, width, height, zoom in percent, transparency in percent)."""

    LOW, HIGH = ("#30382e", "#1c2420", "#2b2119"), .45

    def __init__(self, parent, place, words):
        super().__init__(parent, bd=0, highlightthickness=0, width=1, height=1)
        self.place_of, self.words, self.look = place, words, None
        self.bind("<Configure>", self.draw)

    def apply(self, look, ground):
        self.look, self.ground = look, ground
        self.configure(bg=ground, height=look.px(120))
        self.draw()

    def shade(self, share):
        first, middle, last = self.LOW
        return mix_color(first, middle, share / self.HIGH) if share < self.HIGH else \
            mix_color(middle, last, (share - self.HIGH) / (1 - self.HIGH))

    def draw(self, _event=None):
        look, width, height = self.look, self.winfo_width(), self.winfo_height()
        if look is None or width <= 1 or not self.winfo_exists():
            return
        self.delete("all")
        px, bands = look.px, 36
        for index in range(bands):
            self.create_rectangle(width * index // bands, 0, width * (index + 1) // bands, height, width=0,
                                  fill=self.shade(index / (bands - 1)))
        screen, x, y, wide, high, zoom, clear = self.place_of()
        scale = width / max(1, screen)
        x0 = max(0, min(width - px(20), x * scale))
        x1, y0 = min(width, x0 + wide * scale), max(px(6), min(height / 3, y * scale))
        y1 = min(height - px(6), y0 + high * scale)
        share = clear / 100
        behind = self.shade((x0 + x1) / 2 / width)
        ground, tile, ink = (mix_color(color, behind, share) for color in (look.shell, look.field, look.text))
        self.kept = draw_box(self, x0, y0, x1, y1, px(7), ground)
        line, step = max(2, round(4 * scale * 2.4 * zoom / 100 * px(1))), 0
        pad, top = max(3, round(16 * scale * zoom / 100 * px(1))), y0
        row = max(10, round(62 * scale * zoom / 100 * px(1)))
        while top + pad + row <= y1 - pad / 2 and step < 12:
            self.kept += draw_box(self, x0 + pad, top + pad, x1 - pad, top + pad + row - 3, max(2, px(3)), tile)
            self.create_rectangle(x0 + 2 * pad, top + pad + row / 2 - line, x0 + 2 * pad
                                  + (x1 - x0 - 4 * pad) * (.75 if step % 2 else .5), top + pad + row / 2,
                                  width=0, fill=ink)
            top, step = top + row, step + 1
        # Round corners over the picture, in the colour of the page.
        for corner, cx, cy in (("nw", 0, 0), ("ne", width, 0), ("sw", 0, height), ("se", width, height)):
            self._corner(corner, cx, cy)
        # At the end the Runbook leaves free.
        left = (x0 + x1) / 2 > width / 2
        self.create_text(px(16) if left else width - px(16), height - px(12), anchor="sw" if left else "se",
                         text=self.words(), fill="#cdd3cb", font=(look.family, -look.fpx(12.5)))

    def _corner(self, which, x, y):
        """The page's ground outside a quarter circle, as short steps."""
        radius = self.look.px(12)
        for step in range(radius):
            gap = radius - (radius ** 2 - (radius - step - .5) ** 2) ** .5
            top = step if "n" in which else y - step - 1
            left = 0 if "w" in which else x - round(gap)
            self.create_rectangle(left, top, left + round(gap), top + 1, width=0, fill=self.ground)
