"""The search text tool as one sentence, drawn for the HUD's page and for its large window (draft B, L316, Fabi's choice
of 23.12.2026): "Show me BOOTS with MOVEMENT SPEED from 20 % and LIFE but without …".

Above it stand the six kinds of items one searches for, as on the website, each with its own begun search, and the finished
searches to fold out. A click on a part of the sentence opens the choice for it below: item types, modifiers, a least value,
properties, or the finished and own searches. Both places show the same search (RegexState); each has its own open part.
Board draws on Sheets (poe2_sheet), its owner gives colours, fonts and sizes.
"""

from copy import deepcopy
from functools import partial
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog
import webbrowser

from poe2_atlas_looks import SAND, SAND_TEXT, fit, linespace, measure, wrap_lines
from poe2_build_art import item_art_ref
from poe2_mod_icons import sign_icon
from poe2_overlay_theme_art import mix_color
import poe2_regex_sentence as logic
from poe2_regex_sentence import LIMIT, mod, said
from poe2_sheet import ART_LIMIT, BAD, BAD_FILL, GOOD, GOOD_FILL
from poe2_build_art import build_icon

REGEX_WEBSITE_URL = "https://buildschmiede.de/regex/"
COPIED = 3500                      # ms the button says "copied"
FIRST_MODS = {True: 9, False: 5}   # modifiers below a heading before "more"
FILE_LIMIT = 512 * 1024
MONO = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
STASH_GROUND, MOD_INK = "#0c0d0f", "#9aa6f2"
RARITY_INK = {"Normal": "#d5d3cf", "Magic": "#94a4f0", "Rare": "#e9dc72", "Unique": "#e5a16c"}
RARITY_NAMES = {"Normal": ("Normal", "Normal", "Normal"), "Magic": ("Magisch", "Magic", "Magic"),
                "Rare": ("Selten", "Rare", "Rare")}
# Words and pictures of the website. German names, English names in a German interface, English.
CATEGORY_NAMES = {"gear": ("Ausrüstung", "Gear", "Gear"), "way": ("Wegsteine", "Waystones", "Waystones"),
                  "tab": ("Tafeln", "Tablets", "Tablets"), "relic": ("Relikte", "Relics", "Relics"),
                  "jewel": ("Juwelen", "Jewels", "Jewels"),
                  "flask": ("Fläschchen & Phiolen", "Flasks & Charms", "Flasks & Charms")}
WHOLE_NAMES = {"gear": ("alle Ausrüstung", "alles Gear", "any gear"), "way": CATEGORY_NAMES["way"],
               "tab": ("alle Tafeln", "alle Tablets", "any Tablets"), "relic": ("alle Relikte", "alle Relics", "any Relics"),
               "jewel": ("alle Juwelen", "alle Jewels", "any Jewels"), "flask": CATEGORY_NAMES["flask"]}
CATEGORY_ART = {"gear": "Rusted Cuirass", "way": "topics/waystones.webp", "tab": "atlas/tablet-generic.webp",
                "relic": "topics/relic-urn.png", "jewel": "Sapphire", "flask": "Ultimate Life Flask"}
GROUP_NAMES = {"armour": ("Rüstung", "Rüstung", "Armour"), "jewellery": ("Schmuck", "Schmuck", "Jewellery"),
               "weapon": ("Waffen", "Waffen", "Weapons")}
# Name of a property and what stands behind its number.
BOUND_NAMES = {
    ("gear", "ilvl"): (("Gegenstandsstufe", "Itemlevel", "Item Level"), ""),
    ("gear", "sockets"): (("Fassungen", "Sockets", "Sockets"), ""),
    ("gear", "req"): (("Benötigte Stufe", "Benötigtes Level", "Required Level"), ""),
    ("gear", "quality"): (("Qualität", "Quality", "Quality"), " %"),
    ("way", "tier"): (("Stufe", "Tier", "Tier"), ""),
    ("way", "pack"): (("Gruppengröße", "Pack Size", "Pack Size"), " %"),
    ("way", "rarity"): (("Gegenstandsseltenheit", "Item Rarity", "Item Rarity"), " %"),
    ("way", "drop"): (("Chance auf Wegsteine", "Waystone Drop Chance", "Waystone Drop Chance"), " %"),
    ("way", "mr"): (("Monsterseltenheit", "Monster Rarity", "Monster Rarity"), " %"),
    ("way", "eff"): (("Monster-Schlagkraft", "Monster Effectiveness", "Monster Effectiveness"), " %"),
    ("way", "rev"): (("Wiederbelebungen", "Revives", "Revives"), ""),
    ("tab", "uses"): (("Nutzungen", "Nutzungen", "Uses"), ""),
    ("tab", "ilvl"): (("Gegenstandsstufe", "Itemlevel", "Item Level"), ""),
    ("relic", "ilvl"): (("Gegenstandsstufe", "Itemlevel", "Item Level"), ""),
}
DEFENCE_NAMES = {"Armour": ("Rüstung", "Armour", "Armour"), "Evasion": ("Ausweichwert", "Evasion", "Evasion"),
                 "EnergyShield": ("Energieschild", "Energy Shield", "Energy Shield")}
# What an empty "only" suggests, and the search field above the modifiers.
LESS = {"gear": ("Seltenheit, Stufe …", "Rarity, Item Level …", "Rarity, Item Level …"),
        "way": ("Stufe, Gruppengröße …", "Tier, Pack Size …", "Tier, Pack Size …"),
        "tab": ("Nutzungen, Seltenheit …", "Nutzungen, Rarity …", "Uses, Rarity …"),
        "relic": ("Gegenstandsstufe …", "Item Level …", "Item Level …")}
HINTS = {"gear": ("Tempo, Leben …", "Movement Speed, Life …", "Movement Speed, Life …"),
         "way": ("Durchdringung, Projektile …", "Penetration, Projectiles …", "Penetration, Projectiles …"),
         "tab": ("Omen, Gruppengröße …", "Omens, Pack Size …", "Omens, Pack Size …"),
         "relic": ("Ehre, Schlüssel …", "Honour, Keys …", "Honour, Keys …"),
         "jewel": ("Zauberschaden, Kreaturen …", "Spell Damage, Minions …", "Spell Damage, Minions …"),
         "flask": ("Füllungen, Dauer …", "Charges, Duration …", "Charges, Duration …")}
# Points and lengths (100 %) of the large window and of the HUD.
SIZES = {True: dict(word=19, pill=52, gap=11, row=46, step=6, head=16, name=12, title=15, label=11, tile=(104, 92), art=50, value=(86, 44),
                    column=290, edge=0, foot=52, button=14),
         False: dict(word=11, pill=31, gap=6, row=33, step=5, head=10, name=10, title=12, label=10, tile=(74, 68), art=36, value=(62, 38),
                     column=290, edge=13, foot=38, button=12)}


def names(row, language):
    return row[{"de": 0, "en": 2}.get(language, 1)]


class RegexState:
    """The search the HUD's page and the large window share, the player's own searches and the language of the game."""

    def __init__(self, app=None):
        self.app, self.boards, self._search = app, [], logic.fresh()
        self.drafts = {}          # the searches of the other categories, as one has left them

    @property
    def prefs(self):
        return getattr(self.app, "prefs", None) or {}

    @property
    def search(self):
        return self._search

    @search.setter
    def search(self, search):
        left, now = logic.category(self._search), logic.category(search)
        if now != left:
            if self._search != logic.blank(left):
                self.drafts[left] = self._search
            self.drafts.pop(now, None)
        self._search = search

    @property
    def client(self):
        """The language of the game, by the Runbook's own: German plays the German client, Hybrid and English the
        English one (Fabi, 23.12.2026: "Warum müssen wir dann im Regex-Tool nochmal separat nach der Sprache
        fragen?")."""
        return "de" if getattr(self.app, "language", "") == "de" else "en"

    def own(self):
        """The player's searches as [(name, search)]."""
        rows = self.prefs.get("regex_searches")
        found = [(row["name"], logic.restore(row.get("search"))) for row in (rows if isinstance(rows, list) else ())
                 if isinstance(row, dict) and isinstance(row.get("name"), str)]
        return [(name, search) for name, search in found if search is not None][:logic.OWN_LIMIT]

    def keep(self, rows):
        self._save(regex_searches=[{"name": name, "search": logic.store(search)}
                                   for name, search in rows[:logic.OWN_LIMIT]])

    def _save(self, **changes):
        save = getattr(self.app, "save_preferences", None)
        if save is not None:
            save(**changes)

    def reset_page(self):
        """The tool opened anew from the search: the modifiers of the sentence, no filter."""
        for board in self.boards:
            if not board.large:
                board.part, board.query, board.whole = "want", "", set()

    def changed(self, *, but=()):
        """The search is another: every place that shows it draws anew."""
        for board in list(self.boards):
            board.draw(but=but)


class Board:
    """One place that shows the search. owner: window, palette, looks, px, font(size, weight), hint, language; large: the
    window of its own, else the HUD's page."""

    def __init__(self, owner, state, *, large=False):
        self.owner, self.state, self.large, self.size = owner, state, large, SIZES[large]
        self.part, self.query = "want", ""
        self.menu = False         # whether the templates lie over the large window; the HUD shows them as a part
        self.whole = set()        # the headings that show all of theirs
        self.sheets = {}
        self.copied = None        # the job that turns "copied" back
        self.entry = None         # the field for a search text of one's own
        self.typing = None        # (part, key) of the value one types, and its field
        self.number = None
        self.on_part = None       # what else follows another part (the window's search field)
        state.boards.append(self)

    def close(self):
        if self in self.state.boards:
            self.state.boards.remove(self)
        self.calm()

    def calm(self):
        if self.copied is not None:
            try:
                self.owner.window.after_cancel(self.copied)
            except tk.TclError:
                pass
            self.copied = None

    def draw(self, *names, but=()):
        for name, sheet in self.sheets.items():
            if (not names or name in names) and name not in but and sheet.winfo_exists():
                sheet.draw()
        if self.on_part is not None:
            self.on_part()

    # Words ------------------------------------------------------------------------------------------------------

    @property
    def search(self):
        return self.state.search

    def say(self, de, en, hybrid=None):
        language = self.owner.language
        return en if language == "en" else hybrid if language == "hybrid" and hybrid is not None else de

    def name(self, row):
        return names(row, self.owner.language)

    def type_name(self, search, most=2):
        kinds = search["types"]
        if not kinds or logic.is_whole(search):
            return self.name(WHOLE_NAMES[logic.category(search)])
        shown = ", ".join(said(logic.item_type(kind), self.owner.language) for kind in kinds[:most])
        return shown + (f" +{len(kinds) - most}" if len(kinds) > most else "")

    def type_art(self, search, most=3):
        if not search["types"] or logic.is_whole(search):
            return [self.category_art(logic.category(search))]
        return [self.kind_art(logic.item_type(kind)) for kind in search["types"][:most]]

    @staticmethod
    def kind_art(row):
        return row.get("p") or item_art_ref(row["b"])

    @staticmethod
    def category_art(category):
        return CATEGORY_ART[category] if "/" in CATEGORY_ART[category] else item_art_ref(CATEGORY_ART[category])

    @staticmethod
    def unit(index):
        return " %" if "#%" in mod(index)["t"] else ""

    def span(self, least, most, unit=""):
        """Values as (word, number): from 20 %, up to 30 %, 20–30 %."""
        if most is not None and least:
            return "", f"{least}–{most}{unit}"
        return (self.say("bis", "up to"), f"{most}{unit}") if most is not None else (self.say("ab", "from"), f"{least}{unit}")

    def value_of(self, wish):
        """The values a wish asks for, "" for any."""
        if not wish["min"] and not wish.get("max"):
            return ""
        return " ".join(self.span(wish["min"], wish.get("max"), self.unit(wish["mod"]))).strip()

    def game_line(self, index, value=0):
        """A modifier as the game writes it."""
        row = mod(index)
        steps = [step for step in logic.steps(self.search, index) if step]
        line = row["g" if self.state.client == "de" else "t"].replace("#", "…", row.get("zwei", 0))     # the higher one counts
        return line.replace("#", str(value or (steps[0] if steps else "…")), 1)

    def bound_text(self, key):
        labels, unit = BOUND_NAMES[self.search["area"], key]
        values = self.span(self.search["bounds"].get(key, 0), self.search["most"].get(key), unit)
        return " ".join(filter(None, (self.name(labels), *values)))

    def properties(self):
        """What the search asks for beside modifiers, as (text, colour or "")."""
        search, rows = self.search, []
        rows += [(self.name(RARITY_NAMES[key]), RARITY_INK[key]) for key in search["rarity"]]
        rows += [(self.bound_text(key), "") for key in logic.BOUNDS[search["area"]]
                 if key in search["bounds"] or key in search["most"]]
        rows += [(self.name(DEFENCE_NAMES[key]), "") for key in search["defence"]]
        if search["corrupted"]:
            word = self.say("verderbt", "Corrupted", "Corrupted")
            rows.append((word if search["corrupted"] == "yes" else f"{self.say('nicht', 'not')} {word}", ""))
        if search["delirious"]:
            rows.append((self.say("im Delirium", "Delirious", "Delirious"), ""))
        if search["own"].strip():
            rows.append((search["own"].strip(), ""))
        return rows

    def title_of(self, search):
        """The name a kept search gets: its types and what it asks for first."""
        language = self.owner.language
        wishes = [f"{said(mod(wish['mod']), language)} {self.value_of(wish)}".strip() for wish in search["want"]]
        refused = [said(mod(index), language) for index in search["not"]]
        parts = [f"{self.say('mit', 'with')} {', '.join(wishes)}"] if wishes else []
        if refused:
            parts.append(f"{self.say('ohne', 'without')} {', '.join(refused)}")
        if not parts:
            parts = [f"{self.say('mit', 'with')} {text}" for text, _color in self.properties()[:2]]
        whole = self.type_name(search, 3)
        return " ".join([whole[:1].upper() + whole[1:], *parts])[:120]

    # Clicks -----------------------------------------------------------------------------------------------------

    def open(self, part):
        """Another part of the sentence; what folds out closes on its second click."""
        self.part = "want" if part == self.part and part in ("type", "lib", "ready") else part
        self.query, self.whole, self.menu = "", set(), False
        self.draw()

    def go(self, category):
        """Another category, with the search one left there; the shown one opens its types."""
        if category == logic.category(self.search):
            self.open("want" if category == "way" else "type")
            return
        self.state.search = self.state.drafts.get(category) or logic.blank(category)
        self.part = "type" if self.part == "type" and category != "way" else "want"
        self.query, self.whole, self.menu = "", set(), False
        self.state.changed()

    @property
    def folded_out(self):
        """Whether the templates show."""
        return self.menu if self.large else self.part == "ready"

    def fold(self):
        """The templates come out, or go again."""
        if self.large:
            self.menu = not self.menu
            self.draw("kinds", "ready")
        else:
            self.open("ready")

    def do(self, change, *args):
        """Changes the search and shows it everywhere."""
        change(self.search, *args)
        if self.part[1:].isdigit() and int(self.part[1:]) not in {
                *self.search["not"], *(wish["mod"] for wish in self.search["want"])}:
            self.part = "want"
        self.state.changed()

    def turn(self, index):
        """A wish becomes a refusal and the other way round."""
        refused = index in self.search["not"]
        (logic.want if refused else logic.refuse)(self.search, index)
        self.part = f"{'w' if refused else 'n'}{index}"
        self.state.changed()

    def pick_type(self, kind):
        """One type alone; among several a click takes it out, the only one gives way to all of them."""
        chosen, area = self.search["types"], logic.area_of(kind)
        if kind in chosen and area != "way" and not logic.is_whole(self.search):
            types = [other for other in chosen if other != kind]
        else:
            types = [kind]
        self.choose(area, types)

    def add_type(self, kind):
        self.choose(logic.area_of(kind), [*self.search["types"], kind])

    def choose(self, area, types):
        """These types, none for all of the category. Another category goes on with the search it was left with."""
        types = types or (logic.category_types(logic.category(self.search)) if area == "gear" else [])
        category = logic.category_of(area, types)
        if category != logic.category(self.search):
            self.state.search = self.state.drafts.get(category) or logic.blank(category)
        self.do(logic.set_types, area, types)

    def downwards(self, key):
        """Whether a property has only a largest value: the needed level never makes sense upwards."""
        least, most = self.search["bounds"].get(key), self.search["most"].get(key)
        return not least and (most is not None or key == "req")

    def step(self, key, way):
        """The next larger or smaller step of a property; below the first it is of no matter."""
        steps, down = logic.BOUNDS[self.search["area"]][key][0], self.downwards(key)
        least, most = self.search["bounds"].get(key, 0), self.search["most"].get(key)
        now = (most or 0) if down else least
        now = next((value for value in steps if value > now), now) if way > 0 else next(
            (value for value in reversed(steps) if value < now), 0)
        if down:
            logic.limit(self.search, key, 0, now or None)
        else:
            logic.limit(self.search, key, now if most is None else min(now, most), most)
        self.state.changed()

    def limit(self, key, least, most):
        """Typed values of a property; a needed level alone is the highest one can wear."""
        logic.limit(self.search, key, *((0, least) if key == "req" and least and most is None else (least, most)))

    def flip_bound(self, key):
        """ "from" becomes "up to" and the other way round."""
        least, most = self.search["bounds"].get(key, 0), self.search["most"].get(key)
        logic.limit(self.search, key, most or 0, least or None)
        self.state.changed()

    def flip(self, key, value):
        """Takes a value into one of the search's lists, or out of it."""
        held = self.search[key]
        self.search[key] = [other for other in held if other != value] if value in held else [*held, value]
        self.state.changed()

    def put(self, key, value):
        self.search[key] = value
        self.state.changed()

    def load(self, search):
        self.state.search = deepcopy(search)
        self.query, self.whole, self.menu = "", set(), False
        self.part = "not" if search["not"] and not search["want"] else "want"
        self.state.changed()

    def reset(self):
        search = self.search
        self.state.search = logic.fresh(search["area"], search["types"])
        self.part = "want"
        self.state.changed()

    def shorten(self):
        shorter = logic.shorter(self.search, self.state.client)
        if shorter is not None:
            self.state.search = shorter
            self.state.changed()

    def open_web(self):
        webbrowser.open(REGEX_WEBSITE_URL)

    def result(self):
        """The text to copy; "any Tablets" alone already look for "tablet"."""
        return logic.text(self.search, self.state.client) or " ".join(
            f'"{part}"' for part, _no in logic.terms(self.search, self.state.client))

    def copy(self, search=None):
        if search is not None:
            self.load(search)
        text = self.result()
        if not text or len(text) > LIMIT:
            return False
        window = self.owner.window
        try:
            window.clipboard_clear()
            window.clipboard_append(text)
        except tk.TclError:
            return False
        self.calm()
        self.copied = window.after(COPIED, self._copied_over)
        self.draw("foot")
        return True

    def _copied_over(self):
        self.copied = None
        self.draw("foot")

    def kept(self):
        """The place of the shown search among the own ones, or None."""
        return next((place for place, (_name, search) in enumerate(self.state.own()) if search == self.search), None)

    def toggle_kept(self):
        place, rows = self.kept(), self.state.own()
        if place is not None:
            rows.pop(place)
        elif not logic.is_empty(self.search):
            rows.insert(0, (self.title_of(self.search), self.search))
        self.state.keep(rows)
        self.state.changed()

    def forget(self, place):
        rows = self.state.own()
        rows.pop(place)
        self.state.keep(rows)
        self.state.changed()

    def save_file(self):
        path = filedialog.asksaveasfilename(parent=self.owner.window, defaultextension=".json",
                                            initialfile="buildschmiede-regex.json", filetypes=[("JSON", "*.json")])
        if path:
            rows = [{"name": name, "search": logic.store(search)}
                    for name, search in [(self.title_of(self.search), self.search), *self.state.own()]]
            data = {"format": "buildschmiede-regex", "version": 1, "searches": rows}
            try:
                Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except OSError:
                self.owner.flash(self.say("Datei konnte nicht gespeichert werden.", "Could not save the file."))

    def load_file(self):
        path = filedialog.askopenfilename(parent=self.owner.window, filetypes=[("JSON", "*.json")])
        if path:
            self.read_file(path)

    def read_file(self, path):
        """Takes the searches of a file into the own ones and shows its first; also a profile of the website."""
        try:
            with Path(path).open("rb") as source:
                data = source.read(FILE_LIMIT + 1)
            if len(data) > FILE_LIMIT:
                raise ValueError("size")
            found = logic.read_export(json.loads(data))
        except (OSError, ValueError):
            self.owner.flash(self.say("In der Datei ist keine Suche.", "There is no search in this file."))
            return
        missing = [name for _name, _search, names_ in found for name in names_]
        shown = ", ".join(missing[:3]) + (" …" if len(missing) > 3 else "")
        found = [(name, search) for name, search, _missing in found if search is not None]
        if missing:
            self.owner.flash(self.say(f"Kennt das Runbook nicht: {shown}", f"The Runbook does not know: {shown}") if not found else
                             self.say(f"Nicht übernommen: {shown}", f"Left out: {shown}"))
        if not found:
            return
        have = self.state.own()
        new = [(name or self.title_of(search), search) for name, search in found]
        self.state.keep([*(row for row in new if row[1] not in [search for _name, search in have]), *have])
        self.load(new[0][1])

    # The sentence -----------------------------------------------------------------------------------------------

    def pieces(self):
        """The parts of the sentence in their order: words, pills and the "and" between two wishes."""
        search, language, here = self.search, self.owner.language, self.part
        word = lambda text: {"kind": "word", "text": text}                                  # noqa: E731

        def pill(text, part, **more):
            return {"kind": "pill", "text": text, "part": part, "open": here == part, **more}

        def joint(index):
            either = search["want"][index]["or"]
            return {"kind": "joint", "text": self.say("oder", "or") if either else self.say("und", "and"), "index": index}

        rows = [word(self.say("Zeig mir", "Show me")),
                pill(self.type_name(search), "type", art=self.type_art(search), fold=logic.category(search) != "way"),
                word(self.say("mit", "with"))]
        groups, index = logic.wish_groups(search), 0
        for number, group in enumerate(groups):
            for wish in group:
                if index:
                    rows.append({**joint(index), "group": number if wish is not group[0] else None})
                rows.append(pill(said(mod(wish["mod"]), language), f"w{wish['mod']}", tone="good", mod=wish["mod"],
                                 value=self.value_of(wish), group=number))
                index += 1
        # Several "or" beside an "and" stand on a ground of their own, as brackets would.
        bracket = {number for number, group in enumerate(groups) if len(group) > 1 and len(groups) > 1}
        for row in rows:
            row["bracket"] = row.get("group") if row.get("group") in bracket else None
        rows += [pill("" if search["want"] else "Mod", "want", free=True), word(self.say("aber ohne", "but without"))]
        rows += [pill(said(mod(index), language), f"n{index}", tone="bad", mod=index) for index in search["not"]]
        rows += [pill("" if search["not"] else "Mod", "not", free=True), word(self.say("und nur", "and only"))]
        only = self.properties()
        rows += [pill(text, "props", ink=color) for text, color in only]
        rows.append(pill("" if only else self.name(LESS[search["area"]]), "props", free=True))
        for row in rows:
            row.setdefault("bracket", None)
        return rows

    def fitting(self, sheet, width, rows):
        """The letters of the sentence: the large ones, smaller where a long wish would fill the window; each piece gets
        its width and place. Returns (points, height of a pill, lines)."""
        size, px = self.size, sheet.px
        for share in (1, .84, .7, .6) if self.large else (1,):
            points, high, gap = round(size["word"] * share), round(size["pill"] * share), px(size["gap"] * share)
            lines, x = [[]], 0
            for row in rows:
                row["width"] = wide = min(width, self.piece_width(sheet, row, points, high))
                if x and x + wide > width:
                    lines.append([])
                    x = 0
                row["x"] = x
                x += wide + gap
                lines[-1].append(row)
            if len(lines) <= 3:
                break
        return points, high, lines

    def piece_width(self, sheet, row, points, high):
        px = sheet.px
        if row["kind"] == "word":
            return measure(sheet, self.owner.font(points), row["text"]) + px(4)
        if row["kind"] == "joint":
            return measure(sheet, self.owner.font(points * .82), row["text"]) + px(high * .42) + px(13)
        wide = px(high * .8) + measure(sheet, self.owner.font(points, "normal" if row.get("free") else "bold"), row["text"])
        if row.get("value"):
            wide += px(high * .16) + measure(sheet, self.owner.font(points, "bold"), row["value"])
        if row.get("free"):
            wide += px(high * (.5 if row["text"] else .42))
        elif row.get("art"):
            wide += px(high * (.74 + .34 * (len(row["art"]) - 1) + (.48 if row.get("fold") else 0)))
        elif "mod" in row:
            wide += px(high * .56)
        return wide

    def sentence(self, sheet, width):
        px, colors, rows = sheet.px, self.owner.palette, self.pieces()
        points, high, lines = self.fitting(sheet, width, rows)
        pill, step = px(high), px(high) + px(self.size["gap"])
        for number, line in enumerate(lines):
            y = number * step
            marked = [row for row in line if row["bracket"] is not None]
            for group in dict.fromkeys(row["bracket"] for row in marked):
                run = [row for row in marked if row["bracket"] == group]
                sheet.paint.box(run[0]["x"] - px(4), y - px(4), run[-1]["x"] + run[-1]["width"] + px(4), y + pill + px(4),
                                pill / 2 + px(4), mix_color(sheet.ground, colors.text, .06))
            for row in line:
                self.piece(sheet, row, y, points, high)
        bottom = len(lines) * step - px(self.size["gap"])
        search = self.search
        if search["want"] or search["not"] or self.properties():
            # Everything out again, in the sentence's last line or below it.
            round_size = px(min(high, 42))
            if lines[-1][-1]["x"] + lines[-1][-1]["width"] + px(12) + round_size > width:
                bottom += round_size + px(4)
                middle = bottom - round_size / 2
            else:
                middle = bottom - pill / 2
            sheet.paint.disc(width - round_size / 2, middle, round_size, sheet.ground, over=sheet.ground, tags=("reset",))
            sheet.paint.image(sign_icon(sheet, "again", round(round_size * .52), colors.muted), width - round_size / 2,
                              middle, tags=("reset",))
            sheet.click("reset", self.reset)
            sheet.tips["reset"] = "", self.say("Neu anfangen", "Start over")
        return bottom

    def piece(self, sheet, row, y, points, high):
        px, colors, x = sheet.px, self.owner.palette, row["x"]
        middle, font = y + px(high) / 2, self.owner.font(points)
        sheet.said.append(row["text"])
        if row["kind"] == "word":
            sheet.create_text(round(x), round(middle), text=row["text"], anchor="w", font=font,
                              fill=mix_color(colors.text, sheet.ground, .28))
            return
        if row["kind"] == "joint":
            ident, small = f"joint{row['index']}", self.owner.font(points * .82)
            sheet.create_text(round(x + px(4)), round(middle), text=row["text"], anchor="w", font=small, tags=(ident,),
                              fill=mix_color(colors.text, sheet.ground, .28))
            size = max(9, px(high * .34))
            sheet.paint.image(sign_icon(sheet, "swap", size, colors.muted), x + row["width"] - px(4) - size / 2, middle,
                              tags=(ident,))
            wish = self.search["want"][row["index"]]
            sheet.click(ident, lambda: self.do(lambda _search: wish.update({"or": not wish["or"]})))
            sheet.tips[ident] = "", self.say("Wechselt zwischen „und“ und „oder“", "Switches between “and” and “or”")
            return
        ident = f"part:{row['part']}" + (":new" if row.get("free") else f":{len(sheet.said)}" if row["part"] == "props" else "")
        fill = {"good": GOOD_FILL, "bad": BAD_FILL}.get(row.get("tone"), mix_color(sheet.ground, colors.text, .075))
        if row["open"] and (row.get("free") or row["part"] != "props"):
            fill = colors.tones["selected"][0]
        sheet.paint.box(x, y, x + row["width"], y + px(high), px(high) / 2, fill, tags=(ident,))
        left, right = x + px(high * .4), x + row["width"] - px(high * .4)
        ink = row.get("ink") or colors.text
        if row.get("free"):
            size = max(10, px(high * .42))
            ink = colors.text if row["open"] else mix_color(colors.text, fill, .3)
            place = left + size / 2 if row["text"] else x + row["width"] / 2
            sheet.paint.image(sign_icon(sheet, "plus", size, ink), place, middle, tags=(ident,))
            left += px(high * .5)
        elif row.get("art"):
            size = px(high * .74)
            for number, ref in enumerate(row["art"]):
                sheet.art(ref, left + size / 2 - px(3) + number * px(high * .34), middle, size, tags=(ident,))
            left += px(high * (.74 + .34 * (len(row["art"]) - 1)))
            if row.get("fold"):
                size = max(9, px(high * .34))
                sheet.paint.image(sign_icon(sheet, "up" if row["open"] else "down", size, colors.muted), right - size / 2 + px(3),
                                  middle, tags=(ident,))
                right -= px(high * .48)
        elif "mod" in row:
            size, shown = max(10, px(high * .42)), mod(row["mod"])
            sheet.paint.image(sign_icon(sheet, shown["s"], size, shown["c"]), left + size / 2, middle, tags=(ident,))
            left += px(high * .56)
        value, bold = row.get("value", ""), self.owner.font(points, "normal" if row.get("free") else "bold")
        room = right - left - (px(high * .16) + measure(sheet, bold, value) if value else 0)
        text = fit(sheet, bold, row["text"], room + 1) if row["text"] else ""
        sheet.create_text(round(left), round(middle), text=text, anchor="w", font=bold, fill=ink, tags=(ident,))
        if value:
            sheet.create_text(round(right), round(middle), text=value, anchor="e", font=bold, fill=GOOD, tags=(ident,))
        sheet.click(ident, partial(self.open, row["part"]))
        if "mod" in row:
            wish = next((wish for wish in self.search["want"] if wish["mod"] == row["mod"]), None)
            sheet.tips[ident] = "", self.game_line(row["mod"], wish["min"] if wish else 0)

    # The choice below the sentence --------------------------------------------------------------------------------

    @property
    def listing(self):
        """Whether the choice is the list of modifiers, which a search field narrows."""
        return self.part in ("want", "not") or not self.heading()[1]

    def heading(self):
        """(title, whether it is a page of its own, modifier whose sign stands before it)"""
        part = self.part
        if part == "type":
            return self.say("Welche Items?", "Which items?"), True, None
        if part == "props":
            return self.say("Welche Eigenschaften?", "Which properties?"), True, None
        if part == "lib":
            return self.say("Alle Suchen", "All searches"), True, None
        if part == "ready":
            return self.say("Vorlagen", "Templates"), True, None
        if part[1:].isdigit():
            index = int(part[1:])
            if logic.wants(self.search, index) or index in self.search["not"]:
                return said(mod(index), self.owner.language), True, index
        if part == "not":
            return self.say("Was soll nicht drauf sein?", "What must not be on it?"), False, None
        return self.say("Was soll drauf sein?", "What should be on it?"), False, None

    def title(self, sheet, width):
        """The question the choice answers."""
        text, _page, index = self.heading()
        x, px, size = 0, sheet.px, self.size["title"]
        font = self.owner.font(size, "bold")
        high = max(round(linespace(sheet, font) * 1.1), px(24))
        if index is not None:
            sheet.paint.image(sign_icon(sheet, mod(index)["s"], px(size * 1.5), mod(index)["c"]), px(size * .8), high / 2)
            x = px(size * 2.1)
        sheet.said.append(text)
        sheet.create_text(round(x), round(high / 2), text=fit(sheet, font, text, width - x), anchor="w", font=font,
                          fill=self.owner.palette.text)
        return high

    def picker(self, sheet, width):
        y = 0 if self.large else self.title(sheet, width) + sheet.px(9)
        _text, page, index = self.heading()
        if self.typing and self.typing[0] != self.part:
            self.typed_over()
        if not page:
            return self.mods(sheet, width, y)
        if index is not None:
            return self.value(sheet, width, y, index)
        return {"type": self.types, "props": self.props, "lib": self.library,
                "ready": self.templates}[self.part](sheet, width, y)

    def label(self, sheet, x, y, text):
        return sheet.words(x, y, text, self.size["label"], "bold", fill=self.owner.palette.muted) + sheet.px(6)

    def columns(self, sheet, width, least):
        """(columns, width of one, gap)"""
        gap = sheet.px(self.size["step"])
        count = max(1, int((width + gap) // (sheet.px(least) + gap)))
        return count, (width - gap * (count - 1)) / count, gap

    def mods(self, sheet, width, y):
        """The modifiers the chosen types can have; one click takes one into the sentence, another out of it."""
        px, colors, refusing, found = sheet.px, self.owner.palette, self.part == "not", logic.matching(self.search, self.query)
        if not found:
            text = self.say("Nichts gefunden", "Nothing found") if self.query.strip() else self.say(
                "Diese Items haben keine Mods zur Wahl.", "These items have no modifiers to choose.")
            return sheet.words(0 if self.large else px(2), y + px(8), text, self.size["name"], fill=colors.muted, width=width) + px(24)
        count, wide, gap = self.columns(sheet, width, self.size["column"])
        high = px(self.size["row"])
        for number, (names_, rows) in enumerate(logic.sections(self.search, found)):
            head, most = self.name(names_), -(-FIRST_MODS[self.large] // count) * count
            opened = self.query.strip() or number in self.whole or len(rows) <= most + count
            shown = rows if opened else rows[:most]
            y = self.section_head(sheet, width, y + (px(self.size["head"]) if number else 0), head,
                                  0 if opened else len(rows) - most, number)
            for place, index in enumerate(shown):
                row, x, top = mod(index), place % count * (wide + gap), y + place // count * (high + gap)
                wished, refused, ident = logic.wants(self.search, index), index in self.search["not"], f"mod{index}"
                fill = GOOD_FILL if wished else BAD_FILL if refused else mix_color(sheet.ground, colors.text, .05)
                middle, text = top + high / 2, said(row, self.owner.language)
                sheet.paint.box(x, top, x + wide, top + high, px(self.size["row"] * .28), fill, tags=(ident,))
                sheet.paint.image(sign_icon(sheet, row["s"], px(self.size["name"] * 1.5), row["c"]), x + px(self.size["row"] * .5),
                                  middle, tags=(ident,))
                left, right = x + px(self.size["row"] * .96), x + wide - px(12)
                if wished or refused:
                    size = px(self.size["name"] * 1.5)
                    sheet.paint.image(sign_icon(sheet, "check" if wished else "close", size, GOOD if wished else BAD),
                                      right - size / 2, middle, tags=(ident,))
                    right -= size + px(6)
                sheet.said.append(text)
                font, lines = self.row_lines(sheet, text, right - left)
                for line_number, line in enumerate(lines):
                    sheet.create_text(round(left), round(middle + (line_number - (len(lines) - 1) / 2) * linespace(sheet, font) * .9),
                                      text=line, anchor="w", font=font, fill=colors.text, tags=(ident,))
                sheet.click(ident, partial(self.do, logic.refuse if refusing else logic.want, index))
                sheet.tips[ident] = "", self.game_line(index)
            y += -(-len(shown) // count) * (high + gap) - gap
        return y

    def row_lines(self, sheet, text, room):
        """The name of a modifier whole: (font, lines), a long one in smaller letters, a very long one in two lines."""
        size = self.size["name"]
        for points in (size, size - 1, size - 2):
            font = self.owner.font(points)
            if measure(sheet, font, text) <= room:
                return font, [text]
        lines = wrap_lines(sheet, font, text, room)
        return font, lines if len(lines) < 3 else [lines[0], fit(sheet, font, " ".join(lines[1:]), room)]

    def section_head(self, sheet, width, y, text, more, number):
        """The heading above some modifiers; behind it a pill that shows the rest of them."""
        px, colors, size = sheet.px, self.owner.palette, self.size["label"]
        font = self.owner.font(size, "bold")
        high = max(round(linespace(sheet, font) * 1.15), px(20))
        sheet.said.append(text)
        sheet.create_text(0, round(y + high / 2), text=text, anchor="w", font=font, fill=colors.muted)
        if more:
            tag, words = f"more{number}", self.say(f"{more} weitere", f"{more} more")
            small = self.owner.font(size)
            wide, right, middle = measure(sheet, small, words), measure(sheet, font, text) + px(12), y + high / 2
            if right + wide + px(34) > width:      # large writing in a narrow HUD
                words = str(more)
                wide = measure(sheet, small, words)
            sheet.paint.box(right, y, right + wide + px(34), y + high, high / 2, mix_color(sheet.ground, colors.text, .08), tags=(tag,))
            sheet.paint.image(sign_icon(sheet, "plus", px(size), colors.muted), right + px(15), middle, tags=(tag,))
            sheet.said.append(words)
            sheet.create_text(round(right + px(25)), round(middle), text=words, anchor="w", font=small, fill=colors.muted,
                              tags=(tag,))
            sheet.click(tag, partial(self.show_all, number))
        return y + high + px(5)

    def show_all(self, number):
        self.whole.add(number)
        self.draw("picker")

    # Item types

    def types(self, sheet, width, y):
        """The types of the category as tiles, above them the way to all of them."""
        here, search, size = logic.category(self.search), self.search, self.size["label"]
        kinds = logic.category_types(here) or logic.types_of(here)
        grid = self.grid(sheet, width, kinds)
        if here == "way":
            return self.tiles(sheet, y, kinds, grid)
        whole = logic.is_whole(search) or not search["types"]
        chips = [{"text": self.say("Alle Arten", "Any type"), "tone": "blue" if whole else "plain",
                  "command": partial(self.choose, search["area"], [])}]
        if here == "gear":
            text = (self.say("Rüstung und Schmuck für den ganzen Build", "Armour and jewellery for the whole build") if self.large
                    else self.say("Ganzer Build", "Whole build"))
            chips.append({"text": text, "tone": "blue" if set(search["types"]) == set(logic.WHOLE_BUILD) else "plain",
                          "command": partial(self.choose, "gear", list(logic.WHOLE_BUILD))})
        y = sheet.chips(0, width, y, chips, size=size, height=34 if self.large else 27) + sheet.px(10 if self.large else 8)
        if here != "gear":
            return self.tiles(sheet, y, kinds, grid)
        for group in logic.GROUPS["gear"]:
            y = self.label(sheet, 0, y, self.name(GROUP_NAMES[group]))
            y = self.tiles(sheet, y, [kind for kind in kinds if logic.item_type(kind)["g"] == group], grid) + sheet.px(12)
        return y - sheet.px(12)

    def grid(self, sheet, width, kinds):
        """(columns, width of one, gap, {type: (name, font, lines)}): as many as let every name stand whole."""
        count, wide, gap = self.columns(sheet, width, self.size["tile"][0])
        texts = {}
        for kind in kinds:
            texts[kind] = said(logic.item_type(kind), self.owner.language)
            for ending in (" Tablet", " Relic", "-Relikt", " Tafel"):
                texts[kind] = texts[kind].removesuffix(ending)
        while True:
            names_ = {kind: (text, *self.lettering(sheet, text, wide - sheet.px(10), self.size["label"] if self.large else 8))
                      for kind, text in texts.items()}
            if count < 3 or not any(lines[-1].endswith("…") for _text, _font, lines in names_.values()):
                return count, wide, gap, names_
            count -= 1
            wide = (width - gap * (count - 1)) / count

    def tiles(self, sheet, y, kinds, grid):
        """Item types with their picture; the + takes one more into the search."""
        px, colors, search = sheet.px, self.owner.palette, self.search
        count, wide, gap, names_ = grid
        high, whole, names_ = px(self.size["tile"][1]), logic.is_whole(search), [names_[kind] for kind in kinds]
        # A name in two lines makes all tiles of the group higher.
        high += max((round(linespace(sheet, font) * .9) for _text, font, lines in names_ if len(lines) > 1), default=0)
        for place, (kind, (text, letters, lines)) in enumerate(zip(kinds, names_)):
            x, top = place % count * (wide + gap), y + place // count * (high + gap)
            ident, row = f"type:{kind}", logic.item_type(kind)
            chosen = kind in search["types"] and not whole
            fill = colors.tones["selected"][0] if chosen else mix_color(sheet.ground, colors.text, .05)
            sheet.paint.box(x, top, x + wide, top + high, px(12), fill, tags=(ident,))
            art = px(self.size["art"])
            sheet.art(self.kind_art(row), x + wide / 2, top + px(6) + art / 2, art, tags=(ident,))
            sheet.said.append(text)
            step, middle = linespace(sheet, letters) * .92, top + (px(6) + art + high) / 2 - px(1)
            for number, line in enumerate(lines):
                sheet.create_text(round(x + wide / 2), round(middle + (number - (len(lines) - 1) / 2) * step), text=line,
                                  font=letters, fill=colors.text, tags=(ident,))
            sheet.click(ident, partial(self.pick_type, kind))
            if not chosen and not whole and search["types"]:
                more, disc = f"add:{kind}", px(22 if self.large else 20)
                sheet.paint.disc(x + wide - disc / 2 - px(3), top + disc / 2 + px(3), disc,
                                 mix_color(fill, colors.text, .1), over=fill, tags=(more,))
                sheet.paint.image(sign_icon(sheet, "plus", round(disc * .62), colors.text), x + wide - disc / 2 - px(3),
                                  top + disc / 2 + px(3), tags=(more,))
                sheet.click(more, partial(self.add_type, kind))
                sheet.tips[more] = "", self.say(f"Auch {text}", f"{text} as well")
        return y + -(-len(kinds) // count) * (high + gap) - gap

    def lettering(self, sheet, text, room, points, least=7):
        """A name in one line or two: (font, lines), in the largest letters that let it stand whole."""
        for size in range(points, least - 1, -1):
            font = self.owner.font(size, "bold")
            lines = wrap_lines(sheet, font, text, room)
            if len(lines) < 3 and all(measure(sheet, font, line) <= room for line in lines):
                return font, lines
        return font, [fit(sheet, font, text, room)]

    # The kinds of items above the sentence

    def kinds(self, sheet, width):
        """The six categories as pills with their picture, and the ways to the templates and to all searches."""
        return (self._wide_kinds if self.large else self._small_kinds)(sheet, width)

    def ways(self):
        """(tag, words, sign, open, command) of the two ways beside the categories."""
        return (("templates", self.say("Vorlagen", "Templates"), "bookmark", self.folded_out, self.fold),
                ("lib", self.say("Alle Suchen", "All searches"), "keep", self.part == "lib", partial(self.open, "lib")))

    def _wide_kinds(self, sheet, width):
        px, words = sheet.px, {kind: self.name(CATEGORY_NAMES[kind]) for kind in logic.CATEGORIES}
        ways = self.ways()
        for points, high, pad, gap in ((13, 50, 18, 8), (12, 46, 15, 7), (11, 42, 12, 6), (10, 40, 10, 5)):
            font, small = self.owner.font(points, "bold"), self.owner.font(points - 1, "bold")
            wide = {kind: px(high + pad + 7) + measure(sheet, font, text) for kind, text in words.items()}
            aside = [px(26 + 2 * pad) + measure(sheet, small, way[1]) for way in ways]
            pills, buttons = sum(wide.values()) + px(gap) * (len(wide) - 1), sum(aside) + px(gap)
            if one_row := pills + buttons + px(3 * gap) <= width:
                break
        if not one_row:                            # the two ways go below, the categories keep the large letters they can
            points, high, pad, gap = 11, 42, 12, 6
            font, small = self.owner.font(points, "bold"), self.owner.font(points - 1, "bold")
            wide = {kind: px(high + pad + 7) + measure(sheet, font, text) for kind, text in words.items()}
            aside = [px(26 + 2 * pad) + measure(sheet, small, way[1]) for way in ways]
        x = y = 0
        for kind, text in words.items():
            if x and x + wide[kind] > width:
                x, y = 0, y + px(high + gap)
            self._category(sheet, kind, x, y, wide[kind], px(high), font, [text], px(high * .8))
            x += wide[kind] + px(gap)
        if not one_row:
            y += px(high + gap)
        x, low = width - sum(aside) - px(gap), px(high - 6)
        for way, wide_ in zip(ways, aside):
            self._way(sheet, way, x, y + px(3), wide_, low, small, px(pad))
            x += wide_ + px(gap)
        return y + px(high)

    def _small_kinds(self, sheet, width):
        """Three beside each other, their names in two lines where one is too long."""
        px, gap, high = sheet.px, sheet.px(5), sheet.px(37)
        wide, disc = (width - 2 * gap) / 3, px(28)
        room = wide - disc - px(15)
        for points in (10, 9, 8, 7):               # one size for all six
            font = self.owner.font(points, "bold")
            texts = {kind: wrap_lines(sheet, font, self.name(CATEGORY_NAMES[kind]), room) for kind in logic.CATEGORIES}
            if all(len(lines) < 3 and measure(sheet, font, line) <= room for lines in texts.values() for line in lines):
                break
        if any(len(lines) > 1 for lines in texts.values()):
            high = max(high, round(1.95 * linespace(sheet, font) + px(6)))
        for place, (kind, lines) in enumerate(texts.items()):
            self._category(sheet, kind, place % 3 * (wide + gap), place // 3 * (high + gap), wide, high, font, lines, disc)
        y, half, low = 2 * (high + gap), (width - gap) / 2, px(30)
        for place, way in enumerate(self.ways()):
            self._way(sheet, way, place * (half + gap), y, half, low, self.owner.font(10, "bold"))
        return y + low + px(7)

    def _category(self, sheet, kind, x, y, wide, high, font, lines, art):
        px, colors, tag = sheet.px, self.owner.palette, f"kind:{kind}"
        chosen = kind == logic.category(self.search)
        fill = colors.tones["selected"][0] if chosen else mix_color(sheet.ground, colors.text, .075)
        sheet.paint.box(x, y, x + wide, y + high, high / 2, fill, tags=(tag,))
        left = x + (high - art) / 2 + px(3)
        sheet.art(self.category_art(kind), left + art / 2, y + high / 2, art, tags=(tag,))
        sheet.said.append(" ".join(lines))
        step = linespace(sheet, font) * .95
        for number, line in enumerate(lines):
            sheet.create_text(round(left + art + px(8 if self.large else 4)),
                              round(y + high / 2 + (number - (len(lines) - 1) / 2) * step), text=line, anchor="w", font=font,
                              fill=colors.text, tags=(tag,))
        sheet.click(tag, partial(self.go, kind))

    def _way(self, sheet, way, x, y, wide, high, font, pad=None):
        """A pill with sign and words, the words in its middle where no pad is given."""
        (tag, text, sign, opened, command), px, colors = way, sheet.px, self.owner.palette
        fill = colors.tones["selected"][0] if opened else mix_color(sheet.ground, colors.text, .075)
        sheet.paint.box(x, y, x + wide, y + high, high / 2, fill, tags=(tag,))
        size = px(17)
        left = x + (pad if pad is not None else (wide - size - px(6) - measure(sheet, font, text)) / 2)
        sheet.paint.image(sign_icon(sheet, sign, size, colors.text), left + size / 2, y + high / 2, tags=(tag,))
        sheet.said.append(text)
        sheet.create_text(round(left + size + px(6)), round(y + high / 2), text=text, anchor="w", font=font, fill=colors.text,
                          tags=(tag,))
        sheet.click(tag, command)

    def templates(self, sheet, width, y=0):
        """The finished searches to begin with; a click puts one into the sentence."""
        px, colors = sheet.px, self.owner.palette
        count, wide, gap = self.columns(sheet, width, 280 if self.large else 230)
        two_lines = round(2 * linespace(sheet, self.owner.font(self.size["name"], "bold")) + px(8))
        high, art = max(px(56 if self.large else 48), two_lines), px(40 if self.large else 30)
        ready = logic.ready(self.owner.language)
        if count > 1 and any(self.lettering(sheet, text, wide - px(28) - art, self.size["name"], 8)[1][-1].endswith("…")
                             for _key, text, _search in ready):
            count, wide = 1, width  # a long word in large writing takes the whole line
        for place, (key, text, search) in enumerate(ready):
            x, top, tag = place % count * (wide + gap), y + place // count * (high + gap), f"ready:{key}"
            fill = colors.tones["selected"][0] if search == self.search else mix_color(sheet.ground, colors.text, .05)
            sheet.paint.box(x, top, x + wide, top + high, px(13), fill, tags=(tag,))
            sheet.art(self.type_art(search, 1)[0], x + px(10) + art / 2, top + high / 2, art, tags=(tag,))
            left = x + px(18) + art
            sheet.said.append(text)
            font, lines = self.lettering(sheet, text, x + wide - px(10) - left, self.size["name"], 8)
            for number, line in enumerate(lines):
                sheet.create_text(round(left), round(top + high / 2 + (number - (len(lines) - 1) / 2) * linespace(sheet, font) * .92),
                                  text=line, anchor="w", font=font, fill=colors.text, tags=(tag,))
            sheet.click(tag, partial(self.load, search))
        return y + -(-len(logic.ready("en")) // count) * (high + gap) - gap

    # A modifier of the sentence

    def value(self, sheet, width, y, index):
        """The values of a wish, the line as the game writes it, and the ways out."""
        px, colors = sheet.px, self.owner.palette
        wish = next((wish for wish in self.search["want"] if wish["mod"] == index), None)
        steps = [step for step in logic.steps(self.search, index) if step > 1] if wish else []
        own = bool(wish) and (wish.get("max") is not None or wish["min"] not in (0, *steps))
        if wish and logic.mod(index).get("w"):     # a value can be typed even where there is nothing to choose from
            y = self.label(sheet, 0, y, self.say("Wie viel?", "How much?"))
            least, high = self.size["value"]
            count = max(1, int((width + px(8)) // (px(least) + px(8))))
            high = px(high)
            for place, step in enumerate([0, *steps, None]):
                x, top = place % count * (px(least) + px(8)), y + place // count * (high + px(8))
                ident, chosen = "own" if step is None else f"least{step}", own if step is None else wish["min"] == step and not own
                text = (f"{step}{self.unit(index)}" if step else self.say("egal", "any") if step == 0 else
                        self.value_of(wish) if own else self.say("eigener", "other"))
                sheet.paint.box(x, top, x + px(least), top + high, px(11),
                                colors.tones["selected"][0] if chosen else mix_color(sheet.ground, colors.text, .06),
                                tags=(ident,))
                if step is None:
                    sheet.tips[ident] = "", self.typing_help()
                    sheet.click(ident, partial(self.type_value, "own"))
                    if self.typing == (self.part, "own"):
                        self.number_field(sheet, x + px(least) / 2, top + high / 2, px(least) - px(12), high * .7,
                                          wish["min"], wish.get("max"), logic.MOST, partial(logic.limit_wish, self.search, index))
                        continue
                sheet.said.append(text)
                font = next((self.owner.font(points, "bold") for points in range(self.size["name"] + 1, 7, -1)
                             if measure(sheet, self.owner.font(points, "bold"), text) <= px(least) - px(8)),
                            self.owner.font(7, "bold"))
                sheet.create_text(round(x + px(least) / 2), round(top + high / 2), text=text, fill=colors.text, font=font,
                                  tags=(ident,))
                if step is not None:
                    sheet.click(ident, partial(self.do, logic.limit_wish, index, step))
            y += -(-(len(steps) + 2) // count) * (high + px(8)) + px(8)
        y = self.label(sheet, 0, y, self.say("So steht es im Spiel", "How the game writes it"))
        font, line = self.owner.font(self.size["name"]), self.game_line(index, wish["min"] if wish else 0)
        sheet.said.append(line)
        lines = wrap_lines(sheet, font, line, width - px(28))
        step = round(linespace(sheet, font) * 1.15)
        wide = max(measure(sheet, font, each) for each in lines) + px(28)
        bottom = y + step * len(lines) + px(18)
        sheet.paint.box(0, y, wide, bottom, px(11), STASH_GROUND)
        for number, each in enumerate(lines):
            sheet.create_text(px(14), round(y + px(9) + step * (number + .5)), text=each, anchor="w", font=font, fill=MOD_INK)
        return sheet.chips(0, width, bottom + px(14), [
            {"text": self.say("Lieber ohne", "Rather without") if wish else self.say("Lieber mit", "Rather with"),
             "sign": "close" if wish else "check", "command": partial(self.turn, index)},
            {"text": self.say("Weg damit", "Take it out"), "sign": "trash", "command": partial(self.do, logic.drop, index)},
        ], size=self.size["name"], height=40 if self.large else 32)

    # Properties

    def props(self, sheet, width, y):
        """Rarity, item level and the like as rows with their choice at the right."""
        search, area = self.search, self.search["area"]
        rows = [(self.say("Seltenheit", "Rarity", "Rarity"), self._rarity)]
        rows += [(self.name(BOUND_NAMES[area, key][0]), partial(self._stepper, key)) for key in logic.BOUNDS[area]]
        if logic.armoured(search):
            rows.append((self.say("Verteidigung", "Defence", "Defence"), self._defence))
        any_word, no, yes = self.say("egal", "any"), self.say("nein", "no"), self.say("ja", "yes")
        rows.append((self.say("Verderbt", "Corrupted", "Corrupted"), partial(self._segment, "corrupted", (
            ("", any_word), ("no", no), ("yes", yes)))))
        if area == "way":
            rows.append((self.say("Im Delirium", "Delirious", "Delirious"), partial(self._segment, "delirious", (
                (False, any_word), (True, yes)))))
        rows.append((self.say("Eigener Suchtext", "Own search text"), self._own_text))
        px, colors = sheet.px, self.owner.palette
        count, wide, gap = self.columns(sheet, width, 380 if self.large else 290)
        high, font = px(self.size["row"] + (8 if self.large else 5)), self.owner.font(self.size["name"])
        for place, (text, choice) in enumerate(rows):
            x, top = place % count * (wide + gap), y + place // count * (high + gap)
            fill = mix_color(sheet.ground, colors.text, .05)
            sheet.paint.box(x, top, x + wide, top + high, px(13), fill)
            left = choice(sheet, x + wide - px(8), top + high / 2, high - px(12))
            sheet.said.append(text)
            room = left - x - px(22)
            letters = next((self.owner.font(self.size["name"] - less) for less in (0, 1, 2)
                            if measure(sheet, self.owner.font(self.size["name"] - less), text) <= room), font)
            sheet.create_text(round(x + px(14)), round(top + high / 2), text=fit(sheet, letters, text, room), anchor="w",
                              font=letters, fill=colors.text)
        return y + -(-len(rows) // count) * (high + gap) - gap

    def _track(self, sheet, right, middle, high, choices):
        """Choices side by side in a round track, right-aligned: (tag, text, chosen, ink, command); returns its left edge."""
        px, colors = sheet.px, self.owner.palette
        font = self.owner.font(self.size["label"] if self.large else 9, "bold")
        widths = [measure(sheet, font, text) + px(24 if self.large else 16) for _tag, text, *_ in choices]
        left = right - sum(widths) - px(6)
        rail = mix_color(sheet.ground, "#000000", .3)
        sheet.paint.box(left, middle - high / 2, right, middle + high / 2, high / 2, rail)
        x = left + px(3)
        for (tag, text, chosen, ink, command), wide in zip(choices, widths):
            # The whole cell takes the click, not its letters alone; one that is not chosen looks like the track.
            sheet.paint.box(x, middle - high / 2 + px(3), x + wide, middle + high / 2 - px(3), high / 2 - px(3),
                            colors.tones["selected"][0] if chosen else rail, tags=(tag,))
            sheet.said.append(text)
            sheet.create_text(round(x + wide / 2), round(middle), text=text, font=font, tags=(tag,),
                              fill=ink or (colors.text if chosen else colors.muted))
            sheet.click(tag, command)
            x += wide
        return left

    def _rarity(self, sheet, right, middle, high):
        keys = {"relic": ("Magic",), "flask": ("Normal", "Magic")}.get(logic.category(self.search), ("Normal", "Magic", "Rare"))
        return self._track(sheet, right, middle, high, [
            (f"rarity:{key}", self.name(RARITY_NAMES[key]), key in self.search["rarity"], RARITY_INK[key],
             partial(self.flip, "rarity", key)) for key in keys])

    def _defence(self, sheet, right, middle, high):
        short = {"EnergyShield": self.say("Energie", "ES", "ES"), "Evasion": self.say("Ausweichen", "Evasion", "Evasion")}
        return self._track(sheet, right, middle, high, [
            (f"defence:{key}", short.get(key) or self.name(row), key in self.search["defence"], "",
             partial(self.flip, "defence", key)) for key, row in DEFENCE_NAMES.items()])

    def _segment(self, key, choices, sheet, right, middle, high):
        return self._track(sheet, right, middle, high, [
            (f"{key}:{value}", text, self.search[key] == value, "", partial(self.put, key, value)) for value, text in choices])

    def _stepper(self, key, sheet, right, middle, high):
        """− value +; a click on the number lets one type, one on "from" turns it into "up to"."""
        px, colors, down = sheet.px, self.owner.palette, self.downwards(key)
        least, most = self.search["bounds"].get(key, 0), self.search["most"].get(key)
        value, asked = (most or 0) if down else least, bool(least) or most is not None
        (steps, *_parts, cap), unit = logic.BOUNDS[self.search["area"]][key], BOUND_NAMES[self.search["area"], key][1]
        wide, rail = px(158 if self.large else 122), mix_color(sheet.ground, "#000000", .3)
        left = right - wide
        sheet.paint.box(left, middle - high / 2, right, middle + high / 2, high / 2, rail)
        size = px(self.size["name"] * 1.3)
        top = steps[-1] if down or most is None else min(most, steps[-1])
        for tag, sign, x, way, usable in ((f"less:{key}", "minus", left + high / 2, -1, asked),
                                          (f"more:{key}", "plus", right - high / 2, 1, value < top)):
            sheet.paint.disc(x, middle, high - px(6), rail, over=rail, tags=(tag,))
            sheet.paint.image(sign_icon(sheet, sign, size, colors.text if usable else colors.disabled), x, middle, tags=(tag,))
            if usable:
                sheet.click(tag, partial(self.step, key, way))
        if self.typing == (self.part, key):
            self.number_field(sheet, (left + right) / 2, middle, wide - 2 * high, high * .72, least, most, cap,
                              partial(self.limit, key))
            return left
        word, number = self.span(least, most, unit) if asked else ("", self.say("egal", "any"))
        text = f"{word} {number}".strip()
        font = self.owner.font(self.size["label"] if self.large else 9, "bold" if asked else "normal")
        x = (left + right - measure(sheet, font, text)) / 2
        sheet.said.append(text)
        for tag, part in ((f"way:{key}", word and word + " "), (f"number:{key}", number)):
            if part:
                sheet.create_text(round(x), round(middle), text=part, tags=(tag,), anchor="w", font=font,
                                  fill=GOOD if asked else colors.muted)
                x += measure(sheet, font, part)
        sheet.click(f"number:{key}", partial(self.type_value, key))
        sheet.tips[f"number:{key}"] = "", self.typing_help()
        if word:
            sheet.click(f"way:{key}", partial(self.flip_bound, key))
            sheet.tips[f"way:{key}"] = "", self.say("Wechselt zwischen „ab“ und „bis“",
                                                    "Switches between “from” and “up to”")
        return left

    # A value one types

    def typing_help(self):
        return self.say("Anklicken und tippen: 25, 20-30 oder -30", "Click and type: 25, 20-30 or -30")

    def type_value(self, key):
        self.typed_over()
        self.typing = self.part, key
        self.draw("picker")
        if self.number is not None:
            self.number.focus_set()
            self.number.select_range(0, "end")

    def typed_over(self):
        """The field of a value goes; the value stays."""
        field, self.number, self.typing = self.number, None, None
        if field is not None and field.winfo_exists():
            field.destroy()

    def number_field(self, sheet, x, y, wide, high, least, most, cap, change):
        """The field over the place of a value; what one types counts at once."""
        colors = self.owner.palette
        if self.number is None or not self.number.winfo_exists() or self.number.master is not sheet:
            entry = self.number = self.owner.entry_type(
                sheet, width=1, bd=0, highlightthickness=0, relief="flat", bg=STASH_GROUND, fg=colors.text, justify="center",
                insertbackground=colors.text, selectbackground=colors.tones["selected"][0], selectforeground=colors.text,
                font=self.owner.font(self.size["label"] if self.large else 9, "bold"))
            entry.insert(0, "" if not least and most is None else f"{least or ''}-{most}" if most is not None else str(least))

            def typed(_event):
                if self.number is entry:
                    change(*logic.read_range(entry.get(), cap))
                    self.state.changed(but=("picker",))

            def done(_event):
                if self.number is entry:
                    self.typed_over()
                    self.draw("picker")
                return "break"
            entry.bind("<KeyRelease>", typed)
            for sequence in ("<Return>", "<KP_Enter>", "<Escape>", "<FocusOut>"):
                entry.bind(sequence, done)
        sheet.create_window(round(x), round(y), window=self.number, anchor="center", width=round(wide), height=round(high))

    def _own_text(self, sheet, right, middle, high):
        """A field for whoever writes search texts by hand; it stands on the drawing and stays while one types."""
        px, colors = sheet.px, self.owner.palette
        wide, fill = px(200 if self.large else 134), mix_color(sheet.ground, "#000000", .3)
        sheet.paint.box(right - wide, middle - high / 2, right, middle + high / 2, high / 2, fill)
        if self.entry is None or not self.entry.winfo_exists() or self.entry.master is not sheet:
            entry = self.entry = self.owner.entry_type(sheet, width=1, bd=0, highlightthickness=0, relief="flat", bg=fill,
                                                       fg=colors.text, insertbackground=colors.text,
                                                       selectbackground=colors.tones["selected"][0],
                                                       selectforeground=colors.text, font=(MONO, 10 if self.large else 9))
            entry.insert(0, self.search["own"])
            entry.bind("<KeyRelease>", lambda _event: self.wrote(entry.get()))
        elif self.entry.get().strip() != self.search["own"].strip():
            self.entry.delete(0, "end")
            self.entry.insert(0, self.search["own"])
        sheet.create_window(round(right - wide + px(14)), round(middle), window=self.entry, anchor="w",
                            width=round(wide - px(28)), height=round(high * .72))
        return right - wide

    def wrote(self, text):
        text = text[:LIMIT]
        if text != self.search["own"]:
            self.search["own"] = text
            self.state.changed(but=("picker",))

    # Finished and own searches

    def library(self, sheet, width, y):
        px, own = sheet.px, self.state.own()
        if own:
            y = self.label(sheet, 0, y, self.say("Meine Suchen", "My searches"))
            y = self.shelf(sheet, width, y, [(f"own{place}", name, search, partial(self.forget, place))
                                             for place, (name, search) in enumerate(own)]) + px(14)
        y = self.label(sheet, 0, y, self.say("Fertige Suchen", "Finished searches"))
        y = self.shelf(sheet, width, y, [(key, name, search, None)
                                         for key, name, search in logic.ready(self.owner.language)])
        return sheet.chips(0, width, y + px(14), [
            {"text": self.say("Aus Datei laden", "Load from a file"), "sign": "import", "command": self.load_file},
            {"text": self.say("Als Datei sichern", "Save as a file"), "sign": "save", "command": self.save_file},
            {"text": self.say("Web-Ansicht", "Web view"), "sign": "globe", "command": self.open_web},
        ], size=self.size["label"], height=36 if self.large else 28)

    def shelf(self, sheet, width, y, rows):
        """Searches as rows: the picture of what they look for, their name, and the way to copy them at once."""
        px, colors = sheet.px, self.owner.palette
        count, wide, gap = self.columns(sheet, width, 340 if self.large else 290)
        high = px(self.size["row"] + (10 if self.large else 7))
        font = self.owner.font(self.size["name"], "bold")
        for place, (key, name, search, forget) in enumerate(rows):
            x, top = place % count * (wide + gap), y + place // count * (high + gap)
            ident, middle, fill = f"take:{key}", top + high / 2, mix_color(sheet.ground, colors.text, .05)
            if search == self.search:
                fill = colors.tones["selected"][0]
            sheet.paint.box(x, top, x + wide, top + high, px(13), fill, tags=(ident,))
            refs, size = self.type_art(search), high * .72
            lap = size * .34
            left = x + px(10)
            for number, ref in enumerate(refs):
                sheet.art(ref, left + size / 2 + number * lap, middle, size, tags=(ident,))
            left += size + 2 * lap + px(8)
            right, disc = x + wide - px(8), high * .68
            ways = [("copy", "copy", partial(self.copy, search), self.say("Gleich kopieren", "Copy at once"))]
            if forget:
                ways.append(("forget", "trash", forget, self.say("Vergessen", "Forget")))
            for tag, sign, command, tip in ways:
                tag = f"{tag}:{key}"
                sheet.paint.disc(right - disc / 2, middle, disc, mix_color(fill, colors.text, .06), over=fill, tags=(tag,))
                sheet.paint.image(sign_icon(sheet, sign, round(disc * .5), colors.text), right - disc / 2, middle, tags=(tag,))
                sheet.click(tag, command)
                sheet.tips[tag] = "", tip
                right -= disc + px(5)
            sheet.said.append(name)
            step, lines = linespace(sheet, font), wrap_lines(sheet, font, name, right - left)
            if len(lines) > 2:
                lines = [lines[0], fit(sheet, font, " ".join(lines[1:]), right - left)]
                sheet.tips[ident] = "", name
            for number, line in enumerate(lines):
                sheet.create_text(round(left), round(middle + (number - (len(lines) - 1) / 2) * step), text=line, anchor="w",
                                  font=font, fill=colors.text, tags=(ident,))
            sheet.click(ident, partial(self.load, search))
        return y + -(-len(rows) // count) * (high + gap) - gap

    # What the search finds, and its text ----------------------------------------------------------------------------

    def stash(self, sheet, width):
        """Example items as in a stash: what the text lights up is bright, the rest dark."""
        px, colors, client = sheet.px, self.owner.palette, self.state.client
        items, found = logic.stash(self.search), logic.finder(self.search, client)
        bright = [found(item) for item in items]
        hits = sum(bright)
        text = (self.say(f"Findet {hits} von {len(items)} Items", f"Finds {hits} of {len(items)} items") if hits else
                self.say("Findet hier nichts", "Finds nothing here") if logic.possible(self.search) else self.never())
        y = sheet.words(0, 0, text, 13, "bold", width=width - px(30))
        sheet.info(width - px(10), y / 2, sheet.ground, tip=(self.say("Beispiel-Items", "Example items"), self.say(
            "Hell ist, was dein Suchtext in der Truhe oder beim Händler findet.",
            "Bright is what your search text finds in the stash or at a vendor.",
            "Hell ist, was dein Suchtext im Stash oder beim Vendor findet.")))
        y += px(10)
        edge, gap = px(10), px(8)
        cell = (width - 2 * edge - 3 * gap) / 4
        rows = -(-len(items) // 4)
        bottom = y + 2 * edge + rows * cell + (rows - 1) * gap
        sheet.paint.box(0, y, width, bottom, px(14), STASH_GROUND)
        dark = mix_color(STASH_GROUND, colors.text, .05)
        for place, (item, lit) in enumerate(zip(items, bright)):
            x, top = edge + place % 4 * (cell + gap), y + edge + place // 4 * (cell + gap)
            ident, ink = f"item{place}", RARITY_INK[item["r"]]
            fill = mix_color(mix_color(STASH_GROUND, colors.text, .1), ink, .11) if lit else dark
            sheet.paint.box(x, top, x + cell, top + cell, px(11), fill, over=STASH_GROUND, tags=(ident,))
            ref = item_art_ref(item["p"], item["p"]) if "p" in item else self.kind_art(logic.item_type(item["y"]))
            if ref:
                sheet.paint.image(build_icon(sheet, ref, round(cell * .8), shade=1.0 if lit else .24, limit=ART_LIMIT),
                                  x + cell / 2, top + cell / 2, tags=(ident,))
            if item.get("tier"):
                sheet.create_text(round(x + cell - px(7)), round(top + cell - px(5)), text=f"T{item['tier']}", anchor="se",
                                  font=self.owner.font(9, "bold"), fill=colors.text if lit else colors.disabled, tags=(ident,))
            sheet.tips[ident] = "", "", {"item": logic.item_card(item, client),
                                         "marks": logic.item_marks(self.search, item, client)}
        return bottom

    def never(self):
        """Why no item at all can have what the search asks for."""
        search = self.search
        if search["bounds"].get("sockets") and search["types"] and logic.SOCKETLESS.issuperset(search["types"]):
            return self.say("Diese Items haben keine Fassungen", "These items have no sockets",
                            "Diese Items haben keine Sockets")
        if search["rarity"] == ["Normal"]:
            return self.say("Normale Items haben keine Mods", "Normal items have no modifiers")
        return self.say("Kein Item kann das alles haben. Klick auf ein „und“, dann reicht eins davon.",
                        "No item can have all of this. Click an “and”, then one of them is enough.")

    def foot(self, sheet, width):
        return (self._wide_foot if self.large else self._small_foot)(sheet, width)

    def _text_pill(self, sheet, x0, x1, y, high, text):
        """The search text itself, cut at the end; the whole of it behind the pointer."""
        px, colors = sheet.px, self.owner.palette
        font = (MONO, 11 if self.large else 9)
        sheet.paint.box(x0, y, x1, y + high, high / 2, colors.field, tags=("text",))
        shown = text or self.say("noch leer", "still empty")
        sheet.said.append(shown)
        pad = px(20 if self.large else 14)
        sheet.create_text(round(x0 + pad), round(y + high / 2), anchor="w", tags=("text",), font=font,
                          text=fit(sheet, font, shown, x1 - x0 - 2 * pad), fill=colors.text if text else colors.muted)
        if text:
            sheet.tips["text"] = self.say("Suchtext fürs Spiel", "Search text for the game"), text

    def _length(self, sheet, x0, x1, middle, text):
        """How much of the game's 250 characters the text takes."""
        px, colors, over = sheet.px, self.owner.palette, len(text) > LIMIT
        words = f"{len(text)} / {LIMIT}"
        sheet.said.append(words)
        font = self.owner.font(self.size["label"] if self.large else 9, "bold" if over else "normal")
        sheet.create_text(round((x0 + x1) / 2), round(middle - px(7)), text=words, font=font, tags=("length",),
                          fill=BAD if over else colors.muted)
        thick, y = px(5), middle + px(9)
        sheet.paint.box(x0, y - thick / 2, x1, y + thick / 2, thick / 2, mix_color(sheet.ground, colors.text, .12),
                        tags=("length",))
        if text:
            end = x0 + max(thick, (x1 - x0) * min(1, len(text) / LIMIT))
            sheet.paint.box(x0, y - thick / 2, end, y + thick / 2, thick / 2, BAD if over else "#8ba6c6", tags=("length",))
        sheet.tips["length"] = "", self.say(f"Das Suchfeld im Spiel nimmt höchstens {LIMIT} Zeichen.",
                                            f"The game's search field takes at most {LIMIT} characters.")

    def _copy_button(self, sheet, x0, x1, y, high, text):
        px, colors, usable = sheet.px, self.owner.palette, bool(text) and len(text) <= LIMIT
        done = self.copied is not None and usable
        words = self.say("Kopiert", "Copied") if done else self.say("Kopieren", "Copy")
        fill, ink = (SAND, SAND_TEXT) if usable else (mix_color(sheet.ground, colors.text, .07), colors.disabled)
        font = self.owner.font(self.size["button"], "bold")
        sheet.paint.box(x0, y, x1, y + high, high / 2, fill, tags=("copy",))
        sheet.said.append(words)
        size = px(self.size["button"] * 1.4)
        left = (x0 + x1 - measure(sheet, font, words) - size - px(9)) / 2
        sheet.paint.image(sign_icon(sheet, "check" if done else "copy", size, ink), left + size / 2, y + high / 2,
                          tags=("copy",))
        sheet.create_text(round(left + size + px(9)), round(y + high / 2), text=words, anchor="w", font=font, fill=ink,
                          tags=("copy",))
        if usable:
            sheet.click("copy", self.copy)

    def _keys(self, sheet, right, middle):
        """Where the text goes in the game, right-aligned; returns the left edge."""
        px, colors, strong = sheet.px, self.owner.palette, self.copied is not None
        ctrl = self.say("Strg", "Ctrl")
        font, x = self.owner.font(self.size["label"] - (0 if self.large else 1), "bold"), right
        plain = self.owner.font(self.size["label"] - (0 if self.large else 1))
        parts = [(self.say("im Spiel", "in game"), 0), (ctrl, 1), ("F", 1), (self.say("dann", "then"), 0), (ctrl, 1), ("V", 1)]
        for text, key in reversed(parts):
            wide = measure(sheet, font if key else plain, text) + (px(16 if self.large else 12) if key else 0)
            if key:
                tall = px(26 if self.large else 22)
                sheet.paint.box(x - wide, middle - tall / 2, x, middle + tall / 2, px(7), mix_color(sheet.ground, colors.text, .12))
            sheet.said.append(text)
            sheet.create_text(round(x - wide / 2), round(middle), text=text, font=font if key else plain,
                              fill=colors.text if key or strong else colors.muted)
            x -= wide + px(6)
        return x + px(6)

    def _keep_button(self, sheet, x0, y, high, *, words):
        """The bookmark; returns its right edge."""
        px, colors, kept = sheet.px, self.owner.palette, self.kept() is not None
        usable = kept or not logic.is_empty(self.search)
        fill = GOOD_FILL if kept else mix_color(sheet.ground, colors.text, .075)
        ink = GOOD if kept else colors.text if usable else colors.disabled
        text = (self.say("Gemerkt", "Kept") if kept else self.say("Merken", "Keep")) if words else ""
        font, size = self.owner.font(self.size["name"], "bold"), px(self.size["name"] * 1.6)
        wide = high if not text else px(24) + size + px(8) + measure(sheet, font, text) + px(20)
        sheet.paint.box(x0, y, x0 + wide, y + high, high / 2, fill, tags=("keep",))
        left = x0 + (px(24) if text else (wide - size) / 2)
        sheet.paint.image(sign_icon(sheet, "check" if kept else "keep", size, ink), left + size / 2, y + high / 2, tags=("keep",))
        if text:
            sheet.said.append(text)
            sheet.create_text(round(left + size + px(8)), round(y + high / 2), text=text, anchor="w", font=font, fill=ink,
                              tags=("keep",))
        if usable:
            sheet.click("keep", self.toggle_kept)
        sheet.tips["keep"] = "", (self.say("Aus „Meine Suchen“ nehmen", "Take it out of “My searches”") if kept else
                                  self.say("Bei „Meine Suchen“ merken", "Keep it in “My searches”"))
        return x0 + wide

    def _too_long(self, text):
        """A way to a shorter text, or None."""
        if len(text) <= LIMIT or logic.shorter(self.search, self.state.client) is None:
            return None
        return self.say("Zu lang: Werte runden", "Too long: round the values")

    def _wide_foot(self, sheet, width):
        px, text = sheet.px, self.result()
        high = px(self.size["foot"])
        middle, copy = high / 2, px(190)
        self._copy_button(sheet, width - copy, width, 0, high, text)
        x = width - copy - px(16)
        if long := self._too_long(text):
            wide = sheet.chip_size({"text": long}, 11)
            sheet.chip(x - wide, middle, long, tone="bad", command=self.shorten, height=38)
            x -= wide
        else:
            x = self._keys(sheet, x, middle)
        kept = (self.say("Gemerkt", "Kept"), self.say("Merken", "Keep"))
        wide = px(52) + px(self.size["name"] * 1.6) + max(
            measure(sheet, self.owner.font(self.size["name"], "bold"), word) for word in kept)
        self._keep_button(sheet, x - px(16) - wide, 0, high, words=True)
        x -= px(16) + wide + px(16) + px(92)
        self._length(sheet, x, x + px(92), middle, text)
        self._text_pill(sheet, 0, x - px(16), 0, high, text)
        return high

    def _small_foot(self, sheet, width):
        px, text = sheet.px, self.result()
        high, gap, count = px(32), px(7), px(66)
        y = px(6)
        if self.copied is not None:
            self._keys(sheet, width - count - px(14), y + high / 2)
        elif long := self._too_long(text):
            sheet.chip(0, y + high / 2, long, tone="bad", command=self.shorten, height=32, size=10)
        else:
            self._text_pill(sheet, 0, width - count - px(10), y, high, text)
        self._length(sheet, width - count, width, y + high / 2, text)
        y += high + gap
        high = px(self.size["foot"])
        right = self._keep_button(sheet, 0, y, high, words=False)
        self._copy_button(sheet, right + px(8), width, y, high, text)
        return y + high + px(4)
