"""The welcome as a large window: one question a page, answered with a large card (Fabi's choice of 22.12.2026, L286).

Three pages, Sprache, Erfahrung and Kampagne, and behind "Mehr" what is seldom needed: character and level, level and
timer in the HUD, the theme and whether the welcome comes back at the next start. "Mehr" stands beside the live HUD,
which can be dragged to its place in the game.

The pages are drawn on the sheets of the large windows (poe2_sheet) in colour direction B. A card has a fixed place for
a picture that shows once CARD_ART names one.
"""

from __future__ import annotations

import logging
import tkinter as tk
from types import SimpleNamespace

import poe2_campaign_modern
import server
from plattform import place_window, window_origin
from poe2_atlas_looks import linespace, measure, wrap_lines
from poe2_beginner_view import TEXT as BEGINNER_TEXT
from poe2_build_art import build_icon, item_art_ref
from poe2_build_import_interface_workspace import plan_palette
from poe2_campaign_way import section_id
from poe2_experience import DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, FOCUS_MODES, UNLOCK_MARK, experience_allows
from poe2_focus_route import focus_view
from poe2_hotkeys import price_key
from poe2_language import CATALOG, area_label, pair_text
from poe2_mod_icons import sign_icon
from poe2_overlay_base import (
    BOSS_MARKER, CARD_ACCENTS, CARD_BACKGROUNDS, COLOR_INTENSITY, DETAILED_DEFAULT_ZOOM, HUD_ICON_ART, INFO,
    LEXICON_ROLE_COLORS, MODE_LABELS, OPTIONAL, QUEST, THEMES, THEME_APPEARANCE, TRACKER_TOPICS, WelcomeSample,
    theme_label,
)
from poe2_overlay_theme_art import mix_color
from poe2_overlay_version import APP_NAME
from poe2_r18_features import TERM_CATALOG
from poe2_round_art import check_box, photo_scene
from poe2_settings_tiles import PICTURES, SCENE_INK, SCENE_SHADE
from poe2_shared_content import campaign_section_rows
from poe2_sheet import DONE_FILL, GOOD, Hint, Sheet

WIDE, TALL = (1500, 944), (900, 1340)  # the window at 100 %, on a wide screen and on one standing upright
EXTRAS_WIDTH = 760
TITLE_BAR = 36
STEPS = ("language", "experience", "mode")
CHOICES = {"language": ("de", "hybrid", "en"), "experience": tuple(EXPERIENCE_LEVELS),
           "mode": (*dict.fromkeys((DEFAULT_GUIDE_MODE, *FOCUS_MODES, "veteran", "basis")), "price_only")}
# (step, answer): the picture on top of its card. Fabi, 22.12.2026: those of the draft do not fit, better ones follow.
CARD_ART = {}
# The scene of the options' start page behind the greeting and the question (Fabi, 25.12.2026): the ground's share over
# it from the top; "Mehr" has a strip of it.
SCENE_FADE = ((0, .6), (.16, .24), (.5, .3), (1, 1))
SCENE_HIGH, STRIP_HIGH = 420, 150
PICTURE_SHARE = .54  # of the card's height
# The functions an experience level adds, as the draft shows them.
LEVEL_ICONS = {
    "first_steps": ("topics/area-jungle-ruins.webp", HUD_ICON_ART["market_uncut"][0],
                    item_art_ref("Medium Life Flask")),
    "campaign": (item_art_ref("Layered Vest"), "topics/book-of-specialisation.webp", "topics/atlas-tree-button.png"),
    "maps": ("topics/waystones.webp", "topics/market/PrecursorTablets", "topics/market/Runes"),
    "experimental": ("topics/reforging-hammer.png", "topics/market/Abyss", "topics/market/Essences"),
}
LEVEL_TEXTS = {
    "first_steps": (("Ich bin neu", "I’m new"), ("Nächster Schritt, Builds und Suche", "Next step, builds and search")),
    "campaign": (("Ich kenne die ersten Schritte", "I know the first steps"),
                 ("Dazu Bosse, Crafting und Atlas", "Adds bosses, crafting and the Atlas")),
    "maps": (("Ich kenne die Mechaniken", "I know the mechanics"),
             ("Dazu Werkzeuge fürs Endgame", "Adds tools for the endgame")),
    "experimental": (("Ich öffne zuerst PoB", "I open PoB first"),
                     ("Alles, auch Experimente", "Everything, even experiments")),
}
LANGUAGE_TEXTS = {"de": ("Deutsch", "Deutsche Texte und Spielbegriffe"),
                  "hybrid": ("Hybrid", "Deutsche Texte, englische Spielbegriffe"),
                  "en": ("English", "English text and game terms")}
MODE_TEXTS = {"focus": ("Zeigt dir immer dein nächstes Ziel", "Always shows your next objective"),
              "modern": ("Ziel und Weg auf einen Blick", "Objective and route at a glance"),
              "veteran": ("Kurze Checkliste für das Gebiet", "A short checklist for the area"),
              "basis": ("Aufgaben und Tipps mit Erklärungen", "Tasks and tips with explanations")}
# The area whose guide all four previews show, in the words of the HUD.
SAMPLE_ZONE = poe2_campaign_modern.SAMPLE_ZONE
SAMPLE_AREA = section_id(SAMPLE_ZONE)
SENTENCE_AREA, SENTENCE_ROW = "a1-grelwood-river", "route:a1-grelwood-roots"  # one that shows the three languages
TONES = {"info": INFO, "optional": OPTIONAL}


def window_scale(size, work_width, work_height, wanted):
    """The scale of a window drawn for `size`: the wanted one, larger on a large screen, never past its edges."""
    width, height = size
    roomy = .62 * min(work_width / width, work_height / height)
    most = min((work_width - 16) / width, (work_height - TITLE_BAR - 12) / height)
    return max(.3, min(max(wanted, roomy), most))


def modern_preview(parent, palette, language, width, height=0):
    """The picture of the modern campaign view; None if it cannot be drawn, for the first start needs its answers."""
    try:
        return poe2_campaign_modern.preview(parent, palette, language, width, height)
    except Exception:
        logging.exception("Die Vorschau der Kampagnenansicht konnte nicht gezeichnet werden.")
        return None


def sample_sections(mode, area=SAMPLE_AREA):
    """[(heading, title, tone, rows)] of the sample area as the lists of `mode` show them."""
    layout = CATALOG.get("areaLayouts", {}).get(area, {})
    return [(section["heading"], meta.get("title", {}), meta.get("tone"), rows)
            for section, meta, rows in campaign_section_rows(layout, mode)] if "sections" in layout else []


def sample_sentence(language):
    """The first sentence of a row of the detailed view and its term references."""
    for _heading, _title, _tone, rows in sample_sections("basis", SENTENCE_AREA):
        for row in rows:
            if row.get("id") == SENTENCE_ROW:
                return row[language].split(". ")[0].rstrip(".") + ".", row.get("termRefs", {}).get(language, {})
    return "", {}


def term_spans(text, refs):
    """[(start, end, colour)] of the game terms in a text, in the colours the HUD gives them."""
    spans = []
    for name in sorted(refs, key=len, reverse=True):
        color = LEXICON_ROLE_COLORS.get(TERM_CATALOG.get(refs[name], {}).get("role"))
        start = text.find(name)
        if color and start >= 0 and all(end <= start or start + len(name) <= left for left, end, _color in spans):
            spans.append((start, start + len(name), color))
    return sorted(spans)


class Look:
    """What the sheets of one page ask their window for: colours, sizes at its scale and the hint behind an i."""

    def __init__(self, window, app, theme, scale):
        self.window, self.palette, self.scale = window, plan_palette(theme), scale
        self.family, self.heading = app.theme_font(), app.theme_font(heading=True)
        # X11 measures whole points but draws the pixels asked for: there the letters get whole points from the start.
        self.point = float(window.tk.call("tk", "scaling")) if window.tk.call("tk", "windowingsystem") == "x11" else 0
        self.hint = Hint(SimpleNamespace(window=window, palette=self.palette, px=lambda value: self.px(value * 1.25),
                                         font=lambda size, weight="normal": self.font(size * 1.35, weight)))

    def px(self, value):
        return max(1, round(value * self.scale))

    def font(self, size, weight="normal", *, heading=False):
        pixels = max(9, size * self.scale * 4 / 3)
        return (self.heading if heading else self.family,
                round(pixels / self.point) if self.point else -round(pixels), weight)


class WelcomeSheet(Sheet):
    """A page of the welcome with the pieces the other large windows do not need."""

    def letters(self, texts, size, width, limit, *, weight="bold", smallest=12):
        """The size at which each of the texts takes at most `limit` lines and no word is wider than the width."""
        while size > smallest:
            font = self.font(size, weight)
            if all(len(wrap_lines(self, font, text, width)) <= limit
                   and max(measure(self, font, word) for word in text.split()) <= width for text in texts):
                break
            size -= 1
        return size

    def words_height(self, text, size, width, weight="normal"):
        font = self.font(size, weight)
        return len(wrap_lines(self, font, text, width)) * round(linespace(self, font) * 1.1)

    def even(self, x, y, text, size, width, *, weight="normal", fill=None, align="center"):
        """Text in lines of about the same length, so that no single word is left over; returns the bottom."""
        font, step = self.font(size, weight), self.px(8)
        lines = len(wrap_lines(self, font, text, width))
        while lines > 1 and width > 2 * step and len(wrap_lines(self, font, text, width - step)) == lines:
            width -= step
        return self.words(x, y, text, size, weight, fill, align=align, width=width)

    def headline(self, x, y, text, size, width, on_scene):
        """A question in the middle, on the scene in white with a shadow; returns the bottom."""
        if not on_scene:
            return self.even(x, y, text, size, width, weight="bold")
        said, before = list(self.said), set(self.find_all())
        for step in (2, 1):
            self.even(x + step, y + step, text, size, width, weight="bold", fill=SCENE_SHADE)
        self.said[:] = said
        for item in set(self.find_all()) - before:
            self.addtag_withtag("shade", item)
        return self.even(x, y, text, size, width, weight="bold", fill=SCENE_INK)

    def terms(self, x, y, text, refs, size, width, fill, *, limit=0, align="left"):
        """A sentence of the guide with its game terms in their colours; returns the bottom."""
        self.said.append(text)
        font, text = self.font(size), " ".join(text.split())
        spans, lines = term_spans(text, refs), wrap_lines(self, font, text, width)
        step, at = round(linespace(self, font) * 1.14), 0
        for index, line in enumerate(lines):
            at = text.index(line, at)
            end = at + len(line)
            last = limit and index == limit - 1 and len(lines) > limit
            while last and " " in line and measure(self, font, line + " …") > width:
                line = line.rpartition(" ")[0]
                end = at + len(line)
            left = x - measure(self, font, line) / 2 if align == "center" else x
            cuts = sorted({at, end, *(max(at, min(end, edge)) for start, stop, _color in spans
                                      for edge in (start, stop))})
            for start, stop in zip(cuts, cuts[1:]):
                color = next((color for low, high, color in spans if low <= start and stop <= high), fill)
                offset = measure(self, font, text[at:start])
                self.create_text(round(left + offset), round(y + step / 2), text=text[start:stop], anchor="w",
                                 fill=color, font=font)
            if last:
                self.create_text(round(left + measure(self, font, line)), round(y + step / 2), text=" …", anchor="w",
                                 fill=fill, font=font)
            y, at = y + step, end
            if last:
                break
        return y

    def pill(self, tag, x0, middle, x1, height, text, command, *, fill, ink, size=15, sign="", sign_ink=None,
             tip=None):
        """A round button around its text; tag names its click."""
        px = self.px
        self.said.append(text)
        self.paint.box(x0, middle - height / 2, x1, middle + height / 2, height / 2, fill, tags=(tag,))
        font = self.font(size, "bold")
        width = measure(self, font, text) + (px(30) if sign else 0)
        left = (x0 + x1 - width) / 2
        if sign:
            self.paint.image(sign_icon(self, sign, px(20), sign_ink or ink), left + px(10), middle, tags=(tag,))
            left += px(30)
        self.create_text(round(left), round(middle), text=text, anchor="w", fill=ink, font=font, tags=(tag,))
        self.click(tag, command)
        if tip:
            self.tips[tag] = tip

    def pill_width(self, text, size=15, pad=32, sign=False):
        return measure(self, self.font(size, "bold"), text) + 2 * self.px(pad) + (self.px(30) if sign else 0)

    def tick(self, x, y, size, over):
        self.paint.disc(x, y, size, DONE_FILL, over=over)
        self.paint.image(sign_icon(self, "check", round(size * .56), GOOD), x, y)

    def note(self, x, y, over, title, text):
        """The small i of a card with its words."""
        tag = f"note{len(self.tips)}"
        self.paint.disc(x, y, self.px(28), mix_color(over, self.owner.palette.text, .12), over=over, tags=(tag,))
        self.create_text(round(x), round(y), text="i", fill=mix_color(self.owner.palette.text, over, .2),
                         font=("Georgia", -self.px(17), "bold italic"), tags=(tag,))
        self.tips[tag] = (title, text)


class WelcomeWindow:
    """The welcome of the app (StandaloneOverlay): the pages, what they choose, and saving it."""

    def __init__(self, app, *, on_done=None, startup=False):
        self.app, self.on_done, self.startup = app, on_done, startup
        self.after_welcome = on_done
        self.layout = app.current.layout
        self.first_use = not app.prefs_path.is_file()
        level = app.state.get("levelCheck", {}).get("characterLevel")
        self.values = {"language": "hybrid" if self.first_use else app.language, "experience": app.experience_level,
                       "mode": DEFAULT_GUIDE_MODE if self.first_use else app.mode}
        # "Nur Preis-Check" stands beside the campaign views and leaves the one chosen before for later.
        self.guide_mode = self.values["mode"]
        if app.price_check_only:
            self.values["mode"] = "price_only"
        self.focus_detail = app.prefs.get("focus_detail_mode")
        self.look = {"theme": app.theme_name, "background": app.card_background, "accents": app.card_accents,
                     "intensity": app.color_intensity}
        self.looks_kept = {self.beginner: dict(self.look)}  # of the first profile and of the others
        self.level_visible, self.timer_visible = app.level_visible, app.timer_visible
        self.character = "existing" if level and level > 1 else "new"
        self.show_again = app.prefs.get("show_welcome_on_start") is True
        self.step, self.extras, self.hud, self.level_error = 0, False, None, False
        self.placed, self.scene, self.scene_key = None, None, None

        dialog = self.dialog = tk.Toplevel(app.root)
        dialog.withdraw()
        dialog.title(APP_NAME)
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        dialog.welcome_window = self
        app.welcome = dialog
        self.level = tk.StringVar(dialog, value=str(level) if level else "")
        self.theme = app.theme
        dialog.configure(bg=plan_palette(self.theme).shell)
        self.open_page(self.layout._work_area(self.layout.x, self.layout.y, self.layout.width, self.layout.height))

        dialog.protocol("WM_DELETE_WINDOW", self.leave)
        dialog.bind("<Destroy>", self.closed)
        dialog.bind("<Configure>", lambda event: app.current._schedule_targets()
                    if event.widget is dialog and app.current else None)
        dialog.bind("<Escape>", lambda _event: self.back() or "break")
        for key, delta in (("<Left>", -1), ("<Up>", -1), ("<Right>", 1), ("<Down>", 1)):
            dialog.bind(key, lambda event, delta=delta: self.move(event, delta))
        for key in ("<Return>", "<KP_Enter>"):
            dialog.bind(key, lambda _event: self.advance() or "break")
        app.current.leave()
        app._refresh_speedrun_hud()
        dialog.deiconify()
        self.place()
        if app.native:
            dialog.update_idletasks()
            app.native.style_dialog(dialog, palette=(self.theme.edge, self.sheet.ground, self.theme.text))
        dialog.lift()
        self.sheet.focus_set()

    # What is chosen ---------------------------------------------------------------------------------------------

    @property
    def language(self):
        return self.values["language"]

    @property
    def beginner(self):
        return self.values["experience"] == "first_steps"

    @property
    def price_only(self):
        """Only the price check: the HUD stays hidden until its key (Fabi, 24.12.2026)."""
        return self.values["mode"] == "price_only"

    @property
    def closable(self):
        """A profile already set up may leave without saving; the first start needs its answers."""
        return self.app.prefs.get("welcome_setup_completed") is True

    def tr(self, de, en):
        return pair_text(de, en, self.language)

    def pick(self, step, value):
        if value == self.values[step]:
            return
        if step == "experience":
            self.switch_look(value)
            if value != "first_steps":
                self.focus_detail = None
        self.values[step] = value
        if step == "mode" and not self.price_only:
            self.guide_mode = value
        self.refresh()

    def switch_look(self, level):
        """The first profile and the others keep their looks apart."""
        beginner, app = level == "first_steps", self.app
        if beginner == self.beginner:
            return
        self.looks_kept[self.beginner] = dict(self.look)
        if beginner not in self.looks_kept:
            name = app._preferred_profile_theme(level)
            look = dict(zip(("theme", "background", "accents", "intensity"), (name, *THEME_APPEARANCE[name])))
            stored = {"background": (app.prefs.get("beginner_card_background" if beginner else "card_background"),
                                     CARD_BACKGROUNDS)}
            if not beginner:
                stored.update(accents=(app.prefs.get("card_accents"), CARD_ACCENTS),
                              intensity=(app.prefs.get("color_intensity"), COLOR_INTENSITY))
            look.update({key: value for key, (value, known) in stored.items()
                         if isinstance(value, str) and value in known})
            self.looks_kept[beginner] = look
        self.look = dict(self.looks_kept[beginner])

    def choose_look(self, key, value):
        if value == self.look[key]:
            return
        look = {**self.look, key: value}
        if key == "theme":
            look.update(zip(("background", "accents", "intensity"), THEME_APPEARANCE[value]))
        if look["background"] == "off" != self.look["background"] and not self.app._confirm_cards_off(self.dialog):
            return
        self.look = look
        self.refresh()

    def sample(self):
        look = self.look
        return WelcomeSample(self.language, self.values["mode"], look["background"], look["accents"], look["theme"],
                             look["intensity"], self.values["experience"], focus_detail=self.focus_detail,
                             level_visible=self.level_visible, timer_visible=self.timer_visible)

    # The window -------------------------------------------------------------------------------------------------

    def open_page(self, bounds):
        """The sheet of the questions or of "Mehr" at the size this screen gives it."""
        for widget in self.dialog.winfo_children():
            widget.destroy()
        self.art, self.art_key = None, None
        left, top, right, bottom = self.bounds = bounds
        width, height = right - left, bottom - top
        zoom = max(100, self.layout.scale) / 100
        wanted = self.layout.dpi / 96 * zoom
        self.tall = height > width
        size = TALL if self.tall else WIDE
        self.owner = Look(self.dialog, self.app, self.theme, window_scale(size, width, height, wanted))
        self.size = tuple(self.owner.px(value) for value in size)
        if self.extras:
            self.open_extras(width, height)
        else:
            self.sheet = self.make_sheet(self.page)
        self.sheet.show(self.size[0])
        self.sheet.configure(width=self.size[0], height=self.size[1])

    def open_extras(self, width, height):
        """"Mehr" is as high as its content and stands beside the HUD, or above it on a narrow screen. Its scale leaves
        room for the row of the level, whether it shows now or later."""
        gap = self.owner.px(20)
        self.beside = width >= self.owner.px(EXTRAS_WIDTH) + self.layout.px(300) + 3 * gap
        free = height - TITLE_BAR - 2 * gap - (0 if self.beside else min(self.layout.px(260), height // 4) + gap)
        character, self.character = self.character, "existing"
        for _attempt in range(3):
            self.sheet = self.make_sheet(self.extras_page)
            wide = min(self.owner.px(EXTRAS_WIDTH), width - 2 * gap)
            self.sheet.show(wide)
            self.size = wide, int(self.sheet["height"])
            if self.size[1] <= free or self.owner.scale <= .5:
                break
            self.sheet.destroy()
            self.owner = Look(self.dialog, self.app, self.theme, max(.5, self.owner.scale * free / self.size[1] * .99))
        self.character = character
        self.sheet.show(wide)
        self.size = wide, int(self.sheet["height"])

    def make_sheet(self, content):
        sheet = WelcomeSheet(self.dialog, self.owner, content, self.owner.palette.shell)
        sheet.configure(takefocus=True)
        sheet.pack(fill="both", expand=True)
        return sheet

    def place(self, keep=False):
        """In the middle of its screen until it is moved or keep holds it; "Mehr" leaves room for the HUD beside it."""
        dialog, (width, height) = self.dialog, self.size
        left, top, right, bottom = self.bounds
        if self.placed is not None and (keep or window_origin(dialog) != self.placed):
            x, y = window_origin(dialog)
            x = max(left, min(x, right - width))
            y = max(top, min(y, bottom - height - TITLE_BAR))
        else:
            hud = self.hud_size(width, height) if self.extras else (0, 0)
            gap = self.owner.px(20)
            taken = hud[0] + gap if self.extras and self.beside else 0
            under = hud[1] + gap if self.extras and not self.beside else 0
            x = left + (right - left - width - taken) // 2 + taken
            y = top + max(0, (bottom - top - height - under - TITLE_BAR) // 2)
        place_window(dialog, x, y, width, height)
        self.placed = x, y
        if self.extras:
            self.show_hud(x, y)

    def turn(self, step=None, extras=False):
        """To a page; the questions and "Mehr" have windows of their own size."""
        self.owner.hint.hide()
        if step is not None:
            self.step = step
        if extras == self.extras:
            self.refresh()
            return
        origin = window_origin(self.dialog)
        moved = self.placed is not None and origin != self.placed
        self.extras = extras
        if not extras:
            self.hide_hud()
        bounds = self.layout._work_area(*origin, self.dialog.winfo_width(), self.dialog.winfo_height())
        self.open_page(bounds)
        if not moved:
            self.placed = None
        self.place()
        self.sheet.focus_set()

    def refresh(self):
        if self.extras:
            self.refresh_hud()
        self.owner.hint.hide()
        self.sheet.show(self.size[0])
        if not self.extras:
            self.sheet.configure(height=self.size[1])
        elif int(self.sheet["height"]) != self.size[1]:
            self.size = self.size[0], int(self.sheet["height"])
            self.place(keep=True)

    def back(self):
        if self.extras:
            self.turn()
        elif self.step:
            self.turn(self.step - 1)
        elif self.closable:
            self.dialog.destroy()

    def advance(self):
        if self.extras:
            if self.check_level() is not False:
                self.turn()
        elif self.step < len(STEPS) - 1:
            self.turn(self.step + 1)
        else:
            self.save()

    def leave(self):
        """The window's X: out of "Mehr", or away without saving once the Runbook is set up."""
        if self.extras:
            self.turn()
        elif self.closable:
            self.dialog.destroy()

    def move(self, event, delta):
        """The arrow keys go through the answers of the page."""
        if self.extras or isinstance(event.widget, tk.Entry):
            return None
        step = STEPS[self.step]
        values = CHOICES[step]
        index = values.index(self.values[step]) + delta
        if 0 <= index < len(values):
            self.pick(step, values[index])
        return "break"

    # The live HUD beside "Mehr" ---------------------------------------------------------------------------------

    def hud_zoom(self):
        return (DETAILED_DEFAULT_ZOOM if self.values["mode"] == "basis" and not self.layout.detailed_zoom_initialized
                else self.layout.scale)

    def hud_size(self, width, height):
        left, top, right, bottom = self.bounds
        gap, layout = self.owner.px(20), self.layout
        free = right - left - (width + 3 * gap if self.beside else 2 * gap)
        limit = layout._width_limit(left, right, bottom - top)
        return (max(1, min(layout.width, limit, free)),
                min(layout.px(525), bottom - top - 2 * gap) if self.beside
                else min(layout.px(260), (bottom - top) // 4))

    def show_hud(self, x, y):
        app, layout, hud = self.app, self.layout, self.hud
        if hud is None:
            hud = self.hud = app.guide_type(app, welcome_sample=self.sample())
            hud.layout.dpi = layout.dpi
            hud.layout.scale = self.hud_zoom()
            hud.layout._resize_fonts()
            hud._rest_button(hud.speedrun_clock)
        hidden = hud.window.state() == "withdrawn"
        if hidden:
            self.refresh_hud()  # answers changed while it was away
            hud.window.deiconify()
            hud.window.update_idletasks()
        if hud.preview_moved:
            place = hud.layout.x, hud.layout.y, hud.layout.width, hud.layout.height
        else:
            width, height = self.hud_size(*self.size)
            left, top, right, bottom = self.bounds
            gap = self.owner.px(20)
            if self.beside:
                spot = x - width - gap if x - width - gap >= left else min(x + self.size[0] + gap, right - width)
                place = spot, max(top + gap, min(y, bottom - height - gap)), width, height
            else:
                spot = min(max(x + (self.size[0] - width) // 2, left), right - width)
                place = spot, min(y + self.size[1] + TITLE_BAR + gap, bottom - height), width, height
        hud.layout.place(*place)
        if self.beside and not hud.preview_moved and hud.layout.width > place[2]:
            # A screen with larger letters than the HUD's own widened it: both move apart again.
            gap = self.owner.px(20)
            hud.layout.place(max(self.bounds[0], x - gap - hud.layout.width), place[1], hud.layout.width, place[3])
            self.placed = (min(max(x, hud.layout.x + hud.layout.width + gap), self.bounds[2] - self.size[0]), y)
            place_window(self.dialog, *self.placed, *self.size)
        if hidden:
            hud.set_click_mode(False)
            hud.window.update_idletasks()
            hud.apply_theme()

    def hide_hud(self):
        if self.hud is not None:
            self.hud.layout.finish(persist=False)
            self.hud.leave()

    def refresh_hud(self):
        hud, sample = self.hud, self.sample()
        if hud is None or sample == hud.welcome_sample:
            return
        old_theme, old_experience = hud.theme, hud.welcome_sample.experience_level
        hud.welcome_sample = sample
        if hud.layout.scale != self.hud_zoom():
            hud.layout.scale = self.hud_zoom()
            hud.layout._resize_fonts()
        if hud.theme != old_theme or old_experience != sample.experience_level:
            hud.apply_theme()
        else:
            hud._draw_header()
            hud.update(self.app.state, force=True)

    # Drawing: the questions -------------------------------------------------------------------------------------

    def head(self, sheet, width, right=None):
        """The Runbook's icon with the greeting, on every page, in the middle or as far left of `right` as it has to;
        returns the bottom."""
        px, colors = self.owner.px, self.owner.palette
        key = width, px(STRIP_HIGH if self.extras else SCENE_HIGH), colors.shell
        if key != self.scene_key:
            self.scene = photo_scene(sheet, PICTURES / "start.png", *key, SCENE_FADE, .2)
            self.scene_key = key
        if (item := sheet.paint.image(self.scene, 0, 0, "nw")) is not None:
            sheet.tag_lower(item)  # "Mehr" is drawn before it
        text = self.tr(f"Willkommen bei {APP_NAME}", f"Welcome to {APP_NAME}")
        font, icon, middle = self.owner.font(19, "bold", heading=True), px(52), px(60)
        whole = icon + px(16) + measure(sheet, font, text)
        left = max(px(24), min((width - whole) / 2, (right or width) - px(24) - whole))
        sheet.paint.image(self.app.brand_mark(icon), left + icon / 2, middle)
        shadows = ((2, SCENE_SHADE), (1, SCENE_SHADE)) if self.scene else ()
        for step, fill in (*shadows, (0, SCENE_INK if self.scene else colors.text)):
            sheet.create_text(round(left + icon + px(16)) + step, middle + step, text=text, anchor="w", fill=fill, font=font,
                              tags=("shade",) if step else ())
        sheet.said.append(text)
        return px(96)

    def page(self, sheet, width):
        px, height, step = self.owner.px, self.size[1], STEPS[self.step]
        pad = px(40)
        y = self.head(sheet, width, self.more_chip(sheet, width - pad))
        foot = self.foot(sheet, width, height)
        cards = {"language": self.language_cards, "experience": self.experience_cards, "mode": self.mode_cards}[step]
        top, bottom = y + px(14), foot - px(28)
        question = {"language": "Sprache wählen · Choose your language",
                    "experience": self.tr("Was kennst du schon aus Path of Exile 2?",
                                          "What are you familiar with in Path of Exile 2?"),
                    "mode": self.tr("Wie soll dich das Runbook durch die Kampagne führen?",
                                    "How should the Runbook guide you through the campaign?")}[step]
        size = sheet.letters([question], 28, width - 2 * pad, 1, smallest=22)
        y = sheet.headline(width / 2, top, question, size, width - 2 * pad, self.scene is not None) + px(24)
        cards(sheet, pad, y, width - pad, bottom)
        return height

    def more_chip(self, sheet, right):
        """Opens the settings seldom needed; returns its left edge."""
        px, colors = self.owner.px, self.owner.palette
        text = self.tr("Mehr", "More")
        wide = sheet.pill_width(text, 13, 20, sign=True)
        sheet.pill("more", right - wide, px(60), right, px(46), text, lambda: self.turn(extras=True), fill=colors.card,
                   ink=mix_color(colors.text, colors.card, .1), size=13, sign="settings",
                   tip=(self.tr("Charakter und Anzeige", "Character and display"),
                        self.tr("Level, Timer, Theme und der Platz des HUDs im Spiel.",
                                "Level, timer, theme and the HUD's place in the game.")))
        return right - wide

    def foot(self, sheet, width, height):
        """Back, the steps between them and the main button; returns the top."""
        px, colors, pad = self.owner.px, self.owner.palette, self.owner.px(40)
        high, middle = px(58), height - px(34) - px(29)
        blue = colors.tones["selected"][0]
        left = pad
        if self.step or self.closable:
            text = self.tr("Zurück", "Back") if self.step else self.tr("Schließen", "Close")
            left += sheet.pill_width(text)
            sheet.pill("back", pad, middle, left, high, text, self.back, fill=colors.field, ink=colors.text)
        text = self.tr("Weiter", "Next") if self.step < len(STEPS) - 1 else self.finish_label()
        fill, ink = sheet.tone("main", colors.shell)
        right = width - pad - sheet.pill_width(text)
        sheet.pill("main", right, middle, width - pad, high, text, self.advance, fill=fill, ink=ink)
        names = {"language": self.tr("Sprache", "Language"), "experience": self.tr("Erfahrung", "Experience"),
                 "mode": self.tr("Kampagne", "Campaign")}
        gap, tick = px(12), px(30)
        widths = [sheet.pill_width(names[step], 13.5, 22) + (tick - px(4) if index < self.step else 0)
                  for index, step in enumerate(STEPS)]
        whole = sum(widths) + gap * (len(widths) - 1)
        x = (width - whole) / 2
        if x < left + gap or x + whole > right - gap:
            x = (left + right - whole) / 2  # narrow: in the middle of what the two buttons leave
        for index, (step, wide) in enumerate(zip(STEPS, widths)):
            now, done = index == self.step, index < self.step
            fill = blue if now else colors.card
            tag = f"step:{step}"
            sheet.said.append(names[step])
            sheet.paint.box(x, middle - px(25), x + wide, middle + px(25), px(25), fill, tags=(tag,))
            left = x + px(22)
            if done:
                sheet.tick(x + px(10) + tick / 2, middle, tick, fill)
                left = x + px(18) + tick
            sheet.create_text(round(left), round(middle), text=names[step], anchor="w", tags=(tag,),
                              font=self.owner.font(13.5, "bold"),
                              fill=colors.text if now else mix_color(colors.text, fill, .12 if done else .36))
            sheet.click(tag, lambda index=index: self.turn(index))
            x += wide + gap
        return middle - high / 2

    def finish_label(self):
        if self.beginner and not self.price_only:
            return "Tutorial"
        return self.tr("Losspielen", "Start playing") if self.on_done is not None else self.tr("Speichern", "Save")

    def grid(self, x0, y0, x1, y1, count, columns, most):
        """The boxes of `count` cards, at most `most` high and then in the middle of the free height."""
        gap, rows = self.owner.px(20), -(-count // columns)
        high = min(self.owner.px(most), (y1 - y0 - gap * (rows - 1)) / rows)
        y0 += (y1 - y0 - rows * high - gap * (rows - 1)) * .42
        wide = (x1 - x0 - gap * (columns - 1)) / columns
        return [(x0 + column * (wide + gap), y0 + row * (high + gap), x0 + column * (wide + gap) + wide,
                 y0 + row * (high + gap) + high)
                for row in range(rows) for column in range(columns)][:count]

    def surface(self, sheet, box, step, value):
        """The card of an answer: grey, the chosen one blue with a tick. Returns its fill."""
        px, colors, chosen = self.owner.px, self.owner.palette, self.values[step] == value
        fill = colors.tones["selected"][0] if chosen else colors.card
        tag = f"{step}:{value}"
        sheet.paint.box(*box, px(22), fill, tags=(tag,))
        sheet.click(tag, lambda: self.pick(step, value))
        if chosen:
            sheet.tick(box[2] - px(34), box[1] + px(34), px(40), fill)
        return fill

    def answers(self, sheet, boxes, step, texts, foot_height, foot):
        """The cards of a question: picture (CARD_ART) or none, title and line, and foot(value, x0, y, x1, fill)."""
        px, colors = self.owner.px, self.owner.palette
        wide = boxes[0][2] - boxes[0][0] - 2 * px(22)
        size = sheet.letters([title for title, _line in texts], 20, wide, 2)
        small = sheet.letters([line for _title, line in texts], 15.5, wide, 2, weight="normal")
        # One height for the titles, so that the lines below them stand side by side.
        head = max(sheet.words_height(title, size, wide, "bold") for title, _line in texts)
        under = max(sheet.words_height(line, small, wide) for _title, line in texts)
        for value, box, (title, line) in zip(CHOICES[step], boxes, texts):
            x0, y0, x1, y1 = box
            fill = self.surface(sheet, box, step, value)
            if art := CARD_ART.get((step, value)):
                side = (y1 - y0) * PICTURE_SHARE
                sheet.paint.image(build_icon(sheet, art, round(min(side, x1 - x0) - px(40)), limit=640),
                                  (x0 + x1) / 2, y0 + side / 2)
                y0 += side
            bottom = y1 - px(32) - foot_height
            foot(value, x0 + px(24), bottom, x1 - px(24), fill)
            y = y0 + max(px(24), (bottom - y0 - head - px(10) - under) * .6) + head
            sheet.even((x0 + x1) / 2, y - sheet.words_height(title, size, wide, "bold"), title, size, wide,
                       weight="bold")
            sheet.even((x0 + x1) / 2, y + px(10), line, small, wide, fill=mix_color(colors.text, fill, .2))
            yield value, box, fill

    def language_cards(self, sheet, x0, y0, x1, y1):
        px, colors = self.owner.px, self.owner.palette
        boxes = self.grid(x0, y0, x1, y1, 3, 1 if self.tall else 3, 300 if self.tall else 430)
        samples = {language: sample_sentence(language) for language in CHOICES["language"]}
        size, high = 14, px(128)

        def sentence(language, left, top, right, fill):
            # The same line of the guide on every card: what the choice changes, at a glance.
            text, refs = samples[language]
            ground, wide = mix_color(fill, "#000000", .22), right - left - 2 * px(18)
            sheet.paint.box(left, top, right, top + high, px(16), ground, over=fill)
            lines = min(3, len(wrap_lines(sheet, sheet.font(size), text, wide)))
            y = top + (high - lines * round(linespace(sheet, sheet.font(size)) * 1.14)) / 2
            sheet.terms((left + right) / 2, y, text, refs, size, wide, mix_color(colors.text, ground, .06), limit=3,
                        align="center")

        list(self.answers(sheet, boxes, "language", [LANGUAGE_TEXTS[value] for value in CHOICES["language"]], high,
                          sentence))

    def experience_cards(self, sheet, x0, y0, x1, y1):
        px = self.owner.px
        boxes = self.grid(x0, y0, x1, y1, 4, 2 if self.tall else 4, 430)
        texts = [tuple(self.tr(*pair) for pair in LEVEL_TEXTS[value]) for value in CHOICES["experience"]]
        size, gap = px(80), px(14)

        def icons(value, left, top, right, fill):
            refs = LEVEL_ICONS[value]
            x = (left + right - len(refs) * size - (len(refs) - 1) * gap) / 2 + size / 2
            for ref in refs:
                sheet.paint.icon(ref, x, top + size / 2, size, ground=mix_color(fill, "#000000", .3), over=fill)
                x += size + gap

        for (value, box, fill), (title, _line) in zip(self.answers(sheet, boxes, "experience", texts, size, icons),
                                                      texts):
            sheet.note(box[0] + px(32), box[1] + px(32), fill, title, self.tr(*EXPERIENCE_LEVELS[value][2:4]))

    def mode_cards(self, sheet, x0, y0, x1, y1):
        """The two views that follow the step large and side by side, the two older lists small beside or below them;
        across the foot of the page the way without the HUD."""
        gap = self.owner.px(20)
        foot = x0, y1 - self.owner.px(84), x1, y1
        y1 = foot[1] - gap
        if self.tall:
            split, half = y0 + (y1 - y0 - gap) * .54, (x0 + x1) / 2
            high = (y1 - split - 2 * gap) / 2
            boxes = [(x0, y0, half - gap / 2, split), (half + gap / 2, y0, x1, split),
                     (x0, split + gap, x1, split + gap + high), (x0, y1 - high, x1, y1)]
        else:
            wide, half = (x1 - x0 - 2 * gap) * .325, (y0 + y1) / 2
            left = x0 + 2 * (wide + gap)
            boxes = [(x0, y0, x0 + wide, y1), (x0 + wide + gap, y0, left - gap, y1),
                     (left, y0, x1, half - gap / 2), (left, half + gap / 2, x1, y1)]
        self.price_card(sheet, foot, self.surface(sheet, foot, "mode", "price_only"))
        for value, box in zip(CHOICES["mode"], boxes):
            fill = self.surface(sheet, box, "mode", value)
            (self.large_mode if value in FOCUS_MODES else self.small_mode)(sheet, box, value, fill)

    def price_card(self, sheet, box, fill):
        """"Nur Preis-Check": the HUD stays hidden, and which key opens the Runbook, as the player set it."""
        px, colors = self.owner.px, self.owner.palette
        left, top, right, bottom = box
        middle, disc = (top + bottom) / 2, px(48)
        sheet.paint.disc(left + px(20) + disc / 2, middle, disc, mix_color(fill, "#000000", .3), over=fill)
        sheet.paint.image(sign_icon(sheet, "eye_off", px(24), colors.text), left + px(20) + disc / 2, middle)
        x, key = left + px(20) + disc + px(18), str(self.app.keys.get(1) or "")
        title = self.tr("Nur Preis-Check, ohne HUD", "Price check only, no HUD")
        line = (self.tr(f"Das Runbook bleibt im Spiel versteckt. Mit {key} öffnest du es.",
                        f"The Runbook stays hidden in the game. {key} opens it.") if key else
                self.tr("Das Runbook bleibt im Spiel versteckt. Du öffnest es über das Symbol neben der Uhr.",
                        "The Runbook stays hidden in the game. Open it with the icon beside the clock."))
        # The tick of the chosen card has its place at the right end.
        end = right - px(74)
        caps = [(key, self.tr("Runbook", "Runbook")),
                (price_key(self.app), self.tr("Preis-Check", "Price check"))]
        for name, use in reversed([cap for cap in caps if cap[0]] if not self.tall else []):
            chip = {"text": f"{name}  {use}"}
            end -= sheet.chip_size(chip, 12.5)
            sheet.chip(end, middle, chip["text"], size=12.5, height=36, tone="dim", over=fill)
            end -= px(10)
        wide = end - x - px(10)
        size, small = sheet.letters([title], 18, wide, 1), sheet.letters([line], 14.5, wide, 1, weight="normal")
        block = sheet.words_height(title, size, wide, "bold") + px(3) + sheet.words_height(line, small, wide)
        y = sheet.words(x, middle - block / 2, title, size, "bold", width=wide) + px(3)
        sheet.words(x, y, line, small, fill=mix_color(colors.text, fill, .2), width=wide)

    def large_mode(self, sheet, box, value, fill):
        """Its chip, name and line over the picture of the view."""
        px, colors, inset = self.owner.px, self.owner.palette, self.owner.px(22)
        left, right, bottom = box[0] + inset, box[2] - inset, box[3] - inset
        y, wide = box[1] + inset, right - left
        chip = (self.tr("Empfohlen", "Recommended"), "good") if value == DEFAULT_GUIDE_MODE else (
            self.tr("Neu", "New"), "plain") if value == "modern" else None
        if chip:
            sheet.chip(left, y + px(17), chip[0], tone=chip[1], size=12.5, height=36, over=fill)
        y += px(48)
        titles = [self.tr(*MODE_LABELS[mode]) for mode in FOCUS_MODES]
        lines = [self.tr(*MODE_TEXTS[mode]) for mode in FOCUS_MODES]
        size, small = sheet.letters(titles, 22, wide, 1), sheet.letters(lines, 15, wide, 1, weight="normal")
        y = sheet.words(left, y, self.tr(*MODE_LABELS[value]), size, "bold", width=wide) + px(4)
        y = sheet.words(left, y, self.tr(*MODE_TEXTS[value]), small, fill=mix_color(colors.text, fill, .2), width=wide)
        self.preview(sheet, (left, y + px(16), right, bottom), value, fill)

    def small_mode(self, sheet, box, value, fill):
        """The start of its checklist beside its name and line."""
        px, inset = self.owner.px, self.owner.px(16)
        left, top, right, bottom = box
        frame = left + inset, top + inset, left + inset + (right - left) * .53, bottom - inset
        self.preview(sheet, frame, value, fill)
        left, right = frame[2] + px(20), right - px(20)
        wide = right - left
        size = sheet.letters([self.tr(*MODE_LABELS[mode]) for mode in ("veteran", "basis")], 17, wide, 2)
        title, line = self.tr(*MODE_LABELS[value]), self.tr(*MODE_TEXTS[value])
        block = sheet.words_height(title, size, wide, "bold") + px(10) + sheet.words_height(line, 13.5, wide)
        y = sheet.words(left, top + (bottom - top - block) / 2, title, size, "bold", width=wide) + px(10)
        sheet.even(left, y, line, 13.5, wide, fill=mix_color(self.owner.palette.text, fill, .2), align="left")

    # Drawing: the previews of the campaign views ----------------------------------------------------------------

    def preview(self, sheet, frame, mode, over):
        colors, px = self.owner.palette, self.owner.px
        left, top, right, bottom = frame
        sheet.paint.box(left, top, right, bottom, px(16), colors.shell, over=over)
        inner = left + px(10), top + px(10), right - px(10), bottom - px(10)
        if mode == "modern":
            self.modern(sheet, inner)
        elif mode == "focus":
            self.focus_sample(sheet, inner)
        else:
            self.list_sample(sheet, inner, mode)

    def area_name(self, sheet, left, top, right):
        """The area's name over a preview, as in the head of the HUD; returns where the page below it starts."""
        px = self.owner.px
        return sheet.words((left + right) / 2, top + px(8), area_label(SAMPLE_ZONE, self.language), 13, "bold",
                           align="center", width=right - left) + px(14)

    def modern(self, sheet, frame):
        """The modern view's own picture, kept while the page stays."""
        left, top, right, bottom = (round(value) for value in frame)
        top = round(self.area_name(sheet, left, top, right))
        width, height = right - left, bottom - top
        key = self.language, width, height
        if key != self.art_key:
            if self.art is not None:
                self.art.destroy()
            self.art_key, self.art = key, modern_preview(sheet, self.owner.palette, self.language, width, height)
            if self.art is not None:
                self.art.update_idletasks()
                self.art_size = min(width, self.art.winfo_reqwidth()), min(height, self.art.winfo_reqheight())
                self.pass_clicks(self.art, "mode", "modern")
        if self.art is not None:
            wide, high = self.art_size
            sheet.create_window((left + right) // 2, top, window=self.art, anchor="n", width=wide, height=high)

    def pass_clicks(self, widget, step, value):
        """A click on the picture chooses its card; the picture itself answers nothing."""
        catcher = tk.Frame(self.sheet)
        catcher.bind("<ButtonRelease-1>", lambda _event: self.dialog.after_idle(self.pick, step, value) and "break")
        for event in ("<ButtonPress-1>", "<Double-Button-1>", "<Enter>", "<Motion>"):
            catcher.bind(event, lambda _event: "break")
        queue = [widget]
        while queue:
            each = queue.pop()
            each.bindtags((str(catcher), *each.bindtags()))
            try:
                each.configure(cursor="hand2")
            except tk.TclError:
                pass
            queue.extend(each.winfo_children())

    def band(self, sheet, left, y, right, title, color, sign):
        """The heading of a section on its band, as the HUD draws it; returns the bottom."""
        px, colors = self.owner.px, self.owner.palette
        fill = mix_color(colors.card, color, .2)
        sheet.paint.box(left, y, right, y + px(32), px(10), fill, over=colors.shell)
        sheet.paint.image(sign_icon(sheet, sign, px(18), color), left + px(20), y + px(16))
        sheet.create_text(round(left + px(38)), round(y + px(16)), text=title, anchor="w", fill=colors.text,
                          font=self.owner.font(11.5, "bold"))
        return y + px(32)

    def list_sample(self, sheet, frame, mode):
        """The start of the area's checklist in the words of the HUD, as much as the card shows."""
        px, colors = self.owner.px, self.owner.palette
        left, top, right, bottom = frame
        y, size, ink = top, 11, mix_color(colors.text, colors.shell, .1)
        step = round(linespace(sheet, sheet.font(size)) * 1.14)
        for heading, title, tone, rows in sample_sections(mode):
            if y + px(38) + step > bottom:
                return
            y = self.band(sheet, left, y, right, title.get(self.language) or heading, TONES.get(tone, INFO),
                          TRACKER_TOPICS.get(heading, ("", "", "detailed"))[2]) + px(8)
            for row in rows:
                room = int((bottom - y) // step)
                if room < 1:
                    return
                check_box(sheet, left + px(6), y + (step - px(14)) / 2, px(14),
                          False, mix_color(colors.text, colors.shell, .35), colors.shell, colors.text)
                y = sheet.terms(left + px(30), y, row[self.language], row.get("termRefs", {}).get(self.language, {}),
                                size, right - left - px(34), ink, limit=room) + px(6)
            y += px(6)

    def focus_sample(self, sheet, frame):
        """Intelligent in the same area: the current step and below it the tiles, for a new player the one row, that
        open the rest of the area."""
        px, colors = self.owner.px, self.owner.palette
        left, top, right, bottom = frame
        view = focus_view(SAMPLE_ZONE, {}, self.language)
        y = self.area_name(sheet, left, top, right)
        rows = [row for _heading, _title, _tone, rows in sample_sections("basis") for row in rows]
        refs = {name: ident for row in rows for name, ident in row.get("termRefs", {}).get(self.language, {}).items()}
        wide = right - left - 2 * px(18)
        text = view.current if view else ""
        high = (len(wrap_lines(sheet, sheet.font(15), text, wide))
                * round(linespace(sheet, sheet.font(15)) * 1.14))
        sheet.paint.box(left, y, right, y + px(48) + high + px(66), px(14), colors.card, over=colors.shell)
        sheet.words(left + px(18), y + px(14), self.tr("Jetzt", "Now"), 11, "bold",
                    fill=mix_color(colors.text, colors.card, .3))
        y = sheet.terms(left + px(18), y + px(44), text, refs, 15, wide, colors.text) + px(14)
        fill = mix_color(colors.card, colors.text, .08)
        label = self.tr("Erledigt", "Done")
        end = left + px(18) + px(58) + measure(sheet, sheet.font(12, "bold"), label)
        sheet.paint.box(left + px(18), y, end, y + px(40), px(20), fill, over=colors.card)
        check_box(sheet, left + px(32), y + px(12), px(16), False, mix_color(colors.text, fill, .3), fill, colors.text)
        sheet.create_text(round(left + px(58)), round(y + px(20)), text=label, anchor="w", fill=colors.text,
                          font=sheet.font(12, "bold"))
        y, gap = y + px(64), px(8)
        if self.beginner:
            self.more_row(sheet, left, y, right, bottom)
            return
        half = (right - left - gap) / 2
        for index, (topic, color) in enumerate((("Layout", INFO), ("Quest", QUEST), ("Optionale Ziele", OPTIONAL),
                                                ("Boss-Guide", BOSS_MARKER))):
            x, row = left + index % 2 * (half + gap), y + index // 2 * (px(48) + gap)
            if row + px(48) > bottom:
                return
            de, en, sign = TRACKER_TOPICS[topic]
            label, size = self.tr(de, en), 11.5
            while size > 9 and measure(sheet, sheet.font(size, "bold"), label) > half - px(52):
                size -= .5
            sheet.paint.box(x, row, x + half, row + px(48), px(12), colors.card, over=colors.shell)
            sheet.paint.image(sign_icon(sheet, sign, px(20), color), x + px(24), row + px(24))
            sheet.create_text(round(x + px(42)), round(row + px(24)), text=label, anchor="w", fill=colors.text,
                              font=sheet.font(size, "bold"))

    def more_row(self, sheet, left, y, right, bottom):
        """The row below a new player's step (poe2_beginner_view): it leads to everything else about the area. A small
        window has it as low as the tiles of the other levels, with its title alone."""
        px, colors = self.owner.px, self.owner.palette
        whole = y + px(68) <= bottom
        high, size, inset = (px(68), px(44), px(12)) if whole else (px(48), px(34), px(8))
        if y + high > bottom:
            return
        title, note = self.tr(*BEGINNER_TEXT["more"]), self.tr(*BEGINNER_TEXT["more_note"]) if whole else ""
        middle, x = y + high / 2, left + inset + size + px(12)
        room = right - inset - px(24) - x
        ink = mix_color(colors.text, colors.card, .1)
        sheet.paint.box(left, y, right, y + high, px(14), colors.card, over=colors.shell)
        sheet.paint.disc(left + inset + size / 2, middle, size, mix_color(colors.card, "#000000", .3), over=colors.card)
        sheet.paint.image(sign_icon(sheet, "detailed", px(20), ink), left + inset + size / 2, middle)
        sheet.paint.image(sign_icon(sheet, "forward", px(16), ink), right - inset - px(8), middle)
        bold, plain = sheet.letters([title], 12, room, 1), 10.5
        text = sheet.words_height(title, bold, room, "bold") + (sheet.words_height(note, plain, room) if whole else 0)
        y = sheet.words(x, middle - text / 2, title, bold, "bold", width=room)
        if whole:
            sheet.words(x, y, note, plain, fill=mix_color(colors.text, colors.card, .3), width=room)

    # Drawing: "Mehr" --------------------------------------------------------------------------------------------

    def extras_page(self, sheet, width):
        px, colors, pad = self.owner.px, self.owner.palette, self.owner.px(28)
        left, right, blue = pad, width - pad, colors.tones["selected"][0]
        y = self.head(sheet, width) + px(4)
        y = sheet.words(left, y, self.tr("Mit welchem Charakter spielst du?", "Which character are you playing?"), 14,
                        "bold", width=right - left) + px(10)
        half = (right - left - px(12)) / 2
        for index, (value, name) in enumerate((("new", self.tr("Neuer Charakter", "New character")),
                                               ("existing", self.tr("Bestehender Charakter", "Existing character")))):
            x, chosen = left + index * (half + px(12)), self.character == value
            sheet.pill(f"character:{value}", x, y + px(27), x + half, px(54), name,
                       lambda value=value: self.pick_character(value),
                       fill=blue if chosen else colors.card, ink=colors.text, size=13.5,
                       sign="check" if chosen else "", sign_ink=GOOD)
        y += px(54) + px(12)
        if self.character == "existing":
            y = self.level_row(sheet, left, y, right)
        y += px(10)
        timers = experience_allows(self.values["experience"], "timers")
        for key, label, tip in (
                ("level_visible", self.tr("Level und XP-Ausbeute anzeigen", "Show level and XP efficiency"), None),
                ("timer_visible", self.tr("Speedrun-Timer anzeigen", "Show speedrun timer"),
                 None if timers else (self.tr("Speedrun-Timer", "Speedrun timer"),
                                      self.tr(f"Verfügbar ab „{LEVEL_TEXTS['maps'][0][0]}“.",
                                              f"Available from “{LEVEL_TEXTS['maps'][0][1]}”."))),
                ("show_again", self.tr("Willkommen beim Start anzeigen", "Show welcome at startup"), None)):
            y = self.switch_row(sheet, left, y, right, key, label, tip, enabled=key != "timer_visible" or timers)
        y += px(14)
        rows = [("theme", "Theme", [(name, theme_label(name, self.language)) for name in THEMES])]
        if not self.beginner:
            rows += [(key, self.tr(*label), [(value, self.tr(*names)) for value, names in entries.items()])
                     for key, label, entries in (
                         ("background", ("Kachelhintergrund", "Card background"), CARD_BACKGROUNDS),
                         ("accents", ("Abschnittsfarben", "Section colors"), CARD_ACCENTS),
                         ("intensity", ("Farbstärke", "Color intensity"), COLOR_INTENSITY))]
        for key, label, options in rows:
            y = sheet.words(left, y, label, 14, "bold") + px(8)
            y = sheet.chips(left, right, y, [
                {"text": name, "tone": "blue" if value == self.look[key] else "dim",
                 "command": lambda key=key, value=value: self.choose_look(key, value)} for value, name in options],
                size=12, height=38) + px(14)
        y += px(6)
        text, (fill, ink) = self.tr("Fertig", "Done"), sheet.tone("main", colors.shell)
        sheet.chip(left, y + px(29), self.tr("HUD verschiebbar", "HUD can be moved"), size=12, height=38, tone="dim",
                   tip=(self.tr("Platz im Spiel", "Place in the game"),
                        self.tr("Zieh das HUD daneben an seiner Kopfzeile dorthin, wo es im Spiel stehen soll.",
                                "Drag the HUD beside this window by its header to where it should stand in the game.")))
        sheet.pill("main", right - sheet.pill_width(text), y + px(29), right, px(58), text, self.advance,
                   fill=fill, ink=ink)
        return y + px(58) + px(26)

    def level_row(self, sheet, left, y, right):
        """The level of a character that is under way."""
        px, colors = self.owner.px, self.owner.palette
        high = px(58)
        sheet.paint.box(left, y, right, y + high, px(16), colors.card)
        sheet.words(left + px(20), y + (high - linespace(sheet, sheet.font(13.5)) * 1.1) / 2,
                    self.tr("Aktuelles Level", "Current level"), 13.5)
        if not getattr(sheet, "entry", None):
            sheet.entry = tk.Entry(sheet, textvariable=self.level, width=4, justify="center",
                                   font=self.owner.font(14, "bold"), bg=colors.field, fg=colors.text,
                                   insertbackground=colors.text, selectbackground=self.theme.selection_color,
                                   selectforeground=self.theme.selection_text, relief="flat", bd=0,
                                   highlightthickness=0)
        wide = px(96)
        x = right - px(12) - wide
        sheet.paint.box(x, y + px(9), x + wide, y + high - px(9), (high - px(18)) / 2, colors.field, over=colors.card)
        sheet.create_window(round(x + wide / 2), round(y + high / 2), window=sheet.entry, width=wide - px(32),
                            height=high - px(26))
        if self.level_error:
            text = self.tr("1 bis 100", "1 to 100")
            chip = sheet.chip_size({"text": text}, 12)
            sheet.chip(x - px(10) - chip, y + high / 2, text, tone="bad", size=12, over=colors.card)
        return y + high + px(2)

    def switch_row(self, sheet, left, y, right, key, label, tip, *, enabled):
        px, colors = self.owner.px, self.owner.palette
        high, on, tag = px(52), getattr(self, key) and enabled, f"switch:{key}"
        sheet.said.append(label)
        sheet.paint.box(left, y, right, y + high, px(16), colors.card, tags=(tag,))
        ink = colors.text if enabled else mix_color(colors.text, colors.card, .5)
        sheet.create_text(round(left + px(20)), round(y + high / 2), text=label, anchor="w", fill=ink,
                          font=self.owner.font(13.5), tags=(tag,))
        track = (mix_color(colors.tones["selected"][0], colors.text, .22) if on
                 else mix_color(colors.card, colors.text, .1 if enabled else .05))
        x1, wide, tall = right - px(18), px(52), px(28)
        sheet.paint.box(x1 - wide, y + (high - tall) / 2, x1, y + (high + tall) / 2, tall / 2, track, over=colors.card,
                        tags=(tag,))
        knob = tall - px(6)
        sheet.paint.disc(x1 - px(3) - knob / 2 if on else x1 - wide + px(3) + knob / 2, y + high / 2, knob,
                         mix_color(colors.text, colors.card, 0 if on else .3 if enabled else .6), over=track,
                         tags=(tag,))
        if enabled:
            sheet.click(tag, lambda: self.switch(key))
        elif tip:
            sheet.note(x1 - wide - px(26), y + high / 2, colors.card, *tip)
        return y + high + px(8)

    def switch(self, key):
        setattr(self, key, not getattr(self, key))
        self.refresh()

    def pick_character(self, value):
        self.character, self.level_error = value, False
        self.refresh()
        if value == "existing":
            self.sheet.entry.focus_set()

    # Saving -----------------------------------------------------------------------------------------------------

    def check_level(self):
        """The level typed for a character under way, None for a new one, False if it is none from 1 to 100."""
        if self.character != "existing":
            return None
        raw = self.level.get().strip()
        if 1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100:
            self.level_error = False
            return int(raw)
        self.level_error = True
        if self.extras:
            self.refresh()
        else:
            self.turn(extras=True)
        self.sheet.entry.focus_set()
        return False

    def save(self):
        app, look, new_mode, hidden_before = self.app, self.look, self.guide_mode, self.app.price_check_only
        level = self.check_level()
        if level is False:
            return
        display = ({"beginner_theme": look["theme"], "beginner_card_background": look["background"]} if self.beginner
                   else {"theme": look["theme"], "card_background": look["background"], "card_accents": look["accents"],
                         "color_intensity": look["intensity"], "focus_detail_mode": self.focus_detail})
        old_mode = None
        try:
            saved_mode = server.load_guide_mode()
            if new_mode != saved_mode:
                server.save_guide_mode(new_mode)
                old_mode = saved_mode
            app.save_preferences(language=self.language, experience_level=self.values["experience"],
                                 experience_unlock=UNLOCK_MARK, show_welcome_on_start=self.show_again,
                                 welcome_setup_completed=True, level_visible=self.level_visible,
                                 timer=self.timer_visible, price_check_only=self.price_only, **display)
        except (OSError, ValueError) as error:
            if old_mode is not None:
                try:
                    server.save_guide_mode(old_mode)
                except (OSError, ValueError):
                    logging.exception("Ansichtsmodus konnte nicht zurückgesetzt werden.")
            app.inform(self.tr(f"Willkommen bei {APP_NAME}", f"Welcome to {APP_NAME}"), str(error), parent=self.dialog)
            return
        app.language = self.language
        app.timer_visible = self.timer_visible
        if not app.timer_visible:
            app.speedrun_details_open = False
        app.mode = new_mode
        app.apply_experience(self.values["experience"])
        app._initialize_detailed_zoom()
        if level != app.state.get("levelCheck", {}).get("manualLevel"):
            server.set_manual_character_level(level)
        app.sync_state()
        app.current.apply_theme()
        if self.beginner and not self.price_only:
            anchor = (*window_origin(self.dialog), self.dialog.winfo_width(), self.dialog.winfo_height())
            done = app._finish_startup_after_tutorial if self.startup else self.on_done
            self.after_welcome = lambda: app.open_tutorial(on_done=done, startup=self.startup, anchor=anchor)
        if self.price_only != hidden_before:
            after = self.after_welcome

            def go_on():
                app.apply_price_check_only()
                if after is not None:
                    after()
            self.after_welcome = go_on
        self.dialog.destroy()

    def closed(self, event):
        if event.widget is not self.dialog:
            return
        app, layout, hud = self.app, self.layout, self.hud
        app.welcome = None
        self.owner.hint.hide()  # its timer would outlive the window
        if hud is not None:
            hud.close()
            if hud.preview_moved and not app.closed:
                layout.x, layout.y = hud.layout.x, hud.layout.y
                layout.has_geometry = True
                layout.save()
        if not app.closed:
            app._resume_after_welcome(app.after_startup_questions(self.after_welcome) if self.closable
                                      else self.after_welcome)
