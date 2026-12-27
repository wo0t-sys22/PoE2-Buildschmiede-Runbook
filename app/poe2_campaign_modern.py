"""The campaign page of the view "Intelligent (Modern)" (draft kampagne.png, Fabi's choice L286, 22.12.2026).

In town the page shows whom to see, what one picks up there and where it goes next; on the way the step, the area's
stations as signs and the area's permanent bonus. While the HUD is collapsed, a slim card keeps the step in sight for
the fight. Everything else the smart view knows waits behind the pills at the foot of the page.

The page draws what the smart view already found out (FocusView): progress, undo, tips and sections stay in
poe2_campaign_view. An area without a picture gets a quiet head with a large sign.
"""

from functools import partial
from types import SimpleNamespace
import re
import tkinter as tk
from tkinter import font as tkfont

from poe2_atlas_looks import SAND, LookCanvas, linespace, measure, wrap_lines
from poe2_campaign_art import area_picture, goal_picture, station_art
from poe2_campaign_icons import way_sign
from poe2_campaign_short import WayStep, area_bonuses, short_step, step_words
from poe2_campaign_way import way, way_states
from poe2_focus_route import focus_view
from poe2_hud_cards import (
    CARD_RADIUS, GAP, HERO_RADIUS, STEP_DONE, STEP_INK, STEP_OPEN, TICK, TICK_INK, Hero, MainButton, StepRow,
    activate_card, caption_label, card_button, cover_photo, drawn_card, fit_font, photo_pixels, sign_card, sign_disc,
    tint, turn_page, unit, view_width,
)
from poe2_language import CATALOG
from poe2_mod_icons import sign_icon
from poe2_overlay_base import HUD_ICON_ART, TRACKER_TOPICS, campaign_focus_xp_tip, campaign_layout_id
from poe2_overlay_controls import RoundedSurface
from poe2_overlay_theme_art import card_color, mix_color
from poe2_r18_features import hub_kind, item_and_route_names, term_matches
from poe2_term_tooltip import tooltip_art_ref

WIDE = 640  # from this width on (draft pixels) the way stands beside the head
TIGHT = 345  # below this width pictures and signs are smaller so that the words keep their room
BONUS_FILL, BONUS_DISC, BONUS_INK = "#2a2536", "#3a3350", "#c9b3f2"
LARGE_PHOTO = 220  # on the second monitor, where the page is a wide column of its own
PHOTO = 132  # the height of the picture's strip at the head of the tile; the step has the room below it
SAMPLE_ZONE = "Hunting Grounds"
PREVIEW_WIDTHS = 340, 360, 385, 410, 440, 480, 530, 600  # draft pixels across the picture for the welcome page
BOOK_ART = "topics/book-of-specialisation.webp"  # stands for weapon set passive points, as in the campaign bonuses
BONUS, OPTIONAL, TIPS, XP = "Permanenter Bonus", "Optionale Ziele", "Tipps", "XP"
# Pills with a count: (German one, many, English one, many).
COUNTED = {OPTIONAL: ("Nebenziel", "Nebenziele", "side goal", "side goals"), TIPS: ("Tipp", "Tipps", "tip", "tips")}


def tr(view, german, english):
    return english if view.display_language == "en" else german


def item_art(view, text):
    """The game's picture of the first item a text names, "" without one."""
    try:
        for _start, _end, record in view.app.term_tips.term_entries(text):
            if ref := tooltip_art_ref(record or {}):
                return ref
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return ""


def pickup_art(view, text):
    """The picture for what one picks up in town; a gem without a name is still uncut."""
    return item_art(view, text) or (HUD_ICON_ART["market_uncut"][0] if re.search(r"\bgem(me)?\b", text, re.I) else "")


def bonus_art(view, row):
    """The picture of a permanent bonus (area_bonuses): the book for passive points, else the item its words name."""
    if row["sign"] == "passive_point":
        return BOOK_ART
    return "" if view.welcome_sample else item_art(view, f'{row["gain"]} · {row["how"]}')


# Canvases -------------------------------------------------------------------------------------------------------
class StepHead(Hero):
    """The tile of the page (Fabi, 23.12.2026: one tile as the map's in the endgame, the picture above, the task below):
    a strip of the picture, below it the step large and its sentence with the glossary's words. hint is the full text
    of the step, shown by the i at the upper right. joined: the way follows as the lower part of the same tile."""

    def __init__(self, view, parent, title, *, colors=None, hint="", joined=False, **options):
        super().__init__(view, parent, title, **options)
        self.colors, self.hint, self.joined, self.spots = colors, hint, joined, []

    def render(self, width):
        self.spots = []
        height = self._tile(width) if self.picture else None
        if height is None:
            self.picture, height = None, super().render(width)
            if self.joined:
                self._join(height - unit(self.view, CARD_RADIUS), height, width)
        if self.colors is not None:
            for tag, text in (("title", self.title), ("subtitle", self.subtitle)):
                self._mark_words(tag, text)
        if self.hint and self.bbox("action"):
            self.spots.append((*self.bbox("action"), "hint", self.hint))
        if self.spots:
            self.view.app.term_tips.register(self)
        return height

    def _join(self, top, bottom, width):
        """Square corners from top to bottom, where another part of the tile lies against this one."""
        self.tag_lower(self.create_rectangle(0, top, width, bottom, fill=drawn_card(self.view), width=0), "all")

    def _tile(self, width):
        """The strip of the picture and the words below it; its height, None where the picture cannot be drawn."""
        view, paint = self.view, self.paint
        u, theme, fill = partial(unit, view), view.theme, drawn_card(view)
        small, plain = view.ui_font(10, "bold"), view.ui_font(12.5)
        radius, strip, start = u(HERO_RADIUS), u(self.tall), u(16)
        room = width - 2 * start
        photo = self.picture(width, strip + radius)
        if photo is None:
            return None
        font = fit_font(self, view.title_font, 18, self.title, room)
        text_height, lines, below, chip_height, chips = self._text(font, small, plain, room, room, u)
        height = strip + u(12) + text_height + u(4 if self.joined else 14)
        paint.box(0, 0, width, height, radius, fill, tags=("tile",))
        if self.joined:  # square corners where the way follows as the lower part of the tile
            self.create_rectangle(0, height - radius, width, height, fill=fill, width=0, tags=("tile",))
        paint.image(photo, 0, 0, "nw", ("photo",))
        # The strip ends straight: the words' ground covers the picture's lower corners.
        self.create_rectangle(0, strip, width, strip + radius + 1, fill=fill, width=0, tags=("tile",))
        y = strip + u(12)
        for line in lines:
            self.create_text(start, y, text=line, font=font, fill=theme.text, anchor="nw", tags=("title",))
            y += linespace(self, font)
        for line in below:
            self.create_text(start, y, text=line, font=plain, fill=mix_color(theme.text, fill, .12), anchor="nw",
                             tags=("subtitle",))
            y += linespace(self, plain)
        for index, (left, row, chip_width) in enumerate(chips):
            label, command, sign = self.chips[index]
            tag = f"chip:{index}"
            self._pill(start + left, y + u(6) + row * (chip_height + u(6)), chip_width, chip_height, label, sign,
                       theme.field_color, small, tag)
            if command:
                self.click(tag, command)
        if self.action:
            label, sign, command = self.action
            side = linespace(self, small) + 2 * u(6)
            across = self._pill_width(small, label, sign, side, u)
            self._pill(width - u(12) - across, u(12), across, side, label, sign, mix_color(theme.panel, theme.text, .12),
                       small, "action")
            self.click("action", command)
        return height

    def _pill_width(self, font, label, sign, height, u):
        return super()._pill_width(font, label, sign, height, u) if label else height

    def _pill(self, x, y, width, height, label, sign, fill, font, tag):
        if label:
            return super()._pill(x, y, width, height, label, sign, fill, font, tag)
        self.paint.box(x, y, x + height, y + height, height // 2, fill, over=self.view.theme.panel, tags=(tag,))
        self.paint.image(sign_icon(self, sign, round(height * .62), self.view.theme.text), x + height / 2,
                         y + height / 2, tags=(tag,))

    def _mark_words(self, tag, text):
        """Draws the lines of a text again, word by word where it names a term, a boss or an area: these answer the
        pointer as in every other text of the guide."""
        view, items = self.view, self.find_withtag(tag)
        if not items or not text:
            return
        links = [(start, end, "link", target) for start, end, target in view.link_spans(text)]
        spots = links + [(start, end, "term", text[start:end]) for start, end in view.app.term_tips.spans(text)
                         if all(end <= left or start >= right for left, right, *_ in links)]
        # The title keeps one ink, like the draft; the sentence shows the colours of the guide's texts.
        inks = [] if tag == "title" else list(term_matches(text, item_and_route_names(view.app.language), self.colors))
        if not (spots or inks):
            return
        offset = 0
        for item in items:
            line = self.itemcget(item, "text")
            start = text.find(line, offset)
            if start < 0:
                return  # a line put together differently keeps its plain words
            offset = start + len(line)
            x, y = self.coords(item)
            name, fill = self.itemcget(item, "font"), self.itemcget(item, "fill")
            font = tkfont.Font(root=self, name=name, exists=True)
            cuts = {start, offset}
            for left, right, *_ in (*spots, *inks):
                cuts |= {max(start, min(offset, left)), max(start, min(offset, right))}
            self.delete(item)
            edges = sorted(cuts)
            for left, right in zip(edges, edges[1:]):
                ink = next((shade for a, b, shade in inks if a <= left < b), None)
                spot = next((spot for spot in spots if spot[0] <= left < spot[1]), None)
                place = x + font.measure(text[start:left])
                tags = (tag, f"link:{len(self.commands)}") if spot and spot[2] == "link" else (tag,)
                self.create_text(place, y, text=text[left:right], font=name, anchor="nw", tags=tags,
                                 fill=view.section_color(ink) if ink else fill)
                if spot:
                    self._mark(spot, tags, place, y, place + font.measure(text[left:right]), y + linespace(self, font))

    def _mark(self, spot, tags, left, top, right, bottom):
        view, (_start, _end, kind, value) = self.view, spot
        # The title stays plain, like the draft; its words answer the pointer all the same.
        if view.app.tooltips_enabled and tags[0] != "title":
            self.create_line(left, bottom - 1, right, bottom - 1, fill=view.section_color(view.theme.accent),
                             dash=(1, max(2, self.px(3))), tags=("term_underline",))
        self.spots.append((left, top, right, bottom, kind, value))
        if kind == "link":
            self.click(tags[-1], partial(view.open_link, value))

    def detail_at_point(self, x, y):
        """What the glossary tooltip shows at a point: (its identity, its text), None beside the words."""
        spot = next((spot for spot in self.spots if spot[0] <= x < spot[2] and spot[1] <= y < spot[3]), None)
        if spot is None:
            return None
        kind, value, tips = spot[4], spot[5], self.view.app.term_tips
        if kind == "hint":
            return "step", (tr(self.view, "Der ganze Schritt", "The full step"), value, None)
        if kind == "link":
            return value, tips.link_entry(self.view, value, with_art=True)
        entry = tips.campaign_entry(value, {})
        return entry and (value, (entry[0], entry[1], None, entry[3], ("term", entry[2])))


class UndoButton(LookCanvas):
    """The round button beside the main one that opens the last step again; green with a tick right after a step is
    done."""

    def __init__(self, view, parent, command, *, done=False, height=54):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.command, self.done = view, command, done
        side = unit(view, height)
        self.configure(width=side, height=side)
        view.app.term_tips.register(self)

    def show(self, done):
        self.done = done
        if self.drawn_width:
            self.draw()

    def render(self, width):
        fill, sign, ink = (TICK, "check", TICK_INK) if self.done else (drawn_card(self.view), "back", STEP_INK)
        self.paint.box(0, 0, width, width, width // 2, fill, tags=("undo",))
        self.paint.image(sign_icon(self, sign, round(width * .42), ink), width / 2, width / 2, tags=("undo",))
        self.click("undo", self.command)
        return width

    def detail_at_point(self, _x, _y):
        title = (tr(self.view, "Letzte Aufgabe erledigt", "Previous task done") if self.done
                 else tr(self.view, "Letzte Aufgabe", "Previous task"))
        return "undo", (title, tr(self.view, "Ein Klick öffnet sie wieder.", "A click opens it again."), None)


class PillRow(LookCanvas):
    """The quiet grey pills at the foot of the page, blue where their section is open. A pill is a dict: label, sign,
    command and, where they apply, selected or done."""

    def __init__(self, view, parent, pills=()):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.pills = view, list(pills)

    def show(self, pills):
        self.pills = list(pills)
        if self.drawn_width:
            self.draw()

    def render(self, width):
        view, theme, font = self.view, self.view.theme, self.view.ui_font(10.5, "bold")
        u = partial(unit, view)
        height, gap, pad = linespace(self, font) + 2 * u(8), u(7), u(13)
        size = round(height * .5)
        x = y = 0
        for index, pill in enumerate(self.pills):
            across = pad + size + u(7) + measure(self, font, pill["label"]) + pad
            if x and x + across > width:
                x, y = 0, y + height + gap
            fill, ink, sign_ink = drawn_card(view), theme.text, STEP_INK
            if pill.get("selected"):
                fill = theme.active
            elif pill.get("done"):
                fill, ink, sign_ink = TICK, TICK_INK, TICK_INK
            tag = f"pill:{index}"
            self.paint.box(x, y, x + across, y + height, height // 2, fill, tags=(tag,))
            self.paint.image(sign_icon(self, pill["sign"], size, sign_ink), x + pad + size / 2, y + height / 2,
                             tags=(tag,))
            self.create_text(x + pad + size + u(7), y + height / 2, text=pill["label"], font=font, fill=ink,
                             anchor="w", tags=(tag,))
            self.click(tag, pill["command"])
            x += across + gap
        return y + height if self.pills else 1


class NarrowStep(LookCanvas):
    """The slim card under the collapsed HUD's head: the step's sign, its title and the way as short bars. A click
    opens the HUD again."""

    def __init__(self, view, parent, title, sign, states, command):
        super().__init__(parent, ground=parent.cget("bg"), px=view.layout.px, font=view.ui_font)
        self.view, self.title, self.sign, self.states, self.command = view, title, sign, tuple(states), command

    def lay_out(self, width):
        """Draws the card at once: the collapsed HUD asks for its height before Tk hands out any sizes."""
        draw_at(self, width)

    def render(self, width):
        view, paint = self.view, self.paint
        u = partial(unit, view)
        pad, disc = u(13), u(64 if width >= u(TIGHT) else 48)
        left = pad + disc + u(14)
        room = max(u(60), width - left - pad)
        font = fit_font(self, view.title_font, 16, self.title, room)
        lines = wrap_lines(self, font, self.title, room)
        bar, space = u(8), u(11)
        inside = len(lines) * linespace(self, font) + (space + bar if self.states else 0)
        height = max(disc, inside) + 2 * pad
        paint.box(0, 0, width, height, u(CARD_RADIUS), drawn_card(view), tags=("step",))
        paint.image(sign_disc(self, disc, view.theme.active, sign=self.sign), pad + disc / 2, height / 2, tags=("step",))
        y = (height - inside) / 2
        for line in lines:
            self.create_text(left, y, text=line, font=font, fill=view.theme.text, anchor="nw", tags=("step",))
            y += linespace(self, font)
        if self.states:
            gap, y = u(7), y + space
            part = (room - gap * (len(self.states) - 1)) / len(self.states)
            for index, state in enumerate(self.states):
                x = left + index * (part + gap)
                paint.box(x, y, x + part, y + bar, bar // 2, tags=("step",),
                          fill={"done": STEP_DONE, "now": STEP_INK}.get(state, STEP_OPEN))
        self.click("step", self.command)
        return height


def draw_at(canvas, width):
    """Draws a canvas at a known width without waiting for Tk to hand out its size."""
    canvas.drawn_width = width
    canvas.paint.reset()
    canvas.commands.clear()
    canvas.configure(width=width, height=round(canvas.render(width)))


# The page -------------------------------------------------------------------------------------------------------
class ModernPage:
    """One drawing of the page in window.route_rows."""

    def __init__(self, window, view, matches, bosses, goal, zone):
        self.window, self.view = window, view
        self.matches, self.bosses, self.goal, self.zone = matches, bosses, goal, zone
        self.sample = bool(window.welcome_sample)
        self.language = window.display_language
        self.u = partial(unit, window)
        self.town = bool(hub_kind(zone))
        self.hidden = set() if self.sample else set(window.app.prefs.get("hidden_sections", ()))
        self.checked = {} if self.sample else window.app.checklist["checked"]
        # The current step comes from Layout and Quests; without both it would only spoil the area.
        self.shows_step = not {"Layout", "Quest"} <= self.hidden
        self.colors = window.route_term_colors(bosses)
        self.head = self.row = self.main = self.undo = self.pickup = self.next = self.note = self.situation = None
        self.bonus_cards, self.bonus_chip = [], False
        self.sections, self.counts = {}, {}
        self.step = None  # (title, sign, states of the way) for the slim card

    def tr(self, german, english):
        return tr(self.window, german, english)

    def render(self):
        window = self.window
        page = tk.Frame(window.route_rows, bg=window.hud_bg)
        page.guide_card_color, page.modern = window.hud_bg, self
        page.pack(fill="x")
        width = view_width(window)
        # On the second monitor the tile stays in one piece, only larger (Fabi, 23.12.2026: two halves of a wide window
        # looked torn apart).
        self.broad = width >= self.u(WIDE)
        self.large, self.wide = self.broad and window.desktop_mode, self.broad and not window.desktop_mode
        self.small = .72 if width < self.u(TIGHT) else 1
        page.bind("<Configure>", partial(self._resized, page))
        self.page = page
        if self.shows_step:
            self._render_step(*self._halves(page))
        elif not self.sample and window._area_shot(self.zone, self.matches):
            window._render_area_banner(page, self.zone, self.matches)
        self._render_details()

    def _resized(self, page, event):
        """A window dragged past the width of the second column lays the page out again, a little late so that it does
        not go back and forth at the edge. Behind the tutorial of the start the HUD has no final width yet: a new page
        would come out the same there, and laying it out over and over kept the Runbook from starting (22.12.2026)."""
        if (event.width > 1 and all((event.width * share >= self.u(WIDE)) != self.broad for share in (.97, 1.03))
                and (view_width(self.window) >= self.u(WIDE)) != self.broad and turn_page(self.window, page)):
            self.broad = not self.broad

    def _halves(self, page):
        """The head's place and the way's place: one below the other, side by side where the page is wide."""
        if not self.wide:
            return page, page
        halves = []
        for number in range(2):
            half = tk.Frame(page, bg=page.cget("bg"), width=1)
            half.guide_card_color = page.guide_card_color
            half.grid(row=0, column=number, sticky="new", padx=(self.u(GAP) if number else 0, 0))
            page.columnconfigure(number, weight=1, uniform="campaign")
            halves.append(half)
        return halves

    def _add(self, widget):
        widget.pack(fill="x", pady=(0, self.u(GAP)))
        return widget

    def text(self, parent, text, **options):
        return self.window.pack_message(parent, text, term_colors=self.colors, **options)

    # The step -------------------------------------------------------------------------------------------------------
    def _stations(self, step):
        """The way's stations with their state; none in town, without a known way or where the step lies beside it."""
        if self.town:
            return []
        view = self.view
        stations = way(self.zone, self.language, view.next_zone)
        states = way_states(stations, self.checked, view.check_id, view.next_zone)
        if not (view.check_id or view.next_zone):
            # The step names no station (one of two tombs, or the area is finished): what is done, without a light.
            return [(station, "open" if state == "now" else state) for station, state in zip(stations, states)]
        if "now" not in states:
            return []
        # Where one tick covers several stations, the step's own one is lit: the head names it.
        first = states.index("now")
        shared = [index for index, station in enumerate(stations) if station["check"]
                  and station["check"] == stations[first]["check"] and states[index] != "done"]
        goal = next((index for index in shared if stations[index]["icon"] == step.sign),
                    shared[-1] if shared and isinstance(view, WayStep) else first)
        states = ["now" if index == goal else "open" if state == "now" else state for index, state in enumerate(states)]
        return list(zip(stations, states))

    def _after(self, stations):
        """The step after this one in a few words, None where nothing is known or the way shows it: there only what a
        focus step tells beyond the next sign (the king at the third obelisk of the Red Vale)."""
        view, window = self.view, self.window
        if stations:
            ahead = [state for _station, state in stations]
            after = stations[ahead.index("now") + 1:][:1] if "now" in ahead else []
            if isinstance(view, WayStep) or after and after[0][0]["to"]:
                return None
            return short_step(view.following, self.language) if view.following else None
        if view.following:
            return short_step(view.following, self.language)
        if self.sample or not view.check_id:
            return None
        checked = {**self.checked, view.check_id: True}
        after = window.app.live_tracker_for_area(self.zone, checked=checked)
        return step_words(after, self.language) if after and after.current != view.current else None

    def _render_step(self, left, right):
        window, view, step = self.window, self.view, step_words(self.view, self.language)
        stations = self._stations(step)
        now = next((station for station, state in stations if state == "now"), None)
        # One sign for the whole page: the head, the way and the slim card of the fight show the same.
        self.sign = way_sign(step.sign if step.sign != "quest" or now is None else now["icon"])
        art = pickup_art(window, step.line) if self.town and step.line and not self.sample else ""
        bonuses = [] if BONUS in self.hidden else [
            row | {"art": bonus_art(window, row)}
            for row in area_bonuses(self.zone, self.language) if not self.checked.get(row["check"])]
        pictures = {row["check"]: row["art"] for row in bonuses}
        # The step that brings a bonus says so itself: its gain as a chip in the head, no card with the same words.
        own = next((row for row in bonuses if row["check"] == view.check_id), None)
        bonuses = [row for row in bonuses if row is not own]
        chips = [("Optional", None, None)] if step.optional else []
        if own and own["gain"] not in f"{step.title} {step.line}":
            chips.append((own["gain"], partial(self._toggle, BONUS), way_sign(own["sign"])))
            self.bonus_chip = True
        told = view.note if own and view.note_kind == "bonus" else ""
        hint = "" if self.sample or not step.short else f"{view.current} {told}".strip()
        # Under the words the way goes on in the same tile, unless it stands beside it or something comes between.
        joined = bool(stations) and not art and not self.wide
        self.head = self._add(StepHead(
            window, left, step.title, picture=self._picture(now), sign=self.sign, height=LARGE_PHOTO if self.large else PHOTO, joined=joined,
            subtitle="" if art else step.line, colors=None if self.sample else self.colors,
            chips=chips, action=("", "info", self._open_step) if hint else None, hint=hint))
        if joined:
            self.head.pack_configure(pady=0)
        if art:
            shell, texts = sign_card(window, left, art=art, bare=True, size=64 * self.small)
            self.text(texts, step.line, points=13, font=window.ui_font(13, "bold"))
            self.pickup = self._add(shell)
        if stations:
            self.row = self._add(StepRow(window, right, [
                {"label": station["name"], "sign": way_sign(station["icon"]), "state": state,
                 "art": station_art(station) or (pictures.get(station["check"]) if station["bonus"] else ""),
                 "command": self._station_command(station)} for station, state in stations], joined=joined))
        if view.check_id:
            row = tk.Frame(left, bg=left.cget("bg"))
            if not self.sample and (previous := window._focus_undo_id(view)):
                self.undo = UndoButton(window, row, partial(window._restore_live_tracker_step, previous),
                                       done=bool(window.live_tracker_feedback.get()))
                self.undo.pack(side="left", padx=(0, self.u(8)))
            self.main = MainButton(window, row, self.tr("Erledigt", "Done"), partial(self._confirm, view.check_id))
            self.main.pack(side="left", fill="x", expand=True)
            self._add(row)
        self._render_bonuses(right, bonuses)
        if not told:
            self._render_note(right)
        if after := self._after(stations):
            shell, texts = sign_card(window, right, sign=way_sign(after.sign), size=50 * self.small, share=.56,
                                     caption=self.tr("Danach", "Next"))
            self.text(texts, after.title, points=12.5, font=window.ui_font(12.5, "bold"))
            self.next = self._add(shell)
        self.step = step.title, self.sign, tuple(state for _station, state in stations)

    def _confirm(self, check):
        if not self.sample:
            self.window._confirm_live_tracker_step(check)

    def _open_step(self):
        """The i at the head: the section the step comes from, with every detail."""
        if heading := next((name for name in ("Quest", "Layout") if name in self.sections), None):
            self._toggle(heading)

    def _picture(self, now):
        """The picture of the station that is next, else of the area, as a function of its size; None without one."""
        window = self.window
        ident = None if self.sample else campaign_layout_id(CATALOG, self.zone, self.matches)
        shot = ident and (now and goal_picture(ident, now) or area_picture(ident) or
                          window._area_shot(self.zone, self.matches))
        if not shot:
            return None
        root = window.window
        photo = photo_pixels(root, ("png", str(shot)), lambda: tk.PhotoImage(master=root, file=str(shot)))
        return photo and (lambda width, height: cover_photo(root, photo, width, height, radius=self.u(HERO_RADIUS)))

    def _station_command(self, station):
        """Opens the page of the boss or area a station stands for, None for all others."""
        window = self.window
        if self.sample or not window.allows("campaign_tools"):
            return None
        target = next((target for _start, _end, target in window.link_spans(station["name"])), None)
        return target and partial(window.open_link, target)

    def _render_bonuses(self, parent, bonuses):
        """The permanent bonuses still open in this area, each a violet card."""
        window = self.window
        for row in bonuses:
            art = row["art"]
            shell, texts = sign_card(window, parent, sign=way_sign(row["sign"]), art=art, bare=bool(art), ink=BONUS_INK,
                                     ground=BONUS_DISC, fill=tint(window, BONUS_FILL),
                                     size=64 * self.small)
            button = card_button(window, texts, row["gain"], partial(self._toggle, BONUS), points=12.5)
            button.pack(fill="x")
            if row["how"]:
                caption_label(window, texts, row["how"], fill=BONUS_FILL, points=10.5).pack(anchor="w")
            activate_card(window, shell, button)
            shell.button, shell.check = button, row["check"]
            self.bonus_cards.append(self._add(shell))

    def _render_note(self, parent):
        """What else this step has to offer: a side goal, a hint or a tip for the current situation."""
        window, view = self.window, self.view
        if view.note and not (view.note_kind == "bonus" and self.bonus_cards):
            caption = {"optional": "Optional", "bonus": "Bonus"}.get(view.note_kind, self.tr("Hinweis", "Hint"))
            sign = {"optional": "chest", "bonus": "bonus"}.get(view.note_kind, "info")
            art = "" if self.sample else item_art(window, view.note)
            shell, texts = sign_card(window, parent, sign=way_sign(sign), art=art, bare=bool(art), size=50 * self.small,
                                     share=.56, caption=caption)
            self.text(texts, view.note, points=11)
            self.note = self._add(shell)
        tip, smithing = ("", False) if self.sample else window._campaign_context(self.zone, view)
        if tip or smithing:
            shell, texts = sign_card(window, parent, sign="learn", size=50 * self.small, share=.56,
                                     caption=self.tr("Tipp", "Tip"))
            window._pack_campaign_context(texts, tip, smithing)
            self.situation = self._add(shell)

    # The sections behind the pills ----------------------------------------------------------------------------------
    def _toggle(self, heading):
        if not self.sample:
            self.window._toggle_tracker_section(heading)

    def _render_details(self):
        window, view = self.window, self.view
        self.pills = PillRow(window, window.route_rows)
        self._add(self.pills)
        before = set(window.route_rows.pack_slaves())
        if self.sample:
            sections, counts = dict.fromkeys(("Quest", OPTIONAL, TIPS), "info"), {OPTIONAL: 1, TIPS: 3}
        else:
            sections = window._render_tracker_sections(self.matches, self.bosses, self.goal, self.zone, view=view)
            counts = {heading: sum(kind == "text" for kind, _text in rows)
                      for heading, rows in window.tracker_texts.items()}
        tip = "" if self.sample else campaign_focus_xp_tip(CATALOG, self.zone, self.matches, view.check_id, self.language)
        if tip:
            sections[XP] = "info"
        self.sections, self.counts = sections, counts
        if window.live_tracker_section not in sections:
            window.live_tracker_section = ""
            window.live_tracker_compact_override = None
        if tip and window.live_tracker_section == XP:
            shell, texts = sign_card(window, window.route_rows, sign="star", size=50 * self.small, share=.56,
                                     caption=self.tr("Erfahrung", "Experience"))
            self.text(texts, tip, points=11)
            self._add(shell)
        # The open section without the light line round it: this page has no frames.
        for shell in window.route_rows.pack_slaves():
            if shell not in before and isinstance(shell, RoundedSurface):
                shell.set_colors(border=shell.fill)
        self.show_pills()

    def show_pills(self):
        if self.undo is not None:
            self.undo.show(bool(self.window.live_tracker_feedback.get()))
        self.pills.show(self._pills(self.sections, self.counts))

    def _pills(self, sections, counts):
        window, view, pills = self.window, self.view, []
        if not self.sample and self.shows_step:
            if self.undo is None and (previous := window._focus_undo_id(view)):
                done = bool(window.live_tracker_feedback.get())
                pills.append({"label": self.tr("Letzte Aufgabe erledigt", "Previous task done") if done
                              else self.tr("Letzte Aufgabe", "Previous task"), "sign": "check" if done else "back",
                              "done": done, "command": partial(window._restore_live_tracker_step, previous)})
            if view.alternate:
                pills.append({"label": self.tr("Andere Aufgabe", "Other task"), "sign": "refresh",
                              "command": partial(window._choose_focus_alternate, view.alternate)})
            if ahead := window._catch_up(view, self.zone):
                pills.append({"label": self.tr("Quest schon erledigt?", "Already done?"), "sign": "check",
                              "command": partial(window._apply_catch_up, ahead)})
        for heading in sections:
            if heading == BONUS and (self.bonus_cards or self.bonus_chip) and heading != window.live_tracker_section:
                continue  # the violet cards or the chip in the head open it
            german, english, sign = TRACKER_TOPICS.get(heading, (heading, heading, "detailed"))
            if heading == XP:
                german, english, sign = "XP-Tipp", "XP tip", "star"
            elif heading == BONUS:
                german, english, sign = "Bonus", "Bonus", "way_bonus"
            elif heading in COUNTED:
                count = max(1, counts.get(heading, 1))
                one, many, single, several = COUNTED[heading]
                german, english = f"{count} {one if count == 1 else many}", f"{count} {single if count == 1 else several}"
            pills.append({"label": self.tr(german, english), "sign": sign, "command": partial(self._toggle, heading),
                          "selected": heading == window.live_tracker_section, "heading": heading})
        if self.bosses:
            pills.append({"label": self.tr("Boss-Guide", "Boss guide"), "sign": "boss",
                          "command": lambda: window._show_area_boss(self.bosses, view.check_id)})
        if self.sample or window.campaign_book_enabled:
            pills.append({"label": self.tr("Kampagnenbuch", "Campaign book"), "sign": "book",
                          "command": (lambda: None) if self.sample else window._open_campaign_book})
        return pills


def render_page(window, view, matches, bosses, goal, zone):
    window.modern_page = page = ModernPage(window, view, matches, bosses, goal, zone)
    page.render()


# The collapsed HUD ----------------------------------------------------------------------------------------------
def shows_narrow(window):
    """Whether the collapsed HUD keeps the slim card: over a campaign step, unless a hub folded the HUD away."""
    app, page = window.app, window.modern_page
    return (window.content_hidden and window.view_mode == "modern" and window.guide_section == "quest"
            and window.live_tracker_context is not None and page is not None and page.step is not None
            and not (window.vertical_hud or window.desktop_mode or window.welcome_sample or window.notes_open)
            and not app.auto_collapsed_for_context)


def sync_narrow(window):
    """Puts the slim card under the head of the collapsed HUD or takes it away. Returns whether it changed."""
    wanted = shows_narrow(window)
    layout = window.layout
    width = layout.width - 2 * layout.px(6)
    key = (window.modern_page.step, width, layout.scale, layout.text_size, layout.dpi, window.theme, window.hud_bg,
           window.card_surface, window.app.font_style) if wanted else None
    if key == window.narrow_key:
        return False
    window.narrow_key = key
    if window.narrow_step is not None:
        window.narrow_step.destroy()
        window.narrow_step = None
    if wanted:
        window.narrow_step = NarrowStep(window, window.shell, *window.modern_page.step, window.toggle_content)
        window.narrow_step.lay_out(width)
        window.narrow_step.grid(row=window._hud_row(6), column=0, sticky="ew", pady=(layout.px(4), 0))
    return True


# The picture for the welcome page -------------------------------------------------------------------------------
class PreviewView:
    """What the cards need of a GuideWindow, for a picture of the page outside the HUD."""

    card_background = "opaque"
    desktop_mode = vertical_hud = False

    def __init__(self, parent, palette, language, width, share):
        self.window, self.display_language, self.share = parent, language, share
        tones = getattr(palette, "tones", None) or {}
        self.theme = SimpleNamespace(
            text=palette.text, control=palette.card, field_color=palette.field, panel=palette.shell, edge=palette.card,
            active=tones.get("selected", ("#213245",))[0], accent=palette.accent,
            primary_color=SAND)
        self.hud_bg, self.card_surface = parent.cget("bg"), palette.card
        self.fonts = {}
        self.family = tkfont.nametofont("TkDefaultFont", root=parent).actual("family")
        self.layout = SimpleNamespace(px=self._pixels, content_px=self._pixels, scale=100, top_bar=False, width=width)

    def _pixels(self, length):
        return max(1, round(length * self.share)) if length else 0

    def ui_font(self, points, weight="normal"):
        """Type in pixels: the picture keeps its proportions at every width and screen scale."""
        size = max(6, round(points * 1.52 * self.share))
        if (size, weight) not in self.fonts:
            self.fonts[size, weight] = tkfont.Font(root=self.window, family=self.family, size=-size, weight=weight)
        return self.fonts[size, weight]

    title_font = ui_font

    def _card_surface(self, color):
        """The cards in the grey of the pictures beside this one. The HUD makes that grey out of a darker one
        (card_color); lightened once more it was the grey of the discs, which vanished on the cards."""
        return self.card_surface if color == card_color(self.theme) else color

    def card_shell(self, parent, *, fill, border, radius, inset, border_inset=0):
        shell = RoundedSurface(parent, bg=parent.cget("bg"), fill=fill, border=border, radius=radius, inset=inset,
                               border_inset=border_inset)
        shell.card_backdrop_color = fill
        return shell


def preview(parent, palette, language, width, height=0):
    """A small fixed picture of the page for the welcome page: the Hunting Grounds of Act 1 without live data. It fills
    the width with the largest letters whose way stands in one row and whose page keeps to the height; the permanent
    bonus shows where it does not cost their size. No button, for only the window's own one leads on. The caller
    places the returned widget, whose requested size is final at once; palette is the import window's
    (plan_palette)."""
    width = max(120, round(width))
    for wide in PREVIEW_WIDTHS:
        page, row, bonus = _preview_page(parent, palette, language, width, width / wide)
        if row._fit(width, partial(unit, row.view))[0] < len(row.steps) and wide != PREVIEW_WIDTHS[-1]:
            page.destroy()
            continue
        page.update_idletasks()
        if height and page.winfo_reqheight() > height and bonus is not None:
            bonus.destroy()
            page.update_idletasks()
        if not height or page.winfo_reqheight() <= height or wide == PREVIEW_WIDTHS[-1]:
            return page
        page.destroy()


def _preview_page(parent, palette, language, width, share):
    """(page, its way, bonus card or None) of the preview at one letter size."""
    page, shell = tk.Frame(parent, bg=parent.cget("bg")), None
    page.view = view = PreviewView(page, palette, language, width, share)
    u = partial(unit, view)
    step = focus_view(SAMPLE_ZONE, {}, language)
    words = step_words(step, language)
    stations = way(SAMPLE_ZONE, language, step.next_zone)
    # As in the draft: one exit, the last, so that the names stay readable in a small picture; the Waypoint is done and
    # the step's station lit.
    stations = [station for station in stations[:-1] if station["icon"] != "exit"] + stations[-1:]
    now = next(index for index, station in enumerate(stations) if station["icon"] == words.sign)
    states = ["done"] * now + ["now"] + ["open"] * (len(stations) - now - 1)

    def add(widget):
        widget.pack(fill="x", pady=(u(GAP) if len(page.pack_slaves()) else 0, 0))
        if isinstance(widget, LookCanvas):
            draw_at(widget, width)

    add(Hero(view, page, words.title, sign=way_sign(words.sign), subtitle=words.line.partition(". ")[0].rstrip(".") + "."))
    row = StepRow(view, page, [{"label": station["name"], "sign": way_sign(station["icon"]), "state": state,
                                "art": station_art(station)}
                               for station, state in zip(stations, states)])
    add(row)
    for bonus in area_bonuses(SAMPLE_ZONE, language)[:1]:
        shell, texts = sign_card(view, page, sign=way_sign(bonus["sign"]), art=BOOK_ART, bare=True, ink=BONUS_INK,
                                 ground=BONUS_DISC, fill=BONUS_FILL)
        room = width - u(64 + 13 + 2 * 14)
        for text, points, weight, ink in ((bonus["gain"], 12.5, "bold", view.theme.text),
                                          (bonus["how"], 10.5, "normal", mix_color(view.theme.text, BONUS_FILL, .42))):
            tk.Label(texts, text=text, bg=BONUS_FILL, fg=ink, font=view.ui_font(points, weight), anchor="w",
                     justify="left", bd=0, padx=0, pady=0, wraplength=room).pack(anchor="w")
        add(shell)
    return page, row, shell
