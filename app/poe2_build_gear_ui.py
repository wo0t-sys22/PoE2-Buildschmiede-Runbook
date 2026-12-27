"""Gear & Crafting of a build phase in three parts (Fabi, 18.12.2026, Doku/Entwurf-Gear-Crafting): what is new in this
phase against the one before, the next upgrade with its way into the crafting workbench (the app's or the website's), and
the gear as rounded tiles in the order of the in-game equipment screen, lower than its slots are wide."""

from dataclasses import dataclass
from types import SimpleNamespace
import tkinter as tk
from urllib.parse import urlencode
import webbrowser

from poe2_build_art import build_icon, item_art_ref
from poe2_build_editorial import localized_text
from poe2_build_items import item_rarity, rarity_color
from poe2_build_loadout import CHARM_SLOTS, resolve_asset, slot_label, stage_loadout
from poe2_build_loadout_ui import GEAR_EXAMPLES, GEAR_SILHOUETTES, _fit_caption, _gear_record, _item_caption, \
    _render_item_details, _wrapping
from poe2_farm_steps import whole_words
from poe2_language import display_label
from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import card_color, mix_color
from poe2_round_art import RoundPill, arrow_disc, disc_icon, draw_box, fold_disc, pill_image


# The doll in grid units (row, column, rows, columns): six columns over the width, rows ROW_UNIT points high.
DOLL = {"main": (0, 0, 3, 2), "helm": (0, 2, 2, 2), "off": (0, 4, 3, 2), "body": (2, 2, 3, 2),
        "gloves": (3, 0, 2, 2), "boots": (3, 4, 2, 2)}
DOLL_ROWS = 5
JEWELLERY = ("ring1", "amulet", "belt", "ring2")
FLASKS = {"life": ("flask1", "lifeFlask"), "mana": ("flask2", "manaFlask")}
ROW_UNIT = 36  # points: tiles a little lower than in the draft's inventory (A), larger than its round tiles (B)
SMALL_ROW = 50  # points: the row of jewellery and the row of flasks and charms
GAP = 6  # points between tiles
TEXT = {
    "news": ("Neu in dieser Phase", "Neu in dieser Phase", "New in this phase"),
    "copy": ("Suche kopieren", "Suche kopieren", "Copy search"),
    "copy_part": ("Suche {index}/{count} kopieren", "Suche {index}/{count} kopieren", "Copy search {index}/{count}"),
    "copied_part": ("Suche {index} von {count} kopiert. Im Spiel mit Strg+F einfügen.",
                    "Suche {index} von {count} kopiert. Im Spiel mit Strg+F einfügen.",
                    "Search {index} of {count} copied. Paste it in game with Ctrl+F."),
    "search": ("Suche fürs Spiel", "Suche fürs Spiel", "Search for the game"),
    "search_hint": ("Kopiert die Namen der neuen Basen auf {client}, in der Sprache deines Spiels. Beim Händler oder im "
                    "Lager Strg+F drücken und einfügen: Passende Items leuchten auf.",
                    "Kopiert die Namen der neuen Basen auf {client}, in der Sprache deines Spiels. Beim Händler oder im "
                    "Lager Strg+F drücken und einfügen: Passende Items leuchten auf.",
                    "Copies the names of the new bases in {client}, your game's language. At a vendor or in your stash "
                    "press Ctrl+F and paste: matching items light up."),
    "search_parts": ("Das Suchfeld im Spiel nimmt {limit} Zeichen. Darum sind es {count} Suchen: Jeder Klick kopiert die "
                     "nächste.",
                     "Das Suchfeld im Spiel nimmt {limit} Zeichen. Darum sind es {count} Suchen: Jeder Klick kopiert die "
                     "nächste.",
                     "The game's search field takes {limit} characters, so there are {count} searches: each click copies "
                     "the next one."),
    "places": ("{count} Plätze", "{count} Plätze", "{count} slots"),
    "place": ("1 Platz", "1 Platz", "1 slot"),
    "replaces": ("ersetzt {name}", "ersetzt {name}", "replaces {name}"),
    "fresh": ("neu dazu", "neu dazu", "added"),
    "upgrade": ("Nächstes Upgrade", "Nächstes Upgrade", "Next upgrade"),
    "of": ("{index} von {count}", "{index} von {count}", "{index} of {count}"),
    "since": ("{name} trägst du seit Level {level}.", "{name} trägst du seit Level {level}.",
              "You have worn {name} since level {level}."),
    "guide_upgrade": ("Der Guide empfiehlt hier ein Upgrade.", "Der Guide empfiehlt hier ein Upgrade.",
                      "The guide recommends an upgrade here."),
    "chance": ("Eine {orb} trifft {mod} etwa in 1 von {odds} Fällen (Werkbank, Gewichte von PoE2DB).",
               "Ein {orb} trifft {mod} etwa in 1 von {odds} Fällen (Werkbank, Gewichte von PoE2DB).",
               "An {orb} rolls {mod} about once in {odds} tries (workbench, weights from PoE2DB)."),
    "try": ("In der Werkbank ausprobieren", "In der Werkbank ausprobieren", "Try it in the workbench"),
    "web": ("Web", "Web", "Web"),
    "craft": ("In der Werkbank craften", "In der Werkbank craften", "Craft in the workbench"),
    "gear": ("Deine Ausrüstung", "Deine Ausrüstung", "Your gear"),
    "tap": ("Platz antippen für Details", "Platz antippen für Details", "Click a slot for details"),
    "watch": ("Darauf achten", "Darauf achten", "Look for"),
    "free": ("noch frei", "noch frei", "still free"),
    "free_hint": ("Nimm, was dropt, und achte auf diese Werte.", "Nimm, was dropt, und achte auf diese Werte.",
                  "Take what drops and look for these values."),
    "empty": ("In dieser Phase leer", "In dieser Phase leer", "Empty in this phase"),
    "values": ("Item-Werte", "Item-Werte", "Item values"),
    "from_level": ("ab Level {level}", "ab Level {level}", "from level {level}"),
}


def say(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def _stem(stage_id):
    """A phase's line of variants: its ID without digits ("dark-magus-l36-bone-cage" → "dark-magus-l-bone-cage")."""
    return "".join(character for character in stage_id if not character.isdigit())


def previous_stage(build, stage):
    """The phase this one follows: the highest below its level in its own line of variants, else in the guide."""
    lower = [row for row in build.get("stages", ()) if row["min_level"] < stage["min_level"] and row is not stage]
    same = [row for row in lower if _stem(row["id"]) == _stem(stage["id"])]
    return max(same or lower, key=lambda row: row["min_level"], default=None)


def _identity(stage, slot):
    gear = (stage.get("plannerGear") or {}).get(slot.slot) or {}
    if gear.get("base"):
        return gear["base"]
    return (slot.item.id or slot.item.name) if slot.item else slot.base or slot.goal


def _items(stage, language):
    return {slot.slot: slot for slot in stage_loadout(stage, language).items if _item_caption(slot)}


def phase_news(build, stage, language, items_of=_items):
    """The slots whose item this phase changes: (slot, the item before or None, the item now). The first phase of a
    guide has none, since every item would be new. items_of: how a phase's items are read (upgrades)."""
    before = previous_stage(build, stage)
    if before is None:
        return []
    old, now = items_of(before, language), items_of(stage, language)
    return [(key, old.get(key), slot) for key, slot in now.items()
            if old.get(key) is None or _identity(before, old[key]) != _identity(stage, slot)]


def news_bases(stage, news, client):
    """The names of the bases new in the phase as the game client writes them ("de" or "en"), in two groups: weapons
    and armour, then jewellery, flasks and charms. A unique counts with its base, a slot without one is left out."""
    groups = [], []
    for key, _, slot in news:
        base = ((stage.get("plannerGear") or {}).get(key) or {}).get("base") or slot.base
        if not base and slot.item and (slot.item.record or {}).get("kind") == "base":
            base = slot.item.id or slot.item.name
        if not base:
            continue
        asset = resolve_asset("item", {"id": base}, client)
        if asset.record is None:
            asset = resolve_asset("item", {"name": base}, client)
        groups[key in JEWELLERY or key.startswith(("flask", "charm")) or key in ("lifeFlask", "manaFlask")].append(
            asset.name)
    return groups


def vendor_searches(groups, limit=None):
    """The names of the groups as search texts for the game's search field, as few as it takes. Each stays within the
    field's 250 characters and holds whole names only; a group is parted only when it fits into no search of its own."""
    from poe2_regex import LIMIT, escape, query_length

    limit = limit or LIMIT
    seen, parts = set(), []

    def fits(names):
        return query_length('"' + "|".join(names) + '"') <= limit

    for group in groups:
        names = [name for name in dict.fromkeys(escape(name.lower()) for name in group if name) if name not in seen]
        seen.update(names)
        if parts and fits(parts[-1] + names):
            parts[-1] += names
            continue
        if fits(names):
            parts.append(names)
            continue
        for name in names:
            if parts and fits([*parts[-1], name]):
                parts[-1].append(name)
            elif fits([name]):
                parts.append([name])
    return ['"' + "|".join(names) + '"' for names in parts if names]


def game_language(app):
    """The language of the game client: as the item check and the trade links read it, else the Runbook's own."""
    from poe2_trade_site import client_language

    return client_language(app) or ("de" if getattr(app, "language", "en") == "de" else "en")


def since_level(build, stage, key, language, items_of=_items):
    """The level from which the guide puts the item of this slot there without a break."""
    identity = _identity(stage, items_of(stage, language)[key])
    level, current = stage["min_level"], previous_stage(build, stage)
    while current is not None:
        slot = items_of(current, language).get(key)
        if slot is None or _identity(current, slot) != identity:
            break
        level, current = current["min_level"], previous_stage(build, current)
    return level


def priorities(stage, key, language):
    """The stat priorities of a slot: (text in the reader's language, English text for the workbench). The text stands
    without the places of its numbers, as in the Blueprint planner; Hybrid names modifiers as the English client, all
    of them with its capitals ("Trap gem levels" beside "Increased Physical Damage")."""
    from poe2_blueprint_pieces import title_words, wish

    rows = (stage.get("statPriorities") or {}).get(key) or ()
    result = []
    for row in rows:
        if isinstance(row, dict) and (text := localized_text(row, "text", language)):
            named = (row.get("textI18n") or {}).get("en")
            english = named or row.get("text") or text
            # A remark without an English text is the author's own sentence and stays as he wrote it.
            result.append((wish(text) if language == "de" else title_words(wish(named)) if named else wish(english),
                           english))
    return result


def bench_base(db, name):
    """The workbench's key of a base: the data keys bases by their 0.5 name and keeps the 1.0 one in name10."""
    if not name:
        return ""
    if name in db.bases:
        return name
    return next((key for key, row in db.bases.items() if row.get("name10") == name), "")


@dataclass(frozen=True)
class Upgrade:
    key: str
    slot: object  # ItemSlot
    base: str  # the workbench's base, "" when it lacks it
    level: int
    since: int
    priorities: tuple
    wishes: tuple  # the workbench's families of the priorities it can name
    chance: float | None  # how often an Orb of Transmutation rolls the first of them
    guided: bool  # the guide itself marks the slot for an upgrade


def upgrades(build, stage, language, db=None):
    """The slots worth crafting next, the first first: the ones the guide marks for an upgrade, then the items with
    stat priorities the guide has kept longest; the items new in this phase and flasks and charms come last."""
    import poe2_crafting_engine as engine

    db, read = db or engine.bench(), {}

    def items_of(phase, language):
        """A phase's items, read once for the whole page: every slot looks back through the phases, 79 readings for one
        page (night run 23.12.2026)."""
        if id(phase) not in read:
            read[id(phase)] = _items(phase, language)
        return read[id(phase)]

    items, purposes = items_of(stage, language), stage.get("gearPriority") or {}
    new = {key for key, _, _ in phase_news(build, stage, language, items_of)}
    level = stage["min_level"] if 1 <= stage["min_level"] <= 100 else 1
    found = []
    for key, slot in items.items():
        wanted = priorities(stage, key, language)
        if not wanted:
            continue
        base = bench_base(db, ((stage.get("plannerGear") or {}).get(key) or {}).get("base") or slot.base)
        wishes, chance = [], None
        if base:
            item = engine.new_item(base, max(level, db.bases[base].get("dropLevel") or 1), db)
            for _, english in wanted:
                if (ident := engine.guide_wish(item, db, english)) and ident not in wishes:
                    wishes.append(ident)
            if wishes:
                chance = engine.transmute_chance(item, db, wishes[0])
        guided = purposes.get(key) == "upgrade"
        found.append(Upgrade(key, slot, base, level, since_level(build, stage, key, language, items_of),
                             tuple(wanted), tuple(wishes), chance, guided))
    minor = lambda key: key.startswith(("flask", "charm")) or key in ("lifeFlask", "manaFlask")
    found.sort(key=lambda row: (not row.guided, minor(row.key), row.key in new, row.since, not row.base))
    return found


def website_workbench_url(base, level, language):
    """The website's crafting helper started on the base and item level, as the item check's way there."""
    from poe2_item_actions import CRAFTER_PAGE, crafter_language

    query = {"sprache": crafter_language(language), "bs_item": "1", "basis": base}
    if level:
        query["ilvl"] = str(level)
    return f"{CRAFTER_PAGE}?{urlencode(query)}#crafting-helfer"


HOVER_DELAY = 250  # ms under the pointer before the item's card shows


def clickable(widget, action):
    """A label that answers clicks also in the game's HUD, whose click areas only take widgets with invoke()."""
    widget.invoke = action
    widget.configure(cursor="hand2")
    widget.bind("<ButtonRelease-1>", lambda _event: action(), add="+")
    return widget


def beside_or_below(row, title, other, gap, lead=0, fonts=()):
    """`other` at the right of the title where the row holds both, with fonts also in the smaller ones, else on a line
    of its own below it, `lead` pixels lower."""
    placed = None

    def place(event):
        nonlocal placed
        for font in (*fonts, *fonts[:1]) or (None,):
            if font is not None and str(title.cget("font")) != str(font):
                title.configure(font=font)
            beside = title.winfo_reqwidth() + gap + other.winfo_reqwidth() <= event.width
            if beside:
                break
        if beside != placed:
            placed = beside
            title.pack_configure(side="left" if beside else "top", anchor="w")
            other.pack_configure(side="right" if beside else "top", anchor="e" if beside else "w",
                                 pady=0 if beside else (lead, 0))

    title.pack(side="left")
    other.pack(side="right")
    row.bind("<Configure>", place)


def fold_card(window, parent, title, populate, *, count="", opened=False, on_toggle=None):
    """A guide section of the page as a rounded card like the gear's, folded until its title is clicked (Fabi,
    18.12.2026: the section below the gear "muss dann auch wieder eingeklappt sein und auch abgerundete Kanten haben").
    The body fills on first opening; count, the number of its lines, stands muted beside the chevron. opened shows
    it open from the start; on_toggle(opened) hears each click."""
    theme, px = window.theme, window.layout.px
    fill = card_color(theme)
    shell_maker = getattr(window, "card_shell", None)
    if shell_maker is not None:
        shell = shell_maker(parent, fill=fill, radius=px(12), inset=px(3))
        holder, surface = shell.body, shell.fill
    else:
        shell = holder = tk.Frame(parent, bg=fill)
        surface = fill
    shell.pack(fill="x", pady=(0, px(6)))
    head = tk.Frame(holder, bg=surface)
    head.pack(fill="x", padx=px(6), pady=px(3))
    body = tk.Frame(holder, bg=surface)
    body.guide_card_color = surface
    font = window.ui_font(11, "bold")
    size = max(px(14), font.metrics("linespace"))
    arrow = tk.Label(head, bg=surface, bd=0)
    arrow.pack(side="right", padx=(px(4), 0))
    if count:
        number = tk.Label(head, text=count, bg=surface, fg=mix_color(theme.text, surface, .42),
                          font=window.ui_font(10))
        number.pack(side="right")
    populated = False

    def chevron(opened):
        image = fold_disc(arrow, size, opened, surface, theme.text)
        arrow.configure(image=image)
        arrow.image = image

    def toggle():
        nonlocal populated
        if body.winfo_manager():
            body.pack_forget()
            chevron(False)
        else:
            if not populated:
                populate(body)
                populated = True
            body.pack(fill="x", padx=px(6), pady=(0, px(5)))
            chevron(True)
        if on_toggle is not None:
            on_toggle(bool(body.winfo_manager()))
        for name in ("_refit_route", "_schedule_targets"):
            if callable(action := getattr(window, name, None)):
                action()

    button = tk.Button(head, text=title, command=toggle, anchor="w", justify="left", bd=0, relief="flat",
                       overrelief="flat", highlightthickness=0, bg=surface, fg=theme.text, activebackground=surface,
                       activeforeground=theme.text, font=font, padx=0, pady=px(2), cursor="hand2")
    _wrapping(button, window, 0)
    button.pack(side="left", fill="x", expand=True)
    button.fold_count = count
    clickable(arrow, toggle)
    if hasattr(shell, "activate"):
        shell.activate(button)
    chevron(False)
    if opened:
        populate(body)
        populated = True
        body.pack(fill="x", padx=px(6), pady=(0, px(5)))
        chevron(True)
    shell.fold_button, shell.fold_body = button, body
    return shell


def open_workbench(window, base, level, wishes):
    """The crafting workbench with the slot's base and its priorities as desired affixes."""
    app = window.app
    opener = getattr(app, "open_crafting_window", None)
    if opener is None or not base:
        return False
    opener()
    bench = getattr(app, "crafting_window", None)
    return bool(bench is not None and bench.take_goal(base, level, wishes))


class GearSection:
    """The three parts of Gear & Crafting on a build page. on_select keeps the chosen slot over a refresh; state, a
    dict owned by the page, keeps which upgrade shows."""

    def __init__(self, window, parent, build, stage, slots, language, selected, on_select, *, state=None, tile=None,
                 db=None):
        self.window, self.build, self.stage, self.language = window, build, stage, language
        self.on_select, self.state = on_select, state if state is not None else {}
        theme, px = window.theme, window.layout.px
        self.theme, self.px = theme, px
        self.by_key = {slot.slot: slot for slot in slots if _item_caption(slot)}
        self.selected = selected or ""
        self.weapon_set = "2" if self.selected in ("main2", "off2") else "1"
        self.news = phase_news(build, stage, language)
        self.new_keys = {key for key, _, _ in self.news}
        self.upgrades = upgrades(build, stage, language, db)
        self.wanted = {key: priorities(stage, key, language) for key in (stage.get("statPriorities") or {})}
        self.tile = tile or (lambda body: body)
        self.parent = parent
        self.surface = getattr(parent, "guide_card_color", None) or parent.cget("bg")
        self.text = theme.text
        self.muted = mix_color(theme.text, self.surface, .42)
        self.active = theme.active
        self.active_lit = getattr(theme, "active_hover", "") or mix_color(theme.active, theme.text, .06)
        self.frames = []
        if self.news:
            self.frames.append(self._news_card())
        if self.upgrades:
            self.frames.append(self._upgrade_card())
        self.frames.append(self._gear_card())

    # ------------------------------------------------------------------ shared pieces

    def _card(self):
        """A rounded grey card without an edge, as the hideout's rows (Fabi, 18.12.2026: no frames)."""
        window, px = self.window, self.px
        holder = self.tile(self.parent)
        ground = getattr(holder, "guide_card_color", None) or holder.cget("bg")
        fill = card_color(self.theme)
        shell_maker = getattr(window, "card_shell", None)
        if shell_maker is not None:
            shell = shell_maker(holder, fill=fill, border=fill, radius=px(12), inset=px(3))
            shell.set_colors(border="")
            shell.pack(fill="x", pady=(0, px(6)))
            body, surface = shell.body, shell.fill
        else:
            shell = body = tk.Frame(holder, bg=fill)
            shell.pack(fill="x", pady=(0, px(6)))
            surface = fill
        inner = tk.Frame(body, bg=surface)
        inner.pack(fill="x", padx=px(6), pady=px(5))
        inner.guide_card_color = surface
        inner.well = mix_color(surface, "#000000", .35)
        inner.muted = mix_color(self.theme.text, surface, .42)
        inner.shell = shell
        return inner

    def _heading(self, card, title, note=""):
        px = self.px
        row = tk.Frame(card, bg=card.guide_card_color)
        row.pack(fill="x", pady=(0, px(6)))
        name = tk.Label(row, text=title, bg=card.guide_card_color, fg=self.text, font=self.window.ui_font(11, "bold"),
                        anchor="w")
        name.pack(side="left")
        if note:
            from poe2_build_pages_ui import info_mark

            info_mark(self.window, row, title, note).pack(side="right")
        return row

    def _label(self, parent, text, *, points=10, bold=False, color=None, wrap=True):
        surface = parent.cget("bg")
        fonts = [self.window.ui_font(size, "bold" if bold else "normal") for size in (points, points - 1, points - 2)]
        label = tk.Label(parent, text=text, bg=surface, fg=color or self.text, anchor="w", justify="left", font=fonts[0])
        if wrap:
            # The label's own edge, on Windows a pixel wider on each side than on Linux.
            edge = 2 * sum(label.winfo_pixels(label.cget(option)) for option in ("padx", "bd", "highlightthickness"))

            parted = {}  # the text with its long words parted -> the text

            def fit(event):
                length = max(40, event.width - edge)
                # Smaller where a word is wider than the line, else in two behind a hyphen: Tk breaks it anywhere
                # ("Stachelspitze-Faustschi/ld").
                said = parted.get(str(label.cget("text")), str(label.cget("text")))
                font = next((font for font in fonts if all(font.measure(word) <= length for word in said.split())), None)
                shown = said
                if font is None:
                    font = fonts[0]
                    shown = whole_words(label, font, said, length)
                    parted.clear()
                    parted[shown] = said
                if (label.winfo_pixels(label.cget("wraplength")) != length or str(label.cget("font")) != str(font)
                        or str(label.cget("text")) != shown):
                    label.configure(wraplength=length, font=font, text=shown)

            label.bind("<Configure>", fit, add="+")
        return label

    def _disc(self, parent, size, art, glyph="inventory", shade=1.0):
        ground = getattr(parent, "well", None) or mix_color(parent.cget("bg"), "#000000", .35)
        return disc_icon(parent, self.window._icon_pixels(size) if hasattr(self.window, "_icon_pixels") else size,
                         art=art or None, glyph=glyph, color=self.text, ground=ground, shade=shade)

    def _art(self, slot):
        if slot is None:
            return ""
        if slot.item:
            ref = item_art_ref((slot.item.record or {}).get("name") or slot.item.name, slot.base)
            return ref or slot.item.icon
        return item_art_ref(slot.base) if slot.base else ""

    def _color(self, slot):
        if slot is None or not slot.item:
            return self.text
        return rarity_color(item_rarity(_gear_record(slot), slot.item.record))

    def _pill(self, parent, text, action, *, primary=False):
        from poe2_map_tips_ui import round_pill

        return round_pill(self.window, parent, text, action, self.theme.accent, primary=primary, points=10, padx=13,
                          pady=5)

    def _chips(self, parent, wanted):
        """The stat priorities as numbered round chips, wrapped over the width; a priority longer than the row wraps
        inside its chip."""
        px = self.px
        surface = parent.cget("bg")
        row = FlowRow(parent, bg=surface, gap=px(5))
        row.pack(fill="x", pady=(0, px(8)))
        font = self.window.ui_font(10)
        number_font = self.window.ui_font(8, "bold")
        fill = mix_color(surface, self.theme.text, .06)
        disc = mix_color(self.theme.control, self.theme.text, .16)
        line = font.metrics("linespace") + px(10)
        pad = px(4)

        def draw(chip, index, text, room=None):
            """Draws the chip, no wider than room; True when its size changed."""
            single = line + font.measure(text) + px(14)
            wrap = max(px(60), room - line - px(14)) if room and single > room else 0
            if chip.wrapped == wrap:
                return False
            chip.wrapped = wrap
            chip.delete("all")
            words = chip.create_text(line + px(2), pad + px(1), text=text, anchor="nw", width=wrap, font=font,
                                     fill=self.theme.text)
            left, top, right, bottom = chip.bbox(words)
            width = room if wrap else single
            height = max(line, bottom - top + px(10))
            chip.coords(words, line + px(2), (height - (bottom - top)) // 2)
            chip.pictures = draw_box(chip, 0, 0, width, height, line // 2, fill)
            chip.create_oval(pad, (height - line) // 2 + pad, line - pad, (height + line) // 2 - pad, fill=disc,
                             width=0)
            chip.create_text(line // 2, height // 2, text=str(index), fill=self.theme.text, font=number_font)
            chip.tag_raise(words)
            chip.configure(width=width, height=height)
            return True

        for index, (text, _) in enumerate(wanted, 1):
            chip = tk.Canvas(row, bg=surface, highlightthickness=0, bd=0)
            chip.priority, chip.wrapped = text, None
            draw(chip, index, text)
            chip.fit_font = lambda chip=chip, index=index, text=text: draw(chip, index, text, row.winfo_width())
        return row

    # ------------------------------------------------------------------ new in this phase

    def _news_card(self):
        card = self._card()
        language, px = self.language, self.px
        count = len(self.news)
        client = game_language(self.window.app)
        searches = vendor_searches(news_bases(self.stage, self.news, client))
        if searches:
            self._search_pill(card, searches, client)
        else:
            self._heading(card, say("news", language),
                          say("place", language) if count == 1 else say("places", language, count=count))
        card.rows = []
        for key, old, new in self.news:
            row = tk.Frame(card, bg=card.guide_card_color, cursor="hand2")
            row.pack(fill="x", pady=(0, px(5)))
            parts = [row]
            if old is not None:
                image = self._disc(card, 28, self._art(old), shade=.6)
                before = tk.Label(row, image=image, bg=card.guide_card_color, bd=0, cursor="hand2")
                before.image = image
                before.pack(side="left")
                arrow = tk.Label(row, text="→", bg=card.guide_card_color, fg=card.muted,
                                 font=self.window.ui_font(10), cursor="hand2")
                arrow.pack(side="left", padx=px(4))
                parts += [before, arrow]
            image = self._disc(card, 38, self._art(new))
            after = tk.Label(row, image=image, bg=card.guide_card_color, bd=0, cursor="hand2")
            after.image = image
            after.pack(side="left", padx=(0, px(8)))
            words = tk.Frame(row, bg=card.guide_card_color, cursor="hand2")
            words.pack(side="left", fill="x", expand=True)
            name = self._label(words, _item_caption(new), points=10, bold=True, color=self._color(new))
            name.pack(fill="x")
            note = say("replaces", language, name=_item_caption(old)) if old is not None else say("fresh", language)
            hint = self._label(words, f"{slot_label(key, language)} · {note}", points=10, color=card.muted)
            hint.pack(fill="x")
            parts += [after, words, name, hint]
            for part in parts:
                part.bind("<ButtonRelease-1>", lambda _event, key=key: self.select(key, toggle=False), add="+")
            row.slot = key
            # The whole row is one click area in the game's HUD.
            row.invoke = lambda key=key: self.select(key, toggle=False)
            card.rows.append(row)
        self.news_card = card
        return card

    def _search_pill(self, card, searches, client):
        """The card's heading with the main button that copies the new bases as a search for the game (Fabi,
        22.12.2026, Doku/Entwurf-HUD-Markt-Build), and an i that explains it. In a narrow HUD both stand below the
        title."""
        from poe2_build_pages_ui import info_mark
        from poe2_regex import LIMIT
        from poe2_regex_ui import copy_regex

        language, px, window, count = self.language, self.px, self.window, len(searches)
        key = ("search", self.build.get("id"), self.stage["id"], client)
        head = self._heading(card, say("news", language))
        title = head.winfo_children()[0]
        tools = tk.Frame(head, bg=card.guide_card_color)

        def caption():
            return (say("copy", language) if count == 1
                    else say("copy_part", language, index=self.state.get(key, 0) % count + 1, count=count))

        def copy():
            index = self.state.get(key, 0) % count
            copy_regex(window, searches[index], language, feedback=None if count == 1 else
                       say("copied_part", language, index=index + 1, count=count))
            if count > 1:
                self.state[key] = index + 1
                pill.configure(text=pill.lead + caption())

        # One main button a page (Fabi, 22.12.2026): the workbench's below, where an upgrade has one, else this one.
        primary = not any(upgrade.base for upgrade in self.upgrades)
        ink = (mix_color(getattr(self.theme, "primary_color", "") or self.theme.accent, "#000000", .8) if primary
               else self.theme.text)
        pill = RoundPill(window, tools, caption(), copy, primary=primary, points=10, art=("copy", ink))
        pill.lead = str(pill.cget("text")).removesuffix(caption())
        pill.pack(side="left")
        names = {"de": ("Deutsch", "Deutsch", "German"), "en": ("Englisch", "Englisch", "English")}
        hint = say("search_hint", language, client=display_label(names[client], language))
        if count > 1:
            hint += " " + say("search_parts", language, limit=LIMIT, count=count)
        mark = info_mark(window, tools, say("search", language), hint)
        mark.pack(side="left", padx=(px(6), 0))
        beside_or_below(head, title, tools, px(8), px(4), [window.ui_font(points, "bold") for points in (11, 10, 9)])
        card.searches, card.search_pill, card.search_mark = searches, pill, mark

    # ------------------------------------------------------------------ the next upgrade

    def _upgrade_card(self):
        card = self._card()
        self.upgrade_card = card
        self._fill_upgrade()
        return card

    def _fill_upgrade(self):
        card, language, px, window = self.upgrade_card, self.language, self.px, self.window
        for child in card.winfo_children():
            child.destroy()
        key = ("upgrade", self.build.get("id"), self.stage["id"])
        index = self.state.get(key, 0) % len(self.upgrades)
        upgrade = self.upgrades[index]
        head = self._heading(card, say("upgrade", language))
        if len(self.upgrades) > 1:
            steps = tk.Frame(head, bg=card.guide_card_color)
            steps.pack(side="right")
            size = max(px(20), window.ui_font(13, "bold").metrics("linespace"))
            for step in (1, 0, -1):
                if step:
                    # Round discs like the pager of the bosses (Fabi, 22.12.2026), no bare ‹ and ›.
                    rest = self.theme.field_color
                    label = tk.Label(steps, text="›" if step > 0 else "‹", bg=card.guide_card_color, bd=0, padx=0, pady=0)
                    label.image = arrow_disc(label, size, step, rest, rest, self.text, horizontal=True)
                    label.configure(image=label.image)
                    clickable(label, lambda step=step: self.step_upgrade(step))
                else:
                    label = tk.Label(steps, text=say("of", language, index=index + 1, count=len(self.upgrades)),
                                     bg=card.guide_card_color, fg=card.muted, font=window.ui_font(10))
                label.pack(side="right", padx=px(3))
        hero = tk.Frame(card, bg=card.guide_card_color)
        hero.pack(fill="x", pady=(0, px(8)))
        image = self._disc(card, 64, self._art(upgrade.slot))
        art = tk.Label(hero, image=image, bg=card.guide_card_color, bd=0)
        art.image = image
        art.pack(side="left", padx=(0, px(10)))
        words = tk.Frame(hero, bg=card.guide_card_color)
        words.pack(side="left", fill="x", expand=True)
        first = upgrade.priorities[0][0]
        title = self._label(words, f"{slot_label(upgrade.key, language)}: {first}", points=12, bold=True)
        title.pack(fill="x")
        name = _item_caption(upgrade.slot)
        subtitle = (say("guide_upgrade", language) if upgrade.guided
                    else say("since", language, name=name, level=upgrade.since))
        self._label(words, subtitle, points=10, color=card.muted).pack(fill="x")
        self._chips(card, upgrade.priorities)
        if upgrade.base:
            # Without the four basic orbs, to save room (Fabi, 18.12.2026); the workbench shows the way.
            if upgrade.chance:
                orb = self._currency_name("Orb of Transmutation")
                odds = max(1, round(1 / upgrade.chance))
                self._label(card, say("chance", language, orb=orb, mod=first, odds=odds), points=10,
                            color=card.muted).pack(fill="x", pady=(0, px(8)))
            buttons = FlowRow(card, bg=card.guide_card_color, gap=px(6))
            buttons.pack(fill="x")
            card.workbench = self._pill(buttons, say("try", language),
                                        lambda: open_workbench(window, upgrade.base, upgrade.level, upgrade.wishes),
                                        primary=True)
            url = website_workbench_url(upgrade.base, upgrade.level, language)
            card.website = self._pill(buttons, say("web", language), lambda: webbrowser.open(url))
            card.website.url = url
        card.upgrade = upgrade

    def step_upgrade(self, step):
        key = ("upgrade", self.build.get("id"), self.stage["id"])
        self.state[key] = (self.state.get(key, 0) + step) % len(self.upgrades)
        self._fill_upgrade()
        self._refit()

    def _currency_name(self, name):
        import poe2_crafting_engine as engine

        record = engine.bench().currencies.get(name) or {}
        return record.get("de") or name if self.language == "de" else name

    # ------------------------------------------------------------------ the gear

    def _gear_card(self):
        card = self._card()
        language = self.language
        self._heading(card, say("gear", language), say("tap", language))
        self.gear = card
        self.second_set = any(key in self.by_key for key in ("main2", "off2"))
        if self.second_set:
            self._set_switch(card)
        self.canvas = tk.Canvas(card, bg=card.guide_card_color, highlightthickness=0, bd=0, height=1)
        self.canvas.pack(fill="x")
        self.canvas.gear_section = self
        self.canvas.bind("<Configure>", lambda event: self.arrange(event.width), add="+")
        self.canvas.bind("<Motion>", self._motion, add="+")
        self.canvas.bind("<Leave>", lambda _event: self._hover(None), add="+")
        self.canvas.bind("<ButtonRelease-1>", self._click, add="+")
        self.canvas.bind("<Destroy>", lambda _event: self._close_card(), add="+")
        self.hover_card = self.hover_job = None
        # The game's HUD forwards clicks only to widgets that ask for them (Fabi, 18.12.2026: "Ich kann die Items
        # gar nicht anklicken").
        self.canvas.overlay_pointer = self._pointer
        self.boxes, self.pictures, self.hovered, self.width, self.widths = {}, [], None, 0, []
        self.details = tk.Frame(card, bg=card.guide_card_color)
        self.details.guide_card_color = card.guide_card_color
        self.show_details()
        return card

    def _set_switch(self, card):
        px = self.px
        row = tk.Frame(card, bg=card.guide_card_color)
        row.pack(fill="x", pady=(0, px(4)))
        self.set_pills = {}
        for value in ("1", "2"):
            pill = self.set_pills[value] = RoundPill(self.window, row, "I" * int(value),
                                                     lambda value=value: self.switch(value), points=10, toggle=True)
            pill.pack(side="left", padx=(0, px(4)))
        self._paint_switch()

    def _paint_switch(self):
        for value, pill in getattr(self, "set_pills", {}).items():
            pill.set(selected=value == self.weapon_set)

    def switch(self, value):
        if value != self.weapon_set:
            self.weapon_set = value
            self._paint_switch()
            self.width = 0
            self.arrange(self.canvas.winfo_width())

    def key_at(self, position):
        if position in ("main", "off"):
            return position + self.weapon_set
        options = FLASKS.get(position, (position,))
        return next((key for key in options if key in self.by_key), options[0])

    def positions(self):
        """Every tile in grid units (x, y, width, height): the doll, the jewellery row, the flasks and charms."""
        result = {}
        for position, (row, column, rows, columns) in DOLL.items():
            result[self.key_at(position)] = (column, row, columns, rows, False)
        top = DOLL_ROWS
        for index, key in enumerate(JEWELLERY):
            result[key] = (index * 1.5, top, 1.5, None, True)
        charms = max((int(key[5:]) for key in self.by_key if key.startswith("charm") and key[5:].isdigit()
                      and int(key[5:]) <= CHARM_SLOTS), default=0)
        flasks = [self.key_at("life"), *(f"charm{index}" for index in range(1, charms + 1)), self.key_at("mana")]
        width = 6 / len(flasks)
        for index, key in enumerate(flasks):
            result[key] = (index * width, top + 1, width, None, True)
        return result

    def arrange(self, width):
        if width < 40 or width == self.width:
            return
        if len(self.widths) >= 2 and width == self.widths[-2] != self.widths[-1]:
            # A scrollbar that appears and vanishes again with the new height: keep the narrower grid.
            width = min(width, self.widths[-1])
            if width == self.width:
                return
        self.widths = [*self.widths[-3:], width]
        self.width = width
        self.draw()

    def draw(self):
        canvas, px = self.canvas, self.px
        canvas.delete("all")
        self.boxes.clear()
        self.pictures = []
        zoom = getattr(self.window.layout, "scale", 100) / 100
        unit, small, gap = px(round(ROW_UNIT * zoom)), px(round(SMALL_ROW * zoom)), px(GAP)
        column = (self.width + gap) / 6
        for key, (x, y, w, h, row) in self.positions().items():
            left = round(x * column)
            right = round((x + w) * column) - gap
            if row:
                top = DOLL_ROWS * unit + round(y - DOLL_ROWS) * (small + gap)
                bottom = top + small
            else:
                top, bottom = round(y * unit), round((y + h) * unit) - gap
            self.boxes[key] = (left, top, right, bottom, row)
            self._draw_tile(key)
        height = max((box[3] for box in self.boxes.values()), default=0)
        canvas.configure(height=height + 1)

    def _draw_tile(self, key):
        canvas, px, window = self.canvas, self.px, self.window
        x0, y0, x1, y1, small = self.boxes[key]
        tag = f"slot:{key}"
        canvas.delete(tag)
        slot = self.by_key.get(key)
        if key == self.selected:
            fill = self.active_lit if key == self.hovered else self.active
        else:
            fill = mix_color(self.gear.well, self.text, .07) if key == self.hovered else self.gear.well
        self.pictures += draw_box(canvas, x0, y0, x1, y1, px(12), fill, tags=(tag,))
        width, height = x1 - x0, y1 - y0
        font = window.ui_font(8, "bold")
        line = font.metrics("linespace")
        caption = "" if small or slot is None else _item_caption(slot)
        lines = (2 if height >= 3.2 * line + px(40) else 1) if caption else 0
        art_room = height - lines * line - px(10)
        if slot is None:
            kind = "charm" if key.startswith("charm") else next(
                (position for position, keys in FLASKS.items() if key in keys),
                key if key in GEAR_SILHOUETTES else key.rstrip("12"))
            ref = (f"assets/ui/icon_{GEAR_SILHOUETTES[kind]}.png" if kind in GEAR_SILHOUETTES
                   else item_art_ref(GEAR_EXAMPLES.get(kind, "")))
            image = build_icon(canvas, ref, size=int(min(width, height) * .5), shade=.35) if ref else None
        else:
            size = int(min(width * .8, art_room, px(96)))
            image = build_icon(canvas, self._art(slot), size=max(px(12), size))
        if image is not None:
            self.pictures.append(image)
            centre = y0 + px(4) + art_room / 2 if caption else (y0 + y1) / 2
            canvas.create_image((x0 + x1) / 2, centre, image=image, tags=(tag,))
        if caption:
            text = _fit_caption(font, caption, width - px(10), lines)
            canvas.create_text((x0 + x1) / 2, y1 - px(5), text=text, anchor="s", justify="center",
                               fill=self._color(slot), font=font, tags=(tag,))
        if key in self.new_keys:
            badge_font = window.ui_font(9, "bold")
            label = display_label(("Neu", "Neu", "New"), self.language)
            bw, bh = badge_font.measure(label) + px(12), badge_font.metrics("linespace") + px(4)
            # Where the word would cover the item, as on the belt in its low row: a light dot in the corner.
            covered = small and image is not None and (x0 + x1 + image.width()) / 2 > x1 - px(4) - bw
            if covered or width < 2.2 * bw:
                dot = pill_image(canvas, px(9), px(9), mix_color(self.gear.well, self.text, .8))
                self.pictures.append(dot)
                canvas.create_image(x1 - px(6), y0 + px(6), image=dot, anchor="ne", tags=(tag,))
                return
            badge = pill_image(canvas, bw, bh, mix_color(self.gear.well, self.text, .2))
            self.pictures.append(badge)
            canvas.create_image(x1 - px(4), y0 + px(4), image=badge, anchor="ne", tags=(tag,))
            canvas.create_text(x1 - px(4) - bw / 2, y0 + px(4) + bh / 2, text=label, fill=self.text, font=badge_font,
                               tags=(tag,))

    def key_at_point(self, x, y):
        return next((key for key, (x0, y0, x1, y1, _) in self.boxes.items() if x0 <= x <= x1 and y0 <= y <= y1),
                    None)

    def _motion(self, event):
        self._hover(self.key_at_point(event.x, event.y))

    def _hover(self, key):
        if key == self.hovered:
            return
        before, self.hovered = self.hovered, key
        for changed in (before, key):
            if changed in self.boxes:
                self._draw_tile(changed)
        self.canvas.configure(cursor="hand2" if key else "")
        # Under the pointer the item shows as in the game: its card beside the HUD (Fabi, 18.12.2026: "den
        # originalen, wie im Spiel ... die Einblendung").
        self._close_card()
        if key in self.by_key:
            self.hover_job = self.canvas.after(HOVER_DELAY, lambda: self._open_card(key))

    def _open_card(self, key):
        self.hover_job = None
        slot = self.by_key.get(key)
        box = self.boxes.get(key)
        if slot is None or box is None or not self.canvas.winfo_exists() or key != self.hovered:
            return
        px = self.px
        top = self.canvas.winfo_toplevel()
        popup = self.hover_card = tk.Toplevel(top)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=self.theme.edge)
        holder = tk.Frame(popup, bg=self.surface)
        holder.guide_card_color = self.surface
        holder.pack(fill="both", expand=True, padx=1, pady=1)
        _render_item_details(self.window, holder, slot, self.language)
        width = px(320)
        for child in holder.winfo_children():
            child.winfo_id()
            child.event_generate("<Configure>", width=width - 2)
        popup.update_idletasks()
        height = popup.winfo_reqheight()
        x0, y0, _, _, _ = box
        # Beside the HUD where the screen has room, left first; never over the tile the pointer rests on.
        left = top.winfo_rootx() - width - px(8)
        if left < 0:
            left = top.winfo_rootx() + top.winfo_width() + px(8)
        y = min(self.canvas.winfo_rooty() + y0, popup.winfo_screenheight() - height - px(40))
        popup.geometry(f"{width}x{height}{left:+d}{max(0, y):+d}")
        popup.deiconify()

    def _close_card(self):
        if self.hover_job is not None:
            try:
                self.canvas.after_cancel(self.hover_job)
            except tk.TclError:
                pass
            self.hover_job = None
        if self.hover_card is not None:
            try:
                self.hover_card.destroy()
            except tk.TclError:
                pass
            self.hover_card = None

    def _click(self, event):
        key = self.key_at_point(event.x, event.y)
        if key:
            self.select(key)

    def _pointer(self, phase, event):
        """A click forwarded by the HUD's click areas, at screen coordinates."""
        canvas = self.canvas
        point = SimpleNamespace(x=event.x_root - canvas.winfo_rootx(), y=event.y_root - canvas.winfo_rooty())
        if phase == "press":
            self.pressed_key = self.key_at_point(point.x, point.y)
        elif phase == "motion":
            self._hover(self.key_at_point(point.x, point.y))
        elif phase == "release":
            key, self.pressed_key = getattr(self, "pressed_key", None), None
            if key and key == self.key_at_point(point.x, point.y):
                self.select(key)

    def select(self, key, *, toggle=True):
        self._close_card()
        if key in ("main2", "off2") and self.weapon_set != "2" or key in ("main1", "off1") and self.weapon_set != "1":
            self.weapon_set = key[-1]
            self._paint_switch()
            self.width = 0
        before = self.selected
        self.selected = "" if toggle and key == self.selected else key
        self.on_select(self.selected)
        if self.width == 0:
            self.arrange(self.canvas.winfo_width())
        else:
            for changed in (before, self.selected):
                if changed in self.boxes:
                    self._draw_tile(changed)
        self.show_details()
        self._refit()

    def _refit(self):
        for name in ("_refit_route", "_schedule_targets"):
            if callable(action := getattr(self.window, name, None)):
                action()

    def show_details(self):
        details, language, px = self.details, self.language, self.px
        for child in details.winfo_children():
            child.destroy()
        key = self.selected
        wanted = self.wanted.get(key, [])
        slot = self.by_key.get(key)
        if not key or (slot is None and not wanted):
            if key:
                self._label(details, f"{slot_label(key, language)} · {say('empty', language)}", points=10,
                            color=self.gear.muted).pack(fill="x", pady=(px(8), 0))
                details.pack(fill="x")
            else:
                details.pack_forget()
            return
        details.pack(fill="x", pady=(px(10), 0))
        top = tk.Frame(details, bg=details.guide_card_color)
        top.pack(fill="x", pady=(0, px(8)))
        image = self._disc(self.gear, 52, self._art(slot), glyph=None if slot else "inventory",
                           shade=1.0 if slot else .35)
        art = tk.Label(top, image=image, bg=details.guide_card_color, bd=0)
        art.image = image
        art.pack(side="left", padx=(0, px(10)))
        words = tk.Frame(top, bg=details.guide_card_color)
        words.pack(side="left", fill="x", expand=True)
        name = _item_caption(slot) if slot else f"{slot_label(key, language)} · {say('free', language)}"
        self._label(words, name, points=11, bold=True, color=self._color(slot)).pack(fill="x")
        if slot:
            level = ((self.stage.get("plannerGear") or {}).get(key) or {}).get("level")
            sub = slot_label(key, language) + (f" · {say('from_level', language, level=level)}" if level else "")
        else:
            sub = say("free_hint", language)
        self._label(words, sub, points=10, color=self.gear.muted).pack(fill="x")
        if wanted:
            self._label(details, say("watch", language), points=10, bold=True, color=self.gear.muted).pack(
                fill="x", pady=(0, px(4)))
            self._chips(details, wanted)
        buttons = FlowRow(details, bg=details.guide_card_color, gap=px(6))
        buttons.pack(fill="x")
        upgrade = next((row for row in self.upgrades if row.key == key), None)
        base = upgrade.base if upgrade else ""
        if not base and slot is not None:
            import poe2_crafting_engine as engine

            base = bench_base(engine.bench(), ((self.stage.get("plannerGear") or {}).get(key) or {}).get("base")
                              or slot.base)
        if base:
            level = upgrade.level if upgrade else self.stage["min_level"]
            wishes = upgrade.wishes if upgrade else ()
            details.workbench = self._pill(buttons, say("craft", language),
                                           lambda: open_workbench(self.window, base, level, wishes), primary=True)
        if slot is not None:
            values = tk.Frame(details, bg=details.guide_card_color)

            def toggle_values():
                if values.winfo_manager():
                    values.pack_forget()
                else:
                    if not values.winfo_children():
                        _render_item_details(self.window, values, slot, language)
                    values.pack(fill="x", pady=(px(8), 0))
                self._refit()

            details.values = values
            details.values_button = self._pill(buttons, say("values", language), toggle_values)
            # A click shows the item at once with its mods, in the look of the game (Fabi, 18.12.2026: "wenn ich
            # ... auf das Item klicke, will ich das Item auch sehen mit den Mods"); the button folds it away.
            toggle_values()


def render_gear(window, parent, build, stage, slots, language, selected, on_select, *, state=None, tile=None,
                db=None):
    """Gear & Crafting of a build phase; None when the phase names no gear and no stat priorities."""
    if not any(_item_caption(slot) for slot in slots) and not stage.get("statPriorities"):
        return None
    return GearSection(window, parent, build, stage, slots, language, selected, on_select, state=state, tile=tile,
                       db=db)
