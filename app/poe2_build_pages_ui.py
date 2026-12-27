"""The topic pages of an open build (Fabi, 22.12.2026, Doku/Entwurf-HUD-Markt-Build): the build on one flat line as high
as the search row in place of the start page's large head, the key gems as round pictures, and the rotation as steps to
take in at a glance, each with its picture, its name and the first sentence; a click shows the whole text."""

from dataclasses import dataclass
from datetime import datetime
import math
import re
import tkinter as tk

from poe2_build_loadout_ui import SKILL_COLOR, _fit_caption, _gem_entry, _icon_size, _wrapping
from poe2_language import display_label
from poe2_overlay_controls import FlowRow, round_corners
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import CARD_RADIUS, RoundPill, as_font, disc, disc_icon, fit_pill, fold_disc, pill_image


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# What a phase's name says about where it is played: its act or maps, its levels and tiers.
PLACE = re.compile(r"(?:Akt|Act|Level|Tier)\b.*|(?:ab )?T\d.*|(?:\w+ )?Maps", re.IGNORECASE)
# A full stop after one of these ends no sentence.
SHORT_WORDS = frozenset("z b d h u a e g i ii iii ca bzw inkl exkl min max evtl ggf usw etc vs lv lvl nr no approx sek sec "
                        "std ggü sog".split())


def short_day(stamp, language, now=None):
    """The day of a time stamp as the build line's chip shows it: "15.12." or "15 Dec", with the year once it is over."""
    day, now = datetime.fromtimestamp(stamp), now or datetime.now()
    if language == "en":
        return f"{day.day} {MONTHS[day.month - 1]}" + (f" {day.year}" if day.year != now.year else "")
    return day.strftime("%d.%m." if day.year == now.year else "%d.%m.%y")


def phase_place(label, language):
    """The parts of a phase's name that say where it is played ("Akt 5 · Level 56–59"), "" with fewer than two."""
    parts = tuple(dict.fromkeys(part for part in label.split(" · ") if PLACE.fullmatch(part.strip())))
    if language == "en":  # the guides name their phases in German only
        parts = tuple(re.sub(r"^Akt\b", "Act", part) for part in parts)
    return " · ".join(parts) if len(parts) > 1 else ""


def opening(text):
    """The first sentence of a guide text, or its first line; the whole text where it has no such parts. A few words
    alone ("Set I.") and an abbreviation carry on with the next sentence."""
    text = text.strip()
    for found in re.finditer(r"[.!?…]+[)\"“”»’]*\s+|\s*\n\s*", text):
        head = text[:found.end()].strip()
        if "\n" in found.group():
            return head
        words = head.split()
        last = words[-1].strip("(„\"“»").rstrip(".").casefold()
        if len(words) < 3 or (words[-1].endswith(".") and (last in SHORT_WORDS or last.rpartition(".")[2] in SHORT_WORDS)):
            continue
        return head
    return text


def short_name(font, name, room):
    """A build's name cut to its room: after a whole word, but within the next one where that would leave a good part of
    the room empty ("Terence · Spect…" says more than "Terence …")."""
    if font.measure(name) <= room:
        return name
    text = _fit_caption(font, name, room, 1).rstrip("…")
    if font.measure(text) < room * .75:
        longer = name[:next((end for end in range(len(name), 0, -1) if font.measure(name[:end] + "…") <= room), 1)]
        # Three letters of a word at least.
        if len(longer) > len(text) and len(re.split(r"[\s-]", longer)[-1]) > 2:
            text = longer
    return re.sub(r"[\s·–-]+$", "", text) + "…"


def line_name(fonts, name, core, room):
    """(font, text) of a build's name on its line. core is the name without the author it opens with: where the whole
    name has no room the author goes first, "Terence…" would stand on each of his guides (Fabi, 22.12.2026: "welcher
    Build offen ist"). What the build is called, up to the first " · ", is never cut on one line; where it has no room
    there it takes two, the last of the fonts only for that."""
    *single, small = fonts
    for font in single:
        for text in dict.fromkeys((name, core)):
            if font.measure(text) <= room:
                return font, text
    called = core.partition(" · ")[0]
    for font in single:
        if font.measure(called + "…") <= room:
            return font, short_name(font, core, room)
    font = single[-1] if "…" not in _fit_caption(single[-1], called, room, 2) else small
    rows = _fit_caption(font, core, room, 2).split("\n")
    return font, "\n".join(re.sub(r"^· |[\s·]+(?=…?$)", "", row) for row in rows)


# The build on one line ------------------------------------------------------------------------------------------------

def line_sign(window, row, icon, label, command, size):
    """A sign in the line or the head of the open build, lit round under the pointer; its label is its hint."""
    px, theme, surface = window.layout.px, window.theme, row.cget("bg")
    lit = mix_color(theme.control, theme.text, .10)
    button = tk.Button(row, text=label, command=command, bg=surface, fg=theme.text, activebackground=lit,
                       activeforeground=theme.text, bd=0, relief="flat", overrelief="flat", cursor="hand2",
                       highlightthickness=0, padx=0, pady=0)
    window._set_hud_icon(button, icon, size, theme.text)
    button.configure(compound="none", width=size + 2 * px(5), height=size + 2 * px(3))
    round_corners(button, px(8), surface, surface, None, lit, None)
    return button


class BuildLine:
    """The open build on one line, on every page of it: its class picture, its name cut to the room (line_name), the day
    it last changed as a chip, and as signs the way to another build, to the Blueprint planner and out. What the line
    shortens stands in its hints. The name opens the overview and closes it again; ▾ and ▴ say so where the page has no
    topic of its own."""

    def __init__(self, panel, parent, build, caption, core):
        from poe2_companion_ui import build_class_ref, build_entry_class

        self.panel, self.window, self.caption, self.core = panel, panel.overlay, caption, core
        window, app = self.window, self.window.app
        theme, px, english = window.theme, window.layout.px, app.language == "en"
        shell = self.shell = window.card_shell(parent, fill=card_color(theme), radius=px(CARD_RADIUS), inset=px(1),
                                               border_inset=0)
        # What stands in the line has its colour: the frame may come as close to the round corners as their arc lets it.
        shell.set_inset(-(-3 * shell.radius // 10), exact=True)
        shell.pack(fill="x", pady=(0, px(6)))
        self.surface = shell.fill
        row = self.row = tk.Frame(shell.body, bg=self.surface)
        row.pack(fill="x")
        size = window._icon_pixels(15)
        self.close = self._sign("close", "Close build" if english else "Build schließen", app.close_build_guide, size)
        self.blueprint = None
        if window.allows("experimental"):
            self.blueprint = self._sign("blueprint", "Open in Blueprint planner" if english else
                                        "Im Blueprint-Planer öffnen",
                                        lambda: app.open_build_in_blueprint(*window.build_reference_context), size)
        self.change = self._sign("switch", "Switch build" if english else "Build wechseln",
                                 panel._choose_another_build, size)
        texts = panel._build_stamp_texts(build["id"])
        self.day = self._day_chip(build["id"], texts) if texts else None
        self.caret = None
        if panel.build_topic in (None, "overview"):
            self.caret = tk.Label(row, text="▴" if panel.build_topic else "▾", font=window.ui_font(10, "bold"), bd=0,
                                  bg=self.surface, fg=theme.text, padx=px(4), pady=0, cursor="hand2")
            self.caret.pack(side="right")
            self.caret.bind("<ButtonRelease-1>", lambda _event: self._overview())
        class_name = build_entry_class(build)
        picture = disc_icon(row, size + 2 * px(3), art=build_class_ref(class_name) if class_name else None,
                            glyph="build", color=theme.text, ground=self.surface)
        self.photo = tk.Label(row, image=picture, bg=self.surface, bd=0, padx=0, pady=0)
        self.photo.image = picture
        self.photo.pack(side="left", padx=(px(2), px(6)))
        self.fonts = tuple(window.build_guide_font(points, "bold") for points in (10, 9, 8))
        self.name = tk.Button(row, text=caption, command=self._overview, font=self.fonts[0], anchor="w", justify="left",
                              bg=self.surface, fg=theme.text, activebackground=self.surface,
                              activeforeground=theme.text, bd=0, width=1,
                              relief="flat", overrelief="flat", highlightthickness=px(1), padx=0, pady=0, cursor="hand2",
                              highlightbackground=self.surface, highlightcolor=theme.accent)
        self.name.pack(side="left", fill="both", expand=True)
        self.name.bind("<Configure>", self._fit, add="+")

    def _overview(self):
        self.panel._open_build_page(None if self.panel.build_topic == "overview" else "overview")

    def _sign(self, icon, label, command, size):
        button = line_sign(self.window, self.row, icon, label, command, size)
        button.pack(side="right")
        return button

    def _day_chip(self, key, texts):
        window, px, theme = self.window, self.window.layout.px, self.window.theme
        font = window.ui_font(9, "bold")
        chip = tk.Label(self.row, text=short_day(window.app.build_updated(key)[0], window.app.language), font=font,
                        compound="center", bg=self.surface, fg=mix_color(theme.text, theme.control, .18), bd=0, padx=0,
                        pady=0)
        chip.build_id, chip.texts = key, texts

        def paint(width, height):
            chip.pill = pill_image(chip, width, height, mix_color(theme.control, theme.text, .09))
            chip.configure(image=chip.pill)

        fit_pill(chip, font, px(8), px(2), paint)
        chip.pack(side="right", padx=(px(6), px(4)))
        return chip

    def _fit(self, event):
        font, text = line_name(self.fonts, self.caption, self.core, event.width - self.window.layout.px(4))
        if self.name.cget("text") != text or str(self.name.cget("font")) != str(font):
            self.name.configure(text=text, font=font)

    def hints(self):
        """(widget, hint) for the pointer: the whole name where the line cuts it, the time behind the day, the sign."""
        if not self.shell.winfo_exists():
            return
        if self.name.cget("text") != self.caption:
            yield self.name, self.caption
        if self.day is not None:
            yield self.day, self.day.texts[0][0]
        yield self.change, self.change.cget("text")


def fit_phase(button, inset, caption, place, sign, fonts):
    """The phase on one line: its whole name where it fits, else where it is played, else its start; button.full keeps
    the whole name for the hint."""
    def fit(event):
        width = max(1, event.width - inset - fonts[0].measure("  " + sign))
        found = next(((text, font) for text, sizes in ((caption, fonts[:2]), (place, fonts)) if text
                      for font in sizes if font.measure(text) <= width), None)
        text, font = found or (_fit_caption(fonts[0], caption, width, 1), fonts[0])
        button.shortened = text != caption
        if button.cget("text") != f"{text}  {sign}" or str(button.cget("font")) != str(font):
            button.configure(text=f"{text}  {sign}", font=font)

    button.full, button.shortened = caption, False
    button.bind("<Configure>", fit, add="+")


def topic_body(window, parent):
    """The see-through page below the topics: every section on it brings a tile of its own."""
    body = tk.Frame(parent, bg=window.hud_bg, width=1)
    body.guide_card_color = window.hud_bg
    body.see_through = True
    body.pack(fill="x", pady=(window.layout.px(2), 0))
    return body


def _card(window, parent):
    """A round grey card without an edge."""
    px, fill = window.layout.px, card_color(window.theme)
    shell = window.card_shell(parent, fill=fill, radius=px(12), inset=px(3))
    shell.body.guide_card_color = shell.fill
    shell.pack(fill="x", pady=(0, px(6)))
    return shell


# Gems as pictures -----------------------------------------------------------------------------------------------------

def _gem_detail(window, gem):
    """The tooltip of a gem's picture: its description, else its name alone."""
    return _gem_entry(window, gem) or (gem.name, (gem.name, ""))


def _gem_disc(window, canvas, gem, size, surface):
    """A gem's round picture; one without a picture shows the sign of a gem in a dark disc, as its skill tile does."""
    ground = surface if gem.icon else mix_color(window.theme.control, "#000000", .35)
    return disc_icon(canvas, size, art=gem.icon or None, glyph="gem", color=window.theme.text, ground=ground)


def _open_gem(window, gem):
    """Opens the gem's Lexicon entry, as its name in a guide text does; False without one."""
    if gem is None or not gem.record or getattr(window, "welcome_sample", None):
        return False
    return window.open_link(("gem", gem.id)) is not False


def _gem_canvas(window, canvas, gem_at, otherwise=None):
    """Each gem drawn on the canvas has its tooltip and opens the Lexicon with a click, in the game's HUD as well
    (ClickTargets passes a click to what shows the hand); a click beside them does otherwise()."""
    def detail(x, y):
        gem = gem_at(x, y)
        return _gem_detail(window, gem) if gem is not None else None

    def click(event):
        if not _open_gem(window, gem_at(event.x, event.y)) and otherwise is not None:
            otherwise()

    canvas.detail_at_point = detail
    canvas.bind("<ButtonRelease-1>", click)
    canvas.configure(cursor="hand2")
    window.app.term_tips.register(canvas)


def key_gems(window, parent, label, gems):
    """The phase's key gems on one line: the words on the left, the gems as round pictures on the right, each with its
    tooltip. None where no tooltip may name them; then they stay a line of text."""
    if not gems or not getattr(window.app, "tooltips_enabled", True):
        return None
    px, theme = window.layout.px, window.theme
    shell = _card(window, parent)
    row = tk.Frame(shell.body, bg=shell.fill)
    row.pack(fill="x", padx=px(6), pady=px(2))
    tk.Label(row, text=label, bg=shell.fill, fg=theme.text, font=window.ui_font(11, "bold"), bd=0, padx=0,
             pady=0).pack(side="left", padx=(0, px(8)))
    whole, gap = _icon_size(window, 24), px(6)
    canvas = shell.gems = tk.Canvas(row, bg=shell.fill, highlightthickness=0, bd=0, width=1, height=whole)
    canvas.pack(side="left", fill="x", expand=True)
    canvas.boxes, canvas.pictures, canvas.size = [], [], whole

    def draw(event):
        """One line from the right edge, the pictures a little smaller where that keeps it; else full rows."""
        if getattr(canvas, "drawn", None) == event.width:
            return
        canvas.drawn = event.width
        size = min(whole, (event.width + gap) // len(gems) - gap)
        size = canvas.size = size if size >= whole * .7 else whole
        per_row = max(1, (event.width + gap) // (size + gap))
        canvas.delete("all")
        canvas.boxes, canvas.pictures = [], []
        for index, gem in enumerate(gems):
            line, place = divmod(index, per_row)
            count = min(per_row, len(gems) - line * per_row)
            x = event.width - (count - place) * (size + gap) + gap
            y = line * (size + gap)
            picture = _gem_disc(window, canvas, gem, size, shell.fill)
            canvas.pictures.append(picture)
            canvas.create_image(x, y, image=picture, anchor="nw")
            canvas.boxes.append((x, y, gem))
        height = ((len(gems) - 1) // per_row + 1) * (size + gap) - gap
        if int(canvas.cget("height")) != height:
            canvas.configure(height=height)

    canvas.bind("<Configure>", draw)
    _gem_canvas(window, canvas, lambda x, y: next(
        (gem for left, top, gem in canvas.boxes
         if left <= x < left + canvas.size and top <= y < top + canvas.size), None))
    return shell


# The rotation ---------------------------------------------------------------------------------------------------------

def skill_places(count):
    """(x, y, size) of a step's skills as shares of its picture: one fills it, two and three overlap, more stand in a
    ring whose upper left stays free for the step's number."""
    if count < 4:
        return {1: ((0, 0, 1),), 2: ((0, 0, .68), (.32, .32, .68)),
                3: ((0, 0, .56), (.44, 0, .56), (.22, .44, .56))}.get(count, ())
    half = math.sin(math.pi / count)
    size, reach = half / (1 + half), .5 / (1 + half)
    return tuple((.5 + reach * math.sin(math.tau * index / count) - size / 2,
                  .5 - reach * math.cos(math.tau * index / count) - size / 2, size) for index in range(count))


@dataclass(frozen=True)
class Step:
    mark: str  # its number, or the weapon set "I" or "II"
    name: str  # its skills
    text: str
    skills: tuple = ()  # their assets


class Rotation:
    """The rotation of a phase: Clear, Boss and the weapon sets as pills, below them a card per step. sections holds
    (key, title, steps). state is the page's own dict: it keeps the chosen pill per build and the opened steps per
    phase over a refresh."""

    def __init__(self, window, parent, sections, row, context, state):
        self.window, self.sections, self.pack_row, self.state = window, sections, row, state
        self.choice_key, self.open_key = ("rotation", context[1]), ("rotation-open", *context)
        px = window.layout.px
        self.pills = {}
        keys = [key for key, _, _ in sections]
        self.chosen = state.get(self.choice_key) if state.get(self.choice_key) in keys else keys[0]
        if len(sections) > 1:
            bar = FlowRow(parent, bg=parent.guide_card_color, gap=px(6))
            bar.pack(fill="x", pady=(0, px(6)))
            for key, title, _ in sections:
                pill = RoundPill(window, bar, title, lambda key=key: self.choose(key), points=11, toggle=True)
                self.pills[key] = pill
        else:
            row(_card(window, parent).body, sections[0][1], tone="gold")
        self.holder = tk.Frame(parent, bg=parent.guide_card_color)
        self.holder.guide_card_color = parent.guide_card_color
        self.holder.rotation = self
        self.holder.pack(fill="x")
        self.show()

    def choose(self, key):
        if key == self.chosen:
            return
        self.chosen = self.state[self.choice_key] = key
        self.show()
        self._settle()

    def show(self):
        for key, pill in self.pills.items():
            pill.set(selected=key == self.chosen)
        for child in self.holder.winfo_children():
            child.destroy()
        steps = next(steps for key, _, steps in self.sections if key == self.chosen)
        self.cards = [self._step(index, step) for index, step in enumerate(steps)]

    def _settle(self):
        for name in ("_refit_route", "_schedule_targets"):
            if callable(action := getattr(self.window, name, None)):
                action()

    def _step(self, index, step):
        window, px, theme = self.window, self.window.layout.px, self.window.theme
        ident = self.chosen, index
        shell = _card(window, self.holder)
        surface = shell.fill
        row = tk.Frame(shell.body, bg=surface)
        row.pack(fill="x", padx=px(5), pady=px(3))
        first = opening(step.text)
        more = len(first) < len(step.text.strip())
        picture = self._picture(row, step, surface, (lambda: toggle()) if more else None)
        picture.pack(side="left", padx=(0, px(8)), anchor="n")
        name = step.name or display_label(("Schritt {}", "Schritt {}", "Step {}"), window.app.language).format(step.mark)
        ink = SKILL_COLOR if step.skills else theme.text
        words = tk.Frame(row, bg=surface)
        options = dict(text=name, font=window.ui_font(11, "bold"), bg=surface, fg=ink, bd=0, anchor="w", justify="left",
                       highlightthickness=0, padx=px(4), pady=0)
        entry = next((asset for asset in step.skills if asset.record), None)
        if more or entry:
            title = tk.Button(words, relief="flat", overrelief="flat", activebackground=surface, activeforeground=ink,
                              cursor="hand2", **options)
            shell.activate(title)
        else:
            title = tk.Label(words, **options)
        _wrapping(title, window, 10)
        title.pack(fill="x")
        parts = {}

        def part(opened):
            """The first sentence, or the whole text: each laid out once, when it first shows."""
            if opened not in parts and step.text:
                frame = parts[opened] = tk.Frame(words, bg=surface)
                frame.guide_card_color = surface
                text = self.pack_row(frame, step.text.strip() if opened else first, points=11)
                if more and text is not None:
                    text.bind("<ButtonRelease-1>", lambda event: None if window.link_at(text, event) else toggle(),
                              add="+")
            return parts.get(opened)

        def show(opened):
            shell.opened = opened
            if hidden := parts.get(not opened):
                hidden.pack_forget()
            if frame := part(opened):
                frame.pack(fill="x")
            if more:
                arrow.image = fold_disc(arrow, size, opened, theme.control, theme.text)
                arrow.configure(image=arrow.image)

        def toggle():
            opened = self.state.setdefault(self.open_key, set())
            opened.symmetric_difference_update({ident})
            show(ident in opened)
            self._settle()

        if more:
            from poe2_build_gear_ui import clickable

            size = max(px(14), window.ui_font(11, "bold").metrics("linespace"))
            arrow = tk.Label(row, bg=surface, bd=0)
            arrow.pack(side="right", padx=(px(4), px(2)))
            title.configure(command=toggle)
            clickable(arrow, toggle)
        elif entry:
            title.configure(command=lambda: _open_gem(window, entry))
        words.pack(side="left", fill="x", expand=True)
        shell.step, shell.title, shell.toggle, shell.has_more = step, title, toggle, more
        show(more and ident in self.state.get(self.open_key, ()))
        return shell

    def _picture(self, parent, step, surface, otherwise):
        """The step's skill in a round picture with its number over the edge; more skills share the room, each with its
        tooltip and its Lexicon entry. A weapon set stands with its numeral in the disc. otherwise: what a click beside
        the skills does, None for nothing."""
        window, px, theme = self.window, self.window.layout.px, self.window.theme
        room, left, top = _icon_size(window, 40), px(4), px(4)
        canvas = tk.Canvas(parent, bg=surface, highlightthickness=0, bd=0, width=room + left, height=room + top)
        ground = mix_color(theme.control, "#000000", .35)
        canvas.pictures, canvas.boxes = [], []
        for asset, (x, y, share) in zip(step.skills, skill_places(len(step.skills))):
            size = round(room * share)
            x, y = left + round(room * x), top + round(room * y)
            picture = _gem_disc(window, canvas, asset, size, surface)
            canvas.pictures.append(picture)
            canvas.create_image(x, y, image=picture, anchor="nw")
            canvas.boxes.insert(0, (x, y, size, asset))
        if step.skills:
            size = max(px(18), window.ui_font(10, "bold").metrics("linespace") + px(2))
            badge = disc(canvas, size, mix_color(theme.control, theme.text, .16))
            canvas.create_image(0, 0, image=badge, anchor="nw")
            canvas.create_text(size / 2, size / 2, text=step.mark, fill=theme.text, font=window.ui_font(9, "bold"))
        else:
            badge = disc(canvas, room, ground)
            canvas.create_image(left, top, image=badge, anchor="nw")
            canvas.create_text(left + room / 2, top + room / 2, text=step.mark, fill=theme.text,
                               font=window.title_font(15, "bold"))
        canvas.pictures.append(badge)

        if step.skills:
            _gem_canvas(window, canvas, lambda x, y: next(
                (asset for x0, y0, size, asset in canvas.boxes if x0 <= x < x0 + size and y0 <= y < y0 + size), None),
                otherwise)
        elif otherwise is not None:
            from poe2_build_gear_ui import clickable

            clickable(canvas, otherwise)
        return canvas


# The i of a hint ------------------------------------------------------------------------------------------------------

def info_mark(window, parent, title, text):
    """A round i whose tooltip explains what stands beside it."""
    px, theme = window.layout.px, window.theme
    surface = parent.cget("bg")
    font = as_font(parent, window.ui_font(10, "bold"))
    size = font.metrics("linespace") + px(6)
    mark = tk.Label(parent, text="i", font=font, compound="center", bg=surface, fg=theme.text, bd=0, padx=0, pady=0)
    mark.image = disc(mark, size, mix_color(theme.control, theme.text, .10))
    mark.configure(image=mark.image)
    mark.detail_at_point = lambda _x, _y: (("info", title), (title, text))
    if tips := getattr(window.app, "term_tips", None):
        tips.register(mark)
    return mark
