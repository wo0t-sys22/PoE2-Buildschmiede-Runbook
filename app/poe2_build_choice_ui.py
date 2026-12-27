"""The page to choose a build on (Fabi, 22.12.2026, draft C of Doku/Entwurf-Einsteiger-Modus): the builds of a class as
rows, all of them alike, and the classes as pictures one click away. The Runbook recommends none (Fabi, 24.12.2026:
"warum soll das Runbook wissen, welchen Build man auswählen soll"); only the one that is or was open stands first.
Switching and closing a build, the Build tab without one and the search's Builds all lead here."""

from dataclasses import dataclass, replace
from functools import lru_cache
import re
import tkinter as tk

from poe2_ascendancies import base_class
from poe2_build_gear_ui import beside_or_below, clickable
from poe2_build_loadout import resolve_asset
from poe2_build_loadout_ui import _fit_caption
from poe2_build_pages_ui import _card
from poe2_hud_icons import hud_icon
from poe2_language import display_label
from poe2_overlay_controls import FlowRow, RoundedSurface
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import CARD_RADIUS, RoundPill, disc_icon, fit_pill, pill_image, spaced


# The selections beside a class: the class pictures, every build and those from this device.
CLASSES, ALL, LOCAL = "classes", "all", "own"
LOW_LEVEL = 10  # a guide that begins here or earlier is one to level with
FEMININE = frozenset(("Ranger", "Huntress", "Witch", "Sorceress"))
LEVELS = re.compile(r"\b(?:(?P<open>ab|from)\s+|(?P<until>bis|up\s+to|until)\s+)?(?:Level|Stufe)\s+(?P<low>\d{1,3})"
                    r"(?:\s*[-–—]\s*(?P<high>\d{1,3}))?(?P<plus>\+)?", re.I)
MODE = re.compile(r"\b(?:(?:HC|SC)\s+(?:SSF|Trade)|HC|SSF|Trade)\b")
# What is left of a title's part that only says the levels and the mode; their chips say it already.
LEVEL_WORDS = re.compile(r"\d*|Endgame|(?:Top-)?Levell?ing", re.I)
ORIGINS = {"own": ("Eigener Build", "Eigener Build", "Own build"), "imported": ("Importiert", "Importiert", "Imported"),
           "local": ("Lokal", "Lokal", "Local")}
TEXT = {
    "other": ("Andere Klasse", "Andere Klasse", "Other class"),
    "pick": ("Klasse wählen", "Klasse wählen", "Choose a class"),
    "all": ("Alle Builds", "Alle Builds", "All builds"),
    "own": ("Eigene Builds", "Eigene Builds", "Own builds"),
    "own_note": ("Selbst gebaut oder importiert", "Selbst gebaut oder importiert", "Made or imported by you"),
    "is_open": ("Offen", "Offen", "Open"),
    "was_open": ("Zuletzt offen", "Zuletzt offen", "Last open"),
    "levelling": ("Zum Leveln", "Zum Leveln", "For levelling"),
    "until": ("bis Level {}", "bis Level {}", "up to level {}"),
    "from": ("ab Level {}", "ab Level {}", "from level {}"),
    "by": ("Von {}", "Von {}", "By {}"),
    "by_house": ("Von der Buildschmiede", "Von der Buildschmiede", "By Buildschmiede"),
    "none_here": ("Noch kein Build für diese Klasse", "Noch kein Build für diese Klasse", "No build for this class yet"),
    "none": ("Noch keine Builds da", "Noch keine Builds da", "No builds yet"),
    "import": ("Eigenen Build einfügen", "Eigenen Build einfügen", "Add your own build"),
    "import_note": ("Link, Code oder Datei", "Link, Code oder Datei", "Link, code or file"),
    "delete": ("Löschen", "Löschen", "Delete"),
}


def say(key, language, *values):
    return display_label(TEXT[key], language).format(*values)


def for_class(class_key, name, language):
    """The page's heading: "Für deine Hexe", "Für deinen Krieger", "For your Witch"."""
    if language == "en":
        return f"For your {name}"
    if language == "de":  # accusative
        name = {"Druid": "Druiden", "Duelist": "Duellanten"}.get(class_key, name)
    return f"Für {'deine' if class_key in FEMININE else 'deinen'} {name}"


# What a build says about itself -----------------------------------------------------------------------------------------

def _named_levels(text):
    """(from, to) of the levels a text names, each None where it leaves it open; None without a level."""
    lows, highs, endless = [], [], 0
    for match in LEVELS.finditer(text):
        low, high = int(match["low"]), int(match["high"] or match["low"])
        if not 1 <= low <= high <= 100:
            continue
        if match["until"]:
            highs.append(high)
            continue
        lows.append(low)
        if match["open"] or match["plus"]:
            endless = max(endless, high)
        else:
            highs.append(high)
    if not lows and not highs:
        return None
    high = max(highs, default=None)
    return min(lows, default=None), None if high is None or endless >= high else high


def level_range(build):
    """(from, to) of the levels a guide covers, each None where it does not say. The title's own words count before
    the phases, and a phase that names no level says nothing."""
    low, high = _named_levels(str(build.get("name", ""))) or (None, None)
    phases, silent = [], False
    for stage in build.get("stages", ()):
        minimum = stage.get("min_level")
        levels = _named_levels(str(stage.get("label", "")))
        if levels is not None:
            phases.append(levels)
        elif not stage.get("manual_phase") and type(minimum) is int and minimum <= 100:
            if minimum > 1:
                phases.append((minimum, None))
            else:
                silent = True  # level 1 is also what a first phase without a level gets
    lows = [first for first, _ in phases if first is not None]
    if low is None and lows and not silent:
        low = min(lows)
    if high is None:
        high = max((last for _, last in phases if last is not None), default=None)
        if high is not None and max(lows, default=0) > high:
            high = None  # its last phase goes on without an end
    return low, high


def game_mode(build):
    """HC SSF, HC Trade … as the title or one of the tags names it, else ""."""
    if found := MODE.search(str(build.get("name", ""))):
        return found.group()
    tags = build.get("buildTags")
    return next((tag for tag in tags if isinstance(tag, str) and MODE.fullmatch(tag)), "") if isinstance(tags, list) else ""


def guide_title(build):
    """(author, title) of a guide: the title without the author it opens with and without what the chips beside it say,
    its levels and its mode. "Terence · Dark Magus Infernalist · Top-Leveling bis Level 65" is Terence's "Dark Magus
    Infernalist"."""
    from poe2_companion_ui import build_core

    name, author = str(build["name"]), str(build.get("author") or "").strip()
    core = build_core(build, name)
    if core != name:
        author = name.partition(" · ")[0].strip()
    first, *others = core.split(" · ")
    parts = [first]
    for part in others:
        rest = MODE.sub("", LEVELS.sub("", part)).strip()
        if rest != part.strip() and LEVEL_WORDS.fullmatch(rest):
            continue
        parts.append(LEVELS.sub("", part).strip() or part)
    return author, " · ".join(parts)


@lru_cache(maxsize=None)
def _gem(ident):
    """(English name, picture) of a gem, None for one without a picture."""
    for kind in ("skill", "support"):
        asset = resolve_asset(kind, {"id": ident}, "en")
        if asset is not None and asset.icon:
            return asset.name, asset.icon
    return None


def _stage_gems(stage):
    """The ids of a phase's gems, the key gems first."""
    loadout = stage.get("loadout")
    gems = loadout.get("gems") if isinstance(loadout, dict) else None
    idents = [*(stage.get("keyGems") or ()),
              *(gem.get("id") for gem in stage.get("plannerGems") or () if isinstance(gem, dict)),
              *(gem["skill"].get("id") for gem in gems or () if isinstance(gem, dict) and isinstance(gem.get("skill"), dict))]
    return [ident for ident in idents if isinstance(ident, str)]


def build_picture(build):
    """The skill a build stands for: one its title names, else the first of its last phase. "" without one."""
    stages = build.get("stages") or ()
    title = str(build.get("name", "")).casefold()
    named = [gem for ident in dict.fromkeys(ident for stage in stages for ident in _stage_gems(stage))
             if (gem := _gem(ident)) and gem[0].casefold() in title]
    if named:
        return max(named, key=lambda gem: len(gem[0]))[1]
    last = max(stages, key=lambda stage: stage["min_level"] if stage["min_level"] <= 100 else 0, default={})
    return next((gem[1] for ident in _stage_gems(last) if (gem := _gem(ident))), "")


@dataclass(frozen=True)
class Entry:
    """A build as the page shows it."""
    key: str
    build: dict
    title: str
    full: str  # its whole name, the hint where the title is shorter
    author: str
    class_key: str
    origin: str  # own, imported or local; "" for an official guide


def entries(app, builds):
    from poe2_companion_ui import build_entry_class

    store, shown = app.build_import_store, []
    for build in builds:
        key, name = build["id"], str(build["name"])
        local = key in store.plans and key not in app.bundled_plans
        author, title = (str(build.get("author") or "").strip(), name) if local else guide_title(build)
        shown.append(Entry(key, build, title, name, author, base_class(build_entry_class(build)),
                           store.origins.get(key, "local") if local else ""))
    titles = [(entry.title, entry.class_key) for entry in shown]
    # Two guides the short title no longer tells apart keep their whole names.
    return [entry if titles.count(title) == 1 else replace(entry, title=entry.full)
            for entry, title in zip(shown, titles)]


# The page ---------------------------------------------------------------------------------------------------------------

class PageParts:
    """The parts of a page in this look: round cards, pictures in discs, chips, names that keep to their lines and rows
    that lead on. The page to choose a build on and the pages for players new to PoE 2 (poe2_beginner_view) are made
    of them."""

    def __init__(self, window, parent, language):
        self.window, self.app, self.parent, self.language = window, window.app, parent, language
        self.px, self.theme = window.layout.px, window.theme
        self.hinted = []  # (widget, function that gives its hint or None)

    def card(self, parent=None):
        return _card(self.window, parent or self.parent)

    def disc(self, parent, class_key, art, points, *, shade=1.0):
        """A round picture: the art given, else the class's portrait, else the sign of a build."""
        from poe2_companion_ui import build_class_ref

        # The art comes in 108 pixels at most.
        return disc_icon(parent, min(108, self.window._icon_pixels(points)),
                         art=art or (build_class_ref(class_key) if class_key else None), glyph="build",
                         color=self.theme.text, ground=mix_color(self.theme.control, "#000000", .3), shade=shade,
                         zoom=1 if art or class_key else 0)

    def picture(self, parent, class_key, art, points):
        label = tk.Label(parent, bg=parent.cget("bg"), bd=0, padx=0, pady=0)
        label.image = self.disc(parent, class_key, art, points)
        label.configure(image=label.image)
        return label

    def chip(self, parent, text, tone=""):
        """A round chip of a few words. Green and orange say what a guide is for, blue is the build that is open."""
        px, theme = self.px, self.theme
        base = theme.control
        fill, ink = {"level": (mix_color(base, "#3f8f2e", .24), "#a9d79a"),
                     "late": (mix_color(base, "#b8702a", .24), "#e8b983"),
                     "open": (theme.active, theme.text)}.get(
                         tone, (mix_color(base, theme.text, .12), mix_color(theme.text, base, .12)))
        font = self.window.ui_font(9, "bold")
        chip = tk.Label(parent, text=text, font=font, compound="center", bg=parent.cget("bg"), fg=ink, bd=0, padx=0,
                        pady=0)

        def paint(width, height):
            chip.pill = pill_image(chip, max(width, height), height, fill)
            chip.configure(image=chip.pill)

        return fit_pill(chip, font, px(8), px(3), paint)

    def sign(self, parent, icon, label, command):
        """A sign in a round disc of its own, lit under the pointer; its label is its hint."""
        size, ink = self.window._icon_pixels(18), self.theme.text
        ground = mix_color(self.theme.control, ink, .12)
        rest, lit = (disc_icon(parent, size, glyph=icon, color=ink, ground=color)
                     for color in (ground, mix_color(ground, ink, .14)))
        button = tk.Button(parent, text=label, image=rest, command=command, bg=parent.cget("bg"),
                           activebackground=parent.cget("bg"), bd=0, relief="flat", overrelief="flat", padx=0, pady=0,
                           highlightthickness=0, cursor="hand2")
        button.pictures = rest, lit
        button.bind("<Enter>", lambda _event: button.configure(image=lit), add="+")
        button.bind("<Leave>", lambda _event: button.configure(image=rest), add="+")
        self.hinted.append((button, lambda: label))
        return button

    def quiet(self, parent, text):
        """A quiet line below a name: who wrote it, what is meant."""
        return tk.Label(parent, text=text, bg=parent.cget("bg"), bd=0, padx=0, pady=0, anchor="w", justify="left",
                        fg=mix_color(self.theme.text, self.theme.control, .32), font=self.window.ui_font(9))

    def name_button(self, parent, text, command, points, lines):
        """A card's name, which answers for the whole card: on its lines in the largest type that keeps it whole, else
        cut in the smallest."""
        theme, fonts = self.theme, tuple(self.window.ui_font(size, "bold") for size in points)
        button = tk.Button(parent, text=text, command=command, width=1, anchor="w", justify="left", bg=parent.cget("bg"),
                           fg=theme.text, activebackground=mix_color(card_color(theme), theme.text, .05),
                           activeforeground=theme.text, bd=0, relief="flat", overrelief="flat", highlightthickness=0,
                           highlightcolor=theme.accent, padx=0, pady=0, cursor="hand2", font=fonts[0])
        button.whole = text

        def fit(event):
            width = max(1, event.width - 2)
            for font in fonts:
                shown = _fit_caption(font, text, width, lines)
                if "…" not in shown:
                    break
            # No line begins or ends with the dot between two parts of a title.
            shown = "\n".join(re.sub(r"^· |[\s·]+(?=…?$)", "", line) for line in shown.split("\n"))
            if button.cget("text") != shown or str(button.cget("font")) != str(font):
                button.configure(text=shown, font=font)

        button.bind("<Configure>", fit, add="+")
        button.pack(fill="x")
        return button

    def main_button(self, card, text, command):
        """The page's one main button, as wide as its card, in the theme's sand."""
        px, fill = self.px, self.theme.primary_color
        # Large writing on a narrow HUD: smaller letters rather than a word without its ends.
        fonts = [self.window.ui_font(points, "bold") for points in (12, 11, 10, 9)]
        font = next((font for font in fonts if font.measure(text) <= self.window.layout.width - px(44)), fonts[-1])
        radius = (font.metrics("linespace") + px(16) + 1) // 2
        shell = RoundedSurface(card.body, bg=card.fill, fill=fill, border="", radius=radius, border_inset=0)
        inset = -(-3 * radius // 10)
        shell.set_inset(inset, exact=True)
        shell.pack(fill="x", padx=px(5), pady=(px(8), px(5)))
        ink = mix_color(fill, "#000000", .8)
        button = tk.Button(shell.body, text=text, command=command, font=font, bg=fill, fg=ink, activeforeground=ink,
                           activebackground=mix_color(fill, "#ffffff", .14), bd=0, relief="flat", overrelief="flat",
                           highlightthickness=0, highlightcolor=self.theme.text, padx=0,
                           pady=max(0, radius - inset - font.metrics("linespace") // 2 - 1), cursor="hand2")
        button.pack(fill="x")
        shell.activate(button)
        return button

    def pill(self, parent, text, command, *, glyph="", picture=None, points=10):
        """A grey button with round ends, as wide as its word: a sign or picture, then what it does."""
        window, px, theme = self.window, self.px, self.theme
        fill, font = mix_color(theme.control, theme.text, .08), window.ui_font(points, "bold")
        radius = (font.metrics("linespace") + px(14) + 1) // 2
        shell = RoundedSurface(parent, bg=parent.cget("bg"), fill=fill, border="", radius=radius, border_inset=0)
        inset = -(-3 * radius // 10)
        shell.set_inset(inset, exact=True)
        button = tk.Button(shell.body, text=text, command=command, font=font, bg=fill, fg=theme.text,
                           activeforeground=theme.text, activebackground=mix_color(fill, theme.text, .08), bd=0,
                           relief="flat", overrelief="flat", highlightthickness=0, highlightcolor=theme.text,
                           padx=px(5), pady=max(0, radius - inset - font.metrics("linespace") // 2 - 1), cursor="hand2")
        if glyph:
            picture = hud_icon(button, glyph, round(font.metrics("linespace") * .9), theme.text)
        if picture is not None:
            button.hud_icon = spaced(button, picture, px(7))
            button.configure(image=button.hud_icon, compound="left")
        button.pack(fill="x")
        shell.activate(button)
        shell.button = button
        return shell

    def link_row(self, title, note, command, *, glyph="", art="", zoom=0, ends=(), arrow=True, card=None, points=24):
        """A row that leads on: a picture or sign in a disc, a title, a quiet line and an arrow. ends: functions that
        make what stands before the arrow, from the right; a plain label there leads on as well, a button keeps its
        own click. card: a card that holds several rows, else the row has one of its own."""
        window, px, ink = self.window, self.px, self.theme.text
        shell = card or self.card()
        row = tk.Frame(shell.body, bg=shell.fill)
        row.pack(fill="x", padx=px(6), pady=px(2))
        picture = tk.Label(row, bg=shell.fill, bd=0, padx=0, pady=0)
        picture.image = disc_icon(row, min(108, window._icon_pixels(points)), art=art or None, glyph=glyph or None,
                                  color=ink, ground=mix_color(self.theme.control, "#000000", .3), zoom=zoom)
        picture.configure(image=picture.image)
        picture.pack(side="left", padx=(0, px(10)))
        parts = [picture]
        if arrow:
            sign = tk.Label(row, bg=shell.fill, bd=0, padx=0, pady=0)
            window._set_hud_icon(sign, "forward", window._icon_pixels(12), ink)
            sign.pack(side="right", padx=(px(6), 0))
            parts.append(sign)
        row.ends = []
        for make in ends:
            end = make(row)
            end.pack(side="right", padx=(px(6), 0))
            row.ends.append(end)
            if not isinstance(end, tk.Button) and not hasattr(end, "invoke"):
                parts.append(end)
        texts = tk.Frame(row, bg=shell.fill)
        texts.pack(side="left", fill="x", expand=True)
        row.button = self.name_button(texts, title, command, (11, 10, 9), 2)
        if note:
            line = self.quiet(texts, note)
            line.configure(width=1)
            line.pack(fill="x")
            _wrap(line)
            parts.append(line)
        for part in parts:
            clickable(part, command)
        for frame in (row, texts):
            # Without invoke(): over the game that would hide what a button in the row does by itself.
            frame.configure(cursor="hand2")
            frame.bind("<ButtonRelease-1>", lambda _event: command())
        if card is None:
            shell.activate(row.button)
            shell.button = row.button
        row.shell = shell
        return row

    def hints(self):
        """(widget, hint) for the pointer: the whole name of a build whose title is shorter, and what a sign does."""
        for widget, hint in self.hinted:
            if widget.winfo_exists() and (text := hint()):
                yield widget, text


class BuildChoice(PageParts):
    """The page for one selection: a class, every build, the player's own ones or the classes as pictures. choose
    opens another selection in place and keeps the way back; "" stands for the class the page finds itself."""

    def __init__(self, panel, parent, selection, choose):
        super().__init__(panel.overlay, parent, panel.overlay.app.language)
        self.panel, self.choose = panel, choose
        self.entries = entries(self.app, panel.available_builds())
        check = (getattr(self.app, "state", None) or {}).get("levelCheck") or {}
        self.open_key = self.app.build_id
        last = self.open_key or (getattr(self.app, "prefs", None) or {}).get("last_build")
        self.current = next((entry for entry in self.entries if entry.key == last), None)
        self.start = self._start(base_class(check.get("characterClass")))
        self.selection = selection or self.start
        self.title = self.other = self.empty = None
        self.rows, self.cells, self.links = [], [], {}
        if self.selection == CLASSES:
            self._classes()
        else:
            self._builds()
        self._link_row("import", "import", say("import_note", self.language), self.app.import_build)

    def _start(self, character):
        """The character's class, else that of the open or last open build, else the class pictures."""
        if character:
            return character
        if self.current is not None:
            return self.current.class_key or ALL
        return CLASSES

    def _names(self):
        from poe2_companion_ui import build_classes
        return dict(build_classes(self.language))

    # A class's builds .......................................................................................................

    def _builds(self):
        class_key = "" if self.selection in (ALL, LOCAL) else self.selection
        shown = [entry for entry in self.entries if (entry.class_key == class_key if class_key else
                                                     self.selection == ALL or entry.origin)]
        card = _card(self.window, self.parent)
        self._heading(card, for_class(class_key, self._names().get(class_key, class_key), self.language) if class_key
                      else say(self.selection, self.language))
        if not shown:
            self._nothing(card, class_key)
        if getattr(self.window, "beginner_view", False):
            # Whoever is new to PoE 2 meets what is good to start with first.
            from poe2_companion_ui import build_rank

            shown.sort(key=lambda entry: build_rank(entry.build))
        if self.current is not None:
            # The open or last open build stands on the page of every class.
            shown = [self.current, *(entry for entry in shown if entry is not self.current)]
        self.rows = [BuildRow(self, entry, foreign=bool(class_key) and entry.class_key != class_key,
                              portrait=self.selection == ALL) for entry in shown]

    def _heading(self, card, text):
        window, px = self.window, self.px
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x", padx=px(6), pady=(px(3), px(6)))
        fonts = tuple(window.ui_font(points, "bold") for points in (12, 11, 10))
        self.title = tk.Label(row, text=text, bg=card.fill, fg=self.theme.text, font=fonts[0], bd=0, padx=0, pady=0)
        if self.selection == CLASSES:
            self.title.pack(side="left")
            return
        self.other = RoundPill(window, row, say("other", self.language), lambda: self.choose(CLASSES), toggle=True)
        beside_or_below(row, self.title, self.other, px(8), lead=px(4), fonts=fonts)

    def _nothing(self, card, class_key):
        """What stands in place of a build: the class's picture and that it has none yet."""
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x", padx=self.px(6), pady=(0, self.px(5)))
        self.picture(row, class_key, "", 24).pack(side="left", padx=(0, self.px(10)))
        self.empty = tk.Label(row, text=say("none_here" if class_key else "none", self.language), width=1, bg=card.fill,
                              fg=self.theme.text, bd=0, padx=0, pady=0, font=self.window.ui_font(11), anchor="w",
                              justify="left")
        self.empty.pack(side="left", fill="x", expand=True)
        _wrap(self.empty)

    # The classes ............................................................................................................

    def _classes(self):
        window, px, names = self.window, self.px, self._names()
        card = _card(window, self.parent)
        self._heading(card, say("pick", self.language))
        grid = tk.Frame(card.body, bg=card.fill)
        grid.pack(fill="x", padx=px(2), pady=(0, px(3)))
        counts = {key: sum(entry.class_key == key for entry in self.entries) for key in names}
        # The classes with builds first, each group in the game's order.
        self.cells = [ClassCell(self, grid, key, names[key], counts[key], key == self.start)
                      for key in sorted(names, key=lambda key: not counts[key])]
        fonts = tuple(window.ui_font(points, "bold") for points in (10, 9, 8))
        gap, chrome, shown = px(4), self.cells[0].chrome, []

        def fit(event):
            """As many columns as the longest name has room for in the larger types, two for a very narrow HUD."""
            room = {count: (event.width - gap * (count - 1)) // count - chrome for count in (5, 4, 3, 2)}
            choices = [*((count, font) for count in (5, 4, 3) for font in fonts[:2]), (3, fonts[2])]
            columns, font = next(((count, font) for count, font in choices
                                  if max(map(font.measure, names.values())) <= room[count]), (2, fonts[2]))
            if shown == [columns, font]:
                return
            shown[:] = columns, font
            for column in range(5):
                used = column < columns
                grid.columnconfigure(column, weight=int(used), uniform="class" if used else "")
            for index, cell in enumerate(self.cells):
                row, column = divmod(index, columns)
                cell.button.configure(font=font)
                cell.shell.grid(row=row, column=column, sticky="new", padx=(gap if column else 0, 0), pady=(0, gap))

        grid.bind("<Configure>", fit)
        if self.entries:
            self._link_row("all", "build", "", lambda: self.choose(ALL), count=len(self.entries))
        if own := sum(bool(entry.origin) for entry in self.entries):
            self._link_row("own", "inventory", say("own_note", self.language), lambda: self.choose(LOCAL), count=own)

    def _link_row(self, key, icon, note, command, *, count=0):
        """A row of the page itself, one of `links`."""
        ends = (lambda row: self.chip(row, str(count)),) if count else ()
        self.links[key] = self.link_row(say(key, self.language), note, command, glyph=icon, ends=ends).shell

    def open(self, entry):
        """Opens a build. The one that is open goes on where it was, at its phase and topic."""
        self.window.search_origin = None
        if entry.key == self.open_key:
            self.app.open_module("builds")
        else:
            self.app.show_build_guide(entry.key)


def _wrap(label):
    label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width)), add="+")


class ClassCell:
    """A class as a round picture with its name and how many builds it has; one without any stands back."""

    def __init__(self, page, grid, key, name, count, chosen):
        self.key, self.count, self.chosen = key, count, chosen
        window, px, theme = page.window, page.px, page.theme
        # The player's own class is the chosen one, in the theme's blue.
        fill = theme.active if chosen else card_color(theme)
        shell = self.shell = window.card_shell(grid, fill=fill, radius=px(CARD_RADIUS), inset=px(2))
        self.chrome = 2 * shell.inset + px(4)
        ink = theme.text if count else mix_color(theme.text, theme.control, .45)
        button = self.button = tk.Button(
            shell.body, text=name, command=lambda: page.choose(key), compound="top", bg=shell.fill, fg=ink,
            activeforeground=ink, activebackground=mix_color(fill, theme.text, .07), bd=0, relief="flat",
            overrelief="flat", highlightthickness=0, highlightcolor=theme.accent, padx=0, pady=px(2), cursor="hand2")
        button.image = page.disc(button, key, "", 36, shade=1.0 if count else .4)
        button.configure(image=button.image)
        button.pack(fill="x")
        if count:
            chip = page.chip(shell.body, f"{count} {'Build' if count == 1 else 'Builds'}")
            clickable(chip, button.invoke)
            chip.pack(pady=(0, px(3)))
        shell.activate(button)


class BuildRow:
    """A build as a row: picture, name, author and chips, the levels among them on every page (Fabi, 22.12.2026). The
    whole card opens it."""

    def __init__(self, page, entry, *, foreign=False, portrait=False):
        self.page, self.entry = page, entry
        px, language = page.px, page.language
        self.card = _card(page.window, page.parent)
        self.action = lambda: page.open(entry)
        self.low, self.high = level_range(entry.build)
        self.late = self.low is not None and self.low > LOW_LEVEL
        self.levels = say("from", language, self.low) if self.late else say("until", language, self.high) if self.high else ""
        row = self.row = tk.Frame(self.card.body, bg=self.card.fill)
        row.pack(fill="x", padx=px(6), pady=px(2))
        self.signs = self._signs(row)
        self.picture = page.picture(row, entry.class_key, "" if portrait or foreign else build_picture(entry.build), 24)
        self.picture.pack(side="left", padx=(0, px(10)))
        texts = tk.Frame(row, bg=self.card.fill)
        texts.pack(side="left", fill="x", expand=True)
        self.name = page.name_button(texts, entry.title, self.action, (11, 10, 9), 2)
        page.hinted.append((self.name, self._whole_name))
        self.flow = FlowRow(texts, bg=self.card.fill, gap=px(4))
        self.author = None
        if entry.author:
            # The author is a chip like the others (Fabi, 22.12.2026: no loose text) and stands first.
            house = entry.author.casefold() == "buildschmiede"
            self.author = page.chip(self.flow, say("by_house", language) if house else say("by", language, entry.author))
        self.chips = self._chips(foreign)
        parts = [row, texts, self.picture, self.flow, *filter(None, (self.author,)), *self.chips]
        self._show_flow()
        for part in parts:
            clickable(part, self.action)
        self.card.activate(self.name)

    def _whole_name(self):
        shown, full = (re.sub(r"[\s·]", "", text) for text in (str(self.name.cget("text")), self.entry.full))
        return "" if shown == full else self.entry.full

    def _signs(self, row):
        """The star of a favourite and the way to delete a build of this device."""
        page, entry, px = self.page, self.entry, self.page.px
        window, signs = page.window, []
        if window.favorites_visible:
            star = window.favorite_button(row, ("builds", entry.key), entry.build["name"])
            star.configure(bg=self.card.fill, highlightbackground=self.card.fill)
            signs.append(star)
        if entry.origin:
            signs.append(page.sign(row, "trash", say("delete", page.language),
                                   lambda: page.app.confirm_delete_imported_build(entry.key, window.window)))
        for sign in signs:
            sign.pack(side="right", padx=(px(6), 0))
        return signs

    def _chips(self, foreign):
        page, entry, language = self.page, self.entry, self.page.language
        found = []
        if entry is page.current:
            found.append(page.chip(self.flow, say("is_open" if page.open_key else "was_open", language),
                                   "open" if page.open_key else ""))
        if foreign and entry.class_key:
            found.append(page.chip(self.flow, page._names().get(entry.class_key, entry.class_key)))
        if self.low is not None and not self.late and not self.levels:
            found.append(page.chip(self.flow, say("levelling", language), "level"))
        if self.levels:
            found.append(page.chip(self.flow, self.levels, "late" if self.late else ""))
        if mode := game_mode(entry.build):
            found.append(page.chip(self.flow, mode))
        if entry.origin:
            found.append(page.chip(self.flow, display_label(ORIGINS[entry.origin], language)))
        return found

    def _show_flow(self):
        shown = bool(self.author or self.chips)
        if shown and not self.flow.winfo_manager():
            self.flow.pack(fill="x", pady=(self.page.px(2), 0))
        elif not shown and self.flow.winfo_manager():
            self.flow.pack_forget()
        self.flow.reflow()
